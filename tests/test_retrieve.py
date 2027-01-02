"""python tests/test_retrieve.py. Console output never includes agreement text."""
import json
from collections import Counter
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import retrieve as api


def metadata(number, line, state="REGISTER_FITS"):
    name = f"doc_{number}.txt"
    return dict(file=name, canonical_file=name, agreement_group=name,
                register_link=state, register_lines=str(line), scope="LOCAL_ONLY",
                status="INCLUDE_WITH_RESTRICTIONS", external_model_allowed=False)


class Resolution(unittest.TestCase):
    def test_id_format(self):
        for value in ("agr-0042", "AGR_0042", "AGR 0042", "AGR0042"):
            self.assertEqual(api.normalize_id(value), "AGR-0042")
        for value in ("", None, "doc_0042.txt", "AGR-0042 extra", "0042"):
            self.assertEqual(api.normalize_id(value), "")

    def test_duplicates_and_conflicts(self):
        rows = [("AGR-0001", 5, "doc_1001.txt"), ("AGR-0001", 6, "doc_1002.txt")]
        docs = [metadata(1001, 5), metadata(1002, 6)]
        self.assertEqual(api.resolve_links(rows, docs)["AGR-0001"], (None, "ambiguous_reference"))
        self.assertEqual(api.resolve_links([rows[0]] * 2, docs)["AGR-0001"][0], "doc_1001.txt")

    def test_unmatched_and_excluded(self):
        row = [("AGR-0001", 5, "doc_1001.txt")]
        for doc in (metadata(1002, 5), metadata(1001, 6),
                    metadata(1001, 5, "FILE_REFERENCE_DISPUTED"),
                    dict(metadata(1001, 5), status="EXCLUDE"),
                    dict(metadata(1001, 5), external_model_allowed=True)):
            self.assertIsNone(api.resolve_links(row, [doc])["AGR-0001"][0])

    def test_summary_omits_private_fields(self):
        result = dict(status="retrieved", reason=None, warnings=[], qid="PRIVATE",
                      agreement_id="PRIVATE", passages=[dict(rank=1, file="doc_1001.txt",
                      chunk_id="doc_1001_001", instrument="main", start_line=1,
                      end_line=1, score=1, text="PRIVATE", restrictions={"note": "PRIVATE"})])
        self.assertNotIn("PRIVATE", json.dumps(api.summary(result)))


class LocalHandover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROOT / "data/index/bm25.json").is_file():
            raise unittest.SkipTest("Run python src/index.py for the local integration tests")
        cls.engine = api.Retriever(ROOT)

    def key_for(self, filename):
        return next(key for key, (group, _) in self.engine.links.items()
                    if self.engine.files.get(group) == filename)

    def test_handover_counts_and_review_routes(self):
        counts = Counter(reason for _, reason in self.engine.links.values())
        self.assertEqual(counts, Counter(REGISTER_FITS=24, REGISTER_DIFFERS=14,
                                         disputed_reference=2, unresolved_reference=1))
        for key, (group, _) in self.engine.links.items():
            if group is None:
                result = self.engine.retrieve("test", key, "notice")
                self.assertEqual(result["status"], "needs_review")
                self.assertFalse(result["passages"])

    def test_known_breach_and_warning(self):
        key = self.key_for("doc_9042.txt")
        result = self.engine.retrieve("Q1", key, "material breach 60 days written notice")
        self.assertEqual(result["status"], "retrieved")
        self.assertIn("REGISTER_DIFFERS", result["warnings"])
        best = result["passages"][0]
        self.assertEqual(best["chunk_id"], "doc_9042_006")
        self.assertEqual((best["start_line"], best["end_line"]), (109, 123))
        self.assertTrue(all(r["end_line"] < 187 or r["start_line"] > 188
                            for r in result["passages"]))

    def test_every_routable_id_stays_in_scope(self):
        for key, (group, _) in self.engine.links.items():
            if group is None:
                continue
            result = self.engine.retrieve("Q2", key, "termination notice", top_k=5)
            self.assertIs(result["external_model_allowed"], False)
            passages = result["passages"]
            self.assertLessEqual(len(passages), 5)
            self.assertEqual([r["rank"] for r in passages], list(range(1, len(passages) + 1)))
            self.assertEqual([(-r["score"], r["chunk_id"]) for r in passages],
                             sorted((-r["score"], r["chunk_id"]) for r in passages))
            for r in passages:
                self.assertEqual(r["agreement_group"], group)
                self.assertEqual(r["file"], self.engine.files[group])
                self.assertGreater(r["score"], 0)
                self.assertIs(r["external_model_allowed"], False)
                self.assertTrue(r["text"] and r["restrictions"] and r["instrument"])

    def test_canonical_duplicate(self):
        key = self.key_for("doc_7080.txt")
        result = self.engine.retrieve("Q3", key, "notice termination agreement")
        self.assertTrue(result["passages"])
        self.assertTrue(all(r["file"] == "doc_7080.txt" for r in result["passages"]))

    def test_missing_id_and_empty_search(self):
        key = self.key_for("doc_4857.txt")
        for query in ("...", "zzunfindabletermzz"):
            result = self.engine.retrieve("Q4", key, query)
            self.assertEqual(result["status"], "no_match")
            self.assertFalse(result["passages"])
        result = self.engine.retrieve("Q4", "doc_4857.txt", "notice")
        self.assertEqual(result["status"], "needs_review")
        self.assertFalse(result["passages"])

    def test_top_k_and_isolation(self):
        key = self.key_for("doc_3147.txt")
        for k in (0, -1, 2.5, True):
            with self.assertRaises(ValueError):
                self.engine.retrieve("Q5", key, "notice", top_k=k)
        whole = self.engine.retrieve("Q5", key, "zzunfindabletermzz", top_k=None)
        self.assertEqual({p["chunk_id"] for p in whole["passages"]},
                         {c for c, r in self.engine.chunks.items() if r["file"] == "doc_3147.txt"})
        self.assertEqual({p["score"] for p in whole["passages"]}, {0.0})
        first = self.engine.retrieve("Q5", key, "notice", top_k=1)
        self.assertEqual(len(first["passages"]), 1)
        first["passages"][0]["flags"].append("TEST_CHANGE")
        second = self.engine.retrieve("Q5", key, "notice", top_k=1)
        self.assertNotIn("TEST_CHANGE", second["passages"][0]["flags"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
