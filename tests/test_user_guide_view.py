"""The Home guide reads as formatted text, not as Markdown source."""
from __future__ import annotations

import re
import tkinter as tk
from pathlib import Path

import pytest

from hive_planner.launcher import user_guide
from hive_planner.launcher.config import LauncherConfig
from hive_planner.launcher.guide_view import inline_parts, parse_guide, render_guide
from hive_planner.launcher.home_groups import HOME_ACTIONS
from hive_planner.portable_runtime import clear_stale_tk_library_env

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "scripts" / "README.md").read_text(encoding="utf-8")


@pytest.fixture
def widget():
    clear_stale_tk_library_env()
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no Tk: {exc}")
    root.withdraw()
    yield tk.Text(root)
    root.destroy()


def test_inline_markup_becomes_styles() -> None:
    assert inline_parts("Press **Run** in `app.py`.") == [
        ("Press ", ""), ("Run", "bold"), (" in ", ""), ("app.py", "code"), (".", ""),
    ]
    assert inline_parts("[Python](https://python.org)") == [("Python (https://python.org)", "")]
    assert inline_parts("[the notes](docs/notes.md)") == [("the notes", "")]


def test_wrapped_lines_join_and_tables_become_rows() -> None:
    blocks = parse_guide("one\ntwo\n\n| Button | What it does |\n|---|---|\n| **Run** | Runs it. |\n\n1. first\n- second\n")
    assert blocks == [
        ("paragraph", "one two"),
        ("row", "**Run**", [("What it does", "Runs it.")]),
        ("item", "1.", "first"),
        ("item", "•", "second"),
    ]


@pytest.mark.parametrize(
    "markdown",
    [
        GUIDE,
        user_guide._FALLBACK_GUIDE,
        user_guide.unified_vendor_help_text(),
        user_guide.implementation_loop_help_text(),
        user_guide.agnostic_loop_help_text(),
        user_guide.agent_mcp_help_text(),
    ],
    ids=["guide", "fallback", "vendor", "implementation", "agnostic", "mcp"],
)
def test_no_markup_is_left_on_screen(widget, markdown: str) -> None:
    render_guide(widget, markdown)
    shown = widget.get("1.0", "end")
    assert "**" not in shown and "```" not in shown and "](" not in shown
    assert not re.search(r"^\s*(#{1,6} |\|)", shown, re.MULTILINE)


def test_every_section_can_be_jumped_to(widget) -> None:
    sections = render_guide(widget, GUIDE)
    titles = [title for title, _position in sections]
    assert titles[:2] == ["Overview", "Quick start"]
    for title, position in sections:
        assert widget.get(position, f"{position} lineend") == title


def test_the_guide_explains_every_home_button() -> None:
    missing = [spec["label"] for spec in HOME_ACTIONS.values() if f"**{spec['label']}**" not in GUIDE]
    assert missing == []


def test_the_shipped_guide_needs_nothing_appended() -> None:
    assert user_guide.load_user_guide(LauncherConfig(hive_planner_root=str(ROOT))) == GUIDE


def test_guide_with_windows_line_endings_reads_the_same(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "README.md").write_bytes(GUIDE.replace("\n", "\r\n").encode("utf-8"))
    text = user_guide.load_user_guide(LauncherConfig(hive_planner_root=str(tmp_path)))
    assert "\r" not in text
    assert text == user_guide.load_user_guide(LauncherConfig(hive_planner_root=str(ROOT)))


def test_messy_input_loses_no_text() -> None:
    assert inline_parts("2 ** 3 is **eight") == [("2 ** 3 is **eight", "")]
    extra = parse_guide("| A | B |\n|---|---|\n| name | one | two |\n")
    assert extra == [("row", "name", [("B", "one"), ("", "two")])]
