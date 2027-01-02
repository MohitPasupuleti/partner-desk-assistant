"""The desk's page and its API, on this computer only.

    uvicorn src.api:app

Open http://127.0.0.1:8000. The approved agreements may not leave this machine, so do not
start it with --host 0.0.0.0 or put it behind a public address.
"""
from collections import defaultdict
from functools import lru_cache
import re
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from langsmith import tracing_context
from pydantic import BaseModel, StringConstraints

from . import flow, run
from .retrieve import ROOT, normalize_id, register_rows

MAX_FILES_WITH_NAME = 3  # A word found in more agreements than this is not a company's name.
NOTHING_FOUND = {"no_match", "no_verified_relevant_quote"}
SKIPPED = "Skipped. There is nothing to quote."

app = FastAPI(title="ClauseCheck")
# Another website must not reach the local agreements through the visitor's browser.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


def _words(text):
    return set(re.findall(r"[a-z0-9]{3,}", text.lower()))


@lru_cache(maxsize=1)
def party_names():
    """Agreement number -> the words that name its parties. Private, never returned by the API."""
    engine, files = run.get_retriever(), defaultdict(set)
    for chunk in engine.chunks.values():
        for word in _words(chunk["text"]):
            files[word].add(chunk["agreement_group"])
    names = defaultdict(set)
    for key, _, row in register_rows(ROOT):
        names[key] |= {word for word in _words(f"{row['PARTY_A']} {row['PARTY_B']}")
                       if len(files[word]) <= MAX_FILES_WITH_NAME}
    return dict(names)


def find_agreements(question, names):
    """Return (agreement numbers, the words or number that led to them). A tie returns them all."""
    numbers = sorted({normalize_id(m) for m in re.findall(r"\bAGR[-_ ]?[0-9]{4}\b", question, re.I)})
    if numbers:
        return numbers, numbers
    asked = _words(question)
    best = max((len(asked & words) for words in names.values()), default=0)
    if not best:
        return [], []
    found = sorted(key for key, words in names.items() if len(asked & words) == best)
    return found, sorted(asked & set().union(*(names[key] for key in found)))


def _which_agreement(found):
    reason = ("Name one of the companies in it, or give its agreement number." if not found else
              f"More than one fits: {', '.join(found)}. Ask again with one number, or name both companies.")
    return {"status": "not_settled", "answer": "Which agreement is this about?", "reason": reason,
            "details": ["Not needed yet. No agreement was opened.",
                        f"{len(found) or 'No'} agreements fit the question.",
                        "Skipped. We need to know the agreement first.", SKIPPED]}


@app.post("/ask")
def ask(body: Question):
    """Find the agreement, then run the same graph the evaluation scores."""
    found, clues = find_agreements(body.question, party_names())
    if len(found) != 1:
        return _which_agreement(found)
    try:
        with tracing_context(enabled=False):
            state = flow.get_graph().invoke(
                {"qid": "desk", "agreement_id": found[0], "question": body.question})
    except flow.FlowOperationalError as error:
        raise HTTPException(500, error.reason) from None
    reply, passages = flow.safe_result(state), getattr(state.get("context"), "passages", ())
    details = ["Names, emails and phone numbers are hidden before clauses are compared. No AI model is called."
               if passages else "Not needed. No clause was compared.",
               f"{found[0]}, found from: {', '.join(clues)}.",
               f"{len(passages)} passages of the agreement compared with the question."]
    if reply["route"] == "answer":
        citation = reply["citations"][0]
        # The flow puts its warnings before the quote. The page shows the quote on its own card.
        warning = reply["answer"].removesuffix(citation["quote"]).removesuffix("The agreement says:\n").strip()
        return {"status": "answered", "answer": f"The agreement has a clause on this. {warning}".strip(),
                **citation, "agreement": found[0],
                "details": [*details, "The quote is in the file word for word."]}
    if run.get_retriever().links.get(found[0]) == (None, "unresolved_reference"):
        return {"status": "not_settled", "agreement": found[0],
                "answer": "We don't have the document for this agreement.",
                "reason": f"The register lists it, but the file never reached us. {reply['answer']}",
                "details": [*details, SKIPPED]}
    nothing = state["reason"] in NOTHING_FOUND
    return {"status": "not_settled", "agreement": found[0],
            "answer": "We found no clause that settles this." if nothing else "A person needs to check this one.",
            "reason": "There is no sentence we can quote. Treat the question as open, not as a yes." if nothing
            else reply["answer"],
            "details": [*details, SKIPPED]}


app.mount("/", StaticFiles(directory=ROOT / "web", html=True))
