"""Synthetic tests for the local build, plus a read-only check of a rebuilt corpus."""
import csv
import hashlib
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import build_corpus as corpus
import rebuild_inspection as inspection


class LocalBuild(unittest.TestCase):
    def test_stale_register_or_changed_report(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "results").mkdir()
            stamp = root / "stamp.json"
            report = root / "results/register.csv"
            report.write_text("row 1")
            inputs = {"register": "old"}
            with patch.object(inspection, "ROOT", root), patch.object(inspection, "STAMP", stamp), \
                    patch.object(inspection, "inputs", return_value=inputs):
                names = ["register.csv"]
                stamp.write_text(json.dumps(inspection.snapshot(names)))
                inspection.verify(names)
                inputs["register"] = "same row count, new value"
                with self.assertRaises(SystemExit):
                    inspection.verify(names)
                inputs["register"] = "old"
                report.write_text("row 2")
                with self.assertRaises(SystemExit):
                    inspection.verify(names)

    def test_date_comparison_only(self):
        term = dict(file="doc_1.txt", stated_expiry="2025-03-20", calculated_first_end="", expiry_lines="9",
                    evidence_to_request="", confidence="high", read_class="EXPLICIT_EXPIRY", calculation_certainty="")
        self.assertEqual(corpus.trust.check_time(term, date(2024, 3, 1))["status"], "FIRST_END_AFTER_REFERENCE")
        self.assertEqual(corpus.trust.check_time(term, date(2026, 3, 1))["status"], "FIRST_END_BEFORE_REFERENCE")

    def test_cleaning_keeps_line_numbers_and_masks(self):
        text = "<html>\n<style>hidden</style>\n<p>1. Fee [***]</p>\nSource: example\nNote\n</html>"
        lines = list(corpus.clean_lines(text, {5}))
        self.assertEqual([line for line, _ in lines], ["", "", "1. Fee [***]", "", "", ""])
        self.assertEqual(lines[4][1], "planted_note")

    def test_unapproved_instruction_cannot_pass(self):
        with self.assertRaises(ValueError):
            corpus.prepare("doc_1.txt", {"text": "sample"}, [{"status": "INSTRUCTION_LIKE_TEXT", "line_numbers": "1"}],
                           {"omit_lines": {}, "instruments": {}})

    def test_absence_label_keeps_its_topic(self):
        note = dict(instrument="main", dimension="applicability", line_numbers="1")
        notes = [dict(note, status="NO_CLAUSE_FOUND", topic="Change of control"),
                 dict(note, status="VERSION_UNRESOLVED", topic="Same bytes under two names"),
                 dict(note, status="VERSION_UNRESOLVED", topic="Draft banner", line_numbers="2")]
        text = "1. Either party may assign this agreement.\n2. This is a draft."
        _, mapping, _ = corpus.prepare("doc_1.txt", {"text": text}, notes, {"omit_lines": {}, "instruments": {}})
        self.assertEqual([row["flags"] for row in mapping],
                         ["NO_CLAUSE_FOUND:change_of_control", "VERSION_UNRESOLVED"])

    def test_unrelated_local_files_are_preserved(self):
        with TemporaryDirectory() as tmp, patch.object(corpus, "CLEAN", Path(tmp) / "clean"):
            corpus.CLEAN.mkdir()
            extra = corpus.CLEAN / "manual.txt"
            extra.write_text("keep")
            with self.assertRaises(ValueError):
                corpus.publish([], [], {})
            self.assertEqual(extra.read_text(), "keep")


@unittest.skipUnless((corpus.CLEAN / "metadata.jsonl").exists(), "Run build_corpus.py for the integration checks")
class RebuiltPack(unittest.TestCase):
    def test_scope_and_hashes(self):
        manifest = corpus.read_rows("indexing_manifest.csv")
        kept = {r["file"] for r in manifest if r["status"] == "INCLUDE_WITH_RESTRICTIONS"}
        self.assertEqual(len(manifest), 44)
        self.assertEqual(len(kept), 40)
        self.assertEqual({r["file"] for r in manifest} - kept,
                         {"doc_3984.txt", "doc_6592.txt", "doc_1633.txt", "doc_6887.txt"})
        self.assertEqual({p.name for p in (corpus.CLEAN / "contracts").iterdir()}, kept)
        self.assertEqual({r["canonical_file"] for r in manifest if r["file"] == "doc_1633.txt"}, {"doc_7080.txt"})
        meta = [json.loads(line) for line in (corpus.CLEAN / "metadata.jsonl").read_text().splitlines()]
        self.assertEqual({r["file"] for r in meta}, kept)
        self.assertEqual(len({r["agreement_group"] for r in meta}), 40)
        for row in meta:
            self.assertFalse(row["external_model_allowed"])
            data = (corpus.CLEAN / "contracts" / row["file"]).read_bytes()
            self.assertEqual(row["clean_sha256"], hashlib.sha256(data).hexdigest())
            self.assertTrue(all(0 <= n < len(data.decode("utf-8")) for n in row["heading_offsets"]))

    def test_source_mapping_and_instruments(self):
        documents = corpus.load_sources()[0]
        mapping = {}
        for line in (corpus.CLEAN / "source_mapping.jsonl").read_text().splitlines():
            row = json.loads(line)
            mapping[row["file"], row["line"]] = row
        for path in (corpus.CLEAN / "contracts").iterdir():
            raw = documents[path.name]["text"].split("\n")
            clean = path.read_bytes().decode("utf-8").split("\n")
            self.assertEqual(len(raw), len(clean))
            for n, line in enumerate(clean, 1):
                action = mapping[path.name, n]["action"]
                if action == "source":
                    self.assertTrue(line == raw[n-1].rstrip("\r"), (path.name, n))
                elif action != "html_text":
                    self.assertFalse(bool(line), (path.name, n))
        # These boundaries tell us whose terms a passage belongs to when one file contains several papers.
        self.assertEqual(mapping["doc_3147.txt", 302]["instrument"], "Amendment No. 2")
        self.assertEqual(mapping["doc_7384.txt", 275]["instrument"], "partial assignment")
        self.assertEqual({n for (f, n), r in mapping.items() if r["action"] == "planted_note" and f == "doc_9042.txt"}, {187, 188})
        for n in (113, 115, 117):
            self.assertEqual(mapping["doc_9042.txt", n]["action"], "source")


if __name__ == "__main__":
    unittest.main()
