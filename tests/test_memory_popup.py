"""The popup after a memory save says what was saved."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hive_planner.cli import main
from hive_planner.notify import memory_saved_body, notify_memory_saved

AGENTS = """# AGENTS.md

## Repository root

here

## Planning Rosetta Stone

`docs/planning-rosetta-stone.md`

## Startup read order

See START_HERE.md

## Delta model

Holistic, macro, micro.

## Active feature

None

## Durable Workspace Facts

- Use Python 3.11 for local development. # operational
"""

FACT = "Run the test suite with py -3.11 -m pytest before pushing."


def _project(tmp_path: Path) -> Path:
    (tmp_path / "AGENTS.md").write_text(AGENTS, encoding="utf-8")
    (tmp_path / "START_HERE.md").write_text("start\n", encoding="utf-8")
    candidates = tmp_path / "candidates.md"
    candidates.write_text(f"# operational\n- {FACT}\n", encoding="utf-8")
    return candidates


@pytest.fixture
def notice(tmp_path: Path, monkeypatch) -> Path:
    log = tmp_path / "notice.json"
    monkeypatch.delenv("HIVE_MEMORY_POPUP", raising=False)
    monkeypatch.setenv("HIVE_NOTIFY_DRY_RUN", "1")
    monkeypatch.setenv("HIVE_NOTIFY_LOG", str(log))
    return log


def test_body_lists_the_fact_without_its_tag() -> None:
    body = memory_saved_body([f"{FACT} # operational"])
    assert f"• {FACT}" in body
    assert "# operational" not in body
    assert "more" not in body


def test_hidden_characters_do_not_stop_the_popup(tmp_path: Path, notice: Path) -> None:
    assert notify_memory_saved(tmp_path, ["bad\x00byte and\ta tab\ufeff"]) is True
    assert "\u2022 badbyte and a tab" in json.loads(notice.read_text(encoding="utf-8"))["body"]


def test_long_fact_is_cut_at_a_word() -> None:
    body = memory_saved_body(["word " * 60])
    line = body.splitlines()[-1]
    assert line.endswith("word…")
    assert len(line) <= 93


def test_a_long_path_does_not_swallow_the_line() -> None:
    line = memory_saved_body(["Logs are in C:/work/" + "nested_folder/" * 20]).splitlines()[-1]
    assert "C:/work/nested_folder/" in line
    assert len(line) <= 93


def test_many_facts_show_three_and_a_count() -> None:
    body = memory_saved_body([f"fact number {n}" for n in range(5)])
    assert body.count("•") == 3
    assert body.endswith("+ 2 more")


@pytest.mark.parametrize("command", [["agents-apply"], ["agents-propose", "--apply"]])
def test_saving_shows_what_was_saved(tmp_path: Path, notice: Path, command: list[str]) -> None:
    candidates = _project(tmp_path)
    assert main(["--root", str(tmp_path), *command, "--candidates", str(candidates)]) == 0
    shown = json.loads(notice.read_text(encoding="utf-8"))
    assert FACT in shown["body"]
    assert tmp_path.name in shown["repo"]


def test_proposing_without_saving_shows_nothing(tmp_path: Path, notice: Path) -> None:
    candidates = _project(tmp_path)
    assert main(["--root", str(tmp_path), "agents-propose", "--candidates", str(candidates)]) == 0
    assert not notice.exists()


def test_packaged_exe_shows_the_popup_itself(notice: Path, monkeypatch) -> None:
    from hive_planner import frozen_entry, notify as notify_module

    sent: list[list[str]] = []
    monkeypatch.setattr(notify_module, "is_frozen", lambda: True)
    monkeypatch.setattr(notify_module.subprocess, "run", lambda cmd, **_: sent.append(cmd) or type("R", (), {"returncode": 0})())
    assert notify_module.notify("HIVE Planner", "hello", repo="r") is True
    assert sent[0][1] == "--hive-notify"

    monkeypatch.setattr("sys.argv", sent[0])  # what the exe then receives
    assert frozen_entry.run() == 0
    assert json.loads(notice.read_text(encoding="utf-8"))["body"] == "hello"


def test_popup_can_be_turned_off(tmp_path: Path, notice: Path, monkeypatch) -> None:
    monkeypatch.setenv("HIVE_MEMORY_POPUP", "0")
    assert notify_memory_saved(tmp_path, [FACT]) is False
    assert not notice.exists()


def test_popup_failure_does_not_fail_the_save(tmp_path: Path, notice: Path, monkeypatch) -> None:
    def broken(*_args, **_kwargs):
        raise RuntimeError("no display")

    monkeypatch.setattr("hive_planner.notify.notify", broken)
    candidates = _project(tmp_path)
    assert main(["--root", str(tmp_path), "agents-apply", "--candidates", str(candidates)]) == 0
    assert FACT in (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
