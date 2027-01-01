# Decision 02: How should agreements be divided into retrieval passages?

| | |
|---|---|
| Owner | Shivam Singh, Retrieval Owner |
| Kind | Settle |
| Belongs to | Requirement R3, Link C - Retrieval |
| Status | Decided on 2026-12-31 |

## 1. Why it matters to the desk
Incorrect chunking can separate important contractual conditions, exceptions and notice periods, leading the Partner Desk to provide incomplete or misleading answers. For example, in doc_9042, missing the 60-day cure period could incorrectly suggest that immediate termination is allowed. Proper chunking helps preserve contractual meaning and reduces the risk of incorrect decisions.

## 2. Options we considered
| Option | What it would cost |
|---|---|
|Fixed-size chunking |Simple to implement but may separate important contractual conditions and exceptions.|
|Fixed-size with overlap	| Preserves some surrounding context but increases duplication and storage requirements.|
|Heading-based chunking | Preserves document structure but produces uneven chunk sizes, including passages as large as 1,653 words.|
|Hybrid chunking | Preserves related sections within a word limit but still requires splitting oversized sections|
|Hybrid with overlap |	Adds repeated content and increased indexing requirements without improving our measured section preservation.|

## 3. What we read
| Source, with its link | What we read or tried there | What we took from it |
|---|---|---|
[Retrieval Handover](../RETRIEVAL_HANDOVER.md) |	Document structure, source mapping and retrieval restrictions|Preserve original filenames, line numbers and instrument boundaries.
[Data Audit](../DATA_AUDIT.md) |	Incomplete agreements, amendments and missing clauses | Avoid combining unrelated provisions and reconstructing missing information.
[Decision 01](01_index_exclusions.md) | Document eligibility and exclusion criteria | Perform chunking only on the 40 eligible agreements while preserving restrictions.

## 4. What we tested ourselves

| Method | Chunks | Split Sections | Repeated Words |
|---|---:|---:|---:|
| Fixed200 | 832 | 480 | 0 |
| Fixed300 | 620 | 316 | 0 |
| Fixed300 + 50 | 668 | 203 | 19,450 |
| Headings | 1,555 | 0 | 0 |
| Hybrid200 | 1,028 | 143 | 0 |
| Hybrid300 | 702 | 48 | 0 |
| Hybrid300 + 50 | 710 | 48 | 3,600 |

| Agreement | Finding |
|---|---|
| doc_9042 | Termination conditions remained together, while delivery requirements needed another passage. |
| doc_3147 | Original agreement and amendment remained separate. |
| doc_7384 | Conditional notice periods were preserved together. |
| doc_4857 | Missing contractual provisions could not be recovered through chunking. |

- [Experiment Code](../../src/chunking_experiment.py)
- [Experiment Results](../../results/chunking_comparison.csv)
- Commit ID: `d14ae80`
- Standard Error: Not applicable to deterministic corpus counts.

## 5. What we chose, and why

1. What we chose — Hybrid300, combining heading-based chunking with a maximum limit of 300 words and zero overlap.
2. Why we chose it — It reduced section splits by 84.8% compared with Fixed300 while preserving contractual context and maintaining manageable passage sizes.
3. Why we avoided overlap — Adding 50-word overlap introduced 3,600 repeated words without improving section preservation or targeted structural checks.

## 6. What we gave up, and what would change our mind

Hybrid300 reduced section splits but still divided 48 oversized sections and produced 82 additional chunks compared with Fixed300. In doc_9042, termination conditions and notice delivery requirements appeared in separate chunks, which could lead to incomplete answers. We plan to address this through neighbouring and cross-referenced passage retrieval. We will reconsider our chunking strategy if golden-set evaluation shows that alternative chunk sizes or overlap improve retrieval accuracy and evidence coverage.

## 7. Who


| | Member |
|---|---|
| Whose idea was the option we chose? | Shivam Singh |
| Who argued for another option, and which one? | No alternative proposed by another team member so far |
| Who decided? | Shivam Singh (Retrieval Owner) |
| Who reviewed this record? | Mohit |

## 8. The answer in 60 seconds

As the Retrieval Owner, my main challenge was to divide agreements into smaller passages without losing important contractual information. I tested seven different chunking strategies across 40 agreements, including fixed-size, heading-based and hybrid chunking. Based on the results, I selected Hybrid300 with zero overlap. It generated 702 chunks and reduced section splits by 84.8% compared to fixed 300-word chunking. Adding overlap increased duplication without improving section preservation. During manual inspection, I also found that some related information was still present in separate chunks. Going forward, I plan to address this through related passage retrieval and validate the overall performance using our golden dataset.
