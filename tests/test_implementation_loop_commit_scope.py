"""The loop commit takes the task's files and nothing else."""

from __future__ import annotations

from pathlib import Path

import pytest

from hive_planner.implementation_loop import (
    CoordinatorError,
    assess_implementation_readiness,
    coordinator_commit,
    coordinator_handoff,
    coordinator_start,
)
from test_implementation_loop_coordinator import (  # noqa: F401 - loop_root is a fixture
    _git,
    _install_ready,
    _pass_roles_to_reviewer,
    loop_root,
)


def _head_files(root: Path) -> set[str]:
    return set(_git(root, "show", "--name-only", "--no-renames", "--format=", "HEAD").stdout.split())


def _start(root: Path) -> None:
    for name in ("old.py", "gone.py"):
        (root / name).write_text(f"# {name}\n" * 5, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "files")
    _install_ready(root)
    assert coordinator_start(root, "feature-x").ok


def test_commit_leaves_files_that_were_already_staged(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "docs" / "ideas.md").write_text("mine\n", encoding="utf-8")
    _git(loop_root, "add", "docs/ideas.md")
    assert coordinator_start(loop_root, "feature-x").ok
    (loop_root / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
    _git(loop_root, "add", "-f", ".env")
    (loop_root / "work.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)

    assert coordinator_commit(loop_root).ok

    files = _head_files(loop_root)
    assert "work.py" in files
    assert not files & {".env", "docs/ideas.md"}
    still_staged = _git(loop_root, "diff", "--cached", "--name-only").stdout.split()
    assert {".env", "docs/ideas.md"} <= set(still_staged)


def test_commit_takes_a_file_removed_with_git_rm(loop_root: Path) -> None:
    _start(loop_root)
    _git(loop_root, "rm", "-q", "gone.py")
    _pass_roles_to_reviewer(loop_root)

    assert coordinator_commit(loop_root).ok
    assert "gone.py" in _head_files(loop_root)
    assert not _git(loop_root, "ls-files", "gone.py").stdout


def test_commit_takes_both_sides_of_a_git_mv(loop_root: Path) -> None:
    _start(loop_root)
    _git(loop_root, "mv", "old.py", "new.py")
    _pass_roles_to_reviewer(loop_root)

    assert coordinator_commit(loop_root).ok
    assert {"old.py", "new.py"} <= _head_files(loop_root)
    assert _git(loop_root, "ls-files", "old.py", "new.py").stdout.split() == ["new.py"]


def test_commit_reads_bracket_names_literally(loop_root: Path) -> None:
    for name in ("a.py", "[a].py"):
        (loop_root / name).write_text("before\n", encoding="utf-8")
    _git(loop_root, "add", "-A")
    _git(loop_root, "commit", "-m", "files")
    _install_ready(loop_root)
    (loop_root / "a.py").write_text("the human's edit\n", encoding="utf-8")
    assert coordinator_start(loop_root, "feature-x", allow_dirty=True).ok
    (loop_root / "[a].py").write_text("after\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)

    assert coordinator_commit(loop_root).ok

    files = _head_files(loop_root)
    assert "[a].py" in files
    assert "a.py" not in files


def test_second_start_keeps_the_task_work_in_the_commit(loop_root: Path) -> None:
    _install_ready(loop_root)
    assert coordinator_start(loop_root, "feature-x").ok
    (loop_root / "work.py").write_text("x = 1", encoding="utf-8")

    again = coordinator_start(loop_root, "feature-x", allow_dirty=True)

    assert "work.py" in again.detail
    _pass_roles_to_reviewer(loop_root)
    assert coordinator_commit(loop_root).ok
    assert "work.py" in _head_files(loop_root)


def test_second_start_still_leaves_earlier_edits_out(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "theirs.py").write_text("before the loop", encoding="utf-8")
    assert coordinator_start(loop_root, "feature-x", allow_dirty=True).ok
    (loop_root / "work.py").write_text("x = 1", encoding="utf-8")
    assert coordinator_start(loop_root, "feature-x", allow_dirty=True).ok
    _pass_roles_to_reviewer(loop_root)

    assert coordinator_commit(loop_root).ok

    files = _head_files(loop_root)
    assert "work.py" in files
    assert "theirs.py" not in files


def test_handoff_refuses_a_role_that_does_not_exist(loop_root: Path) -> None:
    _install_ready(loop_root)
    assert coordinator_start(loop_root, "feature-x").ok

    with pytest.raises(CoordinatorError, match="role must be"):
        coordinator_handoff(loop_root, "code")

    assert coordinator_handoff(loop_root, "Coder").round_trips == 1


def test_commit_during_a_merge_says_what_to_do_and_keeps_the_box_open(loop_root: Path) -> None:
    _install_ready(loop_root)
    assert coordinator_start(loop_root, "feature-x").ok
    head = _git(loop_root, "rev-parse", "HEAD").stdout.strip()
    (loop_root / ".git" / "MERGE_HEAD").write_text(head, encoding="utf-8")
    (loop_root / "work.py").write_text("x = 1", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)

    with pytest.raises(CoordinatorError, match="merge is in progress"):
        coordinator_commit(loop_root)

    tasks = (loop_root / "docs/specs/feature-x/tasks.md").read_text(encoding="utf-8")
    assert "- [ ] T001" in tasks


def test_status_of_another_feature_does_not_show_this_loops_task(loop_root: Path) -> None:
    _install_ready(loop_root)
    assert coordinator_start(loop_root, "feature-x").ok

    assert assess_implementation_readiness(loop_root, "feature-x").current_task == "T001"
    other = assess_implementation_readiness(loop_root, "feature-y")
    assert other.current_task == ""
    assert other.state_status == "running"
