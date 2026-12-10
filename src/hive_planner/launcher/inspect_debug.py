"""HD-I006: MCP-driven debugger on mcp-serve. No sys.settrace on the GUI."""

from __future__ import annotations

import bdb
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from hive_planner.launcher.inspect_ring import clamp_wait_ms, redact_obj, redact_text

CONTROL_TOOLS = frozenset(
    {
        "hive_inspect_break",
        "hive_inspect_debug",
        "hive_inspect_debug_run",
        "hive_inspect_locals",
        "hive_inspect_dap",
    }
)

HOST_ROLE = "mcp-serve"


def probe_add(left: int, right: int) -> dict[str, Any]:
    total = left + right
    return {"ok": True, "total": total}


def _is_hive_file(path: str) -> bool:
    parts = Path(str(path).replace("\\", "/")).parts
    return "hive_planner" in parts


def _is_debug_machinery(frame: Any) -> bool:
    if frame.f_code.co_name == "probe_add":
        return False
    path = str(frame.f_code.co_filename).replace("\\", "/")
    return path.endswith("/inspect_debug.py") or path.endswith("\\inspect_debug.py")


def _canonic(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _safe_repr(value: Any) -> str:
    try:
        text = repr(value)
    except Exception:
        text = "<unreprable>"
    return redact_text(text)[:80]


def _hive_frames(frame: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cur = frame
    depth = 0
    while cur is not None and depth < 32 and len(rows) < 32:
        filename = cur.f_code.co_filename
        if _is_hive_file(filename):
            locals_map: dict[str, Any] = {}
            try:
                items = list(cur.f_locals.items())
            except Exception:
                items = []
            for key, item in items[:16]:
                name = str(key)
                if name.startswith("__"):
                    continue
                locals_map[name] = _safe_repr(item)
            rows.append(
                {
                    "file": filename,
                    "func": cur.f_code.co_name,
                    "line": int(cur.f_lineno),
                    "module": str((cur.f_globals or {}).get("__name__") or ""),
                    "locals": redact_obj(locals_map),
                }
            )
        cur = cur.f_back
        depth += 1
    return rows


class McpBdb(bdb.Bdb):
    def __init__(self, session: "DebugSession") -> None:
        super().__init__(skip=["bdb", "threading", "queue"])
        self._session = session

    def user_line(self, frame) -> None:  # type: ignore[no-untyped-def]
        if frame is self.botframe or _is_debug_machinery(frame):
            self.set_continue()
            return
        if not _is_hive_file(frame.f_code.co_filename):
            self.set_continue()
            return
        key = (_canonic(frame.f_code.co_filename), int(frame.f_lineno))
        if self._session.skip_line is not None and key == self._session.skip_line:
            self.set_continue()
            return
        self._session.enter_pause(frame)
        cmd = self._session.wait_command()
        if cmd == "step":
            self.set_step()
        elif cmd == "next":
            self.set_next(frame)
        elif cmd == "return":
            self.set_return(frame)
        elif cmd == "abort":
            self.set_quit()
            raise bdb.BdbQuit
        else:
            self.set_continue()


class DebugSession:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pause = threading.Event()
        self._go = threading.Event()
        self._done = threading.Event()
        self._state = "idle"
        self._cmd = "continue"
        self._error: str | None = None
        self._stack: list[dict[str, Any]] = []
        self._result: dict[str, Any] | None = None
        self._breaks: list[dict[str, Any]] = []
        self._worker: threading.Thread | None = None
        self._bdb: McpBdb | None = None
        self.skip_line: tuple[str, int] | None = None

    def reset(self) -> None:
        worker = self._worker
        if worker is not None and worker.is_alive():
            self._cmd = "abort"
            self._pause.set()
            self._go.set()
            worker.join(timeout=2.0)
            sys.settrace(None)
        with self._lock:
            self._state = "idle"
            self._cmd = "continue"
            self._error = None
            self._stack = []
            self._result = None
            self._bdb = None
            self._worker = None
            self.skip_line = None
        self._pause.clear()
        self._go.clear()
        self._done.clear()

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self._state,
                "error": self._error,
                "stack": list(self._stack),
                "result": self._result,
                "breaks": list(self._breaks),
                "process": HOST_ROLE,
            }

    def set_break(self, file_path: str, line: int, enable: bool = True) -> dict[str, Any]:
        if ".." in Path(str(file_path)).parts:
            return {"ok": False, "error": "break_bad_path"}
        raw = Path(file_path)
        if not raw.is_file():
            # allow repo-relative src/hive_planner/... from cwd
            alt = Path.cwd() / file_path
            raw = alt if alt.is_file() else raw
        if raw.is_file():
            resolved = str(raw.resolve())
        else:
            resolved = str(file_path)
        if not _is_hive_file(resolved) and not _is_hive_file(file_path):
            return {"ok": False, "error": "break_not_in_hive"}
        try:
            line_no = int(line)
        except (TypeError, ValueError):
            return {"ok": False, "error": "break_bad_line"}
        if line_no <= 0:
            return {"ok": False, "error": "break_bad_line"}
        with self._lock:
            if enable:
                row = {"file": resolved, "line": line_no}
                if row not in self._breaks:
                    self._breaks.append(row)
            else:
                self._breaks = [
                    item
                    for item in self._breaks
                    if not (item.get("line") == line_no and _canonic(str(item.get("file"))) == _canonic(resolved))
                ]
        return {"ok": True, "breaks": list(self._breaks)}

    def enter_pause(self, frame: Any, error: str | None = None) -> None:
        with self._lock:
            self._state = "paused"
            self._error = error
            self._stack = _hive_frames(frame)
        self._go.clear()
        self._pause.set()

    def wait_command(self) -> str:
        if not self._go.wait(timeout=30.0):
            return "abort"
        with self._lock:
            cmd = self._cmd
            frame_file = ""
            frame_line = 0
            if self._stack:
                frame_file = str(self._stack[0].get("file") or "")
                frame_line = int(self._stack[0].get("line") or 0)
            if cmd == "abort":
                self.skip_line = None
            else:
                self.skip_line = (_canonic(frame_file), frame_line) if frame_file else None
            if cmd != "abort":
                self._state = "running"
        self._pause.clear()
        self._go.clear()
        return cmd

    def _apply_breaks(self, dbg: McpBdb) -> None:
        with self._lock:
            rows = list(self._breaks)
        for row in rows:
            dbg.set_break(_canonic(str(row["file"])), int(row["line"]))

    def start_run(self, target: Callable[[], dict[str, Any]], wait_ms: int) -> dict[str, Any]:
        from hive_planner.runtime_paths import is_portable_runtime

        if is_portable_runtime():
            return {**self.status(), "ok": False, "error": "debug_not_on_portable"}
        with self._lock:
            if self._state in {"running", "paused"}:
                return {**self.status(), "ok": False, "error": "debug_busy"}
            self._state = "running"
            self._error = None
            self._result = None
            self._stack = []
        self._pause.clear()
        self._go.clear()
        self._done.clear()

        def worker() -> None:
            dbg = McpBdb(self)
            self._bdb = dbg
            self._apply_breaks(dbg)
            payload: dict[str, Any]
            try:
                dbg.reset()
                dbg.quitting = False
                dbg.botframe = sys._getframe()
                dbg._set_stopinfo(dbg.botframe, None)
                sys.settrace(dbg.trace_dispatch)
                try:
                    payload = target()
                except bdb.BdbQuit:
                    payload = {"ok": False, "error": "debug_aborted"}
                finally:
                    dbg.quitting = True
                    sys.settrace(None)
                if not isinstance(payload, dict):
                    payload = {"ok": False, "error": "internal: debug target returned a non-object"}
            except Exception as exc:
                payload = {"ok": False, "error": redact_text(str(exc))}
            with self._lock:
                self._result = payload
                self._state = "complete"
            self._pause.set()
            self._done.set()

        self._worker = threading.Thread(target=worker, name="hive-mcp-debug", daemon=True)
        self._worker.start()
        return self.wait_event(wait_ms)

    def resume(self, command: str, wait_ms: int) -> dict[str, Any]:
        allowed = {"continue", "step", "next", "return", "abort"}
        if command not in allowed:
            return {**self.status(), "ok": False, "error": "debug_bad_command"}
        with self._lock:
            if self._state != "paused":
                return {**self.status(), "ok": False, "error": "debug_not_paused"}
            self._cmd = command
        self._pause.clear()
        self._go.set()
        return self.wait_event(wait_ms)

    def wait_event(self, wait_ms: int) -> dict[str, Any]:
        worker = self._worker
        row = self.status()
        if row["state"] == "idle" and (worker is None or not worker.is_alive()):
            return {**row, "ok": True, "status": "idle"}
        timeout = max(0.0, clamp_wait_ms(wait_ms) / 1000.0)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self._pause.is_set() or self._done.is_set():
                break
            time.sleep(0.02)
        row = self.status()
        state = row["state"]
        if state == "paused":
            return {**row, "ok": True, "status": "paused"}
        if state == "complete":
            result = row.get("result") or {}
            return {**row, "ok": True, "status": "complete", "tool_result": result}
        if state == "idle":
            return {**row, "ok": True, "status": "idle"}
        return {**row, "ok": True, "status": "running"}

    def locals_view(self) -> dict[str, Any]:
        row = self.status()
        if row["state"] != "paused":
            return {**row, "ok": False, "error": "debug_not_paused"}
        frames = row.get("stack") or []
        current = frames[0] if frames else {}
        return {"ok": True, "status": "paused", "locals": current.get("locals") or {}, "stack": frames}


SESSION = DebugSession()


def reset_debug_session() -> None:
    sys.settrace(None)
    SESSION.reset()
    SESSION._breaks = []
    SESSION._state = "idle"


def debug_status() -> dict[str, Any]:
    return SESSION.status()


def set_break(file_path: str, line: int, enable: bool = True) -> dict[str, Any]:
    return SESSION.set_break(file_path, line, enable=enable)


def debug_run(target: Callable[[], dict[str, Any]], wait_ms: int = 30000) -> dict[str, Any]:
    return SESSION.start_run(target, wait_ms)


def debug_command(command: str, wait_ms: int = 30000) -> dict[str, Any]:
    cmd = str(command or "").strip() or "status"
    if cmd == "status":
        return SESSION.wait_event(wait_ms)
    return SESSION.resume(cmd, wait_ms)


def debug_locals() -> dict[str, Any]:
    return SESSION.locals_view()
