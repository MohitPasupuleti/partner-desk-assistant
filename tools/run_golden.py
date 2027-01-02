"""Send every golden question through the team's pipeline, then score the answers with the client's scorer (R5).

    python tools/run_golden.py thin --pipeline src.run:pipeline

"thin" is the system name used in docs/EVAL_LOG.md. The pipeline is a function, a LangChain runnable or a compiled
LangGraph graph. It receives {"qid", "agreement_id", "question"} and returns {"route", "answer", "citations"}.
"""
import argparse
import importlib
import json
import subprocess
import sys
from pathlib import Path

from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.runnables import Runnable, RunnableLambda
from langsmith import tracing_context

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "client")]
from client import accept  # noqa: E402  src.accept only verifies Flow quotations.


def answer(pipeline, golden):
    """Return one record per question, and the total number of tokens used."""
    if not isinstance(pipeline, Runnable):
        pipeline = RunnableLambda(pipeline)
    # The pipeline must never see the labels or the evidence, or the score means nothing.
    questions = [{k: r[k] for k in ("qid", "agreement_id", "question")} for r in golden]
    # LangSmith would send every question to an outside service, so it stays off whatever .env says.
    # shortcut: one failed question stops the whole run, add retries if rate limits become a problem
    with tracing_context(enabled=False), get_usage_metadata_callback() as usage:
        replies = pipeline.batch(questions, config={"max_concurrency": 4})
    records = [{"qid": q["qid"], "route": r["route"], "answer": r.get("answer", ""), "citations": r.get("citations", [])}
               for q, r in zip(questions, replies)]
    return records, sum(u["total_tokens"] for u in usage.usage_metadata.values())


def main():
    parser = argparse.ArgumentParser(description="Run the golden set through the pipeline and score it.")
    parser.add_argument("system")
    parser.add_argument("--pipeline", required=True, help="module:name, for example src.run:pipeline")
    parser.add_argument("--key", default="golden/golden_set.jsonl")
    args = parser.parse_args()
    golden = accept.read_jsonl(args.key)
    module, _, name = args.pipeline.partition(":")
    records, tokens = answer(getattr(importlib.import_module(module), name), golden)

    out = Path("results/golden") / f"{args.system}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    code = subprocess.run([sys.executable, str(ROOT / "client/accept.py"), "score", "--key", args.key, "--pred", str(out),
                           "--out", str(out.with_suffix(".json"))]).returncode
    print(f"Tokens per question: {tokens / len(golden):.0f}" if tokens else "Tokens per question: none reported")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
