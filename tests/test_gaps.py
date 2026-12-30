"""Edge cases for inspect_gaps.py, check_privacy.py and the agreement counts. Run: python tests/test_gaps.py

Every fixture is synthetic and in memory. The client archive is never opened here.
"""

import contextlib
import io
import sys
import tempfile
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import check_privacy
import inspect_gaps as gaps
from inspect_agreements import agreement_groups, count_agreements

WORDS = " ".join(f"word{number}" for number in range(200))


# 1. Files and agreements are different counts
def test_a_copy_and_a_draft_are_files_but_not_agreements():
    texts = {"doc_1.txt": WORDS, "doc_2.txt": WORDS, "doc_3.txt": "DRAFT v3 " + WORDS, "doc_4.txt": WORDS[::-1], "doc_5.txt": "  ",
             "doc_6.txt": "INTERNAL CIRCULAR. This note is not an\nagreement."}
    groups = agreement_groups(texts)
    assert count_agreements(texts, groups) == 2
    assert count_agreements(["doc_2.txt", "doc_3.txt"], groups) == 1
    assert "doc_5.txt" not in groups and "doc_6.txt" not in groups


# 2. Calculated ends are arithmetic with a stated rule
def test_first_end_of_a_term():
    assert gaps.first_end(date(2020, 1, 20), 60, "day before the anniversary") == date(2025, 1, 19)
    assert gaps.first_end(date(2003, 12, 23), 36, "anniversary") == date(2006, 12, 23)
    assert gaps.first_end(date(2020, 2, 29), 12, "anniversary") == date(2021, 2, 28)
    assert gaps.first_end(date(2019, 8, 31), 6, "anniversary") == date(2020, 2, 29)
    assert gaps.first_end(date(2020, 12, 1), 12, "anniversary") == date(2021, 12, 1)


def test_no_reading_shows_a_calculated_date_as_stated():
    for row in gaps.load_reading("term_readings.csv"):
        assert not (row["stated_expiry"] and row["calculated_first_end"]), row["file"]
        assert (row["term_class"] == "RELATIVE_CALCULABLE") == bool(row["calculated_first_end"]), row["file"]
        assert row["term_class"] != "RELATIVE_NOT_CALCULABLE" or row["blocked_by"], row["file"]


# 3. A reading is void when the file or the line is not there
def test_stale_readings_are_reported():
    documents = {"doc_1.txt": {"row": {"sha256": "abc"}, "text": "first\n\nthird"}}
    row = {"file": "doc_1.txt", "sha256": "abc", "line_numbers": "1 3"}
    assert gaps.problems_in([row], documents, ["line_numbers"]) == []
    assert gaps.problems_in([{**row, "sha256": "other"}], documents, ["line_numbers"])
    assert gaps.problems_in([{**row, "file": "doc_9.txt"}], documents, ["line_numbers"])
    for bad in ("2", "4", "0", "x"):
        assert gaps.problems_in([{**row, "line_numbers": bad}], documents, ["line_numbers"]), bad


def test_gap_counts_are_observations_and_files():
    gap = {"file": "doc_1.txt", "check_id": "C07", "gap_type": "MISSING", "item": "a", "line_numbers": "3"}
    notes = [gap, {**gap, "line_numbers": "9 3"}, {**gap, "file": "doc_2.txt"}, {**gap, "check_id": "OVERALL"}]
    with contextlib.redirect_stdout(io.StringIO()):
        rows = gaps.inspect_gaps(notes, {"doc_1.txt": "doc_1.txt", "doc_2.txt": "doc_1.txt"})
    assert [(row["file"], row["observations"], row["line_numbers"]) for row in rows] == [("doc_1.txt", 2, "3 9"), ("doc_2.txt", 1, "3")]


def test_readings_never_claim_a_human_review():
    for name in ("gap_readings.csv", "term_readings.csv"):
        for row in gaps.load_reading(name):
            assert (row["read_by"], row["owner_position"]) == ("assistant", "pending review")


# 4. Privacy
def test_private_values_are_found_and_counted():
    texts = [("contracts", "Call 079-1234 5678 or ann.sample@example.org\n/s/ Ann Example Title: CEO"),
             ("mail", "From: Bo Tester <b.t@example.org>\ncarla.demo@example.org")]
    record = {column: "" for column in check_privacy.SENSITIVE + check_privacy.FREE_TEXT}
    private = check_privacy.private_values(texts, {"register": [(5, {**record, "PARTY_A": "Blue  River Foods", "PARTY_B": "Horizon"})]})
    found = lambda text: set(check_privacy.leaks(text, private))
    assert found("reach ANN.SAMPLE@example.org") == {"email"}
    assert found("ring 07912345678 now") == {"phone"}
    assert found("signed by Ann\nExample") == {"signature name"}
    assert found("bo tester and Carla Demo") == {"mail or note name"}
    assert found("blue river\nfoods") == {"register and ledger"}
    assert found("Horizon paid") == {"one-word cell"} and not found("a wide horizon")
    assert not found("doc_1234.txt lines 12 34 56 78 90 and 2020-01-20")


def test_schedule_date_flags_ledger_lines_without_setting_main_expiry():
    main = {"file": "doc_1.txt", "instrument": "main", "stated_expiry": ""}
    schedule = dict(main, instrument="schedule", stated_expiry="2003-07-31")
    ref = {"FILE_REF": "DOC_1", "AGR_ID": "AGR-1"}
    tables = {"register": [(5, ref), (6, ref)],
              "finance": [(2, {"AGR_REF": "agr 1"}), (3, {"AGR_REF": ""}),
                          (4, {"AGR_REF": "AGR-2"}), (5, {"AGR_REF": "AGR-1"})]}
    with contextlib.redirect_stdout(io.StringIO()):
        gaps.flag_ledger_lines([main, schedule], {"doc_1.txt": {}}, tables)
        assert schedule["ledger_lines_to_review"] == "2 5"
        assert not main["ledger_lines_to_review"] and not main["stated_expiry"]
        main["stated_expiry"] = "2004-02-01"
        gaps.flag_ledger_lines([main, schedule], {"doc_1.txt": {}}, tables)
        assert not schedule["ledger_lines_to_review"]


# A date can wrap onto the next line. Joining unrelated lines could invent a date.
def test_cited_date_can_wrap_only_on_adjacent_lines():
    lines = ["as of this 31 day", "of July 2019", "of July 2020"]
    assert gaps.cited_dates(lines, "1 2") == {"2019-07-31"}
    assert not gaps.cited_dates(lines, "1 3")


def test_invalid_term_calculation_inputs():
    for months, rule in [(12, "anniversry"), (12, ""), (0, "anniversary"), (-1, "anniversary")]:
        try:
            gaps.first_end(date(2020, 1, 20), months, rule)
        except ValueError:
            continue
        raise AssertionError((months, rule))


def test_bad_term_rows_are_refused():
    text = "This Agreement is made as of January 20, 2020.\nIt ends on May 31, 2021.\nSource: SAMPLE CO, 10-K, 3/20/2020"
    pack, groups = {"doc_1.txt": {"text": text}}, {"doc_1.txt": "doc_1.txt"}
    written = {"file": "doc_1.txt", "instrument": "main", "term_class": "EXPLICIT_EXPIRY", "stated_expiry": "2021-05-31", "expiry_lines": "2",
               "calculated_first_end": "", "counted_from": "", "months": "", "end_rule": "", "start_date": "2020-01-20"}
    counted = {**written, "term_class": "RELATIVE_CALCULABLE", "stated_expiry": "", "expiry_lines": "", "calculated_first_end": "2021-01-19",
               "counted_from": "2020-01-20", "months": "12", "end_rule": "day before the anniversary", "calculation_certainty": "CLEAR_START",
               "start_lines": "1", "start_assumption": "None beyond the start that the text names."}
    assert gaps.term_problems([written], pack, groups) == [] == gaps.term_problems([counted], pack, groups)
    for bad in ({**written, "stated_expiry": "2022-05-31"}, {**written, "expiry_lines": "1"},
                {**written, "stated_expiry": "2020-03-20", "expiry_lines": "3"},
                {**counted, "start_lines": "2"}, {**counted, "start_lines": ""},
                {**counted, "end_rule": "anniversry"}, {**counted, "months": "0", "calculated_first_end": "2020-01-19"},
                {**counted, "calculated_first_end": "2021-01-20"}, {**counted, "counted_from": "2020-01-21"}, {**counted, "calculated_first_end": ""},
                {**counted, "counted_from": "2020-01-21", "calculated_first_end": "2021-01-20"},
                {**counted, "counted_from": "2020-03-20", "start_lines": "3", "calculated_first_end": "2021-03-19"},
                {**counted, "calculation_certainty": "CONDITIONAL"}, {**counted, "calculation_certainty": "CONDITIONAL", "start_assumption": "no assumption"}, {**counted, "start_assumption": " "},
                {**written, "stated_expiry": "", "expiry_lines": ""}, {**written, "term_class": "OPEN_ENDED"},
                {**written, "stated_expiry": "2020-01-20", "expiry_lines": "1"},
                {**counted, "calculation_certainty": ""}, {**counted, "calculation_certainty": "CONDITIONAL", "start_assumption": ""},
                {**counted, "term_class": "EXPLICIT_EXPIRY", "stated_expiry": "2021-01-19", "calculated_first_end": ""}):
        assert gaps.term_problems([bad], pack, groups), bad
    assert gaps.term_problems([], pack, groups) and gaps.term_problems([written, written], pack, groups)
    later = {**written, "instrument": "amendment"}
    assert not gaps.term_problems([written, later], pack, groups) and gaps.term_problems([written, later, later], pack, groups)


def test_term_report_compares_rule_and_reading():
    text = "This Agreement is made as of January 20, 2020. The term of this Agreement shall terminate on May 31, 2021."
    fields = gaps.load_reading("term_readings.csv")[0]
    for read_class, fits in (("EXPLICIT_EXPIRY", "yes"), ("OPEN_ENDED", "no")):
        term = {**dict.fromkeys(fields, ""), "file": "doc_1.txt", "instrument": "main", "term_class": read_class}
        with contextlib.redirect_stdout(io.StringIO()):
            row = gaps.inspect_terms({"doc_1.txt": {"row": {}, "text": text}}, [term], {"doc_1.txt": "doc_1.txt"})[0]
        assert (row["rule_class"], row["rule_fits_reading"], row["in_force_today"]) == ("EXPLICIT_EXPIRY", fits, "not established")


def test_private_values_in_awkward_places():
    record = {column: "" for column in check_privacy.SENSITIVE + check_privacy.FREE_TEXT}
    tables = {"register": [(5, {**record, "PARTY_A": 'Blue "River" Foods', "PARTY_B": "ZQX"})]}
    private = check_privacy.private_values([("mail", "call +91 98765 43210")], tables)
    for text, kind in (("a,b,98765 43210 91,c", None), ("x,+91 98765 43210,y", "phone"), ("+91 98765\n43210", "phone"), ("> +91 98765\n> 43210", "phone"),
                       ('1,"Blue ""River"" Foods",2', "register and ledger"), ("> blue \"river\"\n> foods", "register and ledger"), ("the ZQX row", "one-word cell")):
        assert set(check_privacy.leaks(text, private)) == ({kind} if kind else set()), text


def test_numbers_in_other_layouts():
    record = {**{column: "" for column in check_privacy.SENSITIVE + check_privacy.FREE_TEXT}, "BENEFICIARY_ACCOUNT": "123456789012"}
    private = check_privacy.private_values([("mail", "call +91 98765 43210")], {"finance": [(2, record)]})
    for text in ("paid to 1234 5678 9012", "paid to 1234-5678-9012"):
        assert set(check_privacy.leaks(text, private)) == {"register and ledger"}
    assert set(check_privacy.leaks("ring 098765 43210", private)) == {"phone"}


def test_a_private_value_in_docs_stops_the_run():
    names = ("ROOT", "ZIP_PATH", "load_sources", "inspect_archive", "private_values")
    old = {name: getattr(check_privacy, name) for name in names}
    old_arguments, sys.argv = sys.argv, ["check_privacy.py"]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "repo"
        (root / "docs").mkdir(parents=True)
        zipfile.ZipFile(root / "pack.zip", "w").close()
        check_privacy.ROOT, check_privacy.ZIP_PATH = root, root / "pack.zip"
        check_privacy.load_sources, check_privacy.inspect_archive = lambda: ({}, {}), lambda *_, **__: None
        check_privacy.private_values = lambda *_: {"email": {"ann@example.org"}}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                (root / "docs" / "note.md").write_text("nothing here")
                check_privacy.main()
                (root / "docs" / "note.md").write_text("write to ann@example.org")
                try:
                    check_privacy.main()
                except SystemExit as error:
                    assert "do not commit" in str(error)
                else:
                    raise AssertionError("a leak in docs did not stop the run")
        finally:
            sys.argv = old_arguments
            for name, value in old.items():
                setattr(check_privacy, name, value)


def test_a_lost_file_stops_the_privacy_check():
    old = sys.argv
    sys.argv = ["check_privacy.py", "/no/such/file.txt"]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            check_privacy.given_files()
    except SystemExit as error:
        assert "not checked" in str(error)
    else:
        raise AssertionError("a missing file was accepted")
    finally:
        sys.argv = old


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
