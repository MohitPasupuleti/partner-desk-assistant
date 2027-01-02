# Where to start in the code

For the full build, run `python src/build_corpus.py` from the repository root. If you’re following one file through the pipeline, start with `doc_3147.txt`. It has missing schedules and an amendment that changes the original terms.

| Question | Where I’d look |
|---|---|
| How did we find and decode the file? | [ingest.py](ingest.py) opens nested archives and checks individual entries. |
| Which register rows point to it? | [inspect_agreements.py](inspect_agreements.py) links filenames and rows. [inspect_logical.py](inspect_logical.py) profiles the text and tables. |
| What’s missing? | [inspect_completeness.py](inspect_completeness.py) compares the structure with references in the text. |
| Does the file contain another agreement or amendment? | [inspect_identity.py](inspect_identity.py) compares copies and locates separate papers. |
| Which date are we comparing? | [inspect_metadata.py](inspect_metadata.py) identifies date roles. [inspect_gaps.py](inspect_gaps.py) checks readings and calculations against the cited lines. |
| Where does the register contradict the agreement? | [check_register.py](check_register.py) writes the R2 list and prints the lines it holds for a person. |
| Can the desk rely on this passage? | [inspect_business_trust.py](inspect_business_trust.py) records the evidence, limitations and open questions. |
| What reaches retrieval? | [build_corpus.py](build_corpus.py) applies the approved exclusions and writes the text, metadata and line map. |

If an input changes, [rebuild_inspection.py](rebuild_inspection.py) refreshes the earlier reports together. A new ZIP also needs a fresh eligibility review. For the difference between the two [privacy checks](check_privacy.py), see [the data rules](../docs/DATA_RULES.md).

The build runs locally. Any future chat or embedding request must go through `logged_call` in [llm_log.py](llm_log.py) after the team has agreed on masking.
