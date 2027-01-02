"""Step 4E.2: local BM25 -> mask_text integration and regression checks.

From the repository root, with the approved corpus, BM25 index and spaCy model:
    python tests/test_retrieval_masking.py
    python tests/test_retrieval_masking.py --strict

This is a test-only adapter. It does not generate answers, write results or
score the golden set. Never print a passage, register ID or full result.
"""
from collections import Counter
from copy import deepcopy
from importlib.metadata import version
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and Path(__file__).resolve().parent.name != "tests":
    # Also allow running a downloaded copy from the repository root.
    ROOT = Path.cwd()
if not (ROOT / "src/retrieve.py").is_file():
    raise RuntimeError("Run from the partner-desk-assistant repository root.")
sys.path.insert(0, str(ROOT))
from src import llm_log
from src.retrieve import Retriever

QUERIES = {
    "breach": "material breach 60 days written notice",
    "payment": "payment terms fees invoice",
    "amendment": "amendment effective date renewal",
    "termination": "termination notice",
    "confidentiality": "confidentiality obligations",
    "contacts": "notices email address contact phone bank account",
}
TOP_K = 3
STRICT = False
MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
         r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
DAY = r"\d{1,2}(?:st|nd|rd|th)?"
SEP = r"[\s.,-]+"
# Heuristics for the Step 4E comparison, not a full test of legal meaning.
MARKERS = {
    "condition": r"\b(?:not|unless|except|without|neither|nor|shall|must|may|provided that)\b",
    "duration": r"\b\d+\s*(?:(?:calendar|working|business)\s+)?(?:days?|months?|years?|weeks?|hours?)\b",
    "section": r"\b(?:section|clause|article)\s+\d+(?:\.\d+)*\b",
    "calendar": rf"\b(?:{DAY}{SEP}{MONTH}|{MONTH}{SEP}{DAY}){SEP}\d{{4}}\b",
    "numeric_date": r"\b(?:\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})\b",
}
# Observed at 01f595d. Missing entries here after a fix are improvements.
# Each key allows at most ONE loss in the normal run. Strict mode allows zero.
KNOWN = Counter({
    ("doc_7774_013", "section"): 1,
    ("doc_3244_006", "section"): 1,
    ("doc_5589_006", "section"): 1,
    ("doc_4861_023", "section"): 1,
    ("doc_8051_008", "calendar"): 1,
    ("doc_3939_017", "condition"): 1,
    ("doc_5288_036", "condition"): 1,
})


def markers(text, pattern):
    return Counter(re.findall(pattern, text.lower()))


def audit_text(original, masked, totals):
    """Compare occurrences, including repeated terms. Return counts only."""
    lost = Counter()
    for label, pattern in MARKERS.items():
        before = markers(original, pattern)
        totals[label] += sum(before.values())
        missing = before - markers(masked, pattern)
        if missing:
            lost[label] = sum(missing.values())
    return lost


def masked_copy(result, mask_text, cache):
    """Preserve local evidence. Cache only within this validated index snapshot."""
    result_copy = deepcopy(result)
    for p in result_copy["passages"]:
        cid = p["chunk_id"]
        if cid not in cache:
            cache[cid] = mask_text(p["text"])
        p["text"] = cache[cid]
    return result_copy


def require(ok, message):
    # Do not let a failed equality assertion show private dictionary contents.
    if not ok:
        raise AssertionError(message)


def local_only(record):
    return record["scope"] == "LOCAL_ONLY" and record["external_model_allowed"] is False


def check_response(result, group, link, engine):
    require(local_only(result), "Result lost local-only restrictions")
    expected = ["REGISTER_DIFFERS"] if link == "REGISTER_DIFFERS" else []
    require(result["warnings"] == expected, "Unexpected register warnings")
    passages = result["passages"]
    if group is None:
        require(result["status"] == "needs_review" and not passages, "Unresolved ID returned evidence")
        return
    if not passages:
        require(result["status"] == "no_match", "Unexpected empty result")
        return
    require(result["status"] == "retrieved" and len(passages) <= TOP_K, "Unexpected retrieval status or size")
    require(len({p["chunk_id"] for p in passages}) == len(passages), "Duplicate candidate")
    order = [(-p["score"], p["chunk_id"]) for p in passages]
    require(order == sorted(order), "Incorrect ranking order")
    for rank, p in enumerate(passages, 1):
        require(p["rank"] == rank and p["score"] > 0, "Invalid BM25 rank or score")
        require(p["agreement_group"] == group and p["file"] == engine.files[group], "Out-of-scope result")
        require(local_only(p) and p["restrictions"], "Passage lost restrictions")
        require(p["text"] == engine.chunks[p["chunk_id"]]["text"], "Evidence differs from source chunk")
        require(1 <= p["start_line"] <= p["end_line"] and p["instrument"], "Invalid source mapping")


def run_experiment(engine, mask_text):
    """Run the six development probes per register ID. Return only safe metrics."""
    chunks, index = deepcopy(engine.chunks), deepcopy(engine.index)
    masked, topics, totals = {}, {}, Counter()
    for i, (key, (group, link)) in enumerate(engine.links.items()):
        for topic, query in QUERIES.items():
            request = (f"local-{i}-{topic}", key, query)
            result = engine.retrieve(*request, top_k=TOP_K)
            check_response(result, group, link, engine)
            original = deepcopy(result)
            if result["status"] == "retrieved":
                require(mask_text(query) == query, "A development query unexpectedly changed")
            copy = masked_copy(result, mask_text, masked)
            require(result == original, "Masking modified original evidence")
            require(engine.retrieve(*request, top_k=TOP_K) == original, "Repeat search changed")
            counts = topics.setdefault(topic, Counter())
            counts[result["status"]] += 1
            counts["passages"] += len(result["passages"])
            totals["requests"] += 1
            totals["warnings"] += bool(result["warnings"])
            # Restore only the copy's text. Full equality now checks every
            # other field, including ranks, scores, restrictions and offsets.
            for p in copy["passages"]:
                source = chunks[p["chunk_id"]]["text"]
                require(isinstance(p["text"], str) and p["text"].strip(), "Empty masked output")
                totals["changed_appearances"] += p["text"] != source
                p["text"] = source
            require(copy == original, "Metadata, ordering, scores or warnings changed")
    require(chunks == engine.chunks and index == engine.index, "In-memory corpus or index changed")
    for counts in topics.values():
        totals.update(counts)
    totals["files"] = len({chunks[c]["file"] for c in masked})
    totals["distinct"] = len(masked)
    tags, found, losses = Counter(), Counter(), Counter()
    for cid, output in masked.items():
        source = chunks[cid]["text"]
        totals["changed_distinct"] += source != output
        tags.update(re.findall(r"\[REDACTED_([A-Z_]+)\]", output))
        for label, count in audit_text(source, output, found).items():
            losses[cid, label] += count
    return totals, topics, tags, found, losses


def report(totals, topics, tags, found, losses):
    print("\nLocal BM25 + masking | top 3 | development probes only")
    print("spaCy", version("spacy"), "| en_core_web_sm", version("en-core-web-sm"))
    print("Topic               retrieved  review  no_match  passages")
    for name, c in topics.items():
        print(f"{name:19} {c['retrieved']:9} {c['needs_review']:7} {c['no_match']:9} {c['passages']:9}")
    print("Totals:", dict(sorted(totals.items())))
    print("Redaction labels per distinct passage, summed:", dict(sorted(tags.items())))
    print("Markers checked:", dict(found))
    print("Lost markers:", sum(losses.values()), "| new:", sum((losses - KNOWN).values()))
    for (cid, label), count in sorted(losses.items()):
        safe_id = cid if re.fullmatch(r"doc_\d{4}_\d{3}", cid) else "unlisted chunk"
        print(f"REVIEW {safe_id}: {label} x{count}")
    print("Marker checks cannot certify privacy or answer accuracy.", flush=True)


class MarkerTests(unittest.TestCase):
    def test_synthetic_loss_detection(self):
        text = "Section 5.2 may not apply without 30 days notice on 31 December 2026."
        self.assertFalse(audit_text(text, text, Counter()))
        self.assertEqual(audit_text(text, "may not apply [REDACTED_PERSON]", Counter()),
                         Counter(section=1, condition=1, duration=1, calendar=1))


class LocalIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROOT / "data/index/bm25.json").is_file():
            if __name__ != "__main__":
                raise unittest.SkipTest("Local BM25 index required")
            raise RuntimeError("Missing BM25 index. Build the approved corpus, chunks and index first.")
        try:
            from src.mask import mask_text
        except (ImportError, OSError):
            raise RuntimeError("Use the project .venv with spaCy and en_core_web_sm installed.") from None
        cls.mask = staticmethod(mask_text)
        cls.engine = Retriever(ROOT)

    def test_synthetic_contact_and_source_copy(self):
        result = {"passages": [{"chunk_id": "example", "text": "Email desk@example.com within 30 days."}]}
        before = deepcopy(result)
        output = masked_copy(result, self.mask, {})
        self.assertEqual(result, before)
        self.assertEqual(output["passages"][0]["text"], "Email [REDACTED_EMAIL] within 30 days.")

    def test_empty_unknown_and_unmatched(self):
        valid = next(k for k, (group, _) in self.engine.links.items() if group is not None)
        for key, query, expected in [(valid, "", "no_match"), (valid, "zzunfindabletermzz", "no_match"),
                                     ("bad-id", "notice", "needs_review")]:
            r = self.engine.retrieve("negative", key, query, top_k=TOP_K)
            self.assertEqual(r["status"], expected)
            self.assertTrue(local_only(r) and not r["passages"])

    def test_local_retrieval_then_masking(self):
        self.assertEqual(len(self.engine.links), 41, "Check the approved register snapshot")
        self.assertEqual(len(self.engine.chunks), 702, "Check the Hybrid300 index")
        with patch.object(llm_log, "logged_call", side_effect=RuntimeError("Model calls forbidden")) as logger, \
             patch("socket.socket.connect", side_effect=RuntimeError("Network blocked")) as network:
            try:
                stats, topics, tags, found, losses = run_experiment(self.engine, self.mask)
            except AssertionError:
                raise
            except Exception as exc:
                self.fail(f"Local integration error: {type(exc).__name__}. Private details suppressed.")
            self.assertEqual(logger.call_count + network.call_count, 0)
        report(stats, topics, tags, found, losses)
        # Lock retrieval coverage to the approved baseline, not the number of redactions.
        for field, expected in {"requests": 246, "retrieved": 223, "needs_review": 18, "no_match": 5,
                                "warnings": 84, "passages": 616, "files": 37, "distinct": 353}.items():
            self.assertEqual(stats[field], expected, f"Check baseline change: {field}")
        self.assertGreater(stats["changed_distinct"], 0, "Masker had no effect on real evidence")
        unexpected = losses if STRICT else losses - KNOWN
        self.assertFalse(bool(unexpected), "Marker loss detected. Inspect the REVIEW lines above.")


if __name__ == "__main__":
    if "--strict" in sys.argv:
        STRICT = True
        sys.argv.remove("--strict")
    unittest.main(verbosity=2)
