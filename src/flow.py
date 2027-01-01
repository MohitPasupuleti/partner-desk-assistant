
"""LangGraph orchestration for the local R3 ClauseCheck pipeline.

Uses the existing R3 evidence, masking and extractive functions.
No external model calls. All evidence processing stays local.
"""

from typing import TypedDict, Any

from langgraph.graph import StateGraph, START, END

from . import run
from .extractive import select_quote, source_lines
from .accept import verify_quote


MAX_QUOTE_ATTEMPTS = 2


class FlowState(TypedDict, total=False):
    qid: str
    agreement_id: str
    question: str
    evidence: Any
    context: Any
    reply: dict
    route: str
    reason: str


def validate_input(state: FlowState):
    """Accept only qid, agreement_id and question."""
    try:
        request = run.request_fields({
            "qid": state.get("qid"),
            "agreement_id": state.get("agreement_id"),
            "question": state.get("question"),
        })
        return {**request, "route": "continue", "reason": "input_valid"}
    except (ValueError, TypeError, KeyError):
        return {"route": "decline", "reason": "invalid_request"}


def retrieve_evidence(state: FlowState):
    """Run R3's local evidence and provenance checks."""
    try:
        request = {
            "qid": state["qid"],
            "agreement_id": state["agreement_id"],
            "question": state["question"],
        }
        evidence = run.check_evidence(request)
        return {
            "evidence": evidence,
            "route": evidence.status,
            "reason": evidence.reason,
        }
    except Exception:
        return {"route": "needs_review", "reason": "evidence_check_failed"}


def mask_evidence(state: FlowState):
    """Use R3's local masking gate."""
    try:
        context = run.mask_evidence(
            state["evidence"],
            state["question"],
        )
        return {
            "context": context,
            "route": context.status,
            "reason": context.reason,
        }
    except Exception:
        return {"route": "needs_review", "reason": "privacy_masking_failed"}


def select_evidence_quote(state: FlowState):
    """Select and independently verify a quote before returning an answer."""
    try:
        context = state["context"]
        retriever = run.get_retriever()

        for attempt in range(1, MAX_QUOTE_ATTEMPTS + 1):
            citation = select_quote(
                context,
                retriever.chunks,
                run._mask_checked,
            )

            if citation is None:
                return {
                    "route": "decline",
                    "reason": "no_verified_relevant_quote",
                }

            # Find the original source associated with this citation.
            matching_passage = next(
                (
                    passage for passage in context.passages
                    if passage.file == citation["file"]
                ),
                None,
            )

            if matching_passage is None:
                continue

            source = retriever.chunks.get(matching_passage.chunk_id)

            if not source:
                continue

            # Read the original agreement using its validated source digest.
            original_lines = source_lines(
                citation["file"],
                source["source_sha256"],
            )
            original_text = "\n".join(original_lines)

            verification = verify_quote(
                quote=citation["quote"],
                source_text=original_text,
                cited_file=citation["file"],
                expected_file=matching_passage.file,
            )

            if not verification["valid"]:
                continue

            reply = run.validate_reply({
                "route": "answer",
                "answer": citation["quote"],
                "citations": [citation],
            })

            return {
                "reply": reply,
                "route": "answer",
                "reason": "verified_answer",
            }

        return {
            "route": "decline",
            "reason": "quote_verification_failed",
        }

    except Exception:
        return {
            "route": "decline",
            "reason": "quote_verification_failed",
        }


def make_decline(state: FlowState):
    """Return a safe decline without citations."""
    messages = {
        "invalid_request":
            "Please provide a valid question ID, agreement ID and question.",
        "invalid_id":
            "Please provide a valid agreement ID.",
        "empty_question":
            "Please provide a question about the agreement.",
        "unresolved_id":
            "Please confirm the agreement reference.",
        "register_difference":
            "The agreement and register differ. Please verify the reference.",
        "no_match":
            "The search found no matching evidence in this agreement.",
        "mask_failed":
            "Privacy masking needs manual review.",
        "changed_condition":
            "Privacy masking changed a contractual condition. Manual review is required.",
        "changed_duration":
            "Privacy masking changed a contractual duration. Manual review is required.",
        "changed_section":
            "Privacy masking changed a section reference. Manual review is required.",
        "changed_calendar":
            "Privacy masking changed a date. Manual review is required.",
        "changed_numeric_date":
            "Privacy masking changed a date. Manual review is required.",
        "no_verified_relevant_quote":
            "I could not verify a sufficiently relevant clause in this agreement.",
        "quote_selection_failed":
            "The evidence needs manual review.",
        "evidence_check_failed":
            "The evidence needs manual review.",
        "privacy_masking_failed":
            "Privacy masking needs manual review.",
        "quote_verification_failed":
        "I could not independently verify the quotation in the original agreement. Manual review is required.",
    }

    reason = state.get("reason", "manual_review")
    message = messages.get(reason, "The evidence needs manual review.")

    reply = run.validate_reply({
        "route": "decline",
        "answer": message,
        "citations": [],
    })

    return {
        "reply": reply,
        "route": "decline",
        "reason": reason,
    }


def build_graph():
    """Build the local-only R3 LangGraph workflow."""
    graph = StateGraph(FlowState)

    graph.add_node("validate_input", validate_input)
    graph.add_node("retrieve_evidence", retrieve_evidence)
    graph.add_node("mask_evidence", mask_evidence)
    graph.add_node("select_quote", select_evidence_quote)
    graph.add_node("decline", make_decline)

    graph.add_edge(START, "validate_input")

    graph.add_conditional_edges(
        "validate_input",
        lambda s: (
            "continue" if s.get("route") == "continue"
            else "decline"
        ),
        {
            "continue": "retrieve_evidence",
            "decline": "decline",
        },
    )

    graph.add_conditional_edges(
        "retrieve_evidence",
        lambda s: s.get("route", "needs_review"),
        {
            "ready_for_masking": "mask_evidence",
            "needs_review": "decline",
            "decline": "decline",
        },
    )

    graph.add_conditional_edges(
        "mask_evidence",
        lambda s: s.get("route", "needs_review"),
        {
            "ready_for_local_checks": "select_quote",
            "needs_review": "decline",
            "decline": "decline",
        },
    )

    graph.add_conditional_edges(
        "select_quote",
        lambda s: s.get("route", "decline"),
        {
            "answer": END,
            "decline": "decline",
        },
    )

    graph.add_edge("decline", END)

    return graph.compile()


def safe_result(state: FlowState) -> dict:
    """Return final output without exposing retrieved passage text."""
    reply = state.get("reply", {})

    return {
        "qid": state.get("qid"),
        "route": reply.get("route", "decline"),
        "answer": reply.get("answer", ""),
        "citations": reply.get("citations", []),
        "reason": state.get("reason"),
    }


def run_flow(qid: str, agreement_id: str, question: str) -> dict:
    """Run one request through the compiled graph."""
    graph = build_graph()

    state = graph.invoke({
        "qid": qid,
        "agreement_id": agreement_id,
        "question": question,
    })

    return safe_result(state)
