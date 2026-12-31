"""Fill in the agreement numbers and make the two blank label sheets. Run once, after src/build_corpus.py.

    python tools/prepare_labels.py

It reads the register on your own computer and sends nothing anywhere. It never fills in a label.
"""
import contextlib
import csv
import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]
from inspect_logical import load_sources  # noqa: E402  Mohit's register reader

GOLDEN = ROOT / "golden"
# Questions come in threes, one contract each: G01 to G03 are about doc_5288, and so on.
FILES = "5288 4861 2200 1035 3322 6836 3244 7080 9132 3147 9042 8051 3617 7140 9159 9563".split()


def fill(questions, register):
    """Add the agreement_id to each question. Returns the questions with no single matching register row."""
    ids = {}
    for row in register:
        for number in re.findall(r"\d{4}", row["FILE_REF"] or ""):
            ids.setdefault(number, set()).add(row["AGR_ID"].strip())
    unclear = []
    for i, q in enumerate(questions):
        found = ids.get(FILES[i // 3], set())
        if q["agreement_id"] and q["agreement_id"] not in found or len(found) != 1 and not q["agreement_id"]:
            unclear.append(q["qid"])
        elif not q["agreement_id"]:
            q["agreement_id"] = next(iter(found))
    return unclear


def main():
    sheets = [GOLDEN / "labels_1.csv", GOLDEN / "labels_2.csv"]
    if any(p.exists() for p in sheets):
        raise SystemExit("A label sheet already exists, so nothing was changed.")
    with open(GOLDEN / "questions.csv", encoding="utf-8-sig", newline="") as f:
        questions = list(csv.DictReader(f))
    if len(questions) != 3 * len(FILES):
        raise SystemExit("questions.csv must still hold three questions per contract, in the same order.")
    with contextlib.redirect_stdout(io.StringIO()):
        register = [row for _, row in load_sources()[1]["register"]]
    unclear = fill(questions, register)
    for path in [GOLDEN / "questions.csv", *sheets]:
        with open(path, "w", encoding="utf-8", newline="") as f:
            out = csv.DictWriter(f, questions[0])
            out.writeheader()
            out.writerows(questions)
    print(f"Agreement numbers filled in: {sum(bool(q['agreement_id']) for q in questions)} of {len(questions)}.")
    print(f"Check these by hand: {', '.join(unclear) or 'none'}.")
    print("Made golden/labels_1.csv and golden/labels_2.csv. Every label is still blank.")


if __name__ == "__main__":
    main()
