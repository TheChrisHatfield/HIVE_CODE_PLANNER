"""D18: the typed mic stop must not run the bridge submit on the Tk main thread. No mic, no socket."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from hive_planner.launcher.voice_panel_controller import VoicePanelController
from hive_planner.voice_stt import STT_PIN_PROVIDER


class _FakeRecorder:
    def start(self) -> None:
        return None

    def stop(self) -> bytes:
        return b"RIFF-fake-wav"


def _typed_root(tmp_path: Path) -> None:
    path = tmp_path / ".hive" / "voice-bot"
    path.mkdir(parents=True, exist_ok=True)
    (path / "config.json").write_text(
        json.dumps({"stt_provider": STT_PIN_PROVIDER, "voice_layer": "typed"}), encoding="utf-8",
    )


def _wait_until(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_typed_mic_submit_runs_off_the_tk_main_thread(tmp_path: Path, monkeypatch) -> None:
    _typed_root(tmp_path)
    seen: list[tuple[str, threading.Thread]] = []

    def post(route: str, body: dict) -> tuple[int, dict]:
        seen.append((route, threading.current_thread()))
        return 200, {"status": "running", "task_id": "t-9"}

    ctrl = VoicePanelController(lambda: tmp_path, post=post, recorder=_FakeRecorder())
    monkeypatch.setattr(ctrl, "bridge_running", lambda: True)
    assert ctrl.on_mic(True) is None
    assert ctrl.on_mic(False) is None  # the stop returns; the submit is handed off

    assert _wait_until(lambda: bool(seen)), "the submit never reached the bridge"
    route, thread = seen[0]
    assert route == "/v1/submit/spoken"
    assert thread is not threading.main_thread(), "typed mic submit ran on the Tk main thread"


def test_typed_mic_submit_refusal_reaches_the_notice_feed(tmp_path: Path, monkeypatch) -> None:
    _typed_root(tmp_path)

    def post(route: str, body: dict) -> tuple[int, dict]:
        return 409, {"status": "rejected", "message": "bridge refused the recording"}

    ctrl = VoicePanelController(lambda: tmp_path, post=post, recorder=_FakeRecorder())
    monkeypatch.setattr(ctrl, "bridge_running", lambda: True)
    assert ctrl.on_mic(True) is None
    assert ctrl.on_mic(False) is None

    assert _wait_until(lambda: ctrl.notice_feed()[1] is not None), "refusal never reached the panel"
    assert ctrl.notice_feed()[1] == "bridge refused the recording"
    assert ctrl.notice_feed()[2] is False  # mic is off, so the panel may clear "listening"
