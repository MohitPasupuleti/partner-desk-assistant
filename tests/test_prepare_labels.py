"""Tests for tools/prepare_labels.py, on made-up register rows: python tests/test_prepare_labels.py"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import prepare_labels as p


class Fill(unittest.TestCase):
    def test_fills_blanks_and_reports_what_is_unclear(self):
        questions = [dict(qid=f"G{i:02d}", agreement_id="") for i in range(1, 13)]
        questions[3]["agreement_id"] = "AGR-9"
        register = [dict(AGR_ID=a, FILE_REF=f) for a, f in
                    (("AGR-1", "doc_5288.txt"), ("AGR-2", "doc_4861"), ("AGR-3", "doc_2200"), ("AGR-4", "DOC_2200.TXT"))]
        unclear = p.fill(questions, register)
        self.assertEqual([q["agreement_id"] for q in questions[:6]], ["AGR-1"] * 3 + ["AGR-9", "AGR-2", "AGR-2"])
        self.assertEqual(unclear, ["G04", "G07", "G08", "G09", "G10", "G11", "G12"])


if __name__ == "__main__":
    unittest.main()
