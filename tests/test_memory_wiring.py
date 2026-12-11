"""The Home tab's Memory buttons: writing AGENTS.md keeps the file as it was, and the audit trail survives."""

from __future__ import annotations

import codecs
from pathlib import Path

import pytest

from hive_planner.launcher.service import run_agents_memory_propose
from hive_planner.text_files import write_text_like

AGENTS = """# AGENTS.md

## Repository root

Here.

## Planning Rosetta Stone (required anchor)

- **File:** `docs/planning-rosetta-stone.md`

## Startup read order

See START_HERE.md.

## Delta model

Holistic, macro, micro.

## Active feature

None

## Durable Workspace Facts

- Use Python 3.11 for local development. # operational
"""


def _project(tmp_path: Path, data: bytes) -> Path:
    root = tmp_path / "proj"
    (root / "docs" / "proposals").mkdir(parents=True)
    (root / "AGENTS.md").write_bytes(data)
    (root / "START_HERE.md").write_text("# Start here\n", encoding="utf-8")
    return root


def _candidates(root: Path, text: str, name: str = "candidates.md") -> Path:
    path = root / "docs" / "proposals" / name
    path.write_text(f"- {text} # operational\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("previous", [
    b"a\nb\n", b"a\r\nb\r\n", codecs.BOM_UTF8 + b"a\r\nb\r\n", codecs.BOM_UTF8 + b"a\nb\n",
])
def test_a_rewrite_keeps_the_line_endings_and_the_mark(tmp_path: Path, previous: bytes) -> None:
    from hive_planner.text_files import decode_text, lf_newlines

    path = tmp_path / "file.md"
    write_text_like(path, lf_newlines(decode_text(previous)), previous)
    assert path.read_bytes() == previous


def test_a_utf16_file_is_saved_as_utf8(tmp_path: Path) -> None:
    path = tmp_path / "file.md"
    write_text_like(path, "a\nb\n", codecs.BOM_UTF16_LE + "a\r\nb\r\n".encode("utf-16-le"))
    assert path.read_bytes() == b"a\r\nb\r\n"


@pytest.mark.parametrize("data", [AGENTS.encode(), codecs.BOM_UTF8 + AGENTS.replace("\n", "\r\n").encode()])
def test_adding_a_fact_changes_only_that_line(tmp_path: Path, data: bytes) -> None:
    root = _project(tmp_path, data)
    result = run_agents_memory_propose(root, _candidates(root, "Run `py -3.11 -m gamma` to build."), apply=True)
    assert result["ok"] and result["applied"], result
    after = (root / "AGENTS.md").read_bytes()
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    added = [line for line in after.split(newline) if line not in data.split(newline)]
    assert len(added) == 1 and b"gamma" in added[0]
    assert after.startswith(codecs.BOM_UTF8) == data.startswith(codecs.BOM_UTF8)
    assert after.count(b"\r\n") == (after.count(b"\n") if newline == b"\r\n" else 0)


def test_applying_the_same_file_twice_says_it_is_already_saved(tmp_path: Path) -> None:
    root = _project(tmp_path, AGENTS.encode())
    source = _candidates(root, "Run `py -3.11 -m gamma` to build.")
    run_agents_memory_propose(root, source, apply=True)
    saved = (root / "AGENTS.md").read_bytes()
    again = run_agents_memory_propose(root, source, apply=True)
    assert again["ok"] and again["noop"] and not again["applied"], again
    assert (root / "AGENTS.md").read_bytes() == saved


def test_two_runs_in_one_second_keep_both_reports(tmp_path: Path) -> None:
    root = _project(tmp_path, AGENTS.encode())
    paths = [run_agents_memory_propose(root, _candidates(root, f"Run `py -3.11 -m {n}`.", f"{n}.md"),
                                       apply=True)["proposal_path"] for n in ("alpha", "beta", "delta")]
    assert len(set(paths)) == 3
    assert all((root / p).is_file() for p in paths)
