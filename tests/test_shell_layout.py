"""Window rules for the launcher shell (launcher-shell-style R8, R9, R10). No Tk."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hive_planner.launcher import shell_layout
from hive_planner.launcher.shell_layout import SidePanelRule, WindowState

ONE_SCREEN = [(0, 0, 1920, 1080)]
MIN_SIZE = (808, 580)
DEFAULT_SIZE = (1198, 680)

# ----------------------------------------------------------------- sizes (R8, R9)


def test_minimum_window_is_the_content_minimum_plus_padding_and_gaps() -> None:
    # SC-003: 808 px. Before this feature the minimum was 780 + the 230 px voice panel.
    assert shell_layout.min_window_width(gap=8, padding=6) == 808
    assert shell_layout.MIN_HEIGHT == 580


def test_breakpoint_is_where_the_voice_panel_fits_beside_the_minimum_content() -> None:
    assert shell_layout.side_width(230, gap=8, padding=6) == 250
    assert shell_layout.side_panel_breakpoint(230, gap=8, padding=6) == 808 + 250


def test_default_window_holds_the_default_content_and_the_voice_panel() -> None:
    assert shell_layout.default_window_size(230, gap=8, padding=6) == (920 + 28 + 250, 680)


# ----------------------------------------------------------------- side panel rule (R8)


def test_width_decides_until_a_choice_is_made_by_hand() -> None:
    rule = SidePanelRule(1058)

    assert rule.visible(1058) is True
    assert rule.visible(1057) is False


def test_a_live_call_stops_the_width_from_hiding_the_panel() -> None:
    rule = SidePanelRule(1058)

    assert rule.visible(900, call_live=True) is True


def test_a_choice_by_hand_wins_over_the_width_and_over_a_live_call() -> None:
    rule = SidePanelRule(1058)
    rule.resize(1200)

    rule.toggle(shown_now=True)  # hidden by hand in a wide window

    assert rule.visible(1200) is False
    assert rule.visible(1200, call_live=True) is False

    rule.toggle(shown_now=False)  # and shown again

    assert rule.visible(1200) is True


def test_a_choice_by_hand_holds_while_the_window_stays_on_one_side_of_the_breakpoint() -> None:
    rule = SidePanelRule(1058)
    rule.resize(900)
    rule.toggle(shown_now=False)  # shown by hand in a narrow window

    rule.resize(950)
    rule.resize(1000)

    assert rule.visible(1000) is True


def test_crossing_the_breakpoint_gives_the_decision_back_to_the_width() -> None:
    rule = SidePanelRule(1058)
    rule.resize(1200)
    rule.toggle(shown_now=True)
    assert rule.visible(1200) is False

    rule.resize(900)  # crossed downward: the width rule is back
    assert rule.choice is None
    assert rule.visible(900) is False

    rule.resize(1200)  # and upward again
    assert rule.visible(1200) is True


def test_the_first_size_seen_does_not_count_as_a_crossing() -> None:
    rule = SidePanelRule(1058)
    rule.toggle(shown_now=True)

    rule.resize(900)

    assert rule.choice is False


# ----------------------------------------------------------------- window state file (R10)


def test_window_state_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "window-state.json"
    state = WindowState(1300, 720, -1500, 40, maximized=True)

    shell_layout.write_window_state(path, state)

    assert shell_layout.read_window_state(path) == state
    assert not path.with_suffix(".json.tmp").exists()


@pytest.mark.parametrize(
    "content",
    [
        "",
        "not json",
        "[1, 2, 3]",
        '{"width": 900, "height": 600, "x": 10}',
        '{"width": "900", "height": 600, "x": 10, "y": 10}',
        '{"width": 900.5, "height": 600, "x": 10, "y": 10}',
        '{"width": true, "height": 600, "x": 10, "y": 10}',
        '{"width": 0, "height": 600, "x": 10, "y": 10}',
        '{"width": 900, "height": -5, "x": 10, "y": 10}',
        '{"width": 900, "height": 600, "x": 99999999, "y": 10}',
    ],
)
def test_a_file_that_is_not_a_window_state_reads_as_none(tmp_path: Path, content: str) -> None:
    path = tmp_path / "window-state.json"
    path.write_text(content, encoding="utf-8")

    assert shell_layout.read_window_state(path) is None


def test_a_missing_file_reads_as_none(tmp_path: Path) -> None:
    assert shell_layout.read_window_state(tmp_path / "absent.json") is None


def test_maximized_is_true_only_for_a_json_true(tmp_path: Path) -> None:
    path = tmp_path / "window-state.json"
    path.write_text(json.dumps({"width": 900, "height": 600, "x": 1, "y": 2, "maximized": "yes"}), encoding="utf-8")

    assert shell_layout.read_window_state(path) == WindowState(900, 600, 1, 2, maximized=False)


# ----------------------------------------------------------------- start geometry (R10)


def test_no_saved_state_gives_the_default_size_and_no_position() -> None:
    assert shell_layout.startup_geometry(None, ONE_SCREEN, min_size=MIN_SIZE, default_size=DEFAULT_SIZE) == (
        "1198x680",
        False,
    )


def test_a_saved_place_on_a_monitor_is_used() -> None:
    saved = WindowState(1300, 720, 100, 80, maximized=True)

    assert shell_layout.startup_geometry(saved, ONE_SCREEN, min_size=MIN_SIZE, default_size=DEFAULT_SIZE) == (
        "1300x720+100+80",
        True,
    )


def test_a_monitor_left_of_the_primary_keeps_its_negative_position() -> None:
    saved = WindowState(1300, 720, -1500, 40)
    screens = [(-1920, 0, 0, 1080), (0, 0, 1920, 1080)]

    geometry, maximized = shell_layout.startup_geometry(saved, screens, min_size=MIN_SIZE, default_size=DEFAULT_SIZE)

    assert geometry == "1300x720+-1500+40"
    assert maximized is False
    assert shell_layout.parse_geometry(geometry) == (1300, 720, -1500, 40)


def test_a_saved_place_on_no_monitor_gives_the_default() -> None:
    saved = WindowState(1300, 720, 5000, 80, maximized=True)

    assert shell_layout.startup_geometry(saved, ONE_SCREEN, min_size=MIN_SIZE, default_size=DEFAULT_SIZE) == (
        "1198x680",
        False,
    )


def test_a_saved_size_under_the_minimum_is_raised_to_it() -> None:
    saved = WindowState(300, 200, 100, 80)

    geometry, _ = shell_layout.startup_geometry(saved, ONE_SCREEN, min_size=MIN_SIZE, default_size=DEFAULT_SIZE)

    assert geometry == "808x580+100+80"


def test_screens_that_could_not_be_listed_keep_the_saved_place() -> None:
    saved = WindowState(1300, 720, 5000, 80)

    geometry, _ = shell_layout.startup_geometry(saved, [], min_size=MIN_SIZE, default_size=DEFAULT_SIZE)

    assert geometry == "1300x720+5000+80"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1198x680+60+40", (1198, 680, 60, 40)),
        ("1198x680+-1500+-20", (1198, 680, -1500, -20)),
        (" 900x600+0+0 ", (900, 600, 0, 0)),
        ("1198x680", None),
        ("1198x680-60+40", None),
        ("0x680+1+1", None),
        ("wide", None),
        ("", None),
    ],
)
def test_parse_geometry(text: str, expected) -> None:
    assert shell_layout.parse_geometry(text) == expected


# ----------------------------------------------------------------- what is saved at close (R10)


def test_a_normal_window_saves_its_own_size_and_place() -> None:
    previous = WindowState(900, 600, 1, 2, maximized=True)

    assert shell_layout.state_at_close(previous, width=1300, height=720, x=30, y=40, maximized=False) == WindowState(
        1300, 720, 30, 40, maximized=False
    )


def test_a_maximized_window_keeps_the_size_it_had_before_it_was_maximized() -> None:
    previous = WindowState(900, 600, 1, 2)

    assert shell_layout.state_at_close(previous, width=1920, height=1040, x=-8, y=-8, maximized=True) == WindowState(
        900, 600, 1, 2, maximized=True
    )


def test_a_maximized_window_with_nothing_saved_before_saves_nothing() -> None:
    assert shell_layout.state_at_close(None, width=1920, height=1040, x=-8, y=-8, maximized=True) is None
