# ClauseCheck

If someone at the Partner Desk asks “Can we leave with 90 days’ notice?”, the first thing I’d check is what those 90 days actually cover. In `doc_4186`, they apply to stopping a renewal. Leaving the agreement takes four months’ notice. That’s why we need the wording, the party it applies to and the source of the answer.

We’ve finished preparing the agreements for local retrieval. The [data audit](docs/DATA_AUDIT.md) explains how we got from 44 candidate files to 40 agreement groups. Retrieval and answer quality still need to be measured.

## Rebuild the corpus

Run these commands from the repository root with your virtual environment active.

```bash
pip install -r requirements.txt
python src/build_corpus.py
python tests/test_corpus.py
```

## Run the masking tests

The masking code also needs an English spaCy model. Install it once in the same virtual environment as the requirements, then run both synthetic test files.

```bash
python -m spacy download en_core_web_sm
python tests/test_mask.py
python tests/test_mask_acceptance.py
```

We tested spaCy 3.8.21 with en_core_web_sm 3.8.0. The download needs network access. The tests run locally. See [Decision 04](docs/decisions/04_masking_rules.md) for the cases the model missed.

## How to check the data handover

[Mohit, Data Owner](docs/CONTRIBUTIONS.md#mohit-pasupuleti-mohitpasupuleti) owns the local build and the register check. The build is ready for Shivam to test retrieval locally. The final register check is still pending.

| What to check | What you should see |
|---|---|
| [Source inventory](results/physical_inspection.csv) | 61 entries, including the nested ZIP. Five candidate agreements were inside it. |
| [Indexing manifest](results/indexing_manifest.csv) | 44 candidates. Four stay out and 40 have restrictions. |
| `data/clean/contracts/` | 40 UTF-8 texts. Use `metadata.jsonl` and `source_mapping.jsonl` in `data/clean/` to trace a passage back to its source. |

For a quick check, look up `doc_1633.txt` in the manifest. Its canonical file is `doc_7080.txt`. Only 7080 should appear in the local corpus. The [handover](docs/RETRIEVAL_HANDOVER.md) has two more checks for amendments and embedded instructions.

Keep the corpus local. Before sharing the reports, run `python src/check_privacy.py --published-only`. This checks the publication files and metadata. It leaves out the local agreement texts, which can contain personal details.

## What we can’t rely on yet

- **Does the register point to the right file?** The parties, dates and governing law on lines 10 and 18 fit the opposite files. We flagged both rows and kept the original references.
- **Do we have the full clause?** File 4857 stops midway through section 15. We can’t reconstruct the rest of that section from the handover.
- **Which terms applied at the time?** File 3147 contains an agreement and an amendment with different end dates. Keep the two papers separate when searching.

[Decision 01](docs/decisions/01_index_exclusions.md) explains why we kept incomplete copies. The [open issues in the audit](docs/DATA_AUDIT.md#open-issues-for-the-handover) show what still needs checking before a passage can support an answer.

## Context

The Partner Desk asks about exit and renewal. The planned assistant returns supporting agreement passages or explains which evidence is missing. The local build currently stops at the corpus. Dashed arrows show the planned question and answer flow.

```mermaid
flowchart LR
    Desk["Partner Desk"]
    subgraph Local["Local workspace"]
        Pack["Supplied ZIP"] --> Checks["Inspect files and reconcile register"]
        Checks --> Corpus["40 restricted agreement files"]
        Checks --> Audit["Audit, exclusions and source map"]
        Corpus -.-> Index["Split clauses and build the local search index"]
        Index -.-> Search["Search by party, instrument and date"]
        Search -.-> Check["Check permissions and mask private details"]
        Check -.-> Log["Logged model call"]
        Log -.-> Verify["Verify quotes or decline"]
        Search -.-> Verify
    end
    Desk -.-> Search
    Verify -.-> Desk
    Log -.-> Model["External model, currently blocked by policy"]
    Model -.-> Log
```

The [data rules](docs/DATA_RULES.md) keep all processing local until the team approves masking and access checks for both chat and embedding requests.

## Evaluation

The headings below are the client’s targets. We’ll add the baseline and final results from `results/final/*.json` after the frozen test at `v1-freeze`, along with the commit used for each run. The [evaluation log](docs/EVAL_LOG.md) tracks the earlier experiments.

| System | Quotes found in the cited file, at least 98% | Right clause (of 60), at least 60% | False clause (of 40), at most 15% | Register contradictions found (of 14), at least 10 | Personal data in model calls, none |
|---|---|---|---|---|---|
| Thin pipeline | | | | | |
| Final flow | | | | | |

The index, question and scoring commands, LangGraph diagram, Codespaces timings and token costs are still pending. We’ll add a deployment recommendation once we have the scores.

## Source

Build 4, Cohort 2, IIT Gandhinagar PG Diploma in AI-ML and Agentic AI Engineering. The Partner Desk scenario and business figures are fictional. Amul did not supply the project or its data. The agreement texts come from CUAD v1 by The Atticus Project, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [audit](docs/DATA_AUDIT.md#4-source-and-licence) lists changes to the supplied texts.
