# Does masking preserve the evidence BM25 retrieves?

**Step 4E · Retrieval and masking integration · 1 January 2027**

BM25 returned the same rankings, scores and source references on repeat searches.
Masking copies of the results left the original evidence intact. However, **seven
passages lost wording or references that could affect an answer**. Keep the
originals local for citation checks and review those seven cases with the Flow
and Safety owner before relying on the masked wording.

## What the test does

The [integration test](../tests/test_retrieval_masking.py) runs six development
queries against each of 41 register IDs. It asks [BM25](../src/retrieve.py) for
up to three passages within the resolved agreement. It then calls
[`mask_text()`](../src/mask.py) on copies and reuses the masked text when a
chunk appears again. The test compares every other field, repeats each search
and checks that the original chunks and index remain unchanged.

The local Hybrid300 index contained 702 chunks from 40 agreement groups.
Of the 41 IDs, 38 reached 37 groups because two IDs referred to the same
agreement. Two disputed links and one unresolved link went to review for each
of the six topics. None returned passages from a different agreement.

## Results from the development queries

| Topic | Returned passages | Needs review | No match | Passage appearances |
|---|---:|---:|---:|---:|
| Breach | 38 | 3 | 0 | 113 |
| Payment | 38 | 3 | 0 | 112 |
| Amendment | 38 | 3 | 0 | 107 |
| Termination | 38 | 3 | 0 | 106 |
| Confidentiality | 36 | 3 | 2 | 96 |
| Contact information | 35 | 3 | 3 | 82 |
| **All requests** | **223** | **18** | **5** | **616** |

The first three numeric columns count requests. The 84 requests carrying a
register warning are already included in those counts. A match only means that
BM25 found overlapping terms. A failed search cannot establish that a clause
is missing. Retrieval accuracy still needs labelled questions and evidence.

The 616 passage appearances included repeats. Of **353 distinct passages**,
228 changed and 125 remained unchanged. Across those distinct passages the
masker produced 744 labels, including 676 person, 61 phone, 6 email and
1 payment reference. A label is a detector prediction. The experiment did
not establish how many predictions were correct or how much private text
the detector missed.

## What disappeared from the masked copies?

The test counts occurrences of selected patterns in the original and masked
text. It counts each distinct passage once. For example, losing the word
`without` can change whether permission is required.

| Pattern | Original | Preserved | Lost |
|---|---:|---:|---:|
| Conditions and obligation words | 2,490 | 2,488 | 2 |
| Durations | 59 | 59 | 0 |
| Section, clause or article references | 124 | 120 | 4 |
| Dates with a month name | 61 | 60 | 1 |
| Numeric dates matching the test pattern | 0 | 0 | 0 |
| **Total** | **2,734** | **2,727** | **7** |

No matching numeric dates appeared, so that row provides no evidence about
how well masking preserves them. These checks can miss changes outside the
selected patterns.

### Cases to review locally

The initial local inspection identified the following overlaps. The test
reports chunk IDs and loss categories. The [CSV](../results/retrieval_masking_comparison.csv)
contains aggregate counts only.

| What changed | Chunk IDs | What to check with Flow and Safety |
|---|---|---|
| Four references overlapped phone detection | `doc_3244_006`, `doc_4861_023`, `doc_5589_006`, `doc_7774_013` | Distinguish section numbering from contact details. |
| A calendar date overlapped phone detection | `doc_8051_008` | Test the date format alongside a genuine phone number. |
| Two words overlapped person detection | `doc_3939_017` and `doc_5288_036` | Check the boundaries around `without` and `neither` respectively. |

Use synthetic examples for regression tests. Check that each fix still hides
realistic contact details. Verify any proposed quotation against the local
source because changing text length can move character positions.

## Reproduce the run

The run used base commit `01f595d` plus the linked test and exporter, Python
3.12.16, spaCy 3.8.21 and en_core_web_sm 3.8.0. From the repository root,
activate the project environment and use the approved local corpus and
[current index](RETRIEVAL_API.md). The exporter replaces the aggregate CSV.

```bash
python tests/test_retrieval_masking.py
python tools/export_retrieval_masking.py
python tests/test_retrieval_masking.py --strict
```

| Command | Observed result | How to interpret it |
|---|---|---|
| Default test | 4 of 4 passed | The test allows one known loss per listed chunk and category. It found no additional losses. |
| [Exporter](../tools/export_retrieval_masking.py) | 246 requests, 353 distinct passages, 7 losses | Reruns the experiment and writes the CSV. Export success alone does not mean the tests passed. |
| Strict test | 1 of 4 failed | Any detected loss fails the integration check. Rerun after masking changes. |

## Scope and privacy

This checks local masking **after retrieval**. It does not measure what would
happen if the query or index were masked before ranking. No external model was
called and no answer was generated. The test keeps the register warnings and
local-only restrictions. It does not implement final answer routing or grant
permission to send masked text outside the project. Follow the
[data rules](DATA_RULES.md) and [Decision 04](decisions/04_masking_rules.md).
