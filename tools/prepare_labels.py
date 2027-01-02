"""Fill in the agreement numbers and make the two blank label sheets. Run once, after src/build_corpus.py.

    python tools/prepare_labels.py

It reads the register on your own computer and sends nothing anywhere. It never fills in a label.
golden/questions.csv is only read. Numbers we can't trust yet stay blank and go to golden/mapping_review.csv.
"""
import contextlib
import csv
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]
from inspect_logical import load_sources  # noqa: E402  Mohit's register reader
from rebuild_inspection import ZIP_PATH, digest  # noqa: E402

GOLDEN = ROOT / "golden"
INVENTORY = ROOT / "results/document_inventory.csv"
# Questions come in threes, one contract each: G01 to G03 are about doc_5288, and so on.
FILES = "5288 4861 2200 1035 3322 6836 3244 7080 9132 3147 9042 8051 3617 7140 9159 9563".split()
# Look the file up by qid, so sorting the sheet in Excel can't move a question to another contract.
SOURCES = {f"G{3 * i + n:02d}": f"doc_{number}.txt" for i, number in enumerate(FILES) for n in (1, 2, 3)}


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def fill(questions, register, disputed=(), reviewed=None):
    """Add the agreement_id to each question. Returns {qid: reason} for the questions a person must check first.

    disputed holds the files whose register reference the data audit doubts. reviewed holds {qid: agreement_id}
    from golden/mapping_review.csv.
    """
    ids, reviewed = {}, reviewed or {}
    for row in register:
        for number in re.findall(r"\d{4}", row["FILE_REF"] or ""):
            ids.setdefault(f"doc_{number}.txt", set()).add(row["AGR_ID"].strip())
    # Only the two references on register lines 10 and 18 are suspected of being swapped.
    swap_pair = {"doc_3617.txt", "doc_9159.txt"}
    unclear = {}
    for q in questions:
        file = SOURCES[q["qid"]]
        found = ids.get(file, set()) - {""}
        if q["qid"] in reviewed:
            number = reviewed[q["qid"]]
            candidates = swap_pair if file in swap_pair and swap_pair <= set(disputed) else {file}
            owners = {f for f, numbers in ids.items() if number in numbers}
            if not number or not owners or not owners <= candidates:
                unclear[q["qid"]] = "the number in mapping_review.csv is not in the register, or belongs to another file"
            else:
                q["agreement_id"] = number
        elif file in disputed:
            # One matching row is not proof. Lines 10 and 18 each match one file, and it looks like the wrong one.
            unclear[q["qid"]] = f"the register reference to {file} is disputed, see results/register_consistency.csv"
        elif len(found) != 1:
            unclear[q["qid"]] = f"{len(found)} agreement numbers in the register point to {file}"
        elif q["agreement_id"] and q["agreement_id"] not in found:
            unclear[q["qid"]] = f"questions.csv has another number than the register row for {file}"
        elif not q["agreement_id"]:
            q["agreement_id"] = next(iter(found))
    return unclear


def excluded(file, inventory):
    """Say why a file can't support an answer, or return "" when it is the approved copy."""
    row = inventory.get(file)
    if not row:
        return f"{file} is not an agreement in results/document_inventory.csv"
    if row["indexing_status"] != "INCLUDE_WITH_RESTRICTIONS" or row["canonical_file"] != file:
        return f"{file} is left out of the approved corpus, see results/indexing_manifest.csv"
    return ""


def read_review(path):
    """Read the decisions people wrote in mapping_review.csv. A blank agreement_id means still open."""
    try:
        rows = [row for row in read_rows(path) if any(row.values())] if path.exists() else []
    except UnicodeDecodeError:
        rows = [{}]
    if any(not {"qid", "source_file", "agreement_id", "basis"} <= row.keys() for row in rows):
        raise SystemExit(f"{path.name}: save it as CSV UTF-8, with the columns it was made with.")
    reviewed = {}
    for row in rows:
        qid, number = row["qid"], (row["agreement_id"] or "").strip()
        if SOURCES.get(qid) != row["source_file"] or qid in reviewed:
            raise SystemExit(f"{path.name}: {qid} is repeated, unknown or names another file.")
        if number and not (row["basis"] or "").strip():
            raise SystemExit(f"{path.name}: say in the basis column how the number for {qid} was confirmed.")
        reviewed[qid] = number
    return {qid: number for qid, number in reviewed.items() if number}


def load_questions():
    """Return the draft questions with their numbers and files, {qid: reason} for those on hold, and the inventory.

    merge_labels.py and check_golden.py call this too, so all three work from the same mapping.
    """
    questions = read_rows(GOLDEN / "questions.csv")
    if any((q.get(field) or "").strip() for q in questions for field in ("label", "file", "evidence")):
        raise SystemExit("questions.csv contains answers. Start from a blank draft so both people label independently.")
    qids = [q.get("qid") or "(blank)" for q in questions]
    wrong = {q for q in qids if qids.count(q) > 1} | set(qids) ^ SOURCES.keys()
    if wrong:
        raise SystemExit(f"questions.csv and SOURCES in prepare_labels.py must hold the same qids, once each. "
                         f"Check {', '.join(sorted(wrong))}.")
    if not INVENTORY.exists() or digest(ZIP_PATH) != json.loads(
            (ROOT / "docs/review/local_baseline.json").read_text(encoding="utf-8"))["zip_sha256"]:
        raise SystemExit("The document inventory is missing or the handover changed. Run python src/build_corpus.py.")
    inventory = {row["file"]: row for row in read_rows(INVENTORY)}
    left_out = sorted({excluded(file, inventory) for file in SOURCES.values()} - {""})
    if left_out:
        raise SystemExit("\n".join(left_out))
    disputed = {file for file, row in inventory.items() if row["register_link"] == "FILE_REFERENCE_DISPUTED"}
    with contextlib.redirect_stdout(io.StringIO()):
        register = [row for _, row in load_sources()[1]["register"]]
    held = fill(questions, register, disputed, read_review(GOLDEN / "mapping_review.csv"))
    # The file always comes from SOURCES, even if someone saved a label sheet over the draft.
    return [{**dict.fromkeys(("qid", "source_file")), **q, "source_file": SOURCES[q["qid"]]} for q in questions], held, inventory


def write_files(files):
    """Write every (path, rows) pair, or none of them. A file that already exists is never replaced."""
    made = []
    try:
        for path, rows in files:
            with open(path, "x", encoding="utf-8", newline="") as f:
                made.append(path)
                out = csv.DictWriter(f, rows[0])
                out.writeheader()
                out.writerows(rows)
    except BaseException:
        for path in made:
            path.unlink()
        raise


def main():
    sheets = [GOLDEN / "labels_1.csv", GOLDEN / "labels_2.csv"]
    if any(p.exists() for p in sheets):
        raise SystemExit("A label sheet already exists, so nothing was changed.")
    questions, held, _ = load_questions()
    files = [(path, questions) for path in sheets]
    review = GOLDEN / "mapping_review.csv"
    if held and not review.exists():
        files.append((review, [dict(qid=qid, source_file=SOURCES[qid], reason=reason, agreement_id="", basis="")
                               for qid, reason in held.items()]))
    write_files(files)
    print(f"Agreement numbers filled in: {len(questions) - len(held)} of {len(questions)}.")
    print("Check these by hand, in golden/mapping_review.csv:" if held else "No agreement number needs a check.")
    for qid, reason in held.items():
        print(f"  {qid}: {reason}")
    print("Made golden/labels_1.csv and golden/labels_2.csv. Every label is still blank.")


if __name__ == "__main__":
    main()
