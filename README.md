# ClauseCheck

If someone at the Partner Desk asks “Can we leave with 90 days’ notice?”, the first thing I’d check is what those 90 days actually cover. In `doc_4186`, they apply to stopping a renewal. Leaving the agreement takes four months’ notice. That’s why we need the wording, the party it applies to and the source of the answer.

ClauseCheck takes a question and an agreement number. It returns the exact clause with its file name, or it says that the agreement does not settle the question. Everything runs on your own computer, and no agreement text is sent to an outside model.

<img src="docs/media/question.svg" width="100%" alt="Animation. A question passes four steps: check the request, read the agreement, hide private details, prove the quote. One question ends with the exact clause and its file. Another ends with a decline.">

Both questions are real runs. The Purolator agreement has a clause, and the mPhase agreement does not.

[How it works](#how-it-works) · [How well it works](#how-well-it-works) · [What is done](#what-is-done) · [What is missing](#what-is-missing) · [Run it](#rebuild-the-corpus)

## How it works

### 1. From the handover to searchable passages

<img src="docs/media/files.svg" width="100%" alt="Animation. 61 files arrive, 44 look like agreements, 40 are kept, and they become 702 passages to search.">

The [data audit](docs/DATA_AUDIT.md) explains how we got from 44 candidate files to 40 agreement groups. [Decision 02](docs/decisions/02_chunking.md) explains how we cut them into passages.

### 2. From a question to an answer

This is the LangGraph flow in [`src/flow.py`](src/flow.py). Every step can end in a decline.

```mermaid
flowchart TB
    S([Question]) --> A["Check the request<br/>validate_input"]
    A -->|complete| B["Read the agreement<br/>retrieve_evidence"]
    B -->|safe to use| C["Hide private details<br/>mask_evidence"]
    C -->|masked| D["Pick a clause and verify it, two tries<br/>select_quote"]
    D -->|found in the file| E([Exact clause and file name])
    A -->|not valid| X["Say why<br/>decline"]
    B -->|needs review| X
    C -->|needs review| X
    D -->|no clause fits| X
    X --> F([Decline])
```

| Step | What it protects against |
|---|---|
| Check the request | An empty or broken question |
| Read the agreement | Quoting another partner’s agreement. It reads only the file behind the agreement number |
| Hide private details | Names, emails and phone numbers in the passages |
| Pick a clause and verify it | An invented quote. The words must be in the original file, or the quote is thrown away |

If the program itself fails, for example because a source file changed, it stops with an error. It does not present that as “the agreement does not say”.

### 3. The whole system

The desk sees only the answers. The golden set tests the system from outside and never feeds an answer.

```mermaid
flowchart TB
    Desk["Partner Desk"]
    subgraph Local["Your computer"]
        Pack["Handover ZIP"] --> Checks["Inspect files and check the register"]
        Checks --> Audit["Audit, exclusions and source map"]
        Checks --> Corpus[("40 agreements")]
        Corpus --> Index[("702 passages")]
        Index --> Flow["Question flow"]
        Corpus -->|original wording| Flow
        Golden["Golden set, 39 questions"] --> Score["Client’s scorer"]
        Flow --> Score
        Score --> Log["Evaluation log"]
    end
    Desk -->|question and agreement number| Flow
    Flow -->|clause or decline| Desk
```

The [data rules](docs/DATA_RULES.md) keep all processing local until the team approves masking and access checks for both chat and embedding requests.

## How well it works

We changed one thing at a time and scored each version on the same 39 questions.

<img src="docs/media/score.svg" width="100%" alt="Animated bar chart of right clauses found out of 27. Baseline 0, label topics 0, drop passage 0, date only 0, topic clauses 14, contract words 21. The client asks for at least 60 percent.">

The thin lines on the bars show one standard error. The [evaluation log](docs/EVAL_LOG.md) has every run, its commit and why we kept it.

| The client asks for | Our practice result | |
|---|---|---|
| Quotes found in the cited file, at least 98% | 22 of 22 | Meets it |
| Right clause, at least 60% | 21 of 27 (78% ± 8) | Meets it |
| False clause, at most 15% | 1 of 12 (8% ± 8) | Meets it, but 12 questions are few |
| Register contradictions, at least 10 of 14 | 11, with no false alarms | Meets it |
| Personal data in model calls, none | No model calls, so no log to check | [Open](#what-is-missing) |

**These are practice numbers.** We built the topic rules while looking at these same 39 questions, so expect a lower score on the desk’s 100 questions.

## What is done

| | Requirement | What exists |
|---|---|---|
| R1 | Prepare the agreements | 40 clean agreements, each line traceable to its source |
| R2 | Check the register | 11 of 14 contradictions found, no false alarms |
| R3 | Search with sources | Local index, and a first thin version to compare against |
| R4 | Golden set | 39 questions over 13 agreements. Two people labelled them alone and agreed on 36 |
| R5 | Measured changes | A baseline and five changes, added and scored one at a time |
| R6 | Flow with a decline | The LangGraph flow above |
| R7 | Quote check | Every quote is compared with the original file |
| R8 | Protect personal data | Masking is built and tested. The call log is missing |

## What is missing

Before we hand over:

| Gap | Why it matters | Owner |
|---|---|---|
| The two official runs on the desk’s 100 questions | Only these count as results. They wait for the `v1-freeze` tag | Kunal |
| A call log for R8 | We make no model calls, so the log would be empty, and the client’s check fails an empty log | Nitya, with the team |
| Decision records 3, 6, 7, 10, 11 and 12. The final choice in 5 and 9 | The client wants the reason behind each choice | Each record’s owner |
| Agreement on the data rules | They are still marked as a draft | Nitya, with the team |
| Library versions in `requirements.txt` | Another computer could install different versions | Team |
| Contribution notes, AI chats and the video | Required in the handover | Everyone |

Built, but not part of this version yet:

- Dense, hybrid and multi-query search. They have no row in the evaluation log yet, so we can’t say whether they help.

Where the answers are still weak:

- It misses 6 of the 27 clauses, and once it gives a clause where it should decline.
- Questions about leaving without a reason are the riskiest. On agreements outside the golden set, the rules matched 4 of 38 topics that the agreement does not cover. Three of those four were about leaving without a reason.
- It shows the clause, not a yes or no. Someone at the desk still has to read it.
- Every question stands alone. It does not remember the one before.
- `doc_7384` always goes to a person for review.

## Rebuild the corpus

Run these commands from the repository root with your virtual environment active.

```bash
pip install -r requirements.txt
python src/build_corpus.py
python tests/test_corpus.py
```

## Ask one question

Build the passages and the index, and install the English language model that the masking needs. Then ask.

```bash
python src/chunking.py
python src/index.py
python -m spacy download en_core_web_sm
python -c "from src.flow import run_flow; print(run_flow({'qid': 'T1', 'agreement_id': 'AGR-3503', 'question': 'Can we leave without giving a reason?'}))"
```

It should quote clause 19.1 of `doc_2200.txt`, the two-year notice.

## Run the masking tests

The masking code also needs an English spaCy model. Install it once in the same virtual environment as the requirements, then run both synthetic test files.

```bash
python -m spacy download en_core_web_sm
python tests/test_mask.py
python tests/test_mask_acceptance.py
```

We tested spaCy 3.8.21 with en_core_web_sm 3.8.0. The download needs network access. The tests run locally. See [Decision 04](docs/decisions/04_masking_rules.md) for the cases the model missed.

## Open the desk's page

The page and the backend are connected. A question goes from the page to FastAPI, through the same LangGraph flow the golden set scores, and back with the quote or a decline.

Start both with one command from the repository root:

```bash
bash start.sh
```

It sets up Python and prepares the 40 agreements if they aren't ready, then opens http://127.0.0.1:8000. The first start needs the internet and takes a few minutes. It works on macOS and Linux.

Three questions to try:

| Question | What comes back |
|---|---|
| Can we leave the Purolator agreement without giving a reason? | Clause 19.1, its file, and a warning that the register differs |
| Does the mPhase agreement stop us selling competing products? | No clause settles this |
| What does agreement AGR-5905 say? | We don't have the document |

The page runs on your computer only and has no login. [How the parts fit together](docs/ARCHITECTURE.md) has the drawings. Run its tests with `python -m pytest tests/test_api.py`.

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

## Official results

The headings below are the client’s targets. We’ll add the baseline and final results from `results/final/*.json` after the frozen test at `v1-freeze`, along with the commit used for each run. The [evaluation log](docs/EVAL_LOG.md) tracks the earlier experiments.

| System | Quotes found in the cited file, at least 98% | Right clause (of 60), at least 60% | False clause (of 40), at most 15% | Register contradictions found (of 14), at least 10 | Personal data in model calls, none |
|---|---|---|---|---|---|
| Thin pipeline | | | | | |
| Final flow | | | | | |

The Codespaces timings are still pending. The flow uses no model, so it costs no tokens. We’ll say here what we would not ship yet once we have the scores.

## How we test the answers

I’m Kunal, the Evaluation Owner. My part is to show whether the assistant is right, and whether each change really made it better. That covers the golden set (R4) and the measured changes (R5).

### Why we need our own test

The desk will judge us on 100 questions that we keep closed until the freeze. Until then we need a practice test of our own, called the golden set. Some of its questions must have no answer in the agreement, because an invented clause costs the desk more trust than a missed one.

### What is ready

| Part | Status |
|---|---|
| 48 draft questions over 16 agreements, written as plain lines, short mails and shorthand | [Done](golden/questions.csv). Nine are left out because their [agreement number is in doubt](tools/README.md#agreement-numbers-that-need-a-check) |
| The [golden set](golden/golden_set.jsonl) | 39 questions: 27 with a clause, 12 without |
| Labels from two people | Done. We agreed on 36 of 39 (kappa 0.82) |
| A script that joins the sheets and lists every disagreement | Ready |
| A checker that finds mistakes in the answer key | Ready |
| A runner that sends every question to a pipeline and scores it | Ready |
| A comparison that shows what each change fixed and broke | Ready |
| Baseline score and measured changes | Done. One baseline and five changes |
| The command for the official runs | Ready. It waits for the `v1-freeze` tag |

The [tools guide](tools/README.md) has every command, in order.

### How a question becomes a score

1. Mohit and I each label every question alone: `answer` if a clause settles it, `decline` if there is none.
2. We compare the two sheets and settle each disagreement by reading the agreement together. Both first labels are kept.
3. The checker confirms that every quoted clause is really in the file it names, and that the file is the approved copy of the right agreement.
4. The runner sends the questions to the pipeline without the labels, and the desk’s own scorer marks the answers.
5. Each change is tested alone and compared question by question. The result goes into the [evaluation log](docs/EVAL_LOG.md) with a decision to keep or revert.

### How far to trust the numbers

We have 27 questions with a clause and 12 without. With 27 questions, one standard error at 60% is about 9 points, so a gain of three points could easily be luck. That is why a change must win at least 4 more right clauses with no extra false clause, and why we also count which questions were fixed and which were broken.

## Source

Build 4, Cohort 2, IIT Gandhinagar PG Diploma in AI-ML and Agentic AI Engineering. The Partner Desk scenario and business figures are fictional. Amul did not supply the project or its data. The agreement texts come from CUAD v1 by The Atticus Project, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [audit](docs/DATA_AUDIT.md#4-source-and-licence) lists changes to the supplied texts.
