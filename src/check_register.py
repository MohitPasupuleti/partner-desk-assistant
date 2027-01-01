"""R2: where the agreement register contradicts the agreement. Run: python src/check_register.py

results/register_check.csv withholds party names. The complete values go to
data/index/register_check_full.csv, which git ignores.

What the method misses: it compares only the file reference, parties, governing law and start date, never type,
territory or value. An unknown alias, a wrong name that opens no other agreement, and a date whose role the
patterns cannot read are held for a person, not reported. Patterns read English drafting; a clause they
misread can give a false finding or hide a real one.
"""

import contextlib
import io
import re
from collections import Counter

from ingest import ROOT
from inspect_agreements import reconcile, save
from inspect_identity import COMPANY_NAME, FUNCTION_WORDS, without_footers
from inspect_logical import (OPENING_WORDS, US_STATES, check_no_leak, governing_laws, load_sources, match_law,
                             party_text_words, visible_text)
from inspect_metadata import START_ROLES, find_date_roles, inspect_register_dates, register_date_verdict
from retrieve import normalize_id

FIELDS = ["agreement_id", "field", "register_value", "contract_value", "evidence"]
PARTIES = (("PARTY_A", "party_a"), ("PARTY_B", "party_b"))
HELD_BY_STATUS = {"AMBIGUOUS": "insufficient evidence", "MISSING": "missing information",
                  "UNKNOWN": "insufficient evidence", "OTHER_ROLE": "different date role"}
OPENS = "full name opens"


def opened_by(reason):
    """Other files the party's full name opens, according to the match_party reason."""
    return set(re.findall(r"doc_\d+\.txt", reason, re.I)) if OPENS in reason else set()


def check_file(row, record, texts, roles):
    """A file finding explains the other differences on this row."""
    # The summary note may mention just one of several matching files.
    targets = opened_by(row["party_a_reason"]) & opened_by(row["party_b_reason"])
    if not targets:
        return None
    if len(targets) > 1:
        return "held", "suspected incorrect reference"
    target = next(iter(targets))
    text = texts.get(target, "")
    dated = register_date_verdict(record["AGR_DATE"], text, [r for r in roles if r["file"] == target])
    fits = [label for label, status in (("law", match_law(record["GOV_LAW"], text)[0]),
                                        ("date", dated["date_status"])) if status == "MATCH"]
    if not fits:
        return "held", "suspected incorrect reference"
    evidence = f"both party names open {target}, not {row['file']}; {target} also fits {' and '.join(fits)}"
    return "found", row["file"], target, evidence


def law_names(text):
    names = {code: name.title().replace(" Of ", " of ") for name, code in US_STATES.items()}
    return " and ".join(sorted(names.get(law, law.title()) for law in governing_laws(text)))


def start_dates(name, roles):
    """[(ISO date, line, role)] the main instrument states clearly as agreement, effective or start date."""
    found = []
    for row in roles:
        role = next((r for r in (row["role"], row["second_role"]) if r in START_ROLES), "")
        if (role and row["file"] == name and row["instrument"] == "main" and row["readings"] == 1
                and row["evidence_strength"] == "strong"):
            found.append((row["date"], row["line_number"], role))
    return found


def other_company(text, matched):
    """(the only company in the opening unrelated to the matched party or "", its line)."""
    known = set(party_text_words(matched))
    names = {}
    for name in COMPANY_NAME.findall(" ".join(without_footers(text).split()[:OPENING_WORDS])):
        words = party_text_words(name)
        if (words and words[-1] not in FUNCTION_WORDS and " ".join(words) not in US_STATES
                and len("".join(words)) > 3 and not known & set(words)):
            names[tuple(words)] = name.strip(" ,")
    name = next(iter(names.values())) if known and len(names) == 1 else ""
    if not name:
        return "", None
    place = re.search(r"\s+".join(map(re.escape, name.split())), text)
    return name, text.count("\n", 0, place.start()) + 1 if place else None


def check_party(row, record, text):
    """("found", register value, contract value, evidence), ("held", class) or None."""
    wrong = [(column, key) for column, key in PARTIES
             if row[f"{key}_status"] == "MISMATCH" and opened_by(row[f"{key}_reason"])]
    if not wrong:
        if row["party_verdict"] == "MATCH":
            return None
        # A name that is simply not seen may be an alias we do not know.
        return "held", ("ambiguous identity" if row["party_verdict"] in ("MISMATCH", "AMBIGUOUS")
                        else HELD_BY_STATUS[row["party_verdict"]])
    matched = next((record[column] for column, key in PARTIES if row[f"{key}_status"] == "MATCH"), "")
    name, line = other_company(text, matched)
    if not name or not line:
        return "held", "ambiguous identity"
    reasons = "; ".join(f"{column} {row[f'{key}_reason']}" for column, key in wrong)
    return ("found", "; ".join(record[column].strip() for column, _ in wrong),
            name, f"{row['file']} line {line}: {reasons}")


def check_law(row, record, text):
    status = row["law_status"]
    if status == "MATCH":
        return None
    if status != "MISMATCH":
        return "held", HELD_BY_STATUS[status]
    law = law_names(text)
    if not law or not row["law_lines"]:
        return "held", "insufficient evidence"
    return ("found", record["GOV_LAW"].strip(), law,
            f"{row['file']}, governing law line {row['law_lines']}")


def check_date(row, record, roles):
    status = row["date_status"]
    if status == "MATCH":
        return None
    if status != "MISMATCH":
        return "held", HELD_BY_STATUS[status]
    starts = start_dates(row["file"], roles)
    if not starts:
        return "held", "insufficient evidence"
    return ("found", record["AGR_DATE"].strip(), " and ".join(sorted({day for day, _, _ in starts})),
            "; ".join(f"{row['file']} line {line} ({role})" for _, line, role in starts))


def check_row(row, record, texts, roles):
    """[(field, outcome)] for one register row."""
    if not row["file"]:
        return [("file", ("held", "unresolved reference"))]  # no agreement to contradict
    file_check = check_file(row, record, texts, roles)
    if file_check:
        return [("file", file_check)]
    text = texts.get(row["file"], "")
    return [("party", check_party(row, record, text)), ("law", check_law(row, record, text)),
            ("date", check_date(row, record, roles))]


def find_contradictions(register, texts, rows, roles):
    records = dict(register)
    ids = {line: normalize_id(record["AGR_ID"]) for line, record in register}
    bad = [line for line, agreement_id in ids.items() if not agreement_id]
    if bad:
        raise ValueError(f"Unusable agreement ID on register lines {bad}")
    found, held, seen = [], [], set()
    for row in sorted(rows, key=lambda r: r["register_line"]):
        line = row["register_line"]
        for field, outcome in check_row(row, records[line], texts, roles):
            if outcome is None:
                continue
            kind, *values = outcome
            if kind == "found" and (ids[line], field) not in seen:
                seen.add((ids[line], field))
                found.append({**dict(zip(FIELDS, [ids[line], field, *values])), "register_line": line})
            else:
                held.append({"register_line": line, "field": field,
                             "class": values[0] if kind == "held" else "duplicate record"})
    return found, held


def hide_parties(found):
    public = []
    for finding in found:
        row = {key: finding[key] for key in FIELDS}
        if row["field"] == "party":
            columns = " and ".join(re.findall(r"PARTY_[AB]", row["evidence"]))
            row["register_value"] = f"{columns} withheld, register line {finding['register_line']}"
            row["contract_value"] = "withheld, see evidence"
        public.append(row)
    return public


def plain_comparison(register, texts, links):
    """The naive first attempt, kept only to show what normalising saves."""
    flagged = set()
    for line, record in register:
        agreement_id = normalize_id(record["AGR_ID"])
        if not links.get(line):
            flagged.add((agreement_id, "file"))
            continue
        linked = texts.get(links[line], "").lower()
        for column, field in (("PARTY_A", "party"), ("PARTY_B", "party"), ("GOV_LAW", "law"), ("AGR_DATE", "date")):
            value = (record[column] or "").strip().lower()
            if value and value not in linked:
                flagged.add((agreement_id, field))
    return flagged


def main():
    ignore = ROOT / ".gitignore"
    if not ignore.exists() or "data/index/" not in ignore.read_text(encoding="utf-8").split():
        raise SystemExit("data/index/ is not in .gitignore, so complete values cannot be written there")
    documents, tables = load_sources()[:2]
    register = tables["register"]
    matches = reconcile(documents, [(line, (record["FILE_REF"] or "").strip()) for line, record in register])[1]
    files = {match["register_line"]: match["file"] for match in matches}
    roles = find_date_roles(documents)
    with contextlib.redirect_stdout(io.StringIO()):
        rows = inspect_register_dates(documents, tables, matches, files, roles)
    texts = {name: visible_text(doc["text"] or "") for name, doc in documents.items()}
    found, held = find_contradictions(register, texts, rows, roles)

    save("register_check.csv", hide_parties(found), FIELDS)
    (ROOT / "data/index").mkdir(parents=True, exist_ok=True)
    save(ROOT / "data/index/register_check_full.csv", [{key: f[key] for key in FIELDS} for f in found], FIELDS)
    check_no_leak(tables)

    print(f"Register rows: {len(register)}, rows with a finding: {len({f['register_line'] for f in found})}")
    print(f"Unique (ID, field) pairs: {len(found)}, distinct IDs: {len({f['agreement_id'] for f in found})}")
    print("Pairs per field:", dict(sorted(Counter(f["field"] for f in found).items())))
    for label in sorted({h["class"] for h in held}):
        places = [f"{h['register_line']} {h['field']}" for h in held if h["class"] == label]
        print(f"Held, {label}: {len(places)} (register line and field: {', '.join(places)})")
    print("Duplicate pairs prevented:", sum(h["class"] == "duplicate record" for h in held))
    mismatches = sum(row[key] == "MISMATCH" for row in rows for key in ("party_verdict", "law_status", "date_status"))
    print(f"Plain comparison pairs: {len(plain_comparison(register, texts, files))}; "
          f"normalised MISMATCH cells (party, law, date per row): {mismatches}; final pairs: {len(found)}")


if __name__ == "__main__":
    main()
