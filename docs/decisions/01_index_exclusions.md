# Decision 01 — Which files should reach the local index?

| | |
|---|---|
| Owner | Mohit Pasupuleti, Data Owner |
| Kind | Settle |
| Requirement | R1, pipeline link A |
| Status | Changed 2 January 2027. On 31 December I chose one local copy per group with file restrictions. I now also check which provisions can support the answer. |

## 1. Why it matters to the desk

I had two concerns. A draft could turn up ahead of the agreement, and two copies of the same clause could crowd out other evidence. At the same time, I didn’t want to lose a usable notice clause just because a fee schedule was missing.

## 2. Options and cost

| Option | Cost |
|---|---|
| Hold back all incomplete, uncertain or unsigned copies | A strict completeness filter alone would leave 16 of 40 groups. It would also hide usable clauses. |
| Keep one eligible file per group with document-level restrictions | Preserves available evidence. Retrieval must carry the restrictions with every passage. |
| **Check each provision against the restrictions on the agreement** | Requires validated boundaries, exception handling and tests for each provision. Some checks still need review. |

## 3. Evidence

The [inventory](../../results/document_inventory.csv) links files to hashes and register lines. The [relationships](../../results/document_relationships.csv) identify the duplicate and draft. The [audit](../DATA_AUDIT.md) explains the limitations of the supplied copies.

## 4. What we checked

The rebuild found 44 candidates and produced 40 distinct local files. The [tests](../../tests/test_corpus.py) check exclusions, source lines, instrument boundaries and removal of the planted note. These are checks on this pack. The [evaluation log](../EVAL_LOG.md) measures the whole pipeline. It does not isolate the effect of these exclusions.

## 5. What I keep and when I use it

I keep one canonical copy of each eligible agreement. Before using a clause I check whether a missing schedule, masked value or later amendment could change the answer. If the answer depends on information we don’t have, I decline.

I kept 7080 because the register points to it and 1633 is identical. I left out 3984 because it’s empty, 6592 because it’s an office circular and 6887 because it’s marked as a draft. The [manifest](../../results/indexing_manifest.csv) records the limits on the other 40 files, including the unfilled signature block in 3142.

## 6. Trade-off and review trigger

A relevant clause can still be incomplete or superseded. For example, 4857 ends during section 15. A signed replacement, missing exhibit, new amendment or changed source hash triggers another review. External model use stays closed pending masking and access rules.

## 7. Who

Mohit selected the local baseline. Shivam raised duplicate, draft, source mapping and eligibility concerns in the ingestion review. No teammate approval or dissent is assumed. Record review is pending.

## 8. How I’d explain the decision

Take `doc_4857`. The text stops halfway through section 15. If the desk asks what that section requires, I can point to the part we received and explain where it cuts off. If they ask about section 3, I’d check whether the answer depends on a later section we’re missing. That’s the distinction I’m making with the 40 files. We can search them locally, but we still have to check whether the passage answers the question.
