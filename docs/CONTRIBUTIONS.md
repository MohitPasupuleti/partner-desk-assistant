# Who did what

Marks are individual. Each member's marks rest on that member's own commits, reviews, answers and chapter in the video. This file is the map that points to that evidence; the evidence itself is the git history.

## Rules every member follows

1. Commit under your own GitHub account, with the name and email of that account.
2. Every change lands through a pull request reviewed by a named teammate. Nobody merges their own pull request.
3. Work done in a pair carries a `Co-authored-by:` line in the commit message for the second person.
4. Every member has a chapter in the video and explains their own part in it.
5. Any member may be asked about any part of the project, so read every pull request your team merges and every decision record in `docs/decisions/`.

## Roles

| Member | Responsibility | Decision records |
|---|---|---|
| Mohit | Data | 01, 05, 09 |
| Shivam | Retrieval | 02, 06, 10 |
| Kunal | Evaluation | 03, 07, 11 |
| Nitya | Flow and safety | 04, 08, 12 |

| Role                  | Owns in code                                                     | Requirements | Decisions in `docs/DECISIONS.md`                                       |
| --------------------- | ---------------------------------------------------------------- | ------------ | ---------------------------------------------------------------------- |
| Data Owner            | Ingest, the data audit, the register check                       | R1, R2       | 1, 5 and 9: which files and register rows can be trusted               |
| Retrieval Owner       | Chunking, the index, retrieval, the thin pipeline                | R3           | 2, 6 and 10: what the retriever returns, and how much of it            |
| Evaluation Owner      | The golden set, the evaluation log, the frozen-test runs         | R4, R5       | 3, 7 and 11: whether a change is real or noise                         |
| Flow and Safety Owner | The LangGraph flow, the citation check, masking and the call log | R6, R7, R8   | 4, 8 and 12: when the assistant declines, and what may leave your code |

Team of three: the Retrieval Owner also takes R6, and the third member takes R7 and R8 with the evaluation work. A decision goes with its requirement.

## Members

Copy one block per member. Each member fills and commits their own block.

### Mohit Pasupuleti (@MohitPasupuleti)

I started by checking what was actually in the ZIP. Five candidate agreements were inside a second archive. That’s why [ingest.py](../src/ingest.py) opens each archive in memory and keeps the full path in the [file inventory](../results/physical_inspection.csv).

Next I compared the register with the contracts. For example, the date on register line 20 appears beside a signature in `doc_8527`. The opening gives a different effective date. The [audit](DATA_AUDIT.md) explains how we kept those dates separate. The [review notes](review/) show which passages were reviewed, which classifications I accepted and which ones I still need to check.

For Day 2 I kept one file per agreement group. The [manifest](../results/indexing_manifest.csv) explains the four exclusions. The [build](../src/build_corpus.py) keeps the original line numbers so Shivam can check a quote against the handover. Nitya and I still need to agree on masking before any text goes to an external model.

| Field                                         | Entry                                                                                                                                    |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| Role                                          | Data Owner. R1 covers the [corpus build](../src/build_corpus.py) and [audit](DATA_AUDIT.md). R2 covers the register checker and its tests. Technical acceptance passed, but three client-checker contradictions remain unidentified and final review is open. |
| Pull requests I wrote | [#3](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/3) — agreement inspection, corpus build and retrieval handover. [#8](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/8) — register reconciliation and regression tests. [#9](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/9) — agreement mapping and the nine questions we held out. |
| Pull requests I reviewed | I reviewed Nitya’s masking rules and tests in [#4](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/4), Shivam’s chunking and BM25 retrieval in [#6](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/6), and Kunal’s label preparation and validation on `feature/evaluation`. On [#23](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/23) I’m checking quotation verification and compatibility with the chunking experiment. |
| Decision records I own, in `docs/decisions/` | [01](decisions/01_index_exclusions.md) — which provisions we can use. [05](decisions/05_register_contradictions_evidence.md) — when to report a contradiction. [09](decisions/09_register_trust_evidence.md) — how we identify the agreement. See the [decision log](DECISIONS.md) for the choices. |
| One decision I took, and the number behind it | I kept 40 files for local retrieval. Only 16 of those 40 had no completeness warning. Dropping the other 24 would also remove usable clauses. [Evidence](../results/document_inventory.csv) |
| One thing I got wrong, and what it taught me | I initially counted six mismatches on register lines 10 and 18. When I checked the files against each other, the parties, law and date on each row all fit the other file. I flagged the two file references and left the register unchanged. I now check whether I have the right agreement before I question the individual fields. [R2 findings](../results/register_check.csv) |
| My chapter in the video | Minutes 1 to 3. I'll show the nested ZIP, the duplicate pair and the note removed from 9042. Then I'll compare register line 20 with the opening and signature dates in 8527. |

### Kunal Pidiha (@KunalwritesCode)

| Field | Entry |
|---|---|
| Role | Evaluation Owner. R4 covers the [golden set](../golden/README.md) and R5 covers the [evaluation log](EVAL_LOG.md). My scripts are in [tools](../tools/README.md). I also connected the desk's page to our flow through a [local API](../src/api.py). |
| Pull requests I wrote | [#12](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/12): the golden set with both first labels. [#20](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/20): the decision 7 rule and its test. [#23](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/23): the answer step, five measured changes, the command for the official runs and the README. It includes [#21](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/21) and [#22](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/22), and Mohit added the stricter quote check. |
| Pull requests I reviewed | The baseline and register fixes from Shivam and Mohit in [#13](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/13) and [#15](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/15), and Shivam's search experiments in [#16](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/16) and [#19](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/19). I also checked Mohit's quote check in [#23](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/23). |
| Decision records I own, in `docs/decisions/` | [03](decisions/03_labeller_disagreements.md): settling labels we disagree on. [07](decisions/07_keep_or_revert.md): when to keep a change. [11](decisions/11_golden_set_questions.md): choosing the questions. |
| One decision I took, and the number behind it | Keep a change only if the gain is over 2 standard errors, with no extra false clause. The easier rule keeps a change that does nothing 50% of the time. This one keeps it 2% of the time. |
| One thing I got wrong, and what it taught me | I first marked G47 as having no clause. Mohit's reasoning showed me that the agreement does deal with the question. I now ask whether a clause deals with the question before I ask whether the answer is yes or no. |
| My chapter in the video | Minutes 5 to 7: the golden set and how far we agreed, the baseline, and each measured change with its standard error. |

### Nitya (@nitya-555)

| Field | Entry |
|---|---|
| Role | Flow and Safety Owner (R6, R7 and R8) |
| Pull requests I wrote | PR #4 — DATA_RULES.md (currently in review) |
| Pull requests I reviewed | Pending |
| Decision records I own, in docs/decisions/ | 04 (masking rules), 08 (draft checks and retry limit), 12 (decline threshold) |
| One decision I took, and the number behind it | D4 draft: check structured personal-data fields and scan free text before any external model call. Measurement is pending. |
| One thing I got wrong, and what it taught me | To be completed after implementation and testing. |
| My chapter in the video | Planned chapter: Flow and Safety. Demonstrate the LangGraph flow, one supported answer, one decline, quote verification and the privacy check. |

### Shivam Singh (Shiv-25-AI)

| Field | Entry |
|---|---|
| Role | Retrieval Owner |
| Pull requests I wrote | Pending |
| Pull requests I reviewed | Pending |
| Decision records I own | 02, 06, 10 |
| One decision I took, and the number behind it | Pending |
| One thing I got wrong, and what it taught me | Pending |
| My chapter in the video | |
