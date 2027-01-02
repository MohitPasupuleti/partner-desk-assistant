"""Rebuild the local Partner Desk corpus and evidence reports from the supplied ZIP."""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import inspect_business_trust as trust
from ingest import ROOT, ZIP_PATH
from inspect_agreements import save
from inspect_completeness import find_headings
from inspect_logical import RESULTS, check_no_leak, load_sources, visible_text
from rebuild_inspection import rebuild, digest

CLEAN = ROOT / "data/clean"
POLICY = ROOT / "docs/review/local_baseline.json"
TOPICS = {
    "term": r"\b(?:term of (?:this|the) agreement|initial term|duration|term shall)\b",
    "effective date": r"\beffective date\b",
    "expiry": r"\bexpir(?:e[sd]?|ation|y|ing)\b",
    "renewal": r"\brenew\w*\b",
    "automatic renewal": r"\bautomatic\w*\s+(?:be\s+)?(?:renew|extend)\w*",
    "non-renewal": r"\b(?:non[ -]?renewal|not (?:to )?renew|prevent renewal)\b",
    "notice": r"\bnotice\b",
    "termination": r"\bterminat\w+\b",
    "convenience": r"\b(?:without cause|for (?:its )?convenience|for any reason)\b",
    "breach": r"\b(?:breach|default|for cause)\b",
    "cure": r"\b(?:cure|remedy|rectify)\b",
    "immediate termination": r"\b(?:immediate\w* .{0,30}terminat\w*|terminat\w* .{0,30}immediate\w*)",
    "after termination": r"\b(?:upon|after|following|on) (?:the )?(?:termination|expiration)\b",
    "survival": r"\bsurviv\w*\b",
    "assignment": r"\bassign\w*\b",
    "change of control": r"\bchange (?:of|in) (?:ownership|control)\b",
    "exclusivity": r"\bexclusiv\w*\b",
    "exception": r"\b(?:except|unless|provided that|subject to)\b",
}


def read_rows(name):
    with (RESULTS / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def clean_lines(text, omitted):
    # Keep a blank line for removed text so all downstream citations use the original numbering.
    raw = text.split("\n")
    html = bool(re.search(r"<html\b", text, re.I))
    lines = visible_text(text).split("\n") if html else raw
    if len(lines) != len(raw) or not omitted.issubset(range(1, len(raw) + 1)):
        raise ValueError("Source line correspondence changed")
    for n, line in enumerate(lines, 1):
        value = line.rstrip("\r")
        if n in omitted:
            yield "", "planted_note"
        elif html and re.search(r"<(?:title|style)\b", raw[n-1], re.I):
            yield "", "html_header"
        elif re.match(r"^\s*Source:", value, re.I):
            yield "", "filing_footer"
        else:
            yield value, "html_text" if html else "source"


def prepare(name, document, notes, policy):
    # Keep the original line numbers so Shivam can trace a passage back to the ZIP, even after we
    # remove page clutter.
    omitted = set(policy["omit_lines"].get(name, []))
    flagged = {int(n) for row in notes if row["status"] == "INSTRUCTION_LIKE_TEXT" for n in row["line_numbers"].split()}
    if flagged != omitted:
        raise ValueError(f"Review instruction-like text in {name} before building")
    starts = policy["instruments"].get(name, {})
    caution = defaultdict(set)
    for row in notes:
        # An identical copy has the same wording, so there is no version to choose.
        if row["status"] == "VERSION_UNRESOLVED" and row["topic"] == "Same bytes under two names":
            continue
        status = row["status"]
        if status == "NO_CLAUSE_FOUND":
            status += ":" + "_".join(row["topic"].lower().split())
        if row["instrument"] or row["dimension"] in ("personal data", "confidentiality", "embedded", "completeness"):
            for number in row["line_numbers"].split():
                caution[int(number)].add(status)
    lines, mapping, instrument = [], [], "main"
    for n, (line, action) in enumerate(clean_lines(document["text"], omitted), 1):
        instrument = starts.get(str(n), instrument)
        if n in caution and "INSTRUCTION_LIKE_TEXT" in caution[n] and line:
            raise ValueError("Instruction-like line survived cleaning")
        lines.append(line)
        mapping.append(dict(file=name, line=n, instrument=instrument, action=action,
                            flags=" ".join(sorted(caution[n]))))
    text = "\n".join(lines)
    if not text.strip() or trust.check_embedded(name, text)["status"] == "INSTRUCTION_LIKE_TEXT":
        raise ValueError(f"Empty or unsafe output for {name}")
    # Positions are character offsets into UTF-8 decoded text. Keep inline headings too.
    tops, subs = find_headings(text)
    headings = sorted({item[0] for item in tops + subs})
    return text, mapping, headings


def coverage(name, group, text, mapping, terms):
    # Keyword hits are leads for a reader. Never infer a missing right from a missed pattern.
    for topic, pattern in TOPICS.items():
        hits = [i for i, line in enumerate(text.split("\n"), 1) if re.search(pattern, line, re.I)]
        # Keep the handover reading beside the pattern even if the wording was missed.
        evidence = ""
        if topic in ("renewal", "automatic renewal", "non-renewal"):
            evidence = terms["renewal_type"]
        elif topic in ("term", "expiry"):
            evidence = terms["read_class"]
        yield dict(file=name, agreement_group=group, topic=topic, main_term_context=evidence,
                   signal="REVIEW_HITS" if hits else "NO_PATTERN_HIT",
                   line_numbers=" ".join(map(str, hits)),
                   instruments=" | ".join(sorted({mapping[n-1]["instrument"] for n in hits})))


def write_local(folder, metadata, mappings, texts):
    # The metadata travels with the text. Without it, a retriever could treat a draft reference as a
    # signed term.
    folder.mkdir(mode=0o700)
    (folder / "contracts").mkdir()
    for name, text in texts.items():
        (folder / "contracts" / name).write_bytes(text.encode("utf-8"))
    for filename, rows in (("metadata.jsonl", metadata), ("source_mapping.jsonl", mappings)):
        with (folder / filename).open("w", encoding="utf-8") as output:
            for row in rows:
                output.write(json.dumps(row, sort_keys=True) + "\n")
    (folder / "indexing_manifest.csv").write_bytes((RESULTS / "indexing_manifest.csv").read_bytes())


def publish(metadata, mappings, texts):
    # Only replace an earlier generated corpus. Never sweep other files out of data/.
    CLEAN.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=CLEAN.parent) as tmp:
        stage, old = Path(tmp) / "next", Path(tmp) / "old"
        write_local(stage, metadata, mappings, texts)
        # A rebuild must stay inside this workspace, even if someone linked the output to another folder.
        if CLEAN.is_symlink():
            raise ValueError("Refusing to replace a symlink")
        if CLEAN.exists():
            expected = {p.relative_to(stage) for p in stage.rglob("*")}
            if any(p.is_symlink() or p.relative_to(CLEAN) not in expected for p in CLEAN.rglob("*")):
                raise ValueError("Unexpected files in data/clean. Review before rebuilding.")
            CLEAN.rename(old)
        try:
            stage.rename(CLEAN)
        except OSError:
            if old.exists():
                old.rename(CLEAN)
            raise


def build(policy, as_of):
    # Start with every candidate, including the four we leave out. Otherwise we couldn't explain
    # where those files went.
    documents, tables = load_sources()[:2]
    findings = defaultdict(list)
    for row in read_rows(trust.REPORT):
        findings[row["file"]].append(row)
    links = {row["file"]: row["register_lines"] for row in read_rows("document_reconciliation.csv")}
    terms = {r["file"]: r for r in read_rows("term_inspection.csv") if r["instrument"] == "main"}
    versions = {row["file"]: row["version_status"] for row in read_rows("version_status.csv")}
    gaps = defaultdict(set)
    for row in read_rows("information_gaps.csv"):
        gaps[row["file"]].add(row["gap_type"])
    inventory, manifest, metadata, mapping, topics, texts = [], [], [], [], [], {}
    for name, doc in documents.items():
        notes = findings[name]
        # A file needs exactly one overall recommendation. The other rows describe individual issues.
        overall, = [row for row in notes if row["dimension"] == "overall"]
        group = overall["agreement_group"]
        reason = policy["excluded"].get(name)
        # Stop if the latest inspection disagrees with the exclusions Mohit approved for this ZIP.
        if bool(reason) != (overall["status"] == "PROPOSE_HOLD_BACK") or overall["sha256"] != doc["row"]["sha256"]:
            raise ValueError(f"Eligibility requires review for {name}")
        register_lines = links.get(name, "")
        source = doc["row"]
        base = dict(file=name, agreement_group=group, archive_path=source["file_path"], sha256=source["sha256"],
                    register_lines=register_lines, encoding=source["encoding"], size_bytes=source["size_bytes"])
        base.update(version=versions[name], **{key.replace(" ", "_"): next((r["status"] for r in notes
                    if r["dimension"] == key and not r["instrument"]), "") for key in
                    ("authenticity", "authority", "completeness", "timeliness", "personal data", "relevance", "register link")})
        for dimension in ("confidentiality", "applicability"):
            base[dimension] = " ".join(sorted({r["status"] for r in notes if r["dimension"] == dimension and r["instrument"]}))
        base["gap_types"] = " ".join(sorted(gaps[name]))
        base["instruments"] = " | ".join(["main", *policy["instruments"].get(name, {}).values()]) if group else ""
        base["clean_sha256"] = ""
        inventory.append(base)
        decision = dict(file=name, agreement_group=group, status="EXCLUDE" if reason else "INCLUDE_WITH_RESTRICTIONS",
                        reason=reason or overall["observed"], external_model_allowed=False)
        base["indexing_status"] = decision["status"]
        decision.update(source_sha256=source["sha256"], comparison_date=str(as_of), scope="LOCAL_ONLY")
        manifest.append(decision)
        if reason:
            continue
        text, lines, headings = prepare(name, doc, notes, policy)
        texts[name] = text
        base["clean_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        metadata.append({**base, **decision, "comparison_date": str(as_of), "heading_offsets": headings,
                         "in_force": "not established", "evidence": "results/business_trust_inspection.csv"})
        mapping.extend(lines)
        topics.extend(coverage(name, group, text, lines, terms[name]))

    chosen = [r for r in metadata if r["agreement_group"]]
    # A group can be named after 1633 even though the file we cite is 7080. Keep both IDs.
    canonical = {r["agreement_group"]: r["file"] for r in chosen}
    if len(canonical) != len(metadata) or len(canonical) != 40 or len(documents) != 44:
        raise ValueError("The approved pack requires one eligible file per agreement group")
    for row in inventory + manifest + metadata:
        row["canonical_file"] = canonical.get(row["agreement_group"], "")
    for row in inventory:
        row["comparison_date"] = str(as_of)
    for filename, rows in (("document_inventory.csv", inventory), ("indexing_manifest.csv", manifest),
                           ("clause_coverage.csv", topics)):
        save(filename, rows, rows[0].keys())
    check_no_leak(tables)
    publish(metadata, mapping, texts)
    print("Candidate files:", len(inventory), "Local files:", len(texts), "Excluded:", len(inventory)-len(texts))
    print("Source line actions:", dict(Counter(row["action"] for row in mapping)))
    print("Local retrieval only. Do not send the corpus to an external model.")


def main():
    # Check the pack before we reuse a decision. A replacement file can have the same name and
    # different terms.
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", type=date.fromisoformat, default=trust.FY_END)
    as_of = parser.parse_args().as_of
    policy = json.loads(POLICY.read_text())
    if digest(ZIP_PATH) != policy["zip_sha256"]:
        raise SystemExit("The handover has changed. Review the local baseline first.")
    rebuild()
    trust.main(as_of)
    build(policy, as_of)


if __name__ == "__main__":
    main()
