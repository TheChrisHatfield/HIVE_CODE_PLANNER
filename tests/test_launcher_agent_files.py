"""Rules, commands and MCP settings for agents other than Cursor."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hive_planner.launcher import ide_agent_files as agent_files
from hive_planner.launcher import service
from hive_planner.launcher.config import LauncherConfig
from hive_planner.launcher.mcp_servers import MCP_TARGETS, McpConfigError, load_mcp_document, save_mcp_document

CONFIG = LauncherConfig(python_executable="py -3.11")
OTHERS = ["vscode", "visualstudio", "claude", "windsurf", "junie"]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    rules = tmp_path / ".cursor" / "rules"
    rules.mkdir(parents=True)
    (rules / "always.mdc").write_text(
        "---\ndescription: Always on\nalwaysApply: true\n---\n\n# Always\n", encoding="utf-8"
    )
    (rules / "tests.mdc").write_text(
        "---\ndescription: Test rules\nglobs:\n  - tests/**\n  - '*.spec'\nalwaysApply: false\n---\nBody\n",
        encoding="utf-8",
    )
    (rules / "asked.mdc").write_text("---\ndescription: When asked\nalwaysApply: false\n---\nBody\n", encoding="utf-8")
    commands = tmp_path / ".cursor" / "commands"
    commands.mkdir()
    (commands / "bug-hunt.md").write_text("# Where to look\nSteps\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")
    return tmp_path


def _read(root: Path, relative: str) -> str:
    return (root / relative).read_text(encoding="utf-8")


def test_vscode_gets_instructions_and_prompts(project: Path) -> None:
    assert agent_files.write_agent_files(project, "vscode")["ok"]
    always = _read(project, ".github/instructions/always.instructions.md")
    assert always.startswith("---\n") and 'applyTo: "**"' in always and "# Always" in always
    assert 'applyTo: "tests/**,*.spec"' in _read(project, ".github/instructions/tests.instructions.md")
    assert "applyTo" not in _read(project, ".github/instructions/asked.instructions.md")
    prompt = _read(project, ".github/prompts/bug-hunt.prompt.md")
    assert 'description: "Hive: bug hunt"' in prompt
    assert "Read `.cursor/commands/bug-hunt.md` and follow it." in prompt
    # Zed would read this file instead of AGENTS.md, so it is never created
    assert not (project / ".github" / "copilot-instructions.md").exists()


def test_claude_code_gets_only_rules_it_can_express(project: Path) -> None:
    agent_files.write_agent_files(project, "claude")
    assert not _read(project, ".claude/rules/always.md").startswith("---")
    assert '  - "tests/**"' in _read(project, ".claude/rules/tests.md")
    assert not (project / ".claude/rules/asked.md").exists()
    assert (project / ".claude/commands/bug-hunt.md").is_file()
    assert not (project / ".claude/rules/hive-agents.md").exists()  # it reads AGENTS.md itself


def test_claude_code_is_pointed_at_agents_md_when_the_project_has_a_claude_md(project: Path) -> None:
    (project / "CLAUDE.md").write_text("mine\n", encoding="utf-8")
    agent_files.write_agent_files(project, "claude")
    assert "AGENTS.md" in _read(project, ".claude/rules/hive-agents.md")
    assert _read(project, "CLAUDE.md") == "mine\n"


def test_windsurf_and_junie_headers(project: Path) -> None:
    agent_files.write_agent_files(project, "windsurf")
    assert "trigger: always_on" in _read(project, ".devin/rules/always.md")
    assert "trigger: glob" in _read(project, ".devin/rules/tests.md")
    assert "trigger: model_decision" in _read(project, ".devin/rules/asked.md")
    assert "name: bug-hunt" in _read(project, ".devin/skills/bug-hunt/SKILL.md")
    agent_files.write_agent_files(project, "junie")
    assert (project / ".junie/rules/always.md").is_file()
    assert not (project / ".junie/rules/tests.md").exists()
    assert (project / ".junie/commands/bug-hunt.md").is_file()


@pytest.mark.parametrize(
    ("header", "globs"),
    [
        ("globs: **/*.{ts,tsx}", ("**/*.{ts,tsx}",)),
        ('globs: "src/*.{js,jsx}, docs/**"', ("src/*.{js,jsx}", "docs/**")),
        ('globs: ["a/*.ts", "b/*.ts"]', ("a/*.ts", "b/*.ts")),
        ("globs: [abc]*.py", ("[abc]*.py",)),
        ("globs:", ()),
    ],
)
def test_file_patterns_are_not_cut_apart(tmp_path: Path, header: str, globs: tuple[str, ...]) -> None:
    rule = tmp_path / "r.mdc"
    rule.write_text(f"---\n{header}\n---\nB\n", encoding="utf-8")
    assert agent_files._read_rule(rule).globs == globs


@pytest.mark.parametrize(
    ("written", "read"),
    [('"Quoted"', "Quoted"), ("[WIP] rules", "[WIP] rules"), ('Say "hello"', 'Say "hello"'), ("int[]", "int[]")],
)
def test_a_description_keeps_its_own_punctuation(tmp_path: Path, written: str, read: str) -> None:
    rule = tmp_path / "r.mdc"
    rule.write_text(f"---\ndescription: {written}\n---\nB\n", encoding="utf-8")
    assert agent_files._read_rule(rule).description == read


@pytest.mark.parametrize("agent", OTHERS)
def test_running_again_writes_nothing(project: Path, agent: str) -> None:
    assert agent_files.write_agent_files(project, agent)["written"]
    assert agent_files.write_agent_files(project, agent)["written"] == []


def test_a_file_the_person_wrote_is_left_alone(project: Path) -> None:
    mine = project / ".claude" / "commands" / "bug-hunt.md"
    mine.parent.mkdir(parents=True)
    mine.write_text("my own command\n", encoding="utf-8")
    result = agent_files.write_agent_files(project, "claude")
    assert result["kept"] == [".claude/commands/bug-hunt.md"]
    assert mine.read_text(encoding="utf-8") == "my own command\n"


def test_a_copy_follows_its_original(project: Path) -> None:
    agent_files.write_agent_files(project, "vscode")
    (project / ".cursor/rules/always.mdc").write_text("---\nalwaysApply: true\n---\nNew text\n", encoding="utf-8")
    (project / ".cursor/rules/asked.mdc").unlink()
    mine = project / ".github/instructions/own.instructions.md"
    mine.write_text("mine\n", encoding="utf-8")
    agent_files.refresh_agent_files(project)
    assert "New text" in _read(project, ".github/instructions/always.instructions.md")
    assert not (project / ".github/instructions/asked.instructions.md").exists()
    assert mine.is_file()


def test_a_rule_that_is_no_longer_always_on_loses_its_copy(project: Path) -> None:
    agent_files.write_agent_files(project, "claude")
    (project / ".cursor/rules/always.mdc").write_text("---\nalwaysApply: false\n---\nB\n", encoding="utf-8")
    assert agent_files.write_agent_files(project, "claude")["removed"] == [".claude/rules/always.md"]


def test_an_original_that_cannot_be_read_keeps_its_copy(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    agent_files.write_agent_files(project, "claude")
    real = agent_files._read_rule

    def locked(path: Path):
        if path.stem == "always":
            raise PermissionError("in use")
        return real(path)

    monkeypatch.setattr(agent_files, "_read_rule", locked)
    result = agent_files.write_agent_files(project, "claude")
    assert result["skipped"] == ["always.mdc"] and result["removed"] == []
    assert (project / ".claude/rules/always.md").is_file()


@pytest.mark.parametrize("damaged", ['{"agents": [{"a": 1}]}', '{"agents": 5}', "[]", "{"])
def test_a_damaged_record_is_ignored(project: Path, damaged: str) -> None:
    (project / ".hive").mkdir()
    (project / ".hive" / "ide-targets.json").write_text(damaged, encoding="utf-8")
    agent_files.refresh_agent_files(project)
    assert agent_files.write_agent_files(project, "claude")["ok"]
    assert agent_files.recorded_agents(project) == ["claude"]


def test_vs_code_and_visual_studio_share_folders_without_removing_each_others(project: Path) -> None:
    agent_files.write_agent_files(project, "visualstudio")
    agent_files.write_agent_files(project, "vscode")
    assert (project / ".github/instructions/hive-agents.instructions.md").is_file()


def test_hive_updates_refresh_the_copies(project: Path) -> None:
    agent_files.write_agent_files(project, "claude")
    assert service.run_project_agnostic_loop_install(project)["ok"]
    assert (project / ".claude/commands/agnostic-loop.md").is_file()


def test_setting_a_project_up_again_refreshes_the_copies(tmp_path: Path) -> None:
    hive = Path(__file__).resolve().parents[1]
    config = LauncherConfig(hive_planner_root=str(hive), python_executable="py -3.11")
    options = {"target": tmp_path / "p", "name": "p", "profile": "minimal", "git_init": False, "agent_handoff": "unified"}
    assert service.run_project_init(config, force=False, **options)["ok"]
    assert agent_files.write_agent_files(tmp_path / "p", "claude")["ok"]
    rule = tmp_path / "p" / ".claude" / "rules" / "validation.md"
    rule.unlink()
    assert service.run_project_init(config, force=True, **options)["ok"]
    assert rule.is_file()


def test_the_command_line_refreshes_the_copies_too(project: Path) -> None:
    from hive_planner.cli import main

    agent_files.write_agent_files(project, "claude")
    assert main(["--root", str(project), "agnostic-loop", "install"]) == 0
    assert (project / ".claude/commands/agnostic-loop.md").is_file()


def test_a_file_that_cannot_be_written_does_not_stop_the_others(project: Path) -> None:
    (project / ".claude").mkdir()
    (project / ".claude/rules").write_text("in the way", encoding="utf-8")
    result = agent_files.write_agent_files(project, "claude")
    assert result["ok"] and result["failed"]
    assert any(name.startswith(".claude/commands/") for name in result["written"])
    assert agent_files.refresh_agent_files(project) == result["failed"]


def test_a_project_never_set_up_gets_no_copies(project: Path) -> None:
    assert service.run_project_agnostic_loop_install(project)["ok"]
    assert not (project / ".claude").exists() and not (project / ".github").exists()


def test_without_rules_it_says_what_to_do(tmp_path: Path) -> None:
    result = service.run_setup_agent_files(tmp_path, "claude")
    assert result["ok"] is False and "Deploy agent handoff" in result["error"]
    assert agent_files.recorded_agents(tmp_path) == []


@pytest.mark.parametrize(
    ("ide", "agent"),
    [("", "cursor"), ("cursor", "cursor"), ("vscode-insiders", "vscode"), ("pycharm", "junie"),
     ("zed", "zed"), ("sublime", "cursor"), ("vscodium", "cursor")],
)
def test_the_agent_that_goes_with_an_ide(ide: str, agent: str) -> None:
    assert agent_files.agent_for_ide(ide) == agent


# --- MCP ----------------------------------------------------------------------

WHERE = {
    "cursor": (".cursor/mcp.json", "mcpServers"),
    "vscode": (".vscode/mcp.json", "servers"),
    "visualstudio": (".vscode/mcp.json", "servers"),
    "claude": (".mcp.json", "mcpServers"),
    "windsurf": (".devin/mcp_config.json", "mcpServers"),
    "junie": (".junie/mcp/mcp.json", "mcpServers"),
    "zed": (".zed/settings.json", "context_servers"),
}


@pytest.mark.parametrize("agent", list(MCP_TARGETS))
def test_enable_and_disable_for_each_agent(tmp_path: Path, agent: str) -> None:
    relative, key = WHERE[agent]
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"theme": "dark", key: {"other": {"command": "x"}}}), encoding="utf-8")
    assert service.run_set_hive_planner_mcp(tmp_path, CONFIG, enabled=True, agent=agent)["enabled"]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["theme"] == "dark" and data[key]["other"] == {"command": "x"}
    entry = data[key]["hive-planner"]
    assert "mcp-serve" in entry["args"]
    assert (entry.get("type") == "stdio") == (key == "servers")
    off = service.run_set_hive_planner_mcp(tmp_path, CONFIG, enabled=False, agent=agent)
    assert off["ok"] and off["enabled"] is False
    after = json.loads(path.read_text(encoding="utf-8"))[key]
    assert "other" in after
    assert ("hive-planner" in after) == (agent == "cursor")  # the others only stop when it is gone


def test_looking_and_saving_leave_the_rest_of_the_file_as_it_was(tmp_path: Path) -> None:
    path = tmp_path / ".zed" / "settings.json"
    path.parent.mkdir()
    raw = b"\xef\xbb\xbf" + '{"font": "Caf\u00e9 \u65e5"}'.encode("utf-8")
    path.write_bytes(raw)
    assert service.peek_hive_planner_mcp(tmp_path, CONFIG, "zed")["ok"]
    assert path.read_bytes() == raw
    assert service.run_set_hive_planner_mcp(tmp_path, CONFIG, enabled=True, agent="zed")["ok"]
    assert "Caf\u00e9 \u65e5" in path.read_text(encoding="utf-8")


def test_a_failed_save_leaves_no_temporary_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(self, target):
        raise PermissionError("read only")

    monkeypatch.setattr(Path, "replace", refuse)
    result = service.run_set_hive_planner_mcp(tmp_path, CONFIG, enabled=True, agent="claude")
    assert result["ok"] is False
    assert list(tmp_path.iterdir()) == []


def test_disabling_what_was_never_enabled_creates_no_file(tmp_path: Path) -> None:
    assert service.run_set_hive_planner_mcp(tmp_path, CONFIG, enabled=False, agent="claude")["ok"]
    assert not (tmp_path / ".mcp.json").exists()


def test_a_settings_file_with_comments_is_read_but_not_rewritten(tmp_path: Path) -> None:
    path = tmp_path / ".zed" / "settings.json"
    path.parent.mkdir()
    text = '{\n  // my note\n  "theme": "dark",\n}\n'
    path.write_text(text, encoding="utf-8")
    assert service.peek_hive_planner_mcp(tmp_path, CONFIG, "zed")["ok"]
    result = service.run_set_hive_planner_mcp(tmp_path, CONFIG, enabled=True, agent="zed")
    assert result["ok"] is False and "comments" in result["error"]
    assert path.read_text(encoding="utf-8") == text
    with pytest.raises(McpConfigError):
        save_mcp_document(tmp_path, load_mcp_document(tmp_path, "zed"), "zed")


def test_a_broken_file_names_itself(tmp_path: Path) -> None:
    (tmp_path / ".mcp.json").write_text("{{", encoding="utf-8")
    result = service.run_set_hive_planner_mcp(tmp_path, CONFIG, enabled=True, agent="claude")
    assert result["ok"] is False and ".mcp.json" in result["error"]
