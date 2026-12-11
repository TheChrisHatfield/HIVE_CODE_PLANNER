"""Home → Update refreshes Hive-owned files without losing the user's choices."""
from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from hive_planner.bootstrap import init_project
from hive_planner.config import RepoPaths
from hive_planner.launcher.service import run_project_bug_hunt_install, run_update_linked_repo
from hive_planner.vendor_sync import same_content

HIVE = Path(__file__).resolve().parents[1]
GUIDE = "spec-kit-agent-integration.md"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    target = tmp_path / "proj"
    init_project(RepoPaths(root=HIVE), target, name="proj", agent_handoff="unified")
    assert _update(target)["ok"]
    return target


def _update(target: Path) -> dict:
    return run_update_linked_repo(target, hive_planner_root=HIVE)


def test_update_keeps_the_chosen_bug_hunt_settings(project: Path) -> None:
    assert run_project_bug_hunt_install(project, iterations=7, pause_seconds=3)["ok"]
    assert _update(project)["files_written"] == []
    packet = (project / ".hive" / "bug-hunt" / "AGENT_PROMPT.md").read_text(encoding="utf-8")
    assert "Stop after 7 committed fixes" in packet
    assert "This run's pause is 3 seconds" in packet


@pytest.mark.parametrize("rel", [GUIDE, ".cursor/rules/bug-hunt.mdc", ".cursor/rules/architecture.mdc"])
def test_update_keeps_a_copy_of_what_it_replaces(project: Path, rel: str) -> None:
    path = project / rel
    path.write_text(path.read_text(encoding="utf-8") + "\nMY EDIT\n", encoding="utf-8")
    result = _update(project)
    assert rel in result["files_written"]
    assert "MY EDIT" not in path.read_text(encoding="utf-8")
    assert "MY EDIT" in (project / result["backup_dir"] / rel).read_text(encoding="utf-8")


def test_nothing_replaced_means_no_backup(project: Path) -> None:
    assert "backup_dir" not in _update(project)
    assert not (project / ".hive" / "update-backups").exists()


def test_line_endings_alone_are_not_a_change(project: Path) -> None:
    for path in project.rglob("*"):
        if path.is_file() and path.suffix in {".md", ".py", ".json", ".mdc"}:
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert _update(project)["files_written"] == []


def test_binary_files_must_match_exactly() -> None:
    assert same_content(b"a\r\n", b"a\n")
    assert not same_content(b"\x00a\r\n", b"\x00a\n")


def test_update_does_not_copy_python_cache(project: Path) -> None:
    assert not list(project.rglob("*.pyc"))


def test_read_only_file_is_explained(project: Path) -> None:
    path = project / GUIDE
    path.write_text("changed\n", encoding="utf-8")
    os.chmod(path, stat.S_IREAD)
    try:
        result = _update(project)
    finally:
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    assert result["ok"] is False
    assert GUIDE in result["error"] and "try again" in result["error"]
