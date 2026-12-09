"""HD-I005 DAP on mcp-serve, not on the GUI."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from hive_planner.launcher.inspect_dap import maybe_start_dap, reset_dap_state
from hive_planner.mcp_server import call_tool, list_tool_names


@pytest.fixture(autouse=True)
def _reset(monkeypatch) -> None:
    reset_dap_state()
    monkeypatch.delenv("HIVE_INSPECTOR", raising=False)
    monkeypatch.delenv("HIVE_INSPECTOR_PORT", raising=False)
    yield
    reset_dap_state()


def test_mcp_serve_with_env_listens_on_loopback(monkeypatch) -> None:
    calls: list[object] = []

    def listen(addr):
        calls.append(addr)

    monkeypatch.setenv("HIVE_INSPECTOR", "1")
    monkeypatch.setattr(
        "hive_planner.runtime_paths.is_portable_runtime",
        lambda: False,
    )
    monkeypatch.setitem(__import__("sys").modules, "debugpy", SimpleNamespace(listen=listen))
    row = maybe_start_dap(role="mcp-serve")
    assert calls == [("127.0.0.1", 5678)]
    assert row["listening"] is True
    assert row["mode"] == "deep"
    assert row["host"] == "127.0.0.1"


def test_launcher_never_listens(monkeypatch) -> None:
    calls: list[object] = []
    monkeypatch.setenv("HIVE_INSPECTOR", "1")
    monkeypatch.setattr(
        "hive_planner.runtime_paths.is_portable_runtime",
        lambda: False,
    )
    monkeypatch.setitem(__import__("sys").modules, "debugpy", SimpleNamespace(listen=lambda addr: calls.append(addr)))
    row = maybe_start_dap(role="launcher")
    assert calls == []
    assert row["listening"] is False
    assert row["error"] == "dap_not_on_gui"
    assert row["mode"] == "boundary"


def test_portable_mcp_never_listens(monkeypatch) -> None:
    calls: list[object] = []
    monkeypatch.setenv("HIVE_INSPECTOR", "1")
    monkeypatch.setattr(
        "hive_planner.runtime_paths.is_portable_runtime",
        lambda: True,
    )
    monkeypatch.setitem(__import__("sys").modules, "debugpy", SimpleNamespace(listen=lambda addr: calls.append(addr)))
    row = maybe_start_dap(role="mcp-serve")
    assert calls == []
    assert row["listening"] is False
    assert row["error"] == "dap_not_on_portable"


def test_env_off_does_not_listen_until_tool(monkeypatch) -> None:
    calls: list[object] = []
    monkeypatch.setattr(
        "hive_planner.runtime_paths.is_portable_runtime",
        lambda: False,
    )
    monkeypatch.setitem(__import__("sys").modules, "debugpy", SimpleNamespace(listen=lambda addr: calls.append(addr)))
    row = maybe_start_dap(role="mcp-serve")
    assert calls == []
    assert row["listening"] is False
    assert row["mode"] == "boundary"


def test_hive_inspect_dap_tool_listens(monkeypatch) -> None:
    calls: list[object] = []
    monkeypatch.setattr(
        "hive_planner.runtime_paths.is_portable_runtime",
        lambda: False,
    )
    monkeypatch.setitem(
        __import__("sys").modules,
        "debugpy",
        SimpleNamespace(listen=lambda addr: calls.append(addr)),
    )
    maybe_start_dap(role="mcp-serve")
    row = call_tool("hive_inspect_dap", {"enable": True, "port": 5679})
    assert calls == [("127.0.0.1", 5679)]
    assert row["ok"] is True
    assert row["listening"] is True
    assert row["port"] == 5679
    runtime = call_tool("hive_inspect_runtime", {})
    assert runtime["mode"] == "deep"
    assert runtime["dap"]["process"] == "mcp-serve"
    assert runtime["dap"]["listening"] is True


def test_dap_stop_keeps_error_code() -> None:
    from hive_planner.mcp_server import call_tool

    row = call_tool("hive_inspect_dap", {"enable": False})
    assert row["error"] == "dap_stop_unsupported"
    bad = call_tool("hive_inspect_dap", {"enable": True, "port": "nope"})
    assert bad["ok"] is False
    assert bad["error"] == "dap_bad_port"


def test_hive_inspect_dap_is_listed() -> None:
    assert "hive_inspect_dap" in list_tool_names()


def test_listen_failure_does_not_raise(monkeypatch) -> None:
    monkeypatch.setenv("HIVE_INSPECTOR", "1")
    monkeypatch.setattr(
        "hive_planner.runtime_paths.is_portable_runtime",
        lambda: False,
    )

    def listen(_addr):
        raise OSError("port in use")

    monkeypatch.setitem(__import__("sys").modules, "debugpy", SimpleNamespace(listen=listen))
    row = maybe_start_dap(role="mcp-serve")
    assert row["listening"] is False
    assert row["error"] == "port in use"


def test_portable_spec_excludes_debugpy() -> None:
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "packaging" / "hive_planner_portable.spec").read_text(
        encoding="utf-8"
    )
    assert '"debugpy"' in text or "'debugpy'" in text
    assert "excludes" in text
    assert '"websockets"' in text or "'websockets'" in text
    assert "websockets.sync.client" in text
    assert "moshi_q8_server.py" in text
    assert "personaplex_server.py" in text
