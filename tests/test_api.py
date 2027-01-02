"""Checks for the desk's local API. Names and agreement numbers in the stand-ins are fictional."""
import json
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

from src import api, flow

ROOT = Path(__file__).resolve().parents[1]
client = TestClient(api.app)
built = pytest.mark.skipif(not (ROOT / "data/index/bm25.json").exists(), reason="Build the local index first")
NAMES = {"AGR-0001": {"acme", "foods"}, "AGR-0002": {"acme", "zenith"}, "AGR-0003": {"orchid"}}


def ask(question):
    return client.post("/ask", json={"question": question})


@pytest.mark.parametrize("question, found", [
    ("Can we leave the Orchid agreement?", ["AGR-0003"]),
    ("Does Acme's deal with Zenith renew?", ["AGR-0002"]),
    ("Does the Acme agreement renew?", ["AGR-0001", "AGR-0002"]),
    ("agr 0001: does it renew?", ["AGR-0001"]),
    ("Does AGR-9999 renew?", ["AGR-9999"]),
    ("Does AGR-0001 match AGR-0002?", ["AGR-0001", "AGR-0002"]),
    ("Does it renew?", []),
])
def test_finds_the_agreement_by_number_or_name(question, found):
    assert api.find_agreements(question, NAMES)[0] == found


def test_asks_which_agreement_without_searching(monkeypatch):
    monkeypatch.setattr(api, "party_names", lambda: NAMES)
    monkeypatch.setattr(flow, "get_graph", lambda: pytest.fail("No agreement was named"))
    reply = ask("Does it renew?").json()
    assert reply["status"] == "not_settled" and reply["answer"] == "Which agreement is this about?"
    both = ask("Does the Acme agreement renew?").json()
    assert "AGR-0001, AGR-0002" in both["reason"]
    assert len(reply["details"]) == len(both["details"]) == 4


@pytest.mark.parametrize("body", [{}, {"question": "  "}, {"question": "x" * 2001}, {"question": 5}])
def test_rejects_a_bad_question(body):
    assert client.post("/ask", json=body).status_code == 422


def test_a_broken_step_is_an_error_and_not_a_decline(monkeypatch):
    class Broken:
        def invoke(self, request):
            raise flow.FlowOperationalError("invalid_source")
    monkeypatch.setattr(api, "party_names", lambda: NAMES)
    monkeypatch.setattr(flow, "get_graph", Broken)
    reply = ask("Does the Orchid agreement renew?")
    assert reply.status_code == 500 and reply.json() == {"detail": "invalid_source"}


def test_refuses_another_host():
    assert client.get("/", headers={"host": "example.com"}).status_code == 400


def test_serves_the_page():
    page = client.get("/")
    assert page.status_code == 200 and "What does the contract say?" in page.text
    assert client.get("/support.js").status_code == 200


@built
def test_answers_with_the_exact_sentence():
    reply = ask("Can we leave the Purolator agreement without giving a reason?").json()
    assert reply["status"] == "answered" and reply["file"] == "doc_2200.txt"
    source = (ROOT / "data/clean/contracts/doc_2200.txt").read_text(encoding="utf-8")
    assert " ".join(reply["quote"].split()) in " ".join(source.split())
    assert reply["quote"] not in reply["answer"] and len(reply["details"]) == 4


@built
def test_says_so_when_nothing_settles_it():
    reply = ask("Does the mPhase agreement stop us selling competing products?").json()
    assert reply["status"] == "not_settled" and "quote" not in reply and reply["reason"]


@built
def test_names_lead_to_the_right_agreement_on_the_golden_set():
    golden = [json.loads(line) for line in (ROOT / "golden/golden_set.jsonl").open(encoding="utf-8")]
    assert all(api.find_agreements(g["question"], api.party_names())[0] == [g["agreement_id"]] for g in golden)


@built
def test_says_when_the_document_was_never_received():
    reply = ask("What does agreement AGR-5905 say?").json()
    assert reply["status"] == "not_settled" and "quote" not in reply
    assert reply["answer"] == "We don't have the document for this agreement."
    unknown = ask("What does agreement AGR-0000 say?").json()
    assert unknown["answer"] == "A person needs to check this one."


@built
def test_every_example_on_the_page_gets_its_outcome():
    page = (ROOT / "web/index.html").read_text(encoding="utf-8")
    examples = re.findall(r"^const Q[123] = '(.+)';$", page, re.M)
    assert [ask(q).json()["answer"].split(".")[0] for q in examples] == [
        "The agreement has a clause on this", "We found no clause that settles this",
        "We don't have the document for this agreement"]
