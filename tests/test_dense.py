"""Offline synthetic tests. The real model is checked by --smoke."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.dense import DenseRetriever, MiniLM, pool


class Encoder:
    def encode(self, texts):
        vectors = np.zeros((len(texts), 384), dtype=np.float32)
        for i, text in enumerate(texts):
            vectors[i, int(text == "unrelated")] = 1
        return vectors


class DenseTests(unittest.TestCase):
    def setUp(self):
        chunks = {}
        for cid, group, text in [("b", "A", "unrelated"), ("a", "A", "notice"), ("c", "B", "notice")]:
            chunks[cid] = dict(file=group, agreement_group=group, chunk_id=cid, text=text,
                               scope="LOCAL_ONLY", external_model_allowed=False,
                               restrictions={"status": "INCLUDE_WITH_RESTRICTIONS"})
        self.base = SimpleNamespace(chunks=chunks, files={"A": "A", "B": "B"},
                                    links={"AGR-0001": ("A", "REGISTER_DIFFERS"),
                                           "AGR-0002": (None, "disputed_reference")})
        self.engine = DenseRetriever(self.base, Encoder())

    def test_scope_warning_and_cosine(self):
        answer = self.engine.retrieve("q", "agr-0001", "notice")
        self.assertEqual(answer["warnings"], ["REGISTER_DIFFERS"])
        self.assertFalse(answer["external_model_allowed"])
        self.assertEqual([(p["chunk_id"], p["score"]) for p in answer["passages"]],
                         [("a", 1.0), ("b", 0.0)])

    def test_no_fallback_or_embedding(self):
        self.engine.model = None
        for key in ("AGR-0002", "AGR-9999", ""):
            r = self.engine.retrieve("q", key, "notice")
            self.assertEqual((r["status"], r["passages"]), ("needs_review", []))
        self.assertEqual(self.engine.retrieve("q", "AGR-0001", "")["status"], "no_match")

    def test_permission_change(self):
        self.base.chunks["a"]["external_model_allowed"] = True
        with self.assertRaises(ValueError):
            DenseRetriever(self.base, None)
        with self.assertRaises(ValueError):
            self.engine.retrieve("q", "AGR-0001", "notice")

    def test_limit(self):
        with self.assertRaises(ValueError):
            self.engine.retrieve("q", "AGR-0001", "notice", top_k=0)
        self.assertEqual(len(self.engine.retrieve("q", "AGR-0001", "notice", top_k=1)["passages"]), 1)

    def test_ignore_padding(self):
        hidden = np.array([[[3., 0.], [0., 4.], [100., 200.]]])
        np.testing.assert_allclose(pool(hidden, np.array([[1, 1, 0]])), [[.6, .8]])

    def test_long_chunk_tail(self):
        model = MiniLM.__new__(MiniLM)
        long = SimpleNamespace(ids=[1, 1], overflowing=[SimpleNamespace(ids=[2])])
        short = SimpleNamespace(ids=[3], overflowing=[])
        model.tokenizer = SimpleNamespace(encode=lambda s: long if s == "long" else short)
        model.session = SimpleNamespace(get_inputs=lambda: [SimpleNamespace(name="input_ids")],
                                        run=lambda _, data: [np.eye(384, dtype=np.float32)[data["input_ids"]]])
        v = model.encode(["long", "short"])
        np.testing.assert_allclose(v[0, 1:3], np.array([1., 1.]) / np.sqrt(2))
        self.assertAlmostEqual(v[1, 3], 1.)


if __name__ == "__main__":
    unittest.main(verbosity=2)
