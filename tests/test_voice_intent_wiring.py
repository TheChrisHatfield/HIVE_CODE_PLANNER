"""M3 (R38): final user transcript -> intent router -> broker, through the real bridge and panel.

Each test drives a real VoiceTaskRunner (ACP turn server from voice_turn_support), a real loopback
bridge, and where named, the real panel HTTP client (`_post_to_bridge`). Only STT is faked
(`FasterWhisperAdapter`), so no model loads. Nothing here proves live Moshi or microphone use (G7/G8).
"""

from __future__ import annotations

import dataclasses
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

import hive_planner.voice_task as voice_task
from hive_planner.launcher.voice_panel_controller import VoicePanelController
from hive_planner.voice_bridge import VoiceBridge
from hive_planner.voice_moshi_lane import MoshiToolBroker
from voice_turn_support import make_repo, make_runner, wait_task_terminal


class _FakeWhisper:
    """Stub STT: returns `TRANSCRIPT` for both the bytes and the file route."""

    TRANSCRIPT = ""

    def __init__(self, model_dir: Any) -> None:
        self.model_dir = model_dir

    def transcribe(self, audio: bytes) -> str:
        return _FakeWhisper.TRANSCRIPT

    def transcribe_file(self, wav_path: Path) -> str:
        assert wav_path.is_file()
        return _FakeWhisper.TRANSCRIPT


@pytest.fixture
def repo(tmp_path: Path):
    return make_repo(tmp_path)


@pytest.fixture
def runner(repo, monkeypatch):
    monkeypatch.setattr(voice_task, "resolve_pinned_model_dir", lambda: repo.root)
    monkeypatch.setattr(voice_task, "FasterWhisperAdapter", _FakeWhisper)
    r = make_runner(repo)
    # voice_layer typed: the Moshi listen gate is not part of this path (it returns None for typed).
    r.config = dataclasses.replace(r.config, stt_provider="faster-whisper", voice_layer="typed")
    yield r
    r.close()


@pytest.fixture
def bridge(runner):
    b = VoiceBridge(runner)
    b.start()
    yield b
    b.close()


def _say(text: str) -> None:
    _FakeWhisper.TRANSCRIPT = text


def _seed_task(runner) -> tuple[str, str]:
    out = runner.submit("hello", client_request_id="m3-seed", mode="ask")
    wait_task_terminal(runner, out["task_id"])
    return out["task_id"], runner.state.coding_tasks[out["task_id"]].context_snapshot_id


def _post_spoken(repo, bridge, client_request_id: str, wav: str) -> tuple[int, dict]:
    (repo.root / wav).parent.mkdir(parents=True, exist_ok=True)
    (repo.root / wav).write_bytes(b"RIFF-fake")
    body = {
        "workspace": str(repo.root),
        "client_request_id": client_request_id,
        "wav_path": wav,
    }
    req = urllib.request.Request(
        f"http://127.0.0.1:{bridge.port}/v1/submit/spoken",
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {bridge.token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_spoken_status_question_runs_read_only_tool_and_creates_no_task(repo, runner, bridge):
    tid, _snap = _seed_task(runner)
    before = len(runner.state.coding_tasks)
    _say(f"check status of task {tid}")

    status, body = _post_spoken(repo, bridge, "m3-read", "rec/m3-read.wav")

    assert status == 200, body
    assert body["intent"] == "tool"
    assert body["status"] == "executed"
    assert body["result"]["task_id"] == tid
    assert len(runner.state.coding_tasks) == before  # no new task from the spoken tool phrase


def test_plain_speech_with_no_pending_approval_still_becomes_a_task(repo, runner, bridge):
    _say("add a test for the parser")

    status, body = _post_spoken(repo, bridge, "m3-plain", "rec/m3-plain.wav")

    assert status == 200, body
    assert "intent" not in body  # the router returned None: the existing task path ran
    assert len(runner.state.coding_tasks) == 1
    (task_id,) = runner.state.coding_tasks
    assert wait_task_terminal(runner, task_id) in ("completed", "failed")


def test_spoken_cancel_waits_then_exact_deny_runs_nothing(repo, runner, bridge):
    tid, _snap = _seed_task(runner)
    before = len(runner.state.coding_tasks)

    _say(f"cancel task {tid}")
    status, pend = _post_spoken(repo, bridge, "m3-cancel", "rec/m3-cancel.wav")
    assert status == 200, pend
    assert pend["intent"] == "tool" and pend["status"] == "pending_approval"
    assert pend["action"].endswith(tid)

    # A bare "approve" while the approval is pending is a re-prompt: nothing runs, approval stays.
    _say("approve")
    status, re = _post_spoken(repo, bridge, "m3-bare", "rec/m3-bare.wav")
    assert status == 200 and re["intent"] == "reprompt"
    assert bridge._moshi_broker is not None and bridge._moshi_broker.pending is not None

    _say(f"deny {pend['action']}")
    status, done = _post_spoken(repo, bridge, "m3-deny", "rec/m3-deny.wav")
    assert status == 200 and done["status"] == "denied"
    assert bridge._moshi_broker.pending is None
    assert len(runner.state.coding_tasks) == before


def test_spoken_approve_with_a_different_label_never_approves(repo, runner, bridge):
    tid, _snap = _seed_task(runner)
    _say(f"cancel task {tid}")
    _post_spoken(repo, bridge, "m3-label-1", "rec/m3-label-1.wav")

    _say(f"approve cancel task {tid}xx")  # a longer id must not match the pending label
    status, body = _post_spoken(repo, bridge, "m3-label-2", "rec/m3-label-2.wav")
    assert status == 200
    assert body["intent"] == "reprompt"
    assert bridge._moshi_broker.pending is not None  # still waiting; the broker did not run it


def test_panel_utterance_path_reaches_the_router_over_the_real_bridge(repo, runner, bridge):
    # Panel (VoicePanelController._submit_recording, the utterance path) -> real loopback HTTP ->
    # runner.submit_spoken -> bridge.spoken_intent -> broker. Only STT is faked.
    tid, _snap = _seed_task(runner)
    panel = VoicePanelController(lambda: repo.root)
    _say(f"check status of task {tid}")

    notice = panel._submit_recording(b"RIFF-fake-utterance", moshi_live_call=True)

    assert notice is not None and "Ran" in notice  # the router's spoken reply, not "Heard you"
    assert len(runner.state.coding_tasks) == 1  # only the seeded task: the utterance made none


def test_panel_utterance_without_tool_intent_keeps_the_task_path(repo, runner, bridge):
    _say("write a short note about the parser")
    panel = VoicePanelController(lambda: repo.root)

    notice = panel._submit_recording(b"RIFF-fake-utterance", moshi_live_call=True)

    assert notice is None  # accepted as a task, as before M3
    (task_id,) = runner.state.coding_tasks
    assert wait_task_terminal(runner, task_id) in ("completed", "failed")


def test_broker_decide_refuses_a_stale_label_and_runs_nothing(runner):
    broker = MoshiToolBroker(runner, workspace=str(runner.paths.root), approval_timeout_s=60)
    try:
        row = broker.propose("cancel_coding_task", {"task_id": "task_aaaaaaaaaaaa"}, requires_approval=True)
        assert row["status"] == "pending_approval"
        stale = broker.decide("approve", label="cancel coding task task_bbbbbbbbbbbb")
        assert stale["status"] == "reprompt"
        assert broker.pending is not None
        assert broker.decide("deny", label=row["action"])["status"] == "denied"
        assert broker.pending is None
    finally:
        broker.close()
