"""Download public weights separately from the offline retrieval experiment."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
REVISION = "bc57282bc374d33e0d6c4de27f12dc1c2a87f37a"


def download():
    from huggingface_hub import snapshot_download
    snapshot_download("sentence-transformers/all-MiniLM-L6-v2", revision=REVISION,
                      allow_patterns=["tokenizer.json", "onnx/model.onnx"],
                      local_dir=ROOT / "data/index/all-MiniLM-L6-v2", token=False)
    print("Model downloaded. All other commands run offline.")


def offline(event, args):
    # Windows platform.system() reads the local host name when ONNX Runtime loads.
    if event.startswith("socket.") and event != "socket.gethostname":
        raise RuntimeError("Networking disabled for retrieval")


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    for name in ("download", "smoke", "csv"):
        modes.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if args.download:
        download()
        return
    sys.addaudithook(offline)
    os.environ["HF_HUB_OFFLINE"] = "1"
    from src.dense import DenseRetriever, MiniLM
    from tools import bm25_experiment as exp
    model = MiniLM()
    if args.smoke:
        import numpy as np
        a = "The buyer must give thirty days of written notice."
        vectors = model.encode([a, a, "The chef baked a chocolate cake.", "notice " * 340])
        if (vectors.shape != (4, 384) or not np.allclose(np.linalg.norm(vectors, axis=1), 1)
                or vectors[0] @ vectors[1] < .999 or vectors[0] @ vectors[2] >= .999):
            raise RuntimeError("Embedding smoke test failed")
        print("PASS | MiniLM CPU | 384 dimensions | long input checked")
        return
    raw = (ROOT / "golden/golden_set.jsonl").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != exp.KEY_DIGEST:
        sys.exit("Unexpected golden set. Validate the new version first.")
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    base = exp.retrieve.Retriever(ROOT)
    print(f"Encoding {len(base.chunks)} local chunks in memory...", flush=True)
    dense = DenseRetriever(base, model)
    pairs = []
    for row in rows:
        if row["expect"] == "decline":
            continue
        number, question = row["agreement_id"], row["question"]
        hits = [exp.candidates(engine, number, question) for engine in (base, dense)]
        pairs.append(tuple(exp.first_match(h, row["file"], row["evidence"]) for h in hits))
    summary = list(exp.summarize(pairs, "dense"))
    print(f"Retrieval only | {len(pairs)} answerable | {len(rows) - len(pairs)} declines excluded")
    for item in summary:
        item["model_revision"] = REVISION
        print(f"Hit@{item['k']} | BM25 {item['baseline_hits']}/{len(pairs)} | "
              f"MiniLM {item['dense_hits']}/{len(pairs)} | gained {item['gained']} | lost {item['lost']}")
    if args.csv:
        output = ROOT / "results/dense_minilm.csv"
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(summary[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(summary)
        if output.exists():
            if output.read_text(encoding="utf-8") != buf.getvalue():
                sys.exit("Existing report differs. Review before replacing.")
        else:
            with output.open("x", encoding="utf-8", newline="") as dest:
                dest.write(buf.getvalue())
        print("Verified results/dense_minilm.csv")


if __name__ == "__main__":
    main()
