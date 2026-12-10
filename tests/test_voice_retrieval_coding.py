"""R40 coding-turn injection: configured retrieval sources reach the ACP prompt.

The integrated tests record the real `session/prompt` params that leave the runner
(VoiceTaskRunner -> _launch -> _run_prompt -> AcpClient.request). Only the child is a
fixture. Retrieval itself is real: docs and sqlite sources on disk, no network.
The runner reads config at start, so each test writes config before it builds the runner.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

import hive_planner.voice_task as vt
from hive_planner.voice_acp import AcpClient
from hive_planner.voice_bot import voice_bot_config_path

from voice_turn_support import make_repo, make_runner, wait_task_terminal

INSTRUCTION = "Write the word hi to .hive/voice-bot/live-write-check.txt for quokkaprobe"
RETRIEVED_LABEL = "Retrieved reference (from configured sources"


@pytest.fixture
def repo(tmp_path: Path):
    return make_repo(tmp_path)


@pytest.fixture
def open_runner(repo) -> Iterator[Callable[[list[dict[str, Any]] | None], Any]]:
    """Write `retrieval_sources` (or nothing when None), then start a runner that reads it."""
    made: list[Any] = []

    def _open(sources: list[dict[str, Any]] | None):
        if sources is not None:
            path = voice_bot_config_path(repo)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"retrieval_sources": sources}), encoding="utf-8")
        r = make_runner(repo)
        made.append(r)
        return r

    yield _open
    for r in made:
        r.close()


@pytest.fixture
def sent_prompts(monkeypatch) -> list[str]:
    """Record the text of every session/prompt request as it leaves the ACP client."""
    sent: list[str] = []
    original = AcpClient.request

    def spy(self, method, params=None, *args, **kwargs):
        if method == "session/prompt":
            blocks = (params or {}).get("prompt") or []
            sent.append(" ".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict)))
        return original(self, method, params, *args, **kwargs)

    monkeypatch.setattr(AcpClient, "request", spy)
    return sent


def _docs_folder(root: Path, name: str, lines: int) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    body = "\n".join(f"quokkaprobe note {i} from {name}" for i in range(lines))
    (folder / "notes.md").write_text(body + "\n", encoding="utf-8")
    return folder


def _run_ask(runner, client_request_id: str) -> str:
    out = runner.submit(INSTRUCTION, mode="ask", client_request_id=client_request_id)
    assert wait_task_terminal(runner, out["task_id"]) == "completed"
    return out["task_id"]


def test_docs_snippet_reaches_the_wire_prompt(repo, open_runner, sent_prompts):
    docs = _docs_folder(repo.root, "kb", lines=2)
    runner = open_runner([{"name": "kb", "kind": "docs", "target": str(docs)}])

    _run_ask(runner, "r40-wire")

    assert len(sent_prompts) == 1
    prompt = sent_prompts[0]
    assert RETRIEVED_LABEL in prompt
    assert "- [kb] notes.md: quokkaprobe note 0 from kb" in prompt
    assert prompt.index(RETRIEVED_LABEL) < prompt.index(INSTRUCTION)


def test_empty_config_calls_no_source_and_prompt_is_unchanged(repo, open_runner, sent_prompts, monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("retrieve must not run when retrieval_sources is empty")

    # R40: the line builder moved to voice_retrieval (shared with the Moshi turn); patch its call site there.
    import hive_planner.voice_retrieval as vr

    monkeypatch.setattr(vr, "retrieve", boom)
    runner = open_runner(None)

    _run_ask(runner, "r40-empty")

    assert len(sent_prompts) == 1
    assert RETRIEVED_LABEL not in sent_prompts[0]
    assert sent_prompts[0].endswith(INSTRUCTION)


def test_broken_source_is_reported_and_task_still_completes(repo, open_runner, sent_prompts):
    missing_db = repo.root / "no-such.sqlite"
    runner = open_runner(
        [{"name": "kb", "kind": "sqlite", "target": str(missing_db), "sql": "SELECT body FROM facts WHERE :query LIKE '%' || topic || '%'"}]
    )

    _run_ask(runner, "r40-broken")  # completed: a bad source must not fail the task

    prompt = sent_prompts[0]
    assert "- [kb] retrieval failed:" in prompt
    assert prompt.endswith(INSTRUCTION)


def test_sqlite_row_matched_by_instruction_reaches_prompt(repo, open_runner, sent_prompts):
    db = repo.root / "kb.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE facts (topic TEXT, body TEXT)")
    conn.execute("INSERT INTO facts VALUES ('quokkaprobe', 'the quokka rule is seven days')")
    conn.commit()
    conn.close()
    runner = open_runner(
        [{"name": "kb", "kind": "sqlite", "target": str(db), "sql": "SELECT body FROM facts WHERE :query LIKE '%' || topic || '%'"}]
    )

    _run_ask(runner, "r40-sqlite")

    assert "- [kb] body=the quokka rule is seven days" in sent_prompts[0]


def test_total_snippet_cap_is_eight(repo, open_runner):
    sources = []
    for name in ("a", "b", "c"):
        folder = _docs_folder(repo.root, f"src-{name}", lines=6)
        sources.append({"name": name, "kind": "docs", "target": str(folder)})
    runner = open_runner(sources)

    lines = runner._retrieval_lines(INSTRUCTION)

    import hive_planner.voice_retrieval as vr  # the caps are defined here, not in voice_task

    snippet_lines = [ln for ln in lines if "retrieval failed" not in ln]
    assert len(snippet_lines) == vr.RETRIEVAL_TOTAL == 8
    assert sum(1 for ln in snippet_lines if ln.startswith("- [a]")) == vr.RETRIEVAL_PER_SOURCE == 3
