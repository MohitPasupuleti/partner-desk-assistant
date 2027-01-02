"""Synthetic unit tests and offline integration checks. No golden or frozen inputs."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import extractive, run
from src.retrieve import ROOT


RULE = "Either party may terminate this agreement on 30 days of written notice."
QUESTION = "What written notice is required?"


def choose(*texts, question=QUESTION, original=None, masked=None, isolate=None, start=None, end=None, **options):
    chunks, hits = {}, []
    for i, text in enumerate(texts, 1):
        cid = f"synthetic_{i}"
        chunks[cid] = dict(chunk_id=cid, file="doc_0000.txt", start_line=start or i, end_line=end or start or i,
                           text=text, source_sha256="fixture", instrument="main",
                           scope="LOCAL_ONLY", external_model_allowed=False)
        hits.append(run.MaskedPassage(i, cid, "doc_0000.txt", "main", start or i, end or start or i,
                                      text if masked is None else masked))
    context = run.MaskedContext("ready_for_local_checks", "masked", question, tuple(hits))
    with patch.object(extractive, "source_lines", return_value=original or texts):
        return extractive.select_quote(context, chunks, isolate or (lambda s: (s, None)), **options)


class Selection(unittest.TestCase):
    def test_retry_skips_equivalent_copies_and_preserves_the_next_rule(self):
        duplicate = RULE[:-1].upper().replace(" ", "  ") + "!"
        alternative = "Either party may terminate on 60 days written notice.  Except when payment is overdue."
        self.assertEqual(choose(RULE, duplicate, alternative)["quote"], RULE)
        self.assertEqual(choose(RULE, duplicate, alternative, excluded_quotes=[RULE])["quote"], alternative)
        self.assertIsNone(choose(RULE, duplicate, excluded_quotes=[RULE]))

    def test_retry_can_use_a_different_sentence_in_the_same_chunk(self):
        other = "Termination requires 60 days written notice from the supplier."
        self.assertEqual(choose(RULE + " " + other, excluded_quotes=[RULE])["quote"], other)

    def test_retry_keeps_relevance_source_and_masking_checks(self):
        other = "Termination requires 60 days written notice from the supplier."
        self.assertIsNone(choose(RULE, other, question="Termination on 30 days notice?", excluded_quotes=[RULE]))
        self.assertIsNone(choose(RULE, other, original=(RULE, other.replace("60", "90")), excluded_quotes=[RULE]))
        self.assertIsNone(choose(RULE, other, excluded_quotes=[RULE], isolate=lambda s: ("[REDACTED_PERSON]", None)))

    def test_verbatim_even_when_a_more_relevant_hit_is_second(self):
        weak = "Each notice must be posted within 10 days."
        self.assertEqual(choose(weak, RULE), {"file": "doc_0000.txt", "quote": RULE})

    def test_preserves_exception_and_spacing(self):
        sentence = RULE + "  However, this rule excludes a material breach."
        self.assertEqual(choose(sentence)["quote"], sentence)
        self.assertIsNone(choose(RULE, original=(RULE, "However, there is an exception.")))

    def test_wrong_or_incomplete_source(self):
        self.assertIsNone(choose(RULE, original=(RULE.replace("30", "90"),)))
        self.assertIsNone(choose(RULE, original=("Upon breach, " + RULE,)))
        self.assertIsNone(choose(RULE[:-1]))

    def test_no_truncation_or_tiny_quotes(self):
        self.assertIsNone(choose("Termination requires notice.", question="termination notice"))
        self.assertIsNone(choose(RULE[:-1] + " from" * 120 + "."))

    def test_rejects_unrelated_or_unqualified_match(self):
        for q in ("Can the supplier assign shares?", "What does this agreement say?",
                  "Must I give notice of a 90 days delay?",
                  "What is the notice email address?"):
            with self.subTest(q=q):
                self.assertIsNone(choose(RULE, question=q))

    def test_topic_question_needs_the_rule_and_returns_the_whole_clause(self):
        clause = ("Either party may terminate this agreement\nat any time without cause by giving\n"
                  "the other 30 days written notice.")
        ask = "Can we leave early for no reason?"
        self.assertEqual(choose(clause, question=ask, original=clause.split("\n"), end=3)["quote"], clause)
        self.assertIsNone(choose("Either party may terminate this agreement for breach.", question=ask))
        # A clause with a hidden name is skipped. The next best clause can still answer.
        hide = lambda s: (s.replace("cause", "[REDACTED_PERSON]"), None)
        self.assertEqual(choose(clause.replace("\n", " "), RULE, question=ask, isolate=hide)["quote"], RULE)
        self.assertIsNone(choose(RULE, question=ask, excluded_quotes=[RULE]))
        # A page break can cut a sentence. Half a rule is never an answer.
        half = RULE[:-1]
        self.assertIsNone(choose(half, question=ask, original=(half, "", "if the other side agrees.")))
        part = "either party may terminate at any time on notice."
        self.assertIsNone(choose(part, question=ask, original=("After the first year", "", part), start=3))
        for source in ((RULE, "However, there is an exception."), ("Upon breach, " + RULE,)):
            self.assertIsNone(choose(RULE, question=ask, original=source))

    def test_masked_name_in_the_question_does_not_stop_the_answer(self):
        self.assertEqual(choose(RULE, question="Can [REDACTED_PERSON] leave early?")["quote"], RULE)
        self.assertEqual(choose(RULE, question="Must [REDACTED_PERSON] give written notice?")["quote"], RULE)
        for private in ("Can we leave early? Mail [REDACTED_EMAIL]", "Can we leave early? Give me their phone"):
            self.assertIsNone(choose(RULE, question=private))

    def test_redaction_is_never_reversed(self):
        self.assertIsNone(choose(RULE, masked=RULE.replace("party", "[REDACTED_PERSON]")))
        self.assertIsNone(choose(RULE, isolate=lambda s: ("[REDACTED_PERSON]", None)))
        self.assertIsNone(choose(RULE, isolate=lambda s: ("", "mask_failed")))

    def test_atomic_batch_rejects_duplicate_or_labelled_inputs(self):
        row = dict(qid="one", agreement_id="invalid", question="notice")
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "out.jsonl"
            self.assertEqual(run.run_batch([row], dest), (1, 0))
            previous = dest.read_bytes()
            self.assertEqual(json.loads(previous)["citations"], [])
            for invalid in ([], [row, row], [dict(row, label="yes")]):
                with self.assertRaises(ValueError):
                    run.run_batch(invalid, dest)
                self.assertEqual(previous, dest.read_bytes())


@unittest.skipUnless((ROOT / "data/index/bm25.json").is_file(), "Local index unavailable")
class LocalBaseline(unittest.TestCase):
    def test_answer_and_decline_with_real_index(self):
        from src import llm_log
        cases = (
            ("doc_4893.txt", "termination notice", "answer"),
            ("doc_9042.txt", "termination notice", "answer"),
            ("doc_5288.txt", "zzunfindabletermzz", "decline"),
        )
        with patch.object(llm_log, "logged_call", side_effect=AssertionError("Model call")), \
             patch("socket.socket.connect", side_effect=AssertionError("Network connection")):
            for file, query, expected in cases:
                request = dict(qid="probe", agreement_id=run._demo_id(file), question=query)
                reply = run.validate_reply(run.pipeline(request))
                self.assertEqual(reply["route"], expected)
                if expected == "answer":
                    cite, = reply["citations"]
                    self.assertTrue(cite["file"] == file and reply["answer"].endswith(cite["quote"]))
                    self.assertEqual(file == "doc_9042.txt", "may be missing or hidden" in reply["answer"])
                    eligible = run.check_evidence(request)
                    self.assertTrue(any(cite["quote"] in p["text"] for p in eligible.passages))
                else:
                    self.assertFalse(reply["citations"])

    def test_changed_source_digest_stops_run(self):
        with self.assertRaises(ValueError):
            extractive.source_lines("doc_5288.txt", "wrong")


if __name__ == "__main__":
    unittest.main(verbosity=2)
