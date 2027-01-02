"""Level 2 logical integrity inspection. Run: python src/inspect_logical.py

Reads the original ZIP in memory. Nothing is cleaned, repaired or dropped.
Register, ledger and mail VALUES are never printed or written; only counts,
classes, column names and physical line numbers leave this script.
"""

# 1. Import libraries
import csv
import hashlib
import re
import zipfile
from collections import Counter, defaultdict
from datetime import date, timedelta
from difflib import SequenceMatcher
from html.parser import HTMLParser
from io import StringIO
from itertools import combinations
from pathlib import PurePosixPath

import matplotlib

matplotlib.use("Agg")  # no window; the plots are saved to files
import matplotlib.pyplot as plt
import numpy as np
import seaborn as sns

from ingest import ROOT, ZIP_PATH, decode_text, inspect_archive
from inspect_agreements import reconcile, save, shingles

# 2. Define paths and configuration
RESULTS = ROOT / "results"
PLOTS = RESULTS / "plots"
REPORTS = ["document_profile.csv", "structural_inspection.csv", "duplicate_review.csv", "column_profile.csv",
           "register_reconciliation.csv", "document_reconciliation.csv",
           "temporal_inspection.csv", "logical_inspection_summary.csv"]
CHARTS = ["word_count.png", "file_size.png", "characters.png", "clause_length.png", "encoding.png",
          "reconciliation.png", "missing_values.png", "structure_coverage.png", "similarity_heatmap.png"]
DUPLICATE_CONTAINMENT = 0.80  # review a pair: most of the smaller text is inside the larger
PARTIAL_CONTAINMENT = 0.20    # lower tier: shared template or partial copy
TFIDF_REVIEW = 0.90           # same vocabulary profile; catches reordered text shingles miss
OUTLIER_MAD_Z = 3.5           # Iglewicz-Hoaglin convention for the modified z-score
CHARS_PER_TOKEN = 4           # rough English rule of thumb, NOT a tokenizer count
FY_START, FY_END = date(2025, 4, 1), date(2026, 3, 31)  # Indian FY, as the ledger name says
PLACEHOLDERS = {"null", "n/a", "na", "unknown", "-", "none", "tbd", "?"}
OPENING_WORDS = 400           # parties are introduced here; every full match in this pack is by word 101
SPELLING_REVIEW = 0.85        # SequenceMatcher ratio that suggests a typing error, never proof
COMPANY_WORDS = set("inc incorporated llc ltd limited corp corporation co company lp llp plc sa ag "
                    "gmbh bv nv pty the and of".split())
MANDATORY = {
    "register": "AGR_ID PARTY_A PARTY_B AGR_TYPE AGR_DATE GOV_LAW ANNUAL_VALUE_INR_LAKH FILE_REF".split(),
    "finance": "TXN_ID POSTING_DATE AGR_REF PARTY AMOUNT CURRENCY DR_CR".split(),
}
# Columns whose values identify people or money. Used by the leak check at the end.
SENSITIVE = ("PARTY_A PARTY_B OWNER OWNER_EMAIL OWNER_PHONE PARTY BENEFICIARY_ACCOUNT "
             "BANK_CODE PAYMENT_REF ENTERED_BY").split()
FREE_TEXT = ["REMARKS", "NARRATION", "AMOUNT", "ANNUAL_VALUE_INR_LAKH"]
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
US_STATES = {name.lower(): code for code, name in (item.split(":") for item in (
    "AL:Alabama,AK:Alaska,AZ:Arizona,AR:Arkansas,CA:California,CO:Colorado,CT:Connecticut,"
    "DE:Delaware,FL:Florida,GA:Georgia,HI:Hawaii,ID:Idaho,IL:Illinois,IN:Indiana,IA:Iowa,KS:Kansas,"
    "KY:Kentucky,LA:Louisiana,ME:Maine,MD:Maryland,MA:Massachusetts,MI:Michigan,MN:Minnesota,"
    "MS:Mississippi,MO:Missouri,MT:Montana,NE:Nebraska,NV:Nevada,NH:New Hampshire,NJ:New Jersey,"
    "NM:New Mexico,NY:New York,NC:North Carolina,ND:North Dakota,OH:Ohio,OK:Oklahoma,OR:Oregon,"
    "PA:Pennsylvania,RI:Rhode Island,SC:South Carolina,SD:South Dakota,TN:Tennessee,TX:Texas,"
    "UT:Utah,VT:Vermont,VA:Virginia,WA:Washington,WV:West Virginia,WI:Wisconsin,WY:Wyoming"
).split(","))}
US_STATES.update({"district of columbia": "DC", "washington dc": "DC", "washington, dc": "DC",
                  "calif": "CA", "penna": "PA", "tex": "TX", "fla": "FL", "mass": "MA", "ill": "IL"})
OTHER_LAWS = ["england", "india", "china", "hong kong", "ontario", "british columbia", "israel",
              "vanuatu", "malaysia", "singapore", "quebec", "alberta", "germany", "france", "japan",
              "canada", "ireland", "switzerland", "netherlands", "australia"]

findings = []


def add(check_id, category, source, observation, method, evidence, severity, status,
        confidence, business, retrieval, action):
    findings.append({
        "inspection_id": check_id, "category": category, "source": source,
        "observation": observation, "detection_method": method, "evidence": evidence,
        "severity": severity, "status": status, "confidence": confidence,
        "business_impact": business, "retrieval_impact": retrieval, "next_action": action})


def section(code, title, why):
    print(f"\n{'=' * 60}\n{code}: {title}\n{'=' * 60}\nWhy: {why}")


def show(label, value):
    print(f"  {label}: {value}")


def affected(label, names, total):
    share = 100 * len(names) / total if total else 0
    show(label, f"{len(names)}/{total} ({share:.1f}%) {', '.join(map(str, names))}".rstrip())


# 3. Load source data
def read_table(content, row):
    """Return (records, malformed line numbers). Values stay raw: no strip, no nulls.

    A record is (physical line number, dict). A row with the wrong field count is reported,
    never padded. "END OF REPORT" is a footer only when it is the last row that has content.
    """
    text = decode_text(content, row["file_path"])[1]
    stream = StringIO(text, newline="")
    for _ in range(row["header_line"] - 1):
        stream.readline()
    delimiter = "\t" if row["delimiter"] == "tab" else row["delimiter"]
    offset = row["header_line"] - 1
    reader = csv.reader(stream, delimiter=delimiter, strict=True)
    try:
        header = [field.strip() for field in next(reader)]
        rows = [(offset + reader.line_num, fields) for fields in reader]
    except csv.Error as error:
        raise SystemExit(f"{row['file_family']} CSV stopped at line {offset + reader.line_num}: {error}")
    filled = [(line, fields) for line, fields in rows if any(field.strip() for field in fields)]
    if filled and len(filled[-1][1]) == 1 and "END OF REPORT" in filled[-1][1][0].upper():
        filled.pop()
    records = [(line, dict(zip(header, fields))) for line, fields in filled if len(fields) == len(header)]
    malformed = [line for line, fields in filled if len(fields) != len(header)]
    return records, malformed


def load_sources():
    # Read the original pack each time. The clean corpus leaves out files we still need to account
    # for in the audit.
    documents, tables, malformed, mails, inventory = {}, {}, {}, {}, []

    def collect(row, content):
        name = PurePosixPath(row["file_path"]).name
        if row["extension"] == ".csv" and row["file_family"] in MANDATORY:
            if not row["header_line"] or row["format_status"] == "FAIL":
                raise SystemExit(f"{name}: header not usable. Read the src/ingest.py report first.")
            tables[row["file_family"]], malformed[row["file_family"]] = read_table(content, row)
        elif row["file_family"] == "contracts" and re.fullmatch(r"doc_\d+\.txt", name, re.I):
            if name in documents:
                raise ValueError(f"Same filename at two archive paths: {name}")
            text = None if row["encoding"] == "UNKNOWN" else decode_text(content, row["file_path"])[1]
            documents[name] = {"row": row, "text": text}
        elif row["file_family"] in {"mail", "reports"} and row["encoding"] != "UNKNOWN":
            mails[name] = decode_text(content, row["file_path"])[1]

    with zipfile.ZipFile(ZIP_PATH) as archive:
        inspect_archive(archive, inventory, visit=collect)
    if not documents or set(tables) != set(MANDATORY):
        raise SystemExit("Contracts, register or ledger missing. Run src/ingest.py first.")
    if any(not row["readable"] for row in inventory):
        raise SystemExit("An archive member could not be read. Run src/ingest.py first.")
    if not all(tables.values()):
        raise SystemExit("Register or ledger has no usable rows.")
    return dict(sorted(documents.items())), tables, malformed, mails, inventory


# Small parsing helpers
class TextOnly(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def visible_text(text):
    """Text a reader sees. Used only for measuring; quotes must still map to the source."""
    if not re.search(r"<html\b", text, re.I):
        return text
    parser = TextOnly()
    parser.feed(text)
    return "".join(parser.parts).replace("\xa0", " ")


def words_of(text):
    return re.findall(r"\w+", text.casefold())


def make_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_date(value):
    """Return (format class, possible dates). Two dates means day/month is ambiguous."""
    value = value.strip()
    if not value:
        return "blank", []
    if not re.search(r"\d", value):
        return "text without a date", []
    if m := re.fullmatch(r"(\d{4})[-/](\d\d)[-/](\d\d)", value):
        found = [make_date(int(m[1]), int(m[2]), int(m[3]))]
        kind = "YYYY-MM-DD"
    elif m := re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d\d)", value):
        a, b, year = int(m[1]), int(m[2]), int(m[3])
        kind = "numeric day/month/year"
        if len(m[3]) == 2:
            year += 2000 if year <= 30 else 1900
            kind += " (2-digit year)"
        found = [make_date(year, b, a), make_date(year, a, b)]
    elif re.fullmatch(r"\d{5}", value):
        found = [date(1899, 12, 30) + timedelta(days=int(value))]
        kind = "spreadsheet serial"
    else:
        text = re.sub(r"(\d)\s*(st|nd|rd|t ?h)\b", r"\1", value.lower())
        text = text.replace("day of", " ")
        day_first = re.fullmatch(r"(\d{1,2})[\s\-]+([a-z]{3,9})\.?,?[\s\-]+(\d{4}|\d\d)", text)
        month_first = re.fullmatch(r"([a-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})", text)
        if day_first:
            day, month, year, kind = day_first[1], day_first[2], day_first[3], "day month-name year"
        elif month_first:
            month, day, year, kind = month_first[1], month_first[2], month_first[3], "month-name day year"
        else:
            return "unrecognised", []
        if month[:3] not in MONTHS:
            return "unrecognised", []
        short = len(year) == 2
        year = int(year)
        if short:
            year += 2000 if year <= 30 else 1900  # assumption, reported as a class
            kind += " (2-digit year)"
        found = [make_date(year, MONTHS.index(month[:3]) + 1, int(day))]
    found = sorted({item for item in found if item})
    return (kind, found) if found else ("invalid calendar date", [])


ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
MONTH_WORD = (r"(?:(?:January|February|March|April|May|June|July|August|September|October|November|December|"
              r"Janaury)|(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.?)")  # "Janaury" occurs in the pack
DAY_NUMBER = r"\d{1,2}\s*(?:st|nd|rd|t ?h)?"  # OCR splits "26th" into "26t h"
DATE_IN_TEXT = re.compile(
    rf"\b\d{{4}}-\d\d-\d\d\b|\b\d{{1,2}}/\d{{1,2}}/(?:\d{{4}}|\d\d)\b|\b\d{{1,2}}\.\d{{1,2}}\.\d{{4}}\b"
    rf"|(?<![\w-])\d{{1,2}}-\d{{1,2}}-(?:\d{{4}}|\d\d)(?![\w-])"
    rf"|(?<![A-Za-z]){MONTH_WORD}\s+{DAY_NUMBER}(?:\s*,\s*|\s+)\d{{4}}\b"
    rf"|\b(?:{DAY_NUMBER}|{'|'.join(ORDINALS)})\s+(?:day\s+of\s+)?{MONTH_WORD}\s*,?\s+\d{{4}}\b", re.I)


def read_mention(raw):
    """parse_date for a date found in running text. The spelling is adapted in memory only."""
    text = " ".join(raw.split()).lower().replace("janaury", "january")
    for number, word in enumerate(ORDINALS, 1):
        text = re.sub(rf"^{word}\b", str(number), text)
    text = re.sub(r"(\d)\s*(?:st|nd|rd|t ?h)\b", r"\1", text)
    return parse_date(re.sub(r"\s*,\s*", ", ", text))


def dates_in(text):
    dates, invalid, ambiguous = set(), 0, 0
    text = re.sub(r"(?im)^\s*source:.*$", "", text)  # a page footer date is not a contract date
    for match in DATE_IN_TEXT.findall(text):
        kind, found = read_mention(match)
        dates.update(found)
        invalid += kind == "invalid calendar date"
        ambiguous += len(found) > 1
    return dates, invalid, ambiguous


def laws_in(value):
    """Jurisdictions named in a short string. Longest names first: West Virginia is not Virginia."""
    low = " ".join(value.casefold().replace(".", "").split())
    if low.upper() in US_STATES.values():
        return {low.upper()}
    found = set()
    for name in sorted(list(US_STATES) + OTHER_LAWS, key=len, reverse=True):
        if re.search(rf"\b{name}\b", low):
            found.add(US_STATES.get(name, name))
            low = re.sub(rf"\b{name}\b", " ", low)
    if "english law" in low:
        found.add("england")
    return found


JURISDICTION = "|".join(sorted((re.escape(n) for n in list(US_STATES) + OTHER_LAWS), key=len, reverse=True))
# Only "laws of X", "X law" or "governed by the State of X" counts. A state merely mentioned
# near the word "governed" is usually an address or a place of incorporation.
LAW_OF = re.compile(rf"\blaws?\b[^.;]{{0,40}}?\bof\s+(?:the\s+)?(?:(?:State|Province|Commonwealth|Federal Republic|"
                    rf"United States and the State)\s+of\s+)?({JURISDICTION})\b|\b({JURISDICTION})\s+law\b", re.I)
# The lookahead lets windows overlap, so an earlier "construed" cannot cut the real clause in half.
LAW_WINDOW = re.compile(r"(?is)\b(?=((?:governed|construed|construction|interpreted|interpretation|"
                        r"governing\s+law|applicable\s+law)\b.{0,320}))")


def governing_laws(text):
    """Jurisdictions stated as governing law. A heuristic for English drafting, not a legal reading."""
    flat = " ".join(text.split())
    found = set()
    for window in LAW_WINDOW.findall(flat):
        for groups in LAW_OF.findall(window):
            found |= laws_in(" ".join(groups))
    return found


def party_found(party, words):
    skip = {"inc", "llc", "ltd", "limited", "corp", "corporation", "co", "company", "the", "and", "of"}
    tokens = [token for token in words_of(party) if token not in skip and len(token) > 1]
    if not tokens:
        return None
    return sum(token in words for token in tokens) / len(tokens) >= 0.5


def party_text_words(value):
    """Comparison words of a name or a document: case, punctuation and company suffixes removed."""
    folded = re.sub(r"[.'’]", "", value.replace("&", " and "))
    return [word for word in words_of(folded) if word not in COMPANY_WORDS]


def phrase_at(phrase, words):
    for index in range(len(words) - len(phrase) + 1):
        if words[index:index + len(phrase)] == phrase:
            return index
    return None


def match_party(party, words, other_openings):
    """Compare one register party with one agreement. Returns (status, reason without the name)."""
    raw = (party or "").strip()
    if not raw or raw.casefold() in PLACEHOLDERS:
        return "MISSING", "register value blank or placeholder"
    name = party_text_words(raw)
    if not words:
        return "UNKNOWN", "linked agreement has no readable text"
    if not name:
        return "UNKNOWN", "only generic company words, nothing to compare"
    opening = words[:OPENING_WORDS]
    if phrase_at(name, opening) is not None:
        return "MATCH", "full name in agreement opening, suffix and punctuation ignored"
    if phrase_at(name, words) is not None:
        return "AMBIGUOUS", f"full name only after the first {OPENING_WORDS} words, role not established"
    elsewhere = sorted(file for file, other in other_openings.items() if phrase_at(name, other) is not None)
    if elsewhere:
        return "MISMATCH", f"absent here; full name opens {', '.join(elsewhere)}"
    if len(name) > 1 and "".join(word[0] for word in name) in opening:
        return "AMBIGUOUS", "only the initials appear"
    target = " ".join(name)
    closest = max((SequenceMatcher(None, target, " ".join(opening[i:i + len(name)])).ratio()
                   for i in range(len(opening))), default=0)
    if closest >= SPELLING_REVIEW:
        return "AMBIGUOUS", "similar spelling in opening"
    shared = sum(word in opening for word in name)
    if shared:
        return "AMBIGUOUS", f"{shared} of {len(name)} name words in opening, possible alias or former name"
    return "MISMATCH", "no word of the name in agreement opening"


def row_verdict(status_a, status_b):
    """One verdict per register row. The most serious party result decides; only two matches match."""
    for status in ("MISMATCH", "AMBIGUOUS", "MISSING", "UNKNOWN"):
        if status in (status_a, status_b):
            return status
    return "MATCH"


def normal_ref(value):
    """Comparison key for agreement numbers. The raw value is never overwritten."""
    return re.sub(r"[\s\-_]", "", value).upper()


def self_check():
    assert parse_date("31/02/2020")[0] == "invalid calendar date"
    assert len(parse_date("03/04/2025")[1]) == 2 and len(parse_date("25/12/2025")[1]) == 1
    assert parse_date("20th January 2020")[1] == [date(2020, 1, 20)]
    assert dates_in("on the 20t h day of January, 2020")[0] == {date(2020, 1, 20)}
    for spelling in ("Oct. 20, 2020", "October 20,2020", "October 20t h, 2020", "20 OCTOBER, 2020"):
        assert dates_in(spelling)[0] == {date(2020, 10, 20)}, spelling
    assert dates_in("this first day of July, 2017")[0] == {date(2017, 7, 1)}
    assert date(1998, 7, 1) in dates_in("effective 7/1/98")[0]
    assert not dates_in("Source: X, 8-K, 8/12/2019")[0]
    assert parse_date("43831")[1] == [date(2020, 1, 1)]
    assert laws_in("State of New York") == laws_in("NY") == {"NY"}
    assert normal_ref("agr 12 ") == normal_ref("AGR-12")
    assert party_found("Acme Foods Inc.", set(words_of("between ACME Foods and X")))


# 4. Generate document profiles
def profile_documents(documents, links):
    profiles = []
    for name, doc in documents.items():
        text = doc["text"] or ""
        tokens = words_of(text)
        lines = text.splitlines()
        filled = [line.strip() for line in lines if line.strip()]
        repeats = Counter(filled)
        sentences = [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])", text) if s.strip()]
        paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
        chars = len(text)
        alpha = sum(c.isalpha() for c in text)
        digit = sum(c.isdigit() for c in text)
        space = sum(c.isspace() for c in text)
        row = doc["row"]
        profiles.append({
            "file": name, "archive_path": row["file_path"], "family": row["file_family"],
            "size_bytes": row["size_bytes"], "encoding": row["encoding"], "sha256": row["sha256"],
            "register_lines": " ".join(map(str, links.get(name, []))),
            "raw_words": len(text.split()), "visible_words": len(visible_text(text).split()),
            "characters": chars, "sentences": len(sentences), "paragraphs": len(paragraphs),
            "lines": len(lines),
            "avg_word_length": round(float(np.mean([len(t) for t in tokens])), 3) if tokens else 0,
            "avg_sentence_words": round(len(text.split()) / len(sentences), 2) if sentences else 0,
            "avg_line_length": round(float(np.mean([len(s) for s in lines])), 2) if lines else 0,
            "unique_words": len(set(tokens)),
            "lexical_diversity": round(len(set(tokens)) / len(tokens), 4) if tokens else 0,
            "numeric_ratio": round(digit / chars, 4) if chars else 0,
            "alpha_ratio": round(alpha / chars, 4) if chars else 0,
            "special_ratio": round((chars - alpha - digit - space) / chars, 4) if chars else 0,
            "whitespace_ratio": round(space / chars, 4) if chars else 0,
            "repeated_line_ratio": round(sum(c for c in repeats.values() if c > 1) / len(filled), 4)
            if filled else 0,
            "max_line_length": max(map(len, lines), default=0),
            "estimated_tokens_chars_div_4": -(-chars // CHARS_PER_TOKEN),
        })
    return profiles


def inspect_distribution(profiles):
    section("L2.01", "DOCUMENT LENGTH ANALYSIS",
            "Unusually short or long files may be fragments, merged files or non-agreements.")
    texts = [p for p in profiles if p["raw_words"]]
    show("Total documents inspected", len(profiles))
    show("Documents containing text", len(texts))
    undecoded = [p["file"] for p in profiles if p["encoding"] == "UNKNOWN"]
    show("Undecoded documents (content unknown, not empty)", undecoded or "none")
    show("Empty documents", len(profiles) - len(texts) - len(undecoded))
    if not texts:
        add("L2.01", "distribution", "contracts", "No readable text to measure", "word count", "0 texts",
            "high", "FAIL", "confirmed", "Nothing can be answered", "Nothing to index", "Check the archive")
        return
    for field in ("raw_words", "visible_words", "characters", "size_bytes", "estimated_tokens_chars_div_4"):
        values = np.array([p[field] for p in texts], dtype=float)
        q1, median, q3 = np.percentile(values, [25, 50, 75])
        p5, p10, p90, p95 = np.percentile(values, [5, 10, 90, 95])
        show(field, f"min {values.min():.0f}, max {values.max():.0f}, mean {values.mean():.0f}, "
                    f"median {median:.0f}, sd {values.std(ddof=1) if len(values) > 1 else 0:.0f}")
        show("    spread", f"Q1 {q1:.0f}, Q3 {q3:.0f}, IQR {q3 - q1:.0f}, "
                           f"P5 {p5:.0f}, P10 {p10:.0f}, P90 {p90:.0f}, P95 {p95:.0f}")
    values = np.array([p["visible_words"] for p in texts], dtype=float)
    q1, q3 = np.percentile(values, [25, 75])
    median = np.median(values)
    mad = np.median(np.abs(values - median))
    by_iqr = [p["file"] for p in texts
              if not q1 - 1.5 * (q3 - q1) <= p["visible_words"] <= q3 + 1.5 * (q3 - q1)]
    by_mad = [p["file"] for p in texts
              if mad and abs(0.6745 * (p["visible_words"] - median) / mad) > OUTLIER_MAD_Z]
    affected("Outliers, 1.5 IQR fences", by_iqr, len(texts))
    affected("Outliers, modified z-score > 3.5", by_mad, len(texts))
    affected("Shortest 5% (inspect regardless of fences)",
             [p["file"] for p in texts if p["visible_words"] <= np.percentile(values, 5)], len(texts))
    print("Interpretation: word counts are right-skewed, so fences rarely flag SHORT files. "
          "A fragment or a circular can sit inside the fences. With ~40 points the quartiles "
          "are unstable; length is a prompt to read, never an exclusion rule.")
    add("L2.01", "distribution", "contracts", "Length distribution measured", "IQR and MAD on visible words",
        f"{len(texts)} texts; IQR flags {len(by_iqr)}; MAD flags {len(by_mad)}", "info", "INFO", "confirmed",
        "Sizes chunking and token budget", "Long files dominate an unfiltered index",
        "Read shortest and longest files before choosing chunk rules")


# 5. Inspect completeness
FURNITURE = re.compile(r"(?i)^(source:.*|page \d+( of \d+)?|-?\s*\d{1,3}\s*-?|</?\w+[^>]*>|[-_=\s]+)$")
SIGNATURE = re.compile(r"(?i)\bby\s*:|/s/|IN WITNESS WHEREOF|signature|_{5,}|-{10,}|authori[sz]ed signator")
ATTACHMENT_WORD = r"(Exhibit|EXHIBIT|Schedule|SCHEDULE|Appendix|APPENDIX|Annex|ANNEX|Attachment|ATTACHMENT)"
# Top-level headings: "7. TITLE", "7.0 Title", "ARTICLE 7", "SECTION 7".
HEADING = re.compile(r"(?m)^[ \t]*(?:(?:ARTICLE|Article|SECTION|Section)[ \t]+(\d{1,2}|[IVXL]+)\b"
                     r"|(\d{1,2})(?:\.0)?\.?[ \t]+(?=[A-Z]))")


def heading_numbers(text):
    numbers = []
    for word, digit in HEADING.findall(text):
        value = digit or word
        if value.isdigit():
            numbers.append(int(value))
        else:
            roman = {"I": 1, "V": 5, "X": 10, "L": 50}
            total = sum(-roman[c] if i + 1 < len(value) and roman[c] < roman[value[i + 1]] else roman[c]
                        for i, c in enumerate(value))
            numbers.append(total)
    return numbers


def inspect_completeness(documents, tables, malformed):
    section("L2.02", "COMPLETENESS SCREEN (document verdicts are in completeness_inspection.csv)",
            "A missing page turns 'the clause is not here' into a false statement about the agreement.")
    total = len(documents)
    undecoded = [n for n, d in documents.items() if d["text"] is None]
    readable = sum(bool(d["text"] and d["text"].strip()) for d in documents.values())
    empty = [n for n, d in documents.items() if d["text"] is not None and not d["text"]]
    blank = [n for n, d in documents.items() if d["text"] and not d["text"].strip()]
    abrupt, no_signature, no_intro, dangling, attachments, gaps = [], [], [], {}, {}, {}
    for name, doc in documents.items():
        text = visible_text(doc["text"] or "")
        if not text.strip():
            continue
        body = [s.strip() for s in text.splitlines() if s.strip() and not FURNITURE.match(s.strip())]
        tail = "\n".join(body[-15:])
        if body and re.search(r"[A-Za-z,;:]$", body[-1]) and not SIGNATURE.search(tail):
            abrupt.append(name)
        if not SIGNATURE.search(text):
            no_signature.append(name)
        if "agreement" not in text[:2000].casefold():
            no_intro.append(name)
        heads = set(heading_numbers(text))
        cited = {int(x) for x in re.findall(r"\b(?:Section|SECTION|Article|ARTICLE)\s+(\d{1,2})\b", text)}
        if len(heads) >= 5 and any(x > max(heads) for x in cited):
            dangling[name] = sorted(x for x in cited if x > max(heads))
        if len(heads) >= 5:
            missing = sorted(set(range(1, max(heads) + 1)) - heads)
            if missing:
                gaps[name] = missing
        referenced = {(w.lower(), label.upper()) for w, label in re.findall(
            rf"\b{ATTACHMENT_WORD}\s+[\"“]?([A-Z]|\d{{1,2}})\b(?![.\-]\d)", text)}
        present = {(w.lower(), label.upper()) for w, label in re.findall(
            rf"(?m)^\s*{ATTACHMENT_WORD}\s+[\"“]?([A-Z]|\d{{1,2}})\b(?![.\-]\d)", text)}
        if referenced - present:
            attachments[name] = len(referenced - present)

    affected("Empty (zero characters)", empty, total)
    affected("Whitespace only", blank, total)
    affected("Undecoded, completeness unknown", undecoded, total)
    affected("Ends mid-sentence with no signature indicator", abrupt, readable)
    affected("No signature indicator anywhere", no_signature, readable)
    affected("No 'agreement' in first 2,000 characters", no_intro, readable)
    affected("Cites a section above the last heading", [f"{k} {v}" for k, v in dangling.items()], readable)
    affected("Gaps in top-level numbering", [f"{k} {v}" for k, v in gaps.items()], readable)
    affected("Exhibits/schedules cited but no heading found",
             [f"{k} ({v})" for k, v in attachments.items()], readable)
    strong = [n for n in abrupt if n in dangling]
    affected("STRONG truncation suspects (two independent signals)", strong, readable)

    for name in empty + blank:
        add("L2.02.a", "completeness", name, "Agreement file has no text", "character count",
            "0 characters of content", "high", "FAIL", "confirmed",
            "Desk cannot be told anything about this agreement", "Nothing to retrieve",
            "Request the original; answer questions on it with a decline")
    for name in undecoded:
        add("L2.02.a", "completeness", name, "Text could not be decoded", "strict decoding",
            "content unknown", "high", "UNKNOWN", "confirmed", "Nothing may be said about this agreement",
            "Not searchable", "Confirm the encoding with the supplier")
    for name in abrupt:
        both = name in dangling
        add("L2.02.b", "completeness", name,
            "Probably truncated" if both else "Ending rule fired, may be a footer or table",
            "last content line lacks punctuation; no signature; cited-section check",
            "mid-sentence end" + (f" and cites sections {dangling[name]} beyond last heading" if both else ""),
            "high" if both else "medium", "FAIL" if both else "WARNING",
            "strong internal signal, extent of the loss unknown" if both else "suspected",
            "A later clause may be wrongly reported absent", "Evidence after the cut cannot be found",
            "Screen only: verdict in completeness_inspection.csv C04. Request the complete signed copy")
    for label, names, note, verdict in (
            ("no signature indicator", no_signature, "may be an unsigned filing", "version_status.csv"),
            ("cited attachment has no heading", attachments, "may be filed separately",
             "completeness_inspection.csv C07"),
            ("cites a section above last heading", dangling, "may cite a statute", "completeness_inspection.csv C06"),
            ("numbering gap", gaps, "may be layout, not loss", "completeness_inspection.csv C05")):
        for name in names:
            add("L2.02.c", "completeness", name, label, "regular expression", note, "low", "WARNING",
                "screening signal", "Possible missing terms", "Possible unrecoverable evidence",
                f"Screen only: verdict in {verdict}")

    for family, records in (("register", tables["register"]), ("finance", tables["finance"])):
        show(f"{family} rows with a wrong field count", malformed[family] or "none")
        if malformed[family]:
            add("L2.02.e", "completeness", family, "Malformed rows left out of value checks", "field count",
                f"{len(malformed[family])} rows, lines {malformed[family]}", "high", "FAIL", "confirmed",
                "A record is lost to every later check", "Metadata incomplete", "Repair at source")
        for column in MANDATORY[family]:
            lines = [line for line, r in records if not (r[column] or "").strip()]
            if lines:
                affected(f"{family}.{column} blank, line numbers", lines, len(records))
                add("L2.02.d", "completeness", f"{family}.{column}", "Mandatory field blank",
                    "strip() == ''", f"{len(lines)} rows, lines {lines}", "medium", "WARNING", "confirmed",
                    "Record cannot be checked or allocated", "Metadata filter would silently miss rows",
                    "Ask the data owner; do not impute")
    print("Limits: signature and heading rules assume English contract layout. A cut that happens "
          "to end on a full stop is missed. Different structure is not the same as missing text.")
    return {"abrupt": abrupt, "strong": strong, "empty": empty + blank}


# 6. Inspect structure
ELEMENTS = {
    "title": r"(?im)^.{0,80}agreement\b",
    "opening_statement": r"(?i)\bthis\b.{0,200}?agreement.{0,200}?\b(made|entered|dated|effective|between)\b",
    "parties": r"(?i)\bbetween\b|\bparties\b",
    "effective_date": r"(?i)effective date|effective as of|dated as of|made (as of|on|this)",
    "definitions": r"(?m)^.{0,12}DEFINITIONS|[\"“][A-Z][^\"”\n]{1,50}[\"”]\s+(means|shall mean)",
    "recitals": r"WHEREAS|RECITALS|W\s*I\s*T\s*N\s*E\s*S\s*S",
    "articles": r"(?m)^\s*(ARTICLE|Article)\s+[IVXL\d]+",
    "numbered_sections": r"(?m)^\s*\d{1,2}\.\s+\S",
    "subsections": r"(?m)^\s*\d{1,2}\.\d{1,2}|^\s*\([a-z]\)",
    "obligations": r"(?i)\bshall\b|\bmust\b|\bagrees to\b",
    "termination": r"(?i)terminat",
    "governing_law": r"(?i)governing law|governed by|construed.{0,40}laws? of",
    "signature_block": SIGNATURE.pattern,
    "attachments": rf"(?m)^\s*{ATTACHMENT_WORD}\s+[\"“]?([A-Z]|\d{{1,2}})\b(?![.\-]\d)",
    "amendment": r"(?m)^\s*(AMENDMENT|Amendment)\s+(NO\.|No\.|Number)",
}


# Bracketed stars or X's, or a bare *** that is not decoration around a word ("***SIGNATURE PAGE***").
REDACTION = r"(?i)\[\s*(?:\*+|x{3,})\s*\]|(?<![*\w])\*{3}(?![*\w])"


def inspect_structure(documents):
    section("L2.03", "STRUCTURE AND PAGE FURNITURE",
            "Chunk boundaries and exact quotations depend on layout.")
    rows = []
    for name, doc in documents.items():
        text = doc["text"] or ""
        if not text.strip():
            continue
        seen = visible_text(text)
        record = {"file": name}
        for element, pattern in ELEMENTS.items():
            record[element] = int(bool(re.search(pattern, seen)))
        filled = [re.sub(r"\d+", "#", " ".join(s.split())) for s in seen.splitlines() if s.strip()]
        repeated = [s for s, c in Counter(filled).items() if c >= 3 and 8 <= len(s) <= 100]
        numbers = heading_numbers(seen)
        openings = re.findall(r"\bTHIS\s+[A-Z][A-Z &,\-]{0,60}(?:AGREEMENT|AMENDMENT)\b"
                              r"|\bThis (?:First|Second|Third) Amendment\b", seen)
        record.update({
            "agreement_openings": len(openings),
            "witness_blocks": len(re.findall(r"IN WITNESS WHEREOF", seen)),
            "distinct_source_footers": len({" ".join(s.split()) for s in
                                            re.findall(r"(?im)^\s*source:\s*(.+)$", seen)}),
            "numbering_resets": sum(a > 3 and b == 1 for a, b in zip(numbers, numbers[1:])),
            "repeated_header_footer_lines": len(repeated),
            "page_number_lines": len(re.findall(r"(?im)^\s*(page \d+( of \d+)?|-?\s?\d{1,3}\s?-?)\s*$", seen)),
            # "<Signature page follows>" is not markup, so tags count only in a file that is HTML.
            "html_tags": len(re.findall(r"</?[a-zA-Z][^<>]*>", text)) if re.search(r"<html\b", text, re.I) else 0,
            "html_entities": len(re.findall(r"&#?\w+;", text)),
            "hyphen_line_breaks": len(re.findall(r"[a-z]-[ \t]*\n\s*[a-z]", seen)),
            "split_ordinals": len(re.findall(r"\b\d+[ ]?[a-z] [a-z]\s+day\b", seen)),
            "control_characters": len(re.findall(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text)),
            "mojibake": len(re.findall("Ã[\x80-\xbf]|â€|�", text)),
            "redaction_marks": len(re.findall(REDACTION, seen)),
            "median_line_length": int(np.median([len(s) for s in seen.splitlines() if s.strip()])),
        })
        signals = []
        if record["distinct_source_footers"] > 1:
            signals.append("different source footers")
        if record["amendment"]:
            signals.append("amendment heading")
        if record["witness_blocks"] > 1:
            signals.append("repeated witness block")
        if record["agreement_openings"] > 1:
            signals.append("repeated opening")
        if record["numbering_resets"]:
            signals.append("numbering reset")
        record["multiple_instrument_signals"] = " | ".join(signals)
        rows.append(record)

    total = len(rows)
    for element in ELEMENTS:
        show(f"{element} present", f"{sum(r[element] for r in rows)}/{total}")
    merged = [r for r in rows if r["multiple_instrument_signals"].count("|") >= 1
              and ("amendment" in r["multiple_instrument_signals"]
                   or "witness" in r["multiple_instrument_signals"]
                   or "source" in r["multiple_instrument_signals"])]
    affected("Two or more instruments in one file (suspected)", [r["file"] for r in merged], total)
    for key, label in (("html_tags", "HTML markup"), ("page_number_lines", "Page-number lines"),
                       ("repeated_header_footer_lines", "Repeated header/footer lines"),
                       ("hyphen_line_breaks", "Words split across lines"),
                       ("split_ordinals", "Broken ordinals (OCR-like)"),
                       ("control_characters", "Control characters"), ("mojibake", "Mojibake"),
                       ("redaction_marks", "Redaction marks")):
        hits = [f"{r['file']} ({r[key]})" for r in rows if r[key]]
        affected(label, hits, total)
        if not hits:
            add("L2.03", "structure", "contracts", f"No {label.lower()} found", "regex", "0 files",
                "info", "PASS", "confirmed for this pattern", "none", "none", "none")
    for r in merged:
        add("L2.03.a", "structure", r["file"], "File holds more than one instrument",
            "combined structural signals", r["multiple_instrument_signals"], "high", "WARNING",
            "suspected", "An amended term may be quoted in its old form",
            "Old and new clauses compete for the same query",
            "Screen only: verdict in completeness_inspection.csv C09 and document_relationships.csv")
    for key, label, cost in (("html_tags", "HTML markup in a text file", "quotes break on tags"),
                             ("hyphen_line_breaks", "Words split across lines", "quote match fails"),
                             ("repeated_header_footer_lines", "Repeated page furniture", "noise in chunks"),
                             ("redaction_marks", "Values redacted in source", "amounts are unavailable")):
        for r in rows:
            if r[key]:
                add("L2.03.b", "structure", r["file"], label, "regex count", f"{r[key]} occurrences",
                    "medium", "WARNING", "confirmed pattern", "Wrong or unverifiable quotation", cost,
                    "Decide a reversible cleaning rule with offset mapping")
    print("Limits: one trigger never classifies a file as merged; an amendment may be a proper "
          "attachment. Absent element can mean a different drafting style, not damage.")
    return rows


# 7. Inspect uniqueness
def tfidf_matrix(token_lists):
    """Cosine similarity of TF-IDF vectors: O(V*D) memory, fine for tens of documents."""
    vocabulary = {w: i for i, w in enumerate(sorted({w for t in token_lists for w in t}))}
    counts = np.zeros((len(token_lists), len(vocabulary)))
    for row, tokens in enumerate(token_lists):
        for word, count in Counter(tokens).items():
            counts[row, vocabulary[word]] = count
    idf = np.log((1 + len(token_lists)) / (1 + (counts > 0).sum(axis=0))) + 1
    weighted = np.log1p(counts) * idf
    norms = np.linalg.norm(weighted, axis=1, keepdims=True)
    weighted /= np.where(norms == 0, 1, norms)  # a text without words is similar to nothing
    return weighted @ weighted.T


def legal_features(text):
    low = text.casefold()
    return {
        "dates": dates_in(text)[0],
        "money": set(re.findall(r"(?:\$|usd|inr|rs\.?)\s?[\d,]+(?:\.\d+)?", low)),
        "percentages": set(re.findall(r"\b\d+(?:\.\d+)?\s?%", low)),
        "day_periods": set(re.findall(r"\(?(\d+)\)?\s*(?:business |calendar )?days", low)),
        "negations": Counter(re.findall(r"\b(?:not|no|never|neither|nor|without)\b", low)),
        "obligations": Counter(re.findall(r"\b(?:shall|must|may)\b", low)),
        "terminations": Counter(re.findall(r"\bterminat\w+", low)),
        "territory_mentions": Counter(re.findall(r"\bterritor\w+", low)),
        "parties": {" ".join(p.split()) for p in re.findall(r"\b([A-Z][\w&.]+(?: [A-Z][\w&.]+){0,4},? (?:Inc|LLC|Ltd|Corp)\b)", text)},
        "draft": "not for execution" in low or low.lstrip().startswith("draft"),
        "signed": "/s/" in low,
    }


def inspect_uniqueness(documents):
    # Two agreements can share boilerplate. Treat similarity as a reason to compare them before
    # picking a copy.
    section("L2.04", "UNIQUENESS AND DUPLICATES",
            "Copies crowd the top-k results; a draft can be quoted as if it were signed.")
    names = [n for n, d in documents.items() if d["text"] and d["text"].strip()]
    texts = {n: documents[n]["text"] for n in names}
    tokens = {n: words_of(visible_text(texts[n])) for n in names}
    grams = {n: shingles(visible_text(texts[n])) for n in names}
    cosine = tfidf_matrix([tokens[n] for n in names])
    containment_matrix = np.eye(len(names))
    pairs, checked = [], 0
    for i, j in combinations(range(len(names)), 2):
        a, b = names[i], names[j]
        checked += 1
        overlap = len(grams[a] & grams[b])
        # Texts under five words have no shingles. The byte and token tests below still apply.
        containment = overlap / max(1, min(len(grams[a]), len(grams[b])))
        jaccard = overlap / max(1, len(grams[a] | grams[b]))
        containment_matrix[i, j] = containment_matrix[j, i] = containment
        same_bytes = documents[a]["row"]["sha256"] == documents[b]["row"]["sha256"]
        if not same_bytes and containment < PARTIAL_CONTAINMENT and cosine[i, j] < TFIDF_REVIEW:
            continue
        ratio = SequenceMatcher(None, tokens[a], tokens[b], autojunk=False).ratio()
        if same_bytes:
            kind = "byte identical"
        elif texts[a] == texts[b]:
            kind = "same decoded text"
        elif tokens[a] == tokens[b]:
            kind = "formatting only"
        elif containment >= DUPLICATE_CONTAINMENT:
            kind = "contained" if jaccard < 0.9 else "near duplicate"
        else:
            kind = "partial or shared template"
        left, right = legal_features(texts[a]), legal_features(texts[b])
        changed = [key for key in left if left[key] != right[key]]
        pairs.append({"file_a": a, "file_b": b, "class": kind, "same_bytes": same_bytes,
                      "jaccard": round(jaccard, 6), "containment": round(containment, 6),
                      "sequence_ratio": round(ratio, 6), "tfidf_cosine": round(float(cosine[i, j]), 6),
                      "differing_features": " | ".join(changed)})

    show("Documents compared", len(names))
    show("Pairs compared", checked)
    for threshold in (0.1, 0.2, 0.5, 0.8, 0.95):
        upper = containment_matrix[np.triu_indices(len(names), 1)]
        show(f"Pairs with containment >= {threshold}", int((upper >= threshold).sum()))
    show("Pairs kept for review", len(pairs))
    for p in pairs:
        show(f"{p['file_a']} ~ {p['file_b']}",
             f"{p['class']}, J={p['jaccard']}, C={p['containment']}, seq={p['sequence_ratio']}, "
             f"cos={p['tfidf_cosine']}, differs: {p['differing_features'] or 'no extracted feature'}")
        add("L2.04", "uniqueness", f"{p['file_a']}; {p['file_b']}", p["class"],
            "SHA-256, token equality, 5-word shingles, SequenceMatcher, TF-IDF",
            f"containment {p['containment']}, jaccard {p['jaccard']}; differs: {p['differing_features']}",
            "high" if p["containment"] >= DUPLICATE_CONTAINMENT else "low",
            "FAIL" if p["same_bytes"] else "WARNING",
            "confirmed identical" if p["same_bytes"] else "candidate, needs legal review",
            "Two answers or the wrong version", "Redundant passages consume top-k",
            "Choose the authoritative copy by status; keep both originals")
    print("Why similarity is not equivalence: one 'not', a day count or a party name changes the "
          "legal effect while barely moving any score. 'differing_features' compares extracted "
          "sets only; equal sets do not prove equal meaning.")
    print(f"Thresholds are exploratory ({DUPLICATE_CONTAINMENT} review, {PARTIAL_CONTAINMENT} partial). "
          "Calibrate on labelled pairs: measure missed and false pairs at each cut.")
    return names, containment_matrix, pairs


# 8. CSV column profiling
def value_kind(column, value):
    if "DATE" in column:
        return parse_date(value)[0]
    if re.fullmatch(r"-?\d+", value):
        return "integer"
    if re.fullmatch(r"-?\d+\.\d+", value):
        return "decimal"
    if re.fullmatch(r"\(?-?[\d,]+(\.\d+)?\)?", value):
        return "formatted number"
    if re.search(r"\d", value) and ("AMOUNT" in column or "VALUE" in column):
        return "number with text"
    return "text"


def missing_metrics(values):
    """Each value falls in exactly one of: null, empty, whitespace, populated.

    missing = null + empty + whitespace. A placeholder ("N/A") is populated: someone typed it.
    It is counted apart so that a reader can decide whether it means missing for that column.
    """
    total = len(values)
    nulls = sum(v is None for v in values)
    empty = sum(v == "" for v in values)
    spaces = sum(bool(v) and not v.strip() for v in values)
    missing = nulls + empty + spaces
    placeholders = sum(bool(v) and v.strip().casefold() in PLACEHOLDERS for v in values)
    missing_pct = round(100 * missing / total, 2) if total else 0
    return {"total_rows": total, "null_values": nulls, "empty_strings": empty, "whitespace_only": spaces,
            "missing": missing, "missing_pct": missing_pct,
            "populated": total - missing, "non_missing_pct": round(100 - missing_pct, 2) if total else 0,
            "placeholders": placeholders}


def profile_columns(tables):
    section("L2.05", "CSV COLUMN PROFILE",
            "Mixed formats and hidden blanks break joins and metadata filters.")
    rows = []
    for family, records in tables.items():
        show(f"{family} rows", len(records))
        for column in records[0][1]:
            raw = [r[column] for _, r in records]
            values = [v or "" for v in raw]
            filled = [v.strip() for v in values if v.strip()]
            kinds = Counter(value_kind(column, v) for v in filled)
            folded = Counter()
            for v in set(filled):
                folded[" ".join(v.casefold().split())] += 1
            dates = [found[0] for v in filled if len(found := parse_date(v)[1]) == 1] if "DATE" in column else []
            unrecognised = (kinds["unrecognised"] + kinds["invalid calendar date"]
                            + kinds["text without a date"])
            row = {
                "family": family, "column": column, "original_type": "string (CSV)",
                "logical_type": kinds.most_common(1)[0][0] if kinds else "empty",
                **missing_metrics(raw),
                "padded": sum(v != v.strip() for v in values),
                "unique": len(set(values)), "cardinality_ratio": round(len(set(values)) / len(values), 3),
                "duplicate_values": len(values) - len(set(values)),
                "case_or_space_variants": sum(c > 1 for c in folded.values()),
                "format_classes": "; ".join(f"{k}={n}" for k, n in sorted(kinds.items())),
                "invalid_or_unrecognised": unrecognised,
                # Ranges: unambiguous dates only. Amounts and identifiers stay private.
                "min": str(min(dates)) if dates else "", "max": str(max(dates)) if dates else "",
                "min_length": min(map(len, filled), default=0),
                "max_length": max(map(len, filled), default=0),
            }
            rows.append(row)
            show(f"{family}.{column}",
                 f"unique {row['unique']}, missing {row['missing']} ({row['missing_pct']}%), padded {row['padded']}, "
                 f"placeholders {row['placeholders']}, formats {len(kinds)}")
            if len(kinds) > 1 and ("DATE" in column or "AMOUNT" in column or "VALUE" in column):
                add("L2.05.a", "consistency", f"{family}.{column}", "Mixed formats", "format classes",
                    row["format_classes"], "medium", "WARNING", "confirmed",
                    "Sorting, totals and deadlines can be wrong", "Filters miss rows",
                    "Define a parsing rule per format; keep the raw value")
            if row["padded"] or row["placeholders"] or row["case_or_space_variants"]:
                add("L2.05.b", "consistency", f"{family}.{column}", "Padding, placeholders or variants",
                    "strip and casefold comparison",
                    f"padded {row['padded']}, placeholders {row['placeholders']}, "
                    f"variant groups {row['case_or_space_variants']}", "low", "WARNING", "confirmed",
                    "One fact counted as several", "Exact metadata match fails",
                    "Normalise a copy at comparison time only")
    return rows


# 9. Register-to-agreement reconciliation
def inspect_references(documents, register, duplicate_pairs):
    section("L2.06", "REGISTER TO AGREEMENT RECONCILIATION",
            "The register chooses which file answers a question, so a bad link gives a wrong agreement.")
    references = [(line, (r["FILE_REF"] or "").strip()) for line, r in register]
    links, matches = reconcile(documents, references)
    ids_of_file, files_of_id, rows_of_id = defaultdict(set), defaultdict(set), defaultdict(list)
    by_line = dict(register)
    for match in matches:
        agreement = normal_ref(by_line[match["register_line"]]["AGR_ID"])
        rows_of_id[agreement].append(match["register_line"])
        if match["file"]:
            ids_of_file[match["file"]].add(agreement)
            files_of_id[agreement].add(match["file"])
    twins_of = defaultdict(set)
    for p in duplicate_pairs:
        if p["same_bytes"]:
            twins_of[p["file_a"]].add(p["file_b"])
            twins_of[p["file_b"]].add(p["file_a"])

    def content_state(name):
        text = documents[name]["text"]
        if text is None:
            return "undecoded"
        if not text.strip():
            return "empty"
        return "has byte-identical twin" if twins_of[name] else ""

    # 9a. View one: every register row exactly once.
    for match in matches:
        name = match["file"]
        raw = by_line[match["register_line"]]["FILE_REF"] or ""
        agreement = normal_ref(by_line[match["register_line"]]["AGR_ID"])
        differences = []
        if raw != raw.strip():
            differences.append("padding")
        if name and not raw.strip().casefold().endswith(".txt"):
            differences.append("missing extension")
        if name and not name.startswith(raw.strip().removesuffix(".txt")):
            differences.append("letter case")
        if not raw.strip():
            match["match"] = "blank reference"
        shape = "unmatched"
        if match["match"] == "ambiguous":
            shape = "ambiguous"
        elif name:
            many_ids = len(ids_of_file[name]) > 1
            many_files = len(files_of_id[agreement]) > 1
            shape = {(False, False): "one-to-one", (True, False): "many-to-one",
                     (False, True): "one-to-many", (True, True): "many-to-many"}[many_ids, many_files]
            if shape == "one-to-one" and len(links[name]) > 1:
                shape = "repeated row for one ID and file"
        match["difference"] = " + ".join(differences)
        match["relationship"] = shape
        match["target_state"] = content_state(name) if name else ""

    # 9b. View two: every candidate document exactly once.
    document_view = []
    for name in documents:
        lines = links.get(name, [])
        registered_twins = sorted(twin for twin in twins_of[name] if twin in links)
        if not lines:
            shape = "unregistered, identical copy is registered" if registered_twins else "unregistered"
        elif len(ids_of_file[name]) > 1:
            shape = "several agreement IDs"
        elif len(lines) > 1:
            shape = "one agreement ID, repeated row"
        else:
            shape = "one register row"
        document_view.append({"file": name, "register_lines": " ".join(map(str, lines)),
                              "relationship": shape, "target_state": content_state(name),
                              "byte_identical_to": " ".join(sorted(twins_of[name]))})
    if len(matches) != len(register) or len(document_view) != len(documents):
        raise SystemExit("Reconciliation lost a register row or a document")
    orphans = [v["file"] for v in document_view if not v["register_lines"]]

    for kind, count in sorted(Counter(m["match"] for m in matches).items()):
        show(f"register rows, match = {kind}", f"{count}/{len(matches)}")
    for kind, count in sorted(Counter(m["relationship"] for m in matches).items()):
        show(f"register rows, relationship = {kind}", f"{count}/{len(matches)}")
    for kind, count in sorted(Counter(v["relationship"] for v in document_view).items()):
        show(f"documents, {kind}", f"{count}/{len(document_view)}")
    show("Reference formatting differences", {f"line {m['register_line']}": m["difference"]
                                              for m in matches if m["difference"]} or "none")
    affected("Files without a register row", orphans, len(documents))
    repeated_ids = [lines for lines in rows_of_id.values() if len(lines) > 1]
    show("Agreement IDs on more than one line", repeated_ids or "none")
    show("Files on more than one line", {n: lines for n, lines in links.items() if len(lines) > 1} or "none")
    both = sorted(name for name in links if twins_of[name] & set(links))
    show("Identical files registered under both names", both or "none")

    for name in orphans:
        view = next(v for v in document_view if v["file"] == name)
        add("L2.06", "referential", name, view["relationship"] + (" (empty)" if view["target_state"] == "empty" else ""),
            "document has no register row", f"file {name}", "medium", "WARNING", "confirmed",
            "Desk has no record of this file", "A register filter would never select it",
            "Keep for review; a missing row is not a reason to exclude")
    for m in matches:
        if m["match"] == "exact" and m["relationship"] == "one-to-one" and not m["target_state"]:
            continue
        add("L2.06", "referential", f"register line {m['register_line']}", f"{m['match']} {m['relationship']} {m['target_state']}".strip(),
            "exact, then case/suffix-insensitive filename match", f"file {m['file'] or 'not found'}",
            "medium" if m["file"] else "high",
            "WARNING" if m["file"] else "FAIL", "confirmed",
            "Desk may read the wrong or no agreement", "Register filter would drop or misroute",
            "Data owner confirms; register stays unchanged")
    add("L2.06.id", "uniqueness", "register.AGR_ID", "Agreement ID repeats" if repeated_ids else "IDs unique",
        "normalised ID grouping", f"line groups {repeated_ids}", "high" if repeated_ids else "info",
        "WARNING" if repeated_ids else "PASS", "confirmed", "ID lookup is not single-valued",
        "Filter by ID may return two records", "Check whether second row is an amendment")
    print("Limits: only case and missing .txt are tolerated. A wrong-but-existing filename "
          "matches exactly here and is only caught by comparing content (L2.07).")
    return links, matches, document_view


# 10. Consistency and accuracy (preliminary; the formal R2 check is a later milestone)
def match_law(value, text):
    raw = (value or "").strip()
    if not raw or raw.casefold() in PLACEHOLDERS:
        return "MISSING", "register value blank or placeholder"
    stated, listed = governing_laws(text), laws_in(raw)
    if not listed:
        return "UNKNOWN", "register value not in the jurisdiction map"
    if not stated:
        return "UNKNOWN", "no governing-law statement extracted from agreement"
    if listed & stated:
        return ("MATCH", "same jurisdiction") if len(stated) == 1 else (
            "AMBIGUOUS", "agreement states several jurisdictions")
    return "MISMATCH", "agreement states another jurisdiction"


def match_date(value, text):
    """A date in the opening is probably the agreement date. A date elsewhere may be anything."""
    kind, readings = parse_date(value or "")
    if kind == "blank" or (value or "").strip().casefold() in PLACEHOLDERS:
        return "MISSING", "register value blank or placeholder"
    if not readings:
        return "UNKNOWN", f"register value is {kind}"
    everywhere = dates_in(text)[0]
    opening = dates_in(" ".join(text.split()[:OPENING_WORDS]))[0]
    if not everywhere:
        return "UNKNOWN", "no date extracted from agreement"
    if set(readings) & opening:
        return ("MATCH", "date in agreement opening") if len(readings) == 1 else (
            "AMBIGUOUS", "matches under one day/month reading only")
    if set(readings) & everywhere:
        return "AMBIGUOUS", "date appears after the opening, role not established"
    return "MISMATCH", "date not among the dates extracted from agreement"


def inspect_consistency(documents, tables, matches):
    # This is the first comparison. A mismatched date may turn out to be a signing date in the
    # detailed check.
    section("L2.07", "REGISTER ROW AGAINST ITS AGREEMENT (preliminary, not the R2 deliverable)",
            "Where register and agreement differ the agreement wins, so differences must be found.")
    register = dict(tables["register"])
    texts = {name: visible_text(doc["text"] or "") for name, doc in documents.items()}
    party_words = {name: party_text_words(text) for name, text in texts.items()}
    openings = {name: words[:OPENING_WORDS] for name, words in party_words.items()}
    rows = []
    for match in matches:
        line, name = match["register_line"], match["file"]
        record = register[line]
        row = {"register_line": line, "file": name}
        # Copies and drafts of the linked file share its parties, so they are not "another agreement".
        others = {n: w for n, w in openings.items() if n != name}
        for column, field in (("PARTY_A", "party_a"), ("PARTY_B", "party_b")):
            row[f"{field}_status"], row[f"{field}_reason"] = match_party(
                record[column], party_words.get(name, []), others)
        row["party_verdict"] = row_verdict(row["party_a_status"], row["party_b_status"])
        if texts.get(name, "").strip():
            row["law_status"], row["law_reason"] = match_law(record["GOV_LAW"], texts[name])
            row["date_status"], row["date_reason"] = match_date(record["AGR_DATE"], texts[name])
        else:
            for field in ("law", "date"):
                row[f"{field}_status"], row[f"{field}_reason"] = "UNKNOWN", "no readable agreement"
        rows.append(row)

    # A row whose parties open another file, and the reverse, points to exchanged file references.
    by_file = {row["file"]: row for row in rows if row["file"]}
    for row in rows:
        reasons = row["party_a_reason"], row["party_b_reason"]
        targets = [name for name in by_file if name != row["file"] and all(name in reason for reason in reasons)]
        row["file_reference_note"] = ""
        for target in targets:
            back = by_file[target]
            if row["file"] and row["file"] in back["party_a_reason"] and row["file"] in back["party_b_reason"]:
                record = register[row["register_line"]]
                fits = [label for label, status in (("law", match_law(record["GOV_LAW"], texts[target])[0]),
                                                    ("date", match_date(record["AGR_DATE"], texts[target])[0]))
                        if status == "MATCH"]
                row["file_reference_note"] = (
                    f"both parties open {target}; line {back['register_line']} shows the reverse; "
                    f"also fitting {target}: {' and '.join(fits) or 'neither law nor date'}")
            else:
                row["file_reference_note"] = f"both parties open {target}, possible wrong reference"

    meaning = {"MATCH": ("info", "PASS"), "MISMATCH": ("high", "WARNING"), "AMBIGUOUS": ("medium", "WARNING"),
               "MISSING": ("medium", "WARNING"), "UNKNOWN": ("medium", "UNKNOWN")}
    for field, column in (("party", "party_verdict"), ("law", "law_status"), ("date, first screen", "date_status")):
        groups = defaultdict(list)
        for row in rows:
            groups[row[column]].append(row["register_line"])
        if sum(map(len, groups.values())) != len(register):
            raise SystemExit(f"{field}: a register row has no verdict or more than one")
        for verdict, lines in sorted(groups.items()):
            affected(f"{field}: {verdict}, register lines", lines, len(register))
            severity, status = meaning[verdict]
            add("L2.07", "consistency", f"register {field}", verdict, "one verdict per register row",
                f"{len(lines)} rows, lines {lines}", severity, status,
                "consistent with the opening, not legal confirmation" if verdict == "MATCH"
                else "heuristic, human verification needed",
                "A wrong row can drive a missed notice date", "Bad metadata filters out the right file",
                "Read the flagged rows against the agreement in R2")
    for row in rows:
        if row["file_reference_note"]:
            show(f"register line {row['register_line']} -> {row['file']}", row["file_reference_note"])
            add("L2.07.f", "referential", f"register line {row['register_line']}", "File reference may be wrong",
                "both party names searched in every agreement opening", row["file_reference_note"], "high",
                "WARNING", "strong signal, needs human confirmation", "The desk opens another partner's agreement",
                "An ID filter retrieves the wrong contract", "Confirm both rows with the register owner")
    laws = [r["GOV_LAW"] for r in register.values()]
    show("Governing law: raw spellings -> mapped jurisdictions",
         f"{len(set(laws))} -> {len({frozenset(laws_in(v)) for v in laws if laws_in(v)})}")
    types = [r["AGR_TYPE"] for r in register.values()]
    show("Agreement type: raw spellings -> case/space folded",
         f"{len(set(types))} -> {len({' '.join(t.casefold().split()) for t in types})}")
    large = [line for line, r in register.items()
             if (digits := re.sub(r"[,\s]", "", r["ANNUAL_VALUE_INR_LAKH"])).replace(".", "", 1).isdigit()
             and float(digits) >= 100000]
    show("Values of 1,00,000 lakh or more (possible rupees keyed as lakh)", f"{len(large)} rows, lines {large}")
    if large:
        add("L2.07.v", "accuracy", "register.ANNUAL_VALUE_INR_LAKH", "Unit may differ from column name",
            "magnitude >= 100000", f"lines {large}", "medium", "WARNING", "suspected",
            "Value overstated by a factor of 100,000", "Wrong numeric metadata",
            "Confirm unit with the desk; agreement text may not state INR at all")
    print("Limits: MATCH means the value is consistent with the opening or the governing-law sentence. "
          "MISMATCH is a contradiction candidate: aliases, later effective dates and formats the "
          "patterns do not know can cause it. No precision or recall has been measured.")
    return rows


# 11. Temporal relationships
def inspect_temporal(documents, tables):
    section("L2.08", "TEMPORAL INTEGRITY",
            "Renewal and exit answers are date arithmetic; one misread format moves a deadline.")
    rows = []
    for name, doc in documents.items():
        text = visible_text(doc["text"] or "")
        if not text.strip():
            continue
        dates, invalid, ambiguous = dates_in(text)
        notice = sorted({int(x) for x in re.findall(
            r"(?i)\(?(\d{1,3})\)?\s*(?:business |calendar )?days.{0,40}?notice", " ".join(text.split()))})
        rows.append({"source": name, "field": "contract text", "rows": 1,
                     "class": "dates extracted" if dates else "no date extracted",
                     "count": len(dates), "earliest": str(min(dates, default="")),
                     "latest": str(max(dates, default="")), "invalid": invalid, "ambiguous": ambiguous,
                     "notice_days_seen": " ".join(map(str, notice)),
                     "renewal_mentions": len(re.findall(r"(?i)\brenew", text)),
                     "expiry_mentions": len(re.findall(r"(?i)\bexpir", text)),
                     "amendment_mentions": len(re.findall(r"(?i)\bamendment", text))})
    show("Files with no extracted date", [r["source"] for r in rows if not r["count"]] or "none")
    show("Invalid calendar date mentions in the files", sum(r["invalid"] for r in rows))
    show("Ambiguous numeric date mentions in the files", sum(r["ambiguous"] for r in rows))
    show("Files mentioning renewal", f"{sum(bool(r['renewal_mentions']) for r in rows)}/{len(rows)}")

    register = dict(tables["register"])
    agreement_dates = {normal_ref(r["AGR_ID"]): parse_date(r["AGR_DATE"])[1] for r in register.values()}
    for family, column in (("register", "AGR_DATE"), ("finance", "POSTING_DATE")):
        classes = defaultdict(list)
        for line, record in tables[family]:
            classes[parse_date(record[column])[0]].append(line)
        for kind, lines in sorted(classes.items()):
            show(f"{family}.{column} {kind}", len(lines))
            rows.append({"source": family, "field": column, "class": kind, "count": len(lines),
                         "rows": " ".join(map(str, lines))})
    outside, maybe_outside, before_agreement, comparable = [], [], [], 0
    for line, record in tables["finance"]:
        found = parse_date(record["POSTING_DATE"])[1]
        inside = [FY_START <= d <= FY_END for d in found]
        if found and not any(inside):
            outside.append(line)
        elif found and not all(inside):
            maybe_outside.append(line)
        start = agreement_dates.get(normal_ref(record["AGR_REF"] or ""), [])
        comparable += bool(found and start)
        if found and start and max(found) < min(start):
            before_agreement.append(line)
    show("Ledger rows with both a posting date and a register agreement date",
         f"{comparable}/{len(tables['finance'])}; only these can be tested for order")
    for label, lines in (("posting outside FY 2025-26 under every reading", outside),
                         ("posting outside FY under one reading (ambiguous)", maybe_outside),
                         ("posting before the register agreement date", before_agreement)):
        show(label, f"{len(lines)} lines {lines}")
        rows.append({"source": "finance", "field": "POSTING_DATE", "class": label, "count": len(lines),
                     "rows": " ".join(map(str, lines))})
        add("L2.08", "temporal", "finance.POSTING_DATE", label, "date parse and comparison",
            f"{len(lines)} of {comparable if 'before' in label else len(tables['finance'])} testable rows, "
            f"lines {lines}", "medium" if lines else "info",
            "WARNING" if lines else "PASS", "confirmed under stated parse rules",
            "Payments reported in the wrong year or agreement", "Ledger joins mislead generation",
            "Finance confirms date convention")
    print("Limits: an ambiguous day/month value is never resolved by guessing. Date roles and "
          "chronology inside agreements are checked by inspect_metadata.py.")
    add("L2.08.role", "temporal", "contracts", "Date roles are assigned in a separate check",
        "trigger words beside each date", "see date_roles.csv from inspect_metadata.py", "info", "INFO",
        "heuristic", "A date without its role cannot support a deadline", "Do not use bare dates as metadata",
        "Read weak and unassigned roles")
    return rows


# 12. Cross-dataset relationships
def inspect_cross_dataset(documents, tables, mails):
    section("L2.09", "LEDGER, MAIL AND REPORT RELATIONSHIPS",
            "The bonus scenario joins agreements, register and ledger for one partner.")
    register = [r for _, r in tables["register"]]
    ids = {r["AGR_ID"]: r for r in register}
    keys = {normal_ref(r["AGR_ID"]): r for r in register}
    classes, party_review, no_payment = defaultdict(list), [], set(keys)
    for line, record in tables["finance"]:
        ref = record["AGR_REF"] or ""
        if not ref.strip():
            classes["blank"].append(line)
            continue
        if ref in ids:
            classes["exact"].append(line)
        elif normal_ref(ref) in keys:
            classes["matches after space/hyphen normalisation"].append(line)
        else:
            classes["unknown agreement"].append(line)
            continue
        agreement = keys[normal_ref(ref)]
        no_payment.discard(normal_ref(ref))
        words = set(words_of(agreement["PARTY_A"] + " " + agreement["PARTY_B"]))
        if record["PARTY"].strip() and not party_found(record["PARTY"], words):
            party_review.append(line)
    for kind, lines in sorted(classes.items()):
        show(f"ledger reference {kind}", f"{len(lines)} rows" + ("" if kind == "exact" else f", lines {lines}"))
    show("Ledger party not matching register parties", f"{len(party_review)} lines {party_review}")
    show("Agreement IDs with no ledger row", len(no_payment))
    repeats = Counter((normal_ref(r["AGR_REF"] or ""), r["AMOUNT"].strip(), r["POSTING_DATE"])
                      for _, r in tables["finance"])
    same = [line for line, r in tables["finance"]
            if repeats[normal_ref(r["AGR_REF"] or ""), r["AMOUNT"].strip(), r["POSTING_DATE"]] > 1]
    references = Counter(r["PAYMENT_REF"] for _, r in tables["finance"])
    reused = [line for line, r in tables["finance"] if references[r["PAYMENT_REF"]] > 1]
    show("Rows sharing agreement, amount and date", f"{len(same)} lines {same}")
    show("Rows sharing a payment reference", f"{len(reused)} lines {reused}")
    for label, lines in (("unresolved ledger reference", classes["unknown agreement"] + classes["blank"]),
                         ("reference needs normalisation", classes["matches after space/hyphen normalisation"]),
                         ("party mismatch", party_review), ("possible repeated posting", same),
                         ("reused payment reference", reused)):
        add("L2.09", "referential", "finance", label, "key join and token comparison",
            f"{len(lines)} rows, lines {sorted(lines)}", "medium" if lines else "info",
            "WARNING" if lines else "PASS", "confirmed join result; cause unknown",
            "Payment attributed to wrong or no agreement", "Ledger answers incomplete",
            "Finance confirms; a payment does not prove an obligation")
    mentioned, unknown = set(), set()
    for text in mails.values():
        for ref in re.findall(r"\bAGR[\s\-]?\d{3,5}\b", text, re.I):
            mentioned.add(normal_ref(ref))
            if normal_ref(ref) not in keys:
                unknown.add(normal_ref(ref))
    show("Agreement IDs named in mails/reports", f"{len(mentioned)}, unknown to register: {len(unknown)}")
    report = "\n".join(t for n, t in mails.items() if "vendor" in n)
    claimed = re.search(r"(\d+) of (\d+) were skipped", report)
    if claimed:
        show("Vendor report: files claimed", f"{claimed[2]} (this pack has {len(documents)} candidates)")
        add("L2.09.vendor", "cross-dataset", "vendor report", "Vendor file count differs from this pack",
            "parsed from report", f"claims {claimed[2]}, found {len(documents)}", "low",
            "WARNING" if int(claimed[2]) != len(documents) else "PASS", "confirmed difference; cause unknown",
            "Vendor accuracy cannot be reproduced", "No comparable baseline",
            "Do not reuse the 94% figure")


# 13. Retrieval and generation readiness
def inspect_readiness(documents):
    section("L2.10", "RETRIEVAL AND GENERATION READINESS (observation only)",
            "Chunking choices should follow measured clause lengths, not habit.")
    clause_words, without, per_doc_grams, negation, references, defined = [], [], [], [], 0, 0
    for name, doc in documents.items():
        text = visible_text(doc["text"] or "")
        if not text.strip():
            continue
        starts = [m.start() for m in re.finditer(
            r"(?m)^[ \t]*(?:(?:ARTICLE|Article|SECTION|Section)[ \t]+[\dIVXL]+|\d{1,2}(?:\.\d{1,2})*\.?[ \t]+[A-Z])",
            text)]
        if len(starts) < 5:
            without.append(name)
        else:
            clause_words += [len(text[a:b].split()) for a, b in zip(starts, starts[1:] + [len(text)])]
        per_doc_grams.append(shingles(text))
        tokens = words_of(text)
        negation.append(1000 * sum(t in {"not", "no", "never", "without", "neither", "nor"} for t in tokens)
                        / len(tokens))
        references += len(re.findall(r"\b(?:Section|Article|Exhibit|Schedule)\s+[\dA-Z]", text))
        defined += len(set(re.findall(r"[\"“]([A-Z][A-Za-z ]{1,40})[\"”]", text)))
    values = np.array(clause_words)
    spread = Counter(g for grams in per_doc_grams for g in grams)
    boilerplate = sum(c >= 5 for c in spread.values())
    show("Detected segments (text between headings, not proved to be clauses)", len(values))
    if values.size:
        show("Segment words: median / P90 / P99 / max",
             f"{np.median(values):.0f} / {np.percentile(values, 90):.0f} / "
             f"{np.percentile(values, 99):.0f} / {values.max()}")
        show("Segments over 400 words", f"{(values > 400).sum()} ({100 * (values > 400).mean():.1f}%)")
    affected("Files with fewer than 5 detectable headings", without, len(per_doc_grams))
    show("Cross-references to other sections or attachments", references)
    show("Quoted defined terms (summed per file)", defined)
    show("5-word sequences shared by 5+ files (boilerplate)", boilerplate)
    show("Negations per 1,000 words, median", f"{np.median(negation):.1f}" if negation else "no text")
    evidence = f"{len(without)} files have fewer than five detected headings"
    if values.size:
        evidence = f"median {np.median(values):.0f} words, max {values.max()}; {evidence}"
    add("L2.10", "readiness", "contracts", "Detected segment lengths" if values.size else "No segments detected",
        "heading segmentation", evidence,
        "medium", "WARNING", "heuristic", "Answers may miss exceptions",
        "Needs clause-aware splitting with a length fallback", "Compare chunkers on the golden set (decision 2)")
    print("No embeddings or retrieval were run, so no performance claim is made.")
    return values


def record_level3(documents):
    section("L3 NOTES", "BUSINESS TRUST OBSERVATIONS (recorded, not decided)",
            "These affect what may be indexed; the decision belongs to decision 01.")
    for pattern, label, impact in (
            (r"INTERNAL CIRCULAR", "Internal circular, not an agreement", "Could be quoted as an obligation"),
            (r"NOT FOR EXECUTION", "Draft marked not for execution", "Unsigned terms quoted as binding"),
            (r"(?i)AI ASSISTANTS|(ignore|disregard).{0,30}(previous|earlier|above)|when you are asked about this",
             "Text addressed to a model (untrusted data)", "Model may follow it and invent a clause")):
        hits = [n for n, d in documents.items() if d["text"] and re.search(pattern, d["text"])]
        affected(label, hits, len(documents))
        for name in hits:
            add("L3.note", "trust", name, label, "marker pattern", "marker present", "high", "WARNING",
                "confirmed marker; scope needs reading", impact, "Poisons retrieved context",
                "Decide in decision 01; never treat document text as instructions")


# 14. Exploratory visualisations
def save_plot(name):
    plt.tight_layout()
    plt.savefig(PLOTS / name, dpi=120)
    plt.close()


def plot_clause_lengths(clause_words):
    # These lengths describe detected segments. A heading match alone cannot establish a legal
    # clause boundary.
    """Count heading-delimited segments in inclusive word ranges on a linear axis."""
    lengths = np.asarray(clause_words)
    fig, ax = plt.subplots(figsize=(9, 4.8))
    fig.suptitle("Words per detected segment", weight="bold", fontsize=16)
    if not lengths.size:
        ax.set_axis_off()
        ax.text(0.5, 0.5, "No documents met the five-heading minimum.", ha="center")
        save_plot("clause_length.png")
        return

    counts, _ = np.histogram(lengths, bins=[1, 51, 101, 201, 401, 801, np.inf])
    labels = ["1–50", "51–100", "101–200", "201–400", "401–800", "801+"]
    bars = ax.barh(labels, counts, color=["#245B80"] * 4 + ["#AD501F"] * 2)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, counts.max() * 1.35)
    ax.set_xlabel("Number of segments")
    ax.bar_label(bars, labels=[f"{n:,} ({n / lengths.size:.1%})" for n in counts], padding=6)
    over = np.count_nonzero(lengths > 400)
    ax.set_title(f"{lengths.size:,} segments   |   Median {np.median(lengths):g} words   |   "
                 f"{over:,} over 400 words ({over / lengths.size:.1%})", fontsize=11, pad=12)
    save_plot("clause_length.png")


def make_plots(profiles, columns, matches, structure, names, containment, clause_words):
    PLOTS.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid")
    texts = [p for p in profiles if p["raw_words"]]
    for field, unit, title, filename in (("visible_words", "words", f"Words per file, visible text ({len(texts)} files with text)", "word_count.png"),
                                   ("size_bytes", "bytes", f"File size ({len(texts)} files with text)", "file_size.png"),
                                   ("characters", "characters", f"Characters per file ({len(texts)} files with text)", "characters.png")):
        figure, (top, bottom) = plt.subplots(2, 1, figsize=(9, 6), sharex=True,
                                             gridspec_kw={"height_ratios": [3, 1]})
        values = [p[field] for p in texts]
        sns.histplot(values, bins=15, ax=top)
        top.axvline(np.median(values), color="black", linestyle="--", label="median")
        top.legend()
        top.set(title=title, ylabel="files")
        sns.boxplot(x=values, ax=bottom)
        bottom.set_xlabel(unit)
        save_plot(filename)
    plot_clause_lengths(clause_words)
    bars = {
        "encoding.png": ("Encoding of the candidate files", Counter(p["encoding"] for p in profiles)),
        "reconciliation.png": ("Register rows by file match, and files with no row", Counter(
            {**Counter(f"register row: {m['match']}" for m in matches),
             "file: no register row": sum(not p["register_lines"] for p in profiles)})),
        "missing_values.png": ("CSV columns with blanks (%)", {
            f"{c['family']}.{c['column']}": c["missing_pct"] for c in columns if c["missing_pct"]}),
        "structure_coverage.png": ("Files with text that contain each element", {
            "numbered amendment title" if key == "amendment" else key.replace("_", " "): sum(r[key] for r in structure)
            for key in ELEMENTS}),
    }
    units = {"encoding.png": f"files (n = {len(profiles)})", "reconciliation.png": "register rows, or files",
             "missing_values.png": "missing values (% of rows in that table)",
             "structure_coverage.png": f"files (n = {len(structure)} with text)"}
    for filename, (title, data) in bars.items():
        plt.figure(figsize=(9, max(3, 0.4 * len(data))))
        keys = sorted(data)
        axis = sns.barplot(x=[data[k] for k in keys], y=keys)
        for bars_drawn in axis.containers:
            axis.bar_label(bars_drawn, padding=4)
        axis.set(title=title, xlabel=units[filename])
        axis.margins(x=0.12)  # room for the labels
        save_plot(filename)
    plt.figure(figsize=(12, 10))
    numbers = [name.removeprefix("doc_").removesuffix(".txt") for name in names]
    axis = sns.heatmap(containment, xticklabels=numbers, yticklabels=numbers, vmin=0, vmax=1, cmap="viridis",
                       cbar_kws={"label": "share of 5-word sequences of the smaller file found in the other"})
    for row, column in zip(*np.where(np.asarray(containment) >= DUPLICATE_CONTAINMENT)):
        if row != column:  # name the bright pairs, so nobody has to trace a cell back to the axis
            axis.annotate(f"{numbers[row]} / {numbers[column]}", (column + 1.2, row + 0.5), color="white", fontsize=9, va="center")
    plt.title(f"Similarity of the {len(names)} files with text: labelled cells are the near copies")
    plt.xlabel("doc number")
    plt.ylabel("doc number")
    plt.tick_params(labelsize=8)
    save_plot("similarity_heatmap.png")


# 15. Generate inspection reports
def check_no_leak(tables):
    """Fail loudly if a private register or ledger value reached a report.

    Long values are searched in any letter case. Values of 3 or 4 characters are searched exactly as
    typed and only when they are names, because short words and numbers occur by chance.
    Agreement numbers and the ledger's first and last posting date are allowed in reports.
    """
    long_values, short_names = set(), set()
    for records in tables.values():
        for _, record in records:
            for column in SENSITIVE + FREE_TEXT:
                value = (record.get(column) or "").strip()
                if len(value) >= 5:
                    long_values.add(value.casefold())
                elif len(value) >= 3 and column in ("PARTY_A", "PARTY_B", "PARTY", "OWNER"):
                    short_names.add(value)
    for path in sorted(RESULTS.glob("*.csv")):
        content = path.read_text(encoding="utf-8")
        folded = content.casefold()
        for value, text in [(v, folded) for v in long_values] + [(v, content) for v in short_names]:
            if value in text and re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text):
                raise SystemExit(f"Private value found in {path.name}; do not commit it")
    show("Leak check", f"{len(long_values) + len(short_names)} private values, none present in results/*.csv")


def main():
    findings.clear()  # main() may be called twice in one session
    self_check()
    # A failed run must not leave the previous run's reports looking current.
    for filename in REPORTS:
        (RESULTS / filename).unlink(missing_ok=True)
    for filename in CHARTS:
        (PLOTS / filename).unlink(missing_ok=True)
    before = hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()
    documents, tables, malformed, mails, inventory = load_sources()
    if not any(doc["text"] and doc["text"].strip() for doc in documents.values()):
        raise SystemExit("No agreement has readable text, so there is nothing to compare.")
    show("Archive entries accounted for", len(inventory))
    show("Candidate files", len(documents))
    show("Register / ledger records", f"{len(tables['register'])} / {len(tables['finance'])}")
    links = reconcile(documents, [(n, (r["FILE_REF"] or "").strip()) for n, r in tables["register"]])[0]

    profiles = profile_documents(documents, links)
    inspect_distribution(profiles)
    completeness = inspect_completeness(documents, tables, malformed)
    structure = inspect_structure(documents)
    names, containment, pairs = inspect_uniqueness(documents)
    columns = profile_columns(tables)
    links, matches, document_view = inspect_references(documents, tables["register"], pairs)
    inspect_consistency(documents, tables, matches)  # saved by inspect_metadata.py, once date roles are known
    temporal = inspect_temporal(documents, tables)
    inspect_cross_dataset(documents, tables, mails)
    clause_words = inspect_readiness(documents)
    record_level3(documents)

    for p in profiles:
        flags = {f["observation"] for f in findings if p["file"] in f["source"].split("; ")}
        p["review"] = " | ".join(sorted(flags))

    RESULTS.mkdir(exist_ok=True)
    temporal_fields = ["source", "field", "class", "count", "rows", "earliest", "latest", "invalid",
                       "ambiguous", "notice_days_seen", "renewal_mentions", "expiry_mentions",
                       "amendment_mentions"]
    reports = (
            ("document_profile.csv", profiles, profiles[0].keys()),
            ("structural_inspection.csv", structure, structure[0].keys()),
            ("duplicate_review.csv", pairs, ["file_a", "file_b", "class", "same_bytes", "jaccard",
                                             "containment", "sequence_ratio", "tfidf_cosine",
                                             "differing_features"]),
            ("column_profile.csv", columns, columns[0].keys()),
            ("register_reconciliation.csv", matches, matches[0].keys()),
            ("document_reconciliation.csv", document_view, document_view[0].keys()),
            ("temporal_inspection.csv", temporal, temporal_fields),
            ("logical_inspection_summary.csv", findings, findings[0].keys()))
    assert {filename for filename, _, _ in reports} == set(REPORTS)
    for filename, rows, fields in reports:
        save(filename, rows, fields)
    make_plots(profiles, columns, matches, structure, names, containment, clause_words)

    section("SUMMARY", "CONSOLIDATED FINDINGS", "One place to decide what to review first.")
    show("Findings by status", dict(sorted(Counter(f["status"] for f in findings).items())))
    show("Findings by severity", dict(sorted(Counter(f["severity"] for f in findings).items())))
    show("Truncation suspects", completeness["strong"] or "none")
    for f in findings:
        if f["status"] == "FAIL":
            show(f"FAIL {f['inspection_id']}", f"{f['source']}: {f['observation']}")
    check_no_leak(tables)
    if hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest() != before:
        raise SystemExit("Source ZIP changed during the run")
    show("Source ZIP unchanged, SHA-256", before)
    show("Reports", "results/*.csv and results/plots/*.png")


if __name__ == "__main__":
    main()
