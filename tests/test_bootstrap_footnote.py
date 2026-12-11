"""New and existing projects get the lay footnote rule and its AGENTS.md line."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from hive_planner.agents_memory import _memory_lock, lint_agents_md
from hive_planner.bootstrap import (
    FOOTNOTE_BULLET,
    _ensure_footnote_in_agents_md,
    deploy_agent_handoff_scaffold,
    init_project,
)
from hive_planner.config import RepoPaths

HIVE = RepoPaths(root=Path(__file__).resolve().parents[1])
RULE = ".cursor/rules/lay-footnote.mdc"


def _project(tmp_path: Path, **options) -> Path:
    target = tmp_path / "demo"
    init_project(HIVE, target, name="demo", **options)
    return target


def _older_project(tmp_path: Path, agents: bytes) -> Path:
    """A project set up before the footnote existed, with its own AGENTS.md."""
    target = _project(tmp_path, agent_handoff="unified")
    (target / "AGENTS.md").write_bytes(agents)
    (target / RULE).unlink()
    (target / ".hive" / "lay-footnote-added").unlink()
    return target


def _update(target: Path) -> tuple[list[str], dict]:
    stats: dict = {}
    written, _warnings = deploy_agent_handoff_scaffold(HIVE, target, refresh_changed=True, refresh_stats=stats)
    return written, stats


@pytest.mark.parametrize("handoff", ["unified", "off"])
def test_a_new_project_starts_with_the_footnote(tmp_path: Path, handoff: str) -> None:
    target = _project(tmp_path, agent_handoff=handoff)
    assert (target / RULE).is_file()
    assert (target / "AGENTS.md").read_text(encoding="utf-8").count(FOOTNOTE_BULLET) == 1


def test_the_new_line_passes_the_agents_check(tmp_path: Path) -> None:
    target = _project(tmp_path, agent_handoff="unified")
    report = lint_agents_md(RepoPaths(root=target))
    assert [issue.message for issue in report.issues if "footnote" in issue.message.lower()] == []


def test_update_adds_the_line_and_keeps_everything_else(tmp_path: Path) -> None:
    mine = b"# My rules\r\n\r\n## Durable Workspace Facts\r\n\r\n- Use tabs. # operational\r\n\r\n## Other\r\n\r\nKeep me.\r\n"
    target = _older_project(tmp_path, mine)
    written, stats = _update(target)

    after = (target / "AGENTS.md").read_bytes()
    assert after.replace(FOOTNOTE_BULLET.encode() + b"\r\n", b"", 1) == mine
    assert after.count(b"\n") == after.count(b"\r\n")
    assert "AGENTS.md" in written and (target / RULE).is_file()
    assert (target / stats["backup_dir"] / "AGENTS.md").read_bytes() == mine


def test_a_file_without_the_facts_section_gets_one(tmp_path: Path) -> None:
    target = _older_project(tmp_path, b"# My rules\n\nBe kind.\n")
    _update(target)
    text = (target / "AGENTS.md").read_bytes().decode("utf-8")
    assert text == f"# My rules\n\nBe kind.\n\n## Durable Workspace Facts\n\n{FOOTNOTE_BULLET}\n"


def test_a_removed_line_stays_removed(tmp_path: Path) -> None:
    target = _older_project(tmp_path, b"# My rules\n")
    _update(target)
    (target / "AGENTS.md").write_bytes(b"# My rules\n")
    written, _stats = _update(target)
    assert (target / "AGENTS.md").read_bytes() == b"# My rules\n"
    assert "AGENTS.md" not in written


def test_a_project_that_already_has_its_own_wording_is_left_alone(tmp_path: Path) -> None:
    mine = b"# My rules\n\n- Add a lay-footnote to replies.\n"
    target = _older_project(tmp_path, mine)
    _update(target)
    assert (target / "AGENTS.md").read_bytes() == mine


def test_the_packaged_rule_matches_this_repo() -> None:
    packaged = HIVE.root / "src" / "hive_planner" / "bootstrap_templates" / RULE
    assert packaged.read_text(encoding="utf-8") == (HIVE.root / RULE).read_text(encoding="utf-8")


def test_words_that_only_contain_the_phrase_do_not_count(tmp_path: Path) -> None:
    target = _older_project(tmp_path, b"# A\n\n- We display footnotes in the docs.\n")
    _update(target)
    assert FOOTNOTE_BULLET in (target / "AGENTS.md").read_text(encoding="utf-8")


def test_a_look_alike_heading_is_passed_over(tmp_path: Path) -> None:
    mine = b"## Durable Workspace Facts archive\n\n- stale\n\n## Durable Workspace Facts\n\n- live\n"
    target = _older_project(tmp_path, mine)
    _update(target)
    text = (target / "AGENTS.md").read_text(encoding="utf-8")
    assert text.index("- stale") < text.index(FOOTNOTE_BULLET) < text.index("- live")


def test_a_memory_save_in_progress_is_waited_for(tmp_path: Path) -> None:
    target = _older_project(tmp_path, b"## Durable Workspace Facts\n\n- old\n")
    agents = target / "AGENTS.md"
    reading = threading.Event()

    def memory_save() -> None:
        with _memory_lock(RepoPaths(root=target)):
            before = agents.read_bytes()
            reading.set()
            time.sleep(0.5)
            agents.write_bytes(before + b"- new fact\n")

    saver = threading.Thread(target=memory_save)
    saver.start()
    assert reading.wait(10)
    _ensure_footnote_in_agents_md(target, written=[], warnings=[])
    saver.join()
    text = agents.read_text(encoding="utf-8")
    assert FOOTNOTE_BULLET in text and "- new fact" in text
