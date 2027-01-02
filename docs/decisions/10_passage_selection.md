# Decision 10: How many passages reach the model, in what order, and what score is too weak to send?

| | |
|---|---|
| Owner | Shivam Singh, Retrieval Owner |
| Kind | Argue |
| Belongs to | Requirement R3, Link C - Retrieval |
| Status | Decided on 2027-01-02 |



## 1. Why it matters to the desk

- Retrieving too few passages can miss important contractual conditions, exceptions and notice periods.
- Retrieving too many passages increases processing time and introduces irrelevant information.
- A high BM25 score alone cannot guarantee that a passage answers the question correctly.


## 2. Options we considered

| Option | What it would cost |
|---|---|
| Top-1 retrieval | Lowest processing cost, but may miss related clauses, conditions and exceptions. BM25 retrieved the correct evidence for 6/27 questions. |
| Top-3 retrieval | Balances processing cost and evidence coverage. BM25 retrieved the correct evidence for 13/27 questions, but relevant clauses may appear beyond the first three results. |
| Top-5 retrieval | Could improve evidence coverage but increases processing time and irrelevant passages. This option was not separately evaluated. |
| Adaptive retrieval (selected) | Retrieves up to three matching passages for general questions and searches the entire verified agreement for recognized contractual topics. Requires additional processing and depends on accurate topic detection. |
| Fixed BM25 score threshold | Simple to implement, but scores vary across questions and may reject relevant contractual evidence. |
| Evidence-based filtering (selected) | Checks contractual relevance, source integrity, restrictions, masking and quotation validity before answering. Requires additional validation logic but reduces the risk of unsupported answers. |

## 3. What we read

| Source, with its link | What we read or tried there | What we took from it |
|---|---|---|
| [Retrieval implementation](../../src/retrieve.py) | Reviewed BM25 ranking, agreement filtering and Top-K selection. | Passages are ranked by descending BM25 score within the verified agreement, with chunk ID used to resolve ties. |
| [R3 pipeline](../../src/run.py) | Examined adaptive retrieval and evidence restriction checks. | General questions retrieve up to three matching passages, while recognized topics search the entire verified agreement. |
| [Topic detection](../../src/topics.py) | Reviewed how contractual topics and relevant provisions are identified. | A passage must contain a contractual rule relevant to the recognized topic before it can support an answer. |
| [Extractive answer selection](../../src/extractive.py) | Examined quotation ranking, keyword overlap and contractual qualification checks. | BM25 scores alone cannot establish whether a passage provides sufficient evidence. |
| [Retrieval experiments — PR #19](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/19) | Compared Hit@1 and Hit@3 across four retrieval strategies. | Retrieving multiple passages improved evidence coverage across all four methods. |
| [Evaluation log](../EVAL_LOG.md) | Reviewed the original baseline and subsequent pipeline improvements. | Whole-agreement retrieval combined with topic-specific clause selection improved correct answers. Further masking improvements increased correct clauses to 21/27. |
| [Retrieval API](../RETRIEVAL_API.md) | Reviewed retrieval behaviour, metadata requirements and score interpretation. | BM25 scores measure lexical relevance and should not be treated as confidence probabilities. |

## 4. What we tested ourselves
We compared retrieval performance across 27 answerable golden questions using four retrieval strategies. The remaining 12 questions required declines and were evaluated separately during end-to-end evaluation.

| Retrieval method | Hit@1 | Hit@3 |
|---|---|---|
| BM25 | 6/27 (22.2% ± 8.0 pp) | 13/27 (48.1% ± 9.6 pp) |
| Dense MiniLM | 10/27 (37.0% ± 9.3 pp) | 15/27 (55.6% ± 9.6 pp) |
| Hybrid RRF | 8/27 (29.6% ± 8.8 pp) | 14/27 (51.9% ± 9.6 pp) |
| Multi-query BM25 RRF | 7/27 (25.9% ± 8.4 pp) | 13/27 (48.1% ± 9.6 pp) |

Increasing BM25 retrieval depth from Top-1 to Top-3 retrieved the correct evidence for seven additional questions, improving coverage by 25.9 percentage points.

The team also evaluated the end-to-end pipeline on all 39 golden questions.

| Pipeline version | Correct clauses | False clauses |
|---|---|---|
| Original extractive baseline | 0/27 | 1/12 |
| Whole-agreement retrieval with topic-specific clause selection | 14/27 | 1/12 |
| Improved contractual masking | 21/27 | 1/12 |

The improvement cannot be attributed to retrieval depth alone because clause selection and masking also changed. Top-5 retrieval and fixed BM25 score thresholds were not independently evaluated.

Standard errors are approximate and calculated using SE = 100 × √(p(1−p)/n), expressed in percentage points (pp).

Evidence:
- [Retrieval experiments — PR #19](https://github.com/MohitPasupuleti/partner-desk-assistant/pull/19)
- [BM25 experiment results](../../results/multi_query_bm25.csv)
- [End-to-end evaluation log](../EVAL_LOG.md)
- Retrieval experiment merge commit: `8dff356`
- Topic-specific clause selection commit: `05a361e`
- Contractual masking improvement commit: `ed0e2c6`


## 5. What we chose, and why

We selected adaptive retrieval, using up to three matching passages for general questions and searching the entire verified agreement for recognized contractual topics. Passages are initially ranked by descending BM25 score, followed by contractual relevance and evidence validation during quotation selection. We avoided a fixed BM25 score threshold because lexical similarity alone cannot establish whether the evidence is sufficient to answer a contractual question safely.

## 6. What we gave up, and what would change our mind

Adaptive retrieval increases processing time for recognized contractual topics because the entire verified agreement is searched. Limiting general questions to three passages may exclude relevant evidence ranked lower, while incorrect topic detection may lead to unnecessary declines or irrelevant matches.

We would reconsider this decision if experiments with different Top-K values, reranking or calibrated relevance thresholds improve correct clause retrieval and final answer accuracy without increasing false clauses. Any change should satisfy the acceptance criteria defined in Decision 07 and preserve privacy, source integrity and quotation verification requirements.

## 7. Who

| | Member |
|---|---|
| Whose idea was the option we chose? | Shivam Singh implemented the original Top-3 retrieval baseline. Kunal Pidiha introduced topic-specific whole-agreement retrieval. |
| Who argued for another option, and which one? | No formal disagreement recorded. Fixed Top-K retrieval and score-based filtering were considered as alternatives. |
| Who decided? | Shivam Singh, Retrieval Owner |
| Who reviewed this record? | Pending review by Kunal Pidiha, Evaluation Owner, and Nitya, Flow and Safety Owner. |
## 8. The answer in 60 seconds

The main challenge was deciding how much information to retrieve without missing important contractual conditions or including unnecessary information.

I compared Top-1 and Top-3 retrieval and found that BM25 retrieved the correct evidence for 6 out of 27 questions with Top-1 and 13 out of 27 with Top-3.

We decided to use adaptive retrieval. For general questions, we retrieve up to three matching passages. For recognized contractual topics, we search the entire verified agreement because important conditions and exceptions may appear in different sections.

We rank passages using BM25 and validate their contractual relevance before selecting a quotation. We avoided a fixed score threshold because a high similarity score does not guarantee a correct answer.

The trade-off is additional processing time, but this approach gives us better opportunities to find complete and reliable contractual evidence.
