"""One link check for every module that scans a folder (replaces 8 copies).

A Windows directory junction is not a symlink, so ``Path.is_symlink()`` leaves it in a
walk. ``Path.rglob`` and a hand-written walk then follow it and list, copy, or index files
that are not under the folder being scanned. A junction that points back into the tree
never ends.

``is_reparse_dir`` treats every reparse point as a link: a symlink, a junction, and a
cloud placeholder folder (OneDrive and similar). A scan does not enter any of them, so it
stays on this device and does not make a sync client download files.

The check is for the folders inside a scan. The folder a scan starts from is always read.

Spec: docs/specs/module-consolidation/spec.md (R1, R2, R9).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

REPARSE_ATTRIBUTE = 0x400


def is_reparse_dir(path: Path) -> bool:
    """True for a symlink or any Windows reparse point, cloud placeholders included."""
    if path.is_symlink():
        return True
    try:
        attrs = path.lstat().st_file_attributes  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False
    return bool(attrs & REPARSE_ATTRIBUTE)


def walk_files(root: Path, skip_dir: Callable[[Path], bool]) -> list[Path]:
    """Files under root, in directory order. A folder that ``skip_dir`` accepts is not entered.

    Each directory is entered once by its resolved path, so a junction back into the
    tree is not walked again.
    """
    found: list[Path] = []
    seen: set[Path] = set()

    def scan(current: Path) -> None:
        try:
            key = current.resolve()
        except OSError:
            return
        if key in seen:
            return
        seen.add(key)
        try:
            entries = list(current.iterdir())
        except OSError:
            return
        for path in entries:
            if path.is_dir():
                if skip_dir(path):
                    continue
                scan(path)
                continue
            if path.is_file():
                found.append(path)

    scan(root)
    return found
