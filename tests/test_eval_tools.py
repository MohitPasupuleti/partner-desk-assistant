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
        rows, open_ = self.merge([row("G1"), no("G2")], [row("G1", evidence="AND " + CLAUSE), no("G2")])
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

    def test_files_in_and_out(self):
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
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
        with TemporaryDirectory() as tmp:
            pred = Path(tmp) / "pred.jsonl"
            pred.write_text("\n".join(json.dumps(dict(qid=s["qid"], route="decline")) for s in samples))
            found = compare_runs.outcomes(ROOT / "client/sample_questions.jsonl", pred)
        self.assertEqual(found, {s["qid"]: "wrongly declined" if s["expect"] == "answer" else "correct decline" for s in samples})


if __name__ == "__main__":
    unittest.main()
