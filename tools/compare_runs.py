"""Show which golden questions one change fixed and which it broke (R5, evidence for decision 7).

    python tools/compare_runs.py thin thin_hybrid

The outcomes come from the client's own scorer. This script gives numbers only: keep or revert is your decision.
"""
import argparse
import contextlib
import io
import re
import sys
from math import comb
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "client"))
import accept  # noqa: E402  the client's scorer, used as it is

GOOD = ("right clause", "correct decline")
LINE = re.compile(r"^(\S+)\s+(?:answer|decline)\s+(?:answer|decline)\s+"
                  r"(right clause|wrong clause|wrongly declined|correct decline|false clause)", re.M)


def outcomes(key, pred):
    """Read each question's outcome from what `accept.py score` prints."""
    with contextlib.redirect_stdout(io.StringIO()) as printed:
        accept.cmd_score(SimpleNamespace(key=str(key), pred=str(pred), out=None))
    return dict(LINE.findall(printed.getvalue()))


def changes(before, after):
    fixed = [q for q in before if before[q] not in GOOD and after[q] in GOOD]
    broken = [q for q in before if before[q] in GOOD and after[q] not in GOOD]
    return fixed, broken


def luck(fixed, broken):
    """Two-sided sign test: the chance of a split at least this uneven if the change did nothing."""
    n = fixed + broken
    return min(1, 2 * sum(comb(n, k) for k in range(min(fixed, broken) + 1)) / 2 ** n)


def main():
    parser = argparse.ArgumentParser(description="Compare two systems on the golden set.")
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--key", default="golden/golden_set.jsonl")
    args = parser.parse_args()
    before, after = (outcomes(args.key, ROOT / "results/golden" / f"{s}.jsonl") for s in (args.before, args.after))
    clause = {r["qid"] for r in accept.read_jsonl(args.key) if r["expect"] == "answer"}
    for title, group in (("Questions with a clause", clause), ("Questions without a clause", before.keys() - clause)):
        fixed, broken = changes({q: o for q, o in before.items() if q in group}, after)
        print(f"\n{title} ({len(group)}): {len(fixed)} fixed, {len(broken)} broken. "
              f"Chance of a split this uneven by luck: {luck(len(fixed), len(broken)):.0%}")
        for word, qids in (("fixed ", fixed), ("broken", broken)):
            for q in qids:
                print(f"  {word}  {q}: {before[q]} -> {after[q]}")


if __name__ == "__main__":
    main()
