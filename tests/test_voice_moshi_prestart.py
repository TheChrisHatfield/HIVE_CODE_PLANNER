"""Moshi server autostart at launcher start (prestart), and the single-spawn guard on the server start."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from hive_planner.config import RepoPaths
from hive_planner.launcher.voice_panel_controller import VoicePanelController
from hive_planner.voice_bot import VoiceBotConfig, save_voice_bot_config
from hive_planner.voice_moshi_server import MoshiServerProcess


def _save(root: Path, **fields) -> None:
    save_voice_bot_config(RepoPaths(root=root), VoiceBotConfig(**fields))


def test_prestart_default_gate_is_the_call_gate_that_holds_the_handshake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hive_planner.launcher import voice_panel_controller as vpc

    _save(tmp_path, voice_layer="moshi", moshi_autostart=True)
    used: list[str] = []
    monkeypatch.setattr(vpc, "moshi_call_gate", lambda cfg: used.append("call") or None)
    monkeypatch.setattr(vpc, "moshi_listen_gate", lambda cfg: used.append("listen") or None)
    thread = vpc.VoicePanelController(lambda: tmp_path).prestart_moshi()
    assert thread is not None
    thread.join(5)
    assert used == ["call"]


def test_prestart_runs_the_listen_gate_once_in_moshi_mode(tmp_path: Path):
    _save(tmp_path, voice_layer="moshi", moshi_autostart=True)
    calls: list[object] = []
    ctrl = VoicePanelController(lambda: tmp_path)

    thread = ctrl.prestart_moshi(gate=lambda cfg: calls.append(cfg) or None)

    assert thread is not None
    thread.join(5)
    assert len(calls) == 1
    assert calls[0].voice_layer == "moshi"
    assert ctrl.call_notices == []


def test_prestart_refusal_becomes_a_notice(tmp_path: Path):
    _save(tmp_path, voice_layer="moshi", moshi_autostart=True)
    ctrl = VoicePanelController(lambda: tmp_path)

    ctrl.prestart_moshi(gate=lambda cfg: "moshi_server_timeout").join(5)

    assert len(ctrl.call_notices) == 1
    assert "moshi_server_timeout" in ctrl.call_notices[0]
    assert "try again when you press it" in ctrl.call_notices[0]


def test_prestart_is_skipped_for_typed_voice_layer(tmp_path: Path):
    _save(tmp_path, voice_layer="typed", moshi_autostart=True)
    calls: list[object] = []

    result = VoicePanelController(lambda: tmp_path).prestart_moshi(gate=lambda cfg: calls.append(cfg))

    assert result is None
    assert calls == []


def test_prestart_is_skipped_when_autostart_is_off(tmp_path: Path):
    _save(tmp_path, voice_layer="moshi", moshi_autostart=False)
    calls: list[object] = []

    result = VoicePanelController(lambda: tmp_path).prestart_moshi(gate=lambda cfg: calls.append(cfg))

    assert result is None
    assert calls == []


def test_prestart_runs_prewarm_after_the_gate_passes(tmp_path: Path):
    _save(tmp_path, voice_layer="moshi", moshi_autostart=True)
    order: list[str] = []
    ctrl = VoicePanelController(
        lambda: tmp_path,
        prewarm_fn=lambda url, seconds, stop: order.append(f"prewarm:{seconds}") or 0,
    )

    ctrl.prestart_moshi(gate=lambda cfg: order.append("gate") or None).join(5)

    assert order[0] == "gate"
    assert order[1].startswith("prewarm:")
    assert ctrl.call_notices == []


def test_prestart_skips_prewarm_for_personaplex(tmp_path: Path):
    src = tmp_path / "pp"
    src.mkdir()
    _save(
        tmp_path,
        voice_layer="moshi",
        moshi_autostart=True,
        speech_child="personaplex",
        personaplex_src=str(src),
        personaplex_weights=str(tmp_path / "w.safetensors"),
        personaplex_mimi=str(tmp_path / "m.safetensors"),
        personaplex_tokenizer=str(tmp_path / "t.model"),
    )
    calls: list[str] = []
    ctrl = VoicePanelController(
        lambda: tmp_path,
        prewarm_fn=lambda url, seconds, stop: calls.append("prewarm"),
    )
    ctrl.prestart_moshi(gate=lambda cfg: None).join(5)
    assert calls == []


def test_prestart_skips_prewarm_when_the_gate_refuses(tmp_path: Path):
    _save(tmp_path, voice_layer="moshi", moshi_autostart=True)
    calls: list[str] = []
    ctrl = VoicePanelController(lambda: tmp_path, prewarm_fn=lambda url, seconds, stop: calls.append("prewarm"))

    ctrl.prestart_moshi(gate=lambda cfg: "moshi_server_timeout").join(5)

    assert calls == []


def test_prestart_prewarm_failure_is_silent(tmp_path: Path):
    _save(tmp_path, voice_layer="moshi", moshi_autostart=True)

    def boom(url, seconds, stop):
        raise OSError("refused")

    ctrl = VoicePanelController(lambda: tmp_path, prewarm_fn=boom)
    ctrl.prestart_moshi(gate=lambda cfg: None).join(5)
    assert ctrl.call_notices == []


def test_mic_press_aborts_prewarm_before_the_call_gate_runs(tmp_path: Path):
    _save(tmp_path, voice_layer="moshi", moshi_autostart=True)
    order: list[str] = []
    prewarm_started = threading.Event()

    def slow_prewarm(url, seconds, stop):
        order.append("prewarm-start")
        prewarm_started.set()
        stop.wait(5)
        order.append("prewarm-end")
        return 0

    def gate(cfg, abort=None):
        order.append("gate")
        return "moshi_unreachable"

    ctrl = VoicePanelController(lambda: tmp_path, prewarm_fn=slow_prewarm, listen_gate=gate)
    ctrl.prestart_moshi(gate=lambda cfg: None).join(5)
    assert prewarm_started.wait(5)

    ctrl.on_mic(True)
    ctrl._talk_thread.join(5)

    assert order.index("prewarm-end") < order.index("gate")


def test_prestart_without_a_project_still_runs_the_gate(monkeypatch):
    calls: list[object] = []
    ctrl = VoicePanelController(lambda: None)
    monkeypatch.setattr(
        ctrl, "_listen_config", lambda: VoiceBotConfig(voice_layer="moshi", moshi_autostart=True)
    )
    thread = ctrl.prestart_moshi(gate=lambda cfg: calls.append(cfg) or None)
    assert thread is not None
    thread.join(5)
    assert len(calls) == 1
    assert calls[0].voice_layer == "moshi"


class _SpawnCounter:
    """Fake child: the first spawn marks the server ready, so later callers see it up."""

    def __init__(self) -> None:
        self.spawns = 0
        self.ready = False

    def popen(self, *_args, **_kwargs):
        self.spawns += 1
        self.ready = True

        class _Proc:
            def poll(self):
                return None

            def terminate(self):
                pass

            def wait(self, *_a, **_k):
                return 0

        return _Proc()


def test_concurrent_ensure_calls_spawn_one_server():
    counter = _SpawnCounter()
    server = MoshiServerProcess(
        popen=counter.popen,
        command=lambda url: ["fake-moshi"],
        ready_timeout_s=5.0,
        poll_s=0.01,
    )
    results: list[str | None] = []

    def start() -> None:
        results.append(server.ensure("ws://127.0.0.1:1/api/chat", lambda url: counter.ready))

    threads = [threading.Thread(target=start) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)

    assert counter.spawns == 1
    assert results == [None, None, None, None]
