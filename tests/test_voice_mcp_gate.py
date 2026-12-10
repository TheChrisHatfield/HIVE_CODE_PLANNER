"""R39 / M4a: bounded MCP call gate. Fixture only; no MCP process is started, so this never writes G8 pass."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hive_planner.voice_bot import VoiceBotConfig, VoiceBotError
from hive_planner.voice_mcp_gate import (
    REFUSAL_CONFIG,
    REFUSAL_NOT_ALLOWED,
    REFUSAL_SCHEMA,
    mcp_binding_hash,
    mcp_call_gate,
    validate_mcp_arguments,
)


def _write_mcp(root: Path, servers: dict) -> None:
    (root / ".cursor").mkdir(parents=True, exist_ok=True)
    (root / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")


# -- config (dead-config: field loads, validates, and is read by the gate) ---------------


def test_mcp_allowlist_defaults_to_empty_map() -> None:
    assert VoiceBotConfig().mcp_allowlist == {}


def test_mcp_allowlist_loads_from_dict() -> None:
    cfg = VoiceBotConfig.from_dict({"mcp_allowlist": {"figma": ["get_file"]}})
    assert cfg.mcp_allowlist == {"figma": ["get_file"]}


@pytest.mark.parametrize(
    "bad",
    [
        ["figma"],
        {"figma": []},
        {"figma": "get_file"},
        {"figma": [""]},
        {"": ["get_file"]},
        {"figma": [1]},
    ],
)
def test_mcp_allowlist_rejects_bad_shapes(bad) -> None:
    with pytest.raises(VoiceBotError):
        VoiceBotConfig(mcp_allowlist=bad)  # type: ignore[arg-type]


# -- gate (read site) --------------------------------------------------------------------


def test_gate_refuses_everything_when_allowlist_empty(tmp_path: Path) -> None:
    _write_mcp(tmp_path, {"figma": {"command": "x"}})
    assert mcp_call_gate(VoiceBotConfig(), tmp_path, "figma", "get_file") == REFUSAL_NOT_ALLOWED


def test_gate_refuses_server_or_tool_not_in_allowlist(tmp_path: Path) -> None:
    _write_mcp(tmp_path, {"figma": {"command": "x"}, "other": {"command": "y"}})
    cfg = VoiceBotConfig(mcp_allowlist={"figma": ["get_file"]})
    assert mcp_call_gate(cfg, tmp_path, "other", "get_file") == REFUSAL_NOT_ALLOWED
    assert mcp_call_gate(cfg, tmp_path, "figma", "delete_file") == REFUSAL_NOT_ALLOWED


def test_gate_refuses_allowlisted_server_missing_from_mcp_json(tmp_path: Path) -> None:
    _write_mcp(tmp_path, {"other": {"command": "y"}})
    cfg = VoiceBotConfig(mcp_allowlist={"figma": ["get_file"]})
    assert mcp_call_gate(cfg, tmp_path, "figma", "get_file") == REFUSAL_NOT_ALLOWED


def test_gate_refuses_unreadable_mcp_json(tmp_path: Path) -> None:
    (tmp_path / ".cursor").mkdir()
    (tmp_path / ".cursor" / "mcp.json").write_bytes(b"{not json")
    cfg = VoiceBotConfig(mcp_allowlist={"figma": ["get_file"]})
    assert mcp_call_gate(cfg, tmp_path, "figma", "get_file") == REFUSAL_CONFIG


def test_gate_passes_when_allowlisted_and_configured(tmp_path: Path) -> None:
    _write_mcp(tmp_path, {"figma": {"command": "x"}})
    cfg = VoiceBotConfig(mcp_allowlist={"figma": ["get_file"]})
    assert mcp_call_gate(cfg, tmp_path, "figma", "get_file") is None


def test_gate_flips_when_allowlist_entry_is_removed(tmp_path: Path) -> None:
    _write_mcp(tmp_path, {"figma": {"command": "x"}})
    on = VoiceBotConfig(mcp_allowlist={"figma": ["get_file"]})
    off = VoiceBotConfig(mcp_allowlist={})
    assert mcp_call_gate(on, tmp_path, "figma", "get_file") is None
    assert mcp_call_gate(off, tmp_path, "figma", "get_file") == REFUSAL_NOT_ALLOWED


# -- schema validation --------------------------------------------------------------------

_SCHEMA = {
    "type": "object",
    "properties": {
        "file_key": {"type": "string"},
        "depth": {"type": "integer"},
        "scope": {"type": "object", "properties": {"page": {"type": "string"}}, "required": ["page"]},
    },
    "required": ["file_key"],
    "additionalProperties": False,
}


def test_schema_accepts_valid_arguments() -> None:
    assert validate_mcp_arguments(_SCHEMA, {"file_key": "abc", "depth": 2, "scope": {"page": "p1"}}) is None


@pytest.mark.parametrize(
    "args",
    [
        {},  # missing required
        {"file_key": 3},  # wrong type
        {"file_key": "a", "depth": True},  # bool is not an integer
        {"file_key": "a", "extra": 1},  # additionalProperties false
        {"file_key": "a", "scope": {}},  # nested required missing
        {"file_key": "a", "scope": {"page": 1}},  # nested wrong type
    ],
)
def test_schema_refuses_invalid_arguments(args) -> None:
    assert validate_mcp_arguments(_SCHEMA, args) == REFUSAL_SCHEMA


def test_schema_refuses_unknown_type_keyword_and_non_object_schema() -> None:
    assert validate_mcp_arguments({"type": "weird"}, {}) == REFUSAL_SCHEMA
    assert validate_mcp_arguments("not-a-schema", {}) == REFUSAL_SCHEMA  # type: ignore[arg-type]


# -- binding hash -------------------------------------------------------------------------


def test_binding_hash_is_stable_and_changes_with_any_bound_field() -> None:
    a = mcp_binding_hash("figma", "get_file", {"file_key": "abc"})
    assert a == mcp_binding_hash("figma", "get_file", {"file_key": "abc"})
    assert a != mcp_binding_hash("figma", "get_file", {"file_key": "abd"})
    assert a != mcp_binding_hash("figma", "get_node", {"file_key": "abc"})
    assert a != mcp_binding_hash("other", "get_file", {"file_key": "abc"})
