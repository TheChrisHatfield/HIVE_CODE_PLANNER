"""HD-I005: debugpy listen on mcp-serve. No sys.settrace on the GUI."""

from __future__ import annotations

import os
from typing import Any

ENV = "HIVE_INSPECTOR"
PORT_ENV = "HIVE_INSPECTOR_PORT"
DEFAULT_PORT = 5678
HOST = "127.0.0.1"

_STATE: dict[str, Any] = {
    "listening": False,
    "host": None,
    "port": None,
    "error": None,
    "role": None,
    "mode": "boundary",
}


def reset_dap_state() -> None:
    _STATE.update(
        {
            "listening": False,
            "host": None,
            "port": None,
            "error": None,
            "role": None,
            "mode": "boundary",
        }
    )


def dap_status() -> dict[str, Any]:
    return dict(_STATE)


def inspector_requested() -> bool:
    return os.environ.get(ENV, "").strip() == "1"


def _listen_port(explicit: int | None = None) -> int:
    if explicit is not None:
        try:
            port = int(explicit)
        except (TypeError, ValueError):
            port = DEFAULT_PORT
    else:
        raw = os.environ.get(PORT_ENV, "").strip()
        try:
            port = int(raw) if raw else DEFAULT_PORT
        except ValueError:
            port = DEFAULT_PORT
    if port <= 0 or port > 65535:
        return DEFAULT_PORT
    return port


def enable_dap(*, role: str, port: int | None = None) -> dict[str, Any]:
    """Listen in this mcp-serve process. Does not attach to the GUI pid."""
    _STATE["role"] = role
    if role != "mcp-serve":
        _STATE["error"] = "dap_not_on_gui"
        return dap_status()
    from hive_planner.runtime_paths import is_portable_runtime

    if is_portable_runtime():
        _STATE["error"] = "dap_not_on_portable"
        return dap_status()
    if _STATE.get("listening"):
        return dap_status()
    try:
        import debugpy
    except ImportError:
        _STATE["error"] = "debugpy_unavailable"
        return dap_status()
    listen_port = _listen_port(port)
    try:
        debugpy.listen((HOST, listen_port))
    except Exception as exc:
        _STATE["listening"] = False
        _STATE["error"] = str(exc) or "dap_listen_failed"
        return dap_status()
    _STATE["listening"] = True
    _STATE["host"] = HOST
    _STATE["port"] = listen_port
    _STATE["mode"] = "deep"
    _STATE["error"] = None
    return dap_status()


def maybe_start_dap(*, role: str) -> dict[str, Any]:
    """Process start: mcp-serve listens when HIVE_INSPECTOR=1. GUI never listens."""
    reset_dap_state()
    _STATE["role"] = role
    if role != "mcp-serve":
        _STATE["error"] = "dap_not_on_gui"
        return dap_status()
    if not inspector_requested():
        return dap_status()
    return enable_dap(role="mcp-serve")
