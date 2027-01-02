"""Decision 02 practice lab: compare ways to split a local agreement corpus.

Python 3.10+, standard library only. Run from your repository root:
    python -I -S -B src/chunking_experiment.py --self-test
    python -I -S -B src/chunking_experiment.py --clean data/clean
The clean folder may also be an absolute path to another checkout.
No repository imports, network, models, frozen questions or original ZIP.
Reports contain aggregate results and local positions, never agreement text.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from html import escape
from pathlib import Path

# name, algorithm, maximum words, repeated words. Change one variable at a time.
PLANS = [
    ("fixed200", "fixed", 200, 0),
    ("fixed300", "fixed", 300, 0),
    ("fixed300_50", "fixed", 300, 50),
    ("headings", "headings", None, 0),
    ("hybrid200", "hybrid", 200, 0),
    ("hybrid300", "hybrid", 300, 0),
    ("hybrid300_50", "hybrid", 300, 50),
]
# Exploratory line ranges for manual inspection, not gold answers.
PROBES = [("doc_9042.txt", 113, 117), ("doc_2200.txt", 672, 673),
          ("doc_5288.txt", 566, 567)]
HOLD_FLAGS = {"NOT_CONTRACT_TEXT", "INSTRUCTION_LIKE_TEXT"}
INCLUDE = "INCLUDE_WITH_RESTRICTIONS"
ACTIONS = {"source", "html_text", "planted_note", "filing_footer", "html_header"}


def valid_flag(flag):
    return bool(re.fullmatch(r"[A-Z0-9_]+|NO_CLAUSE_FOUND:[a-z]+(?:_[a-z]+)*", flag))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def json_lines(path):
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            yield json.loads(line)


def read_inputs(root):
    """Join by filename. Never follow an excluded row's canonical pointer."""
    with (root / "indexing_manifest.csv").open(encoding="utf-8-sig", newline="") as f:
        manifest = list(csv.DictReader(f))
    require(len({r["file"] for r in manifest}) == len(manifest), "Duplicate manifest row")
    require(all(r["status"] in {INCLUDE, "EXCLUDE"} for r in manifest), "Unknown status")
    eligible = {r["file"]: r for r in manifest if r["status"] == INCLUDE}
    require(eligible and len({r["agreement_group"] for r in eligible.values()}) == len(eligible),
            "Need one eligible file per agreement group")
    metadata = list(json_lines(root / "metadata.jsonl"))
    meta = {m["file"]: m for m in metadata}
    require(len(meta) == len(metadata) and meta.keys() == eligible.keys(), "Metadata mismatch")
    mapping = defaultdict(dict)
    for row in json_lines(root / "source_mapping.jsonl"):
        name, n = row["file"], row["line"]
        require(name in meta and type(n) is int and n > 0 and n not in mapping[name],
                "Unexpected or repeated source line")
        require(row["action"] in ACTIONS and row["instrument"].strip(), "Invalid source map")
        mapping[name][n] = row

    for name in sorted(eligible):
        r, m = eligible[name], meta[name]
        require(re.fullmatch(r"doc_[0-9]+\.txt", name) and
                name == r["canonical_file"] == m["canonical_file"] and
                m["agreement_group"] == r["agreement_group"] and m["agreement_group"] and
                m["status"] == INCLUDE and r["source_sha256"] == m["sha256"],
                "Eligibility, source hash or canonical file mismatch")
        # CSV contains strings. In Python bool("False") is True, so compare explicitly.
        require(m["external_model_allowed"] is False and
                r["external_model_allowed"].lower() == "false" and
                r["scope"] == m["scope"] == "LOCAL_ONLY", "Unexpected permission setting")
        file = root / "contracts" / name
        require(not file.is_symlink() and file.resolve().is_relative_to(root), "Invalid path")
        raw = file.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == m["clean_sha256"], f"Changed file: {name}")
        text = raw.decode("utf-8")
        lines = text.split("\n")  # splitlines() also splits on form feeds and loses the last LF.
        require(set(mapping[name]) == set(range(1, len(lines) + 1)), f"Line mismatch: {name}")
        require(all(type(h) is int and 0 <= h < len(text) for h in m["heading_offsets"]),
                f"Invalid heading position: {name}")
        yield name, m, text, mapping[name], len(manifest) - len(eligible)


@dataclass(frozen=True)
class Word:
    start: int   # zero-based Unicode character offset in the cleaned text
    end: int     # exclusive
    line: int    # one-based LF line
    stop: bool   # possible end of a sentence, not a linguistic guarantee


def eligible_runs(text, rows):
    """Split at changes of instrument and withheld lines. Preserve ordinary whitespace."""
    run, last, pos = [], None, 0
    for n, line in enumerate(text.split("\n"), 1):
        row = rows[n]
        section = row["instrument"]
        blocked = (row["action"] not in {"source", "html_text"} or
                   HOLD_FLAGS.intersection(row["flags"].split()) or
                   section == "announced amendment, heading only")
        if blocked or section != last:
            if run:
                yield run
            run = []
        if not blocked:
            for match in re.finditer(r"\S+", line):
                token = match[0].rstrip(')"\']”’')
                run.append(Word(pos + match.start(), pos + match.end(), n,
                                token.endswith((".", "?", "!"))))
        pos += len(line) + 1
        last = section
    if run:
        yield run


def heading_spans(words, offsets):
    """A suggested heading starts a candidate span; gaps were already handled above."""
    starts = [w.start for w in words]
    points = sorted({0, len(words)} | {bisect_left(starts, h) for h in offsets
                                      if starts[0] <= h < words[-1].end})
    return list(zip(points, points[1:]))


def windows(words, left, right, limit, overlap, soft=False):
    """Yield half-open word ranges. No short redundant final overlap window."""
    require(0 <= overlap < limit, "Overlap must be below the window size")
    while left < right:
        end = min(right, left + limit)
        if soft and end < right:
            # For an oversized clause prefer a sentence, then line end in the last 40%.
            floor = left + max(overlap + 1, (3 * limit + 4) // 5)
            choices = range(end, floor - 1, -1)
            sentence = next((k for k in choices if words[k - 1].stop), None)
            end = sentence or next((k for k in choices
                                    if words[k - 1].line != words[k].line), end)
        yield left, end
        if end == right:
            break
        left = end - overlap


def split_run(words, spans, method, limit, overlap):
    if method == "fixed":
        yield from windows(words, 0, len(words), limit, overlap)
    elif method == "headings":
        yield from spans
    elif method == "hybrid":
        # Greedily pack adjacent whole spans. Overlap ONLY inside an oversized span.
        pending = None
        for left, right in spans:
            if pending is not None and right - pending > limit:
                yield pending, left
                pending = None
            if right - left > limit:
                yield from windows(words, left, right, limit, overlap, soft=True)
            elif pending is None:
                pending = left
        if pending is not None:
            yield pending, len(words)
    else:
        raise ValueError("No such method")


def contained(target, ranges):
    a, b = target
    return any(start <= a and end >= b for start, end in ranges)


def check_coverage(ranges, count, cap):
    """Fail rather than report good-looking numbers if any word was skipped."""
    end = 0
    for a, b in ranges:
        require(0 <= a <= end < b <= count, "Missing words, empty or redundant passage")
        require(cap is None or b - a <= cap, "Limit exceeded")
        end = b
    require(end == count, "Lost end of a run")


def diagnostic(text, rows, size=200):
    """Negative control: count unsafe cuts on the unfiltered layout; emit no chunks."""
    positions = [i for i, line in enumerate(text.split("\n"), 1) for _ in line.split()]
    mixed = crossed = 0
    for i in range(0, len(positions), size):
        window = positions[i:i + size]
        changes = sum(rows[a]["instrument"] != rows[b]["instrument"]
                      for a, b in zip(window, window[1:]))
        mixed += int(changes > 0)
        crossed += changes
    return mixed, crossed


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def experiment(clean, out):
    """Process one agreement at a time. Only numeric metrics and locators leave memory."""
    out = out.resolve()
    require(out != clean and not out.is_relative_to(clean), "Write outside the clean folder")
    stats = {key: Counter() for key, *_ in PLANS}
    locators, checks, negatives = [], [], []
    fingerprint = hashlib.sha256()
    for leaf in ("metadata.jsonl", "source_mapping.jsonl", "indexing_manifest.csv"):
        fingerprint.update((clean / leaf).read_bytes().replace(b"\r\n", b"\n"))
    files = set()
    total_words = total_lines = total_spans = 0
    for name, meta, text, rows, excluded in read_inputs(clean):
        files.add(name)
        total_lines += len(rows)
        if name in {"doc_3147.txt", "doc_7384.txt"}:
            mixed, crossed = diagnostic(text, rows)
            negatives.append(dict(file=name, mixed_chunks=mixed, crossed_boundaries=crossed))
        if name == "doc_3147.txt":
            require(rows[302]["instrument"] == "Amendment No. 2" and
                    rows[301]["instrument"] != rows[302]["instrument"], "Check 3147 amendment")
        if name == "doc_7384.txt":
            require(rows[275]["instrument"] == "partial assignment", "Check 7384 attachment")
        if name == "doc_9042.txt":
            require(all(rows[n]["action"] == "planted_note" for n in (187, 188)),
                    "Review 9042's excluded note")
        local = defaultdict(list)
        runs = list(eligible_runs(text, rows))
        require(runs, f"No usable words: {name}")
        for words in runs:
            spans = heading_spans(words, meta["heading_offsets"])
            total_words += len(words)
            total_spans += len(spans)
            for key, method, cap, overlap in PLANS:
                ranges = list(split_run(words, spans, method, cap, overlap))
                check_coverage(ranges, len(words), cap)
                s = stats[key]
                s["fragmented"] += sum(not contained(pair, ranges) for pair in spans)
                for a, b in ranges:
                    first, last = words[a], words[b-1]
                    line_range = range(first.line, last.line+1)
                    instruments = {rows[n]["instrument"] for n in line_range}
                    flags = {f for n in line_range for f in rows[n]["flags"].split()}
                    require(len(instruments) == 1 and not HOLD_FLAGS.intersection(flags)
                            and all(rows[n]["action"] in {"source", "html_text"} for n in line_range),
                            f"Unsafe range: {name}")
                    require(len(text[first.start:last.end].split()) == b-a, "Locator mismatch")
                    length = b-a
                    s["chunks"] += 1
                    s["words"] += length
                    s["max"] = max(s["max"], length)
                    s["short"] += int(length < 30)
                    s["large"] += int(length > 300)
                    # All persisted columns are system identifiers, positions or status codes.
                    # Join back to the metadata by file for full document restrictions.
                    instr = rows[first.line]["instrument"]
                    require(all(valid_flag(f) for f in flags), "Unexpected flag")
                    require(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9 .,()#-]*", instr), "Unexpected label")
                    require(re.fullmatch(r"doc_[0-9]+\.txt", meta["agreement_group"]), "Group format")
                    record = dict(method=key, file=name, agreement_group=meta["agreement_group"],
                                  chunk=len(local[key])+1, instrument=instr,
                                  start_line=first.line, end_line=last.line,
                                  start_char=first.start, end_char_exclusive=last.end,
                                  words=length, flags=" ".join(sorted(flags)),
                                  external_model_allowed=False)
                    local[key].append(record)
                    locators.append(record)
        # Test the COMPLETE word ranges on selected lines, including mid-line cuts.
        for filename, low, high in PROBES:
            if filename != name:
                continue
            selected = [w for run in runs for w in run if low <= w.line <= high]
            require(selected and selected[0].line == low and selected[-1].line == high,
                    f"Probe endpoints missing: {name}:{low}-{high}")
            target = selected[0].start, selected[-1].end
            for key, chunks in local.items():
                fits = [r["chunk"] for r in chunks if r["start_char"] <= target[0]
                        and r["end_char_exclusive"] >= target[1]]
                checks.append(dict(method=key, file=name, first_line=low, last_line=high,
                                   fits_in_one_chunk="yes" if fits else "no",
                                   matching_chunk_numbers=" ".join(map(str, fits))))
        if name == "doc_9042.txt":
            for chunks in local.values():
                require(all(not (r["start_line"] <= 188 and r["end_line"] >= 187)
                            for r in chunks), "Note reached a chunk")
    require(len(files) == 40 and excluded == 4 and total_lines == 10379,
            "This exercise is for the reviewed 40-file, 10,379-line snapshot")
    require({"doc_7080.txt","doc_3147.txt","doc_9042.txt","doc_7384.txt",
             "doc_4857.txt","doc_5288.txt","doc_2200.txt"} <= files and
            not files.intersection({"doc_1633.txt","doc_3984.txt","doc_6592.txt","doc_6887.txt"}),
            "Review the approved files or exclusions")
    summary = []
    for key, method, cap, overlap in PLANS:
        s = stats[key]
        summary.append(dict(method=key, chunks=s["chunks"], mean_words=round(s["words"]/s["chunks"],1),
                            max_words=s["max"], under_30=s["short"], over_300=s["large"],
                            split_heading_spans=s["fragmented"], total_heading_spans=total_spans,
                            extra_words=s["words"]-total_words, eligible_words=total_words,
                            whole_probes=sum(r["fits_in_one_chunk"]=="yes" for r in checks if r["method"]==key),
                            probe_count=len(PROBES), mixed_instruments=0, withheld_line_hits=0))
    out.mkdir(parents=True, exist_ok=True)
    for leaf, records in [("summary.csv",summary), ("passages.csv",locators),
                          ("checks.csv",checks), ("boundary_control.csv",negatives)]:
        write_csv(out/leaf, records)
    identity = fingerprint.hexdigest()
    (out/"report.html").write_text(report(summary, checks, negatives, identity), encoding="utf-8")
    print(f"PASS | {len(files)} agreements | {excluded} excluded | {total_lines:,} mapped lines")
    print(f"Every method covered {total_words:,} permitted words. All boundary checks passed.")
    print("Method         Chunks   Mean    Max   Split spans   Extra words   Whole probes")
    for r in summary:
        print("{method:14} {chunks:6} {mean_words:6} {max_words:6} {split_heading_spans:11}"
              " {extra_words:13} {whole_probes:9}/{probe_count}".format(**r))
    print("These are structural checks. Inspect meaning before deciding.")
    print("Open:", out/"report.html")


def report(summary, checks, negatives, identity):
    """Static, offline reading guide. No embedded document content or remote assets."""
    lookup = {r["method"]:r for r in summary}
    fixed, hybrid = lookup["fixed300"], lookup["hybrid300"]
    names = {"fixed200":"Fixed · 200", "fixed300":"Fixed · 300",
             "fixed300_50":"Fixed · 300 + 50", "headings":"Headings only",
             "hybrid200":"Hybrid · 200", "hybrid300":"Hybrid · 300",
             "hybrid300_50":"Hybrid · 300 + 50"}
    body, matrix = [], []
    max_split = max(1, max(row["split_heading_spans"] for row in summary))
    for r in summary:
        key = r["method"]
        mark = ' class="focus"' if key == "hybrid300" else ""
        cut = r["split_heading_spans"]
        bar = f'<i style="width:{100*cut/max_split:.1f}%"></i>'
        body.append(f'<tr{mark}><th>{names[key]}</th><td>{r["chunks"]:,}</td>'
                    f'<td>{r["mean_words"]:.1f}</td><td>{r["max_words"]:,}</td>'
                    f'<td>{r["over_300"]}</td><td><span>{bar}</span>{cut}</td>'
                    f'<td>{r["extra_words"]:,}</td><td>{r["whole_probes"]}/{r["probe_count"]}</td></tr>')
        cells = []
        for f, low, high in PROBES:
            hit = next(c for c in checks if c["method"] == key and c["file"] == f)
            idx = hit["matching_chunk_numbers"]
            cells.append(f'<td>Chunk {escape(idx)}</td>' if idx else '<td class="miss">Split</td>')
        matrix.append(f'<tr{mark}><th>{names[key]}</th>{"".join(cells)}</tr>')
    labels = "".join(f'<th>{name[4:8]} · L{a}–{b}</th>' for name,a,b in PROBES)
    crossed = sum(r["crossed_boundaries"] for r in negatives)
    mixed = sum(r["mixed_chunks"] for r in negatives)
    style = """
    *{box-sizing:border-box}body{margin:0;background:#f4f5f1;color:#142f37;font:16px/1.55 system-ui,sans-serif}
    main{max-width:1080px;margin:auto;padding:38px 24px}header,section{border-radius:15px;padding:24px 30px}
    header{background:#103740;color:white;border-top:5px solid #54d6b6}header p{color:#c6e7e3;margin-bottom:0}
    small{letter-spacing:.1em;font-weight:700;font-size:12px}h1{font:600 clamp(26px,4vw,39px)/1.2 Georgia;margin:12px 0}
    h2{font-size:21px;line-height:1.25;margin:0 0 10px}section{background:white;margin:18px 0;border:1px solid #d7e2e1}
    p{margin:9px 0 14px}p:last-child{margin-bottom:0}div{overflow-x:auto}
    table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:14px;font-variant-numeric:tabular-nums}
    td,th{text-align:right;padding:10px 8px;border-bottom:1px solid #dee8e6}th:first-child{text-align:left}
    thead{color:#435f67;background:#f1f5f4;font-size:12px}.focus{background:#daf5ea;color:#075345;font-weight:700}
    span{display:inline-block;width:65px;text-align:left;margin-right:6px}i{display:inline-block;background:#5982ae;height:8px}
    .focus i{background:#0a8069}.miss{color:#934023;background:#fff2e5}.muted,footer{font-size:14px;color:#48616a}
    li{margin-bottom:6px}footer{overflow-wrap:anywhere}code{font-size:.95em}
    @media(max-width:650px){main{padding:12px}header,section{padding:16px}}
    @media print{body{background:white}main{padding:0}header,section{break-inside:avoid}header,header p{color:#142f37}td,th{padding:5px}span{display:none}}
    """
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>ClauseCheck | Chunking comparison</title><style>{style}</style></head><body><main>
    <header><small>CLAUSECHECK &nbsp; / &nbsp; R3 &nbsp; / &nbsp; DECISION 02</small>
    <h1>Which passages keep the evidence together?</h1>
    <p>40 agreements · 10,379 line mappings · {fixed['eligible_words']:,} eligible words · 7 strategies</p></header>
    <section><h2>01 &nbsp; Compare the same words</h2>
    <p>At a 300-word cap, hybrid split {hybrid['split_heading_spans']} candidate sections and fixed windows split
    {fixed['split_heading_spans']}. The two methods produced {hybrid['chunks']} and {fixed['chunks']} passages respectively.
    The highlighted row is a starting point for review.</p>
    <div><table><thead><tr><th>Strategy</th><th>Chunks</th><th>Mean</th><th>Max</th><th>Over 300</th>
    <th>Split sections</th><th>Extra words</th><th>Intact</th></tr></thead><tbody>{''.join(body)}</tbody></table></div>
    <p class="muted">Mean and max count whitespace-separated words. A section is a span between suggested headings
    or hard boundaries. A split means no single passage includes it fully.
    The bars compare counts out of {fixed['total_heading_spans']:,} candidate spans. The headings also guide hybrid splitting,
    so this measure favours the methods that use them. Headings are imperfect clues.</p>
    <p class="muted">Fixed uses consecutive windows. Headings only keeps one candidate span per chunk.
    Hybrid packs adjacent complete spans up to the cap, preferring sentence and line breaks inside long spans.
    + 50 repeats 50 words between windows, only within oversized spans for hybrid. Extra words counts repeated positions.</p></section>
    <section><h2>02 &nbsp; Inspect the three hand-picked examples</h2>
    <p>Each cell identifies the chunk containing the entire line range in its file.
    A split can occur within a line. Check the character positions in <code>passages.csv</code> for exact boundaries.</p>
    <div><table><thead><tr><th>Strategy</th>{labels}</tr></thead><tbody>{''.join(matrix)}</tbody></table></div>
    <p class="muted">These are structural checks. Keeping words together does not establish that the retriever will
    return the right clause, or that a clause settles a question. No model or golden-set run was used.</p></section>
    <section><h2>03 &nbsp; Check the hard boundaries</h2>
    <p>A diagnostic counting plain 200-word windows across 3147 and 7384 found {mixed} mixed windows crossing
    {crossed} internal boundaries. It never writes the unfiltered windows. All seven comparisons restart at instrument
    changes and excluded lines, so none crosses those boundaries.</p>
    <ol><li>In 3147 confirm a separate amendment at line 302. In 7384 inspect changes at 153, 159, 231 and 275.</li>
    <li>In 9042 compare the actor, notice period and conditions at lines 113–117. Exclude the note at 187–188.</li>
    <li>Check the incomplete ending of 4857 and the heading-only amendment in 5288. A gap cannot prove a right is absent.</li>
    <li>Inspect a long and a short chunk. Record a case where the split changes the meaning, or why you saw none.</li></ol>
    <p>Use the original filename and one-based line numbers. Character offsets are zero-based in cleaned text, with the
    end excluded. Check quotes against the source separately. Keep documents and passage locations local.</p></section>
    <footer>Input fingerprint for reproducibility &nbsp; <code>{identity}</code></footer></main></body></html>"""


def self_test():
    """Small synthetic checks, independent of any private agreements."""
    sample = "A B C D E F G H I J K"
    rows = {1: dict(instrument="main", action="source", flags="")}
    words, = eligible_runs(sample, rows)
    require(list(windows(words,0,11,5,2)) == [(0,5),(3,8),(6,11)], "Overlap test")
    spans = heading_spans(words, [0,4,10])
    require(spans == [(0,2),(2,5),(5,11)], "Inline heading test")
    require(list(split_run(words,spans,"hybrid",5,0)) == [(0,5),(5,10),(10,11)], "Packing")
    mock = "a\nb\nc\nd\ne\nf\ng"
    rows = {n: dict(instrument="main" if n<3 else "amendment",
                    action="planted_note" if n==4 else "source",
                    flags="NOT_CONTRACT_TEXT" if n==6 else "") for n in range(1,8)}
    require([[w.line for w in r] for r in eligible_runs(mock,rows)] == [[1,2],[3],[5],[7]],
            "Gap or instrument test")
    require(diagnostic(mock,rows) == (1,1), "Control test")
    require(not contained((0,6), [(0,5),(1,6)]), "Partial matches counted as complete")
    for length in range(1,12):
        for width in range(1,9):
            for repeat in range(width):
                for mode in ("fixed","hybrid"):
                    result = list(split_run(words[:length],[(0,length)],mode,width,repeat))
                    check_coverage(result,length,width)
    print("PASS | synthetic tests: overlap, inline headings, packing, blocked lines,"
          " instruments, coverage, complete ranges")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", type=Path, default=Path("data/clean"))
    parser.add_argument("--out", type=Path, default=Path("data/index/chunking_experiment"))
    parser.add_argument("--self-test", action="store_true", help="Only use synthetic data")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if not (args.clean/"metadata.jsonl").is_file():
        parser.error("Cannot find metadata.jsonl. Pass --clean pointing to the existing data/clean folder.")
    try:
        experiment(args.clean.resolve(), args.out)
    except (OSError, KeyError, ValueError, TypeError, IndexError) as exc:
        parser.exit(1, f"Stopped: {exc}. Do not use prior reports for this failed run.\n")


if __name__ == "__main__":
    main()
