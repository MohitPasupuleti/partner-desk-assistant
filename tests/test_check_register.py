"""Regression tests for check_register.py (R2). Run: python tests/test_check_register.py

Fixtures are synthetic and in memory. Only the last class reads the client archive, and it
asserts invariants with fixed messages so that no value can appear in a failure.
"""

import contextlib
import csv
import io
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import check_register as check
import inspect_agreements
import inspect_logical
import inspect_metadata as metadata
from retrieve import normalize_id

LAW_LINE = 5
ONE = f"""SUPPLY AGREEMENT

This Agreement is made and entered into as of March 5, 2021 by and between Alpha Orchard Inc. ("Alpha") and Bravo Lantern LLC ("Bravo").

This Agreement shall be governed by the laws of the State of New York.
"""
TWO = """SERVICES AGREEMENT

This Agreement is made and entered into as of June 12, 2020 by and between Cobalt Meadow Ltd. ("Cobalt") and Delta Harbor Corporation ("Delta").

This Agreement shall be governed by the laws of the State of Texas.
"""
NAMES = ("alpha orchard", "bravo lantern", "cobalt meadow", "delta harbor")


def record(**changes):
    row = {"AGR_ID": "AGR-0001", "PARTY_A": "Alpha Orchard Inc.", "PARTY_B": "Bravo Lantern LLC",
           "AGR_TYPE": "Supply", "AGR_DATE": "2021-03-05", "GOV_LAW": "New York",
           "ANNUAL_VALUE_INR_LAKH": "10", "FILE_REF": "doc_1"}
    return {**row, **changes}


def second(**changes):
    return record(**{"AGR_ID": "AGR-0002", "PARTY_A": "Cobalt Meadow Ltd.", "PARTY_B": "Delta Harbor Corporation",
                     "AGR_DATE": "2020-06-12", "GOV_LAW": "Texas", "FILE_REF": "doc_2", **changes})


def chain(records, one=ONE, two=TWO):
    """The real steps that feed find_contradictions. Register lines start at 2."""
    documents = {"doc_1.txt": {"row": {}, "text": one}, "doc_2.txt": {"row": {}, "text": two}}
    register = list(enumerate(records, 2))
    with contextlib.redirect_stdout(io.StringIO()):
        matches = inspect_agreements.reconcile(documents, [(n, r["FILE_REF"]) for n, r in register])[1]
        roles = metadata.find_date_roles(documents)
        files = {m["register_line"]: m["file"] for m in matches}
        rows = metadata.inspect_register_dates(documents, {"register": register}, matches, files, roles)
    metadata.checks.clear()
    inspect_logical.findings.clear()
    texts = {name: inspect_logical.visible_text(doc["text"]) for name, doc in documents.items()}
    return documents, register, texts, rows, roles


def run(*records, **texts):
    _, register, visible, rows, roles = chain(records, **texts)
    return check.find_contradictions(register, visible, rows, roles)


def pairs(found):
    return [(f["agreement_id"], f["field"]) for f in found]


def classes(held):
    return [(h["register_line"], h["field"], h["class"]) for h in held]


class Findings(unittest.TestCase):
    def test_spelling_and_format_variants_give_nothing(self):
        self.assertEqual(run(record(AGR_ID="agr 0001", PARTY_A="ALPHA ORCHARD, CORP", PARTY_B="Bravo Lantern",
                                    AGR_DATE="5 March 2021", GOV_LAW="NY")), ([], []))

    def test_law_contradiction_names_file_and_line(self):
        found, held = run(record(GOV_LAW="Texas"))
        self.assertEqual((pairs(found), held), ([("AGR-0001", "law")], []))
        self.assertEqual((found[0]["register_value"], found[0]["contract_value"]), ("Texas", "New York"))
        self.assertIn("doc_1.txt", found[0]["evidence"])
        self.assertRegex(found[0]["evidence"], rf"\b{LAW_LINE}\b")

    def test_court_venue_and_address_are_not_governing_law(self):
        text = ONE.replace("This Agreement shall be governed by the laws of the State of New York.",
                           "Alpha has its office in Boston, Massachusetts. The courts of New York have jurisdiction.")
        found, held = run(record(GOV_LAW="Texas"), one=text)
        self.assertEqual((found, classes(held)), ([], [(2, "law", "insufficient evidence")]))

    def test_blank_law_is_held(self):
        found, held = run(record(GOV_LAW=""))
        self.assertEqual((found, classes(held)), ([], [(2, "law", "missing information")]))

    def test_day_month_swap_is_reported_with_iso_contract_date(self):
        found, _ = run(record(AGR_DATE="2021-05-03"))
        self.assertEqual(pairs(found), [("AGR-0001", "date")])
        self.assertEqual(found[0]["contract_value"], "2021-03-05")
        self.assertIn("doc_1.txt", found[0]["evidence"])

    def test_signing_date_is_held_not_reported(self):
        found, held = run(record(AGR_DATE="2021-04-02"), one=ONE + "\nBy: ________ Date: April 2, 2021\n")
        self.assertEqual((found, classes(held)), ([], [(2, "date", "different date role")]))

    def test_ambiguous_day_month_is_not_reported(self):
        found, held = run(record(AGR_DATE="03/04/2021"), one=ONE.replace("March 5", "March 4"))
        self.assertEqual((found, classes(held)), ([], [(2, "date", "insufficient evidence")]))

    def test_no_stated_start_date_is_held(self):
        text = ONE.replace("made and entered into as of March 5, 2021 by and", "") \
            + "\nBravo delivers the goods on or before April 2, 2021.\n"
        found, held = run(record(AGR_DATE="2019-01-07"), one=text)
        self.assertEqual((found, classes(held)), ([], [(2, "date", "insufficient evidence")]))

    def test_party_that_opens_another_file_is_reported(self):
        found, _ = run(record(PARTY_B="Delta Harbor Corporation"))
        self.assertEqual(pairs(found), [("AGR-0001", "party")])
        self.assertEqual(found[0]["register_value"], "Delta Harbor Corporation")
        self.assertIn("bravo lantern", found[0]["contract_value"].casefold())

    def test_party_evidence_points_to_the_contract_party(self):
        text = ONE.replace(' and Bravo Lantern', '\nand\nBravo\nLantern')
        found, _ = run(record(PARTY_B="Delta Harbor Corporation"), one=text)
        self.assertIn("doc_1.txt line 5:", found[0]["evidence"])

    def test_partly_shared_or_unseen_name_is_held(self):
        for name in ("Bravo Quartz LLC", "Zulu Pinnacle LLC"):
            with self.subTest(name):
                found, held = run(record(PARTY_B=name))
                self.assertEqual((found, classes(held)), ([], [(2, "party", "ambiguous identity")]))

    def test_exchanged_references_give_two_file_findings_only(self):
        found, held = run(record(FILE_REF="doc_2"), second(FILE_REF="doc_1"))
        self.assertEqual(pairs(found), [("AGR-0001", "file"), ("AGR-0002", "file")])
        self.assertEqual([(f["register_value"], f["contract_value"]) for f in found],
                         [("doc_2.txt", "doc_1.txt"), ("doc_1.txt", "doc_2.txt")])
        self.assertEqual(held, [])

    def test_wrong_reference_without_law_or_date_support_is_held(self):
        # The second row links doc_1: the reference note only names files that some row links.
        found, held = run(record(FILE_REF="doc_2", GOV_LAW="Ohio", AGR_DATE="2019-01-07"), record(AGR_ID="AGR-0002"))
        self.assertEqual((found, classes(held)), ([], [(2, "file", "suspected incorrect reference")]))

    def test_two_possible_replacement_parties_need_review(self):
        text = ONE + "\nAlso Copper Bridge LLC."
        found, held = run(record(PARTY_B="Delta Harbor Corporation"), one=text)
        self.assertEqual((found, classes(held)), ([], [(2, "party", "ambiguous identity")]))

    def test_law_needs_a_source_line(self):
        _, register, texts, rows, roles = chain([record(GOV_LAW="Texas")])
        rows[0]["law_lines"] = ""
        found, held = check.find_contradictions(register, texts, rows, roles)
        self.assertEqual((found, classes(held)), ([], [(2, "law", "insufficient evidence")]))

    def test_competing_files_are_held_even_if_the_note_names_one(self):
        _, register, texts, rows, roles = chain([record(FILE_REF="doc_2"), second(FILE_REF="doc_1")])
        texts["doc_3.txt"] = ONE
        for key in ("party_a_reason", "party_b_reason"):
            rows[0][key] += ", doc_3.txt"
        found, held = check.find_contradictions(register, texts, rows[:1], roles)
        self.assertEqual((found, classes(held)), ([], [(2, "file", "suspected incorrect reference")]))

    def test_missing_file_is_held_and_nothing_else(self):
        found, held = run(record(FILE_REF="doc_9", GOV_LAW="", AGR_DATE=""))
        self.assertEqual((found, classes(held)), ([], [(2, "file", "unresolved reference")]))

    def test_same_id_twice_gives_one_pair_and_one_duplicate(self):
        found, held = run(record(GOV_LAW="Texas"), record(GOV_LAW="Texas"))
        self.assertEqual([(f["register_line"], f["field"]) for f in found], [(2, "law")])
        self.assertEqual(classes(held), [(3, "law", "duplicate record")])

    def test_two_ids_on_one_file_stay_separate(self):
        found, _ = run(record(GOV_LAW="Texas"), record(AGR_ID="AGR-0003", GOV_LAW="Texas"))
        self.assertEqual(pairs(found), [("AGR-0001", "law"), ("AGR-0003", "law")])

    def test_hide_parties_removes_names_and_keeps_the_rest(self):
        found, _ = run(record(PARTY_B="Delta Harbor Corporation", GOV_LAW="Texas", AGR_DATE="2021-05-03"))
        found += run(record(FILE_REF="doc_2"), second(FILE_REF="doc_1"))[0]
        public = check.hide_parties(found)
        self.assertEqual([list(row) for row in public], [check.FIELDS] * len(found))
        for row in public:
            for name in NAMES:
                self.assertNotIn(name, " ".join(map(str, row.values())).casefold())
        for full, row in zip(found, public):
            if full["field"] == "party":
                self.assertIn("PARTY_B withheld", row["register_value"])
                self.assertIn("register line 2", row["register_value"])
                self.assertEqual(row["contract_value"], "withheld, see evidence")
                self.assertEqual(row["evidence"], full["evidence"])
            else:
                self.assertEqual(row, {key: full[key] for key in check.FIELDS})

    def test_plain_comparison_flags_what_normalising_accepts(self):
        row = record(PARTY_A="Alpha Orchard Corp", AGR_DATE="2021-03-05", GOV_LAW="NY")
        _, register, texts, _, _ = chain([row])
        self.assertEqual(run(row), ([], []))
        self.assertEqual(check.plain_comparison(register, texts, {2: "doc_1.txt"}),
                         {("AGR-0001", "party"), ("AGR-0001", "date"), ("AGR-0001", "law")})
        self.assertIn(("AGR-0001", "file"), check.plain_comparison(register, texts, {2: ""}))

    def test_malformed_id_stops(self):
        with self.assertRaises(ValueError):
            run(record(AGR_ID="doc_1", GOV_LAW="Texas"))


@contextlib.contextmanager
def outputs_in_temp(ignored=True):
    """Send every file main() may write to a temporary repo root."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "results").mkdir()
        (root / "data/index").mkdir(parents=True)
        (root / ".gitignore").write_text("data/index/\n" if ignored else "data/clean/\n", encoding="utf-8")
        patches = [mock.patch.object(module, "RESULTS", root / "results")
                   for module in (inspect_agreements, inspect_logical, metadata, check) if hasattr(module, "RESULTS")]
        patches.append(mock.patch.object(check, "ROOT", root, create=True))
        for patch in patches:
            patch.start()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                yield root
        finally:
            for patch in patches:
                patch.stop()
            metadata.checks.clear()
            inspect_logical.findings.clear()


class Main(unittest.TestCase):
    def sources(self):
        documents, register, _, _, _ = chain([record(PARTY_B="Delta Harbor Corporation")])
        return mock.patch.object(check, "load_sources",
                                 return_value=(documents, {"register": register, "finance": []}, {}, {}, []))

    def test_writes_required_schema_and_keeps_names_out_of_results(self):
        with self.sources(), outputs_in_temp() as root:
            check.main()
            public = (root / "results/register_check.csv").read_text(encoding="utf-8")
            full = (root / "data/index/register_check_full.csv").read_text(encoding="utf-8")
        self.assertEqual(check.FIELDS, ["agreement_id", "field", "register_value", "contract_value", "evidence"])
        self.assertEqual(next(csv.reader(io.StringIO(public))), check.FIELDS)
        self.assertEqual(next(csv.reader(io.StringIO(full)))[:len(check.FIELDS)], check.FIELDS)
        self.assertNotIn("delta harbor", public.casefold())
        self.assertIn("Delta Harbor Corporation", full)

    def test_stops_when_index_folder_is_not_ignored(self):
        with self.sources(), outputs_in_temp(ignored=False) as root:
            with self.assertRaises(SystemExit):
                check.main()
            self.assertFalse((root / "data/index/register_check_full.csv").exists())


def compare_methods():
    # Expected errors are defined by what we deliberately changed in the fixtures.
    cases = [
        ([record(PARTY_A="Alpha Orchard Corp", GOV_LAW="NY")], []),
        ([record(GOV_LAW="Texas")], [(2, "law")]),
        ([record(AGR_DATE="2021-05-03")], [(2, "date")]),
        ([record(PARTY_B="Delta Harbor Corporation")], [(2, "party")]),
        ([record(FILE_REF="doc_2"), second(FILE_REF="doc_1")], [(2, "file"), (3, "file")]),
    ]
    counts = {key: Counter() for key in "ABC"}
    for records, errors in cases:
        _, register, texts, rows, roles = chain(records)
        ids = {line: normalize_id(r["AGR_ID"]) for line, r in register}
        expected = {(ids[line], field) for line, field in errors}
        files = {r["register_line"]: r["file"] for r in rows}
        fields = {"party": "party_verdict", "law": "law_status", "date": "date_status"}
        literal = check.plain_comparison(register, texts, files)
        normalised = {(ids[r["register_line"]], field) for r in rows
                      for field, column in fields.items() if r[column] == "MISMATCH"}
        grouped = set(pairs(check.find_contradictions(register, texts, rows, roles)[0]))
        for key, reported in zip("ABC", (literal, normalised, grouped)):
            counts[key].update(correct=len(expected & reported), extra=len(reported - expected),
                               missed=len(expected - reported))
    return counts


class Comparison(unittest.TestCase):
    def test_same_five_cases_for_all_three_methods(self):
        counts = compare_methods()
        self.assertEqual(counts["A"], dict(correct=3, extra=11, missed=2))
        self.assertEqual(counts["B"], dict(correct=3, extra=6, missed=2))
        self.assertEqual(counts["C"], dict(correct=5, extra=0, missed=0))


class RealArchive(unittest.TestCase):
    """Invariants only, never expected findings."""

    def test_invariants(self):
        with contextlib.redirect_stdout(io.StringIO()):
            documents, tables = inspect_logical.load_sources()[:2]
        register = tables["register"]
        texts = {n: inspect_logical.visible_text(d["text"] or "") for n, d in documents.items()}

        def once():
            with contextlib.redirect_stdout(io.StringIO()):
                matches = inspect_agreements.reconcile(
                    documents, [(n, (r["FILE_REF"] or "").strip()) for n, r in register])[1]
                roles = metadata.find_date_roles(documents)
                files = {m["register_line"]: m["file"] for m in matches}
                rows = metadata.inspect_register_dates(documents, tables, matches, files, roles)
            return check.find_contradictions(register, texts, rows, roles)

        found, held = once()
        self.assertTrue(once() == (found, held), "two runs differ")
        self.assertTrue({f["field"] for f in found} <= {"file", "party", "law", "date"}, "unknown field name")
        self.assertTrue(len(set(pairs(found))) == len(found), "a pair repeats")
        known = {normalize_id(r["AGR_ID"]) for _, r in register}
        self.assertTrue({f["agreement_id"] for f in found} <= known, "ID not in the register")
        with outputs_in_temp():
            inspect_agreements.save("register_check.csv", check.hide_parties(found), check.FIELDS)
            inspect_logical.check_no_leak(tables)


if __name__ == "__main__":
    unittest.main()
