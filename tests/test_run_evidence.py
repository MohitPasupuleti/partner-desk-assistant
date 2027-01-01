"""Run python tests/test_run_evidence.py from the repository root."""
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import run
from src.retrieve import ROOT


REQUEST = {"qid": "probe", "agreement_id": "AGR-1234", "question": "notice"}


def candidate(rank, flags=()):
    text = "Each party must give written notice."
    rules = dict.fromkeys(run.DOCUMENT_FIELDS, "")
    rules.update(status=run.INCLUDE, register_link="REGISTER_FITS")
    return dict(file="doc_1234.txt", agreement_group="group", chunk_id=f"sample-{rank}",
                start_line=rank, end_line=rank, start_char=0, end_char_exclusive=len(text),
                text=text, instrument="main", flags=list(flags), restrictions=rules,
                scope="LOCAL_ONLY", external_model_allowed=False, rank=rank, score=10 / rank)


class EvidenceChecks(unittest.TestCase):
    def setUp(self):
        self.result = dict(qid="probe", agreement_id="AGR-1234", status="retrieved",
                           reason=None, warnings=[], passages=[], scope="LOCAL_ONLY",
                           external_model_allowed=False)
        self.engine = SimpleNamespace(links={"AGR-1234": ("group", "REGISTER_FITS")},
                                      files={"group": "doc_1234.txt"}, chunks={},
                                      retrieve=Mock(return_value=self.result))
        mock = patch.object(run, "get_retriever", return_value=self.engine)
        mock.start()
        self.addCleanup(mock.stop)
        self.install(candidate(1))

    def install(self, *hits):
        self.result["passages"] = list(hits)
        self.engine.chunks = {p["chunk_id"]: deepcopy({k: v for k, v in p.items()
                              if k not in ("rank", "score")}) for p in hits}

    def held(self, request=REQUEST):
        decision = run.check_evidence(request)
        self.assertEqual(decision.status, "needs_review")
        self.assertFalse(decision.passages)
        reply = run.validate_reply(run.pipeline(request))
        self.assertEqual(reply["route"], "decline")
        self.assertFalse(reply["citations"])

    def test_invalid_input_and_labels_do_not_search(self):
        for change in ({"agreement_id": "doc_1234.txt"}, {"question": " "}):
            self.assertEqual(run.pipeline({**REQUEST, **change})["route"], "decline")
        with self.assertRaises(ValueError):
            run.pipeline({**REQUEST, "label": "answer"})
        self.engine.retrieve.assert_not_called()

    def test_unknown_disputed_and_warning_never_fall_back(self):
        self.held({**REQUEST, "agreement_id": "AGR-1111"})
        for route in [(None, "disputed_reference"), (None, "unresolved_reference"),
                      ("group", "REGISTER_DIFFERS")]:
            self.engine.links["AGR-1234"] = route
            self.held()
        self.engine.retrieve.assert_not_called()

    def test_response_must_match_the_local_request(self):
        for change in (dict(qid="another"), dict(agreement_id="AGR-5678"),
                       dict(warnings=["REGISTER_DIFFERS"]), dict(status="unexpected"),
                       dict(external_model_allowed=True), dict(scope="other"), dict(passages=[])):
            with self.subTest(change=change), patch.dict(self.result, change):
                self.held()

    def test_source_tampering_rejects_the_batch(self):
        for change in (dict(file="doc_9999.txt"), dict(start_line=42), dict(text="altered"),
                       dict(agreement_group="different"), dict(instrument="amendment"),
                       dict(chunk_id="unknown"), dict(flags=["changed"]), dict(restrictions={})):
            self.install(candidate(1), candidate(2))
            self.result["passages"][1].update(change)
            self.held()

    def test_missing_restrictions_and_malformed_sources(self):
        for change in (dict(external_model_allowed=0), dict(scope="other"), dict(flags=None),
                       dict(start_line=0), dict(end_char_exclusive=1), dict(instrument=""),
                       dict(restrictions={}), dict(rank=2), dict(score=float("nan")), dict(score=0)):
            self.install({**candidate(1), **change})
            self.held()
        for key, value in (("status", "EXCLUDE"), ("register_link", "REGISTER_DIFFERS")):
            hit = candidate(1)
            hit["restrictions"][key] = value
            self.install(hit)
            self.held()

    def test_duplicate_and_mixed_instruments(self):
        self.install(candidate(1), {**candidate(1), "rank": 2})
        self.held()
        self.install(candidate(1), {**candidate(2), "instrument": "Amendment No. 2"})
        self.held()

    def test_withhold_only_flagged_hits_and_preserve_order(self):
        self.install(candidate(1, ["MAY_BE_IN_LOST_PART"]), candidate(2, ["SUSPECTED_INCOMPLETE"]),
                     candidate(3, ["NOTICE_WINDOW"]))
        result = run.check_evidence(REQUEST)
        self.assertEqual(result.status, "ready_for_masking")
        self.assertEqual([p["rank"] for p in result.passages], [2, 3])
        self.assertEqual(result.withheld_ranks, (1,))
        self.assertNotIn("written notice", repr(result))
        self.assertEqual(len(self.result["passages"]), 3)
        # Step 7E implements the previously unfinished answer stage.
        context = run.prepare_context(REQUEST)
        self.assertEqual(context.status, "ready_for_local_checks")
        self.assertEqual([p.rank for p in context.passages], [2, 3])

    def test_no_usable_evidence(self):
        for flag in ("TEXT_LEFT_BLANK", "NOT_CONTRACT_TEXT", "INSTRUCTION_LIKE_TEXT",
                     "REVIEW_REQUIRED", "MASKED_ON_PURPOSE", "TRANSFER_NOT_SHOWN"):
            self.install(candidate(1, [flag]))
            self.held()
        self.install({**candidate(1), "text": "Too short", "end_char_exclusive": 9})
        self.held()

    def test_no_overlap_is_a_search_decline(self):
        self.result.update(status="no_match", passages=[], reason="no_term_overlap")
        self.assertEqual(run.check_evidence(REQUEST).reason, "no_match")
        self.assertEqual(run.pipeline(REQUEST)["citations"], [])


@unittest.skipUnless((ROOT / "data/index/bm25.json").is_file(), "Local index unavailable")
class LocalCorpus(unittest.TestCase):
    def test_development_probes(self):
        for filename, question, status, ranks in (
                ("doc_5288.txt", "termination notice", "ready_for_masking", [1, 2, 3]),
                ("doc_7080.txt", "termination notice", "ready_for_masking", [2, 3]),
                ("doc_9042.txt", "material breach 60 days written notice", "needs_review", []),
                ("doc_8596.txt", "fee", "needs_review", []),
                ("doc_5288.txt", "zzunfindabletermzz", "decline", [])):
            with self.subTest(file=filename, expected=status):
                result = run.check_evidence(dict(qid="dev", agreement_id=run._demo_id(filename),
                                                 question=question))
                self.assertEqual(result.status, status)
                self.assertEqual([p["rank"] for p in result.passages], ranks)

    def test_all_register_routes(self):
        engine = run.get_retriever()
        self.assertTrue(engine.links)
        for key, (group, link) in engine.links.items():
            request = {**REQUEST, "agreement_id": key}
            result = run.check_evidence(request)
            if group is None or link != "REGISTER_FITS":
                self.assertEqual(result.status, "needs_review")
                self.assertFalse(result.passages)
                self.assertEqual(run.pipeline(request)["citations"], [])
            for p in result.passages:
                self.assertTrue(p["agreement_group"] == group and p["file"] == engine.files[group])
                self.assertIs(p["external_model_allowed"], False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
