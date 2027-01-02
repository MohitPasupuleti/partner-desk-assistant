"""Run with python -I -S -B tests/test_bm25_experiment.py."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import bm25_experiment as exp


class ExperimentTests(unittest.TestCase):
    def test_filter_preserves_contract_terms(self):
        q = "Please, what is the AGR-0042 notice under Section 5.2 before 2027-01-01?"
        self.assertEqual(exp.filter_query(q), "agr-0042 notice under section 5.2 before 2027 01 01")
        text = "may shall must can not no never unless except without if after within 30 days"
        self.assertEqual(exp.filter_query("the " + text), text)
        self.assertEqual(exp.filter_query("Does the supplier not pay the fee?"), "supplier not pay fee")

    def test_filter_repeated_terms_and_fallback(self):
        self.assertEqual(exp.filter_query("The fee fee isn't paid"), "fee fee not paid")
        for q in ("", "What is the?", "No notice required"):
            self.assertEqual(exp.filter_query(q), q)

    def test_filter_only_no_expansion(self):
        engine = Mock()
        engine.retrieve.return_value = dict(status="no_match", scope="LOCAL_ONLY",
                                            external_model_allowed=False, passages=[])
        row = dict(agreement_id="AGR-0001", question="What is the payment?", expect="answer",
                   file="a", evidence=["private"])
        pairs = exp.compare(engine, [row], exp.filter_query)
        self.assertEqual([c.args[2] for c in engine.retrieve.call_args_list], [row["question"], "payment"])
        self.assertEqual(next(exp.summarize(pairs, "filtered"))["filtered_hits"], 0)

    def test_expansion_preserves_negation_numbers_and_original(self):
        q = "AGR-0001 may not terminate unless Section 5.2 permits 30 days."
        text = exp.expand(q)
        self.assertTrue(text.startswith(q + " "))
        self.assertIn("termination", text.split())
        self.assertEqual(exp.expand(text), text)
        self.assertEqual(exp.expand("unless 5.2"), "unless 5.2")

    def test_exact_file_and_eight_word_span(self):
        hits = [dict(rank=1, file="a", text="one two three four five six seven eight"),
                dict(rank=2, file="b", text="One two three, four five six seven EIGHT.")]
        ev = ["zero one two three four five six seven eight"]
        self.assertEqual(exp.first_match(hits, "b", ev), 2)
        self.assertEqual(exp.first_match(hits, "c", ev), 0)
        self.assertEqual(exp.first_match(hits, "b", ["one two three four five six seven nine"]), 0)
        self.assertEqual(exp.first_match(hits, "b", ["one two three"]), 2)

    def test_no_labels_or_evidence_sent_to_retriever(self):
        engine = Mock()
        engine.retrieve.return_value = dict(status="no_match", scope="LOCAL_ONLY",
                                            external_model_allowed=False, passages=[])
        q = dict(agreement_id="AGR-0001", qid="private", question="notice", expect="answer",
                 file="a", evidence=["private evidence"])
        self.assertEqual(exp.compare(engine, [q, dict(expect="decline")]), [(0, 0)])
        self.assertEqual(engine.retrieve.call_count, 2)
        for call, query in zip(engine.retrieve.call_args_list, ("notice", "notice notices")):
            self.assertEqual(call.args, ("retrieval-probe", "AGR-0001", query))
            self.assertEqual(call.kwargs, {"top_k": 3})

    def test_blocked_route_fails_instead_of_counting_a_miss(self):
        engine = Mock()
        engine.retrieve.return_value = dict(status="needs_review")
        with self.assertRaises(ValueError):
            exp.candidates(engine, "invalid", "notice")
        self.assertEqual(engine.retrieve.call_count, 1)

    def test_gains_and_losses_include_misses(self):
        first, third = exp.summarize([(0, 1), (1, 3), (3, 0), (0, 0)])
        self.assertEqual((first["gained"], first["lost"], first["baseline_hits"]), (1, 1, 1))
        self.assertEqual((third["gained"], third["lost"], third["baseline_hits"]), (1, 1, 2))
        self.assertEqual(third["delta_pp"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
