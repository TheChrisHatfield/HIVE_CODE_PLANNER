"""HD-I001 boundary inspect ring (R6c)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from hive_planner.launcher.agent_control import (
    AgentControlServer,
    call_inspect,
    call_live_launcher,
    dispatch_app_action,
    temp_control_path,
)
from hive_planner.launcher.inspect_ring import GUI_RING, HIVE_INSPECT_ID, MCP_RING, set_gui_hive_root, span_names
from hive_planner.launcher.voice_panel import VoicePanel
from hive_planner.mcp_server import call_tool


@pytest.fixture(autouse=True)
def _clear_rings() -> None:
    GUI_RING.clear()
    MCP_RING.clear()
    token = HIVE_INSPECT_ID.set(None)
    set_gui_hive_root(None)
    yield
    HIVE_INSPECT_ID.reset(token)
    set_gui_hive_root(None)
    GUI_RING.clear()
    MCP_RING.clear()


class _FakePanel:
    def __init__(self, on_mic=None) -> None:
        self._ending = False
        self._listening = False
        self._muted = False
        self._on_mic = on_mic
        self.calls: list[bool] = []
        self.messages: list[str] = []

    @property
    def listening(self) -> bool:
        return self._listening

    def _alive(self) -> bool:
        return True

    def _refresh_visible_state(self) -> bool:
        return True

    def show_message(self, text: str) -> None:
        self.messages.append(str(text))

    def apply_mute(self, muted: bool) -> None:
        self._muted = bool(muted)

    def apply_mic(self, start: bool) -> str | None:
        if self._on_mic is not None:
            original = self._on_mic

            def tracked(listening: bool):
                self.calls.append(bool(listening))
                return original(listening)

            self._on_mic = tracked
        return VoicePanel.apply_mic(self, start)


class _Ctrl:
    def mic_connecting(self) -> bool:
        return False

    def notice_feed(self) -> tuple[int, str | None, bool]:
        return (0, None, False)


class _App:
    def __init__(self, panel: _FakePanel | None = None) -> None:
        self.root = None
        self.voice_panel = panel or _FakePanel(on_mic=lambda listening: None)
        self.voice_controller = _Ctrl()
        self.config = type("Cfg", (), {"active_project": ""})()


def _parent_of(trace: dict, child_name: str) -> str | None:
    by_id = {item["span_id"]: item for item in trace.get("spans") or []}
    for item in trace.get("spans") or []:
        if item.get("name") == child_name:
            parent = by_id.get(item.get("parent_id"))
            return str(parent.get("name") or "") if parent else None
    return None


def test_dispatch_talk_names_apply_mic_and_on_mic() -> None:
    app = _App()
    payload = dispatch_app_action(app, "voice.talk", {})
    assert payload["ok"] is True
    cid = payload["correlation_id"]
    row = GUI_RING.get(cid)
    assert row is not None
    names = span_names(row)
    assert "apply_mic" in names
    assert "on_mic" in names
    assert _parent_of(row, "on_mic") == "apply_mic"


def test_bare_apply_mic_names_apply_mic() -> None:
    panel = _FakePanel(on_mic=lambda listening: None)
    panel.apply_mic(True)
    row = GUI_RING.newest()
    assert row is not None
    assert "apply_mic" in span_names(row)
    assert "on_mic" in span_names(row)


def test_two_mic_clicks_mint_separate_ids() -> None:
    panel = _FakePanel(on_mic=lambda listening: None)
    panel.apply_mic(True)
    first = GUI_RING.newest()
    panel.apply_mic(False)
    second = GUI_RING.newest()
    assert first is not None and second is not None
    assert first["correlation_id"] != second["correlation_id"]
    assert GUI_RING.get(first["correlation_id"]) is not None


def test_apply_mic_records_exception() -> None:
    def boom(_listening: bool):
        raise RuntimeError("token=super-secret failed")

    panel = _FakePanel(on_mic=boom)
    with pytest.raises(RuntimeError):
        panel.apply_mic(True)
    row = GUI_RING.newest()
    assert row is not None
    assert row.get("exception")
    blob = json.dumps(row)
    assert "super-secret" not in blob


def test_refusal_notice_stays_on_same_id() -> None:
    app = _App(_FakePanel(on_mic=lambda listening: "moshi_unavailable"))
    payload = dispatch_app_action(app, "voice.talk", {})
    assert payload["ok"] is False
    cid = payload["correlation_id"]
    row = GUI_RING.get(cid)
    assert row is not None
    assert row.get("notice") == "moshi_unavailable"
    assert cid == payload["correlation_id"]


def test_ping_does_not_add_a_trace(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    before_gui = GUI_RING.ids()
    before_mcp = MCP_RING.ids()
    reply = call_tool("hive_ping", {"root": str(tmp_path)})
    assert reply.get("ok") is True
    assert GUI_RING.ids() == before_gui
    assert MCP_RING.ids() == before_mcp


def test_two_hive_roots_use_different_temp_files(tmp_path: Path, monkeypatch) -> None:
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


def test_missing_gui_is_launcher_not_running(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("HIVE_AGENT_CONTROL_FILE", raising=False)
    talked = call_live_launcher(tmp_path, action="voice.talk", arguments={})
    assert talked["ok"] is False
    assert talked["error"] == "launcher_not_running"
    traced = call_tool("hive_inspect_trace", {"root": str(tmp_path)})
    assert traced["ok"] is False
    assert traced["error"] == "launcher_not_running"


def test_bad_token_is_unauthorized(tmp_path: Path, monkeypatch) -> None:
    sidecar = tmp_path / "agent-control.json"
    monkeypatch.setenv("HIVE_AGENT_CONTROL_FILE", str(sidecar))
    app = _App()
    server = AgentControlServer(tmp_path, lambda action, args: dispatch_app_action(app, action, args))
    server.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{server.port}/v1/inspect/runtime",
            method="GET",
            headers={"Authorization": "Bearer wrong"},
        )
        with pytest.raises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(req, timeout=5)
        assert caught.value.code == 401
        body = json.loads(caught.value.read().decode("utf-8"))
        assert body["error"] == "unauthorized"
    finally:
        server.stop()


def test_wait_ms_does_not_treat_started_as_failed(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("HIVE_AGENT_CONTROL_FILE", raising=False)
    cid = "started-wait-id"
    GUI_RING.start(cid, "apply_mic", source="ui")
    row = GUI_RING.wait(cid, 80)
    assert row is not None
    assert row["status"] == "started"
    assert row.get("ok") is None
    looked = call_tool("hive_inspect_trace", {"correlation_id": cid, "wait_ms": 50, "root": str(tmp_path)})
    assert looked["ok"] is True
    assert looked["status"] == "started"
    assert looked.get("error") in (None, "")


def test_http_invoke_echoes_correlation_id(tmp_path: Path, monkeypatch) -> None:
    sidecar = tmp_path / "agent-control.json"
    monkeypatch.setenv("HIVE_AGENT_CONTROL_FILE", str(sidecar))
    app = _App()
    server = AgentControlServer(tmp_path, lambda action, args: dispatch_app_action(app, action, args))
    server.start()
    try:
        talked = call_live_launcher(tmp_path, action="voice.talk", arguments={})
        assert talked["ok"] is True
        cid = talked["correlation_id"]
        saved = tmp_path / ".hive" / "launcher" / "traces" / f"{cid}.json"
        assert saved.is_file()
        live = call_live_launcher(tmp_path, live=True)
        assert "correlation_id" not in live or live.get("correlation_id") in (None, "")
        traced = call_inspect(tmp_path, kind="trace", correlation_id=cid, wait_ms=0)
        assert traced["ok"] is True
        names = span_names(traced.get("trace") or {})
        assert "apply_mic" in names
        assert "on_mic" in names
        mcp = call_tool("hive_inspect_trace", {"root": str(tmp_path), "correlation_id": cid})
        assert mcp["ok"] is True
        assert mcp["correlation_id"] == cid
    finally:
        server.stop()


def test_source_maps_meipass_and_mismatch(tmp_path: Path) -> None:
    from hive_planner.launcher.inspect_ring import inspect_source_payload, write_build_stamp

    mapped = inspect_source_payload(
        r"C:\tmp\_MEI123\hive_planner\launcher\voice_panel.py",
        tmp_path,
    )
    assert mapped["file"].replace("\\", "/").endswith("src/hive_planner/launcher/voice_panel.py")
    assert mapped["source_mismatch"] is True
    stamp = write_build_stamp(tmp_path, git_sha=None, hive_version="1.3.0", built_at="2026-11-17T00:00:00Z")
    assert stamp.is_file()
    again = inspect_source_payload("C:/_MEIPASS/hive_planner/mcp_server.py", tmp_path)
    assert again["source_mismatch"] is True
    assert again["build_stamp"]["git_sha"] is None


def test_inspect_exception_redacts_token(monkeypatch) -> None:
    from hive_planner.mcp_server import _HANDLERS

    def boom(_arguments):
        raise RuntimeError("failed token=super-secret Authorization: Bearer xyz")

    monkeypatch.setitem(_HANDLERS, "hive_health_check", boom)
    payload = call_tool("hive_health_check", {"root": "."})
    assert payload["ok"] is False
    cid = payload["correlation_id"]
    row = call_tool("hive_inspect_exception", {"correlation_id": cid, "root": "."})
    assert row["ok"] is True
    blob = json.dumps(row)
    assert "super-secret" not in blob
    assert "Bearer xyz" not in blob
    assert "boom" in json.dumps(row["exception"])


def test_compare_duration_only_and_saved_files(tmp_path: Path) -> None:
    from hive_planner.launcher.inspect_ring import GUI_RING as ring
    from hive_planner.launcher.inspect_ring import persist_trace

    left = ring.start("ok-a", "apply_mic", source="ui")
    ring.finish("ok-a", left, ok=True)
    ring.set_talk_flags("ok-a", speak_now=True, listening=True)
    right = ring.start("ok-b", "apply_mic", source="ui")
    ring.finish("ok-b", right, ok=True)
    ring.set_talk_flags("ok-b", speak_now=True, listening=True)
    fail = ring.start("bad", "apply_mic", source="ui")
    ring.finish("bad", fail, ok=False, error="no")
    persist_trace(tmp_path, ring.get("ok-a"))
    persist_trace(tmp_path, ring.get("ok-b"))
    compared = call_tool(
        "hive_inspect_compare",
        {"root": str(tmp_path), "baseline": "ok-a", "current": "ok-b"},
    )
    assert compared["ok"] is True
    assert compared["improved"] is False
    failed = call_tool(
        "hive_inspect_compare",
        {"root": str(tmp_path), "baseline": "bad", "current": "ok-a"},
    )
    assert failed["improved"] is False
    ring.clear()
    saved = call_tool(
        "hive_inspect_compare",
        {"root": str(tmp_path), "baseline": "ok-a.json", "current": "ok-b.json"},
    )
    assert saved["ok"] is True
    assert saved["improved"] is False


def test_metrics_payload(tmp_path: Path) -> None:
    row = call_tool("hive_inspect_metrics", {"root": str(tmp_path)})
    assert row["ok"] is True
    assert "rss" in row or row.get("error") == "metrics_unavailable"
    assert row.get("role") == "mcp-serve" or row.get("error") == "metrics_unavailable"


def test_inspect_scenario_hops_gui_http(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("HIVE_AGENT_CONTROL_FILE", raising=False)
    monkeypatch.setattr(
        "hive_planner.launcher.agent_control.call_live_launcher",
        lambda root, action="voice.talk", arguments=None, **_kw: {
            "ok": True,
            "correlation_id": "cid-scenario",
            "connecting": False,
        },
    )
    seen: dict[str, object] = {}

    def fake_inspect(root, *, kind="runtime", correlation_id=None, wait_ms=0, timeout=60.0):
        seen["kind"] = kind
        seen["cid"] = correlation_id
        seen["wait"] = wait_ms
        return {
            "ok": True,
            "status": "complete",
            "correlation_id": correlation_id,
            "trace": {"correlation_id": correlation_id, "status": "complete", "spans": [{"name": "apply_mic"}]},
        }

    monkeypatch.setattr("hive_planner.launcher.agent_control.call_inspect", fake_inspect)
    row = call_tool(
        "hive_inspect_scenario",
        {"root": str(tmp_path), "action": "voice.talk", "wait_ms": 100, "name": "talk-1"},
    )
    assert seen["kind"] == "trace"
    assert seen["cid"] == "cid-scenario"
    assert seen["wait"] == 100
    assert row["ok"] is True
    assert row["name"] == "talk-1"
    assert span_names(row.get("trace") or {}) == ["apply_mic"]
    saved = tmp_path / ".hive" / "launcher" / "traces" / "cid-scenario.json"
    assert saved.is_file()
    assert "talk-1" in saved.read_text(encoding="utf-8")
    assert "inspect_error" not in row


def test_inspect_scenario_waits_out_connecting(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("HIVE_AGENT_CONTROL_FILE", raising=False)
    calls = {"n": 0}

    def fake_live(root, action="voice.talk", arguments=None, **kwargs):
        if kwargs.get("live"):
            calls["n"] += 1
            connecting = calls["n"] < 2
            return {
                "ok": True,
                "connecting": connecting,
                "listening": connecting,
                "notice": "gate" if connecting else "Mic off: Moshi is not installed. Type the instruction. (moshi_unavailable)",
                "speak_now": False,
            }
        return {"ok": True, "correlation_id": "cid-wait", "connecting": True, "listening": True}

    monkeypatch.setattr("hive_planner.launcher.agent_control.call_live_launcher", fake_live)
    monkeypatch.setattr(
        "hive_planner.launcher.agent_control.call_inspect",
        lambda root, *, kind="runtime", correlation_id=None, wait_ms=0, timeout=60.0: {
            "ok": True,
            "trace": {"correlation_id": correlation_id, "status": "complete", "spans": []},
        },
    )
    row = call_tool("hive_inspect_scenario", {"root": str(tmp_path), "action": "voice.talk", "wait_ms": 500})
    assert calls["n"] >= 2
    assert row.get("connecting") is False
    assert "moshi_unavailable" in str(row.get("notice") or "")


def test_inspect_scenario_reports_missing_gui_trace(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("HIVE_AGENT_CONTROL_FILE", raising=False)
    monkeypatch.setattr(
        "hive_planner.launcher.agent_control.call_live_launcher",
        lambda root, action="voice.talk", arguments=None, **_kw: {"ok": True, "correlation_id": "cid-missing"},
    )
    monkeypatch.setattr(
        "hive_planner.launcher.agent_control.call_inspect",
        lambda root, *, kind="runtime", correlation_id=None, wait_ms=0, timeout=60.0: {
            "ok": False,
            "error": "trace_not_found",
        },
    )
    row = call_tool("hive_inspect_scenario", {"root": str(tmp_path), "action": "voice.talk"})
    assert row["ok"] is True
    assert row["inspect_error"] == "trace_not_found"
    assert "trace" not in row


def test_inspect_exception_uses_saved_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("HIVE_AGENT_CONTROL_FILE", raising=False)
    from hive_planner.launcher.inspect_ring import persist_trace

    persist_trace(
        tmp_path,
        {
            "correlation_id": "cid-exc",
            "exception": {"type": "RuntimeError", "message": "nope", "traceback": "line boom"},
        },
    )
    GUI_RING.clear()
    MCP_RING.clear()
    row = call_tool("hive_inspect_exception", {"correlation_id": "cid-exc", "root": str(tmp_path)})
    assert row["ok"] is True
    assert row["exception"]["type"] == "RuntimeError"
    assert "boom" in row["exception"]["traceback"]


def test_inspect_exception_hops_gui_http(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("HIVE_AGENT_CONTROL_FILE", raising=False)

    def fake_inspect(root, *, kind="runtime", correlation_id=None, wait_ms=0, timeout=60.0):
        assert kind == "trace"
        return {
            "ok": True,
            "trace": {
                "correlation_id": correlation_id,
                "exception": {"type": "RuntimeError", "message": "gate", "traceback": "dispatch boom"},
            },
        }

    monkeypatch.setattr("hive_planner.launcher.agent_control.call_inspect", fake_inspect)
    row = call_tool("hive_inspect_exception", {"correlation_id": "cid-http", "root": str(tmp_path)})
    assert row["ok"] is True
    assert "boom" in json.dumps(row["exception"])


def test_inspect_trace_reads_saved_file_without_gui(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("HIVE_AGENT_CONTROL_FILE", raising=False)
    from hive_planner.launcher.inspect_ring import persist_trace

    persist_trace(
        tmp_path,
        {
            "correlation_id": "cid-disk",
            "status": "complete",
            "spans": [{"name": "apply_mic"}],
        },
    )
    GUI_RING.clear()
    MCP_RING.clear()
    row = call_tool("hive_inspect_trace", {"correlation_id": "cid-disk", "root": str(tmp_path)})
    assert row["ok"] is True
    assert row["ring"] == "disk"
    assert span_names(row.get("trace") or {}) == ["apply_mic"]


def test_load_saved_trace_stays_under_traces(tmp_path: Path) -> None:
    from hive_planner.launcher.inspect_ring import load_saved_trace

    secret = tmp_path / "secret.json"
    secret.write_text('{"ok": true, "token": "nope"}', encoding="utf-8")
    assert load_saved_trace(tmp_path, str(secret)) is None
    assert load_saved_trace(tmp_path, "../secret.json") is None
