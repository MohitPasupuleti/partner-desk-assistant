# Decision 06: Keyword search, dense search or both, for agreement numbers and party names?

| | |
|---|---|
| Owner | Shivam Singh, Retrieval Owner |
| Kind | Measure |
| Belongs to | R3, Link C (retrieval) and R5 (measured changes) |
| Status | Decided on 2027-01-02 |

## 1. Why it matters to the desk

A partner can have two agreements with different notice periods. A genuine quote from the wrong agreement could make the desk miss a deadline.

## 2. Options we considered

| Option | What it would cost |
|---|---|
| BM25 keyword search | Runs locally without a model. It can miss a clause phrased differently. |
| Dense search with `all-MiniLM-L6-v2` | Matches similar meanings. Embedding calls need masking and logging before integration. |
| BM25 + dense | Reciprocal rank fusion (RRF) combines both rankings. It requires both indexes. |
| Multi-query BM25 + RRF | Combines the original, expanded and filtered searches. Extra terms can introduce unrelated matches. |

## 3. What we read

| Source | What we checked | What we learned |
|---|---|---|
| [Resolver](../../src/retrieve.py) and [mapping audit](../../results/golden_mapping_validation.csv) | Agreement selection | All 39 retained questions mapped as expected. Nine disputed questions stayed out. |
| [PR #19 merge](https://github.com/MohitPasupuleti/partner-desk-assistant/commit/8dff356f1be39f0745b3c866dd6611f663473912) and [BM25 results](../../results/multi_query_bm25.csv) | Rankings including #17 and #18 | Dense led at both depths. The experiments left all 39 final responses unchanged. |

## 4. What we tested ourselves

Merge `8dff356` reports 27 answerable questions, excluding 12 expected declines. A [hit](../../tools/bm25_experiment.py) required the correct file and eight consecutive matching evidence tokens, or the whole evidence span if shorter.

| Method | First result | Within first three |
|---|---:|---:|
| BM25 | 6/27 (22.2% ± 8.0) | 13/27 (48.1% ± 9.6) |
| Dense | **10/27 (37.0% ± 9.3)** | **15/27 (55.6% ± 9.6)** |
| BM25 + dense (RRF) | 8/27 (29.6% ± 8.8) | 14/27 (51.9% ± 9.6) |
| Multi-query BM25 (RRF) | 7/27 (25.9% ± 8.4) | 13/27 (48.1% ± 9.6) |

± is one approximate standard error in percentage points, `100 × √(p(1−p)/27)`. This ignores clustering by agreement. The test measured passage ranking only, with no separate ID or party-name scores.

## 5. What we chose, and why

Resolve the normalized agreement number against the audited register first. Treat party names as supporting evidence and block ambiguous or disputed references, even when another file has a similar name. Keep [BM25 within the selected agreement](../../src/run.py) because dense search still needs privacy checks and a full answer evaluation.

## 6. What we gave up, and what would change our mind

Dense found four more first hits and two more top-three hits overall. After masking and logging, compare both flows on the same 39 questions. Switch if the paired gain in correct final clauses exceeds two standard errors with no extra false clauses, following [Decision 07](../DECISIONS.md).

## 7. Who

| | Member |
|---|---|
| Who proposed the chosen option? | Shivam Singh, Retrieval Owner |
| Who argued for another option? | No formal disagreement. Dense and hybrid retrieval were evaluated as alternatives. |
| Who decided? | Shivam Singh, Retrieval Owner |
| Who reviewed this record? | Pending review by Kunal, Evaluation Owner |

## 8. The answer in 60 seconds

First we check which agreement the question belongs to. Two contracts can name the same company, so a name alone cannot pick the file. Inside the right file, dense search put the clause in the first three results 15 times and BM25 did it 13 times. That makes dense worth testing next. Before switching, we need to protect the text going into the model and check that the desk gets more correct answers without extra false clauses.
