"""Run from the project root: python tools/export_retrieval_masking.py

Step 4E development probes only. This writes aggregate counts, never evidence.
Use the same local corpus, .venv and English model as test_retrieval_masking.py.
"""
from collections import Counter
import csv
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from unittest.mock import patch

ROOT = Path.cwd()
if not (ROOT / "tests/test_retrieval_masking.py").is_file():
    raise SystemExit("Run from the project root with tests/test_retrieval_masking.py present.")
sys.path.insert(0, str(ROOT / "tests"))
import test_retrieval_masking as experiment

FILENAME = "retrieval_masking_comparison.csv"
TAGS = ("PERSON", "PHONE", "EMAIL", "PAYMENT_REF", "BANK_ACCOUNT", "BANK_CODE")


def aggregate(stats, topics, tags, found, losses):
    """Use fixed labels only. One observation per chunk for masking counts."""
    rows = []
    for topic in (*experiment.QUERIES, "all"):
        counts = stats if topic == "all" else topics[topic]
        for outcome in ("retrieved", "needs_review", "no_match"):
            rows.append(("requests", topic, outcome, counts[outcome]))
        rows.append(("passages", topic, "appearances", counts["passages"]))

    for metric in ("requests", "warnings", "files", "changed_appearances", "distinct", "changed_distinct"):
        rows.append(("summary", "all", metric, stats[metric]))
    rows.append(("summary", "all", "unchanged_distinct", stats["distinct"] - stats["changed_distinct"]))
    for tag in TAGS:
        rows.append(("redactions", "distinct_passages", tag, tags[tag]))
    # Avoid publishing an arbitrary label that appeared in the source text.
    rows.append(("redactions", "distinct_passages", "other",
                 sum(n for tag, n in tags.items() if tag not in TAGS)))
    rows.append(("redactions", "distinct_passages", "total", sum(tags.values())))

    lost = Counter()
    for (_, marker), count in losses.items():
        lost[marker] += count
    for marker in (*experiment.MARKERS, "all"):
        checked = sum(found.values()) if marker == "all" else found[marker]
        missing = sum(lost.values()) if marker == "all" else lost[marker]
        rows.extend([("markers", marker, "checked", checked),
                     ("markers", marker, "preserved", checked - missing),
                     ("markers", marker, "lost", missing)])
    rows.append(("markers", "all", "new_losses", sum((losses - experiment.KNOWN).values())))
    rows.append(("summary", "all", "distinct_passages_with_loss", len({cid for cid, _ in losses})))
    return rows


def export(destination):
    from src.mask import mask_text

    with patch.object(experiment.llm_log, "logged_call", side_effect=RuntimeError("Model call blocked")) as log, \
         patch("socket.socket.connect", side_effect=RuntimeError("Network blocked")) as network:
        engine = experiment.Retriever(ROOT)
        stats, topics, tags, found, losses = experiment.run_experiment(engine, mask_text)
    if log.called or network.called:
        raise RuntimeError("Nonlocal operation attempted")
    if not stats["distinct"] or stats["requests"] != len(engine.links) * len(experiment.QUERIES):
        raise RuntimeError("Incomplete local run")
    rows = aggregate(stats, topics, tags, found, losses)
    if any(type(row[-1]) is not int or row[-1] < 0 for row in rows):
        raise ValueError("Invalid aggregate count")
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(mode="w", newline="", encoding="utf-8",
                             dir=destination.parent, delete=False)
    try:
        with tmp:
            writer = csv.writer(tmp, lineterminator="\n")
            writer.writerow(("category", "scope", "metric", "count"))
            writer.writerows(rows)
        Path(tmp.name).replace(destination)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    print(f"Saved {destination.name} | {stats['requests']} requests | "
          f"{stats['distinct']} distinct passages | {sum(losses.values())} marker losses | "
          f"{sum((losses - experiment.KNOWN).values())} new")


if __name__ == "__main__":
    try:
        export(ROOT / "results" / FILENAME)
    except Exception as exc:
        raise SystemExit(f"Export failed ({type(exc).__name__}). Check the .venv, output folder "
                         "and python tests/test_retrieval_masking.py.") from None
