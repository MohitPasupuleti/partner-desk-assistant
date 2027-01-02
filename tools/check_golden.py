#!/usr/bin/env python3
"""Check the golden set before anyone scores against it.

    python tools/check_golden.py --file golden/golden_set.jsonl

The client's scorer trusts our answer key. If a clause in the key is paraphrased, or names the wrong file,
a right answer is marked wrong and nothing warns us. This script finds those mistakes first.
It also checks that each clause comes from the approved copy of the agreement the question is about.

FIX   must be corrected. The script exits with 1.
LOOK  may be fine, but a person should read it again.

It uses the client's own word matching from client/accept.py. It calls no model and sends nothing anywhere.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "client"))
import accept  # noqa: E402  the client's scorer, used as it is
from prepare_labels import digest, excluded, load_questions  # noqa: E402

CLEAN = ROOT / "data/clean"
MIN_QUESTIONS, MIN_AGREEMENTS, MIN_DECLINES = 24, 10, 8     # requirement R4
LABELS = ("answer", "decline")


def share_found(quote, file, salt, index):
    """Share of the quote's five-word runs that are in the file: 1.0 means copied exactly."""
    grams = accept.runs(accept.toks(quote), 5)
    return sum(accept.h(salt, g) in index[file] for g in grams) / len(grams)


def check_row(row, salt, index):
    """Check one question. Returns two lists of messages: what to fix, and what to look at again."""
    fix, look = [], []
    for field in ("qid", "agreement_id", "question"):
        if not row.get(field):
            fix.append(f"{field} is missing")
    for field in ("labeller_1", "labeller_2", "expect"):
        if row.get(field) not in LABELS:
            fix.append(f"{field} must be answer or decline")
    if row.get("labeller_1") in LABELS and row["labeller_1"] == row.get("labeller_2") != row.get("expect"):
        look.append("both labellers agreed, but the final label is different")

    file, evidence = accept.base(row.get("file") or ""), row.get("evidence") or []
    if row.get("expect") == "decline":
        if file or evidence:
            fix.append("a decline must have an empty file and no evidence")
        return fix, look
    if not file:
        fix.append("an answer needs the file name")
    elif file not in index:
        fix.append(f"{file} is not a file of the pack")
    if not evidence:
        fix.append("an answer needs evidence, copied from the agreement")
    if not isinstance(evidence, list) or not all(isinstance(q, str) for q in evidence):
        fix.append("evidence must be a list of quotes")
    if fix:
        return fix, look

    for n, quote in enumerate(evidence, 1):
        if len(accept.toks(quote)) < accept.MIN_WORDS:
            fix.append(f"evidence {n} is too short (at least {accept.MIN_WORDS} words)")
            continue
        found = share_found(quote, file, salt, index)
        others = ", ".join(f for f in index if f != file and share_found(quote, f, salt, index) == 1)
        if found < accept.QUOTE_MATCH:
            fix.append(f"evidence {n} is not in {file} ({found:.0%} found)" + (f". It is in {others}" if others else ""))
            continue
        if found < 1:
            look.append(f"evidence {n} is only {found:.0%} in {file}: copy it again")
        if others:
            look.append(f"evidence {n} is also in {others}. The key accepts only {file}")
    return fix, look


def check_mapping(row, questions, held, inventory):
    """Check that the agreement number is settled and the file is the approved one for this question."""
    qid = row.get("qid")
    if qid not in questions:
        return ["it is not one of the draft questions in golden/questions.csv"]
    if qid in held:
        return [f"the agreement number is still on hold: {held[qid]}"]
    fix, source = [], questions[qid]["source_file"]
    if (row.get("question") or "").strip() != questions[qid]["question"].strip():
        fix.append("the question wording differs from golden/questions.csv")
    if row.get("agreement_id") != questions[qid]["agreement_id"]:
        fix.append(f"the agreement number is not the one for {source}")
    file = accept.base(row.get("file") or "")
    if row.get("expect") == "answer" and file and file != source:
        fix.append(excluded(file, inventory) or f"the question is about {source}, not {file}")
    return fix


def read_clean(file, inventory):
    """Return the lines of one clean agreement and their rows in source_mapping.jsonl."""
    path = CLEAN / "contracts" / file
    lines, places = [], []
    if path.exists() and (CLEAN / "source_mapping.jsonl").exists() and digest(path) == inventory[file]["clean_sha256"]:
        lines = path.read_bytes().decode("utf-8").split("\n")
        with open(CLEAN / "source_mapping.jsonl", encoding="utf-8") as f:
            places = [place for place in map(json.loads, f) if place["file"] == file]
    if not lines or len(lines) != len(places):
        accept.stop(f"the clean copy of {file} or its line map is missing or out of date. Run python src/build_corpus.py.")
    return lines, places


def check_passage(quote, lines, places):
    """Find the quote in the clean agreement and read what the data audit noted on those lines."""
    words = [(word, n) for n, line in enumerate(lines) for word in accept.toks(line)]
    want = accept.toks(quote)
    starts = [i for i, run in enumerate(accept.runs([word for word, _ in words], len(want))) if run == want]
    # Every place the quote occurs, as the rows of the line map from its first line to its last.
    spans = [places[words[i][1]:words[i + len(want) - 1][1] + 1] for i in starts]
    if not spans:
        return ["is not word for word in the clean copy. Copy it from data/clean/contracts, and if a page header "
                "or a hyphen at a line end cuts the clause, quote the parts on each side with ||"], []
    spans = [span for span in spans if len({place["instrument"] for place in span}) == 1]
    if not spans:
        return ["runs across two papers in the same file. Quote each paper on its own"], []
    # A blanked instruction leaves a gap. The words on either side are separate quotes.
    spans = [span for span in spans if not any("INSTRUCTION_LIKE_TEXT" in p["flags"].split() for p in span)]
    if not spans:
        return ["touches or crosses an instruction. Quote the parts on either side separately"], []
    look = []
    # Some flagged lines also hold contract wording, so a person decides.
    flagged = sorted({place["line"] for span in spans for place in span
                      if "NOT_CONTRACT_TEXT" in place["flags"].split()})
    if flagged:
        look.append(f"touches text marked as not part of the contract, line {', '.join(map(str, flagged))}")
    if len({place["instrument"] for place in places}) > 1:
        papers = sorted({place["instrument"] for span in spans for place in span})
        look.append(f"is in the paper \"{' and '.join(papers)}\", and this file holds more than one. Check that it is the right one")
    return [], look


def check_set(rows):
    """Check the whole set against the minimums of R4, and for repeats. Returns what to fix."""
    fix = []
    agreements = {r.get("agreement_id") for r in rows}
    declines = sum(r.get("expect") == "decline" for r in rows)
    for have, need, what in ((len(rows), MIN_QUESTIONS, "questions"), (len(agreements), MIN_AGREEMENTS, "agreements"),
                             (declines, MIN_DECLINES, "declines")):
        if have < need:
            fix.append(f"{have} {what}, at least {need} needed")
    qids, questions = set(), {}
    for r in rows:
        qid, words = r.get("qid"), " ".join(accept.toks(r.get("question") or ""))
        if qid in qids:
            fix.append(f"qid {qid} is used twice")
        if words and words in questions:
            fix.append(f"{qid} asks the same question as {questions[words]}")
        qids.add(qid)
        questions.setdefault(words, qid)
    return fix


def main(argv=None):
    """Read the file, print every message, and return 0 when nothing must be fixed, otherwise 1."""
    parser = argparse.ArgumentParser(description="Check the golden set before scoring against it.")
    parser.add_argument("--file", default="golden/golden_set.jsonl")
    rows = accept.read_jsonl(parser.parse_args(argv).file)
    key, index = accept.load_key()
    questions, held, inventory = load_questions()
    questions = {q["qid"]: q for q in questions}

    fixes = [("SET", m) for m in check_set(rows)]
    absent = questions.keys() - {row.get("qid") for row in rows}
    missing = absent - held.keys()
    if missing:
        fixes.append(("SET", f"missing draft questions: {', '.join(sorted(missing))}"))
    looks = []
    for row in rows:
        fix, look = check_row(row, key["salt"], index)
        fix += check_mapping(row, questions, held, inventory)
        if not fix and row["expect"] == "answer":
            lines, places = read_clean(accept.base(row["file"]), inventory)
            for n, quote in enumerate(row["evidence"], 1):
                more, notes = check_passage(quote, lines, places)
                fix += [f"evidence {n} {m}" for m in more]
                look += [f"evidence {n} {m}" for m in notes]
        fixes += [(row.get("qid"), m) for m in fix]
        looks += [(row.get("qid"), m) for m in look]
    for kind, messages in (("FIX ", fixes), ("LOOK", looks)):
        for qid, message in messages:
            print(f"{kind}  {qid}: {message}")

    differ = [str(r.get("qid")) for r in rows if r.get("labeller_1") != r.get("labeller_2")]
    declines = sum(r.get("expect") == "decline" for r in rows)
    print(f"\n{len(rows)} questions, {len({r.get('agreement_id') for r in rows})} agreements, "
          f"{len(rows) - declines} answers, {declines} declines.")
    if absent & held.keys():
        print(f"Left out, agreement number still open: {', '.join(sorted(absent & held.keys()))}.")
    print(f"Labellers differed on {len(differ)}: {', '.join(differ) or 'none'}.")
    print(f"{'NOT READY' if fixes else 'READY'}: {len(fixes)} to fix, {len(looks)} to look at.")
    return 1 if fixes else 0


if __name__ == "__main__":
    raise SystemExit(main())
