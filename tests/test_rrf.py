"""Synthetic ranking checks only. No model or corpus is loaded."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.rrf import fuse


def batch(ids):
    hits = [dict(chunk_id=cid, rank=i, score=1, agreement_group="A", file="doc_0001.txt",
                 scope="LOCAL_ONLY", external_model_allowed=False,
                 restrictions={"status": "INCLUDE_WITH_RESTRICTIONS"})
            for i, cid in enumerate(ids, 1)]
    return dict(qid="test", agreement_id="AGR-0001", warnings=["REGISTER_DIFFERS"],
                scope="LOCAL_ONLY", external_model_allowed=False,
                status="retrieved" if hits else "no_match", passages=hits)


def combine(a, b, **kwargs):
    return fuse(a, b, group="A", filename="doc_0001.txt", **kwargs)


class FusionTests(unittest.TestCase):
    def test_shared_candidate_wins(self):
        a, b = batch("ABC"), batch("DBE")
        r = combine(a, b)
        self.assertEqual([p["chunk_id"] for p in r["passages"]], list("BAD"))
        self.assertAlmostEqual(r["passages"][0]["score"], 2/62)
        self.assertEqual(r["warnings"], ["REGISTER_DIFFERS"])
        self.assertEqual(a, batch("ABC"))
        print("\nSynthetic only | BM25 A B C | Dense D B E | RRF B A D")

    def test_tie_break_and_limit(self):
        self.assertEqual(combine(batch("Z"), batch("A"), top_k=1)["passages"][0]["chunk_id"], "A")

    def test_empty(self):
        self.assertEqual(combine(batch(""), batch(""))["status"], "no_match")
        self.assertEqual(len(combine(batch(""), batch("A"))["passages"]), 1)

    def test_no_fallback_or_mixed_requests(self):
        for change in (dict(status="needs_review"), dict(qid="other"), dict(agreement_id="AGR-0002"),
                       dict(warnings=[]), dict(external_model_allowed=True)):
            with self.assertRaises(ValueError):
                combine(batch("A"), dict(batch("B"), **change))

    def test_reject_invalid_sources(self):
        for change in (dict(agreement_group="B"), dict(file="other"), dict(scope="PUBLIC"),
                       dict(external_model_allowed=True), dict(rank=3), dict(text="conflict")):
            b = batch("A")
            b["passages"][0].update(change)
            with self.assertRaises(ValueError):
                combine(batch("A"), b)

    def test_reject_duplicates_and_invalid_limits(self):
        with self.assertRaises(ValueError):
            combine(batch("AA"), batch("B"))
        for options in (dict(top_k=0), dict(k=-1)):
            with self.assertRaises(ValueError):
                combine(batch("A"), batch("B"), **options)


if __name__ == "__main__":
    unittest.main(verbosity=2)
