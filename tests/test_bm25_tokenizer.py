"""Run from the project root with python tests/test_bm25_tokenizer.py."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from bm25_tokenizer import tokenize


class TokenizerTests(unittest.TestCase):
    def test_case_and_punctuation(self):
        self.assertEqual(tokenize("Either party may terminate with 60 days' notice."),
                         ["either", "party", "may", "terminate", "with", "60", "days", "notice"])

    def test_conditions_and_repeated_terms(self):
        self.assertEqual(tokenize("NOT unless except without notice, notice!"),
                         ["not", "unless", "except", "without", "notice", "notice"])

    def test_negation(self):
        self.assertEqual(tokenize("can't won’t cannot isn't"),
                         ["can", "not", "will", "not", "can", "not", "is", "not"])

    def test_project_ids_and_section_numbers(self):
        self.assertEqual(tokenize("AGR-0012 doc_9042 §5.2.1(a)"),
                         ["agr-0012", "doc_9042", "5.2.1", "a"])
        self.assertNotEqual(tokenize("5.2"), tokenize("5.20"))

    def test_same_rules_for_query_and_clause(self):
        self.assertEqual(tokenize("AGR‑1234: 60-day notice, 2.5%"),
                         tokenize("agr-1234 60 day notice 2.5 percent"))
        self.assertEqual(tokenize("1,250,000.50"), ["1250000.50"])

    def test_names_and_unicode(self):
        self.assertEqual(tokenize("O’Neil’s Café"), ["o'neil", "café"])

    def test_empty_and_invalid_input(self):
        self.assertEqual(tokenize(" ..." + "\n\t"), [])
        with self.assertRaises(TypeError):
            tokenize(None)

    def test_local_chunks(self):
        path = ROOT / "data" / "index" / "chunks.jsonl"
        if not path.is_file():
            self.skipTest("Run python src/chunking.py to enable the local corpus test")
        count = total = empty = 0
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                record = json.loads(line)
                self.assertIs(record["external_model_allowed"], False)
                self.assertEqual(record["scope"], "LOCAL_ONLY")
                tokens = tokenize(record["text"])
                empty += int(not tokens)
                total += len(tokens)
                count += 1
        self.assertGreater(count, 0)
        self.assertEqual(empty, 0, "Review punctuation-only chunks before indexing")
        print(f"Local check | {count} chunks | {total:,} BM25 tokens | {empty} empty")


if __name__ == "__main__":
    unittest.main(verbosity=2)
