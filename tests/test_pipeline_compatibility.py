"""Step 5C. Can tools.run_golden.answer batch requests through local BM25?

With the approved index and project .venv, run from the repository root:
    python tests/test_pipeline_compatibility.py
    python tests/test_pipeline_compatibility.py --csv

The test adapter only finds a short excerpt containing a search term. It does
not settle legal questions, run the production masking flow or score accuracy.
Neither the golden key nor the frozen questions are used. Quotes stay in memory.
"""
import csv
import json
import re
import sys
import unittest
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent if HERE.name == "tests" else Path.cwd()
sys.path.insert(0, str(ROOT))

from langsmith import utils
from src import llm_log
from src.retrieve import Retriever
from tools import run_golden

accept = run_golden.accept
EXPORT = False
FIELDS = ("qid", "agreement_id", "question")
PROBE = "Show a passage containing termination or notice."


def make_rows(engine):
    """One probe per register ID plus three controls. Never print these rows."""
    valid = next(k for k, (_, link) in engine.links.items() if link == "REGISTER_FITS")
    cases = [(aid, PROBE) for aid in engine.links]
    cases.extend([(valid, ""), (valid, "zzunfindabletermzz"), ("bad-id", "notice")])
    # Dummy labels let the test detect a runner that passes the answer key.
    return [dict(qid=f"T{i}", agreement_id=aid, question=q, expect="hidden",
                 file="hidden", evidence=["hidden"], labeller_1="hidden", labeller_2="hidden")
            for i, (aid, q) in enumerate(cases)]


def excerpt(passage, salt, index):
    """Keep the original wording and take at most six words on either side."""
    text = passage["text"]
    words = list(re.finditer(r"\S+", text))
    for i, word in enumerate(words):
        if re.fullmatch(r"(notice|termination)[.,:;]?", word.group(), re.I):
            start = words[max(0, i - 6)].start()
            end = words[min(len(words) - 1, i + 6)].end()
            cite = {"file": passage["file"], "quote": text[start:end]}
            return cite if accept.quote_in_file(salt, index, cite)[0] else None
    return None


class CompatibilityError(AssertionError):
    """Only fixed, public diagnostics may be displayed."""


def check(condition, message):
    # Avoid dumping input rows, IDs or quotations into a failed assertion.
    if not condition:
        raise CompatibilityError(message)


def exercise():
    engine = Retriever(ROOT)
    key, index = accept.load_key()  # Client quote verifier only.
    rows = make_rows(engine)
    inputs = {r["qid"]: {k: r[k] for k in FIELDS} for r in rows}
    seen = {}
    lock = Lock()

    def adapter(request):
        qid = request["qid"]
        check(request == inputs.get(qid), "Unexpected fields or changed question")
        check(not utils.tracing_is_enabled(), "Tracing must be disabled")
        result = engine.retrieve(**request, top_k=3)
        for item in [result, *result["passages"]]:
            check(item["scope"] == "LOCAL_ONLY" and item["external_model_allowed"] is False,
                  "Local-only restriction missing")

        # Temporary conservative policy for this test, not a final decline rule.
        reply = dict(route="decline", answer="No verified excerpt for this probe.", citations=[])
        reason = result["status"]
        if result["warnings"]:
            reason = "warning"
        elif result["status"] == "retrieved":
            reason = "no_excerpt"
            for passage in result["passages"]:
                cite = excerpt(passage, key["salt"], index)
                if cite:
                    reason = "verified"
                    reply = dict(route="answer", answer=cite["quote"], citations=[cite])
                    break
        with lock:
            check(qid not in seen, "Duplicate input")
            seen[qid] = (reason, reply)
        return reply

    replies, tokens = run_golden.answer(adapter, rows)
    check(tokens == 0, "Unexpected model token usage")
    check(len(seen) == len(replies) == len(rows), "Missing or extra replies")
    for row, reply in zip(rows, replies):
        qid = row["qid"]
        check(reply == dict(qid=qid, **seen[qid][1]), "Runner changed a reply or its order")

    # Replace only the disk read. Keep the client's actual format validation.
    with patch.object(accept, "read_jsonl", return_value=json.loads(json.dumps(replies))):
        checked = accept.load_pred("in_memory", list(inputs))
    for reply in checked.values():
        cites = reply["citations"]
        if reply["route"] == "answer":
            check(len(cites) == 1 and accept.quote_in_file(key["salt"], index, cites[0])[0],
                  "Client could not verify the quotation")
        else:
            check(not cites, "Decline contains a citation")
    check([seen[r["qid"]][0] for r in rows[-3:]] == ["no_match", "no_match", "needs_review"],
          "Empty, unmatched or invalid-ID control changed")

    counts = Counter(reason for reason, _ in seen.values())
    check(counts == Counter(verified=24, warning=14, needs_review=4, no_match=2),
          "Routing changed from the f316c46 baseline. Review the data and adapter.")
    return {
        "requests": len(rows),
        "validated_replies": len(checked),
        "answers": sum(r["route"] == "answer" for r in replies),
        "declines": sum(r["route"] == "decline" for r in replies),
        "verified_quotes": counts["verified"],
        "declines_warning": counts["warning"],
        "declines_needs_review": counts["needs_review"],
        "declines_no_match": counts["no_match"],
    }


def save_counts(stats):
    # A standalone copy writes alongside itself. In tests/ use the project results folder.
    folder = ROOT / "results" if HERE.name == "tests" else HERE
    folder.mkdir(exist_ok=True)
    dest = folder / "pipeline_compatibility.csv"
    tmp = NamedTemporaryFile(mode="w", newline="", encoding="utf-8", dir=folder, delete=False)
    try:
        with tmp:
            writer = csv.writer(tmp, lineterminator="\n")
            writer.writerow(["metric", "count"])
            writer.writerows(stats.items())
        Path(tmp.name).replace(dest)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    print("Saved", dest.name)


class PipelineCompatibility(unittest.TestCase):
    def test_batch_with_local_retrieval(self):
        if not (ROOT / "data/index/bm25.json").is_file():
            if __name__ == "__main__":
                self.fail("Missing approved local BM25 index. Check the project root and local setup.")
            self.skipTest("Local BM25 index unavailable")
        with patch.object(llm_log, "logged_call", side_effect=RuntimeError("Model blocked")) as calls, \
             patch("socket.socket.connect", side_effect=RuntimeError("Network blocked")) as network:
            try:
                stats = exercise()
            except CompatibilityError:
                raise
            except (Exception, SystemExit) as exc:
                raise AssertionError(f"Local compatibility check failed: {type(exc).__name__}") from None
            self.assertEqual(calls.call_count + network.call_count, 0)
        stats.update(logged_model_calls=calls.call_count, socket_connect_attempts=network.call_count)
        print("\nLocal interface checks only:", stats)
        if EXPORT:
            save_counts(stats)


if __name__ == "__main__":
    if "--csv" in sys.argv:
        EXPORT = True
        sys.argv.remove("--csv")
    unittest.main(verbosity=2)
