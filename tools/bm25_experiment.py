"""Retrieval-only experiments on Kunal's 8d5da9c golden set.

Run tests/test_golden_mapping.py first. Then run:
    python -I -S -B tools/bm25_experiment.py --csv
    python -I -S -B tools/bm25_experiment.py --stopwords --csv

Hit@k = share of 27 answerable questions with at least one matching passage
in the first k results. Use the client's file and evidence-span match before
any evidence gates. This metric is not the final answer or refusal score.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import accept
from src import retrieve
from src.bm25_tokenizer import tokenize
from src.extractive import _FORMS

KEY_DIGEST = "e409af7b602a03ac911b8f481e556210180f48ab09c38a7ff06f78fa6eb3fbf0"
OUT = ROOT / "results/bm25_word_forms.csv"


# Query only. Keep negations, modal verbs, exceptions, time and number terms.
STOPWORDS = frozenset("a an the is are was were be been being do does did please what which".split())


def filter_query(question):
    """Remove only the listed tokens, preserving order and repetition."""
    tokens = tokenize(question)
    kept = [t for t in tokens if t not in STOPWORDS]
    if not kept or len(kept) == len(tokens):
        return question
    filtered = " ".join(kept)
    # The production retriever tokenizes again. Avoid changing any other terms.
    return filtered if tokenize(filtered) == kept else question


def expand(question):
    """Append each missing variant once, preserving the complete input."""
    present = set(tokenize(question))
    extra = set()
    for base, variants in _FORMS.items():
        family = {base, *variants.split()}
        if present & family:
            extra.update(family - present)
    return question + " " + " ".join(sorted(extra)) if extra else question


def candidates(engine, number, question):
    result = engine.retrieve("retrieval-probe", number, question, top_k=3)
    if (result["status"] not in ("retrieved", "no_match")
            or result["external_model_allowed"] is not False or result["scope"] != "LOCAL_ONLY"):
        raise ValueError("Invalid route or permission. Recheck the mapping.")
    return result["passages"]


def first_match(passages, file, evidence):
    """Mirror the evidence overlap in client/accept.py score, including short spans."""
    wanted = {}
    for text in evidence:
        words = accept.toks(text)
        k = min(8, len(words))
        if not k:
            raise ValueError("Empty evidence span")
        wanted.setdefault(k, set()).update(tuple(x) for x in accept.runs(words, k))
    if not wanted:
        raise ValueError("Missing evidence for answerable question")
    for passage in passages:
        if passage["file"] != accept.base(file):
            continue
        words = accept.toks(passage["text"])
        for k, targets in wanted.items():
            if any(tuple(x) in targets for x in accept.runs(words, k)):
                return passage["rank"]
    return 0


def compare(engine, rows, transform=expand):
    pairs = []
    for row in rows:
        if row["expect"] == "decline":
            continue  # No target passage. Evaluate declines separately with the client scorer.
        number, question = row["agreement_id"], row["question"]
        # Fetch both ranked lists before using the reference evidence for scoring.
        standard = candidates(engine, number, question)
        variant = candidates(engine, number, transform(question))
        pairs.append(tuple(first_match(hits, row["file"], row["evidence"])
                           for hits in (standard, variant)))
    return pairs


def summarize(pairs, label="expanded"):
    if not pairs:
        raise ValueError("No answerable questions")
    for k in (1, 3):
        before = [0 < a <= k for a, b in pairs]
        after = [0 < b <= k for a, b in pairs]
        wins = sum(y and not x for x, y in zip(before, after))
        losses = sum(x and not y for x, y in zip(before, after))
        item = dict(golden_commit="8d5da9c", k=k, answerable=len(pairs),
                   baseline_hits=sum(before), expanded_hits=sum(after),
                   gained=wins, lost=losses, baseline_pct=round(100 * sum(before) / len(pairs), 2),
                   expanded_pct=round(100 * sum(after) / len(pairs), 2),
                   delta_pp=round(100 * (wins - losses) / len(pairs), 2))
        yield {key.replace("expanded", label): value for key, value in item.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", action="store_true", help="Save aggregate results only")
    parser.add_argument("--stopwords", action="store_true", help="Filter question words instead of expanding")
    args = parser.parse_args()
    label = "filtered" if args.stopwords else "expanded"
    output = OUT.with_name("bm25_stopwords.csv") if args.stopwords else OUT
    key = ROOT / "golden/golden_set.jsonl"
    if not key.exists():
        sys.exit("Missing golden set. Sync with dev first.")
    raw = key.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != KEY_DIGEST:
        sys.exit("Golden set differs from 8d5da9c. Revalidate it before a separate comparison.")
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    pairs = compare(retrieve.Retriever(ROOT), rows, filter_query if args.stopwords else expand)
    summary = list(summarize(pairs, label))
    print(f"Retrieval only | {len(pairs)} answerable | {len(rows) - len(pairs)} declines excluded")
    for s in summary:
        print(f"Hit@{s['k']} | baseline {s['baseline_hits']}/{len(pairs)} | "
              f"{label} {s[label + '_hits']}/{len(pairs)} | gained {s['gained']} | lost {s['lost']}")
    if args.csv:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(summary[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(summary)
        data = buffer.getvalue()
        if output.exists() and output.read_text(encoding="utf-8") != data:
            sys.exit("Different report already exists. Compare before replacing it.")
        if not output.exists():
            with output.open("x", encoding="utf-8", newline="") as stream:
                stream.write(data)
        print(f"Verified results/{output.name}")


if __name__ == "__main__":
    main()
