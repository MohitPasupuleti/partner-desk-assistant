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

[Mohit, Data Owner](docs/CONTRIBUTIONS.md#mohit-pasupuleti-mohitpasupuleti) owns the local build and the register check. The build is ready for Shivam to test retrieval locally. Run `python src/check_register.py` for the register check. It lists 11 contradictions, and the client's checker counted 11 of its 14 with no false alarms.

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

The index and question commands, LangGraph diagram, Codespaces timings and token costs are still pending. We’ll add a deployment recommendation once we have the scores.

## How we test the answers

I’m Kunal, the Evaluation Owner. My part is to show whether the assistant is right, and whether each change really made it better. That covers the golden set (R4) and the measured changes (R5).

### Why we need our own test

The desk will judge us on 100 questions that we keep closed until the freeze. Until then we need a practice test of our own, called the golden set. Some of its questions must have no answer in the agreement, because an invented clause costs the desk more trust than a missed one.

### What is ready

| Part | Status |
|---|---|
| 48 draft questions over 16 agreements, written as plain lines, short mails and shorthand | [Drafted](golden/questions.csv), no labels yet |
| A script that finds agreement numbers and makes two blank label sheets | Ready. 39 of 48 numbers are filled in, [nine need a check](tools/README.md#agreement-numbers-that-need-a-check) |
| A script that joins the sheets and lists every disagreement | Ready |
| A checker that finds mistakes in the answer key | Ready |
| A runner that sends every question to a pipeline and scores it | Tested with stand-in pipelines only |
| A comparison that shows what each change fixed and broke | Ready |
| Labels from two people, and how far they agree | Not started |
| Baseline score and at least three measured changes | Waiting for the labels and the first pipeline |

The [tools guide](tools/README.md) has every command, in order.

### How a question becomes a score

1. Mohit and I each label every question alone: `answer` if a clause settles it, `decline` if there is none.
2. We compare the two sheets and settle each disagreement by reading the agreement together. Both first labels are kept.
3. The checker confirms that every quoted clause is really in the file it names, and that the file is the approved copy of the right agreement.
4. The runner sends the questions to the pipeline without the labels, and the desk’s own scorer marks the answers.
5. Each change is tested alone and compared question by question. The result goes into the [evaluation log](docs/EVAL_LOG.md) with a decision to keep or revert.

### How far to trust the numbers

Our plan is about 30 questions with a clause and 18 without. With 30 questions, one standard error at 60% is about 9 points, so a gain of three points could easily be luck. That is why we also count which questions were fixed and which were broken.

## Source

Build 4, Cohort 2, IIT Gandhinagar PG Diploma in AI-ML and Agentic AI Engineering. The Partner Desk scenario and business figures are fictional. Amul did not supply the project or its data. The agreement texts come from CUAD v1 by The Atticus Project, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [audit](docs/DATA_AUDIT.md#4-source-and-licence) lists changes to the supplied texts.
