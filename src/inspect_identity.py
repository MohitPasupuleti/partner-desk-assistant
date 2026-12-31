"""Level 2 document identity, duplication and version inspection. Run: python src/inspect_identity.py

Reads the original ZIP in memory. Nothing is cleaned, merged, removed or chosen: every row
written here is a proposal for the data owner. Reports refer to files and line numbers, never names.
Evidence comes only from the client handover. What it cannot settle is listed as evidence to request.
"""

# 1. Import libraries
import contextlib
import csv
import io
import re
import zipfile
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import PurePosixPath

import numpy as np

from ingest import ZIP_PATH, inspect_archive
from inspect_agreements import agreement_groups, count_agreements, save
from inspect_logical import (DATE_IN_TEXT, DUPLICATE_CONTAINMENT, OPENING_WORDS, PARTIAL_CONTAINMENT, PLOTS,
                             RESULTS, TFIDF_REVIEW, US_STATES, affected, check_no_leak, dates_in, governing_laws,
                             inspect_references, legal_features, load_sources, party_text_words, phrase_at, plt,
                             save_plot, section, show, sns, tfidf_matrix, visible_text, words_of)

# 2. Define configuration
RELATIONSHIPS = RESULTS / "document_relationships.csv"
VERSIONS = RESULTS / "version_status.csv"
CHART = PLOTS / "version_status.png"
RELATIONSHIP_FIELDS = ("group_id file_a file_b relationship_type evidence material_differences register_lines_a "
                       "register_lines_b canonical_candidate canonical_reason recommended_indexing_treatment "
                       "remaining_uncertainty evidence_to_request human_approval_required").split()
VERSION_FIELDS = "file version_status evidence line_numbers evidence_strength limitation evidence_to_request".split()
RUN_WORDS = 5            # same window as the shingles in inspect_agreements.py
LOCAL_RUN_REVIEW = 50    # words; exploratory. L2.13 prints the longest runs so the cut can be judged
FEW_FILES = 2            # a sequence in more distinct texts than this is treated as common wording
CUTS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95)
STATUSES = ["EXECUTED_INDICATED", "PARTLY_SIGNED", "SIGNATURE_BLOCK_UNFILLED", "APPARENTLY_FINAL_NO_SIGNATURE", "DRAFT_MARKED",
            "NOT_AN_AGREEMENT", "EMPTY", "UNKNOWN"]
# AUTHORITATIVE is deliberately missing. Which copy governs depends on the signed original, later
# amendments and the desk's own knowledge. None of these can be read from a text file.


def line_at(text, position):
    return text.count("\n", 0, position) + 1


def without_footers(text):
    """Text without "Source:" footer lines. They name the filer and a filing date, not a party or a signing date."""
    text = re.sub(r"(?im)^[ \t]*source:.*$", "", visible_text(text))
    return re.sub(r"(\d)\s*t h\b", r"\1th", text)  # "19t h" is a split "19th"; without this its date is lost


def joined(numbers):
    return " ".join(str(number) for number in sorted(set(numbers)))


# 3. Compare every pair of nonempty documents
def read_contract_bytes():
    contents = {}

    def collect(row, content):
        if row["file_family"] == "contracts":
            contents[PurePosixPath(row["file_path"]).name] = content

    with zipfile.ZipFile(ZIP_PATH) as archive, contextlib.redirect_stdout(io.StringIO()):
        inspect_archive(archive, [], visit=collect)
    return contents


def positions_of(tokens):
    """Every five-word sequence with the places where it starts."""
    places = defaultdict(list)
    for index in range(len(tokens) - RUN_WORDS + 1):
        places[tuple(tokens[index:index + RUN_WORDS])].append(index)
    return places


def longest_run(tokens, places_b):
    """Longest run of consecutive words shared with the other text: (words, start in this text).

    Consecutive shared sequences are chained, so only matching positions are visited.
    """
    best, start, previous = 0, 0, {}
    for index in range(len(tokens) - RUN_WORDS + 1):
        current = {}
        for place in places_b.get(tuple(tokens[index:index + RUN_WORDS]), ()):
            current[place] = previous.get(place - 1, RUN_WORDS - 1) + 1
            if current[place] > best:
                best, start = current[place], index - current[place] + RUN_WORDS
        previous = current
    return best, start


def compare_pairs(documents, contents):
    names = [name for name, doc in documents.items() if doc["text"] and doc["text"].strip()]
    texts = {name: visible_text(documents[name]["text"]) for name in names}
    tokens = {name: words_of(texts[name]) for name in names}
    places = {name: positions_of(tokens[name]) for name in names}
    cosine = tfidf_matrix([tokens[name] for name in names])
    pairs = []
    for i, j in combinations(range(len(names)), 2):
        a, b = names[i], names[j]
        shared = places[a].keys() & places[b].keys()
        containment = len(shared) / max(1, min(len(places[a]), len(places[b])))
        jaccard = len(shared) / max(1, len(places[a].keys() | places[b].keys()))
        run, start = longest_run(tokens[a], places[b])
        if contents[a] == contents[b]:
            kind = "byte identical"
        elif documents[a]["text"] == documents[b]["text"]:
            kind = "same decoded text"
        elif tokens[a] == tokens[b]:
            kind = "formatting only"
        elif containment >= DUPLICATE_CONTAINMENT:
            kind = "near duplicate" if jaccard >= 0.9 else "contained"
        elif containment >= PARTIAL_CONTAINMENT or cosine[i, j] >= TFIDF_REVIEW:
            kind = "partial or shared template"
        elif run >= LOCAL_RUN_REVIEW:
            kind = "shared passage"
        else:
            kind = ""
        ratio = SequenceMatcher(None, tokens[a], tokens[b], autojunk=False).ratio() if kind else ""
        pairs.append({"file_a": a, "file_b": b, "class": kind, "jaccard": jaccard, "containment": containment,
                      "cosine": float(cosine[i, j]), "sequence_ratio": ratio, "run": run,
                      "run_grams": [tuple(tokens[a][k:k + RUN_WORDS])
                                    for k in range(start, start + run - RUN_WORDS + 1)],
                      "shared": shared})

    # Count how many DISTINCT texts hold each sequence. A copy must not make its own wording look common.
    copies = {p["file_b"] for p in pairs if p["containment"] >= DUPLICATE_CONTAINMENT}
    spread = Counter(gram for name in names if name not in copies for gram in places[name])
    for pair in pairs:
        pair["exclusive"] = sum(spread[gram] <= FEW_FILES for gram in pair.pop("shared"))
        rare = sum(spread[gram] <= FEW_FILES for gram in pair["run_grams"])
        pair["run_rare_share"] = rare / max(1, len(pair.pop("run_grams")))
    return names, pairs


def inspect_duplicates(names, pairs, earlier):
    section("L2.11", "DUPLICATES RECOMPUTED",
            "A second, separate calculation catches mistakes in the first one.")
    found = [p for p in pairs if p["class"]]
    show("Nonempty decoded documents compared", len(names))
    show("Pairs compared", len(pairs))
    for kind in ("byte identical", "same decoded text", "formatting only", "near duplicate", "contained",
                 "partial or shared template", "shared passage"):
        rows = [f"{p['file_a']}~{p['file_b']}" for p in found if p["class"] == kind]
        affected(f"Pairs, {kind}", rows, len(pairs))
    for p in found:
        show(f"{p['file_a']} ~ {p['file_b']}",
             f"J={p['jaccard']:.6f}, C={p['containment']:.6f}, seq={p['sequence_ratio']:.6f}, "
             f"cos={p['cosine']:.6f}, longest run {p['run']} words")
    if earlier is None:
        show("results/duplicate_review.csv", "not available, no comparison made")
    else:
        mine = {(p["file_a"], p["file_b"], p["class"], round(p["jaccard"], 6), round(p["containment"], 6),
                 round(p["sequence_ratio"], 6), round(p["cosine"], 6)) for p in found}
        theirs = {(r["file_a"], r["file_b"], r["class"], float(r["jaccard"]), float(r["containment"]),
                   float(r["sequence_ratio"]), float(r["tfidf_cosine"])) for r in earlier}
        show("Agreement with results/duplicate_review.csv",
             "AGREE on pairs, classes and all four scores" if mine == theirs
             else f"DISAGREE: only here {sorted(mine - theirs)}, only there {sorted(theirs - mine)}")
    print("Interpretation: identical bytes are certain; every other class is a reason to read both files.")
    print("Limits: tokenizer, visible_text and TF-IDF are shared with L2.04, so an error in those would repeat.")


# 4. Review the thresholds
def inspect_thresholds(pairs):
    # Check how close the other pairs came to the cutoff before relying on it for this pack.
    section("L2.12", "THRESHOLD REVIEW", "A cut is only as good as the empty space around it.")
    if not pairs:
        show("Pairs", "none, nothing to measure")
        return
    duplicates = [p for p in pairs if p["containment"] >= DUPLICATE_CONTAINMENT]
    others = [p for p in pairs if p["containment"] < DUPLICATE_CONTAINMENT]
    show("Pairs examined", len(pairs))
    for field in ("containment", "jaccard", "cosine"):
        values = np.array([p[field] for p in pairs])
        middle, high, top = np.percentile(values, [50, 95, 99])
        show(field, f"median {middle:.4f}, P95 {high:.4f}, P99 {top:.4f}, max {values.max():.4f}")
        if duplicates and others:
            nearest = max(others, key=lambda p: p[field])
            lowest = min(p[field] for p in duplicates)
            show("    gap", f"lowest flagged pair {lowest:.4f}, next highest {nearest[field]:.4f} "
                            f"({nearest['file_a']}~{nearest['file_b']}), gap {lowest - nearest[field]:.4f}")
        show("    pairs at or above each cut", {cut: int((values >= cut).sum()) for cut in CUTS})
    print("Interpretation: read the gap line. While no pair sits between two cuts, the choice between them "
          "changes nothing here, so these data support the cut but cannot calibrate it.")
    print("Limits: no labelled pair is available, so misses and false alarms cannot be measured.")


# 5. Look for local overlap that whole-document scores dilute
def inspect_local_overlap(pairs):
    section("L2.13", "LONGEST SHARED RUN OF WORDS",
            "A copied page inside a long agreement barely moves containment, but it is one long run.")
    others = sorted((p for p in pairs if p["containment"] < DUPLICATE_CONTAINMENT),
                    key=lambda p: (-p["run"], p["file_a"], p["file_b"]))
    show("Pairs examined, duplicates left out", len(others))
    affected(f"Pairs with a run of {LOCAL_RUN_REVIEW}+ words",
             [f"{p['file_a']}~{p['file_b']}" for p in others if p["run"] >= LOCAL_RUN_REVIEW], len(others))
    show("Pairs at each run length", {cut: sum(p["run"] >= cut for p in others) for cut in (10, 20, 30, 40, 50, 100)})
    for p in others[:6]:
        show(f"{p['file_a']} ~ {p['file_b']}",
             f"run {p['run']} words, {100 * p['run_rare_share']:.0f}% of its sequences in no third text; "
             f"{p['exclusive']} sequences shared by this pair only")
    print(f"Interpretation: a run is common wording when most of it appears in more than {FEW_FILES} texts. A run "
          "found in two texts only is NOT proof of copying: a stock clause can be rare in a small pack. Read it.")
    print("Limits: one changed word ends a run, so a lightly edited section shows as several shorter runs.")


# 6. Find shared parties
# One to five capitalised words before a company suffix. Finds typical names, not every name.
COMPANY_NAME = re.compile(r"((?:\d*[A-Z][\w&.'’-]*,?\s+){1,5}?)(?:Inc|INC|LLC|L\.L\.C|Ltd|LTD|Limited|LIMITED|Corp|CORP|"
                          r"Corporation|CORPORATION|Company|COMPANY|LP|L\.P|LLP|GmbH|Pty)\b")
FUNCTION_WORDS = set("to for by this a an that such each any or".split())


def party_names(text):
    """Comparison forms of company names in the opening: no suffix, no state of incorporation."""
    opening = " ".join(without_footers(text).split()[:OPENING_WORDS])
    names = {tuple(party_text_words(match)) for match in COMPANY_NAME.findall(opening)}
    return {name for name in names if name and name[-1] not in FUNCTION_WORDS
            and " ".join(name) not in US_STATES and len("".join(name)) > 3}


def find_party_links(names, texts, duplicate_keys):
    """Pairs whose openings share a name, with evidence on whether they are one deal or two."""
    parties = {name: party_names(texts[name]) for name in names}
    plain = {name: without_footers(texts[name]) for name in names}
    heads = {name: " ".join(plain[name].split()[:OPENING_WORDS]) for name in names}
    openings = {name: party_text_words(heads[name]) for name in names}
    bodies = {name: party_text_words(plain[name]) for name in names}
    # A one-word "name" seen in many openings is an ordinary word that stood before a company suffix.
    common = Counter(word for name in names for word in set(openings[name]))
    for name in names:
        parties[name] = {n for n in parties[name] if len(n) > 1 or common[n[0]] <= FEW_FILES}
    rows = []
    for a, b in combinations(names, 2):
        if (a, b) in duplicate_keys:
            continue
        shared = {n for n in parties[a] if phrase_at(list(n), openings[b]) is not None}
        shared |= {n for n in parties[b] if phrase_at(list(n), openings[a]) is not None}
        if not shared:
            continue
        # The same instrument, or an amendment of it, would name the other side or cite the other date.
        tails = {n[-2:] for n in shared}
        crossed = sum(phrase_at(list(n), bodies[b]) is not None for n in {n[-2:] for n in parties[a]} - tails)
        crossed += sum(phrase_at(list(n), bodies[a]) is not None for n in {n[-2:] for n in parties[b]} - tails)
        dates_a, dates_b = dates_in(heads[a])[0], dates_in(heads[b])[0]
        cited = len(dates_a & dates_in(plain[b])[0]) + len(dates_b & dates_in(plain[a])[0])
        rows.append({"file_a": a, "file_b": b, "shared": len(tails), "counterparties_crossed": crossed,
                     "dates_crossed": cited, "dates_a": sorted(map(str, dates_a)), "dates_b": sorted(map(str, dates_b)),
                     "type": "possible related instrument" if crossed or cited else "similar party name, separate agreement"})
    return rows, sum(bool(found) for found in parties.values())


def inspect_party_links(names, links, readable, pairs):
    section("L2.14", "SHARED PARTIES AND RELATED INSTRUMENTS",
            "A question about one company can pull passages from its other agreement.")
    show("Documents examined", len(names))
    show("Documents where a company name was found in the opening", f"{readable}/{len(names)}")
    show("Pairs that share a name, duplicates left out", len(links))
    scores = {(p["file_a"], p["file_b"]): p for p in pairs}
    for row in links:
        p = scores[row["file_a"], row["file_b"]]
        show(f"{row['file_a']} ~ {row['file_b']}",
             f"{row['type']}: {row['shared']} shared name, {row['counterparties_crossed']} counterparties of one file "
             f"named in the other, {row['dates_crossed']} opening dates in common, containment {p['containment']:.4f}, "
             f"{p['exclusive']} sequences shared by this pair only")
        show("    opening dates", f"{row['dates_a']} / {row['dates_b']}")
    print("Interpretation: one shared name with different counterparties and dates is one company in two deals. "
          "The same name is not proof of the same legal entity.")
    print("Limits: names are found by a company suffix, so a trade name, a former name or a person is missed.")


# 7. Find instruments embedded inside a file
INSTRUMENT_WORD = re.compile(r"\b(AMENDMENT|ADDENDUM|ASSIGNMENT|NOVATION|JOINDER|GUARANTY|SIDE LETTER|BID ON)\b", re.I)
OPERATIVE = re.compile(r"\b(?:is|are|shall be) (?:hereby )?(?:amended|removed|replaced|deleted|inserted|modified)\b", re.I)
MARK = re.compile(r"/s/\s*(?:\[ILLEGIBLE\])?|\b(?:By|BY|Per|PER)\s*:?\s*\(ILLEGIBLE\)")


ANNOUNCED_WORDS = 60  # an amendment title with fewer words after it announces terms that are not there


def find_embedded(text):
    """Amendment-type titles after the start of a file that have a signature mark below them.

    A last amendment title with almost no text below it is kept too: its terms are absent.
    """
    text = visible_text(text)
    found, offset, filled = [], 0, 0
    for line in text.split("\n"):
        letters = [c for c in line if c.isalpha()]
        capitals = sum(c.isupper() for c in letters) / max(1, len(letters))
        # A title is short, mostly capitals and not a numbered clause such as "13. ASSIGNMENT".
        if (filled >= 10 and len(line.split()) >= 3 and len(" ".join(line.split())) <= 200 and capitals >= 0.8
                and INSTRUMENT_WORD.search(line) and not re.match(r"\s*(\d|\(|[A-Z]\.)", line)
                and (MARK.search(text, offset) or (re.match(r"\s*(AMENDMENT|ADDENDUM)\b", line)
                                                   and len(text[offset:].split()) < ANNOUNCED_WORDS))):
            found.append((offset, line))
        filled += bool(line.strip())
        offset += len(line) + 1
    rows = []
    for index, (start, title) in enumerate(found):
        end = found[index + 1][0] if index + 1 < len(found) else len(text)
        before, body = text[:start], text[start:end]
        cited = set()
        for match in re.finditer(r"\bdated(?: as of)?\s+", body[:2000]):
            date_text = DATE_IN_TEXT.match(body, match.end())
            if date_text:
                cited |= dates_in(date_text.group())[0]
        number = re.search(r"AMENDMENT NO\.?\s*(\d+)", title, re.I)
        word = INSTRUMENT_WORD.search(title).group(1).upper()
        rows.append({"line": line_at(text, start), "kind": "amendment" if word in ("AMENDMENT", "ADDENDUM")
                     else "assignment" if word == "ASSIGNMENT" else "instrument",
                     "has_terms": bool(MARK.search(body)) or len(body.split()) >= ANNOUNCED_WORDS,
                     "number": int(number.group(1)) if number else 0, "cited": sorted(map(str, cited)),
                     "cited_in_file": bool(cited & dates_in(before)[0]),
                     "new_dates": sorted(map(str, dates_in(body)[0] - dates_in(before)[0])),
                     "operative_lines": [line_at(text, start + m.start()) for m in OPERATIVE.finditer(body)],
                     "mark_lines": [line_at(text, start + m.start()) for m in MARK.finditer(body)]})
    return rows


# 8. Compare the clauses of duplicate and version pairs
def feature_changes(text_a, text_b):
    """Describe what each extracted feature gains or loses. Parties are counted, never named."""
    left, right = legal_features(text_a), legal_features(text_b)
    left["governing_law"], right["governing_law"] = governing_laws(text_a), governing_laws(text_b)
    changes = {}
    for key in left:
        if left[key] == right[key]:
            continue
        if isinstance(left[key], bool):
            changes[key] = f"{left[key]} to {right[key]}"
            continue
        lost, gained = left[key] - right[key], right[key] - left[key]
        if key == "parties":
            changes[key] = f"{len(lost)} lost, {len(gained)} gained"
        else:
            changes[key] = " ".join([f"-{v}" for v in sorted(map(str, lost))] + [f"+{v}" for v in sorted(map(str, gained))])
    return changes, list(left)


def word_diff(text_a, text_b):
    """Exact differences: every inserted and deleted word with its line, and spacing-only lines."""
    text_a, text_b = visible_text(text_a), visible_text(text_b)
    a = [(m.group(), line_at(text_a, m.start())) for m in re.finditer(r"\S+", text_a)]
    b = [(m.group(), line_at(text_b, m.start())) for m in re.finditer(r"\S+", text_b)]
    deleted, inserted = [], []
    matcher = SequenceMatcher(None, [word for word, _ in a], [word for word, _ in b], autojunk=False)
    for operation, a1, a2, b1, b2 in matcher.get_opcodes():
        if operation != "equal":
            deleted += a[a1:a2]
            inserted += b[b1:b2]
    lines_a, lines_b = text_a.split("\n"), text_b.split("\n")
    spacing = 0
    for operation, a1, a2, b1, b2 in SequenceMatcher(None, lines_a, lines_b, autojunk=False).get_opcodes():
        if operation == "replace" and a2 - a1 == b2 - b1:
            spacing += sum(x != y and x.split() == y.split() for x, y in zip(lines_a[a1:a2], lines_b[b1:b2]))
    return deleted, inserted, spacing


def describe_diff(text_a, text_b):
    deleted, inserted, spacing = word_diff(text_a, text_b)
    return "; ".join([f"{len(deleted)} words only in file_a (lines {joined(n for _, n in deleted) or 'none'})",
                      f"{len(inserted)} words only in file_b (lines {joined(n for _, n in inserted) or 'none'})",
                      f"{spacing} lines differ in spacing only"])


def inspect_clauses(pairs, texts):
    section("L2.15", "CLAUSE COMPARISON OF DUPLICATE AND VERSION PAIRS",
            "One changed word can reverse a clause, so the difference is listed, not scored.")
    found = [p for p in pairs if p["class"]]
    show("Pairs examined", len(found))
    differing = 0
    for p in found:
        a, b = p["file_a"], p["file_b"]
        changes, checked = feature_changes(texts[a], texts[b])
        differing += bool(changes)
        show(f"{a} ~ {b}", describe_diff(texts[a], texts[b]))
        show("    features compared", ", ".join(checked))
        show("    features that differ", changes or "none")
    show("Pairs with a feature difference", f"{differing}/{len(found)}")
    print("Interpretation: the word list is complete, so any clause outside the listed lines is the same in both.")
    print("Limits: this compares two texts. It cannot say which text the parties signed.")


# 9. Classify version status
NAME_AFTER = re.compile(r"\s*(?!(?:Title|Name|By|BY|Its|Date|Printed|TITLE|NAME|DATE)\b)[A-Z][\w.'’-]*")
NEXT_LABEL = r"(?:By|BY|Per|PER|Signature|SIGNATURE|Title|TITLE|Name|NAME|PRINTED|Its|ITS|Date|DATE)\b"
# A signature label followed directly by a rule, another label, a redaction or nothing. Without a colon only a
# rule or a second signature label counts, because "MARKED BY [***]" and "BOUND BY ITS TERMS" are ordinary text.
UNFILLED = re.compile(rf"\b(?:By|BY|Per|PER|Signature|SIGNATURE)\s*:\s*(?=_{{3,}}|-{{3,}}|\[\*|c/s|{NEXT_LABEL}|\Z)"
                      r"|\b(?:By|BY|Signature|SIGNATURE)\s+(?=_{3,}|-{3,}|(?:By|BY|Signature|SIGNATURE)\b)"
                      r"|\(please print\)\s*(?=\n)")
SIGNING_LABEL = re.compile(r"\b(?:By|BY|Per|PER|Signature|SIGNATURE)\s*:|\bIN WITNESS WHEREOF\b")
PERSON_TITLE = re.compile(r"\b(?:President|Vice|Chief|CEO|CFO|CTO|VP|V\.P\.|Officer|Manager|Counsel|Chairman|Director|"
                          r"Secretary|Representative)\b", re.I)
PRINTED_NAME = re.compile(r"\b(?:Name:?|By:)[ \t]+(?!(?:please|and|of|or|Title|Name|By|Its|Date)\b)[A-Z][a-z]+ [A-Z]|"
                          r",\s*(?:President|Vice President|CEO|CFO)\b")


def around(text, start, end):
    """About 300 characters each side after padding is squeezed: columns are kept apart by long gaps."""
    return " ".join(text[max(0, start - 2000):start].split())[-300:] + " " + " ".join(text[start:end + 2000].split())[:300]


def version_status(name, text):
    # We can describe the marks in this copy. We can't authenticate the signatures from plain text.
    def result(status, evidence, lines, strength, limitation, request=""):
        return {"file": name, "version_status": status, "evidence": evidence, "line_numbers": joined(lines),
                "evidence_strength": strength, "limitation": limitation, "evidence_to_request": request}

    if text is None:
        return result("UNKNOWN", "text could not be decoded", [], "none",
                      "Undecoded is not empty; fix the encoding first", "file in a known encoding")
    if not text.strip():
        return result("EMPTY", "no characters", [], "confirmed", "The intended content is unknown",
                      "original file, or confirmation that none exists")
    text = without_footers(text)

    markers = [m for m in (re.search(r"INTERNAL CIRCULAR", text[:500]),
                           re.search(r"\bis not an agreement\b", text, re.I)) if m]
    if markers and not SIGNING_LABEL.search(text):
        return result("NOT_AN_AGREEMENT", f"{len(markers)} of 2 markers: circular title, own statement",
                      [line_at(text, m.start()) for m in markers],
                      "strong" if len(markers) == 2 else "weak", "Markers are specific to this pack")
    if legal_features(text)["draft"]:
        marker = re.search(r"\bDRAFT\b|NOT FOR EXECUTION", text, re.I)
        return result("DRAFT_MARKED", "draft marker in the text", [line_at(text, marker.start())], "confirmed",
                      "The marker is certain; whether this text was later signed is not known",
                      "signed copy, or confirmation that this draft was never signed")

    named, unnamed, illegible, dated = [], [], [], False
    for mark in MARK.finditer(text):
        line = line_at(text, mark.start())
        if "ILLEGIBLE" in mark.group():
            illegible.append(line)
        elif NAME_AFTER.match(text, mark.end()):
            named.append(line)
        else:
            unnamed.append(line)
            continue
        near = around(text, mark.start(), mark.end())
        dated = dated or bool(dates_in(near)[0] or PERSON_TITLE.search(near))
    blanks = list(UNFILLED.finditer(text))
    blank_lines = [line_at(text, m.start()) for m in blanks]
    counts = (f"{len(named)} named marks, {len(illegible)} illegible marks, {len(unnamed)} marks without a name, "
              f"{len(blanks)} blank or redacted signature labels")
    if named or illegible:
        if not dated:
            return result("UNKNOWN", f"{counts}; no date or title near a mark", named + illegible, "weak",
                          "A mark alone does not show who signed or when", "execution page with names and dates")
        partial = len(named) < 2 or unnamed or illegible or blanks
        limitation = "A conformed /s/ is typed by whoever prepared the text, not proof of an authentic signature"
        if partial:
            limitation = "Partial: a signature is missing, redacted, unnamed or illegible. " + limitation
        return result("PARTLY_SIGNED" if partial else "EXECUTED_INDICATED", f"{counts}; date or title present",
                      named + illegible + unnamed + blank_lines, "weak" if partial else "strong", limitation,
                      "execution page showing every party's signature" if partial else "")
    label_lines = [line_at(text, m.start()) for m in SIGNING_LABEL.finditer(text)]
    if blanks or unnamed or label_lines:
        # A typed name or date beside a blank line is part of the form. It is never counted as a signature.
        spots = blanks or list(SIGNING_LABEL.finditer(text))
        near = [around(text, m.start(), m.end()) for m in spots]
        typed = any(PRINTED_NAME.search(part) or dates_in(part)[0] for part in near)
        return result("SIGNATURE_BLOCK_UNFILLED", f"{counts}; typed name or date near the block: {'yes' if typed else 'no'}",
                      unnamed + blank_lines + label_lines, "weak" if typed or unnamed or not blanks else "strong",
                      "A signed original may exist: ink signatures and seals do not survive text extraction",
                      "signed copy or execution page")
    if re.search(r"[a-z,]$", text.rstrip()):
        return result("UNKNOWN", "no signature block; text stops in the middle of a sentence",
                      [line_at(text, len(text.rstrip()))], "weak", "The missing end may hold the signature block",
                      "complete document including the execution page")
    return result("APPARENTLY_FINAL_NO_SIGNATURE", "no draft marker and no signature block", [], "weak",
                  "Absence of a draft marker is not evidence of signing", "signed copy or execution page")


def inspect_versions(documents):
    section("L2.16", "VERSION STATUS", "A draft or unsigned text must not be quoted as the agreed one.")
    rows = [version_status(name, doc["text"]) for name, doc in documents.items()]
    show("Documents examined", len(rows))
    for status in STATUSES:
        affected(status, [r["file"] for r in rows if r["version_status"] == status], len(rows))
    groups = agreement_groups({name: doc["text"] for name, doc in documents.items()})
    show("Distinct agreement groups per status", {status: count for status in STATUSES
         if (count := count_agreements([r["file"] for r in rows if r["version_status"] == status], groups))})
    print("Interpretation: EXECUTED_INDICATED means the text shows signature marks. It does not mean valid, current "
          "or authoritative. AUTHORITATIVE is never assigned by code; the data owner decides it.")
    print("Limits: /s/ is typed text. A blank line in a text copy does not prove the original is unsigned.")
    show("Report", "results/version_status.csv, results/plots/version_status.png")
    return rows


# 10. Record relationships for review
def relationship(file_a, file_b, kind, evidence, differences, candidate, reason, treatment, uncertainty, request=""):
    return {"file_a": file_a, "file_b": file_b, "relationship_type": kind, "evidence": evidence,
            "material_differences": differences, "canonical_candidate": candidate, "canonical_reason": reason,
            "recommended_indexing_treatment": treatment, "remaining_uncertainty": uncertainty,
            "evidence_to_request": request, "human_approval_required": "yes"}


def pair_relationship(p, texts, status, lines):
    a, b = p["file_a"], p["file_b"]
    evidence = (f"{p['class']}; jaccard {p['jaccard']:.4f}, containment {p['containment']:.4f}, "
                f"longest shared run {p['run']} words")
    differences = describe_diff(texts[a], texts[b])
    changes = feature_changes(texts[a], texts[b])[0]
    if changes:
        differences += "; features: " + ", ".join(f"{key} {value}" for key, value in changes.items())
    registered = [name for name in (a, b) if lines[name]]
    drafts = [name for name in (a, b) if status[name] == "DRAFT_MARKED"]
    if p["class"] in ("byte identical", "same decoded text", "formatting only"):
        candidate = registered[0] if len(registered) == 1 else ""
        reason = ("Text is the same, so the choice affects traceability only; this name is the one the register uses"
                  if candidate else "The register does not single out one copy")
        return relationship(a, b, p["class"] + " copy", evidence, differences, candidate, reason,
                            "Propose indexing one copy and keeping the other name as an alias",
                            "Why the second copy exists is not recorded",
                            "confirmation that the second file is a copy and not a separate agreement")
    if len(drafts) == 1 and p["containment"] >= DUPLICATE_CONTAINMENT:
        other = b if drafts[0] == a else a
        return relationship(a, b, f"{drafts[0]} is a marked draft of the same text", evidence, differences, other,
                            f"Provisional: no draft marker{' and registered' if lines[other] else ''}. Its own status is "
                            f"{status[other]}, so it is not established as executed or authoritative",
                            "Propose holding the marked draft out of answers; index the other only with its status shown",
                            "No signed copy is in the pack. Absence of a draft marker is not evidence of signing",
                            "signed copy or execution page, and which version was signed")
    return relationship(a, b, p["class"], evidence, differences, "", "Similarity does not show which text governs",
                        "Keep both until read", "Relationship not established by scores",
                        "how the two documents relate")


def build_relationships(pairs, party_links, embedded, texts, status, lines, view):
    # An amendment can sit inside the same file. Keep its location so a passage can be tied to the
    # right paper.
    groups = [[pair_relationship(p, texts, status, lines)] for p in pairs if p["class"]]
    scores = {(p["file_a"], p["file_b"]): p for p in pairs}
    for link in party_links:
        p = scores[link["file_a"], link["file_b"]]
        groups.append([relationship(
            link["file_a"], link["file_b"], link["type"],
            f"{link['shared']} party name in both openings that is equal once company words such as Inc or LLC are ignored; {link['counterparties_crossed']} counterparties and "
            f"{link['dates_crossed']} opening dates in common; containment {p['containment']:.4f}; "
            f"{p['exclusive']} five-word sequences found in this pair only",
            f"opening dates {' '.join(link['dates_a']) or 'none'} / {' '.join(link['dates_b']) or 'none'}", "",
            "Not versions of one text, so there is nothing to choose between", "Index both, each under its own identity",
            "Same name does not prove the same legal entity", "confirmation of the legal entity in each agreement")])
    register_shape = {item["file"]: item["relationship"] for item in view}
    for name, items in embedded.items():
        rows = []
        own_numbers = {item["number"] for item in items}  # other files number their own amendments
        for item in items:
            missing = [n for n in range(1, item["number"]) if n not in own_numbers]
            if missing:
                doubt = (f"The title is number {item['number']}. Whether number {joined(missing)} exists is UNVERIFIED: "
                         f"it is not in this file")
                request = f"the list of amendments: number {joined(missing)}, or confirmation that it does not exist"
            elif not item["has_terms"]:
                doubt = "Only the title is here. Whether the terms were ever in this file is unknown"
                request = "the text of the announced amendment, or confirmation that it does not exist"
            else:
                doubt = "Whether every party signed the later instrument needs reading"
                request = "execution pages of the later instrument"
            rows.append(relationship(
                name, f"{name} from line {item['line']}", f"embedded {item['kind']}" if item["has_terms"] else f"announced {item['kind']}, terms absent",
                f"title at line {item['line']}, signature marks at lines {joined(item['mark_lines']) or 'none'}; parent "
                f"date cited {' '.join(item['cited']) or 'none'}, "
                f"{'found' if item['cited_in_file'] else 'not found'} earlier in this file",
                f"operative changes at lines {joined(item['operative_lines']) or 'none found'}; "
                f"dates not in the earlier text {' '.join(item['new_dates']) or 'none'}", "",
                "Original and later instrument are both needed; neither replaces the other",
                "Keep one source file, label passages by instrument and date",
                doubt, request))
        groups.append(rows)
    for name, shape in register_shape.items():
        if shape not in ("several agreement IDs", "one agreement ID, repeated row"):
            continue
        several = shape == "several agreement IDs"
        row = relationship(
            name, name, f"one file, {shape}", f"register lines {lines[name]}",
            "not compared; register values are private", "", "One file only, no copy to choose",
            "Map each register row to its instrument before filtering by ID" if several else "Index the file once",
            "Compare the remarks (L2.31) and date roles (L2.22) of these rows; the register does not settle it" if several
            else "Compare the remarks of these rows (L2.31); the owner must say which row is valid",
            "which instrument each register row describes" if several else "reason for the repeated register row")
        # A file with an embedded instrument and several rows is one question for the owner, so one group.
        if name in embedded:
            next(group for group in groups if group[0]["file_b"].startswith(f"{name} from")).append(row)
        else:
            groups.append([row])
    rows = []
    for number, group in enumerate(groups, 1):
        for row in group:
            row["group_id"] = f"G{number:02d}"
            row["register_lines_a"] = lines[row["file_a"]]
            row["register_lines_b"] = lines[row["file_b"].split(" from ")[0]]
            rows.append(row)
    return rows


def show_relationships(rows, total):
    section("L2.17", "RELATIONSHIP REGISTER", "One place to approve or reject each proposed treatment.")
    files = sorted({name for row in rows for name in (row["file_a"], row["file_b"].split(" from ")[0])})
    show("Relationships recorded", len(rows))
    affected("Documents in at least one relationship", files, total)
    for row in rows:
        show(row["group_id"], f"{row['file_a']} / {row['file_b']}: {row['relationship_type']}, "
                              f"candidate {row['canonical_candidate'] or 'none'}")
    print("Interpretation: every row is a proposal. No file was removed, merged or preferred.")
    print("Limits: a related agreement that shares no name, wording or register row is not found.")
    show("Report", "results/document_relationships.csv")


# 11. Plot version status
def plot_versions(rows):
    PLOTS.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid")
    fig, ax = plt.subplots(figsize=(9, 4.5))
    if not rows:
        ax.set_axis_off()
        ax.text(0.5, 0.5, "No documents to classify.", ha="center")
        save_plot(CHART.name)
        return
    counts = Counter(row["version_status"] for row in rows)
    values = [counts[status] for status in STATUSES]
    bars = ax.barh([status.replace("_", " ").capitalize() for status in STATUSES], values, color="#245B80")
    ax.bar_label(bars, padding=5)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, max(values) * 1.12)
    ax.set_xlabel(f"Candidate files (n = {len(rows)})")
    ax.set_title("What the text says about signing\nPartly signed: a signature is missing, unnamed or illegible",
                 fontsize=12, pad=12)
    save_plot(CHART.name)


# 12. Run the inspection and write the reports
def main():
    # A failed run must not leave the previous run's reports looking current.
    for path in (RELATIONSHIPS, VERSIONS, CHART):
        path.unlink(missing_ok=True)
    documents, tables, _, _, _ = load_sources()
    review = RESULTS / "duplicate_review.csv"
    earlier = list(csv.DictReader(io.StringIO(review.read_text(encoding="utf-8")))) if review.is_file() else None

    names, pairs = compare_pairs(documents, read_contract_bytes())
    texts = {name: documents[name]["text"] for name in names}
    inspect_duplicates(names, pairs, earlier)
    inspect_thresholds(pairs)
    inspect_local_overlap(pairs)
    duplicate_keys = {(p["file_a"], p["file_b"]) for p in pairs if p["containment"] >= DUPLICATE_CONTAINMENT}
    party_links, readable = find_party_links(names, texts, duplicate_keys)
    inspect_party_links(names, party_links, readable, pairs)
    inspect_clauses(pairs, texts)
    versions = inspect_versions(documents)

    # Reuse the reconciliation of L2.06. Its own output is already shown by inspect_logical.py.
    copies = [{**p, "same_bytes": p["class"] == "byte identical"} for p in pairs if p["class"]]
    with contextlib.redirect_stdout(io.StringIO()):
        view = inspect_references(documents, tables["register"], copies)[2]
    lines = {item["file"]: item["register_lines"] for item in view}
    status = {row["file"]: row["version_status"] for row in versions}
    embedded = {}
    for name in names:
        items = find_embedded(texts[name])
        if items:
            embedded[name] = items
    relationships = build_relationships(pairs, party_links, embedded, texts, status, lines, view)
    show_relationships(relationships, len(documents))

    save(VERSIONS.name, versions, VERSION_FIELDS)
    save(RELATIONSHIPS.name, relationships, RELATIONSHIP_FIELDS)
    plot_versions(versions)
    check_no_leak(tables)


if __name__ == "__main__":
    main()
