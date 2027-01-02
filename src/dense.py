"""CPU MiniLM retrieval over verified, agreement-scoped Hybrid300 chunks."""
from collections import defaultdict
from copy import deepcopy
import hashlib
from pathlib import Path

import numpy as np

from . import retrieve as api

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "data/index/all-MiniLM-L6-v2"
MODEL_SHA = "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452"


def normalize(x):
    norms = np.linalg.norm(x, axis=-1, keepdims=True)
    if not np.isfinite(norms).all() or (norms <= 0).any():
        raise ValueError("Invalid embedding")
    return x / norms


def pool(hidden, mask):
    weights = mask[..., None].astype(np.float32)
    return normalize((hidden * weights).sum(axis=1) / weights.sum(axis=1).clip(min=1))


class MiniLM:
    def __init__(self, folder=MODEL):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        path = folder / "onnx/model.onnx"
        if not path.is_file() or not (folder / "tokenizer.json").is_file():
            raise FileNotFoundError("Run python tools/dense_experiment.py --download first")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != MODEL_SHA:
                raise ValueError("Unexpected model file")
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.enable_truncation(max_length=256, stride=32)
        opts = ort.SessionOptions()
        opts.enable_profiling = False
        opts.intra_op_num_threads = 4
        opts.log_severity_level = 3
        if hasattr(ort, "disable_telemetry_events"):
            ort.disable_telemetry_events()
        self.session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])

    def encode(self, texts):
        # Include the tail of long chunks. One normalized mean of window vectors per chunk.
        windows = []
        for i, text in enumerate(texts):
            enc = self.tokenizer.encode(text)
            windows.extend((i, item.ids) for item in [enc, *enc.overflowing])
        windows.sort(key=lambda pair: len(pair[1]))
        sums = np.zeros((len(texts), 384), dtype=np.float32)
        for start in range(0, len(windows), 16):
            batch = windows[start:start + 16]
            inputs = np.zeros((len(batch), len(batch[-1][1])), dtype=np.int64)
            mask = np.zeros_like(inputs)
            for j, (_, ids) in enumerate(batch):
                inputs[j, :len(ids)] = ids
                mask[j, :len(ids)] = 1
            data = dict(input_ids=inputs, attention_mask=mask, token_type_ids=np.zeros_like(inputs))
            hidden = self.session.run(None, {v.name: data[v.name] for v in self.session.get_inputs()})[0]
            if hidden.shape != (*inputs.shape, 384):
                raise ValueError("Unexpected MiniLM output")
            np.add.at(sums, [i for i, _ in batch], pool(hidden, mask))
        return normalize(sums)


class DenseRetriever:
    """Reuse the baseline's verified snapshot, ID resolver and response format."""
    def __init__(self, base, model):
        self.base, self.model = base, model
        self.ids = list(base.chunks)
        self.groups = defaultdict(list)
        texts = []
        for i, cid in enumerate(self.ids):
            p = base.chunks[cid]
            group = p["agreement_group"]
            if (p["scope"] != "LOCAL_ONLY" or p["external_model_allowed"] is not False
                    or base.files[group] != p["file"] or cid != p["chunk_id"]
                    or p["restrictions"]["status"] != "INCLUDE_WITH_RESTRICTIONS"):
                raise ValueError("Ineligible chunk")
            self.groups[group].append(i)
            texts.append(p["text"])
        self.vectors = normalize(model.encode(texts))
        if self.vectors.shape != (len(texts), 384):
            raise ValueError("Wrong index shape")

    def retrieve(self, qid, agreement_id, question, *, top_k=3):
        if type(top_k) is not int or top_k < 1:
            raise ValueError("top_k must be a positive integer")
        if not isinstance(qid, str) or not qid.strip() or not isinstance(question, str):
            raise ValueError("Invalid request")
        number = api.normalize_id(agreement_id)
        group, link = self.base.links.get(number, (None, "unknown_agreement"))
        result = dict(qid=qid, agreement_id=number, status="needs_review", reason=link,
                      warnings=[], passages=[], scope="LOCAL_ONLY", external_model_allowed=False)
        if group is None or link not in ("REGISTER_FITS", "REGISTER_DIFFERS"):
            return result
        if link == "REGISTER_DIFFERS":
            result["warnings"].append(link)
        if not api.bm25.lexer.tokenize(question):
            return dict(result, status="no_match", reason="empty_query")
        rows = self.groups.get(group)
        if not rows:
            raise ValueError("Missing agreement group")
        query = normalize(self.model.encode([question]))[0]
        scores = self.vectors[rows] @ query
        ranked = sorted(zip(rows, scores), key=lambda pair: (-pair[1], self.ids[pair[0]]))
        for rank, (i, score) in enumerate(ranked[:top_k], 1):
            p = self.base.chunks[self.ids[i]]
            if (p["agreement_group"] != group or p["file"] != self.base.files[group]
                    or p["scope"] != "LOCAL_ONLY" or p["external_model_allowed"] is not False
                    or p["restrictions"]["status"] != "INCLUDE_WITH_RESTRICTIONS"):
                raise ValueError("Source or permission changed")
            result["passages"].append(dict(deepcopy(p), rank=rank, score=float(score)))
        return dict(result, status="retrieved", reason=None)
