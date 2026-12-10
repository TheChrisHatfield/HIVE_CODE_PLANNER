"""The trunk opt-in: off by default, and lifting it changes only the trunk rule."""

import json

import pytest

import hive_planner.implementation_loop as mod
from hive_planner.cli import main
from hive_planner.implementation_loop import (
    CoordinatorError,
    LoopState,
    read_allow_trunk,
    read_dirty_override,
    set_allow_trunk,
    set_dirty_override,
)


def _on_trunk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "_current_branch", lambda root: "main")
    monkeypatch.setattr(mod, "_resolve_trunk", lambda root: "main")


def test_default_refuses_trunk(tmp_path, monkeypatch):
    _on_trunk(monkeypatch)
    assert read_allow_trunk(tmp_path) is False
    with pytest.raises(CoordinatorError, match="trunk"):
        mod._require_non_trunk(tmp_path, "commit")


def test_opt_in_accepts_trunk_and_can_be_turned_off(tmp_path, monkeypatch):
    _on_trunk(monkeypatch)
    set_allow_trunk(tmp_path, True)
    assert mod._require_non_trunk(tmp_path, "commit") == "main"
    set_allow_trunk(tmp_path, False)
    with pytest.raises(CoordinatorError, match="trunk"):
        mod._require_non_trunk(tmp_path, "commit")


def test_opt_in_still_refuses_detached_head(tmp_path, monkeypatch):
    set_allow_trunk(tmp_path, True)
    monkeypatch.setattr(mod, "_current_branch", lambda root: "HEAD")
    with pytest.raises(CoordinatorError, match="no current git branch"):
        mod._require_non_trunk(tmp_path, "commit")


@pytest.mark.parametrize("content", ["{not json", "[]", '{"allow_trunk": "false"}', '{"allow_trunk": 1}'])
def test_only_a_literal_true_opens_trunk(tmp_path, content):
    path = mod._settings_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(content, encoding="utf-8")
    assert read_allow_trunk(tmp_path) is False


def test_each_setting_keeps_the_other(tmp_path):
    set_dirty_override(tmp_path, "allow")
    set_allow_trunk(tmp_path, True)
    set_dirty_override(tmp_path, "block")
    assert read_allow_trunk(tmp_path) is True
    assert read_dirty_override(tmp_path) == "block"


def test_cli_sets_and_shows_allow_trunk(tmp_path, capsys):
    assert main(["--root", str(tmp_path), "implementation-loop", "settings", "--allow-trunk", "on"]) == 0
    assert json.loads(capsys.readouterr().out)["allow_trunk"] is True
    assert main(["--root", str(tmp_path), "implementation-loop", "settings", "--allow-trunk", "off"]) == 0
    assert json.loads(capsys.readouterr().out)["allow_trunk"] is False


def test_no_pull_request_from_trunk(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_resolve_trunk", lambda root: "main")

    def fail(*args):
        raise AssertionError("gh must not run on trunk")

    monkeypatch.setattr(mod, "_gh", fail)
    state = LoopState(pack=mod.PACK_4, branch="main", pr_url="https://example.invalid/pr/1")
    assert mod._open_or_reuse_pull_request(tmp_path, state, "feature-x") == ""
