# Decision log

Each of us owns three decisions. The table links to the records as we write them. We should all be able to explain what we tried, what it cost and why we chose it.

For the viva, start with an example from the handover or the golden set. If we changed our minds, keep the earlier evidence so we can explain what changed.

## How to use this file

1. On Day 1, write a member's name against every decision. The role column says whose area it is.
2. When you start on a decision, copy `docs/decisions/00_TEMPLATE.md` to a new file in the same folder, named with the number and a short name, for example `docs/decisions/06_search_method.md`.
3. Write the record on the day you take the decision, and change its status here in the same commit. A record written after the freeze from memory is easy to tell from one written on the day.
4. A decision can change. Keep the old record, set its status to `changed`, and say in section 6 what made you change it.
5. Add your own decisions from number 13. A team that finds a thirteenth decision and records it well has shown more than a team that stops at twelve.

## The three kinds

| Kind | What it means | What a good record shows |
|---|---|---|
| Settle | One option is usually right | That you found it, checked it on your own files or questions, and can say why |
| Measure | Two or more options are reasonable | That you tried them on your golden set and let the number decide |
| Argue | No option is right everywhere | That you chose from what a mistake costs the desk, and know what would change your mind |

## The twelve

Decisions 1 to 4 are due with the Day 2 gate, 5 to 8 with the Day 3 gate and 9 to 12 with the freeze.

| No. | Kind | Decision | Role | Member | Status | Record |
|---|---|---|---|---|---|---|
| 1 | Settle | Which files of the pack never reach the index, and by what rule? | Data Owner | Mohit | Changed 2027-01-02 — Keep one canonical copy per eligible agreement for local use. Check the restrictions on each provision before answering. | [01](decisions/01_index_exclusions.md) |
| 2 | Settle | How is an agreement cut into passages: by its clauses, by length, or both? | Retrieval Owner | Shivam | Hybrid300 with zero overlap decided on 2026-12-31 | [02](decisions/02_chunking.md) |
| 3 | Settle | What happens to a question on which your two labellers disagree? | Evaluation Owner | Kunal | open | |
| 4 | Settle | What does masking look for, in what order, and what would it miss? | Flow and Safety Owner | Nitya | Local tests passed, approval pending | [04](decisions/04_masking_rules.md) |
| 5 | Measure | What tells a real contradiction in the register from one fact written two ways? | Data Owner | Mohit | Decided 2027-01-02 — Compare like facts, group related differences and require evidence before declaring a contradiction. Hold uncertain cases. | [05 evidence](decisions/05_register_contradictions_evidence.md) |
| 6 | Measure | Keyword search, dense search or both, for agreement numbers and party names? | Retrieval Owner | Shivam | open | |
| 7 | Measure | How large must a change be before you keep it? | Evaluation Owner | Kunal | Decided 2027-01-01: keep a change only if the gain is over 2 standard errors, with no extra false clause. Written record to follow | [test](../tools/rule_check.py) |
| 8 | Measure | What checks a draft before it leaves, and how many tries does the flow get? | Flow and Safety Owner | Nitya | open | |
| 9 | Argue | Some register rows are wrong. How far do you trust the register to pick the file for a question? | Data Owner | Mohit | Decided 2027-01-02 — Verify agreement identity first. Block disputed references. Allow a supported answer with a warning if the discrepancy cannot change it. Implementation checks remain open. | [09 evidence](decisions/09_register_trust_evidence.md) |
| 10 | Argue | How many passages reach the model, in what order, and what score is too weak to send? | Retrieval Owner | Shivam | Decided 2027-01-02 — Adaptive retrieval using Top-3 for general questions and whole-agreement retrieval for recognized contractual topics, with evidence-based filtering instead of a fixed BM25 threshold. | [10](decisions/10_passage_selection.md) |
| 11 | Argue | Which questions make a golden set that predicts the desk's test without copying it? | Evaluation Owner | Kunal | open | |
| 12 | Argue | When does the assistant decline? A wrong decline costs time, a false clause costs trust. | Flow and Safety Owner | Nitya | open | |
| 13 | | | | | | |

Status is one of `open`, `decided` or `changed`. The record column holds the path of the record file.
