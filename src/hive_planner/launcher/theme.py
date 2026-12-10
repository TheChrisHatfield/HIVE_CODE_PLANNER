from __future__ import annotations

"""VoiceFlow-inspired palette (borrowed from KOKORO tts_overlay_unified.py)."""

import sys
import tkinter as tk
import zlib
from dataclasses import dataclass
from tkinter import ttk

from hive_planner.launcher import shape_images

COLORS = {
    "bg": "#faf8f5",
    "fg": "#050a0f",
    "card": "#ffffff",
    "primary": "#10b981",
    "primary_light": "#34d399",
    "secondary": "#f0ebe5",
    "muted": "#6b7280",
    "border": "#e5e0da",
    "success": "#10b981",
    "warning": "#f59e0b",
    "error": "#ef4444",
}

FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_TITLE = ("Segoe UI", 20, "bold")
FONT_SECTION = ("Segoe UI", 12, "bold")
FONT_SUBTITLE = ("Segoe UI", 9)

_wheel_bindings: dict[int, tk.Misc] = {}
_wheel_stack: list[int] = []
_wheel_handlers_installed = False
_wheel_remainders: dict[int, int] = {}


def _target_for_widget(widget: tk.Misc | None) -> tk.Misc | None:
    """Registered scroll target for *widget* or the nearest ancestor that has one."""
    current = widget
    while current is not None:
        try:
            widget_id = current.winfo_id()
        except (tk.TclError, AttributeError):
            return None
        target = _wheel_bindings.get(widget_id)
        if target is not None:
            try:
                if target.winfo_exists():
                    return target
            except tk.TclError:
                pass
        parent = getattr(current, "master", None)
        if parent is current:
            break
        current = parent
    return None


def _widget_under_pointer(event) -> tk.Misc | None:
    widget = getattr(event, "widget", None)
    containing = getattr(widget, "winfo_containing", None) if widget is not None else None
    x_root = getattr(event, "x_root", None)
    y_root = getattr(event, "y_root", None)
    if containing is None or x_root is None or y_root is None:
        return None
    try:
        return containing(int(x_root), int(y_root))
    except (tk.TclError, TypeError, ValueError):
        return None


def _wheel_steps(delta: int, key: int) -> int:
    """Turn a Windows wheel delta into list lines for one scroll target.

    The remainder is per target: partial notches over one area must not leak
    into the area the pointer moves to next.
    """
    remainder = _wheel_remainders.get(key, 0) + delta
    steps = 0
    while remainder >= 120:
        remainder -= 120
        steps -= 1
    while remainder <= -120:
        remainder += 120
        steps += 1
    _wheel_remainders[key] = remainder
    return steps


def _resolve_wheel_target(event=None) -> tk.Misc | None:
    hovered = _target_for_widget(_widget_under_pointer(event)) if event is not None else None
    if hovered is not None:
        return hovered
    while _wheel_stack:
        widget_id = _wheel_stack[-1]
        target = _wheel_bindings.get(widget_id)
        if target is None:
            _wheel_stack.pop()
            continue
        try:
            if target.winfo_exists():
                return target
        except tk.TclError:
            pass
        _wheel_bindings.pop(widget_id, None)
        _wheel_stack.pop()
    return None


def _dispatch_wheel(event) -> str | None:
    target = _resolve_wheel_target(event)
    if target is None:
        return None
    try:
        key = target.winfo_id()
    except tk.TclError:
        return None
    if not hasattr(target, "yview_scroll"):
        return None
    steps = _wheel_steps(int(getattr(event, "delta", 0) or 0), key)
    if steps:
        target.yview_scroll(steps, "units")
    # A half notch is still this target's event. Returning None let the
    # bind-all handler add the same delta again, so one tick moved a line.
    return "break"


def _dispatch_wheel_up(event) -> str | None:
    target = _resolve_wheel_target(event)
    if target is not None and hasattr(target, "yview_scroll"):
        target.yview_scroll(-1, "units")
        return "break"
    return None


def _dispatch_wheel_down(event) -> str | None:
    target = _resolve_wheel_target(event)
    if target is not None and hasattr(target, "yview_scroll"):
        target.yview_scroll(1, "units")
        return "break"
    return None


def _ensure_wheel_handlers(root: tk.Misc) -> None:
    global _wheel_handlers_installed
    if _wheel_handlers_installed:
        return
    _wheel_handlers_installed = True
    if sys.platform == "win32":
        root.bind_all("<MouseWheel>", _dispatch_wheel, add="+")
    else:
        root.bind_all("<Button-4>", _dispatch_wheel_up, add="+")
        root.bind_all("<Button-5>", _dispatch_wheel_down, add="+")


def reset_mousewheel_state_for_tests() -> None:
    global _wheel_handlers_installed
    _wheel_bindings.clear()
    _wheel_stack.clear()
    _wheel_remainders.clear()
    _wheel_handlers_installed = False


def bind_mousewheel(widget: tk.Misc, *, target: tk.Misc | None = None) -> None:
    """Scroll *target* while the pointer is over *widget* (nested binds use the latest enter)."""
    scroll_target = target or widget

    def on_enter(_event=None) -> None:
        widget_id = widget.winfo_id()
        _wheel_bindings[widget_id] = scroll_target
        if widget_id in _wheel_stack:
            _wheel_stack.remove(widget_id)
        _wheel_stack.append(widget_id)
        _ensure_wheel_handlers(widget.winfo_toplevel())

    def on_leave(_event=None) -> None:
        widget_id = widget.winfo_id()
        if _wheel_stack and _wheel_stack[-1] == widget_id:
            _wheel_stack.pop()
        elif widget_id in _wheel_stack:
            _wheel_stack.remove(widget_id)

    def on_destroy(_event=None) -> None:
        widget_id = widget.winfo_id()
        _wheel_bindings.pop(widget_id, None)
        try:
            _wheel_remainders.pop(scroll_target.winfo_id(), None)
        except tk.TclError:
            pass
        if _wheel_stack and _wheel_stack[-1] == widget_id:
            _wheel_stack.pop()
        elif widget_id in _wheel_stack:
            _wheel_stack.remove(widget_id)

    def on_wheel(event) -> str | None:
        return _dispatch_wheel(event)

    widget.bind("<Enter>", on_enter, add="+")
    widget.bind("<Leave>", on_leave, add="+")
    widget.bind("<Destroy>", on_destroy, add="+")
    if sys.platform == "win32":
        widget.bind("<MouseWheel>", on_wheel, add="+")
    try:
        _wheel_bindings[widget.winfo_id()] = scroll_target
        _ensure_wheel_handlers(widget.winfo_toplevel())
    except tk.TclError:
        pass


class HoverTooltip:
    """Small delayed popup shown while the pointer rests over a widget."""

    def __init__(self, widget: tk.Misc, text: str, *, delay_ms: int = 450) -> None:
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.tipwindow: tk.Toplevel | None = None
        self.after_id: str | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._destroy, add="+")

    def _schedule(self, _event=None) -> None:
        self._cancel_schedule()
        self.after_id = self.widget.after(self.delay_ms, self._show)

    def _cancel_schedule(self) -> None:
        if self.after_id is not None:
            self.widget.after_cancel(self.after_id)
            self.after_id = None

    def _show(self) -> None:
        self.after_id = None
        if self.tipwindow or not self.text.strip():
            return
        try:
            if not self.widget.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            tip = tk.Toplevel(self.widget)
        except tk.TclError:
            return
        tip.wm_overrideredirect(True)
        tip.wm_attributes("-topmost", True)
        frame = tk.Frame(
            tip,
            bg=COLORS["fg"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        frame.pack()
        tk.Label(
            frame,
            text=self.text,
            justify="left",
            bg=COLORS["fg"],
            fg=COLORS["card"],
            font=FONT_SUBTITLE,
            wraplength=320,
            padx=8,
            pady=6,
        ).pack()
        tip.update_idletasks()
        area_w = tip.winfo_vrootwidth() or tip.winfo_screenwidth()
        area_h = tip.winfo_vrootheight() or tip.winfo_screenheight()
        x, y = _tooltip_origin(
            x,
            y,
            tip.winfo_width(),
            tip.winfo_height(),
            area_w,
            area_h,
            anchor_top=self.widget.winfo_rooty(),
            origin_x=tip.winfo_vrootx(),
            origin_y=tip.winfo_vrooty(),
        )
        tip.wm_geometry(f"+{x}+{y}")
        self.tipwindow = tip

    def _hide(self, _event=None) -> None:
        self._cancel_schedule()
        if self.tipwindow is not None:
            self.tipwindow.destroy()
            self.tipwindow = None

    def _destroy(self, _event=None) -> None:
        self._cancel_schedule()
        self._hide()


def _tooltip_origin(
    x: int,
    y: int,
    width: int,
    height: int,
    screen_w: int,
    screen_h: int,
    *,
    anchor_top: int,
    origin_x: int = 0,
    origin_y: int = 0,
) -> tuple[int, int]:
    """Keep a tooltip inside the virtual screen rectangle it opened on.

    screen_w and screen_h are that rectangle's size. A tip that starts
    outside it is on a monitor this size does not cover, and pulling it
    back parks it away from the control.
    """
    right = origin_x + screen_w
    bottom = origin_y + screen_h
    if origin_x <= x < right and x + width > right - 8:
        x = max(origin_x + 8, right - width - 8)
    if origin_y <= y < bottom and y + height > bottom - 8:
        above = anchor_top - height - 6
        if above >= origin_y + 8:
            y = above
    return x, y


def attach_hover_tooltip(widget: tk.Misc, text: str, *, delay_ms: int = 450) -> HoverTooltip:
    return HoverTooltip(widget, text, delay_ms=delay_ms)


def attach_combobox_tooltip(combobox: ttk.Combobox, text: str, *, delay_ms: int = 450) -> list[HoverTooltip]:
    """Bind tooltip text to a combobox and its inner entry (Windows/clam often misses the outer widget)."""
    tips = [attach_hover_tooltip(combobox, text, delay_ms=delay_ms)]
    # No layout is forced here. A drop-down has no child widget until its list has been opened,
    # laid out or not, and forcing one laid out the whole half-built window: 0.8 s per dashboard build.
    for child in combobox.winfo_children():
        tips.append(attach_hover_tooltip(child, text, delay_ms=delay_ms))
    return tips


# --- Surfaces, sizes, and shapes (launcher-shell-style R2-R7) -----------------
#
# Three surfaces: the window base, a panel on the base, a card on a panel.
# Rounded shapes are ttk image elements, so a card or a button stays one widget.
# Each image is opaque and has the colour of the surface behind it baked into
# its edge pixels. That is why a shape has one style per surface it sits on.

SURFACE_BASE = COLORS["secondary"]
SURFACE_PANEL = COLORS["bg"]
SURFACE_CARD = COLORS["card"]


@dataclass(frozen=True)
class Metrics:
    """Pixel sizes of the shapes. One record per input mode."""

    name: str
    button_pad_x: int
    button_pad_y: int
    chip_pad_x: int
    chip_pad_y: int
    scrollbar: int
    pill_radius: int
    card_radius: int = 10
    panel_radius: int = 12
    gap: int = 8
    field_pad: int = 4  # inner room of a text field and a drop-down
    check_pad: int = 1  # room above and below a check box
    sash: int = 8


NORMAL_METRICS = Metrics("normal", button_pad_x=16, button_pad_y=7, chip_pad_x=16, chip_pad_y=6, scrollbar=10, pill_radius=14)
# Touch (R12): a pill is 2 * pill_radius + 2 = 46 px high at least, whatever the font.
TOUCH_METRICS = Metrics(
    "touch", button_pad_x=20, button_pad_y=13, chip_pad_x=20, chip_pad_y=13, scrollbar=18, pill_radius=22,
    field_pad=11, check_pad=10, sash=12,
)

_metrics = NORMAL_METRICS


def metrics() -> Metrics:
    """The sizes in use now."""
    return _metrics


def touch_mode() -> bool:
    return _metrics is TOUCH_METRICS


# A text field: flat, a hairline that turns `primary` with keyboard focus, and 4 px of inner room.
ENTRY_LOOK = {
    "relief": "flat",
    "bd": 4,
    "highlightthickness": 1,
    "highlightbackground": COLORS["border"],
    "highlightcolor": COLORS["primary"],
}
_ENTRY_OPTION_NAMES = {
    "relief": "relief",
    "bd": "borderWidth",
    "highlightthickness": "highlightThickness",
    "highlightbackground": "highlightBackground",
    "highlightcolor": "highlightColor",
}


# Width (and for frames, height) of the part of a shape image that Tk repeats to fill a widget.
# Each repeat is one draw call, and a redraw with many child widgets makes every call slow:
# with a 72 px middle one window size step took 690 ms, with these it takes about 300 ms.
_FRAME_MIDDLE = 512
_PILL_MIDDLE = 240
_THUMB_MIDDLE = 256


class _ThemeState:
    """What one Tk interpreter has built: images are kept here so Tk does not drop them."""

    def __init__(self) -> None:
        self.images: list[tk.PhotoImage] = []
        # Element name -> its looks, as (ttk states, fill, line). Tk cannot be asked what an element draws.
        self.elements: dict[str, tuple[tuple[tuple[str, ...], str, str | None], ...]] = {}
        self.styles: set[str] = set()
        self.surfaces: dict[str, str] = {}
        self.applied: str | None = None
        self.touch_scroll = False  # the drag-to-scroll bindings are on this interpreter


def _state(widget: tk.Misc) -> _ThemeState:
    root = widget._root()
    state = getattr(root, "_hive_theme_state", None)
    if state is None:
        state = _ThemeState()
        root._hive_theme_state = state  # type: ignore[attr-defined]
    return state


def _hex(widget: tk.Misc, color: str) -> str:
    """Any Tk colour name as ``#rrggbb``."""
    red, green, blue = widget.winfo_rgb(color)
    return f"#{red >> 8:02x}{green >> 8:02x}{blue >> 8:02x}"


def surface_of(widget: tk.Misc) -> str:
    """Colour of the surface a child of ``widget`` sits on."""
    marked = getattr(widget, "_hive_surface", None)
    if marked:
        return str(marked)
    for option in ("bg", "background"):
        try:
            return _hex(widget, str(widget.cget(option)))
        except tk.TclError:
            continue
    return SURFACE_PANEL


def _surface_key(state: _ThemeState, surface: str) -> str:
    key = state.surfaces.get(surface)
    if key is None:
        key = f"s{len(state.surfaces)}"
        state.surfaces[surface] = key
    return key


def _shape_element(
    widget: tk.Misc,
    tail: str,
    *,
    size: tuple[int, int],
    radius: float,
    border: tuple[int, int, int, int],
    outside: str,
    states: list[tuple[tuple[str, ...], str, str | None]],
    inset: tuple[int, int, int, int] = (0, 0, 0, 0),
    middle: tuple[int, int] = (0, 0),
) -> str:
    """Make (once) a ttk image element for a rounded shape and return its name.

    ``size`` is the smallest the element may be drawn. ``middle`` is how much
    repeatable middle the image holds along each axis; Tk repeats it to fill a
    larger widget, so a large middle means few repeats (see ``_FRAME_MIDDLE``).

    ``states`` is a list of (ttk states, fill, line). The first entry, with no
    states, is the default look. A ttk element cannot be redefined, so the name
    carries a checksum of everything the pixels depend on.
    """
    root = widget._root()
    state = _state(root)
    checksum = zlib.crc32(repr((size, radius, border, outside, states, inset, middle)).encode("utf-8"))
    name = f"Hive{checksum:08x}.{tail}"
    if name in state.elements:
        return name
    # The pixels are worked out for the smallest image with this border, then stretched by native
    # fills. An axis with no border is not stretched: the element never repeats along it.
    left, top, right, bottom = border
    small = (left + right + 2 if left + right else size[0], top + bottom + 2 if top + bottom else size[1])
    full = (
        max(small[0], left + right + int(middle[0])) if left + right else size[0],
        max(small[1], top + bottom + int(middle[1])) if top + bottom else size[1],
    )
    made: list[tuple[tuple[str, ...], tk.PhotoImage]] = []
    for spec, fill, line in states:
        rows = shape_images.rounded_rows(small[0], small[1], radius, fill=fill, outside=outside, line=line, inset=inset)
        image = tk.PhotoImage(master=root, width=full[0], height=full[1])
        for block, box in shape_images.stretch_plan(rows, border, full):
            image.put(shape_images.put_data(block), to=box)
        state.images.append(image)
        made.append((spec, image))
    extra = [(*spec, image) for spec, image in made[1:]]
    # Without width and height the element would ask for the whole image, and a button would be as wide as it.
    ttk.Style(root).element_create(
        name, "image", made[0][1], *extra, border=border, sticky="nswe", padding=0, width=size[0], height=size[1],
    )
    state.elements[name] = tuple(states)
    return name


def _ensure_applied(widget: tk.Misc) -> _ThemeState:
    state = _state(widget)
    if state.applied != _metrics.name:
        apply_ttk_style(widget._root())
    return state


def apply_ttk_style(root: tk.Misc) -> None:
    """Set the ttk theme and the launcher's shared styles for the sizes in use."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    state = _state(root)
    state.applied = _metrics.name
    m = _metrics
    panel, fg, card_colour = SURFACE_PANEL, COLORS["fg"], COLORS["card"]

    # Tabs are pill chips (R5). The image keeps `gap` px of panel colour on its right, so chips stand apart.
    radius = m.pill_radius
    chip = _shape_element(
        root,
        "chip",
        size=(2 * radius + 16 + m.gap, 2 * radius + 2),
        middle=(_PILL_MIDDLE, 2),
        radius=radius,
        border=(radius, radius, radius + m.gap, radius),
        outside=panel,
        inset=(0, 0, m.gap, 0),
        states=[((), COLORS["secondary"], None), (("selected",), fg, None), (("active",), COLORS["border"], None)],
    )
    style.layout(
        "TNotebook.Tab",
        [(chip, {"sticky": "nswe", "children": [
            ("Notebook.padding", {"sticky": "nswe", "children": [("Notebook.label", {"sticky": ""})]}),
        ]})],
    )
    style.configure(
        "TNotebook", background=panel, borderwidth=0, tabmargins=(0, 0, 0, 10),
        bordercolor=panel, lightcolor=panel, darkcolor=panel,
    )
    style.configure(
        "TNotebook.Tab", padding=(m.chip_pad_x, m.chip_pad_y, m.chip_pad_x + m.gap, m.chip_pad_y),
        font=FONT, background=panel, borderwidth=0,
    )
    style.map(
        "TNotebook.Tab",
        foreground=[("selected", card_colour), ("!selected", fg)],
        background=[("selected", panel), ("!selected", panel)],
        expand=[("selected", (0, 0, 0, 0))],
        padding=[],
    )

    # Scroll bars: a thin rounded thumb and no arrow buttons (R6).
    thick = m.scrollbar
    bar = max(2, thick - 4)
    looks = [((), COLORS["border"], None), (("pressed",), COLORS["muted"], None), (("active",), COLORS["muted"], None)]
    vthumb = _shape_element(
        root, "thumb", size=(thick, bar + 14), radius=bar / 2, border=(0, bar // 2 + 3, 0, bar // 2 + 3),
        outside=panel, inset=(2, 2, 2, 2), states=looks, middle=(0, _THUMB_MIDDLE),
    )
    hthumb = _shape_element(
        root, "thumb", size=(bar + 14, thick), radius=bar / 2, border=(bar // 2 + 3, 0, bar // 2 + 3, 0),
        outside=panel, inset=(2, 2, 2, 2), states=looks, middle=(_THUMB_MIDDLE, 0),
    )
    style.layout(
        "Vertical.TScrollbar",
        [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [(vthumb, {"expand": "1", "sticky": "nswe"})]})],
    )
    style.layout(
        "Horizontal.TScrollbar",
        [("Horizontal.Scrollbar.trough", {"sticky": "we", "children": [(hthumb, {"expand": "1", "sticky": "nswe"})]})],
    )
    style.configure(
        "TScrollbar", troughcolor=panel, background=panel, bordercolor=panel,
        lightcolor=panel, darkcolor=panel, borderwidth=0, relief="flat",
    )

    style.configure(
        "TCombobox", fieldbackground=card_colour, background=COLORS["secondary"], foreground=fg,
        bordercolor=COLORS["border"], lightcolor=card_colour, darkcolor=card_colour, arrowcolor=fg,
        padding=m.field_pad,
    )
    style.map(
        "TCombobox",
        bordercolor=[("focus", COLORS["primary"])],
        fieldbackground=[("readonly", card_colour)],
        selectbackground=[("readonly", card_colour)],
        selectforeground=[("readonly", fg)],
    )
    # Text fields made without their own look get the flat one. The dict is changed in place:
    # callers that pass **ENTRY_LOOK then get the inner room of the mode in use.
    ENTRY_LOOK["bd"] = m.field_pad
    for option, value in ENTRY_LOOK.items():
        root.option_add(f"*Entry.{_ENTRY_OPTION_NAMES[option]}", value)
    root.option_add("*Checkbutton.padY", m.check_pad)


def set_touch_mode(root: tk.Misc, on: bool) -> bool:
    """Switch between the normal and the touch sizes (R11, R12). True when the mode changed.

    Styles shared by live widgets (tabs, scroll bars, drop-downs) change at once.
    A widget made by a helper keeps the size it was made with, so the caller
    rebuilds its screen after a change.
    """
    global _metrics
    wanted = TOUCH_METRICS if on else NORMAL_METRICS
    changed = wanted is not _metrics
    _metrics = wanted
    if changed or _state(root).applied != wanted.name:
        apply_ttk_style(root)
    if on:
        _install_touch_scroll(root)
    return changed


# --- Drag to scroll (R13) ---

# How far a finger may slip during a tap before the press becomes a scroll.
DRAG_SCROLL_THRESHOLD = 10
# Widgets with a drag of their own: selecting text, picking a row, moving a thumb or a sash.
_DRAG_OWNERS = frozenset({
    "Entry", "TEntry", "Text", "Listbox", "Scrollbar", "TScrollbar", "Panedwindow", "TPanedwindow",
    "TCombobox", "Spinbox", "TSpinbox", "Scale", "TScale", "Treeview",
})


class _DragScroll:
    """One press of the finger: it ends as a click, or it becomes a scroll."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.widget: tk.Misc | None = None
        self.target: tk.Misc | None = None
        self.start_y = 0
        self.dragging = False
        self.first = 0.0
        self.per_pixel = 0.0


_drag_scroll = _DragScroll()


def touch_dragging() -> bool:
    """True while a finger press has become a scroll. A widget that acts on release checks this first, so a
    drag that ends over a row or a canvas item does not also pick it (pager_system R112)."""
    return _drag_scroll.dragging


def _has_own_drag(widget: tk.Misc) -> bool:
    if widget.winfo_class() in _DRAG_OWNERS:
        return True
    return bool(widget.bind("<B1-Motion>"))


def _scroll_span(target: tk.Misc) -> tuple[float, float] | None:
    """Where the view starts, and the share of the content one pixel is. None when all of it is in view."""
    try:
        first, last = (float(value) for value in target.yview())  # type: ignore[attr-defined]
        height = int(target.winfo_height())
    except (tk.TclError, TypeError, ValueError, AttributeError):
        return None
    span = last - first
    if span <= 0.0 or span >= 1.0 or height < 1:
        return None
    return first, span / height


def _cancel_click(widget: tk.Misc | None) -> None:
    """Make the coming release do nothing on the widget the press landed on."""
    if widget is None:
        return
    try:
        if isinstance(widget, ttk.Widget):
            widget.state(["!pressed"])  # a ttk button invokes on release only while pressed
        else:
            widget.event_generate("<Leave>")  # a tk button invokes on release only while the pointer is in it
    except tk.TclError:
        pass


def _touch_press(event) -> None:
    drag = _drag_scroll
    drag.reset()
    if not touch_mode():
        return
    widget = getattr(event, "widget", None)
    if not isinstance(widget, tk.Misc):
        return
    try:
        if _has_own_drag(widget):
            return
    except tk.TclError:
        return
    target = _target_for_widget(widget)
    if target is None or not hasattr(target, "yview_moveto"):
        return
    drag.widget, drag.target, drag.start_y = widget, target, int(event.y_root)


def _touch_motion(event) -> str | None:
    drag = _drag_scroll
    if drag.target is None:
        return None
    moved = int(event.y_root) - drag.start_y
    if not drag.dragging:
        if abs(moved) <= DRAG_SCROLL_THRESHOLD:
            return None
        span = _scroll_span(drag.target)
        if span is None:
            drag.reset()  # nothing to scroll: the press stays a click
            return None
        drag.dragging = True
        drag.first, drag.per_pixel = span
        drag.start_y = int(event.y_root)  # scroll from here, so the content does not jump by the slip
        moved = 0
        _cancel_click(drag.widget)
    try:
        drag.target.yview_moveto(min(1.0, max(0.0, drag.first - moved * drag.per_pixel)))  # type: ignore[attr-defined]
    except tk.TclError:
        drag.reset()
    return "break"


def _touch_enter(_event) -> None:
    # The pointer left the pressed widget and came back with the finger still down: Tk armed it again.
    if _drag_scroll.dragging:
        _cancel_click(_drag_scroll.widget)


def _touch_release(_event) -> str | None:
    was_dragging = _drag_scroll.dragging
    _drag_scroll.reset()
    return "break" if was_dragging else None


def _install_touch_scroll(root: tk.Misc) -> None:
    """Bind drag to scroll once per interpreter. The handlers do nothing while touch mode is off."""
    state = _state(root)
    if state.touch_scroll:
        return
    state.touch_scroll = True
    root.bind_all("<ButtonPress-1>", _touch_press, add="+")
    root.bind_all("<B1-Motion>", _touch_motion, add="+")
    root.bind_all("<B1-Enter>", _touch_enter, add="+")
    root.bind_all("<ButtonRelease-1>", _touch_release, add="+")


def _frame_style(parent: tk.Misc, kind: str, fill: str, radius: int, line: str | None) -> str:
    state = _ensure_applied(parent)
    outside = surface_of(parent)
    name = f"{_surface_key(state, outside)}{_surface_key(state, fill)}r{radius}.{kind}.TFrame"
    if name in state.styles:
        return name
    side = 2 * radius + 2
    element = _shape_element(
        parent, kind.lower(), size=(side, side), radius=radius, border=(radius, radius, radius, radius),
        outside=outside, states=[((), fill, line)], middle=(_FRAME_MIDDLE, _FRAME_MIDDLE),
    )
    style = ttk.Style(parent._root())
    style.layout(name, [(element, {"sticky": "nswe"})])
    style.configure(name, background=fill, borderwidth=0)
    state.styles.add(name)
    return name


def panel(parent, *, fill: str = SURFACE_PANEL, padding: int = 6) -> ttk.Frame:
    """A rounded panel on the surface of ``parent`` (R2). Not packed: the caller places it."""
    frame = ttk.Frame(parent, style=_frame_style(parent, "Panel", fill, _metrics.panel_radius, None), padding=padding)
    frame._hive_surface = fill  # type: ignore[attr-defined]
    return frame


def card(parent, *, padx=16, pady=8) -> ttk.Frame:
    """A rounded card with a hairline border, packed across its parent (R2, R4)."""
    style = _frame_style(parent, "Card", SURFACE_CARD, _metrics.card_radius, COLORS["border"])
    # The padding keeps a child that fills the card off the rounded corners and the border line.
    frame = ttk.Frame(parent, style=style, padding=3)
    frame._hive_surface = SURFACE_CARD  # type: ignore[attr-defined]
    frame.pack(fill="x", padx=padx, pady=pady)
    return frame


def enable_windows_dpi_awareness() -> None:
    """Draw at native resolution on scaled Windows displays.

    Without this, Windows bitmap-stretches the whole Tk window, which makes
    canvas graphics (the voice orb, mic and hang-up icons) look pixelated.
    Must run before the first `tk.Tk()` is created. No-op off Windows.
    """
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor DPI aware
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()  # fallback: system DPI aware
        except (AttributeError, OSError):
            pass


def apply_app_icon(window: tk.Misc) -> None:
    """Set the Hive hex icon on this window and as the default for child dialogs."""
    from hive_planner.runtime_paths import app_icon_path

    icon = app_icon_path()
    if icon is None:
        return
    setter = getattr(window, "iconbitmap", None)
    if setter is None:
        return
    path = str(icon)
    try:
        setter(path)
    except tk.TclError:
        pass
    try:
        setter(default=path)
    except (tk.TclError, TypeError):
        pass


def tile(parent, *, padding: tuple[int, int] = (12, 10)) -> ttk.Frame:
    """A small rounded block in `secondary`, for one figure or fact. Not packed."""
    fill = COLORS["secondary"]
    frame = ttk.Frame(parent, style=_frame_style(parent, "Tile", fill, 8, None), padding=padding)
    frame._hive_surface = fill  # type: ignore[attr-defined]
    return frame


def card_title(parent, text: str) -> None:
    tk.Label(
        parent,
        text=text,
        font=FONT_SECTION,
        bg=COLORS["card"],
        fg=COLORS["fg"],
        anchor="w",
    ).pack(fill="x", padx=12, pady=(12, 6))


# (fill, pointer over, pressed, disabled, text, disabled text, font) per pill kind (R4).
_PILL_LOOKS = {
    "Primary": ("primary", "primary_light", "primary_light", "border", "card", "muted", FONT_BOLD),
    "Secondary": ("secondary", "border", "border", "secondary", "fg", "muted", FONT),
}


def pill_style(parent: tk.Misc, kind: str) -> str:
    """ttk style name of a pill button of ``kind`` on the surface of ``parent``."""
    state = _ensure_applied(parent)
    m = _metrics
    surface = surface_of(parent)
    name = f"{m.name}{_surface_key(state, surface)}.{kind}.TButton"
    if name in state.styles:
        return name
    fill, over, pressed, disabled, text, disabled_text, font = _PILL_LOOKS[kind]
    radius = m.pill_radius
    element = _shape_element(
        parent,
        "pill",
        size=(2 * radius + 16, 2 * radius + 2),
        middle=(_PILL_MIDDLE, 2),
        radius=radius,
        border=(radius, radius, radius, radius),
        outside=surface,
        states=[
            ((), COLORS[fill], None),
            (("disabled",), COLORS[disabled], None),
            (("pressed",), COLORS[pressed], None),
            (("active",), COLORS[over], None),
            (("focus",), COLORS[fill], COLORS["fg"]),
        ],
    )
    style = ttk.Style(parent._root())
    style.layout(
        name,
        [(element, {"sticky": "nswe", "children": [
            ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]}),
        ]})],
    )
    style.configure(
        name, background=surface, foreground=COLORS[text], font=font, anchor="center",
        padding=(m.button_pad_x, m.button_pad_y), borderwidth=0, relief="flat", width=0,
    )
    style.map(name, foreground=[("disabled", COLORS[disabled_text])], background=[], relief=[])
    state.styles.add(name)
    return name


def _pill_button(parent, kind: str, text: str, command, tooltip: str | None) -> ttk.Button:
    button = ttk.Button(parent, text=text, command=command, style=pill_style(parent, kind), cursor="hand2")
    button._hive_pill = kind  # type: ignore[attr-defined]
    button.pack(side="left", padx=(0, 8), pady=4)
    if tooltip:
        attach_hover_tooltip(button, tooltip)
    return button


def toggle_button(parent, text: str, command) -> ttk.Button:
    """A short secondary pill for one symbol, such as an expand arrow. Not packed."""
    return ttk.Button(parent, text=text, command=command, style=pill_style(parent, "Secondary"), cursor="hand2", width=2)


def primary_button(parent, text: str, command, *, tooltip: str | None = None) -> ttk.Button:
    return _pill_button(parent, "Primary", text, command, tooltip)


def secondary_button(parent, text: str, command, *, tooltip: str | None = None) -> ttk.Button:
    return _pill_button(parent, "Secondary", text, command, tooltip)
