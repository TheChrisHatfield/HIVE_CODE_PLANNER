"""Drag and drop on Home: where a drop lands, and what it does to the saved groups."""

from __future__ import annotations

from hive_planner.launcher.home_drag import Box, gap_between_groups, group_at, line_spot, spot_in_row
from hive_planner.launcher.home_groups import (
    HOME_ACTIONS,
    default_home_groups,
    place_home_action,
    place_home_group,
)

# two lines of buttons: three on the first, two on the second
ROW = [Box(0, 0, 100, 30), Box(110, 0, 100, 30), Box(220, 0, 100, 30), Box(0, 40, 100, 30), Box(110, 40, 100, 30)]


def _actions(groups):
    return [action for group in groups for action in group["actions"]]


def test_a_drop_lands_by_line_and_then_by_side() -> None:
    assert spot_in_row(ROW, 10, 15) == 0
    assert spot_in_row(ROW, 90, 15) == 1
    assert spot_in_row(ROW, 900, 15) == 3
    assert spot_in_row(ROW, 10, 55) == 3
    assert spot_in_row(ROW, 900, 500) == 5
    assert spot_in_row([], 5, 5) == 0


def test_the_nearest_group_takes_the_drop() -> None:
    groups = [Box(0, 0, 500, 100), Box(0, 120, 500, 100)]
    assert group_at(groups, 50) == 0
    assert group_at(groups, 115) == 1
    assert group_at(groups, 900) == 1
    assert [gap_between_groups(groups, y) for y in (10, 90, 200)] == [0, 1, 2]


def test_a_button_goes_where_it_is_dropped() -> None:
    groups = default_home_groups()
    moved = place_home_action(groups, "explore", 1, "codespec")
    assert moved[1]["actions"] == ["loop_controls", "explore", "codespec", "pager"]
    assert "explore" not in moved[0]["actions"]
    assert sorted(_actions(moved)) == sorted(HOME_ACTIONS)


def test_a_button_moves_within_its_own_group() -> None:
    groups = default_home_groups()
    assert place_home_action(groups, "pager", 1, "loop_controls")[1]["actions"] == ["pager", "loop_controls", "codespec"]
    assert place_home_action(groups, "loop_controls", 1, None)[1]["actions"] == ["codespec", "pager", "loop_controls"]
    assert place_home_action(groups, "codespec", 1, "codespec") == groups
    assert place_home_action(groups, "codespec", 99, None) == groups


def test_a_group_emptied_by_dragging_takes_buttons_back() -> None:
    groups = place_home_action(default_home_groups(), "load_sources", 0, None)
    assert groups[2]["actions"] == []
    assert place_home_action(groups, "explore", 2, None)[2]["actions"] == ["explore"]


def test_a_group_goes_into_the_gap_it_is_dropped_in() -> None:
    groups = default_home_groups()
    ids = [group["id"] for group in groups]
    assert [g["id"] for g in place_home_group(groups, 0, 3)] == [ids[1], ids[2], ids[0], ids[3], ids[4]]
    assert [g["id"] for g in place_home_group(groups, 4, 0)] == [ids[4], *ids[:4]]
    assert place_home_group(groups, 2, 2) == groups
    assert place_home_group(groups, 2, 3) == groups
    assert place_home_group(groups, 0, 99) == groups


def test_the_drop_line_is_drawn_on_the_line_the_pointer_is_on() -> None:
    # spot 3 is both the end of the first line and the start of the second
    assert line_spot(ROW, 3, 15, 4) == (320, 0, 30)
    assert line_spot(ROW, 3, 55, 4) == (-4, 40, 30)
    assert line_spot(ROW, 0, 15, 4) == (-4, 0, 30)
    assert line_spot(ROW, 5, 55, 4) == (210, 40, 30)


def test_a_layout_that_cannot_be_saved_is_reported(monkeypatch) -> None:
    from hive_planner.launcher import app as app_module
    from hive_planner.launcher.config import LauncherConfig

    def refuse(_config) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr(app_module, "save_config", refuse)
    app = app_module.HivePlannerApp.__new__(app_module.HivePlannerApp)
    app.config = LauncherConfig()
    logged: list[str] = []
    app._queue_home_log = logged.append  # type: ignore[method-assign]
    app._persist_home_groups()
    assert logged and "not saved" in logged[0]
