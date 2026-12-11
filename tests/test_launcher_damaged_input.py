"""Damaged or unusual files from other programs are reported or skipped, never a crash."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from hive_planner.launcher import config as launcher_config
from hive_planner.launcher import ide_agent_files, mcp_servers, service

DEEP = "[" * 100000
HUGE_NUMBER = '{"n": ' + "9" * 5000 + "}"


@pytest.mark.parametrize("agent", sorted(mcp_servers.MCP_TARGETS))
@pytest.mark.parametrize("text", [DEEP, HUGE_NUMBER], ids=["nested", "huge-number"])
def test_unreadable_mcp_settings_are_reported(tmp_path: Path, agent: str, text: str) -> None:
    path = tmp_path / mcp_servers.MCP_TARGETS[agent].path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(mcp_servers.McpConfigError):
        mcp_servers.load_mcp_document(tmp_path, agent)


@pytest.mark.parametrize("value", [DEEP, b"\xff\xfe\x00"], ids=["nested", "not-utf8"])
def test_a_damaged_recent_list_is_empty(tmp_path: Path, value) -> None:
    db = tmp_path / "state.vscdb"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE ItemTable (key TEXT, value BLOB)")
    conn.execute("INSERT INTO ItemTable VALUES ('history.recentlyOpenedPathsList', ?)", (value,))
    conn.commit()
    conn.close()
    assert service.read_recent_entries(db) == []


def test_a_damaged_ide_choice_does_not_stop_the_settings_loading(tmp_path: Path, monkeypatch) -> None:
    file = tmp_path / "launcher.json"
    file.write_text(json.dumps({"project_ides": {"x" * 40000: "zed", str(tmp_path): "zed"}}), encoding="utf-8")
    monkeypatch.setattr(launcher_config, "config_path", lambda: file)
    assert launcher_config.load_config().project_ides == {str(tmp_path.resolve()): "zed"}


def test_a_line_break_character_in_a_rule_header_stays_valid(tmp_path: Path) -> None:
    yaml = pytest.importorskip("yaml")  # not a dependency of Hive; used only to check the output
    rule = tmp_path / "r.mdc"
    rule.write_text("---\ndescription: one --- two: [\nglobs: src/**\n---\nbody\n", encoding="utf-8")
    for agent in ("vscode", "windsurf", "claude"):
        made = ide_agent_files._rule_file(agent, ide_agent_files._read_rule(rule))
        assert made
        yaml.safe_load(made[1][4:].split("\n---\n")[0])


def test_disable_does_not_create_a_settings_file(tmp_path: Path) -> None:
    config = launcher_config.LauncherConfig()
    config.hive_planner_root = str(Path(__file__).resolve().parents[1])
    for agent, target in mcp_servers.MCP_TARGETS.items():
        assert service.run_set_hive_planner_mcp(tmp_path, config, enabled=False, agent=agent)["ok"]
        assert not (tmp_path / target.path).exists()
