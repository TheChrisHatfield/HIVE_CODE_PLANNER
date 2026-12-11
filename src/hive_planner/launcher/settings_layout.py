"""Layout for the Settings tab: a category list, titled pages, sections and aligned rows.

Every page uses the same spacing steps, the same type sizes and the same label column,
so controls line up from one section to the next.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from hive_planner.launcher.theme import (
    COLORS,
    FONT,
    FONT_BOLD,
    FONT_SECTION,
    FONT_SUBTITLE,
    card,
    metrics,
)

# Sizes in pixels at 100% display scaling.
LABEL_COLUMN = 150
CONTROL_ROOM = 290  # with less than this beside the labels, each label goes above its control
TEXT_MEASURE = 560  # longest line of explanation; longer lines are tiring to read

FONT_PAGE = ("Segoe UI", 16, "bold")
_CONTROLS = frozenset({"Button", "TButton", "Entry", "TCombobox", "Checkbutton", "Radiobutton"})


def px(widget: tk.Misc, size: int) -> int:
    """``size`` scaled to the display, so spacing grows with the text."""
    return max(1, round(size * widget.winfo_fpixels("1i") / 96.0))


def text(parent: tk.Misc, content: str = "", *, muted: bool = True, bg: str | None = None, **options) -> tk.Label:
    """A paragraph that wraps to its space and never grows past a comfortable line length."""
    longest = px(parent, TEXT_MEASURE)
    label = tk.Label(
        parent,
        text=content,
        bg=bg or COLORS["card"],
        fg=COLORS["muted"] if muted else COLORS["fg"],
        font=FONT_SUBTITLE if muted else FONT,
        justify="left",
        anchor="w",
        wraplength=longest,
        **options,
    )

    def fit(event) -> None:
        wanted = max(px(label, 160), min(event.width - 4, longest))
        if int(str(label.cget("wraplength"))) != wanted:
            label.configure(wraplength=wanted)

    label.bind("<Configure>", fit, add="+")
    return label


def section(page: tk.Misc, title: str, description: str = "") -> tk.Frame:
    """A card with a title and one line of explanation. Returns the frame to fill."""
    outer = card(page, padx=(px(page, 4), px(page, 16)), pady=(0, px(page, 16)))
    inner = tk.Frame(outer, bg=COLORS["card"])
    inner.pack(fill="x", padx=px(page, 20), pady=(px(page, 16), px(page, 18)))
    tk.Label(inner, text=title, font=FONT_SECTION, bg=COLORS["card"], fg=COLORS["fg"], anchor="w").pack(fill="x")
    if description:
        text(inner, description).pack(fill="x", pady=(px(page, 2), 0))
    body = tk.Frame(inner, bg=COLORS["card"])
    body.pack(fill="x", pady=(px(page, 12), 0))
    return body


class Form:
    """Rows of ``label | control`` with the explanation under the control.

    In a narrow window (or at a large display scaling) the label moves above its control,
    so the control keeps a usable width.
    """

    def __init__(self, parent: tk.Misc) -> None:
        self.frame = tk.Frame(parent, bg=COLORS["card"])
        self.frame.pack(fill="x")
        self.frame.columnconfigure(0, minsize=px(parent, LABEL_COLUMN))
        self.frame.columnconfigure(1, weight=1)
        self.stacked = False
        # Each row takes two grid rows, so a label can drop its control to the line below.
        self._row = 0
        self._fields: list[tuple[int, tk.Label, tk.Frame]] = []
        self._helps: list[tk.Label] = []
        self.frame.bind("<Configure>", self._fit, add="+")

    def _fit(self, event) -> None:
        self.stack(event.width < px(self.frame, LABEL_COLUMN + CONTROL_ROOM))

    def stack(self, stacked: bool) -> None:
        """Labels above their controls (True) or beside them (False)."""
        if stacked == self.stacked:
            return
        self.stacked = stacked
        self.frame.columnconfigure(0, minsize=0 if stacked else px(self.frame, LABEL_COLUMN))
        for row, name, controls in self._fields:
            if stacked:
                name.grid_configure(column=0, columnspan=2)
                controls.grid_configure(row=row + 1, column=0, columnspan=2, pady=(px(self.frame, 2), 0))
            else:
                name.grid_configure(column=0, columnspan=1)
                controls.grid_configure(row=row, column=1, columnspan=1, pady=(px(self.frame, 6), 0))
        for label in self._helps:
            label.grid_configure(column=0 if stacked else 1, columnspan=2 if stacked else 1)

    def _place(self, widget: tk.Misc, *, column: int, span: int = 1, pady=(0, 0), sticky: str = "we") -> None:
        widget.grid(row=self._row, column=column, columnspan=span, sticky=sticky, pady=pady)

    def field(self, label: str) -> tuple[tk.Label, tk.Frame]:
        """A labelled row. Pack the controls into the returned frame."""
        gap = px(self.frame, 6)
        name = tk.Label(self.frame, text=label, bg=COLORS["card"], fg=COLORS["fg"], font=FONT, anchor="w")
        self._place(name, column=0, pady=(gap, 0), sticky="w")
        controls = tk.Frame(self.frame, bg=COLORS["card"])
        self._place(controls, column=1, pady=(gap, 0))
        self._fields.append((self._row, name, controls))
        self._row += 2
        return name, controls

    def help(self, content: str) -> tk.Label:
        """Explanation for the row above, lined up with its control."""
        label = text(self.frame, content)
        self._place(label, column=1, pady=(0, px(self.frame, 6)))
        self._helps.append(label)
        self._row += 2
        return label

    def heading(self, content: str) -> None:
        """A divider and a small title for a group of rows."""
        divider(self.frame, grid_row=self._row)
        self._row += 1
        name = tk.Label(self.frame, text=content, bg=COLORS["card"], fg=COLORS["fg"], font=FONT_BOLD, anchor="w")
        self._place(name, column=0, span=2, pady=(0, px(self.frame, 4)))
        self._row += 1


def divider(parent: tk.Misc, *, grid_row: int | None = None) -> None:
    line = tk.Frame(parent, bg=COLORS["border"], height=1)
    gap = (px(parent, 14), px(parent, 12))
    if grid_row is None:
        line.pack(fill="x", pady=gap)
    else:
        line.grid(row=grid_row, column=0, columnspan=2, sticky="we", pady=gap)


def wrap_when_narrow(row: tk.Misc) -> None:
    """Stack the widgets packed in ``row`` when they no longer fit side by side."""

    def fit(event) -> None:
        packed = row.pack_slaves()
        needed = sum(widget.winfo_reqwidth() + px(row, 8) for widget in packed)
        side = "top" if needed > event.width else "left"
        for widget in packed:
            if str(widget.pack_info()["side"]) != side:
                widget.pack_configure(side=side, anchor="w")

    row.bind("<Configure>", fit, add="+")


def actions(parent: tk.Misc) -> tk.Frame:
    """The row of buttons that ends a section, set apart by a divider."""
    divider(parent)
    row = tk.Frame(parent, bg=COLORS["card"])
    row.pack(fill="x")
    wrap_when_narrow(row)
    return row


def option(parent: tk.Misc, widget_class, content: str, **options) -> tk.Widget:
    """A check box or radio button in the card's colours, left aligned."""
    widget = widget_class(
        parent,
        text=content,
        bg=COLORS["card"],
        fg=COLORS["fg"],
        activebackground=COLORS["card"],
        font=FONT,
        anchor="w",
        justify="left",
        **options,
    )
    widget.pack(fill="x")
    box = px(widget, 34)  # the tick box or dot, which the wrapped text must leave room for

    def fit(event) -> None:
        wanted = max(px(widget, 100), event.width - box)
        if int(str(widget.cget("wraplength"))) != wanted:
            widget.configure(wraplength=wanted)

    widget.bind("<Configure>", fit, add="+")
    return widget


class SettingsPages:
    """The category list and the pages it switches between. One page shows at a time."""

    def __init__(
        self,
        nav: tk.Misc,
        body: tk.Misc,
        canvas: tk.Canvas,
        *,
        on_show: Callable[[str], None] | None = None,
    ) -> None:
        self.nav = nav
        self.body = body
        self.canvas = canvas
        self.on_show = on_show
        self.pages: dict[str, tk.Frame] = {}
        self.buttons: dict[str, tk.Button] = {}
        self.current = ""
        nav.bind("<Configure>", self._fit_nav, add="+")

    def _fit_nav(self, event) -> None:
        """In a short window the categories get less padding, so the last one stays on screen."""
        if not self.buttons:
            return
        first = next(iter(self.buttons.values()))
        padded = int(str(first.cget("pady")))
        line = first.winfo_reqheight() - 2 * padded
        room = event.height // len(self.buttons) - line - px(self.nav, 2)
        wanted = max(0, min(px(self.nav, metrics().chip_pad_y), room // 2))
        if wanted != padded:
            for button in self.buttons.values():
                button.configure(pady=wanted)

    def add(self, key: str, name: str, title: str, description: str) -> tk.Frame:
        """A new category. ``name`` goes in the list, ``title`` heads the page."""
        button = tk.Button(
            self.nav,
            text=name,
            command=lambda: self.show(key),
            anchor="w",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=COLORS["bg"],
            highlightcolor=COLORS["fg"],
            padx=px(self.nav, 12),
            pady=px(self.nav, metrics().chip_pad_y),
            cursor="hand2",
        )
        button.bind("<Return>", lambda _e: self.show(key))
        button.pack(fill="x", pady=(0, px(self.nav, 2)))
        self.buttons[key] = button
        page = tk.Frame(self.body, bg=COLORS["bg"])
        head = tk.Frame(page, bg=COLORS["bg"])
        head.pack(fill="x", padx=(px(page, 4), px(page, 16)), pady=(px(page, 4), px(page, 14)))
        tk.Label(head, text=title, font=FONT_PAGE, bg=COLORS["bg"], fg=COLORS["fg"], anchor="w").pack(fill="x")
        text(head, description, bg=COLORS["bg"]).pack(fill="x")
        self.pages[key] = page
        self._paint(key, False)
        return page

    def _paint(self, key: str, selected: bool) -> None:
        fill = COLORS["secondary"] if selected else COLORS["bg"]
        self.buttons[key].configure(
            bg=fill,
            fg=COLORS["fg"],
            activebackground=COLORS["secondary"],
            activeforeground=COLORS["fg"],
            font=FONT_BOLD if selected else FONT,
        )

    def follow_focus(self) -> None:
        """Call once the pages are filled: Tab then scrolls to the control it lands on."""
        waiting = [self.body]
        while waiting:
            widget = waiting.pop()
            # Only real controls: Tk makes anything with a focus binding a Tab stop.
            if widget.winfo_class() in _CONTROLS:
                widget.bind("<FocusIn>", self._reveal, add="+")
            waiting.extend(widget.winfo_children())

    def _reveal(self, event) -> None:
        widget, canvas = event.widget, self.canvas
        try:
            top = widget.winfo_rooty() - canvas.winfo_rooty()
            bottom = top + widget.winfo_height()
            view, total = canvas.winfo_height(), self.body.winfo_height()
            if total <= view or (top >= 0 and bottom <= view):
                return
            margin = px(canvas, 24)
            move = top - margin if top < 0 else bottom - view + margin
            canvas.yview_moveto(max(0, canvas.canvasy(0) + move) / total)
        except (tk.TclError, AttributeError):
            return  # the widget went away, or the event came from a pop-up list

    def show(self, key: str) -> None:
        if key not in self.pages:
            key = next(iter(self.pages))
        if key == self.current:
            return
        if self.current:
            self.pages[self.current].pack_forget()
            self._paint(self.current, False)
        self.current = key
        self.pages[key].pack(fill="x")
        self._paint(key, True)
        self.canvas.yview_moveto(0)
        if self.on_show is not None:
            self.on_show(key)
