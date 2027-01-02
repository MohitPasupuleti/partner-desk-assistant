"""No data, network or model required."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import multi_query_bm25 as mq


def batch(order):
    hits = [dict(chunk_id=cid, file="f", rank=i, score=1, text="sample", agreement_group="A",
                 scope="LOCAL_ONLY", external_model_allowed=False,
                 restrictions=dict(status="INCLUDE_WITH_RESTRICTIONS"))
            for i, cid in enumerate(order, 1)]
    return dict(qid="retrieval-probe", agreement_id="AGR-1234", warnings=["REGISTER_DIFFERS"],
                status="retrieved" if order else "no_match", passages=hits,
                scope="LOCAL_ONLY", external_model_allowed=False)


class MultiTests(unittest.TestCase):
    def setUp(self):
        self.engine = Mock(links={"AGR-1234": ("A", "REGISTER_DIFFERS")}, files={"A":"f"})
        self.engine.retrieve.side_effect = [batch(s) for s in ("AB", "CB", "DB")]

    def test_sum_three_ranks_once(self):
        result = mq.rank(self.engine, "AGR-1234", "What is the fee?")
        self.assertEqual(result[-1][0]["chunk_id"], "B")
        self.assertAlmostEqual(result[-1][0]["score"], 3/62)
        self.assertEqual(len(result[-1]), 3)
        self.assertEqual([c.args[2] for c in self.engine.retrieve.call_args_list],
                         ["What is the fee?", "What is the fee? fees", "fee"])

    def test_deduplicate_identical_queries(self):
        result = mq.rank(self.engine, "AGR-1234", "liability")
        self.assertEqual(self.engine.retrieve.call_count, 1)
        self.assertAlmostEqual(result[-1][0]["score"], 1/61)

    def test_unknown_reference_no_search(self):
        with self.assertRaises(ValueError):
            mq.rank(self.engine, "AGR-0000", "notice")
        self.engine.retrieve.assert_not_called()

    def test_invalid_third_source(self):
        bad = batch("D")
        bad["passages"][0]["agreement_group"] = "wrong"
        self.engine.retrieve.side_effect = [batch("A"), batch("B"), bad]
        with self.assertRaises(ValueError):
            mq.rank(self.engine, "AGR-1234", "What is the fee?")

    def test_no_label_leakage_or_decline_in_denominator(self):
        row = dict(qid="private", agreement_id="AGR-1234", question="What is the fee?",
                   expect="answer", file="f", evidence=["sample"])
        report = list(mq.compare(self.engine, [row, dict(expect="decline")]))
        self.assertEqual(len(report), 8)
        self.assertTrue(all(s["answerable"] == 1 for s in report))
        self.assertNotIn("private", str(self.engine.retrieve.call_args_list))
        self.assertNotIn("sample", str(self.engine.retrieve.call_args_list))


if __name__ == "__main__":
    unittest.main(verbosity=2)
