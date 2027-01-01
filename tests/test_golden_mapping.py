"""Validate the evaluation-to-retrieval handoff locally, before scoring.

python tests/test_golden_mapping.py --baseline --csv  # pinned golden commit
python tests/test_golden_mapping.py                   # working golden set
No prediction generation, network calls, or label files written.
"""
import argparse
from collections import Counter
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import retrieve as api
from tools import prepare_labels

BASE = "8d5da9c65ec5ba09142523f38b39e347a1be7d9a"
KEY = ROOT / "golden/golden_set.jsonl"
REPORT = ROOT / "results/golden_mapping_validation.csv"
ALLOWED = {"REGISTER_FITS", "REGISTER_DIFFERS"}


def read_key(baseline):
    if baseline:
        result = subprocess.run(["git", "show", BASE + ":golden/golden_set.jsonl"],
                                cwd=ROOT, capture_output=True)
        if result.returncode:
            raise ValueError("Missing baseline key. Run git fetch origin feature/evaluation.")
        raw = result.stdout
    else:
        raw = KEY.read_bytes()
    return [json.loads(line) for line in raw.decode("utf-8-sig").splitlines() if line.strip()]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(rows, draft, held, inventory, engine):
    """Use the independent draft assignment for answers AND declines."""
    expected = {q["qid"]: q for q in draft}
    retained = set(expected) - set(held)
    require(retained and set(held) <= expected.keys(), "Invalid draft or hold list")
    seen, report = set(), []
    for row in rows:
        qid = row.get("qid")
        require(qid in retained, "Unknown or held question in key")
        require(qid not in seen, f"{qid}: duplicate question")
        seen.add(qid)
        q = expected[qid]
        file = q["source_file"]
        meta = inventory[file]
        number = api.normalize_id(row.get("agreement_id"))
        require(number and number == api.normalize_id(q["agreement_id"]), f"{qid}: ID mismatch")
        question = row.get("question")
        require(isinstance(question, str) and question.strip() and
                question.strip() == q["question"].strip(), f"{qid}: question mismatch")
        require(row.get("expect") in ("answer", "decline"), f"{qid}: invalid route label")
        cited = (row.get("file") or "").replace("\\", "/").split("/")[-1].strip().lower()
        if row["expect"] == "answer" or cited:
            require(cited == file, f"{qid}: unexpected evidence file")

        group, link = engine.links.get(number, (None, None))
        require(group and group == meta["agreement_group"] and engine.files.get(group) == file,
                f"{qid}: blocked or wrong agreement group")
        require(link in ALLOWED and link == meta["register_link"], f"{qid}: register mismatch")
        # The retriever receives no golden ID, expected file, label or quotation.
        with patch.object(api.bm25, "score", wraps=api.bm25.score) as score:
            result = engine.retrieve("mapping-check", number, question)
        require(score.call_count == 1 and score.call_args.kwargs.get("agreement_group") == group,
                f"{qid}: search escaped agreement scope")
        warnings = [link] if link == "REGISTER_DIFFERS" else []
        require(result["status"] in ("retrieved", "no_match") and result["warnings"] == warnings
                and result["agreement_id"] == number and result["scope"] == "LOCAL_ONLY"
                and result["external_model_allowed"] is False, f"{qid}: unexpected response")
        hits = result["passages"]
        require(bool(hits) == (result["status"] == "retrieved") and
                all(p["file"] == file and p["agreement_group"] == group for p in hits),
                f"{qid}: out-of-scope passage")
        report.append((qid, "MATCH", link))
    require(seen == retained, "Missing retained questions: " + ", ".join(sorted(retained - seen)))
    report.extend((qid, "HELD_OUT", "") for qid in held)
    return sorted(report)


def check_blocks(engine):
    """Held questions and blocked register IDs are different populations."""
    blocked = Counter()
    with patch.object(api.bm25, "score", side_effect=AssertionError("Unexpected fallback")) as score:
        for number, (group, reason) in engine.links.items():
            if group is not None:
                continue
            result = engine.retrieve("blocked-check", number, "termination notice")
            require(result["status"] == "needs_review" and result["reason"] == reason
                    and result["passages"] == [], "Blocked reference returned evidence")
            blocked[reason] += 1
        score.assert_not_called()
    return blocked


def csv_report(report):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("qid", "mapping_status", "register_link"))
    writer.writerows(report)
    return out.getvalue()


class MappingTests(unittest.TestCase):
    def setUp(self):
        self.draft = [dict(qid="G01", agreement_id="AGR-0001", question="notice",
                           source_file="doc_0001.txt")]
        self.row = dict(qid="G01", agreement_id="AGR-0001", question="notice",
                        expect="decline", file="", evidence=["private"])
        self.inventory = {"doc_0001.txt": dict(agreement_group="A", register_link="REGISTER_FITS")}
        self.engine = api.Retriever.__new__(api.Retriever)
        self.engine.links = {"AGR-0001": ("A", "REGISTER_FITS")}
        self.engine.files = {"A": "doc_0001.txt"}
        self.engine.index = {}

    def check(self, rows):
        return validate(rows, self.draft, {}, self.inventory, self.engine)

    def test_decline_checks_group_and_rejects_wrong_group(self):
        self.engine.links["AGR-0001"] = ("B", "REGISTER_FITS")
        with self.assertRaisesRegex(ValueError, "wrong agreement group"):
            self.check([self.row])

    def test_missing_duplicate_and_held(self):
        with self.assertRaisesRegex(ValueError, "Missing retained"):
            self.check([])
        with patch.object(api.bm25, "score", return_value={}):
            with self.assertRaisesRegex(ValueError, "duplicate"):
                self.check([self.row, self.row])
        with self.assertRaisesRegex(ValueError, "held question"):
            validate([dict(self.row, qid="G02")], self.draft + [dict(qid="G02")],
                     {"G02": "disputed"}, self.inventory, self.engine)

    def test_no_hit_is_not_a_mapping_error_and_labels_stay_private(self):
        with patch.object(api.bm25, "score", return_value={}), \
                patch.object(self.engine, "retrieve", wraps=self.engine.retrieve) as retrieve:
            report = self.check([self.row])
        retrieve.assert_called_once_with("mapping-check", "AGR-0001", "notice")
        self.assertEqual(csv_report(report), "qid,mapping_status,register_link\nG01,MATCH,REGISTER_FITS\n")

    def test_wrong_id_and_file(self):
        for edit in (dict(agreement_id="AGR-0002"), dict(expect="answer", file="doc_0002.txt")):
            with self.assertRaises(ValueError):
                self.check([dict(self.row, **edit)])

    def test_no_fallback(self):
        self.engine.links = {"AGR-0001": (None, "disputed_reference"),
                             "AGR-0002": (None, "unresolved_reference")}
        self.assertEqual(sum(check_blocks(self.engine).values()), 2)


class LocalMapping(unittest.TestCase):
    baseline = False
    report = None

    def test_all_routes(self):
        if __name__ != "__main__" and (not KEY.is_file() or not (ROOT / "data/index/bm25.json").is_file()):
            self.skipTest("Requires local index and golden set. Run directly with --baseline.")
        rows = read_key(self.baseline)
        draft, held, inventory = prepare_labels.load_questions()
        engine = api.Retriever(ROOT)
        report = validate(rows, draft, held, inventory, engine)
        blocked = check_blocks(engine)
        counts = Counter(link for _, status, link in report if status == "MATCH")
        declines = sum(r["expect"] == "decline" for r in rows)
        if self.baseline:
            self.assertEqual((len(draft), len(rows), declines, len(held)), (48, 39, 12, 9))
            self.assertEqual(counts, Counter(REGISTER_FITS=24, REGISTER_DIFFERS=15))
            self.assertEqual(blocked, Counter(disputed_reference=2, unresolved_reference=1))
        print(f"\nMapped {sum(counts.values())}/{len(rows)} | expected declines {declines} | held out {len(held)}")
        print(f"REGISTER_FITS {counts['REGISTER_FITS']} | REGISTER_DIFFERS {counts['REGISTER_DIFFERS']}")
        print(f"Blocked register IDs {sum(blocked.values())} | fallback searches 0")
        type(self).report = report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true", help="Read Kunal's 8d5da9c key from local Git")
    parser.add_argument("--csv", action="store_true", help="Write the report only after all checks pass")
    args = parser.parse_args()
    LocalMapping.baseline = args.baseline
    result = unittest.main(argv=[sys.argv[0]], verbosity=2, exit=False).result
    if not result.wasSuccessful() or result.skipped or LocalMapping.report is None:
        sys.exit(1)
    if args.csv:
        data = csv_report(LocalMapping.report)
        if REPORT.exists() and REPORT.read_text(encoding="utf-8") != data:
            sys.exit("Different report already exists. Review it before replacing.")
        if not REPORT.exists():
            with REPORT.open("x", encoding="utf-8", newline="") as out:
                out.write(data)
        print(f"Verified {REPORT.name} | {len(LocalMapping.report)} rows")
