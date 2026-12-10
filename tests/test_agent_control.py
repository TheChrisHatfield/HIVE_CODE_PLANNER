from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from hive_planner.launcher.agent_control import (
    ACTIONS,
    AgentControlServer,
    call_live_launcher,
    dispatch_app_action,
    temp_control_path,
)


@pytest.fixture(autouse=True)
def _isolate_default_hive_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "_isolated_hive_root"
    empty.mkdir(exist_ok=True)
    monkeypatch.setattr("hive_planner.runtime_paths.default_hive_root", lambda: empty)


class _Panel:
    def __init__(self) -> None:
        self.listening = False
        self.muted = False
        self.calls: list[bool] = []
        self.mute_calls: list[bool] = []
        self.ended = 0

    def apply_mic(self, start: bool) -> str | None:
        self.calls.append(bool(start))
        self.listening = bool(start)
        if not start:
            self.apply_mute(False)
        return None

    def apply_mute(self, muted: bool) -> None:
        self.muted = bool(muted)
        self.mute_calls.append(self.muted)

    def _end_call(self) -> None:
        self.ended += 1
        self.listening = False
        self.apply_mute(False)


class _Ctrl:
    def __init__(self) -> None:
        self.mic_active = False
        self.speaker_muted = False
        self.mic_calls: list[bool] = []
        self.refuse_stop = False

    def on_mic(self, start: bool) -> str | None:
        self.mic_calls.append(bool(start))
        if not start:
            if self.refuse_stop:
                return "The call is still shutting down. Try the mic again in a moment."
            self.mic_active = False
            self.speaker_muted = False
            return None
        self.mic_active = True
        return None

    def mic_connecting(self) -> bool:
        return False

    def notice_feed(self) -> tuple[int, str | None, bool]:
        return (0, None, False)

    def submit_typed(self, text: str):
        return type("R", (), {"ok": True, "message": text})()


class _App:
    def __init__(self) -> None:
        self.root = None
        self.voice_panel = _Panel()
        self.voice_controller = _Ctrl()
        self.config = type("Cfg", (), {"active_project": ""})()
        self.home_runs: list[str] = []

    def _home_action_command(self, action_id: str):
        if action_id != "ci_check":
            return None

        def _run() -> None:
            self.home_runs.append(action_id)

        return _run


def test_toggle_hangs_up_when_worker_live_and_panel_not_listening() -> None:
    app = _App()
    app.voice_panel.listening = False
    app.voice_panel.muted = True
    app.voice_controller.mic_active = True
    app.voice_controller.speaker_muted = True
    app.voice_controller.refuse_stop = True
    payload = dispatch_app_action(app, "voice.toggle", {})
    assert payload["ok"] is False
    assert payload["error"] == "call_still_shutting_down"
    assert app.voice_panel.calls == []
    assert app.voice_controller.mic_calls == [False]
    assert app.voice_panel.muted is True


def test_hangup_refuses_when_already_not_listening_but_worker_live() -> None:
    app = _App()
    app.voice_panel.listening = False
    app.voice_panel.muted = True
    app.voice_controller.mic_active = True
    app.voice_controller.speaker_muted = True
    app.voice_controller.refuse_stop = True
    payload = dispatch_app_action(app, "voice.hangup", {})
    assert payload["ok"] is False
    assert payload["error"] == "call_still_shutting_down"
    assert payload["speak_now"] is False
    assert payload["muted"] is True
    assert payload["listening"] is True
    assert app.voice_panel.calls == []
    assert app.voice_controller.mic_calls == [False]


def test_hangup_retries_stop_and_clears_mute_when_leftover_worker_exits() -> None:
    app = _App()
    app.voice_panel.listening = False
    app.voice_panel.muted = True
    app.voice_controller.mic_active = True
    app.voice_controller.speaker_muted = True
    payload = dispatch_app_action(app, "voice.hangup", {})
    assert payload["ok"] is True
    assert app.voice_controller.mic_active is False
    assert app.voice_panel.muted is False
    assert payload["muted"] is False
    assert app.voice_controller.mic_calls == [False]


def test_mute_toggle_uses_controller_muted_when_panel_icon_is_off() -> None:
    app = _App()
    app.voice_panel.muted = False
    app.voice_controller.speaker_muted = True

    def apply_mute(muted: bool) -> None:
        app.voice_panel.muted = bool(muted)
        app.voice_panel.mute_calls.append(app.voice_panel.muted)
        app.voice_controller.speaker_muted = app.voice_panel.muted

    app.voice_panel.apply_mute = apply_mute  # type: ignore[method-assign]
    payload = dispatch_app_action(app, "voice.mute", {})
    assert payload["ok"] is True
    assert app.voice_panel.mute_calls == [False]
    assert payload["muted"] is False


def test_live_speak_now_ignores_leftover_mic_active() -> None:
    app = _App()
    app.voice_panel.listening = False
    app.voice_controller.mic_active = True
    payload = dispatch_app_action(app, "voice.live", {})
    assert payload["listening"] is True
    assert payload["speak_now"] is False
    assert payload["cue"] is None


def test_end_call_refuses_when_moshi_worker_still_live() -> None:
    app = _App()
    app.voice_controller.mic_active = True
    app.voice_controller.speaker_muted = True
    app.voice_panel.muted = True
    payload = dispatch_app_action(app, "voice.end_call", {})
    assert payload["ok"] is False
    assert payload["error"] == "call_still_shutting_down"
    assert payload["speak_now"] is False
    assert payload["muted"] is True
    assert app.voice_panel.ended == 1


def test_mute_uses_panel_apply_mute() -> None:
    app = _App()
    app.voice_panel.listening = True
    payload = dispatch_app_action(app, "voice.mute", {})
    assert payload["ok"] is True
    assert payload["muted"] is True
    assert app.voice_panel.mute_calls == [True]
    payload = dispatch_app_action(app, "voice.mute", {"muted": False})
    assert payload["muted"] is False
    assert app.voice_panel.mute_calls == [True, False]


def test_talk_uses_panel_apply_mic() -> None:
    app = _App()
    payload = dispatch_app_action(app, "voice.talk", {})
    assert payload["ok"] is True
    assert payload["speak_now"] is True
    assert "Speak now" in str(payload["cue"])
    assert app.voice_panel.calls == [True]


def test_unknown_action_is_refused() -> None:
    payload = dispatch_app_action(_App(), "shell.run", {})
    assert payload["ok"] is False
    assert payload["error"] == "agent_action_unknown"


def test_home_ci_check_runs_handler() -> None:
    app = _App()
    payload = dispatch_app_action(app, "launcher.home", {"action_id": "ci_check"})
    assert payload["ok"] is True
    assert app.home_runs == ["ci_check"]


def test_http_plane_round_trip(tmp_path: Path, monkeypatch) -> None:
    sidecar = tmp_path / "agent-control.json"
    monkeypatch.setenv("HIVE_AGENT_CONTROL_FILE", str(sidecar))
    app = _App()
    server = AgentControlServer(tmp_path, lambda action, args: dispatch_app_action(app, action, args))
    server.start()
    try:
        live = call_live_launcher(tmp_path, live=True)
        assert live["ok"] is True
        talked = call_live_launcher(tmp_path, action="voice.talk", arguments={})
        assert talked["ok"] is True
        assert talked["speak_now"] is True
        catalog = call_live_launcher(tmp_path, catalog=True)
        ids = {row["id"] for row in catalog["actions"]}
        assert ids == set(ACTIONS)
        talk = next(row for row in catalog["actions"] if row["id"] == "voice.talk")
        assert "speech-child" in talk["description"]
        assert "Moshi call" not in talk["description"]
    finally:
        server.stop()


def test_two_hive_roots_use_different_temp_sidecars(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("HIVE_AGENT_CONTROL_FILE", raising=False)
    monkeypatch.setattr(
        "hive_planner.launcher.agent_control.tempfile.gettempdir",
        lambda: str(tmp_path / "tmp"),
    )
    left = tmp_path / "checkout"
    right = tmp_path / "portable"
    left.mkdir()
    right.mkdir()
    assert temp_control_path(left) != temp_control_path(right)
    from hive_planner.launcher.agent_control import write_control_docs

    write_control_docs(left, {"pid": os.getpid(), "port": 1, "token": "a", "hive_root": str(left.resolve())})
    write_control_docs(right, {"pid": os.getpid(), "port": 2, "token": "b", "hive_root": str(right.resolve())})
    assert temp_control_path(left).read_text(encoding="utf-8") != temp_control_path(right).read_text(encoding="utf-8")


def test_discover_accepts_portable_gui_under_checkout(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("HIVE_AGENT_CONTROL_FILE", raising=False)
    monkeypatch.setattr("hive_planner.launcher.agent_control.pid_alive", lambda _pid: True)
    monkeypatch.setattr(
        "hive_planner.launcher.agent_control.tempfile.gettempdir",
        lambda: str(tmp_path / "tmp"),
    )
    checkout = tmp_path / "repo"
    portable = checkout / "dist" / "HivePlannerPortable"
    portable.mkdir(parents=True)
    from hive_planner.launcher.agent_control import discover_control, write_control_docs

    write_control_docs(
        portable,
        {
            "pid": os.getpid(),
            "port": 9,
            "token": "t",
            "hive_root": str(portable.resolve()),
        },
    )
    doc = discover_control(checkout)
    assert doc is not None
    assert doc.get("ambiguous") is not True
    assert Path(doc["hive_root"]).resolve() == portable.resolve()


def test_call_without_gui_is_launcher_not_running(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("HIVE_AGENT_CONTROL_FILE", str(tmp_path / "missing.json"))
    payload = call_live_launcher(tmp_path, live=True)
    assert payload["ok"] is False
    assert payload["error"] == "launcher_not_running"


def test_pid_alive_current_process() -> None:
    from hive_planner.launcher.agent_control import pid_alive

    assert pid_alive(os.getpid()) is True
    assert pid_alive(0) is False
    assert pid_alive(-1) is False


def test_pid_alive_swallows_kill_systemerror(monkeypatch) -> None:
    from hive_planner.launcher.agent_control import pid_alive

    def boom(_pid: int, _sig: int) -> None:
        raise SystemError("<built-in function kill> returned a result with an exception set")

    monkeypatch.setattr("hive_planner.launcher.agent_control.os.name", "posix")
    monkeypatch.setattr("hive_planner.launcher.agent_control.os.kill", boom)
    assert pid_alive(os.getpid()) is False


def test_discover_does_not_raise_when_pid_check_fails(tmp_path: Path, monkeypatch) -> None:
    from hive_planner.launcher.agent_control import discover_control, inspect_runtime_view, write_control_docs

    def boom(_pid: int) -> bool:
        raise SystemError("<built-in function kill> returned a result with an exception set")

    monkeypatch.setenv("HIVE_AGENT_CONTROL_FILE", str(tmp_path / "agent-control.json"))
    write_control_docs(
        tmp_path,
        {"pid": os.getpid(), "port": 9, "token": "t", "hive_root": str(tmp_path.resolve())},
    )
    monkeypatch.setattr("hive_planner.launcher.agent_control.pid_alive", boom)
    assert discover_control(tmp_path) is None
    view = inspect_runtime_view(tmp_path)
    assert view["ok"] is True
    assert view["instances"] == []
    assert view["speech_label"] == "Moshi-RAG q8"
    assert view["speech_hive_owned"] is False
    assert view["speech_launch_kind"] is None
    assert view["speech_child_aligned"] is True


def test_inspect_runtime_flags_hive_q8_when_config_is_personaplex(tmp_path: Path, monkeypatch) -> None:
    from hive_planner.config import RepoPaths
    from hive_planner.launcher.agent_control import inspect_runtime_view
    from hive_planner.voice_bot import VoiceBotConfig, save_voice_bot_config

    src = tmp_path / "src"
    src.mkdir()
    save_voice_bot_config(
        RepoPaths(root=tmp_path),
        VoiceBotConfig(
            speech_child="personaplex",
            personaplex_src=str(src),
            personaplex_weights=str(tmp_path / "w.safetensors"),
            personaplex_mimi=str(tmp_path / "m.safetensors"),
            personaplex_tokenizer=str(tmp_path / "t.model"),
        ),
    )

    class FakeServer:
        running = True
        _launch_kind = "moshi_q8"

    monkeypatch.setattr("hive_planner.voice_moshi_server.SERVER", FakeServer())
    view = inspect_runtime_view(tmp_path)
    assert view["speech_label"] == "PersonaPlex"
    assert view["speech_hive_owned"] is True
    assert view["speech_launch_kind"] == "moshi_q8"
    assert view["speech_child_aligned"] is False
    assert "want_pythonpath" in view
    assert str(src) in view["want_pythonpath"]


def test_inspect_runtime_falls_back_to_hive_personaplex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive_planner.launcher.agent_control import inspect_runtime_view

    hive = tmp_path / "HIVE"
    hive.mkdir()
    cfg_dir = hive / ".hive" / "voice-bot"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "config.json").write_text(
        json.dumps(
            {
                "speech_child": "personaplex",
                "personaplex_src": "C:/src",
                "personaplex_weights": "C:/w.safetensors",
                "personaplex_mimi": "C:/m.safetensors",
                "personaplex_tokenizer": "C:/t.model",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("hive_planner.runtime_paths.default_hive_root", lambda: hive)
    project = tmp_path / "proj"
    project.mkdir()
    view = inspect_runtime_view(project)
    assert view["speech_label"] == "PersonaPlex"
    assert view["speech_child"] == "personaplex"
