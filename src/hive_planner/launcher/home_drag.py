"""Drag and drop for arrange mode on Home: move a button to any spot in any group, or a whole group.

While a drag is on, a copy of the label follows the pointer and a green line shows where it will land.
Esc, or letting go outside the groups, changes nothing.
"""

from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass, field
from typing import Callable

from hive_planner.launcher.theme import COLORS, FONT_BOLD

START_DISTANCE = 5  # pixels the pointer moves before a press becomes a drag
REACH = 40  # how far outside the groups a drop still counts
SCROLL_EDGE = 40  # this close to the top or bottom of the page, it scrolls
SCROLL_MS = 60


@dataclass(frozen=True)
class Box:
    """Where a widget is on the screen."""

    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @property
    def center_x(self) -> float:
        return self.left + self.width / 2

    @property
    def center_y(self) -> float:
        return self.top + self.height / 2


def box_of(widget: tk.Misc) -> Box:
    return Box(widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height())


def group_at(groups: list[Box], y: int) -> int:
    """The group the pointer is in, or the nearest one."""
    return min(range(len(groups)), key=lambda i: max(groups[i].top - y, 0, y - groups[i].bottom))


def spot_in_row(buttons: list[Box], x: int, y: int) -> int:
    """Where a drop lands among buttons that wrap onto several lines. 0 is before the first."""
    if not buttons:
        return 0
    lines: list[list[int]] = []
    for index, button in enumerate(buttons):
        if lines and abs(buttons[lines[-1][0]].center_y - button.center_y) < button.height / 2:
            lines[-1].append(index)
        else:
            lines.append([index])
    line = min(lines, key=lambda items: abs(buttons[items[0]].center_y - y))
    return line[0] + sum(1 for index in line if buttons[index].center_x < x)


def line_spot(buttons: list[Box], spot: int, y: int, thick: int) -> tuple[int, int, int]:
    """(left, top, height) of the line that shows ``spot``.

    The end of one wrapped line and the start of the next are the same spot: it is drawn on the one the
    pointer is nearer to."""
    if spot == len(buttons):
        after = True
    elif spot and buttons[spot].top >= buttons[spot - 1].bottom:
        after = abs(y - buttons[spot - 1].center_y) < abs(y - buttons[spot].center_y)
    else:
        after = False
    if after:
        last = buttons[spot - 1]
        return last.right, last.top, last.height
    return buttons[spot].left - thick, buttons[spot].top, buttons[spot].height


def gap_between_groups(groups: list[Box], y: int) -> int:
    """Where a dragged group lands: 0 is above the first, len(groups) below the last."""
    return sum(1 for group in groups if group.center_y < y)


@dataclass
class _Group:
    panel: tk.Misc
    row: tk.Misc | None = None
    buttons: list[tuple[str, tk.Misc]] = field(default_factory=list)


@dataclass
class _Press:
    widget: tk.Misc
    action_id: str  # "" when a whole group is dragged
    group: int
    label: str
    x: int
    y: int


class HomeDrag:
    """One for each drawing of the Home groups while arranging."""

    def __init__(
        self,
        host: tk.Misc,
        canvas: tk.Canvas | None,
        move_button: Callable[[str, int, str | None], None],
        move_group: Callable[[int, int], None],
    ) -> None:
        self.host = host
        self.canvas = canvas
        self.move_button = move_button  # (action, group it goes to, action it goes before or None)
        self.move_group = move_group  # (group, gap it goes to)
        self.groups: list[_Group] = []
        self._press: _Press | None = None
        self._ghost: tk.Toplevel | None = None
        self._marker: tk.Frame | None = None
        self._target: tuple | None = None
        self._pointer = (0, 0)
        self._scroll_job: str | None = None

    # --- what can be dragged --------------------------------------------------

    def add_group(self, panel: tk.Misc) -> int:
        self.groups.append(_Group(panel))
        return len(self.groups) - 1

    def set_row(self, group: int, row: tk.Misc) -> None:
        """The group's row of buttons, new or redrawn. Its buttons are added again."""
        self.groups[group].row = row
        self.groups[group].buttons = []

    def add_button(self, widget: tk.Misc, group: int, action_id: str, label: str) -> None:
        # the cell around the button is what the row lays out
        self.groups[group].buttons.append((action_id, widget.master))
        self._bind(widget, action_id, group, lambda: label)

    def add_handle(self, widget: tk.Misc, group: int, title: Callable[[], str]) -> None:
        self._bind(widget, "", group, title)

    def _bind(self, widget: tk.Misc, action_id: str, group: int, label: Callable[[], str]) -> None:
        def press(event) -> str:
            self.cancel()
            self._press = _Press(widget, action_id, group, label(), event.x_root, event.y_root)
            widget.focus_set()  # so Esc reaches it
            return "break"  # a press in arrange mode never runs the button

        widget.bind("<ButtonPress-1>", press)
        widget.bind("<B1-Motion>", self._motion)
        widget.bind("<ButtonRelease-1>", self._release)
        widget.bind("<Escape>", lambda _event: self.cancel())
        widget.bind("<FocusOut>", lambda _event: self.host.after(50, self._cancel_if_app_left), add="+")
        widget.bind("<Destroy>", lambda _event: self._dropped_widget(widget), add="+")

    # --- the drag ---------------------------------------------------------------

    @property
    def dragging(self) -> bool:
        return self._ghost is not None

    def _motion(self, event) -> str:
        press = self._press
        if press is None:
            return "break"
        if not self.dragging:
            if abs(event.x_root - press.x) < START_DISTANCE and abs(event.y_root - press.y) < START_DISTANCE:
                return "break"
            self._start(press)
        self._follow(event.x_root, event.y_root)
        return "break"

    def _start(self, press: _Press) -> None:
        ghost = tk.Toplevel(self.host)
        ghost.overrideredirect(True)
        try:
            ghost.attributes("-topmost", True)
            ghost.attributes("-alpha", 0.9)
        except tk.TclError:
            pass
        tk.Label(ghost, text=press.label, font=FONT_BOLD, bg=COLORS["primary"], fg="white", padx=12, pady=6).pack()
        self._ghost = ghost
        self._marker = tk.Frame(self.host, bg=COLORS["primary"])
        self._scroll_job = self.host.after(SCROLL_MS, self._auto_scroll)

    def _follow(self, x: int, y: int) -> None:
        self._pointer = (x, y)
        if self._ghost is not None:
            self._ghost.geometry(f"+{x + 14}+{y + 10}")
        self._aim(x, y)

    def _over_groups(self, x: int, y: int) -> bool:
        area = box_of(self.host)
        if not (area.left - REACH <= x <= area.right + REACH and area.top - REACH <= y <= area.bottom + REACH):
            return False
        if self.canvas is None:
            return True
        page = box_of(self.canvas)  # not over a part of the page that is scrolled out of sight
        return page.top - REACH <= y <= page.bottom + REACH

    def _aim(self, x: int, y: int) -> None:
        """Work out where a drop would land, and show the line there."""
        press, marker = self._press, self._marker
        if press is None or marker is None:
            return
        if not self.groups or not self._over_groups(x, y):
            self._target = None
            marker.place_forget()
            return
        origin = box_of(self.host)
        panels = [box_of(group.panel) for group in self.groups]
        thick = 4
        if not press.action_id:
            gap = gap_between_groups(panels, y)
            self._target = ("group", press.group, gap)
            edge = panels[gap].top - thick if gap < len(panels) else panels[-1].bottom
            marker.place(x=panels[0].left - origin.left, y=edge - origin.top, width=panels[0].width, height=thick)
        else:
            index = group_at(panels, y)
            group = self.groups[index]
            cells = [box_of(cell) for _action, cell in group.buttons]
            spot = spot_in_row(cells, x, y)
            before = group.buttons[spot][0] if spot < len(cells) else None
            self._target = ("button", press.action_id, index, before)
            if not cells:
                row = box_of(group.row)
                left, top, height = row.left, row.top, max(row.height, 24)
            else:
                left, top, height = line_spot(cells, spot, y, thick)
            marker.place(x=left - origin.left, y=top - origin.top, width=thick, height=height)
        marker.lift()

    def _auto_scroll(self) -> None:
        self._scroll_job = None
        if not self.dragging:
            return
        x, y = self._pointer
        if self.canvas is not None and tuple(self.canvas.yview()) != (0.0, 1.0):
            page = box_of(self.canvas)
            step = -1 if y < page.top + SCROLL_EDGE else 1 if y > page.bottom - SCROLL_EDGE else 0
            if step:
                self.canvas.yview_scroll(step, "units")
                self.canvas.update_idletasks()
                self._aim(x, y)
        self._scroll_job = self.host.after(SCROLL_MS, self._auto_scroll)

    def _release(self, event) -> str:
        target = None
        if self.dragging:
            self._follow(event.x_root, event.y_root)
            target = self._target
        self.cancel()
        if target is not None:
            # after this event: the move redraws Home, which destroys the widget being released
            if target[0] == "group":
                self.host.after_idle(self.move_group, target[1], target[2])
            else:
                self.host.after_idle(self.move_button, target[1], target[2], target[3])
        return "break"

    def _cancel_if_app_left(self) -> None:
        """Alt+Tab in mid-drag: the release may never come, and the floating label would stay on screen."""
        try:
            if self.dragging and self.host.focus_displayof() is None:
                self.cancel()
        except (tk.TclError, KeyError):  # KeyError: focus is in a drop-down list Tk made itself
            pass

    def _dropped_widget(self, widget: tk.Misc) -> None:
        if self._press is not None and self._press.widget is widget:
            self.cancel()

    def cancel(self) -> None:
        """End any drag without moving anything."""
        self._press = None
        self._target = None
        if self._scroll_job is not None:
            try:
                self.host.after_cancel(self._scroll_job)
            except tk.TclError:
                pass
            self._scroll_job = None
        for widget in (self._ghost, self._marker):
            if widget is not None:
                try:
                    widget.destroy()
                except tk.TclError:
                    pass
        self._ghost = None
        self._marker = None
