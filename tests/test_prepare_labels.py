"""Tests for tools/prepare_labels.py, on made-up register rows: python tests/test_prepare_labels.py"""
import contextlib
import csv
import io
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import prepare_labels as p


class Fill(unittest.TestCase):
    def test_fills_blanks_and_reports_what_is_unclear(self):
        questions = [dict(qid=f"G{i:02d}", agreement_id="") for i in range(1, 13)]
        questions[3]["agreement_id"] = "AGR-9"
        register = [dict(AGR_ID=a, FILE_REF=f) for a, f in
                    (("AGR-1", "doc_5288.txt"), ("AGR-2", "doc_4861"), ("AGR-3", "doc_2200"), ("AGR-4", "DOC_2200.TXT"))]
        unclear = p.fill(questions, register)
        self.assertEqual([q["agreement_id"] for q in questions[:6]], ["AGR-1"] * 3 + ["AGR-9", "AGR-2", "AGR-2"])
        self.assertEqual(list(unclear), ["G04", "G07", "G08", "G09", "G10", "G11", "G12"])


    def test_row_order_does_not_change_the_file(self):
        register = [dict(AGR_ID="AGR-1", FILE_REF="doc_5288.txt"), dict(AGR_ID="AGR-2", FILE_REF="doc_4861.txt")]
        questions = [dict(qid=q, agreement_id="") for q in ("G05", "G01", "G04")]
        self.assertEqual(p.fill(questions, register), {})
        self.assertEqual([q["agreement_id"] for q in questions], ["AGR-2", "AGR-1", "AGR-2"])

    def test_a_disputed_reference_is_held_even_with_a_number_typed_in(self):
        register = [dict(AGR_ID="AGR-1", FILE_REF="doc_5288.txt")]
        questions = [dict(qid="G01", agreement_id=""), dict(qid="G02", agreement_id="AGR-1")]
        unclear = p.fill(questions, register, disputed={"doc_5288.txt"})
        self.assertEqual(list(unclear), ["G01", "G02"])
        self.assertEqual(questions[0]["agreement_id"], "")

    def test_several_numbers_are_held_even_with_one_typed_in(self):
        register = [dict(AGR_ID=a, FILE_REF="doc_5288.txt") for a in ("AGR-1", "AGR-2")]
        self.assertIn("G01", p.fill([dict(qid="G01", agreement_id="AGR-1")], register))

    def test_a_blank_register_number_is_held(self):
        self.assertIn("G01", p.fill([dict(qid="G01", agreement_id="")], [dict(AGR_ID=" ", FILE_REF="doc_5288.txt")]))

    def test_a_reviewed_number_must_be_in_the_register(self):
        register = [dict(AGR_ID="AGR-2", FILE_REF="doc_9159.txt")]
        questions = [dict(qid=q, agreement_id="") for q in ("G37", "G38")]
        unclear = p.fill(questions, register, {"doc_3617.txt", "doc_9159.txt"}, {"G37": "AGR-2", "G38": "AGR-7"})
        self.assertEqual((questions[0]["agreement_id"], list(unclear)), ("AGR-2", ["G38"]))

    def test_disputed_number_cannot_resolve_an_unrelated_ambiguity(self):
        register = [dict(AGR_ID=a, FILE_REF=f) for a, f in
                    (("A", "doc_3147.txt"), ("B", "doc_3147.txt"), ("C", "doc_3617.txt"))]
        questions = [dict(qid=q, agreement_id="") for q in ("G28", "G29")]
        held = p.fill(questions, register, {"doc_3617.txt", "doc_9159.txt"}, {"G28": "C", "G29": "B"})
        self.assertEqual(list(held), ["G28"])
        self.assertEqual(questions[1]["agreement_id"], "B")

    def test_a_reviewed_number_that_belongs_to_another_file_is_held(self):
        register = [dict(AGR_ID=a, FILE_REF=f) for a, f in (("AGR-1", "doc_5288.txt"), ("AGR-2", "doc_4861.txt"))]
        self.assertIn("G01", p.fill([dict(qid="G01", agreement_id="")], register, {"doc_5288.txt"}, {"G01": "AGR-2"}))


class Prepare(unittest.TestCase):
    """The whole script on made-up questions, a made-up register and a made-up inventory."""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.golden = Path(tmp.name)
        self.inventory = [self.stock(f"doc_100{n}.txt") for n in (1, 2)] + [
            self.stock("doc_1003.txt", canonical_file="doc_1001.txt", indexing_status="EXCLUDE")]
        self.inventory[1]["register_link"] = "FILE_REFERENCE_DISPUTED"
        self.questions = [dict(qid=q, agreement_id="", question=f"Café, {q}?\nThanks", label="", file="", evidence="")
                          for q in ("Q1", "Q2", "Q3")]
        self.write("questions.csv", self.questions)
        self.write("inventory.csv", self.inventory)
        register = [(n, dict(AGR_ID=f"AGR-{n}", FILE_REF=f"doc_100{n}.txt")) for n in (1, 2)]
        sources = {"Q1": "doc_1001.txt", "Q2": "doc_1001.txt", "Q3": "doc_1002.txt"}
        for name, value in (("GOLDEN", self.golden), ("INVENTORY", self.golden / "inventory.csv"), ("SOURCES", sources),
                            ("load_sources", lambda: ({}, {"register": register}))):
            patcher = patch.object(p, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def stock(self, file, **change):
        return {**dict(file=file, indexing_status="INCLUDE_WITH_RESTRICTIONS", canonical_file=file, register_link="REGISTER_FITS",
                       clean_sha256=""), **change}

    def write(self, name, rows, encoding="utf-8-sig"):      # what Excel writes
        with (self.golden / name).open("w", encoding=encoding, newline="") as f:
            out = csv.DictWriter(f, rows[0])
            out.writeheader()
            out.writerows(rows)

    def run_main(self):
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            p.main()
        return printed.getvalue()

    def made(self):
        return {f.name: f.read_bytes() for f in self.golden.iterdir() if f.name not in ("questions.csv", "inventory.csv")}

    def test_the_draft_questions_are_not_touched_and_doubt_goes_to_the_review_file(self):
        before = (self.golden / "questions.csv").read_bytes()
        self.assertIn("Q3", self.run_main())
        self.assertEqual((self.golden / "questions.csv").read_bytes(), before)
        sheet = p.read_rows(self.golden / "labels_1.csv")
        self.assertEqual([(r["source_file"], r["agreement_id"]) for r in sheet],
                         [("doc_1001.txt", "AGR-1"), ("doc_1001.txt", "AGR-1"), ("doc_1002.txt", "")])
        self.assertEqual([r["question"] for r in sheet], [q["question"] for q in self.questions])
        self.assertFalse(any(r["label"] or r["file"] or r["evidence"] for r in sheet))
        self.assertEqual([(r["qid"], r["agreement_id"]) for r in p.read_rows(self.golden / "mapping_review.csv")], [("Q3", "")])

    def test_prefilled_draft_never_reaches_either_labeller(self):
        for field in ("label", "file", "evidence"):
            self.write("questions.csv", [{**self.questions[0], field: "filled"}, *self.questions[1:]])
            with self.assertRaisesRegex(SystemExit, "blank draft"):
                self.run_main()
            self.assertEqual(self.made(), {})

    def test_two_runs_give_the_same_files(self):
        self.run_main()
        first = self.made()
        for name in first:
            (self.golden / name).unlink()
        self.run_main()
        self.assertEqual(self.made(), first)

    def test_an_existing_sheet_is_never_replaced(self):
        (self.golden / "labels_2.csv").write_text("my work")
        with self.assertRaises(SystemExit):
            self.run_main()
        self.assertEqual(self.made(), {"labels_2.csv": b"my work"})

    def test_a_failed_write_leaves_no_half_finished_set(self):
        (self.golden / "mapping_review.csv").mkdir()       # the third file can't be opened
        with self.assertRaises(OSError):
            p.write_files([(self.golden / n, [dict(a=1)]) for n in ("labels_1.csv", "labels_2.csv", "mapping_review.csv")])
        self.assertEqual([f.name for f in self.golden.iterdir() if f.name.startswith("labels")], [])

    def test_a_review_decision_is_used_and_kept(self):
        self.write("mapping_review.csv", [dict(qid="Q3", source_file="doc_1002.txt", reason="", agreement_id="AGR-2", basis="Client reply")])
        kept = (self.golden / "mapping_review.csv").read_bytes()
        self.run_main()
        self.assertEqual(p.read_rows(self.golden / "labels_1.csv")[2]["agreement_id"], "AGR-2")
        self.assertEqual((self.golden / "mapping_review.csv").read_bytes(), kept)

    def test_a_review_file_saved_by_excel_is_read_or_explained(self):
        head = "qid,source_file,reason,agreement_id,basis\n"
        (self.golden / "mapping_review.csv").write_text(head + "Q3,doc_1002.txt,,AGR-2,Client reply\n,,,,\n")
        self.assertEqual(p.load_questions()[1], {})
        for data in ((head + "Q3,doc_1002.txt,,AGR-2,Client’s reply\n").encode("cp1252"), (head + "Q3,doc_1002.txt,,AGR-2,Reply\n").replace(",", ";").encode(),
                     b"qid,source_file,reason,agreement_id\nQ3,doc_1002.txt,,AGR-2\n"):
            (self.golden / "mapping_review.csv").write_bytes(data)
            with self.subTest(data), self.assertRaises(SystemExit) as stopped:
                self.run_main()
            self.assertIn("CSV UTF-8", str(stopped.exception))

    def test_the_draft_cannot_change_the_source_file(self):
        self.write("questions.csv", [{**q, "source_file": "doc_1002.txt"} for q in self.questions])
        self.assertEqual([q["source_file"] for q in p.load_questions()[0]], ["doc_1001.txt", "doc_1001.txt", "doc_1002.txt"])

    def test_writing_never_replaces_a_file(self):
        (self.golden / "labels_2.csv").write_text("my work")
        with self.assertRaises(FileExistsError):
            p.write_files([(self.golden / n, [dict(a=1)]) for n in ("labels_1.csv", "labels_2.csv")])
        self.assertEqual(self.made(), {"labels_2.csv": b"my work"})

    def test_a_review_row_without_a_basis_or_for_another_file_stops(self):
        for change in (dict(basis=""), dict(source_file="doc_1001.txt"), dict(qid="Q9")):
            self.write("mapping_review.csv", [{**dict(qid="Q3", source_file="doc_1002.txt", reason="", agreement_id="AGR-1",
                                                      basis="Client reply"), **change}])
            with self.subTest(change), self.assertRaises(SystemExit):
                self.run_main()

    def test_missing_repeated_and_unknown_qids_stop(self):
        for rows in (self.questions[:2], self.questions + self.questions[:1], self.questions + [{**self.questions[0], "qid": "Q9"}]):
            self.write("questions.csv", rows)
            with self.subTest(len(rows)), self.assertRaises(SystemExit):
                self.run_main()
            self.assertEqual(self.made(), {})

    def test_a_file_left_out_of_the_corpus_stops(self):
        for file in ("doc_1003.txt", "doc_1009.txt"):
            with self.subTest(file), patch.dict(p.SOURCES, Q1=file), self.assertRaises(SystemExit) as stopped:
                self.run_main()
            self.assertIn(file, str(stopped.exception))

    def test_a_missing_inventory_or_another_handover_stops(self):
        with patch.object(p, "digest", return_value="another zip"), self.assertRaises(SystemExit):
            self.run_main()
        (self.golden / "inventory.csv").unlink()
        with self.assertRaises(SystemExit) as stopped:
            self.run_main()
        self.assertIn("build_corpus", str(stopped.exception))


class RealDraft(unittest.TestCase):
    def test_the_three_disputed_files_are_held_and_the_rest_resolve(self):
        with TemporaryDirectory() as tmp, patch.object(p, "GOLDEN", Path(tmp)):
            (Path(tmp) / "questions.csv").write_bytes((p.ROOT / "golden/questions.csv").read_bytes())
            questions, held, _ = p.load_questions()
        self.assertEqual({p.SOURCES[q] for q in held}, {"doc_3147.txt", "doc_3617.txt", "doc_9159.txt"})
        self.assertTrue(all(bool(q["agreement_id"]) != (q["qid"] in held) for q in questions))


if __name__ == "__main__":
    unittest.main()
