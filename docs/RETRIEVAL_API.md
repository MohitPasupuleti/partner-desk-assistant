# Local BM25 retrieval for the flow and safety owner

The retriever returns candidate evidence. A match alone does not establish a contractual answer.

## Run from the repository root

Use Python 3.10+ with the approved local handover and cleaned corpus. Once the
chunker, tokenizer and index code are on your branch, run these commands.

```bash
python src/chunking.py
python src/index.py
python src/retrieve.py --demo
python tests/test_retrieve.py
```

For an existing current index, the last two commands are enough. The demo uses
the reviewed breach example in doc_9042. The terminal summary includes only
identifiers for passages and files, paper labels, line numbers, scores and flags
about the result. It omits the question, register values and clause text.

## Python interface

From a module imported as part of the src package, use the following pattern.
When launching a script directly from src, use `from retrieve import Retriever`.

```python
from src.retrieve import Retriever

retriever = Retriever()  # one snapshot per local run

def get_candidates(request):
    return retriever.retrieve(
        qid=request["qid"],
        agreement_id=request["agreement_id"],
        question=request["question"],
        top_k=3,
    )
```

Pass only the three request fields. Keep expected answers, labels and reference
evidence out of the retriever.

As established in [Decision 10](decisions/10_passage_selection.md),
general questions retrieve up to three matching passages.
Recognized contractual topics use `top_k=None` to search the entire
verified agreement.

Passages are ranked by descending BM25 score, with chunk ID used to
resolve ties. A positive BM25 score indicates lexical relevance.
Contractual relevance, evidence restrictions and quotation verification
determine whether an answer can be returned.

The retriever uses BM25 with k1=1.2 and b=0.75, global document
frequencies and lengths, and agreement-level filtering.
## How to handle results

| Status | Meaning | Action |
|---|---|---|
| retrieved | Up to top_k positive matches within one group | Check evidence, restrictions, party, applicable period, exceptions and any missing clauses before answering. |
| needs_review | Unknown ID, missing link or disputed identity | No passages. Ask for clarification or route for review. Never search a different agreement as a fallback. |
| no_match | Empty query or no term overlap | No passages. Follow the missing-evidence path. This does not prove a clause is absent. |

The response has qid, agreement_id (normalized), status, reason, warnings,
scope, external_model_allowed and passages. REGISTER_DIFFERS means a register
detail disagrees with the file. R3 keeps the warning. Every audited row for the
file must have matching parties and no file note. A law mismatch can pass
with a matching agreement or effective date. A different date can pass when
the law matches. A signing date can also pass when the law is missing. None of
these establishes the effective date. Other discrepancies and missing or stale
audit evidence block the answer. The usual passage, masking and quote checks still apply. R3
discloses the discrepancy separately from the verbatim citation.
Check the instrument and effective dates for each request. An ID is a lookup
key, not proof of user authorization.

The current index covers 40 agreement groups. A register ID can reach 37 of
them. `doc_1697.txt` has no register row, and the references to `doc_3617.txt`
and `doc_9159.txt` are disputed. Two IDs lead to `doc_3147.txt`, so 38
routable IDs lead to 37 groups. Register line 8 points to a missing file.

For now, check the source before relying on a result. Some lines in
`doc_5116.txt`, `doc_6836.txt`, `doc_7384.txt` and `doc_9563.txt` mix
conversion or filing text with contract terms and are held out in full.
In `doc_1707.txt`, a search for payment ranks promotional text first.
Keep those passages out of answers while the data review is open.

Each passage preserves text, rank, score, chunk_id, file, agreement_group,
instrument, flags, restrictions, heading offsets and the original chunk fields.
Line numbers start at 1. Cleaned character offsets start at 0 and exclude the
end position. A line can be only partly present. Use source mapping to check
any proposed quotation. Return one to three verified source quotes of 5 to 120
words for supported answers. A decline carries no citations.

All text and IDs stay local. Never pass the full result to an external service,
model, prompt log or chat. All current records have external_model_allowed=false.
Do not commit the index, generated chunks or private responses. A changed
handover requires a fresh data review. Rebuild after approved input changes and
create a new Retriever instance. An initialization failure must stop the run.
