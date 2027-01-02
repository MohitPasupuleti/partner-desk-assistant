"""Answer the desk's frozen test once, after the v1-freeze tag. It saves the answers and does not score them.

    python tools/run_final.py flow --pipeline src.flow:run_flow
    python client/accept.py test --pred results/final/flow.jsonl --name flow

The code comes from the folder you run it in, so the thin baseline can run from a checkout of its own commit.
The answers always go to results/final/ next to this tool. Only counts are printed.
"""
import argparse
import importlib
import json
from pathlib import Path
import subprocess
import sys

from run_golden import accept, answer

ROOT = Path(__file__).resolve().parents[1]


def check_frozen():
    """The official run must use the tagged code, or the recorded commit is wrong."""
    if subprocess.run(["git", "diff", "--quiet", "v1-freeze", "--", "src", "tools", "client"],
                      cwd=ROOT, capture_output=True).returncode:
        raise SystemExit("STOP: there is no v1-freeze tag, or src, tools or client changed after it.")
    if subprocess.run(["git", "status", "--porcelain", "--", "src"],
                      capture_output=True, text=True, check=True).stdout:
        raise SystemExit("STOP: src has uncommitted files in this folder.")


def run(system, pipeline):
    out = ROOT / "results/final" / f"{system}.jsonl"
    if out.exists():
        raise SystemExit(f"STOP: {out.name} already exists. Each system gets one official run.")
    check_frozen()
    sys.path.insert(0, str(Path.cwd()))
    module, _, name = pipeline.partition(":")
    records, _ = answer(getattr(importlib.import_module(module), name),
                        accept.read_jsonl(ROOT / "client/frozen_test.jsonl"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    answered = sum(r["route"] == "answer" for r in records)
    print(f"{len(records)} questions | {answered} answers | {len(records) - answered} declines | results/final/{out.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Answer the desk's frozen test once, after the freeze.")
    parser.add_argument("system", help="flow or thin")
    parser.add_argument("--pipeline", required=True, help="module:name, for example src.flow:run_flow")
    args = parser.parse_args()
    run(args.system, args.pipeline)
