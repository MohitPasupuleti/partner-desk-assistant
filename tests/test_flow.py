
from types import SimpleNamespace

import pytest

from src import flow


def request(qid="demo-1", agreement_id="INVALID", question="test question"):
    return {
        "qid": qid,
        "agreement_id": agreement_id,
        "question": question,
    }


def test_invalid_agreement_id_declines_safely():
    result = flow.run_flow(request())

    assert result["route"] == "decline"
    assert result["citations"] == []
    assert "valid agreement ID" in result["answer"]
    assert set(result) == {"route", "answer", "citations"}


def test_graph_compiles():
    graph = flow.build_graph()
    assert graph is not None


def test_graph_is_reused():
    flow._compiled_graph = None

    first = flow.get_graph()
    second = flow.get_graph()

    assert first is second


def test_unresolved_evidence_declines(monkeypatch):
    monkeypatch.setattr(
        flow.run,
        "check_evidence",
        lambda request: SimpleNamespace(
            status="needs_review",
            reason="evidence_unclear",
        ),
    )

    result = flow.run_flow(
        request("demo-2", "AGR-1234", "What is the notice period?")
    )

    assert result["route"] == "decline"
    assert result["citations"] == []
    assert set(result) == {"route", "answer", "citations"}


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

    result = flow.run_flow(
        request("demo-3", "AGR-1234", "What is the notice period?")
    )

    assert result["route"] == "decline"
    assert result["citations"] == []


def test_verified_quote_returns_answer(monkeypatch):
    quote = (
        "Either party may terminate this agreement by giving "
        "thirty days written notice to the other party."
    )

    passage = flow.run.MaskedPassage(1, "chunk-1", "doc_0001.txt", "main", 1, 1, quote)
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
                    **vars(passage), "scope": "LOCAL_ONLY", "external_model_allowed": False,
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
        lambda context, chunks, mask_text, **kwargs: {
            "file": "doc_0001.txt",
            "quote": quote,
        },
    )

    result = flow.run_flow(
        request(
            "demo-4",
            "AGR-1234",
            "What is the termination notice period?",
        )
    )

    assert result["route"] == "answer"
    assert result["answer"] == quote
    assert len(result["citations"]) == 1
    assert set(result) == {"route", "answer", "citations"}



@pytest.mark.parametrize("has_alternative", [True, False])
def test_retry_uses_another_quote_or_declines(monkeypatch, has_alternative):
    first = "Either party may terminate on 30 days written notice."
    second = "The supplier must give 60 days notice of termination."

    lines = (first, second) if has_alternative else (first,)
    file = "doc_0001.txt"

    passages = tuple(
        flow.run.MaskedPassage(
            i, str(i), file, "main", i, i, text
        )
        for i, text in enumerate(lines, 1)
    )

    context = flow.run.MaskedContext(
        "ready_for_local_checks",
        "checked",
        "days of notice",
        passages,
    )

    chunks = {
        p.chunk_id: dict(
            vars(p),
            scope="LOCAL_ONLY",
            external_model_allowed=False,
            source_sha256="fixture",
        )
        for p in passages
    }

    monkeypatch.setattr(
        flow.run,
        "get_retriever",
        lambda: SimpleNamespace(chunks=chunks),
    )
    monkeypatch.setattr(
        flow.run,
        "_mask_checked",
        lambda s: (s, None),
    )
    monkeypatch.setattr(
        "src.extractive.source_lines",
        lambda *args: lines,
    )
    monkeypatch.setattr(
        flow,
        "source_lines",
        lambda *args: lines,
    )

    checked = []

    def verify(**kwargs):
        checked.append(kwargs["quote"])
        return {"valid": kwargs["quote"] == second}

    monkeypatch.setattr(flow, "verify_quote", verify)

    if has_alternative:
        result = flow.select_evidence_quote({"context": context})

        assert checked == [first, second]
        assert result["route"] == "answer"
        assert result["reply"]["citations"] == [
            {"file": file, "quote": second}
        ]

    else:
        with pytest.raises(flow.FlowOperationalError) as exc_info:
            flow.select_evidence_quote({"context": context})

        assert checked == [first]
        assert exc_info.value.reason == "quote_verification_failed"


def test_unverified_quote_raises_operational_error(monkeypatch):
    calls = {"count": 0}

    quote = (
        "Either party may terminate this agreement by giving "
        "thirty days notice."
    )

    passage = flow.run.MaskedPassage(1, "chunk-1", "doc_0001.txt", "main", 1, 1, quote)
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
            reason="checked",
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
                    **vars(passage), "scope": "LOCAL_ONLY", "external_model_allowed": False,
                    "source_sha256": "test-digest",
                }
            }
        ),
    )
    monkeypatch.setattr(
        flow,
        "source_lines",
        lambda filename, digest: [
            "The agreement contains no termination provision."
        ],
    )

    def fake_select(*args, excluded_quotes):
        assert excluded_quotes == ([quote] if calls["count"] else [])
        candidate = quote if not calls["count"] else quote.replace("thirty", "sixty")
        calls["count"] += 1
        return {
            "file": "doc_0001.txt",
            "quote": candidate,
        }

    monkeypatch.setattr(flow, "select_quote", fake_select)

    with pytest.raises(flow.FlowOperationalError) as error:
        flow.run_flow(
            request(
                "demo-5",
                "AGR-1234",
                "What is the termination notice period?",
            )
        )

    assert error.value.reason == "quote_verification_failed"
    assert calls["count"] == flow.MAX_QUOTE_ATTEMPTS


def test_missing_source_passage_raises_operational_error(monkeypatch):
    context = SimpleNamespace(
        status="ready_for_local_checks",
        reason="masking_passed",
        passages=[],
    )

    monkeypatch.setattr(
        flow.run,
        "check_evidence",
        lambda request: SimpleNamespace(
            status="ready_for_masking",
            reason="checked",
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
        lambda: SimpleNamespace(chunks={}),
    )
    monkeypatch.setattr(
        flow,
        "select_quote",
        lambda *args, **kwargs: {
            "file": "doc_0001.txt",
            "quote": (
                "Either party may terminate this agreement by giving "
                "thirty days notice."
            ),
        },
    )

    with pytest.raises(flow.FlowOperationalError) as error:
        flow.run_flow(
            request(
                "demo-6",
                "AGR-1234",
                "What is the termination notice period?",
            )
        )

    assert error.value.reason == "invalid_source"


def test_evidence_check_exception_raises_operational_error(monkeypatch):
    def fail_check(request):
        raise RuntimeError("simulated retrieval failure")

    monkeypatch.setattr(
        flow.run,
        "check_evidence",
        fail_check,
    )

    with pytest.raises(flow.FlowOperationalError) as error:
        flow.run_flow(
            request(
                "demo-7",
                "AGR-1234",
                "What is the notice period?",
            )
        )

    assert error.value.reason == "evidence_check_failed"


def test_quote_must_be_in_the_eligible_passage_and_instrument(monkeypatch):
    text = "Either party may terminate on thirty days of written notice."
    other = "The agreement shall renew unless a party objects in writing."
    p = flow.run.MaskedPassage(1, "a", "doc_0001.txt", "main", 1, 1, text)
    source = dict(chunk_id="a", file=p.file, instrument="main", start_line=1, end_line=1,
                  scope="LOCAL_ONLY", external_model_allowed=False, source_sha256="fixture", text=text)
    monkeypatch.setattr(flow, "source_lines", lambda *_: [text, other])
    cite = dict(file=p.file, quote=text)
    assert flow._verified(p, {"a": source}, cite)
    assert not flow._verified(p, {"a": source}, dict(cite, quote=other))
    with pytest.raises(flow.FlowOperationalError):
        flow._verified(p, {"a": dict(source, instrument="amendment")}, cite)
