"""Tests for the evaluation tools: python tests/test_eval_tools.py. Synthetic data only, no model is called."""
import contextlib
import csv
import io
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "client")]
import accept
import compare_runs
import merge_labels
import run_golden

CLAUSE = "Either party may end this agreement by giving ninety days written notice to the other party."
OTHER = "The supplier shall deliver all goods to the warehouse of the buyer within ten days of each order."


def row(qid, label="answer", file="doc_1.txt", evidence=CLAUSE, question="Can we leave early?"):
    return dict(qid=qid, agreement_id="AGR-1", question=question, label=label, file=file, evidence=evidence)


def no(qid):
    return row(qid, "decline", "", "")


class MergeLabels(unittest.TestCase):
    def merge(self, one, two, settled=()):
        return merge_labels.merge(*({r["qid"]: r for r in rows} for rows in (one, two, settled)))

    def test_agreed_rows_keep_both_labels(self):
        rows, open_ = self.merge([row("G1"), no("G2")], [row("G1", evidence=CLAUSE.upper()), no("G2")])
        self.assertEqual(open_, [])
        self.assertEqual(rows[0], dict(qid="G1", agreement_id="AGR-1", question="Can we leave early?", labeller_1="answer",
                                       labeller_2="answer", expect="answer", file="doc_1.txt", evidence=[CLAUSE]))
        self.assertEqual((rows[1]["expect"], rows[1]["file"], rows[1]["evidence"]), ("decline", "", []))

    def test_disagreements_stay_open_until_settled(self):
        one, two = [row("G1"), row("G2"), row("G3")], [no("G1"), row("G2", evidence=OTHER), row("G3", file="doc_2.txt")]
        self.assertEqual([q for q, _ in self.merge(one, two)[1]], ["G1", "G2", "G3"])
        rows, open_ = self.merge(one, two, [no("G1"), row("G2", evidence=f"{CLAUSE} || {OTHER}"), row("G3")])
        self.assertEqual(open_, [])
        self.assertEqual((rows[0]["labeller_1"], rows[0]["labeller_2"], rows[0]["expect"]), ("answer", "decline", "decline"))
        self.assertEqual(rows[1]["evidence"], [CLAUSE, OTHER])

    def test_sheets_that_do_not_match_or_miss_a_label_stop(self):
        for two in ([row("G9")], [row("G1", label="")], [row("G1", question="Another question?")]):
            with self.assertRaises(SystemExit):
                self.merge([row("G1")], two)

    def test_a_settlement_must_be_about_the_same_question_and_agreement(self):
        one, two = [row("G1"), no("G2")], [no("G1"), no("G2")]
        wrong = {"another question": {**no("G1"), "question": "What does it cost?"}, "another agreement": {**no("G1"), "agreement_id": "AGR-2"},
                 "unknown qid": no("G9"), "nothing to settle": no("G2")}
        for name, settled in wrong.items():
            with self.subTest(name), self.assertRaises(SystemExit):
                self.merge(one, two, [settled] if name != "unknown qid" else [no("G1"), settled])

    def test_one_shared_word_is_not_agreement(self):
        with self.assertRaises(SystemExit):
            self.merge([row("G1", evidence="agreement")], [row("G1", evidence=CLAUSE)])
        self.assertFalse(merge_labels.same_clause(row("G1", evidence="agreement"), row("G1")))

    def test_labels_that_break_the_sheet_rules_stop_in_every_sheet(self):
        bad = [row("G1", evidence=""), row("G1", file=""), row("G1", file="the contract"), row("G1", evidence="ends on ninety days written notice only"),
               row("G1", evidence=f"{CLAUSE} || {OTHER} ||"), row("G1", evidence=f"{CLAUSE} || too short"),
               row("G1", "decline", "", CLAUSE), row("G1", "decline", "doc_1.txt", ""), row("G1", "maybe"), row("G1", "")]
        for r in bad:
            for one, two, settled in ((r, row("G1"), ()), (row("G1"), r, ()), (row("G1"), no("G1"), [r])):
                with self.subTest(r), self.assertRaises(SystemExit):
                    self.merge([one], [two], settled)

    def test_eight_words_are_enough(self):
        eight = " ".join(CLAUSE.split()[:8])
        self.assertEqual(self.merge([row("G1", evidence=eight.upper() + "!")], [row("G1", evidence=eight)])[1], [])

    def test_changed_deadline_or_partial_excerpt_needs_settlement(self):
        for other in (CLAUSE.replace("ninety", "thirty"), " ".join(CLAUSE.split()[:8])):
            self.assertEqual(self.merge([row("G1")], [row("G1", evidence=other)])[1], [("G1", "different clauses")])

    def test_shared_stock_wording_in_two_clauses_needs_settling(self):
        stock = "by giving ninety days written notice to the other party"
        one = f"The buyer may stop the automatic renewal of the initial term for the northern territory {stock}."
        two = f"The supplier may change the price list for every product sold under this schedule {stock}."
        self.assertEqual([q for q, _ in self.merge([row("G1", evidence=one)], [row("G1", evidence=two)])[1]], ["G1"])

    def test_an_excerpt_only_one_labeller_found_needs_settling(self):
        both = row("G1", evidence=f"{CLAUSE} || {OTHER}")
        for one, two in ((both, row("G1")), (row("G1"), both)):
            self.assertEqual([q for q, _ in self.merge([one], [two])[1]], ["G1"])
        self.assertEqual(self.merge([both], [row("G1", evidence=f"{OTHER} || {CLAUSE}")])[1], [])

    def run_files(self, one, two, settled=None, held=(), questions=None, extra=()):
        """Run the script on sheets saved the way Excel saves them. Returns (exit code or message, golden rows or None, print)."""
        draft = [dict(qid=q, agreement_id="" if q in held else "AGR-1", question="Can we leave early?") for q in questions or ("G1", "G2")]
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as printed, \
                patch.object(merge_labels, "load_questions", return_value=(draft, {q: "disputed" for q in held}, {})):
            paths = {}
            for name, rows in (("1", one), ("2", two), ("settled", settled)):
                if rows:
                    paths[name] = Path(tmp) / f"{name}.csv"
                    with paths[name].open("w", encoding="utf-8-sig", newline="") as f:
                        out = csv.DictWriter(f, rows[0])
                        out.writeheader()
                        out.writerows(rows)
            target = Path(tmp) / "golden.jsonl"
            target.write_text("from an earlier merge")
            args = [str(paths["1"]), str(paths.get("2", paths["1"])), "--out", str(target), *extra]
            try:
                code = merge_labels.main(args + (["--settled", str(paths["settled"])] if settled else []))
            except SystemExit as stopped:
                code = str(stopped)
            self.assertEqual((Path(tmp) / "golden.old.jsonl").read_text(), "from an earlier merge")
            return code, accept.read_jsonl(target) if target.exists() else None, printed.getvalue()

    def test_a_question_missing_from_both_sheets_stops(self):
        code, golden, _ = self.run_files([row("G1")], [row("G1")])
        self.assertIn("G2", code)
        self.assertIsNone(golden)

    def test_sheets_must_match_the_draft(self):
        for change in (dict(question="Another question?"), dict(agreement_id="AGR-2"), dict(qid="G9")):
            changed = [{**row("G1"), **change}, no("G2")]
            with self.subTest(change):
                code, golden, _ = self.run_files(changed, changed)
                self.assertIn("draft", code)
                self.assertIsNone(golden)

    def test_the_same_sheet_twice_stops(self):
        code, golden, _ = self.run_files([row("G1"), no("G2")], None)
        self.assertIn("same file", code)
        self.assertIsNone(golden)

    def test_a_mistyped_path_leaves_the_golden_set_alone(self):
        with TemporaryDirectory() as tmp:
            sheet, golden = Path(tmp) / "1.csv", Path(tmp) / "golden.jsonl"
            sheet.write_text("my work")
            golden.write_text("current")
            for args in ([str(sheet), str(Path(tmp) / "typo.csv"), "--out", str(golden)],
                         [str(sheet), str(golden), "--settled", str(Path(tmp) / "typo.csv"), "--out", str(sheet)],
                         [str(sheet), str(golden), "--out", str(sheet)]):
                with self.subTest(args), self.assertRaises(SystemExit):
                    merge_labels.main(args)
                self.assertEqual({f.name: f.read_text() for f in Path(tmp).iterdir()}, {"1.csv": "my work", "golden.jsonl": "current"})

    def test_a_held_agreement_number_blocks_the_golden_set(self):
        rows = [{**row("G1"), "agreement_id": ""}, no("G2")]
        code, golden, printed = self.run_files(rows, rows, held=("G1",))
        self.assertEqual((code, golden), (1, None))
        self.assertIn("G1: disputed", printed)

    def test_skip_held_leaves_out_only_the_held_questions(self):
        mine = [{**row("G1"), "agreement_id": "", "label": "", "file": "", "evidence": ""}, no("G2")]
        theirs = [{**row("G1"), "agreement_id": ""}, no("G2")]
        code, golden, printed = self.run_files(mine, theirs, held=("G1",), extra=("--skip-held",))
        self.assertEqual((code, [r["qid"] for r in golden]), (0, ["G2"]))
        self.assertIn("G1", printed)
        code, golden, _ = self.run_files(mine, [theirs[0], row("G2")], held=("G1",), extra=("--skip-held",))
        self.assertEqual((code, golden), (1, None))

    def test_a_number_reviewed_after_labelling_is_filled_in(self):
        blank = [{**row("G1"), "agreement_id": ""}, no("G2")]
        other = [{**no("G1"), "agreement_id": ""}, no("G2")]
        code, golden, _ = self.run_files(blank, other, other[:1])
        self.assertEqual((code, golden[0]["agreement_id"]), (0, "AGR-1"))
        self.assertEqual((golden[0]["labeller_1"], golden[0]["labeller_2"], golden[0]["expect"]), ("answer", "decline", "decline"))

    def test_an_open_disagreement_leaves_no_golden_set_behind(self):
        code, golden, _ = self.run_files([row("G1"), no("G2")], [no("G1"), no("G2")])
        self.assertEqual((code, golden), (1, None))

    def test_commas_quotes_line_breaks_and_unicode_survive(self):
        words = 'The “buyer”, or its agent,\nmay "end" this agreement for Café São Paulo at any time.'
        _, golden, _ = self.run_files([row("G1", evidence=words), no("G2")], [row("G1", evidence=words), no("G2")])
        self.assertEqual(golden[0]["evidence"], [words])

    def test_malformed_rows_stop(self):
        good = "qid,agreement_id,question,label,file,evidence\n"
        for text in (good + "G1,AGR-1,Q?,answer,doc_1.txt,one, two\n", good + ",AGR-1,Q?,answer,doc_1.txt,words\n",
                     "qid,question\nG1,Q?\n", good + "G1,,Q?,,,\nG1,,Q?,,,\n"):
            with TemporaryDirectory() as tmp, self.subTest(text), self.assertRaises(SystemExit):
                (Path(tmp) / "s.csv").write_text(text)
                merge_labels.read_sheet(Path(tmp) / "s.csv")
        with TemporaryDirectory() as tmp:                   # Excel leaves empty rows at the end
            (Path(tmp) / "s.csv").write_text(good + "G1,AGR-1,Q?,decline,,\n,,,,,\n")
            self.assertEqual(list(merge_labels.read_sheet(Path(tmp) / "s.csv")), ["G1"])

    def test_files_in_and_out(self):
        draft = [dict(qid="G1", agreement_id="AGR-1", question="Can we leave early?")]
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                patch.object(merge_labels, "load_questions", return_value=(draft, {}, {})):
            paths = [Path(tmp) / f"{n}.csv" for n in (1, 2)]
            for path, label in zip(paths, ("Answer ", "answer")):
                with path.open("w", encoding="utf-8-sig", newline="") as f:      # what Excel writes
                    out = csv.DictWriter(f, row("G1"))
                    out.writeheader()
                    out.writerow(row("G1", label=label))
            target = Path(tmp) / "golden.jsonl"
            self.assertEqual(merge_labels.main([*map(str, paths), "--out", str(target)]), 0)
            self.assertEqual(json.loads(target.read_text())["labeller_1"], "answer")


class RunGolden(unittest.TestCase):
    def test_pipeline_never_sees_the_answers(self):
        seen = []
        golden = [{**row("G1"), "labeller_1": "answer", "labeller_2": "answer", "expect": "answer", "evidence": [CLAUSE]}]

        def pipeline(q):
            seen.append(q)
            return dict(route="decline", answer="No clause.", citations=[])
        records, tokens = run_golden.answer(pipeline, golden)
        self.assertEqual(seen, [dict(qid="G1", agreement_id="AGR-1", question="Can we leave early?")])
        self.assertEqual(records, [dict(qid="G1", route="decline", answer="No clause.", citations=[])])
        self.assertEqual(tokens, 0)

    def test_tokens_are_counted_through_logged_call_in_a_langgraph_flow(self):
        from langchain_core.language_models import GenericFakeChatModel
        from langchain_core.messages import AIMessage
        from langgraph.graph import END, START, StateGraph
        sys.path.insert(0, str(ROOT))
        from src import llm_log

        def node(state):
            reply = AIMessage("ok", usage_metadata=dict(input_tokens=90, output_tokens=10, total_tokens=100),
                              response_metadata=dict(model_name="fake"))
            llm_log.logged_call("answer", GenericFakeChatModel(messages=iter([reply])).invoke, input=state["question"])
            return dict(route="decline", answer="", citations=[])
        graph = StateGraph(dict)
        graph.add_node("answer", node)
        graph.add_edge(START, "answer")
        graph.add_edge("answer", END)
        with TemporaryDirectory() as tmp, patch.object(llm_log, "LOG", Path(tmp) / "calls.jsonl"):
            records, tokens = run_golden.answer(graph.compile(), [row("G1"), row("G2")])
        self.assertEqual(tokens, 200)
        self.assertEqual([r["qid"] for r in records], ["G1", "G2"])

    def test_langsmith_stays_off_even_if_the_environment_turns_it_on(self):
        from langsmith import utils
        seen = []
        with patch.dict("os.environ", LANGSMITH_TRACING="true"):
            utils.get_env_var.cache_clear()
            run_golden.answer(lambda q: seen.append(utils.tracing_is_enabled()) or dict(route="decline"), [row("G1")])
        utils.get_env_var.cache_clear()
        self.assertEqual(seen, [False])


class CompareRuns(unittest.TestCase):
    def test_fixed_and_broken_questions(self):
        before = dict(G1="wrong clause", G2="right clause", G3="false clause", G4="wrongly declined")
        after = dict(G1="right clause", G2="wrongly declined", G3="correct decline", G4="wrong clause")
        self.assertEqual(compare_runs.changes(before, after), (["G1", "G3"], ["G2"]))

    def test_chance_of_a_split_this_uneven(self):
        for fixed, broken, chance in ((6, 0, .03125), (3, 1, .625), (0, 0, 1), (2, 2, 1)):
            self.assertAlmostEqual(compare_runs.luck(fixed, broken), chance)

    def test_outcomes_come_from_the_client_scorer(self):
        samples = accept.read_jsonl(ROOT / "client/sample_questions.jsonl")
        with TemporaryDirectory() as tmp, patch.object(accept, "FROZEN", Path(tmp) / "frozen.jsonl"):
            # The scorer reads the frozen test to look for copied questions. A made-up one keeps the real file shut.
            accept.FROZEN.write_text(json.dumps(dict(question="Made up for this test?")))
            pred = Path(tmp) / "pred.jsonl"
            pred.write_text("\n".join(json.dumps(dict(qid=s["qid"], route="decline")) for s in samples))
            found = compare_runs.outcomes(ROOT / "client/sample_questions.jsonl", pred)
        self.assertEqual(found, {s["qid"]: "wrongly declined" if s["expect"] == "answer" else "correct decline" for s in samples})


if __name__ == "__main__":
    unittest.main()
