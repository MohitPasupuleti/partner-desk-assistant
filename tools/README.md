# Evaluation tools

These scripts answer two questions: is the assistant right, and did a change really make it better? They cover the golden set (R4) and the measured changes (R5). Owner: Kunal, Evaluation Owner.

Every score comes from the desk's own scorer, `client/accept.py`, used exactly as supplied.

## The order to run them

Run everything from the repository root, after `pip install -r requirements.txt`.

| Step | Command | What it gives you |
|---|---|---|
| 1 | `python src/build_corpus.py` | The clean agreements, in `data/clean/contracts` |
| 2 | `python tools/prepare_labels.py` | Two blank label sheets with the agreement numbers we can trust, and `golden/mapping_review.csv` for the rest. `golden/questions.csv` stays as it is |
| 3 | Each labeller fills in one sheet alone | `golden/labels_1.csv` and `golden/labels_2.csv` |
| 4 | `python tools/merge_labels.py golden/labels_1.csv golden/labels_2.csv` | A list of disagreements and open agreement numbers, or the finished `golden/golden_set.jsonl` |
| 5 | `python tools/check_golden.py` | READY, or a list of mistakes to fix |
| 6 | `python client/accept.py agree --file golden/golden_set.jsonl` | Raw agreement and Cohen's kappa |
| 7 | `python tools/run_golden.py thin --pipeline src.run:pipeline` | The answers and score of one system, in `results/golden/` |
| 8 | `python tools/compare_runs.py thin thin_hybrid` | The questions a change fixed and broke |
| 9 | `python tools/run_final.py flow --pipeline src.flow:run_flow` | The answers to the desk's 100 questions, in `results/final/`. Only after the `v1-freeze` tag, and once |

In step 7, `src.run:pipeline` is an example. Use the module and name of the real pipeline.

## The official runs

Each system gets one official run on the desk's test. `run_final.py` stops if there is no `v1-freeze` tag, if `src`, `tools` or `client` changed after it, or if the system already has an answers file. It prints counts only, never a question or an answer. If one question fails, nothing is saved.

The final flow, from the repository root on the tagged commit:

```bash
python tools/run_final.py flow --pipeline src.flow:run_flow
python client/accept.py check --pred results/final/flow.jsonl
python client/accept.py test --pred results/final/flow.jsonl --name flow
```

The thin baseline needs its own code, from the commit in row 1 of the [evaluation log](../docs/EVAL_LOG.md). Today's `src.run:pipeline` already holds the later changes, so it is no longer the baseline:

```bash
git worktree add ../thin-baseline 016c6ec
cd ../thin-baseline
python src/build_corpus.py
python src/chunking.py
python src/index.py
git checkout -- results
python ../partner-desk-assistant/tools/run_final.py thin --pipeline src.run:pipeline
cd ../partner-desk-assistant
python client/accept.py check --pred results/final/thin.jsonl
python client/accept.py test --pred results/final/thin.jsonl --name thin
```

`accept.py test` writes the tagged commit beside both runs. For thin, say in the README that its answers came from `016c6ec`.

We rehearsed both runs with the golden questions in place of the desk's. The scores matched rows 1 and 6 of the log.

## Agreement numbers that need a check

The register can point to the wrong file. A filename that matches one register row tells us what the clerk typed, not that the agreement is the right one. The [data audit](../docs/DATA_AUDIT.md) found three files where we can't take the number as it is:

| Questions | File | Why it is on hold |
|---|---|---|
| G28 to G30 | `doc_3147.txt` | Register lines 41 and 43 give it two agreement numbers |
| G37 to G39 | `doc_3617.txt` | The details on register line 10 fit `doc_9159.txt` |
| G43 to G45 | `doc_9159.txt` | The details on register line 18 fit `doc_3617.txt` |

Start with empty label, file and evidence columns in the draft. A reviewed number must belong to the source file. For the disputed pair on register lines 10 and 18, a documented review can use either candidate.

Step 2 leaves these nine numbers blank and lists them in `golden/mapping_review.csv`. You can still label the questions, because `source_file` in the sheet says which agreement to read. When someone has confirmed a number, write it in `agreement_id` and say how you know in `basis`. Leave the label sheets alone, unless they already hold a different number. Then clear `agreement_id` for that question in both. Step 4 picks the number up, and writes no golden set while one is still open. To go on without the open ones, add `--skip-held` to step 4. It names every question it leaves out.

Each question is tied to its file by its qid, in `SOURCES` in `prepare_labels.py`. Sorting the rows changes nothing. The qids are made in threes from `FILES`, so to add or drop a single question, add a line under `SOURCES`, such as `SOURCES["G49"] = "doc_7080.txt"` or `del SOURCES["G28"]`. Do that before step 2, and decide it together.

## Filling in a label sheet

Keep `qid`, `source_file`, `agreement_id` and `question` as they are.

| Column | What to write |
|---|---|
| `label` | `answer` if a clause settles the question. `decline` if there is no such clause, or the file is cut off before that point |
| `file` | The file name in `data/clean/contracts`, such as `doc_7080.txt`. It must be the one in `source_file`. Leave it empty for a decline |
| `evidence` | The clause, copied from the clean file, at least 8 words. Join two clauses with `\|\|`, each at least 8 words. If a page header or a hyphen at a line end cuts a clause, leave it out and quote the parts on each side the same way. Leave it empty for a decline |

Don't look at the other labeller's sheet until both are finished. If step 4 lists disagreements, read the agreement together and put the agreed rows in `golden/settled.csv`, with the same columns. Then run step 4 again with `--settled golden/settled.csv` at the end. The golden set keeps both first labels, so the agreement score stays honest.

Settle only the questions step 4 lists, and copy the qid, agreement number and question from the sheet. Any other settled row stops the script. If a clause was copied badly, correct the copy in your own sheet and leave the label as it was.

The 8 words are our own rule for these sheets. The desk accepts a quote from 5 words. We compare all the words in each excerpt using the scorer’s tokenisation. Capitalisation, punctuation and excerpt order can differ. Settle any wording difference together, even if only the notice period changed.

## What each script does

- **`prepare_labels.py`** reads the register locally to find each agreement number. It never fills in a label, never writes to `questions.csv` and won't replace a sheet or a review file that already exists.
- **`merge_labels.py`** joins the two sheets. It writes nothing while a disagreement or an agreement number is open. An earlier `golden_set.jsonl` is moved to `golden_set.old.jsonl` first, so a merge that stops can't leave an old one behind. Only the last one is kept.
- **`check_golden.py`** catches mistakes the scorer would not warn about, such as a clause typed from memory or the wrong file name. It also needs `data/clean`, and checks that the clause is in the approved copy of the right agreement and within one paper. Missing questions, changed wording and quotes crossing a removed instruction must be fixed. Split a quote at the gap using `||`. FIX must be corrected. LOOK needs a second read, for example when a clause touches a line the audit marked as not part of the contract.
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
- READY means the format, the file and the wording are right. It can't tell whether the clause answers the question, or whether a later paper changed it. The two labellers decide that.
- A LOOK does not stop READY. Read each one before you score.
- `run_golden.py` does not run the checker for you.

## Tests

```bash
python tests/test_check_golden.py
python tests/test_eval_tools.py
python tests/test_prepare_labels.py
```

They use made-up data and the desk's sample questions. One test reads a copy of the draft questions and the local register to check that the same three files stay on hold. They call no model.
