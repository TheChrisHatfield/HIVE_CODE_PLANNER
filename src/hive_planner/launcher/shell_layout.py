"""Window rules for the launcher shell (launcher-shell-style R8-R10).

Three rules, kept apart from Tk so they can be tested as plain data:

- the window width at which the voice panel leaves or returns,
- whether the voice panel shows now (width, a choice made by hand, a live call),
- which saved window size and position may be used at start.

The launcher measures and applies. This module only decides.

Spec: docs/specs/launcher-shell-style/spec.md (R8, R9, R10).
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from hive_planner.launcher.popup_placement import format_geometry, titlebar_on_a_monitor
from hive_planner.text_files import read_json_object

CONTENT_MIN_WIDTH = 780
CONTENT_DEFAULT_WIDTH = 920
MIN_HEIGHT = 580
DEFAULT_HEIGHT = 680
WINDOW_STATE_FILE = "window-state.json"
# A saved size or position beyond this is not a real screen value.
_LIMIT = 32000


def side_width(panel_width: int, *, gap: int, padding: int) -> int:
    """Window width the voice panel takes: the panel, its host's padding, and one gap."""
    return int(panel_width) + 2 * int(padding) + int(gap)


def min_window_width(*, gap: int, padding: int) -> int:
    """Narrowest window: the content minimum, the content panel's padding, and a gap on each side (R9)."""
    return CONTENT_MIN_WIDTH + 2 * int(padding) + 2 * int(gap)


def side_panel_breakpoint(panel_width: int, *, gap: int, padding: int) -> int:
    """Narrowest window that fits the voice panel beside a content area of the minimum width (R8)."""
    return min_window_width(gap=gap, padding=padding) + side_width(panel_width, gap=gap, padding=padding)


def default_window_size(panel_width: int, *, gap: int, padding: int) -> tuple[int, int]:
    width = CONTENT_DEFAULT_WIDTH + 2 * int(padding) + 2 * int(gap) + side_width(panel_width, gap=gap, padding=padding)
    return width, DEFAULT_HEIGHT


class SidePanelRule:
    """Whether the voice panel shows (R8).

    The width decides, until a choice is made by hand. That choice holds until the
    window next crosses the breakpoint. A live call stops the width from hiding the
    panel; it does not stop a choice made by hand.
    """

    def __init__(self, breakpoint_px: int) -> None:
        self.breakpoint_px = int(breakpoint_px)
        self.choice: bool | None = None
        self._wide: bool | None = None

    def resize(self, width: int) -> None:
        """The window is now ``width`` wide. Crossing the breakpoint drops a choice made by hand."""
        wide = int(width) >= self.breakpoint_px
        if self._wide is not None and wide != self._wide:
            self.choice = None
        self._wide = wide

    def toggle(self, shown_now: bool) -> None:
        """The header button was pressed while the panel was shown, or hidden."""
        self.choice = not shown_now

    def visible(self, width: int, *, call_live: bool = False) -> bool:
        if self.choice is not None:
            return self.choice
        if int(width) >= self.breakpoint_px:
            return True
        return bool(call_live)


@dataclass(frozen=True)
class WindowState:
    """Size and position of the window while not maximized, and the maximized flag (R10)."""

    width: int
    height: int
    x: int
    y: int
    maximized: bool = False


def _whole(value: object) -> int | None:
    # bool is an int in Python. True is not a pixel count.
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if -_LIMIT <= value <= _LIMIT else None


def read_window_state(path: Path) -> WindowState | None:
    """The saved state, or None when the file is missing, damaged, or holds other values."""
    data = read_json_object(path)
    if data is None:
        return None
    numbers = [_whole(data.get(key)) for key in ("width", "height", "x", "y")]
    if any(number is None for number in numbers):
        return None
    width, height, x, y = numbers  # type: ignore[misc]
    if width < 1 or height < 1:
        return None
    return WindowState(width, height, x, y, maximized=data.get("maximized") is True)


def write_window_state(path: Path, state: WindowState) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(asdict(state), indent=2), encoding="utf-8")
    tmp.replace(path)


_GEOMETRY = re.compile(r"^(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$")


def parse_geometry(text: str) -> tuple[int, int, int, int] | None:
    """Width, height, x, y from a Tk geometry string such as ``1198x680+-1500+40``."""
    match = _GEOMETRY.match(str(text).strip())
    if match is None:
        return None
    width, height, x, y = (int(part) for part in match.groups())
    if width < 1 or height < 1 or abs(x) > _LIMIT or abs(y) > _LIMIT:
        return None
    return width, height, x, y


def startup_geometry(
    saved: WindowState | None,
    monitors: list[tuple[int, int, int, int]],
    *,
    min_size: tuple[int, int],
    default_size: tuple[int, int],
) -> tuple[str, bool]:
    """Tk geometry string for the first show, and whether to maximize.

    The saved place is used only when the title bar would land on a monitor.
    The size is never under the minimum.
    """
    if saved is None:
        return f"{int(default_size[0])}x{int(default_size[1])}", False
    width = max(int(saved.width), int(min_size[0]))
    height = max(int(saved.height), int(min_size[1]))
    if not titlebar_on_a_monitor(saved.x, saved.y, width, monitors):
        return f"{int(default_size[0])}x{int(default_size[1])}", False
    return format_geometry(width, height, saved.x, saved.y), saved.maximized


def state_at_close(
    previous: WindowState | None,
    *,
    width: int,
    height: int,
    x: int,
    y: int,
    maximized: bool,
) -> WindowState | None:
    """What to save when the window closes.

    A maximized window keeps the size and place it last had while not maximized,
    so un-maximizing after the next start gives a sensible window. With nothing
    saved before, a maximized window saves nothing.
    """
    if maximized:
        if previous is None:
            return None
        return WindowState(previous.width, previous.height, previous.x, previous.y, maximized=True)
    if width < 1 or height < 1:
        return previous
    return WindowState(int(width), int(height), int(x), int(y), maximized=False)
