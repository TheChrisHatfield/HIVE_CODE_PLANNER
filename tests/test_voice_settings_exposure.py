"""Voice_Bot settings exposure (launcher card): MCP allow-list and Moshi-RAG env. Spec: R39, Moshi RAG (E).

Covers the controller save path (`set_voice_setting_json`), the status fields that the card reads,
and the interconnection: an allow-listed `hive-planner` server is refused or accepted by the same
`.cursor/mcp.json` entry that the Settings → Agent MCP card writes.
"""

from __future__ import annotations

import json
from pathlib import Path

from hive_planner.config import RepoPaths
from hive_planner.launcher.voice_panel_controller import VoicePanelController
from hive_planner.voice_bot import load_voice_bot_config
from hive_planner.voice_mcp_gate import mcp_call_gate


def _ctrl(root: Path) -> VoicePanelController:
    return VoicePanelController(lambda: root)


def _config_path(root: Path) -> Path:
    return root / ".hive" / "voice-bot" / "config.json"


def _write_mcp(root: Path, servers: dict) -> None:
    (root / ".cursor").mkdir(parents=True, exist_ok=True)
    (root / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")


def _hive_planner_entry(enabled: bool = True) -> dict:
    entry = {"command": "py", "args": ["-3.11", "-m", "hive_planner", "mcp-serve"]}
    if not enabled:
        entry.update({"disabled": True, "enabled": False})
    return entry


def test_save_mcp_allowlist_reloads_and_gate_reads_it(tmp_path: Path) -> None:
    _write_mcp(tmp_path, {"hive-planner": _hive_planner_entry()})
    ok, message = _ctrl(tmp_path).set_voice_setting_json(
        "mcp_allowlist", '{"hive-planner": ["hive_ping"]}'
    )
    assert ok is True, message
    cfg = load_voice_bot_config(RepoPaths(root=tmp_path.resolve()))
    assert cfg.mcp_allowlist == {"hive-planner": ["hive_ping"]}
    # Integrated read: the same saved config and the same .cursor/mcp.json decide the call.
    assert mcp_call_gate(cfg, tmp_path, "hive-planner", "hive_ping") is None
    assert mcp_call_gate(cfg, tmp_path, "hive-planner", "hive_health_check") == "mcp_not_allowed"


def test_status_reports_server_state_from_mcp_json(tmp_path: Path) -> None:
    _write_mcp(tmp_path, {"hive-planner": _hive_planner_entry(enabled=False)})
    ctrl = _ctrl(tmp_path)
    ctrl.set_voice_setting_json("mcp_allowlist", '{"hive-planner": ["hive_ping"], "ghost": ["x"]}')
    status = ctrl.status()
    assert status["mcp_allowlist"] == {"hive-planner": ["hive_ping"], "ghost": ["x"]}
    # Disabled in Settings → refused with mcp_server_disabled; absent from mcp.json → mcp_not_allowed.
    assert status["mcp_server_states"] == {"hive-planner": "mcp_server_disabled", "ghost": "mcp_not_allowed"}


def test_blank_mcp_allowlist_saves_empty_map(tmp_path: Path) -> None:
    ctrl = _ctrl(tmp_path)
    ctrl.set_voice_setting_json("mcp_allowlist", '{"hive-planner": ["hive_ping"]}')
    ok, _ = ctrl.set_voice_setting_json("mcp_allowlist", "   ")
    assert ok is True
    assert load_voice_bot_config(RepoPaths(root=tmp_path.resolve())).mcp_allowlist == {}


def test_invalid_mcp_allowlist_is_refused_and_file_unchanged(tmp_path: Path) -> None:
    ctrl = _ctrl(tmp_path)
    ctrl.set_voice_setting_json("mcp_allowlist", '{"hive-planner": ["hive_ping"]}')
    before = _config_path(tmp_path).read_text(encoding="utf-8")
    ok, message = ctrl.set_voice_setting_json("mcp_allowlist", '{"hive-planner": []}')
    assert ok is False
    assert "mcp_allowlist" in message
    assert _config_path(tmp_path).read_text(encoding="utf-8") == before


def test_mcp_allowlist_rejects_non_object_and_bad_json(tmp_path: Path) -> None:
    ctrl = _ctrl(tmp_path)
    assert ctrl.set_voice_setting_json("mcp_allowlist", "[1, 2]")[0] is False
    assert ctrl.set_voice_setting_json("mcp_allowlist", "{not json")[0] is False
    assert not _config_path(tmp_path).exists()


def test_save_rag_env_shows_names_only_and_never_echoes_values(tmp_path: Path) -> None:
    secret = "sk-test-secret-value-1234567890"
    ctrl = _ctrl(tmp_path)
    raw = json.dumps({"LLM_BASE_URL": "http://127.0.0.1:8000/v1", "LLM_API_KEY": secret})
    ok, message = ctrl.set_voice_setting_json("moshi_rag_env", raw)
    assert ok is True
    assert secret not in message
    status = ctrl.status()
    assert status["moshi_rag_env_names"] == ["LLM_API_KEY", "LLM_BASE_URL"]
    assert secret not in json.dumps(status)
    cfg = load_voice_bot_config(RepoPaths(root=tmp_path.resolve()))
    assert cfg.moshi_rag_env == {"LLM_BASE_URL": "http://127.0.0.1:8000/v1", "LLM_API_KEY": secret}


def test_rag_env_unknown_name_is_refused_and_leaves_file(tmp_path: Path) -> None:
    ctrl = _ctrl(tmp_path)
    ctrl.set_voice_setting_json("moshi_rag_env", '{"LLM_BASE_URL": "http://x"}')
    before = _config_path(tmp_path).read_text(encoding="utf-8")
    ok, message = ctrl.set_voice_setting_json("moshi_rag_env", '{"AWS_SECRET": "abc"}')
    assert ok is False
    assert "unknown names" in message
    assert "abc" not in message
    assert _config_path(tmp_path).read_text(encoding="utf-8") == before


def test_blank_rag_env_clears_to_null(tmp_path: Path) -> None:
    ctrl = _ctrl(tmp_path)
    ctrl.set_voice_setting_json("moshi_rag_env", '{"NO_CUDA_GRAPH": "1"}')
    ok, _ = ctrl.set_voice_setting_json("moshi_rag_env", "")
    assert ok is True
    assert load_voice_bot_config(RepoPaths(root=tmp_path.resolve())).moshi_rag_env is None
    assert ctrl.status()["moshi_rag_env_names"] == []


def test_unknown_setting_field_is_refused(tmp_path: Path) -> None:
    ok, message = _ctrl(tmp_path).set_voice_setting_json("edits_enabled", "true")
    assert ok is False
    assert "Unknown" in message


def test_set_mcp_timeout_s_reloads_and_rejects_out_of_range(tmp_path: Path) -> None:
    ctrl = _ctrl(tmp_path)
    assert ctrl.status()["mcp_timeout_s"] == 30.0
    ok, message = ctrl.set_mcp_timeout_s("45")
    assert ok is True, message
    assert load_voice_bot_config(RepoPaths(root=tmp_path.resolve())).mcp_timeout_s == 45.0
    assert ctrl.status()["mcp_timeout_s"] == 45.0
    before = _config_path(tmp_path).read_text(encoding="utf-8")
    assert ctrl.set_mcp_timeout_s("0")[0] is False
    assert ctrl.set_mcp_timeout_s("nope")[0] is False
    assert _config_path(tmp_path).read_text(encoding="utf-8") == before


def test_card_mcp_text_shows_servers_and_states() -> None:
    from hive_planner.launcher.app import HivePlannerApp

    text = HivePlannerApp._voice_mcp_text(
        {"mcp_allowlist": {"hive-planner": ["hive_ping"]}, "mcp_server_states": {"hive-planner": "ok"}}
    )
    assert text == "hive-planner [ok]: hive_ping"
    assert HivePlannerApp._voice_mcp_text({"mcp_allowlist": {}}) == "none (no MCP calls)"


def test_no_project_is_refused() -> None:
    ok, message = VoicePanelController(lambda: None).set_voice_setting_json("mcp_allowlist", "{}")
    assert ok is False
    assert "project" in message.lower()
