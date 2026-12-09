"""HD-I006 MCP-driven debugger on mcp-serve."""

from __future__ import annotations

from pathlib import Path

import pytest

from hive_planner.launcher.inspect_debug import probe_add, reset_debug_session
from hive_planner.mcp_server import call_tool


@pytest.fixture(autouse=True)
def _reset() -> None:
    reset_debug_session()
    yield
    reset_debug_session()


def _probe_break_line() -> int:
    return int(probe_add.__code__.co_firstlineno + 1)


def _probe_file() -> str:
    return str(Path(probe_add.__code__.co_filename).resolve())


def test_debug_run_pauses_at_probe_breakpoint() -> None:
    br = call_tool(
        "hive_inspect_break",
        {"file": _probe_file(), "line": _probe_break_line()},
    )
    assert br["ok"] is True
    paused = call_tool(
        "hive_inspect_debug_run",
        {"tool": "probe", "left": 2, "right": 3, "wait_ms": 5000},
    )
    assert paused["ok"] is True
    assert paused["status"] == "paused"
    assert paused["stack"]
    assert paused["stack"][0]["func"] == "probe_add"
    locals_row = call_tool("hive_inspect_locals", {})
    assert locals_row["ok"] is True
    assert "left" in locals_row["locals"]
    done = call_tool("hive_inspect_debug", {"command": "continue", "wait_ms": 5000})
    assert done["status"] == "complete"
    assert done["tool_result"]["total"] == 5


def test_wait_ms_zero_is_not_treated_as_default() -> None:
    started = call_tool("hive_inspect_debug_run", {"tool": "probe", "wait_ms": 0})
    assert started.get("status") in {"running", "paused", "complete"}
    assert started.get("ok") is True
    row = call_tool("hive_inspect_break", {"file": _probe_file(), "line": "nope"})
    assert row["ok"] is False
    assert row["error"] == "break_bad_line"
    probe = call_tool("hive_inspect_debug_run", {"tool": "probe", "left": "x", "wait_ms": 0})
    assert probe["ok"] is False
    assert probe["error"] == "debug_bad_probe"


def test_debug_rejects_path_outside_hive() -> None:
    row = call_tool("hive_inspect_break", {"file": "C:/Windows/notepad.exe", "line": 1})
    assert row["ok"] is False
    assert row["error"] == "break_not_in_hive"


def test_debug_rejects_parent_path() -> None:
    row = call_tool("hive_inspect_break", {"file": "../hive_planner/x.py", "line": 1})
    assert row["ok"] is False
    assert row["error"] in {"break_not_in_hive", "break_bad_path"}


def test_debug_status_idle_does_not_wait() -> None:
    row = call_tool("hive_inspect_debug", {"command": "status"})
    assert row["ok"] is True
    assert row["status"] == "idle"
    assert row["state"] == "idle"


def test_debug_blank_command_is_status() -> None:
    row = call_tool("hive_inspect_debug", {})
    assert row["ok"] is True
    assert row["status"] == "idle"


def test_locals_without_pause() -> None:
    row = call_tool("hive_inspect_locals", {})
    assert row["ok"] is False
    assert row["error"] == "debug_not_paused"


def test_portable_debug_run_refused(monkeypatch) -> None:
    monkeypatch.setattr("hive_planner.runtime_paths.is_portable_runtime", lambda: True)
    row = call_tool("hive_inspect_debug_run", {"tool": "probe", "wait_ms": 100})
    assert row["ok"] is False
    assert row["error"] == "debug_not_on_portable"


def test_runtime_includes_debug_state() -> None:
    row = call_tool("hive_inspect_runtime", {})
    assert "debug" in row
    assert row["debug"]["process"] == "mcp-serve"
    assert row["debug"]["state"] == "idle"
    assert "encoder" in (row.get("stack") or {})
