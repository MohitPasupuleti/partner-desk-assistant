# Who did what

Marks are individual. Each member's marks rest on that member's own commits, reviews, answers and chapter in the video. This file is the map that points to that evidence; the evidence itself is the git history.

## Rules every member follows

1. Commit under your own GitHub account, with the name and email of that account.
2. Every change lands through a pull request reviewed by a named teammate. Nobody merges their own pull request.
3. Work done in a pair carries a `Co-authored-by:` line in the commit message for the second person.
4. Every member has a chapter in the video and explains their own part in it.
5. Any member may be asked about any part of the project, so read every pull request your team merges and every decision record in `docs/decisions/`.

## Roles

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

Day 1 work covers recursive ZIP inspection in `src/ingest.py`, the file inventory in
`results/physical_inspection.csv` and the initial findings in `docs/DATA_AUDIT.md`.

| Field                                         | Entry                                                                                                                                    |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| Role                                          | Data Owner (R1 and R2)                                                                                                                   |
| Pull requests I wrote                         | Pending                                                                                                                                  |
| Pull requests I reviewed                      | Pending                                                                                                                                  |
| Decision records I own, in `docs/decisions/`  | 01 (index exclusions), 05 (register contradictions), 09 (register trust)                                                                 |
| One decision I took, and the number behind it | Flag every nonempty file under 1,000 bytes for review. Eight of the ten matches are desk emails, so size alone is a poor exclusion rule. |
| One thing I got wrong, and what it taught me  | Pending personal reflection                                                                                                              |
| My chapter in the video                       | Planned chapter 2. Show three repairs before and after, then compare one conflicting register row with its agreement.                    |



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