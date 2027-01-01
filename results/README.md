# Results

If you’re checking why a file is missing from search, start with [the manifest](indexing_manifest.csv). For the evidence behind the decision, look up the same filename in [the inventory](document_inventory.csv) and [the trust report](business_trust_inspection.csv).

The [coverage study](clause_coverage.csv) lists wording worth checking. A search that finds no match can still miss a relevant clause. The [audit](../docs/DATA_AUDIT.md) gives five examples involving automatic renewal.

Run `python src/build_corpus.py` from the repository root to regenerate the data reports. Correct the source logic or review notes and rebuild. Keep generated results free of hand edits.

## Evaluation files

Use these paths when the team runs the scorer. The table describes the expected outputs.

| Path | Written by | What it holds |
|---|---|---|
| `golden/<system>.jsonl` | your code | Answers to your golden set |
| `golden/<system>.json` | `accept.py score --out` | The client's terms for that system on your golden set |
| `register_check.csv` | your code | Register rows that contradict the agreement: `agreement_id,field,register_value,contract_value,evidence`, where `field` is `date`, `law`, `party` or `file`. `python src/check_register.py` writes it with party names withheld. The full values stay in `data/index/register_check_full.csv`, outside Git |
| `final/<system>.jsonl` | your code | Answers to the client's frozen test |
| `final/<system>.json` | `accept.py test` | The official frozen-test result, with the commit hash |
| `test_runs.log` | `accept.py test` | Every frozen-test run ever made in this repository, with time, commit and result |

Use one short name per system and keep it everywhere: `thin` for the baseline, then names that say the one change, such as `thin_hybrid` or `flow_v1`.

`test_runs.log` is appended, never rewritten. A log that shows many runs, or runs before the freeze day, tells a reader that the test was used for tuning.
