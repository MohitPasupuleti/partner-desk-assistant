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
| 2 | | | | 1 | | | | | | | |

Row 1 used `src.run:pipeline` with Hybrid300, agreement-scoped BM25 (top 3), the original register checks, local masking and extractive quote selection. The pipeline answered twice. One answer cited the wrong clause and one supplied a clause where it should have declined. Of 37 declines, 11 were correct and 26 missed an available clause. Both quotations appeared in the cited files.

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
