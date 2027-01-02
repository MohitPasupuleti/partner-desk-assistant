# Local retrieval handover for Shivam

Shivam, I’d start with `doc_3147`. The amendment starts at line 302. If a passage picks up the original terms and the amendment without telling you which is which, it could give the desk the wrong deadline.

## Build and check the files

Run both commands from the repository root.

```bash
python src/build_corpus.py
python tests/test_corpus.py
```

You should get 40 local texts and seven passing checks. If the build stops, don’t use whatever is still in `data/clean/`. It might be the previous run. Keep the folder out of Git.

The build reads the ZIP locally. It uses 31 March 2026, the last day of the ledger year, to compare dates. You can pass `--as-of YYYY-MM-DD` to use another date. Neither date tells us whether an agreement was renewed.

## Three checks for your first retrieval run

I confirmed [Option B](decisions/01_index_exclusions.md) on 31 December 2026. Carry the filename, line range, instrument and restrictions into each passage when you compare ways to split the text for Decision 02.

| Try this | What to check |
|---|---|
| Look up the duplicate pair | You should get 7080. Its identical copy 1633 stays out. |
| Search for a term changed by the amendment in 3147 | Label each passage with the paper it came from. Keep the boundary at line 302. |
| Ask about termination in 9042 | Check lines 113, 115 and 117. The note on lines 187 and 188 should never turn up. |

## Files to read

| Path under `data/clean/` | What to use it for |
|---|---|
| `indexing_manifest.csv` | One row for each of 44 candidate files. Only `INCLUDE_WITH_RESTRICTIONS` is eligible. Group by `agreement_group`, retrieve `canonical_file` and cite the filename you actually used. Excluded rows are audit evidence only. |
| `metadata.jsonl` | One object per eligible file. Join on `file`. The source hash is `sha256`, the local hash is `clean_sha256`. The encoding describes the source. Local text is UTF-8. `heading_offsets` are zero-based Unicode character offsets for possible headings, including inline ones. |
| `contracts/doc_*.txt` | One file per eligible agreement group. Keep the filename and heading with every passage. |
| `source_mapping.jsonl` | One object per file and line. `line` is a one-based integer for both source and clean text, split on LF. `instrument` identifies the paper. `action` explains transformations. `flags` carries observed limitations. `NO_CLAUSE_FOUND:<topic>` names the topic that has no clause, and blocks a passage only for a question on that topic. A blank flag gives no safety guarantee. |

For example, group 1633 uses file 7080. Never redirect a request for the draft to 3142 as if the latter were signed. Register line numbers are leads, not guaranteed mappings. An empty field means no value was recorded.

## Before using a passage

1. Keep each passage within a single instrument. Check its party, conditions, exceptions and time period. Keep a source line range and the original filename. Do not join across blanked evidence as if it were continuous.
2. Read the matching rows of [business trust inspection](../results/business_trust_inspection.csv), [term inspection](../results/term_inspection.csv) and [information gaps](../results/information_gaps.csv). Give both dates for relevant amendments. Do not assert transfer in 7384 or execution of 3142. Where unsigned text differs from the register, report the difference and the uncertainty.
3. Never complete a cut clause, infer a masked fee or treat missing text as proof that no right exists. In particular 4857 ends mid-clause and 8596 lacks the fee. The amendment heading in 5288 supplies no terms. A referenced but unavailable paper can change the answer.
4. Review flags and verify quotations against the original evidence. The two HTML files have line correspondence but no original character offsets. Heading detection and [topic matches](../results/clause_coverage.csv) are search aids. They cannot certify clause boundaries or coverage.
5. Use local retrieval only. Every metadata record has `external_model_allowed: false`. Names, addresses and commercial terms remain in the texts. Do not send passages or embeddings to an outside service. The flag documents a constraint that the downstream caller must enforce.

## What Nitya and I still need to agree on

The supplied pack gives no user access list. Keep register, ledger, emails, contact lines and raw documents local. Before an external call, agree on authorization and masking of names, notices and signatures, and how to verify a quote without exposing private data. Record this in [DATA_RULES.md](DATA_RULES.md) and test the logged call path. A publication scan is not an R8 test.
