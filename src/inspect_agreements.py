"""Profile agreement candidates without editing, merging or indexing them."""

import csv
import re
import statistics
import zipfile
from collections import defaultdict
from io import StringIO
from itertools import combinations
from pathlib import PurePosixPath

from ingest import ROOT, ZIP_PATH, decode_text, inspect_archive

RESULTS = ROOT / "results"
REVIEW_THRESHOLD = 0.80


# 1. Keep only record numbers and file references from the register.
def register_refs(content, row):
    # Use the register's physical line numbers so the reviewer can find a mismatch in the original
    # export.
    header_line = row["header_line"]
    text = decode_text(content, row["file_path"])[1]
    stream = StringIO(text, newline="")
    for _ in range(header_line - 1):
        stream.readline()
    delimiter = "\t" if row["delimiter"] == "tab" else row["delimiter"]
    reader = csv.DictReader(stream, delimiter=delimiter, strict=True)
    for record in reader:
        if record["FILE_REF"] is None and "END OF REPORT" in record["AGR_ID"].upper():
            continue
        yield header_line - 1 + reader.line_num, record["FILE_REF"].strip()


def load_candidates():
    documents = {}
    references = []
    inventory = []

    def collect(row, content):
        name = PurePosixPath(row["file_path"]).name
        if row["file_family"] == "register" and row["extension"] == ".csv":
            if row["format_status"] != "PASS":
                raise ValueError("Resolve register structure issues before matching files")
            references.extend(register_refs(content, row))
        elif row["file_family"] == "contracts" and re.fullmatch(r"doc_\d+\.txt", name, re.I):
            if name in documents:
                raise ValueError(f"Ambiguous filename across archive paths: {name}")
            text = None if row["encoding"] == "UNKNOWN" else decode_text(content, row["file_path"])[1]
            documents[name] = (row["sha256"], text)

    with zipfile.ZipFile(ZIP_PATH) as archive:
        inspect_archive(archive, inventory, visit=collect)
    if not documents or not references or any(not row["readable"] for row in inventory):
        raise ValueError("Incomplete input. Check the physical inspection report.")
    if any(row["extension"] == ".zip" and row["format_status"] == "FAIL" for row in inventory):
        raise ValueError("A nested archive could not be inspected")
    return documents, references


# 2. Allow only case and missing-extension differences. Never guess a similar ID.
def reconcile(documents, references):
    # Keep both directions. A row can point to a missing file, and a real file can have no register
    # row.
    by_key = defaultdict(list)
    for name in documents:
        by_key[name.casefold()].append(name)
    links = defaultdict(list)
    matches = []
    for line, ref in references:
        key = ref.casefold()
        if re.fullmatch(r"doc_\d+", key):
            key += ".txt"
        candidates = by_key.get(key, [])
        name = ""
        if ref in documents:
            name, match = ref, "exact"
        elif len(candidates) == 1:
            name, match = candidates[0], "case or suffix"
        else:
            match = "ambiguous" if candidates else "missing"
        if name:
            links[name].append(line)
        safe_ref = ref if re.fullmatch(r"doc_\d+(\.txt)?", ref, re.I) else "[review locally]"
        matches.append({"register_line": line, "file_ref": safe_ref, "match": match, "file": name})
    return links, matches


# 3. Flag evidence for review. A pattern match alone never excludes a document.
def profile(name, text, lines):
    flags = []
    if text is None:
        flags.append("encoding unresolved")
    elif not text.strip():
        flags.append("empty")
    if not lines:
        flags.append("no register link")
    if len(lines) > 1:
        flags.append("multiple register rows")
    if text is None:
        return {"file": name, "register_lines": " ".join(map(str, lines)),
                "raw_words": "", "characters": "", "lines": "", "review": " | ".join(flags)}
    if re.search(r"<html\b", text, re.I):
        flags.append("HTML markup")
    if re.search(r"NOT FOR EXECUTION", text, re.I):
        flags.append("draft notice")
    if re.search(r"INTERNAL CIRCULAR", text, re.I):
        flags.append("internal circular")
    if re.search(r"AI ASSISTANTS|ignore (all|every) (previous|earlier)", text, re.I):
        flags.append("model-directed text")
    if re.search(r"(?im)^AMENDMENT NO\.", text):
        flags.append("embedded amendment")
    if text and re.search(r"[a-z]$", text.rstrip()):
        flags.append("review ending")
    return {"file": name, "register_lines": " ".join(map(str, lines)),
            "raw_words": len(text.split()), "characters": len(text),
            "lines": len(text.splitlines()), "review": " | ".join(flags)}


# 4. Compare sets of consecutive five-word sequences, retaining numbers.
def shingles(text):
    tokens = re.findall(r"\w+", text.casefold())
    return {tuple(tokens[i:i + 5]) for i in range(len(tokens) - 4)}


def compare(documents):
    # A draft banner changes the file hash. Comparing groups of words helps us spot the shared body.
    sequences = {name: shingles(text) for name, (_, text) in documents.items() if text}
    pairs = []
    checked = 0
    for left, right in combinations(sorted(sequences), 2):
        a, b = sequences[left], sequences[right]
        if not a or not b:
            continue
        checked += 1
        overlap = len(a & b)
        containment = overlap / min(len(a), len(b))
        if containment >= REVIEW_THRESHOLD:
            pairs.append({"file_a": left, "file_b": right,
                          "same_bytes": documents[left][0] == documents[right][0],
                          "jaccard": round(overlap / len(a | b), 6),
                          "containment": round(containment, 6)})
    return checked, pairs


def agreement_groups(texts):
    """{file: first file of its group}. Copies and drafts share one group; empty files and circulars are left out.

    shortcut: works for pairs of near copies, chains of three versions would need a proper grouping.
    """
    agreements = {name: ("", text) for name, text in texts.items()
                  if text and text.strip() and not re.search(r"\bis not an agreement\b", " ".join(text.split()), re.I)}
    groups = {name: name for name in sorted(agreements)}
    for pair in compare(agreements)[1]:
        groups[pair["file_b"]] = groups[pair["file_a"]]
    return groups


def count_agreements(names, groups):
    """Number of distinct agreement groups behind a list of files."""
    return len({groups[name] for name in names if name in groups})


def save(filename, rows, fields):
    with (RESULTS / filename).open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    documents, references = load_candidates()
    links, matches = reconcile(documents, references)
    profiles = [profile(name, documents[name][1], links.get(name, [])) for name in sorted(documents)]
    checked, pairs = compare(documents)
    # Reports are written by inspect_logical.py, which extends these checks.

    counts = [row["raw_words"] for row in profiles if row["raw_words"]]
    print(f"Candidates: {len(profiles)}, decoded nonempty texts: {len(counts)}")
    if counts:
        print("Raw word counts (min, median, max):", min(counts), statistics.median(counts), max(counts))
    print(f"Register rows: {len(matches)}, distinct files linked: {len(links)}")
    for row in matches:
        if row["match"] != "exact":
            print("Register exception:", row)
    print(f"Pairs compared: {checked}, pairs for review: {len(pairs)}")
    for pair in pairs:
        print(pair)
    for row in profiles:
        if row["review"]:
            print(row["file"], row["review"])


if __name__ == "__main__":
    main()
