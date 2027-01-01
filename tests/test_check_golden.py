"""Tests for tools/check_golden.py. Run from the repository root:

    python -m unittest tests.test_check_golden -v
"""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


def stock(file, text="", **change):
    """One made-up row of the document inventory."""
    return {**dict(file=file, indexing_status="INCLUDE_WITH_RESTRICTIONS", canonical_file=file, register_link="REGISTER_FITS",
                   clean_sha256=hashlib.sha256(text.encode()).hexdigest()), **change}


class MappingChecks(unittest.TestCase):
    """Is the evidence from the approved copy of the agreement the question is about?"""
    INVENTORY = {r["file"]: r for r in (
        stock("doc_1.txt"), stock("doc_2.txt"), stock("doc_3.txt", indexing_status="EXCLUDE", canonical_file="doc_1.txt"),
        stock("doc_4.txt", indexing_status="EXCLUDE", canonical_file="doc_2.txt"), stock("doc_5.txt", indexing_status="EXCLUDE", canonical_file=""),
        stock("doc_6.txt", canonical_file="doc_1.txt"), stock("doc_7.txt", indexing_status="EXCLUDE"))}
    QUESTIONS = {"G01": dict(qid="G01", question=answer()["question"], agreement_id="AGR-1001", source_file="doc_1.txt")}

    def fixes(self, row, held=()):
        return " ".join(cg.check_mapping(row, self.QUESTIONS, dict(held), self.INVENTORY))

    def test_the_approved_file_and_a_decline_pass(self):
        self.assertEqual(self.fixes(answer()), "")
        self.assertEqual(self.fixes(decline("G01")), "")

    def test_a_duplicate_draft_circular_or_unknown_file_must_be_fixed(self):
        for file in ("doc_3.txt", "doc_4.txt", "doc_5.txt", "doc_6.txt", "doc_7.txt"):
            with self.subTest(file):
                self.assertIn("left out", self.fixes(answer(file=file)))
        self.assertIn("not an agreement", self.fixes(answer(file="doc_9.txt")))

    def test_evidence_from_another_agreement_must_be_fixed(self):
        self.assertIn("about doc_1.txt", self.fixes(answer(file="doc_2.txt")))

    def test_a_wrong_number_or_unknown_question_must_be_fixed(self):
        self.assertIn("agreement number", self.fixes(answer(agreement_id="AGR-2")))
        self.assertIn("draft questions", self.fixes(answer("G77")))

    def test_changed_question_is_rejected_even_on_a_decline(self):
        self.assertIn("wording", self.fixes(decline("G01", question="Changed question?")))

    def test_a_held_number_must_be_fixed_even_on_a_decline(self):
        for row in (answer(), decline("G01")):
            self.assertIn("disputed", self.fixes(row, {"G01": "disputed"}))


class PassageChecks(unittest.TestCase):
    """Where in the approved text does the evidence sit?"""

    def check(self, quote, lines, flags=(), papers=()):
        places = [dict(line=n, flags=dict(flags).get(n, ""), instrument=dict(papers).get(n, "main")) for n in range(1, len(lines) + 1)]
        fix, look = cg.check_passage(quote, lines, places)
        return " ".join(fix), " ".join(look)

    def test_a_clause_over_two_lines_is_clean(self):
        self.assertEqual(self.check(CLAUSE, ["1. ENDING", "Either party may end this agreement by giving ninety", "days written notice to the other party."]), ("", ""))

    def test_text_the_build_removed_must_be_fixed(self):
        self.assertIn("clean copy", self.check(CLAUSE, [OTHER, "", ""], {2: "INSTRUCTION_LIKE_TEXT"})[0])

    def test_a_flagged_line_is_for_a_person_to_judge(self):
        for flag in ("NOT_CONTRACT_TEXT", "CONDITION_LIMITED NOT_CONTRACT_TEXT"):
            fix, look = self.check(CLAUSE, [OTHER, CLAUSE + " Page 4"], {2: flag})
            self.assertEqual(fix, "")
            self.assertIn("line 2", look)

    def test_instruction_or_gap_cannot_support_a_quote(self):
        words = CLAUSE.split()
        for lines in ([OTHER, CLAUSE], [" ".join(words[:8]), "", " ".join(words[8:])]):
            self.assertIn("instruction", self.check(CLAUSE, lines, {2: "INSTRUCTION_LIKE_TEXT"})[0])

    def test_evidence_that_jumps_a_removed_line_is_for_a_person_to_judge(self):
        words = CLAUSE.split()
        lines = [" ".join(words[:8]), "", " ".join(words[8:])]
        self.assertIn("line 2", self.check(CLAUSE, lines, {2: "NOT_CONTRACT_TEXT"})[1])

    def test_a_cut_agreement_can_still_give_a_whole_clause(self):
        self.assertEqual(self.check(CLAUSE, [CLAUSE, "15. The supplier shall"], {1: "SUSPECTED_INCOMPLETE", 2: "CONFIRMED_INCOMPLETE"}), ("", ""))

    def test_evidence_across_two_papers_must_be_fixed(self):
        words = CLAUSE.split()
        self.assertIn("two papers", self.check(CLAUSE, [" ".join(words[:8]), " ".join(words[8:])], (), {2: "Amendment"})[0])

    def test_a_file_with_an_amendment_asks_which_paper_applies(self):
        fix, look = self.check(CLAUSE, [CLAUSE, OTHER], (), {2: "Amendment"})
        self.assertEqual(fix, "")
        self.assertIn("main", look)


class CommandLine(unittest.TestCase):
    def run_on(self, rows, held=(), stale=False, flags="", papers=("main",), missing=False):
        """Run the script with the desk's sample clause as the only text of a made-up clean corpus."""
        with tempfile.TemporaryDirectory() as d, contextlib.ExitStack() as patches:
            path, texts = Path(d) / "golden.jsonl", {}
            path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            for r in rows:
                if r["evidence"]:
                    texts.setdefault(r["file"], {}).update(dict.fromkeys(r["evidence"]))
            texts = {file: "\n".join(quotes) for file, quotes in texts.items()}
            (Path(d) / "contracts").mkdir()
            for file, text in texts.items():
                (Path(d) / "contracts" / file).write_text(text + (" changed" if stale else ""), encoding="utf-8", newline="\n")
            (Path(d) / "source_mapping.jsonl").write_text("\n".join(
                json.dumps(dict(file=f, line=n, flags=flags, instrument=papers[n % len(papers)], action="source"))
                for f, text in texts.items() for n in range(1, text.count("\n") + 2)))
            questions = [dict(qid=r["qid"], question=r["question"], agreement_id=r["agreement_id"], source_file=r["file"]) for r in rows]
            if missing:
                questions.append(dict(qid="G99", question="Missing?", agreement_id="A", source_file="doc_1.txt"))
            patches.enter_context(patch.object(cg, "CLEAN", Path(d)))
            patches.enter_context(patch.object(cg, "load_questions", return_value=(
                questions, dict(held), {f: stock(f, text) for f, text in texts.items()})))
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
        self.assertEqual(self.run_on(rows, missing=True), 1)
        self.assertEqual(self.run_on(rows, held={"G20": "disputed"}), 1)
        self.assertEqual(self.run_on(rows, missing=True, held={"G99": "disputed"}), 0)
        with self.assertRaises(SystemExit) as stopped:
            self.run_on(rows, stale=True)
        self.assertIn("build_corpus", str(stopped.exception))
        # What check_passage finds must reach the result of the whole script.
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(self.run_on(rows, flags="NOT_CONTRACT_TEXT"), 0)
        self.assertIn("LOOK  G00: evidence 1 touches", printed.getvalue())
        two_lines = yes["evidence"][0].split()
        split = [{**r, "evidence": [" ".join(two_lines[:6]) + "\n" + " ".join(two_lines[6:])]} if r["evidence"] else r for r in rows]
        self.assertEqual(self.run_on(split), 0)
        self.assertEqual(self.run_on(split, papers=("main", "Amendment")), 1)


if __name__ == "__main__":
    unittest.main(buffer=True)
