"""Edge cases for the completeness checks. Run: python tests/test_completeness.py

Every fixture is synthetic and in memory. The client archive is never opened here.
"""

import contextlib
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import inspect_completeness as completeness


# 1. Small builders
def source(text, sha="a"):
    return {"row": {"size_bytes": len(text or ""), "sha256": sha}, "text": text}


def inspect(text, name="doc_1.txt", **others):
    """Rows for one document, by check ID."""
    sources = {name: source(text), **{other: source(value) for other, value in others.items()}}
    rows = [row for row in completeness.inspect_all(sources) if row["file"] == name]
    return {row["check_id"]: row for row in rows}


OPENING = "SUPPLY AGREEMENT\n\nThis Agreement is made between Alpha and Beta, the parties.\n\n"
SECTIONS = "\n\n".join(f"{n}. Topic. The parties agree on topic number {n} in plain and simple words." for n in range(1, 7))
SIGNED = "\n\nIN WITNESS WHEREOF the parties have signed.\n\nBy: /s/ A Person\n"
WHOLE = OPENING + SECTIONS + SIGNED


# 2. Nothing to read
def test_empty_whitespace_and_formatting():
    for text in ("", " \n\t\n ", "-----\n\n=====\n\n12\n", "<html><p>&nbsp;</p></html>"):
        rows = inspect(text)
        assert rows["C01"]["status"] == rows["OVERALL"]["status"] == "EMPTY", repr(text)
        assert rows["C04"]["status"] == "NOT_APPLICABLE"
        assert rows["OVERALL"]["evidence_to_request"]


def test_unknown_encoding_is_not_empty():
    rows = inspect(None)
    assert {row["status"] for row in rows.values()} == {"UNKNOWN"} and len(rows) == 11
    assert rows["OVERALL"]["verification"] == "not possible"


def test_whole_document_is_never_called_complete():
    rows = inspect(WHOLE)
    assert rows["OVERALL"]["status"] == "NO_ISSUES_DETECTED"
    assert rows["OVERALL"]["evidence_to_request"] == ""


# 3. Beginning and ending
def test_truncated_ending():
    cut = OPENING + SECTIONS + "\n\n7. Liability. As stated in Section 12 the seller will pay all losses and expenses"
    rows = inspect(cut)
    assert rows["C04"]["status"] == rows["C06"]["status"] == "SUSPECTED_INCOMPLETE"
    assert rows["C04"]["evidence_strength"] == "strong" and "12" in rows["C04"]["observation"]
    # One signal alone stays weak and does not decide the file.
    listed = inspect(WHOLE + "\nThe parts of the machine are the wheels, the stand and")
    assert listed["C04"]["evidence_strength"] == "weak"
    two = inspect(OPENING + SECTIONS + "\n\n7. Liability. The seller will pay all losses and expenses")["C04"]
    assert two["observation"].count(";") == 1 and two["status"] == "SUSPECTED_INCOMPLETE"
    assert listed["OVERALL"]["status"] == "NO_ISSUES_DETECTED"


def test_missing_beginning():
    rows = inspect("and shall pay the fee on time.\n\n" + "\n\n".join(f"{n}. Topic. Some words here." for n in range(4, 9)))
    assert rows["C03"]["status"] == "SUSPECTED_INCOMPLETE"


# 4. Numbering and references
def test_numbering_gap_needs_a_citation():
    gap = WHOLE.replace("4. Topic", "Topic").replace("number 4", "number four")
    assert inspect(gap)["C05"]["evidence_strength"] == "weak" and "missing: 4" in inspect(gap)["C05"]["observation"]
    cited = gap.replace("number 2", "number 2 under Section 4 hereof")
    assert inspect(cited)["C05"]["status"] == "SUSPECTED_INCOMPLETE"


def test_statute_is_not_an_internal_reference():
    text = WHOLE.replace("number 2", "number 2 under Section 9 of the Clean Air Act and 21 C.F.R. Section 12, "
                                     "and Section 3 of this Agreement")
    row = inspect(text)["C06"]
    assert row["status"] == "NO_ISSUES_DETECTED"
    assert "resolved 1," in row["evidence"] and "external 2," in row["evidence"]
    found = completeness.find_citations("as set out in Sections 4, 5(a) and 9 (Fees) hereof")
    assert [citation["number"] for citation in found] == ["4", "5(a)", "9"]


# 5. Attachments
def test_missing_attachment():
    text = WHOLE.replace("number 2", "number 2 as listed in Exhibit A attached hereto")
    row = inspect(text)["C07"]
    assert row["status"] == "SUSPECTED_INCOMPLETE" and "suspected missing: Exhibit A" in row["observation"]
    body = "\n\nSold parts and their prices are listed on this page for both parties.\n"
    assert inspect(text + "\nEXHIBIT A" + body)["C07"]["status"] == "NO_ISSUES_DETECTED"
    assert "title only" in inspect(text + "\nEXHIBIT A\n\nPrice List\n")["C07"]["observation"]
    assert "different heading" in inspect(text + "\nSCHEDULE A" + body)["C07"]["observation"]
    assert "masked" in inspect(text + "\nEXHIBIT A\n\nPrices\n\n[***]\n")["C07"]["observation"]
    picture = inspect(text + "\nEXHIBIT A\n\nThe drawing of the machine is shown here for both parties.\n[graphic omitted]\n")["C07"]
    assert picture["status"] == "REVIEW_REQUIRED" and "picture lost" in picture["observation"]
    omitted = inspect(text + "\n[The exhibits have been omitted from this copy]\n")["C07"]
    assert omitted["status"] == "SUSPECTED_INCOMPLETE" and "explicitly omitted" in omitted["observation"]  # a reading confirms, not the rule
    twin = inspect(text, **{"doc_2.txt": text + "\nEXHIBIT A" + body})["C07"]
    assert "present in another file (doc_2.txt)" in twin["observation"]
    # A federal appendix is not an attachment of this contract.
    law = WHOLE.replace("number 2", "number 2 and 29 CFR Part 471 Appendix A to Subpart A")
    assert inspect(law)["C07"]["status"] == "NOT_APPLICABLE"


# 6. Pages
def pages(numbers):
    return "\n".join(f"Some words of the contract stand here.\n\n- {n} -\n" for n in numbers)


def test_page_markers():
    assert inspect(WHOLE)["C08"]["status"] == "NOT_APPLICABLE"
    assert inspect(OPENING + pages([1, 2, 3]))["C08"]["status"] == "NO_ISSUES_DETECTED"
    gap = inspect(OPENING + pages([1, 2, 5, 6]))["C08"]
    assert gap["status"] == "REVIEW_REQUIRED" and "gap 2 to 5" in gap["observation"]
    assert "restart" in inspect(OPENING + pages([1, 2, 3, 1, 2]))["C08"]["observation"]
    assert "alongside" in inspect(OPENING + pages([2, 3, 3, 4, 4, 5]))["C08"]["observation"]
    short = OPENING + "Words.\nPage 1 of 4\nWords.\nPage 2 of 4\n"
    assert inspect(short)["C08"]["evidence_strength"] == "strong"


# 7. Several instruments
def test_repeated_signatures_and_amendment():
    amendment = ("\nAMENDMENT NO. 2\n\nThis Second Amendment is effective as of October 1, 2018. The clause that previously "
                 "read:\n\n\"{}\"\n\nnow reads:\n\n\"The parties agree on nothing.\"" + SIGNED)
    padding = "The seller keeps careful records of every delivery made. " * 70
    same = WHOLE + padding + amendment.format("The parties agree on topic number 2 in plain and simple words.")
    row = inspect(same)["C09"]
    assert row["status"] == "REVIEW_REQUIRED" and row["evidence_strength"] == "strong"
    assert "exact 1" in row["evidence"] and "missing" not in row["observation"]
    changed = WHOLE + padding + amendment.format("The parties agree on topic number 2 in long and simple words.")
    assert completeness.compare_earlier_wording(changed)[0]["verdict"] == "near"
    other = WHOLE + padding + amendment.format("Buyer may cancel any purchase order without giving reasons whatsoever")
    assert completeness.compare_earlier_wording(other)[0]["verdict"] == "no match"
    assert inspect(WHOLE)["C09"]["status"] == "NO_ISSUES_DETECTED"


# 8. Redactions
def test_redactions():
    text = WHOLE.replace("number 2", "number 2 at a price of $[***] per unit") + "\n(e) [***]\n\n(f) [XXXX]\n"
    row = inspect(text)["C10"]
    assert row["status"] == "REVIEW_REQUIRED"
    assert row["observation"].startswith("3 marks: 1 inside a readable clause, 2 covering")
    assert inspect(WHOLE + "\n*****SIGNATURE PAGE FOLLOWS***\n")["C10"]["status"] == "NO_ISSUES_DETECTED"


# 9. Reading verdicts
def test_reading_is_tied_to_the_file():
    key = ("doc_1.txt", "C04")
    completeness.READINGS[key] = {"sha256": "abc", "status": "SUSPECTED_INCOMPLETE", "evidence_strength": "strong",
                                  "line_numbers": "9", "reason": "read", "owner_position": "pending review"}
    try:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            changed = completeness.inspect_all({"doc_1.txt": source(WHOLE, "xyz")})[3]
            rows = completeness.inspect_all({"doc_1.txt": source(WHOLE, "abc")})
        read, overall = rows[3], rows[-1]
        assert changed["status"] == "NO_ISSUES_DETECTED" and "NOTICE" in output.getvalue()
        assert read["status"] == "SUSPECTED_INCOMPLETE" and read["verification"] == completeness.READ
        # The rule result stays visible next to the reading, in the row and in the overall status.
        assert read["rule_status"] == "NO_ISSUES_DETECTED" == overall["rule_status"]
        assert overall["status"] == "SUSPECTED_INCOMPLETE" and overall["owner_position"] == "pending review"
    finally:
        del completeness.READINGS[key]


def test_no_reading_claims_more_than_the_owner_said():
    accepted = {file for (file, _), row in completeness.load_readings().items() if row["owner_position"] != "pending review"}
    assert accepted == {"doc_4857.txt", "doc_3147.txt", "doc_9132.txt", "doc_5288.txt", "doc_8051.txt"}


def test_status_vocabulary():
    assert completeness.inspect_all({}) == []


def test_acceptance_belongs_to_the_deciding_check():
    accepted = {"sha256": "abc", "evidence_strength": "strong", "line_numbers": "9", "reason": "read",
                "owner_position": "classification accepted by a person"}
    for check, status, expected in (("C04", "SUSPECTED_INCOMPLETE", accepted["owner_position"]), ("C05", "NO_ISSUES_DETECTED", "pending review")):
        completeness.READINGS["doc_1.txt", check] = {**accepted, "status": status}
        completeness.READINGS["doc_1.txt", "C07"] = {**accepted, "status": "SUSPECTED_INCOMPLETE", "owner_position": "pending review"}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                assert completeness.inspect_all({"doc_1.txt": source(WHOLE, "abc")})[-1]["owner_position"] == expected, check
        finally:
            del completeness.READINGS["doc_1.txt", check], completeness.READINGS["doc_1.txt", "C07"]


# With a hidden fee, we can still see the clause. With a missing schedule, we may lose the whole rule.
def test_omitted_values_are_not_omitted_schedules():
    """Both use the word omitted. Only an absent schedule proves that a part of the document is not here."""
    masked = "Portions of the exhibits have been omitted and filed separately.\n\n" + WHOLE.replace("number 2", "number 2 at a price of [***]")
    rows = inspect(masked)
    assert rows["C10"]["status"] == "REVIEW_REQUIRED" and "explicitly omitted" not in rows["C07"]["observation"]
    assert rows["OVERALL"]["status"] == "REVIEW_REQUIRED"
    left_out = WHOLE + "\nPrices are in Schedule A.\n[The schedules described below have been omitted.]"
    assert "explicitly omitted" in inspect(left_out)["C07"]["observation"]
    for text in ("Certain terms in these exhibits were omitted", "The exhibits contain confidential information that has been omitted",
                 "No exhibits have been omitted.", "The schedules shall not be omitted.", "In the exhibits, pricing has been omitted.",
                 "Certain figures in the schedules have been omitted."):
        assert not completeness.says_omitted(text), text


def test_first_matching_status_wins():
    row = lambda check, status, strength: {"check_id": check, "status": status, "evidence_strength": strength,
                                           "verification": completeness.RULE, "evidence_to_request": ""}
    clean, weak = row("C01", "NO_ISSUES_DETECTED", "none"), row("C04", "SUSPECTED_INCOMPLETE", "weak")
    suspected, confirmed = row("C05", "SUSPECTED_INCOMPLETE", "strong"), row("C07", "CONFIRMED_INCOMPLETE", "confirmed")
    review = row("C10", "REVIEW_REQUIRED", "confirmed")
    status = lambda *rows: completeness.overall([clean, *rows])["status"]
    assert status(weak) == "NO_ISSUES_DETECTED" and status(weak, review) == "REVIEW_REQUIRED"
    assert status(review, suspected) == "SUSPECTED_INCOMPLETE" and status(review, suspected, confirmed) == "CONFIRMED_INCOMPLETE"


def test_a_changed_or_lost_contract_stops_the_run():
    names = ("RESULTS", "PLOTS", "ZIP_PATH", "load_sources", "load_readings")
    old = {name: getattr(completeness, name) for name in names}
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        (folder / "pack.zip").write_bytes(b"")
        completeness.RESULTS = completeness.PLOTS = folder
        completeness.ZIP_PATH = folder / "pack.zip"
        completeness.load_readings = lambda: {("doc_1.txt", "C04"): {"sha256": "abc"}}
        try:
            for sources in ({"doc_1.txt": source(WHOLE, "xyz")}, {}):
                (folder / completeness.REPORT).write_text("old report")
                completeness.load_sources = lambda: (sources, {})
                try:
                    completeness.main()
                except SystemExit as error:
                    assert "read them again: doc_1.txt" in str(error)
                else:
                    raise AssertionError("a reading of another text was accepted")
                assert not (folder / completeness.REPORT).exists()
        finally:
            completeness.READINGS.clear()
            for name, value in old.items():
                setattr(completeness, name, value)


def test_a_repeated_or_unknown_reading_stops_the_run():
    old, header = completeness.READINGS_FILE, "file,check_id,status\n"
    good = "SUSPECTED_INCOMPLETE"
    with tempfile.TemporaryDirectory() as folder:
        completeness.READINGS_FILE = Path(folder) / "check_readings.csv"
        try:
            for rows, accepted in ((f"doc_1.txt,C07,{good}\ndoc_1.txt,C08,{good}\n", True), (f"doc_1.txt,C07,{good}\n" * 2, False),
                                   (f"doc_1.txt,C7,{good}\n", False), ("doc_1.txt,C07,SUSPECTED\n", False)):
                completeness.READINGS_FILE.write_text(header + rows)
                try:
                    completeness.load_readings()
                    assert accepted, rows
                except SystemExit:
                    assert not accepted, rows
        finally:
            completeness.READINGS_FILE = old


if __name__ == "__main__":
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            try:
                test()
                print("PASS", name)
            except Exception as error:
                failed += 1
                print("FAIL", name, type(error).__name__, error)
    raise SystemExit(f"{failed} failed" if failed else 0)
