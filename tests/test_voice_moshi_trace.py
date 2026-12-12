"""Opt-in live voice trace, configured by <root>/.hive/voice-bot/voice-trace.json.

Off when the settings file is missing or disabled. On, it writes events and raw mic PCM to the
configured folder, and the MCP inspector reads them back.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
pytest.importorskip("numpy", reason="optional test dependency: numpy")

import numpy as np

from hive_planner import voice_moshi as vm


def _write_settings(root: Path, doc: dict) -> None:
    path = vm.trace_settings_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_trace_is_off_without_settings(tmp_path):
    vm.set_trace_root(tmp_path)  # no settings file
    vm._trace_event("srv_text", text="hello")
    vm._trace_mic_pcm(np.zeros(4, dtype=np.float32))
    assert not (tmp_path / "live-trace").exists()


def test_trace_is_off_when_disabled(tmp_path):
    _write_settings(tmp_path, {"enabled": False, "dir": "live-trace"})
    vm.set_trace_root(tmp_path)
    vm._trace_event("srv_text", text="hello")
    assert not (tmp_path / "live-trace").exists()


def test_trace_writes_events_and_mic_pcm(tmp_path):
    _write_settings(tmp_path, {"enabled": True, "dir": "live-trace"})
    vm.set_trace_root(tmp_path)
    folder = tmp_path / "live-trace"
    vm._trace_event("mic_sent", frames=2)
    vm._trace_event("srv_text", text="hi there")
    vm._trace_mic_pcm(np.array([0.0, 0.5, -1.0], dtype=np.float32))

    lines = [json.loads(x) for x in (folder / "voice-trace.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["ev"] for e in lines] == ["mic_sent", "srv_text"]
    assert lines[1]["text"] == "hi there"
    assert all(isinstance(e["t"], float) for e in lines)

    raw = np.frombuffer((folder / "mic-int16-24k.raw").read_bytes(), dtype="<i2")
    assert raw.tolist() == [0, 16383, -32767]


def test_inspect_tool_reads_trace_folder(tmp_path):
    from hive_planner import mcp_server

    _write_settings(tmp_path, {"enabled": True, "dir": "live-trace"})
    vm.set_trace_root(tmp_path)
    vm._trace_event("mic_sent", frames=1)
    vm._trace_event("srv_text", text="first")
    vm._trace_event("srv_text", text="second")
    # 1 s of a 0.5-amplitude sine at 24 kHz, so the level is known.
    t = np.arange(24000) / 24000.0
    vm._trace_mic_pcm(0.5 * np.sin(2 * np.pi * 440 * t).astype(np.float32))

    out = mcp_server._tool_hive_inspect_voice_trace({"root": str(tmp_path), "events": 2})
    assert out["ok"] is True
    assert out["enabled"] is True
    assert out["counts"] == {"mic_sent": 1, "srv_text": 2}
    assert len(out["recent_events"]) == 2  # limit honored
    assert out["recent_events"][-1]["text"] == "second"
    assert out["mic"]["available"] is True
    assert abs(out["mic"]["last_seconds"] - 1.0) < 0.01
    assert -10.0 < out["mic"]["peak_dbfs"] < -5.0  # 0.5 peak is about -6 dBFS
    assert out["archive"]["events_file"].endswith("voice-trace.jsonl")


def test_inspect_tool_reports_disabled(tmp_path):
    from hive_planner import mcp_server

    out = mcp_server._tool_hive_inspect_voice_trace({"root": str(tmp_path)})
    assert out["ok"] is False
    assert out["error"] == "trace_disabled"


def test_settings_tool_get_and_set(tmp_path):
    from hive_planner import mcp_server

    tool = mcp_server._tool_hive_inspect_voice_trace_settings
    got = tool({"root": str(tmp_path), "action": "get"})
    assert got["ok"] is True and got["exists"] is False

    out = tool({"root": str(tmp_path), "action": "set", "enabled": True, "dir": "archive-a"})
    assert out["ok"] is True and out["enabled"] is True and out["dir"] == "archive-a"
    assert out["note"].startswith("Takes effect after the next GUI restart")

    doc = json.loads(vm.trace_settings_path(tmp_path).read_text(encoding="utf-8"))
    assert doc == {"enabled": True, "dir": "archive-a"}

    out = tool({"root": str(tmp_path), "action": "set", "enabled": False})
    assert out["enabled"] is False and out["dir"] == "archive-a"  # unchanged field kept


def test_settings_tool_rejects_bad_input(tmp_path):
    from hive_planner import mcp_server

    tool = mcp_server._tool_hive_inspect_voice_trace_settings
    assert tool({"root": str(tmp_path), "action": "set", "dir": "../escape"})["error"] == "dir_must_be_relative_inside_root"
    assert tool({"root": str(tmp_path), "action": "set", "dir": str(tmp_path)})["error"] == "dir_must_be_relative_inside_root"
    assert tool({"root": str(tmp_path), "action": "set", "enabled": "yes"})["error"] == "enabled_must_be_boolean"
    assert tool({"root": str(tmp_path), "action": "set"})["error"] == "nothing_to_set"
    assert tool({"root": str(tmp_path), "action": "wipe"})["error"] == "bad_action"
    assert not vm.trace_settings_path(tmp_path).exists()  # bad input writes nothing


def test_settings_tool_refuses_to_overwrite_invalid_file(tmp_path):
    from hive_planner import mcp_server

    path = vm.trace_settings_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    out = mcp_server._tool_hive_inspect_voice_trace_settings({"root": str(tmp_path), "action": "set", "enabled": True})
    assert out["ok"] is False and out["error"] == "settings_file_invalid"
    assert path.read_text(encoding="utf-8") == "{not json"  # untouched


def test_settings_tool_rejects_root_pointing_dirs(tmp_path):
    from hive_planner import mcp_server

    tool = mcp_server._tool_hive_inspect_voice_trace_settings
    for bad in (".", "./", "C:foo", "C:\\elsewhere"):
        out = tool({"root": str(tmp_path), "action": "set", "dir": bad})
        assert out["ok"] is False and out["error"] == "dir_must_be_relative_inside_root", bad
    assert not vm.trace_settings_path(tmp_path).exists()


def test_trace_write_error_never_reaches_caller(monkeypatch, tmp_path):
    _write_settings(tmp_path, {"enabled": True, "dir": "live-trace"})
    vm.set_trace_root(tmp_path)

    def _fail(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("builtins.open", _fail)
    vm._trace_event("srv_text", text="boom")  # must not raise
    vm._trace_mic_pcm(np.zeros(4, dtype=np.float32))  # must not raise
    monkeypatch.undo()
    assert vm._trace_dir() is None  # tracing stopped for this process


def test_trace_folder_creation_failure_disables_tracing(tmp_path):
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("file in the way", encoding="utf-8")
    _write_settings(tmp_path, {"enabled": True, "dir": "not-a-folder/sub"})
    vm.set_trace_root(tmp_path)  # mkdir fails under a file; must not raise
    assert vm._trace_dir() is None


def test_nul_in_dir_never_breaks_gui_startup(tmp_path):
    # A NUL in the saved folder name makes mkdir raise ValueError, not OSError.
    # The GUI calls set_trace_root during construction, so it must not raise.
    _write_settings(tmp_path, {"enabled": True, "dir": "a\x00b"})
    vm.set_trace_root(tmp_path)  # must not raise
    assert vm._trace_dir() is None


def test_settings_tool_rejects_control_chars_in_dir(tmp_path):
    from hive_planner import mcp_server

    out = mcp_server._tool_hive_inspect_voice_trace_settings(
        {"root": str(tmp_path), "action": "set", "dir": "a\x00b"})
    assert out["ok"] is False and out["error"] == "dir_must_be_relative_inside_root"
    assert not vm.trace_settings_path(tmp_path).exists()


def test_settings_tool_rejects_json_array_file(tmp_path):
    from hive_planner import mcp_server

    path = vm.trace_settings_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[]", encoding="utf-8")
    out = mcp_server._tool_hive_inspect_voice_trace_settings({"root": str(tmp_path), "action": "set", "enabled": True})
    assert out["ok"] is False and out["error"] == "settings_file_invalid"
    assert path.read_text(encoding="utf-8") == "[]"
    got = mcp_server._tool_hive_inspect_voice_trace_settings({"root": str(tmp_path), "action": "get"})
    assert got["ok"] is True and got["enabled"] is False
