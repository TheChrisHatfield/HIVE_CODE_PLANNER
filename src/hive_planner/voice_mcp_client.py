"""Stdio MCP client for Voice_Bot R39 (M4b). Spec: docs/specs/Voice_Bot/spec.md § R39.

Hive starts one allow-listed server from `.cursor/mcp.json` as a child process and speaks
newline-delimited JSON-RPC 2.0 on its stdin/stdout. Each public call opens and closes its own child;
nothing stays running between calls.

- `preflight_mcp_call` runs before any approval: gate, `tools/list`, schema check. It calls no tool.
- `call_mcp_tool` runs only after R6 approval: the same checks again, then `tools/call`.

Server-initiated requests (sampling, roots, and so on) are refused with a JSON-RPC error, never approved.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
from hive_planner.hidden_process import hidden_process_kwargs
import threading
import time
from pathlib import Path
from typing import Any

from hive_planner.voice_bot import VoiceBotConfig, VoiceBotError
from hive_planner.voice_mcp_gate import (
    FAILED_CLOSED,
    FAILED_RPC,
    FAILED_SPAWN,
    FAILED_TIMEOUT,
    REFUSAL_SCHEMA,
    REFUSAL_TOOL_UNKNOWN,
    mcp_binding_hash,
    mcp_call_gate,
    mcp_stdio_spec,
    validate_mcp_arguments,
)

PROTOCOL_VERSION = "2024-11-05"
MAX_TOOL_PAGES = 20
CLIENT_TIMEOUT_ENV = "HIVE_MCP_CLIENT_TIMEOUT_S"
_CLIENT_INFO = {"name": "hive-planner", "version": "voice-bot-m4b"}


class McpCallError(VoiceBotError):
    """A gate refusal or a runtime failure. `code` is the stable reason string."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code


class _StdioSession:
    """One child process speaking JSON-RPC over stdio. Single caller; not thread-safe."""

    def __init__(self, command: str, args: list[str], *, cwd: Path, env: dict[str, str], timeout: float) -> None:
        exe = shutil.which(command, path=env.get("PATH")) or command
        try:
            self._proc = subprocess.Popen(
                [exe, *args],
                cwd=str(cwd),
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                **hidden_process_kwargs(),
            )
        except OSError as exc:
            raise McpCallError(FAILED_SPAWN, f"could not start {command}: {exc}") from exc
        self._timeout = float(timeout)
        self._next_id = 0
        self._inbox: queue.Queue[dict[str, Any] | None] = queue.Queue()
        threading.Thread(target=self._read_loop, daemon=True).start()

    def _read_loop(self) -> None:
        try:
            for raw in self._proc.stdout:  # type: ignore[union-attr]
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue  # servers may log plain text on stdout; only JSON frames count
                if isinstance(msg, dict):
                    self._inbox.put(msg)
        except (OSError, ValueError):
            pass
        finally:
            self._inbox.put(None)

    def _send(self, payload: dict[str, Any]) -> None:
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            self._proc.stdin.write(data)  # type: ignore[union-attr]
            self._proc.stdin.flush()  # type: ignore[union-attr]
        except (OSError, ValueError) as exc:
            raise McpCallError(FAILED_CLOSED, f"server stdin closed: {exc}") from exc

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._next_id += 1
        rid = self._next_id
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        deadline = time.monotonic() + self._timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise McpCallError(FAILED_TIMEOUT, f"{method} exceeded {self._timeout:g}s")
            try:
                msg = self._inbox.get(timeout=remaining)
            except queue.Empty:
                raise McpCallError(FAILED_TIMEOUT, f"{method} exceeded {self._timeout:g}s") from None
            if msg is None:
                raise McpCallError(FAILED_CLOSED, f"server exited during {method}")
            if "method" in msg and "id" in msg:
                # Server-to-client request: not supported, and never auto-approved (R39).
                self._send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "unsupported"}})
                continue
            if msg.get("id") != rid:
                continue  # notification or a stale reply
            if "error" in msg:
                err = msg["error"]
                text = err.get("message") if isinstance(err, dict) else err
                raise McpCallError(FAILED_RPC, str(text)[:500])
            result = msg.get("result")
            return result if isinstance(result, dict) else {}

    def close(self) -> None:
        proc = self._proc
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
        except OSError:
            pass


def _start(config: VoiceBotConfig, root: Path, server: str, tool: str) -> _StdioSession:
    """Gate, resolve the stdio spec, start the child, and complete the initialize handshake."""
    refusal = mcp_call_gate(config, root, server, tool)
    if refusal:
        raise McpCallError(refusal, f"{server}/{tool}")
    spec, refusal = mcp_stdio_spec(root, server)
    if refusal or spec is None:
        raise McpCallError(refusal or REFUSAL_TOOL_UNKNOWN, server)
    # A server tool that blocks (pager_wait) reads this and answers before the client gives up.
    env = {**os.environ, CLIENT_TIMEOUT_ENV: f"{config.mcp_timeout_s:g}", **spec["env"]}
    session = _StdioSession(
        spec["command"], spec["args"], cwd=Path(root), env=env, timeout=config.mcp_timeout_s
    )
    try:
        session.request(
            "initialize",
            {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": _CLIENT_INFO},
        )
        session.notify("notifications/initialized", {})
    except McpCallError:
        session.close()
        raise
    return session


def _list_tools(session: _StdioSession) -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(MAX_TOOL_PAGES):
        params: dict[str, Any] = {} if cursor is None else {"cursor": cursor}
        page = session.request("tools/list", params)
        rows = page.get("tools")
        if isinstance(rows, list):
            tools.extend(row for row in rows if isinstance(row, dict))
        cursor = page.get("nextCursor")
        if not isinstance(cursor, str) or not cursor:
            return tools
    raise McpCallError(FAILED_RPC, "tools/list returned too many pages")


def _open_checked(
    config: VoiceBotConfig, root: Path, server: str, tool: str, arguments: dict[str, Any]
) -> _StdioSession:
    """Gate + tools/list schema check. Returns the open session; the caller must close it."""
    if not isinstance(arguments, dict):
        raise McpCallError(REFUSAL_SCHEMA, "arguments must be an object")
    session = _start(config, root, server, tool)
    try:
        rows = _list_tools(session)
    except McpCallError:
        session.close()
        raise
    match = next((row for row in rows if row.get("name") == tool), None)
    if match is None:
        session.close()
        raise McpCallError(REFUSAL_TOOL_UNKNOWN, f"{server}/{tool}")
    schema = match.get("inputSchema")
    if not isinstance(schema, dict):
        schema = {"type": "object"}
    bad = validate_mcp_arguments(schema, arguments)
    if bad:
        session.close()
        raise McpCallError(bad, f"{server}/{tool} arguments do not match the tool schema")
    return session


def reports_failure(content: list[Any]) -> bool:
    """True when a text block is a JSON object with `"ok": false`.

    hive-planner keeps `isError` false for a tool that ran and refused (its R74), and says so in `ok`.
    A wait that ended with nothing new (`"timeout": true`) is not a failure.
    """
    for block in content:
        if not isinstance(block, dict) or not isinstance(block.get("text"), str):
            continue
        try:
            payload = json.loads(block["text"])
        except ValueError:
            continue
        if isinstance(payload, dict) and payload.get("ok") is False and payload.get("timeout") is not True:
            return True
    return False


def preflight_mcp_call(
    config: VoiceBotConfig, root: Path, server: str, tool: str, arguments: dict[str, Any]
) -> str:
    """R39 before approval: gate, then schema check from tools/list. Returns the R6 binding hash.

    Starts one child and calls no tool. Any refusal or failure means no approval is opened.
    """
    session = _open_checked(config, root, server, tool, arguments)
    session.close()
    return mcp_binding_hash(server, tool, arguments)


def call_mcp_tool(
    config: VoiceBotConfig, root: Path, server: str, tool: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    """R39 after R6 approval: re-run gate and schema check, then `tools/call`. Returns the MCP result."""
    session = _open_checked(config, root, server, tool, arguments)
    try:
        result = session.request("tools/call", {"name": tool, "arguments": arguments})
    finally:
        session.close()
    content = result.get("content")
    return {
        "server": server,
        "tool": tool,
        "binding_hash": mcp_binding_hash(server, tool, arguments),
        "is_error": bool(result.get("isError")),
        "content": content if isinstance(content, list) else [],
    }
