
"""LangGraph orchestration for the local R3 ClauseCheck pipeline.

Uses existing R3 evidence, masking and extractive functions.
No external model calls. All evidence processing stays local.
"""

from typing import TypedDict, Any

from langgraph.graph import StateGraph, START, END
from langsmith import tracing_context

from . import run
from .extractive import select_quote, source_lines
from .accept import verify_quote


MAX_QUOTE_ATTEMPTS = 2


class FlowOperationalError(RuntimeError):
    """Infrastructure or source-integrity failure, not a contractual decline."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


class FlowState(TypedDict, total=False):
    qid: str
    agreement_id: str
    question: str
    evidence: Any
    context: Any
    reply: dict
    route: str
    reason: str


# These failures must not be counted as legitimate contractual declines.
OPERATIONAL_FAILURES = {
    "evidence_check_failed",
    "privacy_masking_failed",
    "unverified_result",
    "invalid_source",
    "quote_selection_failed",
    "quote_verification_failed",
}


def validate_input(state: FlowState):
    """Validate the exact dictionary-based R3 request."""
    try:
        request = run.request_fields(dict(state))
        return {
            **request,
            "route": "continue",
            "reason": "input_valid",
        }
    except (ValueError, TypeError, KeyError):
        return {
            "route": "decline",
            "reason": "invalid_request",
        }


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
        return {
            "route": "needs_review",
            "reason": "evidence_check_failed",
        }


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
        return {
            "route": "needs_review",
            "reason": "privacy_masking_failed",
        }


def select_evidence_quote(state: FlowState):
    """Select and independently verify a quote against its original source."""
    try:
        context = state["context"]
        retriever = run.get_retriever()

        # A rejection belongs to this request only.
        # Keep the same eligible passages.
        rejected = []

        for _ in range(MAX_QUOTE_ATTEMPTS):
            citation = select_quote(
                context,
                retriever.chunks,
                run._mask_checked,
                excluded_quotes=rejected,
            )

            if citation is None:
                if rejected:
                    raise FlowOperationalError("quote_verification_failed")

                return {
                    "route": "decline",
                    "reason": "no_verified_relevant_quote",
                }

            matching_passage = next(
                (
                    passage
                    for passage in context.passages
                    if passage.file == citation["file"]
                ),
                None,
            )

            if matching_passage is None:
                raise FlowOperationalError("invalid_source")

            source = retriever.chunks.get(
                matching_passage.chunk_id
            )

            if not source:
                raise FlowOperationalError("invalid_source")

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

            if verification["valid"]:
                # Preserve the original extracted quotation.
                answer = citation["quote"]

                # Add the warning only when the register differs.
                # getattr provides backward compatibility with
                # test contexts that do not define this attribute.
                if getattr(context, "register_differs", False):
                    answer = (
                        "The register differs from the agreement. "
                        "The agreement says:\n" + answer
                    )

                # Keep the original citation object unchanged.
                reply = run.validate_reply({
                    "route": "answer",
                    "answer": answer,
                    "citations": [citation],
                })

                return {
                    "reply": reply,
                    "route": "answer",
                    "reason": "verified_answer",
                }

            # Exclude rejected quotations from the next attempt.
            rejected.append(citation["quote"])

        raise FlowOperationalError("quote_verification_failed")

    except FlowOperationalError:
        raise

    except Exception:
        raise FlowOperationalError("quote_selection_failed")


def make_decline(state: FlowState):
    """Return a safe decline for legitimate non-answer outcomes."""
    reason = state.get("reason", "manual_review")

    if reason in OPERATIONAL_FAILURES:
        raise FlowOperationalError(reason)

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
        "no_usable_passage":
            "The evidence needs manual review.",
        "multiple_instruments":
            "The agreement contains multiple instruments. Manual review is required.",
        "no_verified_relevant_quote":
            "I could not verify a sufficiently relevant clause in this agreement.",
    }

    message = messages.get(
        reason,
        "The evidence needs manual review.",
    )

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


_compiled_graph = None


def get_graph():
    """Compile the graph once and reuse it."""
    global _compiled_graph

    if _compiled_graph is None:
        _compiled_graph = build_graph()

    return _compiled_graph


def safe_result(state: FlowState) -> dict:
    """Expose exactly the three public evaluation fields."""
    reply = state.get("reply", {})

    result = {
        "route": reply.get("route", "decline"),
        "answer": reply.get(
            "answer",
            "The evidence needs manual review.",
        ),
        "citations": reply.get("citations", []),
    }

    return run.validate_reply(result)


def run_flow(request: dict) -> dict:
    """Run one dictionary-based request through the compiled graph."""
    if not isinstance(request, dict):
        request = {}

    with tracing_context(enabled=False):
        state = get_graph().invoke(request)

    return safe_result(state)
