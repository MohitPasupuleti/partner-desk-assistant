"""Join two label sheets into golden/golden_set.jsonl (requirement R4).

    python tools/merge_labels.py golden/labels_1.csv golden/labels_2.csv --settled golden/settled.csv

Both sheets come from tools/prepare_labels.py, and each labeller fills one alone. Wherever the two differ,
this script lists the question and writes nothing until golden/settled.csv holds the row you agreed on.
It also waits while an agreement number is still open in golden/mapping_review.csv, unless --skip-held leaves those out.
Join several clauses in one evidence cell with ||. An older golden set moves to golden_set.old.jsonl first.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "client"))
import accept  # noqa: E402  the client's scorer, used as it is
from prepare_labels import load_questions  # noqa: E402

MIN_EVIDENCE = 8        # our own rule for the label sheets. The client accepts quotes from five words
COLUMNS = ("qid", "agreement_id", "question", "label", "file", "evidence")


def read_sheet(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            raw = [r for r in csv.DictReader(f) if any(r.values())]     # Excel can leave empty rows at the end
    except UnicodeDecodeError:
        accept.stop(f"{path}: save it as CSV UTF-8.")
    for n, r in enumerate(raw, 1):
        # A cell beyond the last column means an unquoted comma has cut the evidence short.
        if None in r or not (r.get("qid") or "").strip() or any(c not in r for c in COLUMNS):
            accept.stop(f"{path}: question row {n} has no qid, or its columns are not {', '.join(COLUMNS)}.")
    rows = [{k: (v or "").strip() for k, v in r.items()} for r in raw]
    sheet = {r["qid"]: {**r, "label": r["label"].lower()} for r in rows}
    if len(sheet) != len(rows):
        accept.stop(f"{path}: a qid is used twice.")
    return sheet


def clauses(row):
    return [c.strip() for c in row["evidence"].split("||") if c.strip()]


def label_problem(row):
    """Say what is wrong with one filled-in row, or return "" when it follows the rules of the sheet."""
    if row["label"] not in ("answer", "decline"):
        return "every label must be answer or decline"
    if row["label"] == "decline":
        return "a decline must have an empty file and no evidence" if row["file"] or row["evidence"] else ""
    if not re.fullmatch(r"doc_\d+\.txt", accept.base(row["file"])):
        return "an answer needs a file name such as doc_1234.txt"
    if any(len(accept.toks(c)) < MIN_EVIDENCE for c in row["evidence"].split("||")):
        return f"every piece of evidence needs at least {MIN_EVIDENCE} words, with || only between two pieces"
    return ""


def same_clause(a, b):
    # A shared sentence opening can hide a different deadline. Compare all the words.
    def excerpts(row):
        return sorted(accept.toks(c) for c in clauses(row))

    return excerpts(a) == excerpts(b)


def difference(a, b):
    if a["label"] != b["label"]:
        return f"labeller 1 says {a['label']}, labeller 2 says {b['label']}"
    if a["label"] == "answer" and a["file"] != b["file"]:
        return f"different files: {a['file']} and {b['file']}"
    if a["label"] == "answer" and not same_clause(a, b):
        return "different clauses"


def merge(one, two, settled):
    """Return the golden rows, and the (qid, reason) pairs that still need settling."""
    if one.keys() != two.keys():
        accept.stop(f"The sheets hold different questions: {', '.join(sorted(one.keys() ^ two.keys()))}.")
    if settled.keys() - one.keys():
        accept.stop(f"settled: no such question: {', '.join(sorted(settled.keys() - one.keys()))}.")
    rows, still_open = [], []
    for qid, a in one.items():
        b = two[qid]
        if any(a[k] != b[k] for k in ("agreement_id", "question")):
            accept.stop(f"{qid}: the question or agreement_id differs between the sheets.")
        final = settled.get(qid, a)
        if any(a[k] != final[k] for k in ("agreement_id", "question")):
            accept.stop(f"{qid}: the settled row is about another question or agreement_id.")
        for who, r in (("labeller 1", a), ("labeller 2", b), ("settled", final)):
            if label_problem(r):
                accept.stop(f"{qid}, {who}: {label_problem(r)}.")
        reason = difference(a, b)
        if qid in settled and not reason:
            accept.stop(f"{qid}: the labellers already agree, so take it out of the settled file.")
        if reason and qid not in settled:
            still_open.append((qid, reason))
        answer = final["label"] == "answer"
        rows.append(dict(qid=qid, agreement_id=a["agreement_id"], question=a["question"], labeller_1=a["label"],
                         labeller_2=b["label"], expect=final["label"], file=final["file"] if answer else "",
                         evidence=clauses(final) if answer else []))
    return rows, still_open


def check_draft(path, sheet, questions):
    """Stop when a row no longer matches the draft. A number reviewed after the sheets were made is filled in here."""
    for qid, r in sheet.items():
        q = questions.get(qid)
        if not q or r["question"] != q["question"].strip() or r["agreement_id"] not in ("", q["agreement_id"]):
            accept.stop(f"{path}: the qid, question or agreement_id of {qid} is not the one in the draft. "
                        "A reviewed number belongs in golden/mapping_review.csv.")
        r["agreement_id"] = q["agreement_id"]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Join two label sheets into the golden set.")
    parser.add_argument("sheets", nargs=2)
    parser.add_argument("--settled")
    parser.add_argument("--skip-held", action="store_true", help="leave out questions whose agreement number is still open")
    parser.add_argument("--out", default="golden/golden_set.jsonl")
    args = parser.parse_args(argv)
    out, inputs = Path(args.out), [Path(p) for p in (*args.sheets, args.settled) if p]
    for path in inputs:
        if not path.exists() or path.resolve() == out.resolve():
            accept.stop(f"{path} is missing, or is also the --out file. Nothing was changed.")
    if out.exists():        # a merge that stops must not leave the last golden set looking current
        out.replace(out.with_suffix(".old.jsonl"))
    if Path(args.sheets[0]).resolve() == Path(args.sheets[1]).resolve():
        accept.stop("both sheets are the same file. Each labeller needs their own.")
    questions, held, _ = load_questions()
    questions = {q["qid"]: q for q in questions}
    one, two = map(read_sheet, args.sheets)
    settled = read_sheet(args.settled) if args.settled else {}
    for path, sheet in (*zip(args.sheets, (one, two)), (args.settled, settled)):
        check_draft(path, sheet, questions)
    if missing := questions.keys() - (one.keys() & two.keys()):
        accept.stop(f"Missing from a sheet: {', '.join(sorted(missing))}.")
    if args.skip_held and held:
        for qid in held:
            for sheet in (one, two, settled):
                sheet.pop(qid, None)
        print(f"LEFT OUT  agreement number still open: {', '.join(sorted(held))}")
        held = {}
    rows, still_open = merge(one, two, settled)
    for qid, reason in held.items():
        print(f"REVIEW  {qid}: {reason}")
    for qid, reason in still_open:
        print(f"SETTLE  {qid}: {reason}")
    if held or still_open:
        print(f"\n{len(held)} agreement numbers to review, {len(still_open)} labels to settle. Nothing was written.")
        return 1
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"Wrote {len(rows)} questions to {args.out}. Next: python tools/check_golden.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
