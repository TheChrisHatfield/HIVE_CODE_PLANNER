"""Bounded MCP call gate (Voice_Bot R39, M4a). Spec: docs/specs/Voice_Bot/spec.md § R39.

M4a is pure validation. It does not start any MCP process or connection.

- `mcp_call_gate` decides whether `server` and `tool` may be called at all. Both must be in
  `.hive/voice-bot/config.json` `mcp_allowlist`, and the server must exist in `.cursor/mcp.json`.
- `validate_mcp_arguments` checks arguments against a tool's input JSON schema (the subset below).
  It runs before any approval is opened (`mcp_schema_invalid`).
- `mcp_binding_hash` is the canonical hash that an R6 approval binds to (server, tool, arguments).

Refusal codes returned as strings: `mcp_not_allowed`, `mcp_config_unreadable`, `mcp_schema_invalid`.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from hive_planner.launcher.mcp_servers import McpConfigError, load_mcp_document
from hive_planner.voice_bot import VoiceBotConfig

REFUSAL_NOT_ALLOWED = "mcp_not_allowed"
REFUSAL_CONFIG = "mcp_config_unreadable"
REFUSAL_SCHEMA = "mcp_schema_invalid"
# M4b: refusals found before a child starts or before approval (all are refusals, not runtime failures).
REFUSAL_DISABLED = "mcp_server_disabled"
REFUSAL_TRANSPORT = "mcp_transport_unsupported"
REFUSAL_TOOL_UNKNOWN = "mcp_tool_unknown"
# M4b runtime failures (after approval): recorded as failed, never retried silently (R9).
FAILED_SPAWN = "mcp_spawn_failed"
FAILED_TIMEOUT = "mcp_timeout"
FAILED_RPC = "mcp_rpc_error"
FAILED_CLOSED = "mcp_closed"
MCP_REFUSALS: frozenset[str] = frozenset(
    {REFUSAL_NOT_ALLOWED, REFUSAL_CONFIG, REFUSAL_SCHEMA, REFUSAL_DISABLED, REFUSAL_TRANSPORT, REFUSAL_TOOL_UNKNOWN}
)

_JSON_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "boolean": (bool,),
    "integer": (int,),
    "number": (int, float),
    "array": (list,),
    "object": (dict,),
    "null": (type(None),),
}


def mcp_call_gate(config: VoiceBotConfig, root: Path, server: str, tool: str) -> str | None:
    """Return a refusal code, or None when the server and tool are allow-listed and configured.

    Read site for `mcp_allowlist` (dead-config rule). An empty allow-list refuses every call.
    """
    tools = config.mcp_allowlist.get(server) if config.mcp_allowlist else None
    if not tools or tool not in tools:
        return REFUSAL_NOT_ALLOWED
    try:
        doc = load_mcp_document(root)
    except McpConfigError:
        return REFUSAL_CONFIG
    servers = doc.get("mcpServers") or {}
    if server not in servers:
        return REFUSAL_NOT_ALLOWED
    return None


def mcp_stdio_spec(root: Path, server: str) -> tuple[dict[str, Any] | None, str | None]:
    """M4b: launch spec for an allow-listed server, or a refusal code. Read site for `.cursor/mcp.json` entries.

    Only stdio servers (`command`) are launched. A URL-only entry is refused (`mcp_transport_unsupported`).
    """
    try:
        doc = load_mcp_document(root)
    except McpConfigError:
        return None, REFUSAL_CONFIG
    entry = (doc.get("mcpServers") or {}).get(server)
    if not isinstance(entry, dict):
        return None, REFUSAL_NOT_ALLOWED
    if entry.get("disabled") or entry.get("enabled") is False:
        return None, REFUSAL_DISABLED
    command = str(entry.get("command") or "").strip()
    if not command:
        return None, REFUSAL_TRANSPORT
    args = entry.get("args") or []
    env = entry.get("env") or {}
    if not isinstance(args, list) or not isinstance(env, dict):
        return None, REFUSAL_CONFIG
    spec = {
        "command": command,
        "args": [str(item) for item in args],
        "env": {str(k): str(v) for k, v in env.items()},
    }
    return spec, None


def validate_mcp_arguments(schema: dict[str, Any], arguments: Any) -> str | None:
    """Validate arguments against the JSON-schema subset Hive supports. Returns a refusal or None.

    Supported: `type` (object at top level, plus string, boolean, integer, number, array, object,
    null for nested values), `required`, `properties` (recursive), and `additionalProperties: false`.
    Any other keyword is ignored, so a server schema with extra keywords is checked only on this subset.
    """
    if not isinstance(schema, dict):
        return REFUSAL_SCHEMA
    return _check(schema, arguments)


def _is_type(name: str, value: Any) -> bool:
    if name in ("integer", "number") and isinstance(value, bool):
        return False
    return isinstance(value, _JSON_TYPES[name])


def _check(schema: dict[str, Any], value: Any) -> str | None:
    typ = schema.get("type")
    if typ is not None:
        # A list means "any of these", e.g. ["string", "null"] for an optional field.
        names = typ if isinstance(typ, list) else [typ]
        if not names or not all(isinstance(name, str) and name in _JSON_TYPES for name in names):
            return REFUSAL_SCHEMA
        if not any(_is_type(name, value) for name in names):
            return REFUSAL_SCHEMA
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        for key in schema.get("required") or []:
            if key not in value:
                return REFUSAL_SCHEMA
        if schema.get("additionalProperties") is False:
            if any(key not in props for key in value):
                return REFUSAL_SCHEMA
        for key, sub in props.items():
            if key in value and isinstance(sub, dict):
                bad = _check(sub, value[key])
                if bad:
                    return bad
    return None


def mcp_binding_hash(server: str, tool: str, arguments: dict[str, Any]) -> str:
    """Canonical SHA-256 over (server, tool, arguments). An approval is valid only for this hash."""
    canon = json.dumps(
        {"server": server, "tool": tool, "arguments": arguments},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()
