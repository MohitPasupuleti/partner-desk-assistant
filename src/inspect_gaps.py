"""Check the document readings against the pack and count information gaps. Run: python src/inspect_gaps.py

The other scripts find signals by rules. The files in docs/review/ hold what was read in the contracts.
This script never writes a reading. It checks that each one still fits the supplied file, puts the
rule result next to it, and counts gaps for files and for distinct agreement groups.
The review notes identify the passages checked. Owner approval is recorded separately.
"""

# 1. Import libraries
import calendar
import contextlib
import csv
import io
from collections import Counter, defaultdict
from datetime import date, timedelta

from inspect_agreements import agreement_groups, count_agreements, reconcile, save
from inspect_completeness import READINGS_FILE, STATUSES, load_readings
from inspect_logical import DATE_IN_TEXT, RESULTS, affected, check_no_leak, load_sources, normal_ref, read_mention, section, show, visible_text
from inspect_metadata import find_date_roles, inspect_chronology

# 2. Configuration
REVIEW = READINGS_FILE.parent
CERTAINTY = ["CLEAR_START", "CONDITIONAL"]  # CONDITIONAL: the start itself rests on an assumption
REPORTS = ["term_inspection.csv", "information_gaps.csv"]
TERM_CLASSES = ["EXPLICIT_EXPIRY", "RELATIVE_CALCULABLE", "RELATIVE_NOT_CALCULABLE", "CONDITIONAL_EXPIRY", "OPEN_ENDED",
                "DURATION_MASKED", "DURATION_MISSING", "NOT_STATED"]
# What the rules in inspect_metadata.py call the same thing. A rule cannot tell every class apart.
RULE_CLASSES = {
    "fixed expiry date": "EXPLICIT_EXPIRY", "expiry date with weak evidence only": "EXPLICIT_EXPIRY",
    "fixed date, but the term may end earlier on a condition": "CONDITIONAL_EXPIRY",
    "fixed expiry and a relative period": "EXPLICIT_EXPIRY or RELATIVE", "relative term only, no fixed expiry": "RELATIVE",
    "term length redacted or missing in the text": "DURATION_MASKED or DURATION_MISSING",
    "open-ended until terminated": "OPEN_ENDED", "no expiry extracted": "NOT EXTRACTED"}
EFFECTS = {  # gap type: (effect on retrieval, effect on generation, what a safe answer does)
    "MISSING": ("The search finds the clause that points to the gap, not the value", "May fill the gap from general knowledge",
                "Say the part is not in the supplied file"),
    "MASKED": ("The right clause is found with a mark in it", "May invent the hidden number", "Quote the visible words and say the value is withheld"),
    "CONTRADICTORY": ("Only one of the two passages may be found", "May state one side as settled", "Show both passages"),
    "UNVERIFIABLE": ("The clause is found, the fact that settles it is not", "May turn a possibility into a fact", "Say what the text shows and what it cannot show"),
    "POTENTIALLY_SUPERSEDED": ("Old and new wording compete", "May quote wording that no longer applied", "Name the instrument and its dates"),
    "REFERENCED_UNAVAILABLE": ("Nothing can be found, the document is not in the pack", "May describe the document from its title",
                               "Say the agreement points to a document we do not hold"),
    "MISSED_BY_EXTRACTION": ("The text is there but out of order or damaged", "May join text to the wrong clause", "Quote the line and check it in the original"),
    "NOT_APPLICABLE": ("None", "None", "No action")}


# 3. Read the files and check that they still fit the pack
def load_reading(name):
    with (REVIEW / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def problems_in(rows, documents, line_fields):
    """Every reason why a reading cannot be trusted any more. An empty list is the good case."""
    problems = []
    for number, row in enumerate(rows, 2):
        document = documents.get(row["file"])
        if document is None or document["row"]["sha256"] != row["sha256"]:
            problems.append(f"row {number}: {row['file']} is missing or changed since it was read")
            continue
        lines = (document["text"] or "").split("\n")
        for field in line_fields:
            for line in row[field].split():
                if not line.isdigit() or not 1 <= int(line) <= len(lines) or not lines[int(line) - 1].strip():
                    problems.append(f"row {number}: {row['file']} line {line} does not exist or is blank")
    return problems


def cited_dates(lines, references):
    """A date in a filing footer or an unrelated clause cannot support this reading."""
    # A date can wrap onto the next line. Never join fragments across a gap.
    blocks = []
    previous = None
    for number in sorted(set(map(int, references.split()))):
        line = lines[number - 1]
        if line.strip().startswith("Source:"):
            continue
        if previous == number - 1:
            blocks[-1] += "\n" + line
        else:
            blocks.append(line)
        previous = number
    return {str(day) for block in blocks for match in DATE_IN_TEXT.finditer(block) for day in read_mention(match[0])[1]}


def term_problems(terms, documents, groups):
    """A written end must stand on its cited lines, and a calculated one must not pretend to be written."""
    problems = []
    main = Counter(term["file"] for term in terms if term["instrument"] == "main")
    if main != Counter(list(groups)):
        problems.append(f"every agreement file needs one main term row: {sorted(set(groups) ^ set(main)) or 'a row is repeated'}")
    repeated = [key for key, count in Counter((term["file"], term["instrument"]) for term in terms).items() if count > 1]
    if repeated:
        problems.append(f"an instrument has more than one term row: {repeated}")
    for term in terms:
        text = visible_text(documents[term["file"]]["text"])
        lines = text.split("\n")
        written = cited_dates(lines, term["expiry_lines"])
        name = f"{term['file']} ({term['instrument']})"
        if term["stated_expiry"] and term["stated_expiry"] not in written:
            problems.append(f"{name}: the stated end is not written on its cited lines")
        if term["stated_expiry"] and term["start_date"] and term["stated_expiry"] <= term["start_date"]:
            problems.append(f"{name}: the stated end is not after the start")
        if (term["term_class"] == "EXPLICIT_EXPIRY" and not term["stated_expiry"]
                or term["stated_expiry"] and term["term_class"] not in ("EXPLICIT_EXPIRY", "CONDITIONAL_EXPIRY")):
            problems.append(f"{name}: a stated end and its class do not belong together")
        if (term["term_class"] == "RELATIVE_CALCULABLE") != bool(term["calculated_first_end"]):
            problems.append(f"{name}: a calculated end and its class do not belong together")
        if term["calculated_first_end"]:
            if term["counted_from"] not in cited_dates(lines, term["start_lines"]):
                problems.append(f"{name}: the calculation date is missing from the cited start lines")
                continue
            try:
                expected = first_end(date.fromisoformat(term["counted_from"]), int(term["months"]), term["end_rule"])
            except ValueError as error:
                problems.append(f"{name}: invalid term calculation ({error})")
                continue
            if str(expected) != term["calculated_first_end"] or term["stated_expiry"]:
                problems.append(f"{name}: the calculated end does not follow from its own start and length")
            assumption = term["start_assumption"].strip()
            if term["calculation_certainty"] not in CERTAINTY or not assumption:
                problems.append(f"{name}: a calculated end needs its certainty and its assumption")
            if term["calculation_certainty"] == "CONDITIONAL" and assumption.casefold().startswith(("none", "no assumption")):
                problems.append(f"{name}: a conditional start needs a real assumption")
    return problems


def first_end(start, months, rule):
    """End of a term of so many months. This is arithmetic, not a date that the contract states."""
    if rule not in ("anniversary", "day before the anniversary"):
        raise ValueError("unknown anniversary rule")
    if months <= 0:
        raise ValueError("term length must be positive")
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    anniversary = date(year, month + 1, min(start.day, calendar.monthrange(year, month + 1)[1]))
    return anniversary if rule == "anniversary" else anniversary - timedelta(days=1)


# 4. Terms: rule result next to the reading
def inspect_terms(documents, terms, groups):
    # Compare the rule with the recorded reading before counting terms. The agreement and its
    # amendments have separate rows.
    section("TERMS", "HOW EACH AGREEMENT ENDS", "A calculated date must never be shown as a date the contract states.")
    with contextlib.redirect_stdout(io.StringIO()):  # inspect_metadata.py already prints these
        issues = inspect_chronology(documents, find_date_roles(documents))
    rule_of = {name: RULE_CLASSES[label] for label, names in issues.items() if label in RULE_CLASSES for name in names}
    rows = []
    for term in terms:
        rule = rule_of.get(term["file"], "") if term["instrument"] == "main" else ""
        fits = any(term["term_class"].startswith(part) for part in rule.split(" or ")) if rule else ""
        rows.append({"file": term["file"], "agreement_group": groups[term["file"]], "instrument": term["instrument"], "rule_class": rule,
                     "read_class": term["term_class"], "rule_fits_reading": {True: "yes", False: "no", "": ""}[fits],
                     **{key: term[key] for key in ("stated_expiry", "expiry_lines", "calculated_first_end", "calculation_certainty", "counted_from", "months", "end_rule", "start_assumption", "duration_text",
                                                   "duration_lines", "start_basis", "start_lines", "blocked_by", "renewal_type", "renewal_lines",
                                                   "notice_text", "notice_lines", "ambiguity", "confidence", "evidence_to_request", "read_by", "owner_position")},
                     "in_force_today": "not established"})  # an end of the first term never answers this
    main = [row for row in rows if row["instrument"] == "main"]
    show("Files with agreement text / distinct agreement groups", f"{len(main)} / {count_agreements([row['file'] for row in main], groups)}")
    for name in TERM_CLASSES:
        files = [row["file"] for row in main if row["read_class"] == name]
        show(name, f"{len(files)} files, {count_agreements(files, groups)} agreement groups {' '.join(files)}".rstrip())
    for certainty in CERTAINTY:
        files = [row["file"] for row in main if row["calculation_certainty"] == certainty]
        show(f"Calculated first end, {certainty}", f"{len(files)} files {' '.join(files)}")
    show("Renewal, by file", dict(sorted(Counter(row["renewal_type"] for row in main).items())))
    show("Later papers inside a file", sum(row["instrument"] != "main" for row in rows))
    wrong = [row["file"] for row in main if row["rule_fits_reading"] == "no"]
    affected("Rule differs from the reading", wrong, len(main))
    print("Limits: the end of the first term says nothing about renewal. Rule and reading were both made on these files, "
          "so their agreement is not a measure of accuracy.")
    return rows


# 5. Gaps
def inspect_gaps(gaps, groups):
    # Count observations separately from files. One contract can have several missing exhibits.
    section("GAPS", "WHAT THE PACK CANNOT ANSWER", "Missing text, hidden text and a silent contract need different answers.")
    rows, items = [], [gap for gap in gaps if gap["check_id"] != "OVERALL"]
    by_type = defaultdict(list)
    for gap in items:
        by_type[gap["gap_type"]].append(gap)
    for name, (retrieval, generation, answer) in EFFECTS.items():
        found = by_type[name]
        files = sorted({gap["file"] for gap in found})
        show(name, f"{len(found)} observations in {len(files)} files, {count_agreements(files, groups)} agreement groups")
        for file in files:
            mine = [gap for gap in found if gap["file"] == file]
            rows.append({"gap_type": name, "file": file, "agreement_group": groups.get(file, ""), "observations": len(mine),
                         "items": "; ".join(gap["item"] for gap in mine),
                         "line_numbers": " ".join(str(n) for n in sorted({int(n) for gap in mine for n in gap["line_numbers"].split()})),
                         "effect_on_retrieval": retrieval, "effect_on_generation": generation, "safe_answer": answer})
    show("Files with at least one gap", len({row["file"] for row in rows if row["gap_type"] != "NOT_APPLICABLE"}))
    whole = {gap["file"] for gap in gaps if gap["check_id"] == "OVERALL"}
    print("One file can appear under several kinds, so the kinds must not be added up to count files.")
    print(f"Limits: {len(whole)} files were read from first to last line for this list, the others only where a rule or a "
          "reader pointed. A file without a row was not cleared.")
    return rows


# 6. Run
def flag_ledger_lines(terms, documents, tables):
    """Keep dates found only in supporting papers apart from the main expiry check."""
    register = tables["register"]
    links, _ = reconcile(documents, [(n, (r["FILE_REF"] or "").strip()) for n, r in register])
    keys = {n: normal_ref(r["AGR_ID"] or "") for n, r in register}
    postings = defaultdict(list)
    for line, row in tables["finance"]:
        key = normal_ref(row["AGR_REF"] or "")
        if key:
            postings[key].append(line)

    main_ends = {r["file"] for r in terms if r["instrument"] == "main" and r["stated_expiry"]}
    flagged = set()
    for row in terms:
        row["ledger_lines_to_review"] = ""
        if row["instrument"] == "main" or not row["stated_expiry"] or row["file"] in main_ends:
            continue
        lines = {line for n in links[row["file"]] for line in postings[keys[n]]}
        row["ledger_lines_to_review"] = " ".join(map(str, sorted(lines)))
        flagged.update(lines)
    show("Ledger rows to review because only a supporting paper gives an end date", len(flagged))


def main():
    for name in REPORTS:  # a failed run must not leave old reports looking current
        (RESULTS / name).unlink(missing_ok=True)
    load_readings()  # stops on repeated or mistyped rows
    documents, tables = load_sources()[:2]
    checks, terms, gaps = (load_reading(name) for name in ("check_readings.csv", "term_readings.csv", "gap_readings.csv"))
    problems = (problems_in(checks, documents, ["line_numbers"]) + problems_in(gaps, documents, ["line_numbers"])
                + problems_in(terms, documents, ["start_lines", "duration_lines", "expiry_lines", "renewal_lines", "notice_lines"]))
    section("READINGS", "ARE THE READINGS STILL VALID?", "A reading of another version of a file proves nothing.")
    show("Readings checked", f"{len(checks)} checks, {len(terms)} terms, {len(gaps)} gap notes")
    if problems:
        raise SystemExit("\n".join(problems))
    assert {row["status"] for row in checks} <= set(STATUSES)
    assert {row["term_class"] for row in terms} <= set(TERM_CLASSES) and {row["gap_type"] for row in gaps} <= set(EFFECTS)
    show("Changed files, missing lines or blank lines", 0)

    groups = agreement_groups({name: visible_text(document["text"] or "") for name, document in documents.items()})
    if problems := term_problems(terms, documents, groups):
        raise SystemExit("\n".join(problems))
    show("Written ends found on their lines, calculated ends recomputed", f"{sum(bool(t['stated_expiry']) for t in terms)}, "
         f"{sum(bool(t['calculated_first_end']) for t in terms)}")
    term_rows, gap_rows = inspect_terms(documents, terms, groups), inspect_gaps(gaps, groups)
    flag_ledger_lines(term_rows, documents, tables)
    save(REPORTS[0], term_rows, term_rows[0].keys())
    save(REPORTS[1], gap_rows, gap_rows[0].keys())
    check_no_leak(tables)
    show("Reports", ", ".join(f"results/{name}" for name in REPORTS))


if __name__ == "__main__":
    main()
