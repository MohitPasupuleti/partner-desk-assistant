"""Metadata, date-role and ledger inspection. Run: python src/inspect_metadata.py

Extends inspect_logical.py. Nothing is cleaned, filled in or decided.
Register and ledger VALUES are never printed or written, only counts, classes and line numbers.
A ledger entry records a payment. It never proves what an agreement obliges anyone to pay.
Only the supplied handover is used as evidence. "confirmed" means confirmed in the supplied text.
"""

# 1. Import libraries
import contextlib
import io
import re
from collections import Counter, defaultdict
from datetime import timedelta
from difflib import SequenceMatcher
from statistics import median

import matplotlib.pyplot as plt
import seaborn as sns

from inspect_agreements import agreement_groups, count_agreements, reconcile, save
from inspect_identity import find_embedded
from inspect_logical import (DATE_IN_TEXT, FY_END, FY_START, LAW_OF, LAW_WINDOW, OPENING_WORDS, PLOTS, RESULTS,
                             SPELLING_REVIEW, check_no_leak, inspect_consistency, load_sources, match_date, normal_ref, parse_date,
                             party_text_words, phrase_at, read_mention, save_plot, section, show, visible_text)

# 2. Configuration
REPORTS = ["results/date_roles.csv", "results/register_consistency.csv", "results/cross_dataset_inspection.csv",
           "results/plots/date_roles.png", "results/plots/register_verdicts.png"]
LATE_SIGNING_DAYS = 30      # a signature this long after the effective date is worth reading
RUPEES_IN_LAKH = 100_000
MAGNITUDE_FACTOR = 20       # review an amount 20 times above or below the median of its agreement
MIN_OTHER_AMOUNTS = 3       # a median of fewer amounts says nothing
ROLES = ["agreement_date", "execution_date", "effective_date", "commencement_date", "expiry_date",
         "renewal_date", "amendment_date", "notice_deadline", "filing_or_source", "other_reference", "unassigned"]
CONTRACTUAL = ROLES[:8]
START_ROLES = ("agreement_date", "effective_date", "commencement_date")
checks = []


def record(check_id, dataset, check, examined, places, classification, interpretation, limitation, action, by_file=None):
    """One line on the terminal and one row in the report. Places are line numbers or file:line.

    by_file is agreement_groups(). With it the row counts files, and next to them distinct agreement groups,
    because a copy or a draft is a second file but not a second agreement.
    """
    names = {place.split(":")[0] for place in places} if by_file is not None else places
    affected = len(names)
    percent = round(100 * affected / examined, 1) if examined else 0
    where = " ".join(map(str, places))
    agreements = count_agreements(names, by_file) if by_file else ""
    note = f", {agreements} of {count_agreements(by_file, by_file)} agreement groups" if by_file else ""
    show(f"{check_id} {check}", f"{affected}/{examined} ({percent}%){note} [{classification}] {where}".rstrip())
    checks.append({"check_id": check_id, "dataset": dataset, "check": check, "rows_examined": examined,
                   "rows_affected": affected, "percent": percent, "agreement_groups_affected": agreements, "classification": classification,
                   "line_numbers": where, "interpretation": interpretation, "limitation": limitation,
                   "next_action": action})


# 3. Dates are found by DATE_IN_TEXT and read by read_mention, both shared with inspect_logical.py.


# 4. Date roles. The first rule whose words stand directly before the date wins, so order matters.
THIS = r"\bthis\b.{0,90}\b(?:agreement|promotion)\b"
RULES = [
    ("filing_or_source", "strong", r"source:.{0,100},\s*[\w\-/]+,\s*$"),
    ("filing_or_source", "strong", r"\brev\.\s*\w*\s*$"),
    ("amendment_date", "strong", r"\bthis\s+(?:\w+\s+)?amendment\b.{0,220}\beffective\s+(?:as\s+of|from|on)\s*$"),
    ("agreement_date", "strong", r"\bamends\s+that\s+certain\b.{0,120}\bdated\s*$"),
    ("effective_date", "strong", r"\beffective\s+date:\s*$"),
    ("effective_date", "strong", THIS + r".{0,60}\beffective\s*(?:as\s+of|from|on)?\s*(?:the)?\s*_?$"),
    ("execution_date", "strong", r"\bcaused\s+this\b.{0,60}\bexecuted\b.{0,120}\bas\s+of\s*$"),
    ("execution_date", "strong", THIS + r".{0,40}\bis\s+executed\s+(?:on|as\s+of|this)\s*(?:the)?\s*$"),
    ("agreement_date", "strong", THIS + r".{0,60}\b(?:made|entered|dated)\b[\w ,]{0,40}$"),
    ("commencement_date", "strong", r"\bcommencement\s+date:?\s*$"),
    ("expiry_date", "strong", r"\b(?:termination|expiration)\s+date\b[\w ]{0,30}:?\s*$"),
    ("renewal_date", "strong", r"\b(?:renewed|extended)\s+(?:to|until|through)\s*$"),
    ("notice_deadline", "strong", r"\bnotice\b.{0,60}\b(?:on\s+or\s+before|no\s+later\s+than|prior\s+to|by)\s*$"),
    ("notice_deadline", "strong", r"\bacceptance\s+or\s+rejection\b.{0,40}\b(?:no\s+later\s+than|by)\s*$"),
    ("commencement_date", "strong", r"\b(?:term|this\s+agreement|this\s+promotion)\b.{0,140}\b(?:commence|begin)\s+(?:up)?on\s*$"),
    ("commencement_date", "weak", r"\bterm\b.{0,140}\bcommence\s+on\s+the\s+[\w ]{0,30}\bdate\s+of\s*$"),
    ("expiry_date", "strong", r"\b(?:term|this\s+agreement|this\s+promotion|amendment)\b.{0,220}\b(?:shall|will)\b.{0,70}"
                              r"\b(?:terminate|expire|conclude|end|continue|extend)\b(?:[\w ,]{0,40}\b(?:on|through|until)"
                              r"|\s+until\s+the\s+earlier\s+of\s*\(i\))?\s*$"),
    ("expiry_date", "weak", r"\bperiod:\s*@@\s+through\s*$"),
    ("commencement_date", "weak", r"\bdistribution\s+period:\s*$"),
    ("other_reference", "strong", r"\bdated(?:\s+as\s+of)?[\s,]*(?:@@[\s,]*(?:and)?[\s,]*)*$"),
    ("other_reference", "weak", r"\b(?:on\s+or\s+(?:before|after|about)|(?:later|earlier)\s+than|by|prior\s+to|until|commencing"
                                r"|beginning(?:\s+in)?|ending|from|through|due\s+on|as\s+of|5:00PM|\(date\))\s*$"),
]
TITLE_PAGE_WORDS = 120  # a cover page says "Dated: ..." with a colon, or starts with it
TITLE_PAGE = re.compile(r"(?i)\bdated:\s*$|^\W*(?:exhibit\s+\S+\s+)?dated\s*$")
OWN_ATTACHMENT = re.compile(r"(?:SCHEDULE|EXHIBIT|APPENDIX|TO)\b.{0,20}\b(?:CO-BRANDING|SERVICE) AGREEMENT\b.{0,60}\bDATED\s*$")
SIGNED = re.compile(r"(?i)(?:\bdate:?|\bdated:)\s*$")
SIGNATURE_WORDS = re.compile(r"(?i)\bby:|/s/|\btitle:|\bseal\b|\bsign\w*\b|set forth below|_{5,}|-{10,}")
BARE_SIGNATURE = re.compile(r"(?i)(?:\bper:|\(title\)|-{10,}|_{10,})[a-z .,()\-_*@]{0,80}$")


def assign_role(before, after, words_before=OPENING_WORDS):
    """Return (role, strength, second role). A date without trigger words stays unassigned."""
    second = ""
    if re.match(r"(?i)[\s,\"“(]*(?:the\s+|hereinafter\s+)?[\"“]\s*effective\s+date", after):
        second = "effective_date"
    if words_before < TITLE_PAGE_WORDS and TITLE_PAGE.search(before):
        return "agreement_date", "weak", second
    for role, strength, pattern in RULES:
        if match := re.search(pattern, before, re.I):
            if role == "other_reference" and OWN_ATTACHMENT.search(before):
                return "agreement_date", "weak", second  # an attachment heading that names its own agreement
            if role == "other_reference" and re.match(r"(?i).{0,70}\b(?:renew|terminate this agreement)", after) \
                    and re.search(r"(?i)prior\s+to\s*$", before):
                return "notice_deadline", "strong", second
            if role == "effective_date" and re.search(r"(?i)\b(?:made|entered)\b", match[0]) or role == "execution_date" \
                    and re.search(r"(?i)is\s+executed", match[0]):
                second = "agreement_date"
            return role, strength, second
    if SIGNED.search(before):
        near = before[-250:] + after
        return "execution_date", "strong" if SIGNATURE_WORDS.search(near) else "weak", second
    if re.match(r"\W*/s/", after):
        return "execution_date", "strong", second
    if BARE_SIGNATURE.search(before):
        return "execution_date", "weak", second
    if second:
        return second, "strong", ""
    return "unassigned", "none", ""


TRIGGER_WORDS = set("""a after agreement agreements amendment and as at before begin beginning by caused certain commence
    commencement commencing conclude continue date dated dates day distribution duly each earlier effective end ending
    entered executed expiration expire extend extended first from hereinafter in into is later made no notice of on or
    period prior rejection acceptance rev second shall signature source term terminate termination than that the this
    through title to until will with written""".split())


def safe_context(before, after):
    """Trigger words only. Any other word may be part of a name, so it becomes [name] or a gap."""
    def reduce(words):
        kept = []
        for word in words:
            bare = word.strip(".,:;()\"“”'’_-").casefold()
            if bare in TRIGGER_WORDS or word == "@@":
                kept.append(word.strip("\"“”,;_").replace("@@", "<date>"))
            else:
                mark = "[name]" if re.search(r"[A-Z]", word) else ".."
                if not kept or kept[-1] != mark:
                    kept.append(mark)
        return " ".join(kept)
    return f"{reduce(before.split()[-9:])} <date> {reduce(after.split()[:4])}".strip()


def find_date_roles(documents):
    # The same date can appear in the opening and by a signature. Keep the nearby wording and the
    # line for each occurrence.
    rows = []
    for name, doc in documents.items():
        text = visible_text(doc["text"] or "")
        # Same boundaries as document_relationships.csv, so both reports agree on where an instrument starts.
        later = [(item["line"], "amendment" if item["kind"] == "amendment" else "later instrument")
                 for item in find_embedded(doc["text"] or "")]
        for match in DATE_IN_TEXT.finditer(text):
            before = " ".join(DATE_IN_TEXT.sub(" @@ ", text[max(0, match.start() - 420):match.start()]).split()) + " "
            after = " ".join(text[match.end():match.end() + 130].split())
            role, strength, second = assign_role(before, after, len(text[:match.start()].split()))
            readings = read_mention(match[0])[1]
            line = text[:match.start()].count("\n") + 1
            started = [kind for start, kind in later if start <= line]
            rows.append({"file": name, "line_number": line, "instrument": started[-1] if started else "main",
                         "date": " or ".join(map(str, readings)) or "invalid", "readings": len(readings),
                         "role": role, "second_role": second if second != role else "",
                         "role_evidence": safe_context(before, after), "evidence_strength": strength})
    return rows


def dates_of(rows, role, instrument=None, strength=None):
    """[(earliest reading, latest reading, line)] of one role. The second role counts as well."""
    found = []
    for row in rows:
        if role not in (row["role"], row["second_role"]) or not row["readings"]:
            continue
        if (instrument and row["instrument"] != instrument) or (strength and row["evidence_strength"] != strength):
            continue
        readings = row["date"].split(" or ")
        found.append((parse_date(readings[0])[1][0], parse_date(readings[-1])[1][0], row["line_number"]))
    return found


def inspect_date_roles(roles):
    section("L2.20", "DATE ROLES IN AGREEMENTS",
            "A date in a file is not a deadline until the words beside it say what it is.")
    counts = Counter((row["role"], row["evidence_strength"]) for row in roles)
    for role in ROLES:
        parts = [f"{strength} {counts[role, strength]}" for strength in ("strong", "weak", "none") if counts[role, strength]]
        show(role, f"{sum(row['role'] == role for row in roles)} ({', '.join(parts) or 'none'})")
    show("Dates that also define the Effective Date or the agreement date", sum(bool(row["second_role"]) for row in roles))
    place = lambda row: f"{row['file']}:{row['line_number']}"
    contractual = [row for row in roles if row["role"] in CONTRACTUAL]
    record("L2.20.a", "contracts", "date without trigger words, role unassigned", len(roles),
           [place(r) for r in roles if r["role"] == "unassigned"], "unknown", "Role needs reading", "Pattern based", "Read the lines; client explains table and form dates")
    record("L2.20.b", "contracts", "invalid calendar date", len(roles),
           [place(r) for r in roles if not r["readings"]], "confirmed", "Not a calendar date", "Only recognised spellings are tested",
           "Client supplies the signed original")
    record("L2.20.c", "contracts", "contractual date with two day/month readings", len(contractual),
           [place(r) for r in contractual if r["readings"] == 2], "unknown", "Day and month order is not stated beside the date",
           "Another date in the file may settle it", "Client states the day/month order used")
    print("Report: results/date_roles.csv")


# 5. Chronology inside each agreement
NUMBER = r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|twelve|eighteen|twenty[- ]four|thirty[- ]six)"
RELATIVE_TERM = re.compile(
    rf"(?i)(?:\bterm\b|\bthis\s+agreement\s+(?:shall|will)|\bin\s+(?:full\s+)?(?:force|effect)\b)[^.;]{{0,170}}?"
    rf"(?:\bfor|\buntil|\bbe|\bof|\bis|\binitial)\s+(?:an?\s+)?(?:initial\s+)?(?:period\s+of\s+|term\s+of\s+)?"
    rf"{NUMBER}\s*(?:\(\d+\)\s*)?-?\s*(?:calendar\s+)?(?:year|month)s?\b"
    # a survival period after the end is not the term
    r"(?!.{0,25}\b(?:following|after|from)\s+(?:the\s+)?(?:date\s+of\s+)?(?:termination|expiration))"
    r"|\bend(?:ing)?\s+on\s+the\s+\w+\s+anniversary\b"
    rf"|\bterm:\s*{NUMBER}\s*(?:year|month)s?\b")
# "EFFECTIVE DATE: the earlier of ... or April 15, 2000" gives a date only under a condition.
CONDITIONAL_START = re.compile(rf"(?is)\beffective\s+date:.{{0,260}}?\bor\s+(?:{DATE_IN_TEXT.pattern})")
CONDITIONAL_END = re.compile(r"(?i)\bterm\b[^.;]{0,160}(?:\buntil\s+the\s+earl(?:ier|iest)\s+of\b|\bwhichever\s+(?:is|occurs|comes)\s+(?:the\s+)?(?:earlier|earliest|first)\b)")
HIDDEN_TERM = re.compile(r"(?i)\b(?:period|term)\s+of\s+(?:\[\S{1,8}\]\s+)?years?\b")  # the number is redacted or missing
OPEN_TERM = re.compile(r"(?i)\bindefinite\s+term\b|\bcontinue\s+(?:indefinitely\s+)?until\s+terminated\b")


def inspect_chronology(documents, roles):
    # Use the dates for the relevant instrument. An amendment can end before the agreement it
    # changes.
    section("L2.21", "CHRONOLOGY INSIDE AGREEMENTS", "Renewal and exit answers are arithmetic on these dates.")
    issues = defaultdict(list)
    files = [name for name, doc in documents.items() if (doc["text"] or "").strip()]
    for name in files:
        rows = [row for row in roles if row["file"] == name]
        for instrument in ("main", "amendment"):
            starts = [d for role in ("agreement_date", "effective_date", "commencement_date", "amendment_date")
                      for d in dates_of(rows, role, instrument)
                      if instrument == "main" or role == "amendment_date"]
            for _, latest, line in dates_of(rows, "expiry_date", instrument):
                if starts and latest < min(start[0] for start in starts):
                    issues["expiry before the start"].append(f"{name}:{line}")
        parents = dates_of(rows, "agreement_date", "main") + dates_of(rows, "effective_date", "main")
        for _, latest, line in dates_of(rows, "amendment_date"):
            if parents and latest < min(parent[0] for parent in parents):
                issues["amendment before its parent"].append(f"{name}:{line}")
        effective = dates_of(rows, "effective_date", "main") or dates_of(rows, "agreement_date", "main")
        for earliest, _, line in dates_of(rows, "execution_date", "main", "strong"):
            if effective and earliest > max(e[1] for e in effective) + timedelta(days=LATE_SIGNING_DAYS):
                issues[f"signed more than {LATE_SIGNING_DAYS} days after the effective date"].append(f"{name}:{line}")
        agreed = dates_of(rows, "agreement_date", "main")
        if len({(first, last) for first, last, _ in agreed}) > 1:
            issues["several different agreement dates"] += [f"{name}:{line}" for _, _, line in agreed]
        signed = dates_of(rows, "execution_date", "main")
        strong = dates_of(rows, "execution_date", "main", "strong")
        if len({(first, last) for first, last, _ in strong}) > 1:
            issues["signature dates differ"] += [f"{name}:{line}" for _, _, line in strong]
        elif len({(first, last) for first, last, _ in signed}) > 1:
            issues["signature dates may differ, weak evidence"] += [f"{name}:{line}" for _, _, line in signed]
        for _, latest, line in dates_of(rows, "commencement_date", "main"):
            if agreed and latest < min(a[0] for a in agreed):
                issues["term starts before the agreement date"].append(f"{name}:{line}")
        expiries = dates_of(rows, "expiry_date", strength="strong")
        if len({(first, last) for first, last, _ in expiries}) > 1:
            issues["several different expiry dates"] += [f"{name}:{line}" for _, _, line in expiries]

        if not dates_of(rows, "agreement_date") and not dates_of(rows, "effective_date"):
            if signed:
                kind = "only a signature date"
            elif CONDITIONAL_START.search(visible_text(documents[name]["text"])):
                kind = "start date depends on a condition"
            else:
                kind = "no agreement, effective or signature date"
            issues[kind].append(name)
        # Whole documents on purpose: a clause can break across lines and page footers.
        text = " ".join(visible_text(documents[name]["text"]).split())
        fixed, relative = dates_of(rows, "expiry_date", "main", "strong"), RELATIVE_TERM.search(text)
        if fixed and CONDITIONAL_END.search(text):
            kind = "fixed date, but the term may end earlier on a condition"
        elif fixed:
            kind = "fixed expiry and a relative period" if relative else "fixed expiry date"
        elif dates_of(rows, "expiry_date", "main"):
            kind = "expiry date with weak evidence only"
        elif relative:
            kind = "relative term only, no fixed expiry"
        elif HIDDEN_TERM.search(text):
            kind = "term length redacted or missing in the text"
        else:
            kind = "open-ended until terminated" if OPEN_TERM.search(text) else "no expiry extracted"
        issues[kind].append(name)

    notes = {
        "expiry before the start": ("suspected", "End date earlier than every start date"),
        "amendment before its parent": ("suspected", "Amendment dated before the agreement it changes"),
        f"signed more than {LATE_SIGNING_DAYS} days after the effective date": ("confirmed", "Agreement applies backwards from signature"),
        "several different agreement dates": ("suspected", "Two dates claim to be the agreement date"),
        "signature dates differ": ("confirmed", "Parties signed on different days; normal, but there is no single execution date"),
        "signature dates may differ, weak evidence": ("suspected", "Bare dates near signature lines, or dates on an attached form"),
        "term starts before the agreement date": ("confirmed", "Performance period starts before the paper is dated"),
        "several different expiry dates": ("confirmed", "Which end date applies depends on the instrument"),
        "only a signature date": ("confirmed", "Start date can be read only from the signature page"),
        "no agreement, effective or signature date": ("confirmed", "No start date can be quoted"),
        "start date depends on a condition": ("unknown", "The agreement names a date or an event, whichever comes first"),
        "expiry date with weak evidence only": ("suspected", "A period is printed without the words that make it the term"),
        "fixed expiry date": ("confirmed", "End date is written down"),
        "fixed date, but the term may end earlier on a condition": ("confirmed", "The written date is the latest end, not a certain one"),
        "fixed expiry and a relative period": ("unknown", "Both forms found; read which one governs"),
        "relative term only, no fixed expiry": ("confirmed", "No end date is written. Whether one can be calculated is in term_inspection.csv; it must be labelled as calculated"),
        "term length redacted or missing in the text": ("confirmed", "The number of years cannot be read, so the end cannot be calculated"),
        "open-ended until terminated": ("confirmed", "No end date exists; the term ends by notice"),
        "no expiry extracted": ("unknown", "Term may be open-ended, on breach only, or worded differently"),
    }
    assert set(issues) <= set(notes)
    for number, (label, (classification, meaning)) in enumerate(notes.items(), 1):
        record(f"L2.21.{number:02}", "contracts", label, len(files), issues[label], classification, meaning,
               "Depends on the extracted role; counted in all files with text, also one that is not an agreement",
               "Legal reader checks the lines; client supplies renewals and signed copies", by_file=agreement_groups({name: documents[name]["text"] for name in files}))
    print("Report: results/date_roles.csv, results/cross_dataset_inspection.csv")
    return issues


# 6. Which contract date does the register date repeat?
def date_difference(readings, contract_dates):
    """Class of a mismatch. The register date itself never leaves this function."""
    for value in readings:
        if value.day <= 12 and value.replace(month=value.day, day=value.month) in contract_dates:
            return "day and month swapped"
    if {(value.day, value.month) for value in readings} & {(value.day, value.month) for value in contract_dates}:
        return "same day and month, other year"
    if {value.year for value in readings} & {value.year for value in contract_dates}:
        return "same year, different day"
    return "unrelated year" if contract_dates else "no contract date to compare"


# "effective on the date of its execution", "takes effect upon the signatures"
STARTS_ON_SIGNING = re.compile(r"(?i)\beffect(?:ive)?\s+(?:up)?on\b[^.;]{0,50}\b(?:execution|executed|signatures?|signed)\b")


def register_date_verdict(value, text, roles):
    """Compare a register date with the dates of one agreement and say which role the equal date has there.

    MATCH means an agreement, effective or term start date. OTHER_ROLE means the date is in the agreement, but
    only as a signing or amendment date. Both are facts about the agreement, not about what the clerk meant.
    """
    screen, reason = match_date(value, text)
    verdict = {"date_status": screen, "date_reason": reason, "date_role": "", "date_role_lines": "",
               "date_role_strength": "", "date_first_screen": screen}
    readings = parse_date(value or "")[1]
    if not text.strip():
        return {**verdict, "date_status": "UNKNOWN", "date_reason": "no readable agreement"}
    if not readings:
        return verdict
    dated = [r for r in roles if r["role"] != "filing_or_source" and r["readings"]]
    hits = [r for r in dated if {str(day) for day in readings} & set(r["date"].split(" or "))]
    if not hits:
        # A revision date in the opening can pass the first screen on its own.
        if screen == "MATCH":
            return {**verdict, "date_status": "UNKNOWN", "date_reason": "no matching contractual date role"}
        found = {parse_date(day)[1][0] for r in dated if r["role"] in CONTRACTUAL for day in r["date"].split(" or ")}
        if screen == "MISMATCH":
            verdict["date_reason"] = date_difference(readings, found)
        return verdict
    may_start = any(r["readings"] > 1 and {r["role"], r["second_role"]} & set(START_ROLES) for r in hits)
    sure = [r for r in hits if r["readings"] == 1]
    clear = len(readings) == 1 and bool(sure)
    hits = sure if clear else hits  # a date with two readings must not lend its role to a clear one
    found = [role for role in ROLES if any(role in (r["role"], r["second_role"]) for r in hits)]
    main = [role for role in found if role in START_ROLES]
    other = [role for role in found if role in ("execution_date", "amendment_date")]
    verdict.update(date_role=" + ".join(found), date_role_lines=" ".join(str(n) for n in sorted({r["line_number"] for r in hits})),
                   date_role_strength="strong" if any(r["evidence_strength"] == "strong" for r in hits) else "weak")
    if not clear:
        return {**verdict, "date_status": "AMBIGUOUS", "date_reason": "equal under one day/month reading only"}
    if main:
        return {**verdict, "date_status": "MATCH", "date_reason": "equals a start or agreement date of the agreement"}
    if other:
        if any(role in (r["role"], r["second_role"]) for r in dated for role in START_ROLES):
            start = "agreement also states a start or agreement date" + (", which may be the same day" if may_start else "")
        elif STARTS_ON_SIGNING.search(" ".join(text.split())):
            start = STARTS_WHEN_SIGNED
        else:
            start = "agreement states no other start date"
        return {**verdict, "date_status": "OTHER_ROLE", "date_reason": f"equals a signing or amendment date, and the {start}"}
    return {**verdict, "date_status": "AMBIGUOUS", "date_reason": "date is in the agreement, its role is not clear"}


def law_lines(text):
    """Lines where the agreement names its governing law."""
    return " ".join(str(n) for n in sorted({text.count("\n", 0, window.start() + law.start()) + 1
                                            for window in LAW_WINDOW.finditer(text) for law in LAW_OF.finditer(window[1])}))


STARTS_WHEN_SIGNED = "agreement says it starts when it is signed"
EXPLANATIONS = {  # proposed reasons only. Nothing in the handover proves how a cell was typed.
    "day and month swapped": "day and month may have been typed in the other order",
    "same day and month, other year": "the year may have been mistyped",
    "same year, different day": "no reason visible in the handover",
    "OTHER_ROLE": "the clerk may have copied the signing or amendment date",
}


def inspect_register_dates(documents, tables, matches, files, roles):
    """Finish the register comparison of L2.07 now that each date has a role, and save one row per register row."""
    section("L2.22", "ROLE OF THE REGISTER DATE",
            "The register calls every date AGR_DATE; the agreement may call it signature, start or amendment.")
    register = tables["register"]
    with contextlib.redirect_stdout(io.StringIO()):  # inspect_logical.py already prints these verdicts
        rows = inspect_consistency(documents, tables, matches)
    by_line, groups = dict(register), defaultdict(list)
    for row in rows:
        line, name = row["register_line"], files[row["register_line"]]
        text = visible_text(documents[name]["text"] or "") if name else ""
        row.update(register_date_verdict(by_line[line]["AGR_DATE"], text, [r for r in roles if r["file"] == name]))
        row["law_lines"] = law_lines(text)
        role = f", {row['date_role']}" if row["date_status"] in ("OTHER_ROLE", "MATCH", "AMBIGUOUS") else ""
        groups[f"{row['date_status']}{role}: {row['date_reason']}"].append(line)
        reasons = []
        if row["file_reference_note"]:
            reasons.append("the file reference may belong to another register line")
        else:
            if row["party_verdict"] == "MISMATCH":
                reasons.append("another agreement's party may have been typed, or an alias we do not know")
            if row["law_status"] == "MISMATCH":
                words = [w for w in (by_line[line]["GOV_LAW"] or "").split() if len(w) > 3]
                seen = any(re.search(rf"(?i)\b{re.escape(w)}\b", text) for w in words)
                reasons.append("the typed place appears elsewhere in the file, not as governing law" if seen
                               else "no reason for the law value visible in the linked file")
            if row["date_reason"].endswith(STARTS_WHEN_SIGNED):
                reasons.append("the signing date may be the right start date here")
            else:
                reasons += [EXPLANATIONS[key] for key in (row["date_reason"], row["date_status"]) if key in EXPLANATIONS]
        row["possible_explanation"] = "; ".join(reasons)
    assert sum(map(len, groups.values())) == len(register)
    kinds = {"MATCH": "confirmed", "OTHER_ROLE": "confirmed", "MISMATCH": "confirmed", "MISSING": "confirmed"}
    for number, (label, lines) in enumerate(sorted(groups.items()), 1):
        record(f"L2.22.{number:02}", "register", f"AGR_DATE {label}", len(register), lines, kinds.get(label.split(",")[0].split(":")[0], "unknown"),
               "The comparison is a fact; why the cell holds this date is not known",
               "Role words come from the agreement. Rows with an exchanged file reference are compared with the linked file",
               "Register owner states what AGR_DATE means and supplies the correct dates")
    for row in rows:
        if row["possible_explanation"]:
            show(f"line {row['register_line']} -> {row['file']}", f"party {row['party_verdict']}, law {row['law_status']}, "
                 f"date {row['date_status']} ({row['date_reason']}). Possible: {row['possible_explanation']}")
    print("Report: results/register_consistency.csv, results/cross_dataset_inspection.csv")
    return rows


# 7. Agreement type, territory, currency and annual value
# Word stem -> family, taken from the titles of the supplied agreements. Two stems with one family
# are treated as synonyms, nothing else is.
TYPE_FAMILIES = {
    "distribut": "distribution", "resell": "reseller", "suppl": "supply", "manufactur": "manufacturing",
    "sponsor": "sponsorship", "brand": "co-branding", "host": "hosting", "transport": "transportation",
    "agency": "agency", "promot": "promotion", "franchis": "franchise", "market": "marketing",
    "advertis": "marketing", "develop": "development", "servic": "service"}


def type_families(value):
    low = value.casefold().replace("-", "")
    return {family for stem, family in TYPE_FAMILIES.items() if stem in low}


def agreement_title(text):
    """Up to six words before the first 'agreement' that names a kind of agreement."""
    opening = " ".join(text.split())[:2500]
    for match in re.finditer(r"(?i)((?:\S+\s+){1,6})agreement\b", opening):
        if type_families(match[1]):
            return match[1]
    return ""


def compare_type(value, title):
    wanted, stated = type_families(value), type_families(title)
    if not value.strip():
        return "missing"
    # "Promo" or "Dist." is the start of a title word
    first = re.match(r"[a-z]{4,}", value.strip().casefold().replace("-", ""))
    if not wanted and first and any(word.startswith(first[0]) for word in re.findall(r"[a-z]+", title.casefold())):
        return "consistent, wording varies"
    if not wanted or not stated:
        return "not comparable"
    if not wanted & stated:
        return "different"
    core = re.sub(r"[\W_]|agreement", "", value.casefold())
    return "consistent, same word" if core in re.sub(r"[\W_]", "", title.casefold()) else "consistent, wording varies"


CURRENCIES = {
    "US dollar named": r"US\s?\$|U\.S\.\s?\$|\bUSD\b|\bU\.?S\.?\s+(?:dollars?|currency)|\bUnited\s+States\s+dollars?",
    "bare $ sign": r"(?<!US)(?<!US\s)(?<!U\.S\.)(?<!U\.S\.\s)\$\s?\d",
    "Canadian dollar": r"\bCAD\b|\bCanadian\s+(?:dollars?|funds|currency)|C\$",
    "euro": r"€|\bEUR\b|\beuros?\b", "pound sterling": r"£|\bGBP\b|\bsterling\b",
    "Indian rupee": r"₹|\bINR\b|\bRs\.?\s?\d|\brupees?\b|\blakhs?\b|\bcrores?\b"}


def value_unit(value):
    """Unit class of the annual value. The column name says lakh."""
    text = value.strip().casefold()
    number = re.sub(r"[^\d.]", "", text)
    if not re.search(r"\d", text):
        return "missing or text", None
    amount = float(number) if re.fullmatch(r"\d+\.?\d*|\.\d+", number) else None
    if re.search(r"\blakhs?\b|\blacs?\b|\d\s*l\b", text):
        return "lakh written in the cell", amount
    if re.search(r"\bcrores?\b|\bcr\b", text):
        return "crore written in the cell", amount
    if re.search(r"[a-z₹$]", text):
        return "other words in the cell", amount
    if amount is None:
        return "number not readable", None
    if amount >= RUPEES_IN_LAKH:
        return "plain number, plausible only as rupees", amount
    return "plain number, plausible as lakh", amount


def inspect_metadata(documents, register, files):
    section("L2.23", "AGREEMENT TYPE", "A type filter silently hides an agreement that is filed under the wrong type.")
    texts = {name: visible_text(doc["text"] or "") for name, doc in documents.items()}
    groups = defaultdict(list)
    for line, row in register:
        name = files[line]
        if not name or not texts[name].strip():
            groups["not testable, no readable agreement"].append(line)
        else:
            groups[compare_type(row["AGR_TYPE"], agreement_title(texts[name]))].append(line)
    classes = {"consistent, same word": "confirmed", "consistent, wording varies": "formatting only", "different": "suspected",
               "not comparable": "unknown", "missing": "confirmed", "not testable, no readable agreement": "not testable"}
    assert sum(map(len, groups.values())) == len(register)
    for number, (label, classification) in enumerate(classes.items(), 1):
        record(f"L2.23.{number}", "register", f"AGR_TYPE against title: {label}", len(register), groups[label], classification,
               "The title in the agreement opening is the evidence", "Stem list with explicit synonyms; a title is not a legal classification",
               "Register owner supplies the list of allowed types and explains the other rows")

    section("L2.24", "TERRITORY AND CURRENCY STATED IN AGREEMENTS", "The register holds rupees; the agreements may not.")
    readable = {name: text for name, text in texts.items() if text.strip()}
    groups_of_files = agreement_groups(readable)
    territory = {name: len(re.findall(r"(?i)\bterritor(?:y|ies)\b", text)) for name, text in readable.items()}
    show("Territory mentions per file", {name: count for name, count in territory.items() if count})
    defined = [name for name, text in readable.items() if re.search(r"(?i)[\"“']territory[\"”']|\bterritory\s*(?::|means\b)", text)]
    record("L2.24.1", "contracts", "territory mentioned", len(readable), [n for n, c in territory.items() if c], "confirmed",
           "The word occurs", "A mention is not a grant of territory", "Legal reader checks the clause", groups_of_files)
    record("L2.24.2", "contracts", "territory defined as a term", len(readable), defined, "suspected",
           "A quoted or labelled term", "Other drafting styles are missed", "Legal reader checks the clause", groups_of_files)
    for number, (label, pattern) in enumerate(CURRENCIES.items(), 3):
        hits = {name: count for name, text in readable.items() if (count := len(re.findall(pattern, text, re.I)))}
        show(f"{label}, mentions per file", hits or "none")
        record(f"L2.24.{number}", "contracts", f"currency: {label}", len(readable), list(hits), "confirmed",
               "Counts of a written symbol or name", "A bare $ does not say which dollar", "Client states the contract currency where only $ is written", groups_of_files)

    section("L2.25", "ANNUAL VALUE UNIT", "Rupees keyed in a lakh column overstate a value 100,000 times.")
    units = defaultdict(list)
    for line, row in register:
        units[value_unit(row["ANNUAL_VALUE_INR_LAKH"])[0]].append(line)
    assert sum(map(len, units.values())) == len(register)
    meanings = {"plain number, plausible as lakh": "unknown", "plain number, plausible only as rupees": "suspected",
                "missing or text": "confirmed", "number not readable": "unknown"}
    for number, (label, lines) in enumerate(sorted(units.items()), 1):
        record(f"L2.25.{number}", "register", f"ANNUAL_VALUE: {label}", len(register), lines, meanings.get(label, "formatting only"),
               f"Rule: a plain number of {RUPEES_IN_LAKH:,} or more would mean 1,000 crore rupees a year",
               "Magnitude is a suspicion, not proof; the agreements give no rupee value to check against", "Register owner confirms the unit and the source of the value")
    print("Report: results/cross_dataset_inspection.csv")


# 8. Ledger helpers
REMARK_CLASSES = [  # first match wins; the remark itself is never printed
    ("mentions an amendment", r"amend"),
    ("mentions a signed copy", r"sign.*cop|cop.*sign"),
    ("mentions a duplicate or repeated entry", r"duplicat|repeat|twice|again|re-?enter|same as|second entry"),
]


def classify_remark(value):
    text = " ".join((value or "").split()).casefold()
    if not text:
        return "blank"
    for label, pattern in REMARK_CLASSES:
        if re.search(pattern, text):
            return label
    return "other text"


def inspect_remarks(register, files, documents):
    section("L2.31", "REGISTER REMARKS", "A clerk may have noted an amendment or a missing copy that no other column shows.")
    groups = defaultdict(list)
    for line, row in register:
        groups[classify_remark(row["REMARKS"])].append(line)
    has_amendment = {name for name, doc in documents.items()
                     if any(item["kind"] == "amendment" for item in find_embedded(doc["text"] or ""))}
    unseen = [line for line in groups["mentions an amendment"] if files.get(line) not in has_amendment]
    asks = {"mentions an amendment": "Client supplies every amendment behind these rows",
            "mentions a signed copy": "Client says where the signed copy is and supplies it",
            "mentions a duplicate or repeated entry": "Register owner states which row is valid"}
    for label in [name for name, _ in REMARK_CLASSES] + ["other text", "blank"]:
        record("L2.31", "register", f"REMARKS {label}", len(register), groups[label],
               "not testable" if label == "blank" else "unknown", "Keyword class only; the remark was not interpreted",
               "A keyword does not show what the clerk meant", asks.get(label, "Read locally") if label != "blank" else "None")
    record("L2.31.a", "register", "remark mentions an amendment, linked file shows no amendment",
           len(groups["mentions an amendment"]), unseen, "suspected",
           "The file may be outdated by an amendment that is not in the pack",
           "An amendment under another title would be missed", "Client supplies the amendments or confirms there are none")
    if sum(map(len, groups.values())) != len(register):
        raise SystemExit("A register remark was counted twice or not at all")


def money(value):
    """Return (rupees or dollars, has lakh text, has parentheses). Parentheses keep a minus sign."""
    text = value.strip().casefold()
    lakh = bool(re.search(r"[a-z]", text))
    brackets = text.startswith("(") and text.endswith(")")
    digits = re.sub(r"[^\d.]", "", text).strip(".")
    if not re.fullmatch(r"\d+(\.\d+)?", digits):
        return None, lakh, brackets
    amount = round(float(digits) * (RUPEES_IN_LAKH if lakh else 1), 2)
    return -amount if brackets or text.startswith("-") else amount, lakh, brackets


def party_relation(party, own_names, other_names, opening=()):
    """Relation of a ledger party to the parties of its agreement. Short trade names are normal."""
    name = party_text_words(party)
    if not party.strip():
        return "blank"
    if not name:
        return "only generic words"
    own = [party_text_words(value) for value in own_names]
    if name in own:
        return "full name"
    if any(phrase_at(name, words) is not None or words and phrase_at(words, name) is not None for words in own):
        return "short or longer form of the name"
    if any(len(words) > 1 and name == ["".join(word[0] for word in words)] for words in own):
        return "initials"
    if phrase_at(name, list(opening)) is not None:
        return "named in the agreement opening, not in the register row"
    if any(phrase_at(name, party_text_words(value)) is not None for value in other_names):
        return "names a party of another agreement"
    if any(SequenceMatcher(None, " ".join(name), " ".join(words)).ratio() >= SPELLING_REVIEW for words in own):
        return "similar spelling"
    if any(set(name) & set(words) for words in own):
        return "shares a word only"
    return "no relation"


REPEATED_CLASSES = ["everything repeated except the transaction number", "reversal pair", "different agreement", "different amount",
                    "split over several amounts on one date", "only the payment reference differs", "other details differ"]


REVERSAL_WORD = re.compile(r"(?i)revers|correct|refund|cancel|return")


def repeated_class(rows):
    """Classify ledger rows that share a payment reference, or agreement, amount and date."""
    first = rows[0]
    amounts = [money(row["AMOUNT"])[0] for row in rows]
    same = lambda column: len({normal_ref(row[column] or "").casefold() for row in rows}) == 1
    if all(row[column] == first[column] for row in rows for column in row if column != "TXN_ID"):
        return REPEATED_CLASSES[0]
    if None not in amounts and len({abs(amount) for amount in amounts}) == 1 and same("AGR_REF") \
            and (not same("DR_CR") or len(set(amounts)) > 1):
        return "reversal pair"
    if not same("AGR_REF"):
        return "different agreement"
    if len(set(amounts)) > 1:
        return "split over several amounts on one date" if len({str(parse_date(r["POSTING_DATE"])[1]) for r in rows}) == 1 \
            else "different amount"
    return "only the payment reference differs" if not same("PAYMENT_REF") else "other details differ"


# 9. Ledger against register and agreements
RENEWS = re.compile(r"(?i)(?<!performance )\b(?:may|shall|will|to|can)\s+be\s+(?:further\s+)?(?:renewed|extended)\b|\bunless\s+(?:renewed|extended)\b"
                    r"|\b(?:renew|extend)\s+(?:the\s+|this\s+)?(?:term|agreement)\b"
                    r"|\b(?:shall|will|may)\s+(?:automatically\s+)?renew\b|\bautomatic(?:ally)?\s+(?:\w+\s+){0,2}renew")


def explain_late_postings(late, consistency, texts):
    """What else could explain a posting after the written end date. The first group that fits wins."""
    notes = {row["register_line"]: row["file_reference_note"] for row in consistency}
    groups = {"the register row may point to the wrong file": [], "the file mentions a renewal or extension": [],
              "no renewal wording found in the file": []}
    for line, register_lines in late:
        wrong_file = any(notes.get(number) for number in register_lines)
        renews = any(RENEWS.search(" ".join(texts[number].split())) for number in register_lines)
        groups[list(groups)[0 if wrong_file else 1 if renews else 2]].append(line)
    return groups


def inspect_ledger(documents, tables, files, roles, consistency=()):
    # Keep all rows, including blank references. Dropping them here would make the match rate look
    # better than it is.
    ledger, register = tables["finance"], tables["register"]
    total = len(ledger)
    by_id = defaultdict(list)
    for line, row in register:
        by_id[normal_ref(row["AGR_ID"])].append((line, row))
    exact_ids = {row["AGR_ID"] for _, row in register}
    names_of = {key: [row[c] for _, row in rows for c in ("PARTY_A", "PARTY_B")] for key, rows in by_id.items()}
    openings = {}
    for key, rows in by_id.items():
        texts = [visible_text(documents[files[line]]["text"] or "") for line, _ in rows if files[line]]
        openings[key] = party_text_words(texts[0])[:OPENING_WORDS] if texts else []
    note = "A ledger entry records a payment, it does not prove an obligation"

    section("L2.26", "LEDGER REFERENCES", "A payment without a valid agreement number belongs to nobody.")
    classes = {"exact": [], "formatting only": [], "blank": [], "unknown agreement": []}
    for line, row in ledger:
        ref = row["AGR_REF"] or ""
        if not ref.strip():
            classes["blank"].append(line)
        elif ref in exact_ids:
            classes["exact"].append(line)
        elif normal_ref(ref) in by_id:
            classes["formatting only"].append(line)
        else:
            classes["unknown agreement"].append(line)
    assert sum(map(len, classes.values())) == total
    kinds = {"exact": "confirmed", "formatting only": "formatting only", "blank": "confirmed", "unknown agreement": "confirmed"}
    for number, (label, lines) in enumerate(classes.items(), 1):
        record(f"L2.26.{number}", "finance", f"AGR_REF {label}", total, lines, kinds[label],
               note, "Case, spaces and hyphens are ignored for 'formatting only'", "Finance confirms; the raw value stays")
    show("Sum of the four classes", f"{sum(map(len, classes.values()))} = {total} rows")
    by_line = dict(ledger)
    unresolved = classes["blank"] + classes["unknown agreement"]
    resolved = {"party fits one agreement": [], "party fits several agreements": [], "party fits none or is blank": []}
    for line in unresolved:
        party = by_line[line]["PARTY"] or ""
        fits = [key for key, names in names_of.items()
                if party_relation(party, names, []) in ("full name", "short or longer form of the name")]
        label = list(resolved)[0 if len(fits) == 1 else 1 if fits else 2]
        resolved[label].append(line)
    for number, (label, lines) in enumerate(resolved.items(), 5):
        record(f"L2.26.{number}", "finance", f"blank or unknown AGR_REF, {label}", len(unresolved), lines, "suspected",
               "Shows what could be asked, nothing is filled in", "A party can hold agreements the register does not list", "Finance supplies the number")
    refs_of_account = defaultdict(set)
    for _, row in ledger:
        if normal_ref(row["AGR_REF"] or "") in by_id and (row["BENEFICIARY_ACCOUNT"] or "").strip():
            refs_of_account[row["BENEFICIARY_ACCOUNT"].strip()].add(normal_ref(row["AGR_REF"]))
    shared = sum(len(found) > 1 for found in refs_of_account.values())
    show("Beneficiary accounts used with more than one agreement", f"{shared}/{len(refs_of_account)}")
    leads = [line for line in unresolved if len(refs_of_account.get((by_line[line]["BENEFICIARY_ACCOUNT"] or "").strip(), ())) == 1]
    record("L2.26.8", "finance", "blank or unknown AGR_REF, but the account is used with exactly one agreement", len(unresolved), leads, "suspected",
           "A lead for Finance, not an answer. The reference stays as it is",
           "The same payee may get an agreement that is not in the register", "Finance confirms the agreement number")

    section("L2.27", "LEDGER PARTY", "A payment to another party under this number points to a wrong posting.")
    relations, spellings = defaultdict(list), defaultdict(lambda: defaultdict(list))
    linked = [(line, row, normal_ref(row["AGR_REF"])) for line, row in ledger if normal_ref(row["AGR_REF"] or "") in by_id]
    for line, row, key in linked:
        others = [name for other, names in names_of.items() if other != key for name in names]
        relations[party_relation(row["PARTY"] or "", names_of[key], others, openings[key])].append(line)
        if (row["PARTY"] or "").strip():
            spellings[key][" ".join(party_text_words(row["PARTY"]))].append(line)
    assert sum(map(len, relations.values())) == len(linked)
    kinds = {"full name": "confirmed", "short or longer form of the name": "formatting only", "initials": "suspected", "blank": "confirmed",
             "named in the agreement opening, not in the register row": "suspected",
             "names a party of another agreement": "suspected", "similar spelling": "suspected", "shares a word only": "unknown"}
    for number, (label, lines) in enumerate(sorted(relations.items()), 1):
        record(f"L2.27.{number}", "finance", f"PARTY {label}", len(linked), lines, kinds.get(label, "unknown"), note,
               "Aliases and assignees are not in the register", "Finance confirms the payee; register owner supplies aliases")
    record("L2.27.8", "finance", "PARTY blank, all ledger rows", total, [line for line, row in ledger if not (row["PARTY"] or "").strip()],
           "confirmed", note, "None", "Finance supplies the payee")
    mixed = [line for groups in spellings.values() if len(groups) > 1 for lines in groups.values() for line in lines]
    show("Agreement IDs with ledger rows", len(spellings))
    show("Agreement IDs whose ledger rows name more than one party", sum(len(groups) > 1 for groups in spellings.values()))
    record("L2.27.9", "finance", "rows of agreement IDs with more than one ledger party", len(linked), sorted(mixed), "unknown", note,
           "Both parties of one agreement may appear", "Finance explains any second payee")

    section("L2.28", "REPEATED PAYMENTS", "One payment counted twice changes every total.")
    for prefix, label, key in (("L2.28.1", "payment reference", lambda r: (r["PAYMENT_REF"] or "").strip()),
                               ("L2.28.2", "agreement, amount and date", lambda r: (
                                   normal_ref(r["AGR_REF"] or ""), money(r["AMOUNT"])[0], str(parse_date(r["POSTING_DATE"])[1])))):
        groups = defaultdict(list)
        for line, row in ledger:
            if key(row):
                groups[key(row)].append((line, row))
        groups = [group for group in groups.values() if len(group) > 1]
        show(f"Groups sharing {label}", len(groups))
        kinds = defaultdict(list)
        for group in groups:
            kinds[repeated_class([row for _, row in group])].append("+".join(str(line) for line, _ in group))
        assert set(kinds) <= set(REPEATED_CLASSES)
        reversals = [[row for _, row in group] for group in groups if repeated_class([row for _, row in group]) == "reversal pair"]
        worded = sum(sum(bool(REVERSAL_WORD.search(row["NARRATION"] or "")) for row in rows) == 1 for rows in reversals)
        if reversals:
            show("Reversal pairs where exactly one narration says so", f"{worded}/{len(reversals)}")
        for number, kind in enumerate(REPEATED_CLASSES, 1):
            record(f"{prefix}.{number}", "finance", f"shared {label}: {kind}", len(groups), kinds[kind], "suspected",
                   f"Counted in groups of lines, not rows. {note}", "A repeated posting can be a real instalment", "Finance supplies the bank statement")

    section("L2.29", "LEDGER CURRENCY AND UNIT", "Totals are wrong when lakh, rupees and dollars are added together.")
    unit_rows, amounts = defaultdict(list), defaultdict(list)
    for line, row in ledger:
        amount, lakh, brackets = money(row["AMOUNT"])
        unit = "lakh text" if lakh else "parentheses" if brackets else "unreadable" if amount is None else "plain number"
        currency = (row["CURRENCY"] or "").strip().upper() or "blank currency"
        unit_rows[currency, unit].append(line)
        if amount is not None:
            amounts[normal_ref(row["AGR_REF"] or ""), currency].append((line, abs(amount), unit))
    for number, ((currency, unit), lines) in enumerate(sorted(unit_rows.items()), 1):
        record(f"L2.29.{number}", "finance", f"{currency}, {unit}", total, lines,
               "confirmed" if unit == "plain number" else "formatting only", "Unit as written in the cell; lakh is converted only to compare",
               "Parentheses usually mean a negative amount; the ledger does not say so", "Finance confirms the convention")
    tested, far = 0, defaultdict(list)
    for (key, currency), values in amounts.items():
        if not key:
            continue
        for line, amount, unit in values:
            others = [value for other, value, _ in values if other != line]
            if len(others) < MIN_OTHER_AMOUNTS or not median(others):
                continue
            tested += 1
            if not median(others) / MAGNITUDE_FACTOR <= amount <= median(others) * MAGNITUDE_FACTOR:
                far[f"{currency}, {unit}"].append(line)
    show("Rule", f"outside median/{MAGNITUDE_FACTOR} to median x {MAGNITUDE_FACTOR} of at least {MIN_OTHER_AMOUNTS} other "
                 "amounts of the same agreement and currency")
    record("L2.29.8", "finance", "amount far from the other amounts of its agreement", tested, sorted(sum(far.values(), [])), "suspected",
           "By currency and unit: " + ("; ".join(f"{k} {len(v)}" for k, v in sorted(far.items())) or "none"),
           "Lakh text is converted first; agreements with few rows and the dollar rows are not tested", "Finance confirms the unit of each class")
    currencies = defaultdict(set)
    for (key, currency), values in amounts.items():
        if key in by_id:
            currencies[key].add(currency)
    both = {key for key, found in currencies.items() if len(found) > 1}
    show("Agreement IDs with more than one ledger currency", f"{len(both)}/{len(currencies)}")
    record("L2.29.9", "finance", "rows of agreement IDs with more than one currency", total,
           [line for line, row in ledger if normal_ref(row["AGR_REF"] or "") in both], "confirmed", "Amounts must not be added across currencies",
           "No exchange rate is given", "Finance supplies the currency basis")
    unusual = []
    for key in both:
        used = Counter((row["CURRENCY"] or "").strip().upper() for _, row in ledger if normal_ref(row["AGR_REF"] or "") == key)
        usual = max(sorted(used), key=used.get)
        unusual += [line for line, row in ledger if normal_ref(row["AGR_REF"] or "") == key
                    and (row["CURRENCY"] or "").strip().upper() != usual]
    record("L2.29.10", "finance", "rows in the less used currency of those agreement IDs", total, sorted(unusual), "unknown",
           "These are the rows to ask about; the other rows only share an agreement with them",
           "A payment in a second currency can be correct", "Finance confirms the currency of these rows")

    section("L2.30", "LEDGER AGAINST THE AGREEMENT", "A payment after the end date, or to a repeated record, needs a second look.")
    repeated, after, late, weak_late, comparable, weak_tested, no_expiry = [], [], [], [], 0, 0, 0
    ambiguous, one_reading_outside, outside = [], [], []
    for line, row in ledger:
        found = parse_date(row["POSTING_DATE"])[1]
        inside = [FY_START <= value <= FY_END for value in found]
        if len(found) > 1:
            ambiguous.append(line)
        if found and not any(inside):
            outside.append(line)
        elif not all(inside):
            one_reading_outside.append(line)
        lines = by_id.get(normal_ref(row["AGR_REF"] or ""), [])
        if len(lines) > 1:
            repeated.append(line)
        ends = [end[1] for register_line, _ in lines if files[register_line]
                for end in dates_of([r for r in roles if r["file"] == files[register_line]], "expiry_date", strength="strong")]
        no_expiry += bool(lines and not ends)
        if ends and found:
            comparable += 1
            # Even the earliest reading of the posting date must fall after the latest possible end.
            if min(found) > max(ends):
                after.append(line)
                late.append((line, [register_line for register_line, _ in lines if files[register_line]]))
        elif found:
            weak = [end[1] for register_line, _ in lines if files[register_line]
                    for end in dates_of([r for r in roles if r["file"] == files[register_line]], "expiry_date")]
            weak_tested += bool(weak)
            if weak and min(found) > max(weak):
                weak_late.append(line)
    show("Linked rows whose agreement has no expiry date with strong evidence", no_expiry)
    record("L2.30.1", "finance", "posting to an agreement ID with several register lines", total, repeated, "confirmed", note,
           "The ledger does not say which line is meant", "Register owner states which line is valid")
    record("L2.30.2", "finance", "posting after the latest written expiry", comparable, after, "suspected",
           "If nearly every tested row is affected, the age of the agreements is a more likely cause than single wrong postings. An agreement may have been renewed, or the register may point to an old one. " + note,
           "Only agreements with a strong expiry date are tested; ambiguous dates use the earlier reading", "Partner Desk supplies renewals or replacement agreements")
    texts = {line: visible_text(documents[name]["text"] or "") for line, name in files.items() if name}
    for number, (label, lines) in enumerate(explain_late_postings(late, consistency, texts).items(), 6):
        record(f"L2.30.{number}", "finance", f"posting after the written expiry: {label}", len(after), lines, "unknown",
               "A possible explanation, not proof. " + note, "Renewal is found by keywords; an option to renew does not show that it was used",
               "Partner Desk supplies renewals, extensions or replacement agreements")
    record("L2.30.9", "finance", "posting after a printed expiry with weak evidence", weak_tested, weak_late, "suspected",
           "A period is printed without the words that make it the term. " + note, "Not part of L2.30.2", "Partner Desk confirms the end date")
    record("L2.30.3", "finance", "POSTING_DATE with two readings", total, ambiguous, "unknown", "Day and month order is not stated", "None",
           "Finance confirms the export format")
    numeric = [match for _, row in ledger if (match := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-]\d{2,4}", (row["POSTING_DATE"] or "").strip()))]
    show("Numeric dates: only day-first works / only month-first works / both work",
         f"{sum(int(m[1]) > 12 for m in numeric)} / {sum(int(m[2]) > 12 for m in numeric)} / "
         f"{sum(int(m[1]) <= 12 and int(m[2]) <= 12 for m in numeric)}")
    record("L2.30.4", "finance", "posting outside FY 2025-26 under one reading", total, one_reading_outside, "unknown",
           "The other reading is inside the year", "Supports day-first order, does not prove it", "Finance confirms the export format")
    record("L2.30.5", "finance", "posting outside FY 2025-26 under every reading", total, outside, "confirmed", "Outside the ledger year", "None",
           "Finance confirms the year")
    print("Limit:", note + ". Report: results/cross_dataset_inspection.csv")


# 10. Chart
def plot_date_roles(roles):
    sns.set_theme(style="whitegrid")
    PLOTS.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(9, 5.2))
    ax.set_title("Date mentions in the contract files by role and strength of evidence", weight="bold", pad=30)
    if not roles:
        ax.set_axis_off()
        ax.text(0.5, 0.5, "No dates found.", ha="center")
        save_plot("date_roles.png")
        return
    counts = Counter((row["role"], row["evidence_strength"]) for row in roles)
    order = sorted(ROLES, key=lambda role: -sum(row["role"] == role for row in roles))
    left = [0] * len(order)
    for strength, colour, ink in (("strong", "#245B80", "white"), ("weak", "#E0A030", "black"), ("none", "#C8C8C8", "black")):
        values = [counts[role, strength] for role in order]
        bars = ax.barh([role.replace("_", " ") for role in order], values, left=left, color=colour, label=strength)
        # A number does not fit inside a very short bar; the total on the right still shows it.
        ax.bar_label(bars, labels=[str(n) if n >= 5 else "" for n in values], label_type="center", color=ink, fontsize=9)
        left = [a + b for a, b in zip(left, values)]
    for position, total in enumerate(left):
        ax.text(total + 1, position, str(total), va="center", weight="bold")
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, max(left) * 1.1)
    ax.set_xlabel(f"Date mentions (n = {len(roles)}, {len({row['file'] for row in roles})} files); bold = total")
    ax.legend(ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0), frameon=False)
    save_plot("date_roles.png")


def plot_register_verdicts(consistency):
    """Every bar is all register rows, split by verdict, so the four rows of the chart are comparable."""
    fields = {"Party A": "party_a_status", "Party B": "party_b_status", "Row, both parties": "party_verdict",
              "Governing law": "law_status", "Agreement date": "date_status"}
    colours = {"MATCH": "#245B80", "OTHER_ROLE": "#7FA9C4", "AMBIGUOUS": "#E0A030", "MISMATCH": "#AD501F", "MISSING": "#8C8C8C",
               "UNKNOWN": "#C8C8C8"}
    sns.set_theme(style="whitegrid")
    PLOTS.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(9, 4))
    left = [0] * len(fields)
    for verdict, colour in colours.items():
        counts = [sum(row[column] == verdict for row in consistency) for column in fields.values()]
        bars = ax.barh(list(fields), counts, left=left, color=colour, label=verdict.replace("_", " "))
        ax.bar_label(bars, labels=[str(n) if n else "" for n in counts], label_type="center",
                     color="black" if verdict in ("OTHER_ROLE", "AMBIGUOUS", "UNKNOWN") else "white")
        left = [a + b for a, b in zip(left, counts)]
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set_xlabel(f"Register rows (n = {len(consistency)})")
    ax.set_title("Register values compared with the linked agreement (preliminary)", pad=30)
    ax.legend(ncol=6, loc="lower center", bbox_to_anchor=(0.45, 1.0), frameon=False, fontsize=8, columnspacing=1.2)
    save_plot("register_verdicts.png")


# 11. Run
def main():
    checks.clear()  # main() may be called twice in one session
    for path in REPORTS:  # a failed run must not leave old reports looking current
        (RESULTS.parent / path).unlink(missing_ok=True)
    documents, tables, _, _, _ = load_sources()
    register = tables["register"]
    matches = reconcile(documents, [(line, (row["FILE_REF"] or "").strip()) for line, row in register])[1]
    files = {match["register_line"]: match["file"] for match in matches}

    roles = find_date_roles(documents)
    inspect_date_roles(roles)
    inspect_chronology(documents, roles)
    consistency = inspect_register_dates(documents, tables, matches, files, roles)
    inspect_metadata(documents, register, files)
    inspect_remarks(register, files, documents)
    inspect_ledger(documents, tables, files, roles, consistency)

    RESULTS.mkdir(exist_ok=True)
    save("date_roles.csv", roles, ["file", "line_number", "instrument", "date", "readings", "role", "second_role",
                                   "role_evidence", "evidence_strength"])
    save("register_consistency.csv", consistency, consistency[0].keys())
    save("cross_dataset_inspection.csv", checks, checks[0].keys())
    plot_date_roles(roles)
    plot_register_verdicts(consistency)
    check_no_leak(tables)
    show("Reports", ", ".join(REPORTS))


if __name__ == "__main__":
    main()
