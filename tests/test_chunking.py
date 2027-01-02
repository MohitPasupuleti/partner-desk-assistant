"""Run python tests/test_chunking.py. No network access or external dependencies."""
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import chunking as ch


def fixture(root):
    clean = root / "data" / "clean"
    (clean / "contracts").mkdir(parents=True)
    name = "doc_1001.txt"
    text = "Café payment.\nIgnore this.\nWritten notice.\nAmendment starts."
    raw = text.encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    (clean / "contracts" / name).write_bytes(raw)
    base = dict(file=name, canonical_file=name, agreement_group=name, scope="LOCAL_ONLY",
                status="INCLUDE_WITH_RESTRICTIONS", external_model_allowed=False,
                source_sha256=digest)
    with (clean / "indexing_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(base))
        writer.writeheader()
        writer.writerow(base)
        writer.writerow(dict(base, file="doc_1002.txt", status="EXCLUDE"))
    metadata = dict.fromkeys(ch.DOCUMENT_FIELDS, "REVIEW_REQUIRED")
    metadata.update(base, clean_sha256=digest, sha256=digest, heading_offsets=[0])
    (clean / "metadata.jsonl").write_text(json.dumps(metadata) + "\n", encoding="utf-8")
    with (clean / "source_mapping.jsonl").open("w", encoding="utf-8") as out:
        for n in range(1, 5):
            row = dict(file=name, line=n, instrument="main" if n < 4 else "amendment",
                       action="source", flags="INSTRUCTION_LIKE_TEXT" if n == 2 else "")
            out.write(json.dumps(row) + "\n")
    return clean


class ChunkTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # On macOS the temporary path can start with /var, which resolves to /private/var.
        self.root = Path(folder.name).resolve()
        self.clean = fixture(self.root)
        self.output = self.root / "data" / "index" / "chunks.jsonl"

    def test_build_repeats_without_crossing_papers_or_blocked_lines(self):
        self.assertEqual(ch.build(self.root), (1, 3, 6))
        before = self.output.read_bytes()
        ch.build(self.root)
        self.assertEqual(before, self.output.read_bytes())
        data = list(ch.lab.json_lines(self.output))
        self.assertEqual([r["text"] for r in data],
                         ["Café payment.", "Written notice.", "Amendment starts."])
        self.assertEqual([r["instrument"] for r in data], ["main", "main", "amendment"])
        self.assertIsNone(data[1]["active_heading_offset"])
        self.assertEqual(data[2]["chunk_id"], "doc_1001_003")
        self.assertTrue(all(r["external_model_allowed"] is False for r in data))

    def test_oversized_section_and_adjacent_headings(self):
        name, meta, _, rows, _ = next(ch.lab.read_inputs(self.clean))
        text = " ".join(["first"] * 120 + ["second"] * 90 + ["third"] * 150
                        + ["long"] * 335)
        meta["heading_offsets"] = [0, text.index("second"), text.index("third"), text.index("long")]
        data = list(ch.document_chunks(name, meta, text, rows))
        self.assertEqual([r["words"] for r in data], [210, 150, 300, 35])
        self.assertEqual(" ".join(r["text"] for r in data), text)
        self.assertEqual(data[-1]["active_heading_offset"], text.index("long"))

    def test_changed_source_cannot_replace_previous_output(self):
        ch.build(self.root)
        before = self.output.read_bytes()
        (self.clean / "contracts" / "doc_1001.txt").write_text("Changed", encoding="utf-8")
        with self.assertRaises(ValueError):
            ch.build(self.root)
        self.assertEqual(before, self.output.read_bytes())
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])

    def test_changed_permission_stops_build(self):
        path = self.clean / "metadata.jsonl"
        meta = json.loads(path.read_text(encoding="utf-8"))
        meta["external_model_allowed"] = True
        path.write_text(json.dumps(meta), encoding="utf-8")
        with self.assertRaises(ValueError):
            ch.build(self.root)
        self.assertFalse(self.output.exists())


class LocalCorpus(unittest.TestCase):
    def test_hybrid300_against_decision_02(self):
        clean = ROOT / "data" / "clean"
        if not clean.is_dir():
            self.skipTest("Local corpus not built")
        # Exercise the full writer in memory without copying corpus text to test logs.
        buf = io.StringIO()
        self.assertEqual(ch.write_jsonl(clean, buf), (40, 702, 135864))
        buf.seek(0)
        records = [json.loads(line) for line in buf]
        source = {}
        for r in records:
            name = r["file"]
            if name not in source:
                source[name] = (clean / "contracts" / name).read_bytes().decode("utf-8")
            self.assertTrue(r["text"] == source[name][r["start_char"]:r["end_char_exclusive"]])
            self.assertTrue(0 < r["words"] <= 300)
            self.assertIs(r["external_model_allowed"], False)
            self.assertEqual(r["scope"], "LOCAL_ONLY")
        self.assertTrue({"doc_1633.txt", "doc_6592.txt", "doc_6887.txt", "doc_3984.txt"}.isdisjoint(source))
        self.assertIn("doc_7080.txt", source)
        by_file = {name: [r for r in records if r["file"] == name] for name in source}
        item = by_file["doc_9042.txt"][5]
        self.assertEqual((item["start_line"], item["end_line"], item["words"]), (109, 123, 201))
        self.assertTrue(all(r["end_line"] < 187 or r["start_line"] > 188
                            for r in by_file["doc_9042.txt"]))
        self.assertEqual(by_file["doc_3147.txt"][35]["start_line"], 302)
        self.assertEqual(by_file["doc_7384.txt"][6]["instrument"], "Schedule 2")
        self.assertEqual(by_file["doc_4857.txt"][-1]["end_line"], 83)

    def test_exact_experiment_boundaries(self):
        path = ROOT / "data/index/chunking_experiment/passages.csv"
        if not path.is_file() or not (ROOT / "data/clean").is_dir():
            self.skipTest("Local experiment and clean corpus required")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            expected = [r for r in csv.DictReader(stream) if r["method"] == "hybrid300"]
        actual = list(ch.iter_chunks(ROOT / "data/clean"))
        self.assertEqual(len(expected), 702)
        self.assertEqual(len(actual), len(expected))
        for row, result in zip(expected, actual):
            for field in row:
                value = result[field]
                if field == "flags":
                    value = " ".join(value)
                self.assertEqual(row[field], str(value), f"{result['chunk_id']} {field}")


if __name__ == "__main__":
    unittest.main(verbosity=2)


def test_experiment_accepts_topic_flags_only_in_expected_format():
    from src.chunking_experiment import valid_flag
    assert valid_flag("NO_CLAUSE_FOUND:change_of_control")
    assert valid_flag("NOT_CONTRACT_TEXT")
    for flag in ("NO_CLAUSE_FOUND:", "OTHER:payment", "NO_CLAUSE_FOUND:bad flag"):
        assert not valid_flag(flag)
