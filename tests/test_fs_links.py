"""Shared symlink and junction checks (spec module-consolidation R1, R2)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from hive_planner import fs_links


def _junction(link: Path, target: Path) -> None:
    """Make a Windows directory junction, or skip where that is not possible."""
    if os.name != "nt":
        pytest.skip("directory junctions are Windows only")
    done = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        pytest.skip(f"could not create a junction: {done.stderr.strip() or done.stdout.strip()}")


class _FakeStat:
    def __init__(self, attributes: int) -> None:
        self.st_file_attributes = attributes


class _FakePath:
    """Stands in for a path whose lstat reports chosen Windows attributes."""

    def __init__(self, attributes: int | None, *, symlink: bool = False) -> None:
        self._attributes = attributes
        self._symlink = symlink

    def is_symlink(self) -> bool:
        return self._symlink

    def lstat(self) -> _FakeStat:
        if self._attributes is None:
            raise OSError("gone")
        return _FakeStat(self._attributes)


def test_a_plain_folder_and_a_file_are_not_links(tmp_path: Path) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    file = tmp_path / "note.txt"
    file.write_text("x", encoding="utf-8")

    for path in (folder, file, tmp_path / "missing"):
        assert fs_links.is_reparse_dir(path) is False


def test_a_symlink_is_a_link(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks need a privilege this account does not have")

    assert fs_links.is_reparse_dir(link) is True


def test_a_real_junction_is_a_link(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "junction"
    _junction(link, target)

    assert link.is_symlink() is False
    assert fs_links.is_reparse_dir(link) is True


def test_is_reparse_dir_counts_any_reparse_attribute() -> None:
    assert fs_links.is_reparse_dir(_FakePath(fs_links.REPARSE_ATTRIBUTE | 0x10)) is True
    assert fs_links.is_reparse_dir(_FakePath(0x10)) is False
    assert fs_links.is_reparse_dir(_FakePath(None)) is False
    assert fs_links.is_reparse_dir(_FakePath(0x10, symlink=True)) is True


def test_a_cloud_placeholder_folder_is_a_link_whatever_its_tag() -> None:
    """A cloud folder has the reparse attribute and is not a symlink. It is not entered (R9)."""
    cloud = _FakePath(fs_links.REPARSE_ATTRIBUTE | 0x10)

    assert cloud.is_symlink() is False
    assert fs_links.is_reparse_dir(cloud) is True


def test_fs_links_has_one_link_check() -> None:
    """A second check that enters a cloud folder needs a spec edit first (R9)."""
    for removed in ("is_link_dir", "reparse_tag", "has_reparse_attribute"):
        assert not hasattr(fs_links, removed)


def test_walk_files_reads_the_root_even_when_the_check_accepts_it(tmp_path: Path) -> None:
    """The check is for folders inside the scan. A project kept in a synced folder is still read."""
    (tmp_path / "top.txt").write_text("1", encoding="utf-8")
    (tmp_path / "inner").mkdir()
    (tmp_path / "inner" / "low.txt").write_text("2", encoding="utf-8")

    found = fs_links.walk_files(tmp_path, lambda _path: True)

    assert [path.name for path in found] == ["top.txt"]


def test_walk_files_lists_nested_files_and_skips_what_the_check_accepts(tmp_path: Path) -> None:
    (tmp_path / "a" / "deep").mkdir(parents=True)
    (tmp_path / "skipped").mkdir()
    (tmp_path / "top.txt").write_text("1", encoding="utf-8")
    (tmp_path / "a" / "mid.txt").write_text("2", encoding="utf-8")
    (tmp_path / "a" / "deep" / "low.txt").write_text("3", encoding="utf-8")
    (tmp_path / "skipped" / "hidden.txt").write_text("4", encoding="utf-8")

    found = fs_links.walk_files(tmp_path, lambda path: path.name == "skipped")

    assert sorted(path.name for path in found) == ["low.txt", "mid.txt", "top.txt"]


def test_walk_files_does_not_enter_a_junction_back_into_the_tree(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.txt").write_text("hi", encoding="utf-8")
    _junction(root / "again", root)

    assert [path.name for path in fs_links.walk_files(root, fs_links.is_reparse_dir)] == ["a.txt"]
    # Even with no check at all, the resolved-path guard ends the loop.
    assert [path.name for path in fs_links.walk_files(root, lambda _path: False)] == ["a.txt"]


def test_walk_files_returns_nothing_for_a_missing_root(tmp_path: Path) -> None:
    assert fs_links.walk_files(tmp_path / "missing", fs_links.is_reparse_dir) == []
