"""Saving memory adds facts and changes nothing else."""
from __future__ import annotations

import threading
from pathlib import Path

from test_memory_popup import AGENTS

from hive_planner.agents_memory import _apply_accepted_bullets, _parse_candidates, run_agents_memory
from hive_planner.config import RepoPaths
from hive_planner.memory_routing import route_behavioral_candidate, split_long_bullet

NEW = "Probe fact. # operational"


def _only_added(before: str, after: str) -> list[str]:
    """The lines ``after`` has on top of ``before``; fails if any old line moved or changed."""
    old = before.splitlines()
    added: list[str] = []
    at = 0
    for line in after.splitlines():
        if at < len(old) and line == old[at]:
            at += 1
        else:
            added.append(line)
    assert at == len(old), f"old line lost or changed: {old[at]!r}"
    return [line for line in added if line]


def test_save_keeps_every_existing_line() -> None:
    text = (
        "# A\n\n```\n## not a heading\n```\n\n## Example\n\n    indented\n\n## Notes\n\nfirst\n\n"
        "## Durable Workspace Facts\n\n- one\n\n## Notes\n\nsecond\n"
    )
    after = _apply_accepted_bullets(text, [NEW])
    assert _only_added(text, after) == [f"- {NEW}"]
    assert after.index("- one") < after.index(NEW) < after.index("second")


def test_new_fact_stays_out_of_an_unclosed_code_block() -> None:
    text = "# A\n\n## Durable Workspace Facts\n\n- one\n\n```\nunclosed\n"
    after = _apply_accepted_bullets(text, [NEW])
    assert after.index(NEW) < after.index("```")


def test_missing_section_is_created_after_active_feature() -> None:
    text = "# A\n\n## Active feature\n\nNone\n\n## Later\n\nx\n"
    after = _apply_accepted_bullets(text, [NEW])
    assert _only_added(text, after) == ["## Durable Workspace Facts", f"- {NEW}"]
    assert after.index("None") < after.index(NEW) < after.index("## Later")


def test_split_keeps_command_flags() -> None:
    text = "The build runs from a clean checkout; " + "--force-delta overrides drafts on this machine " * 3
    pieces = split_long_bullet(text + "# operational", max_chars=120)
    assert any(piece.startswith("--force-delta") for piece in pieces)
    assert " ".join(pieces).count("--force-delta") == 3


def test_routed_behavioral_fact_keeps_its_tag(tmp_path: Path) -> None:
    file = tmp_path / "docs" / "proposals" / "cl-candidates.md"
    file.parent.mkdir(parents=True)
    file.write_text("# operational\n- Use pytest.\n", encoding="utf-8")
    route_behavioral_candidate("The API returns 404.", paths=RepoPaths(tmp_path), feature="x")
    assert _parse_candidates(file.read_text(encoding="utf-8"))[-1] == "The API returns 404. # behavioral"


def test_tag_line_with_a_note_is_still_a_tag() -> None:
    text = "# operational\n- a\n# behavioral  <!-- routed -->\n- b\n"
    assert _parse_candidates(text) == ["a # operational", "b # behavioral"]


def test_wrapped_bullet_is_read_whole() -> None:
    text = "# operational\n- Build from a clean checkout,\n  never from the working copy.\n"
    assert _parse_candidates(text) == ["Build from a clean checkout, never from the working copy. # operational"]


def test_saves_at_the_same_time_all_survive(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text(AGENTS, encoding="utf-8")
    (tmp_path / "START_HERE.md").write_text("start\n", encoding="utf-8")
    names = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"]
    for name in names:
        (tmp_path / f"{name}.md").write_text(f"# operational\n- The {name} service runs here.\n", encoding="utf-8")
    failures: list[Exception] = []

    def save(name: str) -> None:
        try:
            run_agents_memory(RepoPaths(tmp_path), tmp_path / f"{name}.md", apply=True)
        except Exception as exc:  # reported below
            failures.append(exc)

    threads = [threading.Thread(target=save, args=(name,)) for name in names]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    text = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert not failures
    assert [name for name in names if f"The {name} service" not in text] == []
