"""Decision 7: how often would each rule keep a made-up change whose true quality we know?

    python tools/rule_check.py

Starts from the baseline score in results/golden/thin.json. No real change is used.
shortcut: treats questions as independent, use the real fixed and broken counts once changes exist
"""
import json
from math import comb, sqrt
from pathlib import Path

RESULT = Path(__file__).resolve().parents[1] / "results/golden/thin.json"
# name: (true chance of the right clause, true chance of a false clause, should we keep it?)
CHANGES = {"does nothing": (0.04, 0.08, False), "small gain": (0.15, 0.08, True), "good gain": (0.30, 0.08, True),
           "large gain": (0.45, 0.08, True), "good gain, but unsafe": (0.30, 0.30, False)}


def chance(k, n, p):
    return comb(n, k) * p ** k * (1 - p) ** (n - k)


def enough(k, k0, n, errors):
    """Is the rise from k0 to k right clauses larger than this many standard errors of the difference?"""
    a, b = k / n, k0 / n
    return a - b > errors * sqrt((a * (1 - a) + b * (1 - b)) / n)


def kept(right, false, base, errors, extra):
    n, m = base["with_clause"], base["without_clause"]
    gain = sum(chance(k, n, right) for k in range(n + 1) if enough(k, base["right_clause"], n, errors))
    return gain * sum(chance(k, m, false) for k in range(min(m, base["false_clause"] + extra) + 1))


if __name__ == "__main__":
    base = json.loads(RESULT.read_text(encoding="utf-8"))
    assert abs(sum(chance(k, 27, 0.3) for k in range(28)) - 1) < 1e-9 and not enough(0, 0, 27, 1)
    rules = [(e, x) for e in (1, 2) for x in (0, 1)]
    print(f"{'How often the rule keeps it':30}" + "".join(f"{f'over {e} SE, +{x} false':>20}" for e, x in rules))
    for name, (right, false, good) in CHANGES.items():
        print(f"{name + (' (keep)' if good else ' (revert)'):30}" + "".join(f"{kept(right, false, base, *r):>20.0%}" for r in rules))
