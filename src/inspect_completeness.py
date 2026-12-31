"""Document completeness inspection, checks C01 to C10. Run: python src/inspect_completeness.py

Asks one question about each candidate file: is any of the document's own text not here?
All evidence comes from the client handover ZIP, read in memory. No outside copy is used.
Nothing is repaired, removed or decided. A signal is a reason to look, not proof.
Reports carry line numbers and labels, never party names.
"""

# 1. Import libraries and reuse the earlier scripts
import csv
import hashlib
import re
from collections import Counter
from difflib import SequenceMatcher

import matplotlib.pyplot as plt
import numpy as np

from ingest import ROOT, ZIP_PATH
from inspect_agreements import agreement_groups, count_agreements, save, shingles
from inspect_logical import (DATE_IN_TEXT, DUPLICATE_CONTAINMENT, FURNITURE, OUTLIER_MAD_Z, PLOTS, RESULTS,
                             SIGNATURE, affected, check_no_leak, dates_in, load_sources, save_plot, section,
                             show, visible_text, words_of)

# 2. Configuration
REPORT = "completeness_inspection.csv"
CHART = "completeness_status.png"
FIELDS = ["file", "check_id", "check_name", "rule_status", "status", "observation", "evidence", "line_numbers",
          "evidence_strength", "verification", "owner_position", "reason", "evidence_to_request"]
STATUSES = ["CONFIRMED_COMPLETE", "NO_ISSUES_DETECTED", "REVIEW_REQUIRED", "SUSPECTED_INCOMPLETE",
            "CONFIRMED_INCOMPLETE", "EMPTY", "UNKNOWN", "NOT_APPLICABLE"]
CLEAN = ("NO_ISSUES_DETECTED", "NOT_APPLICABLE")
RULE = "deterministic rule"
READ = "read by assistant, pending human review"
FEW_WORDS = 50          # below this there is no room for parties plus one obligation
IQR_FENCE = 1.5         # Tukey's usual fence
OPENING = 400           # words; same window as OPENING_WORDS in inspect_logical.py
FAR_APART = 3000        # characters between signatures that belong to different execution blocks
TITLE_ONLY_WORDS = 4    # an attachment with one line this short is a title without content
WHOLE_CLAUSE_WORDS = 3  # a clause with this few words left around its mark says nothing
NEAR_MATCH = 0.80       # share of a quoted earlier wording that must be found in the parent text

# 3. Verdicts from reading the text live in docs/review/check_readings.csv, apart from the rules in this file.
# Each reading is tied to the file's SHA-256, so a changed file makes it void. The rule result stays in its own column.
READINGS_FILE = ROOT / "docs" / "review" / "check_readings.csv"


# What the client would have to supply to settle a row that is not clean.
REQUESTS = {
    "C01": "The original file, or confirmation that none exists",
    "C02": "Page count of the original, if a reader also finds a gap",
    "C03": "First page of the signed original",
    "C04": "Signed original from the last visible line to its end, with the page count",
    "C05": "The original pages around the listed lines, to show the section numbers as signed",
    "C06": "The pages of the original that hold the cited sections",
    "C07": "The listed attachments, or written confirmation that they were never made",
    "C08": "Page count and the original pages around the listed lines",
    "C09": "List of every instrument between these parties, with signed copies of each amendment",
    "C10": "An unredacted copy, or a decision that the masked values stay unavailable",
}


def load_readings():
    # Keep the automatic result alongside the reading so we can see why a reviewer would change the
    # classification.
    readings = {}
    with READINGS_FILE.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            key = row["file"], row["check_id"]
            if key in readings or row["check_id"] not in REQUESTS or row["status"] not in STATUSES:  # each would drop a verdict without a word
                raise SystemExit(f"{READINGS_FILE.name}: {' '.join(key)} is repeated, is not a check or has an unknown status")
            readings[key] = row
    return readings


READINGS = {}  # filled in main(), after the old reports are gone


# 4. Text helpers
def line_at(text, position):
    return text.count("\n", 0, position) + 1


def result(status, strength, observation, evidence="", lines=(), reason="", verification=RULE):
    return {"status": status, "evidence_strength": strength, "observation": observation, "evidence": evidence,
            "line_numbers": " ".join(str(line) for line in sorted(set(lines))), "reason": reason,
            "verification": verification}


def plain_line(line):
    """A page header differs from page to page only by its number, case and spacing."""
    return re.sub(r"\d+", "#", " ".join(line.split())).casefold()


def repeated_lines(text):
    counts = Counter(plain_line(line) for line in text.split("\n"))
    return {line for line, count in counts.items() if count >= 3 and len(line) >= 8}


def content_lines(text, headers):
    """(line number, text) for lines that are contract text, not page furniture."""
    kept = []
    for number, line in enumerate(text.split("\n"), 1):
        line = re.sub(r"(?i)\s{2,}page \d+ of \d+\s*$", "", line).strip()
        if line and not FURNITURE.match(line) and plain_line(line) not in headers:
            kept.append((number, line))
    return kept


# 5. Find section headings, including inline ones (some files hold a whole page on one line)
BREAK = r"(?:^[ \t]*|(?<=[.;:)\]\"”*]) +|[ \t]{2,})"
ARTICLE = re.compile(BREAK + r"(?:ARTICLE|Article|SECTION|Section)\s+(\d{1,2}|[IVXL]+)(?=[.:]?\s+[A-Z])", re.M)
TOP = re.compile(BREAK + r"(\d{1,2})(?:\.0)?(?:[.)]|\.?(?=[ \t]+[A-Z]{3}))\s+(?=[\"“(]?[A-Za-z(])"
                 r"(?!C\.?F\.?R|U\.S\.C)", re.M)
SUB = re.compile(BREAK + r"(?:Section\s+)?(\d{1,2})\.(\d{1,2})\s?[.:]?\s+(?=[\"“(\[]?[A-Z(\[])", re.M)
CITED_BEFORE = re.compile(r"(?:\b(?:sections?|subsections?|articles?|clauses?|paragraphs?|and|or|to|in|no\.?)|[,#])\s*$",
                          re.I)


def roman(value):
    letters = {"I": 1, "V": 5, "X": 10, "L": 50}
    total = 0
    for index, letter in enumerate(value):
        smaller = index + 1 < len(value) and letters[letter] < letters[value[index + 1]]
        total += -letters[letter] if smaller else letters[letter]
    return total


def is_citation(text, position):
    return bool(CITED_BEFORE.search(text[max(0, position - 20):position]))


def find_headings(text):
    """(tops, subs): tops are (position, number), subs are (position, number, second number)."""
    tops, subs = [], []
    for match in ARTICLE.finditer(text):
        value = match.group(1)
        tops.append((match.start(1), int(value) if value.isdigit() else roman(value)))
    for match in TOP.finditer(text):
        number = int(match.group(1))
        # A lower-case word after the number is a heading only at a line start ("2. mPhase agrees").
        inline = text[text.rfind("\n", 0, match.start(1)) + 1:match.start(1)].strip()
        lower_inline = inline and text[match.end()].islower()
        if number and not lower_inline and not is_citation(text, match.start(1)):
            tops.append((match.start(1), number))
    for match in SUB.finditer(text):
        if int(match.group(1)) and not is_citation(text, match.start(1)):
            subs.append((match.start(1), int(match.group(1)), int(match.group(2))))
    # "4.1" also proves that section 4 exists when its own heading was not recognised.
    known = {number for _, number in tops}
    for position, number, _ in subs:
        if number not in known:
            tops.append((position, number))
            known.add(number)
    return sorted(tops), sorted(subs)


def main_sequence(tops):
    """Longest rising run of heading numbers. Nested lists and exhibits restart, so they fall outside."""
    best = []
    for index, (_, number) in enumerate(tops):
        before = [best[j] for j in range(index) if tops[j][1] < number]
        best.append(max(before, key=len, default=[]) + [index])
    return [tops[i] for i in max(best, key=len, default=[])]


def add_loose_headings(text, tops):
    """Second look for each missing number, only between its neighbours, where a heading follows plain words."""
    main = main_sequence(tops)
    in_main = {number for _, number in main}
    extra = []
    for number in range(1, main[-1][1] if main else 1):
        start = max([position for position, value in main if value < number], default=0)
        stop = min([position for position, value in main if value > number], default=len(text))
        heading = re.compile(rf"(?<![\d$.,/])\b{number}\.\s+(?:[\"“]?[A-Za-z]|\d{{1,2}}\.|$)"
                             rf"|^[ \t]*{number}\s+[A-Z]", re.M)
        match = heading.search(text, start, stop)
        if number not in in_main and match:
            extra.append((match.start(), number))
    return sorted(tops + extra)


# 6. Find cited sections. A list such as "Sections 4, 5 and 9" gives one entry per number.
NUMBER = r"(?:\d{1,3}(?:\.\d+)*(?:\.?[A-Z]\b|[a-z]\b)?|[IVXL]+\b)(?:\([a-zA-Z0-9]{1,4}\))*"
NOTE = r"(?:\s*[\[(][^\])]{3,80}[\])])?"
JOIN = r"(?:\s*(?:,|-|\band\b|\bor\b|\bthrough\b|\bto\b|\bincluding\b))+\s*"
CITATION = re.compile(rf"\b(?:Sections?|Subsections?|Articles?|Clauses?|Paragraphs?)\s+"
                      rf"({NUMBER}{NOTE}(?:{JOIN}{NUMBER}(?!\s*(?:days?|months?|years?|%)){NOTE})*)", re.I)
OTHER_LAW_BEFORE = re.compile(r"(?:\bD?FAR|C\.?F\.?R\.?|U\.S\.C\.?|\bRules?|\bItem|\bAct|\bCode)\s*\(?\s*$")
OTHER_LAW_AFTER = re.compile(r"^[\s).,]*(?:of|under|to|in)\s+(?:the\s+)?[^.;]{0,80}?"
                             r"(?:\bAct\b|\bCode\b|\bC\.?F\.?R|\bU\.S\.C|\brules\b|\bRegulation|\bStatute|\bTariff"
                             r"|\bRate\s+Schedule|\bGeneral\s+Terms|\bLicense Agreement|\bMaster \w+ Agreement)")
OWN_AFTER = re.compile(r"^[\s).,]*(?:hereof|herein|hereunder|above|below|of\s+(?:this|the)\s+Agreement)", re.I)
ADDRESS_AFTER = re.compile(r"^\s*,[^,]{0,40}\b(?:Road|Street|Avenue)\b")


def find_citations(text):
    found = []
    for match in CITATION.finditer(text):
        before = text[max(0, match.start() - 30):match.start()]
        rest = text[match.end():match.end() + 140]
        # "ARTICLE II MARKETING" and "Section 2.01 Orders" after a break are headings, not citations.
        if re.match(r"[.:]?\s+[A-Z]", rest) and re.search(r"(?:^|\n|[ \t]{2,}|\.\s+)$", before):
            continue
        external = bool(OTHER_LAW_BEFORE.search(before) or ADDRESS_AFTER.match(rest)
                        or (OTHER_LAW_AFTER.match(rest) and not OWN_AFTER.match(rest)))
        # Drop explanatory notes such as "(Confidentiality)" but keep "(a)" and "(iv)".
        listed = re.sub(r"\[[^\]]*\]|\((?![a-zA-Z0-9]{1,4}\))[^)]*\)", " ", match.group(1))
        for number in re.findall(NUMBER, listed):
            digits = re.match(r"\d+", number)
            too_big = bool(digits) and int(digits.group()) > 99  # statute numbering, e.g. Section 404
            found.append({"number": number, "position": match.start(), "external": external or too_big})
    return found


def resolve(number, text, tops):
    """'found' when the exact heading exists, 'parent' when only the section above it does, else 'missing'."""
    parts = re.match(r"(\d+|[IVXL]+)((?:\.\d+)*)(.*)", number)
    top = int(parts.group(1)) if parts.group(1).isdigit() else roman(parts.group(1))
    positions = [position for position, value in tops if value == top]
    if not positions:
        return "missing"
    if parts.group(2):
        label = re.escape(parts.group(1) + parts.group(2))
        exact = [m for m in re.finditer(BREAK + rf"(?:Section\s+)?({label})\s?[.:]?(?:\s|$)", text, re.M)
                 if not is_citation(text, m.start(1))]
        return "found" if exact else "parent"
    letters = re.findall(r"[A-Za-z]+", parts.group(3))
    if not letters:
        return "found"
    later = [position for position, value in tops if position > positions[0] and value == top + 1]
    body = text[positions[0]:later[0] if later else len(text)]
    return "found" if re.search(rf"\({letters[0]}\)|\b{letters[0]}[.)]", body) else "parent"


# 7. Find attachments: where they are cited, where their heading is, and what follows the heading
KIND = r"(Exhibit|Schedule|Appendix|Annex|Attachment)"
ATTACHMENT = re.compile(rf"\b{KIND}\s+[\"“]?([A-Z](?:-[A-Zl\d])?|\d{{1,2}}(?:\.\d)?)[\"”]?(?!\w|[.\-]\d)", re.I)
UNLABELLED = re.compile(rf"\bthe {KIND} (?:of|to|attached to) this Agreement", re.I)
OMITTED = re.compile(r"(?:schedules|exhibits|annexes|appendices)[^.\]]{0,80}\bomitted\b|separately annexed", re.I)
# "Portions of these exhibits have been omitted" explains a mask, and "no exhibits have been omitted" says the opposite.
# No word list is complete, so this rule can only suspect. "Confirmed" comes from reading the sentence.
NOT_THE_WHOLE = re.compile(r"(?i)\b(?:portions?|parts?|information|terms|provisions|text|marked|pric(?:es?|ing)|figures?|numbers?"
                           r"|values?|amounts?|details|no|not|none|never|if|unless|may|shall)\b")
MARK = re.compile(r"\[\s*\*+\s*\]|\*{3,}|\[\s*X{3,}\s*\]|\[\s*(?:REDACTED|OMITTED|CONFIDENTIAL)[^\]]{0,40}\]"
                  r"|\[_+\]|\[●\]", re.I)
AMENDMENT = re.compile(r"(?m)^\s*(?:FIRST |SECOND |THIRD )?AMENDMENT\b(?! *(?:AND|OR)\b)")
PICTURE = re.compile(r"\[\s*(?:graphic|image|logo|picture|drawing)\b[^\]]{0,30}\]", re.I)
STATES = ["title only", "explicitly omitted", "masked", "picture lost", "present"]


def says_omitted(text):
    """True when the text says that a whole attachment is left out, not that values inside it are hidden."""
    for match in OMITTED.finditer(text):
        sentence = re.split(r"[.\]]", text[max(0, match.start() - 200):match.start()])[-1] + match.group()
        if not NOT_THE_WHOLE.search(sentence):
            return True
    return False


def attachment_state(body):
    joined = " ".join(body)
    words = len(words_of(MARK.sub(" ", joined)))
    # Text of the next clause may follow, so a line made only of marks near the top is enough.
    for index, line in enumerate(body):
        if MARK.search(line) and not re.search(r"[A-Za-z]{2,}", MARK.sub(" ", line)):
            if len(words_of(" ".join(body[:index]))) < 30:
                return "masked"
            break
    if says_omitted(joined) and words < 15:
        return "explicitly omitted"
    if MARK.search(joined) and words < 15:
        return "masked"
    if len(body) <= 1 and words <= TITLE_ONLY_WORDS:
        return "title only"
    return "picture lost" if PICTURE.search(joined) else "present"


def find_attachments(text, headers):
    """(cited, bodies, external): cited (position, name), bodies name -> (position, state, first words)."""
    cited, headings, external = [], [], 0
    for match in ATTACHMENT.finditer(text):
        before = text[max(0, match.start() - 40):match.start()]
        after = text[match.end():match.end() + 80]
        if match.group(2)[0].islower() or (match.group(1).casefold() == "exhibit" and "." in match.group(2)):
            continue  # "schedule a delivery"; "Exhibit 10.8" is the number the filer gave the whole contract
        if (re.search(r"\bRate\s+$|C\.?F\.?R\.?[^;]{0,20}$", before)
                or re.match(r"\s+(?:of|to)\s+(?:the\s+)?[^.;]{0,30}\b(?:Act|Subpart|Code)\b", after)):
            external += 1
            continue
        # OCR prints "C-1" as "C-l"
        name = match.group(1).capitalize() + " " + re.sub("-l$", "-1", match.group(2)).upper()
        line_start = not before.split("\n")[-1].strip()
        spaced = line_start or re.search(r"\s{2,}$|[\]\d.]\s$|\b[A-Z][a-z]+\s$", before)
        titled = re.match(r"\s*(?:$|\n|[-–—:]|\(\[|[A-Z])" if line_start else r"[ \t]*(?:[-–—:]|\(\[|[A-Z])", after)
        if spaced and titled and match.group(1)[0].isupper():
            headings.append((match.start(), match.end(), name))
        else:
            cited.append((match.start(), name))
    bodies = {}
    ends = [start for start, _, _ in headings] + [m.start() for m in AMENDMENT.finditer(text)] + [len(text)]
    for start, end, name in headings:
        stop = min(position for position in ends if position >= end)
        body = [line for _, line in content_lines(text[end:stop], headers)
                if not re.search(r"confidential\s+treatment", line, re.I)]
        state = attachment_state(body)
        # A list of exhibits repeats the heading. Keep the fullest occurrence.
        if name not in bodies or STATES.index(state) > STATES.index(bodies[name][1]):
            bodies[name] = (start, state, " ".join(words_of(" ".join(body))[:12]))
    return cited, bodies, external


def read_document(name, doc):
    """Everything the checks share, computed once."""
    text = visible_text(doc["text"])
    if text.count("\n") != doc["text"].count("\n"):
        raise SystemExit(f"{name}: removing markup changed the line count; line numbers would be wrong")
    headers = repeated_lines(text)
    tops, subs = find_headings(text)
    tops = add_loose_headings(text, tops)
    cited, bodies, external = find_attachments(text, headers)
    return {"name": name, "bytes": doc["row"]["size_bytes"], "text": text, "words": words_of(text),
            "content": content_lines(text, headers), "tops": tops, "subs": subs, "main": main_sequence(tops),
            "citations": find_citations(text), "cited": cited, "bodies": bodies,
            "external_attachments": external}


# 8. C01 empty, C02 length, C03 beginning, C04 ending
def check_empty(doc, context):
    words = len(doc["words"])
    evidence = f"{len(doc['text'])} characters, {words} words, {len(doc['content'])} content lines"
    if not doc["text"].strip():
        kind = "whitespace only" if doc["text"] else "zero characters"
        return result("EMPTY", "confirmed", kind, evidence, reason="There is no text to inspect.")
    if not doc["content"] or not re.search(r"[^\W\d_]", doc["text"]):
        return result("EMPTY", "confirmed", "formatting only", evidence, reason="No line holds readable text.")
    if words < FEW_WORDS:
        return result("REVIEW_REQUIRED", "strong", "almost no text", evidence,
                      reason=f"Under {FEW_WORDS} words cannot hold parties and terms.")
    return result("NO_ISSUES_DETECTED", "none", "readable text present", evidence,
                  reason="Shows only that text exists, not that all of it does.")


def measure(doc):
    text = doc["text"]
    return {"bytes": doc["bytes"], "chars": len(text), "words": len(doc["words"]),
            "sentences": len(re.findall(r"[.!?](?=\s+[\"“(]?[A-Z]|\s*$)", text)),
            "paragraphs": len([p for p in re.split(r"\n\s*\n", text) if p.strip()]),
            "sections": len({number for _, number in doc["tops"]})}


def length_limits(documents):
    """Fences and median per measure from files that have text. Both rules resist the outliers themselves.

    Log scale, because lengths are skewed: on the raw scale the lower fence falls below zero and
    no short file could ever be flagged.
    """
    limits = {}
    sizes = [measure(doc) for doc in documents]
    for key in sizes[0] if sizes else []:
        values = np.log1p([size[key] for size in sizes])
        q1, median, q3 = np.percentile(values, [25, 50, 75])
        limits[key] = (q1 - IQR_FENCE * (q3 - q1), q3 + IQR_FENCE * (q3 - q1), median,
                       np.median(np.abs(values - median)))
    return limits


def check_length(doc, context):
    size = measure(doc)
    flags = []
    for key, count in size.items():
        value = np.log1p(count)
        low, high, median, mad = context["limits"][key]
        rules = []
        if not low <= value <= high:
            rules.append("IQR")
        # 0.6745 makes the MAD comparable with a standard deviation
        if mad and abs(0.6745 * (value - median) / mad) > OUTLIER_MAD_Z:
            rules.append("MAD")
        if rules:
            flags.append(f"{key} {'low' if value < median else 'high'} ({'+'.join(rules)})")
    evidence = ", ".join(f"{key} {value}" for key, value in size.items())
    if flags:
        return result("REVIEW_REQUIRED", "weak", "unusual length: " + "; ".join(flags), evidence,
                      reason="Length differs between contract types, so an outlier is only a prompt to look.")
    return result("NO_ISSUES_DETECTED", "none", "length within both ranges", evidence,
                  reason="A cut document can still have an ordinary length.")


def check_beginning(doc, context):
    line, first = doc["content"][0]
    words = doc["text"].split()
    opening = " ".join(words[:OPENING])
    if "INTERNAL CIRCULAR" in opening:
        return result("NO_ISSUES_DETECTED", "none", "starts with its own heading and subject", "internal circular",
                      [line], "Not an agreement, so no party introduction is expected.")
    signals = []
    if first[0].islower() or first[0] in ",;)":
        signals.append("starts in mid-sentence")
    if not re.search(r"agreement|contract|amendment", " ".join(words[:60]), re.I):
        signals.append("no title in the first 60 words")
    if not re.search(r"\bbetween\b|\bamong\b|\bparty a\b|\bparties\b|hereinafter|certifies", opening, re.I):
        signals.append(f"no party introduction in the first {OPENING} words")
    lowest = min((number for _, number in doc["tops"]), default=1)
    if lowest > 1:
        signals.append(f"first section number is {lowest}")
    evidence = f"{len(signals)} of 4 beginning signals"
    if len(signals) >= 2:
        return result("SUSPECTED_INCOMPLETE", "strong", "; ".join(signals), evidence, [line],
                      "Two independent signals point to missing text before the first line.")
    if signals:
        return result("REVIEW_REQUIRED", "weak", signals[0], evidence, [line], "One signal can be a drafting style.")
    return result("NO_ISSUES_DETECTED", "none", "title, parties and first section are where expected", evidence,
                  [line], "A missing cover page would not be noticed.")


CONNECTOR = re.compile(r"\b(?:and|or|but|the|a|an|of|to|for|with|by|in|that|which|shall|will)$", re.I)


def beyond_last_heading(doc):
    """Own sections cited with a number above the last heading, as (number, line)."""
    if len(doc["main"]) < 5:
        return []
    last = max(number for _, number in doc["tops"])
    beyond = set()
    for citation in doc["citations"]:
        digits = re.match(r"\d+", citation["number"])
        if digits and not citation["external"] and int(digits.group()) > last:
            beyond.add((int(digits.group()), line_at(doc["text"], citation["position"])))
    return sorted(beyond)


def check_ending(doc, context):
    text = doc["text"]
    line, last = doc["content"][-1]
    tail = "\n".join(value for _, value in doc["content"][-15:])
    signed = [line_at(text, m.start()) for m in SIGNATURE.finditer(text)]
    last_attachment, state, _ = max(doc["bodies"].values(), default=(len(text), "", ""))
    in_attachment = last_attachment < len(text)
    signals, lines = [], [line]
    if CONNECTOR.search(last) or re.search(r"[,;:(]$", last):
        signals.append("last line stops on a connector")
    elif re.search(r"[A-Za-z]$", last) and not SIGNATURE.search(tail):
        signals.append("last line has no closing punctuation")
    if not signed:
        signals.append("no execution indicator anywhere")
    beyond = beyond_last_heading(doc)
    if beyond:
        signals.append(f"cites section {beyond[-1][0]}, above the last heading")
        lines += [cited_line for _, cited_line in beyond]
    if state == "title only" or AMENDMENT.search("\n".join(value for _, value in doc["content"][-4:])):
        signals.append("last heading has no text under it")
    # A capitalised last word may be a party name, so it is not written to the report.
    word = re.search(r"\b[a-z]+\W*$", last)
    evidence = (f"last word '{word.group() if word else 'capitalised or a number'}'; last execution line "
                f"{signed[-1] if signed else 'none'}; ends inside an attachment: {'yes' if in_attachment else 'no'}")
    if len(signals) >= 2:
        return result("SUSPECTED_INCOMPLETE", "strong", "; ".join(signals), evidence, lines,
                      "Two independent signals point to missing text at the end.")
    if signals:
        return result("REVIEW_REQUIRED", "weak", signals[0], evidence, lines,
                      "One signal alone is common in tables, lists and unsigned copies.")
    return result("NO_ISSUES_DETECTED", "none", "no ending signal", evidence, lines,
                  "A cut that falls on a full stop would not be noticed.")


# 9. C05 section numbering, C06 cross-references, C07 attachments
def check_numbering(doc, context):
    # A jump in section numbers could be a missing page or a heading the parser missed.
    text, main = doc["text"], doc["main"]
    if len(main) < 3:
        return result("NOT_APPLICABLE", "none", "fewer than three numbered headings", f"{len(main)} found",
                      reason="There is no sequence to test. This is not a pass.")
    in_main = {number for _, number in main}
    known = {number for _, number in doc["tops"]}
    last = main[-1][1]
    missing = [n for n in range(1, last) if n not in known]
    outside = [heading for heading in doc["tops"] if heading not in main]
    disorder = sorted({number for _, number in outside if number < last and number not in in_main})
    counts = Counter((a, b) for _, a, b in doc["subs"])
    repeated = [f"{a}.{b}" for (a, b), count in sorted(counts.items()) if count > 1]
    misplaced, lines = [], []
    for position, a, b in doc["subs"]:
        current = [number for start, number in main if start <= position]
        if current and a != current[-1]:
            misplaced.append(f"{a}.{b}")
            lines.append(line_at(text, position))
    first_attachment = min((start for start, _, _ in doc["bodies"].values()), default=len(text))
    restarts = [position for position, number in outside if number == 1]
    lines += [line_at(text, position) for position in restarts]
    for number in missing + disorder:
        lines += [line_at(text, position) for position, value in main if value == number + 1]
    parts = [f"{len(in_main)} headings, up to {last}"]
    for label, values in (("missing", missing), ("out of order", disorder), ("sub-number repeated", repeated),
                          ("sub-number under another section", misplaced)):
        if values:
            parts.append(f"{label}: {', '.join(map(str, values))}")
    if restarts:
        parts.append(f"restarts at 1: {len(restarts)}, of which in attachments "
                     f"{sum(position > first_attachment for position in restarts)}")
    observation = "; ".join(parts)
    cited = {re.match(r"\w+", c["number"]).group() for c in doc["citations"] if not c["external"]}
    proof = [str(n) for n in missing if str(n) in cited]
    if proof:
        return result("SUSPECTED_INCOMPLETE", "strong", observation, f"missing and cited: {', '.join(proof)}", lines,
                      "The document cites a section number that it does not contain.")
    if missing or disorder or repeated or misplaced:
        return result("REVIEW_REQUIRED", "weak", observation, "no missing number is cited", lines,
                      "Drafting slips and lost layout also break numbering.")
    return result("NO_ISSUES_DETECTED", "none", observation, "sequence is continuous", lines,
                  "Restarts are nested lists or attachments; the last section could still be missing.")


def check_references(doc, context):
    outcome = {"found": [], "parent": [], "missing": []}
    own = [c for c in doc["citations"] if not c["external"]]
    for citation in own:
        outcome[resolve(citation["number"], doc["text"], doc["tops"])].append(citation)
    with_heading = sum(name in doc["bodies"] for _, name in doc["cited"])
    external = len(doc["citations"]) - len(own) + doc["external_attachments"]
    total = len(own) + external + len(doc["cited"])
    missing = outcome["missing"]
    evidence = (f"extracted {total}, resolved {len(outcome['found']) + with_heading}, "
                f"parent section only {len(outcome['parent'])}, external {external}, "
                f"unresolved {len(missing)} section and {len(doc['cited']) - with_heading} attachment")
    if not total:
        return result("NOT_APPLICABLE", "none", "no cross-reference found", evidence,
                      reason="Nothing to resolve. This is not a pass.")
    lines = [line_at(doc["text"], c["position"]) for c in missing]
    names = ", ".join(sorted({c["number"].rstrip(".") for c in missing}))
    if beyond_last_heading(doc):
        return result("SUSPECTED_INCOMPLETE", "strong", f"cites own section beyond the last heading: {names}",
                      evidence, lines, "The citing sentence speaks of a section of this same document.")
    if missing:
        return result("REVIEW_REQUIRED", "weak", f"no heading found for: {names}", evidence, lines,
                      "The heading may use a layout the rule does not know.")
    note = "all own sections resolve"
    if len(doc["cited"]) > with_heading:
        note += "; attachments without a heading are judged in C07"
    return result("NO_ISSUES_DETECTED", "none", note, evidence, lines,
                  "A match shows the heading exists, not that its text is whole.")


def classify_attachment(doc, name, context):
    _, state, title = doc["bodies"].get(name, (0, "", ""))
    same_letter = [body for other, body in doc["bodies"].items() if other != name
                   and other.split()[1] == name.split()[1] and body[1] in ("present", "masked")]
    # A listed title counts as found elsewhere only when that other heading carries the same title.
    if same_letter and (not state or (state == "title only" and title and any(title in body[2] for body in same_letter))):
        return "present under different heading"
    if state:
        return state
    if says_omitted(doc["text"]):
        return "explicitly omitted"
    if re.search(rf"{name}\b[^.]{{0,80}}incorporated (?:herein )?by reference to", doc["text"], re.I):
        return "incorporated by reference"
    for twin in context["twins"].get(doc["name"], []):
        if name in context["documents"][twin]["bodies"]:
            return f"present in another file ({twin})"
    return "suspected missing"


def check_attachments(doc, context):
    # A mention of Exhibit A tells us to look for the exhibit. It doesn't tell us whether the
    # exhibit is here.
    first_line = {}
    places = doc["cited"] + [(position, name) for name, (position, _, _) in doc["bodies"].items()]
    for position, name in sorted(places):
        first_line.setdefault(name, line_at(doc["text"], position))
    if not first_line:
        loose = UNLABELLED.search(doc["text"])
        if loose:
            return result("REVIEW_REQUIRED", "weak", "an unlabelled attachment is mentioned, no heading found",
                          "1 mention", [line_at(doc["text"], loose.start())],
                          "It may be boilerplate for an attachment that was never made.")
        return result("NOT_APPLICABLE", "none", "no attachment of its own is cited",
                      f"{doc['external_attachments']} citations belong to other documents or statutes",
                      reason="Nothing to look for.")
    groups = {}
    for name in sorted(first_line):
        groups.setdefault(classify_attachment(doc, name, context), []).append(name)
    observation = "; ".join(f"{state}: {', '.join(names)}" for state, names in sorted(groups.items()))
    evidence = f"{len(first_line)} attachments, {len(doc['bodies'])} with a heading"
    lines = [first_line[name] for state, names in groups.items() if state != "present" for name in names]
    if "explicitly omitted" in groups:
        return result("SUSPECTED_INCOMPLETE", "strong", observation, evidence, lines,
                      "Proved: a sentence speaks of omitted attachments and no text for these was found. A reader must confirm what it says.")
    if "suspected missing" in groups or "title only" in groups:
        return result("SUSPECTED_INCOMPLETE", "strong", observation, evidence, lines,
                      "Proved: no text for it in this file or a near-copy. Not proved: that it was ever written.")
    if "picture lost" in groups:
        return result("REVIEW_REQUIRED", "strong", observation, evidence, lines,
                      "Proved: the text holds a placeholder where the original had a picture. Not proved: what it showed.")
    return result("NO_ISSUES_DETECTED", "none", observation, evidence, lines,
                  "Headings were found. Masked content is counted in C10; wording was not verified.")


# 10. C08 page continuity
def page_markers(text):
    """Page numbers by style. Styles are kept apart because an export can add a second numbering."""
    lines = [line.strip() for line in text.split("\n")]
    styles = {"page x of y": [], "number on its own line": [], "number at the end of a line": []}
    for index, line in enumerate(lines):
        full = re.search(r"\bpage (\d+) of (\d+)$", line, re.I)
        alone = re.fullmatch(r"-?\s*(\d{1,2})\s*-?", line)
        tail = re.search(r"\s(\d{1,2})$", line)
        following = lines[index + 1:index + 5]
        filled = [later for later in following if later]
        # A number inside running text counts only where the page visibly ends.
        page_ends = (len(following) == 4 and not filled) or bool(filled and filled[0].startswith("Source:"))
        if full:
            styles["page x of y"].append((index + 1, int(full.group(1)), int(full.group(2))))
        elif alone:
            styles["number on its own line"].append((index + 1, int(alone.group(1)), 0))
        elif tail and page_ends:
            styles["number at the end of a line"].append((index + 1, int(tail.group(1)), 0))
    return {style: found for style, found in styles.items() if len(found) >= 2}


def page_runs(markers):
    """(problems, lines, notes). A filer often stamps its own numbers next to the contract's, so two runs may
    alternate; that is a note. A run that starts again after the first one ended is a problem."""
    runs, problems, lines, notes = [], [], [], []
    for line, number, _ in markers:
        following = [run for run in runs if run[-1][1] + 1 == number]
        if following:
            following[0].append((line, number))
        elif runs and number > max(run[-1][1] for run in runs) + 1:
            longest = max(runs, key=lambda run: run[-1][1])
            problems.append(f"gap {longest[-1][1]} to {number}")
            lines.append(line)
            longest.append((line, number))
        else:
            runs.append([(line, number)])
    for run in runs[1:]:
        if run[0][0] > runs[0][-1][0]:
            problems.append(f"restart at {run[0][1]} after {runs[0][-1][1]}")
            lines.append(run[0][0])
        else:
            notes.append(f"second numbering alongside, {run[0][1]} to {run[-1][1]}")
    return problems, lines, notes


def check_pages(doc, context):
    styles = page_markers(doc["text"])
    if not styles:
        return result("NOT_APPLICABLE", "none", "no page markers", "0 usable markers",
                      reason="Page continuity cannot be tested. This is not a pass.")
    parts, evidence, lines, strength = [], [], [], "none"
    for style, markers in styles.items():
        problems, problem_lines, notes = page_runs(markers)
        lines += problem_lines
        total = max(number for _, _, number in markers)
        first, last = markers[0][1], markers[-1][1]
        if total and (first != 1 or last != total or len({number for _, _, number in markers}) > 1):
            problems.append("pages do not run from 1 to the stated total")
            lines.append(markers[-1][0])
        if problems and strength != "strong":
            strength = "strong" if total else "weak"
        parts.append(f"{style}: " + (", ".join(problems + notes) or "continuous"))
        evidence.append(f"{len(markers)} markers, first {first}, last {last}" + (f", total {total}" if total else ""))
        steps = {b[0] - a[0] for a, b in zip(markers, markers[1:-1])}
        if total and len(markers) > 4 and len(steps) == 1 and min(steps) > 20:
            evidence.append(f"spaced exactly {steps.pop()} lines apart, which suggests an export stamp")
    if strength != "none":
        return result("REVIEW_REQUIRED", strength, "; ".join(parts), "; ".join(evidence), lines,
                      "A number printed inside a line is easily missed, so the gap may be in the rule, not the text.")
    return result("NO_ISSUES_DETECTED", "none", "; ".join(parts), "; ".join(evidence), lines,
                  "Numbered pages are in order; unnumbered pages stay invisible.")


# 11. C09 several instruments in one file, C10 redactions
EXECUTION = re.compile(r"/s/|\bBY\s*:|IN WITNESS WHEREOF", re.I)
OPENS = re.compile(r"\bTHIS\s+(?:[A-Z][A-Z&,\-]*\s+){0,8}(?:AGREEMENT|AMENDMENT)\b"
                   r"(?=[^.]{0,200}?\b(?:made|entered|dated|effective|between)\b)|\bThis (?:First|Second|Third) Amendment\b")
LATER_TITLE = re.compile(r"\b(?:AGREEMENT|AMENDMENT|ASSIGNMENT|BID)\b")
EARLIER_WORDING = re.compile(r"(?:previously read|was required to):\s*(.*?)(?=\n[^\n]*\bnow (?:reads?|required))",
                             re.I | re.S)


def one_per_block(positions):
    """Keep a position only when it lies far after the one before it."""
    kept = []
    for index, position in enumerate(positions):
        if index == 0 or position - positions[index - 1] > FAR_APART:
            kept.append(position)
    return kept


def compare_earlier_wording(text):
    """Compare what an amendment says a clause 'previously read' with the text before the amendment.

    An exact match shows this clause was not changed in between. A difference shows an unrecorded
    change, a retyping slip or a different mask; it cannot say which.
    """
    amendment = AMENDMENT.search(text)
    if not amendment:
        return []
    parent = [(m.group(), m.start()) for m in re.finditer(r"\w+", text[:amendment.start()].casefold())]
    parent_words = [word for word, _ in parent]
    rows = []
    for match in EARLIER_WORDING.finditer(text, amendment.start()):
        quote = re.sub(r"(?m)^Source:.*$", "", match.group(1)).strip()
        quote = quote[:quote.rfind('"') + 1] or quote  # drops a page number after the closing quote
        words = words_of(MARK.sub(" ", quote))
        row = {"line": line_at(text, match.start(1)), "words": len(words), "parent_line": 0, "verdict": "masked",
               "quoted_only": [], "parent_only": []}
        rows.append(row)
        if len(words) < 5:
            continue
        block = SequenceMatcher(None, parent_words, words, autojunk=False).find_longest_match()
        start = max(0, block.a - block.b)
        window = parent_words[start:start + len(words)]
        changes = SequenceMatcher(None, window, words, autojunk=False).get_opcodes()
        if changes[-1][0] == "delete":
            changes.pop()  # the window ran past the end of the quote
        for kind, a, b, c, d in changes:
            if kind != "equal":
                row["parent_only"] += window[a:b]
                row["quoted_only"] += words[c:d]
        share = 1 - len(row["quoted_only"]) / len(words)
        row["parent_line"] = line_at(text, parent[start][1])
        row["verdict"] = "exact" if not row["quoted_only"] + row["parent_only"] else "near" if share >= NEAR_MATCH else "no match"
    return rows


def check_instruments(doc, context):
    text = doc["text"]
    signs = one_per_block([m.start() for m in EXECUTION.finditer(text)])
    openings = one_per_block([m.start() for m in OPENS.finditer(text)])
    amendments = [m.start() for m in AMENDMENT.finditer(text)]
    titles = []
    raw = [""] + text.split("\n") + [""]
    for line, value in doc["content"]:
        if raw[line - 1].strip() or raw[line + 1].strip():
            continue  # wrapped capitals inside a paragraph are not a title
        late = line > 0.15 * doc["content"][-1][0] + doc["content"][0][0]
        if (late and value.isupper() and 2 <= len(value.split()) <= 15 and LATER_TITLE.search(value)
                and not re.search(rf"^{KIND}|^SIGNATURE PAGE|^\d|ARTICLE", value, re.I) and value[-1] not in ".;,"):
            titles.append(line)
    dated = [m.group() for m in DATE_IN_TEXT.finditer(text)
             if re.search(r"effective|dated|made|entered", text[max(0, m.start() - 60):m.start()], re.I)]
    restarts = sum(a > 3 and b == 1 for (_, a), (_, b) in zip(doc["tops"], doc["tops"][1:]))
    signals, lines = [], list(titles)
    for label, found, enough in (("amendment title", amendments, 1), ("second opening", openings, 2),
                                 ("separate execution block", signs, 2)):
        if len(found) >= enough:
            signals.append(label)
            lines += [line_at(text, position) for position in found]
    if titles:
        signals.append("later instrument title")
    evidence = (f"execution blocks {len(signs)}, openings {len(openings)}, amendment titles {len(amendments)}, "
                f"later titles {len(titles)}, numbering restarts {restarts}, "
                f"stated dates {len(dates_in(' | '.join(dated))[0])}; change of parties not tested")
    verdicts = Counter(row["verdict"] for row in compare_earlier_wording(text))
    if verdicts:
        evidence += "; quoted earlier wording against the parent: " + ", ".join(
            f"{verdict} {count}" for verdict, count in sorted(verdicts.items()))
    if len(signals) >= 2:
        return result("REVIEW_REQUIRED", "strong", "; ".join(signals), evidence, lines,
                      "Two independent signals suggest more than one instrument in the file.")
    if signals:
        return result("REVIEW_REQUIRED", "weak", signals[0], evidence, lines,
                      "A signed attachment or a page heading gives the same single signal.")
    return result("NO_ISSUES_DETECTED", "none", "reads as one instrument", evidence,
                  reason="Instruments that share one style and one signature page would not be noticed.")


CLAUSE_START = re.compile(r"\n\s*\n|(?<=\s)(?=\([a-z]{1,4}\)\s)|(?<=[\s.])(?=\d{1,2}\.\d{0,2}\s)")
NOTICE = re.compile(r"(?is)\b(?:omitted|redacted|excluded)\b.{0,250}?(?:exchange\s+commission|publicly\s+disclosed|confidential)"
                    r"|confidential\s+treatment.{0,200}?\b(?:omitted|requested)")
LEGEND = re.compile(r"omitted|excluded|redacted|confidential\s+treatment", re.I)


def is_decoration(text, mark):
    """Bare asterisks that touch a word are ornament, as in *****SIGNATURE PAGE FOLLOWS***."""
    touching = text[max(0, mark.start() - 1):mark.start()] + text[mark.end():mark.end() + 1]
    return mark.group()[0] == "*" and bool(re.search(r"[A-Za-z]", touching))


def check_redactions(doc, context):
    # A hidden price and a missing schedule leave different gaps. Keep the visible clause around a
    # masked amount.
    text = doc["text"]
    cuts = [0] + [m.start() for m in CLAUSE_START.finditer(text)] + [len(text)]
    whole, partial, legend, lines = 0, 0, 0, []
    for start, stop in zip(cuts, cuts[1:]):
        marks = [m for m in MARK.finditer(text, start, stop) if not is_decoration(text, m)]
        if not marks:
            continue
        piece = text[start:stop]
        around = text[max(start, marks[0].start() - 60):min(stop, marks[0].end() + 130)]
        if len(marks) == 1 and LEGEND.search(around):
            legend += 1  # the note that explains the notation is not itself a masked value
            continue
        left = " ".join(line for line in MARK.sub(" ", piece).split("\n") if not FURNITURE.match(line.strip()))
        left = re.sub(r"^\s*(?:\([a-z]+\)|\d+\.\d*)", " ", left)
        lines += [line_at(text, m.start()) for m in marks]
        if len(re.findall(r"[^\W\d_]{2,}", left)) <= WHOLE_CLAUSE_WORDS:
            whole += len(marks)
        else:
            partial += len(marks)
    if not whole + partial:
        return result("NO_ISSUES_DETECTED", "none", "no redaction mark", f"{legend} legend marks",
                      reason="Text removed without a mark cannot be seen.")
    observation = (f"{whole + partial} marks: {partial} inside a readable clause, "
                   f"{whole} covering a whole clause or table cell")
    masked = sorted(name for name, (_, state, _) in doc["bodies"].items() if state == "masked")
    if masked:
        observation += f"; attachments masked: {', '.join(masked)}"
    return result("REVIEW_REQUIRED", "confirmed", observation, f"{legend} further marks explain the notation; a notice in words: {'yes' if NOTICE.search(text) else 'no'}", lines,
                  "Values are withheld in this copy. The clause exists, but this file cannot answer what it says.")


# 12. Run the checks and combine them
CHECKS = [
    ("C01", "Empty content", check_empty, "Find files with no meaningful text.",
     "Tests presence of text only."),
    ("C02", "Abnormal length", check_length, "Find files far shorter or longer than the rest.",
     f"Log scale. IQR fence {IQR_FENCE} is Tukey's convention, MAD score {OUTLIER_MAD_Z} the Iglewicz-Hoaglin one. Both assume "
     "one population; contract types differ, so flags are prompts only."),
    ("C03", "Missing beginning", check_beginning, "Find files that start after their real start.",
     "Assumes English agreement openings."),
    ("C04", "Missing ending", check_ending, "Find files that stop before their real end.",
     "Blind to a cut that falls on a full stop."),
    ("C05", "Section numbering", check_numbering, "Find section numbers skipped, repeated or restarted.",
     "Numbering can be lost in conversion while the text is whole."),
    ("C06", "Cross-references", check_references, "Find own sections that are cited but not present.",
     "A resolved reference shows the heading exists, not that the section is whole."),
    ("C07", "Attachments", check_attachments, "Find exhibits and schedules that are cited but not present.",
     "Shows that an attachment is not in this pack, not that it was ever written."),
    ("C08", "Page continuity", check_pages, "Find skipped, repeated or restarted page numbers.",
     "Evenly spaced 'page x of y' lines describe the export, not the signed paper."),
    ("C09", "Multiple instruments", check_instruments, "Find files that hold more than one legal instrument.",
     "Does not compare party names between instruments."),
    ("C10", "Redactions", check_redactions, "Count text that was withheld.",
     "The number of marks is counted. The split between whole clauses and single values is an estimate."),
]


def overall(rows):
    """One status per file, by the first rule that applies.

    1. EMPTY or UNKNOWN in C01: nothing else could be tested.
    2. CONFIRMED_INCOMPLETE in any check: a reader found that the file itself proves text is absent. No rule gives this.
    3. SUSPECTED_INCOMPLETE in any check with strong or confirmed evidence.
    4. REVIEW_REQUIRED in any check with strong or confirmed evidence.
    5. Otherwise NO_ISSUES_DETECTED. Weak signals stay in their own rows and are listed as evidence here.
    CONFIRMED_COMPLETE is never given: it would need the signed original from the client.
    """
    status, deciding = "NO_ISSUES_DETECTED", []
    if rows[0]["status"] in ("EMPTY", "UNKNOWN"):
        status, deciding = rows[0]["status"], rows[:1]
    else:
        for candidate in ("CONFIRMED_INCOMPLETE", "SUSPECTED_INCOMPLETE", "REVIEW_REQUIRED"):
            hits = [row for row in rows if row["status"] == candidate
                    and row["evidence_strength"] in ("strong", "confirmed")]
            if hits:
                status, deciding = candidate, hits
                break
    strengths = [row["evidence_strength"] for row in deciding]
    ways = [row["verification"] for row in deciding]
    weak = [row["check_id"] for row in rows if row["evidence_strength"] == "weak"]
    row = result(status, "confirmed" if "confirmed" in strengths else strengths[0] if strengths else "none",
                 "decided by " + (", ".join(r["check_id"] for r in deciding) or "no check"),
                 "weak signals that did not decide: " + (", ".join(weak) or "none"),
                 reason="First matching rule in overall(); the check rows hold the evidence.",
                 verification=READ if READ in ways else ways[0] if ways else RULE)
    row.update(check_id="OVERALL", check_name="Overall",
               evidence_to_request="; ".join(r["evidence_to_request"] for r in rows if r["status"] not in CLEAN
                                             and r["evidence_strength"] in ("strong", "confirmed")))
    return row


def apply_reading(row, name, sha):
    """Put a reading in place of the rule status. rule_status keeps what the rule said."""
    row["rule_status"], row["owner_position"] = row["status"], ""
    reading = READINGS.get((name, row["check_id"]))
    if not reading:
        return
    if reading["sha256"] != sha:
        print(f"  NOTICE: {name} changed since it was read; the reading for {row['check_id']} is ignored")
        return
    row.update(status=reading["status"], evidence_strength=reading["evidence_strength"], line_numbers=reading["line_numbers"],
               reason=reading["reason"], verification=READ, owner_position=reading["owner_position"])


def inspect_all(sources):
    """One row per document per check, plus OVERALL."""
    documents = {name: read_document(name, doc) for name, doc in sources.items() if doc["text"] is not None}
    filled = [doc for doc in documents.values() if doc["content"]]
    sequences = {doc["name"]: shingles(doc["text"]) for doc in filled}
    twins = {}
    for a, left in sequences.items():
        twins[a] = [b for b, right in sequences.items() if a != b and left and right
                    and len(left & right) / min(len(left), len(right)) >= DUPLICATE_CONTAINMENT]
    context = {"documents": documents, "limits": length_limits(filled), "twins": twins}
    report = []
    for name, source in sources.items():
        rows, rule_strengths = [], []
        for check_id, title, check, _, _ in CHECKS:
            if name not in documents:
                row = result("UNKNOWN", "none", "text could not be decoded", "no text",
                             reason="Not the same as empty.", verification="not possible")
            elif check_id != "C01" and not documents[name]["content"]:
                row = result("NOT_APPLICABLE", "none", "no text to test", "see C01", reason="The file is empty.")
            else:
                row = check(documents[name], context)
            row.update(check_id=check_id, check_name=title)
            rule_strengths.append(row["evidence_strength"])
            apply_reading(row, name, source["row"]["sha256"])
            row["evidence_to_request"] = "" if row["status"] in CLEAN else REQUESTS[check_id]
            rows.append(row)
        rule_rows = [{**row, "status": row["rule_status"], "evidence_strength": strength, "verification": RULE}
                     for row, strength in zip(rows, rule_strengths)]
        final = overall(rows)
        final["rule_status"] = overall(rule_rows)["status"]
        accepted = [row["owner_position"] for row in rows if row["owner_position"].startswith("classification accepted")
                    and row["check_id"] in final["observation"]]
        final["owner_position"] = accepted[0] if accepted else "" if final["status"] in CLEAN + ("EMPTY",) else "pending review"
        rows.append(final)
        report += [{"file": name, **row} for row in rows]
    return report


# 13. Print and plot
def print_check(rows, check_id, title, objective, limits):
    section(check_id, title.upper(), objective)
    chosen = [row for row in rows if row["check_id"] == check_id]
    total = len(chosen)
    show("Documents inspected", f"{sum(row['status'] != 'UNKNOWN' for row in chosen)}/{total}")
    for status in STATUSES:
        hits = [row for row in chosen if row["status"] == status]
        if hits and status in CLEAN:
            show(status, f"{len(hits)}/{total}")
        elif hits:
            affected(status, [row["file"] for row in hits], total)
    flagged = [row for row in chosen if row["status"] not in CLEAN]
    weak = [row for row in flagged if row["evidence_strength"] == "weak"]
    affected("Affected, any strength", [row["file"] for row in flagged], total)
    for row in flagged:
        show(f"{row['file']} ({row['evidence_strength']})",
             f"{row['observation'][:200]} [lines {row['line_numbers'][:50] or '-'}]")
    print(f"Interpretation: {len(weak)} of {len(flagged)} flagged files rest on a weak signal and do not count "
          f"towards OVERALL.\nLimits: {limits}")
    show("Report", f"results/{REPORT}")


def print_earlier_wording(sources):
    print("\nEarlier wording quoted by an amendment, compared with the parent text in the same file:")
    for name, doc in sources.items():
        for row in compare_earlier_wording(visible_text(doc["text"] or "")):
            show(f"{name} line {row['line']}", f"{row['verdict']}, {row['words']} words, parent line "
                 f"{row['parent_line'] or 'not comparable'}, only in quote {row['quoted_only']}, "
                 f"only in parent {row['parent_only']}")
    print("Limits: an exact match clears only that clause. A difference may be a change, a slip or a mask. "
          "Words under a mask cannot be compared.")


COLOURS = {"CONFIRMED_COMPLETE": "#2E7D5B", "NO_ISSUES_DETECTED": "#245B80", "REVIEW_REQUIRED": "#E0A030",
           "SUSPECTED_INCOMPLETE": "#C8602B", "CONFIRMED_INCOMPLETE": "#7A2418", "EMPTY": "#222222",
           "UNKNOWN": "#757575", "NOT_APPLICABLE": "#D5D5D5"}


def plot_status(rows):
    checks = [(check_id, title) for check_id, title, _, _, _ in CHECKS] + [("OVERALL", "")]
    total = len({row["file"] for row in rows})
    fig, ax = plt.subplots(figsize=(11, 6.5))
    if not total:
        ax.set_axis_off()
        ax.text(0.5, 0.5, "No documents were inspected.", ha="center")
        save_plot(CHART)
        return
    labels = [f"{check_id}  {title}".strip() for check_id, title in checks]
    left = np.zeros(len(checks))
    for status in STATUSES:
        counts = np.array([sum(r["check_id"] == c and r["status"] == status for r in rows) for c, _ in checks])
        if not counts.any():
            continue
        bars = ax.barh(labels, counts, left=left, color=COLOURS[status], edgecolor="white",
                       label=status.replace("_", " ").capitalize())
        ax.bar_label(bars, labels=[str(n) if n else "" for n in counts], label_type="center", fontsize=9,
                     color="black" if status in ("REVIEW_REQUIRED", "NOT_APPLICABLE") else "white")
        left += counts
    ax.invert_yaxis()
    ax.set_xlim(0, total)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel(f"Candidate files (n = {total})")
    fig.suptitle("Completeness checks by status: review signals, not decisions", weight="bold")
    ax.legend(ncol=4, loc="lower center", bbox_to_anchor=(0.45, 1.0), frameon=False, fontsize=9)
    save_plot(CHART)


def main():
    # A failed run must not leave the previous run's report looking current.
    (RESULTS / REPORT).unlink(missing_ok=True)
    (PLOTS / CHART).unlink(missing_ok=True)
    before = hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()
    READINGS.update(load_readings())
    sources, tables = load_sources()[:2]
    if stale := sorted({name for (name, _), row in READINGS.items() if name not in sources or sources[name]["row"]["sha256"] != row["sha256"]}):
        raise SystemExit(f"Changed or missing since they were read, so read them again: {' '.join(stale)}")
    rows = inspect_all(sources)
    assert len(rows) == len(sources) * (len(CHECKS) + 1)
    PLOTS.mkdir(parents=True, exist_ok=True)
    save(REPORT, rows, FIELDS)
    for check_id, title, _, objective, limits in CHECKS:
        print_check(rows, check_id, title, objective, limits)
        if check_id == "C09":
            print_earlier_wording(sources)
    section("OVERALL", "ONE STATUS PER FILE", "Decide what a person should read first.")
    print(overall.__doc__)
    groups = agreement_groups({name: doc["text"] for name, doc in sources.items()})
    show("Candidate files / distinct agreement groups", f"{len(sources)} / {count_agreements(sources, groups)}")
    final = [row for row in rows if row["check_id"] == "OVERALL"]
    for status in STATUSES:
        names = [row["file"] for row in final if row["status"] == status]
        affected(status, names, len(sources))
        if names:
            show("  agreement groups / files by rules alone",
                 f"{count_agreements(names, groups)} / {sum(row['rule_status'] == status for row in final)}")
    plot_status(rows)
    check_no_leak(tables)
    if hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest() != before:
        raise SystemExit("Source ZIP changed during the run")
    show("Report", f"results/{REPORT}, results/plots/{CHART}")


if __name__ == "__main__":
    main()
