"""Keep the mouse where it is when a touch screen is tapped (launcher-shell-style R18).

A tap on a window does two things on Windows (both measured with injected touch input):

1. It makes that window the active one, which takes the keyboard from whatever the mouse was
   using. WS_EX_NOACTIVATE plus a no-activate answer to the activation messages stops that:
   the window still receives taps and clicks, but a tap does not make it the active window.
2. It moves the mouse pointer to the place that was touched. The pointer's position is read
   when the touch starts and is put back once the finger has lifted. A message hook on the
   window thread sees the touch, so this covers every window Hive shows: the main window,
   dialogs, drop-down lists, and the message boxes and file pickers that Windows draws.

While the option is on, the main window does not become active on a tap, so typed keys go to
the window that was active before, until a tap in a text box makes Hive active (see TypingFocus).
"""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk

WS_EX_NOACTIVATE = 0x08000000
GWL_EXSTYLE = -20
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
WM_MOUSEACTIVATE = 0x0021
MA_NOACTIVATE = 3
WM_POINTERACTIVATE = 0x024B  # a touch (pointer) input activates the window the same way
PA_NOACTIVATE = 3
GWLP_WNDPROC = -4
WM_NCDESTROY = 0x0082
WM_TIMER = 0x0113
WM_POINTERDOWN = 0x0246
WM_NCPOINTERDOWN = 0x0242  # the same touch-down, on a window's title bar or frame
_TOUCH_DOWN = (WM_POINTERDOWN, WM_NCPOINTERDOWN)
WH_GETMESSAGE = 3
PM_REMOVE = 0x0001
PT_TOUCH = 2
POINTER_FLAG_INCONTACT = 0x00000004

# The pointer goes back once the finger has been off the screen for this many polls in a row.
# Two polls: the click that Windows makes from the tap is posted before the first one, and Tk
# has handled it by the second, so a button still sees the pointer over it when it is released.
RETURN_POLL_MS = 40
RETURN_SETTLE_POLLS = 2


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", ctypes.c_uint32),
        ("pt", _POINT),
    ]


class _POINTER_INFO(ctypes.Structure):
    _fields_ = [
        ("pointerType", ctypes.c_uint32),
        ("pointerId", ctypes.c_uint32),
        ("frameId", ctypes.c_uint32),
        ("pointerFlags", ctypes.c_uint32),
        ("sourceDevice", ctypes.c_void_p),
        ("hwndTarget", ctypes.c_void_p),
        ("ptPixelLocation", _POINT),
        ("ptHimetricLocation", _POINT),
        ("ptPixelLocationRaw", _POINT),
        ("ptHimetricLocationRaw", _POINT),
        ("dwTime", ctypes.c_uint32),
        ("historyCount", ctypes.c_uint32),
        ("InputData", ctypes.c_int32),
        ("dwKeyStates", ctypes.c_uint32),
        ("PerformanceCount", ctypes.c_uint64),
        ("ButtonChangeType", ctypes.c_int),
    ]


def supported() -> bool:
    """Windows only. Elsewhere the option is saved but has no effect."""
    return sys.platform == "win32"


_USER32 = None


def _user32():
    """user32 with 64-bit handle types declared, so a handle is never cut to 32 bits."""
    global _USER32
    if _USER32 is None:
        from ctypes import wintypes

        lib = ctypes.WinDLL("user32", use_last_error=True)
        handle = ctypes.c_void_p
        message = [handle, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        lib.GetParent.argtypes, lib.GetParent.restype = [handle], handle
        lib.GetForegroundWindow.argtypes, lib.GetForegroundWindow.restype = [], handle
        lib.SetForegroundWindow.argtypes, lib.SetForegroundWindow.restype = [handle], wintypes.BOOL
        lib.GetWindowLongPtrW.argtypes = [handle, ctypes.c_int]
        lib.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        lib.SetWindowLongPtrW.argtypes = [handle, ctypes.c_int, ctypes.c_ssize_t]
        lib.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        lib.SetWindowPos.argtypes = [handle, handle, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        lib.SetWindowPos.restype = wintypes.BOOL
        lib.CallWindowProcW.argtypes = [ctypes.c_ssize_t, *message]
        lib.CallWindowProcW.restype = ctypes.c_ssize_t
        lib.DefWindowProcW.argtypes = message
        lib.DefWindowProcW.restype = ctypes.c_ssize_t
        lib.SetTimer.argtypes = [handle, ctypes.c_size_t, ctypes.c_uint, ctypes.c_void_p]
        lib.SetTimer.restype = ctypes.c_size_t
        lib.KillTimer.argtypes, lib.KillTimer.restype = [handle, ctypes.c_size_t], wintypes.BOOL
        # The physical pair is not scaled per monitor, so the position read is the position put back.
        lib.GetPhysicalCursorPos.argtypes = [ctypes.POINTER(_POINT)]
        lib.GetPhysicalCursorPos.restype = wintypes.BOOL
        lib.SetPhysicalCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        lib.SetPhysicalCursorPos.restype = wintypes.BOOL
        lib.GetPointerType.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        lib.GetPointerType.restype = wintypes.BOOL
        lib.GetPointerInfo.argtypes = [ctypes.c_uint32, ctypes.POINTER(_POINTER_INFO)]
        lib.GetPointerInfo.restype = wintypes.BOOL
        lib.SetWindowsHookExW.argtypes = [ctypes.c_int, handle, handle, wintypes.DWORD]
        lib.SetWindowsHookExW.restype = handle
        lib.UnhookWindowsHookEx.argtypes, lib.UnhookWindowsHookEx.restype = [handle], wintypes.BOOL
        lib.CallNextHookEx.argtypes = [handle, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t]
        lib.CallNextHookEx.restype = ctypes.c_ssize_t
        _USER32 = lib
    return _USER32


def top_level_handle(widget: tk.Misc) -> int | None:
    """The window handle of the top-level window that holds *widget* (Tk's own handle is its child)."""
    if not supported():
        return None
    try:
        inner = int(widget.winfo_id())
    except tk.TclError:
        return None
    if not inner:
        return None
    parent = int(_user32().GetParent(inner) or 0)
    return parent or inner


# Tk answers WM_MOUSEACTIVATE itself, so the window style alone does not stop a click from
# activating the window (measured on Windows). The window procedure is wrapped: while a window is
# in _no_activate_handles, a click or a touch answers no-activate. Every other message goes to
# Tk unchanged.
_no_activate_handles: set[int] = set()
# hwnd -> the window procedure Tk installed. One callback serves every wrapped window, and a
# window that is destroyed leaves nothing behind.
_originals: dict[int, int] = {}
_PROC = None
_PROC_ADDRESS = 0
_WATCHED = frozenset({WM_NCDESTROY, WM_MOUSEACTIVATE, WM_POINTERACTIVATE})
# The message hook that follows touches on this thread's windows, while the option is on.
_HOOK = None
_HOOK_PROC = None
_MESSAGE_OFFSET = _MSG.message.offset


class _PendingReturn:
    """One touch in progress: where the mouse pointer was, and which contacts are being followed."""

    def __init__(self, timer: int, position: tuple[int, int], pointer_id: int) -> None:
        self.timer = timer
        self.position = position
        self.pointer_ids = {pointer_id}
        self.quiet_polls = 0


_pending: _PendingReturn | None = None


def _is_touch(user32, pointer_id: int) -> bool:
    """True for a finger. A pen is left alone: its pointer was already there before it touched."""
    kind = ctypes.c_uint32(0)
    return bool(user32.GetPointerType(pointer_id, ctypes.byref(kind))) and kind.value == PT_TOUCH


def _in_contact(user32, pointer_id: int) -> bool:
    """True while the finger is on the screen. Windows forgets the contact once it has lifted."""
    info = _POINTER_INFO()
    if not user32.GetPointerInfo(pointer_id, ctypes.byref(info)):
        return False
    return bool(info.pointerFlags & POINTER_FLAG_INCONTACT)


def _cursor_position(user32) -> tuple[int, int] | None:
    point = _POINT()
    if not user32.GetPhysicalCursorPos(ctypes.byref(point)):
        return None
    return int(point.x), int(point.y)


def _move_cursor(user32, position: tuple[int, int]) -> None:
    user32.SetPhysicalCursorPos(int(position[0]), int(position[1]))


def _touch_started(user32, pointer_id: int) -> None:
    """Remember where the mouse pointer is. Windows has not moved it yet when this message arrives."""
    global _pending
    if not _is_touch(user32, pointer_id):
        return
    if _pending is not None:
        # A second finger, or a new tap before the pointer went back: keep the first position.
        _pending.pointer_ids.add(pointer_id)
        _pending.quiet_polls = 0
        return
    position = _cursor_position(user32)
    if position is None:
        return
    # A timer of the thread, not of a window: it keeps running when the tap closes its window.
    timer = int(user32.SetTimer(None, 0, RETURN_POLL_MS, None) or 0)
    if timer:
        _pending = _PendingReturn(timer, position, pointer_id)


def _finish_return(user32, *, restore: bool) -> None:
    global _pending
    pending, _pending = _pending, None
    if pending is None:
        return
    user32.KillTimer(None, pending.timer)
    if restore:
        _move_cursor(user32, pending.position)


def _return_poll(user32) -> None:
    """One timer tick: put the pointer back once every followed finger has been up for a moment."""
    pending = _pending
    if pending is None:
        return
    if any(_in_contact(user32, pointer_id) for pointer_id in pending.pointer_ids):
        pending.quiet_polls = 0
        return
    pending.quiet_polls += 1
    if pending.quiet_polls >= RETURN_SETTLE_POLLS:
        _finish_return(user32, restore=True)


def _handle(hwnd: int, msg: int) -> int | None:
    """Hive's part of a watched message. None passes the message on to Tk."""
    if msg == WM_NCDESTROY:
        _no_activate_handles.discard(hwnd)
        _originals.pop(hwnd, None)
        return None
    if hwnd not in _no_activate_handles:
        return None
    return MA_NOACTIVATE if msg == WM_MOUSEACTIVATE else PA_NOACTIVATE


def _window_proc(hwnd, msg, wparam, lparam):
    user32 = _user32()
    original = _originals.get(hwnd)
    if original is None:
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
    if msg in _WATCHED:
        try:
            answer = _handle(hwnd, msg)
        except Exception:  # noqa: BLE001 - a window procedure must not raise; the message goes on to Tk
            answer = None
        if answer is not None:
            return answer
    return user32.CallWindowProcW(original, hwnd, msg, wparam, lparam)


def _wrap_window_proc(user32, hwnd: int) -> bool:
    """Put Hive's window procedure in front of Tk's, once per window. True when it is in place."""
    global _PROC, _PROC_ADDRESS
    if hwnd in _originals:
        return True
    current = int(user32.GetWindowLongPtrW(hwnd, GWLP_WNDPROC) or 0)
    if not current:
        return False  # no original procedure to pass messages to: leave the window as Tk made it
    if _PROC is None:
        proto = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
        _PROC = proto(_window_proc)
        _PROC_ADDRESS = ctypes.cast(_PROC, ctypes.c_void_p).value or 0
    if current == _PROC_ADDRESS:
        return False  # already Hive's procedure but its original is unknown: do not make a loop
    _originals[hwnd] = current
    user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, _PROC_ADDRESS)
    return True


def _message_hook(code, wparam, lparam):
    """Sees every message this thread takes from its queue. Only a touch and Hive's own timer are read."""
    user32 = _user32()
    if code >= 0 and wparam == PM_REMOVE and lparam:
        number = ctypes.c_uint.from_address(lparam + _MESSAGE_OFFSET).value
        if number in _TOUCH_DOWN or (number == WM_TIMER and _pending is not None):
            try:
                message = _MSG.from_address(lparam)
                if number in _TOUCH_DOWN:
                    _touch_started(user32, message.wParam & 0xFFFF)
                elif not message.hwnd and message.wParam == _pending.timer:
                    _return_poll(user32)
            except Exception:  # noqa: BLE001 - a hook must not raise; the message goes on unchanged
                pass
    return user32.CallNextHookEx(None, code, wparam, lparam)


def returning_pointer() -> bool:
    """True while touches on this thread's windows are followed and the pointer is put back."""
    return _HOOK is not None


def set_pointer_return(on: bool) -> bool:
    """Start or stop putting the mouse pointer back after a touch. Call it on the window thread.

    Turning it off leaves a touch in progress alone: the pointer stays where the finger was.
    """
    global _HOOK, _HOOK_PROC
    if not supported():
        return False
    user32 = _user32()
    if not on:
        hook, _HOOK = _HOOK, None
        if hook is not None:
            user32.UnhookWindowsHookEx(hook)
        _finish_return(user32, restore=False)
        return True
    if _HOOK is not None:
        return True
    if _HOOK_PROC is None:
        proto = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t)
        _HOOK_PROC = proto(_message_hook)
    thread = ctypes.WinDLL("kernel32").GetCurrentThreadId()
    _HOOK = user32.SetWindowsHookExW(WH_GETMESSAGE, ctypes.cast(_HOOK_PROC, ctypes.c_void_p), None, thread) or None
    return _HOOK is not None


def _style(user32, hwnd: int) -> int:
    return int(user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE))


def is_no_activate(widget: tk.Misc) -> bool:
    """True when taps on the window do not activate it (False off Windows or before the window exists)."""
    hwnd = top_level_handle(widget)
    if hwnd is None:
        return False
    return bool(_style(_user32(), hwnd) & WS_EX_NOACTIVATE)


def set_no_activate(widget: tk.Misc, on: bool) -> bool:
    """Turn keep-mouse-focus on or off for the window holding *widget*. True when it was applied.

    On: a tap or a click does not make the window the active one.
    """
    hwnd = top_level_handle(widget)
    if hwnd is None:
        return False
    user32 = _user32()
    if on:
        _wrap_window_proc(user32, hwnd)
        _no_activate_handles.add(hwnd)
    else:
        _no_activate_handles.discard(hwnd)
    style = _style(user32, hwnd)
    wanted = (style | WS_EX_NOACTIVATE) if on else (style & ~WS_EX_NOACTIVATE)
    if wanted == style:
        return True
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, wanted)
    # Make the new style take effect on the window frame without moving, sizing or activating it.
    user32.SetWindowPos(
        hwnd, None, 0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )
    return is_no_activate(widget) == bool(on)


def apply(widget: tk.Misc, on: bool) -> bool:
    """Apply the setting once the window exists: no activation on a tap, and the pointer put back after a touch.

    Never raises: a window that cannot be changed keeps its style.
    """
    if not supported():
        return False
    try:
        exists = top_level_handle(widget) is not None
        applied = set_no_activate(widget, on)
        set_pointer_return(bool(on) and exists)
        return applied
    except (OSError, ValueError, AttributeError, tk.TclError):
        return False  # includes a window already destroyed by the time a delayed call runs


def foreground_handle() -> int | None:
    """The window that is active now, or None when it cannot be read."""
    if not supported():
        return None
    return int(_user32().GetForegroundWindow() or 0) or None


def set_foreground(hwnd: int | None) -> bool:
    """Make *hwnd* the active window. Windows may refuse; True only when it accepted."""
    if not hwnd or not supported():
        return False
    return bool(_user32().SetForegroundWindow(hwnd))


def is_foreground(widget: tk.Misc) -> bool:
    """True when the window holding *widget* is the active window."""
    own = top_level_handle(widget)
    return own is not None and foreground_handle() == own


def activate(widget: tk.Misc) -> bool:
    """Make the window holding *widget* the active one. True when Windows accepted it."""
    return set_foreground(top_level_handle(widget))


class TypingFocus:
    """Hand the keyboard to the main window while text is typed in it, then give it back (R19).

    begin() makes the main window active and remembers the window that was active before.
    end() gives that window back, but only while the main window is still the active
    one. If the user has already moved to another window, nothing is taken from them.
    """

    def __init__(self, window: tk.Misc) -> None:
        self._window = window
        self._previous: int | None = None
        self._active = False

    @property
    def active(self) -> bool:
        return self._active

    def begin(self) -> bool:
        if self._active:
            return True
        if not supported() or is_foreground(self._window):
            return False
        previous = foreground_handle()
        if not activate(self._window):
            return False
        self._previous = previous
        self._active = True
        return True

    def end(self) -> bool:
        if not self._active:
            return False
        previous = self._previous
        self._active = False
        self._previous = None
        if previous is None or not is_foreground(self._window):
            return False
        return set_foreground(previous)
