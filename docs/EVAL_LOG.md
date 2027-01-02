# Evaluation log

Owner: Kunal. One row per run on the golden set, written on the day of the run.

Rules:

1. Row 1 is the thin pipeline, before any improvement. It is your baseline.
2. Every later row changes one thing against the row it names in "Compared with". Two changes in one row cannot be credited to either.
3. Every number names the file `client/accept.py score --out` wrote it to, and carries its standard error.
4. "Keep" or "revert" is a decision. Say in one line whether the move is larger than the noise of your golden set.

| # | Day | System name | The one change | Compared with | Right clause (of n) ± SE | False clause (of n) ± SE | Quotes found | Tokens per question | Result file | Keep or revert, and why | Commit |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2027-01-01 | thin | Unchanged R3 extractive baseline | — | 0/27 (0.0% ± 0.0 pp) | 1/12 (8.3% ± 8.0 pp) | 2/2 (100% ± 0.0 pp) | 0 | [thin.json](../results/golden/thin.json) | Keep as the reference. No earlier run to compare. | `016c6ec` |
| 2 | 2027-01-02 | label_topics | Each review label names its topic and blocks only questions on that topic | 1 | 0/27 (0.0% ± 0.0 pp) | 2/12 (16.7% ± 10.8 pp) | 5/5 (100% ± 0.0 pp) | 0 | [label_topics.json](../results/golden/label_topics.json) | Fails rule 7 alone: no gain and one more false clause. Keep as a data fix, because rows 5 and 6 need the passages it frees. | `6496539` |
| 3 | 2027-01-02 | drop_passage | A passage that fails masking is dropped alone, not with the whole question | 2 | 0/27 (0.0% ± 0.0 pp) | 2/12 (16.7% ± 10.8 pp) | 5/5 (100% ± 0.0 pp) | 0 | [drop_passage.json](../results/golden/drop_passage.json) | No move in the score. Keep as a data fix. Undoing it on the final version costs 3 right clauses. | `7d77b60` |
| 4 | 2027-01-02 | date_only | Answer with a warning when the register differs only in the date | 3 | 0/27 (0.0% ± 0.0 pp) | 2/12 (16.7% ± 10.8 pp) | 5/5 (100% ± 0.0 pp) | 0 | [date_only.json](../results/golden/date_only.json) | No move in the score. Keep as a data fix: 5 more agreement numbers can be answered. | `b62a304` |
| 5 | 2027-01-02 | topic_clauses | Read the whole agreement and quote the clause that states a rule on the topic asked | 4 | 14/27 (51.9% ± 9.6 pp) | 1/12 (8.3% ± 8.0 pp) | 15/15 (100% ± 0.0 pp) | 0 | [topic_clauses.json](../results/golden/topic_clauses.json) | Keep. 14 more right clauses, far above the 4 that rule 7 asks for, and one fewer false clause. | `05a361e` |
| 6 | 2027-01-02 | contract_words | The masker no longer takes contract words and clause numbers for people or phones | 5 | 21/27 (77.8% ± 8.0 pp) | 1/12 (8.3% ± 8.0 pp) | 22/22 (100% ± 0.0 pp) | 0 | [contract_words.json](../results/golden/contract_words.json) | Keep. 7 more right clauses, above the 4 that rule 7 asks for, and no extra false clause. | `ed0e2c6` |

Row 1 used `src.run:pipeline` with Hybrid300, agreement-scoped BM25 (top 3), the original register checks, local masking and extractive quote selection. The pipeline answered twice. One answer cited the wrong clause and one supplied a clause where it should have declined. Of 37 declines, 11 were correct and 26 missed an available clause. Both quotations appeared in the cited files.

Rows 2 to 6 used `src.run:pipeline`. `src.flow:run_flow` gives the same score for row 6. No model was called. The rules in `src/topics.py` were developed against these same 39 questions, so expect a lower score on the frozen test. Two other checks: all 6 of the client's sample questions come out right, and on agreements outside the golden set the rules find 33 of 39 clauses in our reading notes and wrongly match 4 of 38 topics noted as absent. Three of those 4 are questions about ending without a reason. Both checks also helped to fix the rules, so neither is a blind test. Only the frozen test is.

Standard errors use the client scorer's formula in percentage points (pp). At 0% and 100% the formula returns zero even for very small samples. This does not establish certainty.

## The golden set these numbers come from

- Row 1 used `golden/golden_set.jsonl` at `8d5da9c`. It covers 39 questions across 13 agreements, with 27 answerable questions and 12 expected declines. Nine disputed mappings were held out.
- The labellers agreed on 36/39 questions (92% rounded). Cohen’s kappa was 0.82 according to `client/accept.py agree`.
- The labellers disagreed on G01, G14 and G47. Kunal to document the reasoning behind each resolution.

## Why the previous vendor's 94 percent cannot be compared with our numbers

<Read `reports/pilot_summary_previous_vendor.md` in the hand-over. Give at least three reasons, each tied to a row of the vendor's own table, and say what one standard error on the vendor's test would be if the test were sound.>

## Frozen-test runs

| System | Commit | Right clause (of 60) | False clause (of 40) | Quotes found | Terms passed |
|---|---|---|---|---|---|
| | | | | | |
