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

    def test_unknown_disputed_and_uncorroborated_never_fall_back(self):
        self.held({**REQUEST, "agreement_id": "AGR-1111"})
        for route in [(None, "disputed_reference"), (None, "unresolved_reference"),
                      ("group", "REGISTER_DIFFERS")]:
            self.engine.links["AGR-1234"] = route
            self.held()
        self.engine.retrieve.assert_not_called()

    def test_only_supported_metadata_differences_qualify(self):
        row = dict(party_a_status="MATCH", party_b_status="MATCH", file_reference_note="",
                   date_status="MATCH", date_role="agreement_date", date_role_strength="strong",
                   law_status="MISMATCH")
        self.assertTrue(run._metadata_only(row))
        signing = dict(row, date_status="OTHER_ROLE", date_role="execution_date", law_status="MISSING")
        self.assertTrue(run._metadata_only(signing))
        for change in (dict(party_b_status="AMBIGUOUS"), dict(party_a_status="MISMATCH"),
                       dict(file_reference_note="disputed"), dict(date_role_strength="weak"),
                       dict(date_role="amendment_date"), dict(date_status="MISMATCH")):
            self.assertFalse(run._metadata_only(dict(signing, **change)))
        # Both parties and the law match. Only the date in the register is different.
        other_date = dict(row, law_status="MATCH", date_status="MISMATCH", date_role="", date_role_strength="")
        self.assertTrue(run._metadata_only(other_date))
        for change in (dict(party_a_status="MISMATCH"), dict(file_reference_note="disputed"),
                       dict(law_status="MISSING"), dict(date_status="UNKNOWN")):
            self.assertFalse(run._metadata_only(dict(other_date, **change)))

    @patch.object(run, "_corroborated", return_value=True)
    def test_warning_must_match_source_and_survive_to_answer(self, check):
        self.engine.links["AGR-1234"] = ("group", "REGISTER_DIFFERS")
        self.result["warnings"] = ["REGISTER_DIFFERS"]
        self.held()  # The indexed passage still says REGISTER_FITS.
        hit = dict(candidate(1), source_sha256="synthetic")
        hit["restrictions"]["register_link"] = "REGISTER_DIFFERS"
        self.install(hit)
        with patch.dict(self.result, warnings=[]):
            self.held()
        cite = {"file": hit["file"], "quote": hit["text"]}
        with patch.object(run, "_mask_text", side_effect=str), \
                patch("src.extractive.source_lines", return_value=(hit["text"],)):
            unrelated = dict(REQUEST, question="royalties")
            self.assertEqual(run.pipeline(unrelated)["citations"], [])
            reply = run.pipeline(REQUEST)
            self.assertIn("register differs", reply["answer"])
            self.assertEqual(reply["citations"], [cite])
        check.assert_called_with(hit["file"])

    def test_topic_question_reads_the_whole_agreement(self):
        # A meaning score can be zero or negative. It orders passages and never approves them.
        self.install(*(dict(candidate(i), score=3 - i) for i in range(1, 6)))
        ask = {**REQUEST, "question": "Can we leave early?"}
        self.assertEqual(len(run.check_evidence(ask).passages), 5)
        self.assertIsNone(self.engine.retrieve.call_args.kwargs["top_k"])
        self.held()  # Any other question still gets the short list only.
        self.assertEqual(self.engine.retrieve.call_args.kwargs["top_k"], run.DEFAULT_K)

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
                       dict(restrictions={}), dict(rank=2), dict(score=float("nan")), dict(score=None)):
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
                     "MASKED_ON_PURPOSE", "TRANSFER_NOT_SHOWN", "VERSION_UNRESOLVED", "NO_CLAUSE_FOUND"):
            self.install(candidate(1, [flag]))
            self.held()
        self.install({**candidate(1), "text": "Too short", "end_char_exclusive": 9})
        self.held()

    def test_absence_label_blocks_only_its_own_topic(self):
        self.install(candidate(1, ["NO_CLAUSE_FOUND:change_of_control"]))
        self.assertEqual(run.check_evidence(REQUEST).status, "ready_for_masking")
        for question in ("What happens on a change of ownership?", "Who controls the brand?"):
            self.held({**REQUEST, "question": question})
        self.install(candidate(1, ["NO_CLAUSE_FOUND:exit_without_cause"]))
        for question in ("Can they exit?", "Can they leave for no cause?"):
            self.held({**REQUEST, "question": question})
        # A joining word is not a topic.
        self.assertTrue(run.check_evidence({**REQUEST, "question": "notice without a date"}).passages)

    def test_incomplete_agreement_warns_in_the_answer(self):
        for flags, warned in ((["REVIEW_REQUIRED"], True), ([], False)):
            hit = dict(candidate(1, flags), source_sha256="synthetic")
            self.install(hit)
            with patch.object(run, "_mask_text", side_effect=str), \
                    patch("src.extractive.source_lines", return_value=(hit["text"],)):
                reply = run.pipeline(REQUEST)
            self.assertEqual(reply["citations"], [{"file": hit["file"], "quote": hit["text"]}])
            self.assertEqual("may be missing or hidden" in reply["answer"], warned)

    def test_no_overlap_is_a_search_decline(self):
        self.result.update(status="no_match", passages=[], reason="no_term_overlap")
        self.assertEqual(run.check_evidence(REQUEST).reason, "no_match")
        self.assertEqual(run.pipeline(REQUEST)["citations"], [])


@unittest.skipUnless((ROOT / "data/index/bm25.json").is_file(), "Local index unavailable")
class LocalCorpus(unittest.TestCase):
    def test_development_probes(self):
        for filename, question, status, ranks in (
                ("doc_5288.txt", "written notice", "ready_for_masking", [1, 2, 3]),
                ("doc_7080.txt", "written notice", "ready_for_masking", [1, 2, 3]),
                ("doc_9042.txt", "material breach 60 days written notice", "ready_for_masking", [1, 2]),
                # Rank 2 holds the fee that was left blank. It must stay out.
                ("doc_8596.txt", "fee", "ready_for_masking", [1]),
                ("doc_5288.txt", "zzunfindabletermzz", "decline", [])):
            with self.subTest(file=filename, expected=status):
                result = run.check_evidence(dict(qid="dev", agreement_id=run._demo_id(filename),
                                                 question=question))
                self.assertEqual(result.status, status)
                self.assertEqual([p["rank"] for p in result.passages], ranks)

    def test_all_register_routes(self):
        engine = run.get_retriever()
        self.assertTrue(engine.links)
        # Single-row files with matching parties and a corroborated date in this handover.
        supported = {"doc_1707.txt", "doc_4326.txt", "doc_5116.txt", "doc_6744.txt", "doc_7003.txt",
                     "doc_2200.txt", "doc_3142.txt", "doc_7140.txt",
                     "doc_8051.txt", "doc_9042.txt", "doc_9132.txt"}
        for key, (group, link) in engine.links.items():
            request = {**REQUEST, "agreement_id": key}
            result = run.check_evidence(request)
            if link == "REGISTER_DIFFERS" and engine.files[group] in supported:
                self.assertNotEqual(result.reason, "register_difference")
            elif group is None or link != "REGISTER_FITS":
                self.assertEqual(result.status, "needs_review")
                self.assertFalse(result.passages)
                self.assertEqual(run.pipeline(request)["citations"], [])
            for p in result.passages:
                self.assertTrue(p["agreement_group"] == group and p["file"] == engine.files[group])
                self.assertIs(p["external_model_allowed"], False)

    def test_changed_audit_cannot_clear_a_warning(self):
        with patch.object(run, "sha256") as digest:
            digest.return_value.hexdigest.return_value = "stale"
            self.assertFalse(run._corroborated("doc_9042.txt"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
