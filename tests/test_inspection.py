"""Edge cases for the inspection scripts. Run: python tests/test_inspection.py

Every fixture is synthetic and in memory. The client archive is never opened here.
"""

import contextlib
import io
import re
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import inspect_logical as logical
from ingest import CSV_HEADERS, check_csv, inspect_archive


# 1. Small builders
def quiet(function, *arguments):
    logical.findings.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*arguments)


def document(text, encoding="utf-8", sha="a"):
    row = {"file_path": "x", "file_family": "contracts", "size_bytes": 1,
           "encoding": encoding, "sha256": sha}
    return {"row": row, "text": text}


def register_row(**values):
    row = {column: "filled" for column in CSV_HEADERS["register"]}
    row.update(values)
    return row


def csv_row():
    return {"file_path": "x", "file_family": "register", "extension": ".csv", "issues": [],
            "encoding": "utf-8", "header_line": 1, "delimiter": ";"}


HEADER = ";".join(CSV_HEADERS["register"])
GOOD = ";".join(["v"] * 12)


# 2. Party matching
def test_party_status():
    words = logical.party_text_words("THIS AGREEMENT between Acme Foods, Inc. and Blue River Company. " + "x " * 500
                                     + "Hidden Partner Ltd")
    others = {"doc_2.txt": logical.party_text_words("between Other Trading Co and Someone")}
    status = lambda party: logical.match_party(party, words, others)[0]
    assert status("ACME FOODS INCORPORATED") == "MATCH"      # suffix and case differ
    assert status("Blue River") == "MATCH"
    assert logical.party_text_words("Miller's") == logical.party_text_words("Millers")  # typed at will
    assert status("Acme Foodz Inc") == "AMBIGUOUS"           # spelling
    assert status("Acme Widgets") == "AMBIGUOUS"             # one shared word is not identity
    assert status("Hidden Partner") == "AMBIGUOUS"           # present, but not in the opening
    assert status("Other Trading") == "MISMATCH"             # opens a different file
    assert status("Zeta Quark") == "MISMATCH"
    assert status(" ") == status(None) == status("N/A") == "MISSING"
    assert status("The Company Inc") == "UNKNOWN"            # nothing distinctive to compare
    assert logical.match_party("Acme Foods", [], others)[0] == "UNKNOWN"  # no text to read


def test_row_verdict_is_single_and_ordered():
    verdict = logical.row_verdict
    assert verdict("MATCH", "MATCH") == "MATCH"
    assert verdict("MATCH", "MISMATCH") == verdict("MISSING", "MISMATCH") == "MISMATCH"
    assert verdict("MATCH", "AMBIGUOUS") == verdict("MISSING", "AMBIGUOUS") == "AMBIGUOUS"
    assert verdict("MATCH", "MISSING") == "MISSING"
    assert verdict("MATCH", "UNKNOWN") == "UNKNOWN"


# 3. Missing values
def test_missing_metrics_add_up():
    values = [None, "", "  ", "N/A", "real"]
    metrics = logical.missing_metrics(values)
    assert (metrics["null_values"], metrics["empty_strings"], metrics["whitespace_only"]) == (1, 1, 1)
    assert metrics["missing"] == 3 and metrics["missing_pct"] == 60.0
    assert metrics["populated"] == 2 and metrics["non_missing_pct"] == 40.0
    assert metrics["placeholders"] == 1                       # populated, reported apart
    assert logical.missing_metrics([])["missing_pct"] == 0


# 4. Jurisdictions and dates
def test_jurisdictions():
    assert logical.laws_in("State of West Virginia") == {"WV"}
    assert logical.laws_in("Washington, D.C.") == {"DC"}
    assert logical.laws_in("Calif.") == {"CA"} and logical.laws_in("Germany") == {"germany"}
    # A state of incorporation near the word "governed" is not the governing law.
    assert logical.governing_laws("The board is governed by a chair. Acme is a Delaware corporation.") == set()
    assert logical.governing_laws("governed by the laws of the State of New York") == {"NY"}
    # An earlier "construed" close by must not hide the governing-law sentence.
    text = "Nothing shall be construed as a waiver. " + "word " * 54 + "governed by the laws of the State of California"
    assert logical.governing_laws(text) == {"CA"}


def test_dates_without_digits_are_text():
    assert logical.parse_date("see file")[0] == "text without a date"
    assert logical.parse_date("31/02/2020")[0] == "invalid calendar date"
    assert len(logical.parse_date("03/04/2025")[1]) == len(logical.parse_date("03-04-2025")[1]) == 2
    assert len(logical.dates_in("Date: 10-11-96 -----")[0]) == 2
    assert not logical.dates_in("call 555-10-11-96 or item 1-10-11-96")[0]


def test_redaction_marks():
    count = lambda text: len(re.findall(logical.REDACTION, text))
    assert count("pay $[***] or *** units or [XXXX]") == 3
    assert count("*****SIGNATURE PAGE FOLLOWS***") == count("**********") == 0


# 5. Undecoded is not empty; blank reference is not a missing file
# If decoding fails, the bytes are still there. We need a different warning from a zero-byte file.
def test_unknown_encoding_is_not_empty():
    documents = {"doc_1.txt": document(None, "UNKNOWN"), "doc_2.txt": document("", sha="b")}
    register = [(2, register_row(AGR_ID="A1", FILE_REF="doc_1.txt")),
                (3, register_row(AGR_ID="A2", FILE_REF=" ")),
                (4, register_row(AGR_ID="A3", FILE_REF=" doc_2 "))]
    _, matches, view = quiet(logical.inspect_references, documents, register, [])
    assert [m["target_state"] for m in matches] == ["undecoded", "", "empty"]
    assert matches[1]["match"] == "blank reference"
    assert matches[2]["difference"] == "padding + missing extension"
    assert len(matches) == 3 and sorted(v["file"] for v in view) == ["doc_1.txt", "doc_2.txt"]


# 6. Zero denominators, empty and very short inputs
def test_degenerate_documents():
    profiles = lambda docs: quiet(logical.profile_documents, docs, {})
    quiet(logical.inspect_distribution, profiles({"doc_1.txt": document("")}))
    quiet(logical.inspect_distribution, profiles({f"doc_{i}.txt": document("a b c") for i in range(3)}))
    names, _, pairs = quiet(logical.inspect_uniqueness,
                            {"doc_1.txt": document("a b"), "doc_2.txt": document("***", sha="b")})
    assert len(names) == 2 and not pairs
    assert quiet(logical.inspect_readiness, {"doc_1.txt": document("")}).size == 0


def test_nested_folder_and_private_values():
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("pack/contracts/2019/doc_7.txt", "text")
    rows = []
    with zipfile.ZipFile(content) as archive:
        inspect_archive(archive, rows)
    assert rows[0]["file_family"] == "contracts"
    original = logical.RESULTS
    with tempfile.TemporaryDirectory() as folder:
        logical.RESULTS = Path(folder)
        try:
            (Path(folder) / "a.csv").write_text("zeta corp paid; Abco", encoding="utf-8")
            for column, value, leaks in (("REMARKS", "Zeta Corp", True), ("PARTY", "Abco", True),
                                         ("PARTY", "ABCO", False), ("REMARKS", "Other", False)):
                try:
                    quiet(logical.check_no_leak, {"register": [(2, {column: value})]})
                    assert not leaks, value
                except SystemExit:
                    assert leaks, value
        finally:
            logical.RESULTS = original


# 7. CSV layout
def test_csv_layout():
    text = f"{HEADER}\n{GOOD}\nshort;row\n{GOOD}\nEND OF REPORT\n"
    records, malformed = logical.read_table(text.encode(), csv_row())
    assert [line for line, _ in records] == [2, 4] and malformed == [3]
    # A marker in the middle is a damaged row, not a footer.
    records, malformed = logical.read_table(f"{HEADER}\nEND OF REPORT\n{GOOD}\n".encode(), csv_row())
    assert len(records) == 1 and malformed == [2]
    row = csv_row()
    check_csv(f"{HEADER}\nEND OF REPORT\n{GOOD}\n", row)
    assert row["invalid_rows"] == 1 and row["format_status"] == "WARNING"
    row = csv_row()
    check_csv(f"{HEADER}\n{GOOD}\nEND OF REPORT\n", row)
    assert row["invalid_rows"] == 0 and row["format_status"] == "PASS"
    try:
        logical.read_table(f'{HEADER}\n"open;{GOOD}\n'.encode(), csv_row())
        raise AssertionError("unclosed quote accepted")
    except SystemExit as error:
        assert "line" in str(error)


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
