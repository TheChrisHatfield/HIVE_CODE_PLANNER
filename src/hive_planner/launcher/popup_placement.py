"""Tether Hive Planner popup windows to the main window.

Each dialog title keeps its place as an offset from the main window's top-left
corner, so a dialog opens where the main window is now, on whatever monitor that
is. With no saved offset a dialog opens centred on the main window. A dialog is
kept on the monitor that holds the main window. Hover tooltips and other
override-redirect windows are left alone.
"""

from __future__ import annotations

import json
import sys
import tkinter as tk
from pathlib import Path

from hive_planner.text_files import read_text

_COORD_LIMIT = 32000
_SAVE_DELAY_MS = 250


def format_position(x: int, y: int) -> str:
    """Tk position suffix.

    A bare minus means "from the right/bottom edge", so a negative coordinate
    has to keep the leading plus: ``+-1500+-20``.
    """
    return f"+{int(x)}+{int(y)}"


def format_geometry(width: int, height: int, x: int, y: int) -> str:
    """Size plus position. Position-only moves should use format_position."""
    return f"{int(width)}x{int(height)}{format_position(x, y)}"


def parse_window_size(geometry: str) -> tuple[int, int] | None:
    head = geometry.split("+", 1)[0].split("-", 1)[0]
    if "x" not in head:
        return None
    width_text, height_text = head.split("x", 1)
    try:
        width = int(width_text)
        height = int(height_text)
    except ValueError:
        return None
    if width <= 1 or height <= 1:
        return None
    return width, height


def titlebar_on_a_monitor(
    x: int,
    y: int,
    width: int,
    monitors: list[tuple[int, int, int, int]],
) -> bool:
    """True when a usable slice of the title bar sits on a monitor.

    An empty monitor list means the screens could not be listed, so the saved
    position is kept rather than discarded.
    """
    if not monitors:
        return True
    # An unrealized window reports a 1px size. Don't treat that as off-screen.
    bar_width = int(width) if int(width) >= 48 else 240
    bar_right = x + bar_width
    bar_bottom = y + 32
    for left, top, right, bottom in monitors:
        overlap_w = min(bar_right, right) - max(x, left)
        overlap_h = min(bar_bottom, bottom) - max(y, top)
        if overlap_w >= 48 and overlap_h >= 16:
            return True
    return False


def list_monitors() -> list[tuple[int, int, int, int]]:
    """Physical monitor rectangles as (left, top, right, bottom)."""
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        from ctypes import wintypes

        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", wintypes.LONG),
                ("top", wintypes.LONG),
                ("right", wintypes.LONG),
                ("bottom", wintypes.LONG),
            ]

        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HANDLE,
            wintypes.HANDLE,
            ctypes.POINTER(RECT),
            wintypes.LPARAM,
        )
        found: list[tuple[int, int, int, int]] = []

        def _collect(_monitor, _hdc, rect_ptr, _data) -> int:
            rect = rect_ptr.contents
            found.append((int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)))
            return 1

        callback = callback_type(_collect)
        ctypes.windll.user32.EnumDisplayMonitors(None, None, callback, 0)
        return found
    except (OSError, AttributeError, ValueError):
        return []


class PlacementStore:
    """JSON map of dialog title to last top-left position."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._data: dict[str, tuple[int, int]] | None = None

    def get(self, title: str) -> tuple[int, int] | None:
        key = title.strip()
        if not key:
            return None
        # The file is the shared store. A cache filled by an earlier get would
        # hide a position another PlacementStore has since saved.
        return self._load().get(key)

    def set(self, title: str, x: int, y: int) -> None:
        key = title.strip()
        if not key:
            return
        if not (-_COORD_LIMIT <= int(x) <= _COORD_LIMIT and -_COORD_LIMIT <= int(y) <= _COORD_LIMIT):
            return
        # Re-read so another dialog's store object does not drop titles it has not seen.
        data = _read_points(self.path)
        data[key] = (int(x), int(y))
        self._data = data
        self._write(data)

    def _load(self) -> dict[str, tuple[int, int]]:
        self._data = _read_points(self.path)
        return self._data

    def _write(self, data: dict[str, tuple[int, int]]) -> None:
        payload = {key: {"x": x, "y": y} for key, (x, y) in sorted(data.items())}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.path)


class SessionPlacementStore:
    """Places kept for this run only. Nothing is written, so a new run starts tethered to the main window."""

    def __init__(self) -> None:
        self._points: dict[str, tuple[int, int]] = {}

    def get(self, title: str) -> tuple[int, int] | None:
        key = title.strip()
        return self._points.get(key) if key else None

    def set(self, title: str, x: int, y: int) -> None:
        key = title.strip()
        if not key:
            return
        if not (-_COORD_LIMIT <= int(x) <= _COORD_LIMIT and -_COORD_LIMIT <= int(y) <= _COORD_LIMIT):
            return
        self._points[key] = (int(x), int(y))


_default_store: SessionPlacementStore | None = None


def default_store() -> SessionPlacementStore:
    """The store the launcher uses: this run only (R7). The file PlacementStore is not written by default."""
    global _default_store
    if _default_store is None:
        _default_store = SessionPlacementStore()
    return _default_store


def remember_popup(
    window: tk.Toplevel,
    *,
    store: PlacementStore | None = None,
    monitors=None,
    save_delay_ms: int = _SAVE_DELAY_MS,
) -> None:
    """Keep the window transparent until its saved position is applied, then track drags.

    It stays mapped so callers can still grab it. The window is shown after placement.
    """
    placement = store if store is not None else default_store()
    screens = monitors if monitors is not None else list_monitors
    anchor = _main_window(window)
    window._hive_popup_tracked = True  # type: ignore[attr-defined]
    try:
        window.attributes("-alpha", 0.0)
    except tk.TclError:
        pass

    def finish() -> None:
        # One callback after the window is made, Tk knows its size. Placing it earlier clamps it with a stale size.
        title = "popup"
        try:
            if not window.winfo_exists():
                return
            title = window.title().strip() or "popup"
            grow_to_content(window)
            target = _tethered_target(window, anchor, placement.get(title), screens())
            if target is not None:
                # Position only. Putting a size in this geometry call runs before the
                # caller's "600x440" is applied and would shrink the dialog to 200x200.
                _move_window(window, target[0], target[1])
        except tk.TclError:
            _reveal(window)
            return
        _reveal(window)
        _track_moves(window, title, placement, save_delay_ms=save_delay_ms, anchor=anchor)

    def place() -> None:
        try:
            if not window.winfo_exists():
                return
            window.after(0, finish)
        except tk.TclError:
            _reveal(window)

    window.after_idle(place)


def install_popup_memory(
    root: tk.Misc,
    *,
    store: PlacementStore | None = None,
    monitors=None,
    save_delay_ms: int = _SAVE_DELAY_MS,
) -> None:
    """Apply the same memory to every later titled popup, including askstring."""
    if getattr(root, "_hive_popup_memory", False):
        return
    root._hive_popup_memory = True  # type: ignore[attr-defined]
    placement = store if store is not None else default_store()
    screens = monitors if monitors is not None else list_monitors
    anchor = root

    def on_map(event) -> None:
        try:
            if not root.winfo_exists():
                return
        except tk.TclError:
            return
        window = event.widget
        if not isinstance(window, tk.Toplevel):
            return
        if getattr(window, "_hive_popup_tracked", False):
            return
        try:
            if not window.winfo_exists() or window.overrideredirect():
                return
            title = window.title().strip()
        except tk.TclError:
            return
        if not title:
            return
        window._hive_popup_tracked = True  # type: ignore[attr-defined]
        def settle() -> None:
            # One callback later the size is known (see remember_popup).
            try:
                if not window.winfo_exists():
                    return
            except tk.TclError:
                return
            grow_to_content(window)
            target = _tethered_target(window, anchor, placement.get(title), screens())
            if target is not None:
                _move_window(window, target[0], target[1])
            _track_moves(window, title, placement, save_delay_ms=save_delay_ms, anchor=anchor)

        try:
            window.after(0, settle)
        except tk.TclError:
            return

    root.bind_class("Toplevel", "<Map>", on_map, add="+")


def _read_points(path: Path) -> dict[str, tuple[int, int]]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(read_text(path))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    points: dict[str, tuple[int, int]] = {}
    for key, value in raw.items():
        point = _point_from_json(key, value)
        if point is not None:
            points[key.strip()] = point
    return points


def _point_from_json(key: object, value: object) -> tuple[int, int] | None:
    if not isinstance(key, str) or not key.strip() or not isinstance(value, dict):
        return None
    try:
        x_raw = value["x"]
        y_raw = value["y"]
        if isinstance(x_raw, bool) or isinstance(y_raw, bool):
            return None
        x = int(x_raw)
        y = int(y_raw)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not (-_COORD_LIMIT <= x <= _COORD_LIMIT and -_COORD_LIMIT <= y <= _COORD_LIMIT):
        return None
    return x, y


def _main_window(window: tk.Misc) -> tk.Misc:
    """The Tk root the dialog belongs to: the main window, also for a dialog opened from another dialog."""
    node = window.master
    while node is not None and not isinstance(node, tk.Tk):
        node = node.master
    return node if node is not None else window.master


def _anchor_box(anchor: tk.Misc | None) -> tuple[int, int, int, int] | None:
    """Screen x, y, width, height of the main window. None when it is not on screen."""
    try:
        if anchor is None or not anchor.winfo_viewable():
            return None
        anchor.update_idletasks()
        return int(anchor.winfo_rootx()), int(anchor.winfo_rooty()), int(anchor.winfo_width()), int(anchor.winfo_height())
    except tk.TclError:
        return None


def _size_of(window: tk.Toplevel) -> tuple[int, int] | None:
    try:
        window.update_idletasks()
        width, height = int(window.winfo_width()), int(window.winfo_height())
        if width <= 1 or height <= 1:
            width, height = int(window.winfo_reqwidth()), int(window.winfo_reqheight())
    except tk.TclError:
        return None
    if width <= 1 or height <= 1:
        return None
    return width, height


def _clamp_to_monitor(
    x: int,
    y: int,
    width: int,
    height: int,
    cx: int,
    cy: int,
    monitors: list[tuple[int, int, int, int]],
) -> tuple[int, int]:
    """Pull a window onto the monitor that holds (cx, cy). No monitor list: no change."""
    if not monitors:
        return x, y
    left, top, right, bottom = next(
        (m for m in monitors if m[0] <= cx < m[2] and m[1] <= cy < m[3]),
        monitors[0],
    )
    x = min(max(x, left), max(left, right - width))
    y = min(max(y, top), max(top, bottom - height))
    return x, y


def _tethered_target(
    window: tk.Toplevel,
    anchor: tk.Misc | None,
    offset: tuple[int, int] | None,
    monitors: list[tuple[int, int, int, int]],
) -> tuple[int, int] | None:
    """Where a dialog goes: its saved offset from the main window, or centred on it. None when unknown."""
    box = _anchor_box(anchor)
    size = _size_of(window)
    if box is None or size is None:
        return None
    ax, ay, aw, ah = box
    width, height = size
    if offset is None:
        x = ax + max(0, (aw - width) // 2)
        y = ay + max(0, (ah - height) // 2)
    else:
        x, y = ax + offset[0], ay + offset[1]
    return _clamp_to_monitor(x, y, width, height, ax + aw // 2, ay + ah // 2, monitors)


def _move_window(window: tk.Toplevel, x: int, y: int) -> None:
    """Move without setting a size, so a pending caller geometry is preserved."""
    try:
        window.geometry(format_position(x, y))
    except tk.TclError:
        return


def grow_to_content(window: tk.Misc) -> None:
    """Grow a dialog until its contents fit. A dialog is set to a fixed size, and the touch sizes
    can make its row of buttons wider than that size, which hides the buttons on the right.

    Only grows, never shrinks, and only as far as the screen allows. Changes the size only, so the
    dialog keeps its position.
    """
    try:
        if not window.winfo_children():
            return  # an empty window requests a default 200x200 that says nothing about its contents
        window.update_idletasks()
        width, height = int(window.winfo_width()), int(window.winfo_height())
        need_w, need_h = int(window.winfo_reqwidth()), int(window.winfo_reqheight())
        screen_w, screen_h = int(window.winfo_screenwidth()), int(window.winfo_screenheight())
    except tk.TclError:
        return
    if width <= 1 or height <= 1:
        return  # not mapped yet: the next callback handles it
    new_w = min(max(width, need_w), max(width, screen_w - 40))
    new_h = min(max(height, need_h), max(height, screen_h - 80))
    if (new_w, new_h) == (width, height):
        return
    try:
        window.geometry(f"{new_w}x{new_h}")
    except tk.TclError:
        return


def _reveal(window: tk.Toplevel) -> None:
    try:
        if not window.winfo_exists():
            return
        window.deiconify()
        window.attributes("-alpha", 1.0)
        window.lift()
    except tk.TclError:
        return


def _track_moves(
    window: tk.Toplevel,
    title: str,
    store: PlacementStore | SessionPlacementStore,
    *,
    save_delay_ms: int,
    anchor: tk.Misc | None = None,
) -> None:
    try:
        window.update_idletasks()
        origin = (int(window.winfo_x()), int(window.winfo_y()))
    except tk.TclError:
        return
    # "moved" is set only when the user moves the dialog. A dialog that was never moved saves nothing,
    # so it stays tethered to the main window the next time it opens.
    state: dict[str, object] = {"origin": origin, "job": None, "moved": False}

    def save_now() -> None:
        state["job"] = None
        point = state.get("origin")
        if not isinstance(point, tuple):
            return
        box = _anchor_box(anchor)
        if box is None:
            return  # the main window is not on screen: there is no offset to keep
        # Keep the last Configure position, as an offset from the main window. winfo during Destroy is often 0, 0.
        store.set(title, int(point[0]) - box[0], int(point[1]) - box[1])

    def on_configure(event) -> None:
        if event.widget is not window:
            return
        try:
            point = (int(window.winfo_x()), int(window.winfo_y()))
        except tk.TclError:
            return
        if point == state.get("origin"):
            return
        state["origin"] = point
        state["moved"] = True
        _cancel_pending()
        try:
            state["job"] = window.after(save_delay_ms, save_now)
        except tk.TclError:
            save_now()

    def _cancel_pending() -> None:
        job = state.get("job")
        state["job"] = None
        if job is None:
            return
        # Tk `after` ids are strings on some builds and ints on others. Either
        # is a live timer; skipping non-strings left the last move unsaved.
        try:
            window.after_cancel(job)
        except (tk.TclError, ValueError, TypeError):
            pass

    def on_destroy(event) -> None:
        if event.widget is not window:
            return
        _cancel_pending()
        if state.get("moved"):
            save_now()

    window.bind("<Configure>", on_configure, add="+")
    window.bind("<Destroy>", on_destroy, add="+")
