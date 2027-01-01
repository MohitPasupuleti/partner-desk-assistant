from types import SimpleNamespace

from src import flow


def test_invalid_agreement_id_declines_safely():
    result = flow.run_flow("demo-1", "INVALID", "test question")

    assert result["route"] == "decline"
    assert result["citations"] == []
    assert "valid agreement ID" in result["answer"]


def test_graph_compiles():
    graph = flow.build_graph()
    assert graph is not None


def test_unresolved_evidence_declines(monkeypatch):
    monkeypatch.setattr(
        flow.run,
        "check_evidence",
        lambda request: SimpleNamespace(
            status="needs_review",
            reason="evidence_unclear",
        ),
    )

    result = flow.run_flow("demo-2", "AGR-1234", "What is the notice period?")

    assert result["route"] == "decline"
    assert result["citations"] == []


def test_masking_failure_declines(monkeypatch):
    monkeypatch.setattr(
        flow.run,
        "check_evidence",
        lambda request: SimpleNamespace(
            status="ready_for_masking",
            reason="evidence_checked",
        ),
    )
    monkeypatch.setattr(
        flow.run,
        "mask_evidence",
        lambda evidence, question: SimpleNamespace(
            status="needs_review",
            reason="mask_failed",
        ),
    )

    result = flow.run_flow("demo-3", "AGR-1234", "What is the notice period?")

    assert result["route"] == "decline"
    assert result["citations"] == []


def test_verified_quote_returns_answer(monkeypatch):
    monkeypatch.setattr(
        flow.run,
        "check_evidence",
        lambda request: SimpleNamespace(
            status="ready_for_masking",
            reason="evidence_checked",
        ),
    )
    monkeypatch.setattr(
        flow.run,
        "mask_evidence",
        lambda evidence, question: SimpleNamespace(
            status="ready_for_local_checks",
            reason="masking_passed",
        ),
    )
    monkeypatch.setattr(
        flow.run,
        "get_retriever",
        lambda: SimpleNamespace(chunks=[]),
    )
    monkeypatch.setattr(
        flow,
        "select_quote",
        lambda context, chunks, mask_text: {
            "file": "doc_0001.txt",
            "quote": (
                "Either party may terminate this agreement by giving "
                "thirty days written notice to the other party."
            ),
        },
    )

    result = flow.run_flow(
        "demo-4",
        "AGR-1234",
        "What is the termination notice period?",
    )

    assert result["route"] == "answer"
    assert result["citations"]
    assert "thirty days" in result["answer"]
