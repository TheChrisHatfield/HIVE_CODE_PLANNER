"""Controls Execute fallbacks: other editors, other agents on the pager, and the clipboard."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from urllib.parse import unquote

import pytest

from hive_planner import pager, pager_onboard
from hive_planner.launcher import ide_targets
from hive_planner.launcher.app import HivePlannerApp
from hive_planner.launcher.chat_target import execute_controls, outcome_text
from hive_planner.launcher.claude_chat_delivery import ClaudeChatTarget, other_agents, page_body

TEXT = "bug hunt: read .cursor/commands/bug-hunt.md and run one pass"


@pytest.fixture(autouse=True)
def _no_agent_env(monkeypatch):
    for name in ("HIVE_PAGER_SLOT", "HIVE_PAGER_SESSION", "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.delenv(name, raising=False)


class FakeOpener(ide_targets.Opener):
    def __init__(self, *programs: str, broken: bool = False) -> None:
        self.programs = programs
        self.broken = broken
        self.ran: list[list[str]] = []
        self.links: list[str] = []

    def which(self, name: str) -> str | None:
        return f"C:/apps/{name}/bin/{name}.cmd" if name in self.programs else None

    def run(self, args: list[str], cwd: Path) -> None:
        if self.broken:
            raise subprocess.CalledProcessError(1, args)
        self.ran.append(args[1:])

    def open_link(self, url: str) -> None:
        if self.broken:
            raise OSError("no handler")
        self.links.append(url)

    def sleep(self, seconds: float) -> None:
        pass


def _project(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    command = repo / ".cursor" / "commands" / "bug-hunt.md"
    command.parent.mkdir(parents=True)
    command.write_text("hunt\n", encoding="utf-8")
    sessions = tmp_path / "claude" / "sessions"
    sessions.mkdir(parents=True)
    return repo, sessions


def test_only_installed_editors_are_offered_and_copy_always_is() -> None:
    assert list(ide_targets.choices(FakeOpener().which).values()) == ["ide:copy"]
    offered = ide_targets.choices(FakeOpener("cursor", "zed").which)
    assert list(offered.values()) == ["ide:cursor", "ide:zed", "ide:copy"]
    assert all("you press Enter" in label for label in list(offered)[:2])


def test_cursors_own_code_command_is_not_taken_for_vs_code() -> None:
    assert ide_targets.installed(lambda name: "C:/cursor/bin/code.cmd" if name == "code" else None) == []


def test_vs_code_opens_the_project_then_a_chat_in_it(tmp_path: Path) -> None:
    opener = FakeOpener("code")
    outcome, why = ide_targets.send("ide:vscode", tmp_path, TEXT, opener)
    assert outcome == "opened" and "VS Code" in why
    assert opener.ran == [["."], ["chat", "--reuse-window", "--mode", "agent", TEXT]]


@pytest.mark.parametrize("key,start", [
    ("cursor", "cursor://anysphere.cursor-deeplink/prompt?text="),
    ("zed", "zed://agent?prompt="),
])
def test_cursor_and_zed_get_a_filled_in_chat_to_confirm(tmp_path: Path, key: str, start: str) -> None:
    opener = FakeOpener(key)
    outcome, why = ide_targets.send(f"ide:{key}", tmp_path, TEXT, opener)
    assert outcome == "opened" and "Press Enter" in why
    (url,) = opener.links
    assert url.startswith(start) and " " not in url and unquote(url[len(start):]) == TEXT


def test_an_editor_that_will_not_open_is_a_failure(tmp_path: Path) -> None:
    for key, program in (("vscode", "code"), ("zed", "zed")):
        assert ide_targets.send(f"ide:{key}", tmp_path, TEXT, FakeOpener(program, broken=True))[0] == "failed"
    assert ide_targets.send("ide:zed", tmp_path, TEXT, FakeOpener())[0] == "not_found"


def test_the_command_text_is_safe_on_a_command_line() -> None:
    from hive_planner.launcher.cursor_chat_delivery import PHRASE_COMMANDS

    for phrase, path in PHRASE_COMMANDS.items():
        text = ide_targets.command_text(phrase, path)
        assert text.isascii() and not set(text) & set('"&|<>^%\r\n')


def test_execute_to_an_editor_leaves_the_text_to_copy(tmp_path: Path) -> None:
    repo, sessions = _project(tmp_path)
    target = ClaudeChatTarget(sessions, opener=FakeOpener("cursor"))
    assert execute_controls("Bug hunt", "ide:cursor", repo, target) == "opened"
    assert target.clipboard == TEXT
    copy = ClaudeChatTarget(sessions)
    assert execute_controls("Bug hunt", "ide:copy", repo, copy) == "copied" and copy.clipboard == TEXT
    assert not (repo / pager.CONFIG_NAME).exists()  # the pager is not involved
    assert len({outcome_text(o) for o in ("sent", "queued", "opened", "copied")}) == 4


def test_a_loop_that_is_not_installed_opens_nothing(tmp_path: Path) -> None:
    repo, sessions = _project(tmp_path)
    opener = FakeOpener("cursor")
    assert execute_controls("CodeSpec", "ide:cursor", repo, ClaudeChatTarget(sessions, opener=opener)) == "refused"
    assert opener.links == []


def test_another_agent_on_the_pager_is_listed_and_gets_the_page(tmp_path: Path) -> None:
    repo, sessions = _project(tmp_path)
    pager_onboard.join(repo, "codex", "codex-session-1")
    pager_onboard.join(repo, "oldchat", "claude-closed-1")
    log = sessions.parent / "projects" / "d--repo" / "claude-closed-1.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("{}\n", encoding="utf-8")  # a closed Claude Code chat: not offered
    assert other_agents(repo, sessions) == {"codex (other agent on the pager)": "pager:codex"}
    target = ClaudeChatTarget(sessions)
    assert execute_controls("Bug hunt", "pager:codex", repo, target) == "queued" and "inbox" in target.reason
    assert execute_controls("Bug hunt", "pager:codex", repo, target) == "queued" and "not read" in target.reason
    (card,) = pager.wait(repo, "codex", 5, one=True)
    assert card["trust"] == "human" and card["body"].startswith("bug hunt\n")
    assert execute_controls("Bug hunt", "pager:gone", repo, target) == "not_found"


def test_a_network_folder_is_not_opened_in_the_wrong_place() -> None:
    opener = FakeOpener("code")
    outcome, why = ide_targets.send("ide:vscode", Path("//server/share/project"), TEXT, opener)
    assert outcome == "failed" and "network folder" in why and opener.ran == []


def test_an_editor_is_started_without_another_editors_variables() -> None:
    env = {"PATH": "p", "VSCODE_IPC_HOOK": "x", "CURSOR_LAYOUT": "x", "ELECTRON_RUN_AS_NODE": "1", "HOME": "h"}
    assert ide_targets.clean_env(env) == {"PATH": "p", "HOME": "h"}


def test_a_program_file_inside_the_project_is_never_run(tmp_path: Path, monkeypatch) -> None:
    for name in ("code", "code.cmd", "zed", "zed.cmd"):
        (tmp_path / name).write_text("", encoding="utf-8")
        (tmp_path / name).chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join([".", ""]))
    assert ide_targets.find_program("code") is None and ide_targets.find_program("zed") is None


def test_vs_code_is_found_behind_cursors_code_command(tmp_path: Path, monkeypatch) -> None:
    for folder in ("cursor/bin", "Cursor Smith/VS Code/bin"):
        (tmp_path / folder).mkdir(parents=True)
        for name in ("code.cmd", "code"):
            program = tmp_path / folder / name
            program.write_text("", encoding="utf-8")
            program.chmod(0o755)
    monkeypatch.setenv("PATH", os.pathsep.join(str(tmp_path / f) for f in ("cursor/bin", "Cursor Smith/VS Code/bin")))
    assert "Cursor Smith" in ide_targets.find_program("code")


def test_entries_with_the_same_name_do_not_replace_each_other() -> None:
    chat = {"title": ide_targets.COPY_LABEL, "name": "", "id": "ag-1", "session": "s1"}
    choices = HivePlannerApp.controls_chat_choices([chat])
    HivePlannerApp.add_chat_choice(choices, ide_targets.COPY_LABEL, ide_targets.COPY_ID)
    assert sorted(choices.values()) == ["ide:copy", "s1"]


def test_the_page_names_the_command_file_by_its_full_path(tmp_path: Path) -> None:
    repo, _ = _project(tmp_path)
    named = page_body("bug hunt", repo).split("read ")[1].split(" and run")[0]
    assert Path(named).is_absolute() and Path(named).is_file()
