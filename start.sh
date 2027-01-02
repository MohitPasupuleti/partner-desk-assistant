#!/bin/bash
# Starts ClauseCheck on this computer and opens it in the browser. Run: bash start.sh
set -e
cd "$(dirname "$0")"
URL=http://127.0.0.1:8000
NEEDS="import fastapi, uvicorn, langgraph, langsmith, pandas, matplotlib, seaborn, spacy; spacy.load('en_core_web_sm')"
if curl -s -m 2 $URL | grep -q ClauseCheck; then echo "Already running at $URL"; open $URL 2>/dev/null || true; exit; fi

# Use a Python that already has everything. Otherwise set one up in this folder.
for PY in .venv/bin/python python python3; do "$PY" -c "$NEEDS" 2>/dev/null && break; PY=; done
if [ -z "$PY" ]; then
  for BASE in python3.13 python3.12 python3.11 python3.10 python3; do command -v $BASE >/dev/null && break; done
  echo "Setting up once, with $($BASE --version). This needs the internet and takes a few minutes."
  $BASE -m venv .venv
  PY=.venv/bin/python
  $PY -m pip install -q fastapi uvicorn langgraph langsmith pandas matplotlib seaborn spacy
  $PY -m spacy download en_core_web_sm >/dev/null
fi
if [ ! -f data/index/bm25.json ]; then
  echo "Preparing the 40 agreements. This takes about half a minute."
  for STEP in build_corpus chunking index; do $PY src/$STEP.py >/dev/null; done
fi
(until curl -s -m 2 $URL >/dev/null; do sleep 1; done; echo "Ready: $URL  Press Ctrl+C here to stop."; open $URL 2>/dev/null || true) &
exec $PY -m uvicorn src.api:app --port 8000 --log-level warning
