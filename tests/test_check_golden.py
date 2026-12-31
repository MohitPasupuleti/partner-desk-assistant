"""Tests for tools/check_golden.py. Run from the repository root:

    python -m unittest tests.test_check_golden -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "client")]
import accept          # the client's scorer
import check_golden as cg

SALT = "test"
CLAUSE = "Either party may end this agreement by giving ninety days written notice to the other party."
OTHER = "The supplier shall deliver all goods to the warehouse of the buyer within ten days of each order."


def fake_index(**files):
    """An index in the scorer's own format, built from short made-up texts."""
    return {name + ".txt": {accept.h(SALT, g) for g in accept.runs(accept.toks(text), 5)} for name, text in files.items()}


INDEX = fake_index(doc_1=CLAUSE + " " + OTHER, doc_2=OTHER + " Nothing else is agreed between the two companies here.", doc_empty="")


def answer(qid="G01", **change):
    row = {"qid": qid, "agreement_id": "AGR-1001", "question": f"Can we leave early? {qid}", "labeller_1": "answer",
           "labeller_2": "answer", "expect": "answer", "file": "doc_1.txt", "evidence": [CLAUSE]}
    return {**row, **change}


def decline(qid="G02", **change):
    return answer(qid, **{"labeller_1": "decline", "labeller_2": "decline", "expect": "decline", "file": "", "evidence": [], **change})


def full_set():
    """24 questions over 12 agreements, 8 of them declines: exactly the minimum on questions and declines."""
    rows = [answer(f"G{i:02d}") for i in range(16)] + [decline(f"G{i:02d}") for i in range(16, 24)]
    return [{**r, "agreement_id": f"AGR-{1000 + i % 12}"} for i, r in enumerate(rows)]


class RowChecks(unittest.TestCase):
    def fixes(self, row, index=INDEX):
        return " ".join(cg.check_row(row, SALT, index)[0])

    def looks(self, row, index=INDEX):
        return " ".join(cg.check_row(row, SALT, index)[1])

    def test_good_answer_and_good_decline_are_clean(self):
        self.assertEqual(cg.check_row(answer(), SALT, INDEX), ([], []))
        self.assertEqual(cg.check_row(decline(), SALT, INDEX), ([], []))

    def test_missing_second_label_must_be_fixed(self):
        self.assertIn("labeller_2", self.fixes(answer(labeller_2="")))

    def test_answer_without_a_file_must_be_fixed(self):
        self.assertIn("file", self.fixes(answer(file="")))

    def test_answer_without_evidence_must_be_fixed(self):
        self.assertIn("evidence", self.fixes(answer(evidence=[])))

    def test_evidence_given_as_plain_text_must_be_fixed(self):
        self.assertIn("list", self.fixes(answer(evidence=CLAUSE)))

    def test_paraphrased_evidence_must_be_fixed(self):
        self.assertIn("not in doc_1.txt", self.fixes(answer(evidence=["You can leave whenever you like if you tell them three months before."])))

    def test_real_clause_with_the_wrong_file_must_be_fixed(self):
        self.assertIn("not in doc_2.txt", self.fixes(answer(file="doc_2.txt")))

    def test_file_outside_the_pack_must_be_fixed(self):
        self.assertIn("not a file", self.fixes(answer(file="doc_9.txt")))

    def test_evidence_in_an_empty_file_must_be_fixed(self):
        self.assertIn("not in doc_empty.txt", self.fixes(answer(file="doc_empty.txt")))

    def test_evidence_under_five_words_must_be_fixed(self):
        self.assertIn("too short", self.fixes(answer(evidence=["Either party may end"])))

    def test_evidence_with_a_small_copying_slip_is_flagged(self):
        slip = (CLAUSE + " " + OTHER).replace("ten days", "eleven days")
        self.assertIn("copy it again", self.looks(answer(evidence=[slip])))

    def test_decline_that_still_holds_evidence_must_be_fixed(self):
        self.assertIn("decline", self.fixes(decline(evidence=[CLAUSE])))

    def test_final_label_against_both_labellers_is_flagged(self):
        self.assertIn("both labellers", self.looks(answer(labeller_1="decline", labeller_2="decline")))

    def test_a_twin_file_is_flagged(self):
        twins = fake_index(doc_1=CLAUSE + " " + OTHER, doc_7=CLAUSE + " " + OTHER)
        self.assertIn("doc_7.txt", self.looks(answer(), twins))

    def test_wrong_file_message_names_the_right_file(self):
        fix, look = cg.check_row(answer(file="doc_2.txt"), SALT, INDEX)
        self.assertIn("It is in doc_1.txt", " ".join(fix))
        self.assertEqual(look, [])

    def test_blank_labels_are_not_called_agreement(self):
        self.assertEqual(self.looks(answer(labeller_1="", labeller_2="")), "")

    def test_evidence_that_is_not_text_must_be_fixed(self):
        self.assertIn("list of quotes", self.fixes(answer(evidence=[5])))


class SetChecks(unittest.TestCase):
    def fixes(self, rows):
        return " ".join(cg.check_set(rows))

    def test_the_minimum_set_passes(self):
        self.assertEqual(cg.check_set(full_set()), [])

    def test_too_few_questions(self):
        self.assertIn("23 questions", self.fixes(full_set()[1:]))

    def test_too_few_declines(self):
        self.assertIn("7 declines", self.fixes(full_set()[:-1] + [answer("G99")]))

    def test_too_few_agreements(self):
        rows = [{**r, "agreement_id": f"AGR-{1000 + i % 9}"} for i, r in enumerate(full_set())]
        self.assertIn("9 agreements", self.fixes(rows))

    def test_repeated_qid(self):
        self.assertIn("G01", self.fixes(full_set() + [answer("G01", question="Something new?")]))

    def test_same_question_twice_ignoring_case_and_punctuation(self):
        rows = full_set() + [answer("G50", question="Who pays?"), answer("G51", question="who PAYS")]
        self.assertIn("G51", self.fixes(rows))

    def test_blank_questions_are_not_called_repeats(self):
        rows = full_set() + [answer("G50", question=""), answer("G51", question="")]
        self.assertEqual(cg.check_set(rows), [])


class CommandLine(unittest.TestCase):
    def run_on(self, rows):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "golden.jsonl"
            path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            return cg.main(["--file", str(path)])

    def test_real_client_files_accept_a_real_clause_but_not_a_short_set(self):
        samples = accept.read_jsonl(ROOT / "client" / "sample_questions.jsonl")
        key, index = accept.load_key()
        for s in samples:
            row = {**s, "labeller_1": s["expect"], "labeller_2": s["expect"]}
            self.assertEqual(cg.check_row(row, key["salt"], index), ([], []), s["qid"])
        self.assertEqual(self.run_on([{**s, "labeller_1": s["expect"], "labeller_2": s["expect"]} for s in samples]), 1)

    def test_a_complete_set_exits_with_zero(self):
        samples = accept.read_jsonl(ROOT / "client" / "sample_questions.jsonl")
        yes, no = samples[0], samples[3]
        rows = []
        for i in range(24):
            s = yes if i < 16 else no
            rows.append({**s, "qid": f"G{i:02d}", "agreement_id": f"AGR-{1000 + i % 12}", "question": f"Made-up question number {i}",
                         "labeller_1": s["expect"], "labeller_2": s["expect"]})
        self.assertEqual(self.run_on(rows), 0)


if __name__ == "__main__":
    unittest.main(buffer=True)
