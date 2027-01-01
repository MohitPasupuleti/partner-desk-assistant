"""Offline retrieval diagnostic. python -I -S -B tools/multi_query_bm25.py --csv"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.rrf import fuse_many
from tools import bm25_experiment as exp

METHODS = ("bm25", "expanded", "filtered", "multi_rrf")
DEPTH = 10
K = 60


def rank(engine, number, question):
    key = exp.retrieve.normalize_id(number)
    group, link = engine.links.get(key, (None, None))
    if not group or link not in {"REGISTER_FITS", "REGISTER_DIFFERS"}:
        raise ValueError("Unresolved agreement. Check mapping before evaluation.")
    queries = (question, exp.expand(question), exp.filter_query(question))
    unique, rankings = {}, []
    for text in queries:
        # Identical token sequences must not give the same search an extra vote.
        terms = tuple(exp.tokenize(text))
        if terms not in unique:
            result = engine.retrieve("retrieval-probe", key, text, top_k=DEPTH)
            if (result["agreement_id"] != key or result["qid"] != "retrieval-probe"
                    or result["warnings"] != ([link] if link == "REGISTER_DIFFERS" else [])):
                raise ValueError("Unexpected ID or warning")
            unique[terms] = result
        rankings.append(unique[terms]["passages"][:3])
    combined = fuse_many(unique.values(), group=group, filename=engine.files[group], k=K, top_k=3)
    return [*rankings, combined["passages"]]


def compare(engine, rows):
    scores = []
    for row in rows:
        if row["expect"] == "decline":
            continue
        lists = rank(engine, row["agreement_id"], row["question"])
        scores.append([exp.first_match(hits, row["file"], row["evidence"]) for hits in lists])
    if not scores:
        raise ValueError("No answerable questions")
    for i, name in enumerate(METHODS):
        for k in (1, 3):
            before = [0 < ranks[0] <= k for ranks in scores]
            after = [0 < ranks[i] <= k for ranks in scores]
            yield dict(golden_commit="8d5da9c", method=name, k=k, hits=sum(after),
                       answerable=len(scores), hit_pct=round(100 * sum(after)/len(scores), 2),
                       gained_vs_bm25=sum(y and not x for x, y in zip(before, after)),
                       lost_vs_bm25=sum(x and not y for x, y in zip(before, after)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", action="store_true")
    args = parser.parse_args()
    raw = (ROOT / "golden/golden_set.jsonl").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != exp.KEY_DIGEST:
        sys.exit("Unexpected golden set. Validate its mapping before evaluating.")
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    results = list(compare(exp.retrieve.Retriever(ROOT), rows))
    print(f"Retrieval only | {len(rows)} total | {results[0]['answerable']} answerable | depth {DEPTH} | RRF k {K}")
    for s in results:
        print(f"{s['method']:10} Hit@{s['k']} {s['hits']}/{s['answerable']} ({s['hit_pct']:.2f}%) "
              f"gained {s['gained_vs_bm25']} lost {s['lost_vs_bm25']}")
    if args.csv:
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(results[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
        out = ROOT / "results/multi_query_bm25.csv"
        if out.exists() and out.read_text(encoding="utf-8") != buf.getvalue():
            sys.exit("Existing results differ. Review before overwriting.")
        if not out.exists():
            with out.open("x", encoding="utf-8", newline="") as stream:
                stream.write(buf.getvalue())
        print("Verified results/multi_query_bm25.csv")


if __name__ == "__main__":
    main()
