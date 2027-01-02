"""Checks for the official-run command. Questions and answers here are fictional."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_final

QUESTIONS = [dict(qid=f"T{i}", agreement_id="AGR-0000", question=f"Secret question {i}?") for i in range(3)]
STUB = """def reply(q):
    assert set(q) == {"qid", "agreement_id", "question"}
    if q["qid"] == "T0":
        return dict(route="answer", answer="Yes", citations=[dict(file="doc_0000.txt", quote="five words of made up text")])
    return dict(route="decline", answer="No clause.", citations=[])

def broken(q):
    raise RuntimeError("invalid_source")
"""


def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=folder, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in ("src", "tools", "client"):
        (tmp_path / name).mkdir()
    (tmp_path / "src/code.py").write_text("old = 1\n")
    (tmp_path / "stub_pipeline.py").write_text(STUB)
    (tmp_path / "client/frozen_test.jsonl").write_text("".join(json.dumps(q) + "\n" for q in QUESTIONS))
    git(tmp_path, "init", "-q"), git(tmp_path, "add", "."), git(tmp_path, "commit", "-qm", "x")
    monkeypatch.setattr(run_final, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", list(sys.path))
    yield tmp_path
    sys.modules.pop("stub_pipeline", None)


def test_writes_one_answer_per_question_and_prints_no_question(repo, capsys):
    git(repo, "tag", "v1-freeze")
    run_final.run("flow", "stub_pipeline:reply")
    rows = [json.loads(line) for line in (repo / "results/final/flow.jsonl").open()]
    assert [r["qid"] for r in rows] == ["T0", "T1", "T2"]
    assert [r["route"] for r in rows] == ["answer", "decline", "decline"]
    assert all(set(r) == {"qid", "route", "answer", "citations"} for r in rows)
    shown = capsys.readouterr().out
    assert "3 questions" in shown and "Secret" not in shown and "made up" not in shown


def test_refuses_before_the_freeze(repo):
    with pytest.raises(SystemExit, match="v1-freeze"):
        run_final.run("flow", "stub_pipeline:reply")
    assert not (repo / "results/final").exists()


def test_refuses_code_changed_since_the_freeze(repo):
    git(repo, "tag", "v1-freeze")
    (repo / "src/code.py").write_text("old = 2\n")
    with pytest.raises(SystemExit, match="v1-freeze"):
        run_final.run("flow", "stub_pipeline:reply")
    git(repo, "commit", "-qam", "later change")
    with pytest.raises(SystemExit, match="v1-freeze"):
        run_final.run("flow", "stub_pipeline:reply")


def test_refuses_new_code_that_was_never_committed(repo):
    git(repo, "tag", "v1-freeze")
    (repo / "src/extra.py").write_text("")
    with pytest.raises(SystemExit, match="uncommitted"):
        run_final.run("flow", "stub_pipeline:reply")


def test_never_replaces_an_official_run(repo):
    git(repo, "tag", "v1-freeze")
    run_final.run("flow", "stub_pipeline:reply")
    before = (repo / "results/final/flow.jsonl").read_bytes()
    with pytest.raises(SystemExit, match="already"):
        run_final.run("flow", "stub_pipeline:reply")
    assert (repo / "results/final/flow.jsonl").read_bytes() == before


def test_a_failed_question_saves_nothing(repo):
    git(repo, "tag", "v1-freeze")
    with pytest.raises(RuntimeError, match="invalid_source"):
        run_final.run("flow", "stub_pipeline:broken")
    assert not (repo / "results/final/flow.jsonl").exists()
