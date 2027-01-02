"""Build the local-only Hybrid300 passages for Decision 02.

Run from the repository root with Python 3.10+:
    python src/chunking.py

The JSONL contains private text. Keep it under the ignored data/index/ folder.
"""
from __future__ import annotations

import json
import tempfile
from bisect import bisect_left, bisect_right
from pathlib import Path

# Share the exact input checks, section detection and splitting code used in the lab.
# Importing this module does not execute the seven experimental strategies.
if __package__:
    from . import chunking_experiment as lab
else:
    import chunking_experiment as lab

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 300
METHOD = "hybrid300"
DOCUMENT_FIELDS = (
    "status", "reason", "completeness", "version", "in_force", "gap_types",
    "authority", "authenticity", "applicability", "confidentiality",
    "personal_data", "timeliness", "register_link", "comparison_date",
)


def document_chunks(name, meta, text, rows):
    """Yield exact slices of one cleaned agreement, restarting at each hard boundary."""
    number = 0
    restrictions = {key: meta[key] for key in DOCUMENT_FIELDS}
    offsets = sorted(set(meta["heading_offsets"]))
    for words in lab.eligible_runs(text, rows):
        spans = lab.heading_spans(words, offsets)
        ranges = list(lab.split_run(words, spans, "hybrid", LIMIT, 0))
        lab.check_coverage(ranges, len(words), LIMIT)
        previous_end = 0
        # A continued oversized section can refer to its heading in an earlier
        # chunk, but never to a heading on the other side of an excluded gap.
        headings = [h for h in offsets if words[0].start <= h < words[-1].end]
        for left, right in ranges:
            lab.require(left == previous_end, "Unexpected overlap in Hybrid300")
            previous_end = right
            first, last = words[left], words[right - 1]
            instrument = rows[first.line]["instrument"]
            flags = set()
            for n in range(first.line, last.line + 1):
                row = rows[n]
                flags.update(row["flags"].split())
                lab.require(row["action"] in {"source", "html_text"}
                            and row["instrument"] == instrument
                            and not flags.intersection(lab.HOLD_FLAGS),
                            f"Unsafe passage in {name} at line {n}")

            # Offsets count Unicode characters. The end offset is exclusive.
            passage = text[first.start:last.end]
            lab.require(len(passage.split()) == right - left, "Source range mismatch")
            active = bisect_right(headings, first.start) - 1
            inside = headings[bisect_left(headings, first.start):bisect_left(headings, last.end)]
            number += 1
            yield {
                "chunk_id": f"{Path(name).stem}_{number:03d}",
                "method": METHOD,
                "file": name,
                "agreement_group": meta["agreement_group"],
                "instrument": instrument,
                "chunk": number,
                "text": passage,
                "words": right - left,
                "start_line": first.line,
                "end_line": last.line,
                "start_char": first.start,
                "end_char_exclusive": last.end,
                "active_heading_offset": headings[active] if active >= 0 else None,
                "heading_offsets": inside,
                "flags": sorted(flags),
                "restrictions": restrictions,
                "source_sha256": meta["sha256"],
                "clean_sha256": meta["clean_sha256"],
                "scope": meta["scope"],
                "external_model_allowed": meta["external_model_allowed"],
            }
    lab.require(number > 0, f"No eligible passage in {name}")


def iter_chunks(clean: Path):
    """Read only eligible canonical files after validating the supplied manifest."""
    for name, meta, text, rows, _ in lab.read_inputs(clean.resolve()):
        yield from document_chunks(name, meta, text, rows)


def write_jsonl(clean: Path, stream):
    """Stream validated records and return aggregate counts without printing text."""
    files, ids, words = set(), set(), 0
    for record in iter_chunks(clean):
        lab.require(record["chunk_id"] not in ids, "Duplicate chunk ID")
        ids.add(record["chunk_id"])
        files.add(record["file"])
        words += record["words"]
        stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    lab.require(ids, "No passages generated")
    return len(files), len(ids), words


def build(root: Path = ROOT):
    """Publish the complete file atomically. A failed run never publishes partial data."""
    data = root / "data"
    index = data / "index"
    if data.is_symlink() or index.is_symlink() or index.resolve() != root.resolve() / "data" / "index":
        raise ValueError("Expected a local data/index directory inside this project")
    index.mkdir(parents=True, exist_ok=True)
    destination = index / "chunks.jsonl"
    output = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=index, delete=False)
    temp = Path(output.name)
    try:
        with output:
            totals = write_jsonl(data / "clean", output)
        temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)
    return totals


if __name__ == "__main__":
    try:
        files, chunks, words = build()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise SystemExit(f"Build failed. Do not use an older chunks.jsonl. {exc}") from None
    print(f"PASS | {files} files | {chunks} chunks | {words:,} words | data/index/chunks.jsonl")
