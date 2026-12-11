"""Agents from IDEs other than Claude Code on the pager (spec pager_system, R120)."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from hive_planner import mcp_server, pager, pager_onboard, pager_prune


@pytest.fixture(autouse=True)
def _no_chat_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CLAUDE_CODE_SESSION_ID", "HIVE_PAGER_SESSION", "HIVE_PAGER_SLOT"):
        monkeypatch.delenv(name, raising=False)


def _join(root: Path, name: str) -> dict:
    return pager_onboard.join(root, name, pager_onboard.other_ide_session(name))


def _plan(root: Path, tmp_path: Path, **kwargs) -> dict:
    return pager_prune.plan(root, projects_dir=tmp_path / "none", sessions_dir=tmp_path / "none", **kwargs)


def test_an_agent_joins_by_name_and_is_told_to_check(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert pager.main(["--root", str(tmp_path), "join", "cursor-bot", "--other-ide"]) == 0
    out = capsys.readouterr().out
    assert "Nothing wakes you" in out and "install-hooks" not in out
    assert "--session ide-cursor-bot" in out
    assert pager.load_config(tmp_path)["slots"]["cursor-bot"]["session"] == "ide-cursor-bot"


def test_a_name_is_required(tmp_path: Path) -> None:
    with pytest.raises(pager.PagerError, match="give the agent a name"):
        pager_onboard.other_ide_session(None)


def test_cleanup_keeps_it_until_it_has_been_idle(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _join(root, "zed-bot")
    assert _plan(root, tmp_path)["unbind"] == []
    later = time.time() + 40 * 86400
    assert [row["slot"] for row in _plan(root, tmp_path, now=later)["unbind"]] == ["zed-bot"]


def test_mcp_join_from_another_ide(tmp_path: Path) -> None:
    joined = mcp_server._tool_pager_join({"root": str(tmp_path), "slot": "vs-bot", "other_ide": True})
    assert joined["ok"] and "Nothing wakes you" in joined["brief"]
    refused = mcp_server._tool_pager_join({"root": str(tmp_path), "slot": "other"})
    assert not refused["ok"] and "--other-ide" in refused["error"]


def test_the_window_lists_it_so_it_can_be_removed(tmp_path: Path) -> None:
    from hive_planner.launcher.pager_panel import chat_label, snapshot

    _join(tmp_path, "junie-bot")
    listed = [chat for chat in snapshot(tmp_path)["chats"] if chat.get("other_ide")]
    assert [chat["slot"] for chat in listed] == ["junie-bot"]
    assert "another IDE" in chat_label(listed[0])
    assert pager_onboard.leave(tmp_path, listed[0]["session"]) == ["junie-bot"]


def _age(root: Path, days: int = 40) -> None:
    old = time.time() - days * 86400
    for path in (root / ".hive" / "pager").rglob("*"):
        if path.is_file():
            os.utime(path, (old, old))


@pytest.mark.parametrize("command", [
    ["wait", "bot", "--one", "--timeout", "1"],
    ["read", "bot"],
    ["page", "other", "--from", "bot", "--body", "x"],
    ["whoami", "--session", "ide-bot"],
])
def test_using_the_pager_keeps_it_from_cleanup(tmp_path: Path, command: list[str]) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _join(root, "bot")
    _join(root, "other")
    _age(root)
    pager.main(["--root", str(root), *command])
    assert "bot" not in [row["slot"] for row in _plan(root, tmp_path)["unbind"]]


@pytest.mark.parametrize("tool, arguments", [
    ("_tool_pager_read", {"slot": "bot"}),
    ("_tool_pager_ack", {"slot": "bot", "upto": 0}),
    ("_tool_pager_page", {"to": "other", "from": "bot", "body": "x"}),
])
def test_using_it_through_mcp_counts_too(tmp_path: Path, tool: str, arguments: dict) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _join(root, "bot")
    _join(root, "other")
    _age(root)
    getattr(mcp_server, tool)({"root": str(root), **arguments})
    assert "bot" not in [row["slot"] for row in _plan(root, tmp_path)["unbind"]]


def test_the_id_alone_keeps_the_name(tmp_path: Path) -> None:
    from hive_planner import pager_clusters

    assert pager_onboard.join(tmp_path, None, "ide-solo")["slot"] == "solo"
    assert pager_clusters.join(tmp_path, "dev", "ide-newbie")["slot"] == "newbie"


def test_a_moved_agent_is_told_the_id_it_really_has(tmp_path: Path) -> None:
    _join(tmp_path, "first")
    pager_onboard.join(tmp_path, "second", "ide-first", force=True)
    assert "--session ide-first" in pager_onboard.other_ide_brief(tmp_path, "second")


def test_the_wake_limit_does_not_hold_its_pages(tmp_path: Path) -> None:
    _join(tmp_path, "bot")
    _join(tmp_path, "boss")
    sent = [pager.page(tmp_path, "bot", "boss", f"msg {i}")["status"] for i in range(15)]
    assert sent == ["pending"] * 15


def test_status_does_not_ask_for_a_listener(tmp_path: Path) -> None:
    _join(tmp_path, "bot")
    _join(tmp_path, "boss")
    pager.page(tmp_path, "bot", "boss", "hello")
    line = pager.status(tmp_path, "bot")["slots"][0]["diagnosis"]
    assert "another IDE" in line and "Monitor" not in line


def test_mcp_refuses_two_different_identities(tmp_path: Path) -> None:
    refused = mcp_server._tool_pager_join(
        {"root": str(tmp_path), "slot": "bot", "other_ide": True, "session": "something-else"})
    assert not refused["ok"] and "not both" in refused["error"]


def test_a_folder_name_with_a_dollar_sign_is_not_expanded(tmp_path: Path) -> None:
    root = tmp_path / "my $(project)"
    root.mkdir()
    _join(root, "bot")
    assert f"--root '{root.resolve()}'" in pager_onboard.other_ide_brief(root, "bot")


def test_a_received_card_quotes_a_dollar_sign_folder_safely(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    root = tmp_path / "my $(project)"
    root.mkdir()
    _join(root, "bot")
    _join(root, "boss")
    pager.page(root, "bot", "boss", "hello")
    assert pager.main(["--root", str(root), "wait", "bot", "--one", "--timeout", "1"]) == 0
    card = capsys.readouterr().out
    assert f"--root '{root.resolve()}'" in card and f'--root "{root.resolve()}"' not in card


def test_its_pages_do_not_spend_the_daily_wake_budget(tmp_path: Path) -> None:
    (tmp_path / "hive-pager.toml").write_text("[timing]\ndaily_wake_budget = 5\n", encoding="utf-8")
    _join(tmp_path, "bot")
    _join(tmp_path, "boss")
    pager_onboard.join(tmp_path, "chat", "11111111-2222-3333-4444-555555555555")
    for i in range(8):
        pager.page(tmp_path, "bot", "boss", f"msg {i}")
    assert pager.page(tmp_path, "chat", "boss", "hello")["status"] == "pending"


def test_joining_a_cluster_counts_as_activity(tmp_path: Path) -> None:
    from hive_planner import pager_clusters

    root = tmp_path / "repo"
    root.mkdir()
    _join(root, "bot")
    _age(root)
    pager_clusters.join(root, "dev", "ide-bot")
    assert _plan(root, tmp_path)["unbind"] == []


def test_noting_activity_never_fails_the_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _join(tmp_path, "bot")

    def locked(*args, **kwargs):
        raise PermissionError("file is locked")

    monkeypatch.setattr(pager, "ensure_store", locked)
    pager_onboard.note_activity(tmp_path, "bot")


def test_a_job_goes_to_a_member_that_has_not_left(tmp_path: Path) -> None:
    from hive_planner import pager_clusters

    for name in ("gone", "here", "boss"):
        _join(tmp_path, name)
    pager_clusters.create(tmp_path, "pool", mode="any", members=["gone", "here"])
    pager_onboard.leave(tmp_path, "ide-gone")
    for i in range(4):
        pager_clusters.page_cluster(tmp_path, "pool", "boss", f"job {i}")
    assert pager.read_open(tmp_path, "gone") == [] and len(pager.read_open(tmp_path, "here")) == 4


def test_mcp_wait_with_no_timeout_is_short_for_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _join(tmp_path, "bot")
    asked: list[float] = []
    monkeypatch.setattr(pager, "wait", lambda root, slot, timeout, one=False: asked.append(timeout) or [])
    monkeypatch.delenv("HIVE_MCP_CLIENT_TIMEOUT_S", raising=False)
    mcp_server._tool_pager_wait({"root": str(tmp_path), "slot": "bot"})
    mcp_server._tool_pager_wait({"root": str(tmp_path), "slot": "bot", "timeout": 45})
    assert asked == [mcp_server.OTHER_IDE_WAIT_S, 45]


@pytest.mark.parametrize("tool, arguments", [
    ("_tool_pager_prune", {"apply": "false"}),
    ("_tool_pager_wait", {"slot": "bot", "timeout": 0.1, "all": "false"}),
    ("_tool_pager_nest", {"action": "set", "enabled": "false"}),
])
def test_mcp_refuses_yes_or_no_given_as_text(tmp_path: Path, tool: str, arguments: dict) -> None:
    _join(tmp_path, "bot")
    refused = getattr(mcp_server, tool)({"root": str(tmp_path), **arguments})
    assert not refused["ok"] and "true or false" in refused["error"]
    assert pager.load_config(tmp_path)["slots"]["bot"]["session"] == "ide-bot"
