"""Step 7D. Run python tests/test_run_masking.py locally. No golden answers."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from src import llm_log, run
from src.retrieve import ROOT as CORPUS_ROOT
from test_retrieval_masking import QUERIES, audit_text


def example(*texts):
    return run.Evidence("ready_for_masking", "checked", tuple(
        dict(text=text, rank=i, chunk_id=f"synthetic_{i}", file="doc_0000.txt",
             instrument="main", start_line=i, end_line=i, scope="LOCAL_ONLY",
             external_model_allowed=False) for i, text in enumerate(texts, 1)))


class Masking(unittest.TestCase):
    def assert_blocked(self, result):
        self.assertEqual(result.status, "needs_review")
        self.assertFalse(result.passages)
        self.assertFalse(result.question)
        self.assertIs(result.external_model_allowed, False)

    def test_earlier_stops_do_not_run_masking(self):
        with patch.object(run, "_mask_text") as mask:
            for status in ("needs_review", "decline"):
                result = run.mask_evidence(run.Evidence(status, "stopped"), "test")
                self.assertEqual(result.status, status)
                self.assertFalse(result.passages)
            mask.assert_not_called()

    def test_missing_or_changed_permission_blocks_the_request(self):
        with patch.object(run, "_mask_text") as mask:
            for field, bad in (("scope", "PUBLIC"), ("external_model_allowed", True),
                               ("external_model_allowed", 0), ("external_model_allowed", None)):
                evidence = example("Some words on a page.")
                evidence.passages[0][field] = bad
                self.assert_blocked(run.mask_evidence(evidence, "notice"))
            self.assert_blocked(run.mask_evidence(example(), "notice"))
            mask.assert_not_called()

    def test_real_masker_keeps_source_and_masks_both_inputs(self):
        evidence = example("Email desk@example.com within 30 days.")
        original = deepcopy(evidence)
        out = run.mask_evidence(evidence, "Can I email team@example.com?")
        self.assertEqual(out.status, "ready_for_local_checks")
        self.assertEqual(out.question, "Can I email [REDACTED_EMAIL]?")
        self.assertEqual(out.passages[0].text, "Email [REDACTED_EMAIL] within 30 days.")
        self.assertEqual(evidence, original)
        self.assertNotIn("Email", repr(out.passages[0]))
        self.assertNotIn("Can I", repr(out))
        self.assertEqual(out.scope, "LOCAL_ONLY")
        self.assertIs(out.external_model_allowed, False)

    def test_marker_change_drops_only_that_passage(self):
        for before, after, kind in (
            ("It may not end unless agreed.", "It may end unless agreed.", "condition"),
            ("It must end and must stop.", "It must end and stop.", "condition"),
            ("In 30 days.", "In 60 days.", "duration"),
            ("See section 5.2.", "See section 5.", "section"),
            ("On June 4, 2026.", "On [REDACTED_PERSON].", "calendar"),
            ("On 2026-01-03.", "On 2026-01-04.", "numeric_date"),
        ):
            with self.subTest(kind=kind), patch.object(run, "_mask_text",
                                                       side_effect=["notice", after, "Safe clause."]):
                result = run.mask_evidence(example(before, "Safe clause."), "notice")
                self.assertEqual([p.text for p in result.passages], ["Safe clause."])
                self.assertTrue(result.incomplete)
            with self.subTest(only=kind), patch.object(run, "_mask_text", side_effect=["notice", after]):
                result = run.mask_evidence(example(before), "notice")
                self.assert_blocked(result)
                self.assertEqual(result.reason, "changed_" + kind)

    def test_question_loss_stops_before_passages(self):
        with patch.object(run, "_mask_text", return_value="May I cancel?") as mask:
            self.assert_blocked(run.mask_evidence(example("Safe clause."), "May I not cancel?"))
            self.assertEqual(mask.call_count, 1)

    def test_failed_or_empty_output_cannot_fall_back_to_original(self):
        for bad in (None, "  ", "[REDACTED_PERSON].", ValueError("private detail")):
            with patch.object(run, "_mask_text", side_effect=["notice", bad]):
                self.assert_blocked(run.mask_evidence(example("Original phrase."), "notice"))

    def test_client_gets_a_decline_without_private_content(self):
        with patch.object(run, "check_evidence", return_value=example("Party must give notice.")), \
             patch.object(run, "_mask_text", side_effect=["notice", "Party give notice."]):
            reply = run.pipeline({"qid": "test", "agreement_id": "AGR-0000", "question": "notice"})
            self.assertEqual(run.validate_reply(reply)["route"], "decline")
            self.assertEqual(reply["citations"], [])
            self.assertNotIn("Party", reply["answer"])


@unittest.skipUnless((CORPUS_ROOT / "data/index/bm25.json").is_file(), "Local index unavailable")
class LocalCorpus(unittest.TestCase):
    def test_all_development_requests(self):
        # Compare against the independent Step 4E checks. Never print request data.
        engine = run.get_retriever()
        counts, reasons, unique = Counter(), Counter(), set()
        changed = 0
        with patch.object(llm_log, "logged_call", side_effect=AssertionError("Model call")) as calls, \
             patch("socket.socket.connect", side_effect=AssertionError("Network call")) as network:
            for key in engine.links:
                for topic, query in QUERIES.items():
                    request = dict(qid=topic, agreement_id=key, question=query)
                    approved = run.check_evidence(request)
                    original = deepcopy(approved)
                    out = run.mask_evidence(approved, query)
                    self.assertTrue(approved == original, "Source evidence changed")
                    self.assertFalse(out.external_model_allowed)
                    counts[out.status] += 1
                    if approved.status != "ready_for_masking":
                        self.assertEqual(out.status, approved.status)
                        self.assertEqual(out.reason, approved.reason)
                    unique.update(p["chunk_id"] for p in approved.passages)
                    if out.status != "ready_for_local_checks":
                        self.assertFalse(out.passages or out.question)
                        if approved.status == "ready_for_masking":
                            self.assertTrue(out.reason.startswith("changed_"), "Unexpected masking failure")
                            reasons[out.reason] += 1
                        continue
                    self.assertEqual(approved.status, "ready_for_masking")
                    kept = {p.chunk_id for p in out.passages}
                    self.assertTrue(kept)
                    self.assertFalse(audit_text(query, out.question, Counter()))
                    for src, copy in zip([p for p in approved.passages if p["chunk_id"] in kept], out.passages):
                        self.assertTrue(all(src[k] == getattr(copy, k) for k in
                                            ("rank", "chunk_id", "file", "instrument", "start_line", "end_line")))
                        self.assertFalse(audit_text(src["text"], copy.text, Counter()))
                        changed += int(src["text"] != copy.text)
            self.assertEqual(calls.call_count + network.call_count, 0)
        print("\nLocal development requests:", sum(counts.values()), dict(counts))
        print("Distinct eligible passages:", len(unique), "| Requests held after masking:", dict(reasons))
        self.assertEqual(sum(counts.values()), 246)
        self.assertGreater(counts["ready_for_local_checks"], 0)
        self.assertGreater(changed, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
