"""Build a local inverted index for ClauseCheck. Run: python src/index.py

The index contains private vocabulary. Keep data/index/ out of Git.
Python 3.10+, no additional packages. The same tokenizer runs on both sides.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
from itertools import zip_longest
import json
import math
from pathlib import Path
import tempfile

if __package__:
    from . import bm25_tokenizer as lexer, chunking
else:
    import bm25_tokenizer as lexer
    import chunking

ROOT = Path(__file__).resolve().parents[1]
VERSION = "hybrid300-bm25-v1"
K1, B = 1.2, 0.75


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def index_dir(root):
    folder = Path(root).resolve() / "data" / "index"
    if folder.resolve() != folder or not folder.is_dir():
        raise ValueError("Run src/chunking.py first, using local data/index/")
    return folder


def build_index(records):
    """Assign each passage a row number and record (row, frequency) per term."""
    ids, lengths, groups = [], [], []
    seen = set()
    postings = defaultdict(list)
    for row, record in enumerate(records):
        if (record["scope"] != "LOCAL_ONLY"
                or record["external_model_allowed"] is not False
                or record["method"] != "hybrid300"
                or record["restrictions"]["status"] != "INCLUDE_WITH_RESTRICTIONS"):
            raise ValueError(f"Invalid eligibility or scope at row {row + 1}")
        key, group = record["chunk_id"], record["agreement_group"]
        if not key or not group or key in seen:
            raise ValueError(f"Invalid or duplicate chunk identity at row {row + 1}")
        seen.add(key)
        terms = lexer.tokenize(record["text"])
        if not terms:
            raise ValueError(f"No searchable tokens at row {row + 1}")
        ids.append(key)
        lengths.append(len(terms))
        groups.append(group)
        for term, frequency in Counter(terms).items():
            postings[term].append([row, frequency])
    if not ids:
        raise ValueError("Cannot index an empty corpus")
    return {
        "version": VERSION, "tokenizer": lexer.TOKENIZER_VERSION,
        "k1": K1, "b": B, "chunk_ids": ids, "groups": groups,
        "lengths": lengths, "avgdl": sum(lengths) / len(ids),
        "postings": dict(postings),
    }


def score(index, question, *, agreement_group):
    """Return {chunk_id: score} for positive lexical matches in ONE resolved group.

    Length and document frequency use the whole corpus, so tiny groups still
    get useful statistics. Agreement identity must be resolved before scoring.
    """
    if not isinstance(agreement_group, str) or not agreement_group.strip():
        raise ValueError("A resolved agreement group is required")
    scores = defaultdict(float)
    n = len(index["chunk_ids"])
    k1, b = index["k1"], index["b"]
    for term, qtf in Counter(lexer.tokenize(question)).items():
        hits = index["postings"].get(term, ())
        if not hits:
            continue
        # Positive IDF as in Lucene. Use the conventional (k1+1) BM25 scale.
        df = len(hits)
        idf = math.log1p((n - df + 0.5) / (df + 0.5))
        for row, tf in hits:
            if index["groups"][row] != agreement_group:
                continue
            length_ratio = index["lengths"][row] / index["avgdl"]
            penalty = k1 * (1 - b + b * length_ratio)
            weight = tf * (k1 + 1) / (tf + penalty)
            scores[index["chunk_ids"][row]] += qtf * idf * weight
    return dict(scores)


def fingerprint(root):
    """Detect changes to the chunks, tokenizer, permissions and clean source files."""
    clean = Path(root) / "data" / "clean"
    files = [index_dir(root) / "chunks.jsonl", clean / "indexing_manifest.csv",
             clean / "metadata.jsonl", clean / "source_mapping.jsonl",
             Path(lexer.__file__), *sorted((clean / "contracts").glob("doc_*.txt"))]
    if any(p.is_symlink() for p in files):
        raise ValueError("Expected local input files")
    return digest(encode([[p.name, digest(p.read_bytes())] for p in files]))


def verified_records(root):
    """Reject partial, stale, edited or incorrectly mapped chunks before indexing."""
    source = chunking.iter_chunks(Path(root) / "data" / "clean")
    path = index_dir(root) / "chunks.jsonl"
    with path.open(encoding="utf-8") as stream:
        for i, (line, expected) in enumerate(zip_longest(stream, source), 1):
            if line is None or expected is None:
                raise ValueError("Chunk count changed. Run src/chunking.py first")
            record = json.loads(line)
            if encode(record) != encode(expected):
                raise ValueError(f"Chunk {i} changed. Run src/chunking.py first")
            yield record


def prepare(root=ROOT):
    before = fingerprint(root)
    index = build_index(verified_records(root))
    if before != fingerprint(root):
        raise ValueError("Inputs changed during indexing. Rebuild the chunks")
    index["inputs"] = before
    return index


def serialize(index):
    return encode({"index": index, "checksum": digest(encode(index))}) + b"\n"


def deserialize(raw, expected_inputs):
    wrapper = json.loads(raw)
    index = wrapper["index"]
    if digest(encode(index)) != wrapper["checksum"]:
        raise ValueError("Index checksum mismatch")
    if (index["version"] != VERSION or index["tokenizer"] != lexer.TOKENIZER_VERSION
            or (index["k1"], index["b"]) != (K1, B)
            or index["inputs"] != expected_inputs):
        raise ValueError("Stale index. Rebuild chunks and index before searching")
    return index


def load_index(root=ROOT):
    path = index_dir(root) / "bm25.json"
    if path.is_symlink():
        raise ValueError("Expected a local index file")
    return deserialize(path.read_bytes(), fingerprint(root))


def build(root=ROOT):
    """Replace the old index only after the new index passes a read-back check."""
    index = prepare(root)
    folder = index_dir(root)
    stream = tempfile.NamedTemporaryFile(dir=folder, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(serialize(index))
        deserialize(temp.read_bytes(), fingerprint(root))
        temp.replace(folder / "bm25.json")
    finally:
        temp.unlink(missing_ok=True)
    return index


if __name__ == "__main__":
    try:
        index = build()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise SystemExit(f"Build failed. Do not reuse stale results. {exc}") from None
    print(f"PASS | {len(set(index['groups']))} groups | {len(index['chunk_ids'])} chunks"
          f" | {sum(index['lengths']):,} tokens | {len(index['postings']):,} unique terms"
          f" | avgdl {index['avgdl']:.2f} | data/index/bm25.json")
