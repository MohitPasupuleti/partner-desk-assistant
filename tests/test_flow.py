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
    quote = (
        "Either party may terminate this agreement by giving "
        "thirty days written notice to the other party."
    )

    passage = SimpleNamespace(
        file="doc_0001.txt",
        chunk_id="chunk-1",
    )

    context = SimpleNamespace(
        status="ready_for_local_checks",
        reason="masking_passed",
        passages=[passage],
    )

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
        lambda evidence, question: context,
    )

    monkeypatch.setattr(
        flow.run,
        "get_retriever",
        lambda: SimpleNamespace(
            chunks={
                "chunk-1": {
                    "source_sha256": "test-digest",
                }
            }
        ),
    )

    monkeypatch.setattr(
        flow,
        "source_lines",
        lambda filename, digest: [quote],
    )

    monkeypatch.setattr(
        flow,
        "select_quote",
        lambda context, chunks, mask_text: {
            "file": "doc_0001.txt",
            "quote": quote,
        },
    )

    result = flow.run_flow(
        "demo-4",
        "AGR-1234",
        "What is the termination notice period?",
    )

    assert result["route"] == "answer"
    assert result["answer"] == quote
    assert result["reason"] == "verified_answer"


def test_unverified_quote_declines_after_max_attempts(monkeypatch):
    from types import SimpleNamespace

    calls = {"count": 0}

    quote = "Either party may terminate this agreement by giving thirty days notice."

    context = SimpleNamespace(
        status="ready_for_local_checks",
        reason="masking_passed",
        passages=[
            SimpleNamespace(file="doc_0001.txt", chunk_id="chunk-1")
        ],
    )

    monkeypatch.setattr(
        flow.run, "check_evidence",
        lambda request: SimpleNamespace(status="ready_for_masking", reason="checked"),
    )
    monkeypatch.setattr(
        flow.run, "mask_evidence",
        lambda evidence, question: context,
    )
    monkeypatch.setattr(
        flow.run, "get_retriever",
        lambda: SimpleNamespace(
            chunks={"chunk-1": {"source_sha256": "test-digest"}}
        ),
    )
    monkeypatch.setattr(
        flow, "source_lines",
        lambda filename, digest: [
            "The agreement contains no termination provision."
        ],
    )

    def fake_select(*args):
        calls["count"] += 1
        return {"file": "doc_0001.txt", "quote": quote}

    monkeypatch.setattr(flow, "select_quote", fake_select)

    result = flow.run_flow(
        "demo-5", "AGR-1234", "What is the termination notice period?"
    )

    assert result["route"] == "decline"
    assert result["reason"] == "quote_verification_failed"
    assert calls["count"] == flow.MAX_QUOTE_ATTEMPTS


def test_missing_source_passage_declines(monkeypatch):
    from types import SimpleNamespace

    context = SimpleNamespace(
        status="ready_for_local_checks",
        reason="masking_passed",
        passages=[],
    )

    monkeypatch.setattr(
        flow.run, "check_evidence",
        lambda request: SimpleNamespace(status="ready_for_masking", reason="checked"),
    )
    monkeypatch.setattr(
        flow.run, "mask_evidence",
        lambda evidence, question: context,
    )
    monkeypatch.setattr(
        flow.run, "get_retriever",
        lambda: SimpleNamespace(chunks={}),
    )
    monkeypatch.setattr(
        flow, "select_quote",
        lambda *args: {
            "file": "doc_0001.txt",
            "quote": "Either party may terminate this agreement by giving thirty days notice.",
        },
    )

    result = flow.run_flow(
        "demo-6", "AGR-1234", "What is the termination notice period?"
    )

    assert result["route"] == "decline"
    assert result["reason"] == "quote_verification_failed"
