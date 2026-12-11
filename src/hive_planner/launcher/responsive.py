"""Layouts that adapt to a narrow window or a large display scaling."""

from __future__ import annotations

import tkinter as tk
from typing import Iterable, Sequence

from hive_planner.launcher.settings_layout import px


def flow_lines(widths: Sequence[int], room: int, gap: int) -> list[list[int]]:
    """Which items go on which line, filling each line from the left."""
    lines: list[list[int]] = []
    used = 0
    for index, width in enumerate(widths):
        if lines and used + gap + width <= room:
            lines[-1].append(index)
            used += gap + width
        else:
            lines.append([index])
            used = width
    return lines


class Flow:
    """Children of ``row`` left to right, moving to a new line when the row is full.

    ``together`` lists runs of widgets that never split up, such as a label and its box.
    ``stretch`` widgets take the rest of their line, and need at least ``stretch_min`` of it.
    Call after the children are made; their order is the order they were packed in.
    """

    def __init__(
        self,
        row: tk.Misc,
        *,
        together: Iterable[Sequence[tk.Misc]] = (),
        stretch: Iterable[tk.Misc] = (),
        stretch_min: int = 160,
        gap: int = 8,
        line_gap: int = 4,
    ) -> None:
        self.row = row
        self.gap = px(row, gap)
        self.line_gap = px(row, line_gap)
        self.stretch = set(stretch)
        self.stretch_min = px(row, stretch_min)
        self._pending = False
        widgets = row.pack_slaves()
        grouped = {widget: tuple(run) for run in together for widget in run}
        self.groups: list[tuple[tk.Misc, ...]] = []
        for widget in widgets:
            run = grouped.get(widget, (widget,))
            if run not in self.groups:
                self.groups.append(run)
        for widget in widgets:
            widget.pack_forget()
        tallest = max((widget.winfo_reqheight() for widget in widgets), default=1)
        row.configure(height=tallest)
        for widget in widgets:
            widget.place(x=0, y=0)
            widget.bind("<Configure>", self._later, add="+")
        row.bind("<Configure>", self._later, add="+")

    def _later(self, _event=None) -> None:
        if self._pending:
            return
        self._pending = True
        self.row.after_idle(self.arrange)

    def _width(self, widget: tk.Misc) -> int:
        return self.stretch_min if widget in self.stretch else widget.winfo_reqwidth()

    def arrange(self) -> None:
        self._pending = False
        try:
            room = self.row.winfo_width()
            if room <= 1:
                return
            widths = [
                sum(self._width(widget) for widget in run) + self.gap * (len(run) - 1)
                for run in self.groups
            ]
            y = 0
            for line in flow_lines(widths, room, self.gap):
                items = [widget for index in line for widget in self.groups[index]]
                height = max(widget.winfo_reqheight() for widget in items)
                spare = room - sum(widths[index] for index in line) - self.gap * (len(line) - 1)
                stretching = sum(1 for widget in items if widget in self.stretch)
                x = 0
                for widget in items:
                    width = self._width(widget)
                    if widget in self.stretch:
                        width += max(0, spare) // stretching
                    width = max(1, min(width, room - x))
                    top = y + (height - widget.winfo_reqheight()) // 2
                    # A widget left at its own size follows later changes to its text,
                    # and that resize brings it back here to rearrange the line.
                    own = widget not in self.stretch and width == widget.winfo_reqwidth()
                    widget.place_configure(x=x, y=top, width="" if own else width)
                    x += width + self.gap
                y += height + self.line_gap
            total = max(1, y - self.line_gap)
            if int(str(self.row.cget("height"))) != total:
                self.row.configure(height=total)
        except tk.TclError:
            return  # the row was rebuilt while this was waiting


def wrap_to_width(label: tk.Misc, *, margin: int = 4, smallest: int = 120) -> None:
    """Wrap ``label`` to the width it is given. Pack it with ``fill="x"``."""

    def fit(event) -> None:
        wanted = max(px(label, smallest), event.width - px(label, margin))
        if int(str(label.cget("wraplength"))) != wanted:
            label.configure(wraplength=wanted)

    label.bind("<Configure>", fit, add="+")


def wrap_fixed_labels(widget: tk.Misc, *, longest: int = 500) -> None:
    """Every label under ``widget`` that has a fixed wide wrap now wraps to its real space."""
    for child in widget.winfo_children():
        if (
            child.winfo_class() == "Label"
            and child.winfo_manager() == "pack"
            and str(child.pack_info()["side"]) in ("top", "bottom")
            and int(str(child.cget("wraplength"))) >= longest
        ):
            child.pack_configure(fill="x")
            child.configure(anchor="w", justify="left")
            wrap_to_width(child)
        wrap_fixed_labels(child, longest=longest)


def columns_for(width: int, widest: int, count: int) -> int:
    """How many equal columns fit. Prefers full or even rows: 4, then 2, then 1."""
    for columns in range(count, 0, -1):
        if count % columns == 0 and columns * widest <= width:
            return columns
    return 1


def tiles(container: tk.Misc, cells: Sequence[tk.Misc], *, gap: int = 8) -> None:
    """Equal-width cells in one row, or in fewer columns when they would be squeezed."""
    space = px(container, gap)
    state = {"columns": 0, "pending": False}

    def arrange() -> None:
        state["pending"] = False
        try:
            width = container.winfo_width()
            if width > 1:
                # Text longer than the whole row wraps. The limit follows the row, not the
                # column, so wrapping never changes how many columns fit.
                limit = max(px(container, 80), width - space - px(container, 40))
                for cell in cells:
                    for child in cell.winfo_children():
                        if child.winfo_class() == "Label" and int(str(child.cget("wraplength"))) != limit:
                            child.configure(wraplength=limit)
            widest = max(cell.winfo_reqwidth() for cell in cells) + space
            columns = columns_for(width, widest, len(cells)) if width > 1 else len(cells)
            if columns == state["columns"]:
                return
            for index in range(len(cells)):
                used = index < columns
                container.columnconfigure(index, weight=1 if used else 0, uniform="tile" if used else "")
            for index, cell in enumerate(cells):
                cell.grid(
                    row=index // columns,
                    column=index % columns,
                    sticky="nsew",
                    padx=space // 2,
                    pady=space // 4,
                )
            state["columns"] = columns
        except tk.TclError:
            return

    def later(_event=None) -> None:
        if not state["pending"]:
            state["pending"] = True
            container.after_idle(arrange)

    arrange()
    container.bind("<Configure>", later, add="+")
    for cell in cells:
        for child in cell.winfo_children():
            child.bind("<Configure>", later, add="+")


def side_by_side(container: tk.Misc, left: tk.Misc, right: tk.Misc, *, each: int = 330, gap: int = 8) -> None:
    """Two panels next to each other, or one above the other when either would be narrower than ``each``."""
    state = {"stacked": None}

    def arrange(stacked: bool) -> None:
        if stacked == state["stacked"]:
            return
        state["stacked"] = stacked
        container.columnconfigure(0, weight=1)
        container.columnconfigure(1, weight=0 if stacked else 1)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 0 if stacked else px(container, gap)))
        right.grid(row=1 if stacked else 0, column=0 if stacked else 1, sticky="nsew")

    arrange(False)
    container.bind("<Configure>", lambda e: arrange(e.width < px(container, 2 * each + gap)), add="+")
