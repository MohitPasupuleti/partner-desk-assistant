"""Run python tests/test_index.py after python src/index.py."""
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(Path(__file__).resolve().parent)]
import index as bm
from test_chunking import fixture


def record(key, text, group="alpha"):
    return {"chunk_id": key, "text": text, "agreement_group": group,
            "scope": "LOCAL_ONLY", "external_model_allowed": False,
            "method": "hybrid300", "restrictions": {"status": "INCLUDE_WITH_RESTRICTIONS"}}


class Scoring(unittest.TestCase):
    def test_known_scores_and_repeat_terms(self):
        data = bm.build_index([record("A", "notice notice written"),
                               record("B", "written notice required"),
                               record("C", "the payment date")])
        scores = bm.score(data, "NOTICE!", agreement_group="alpha")
        self.assertEqual(set(scores), {"A", "B"})
        # All chunks have length 3. IDF = ln(1 + 1.5 / 2.5).
        self.assertAlmostEqual(scores["B"], math.log(1.6))
        self.assertAlmostEqual(scores["A"], 1.375 * math.log(1.6))
        twice = bm.score(data, "notice notice", agreement_group="alpha")
        self.assertAlmostEqual(twice["B"], 2 * scores["B"])

    def test_length_and_rarity(self):
        data = bm.build_index([record("A", "fees due"), record("B", "fees due every month"),
                               record("C", "fees refundable")])
        scores = bm.score(data, "fees", agreement_group="alpha")
        self.assertGreater(scores["A"], scores["B"])
        rare = bm.score(data, "refundable", agreement_group="alpha")
        self.assertGreater(rare["C"], scores["C"])

    def test_group_is_required_and_unknown_groups_never_fall_back(self):
        data = bm.build_index([record("A", "notice"), record("B", "notice", "beta")])
        self.assertEqual(set(bm.score(data, "notice", agreement_group="alpha")), {"A"})
        self.assertEqual(bm.score(data, "notice", agreement_group="missing"), {})
        with self.assertRaises(ValueError):
            bm.score(data, "notice", agreement_group="")

    def test_no_matches(self):
        data = bm.build_index([record("A", "notice")])
        for question in ("", "?!", "payment"):
            self.assertEqual(bm.score(data, question, agreement_group="alpha"), {})

    def test_invalid_inputs(self):
        a = record("A", "deadline")
        for rows in ([], [a, a], [record("B", "...")], [dict(a, external_model_allowed=True)],
                     [dict(a, scope="PUBLIC")], [dict(a, restrictions={"status": "EXCLUDE"})]):
            with self.assertRaises(ValueError):
                bm.build_index(rows)


class Persistence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.clean = fixture(self.root)
        bm.chunking.build(self.root)
        self.folder = self.root / "data" / "index"
        self.index = bm.build(self.root)

    def test_round_trip_and_repeatability(self):
        self.assertEqual(bm.load_index(self.root), self.index)
        self.assertEqual(bm.build(self.root), self.index)
        self.assertNotIn("ignore", self.index["postings"])
        self.assertNotIn("text", self.index)

    def test_truncated_chunks_cannot_replace_index(self):
        path = self.folder / "chunks.jsonl"
        old = (self.folder / "bm25.json").read_bytes()
        path.write_bytes(path.read_bytes().splitlines(keepends=True)[0])
        with self.assertRaises(ValueError):
            bm.build(self.root)
        with self.assertRaises(ValueError):
            bm.load_index(self.root)
        self.assertEqual((self.folder / "bm25.json").read_bytes(), old)

    def test_changed_permissions_block_load_and_rebuild(self):
        path = self.clean / "metadata.jsonl"
        info = json.loads(path.read_text(encoding="utf-8"))
        info["external_model_allowed"] = True
        path.write_text(json.dumps(info), encoding="utf-8")
        for fn in (bm.load_index, bm.build):
            with self.assertRaises(ValueError):
                fn(self.root)

    def test_corrupt_index_is_rejected(self):
        path = self.folder / "bm25.json"
        obj = json.loads(path.read_bytes())
        obj["index"]["lengths"][0] += 1
        path.write_bytes(bm.encode(obj))
        with self.assertRaises(ValueError):
            bm.load_index(self.root)


class LocalCorpus(unittest.TestCase):
    def test_decision_02_corpus(self):
        if not (ROOT / "data/index/chunks.jsonl").is_file():
            self.skipTest("Build the local chunks to enable the integration check")
        data = bm.prepare(ROOT)
        self.assertEqual(len(set(data["groups"])), 40)
        self.assertEqual(len(data["chunk_ids"]), 702)
        self.assertEqual(sum(data["lengths"]), 136703)
        self.assertEqual(sum(tf for hits in data["postings"].values() for _, tf in hits), 136703)
        disk = ROOT / "data/index/bm25.json"
        if disk.exists():
            self.assertTrue(bm.load_index(ROOT) == data, "Rebuild the local index")
        group = data["groups"][data["chunk_ids"].index("doc_9042_006")]
        scores = bm.score(data, "material breach 60 days written notice", agreement_group=group)
        self.assertGreater(scores.get("doc_9042_006", 0), 0)
        allowed = {key for key, g in zip(data["chunk_ids"], data["groups"]) if g == group}
        self.assertTrue(set(scores).issubset(allowed))


if __name__ == "__main__":
    unittest.main(verbosity=2)
