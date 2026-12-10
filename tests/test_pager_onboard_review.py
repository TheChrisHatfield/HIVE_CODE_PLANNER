"""Onboarding review fixes: bindings that cannot be edited, broken or stale hooks, and MCP flags."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from hive_planner import mcp_server, pager, pager_prune
from hive_planner import pager_onboard as onboard


def _project(tmp_path: Path, text: str = "") -> Path:
    (tmp_path / pager.CONFIG_NAME).write_text(text, encoding="utf-8")
    return tmp_path


def _bound(root: Path, session: str) -> list[str]:
    slots = pager.load_config(root)["slots"]
    return sorted(s for s, body in slots.items() if body.get("session") == session)


def test_leave_removes_a_quoted_session_key(tmp_path: Path):
    root = _project(tmp_path, '[slots."old"]\n"session" = "s1"\n')
    assert onboard.leave(root, "s1") == ["old"]
    assert _bound(root, "s1") == []


@pytest.mark.parametrize("text", [
    '[slots]\nold = { session = "s1" }\n',
    'slots.old.session = "s1"\n',
    '[slots]\nold.session = "s1"\n',
])
def test_a_binding_that_cannot_be_edited_is_refused_not_reported_removed(tmp_path: Path, text: str):
    root = _project(tmp_path, text)
    with pytest.raises(pager.PagerError, match="cannot remove the binding"):
        onboard.leave(root, "s1")
    with pytest.raises(pager.PagerError, match="cannot remove the binding"):
        onboard.join(root, "new", "s1", force=True)
    assert _bound(root, "s1") == ["old"]


def test_prune_skips_a_binding_it_cannot_edit_and_does_the_rest(tmp_path: Path):
    root = _project(tmp_path, 'slots.old.session = "gone"\n[slots.ok]\nsession = "gone2"\n')
    result = pager_prune.apply(root, now=time.time() + 400 * 86400, scope="full")
    assert "old" not in result["unbound"] and "old" not in result["retired"]
    assert _bound(root, "gone") == ["old"] and _bound(root, "gone2") == []


def _settings(root: Path, data: object) -> Path:
    path = onboard.settings_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("data", [
    {"hooks": [1]},
    {"hooks": "x"},
    {"hooks": {"Stop": [{"hooks": 5}]}},
    {"hooks": {"Stop": [{"hooks": [{"command": "py", "args": 5}]}]}},
])
def test_odd_settings_do_not_crash_the_installed_check(tmp_path: Path, data: object):
    _settings(tmp_path, data)
    assert onboard.hooks_installed(tmp_path) is False


def test_a_hook_pointing_at_a_moved_checkout_is_repaired(tmp_path: Path):
    gone = (tmp_path / "moved" / "scripts" / "pager_listen_hook.py").as_posix()
    path = _settings(tmp_path, {"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": "py", "args": ["-3.11", gone, "auto"]}]}]}})
    assert onboard.hooks_installed(tmp_path) is False
    result = onboard.install_hooks(tmp_path)
    assert result["repaired"] == ["Stop"] and "Stop" not in result["added"] + result["kept"]
    stop = json.loads(path.read_text(encoding="utf-8"))["hooks"]["Stop"]
    assert len(stop) == 1 and gone not in stop[0]["hooks"][0]["args"]
    assert onboard.hooks_installed(tmp_path) is True


def test_mcp_join_does_not_take_a_slot_on_the_string_false(tmp_path: Path):
    root = _project(tmp_path)
    onboard.join(root, "alpha", "chat-one")
    result = mcp_server._tool_pager_join(
        {"project_root": str(root), "root": str(root), "slot": "alpha", "session": "chat-two", "force": "false"})
    assert result["ok"] is False and "true or false" in result["error"]
    assert _bound(root, "chat-one") == ["alpha"]


SEAL = '[slots.inside]\n[slots.peer]\n[clusters.vault]\nmembers = ["inside", "peer"]\nsilo = true\n'


def test_joining_into_a_seal_needs_the_users_yes(tmp_path: Path):
    root = _project(tmp_path, SEAL)
    with pytest.raises(pager.PagerError, match="permission needed"):
        onboard.join(root, "inside", "s1")
    with pytest.raises(pager.PagerError, match="permission needed"):
        onboard.join(root, "inside", "s1", force=True)
    assert _bound(root, "s1") == []
    assert onboard.join(root, "inside", "s1", operator_confirm=True)["slot"] == "inside"
    assert onboard.join(root, "inside", "s1")["unchanged"] is True  # already in: nothing to ask


def test_a_sealed_chat_cannot_leave_or_move_out_on_its_own(tmp_path: Path):
    root = _project(tmp_path, SEAL)
    onboard.join(root, "inside", "s1", operator_confirm=True)
    with pytest.raises(pager.PagerError, match="out of the sealed cluster"):
        onboard.leave(root, "s1")
    with pytest.raises(pager.PagerError, match="out of the sealed cluster"):
        onboard.join(root, "fresh", "s1", force=True)
    assert _bound(root, "s1") == ["inside"]
    assert onboard.join(root, "peer", "s1", force=True)["slot"] == "peer"  # same seal: nothing is crossed
    assert onboard.leave(root, "s1", operator_confirm=True) == ["peer"]


def test_mcp_leave_needs_a_real_true_to_cross_a_seal(tmp_path: Path):
    root = _project(tmp_path, SEAL)
    onboard.join(root, "inside", "s1", operator_confirm=True)
    args = {"project_root": str(root), "root": str(root), "session": "s1"}
    assert mcp_server._tool_pager_leave({**args, "operator_confirm": "true"})["ok"] is False
    assert mcp_server._tool_pager_leave({**args, "operator_confirm": True})["left"] == ["inside"]
