"""Edge cases for the identity inspection. Run: python tests/test_identity.py

Every fixture is synthetic and in memory. The client archive is never opened here.
"""

import contextlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import inspect_identity as identity


# 1. Small builders
def prose(label, count):
    """Numbered words, so two labels never share a sequence."""
    return " ".join(f"{label}{number}" for number in range(count))


def compare(*texts):
    documents = {f"doc_{i}.txt": {"text": text} for i, text in enumerate(texts, 1)}
    contents = {name: (doc["text"] or "").encode() for name, doc in documents.items()}
    return identity.compare_pairs(documents, contents)


def status(text):
    row = identity.version_status("doc_1.txt", text)
    return row["version_status"], row["evidence_strength"]


BODY = "This Agreement is between Acme Foods, Inc. and Blue River, LLC. " + prose("term", 200)


# 2. Duplicates
def test_identical_and_formatting_only():
    assert compare(BODY, BODY)[1][0]["class"] == "byte identical"
    pair = compare(BODY, BODY.replace(" ", "\n\n").upper())[1][0]
    assert pair["class"] == "formatting only" and pair["sequence_ratio"] == 1


# One missing “not” can reverse an obligation even when the two passages look almost identical.
def test_one_negation_is_near_duplicate_and_is_listed():
    left = BODY + "\nThe Buyer shall pay. " + prose("tail", 200)
    right = left.replace("shall pay", "shall not pay")
    pair = compare(left, right)[1][0]
    assert pair["class"] == "near duplicate"                  # high score, opposite meaning
    deleted, inserted, spacing = identity.word_diff(left, right)
    assert not deleted and inserted == [("not", 2)] and spacing == 0
    assert identity.feature_changes(left, right)[0] == {"negations": "+not"}


def test_spacing_difference_is_not_a_word_difference():
    assert identity.word_diff("a  b\nc", "a b\nc") == ([], [], 1)


# 3. Local overlap
def test_embedded_section_is_found_by_run_not_by_containment():
    section = prose("clause", 60)
    pair = compare(f"{prose('left', 2000)} {section} {prose('more', 2000)}",
                   f"{prose('right', 2000)} {section} {prose('rest', 2000)}")[1][0]
    assert pair["containment"] < identity.PARTIAL_CONTAINMENT and pair["run"] == 60
    assert pair["class"] == "shared passage" and pair["run_rare_share"] == 1


def test_boilerplate_only():
    common = "governed by and construed in accordance with the laws of the state"
    _, pairs = compare(*(f"{prose(label, 300)} {common} {prose(label + 'x', 300)}" for label in ("p", "q", "r")))
    assert len(pairs) == 3 and not any(p["class"] for p in pairs)
    assert all(p["run"] == 12 and p["run_rare_share"] == 0 and p["exclusive"] == 0 for p in pairs)


def test_longest_run_with_repeated_words():
    words = ["a"] * 12
    assert identity.longest_run(words, identity.positions_of(words)) == (12, 0)
    assert identity.longest_run(["a", "b"], identity.positions_of(["a", "b"])) == (0, 0)  # under five words


# 4. Version status
def test_signed_and_blank_blocks():
    assert status(BODY + "\nBy: /s/ Ann Example Title: President  By: /s/ Bo Sample Title: CEO") == ("EXECUTED_INDICATED", "strong")
    assert status(BODY + "\nBy: ______ Title: ______  By: ______ Title: ______") == ("SIGNATURE_BLOCK_UNFILLED", "strong")
    # One party only, or a mark without a name, is not a complete execution.
    assert status(BODY + "\nBy: By: /s/ Ann Example Title: Title: CEO") == ("PARTLY_SIGNED", "weak")
    assert status(BODY + "\nName:/s/   Title: ______ Signature: ______") == ("SIGNATURE_BLOCK_UNFILLED", "weak")
    # A typed name is part of the form, never a signature.
    assert status(BODY + "\nBy: Ann Example, President") == ("SIGNATURE_BLOCK_UNFILLED", "weak")
    assert status(BODY + "\n/s/ Ann Example " + prose("x", 5))[0] == "UNKNOWN"  # no date and no title
    assert status(BODY + "\nBy: /s/ Ann Example By: /s/ Bo Sample\nSource: X, 8-K, 1/2/2019")[0] == "UNKNOWN"


def test_draft_empty_undecoded_and_no_block():
    signed = "\nBy: /s/ Ann Example Title: President  By: /s/ Bo Sample Title: CEO"
    assert status("DRAFT v2 - NOT FOR EXECUTION\n" + BODY + signed) == ("DRAFT_MARKED", "confirmed")
    assert status("") == status(" \n") == ("EMPTY", "confirmed")
    assert status(None) == ("UNKNOWN", "none")
    assert status(BODY + ".")[0] == "APPARENTLY_FINAL_NO_SIGNATURE"
    assert status(BODY + " and the")[0] == "UNKNOWN"          # cut off before the block
    assert status("INTERNAL CIRCULAR 1\nThis circular is not an agreement.") == ("NOT_AN_AGREEMENT", "strong")


# 5. Instruments and parties
def test_embedded_amendment():
    lines = [f"Line {number} of the agreement dated July 1, 2017." for number in range(12)]
    amendment = ["AMENDMENT NO. 2 TO THE SUPPLY AGREEMENT", "amends the Agreement dated July 1, 2017.",
                 "Section 1 is amended.", "Effective October 1, 2018.", "By: /s/ Ann Example"]
    found = identity.find_embedded("\n".join(lines + amendment))
    assert len(found) == 1 and found[0]["line"] == 13 and found[0]["number"] == 2 and found[0]["kind"] == "amendment"
    assert found[0]["cited_in_file"] and found[0]["new_dates"] == ["2018-10-01"] and found[0]["operative_lines"] == [15]
    assert not identity.find_embedded("\n".join(lines + ["13. ASSIGNMENT AND AMENDMENT RULES", "By: /s/ Ann Example"]))


def test_shared_party():
    texts = {"doc_1.txt": "between Acme Foods, Inc. and Blue River, LLC dated July 1, 2017",
             "doc_2.txt": "between Acme Foods Corp and Green Hill, LLC dated May 3, 2019",
             "doc_3.txt": "between Other Trading Ltd and Zeta Quark, Inc."}
    rows, readable = identity.find_party_links(sorted(texts), texts, set())
    assert readable == 3 and [(r["file_a"], r["file_b"], r["type"]) for r in rows] == [
        ("doc_1.txt", "doc_2.txt", "similar party name, separate agreement")]


# 6. Relationship rows
def test_draft_pair_row_stays_provisional():
    texts = {"doc_1.txt": BODY, "doc_2.txt": "DRAFT - NOT FOR EXECUTION\n" + BODY}
    pair = compare(*texts.values())[1][0]
    lines = {"doc_1.txt": "9", "doc_2.txt": ""}
    kinds = {"doc_1.txt": "SIGNATURE_BLOCK_UNFILLED", "doc_2.txt": "DRAFT_MARKED"}
    view = [{"file": name, "relationship": "one register row", "register_lines": lines[name]} for name in texts]
    rows = identity.build_relationships([pair], [], {}, texts, kinds, lines, view)
    assert len(rows) == 1 and rows[0]["canonical_candidate"] == "doc_1.txt" and rows[0]["register_lines_a"] == "9"
    assert "not established" in rows[0]["canonical_reason"] and rows[0]["evidence_to_request"]
    assert rows[0]["human_approval_required"] == "yes" and set(rows[0]) == set(identity.RELATIONSHIP_FIELDS)


def test_registered_copy_is_the_candidate():
    texts = {"doc_1.txt": BODY, "doc_2.txt": BODY}
    pair, kinds = compare(*texts.values())[1][0], dict.fromkeys(texts, "EXECUTED_MARKS")
    for lines, expected in (({"doc_1.txt": "", "doc_2.txt": "9"}, "doc_2.txt"), ({"doc_1.txt": "9", "doc_2.txt": ""}, "doc_1.txt"),
                            ({"doc_1.txt": "8", "doc_2.txt": "9"}, "")):
        assert identity.pair_relationship(pair, texts, kinds, lines)["canonical_candidate"] == expected


# 7. Nothing to compare
def test_no_documents():
    for texts in ((), ("",), (None, "")):
        names, pairs = compare(*texts)
        assert names == [] and pairs == []
    with contextlib.redirect_stdout(io.StringIO()):
        identity.inspect_duplicates([], [], None)
        identity.inspect_thresholds([])
        identity.inspect_local_overlap([])
        assert identity.inspect_versions({}) == []
        identity.show_relationships([], 0)


def test_announced_amendment_and_numbering():
    body = [f"Ordinary clause number {i} with words." for i in range(12)]
    found = identity.find_embedded("\n".join(body + ["AMENDMENT TO THE SUPPLY AGREEMENT"]))
    assert len(found) == 1 and not found[0]["has_terms"]
    items = lambda number: [{"line": 5, "kind": "amendment", "number": number, "cited": [], "cited_in_file": False,
                             "new_dates": [], "operative_lines": [], "mark_lines": [9], "has_terms": True}]
    names = ["doc_1.txt", "doc_2.txt"]
    rows = identity.build_relationships([], [], {"doc_1.txt": items(2), "doc_2.txt": items(1)}, {}, {},
                                        {name: "" for name in names}, [])
    # Amendment 1 of another file says nothing about amendment 1 of this one.
    assert "UNVERIFIED" in rows[0]["remaining_uncertainty"] and "UNVERIFIED" not in rows[1]["remaining_uncertainty"]


def test_each_reason_for_partly_signed():
    signed = "\nBy: /s/ Ann Example Title: President  By: /s/ Bo Sample Title: CEO"
    assert status(BODY + signed)[0] == "EXECUTED_INDICATED"
    assert status(BODY + "\nBy: /s/ Ann Example Title: President")[0] == "PARTLY_SIGNED"
    assert status(BODY + signed + "\nBy: /s/ [ILLEGIBLE] Title: Clerk")[0] == "PARTLY_SIGNED"
    assert status(BODY + signed + "\nSignature: ______________")[0] == "PARTLY_SIGNED"


if __name__ == "__main__":
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            try:
                test()
                print("PASS", name)
            except Exception as error:
                failed += 1
                print("FAIL", name, type(error).__name__, error)
    raise SystemExit(f"{failed} failed" if failed else 0)
