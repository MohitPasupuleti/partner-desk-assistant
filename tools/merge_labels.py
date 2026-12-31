"""Join two label sheets into golden/golden_set.jsonl (requirement R4).

    python tools/merge_labels.py golden/labels_1.csv golden/labels_2.csv --settled golden/settled.csv

Both sheets start as copies of golden/questions.csv, and each labeller fills one alone. Wherever the two differ,
this script lists the question and writes nothing until golden/settled.csv holds the row you agreed on.
Join several clauses in one evidence cell with ||.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "client"))
import accept  # noqa: E402  the client's scorer, used as it is


def read_sheet(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = [{k: (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]
    except UnicodeDecodeError:
        accept.stop(f"{path}: save it as CSV UTF-8.")
    sheet = {r["qid"]: {**r, "label": r["label"].lower()} for r in rows if r.get("qid")}
    if len(sheet) != sum(bool(r.get("qid")) for r in rows):
        accept.stop(f"{path}: a qid is used twice.")
    return sheet


def clauses(row):
    return [c.strip() for c in row["evidence"].split("||") if c.strip()]


def same_clause(a, b):
    """True when the two rows quote a shared run of eight words, the overlap the client's scorer asks for."""
    a, b = ([accept.toks(c) for c in clauses(r)] for r in (a, b))
    return any(g in accept.runs(y, k) for x in a for y in b if (k := min(8, len(x), len(y))) for g in accept.runs(x, k))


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
    rows, still_open = [], []
    for qid, a in one.items():
        b = two[qid]
        if any(a[k] != b[k] for k in ("agreement_id", "question")):
            accept.stop(f"{qid}: the question or agreement_id differs between the sheets.")
        reason, final = difference(a, b), settled.get(qid, a)
        if any(r["label"] not in ("answer", "decline") for r in (a, b, final)):
            accept.stop(f"{qid}: every label must be answer or decline.")
        if reason and qid not in settled:
            still_open.append((qid, reason))
        answer = final["label"] == "answer"
        rows.append(dict(qid=qid, agreement_id=a["agreement_id"], question=a["question"], labeller_1=a["label"],
                         labeller_2=b["label"], expect=final["label"], file=final["file"] if answer else "",
                         evidence=clauses(final) if answer else []))
    return rows, still_open


def main(argv=None):
    parser = argparse.ArgumentParser(description="Join two label sheets into the golden set.")
    parser.add_argument("sheets", nargs=2)
    parser.add_argument("--settled")
    parser.add_argument("--out", default="golden/golden_set.jsonl")
    args = parser.parse_args(argv)
    rows, still_open = merge(*map(read_sheet, args.sheets), read_sheet(args.settled) if args.settled else {})
    for qid, reason in still_open:
        print(f"SETTLE  {qid}: {reason}")
    if still_open:
        print(f"\n{len(still_open)} to settle. Nothing was written.")
        return 1
    Path(args.out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"Wrote {len(rows)} questions to {args.out}. Next: python tools/check_golden.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
