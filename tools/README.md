# Evaluation tools

These scripts answer two questions: is the assistant right, and did a change really make it better? They cover the golden set (R4) and the measured changes (R5). Owner: Kunal, Evaluation Owner.

Every score comes from the desk's own scorer, `client/accept.py`, used exactly as supplied.

## The order to run them

Run everything from the repository root, after `pip install -r requirements.txt`.

| Step | Command | What it gives you |
|---|---|---|
| 1 | `python src/build_corpus.py` | The clean agreements, in `data/clean/contracts` |
| 2 | `python tools/prepare_labels.py` | Agreement numbers in `golden/questions.csv`, and two blank label sheets |
| 3 | Each labeller fills in one sheet alone | `golden/labels_1.csv` and `golden/labels_2.csv` |
| 4 | `python tools/merge_labels.py golden/labels_1.csv golden/labels_2.csv` | A list of disagreements, or the finished `golden/golden_set.jsonl` |
| 5 | `python tools/check_golden.py` | READY, or a list of mistakes to fix |
| 6 | `python client/accept.py agree --file golden/golden_set.jsonl` | Raw agreement and Cohen's kappa |
| 7 | `python tools/run_golden.py thin --pipeline src.run:pipeline` | The answers and score of one system, in `results/golden/` |
| 8 | `python tools/compare_runs.py thin thin_hybrid` | The questions a change fixed and broke |

In step 7, `src.run:pipeline` is an example. Use the module and name of the real pipeline.

## Filling in a label sheet

| Column | What to write |
|---|---|
| `label` | `answer` if a clause settles the question. `decline` if there is no such clause, or the file is cut off before that point |
| `file` | The file name in `data/clean/contracts`, such as `doc_7080.txt`. Leave it empty for a decline |
| `evidence` | The clause, copied from the clean file, at least 8 words. Join two clauses with `\|\|`. Leave it empty for a decline |

Don't look at the other labeller's sheet until both are finished. If step 4 lists disagreements, read the agreement together and put the agreed rows in `golden/settled.csv`, with the same columns. Then run step 4 again with `--settled golden/settled.csv` at the end. The golden set keeps both first labels, so the agreement score stays honest.

## What each script does

- **`prepare_labels.py`** reads the register locally to find each agreement number. It never fills in a label and won't replace a sheet that already exists.
- **`merge_labels.py`** joins the two sheets. It writes nothing while a disagreement is open.
- **`check_golden.py`** catches mistakes the scorer would not warn about, such as a clause typed from memory or the wrong file name. FIX must be corrected. LOOK needs a second read.
- **`run_golden.py`** sends every question through the pipeline and scores the answers. The pipeline sees only the question number, agreement number and question, never the labels.
- **`compare_runs.py`** lists what changed between two systems and how likely that split is by luck. It does not decide whether to keep the change.

## What a pipeline must accept and return

`run_golden.py` accepts a function, a LangChain runnable or a compiled LangGraph graph. It gives the pipeline:

```json
{"qid": "G01", "agreement_id": "AGR-1234", "question": "How much notice stops the renewal?"}
```

It expects back:

```json
{"route": "answer", "answer": "Ninety days.", "citations": [{"file": "doc_1234.txt", "quote": "words copied from the agreement"}]}
```

For a decline, `route` is `decline` and `citations` is empty.

## Limits

- The questions are drafts until both labellers have finished. Until step 5 prints READY, no score counts.
- `run_golden.py` has only been tested with stand-in pipelines. If one question fails, the whole run stops.
- LangSmith tracing is switched off in `run_golden.py`, so it sends no questions to that service. The pipeline's own model calls must still follow [the data rules](../docs/DATA_RULES.md).
- `prepare_labels.py` expects the 48 questions in their original order, three for each agreement.

## Tests

```bash
python tests/test_check_golden.py
python tests/test_eval_tools.py
python tests/test_prepare_labels.py
```

They use made-up data and the desk's sample questions. They call no model.
