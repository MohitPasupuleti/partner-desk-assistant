# Local data

Run `python src/build_corpus.py` from the repository root. You’ll find one UTF-8 file per eligible agreement group in `data/clean/contracts/`.

If a clause looks incomplete, check the matching filename and line in `source_mapping.jsonl` under `data/clean/`. A blank line may mark a filing footer we removed. The [handover](../docs/RETRIEVAL_HANDOVER.md) explains how to tell.

Keep `data/clean/` and the future retrieval index in `data/index/` out of Git. The corpus build doesn’t create the index.
