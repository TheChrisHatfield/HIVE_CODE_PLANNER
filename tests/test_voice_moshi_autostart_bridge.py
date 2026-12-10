"""E3: a Moshi call starts the launcher-owned bridge when none is live (opt-in flag)."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from hive_planner.launcher.voice_panel_controller import VoicePanelController


class _FakeIO:
    def open(self) -> None:
        return None

    def read(self, timeout: float):
        time.sleep(min(timeout, 0.02))
        return None

    def play(self, pcm) -> None:
        return None

    def close(self) -> None:
        return None


class _Proc:
    def __init__(self) -> None:
        self.stdin = type("S", (), {"close": lambda self: None})()

    def poll(self):
        return None

    def wait(self, timeout=None):
        return 0

    def kill(self) -> None:
        return None


class _Spawn:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[list[str]] = []
        self.live = False

    def __call__(self, argv, cwd=None):
        self.calls.append(list(argv))
        if self.fail:
            raise OSError("no python")
        self.live = True  # the spawned bridge answers from now on
        return _Proc()


def _hold_talk(url, io, *, stop, **_kw):
    stop.wait(5.0)
    return {"error": "", "sent_frames": 0}


def _ctrl(root: Path, spawn: _Spawn, *, autostart: bool, talk=_hold_talk) -> tuple[VoicePanelController, list[bool]]:
    talked: list[bool] = []

    def talk_fn(*a, **k):
        talked.append(True)
        return talk(*a, **k)

    ctrl = VoicePanelController(
        lambda: root,
        spawn=spawn,
        talk_fn=talk_fn,
        io_factory=lambda device: _FakeIO(),
        listen_gate=lambda cfg: None,
        autostart_bridge=autostart,
    )
    ctrl.bridge_running = lambda: spawn.live  # type: ignore[method-assign]
    return ctrl, talked


def _end_call(ctrl: VoicePanelController) -> None:
    ctrl.on_mic(False)
    for thread in threading.enumerate():
        if thread.name == "moshi-call":
            thread.join(5)


def _wait_for(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_moshi_call_starts_bridge_when_none_is_live(tmp_path: Path) -> None:
    spawn = _Spawn()
    ctrl, talked = _ctrl(tmp_path, spawn, autostart=True)
    assert ctrl.on_mic(True) is None
    assert _wait_for(lambda: talked)
    assert len(spawn.calls) == 1
    assert spawn.calls[0][-2:] == ["voice-bot", "bridge"]
    _end_call(ctrl)


def test_moshi_call_does_not_spawn_when_bridge_already_live(tmp_path: Path) -> None:
    spawn = _Spawn()
    spawn.live = True
    ctrl, talked = _ctrl(tmp_path, spawn, autostart=True)
    assert ctrl.on_mic(True) is None
    assert _wait_for(lambda: talked)
    assert spawn.calls == []
    _end_call(ctrl)


def test_moshi_call_does_not_spawn_when_autostart_is_off(tmp_path: Path) -> None:
    spawn = _Spawn()
    ctrl, talked = _ctrl(tmp_path, spawn, autostart=False)
    assert ctrl.on_mic(True) is None
    assert _wait_for(lambda: talked)
    assert spawn.calls == []
    _end_call(ctrl)


def test_failed_bridge_start_is_a_notice_and_the_call_still_runs(tmp_path: Path) -> None:
    spawn = _Spawn(fail=True)
    ctrl, talked = _ctrl(tmp_path, spawn, autostart=True)
    assert ctrl.on_mic(True) is None
    assert _wait_for(lambda: talked), "the audio call must still start when the bridge fails"
    assert _wait_for(lambda: any("Bridge did not start (bridge_start_failed)" in n for n in ctrl.call_notices))
    assert any("exited during start" in n or "Could not start" in n for n in ctrl.call_notices)
    _end_call(ctrl)
