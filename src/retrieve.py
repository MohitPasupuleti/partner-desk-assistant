"""Local BM25 candidate retrieval. Run python src/retrieve.py --demo.

Use Retriever().retrieve(qid, agreement_id, question) for the local flow.
CLI output is a summary. Only the in-process API returns private passage text.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from copy import deepcopy
import csv
import io
import json
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import index as bm25
else:
    import index as bm25

ROOT = Path(__file__).resolve().parents[1]
MEMBER = "partner_desk_handover/register/agreement_register_export.csv"
DEFAULT_K = 3  # Development baseline. Compare alternatives for Decision 10.


def normalize_id(value):
    """Accept only an agreement ID, never a filename or an arbitrary substring."""
    if not isinstance(value, str):
        return ""
    match = re.fullmatch(r"AGR[-_ ]?([0-9]{4})", value.strip(), re.I | re.ASCII)
    return "AGR-" + match[1] if match else ""


def register_rows(root):
    """Read the approved register locally. Yield (ID, line, private row)."""
    source = root / "handover/partner_desk_handover.zip"
    policy = json.loads((root / "docs/review/local_baseline.json").read_bytes())
    raw = source.read_bytes()
    if bm25.digest(raw) != policy["zip_sha256"]:
        raise ValueError("Changed handover. Request a fresh data-owner review")
    with ZipFile(io.BytesIO(raw)) as archive:
        text = archive.read(MEMBER).decode("cp1252")
    stream = io.StringIO(text, newline="")
    for line_number, line in enumerate(stream, 1):
        if line.startswith("AGR_ID;"):
            break
    else:
        raise ValueError("Missing register header")
    header = next(csv.reader([line], delimiter=";"))
    rows = csv.DictReader(stream, delimiter=";", fieldnames=header, strict=True)
    if "FILE_REF" not in header:
        raise ValueError("Missing file reference field")
    for row in rows:
        value = row["AGR_ID"].strip()
        if value.startswith("***") and row["FILE_REF"] is None:
            break  # End-of-export footer
        key = normalize_id(value)
        if not key or None in row or row["FILE_REF"] is None:
            raise ValueError("Malformed register row")
        yield key, line_number + rows.line_num, row


def read_register(root):
    """Keep just ID, line and file reference."""
    for key, line, row in register_rows(root):
        ref = row["FILE_REF"].strip().lower()
        filename = ref.removesuffix(".txt") + ".txt" if ref else ""
        yield key, line, filename


def read_metadata(root):
    with (root / "data/clean/metadata.jsonl").open(encoding="utf-8-sig") as stream:
        for line in stream:
            yield json.loads(line)


def resolve_links(entries, metadata):
    """Require agreement between the register reference and the audited line map."""
    files = {}
    for item in metadata:
        for raw_line in item["register_lines"].split():
            line = int(raw_line)
            if line in files:
                raise ValueError("Ambiguous register line in metadata")
            files[line] = item

    choices = defaultdict(set)
    for key, line, filename in entries:
        item = files.get(line)
        if not item or item["file"] != filename or item["canonical_file"] != filename:
            route = (None, "unresolved_reference")
        elif item["register_link"] not in ("REGISTER_FITS", "REGISTER_DIFFERS"):
            route = (None, "disputed_reference")
        elif (item["status"] != "INCLUDE_WITH_RESTRICTIONS"
              or item["scope"] != "LOCAL_ONLY" or item["external_model_allowed"] is not False):
            route = (None, "restricted_reference")
        else:
            route = (item["agreement_group"], item["register_link"])
        choices[key].add(route)
    # Identical repeated rows collapse. Conflicting routes never choose a winner.
    return {key: next(iter(options)) if len(options) == 1 else (None, "ambiguous_reference")
            for key, options in choices.items()}


class Retriever:
    """Load a validated snapshot once. Recreate it after any approved data rebuild."""

    def __init__(self, root=ROOT):
        root = Path(root)
        self.index = bm25.load_index(root)
        self.chunks = {}
        self.files = {}
        for record in bm25.verified_records(root):
            self.chunks[record["chunk_id"]] = record
            self.files[record["agreement_group"]] = record["file"]
        if (list(self.chunks) != self.index["chunk_ids"]
                or [r["agreement_group"] for r in self.chunks.values()] != self.index["groups"]):
            raise ValueError("Index does not match chunk identities. Rebuild the index")
        metadata = read_metadata(root)
        self.links = resolve_links(read_register(root), metadata)
        if self.index["inputs"] != bm25.fingerprint(root):
            raise ValueError("Corpus changed during load. Rebuild the index")

    def retrieve(self, qid, agreement_id, question, *, top_k=DEFAULT_K):
        """Rank local evidence only. A lexical match never authorizes a final answer.

        top_k=None returns every passage of the agreement, unmatched ones last with score 0.
        """
        if top_k is not None and (type(top_k) is not int or top_k < 1):
            raise ValueError("top_k must be a positive integer or None")
        key = normalize_id(agreement_id)
        result = {"qid": qid, "agreement_id": key, "status": "needs_review",
                  "reason": None, "warnings": [], "passages": [],
                  "scope": "LOCAL_ONLY", "external_model_allowed": False}
        if not isinstance(qid, str) or not qid.strip() or not isinstance(question, str):
            raise ValueError("Supply a non-empty qid and a question string")
        group, link = self.links.get(key, (None, "unknown_agreement"))
        if group is None:
            result["reason"] = link
            return result
        if link == "REGISTER_DIFFERS":
            result["warnings"].append("REGISTER_DIFFERS")
        if not bm25.lexer.tokenize(question):
            result.update(status="no_match", reason="empty_query")
            return result
        scores = bm25.score(self.index, question, agreement_group=group)
        if top_k is None:
            scores = {cid: scores.get(cid, 0.0) for cid, chunk in self.chunks.items()
                      if chunk["agreement_group"] == group}
        ranked = sorted(scores, key=lambda cid: (-scores[cid], cid))[:top_k]
        if not ranked:
            result.update(status="no_match", reason="no_term_overlap")
            return result
        for rank, cid in enumerate(ranked, 1):
            chunk = self.chunks[cid]
            if (chunk["agreement_group"] != group or chunk["file"] != self.files[group]
                    or chunk["scope"] != "LOCAL_ONLY" or chunk["external_model_allowed"] is not False):
                raise ValueError("Candidate outside approved scope")
            result["passages"].append(dict(deepcopy(chunk), rank=rank, score=scores[cid]))
        result["status"] = "retrieved"
        return result


def summary(result):
    """Safe terminal output: omit input values, text, vocabulary and register data."""
    cols = ("rank", "chunk_id", "file", "instrument", "start_line", "end_line")
    return {"status": result["status"], "reason": result["reason"],
            "warnings": result["warnings"], "external_model_allowed": False,
            "passages": [dict({k: r[k] for k in cols}, score=round(r["score"], 4))
                         for r in result["passages"]]}


def main():
    parser = argparse.ArgumentParser(description="Local retrieval. Prints positions and scores only.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="Run the Decision 02 example")
    mode.add_argument("--stdin", action="store_true", help="Read a single JSON request from stdin")
    parser.add_argument("--top-k", type=int, default=DEFAULT_K)
    args = parser.parse_args()
    try:
        engine = Retriever()
        if args.demo:
            # Development smoke test only. Normal requests never infer IDs from text.
            keys = [key for key, (group, _) in engine.links.items()
                    if engine.files.get(group) == "doc_9042.txt"]
            if len(keys) != 1:
                raise ValueError("Demo unavailable")
            request = {"qid": "demo", "agreement_id": keys[0],
                       "question": "material breach 60 days written notice"}
        else:
            request = json.load(sys.stdin)
            if not isinstance(request, dict) or set(request) != {"qid", "agreement_id", "question"}:
                raise ValueError("Expected three input fields")
        result = engine.retrieve(**request, top_k=args.top_k)
        print(json.dumps(summary(result), indent=2))
    except (ValueError, TypeError, KeyError, OSError, BadZipFile, csv.Error) as exc:
        parser.exit(1, f"Retrieval stopped ({type(exc).__name__}). Check the request, "
                       "approved handover, chunks and index locally.\n")


if __name__ == "__main__":
    main()
