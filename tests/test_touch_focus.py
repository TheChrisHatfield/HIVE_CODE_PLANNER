"""Keep mouse focus on a tap (launcher-shell-style R18): the no-activate window style."""

from __future__ import annotations

import sys
import tkinter as tk

import pytest

from hive_planner.launcher import touch_focus
from hive_planner.launcher.config import LauncherConfig
from hive_planner.portable_runtime import clear_stale_tk_library_env


def test_keep_focus_is_off_by_default() -> None:
    assert LauncherConfig().touch_keep_focus is False


def test_unsupported_platform_changes_nothing(monkeypatch) -> None:
    monkeypatch.setattr(touch_focus, "supported", lambda: False)
    assert touch_focus.apply(object(), True) is False  # type: ignore[arg-type]


@pytest.mark.skipif(sys.platform != "win32", reason="the no-activate style is a Windows window style")
def test_no_activate_style_turns_on_and_off() -> None:
    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.geometry("300x200+100+100")
        root.deiconify()
        root.update()
        assert touch_focus.is_no_activate(root) is False

        assert touch_focus.apply(root, True) is True
        assert touch_focus.is_no_activate(root) is True

        assert touch_focus.apply(root, False) is True
        assert touch_focus.is_no_activate(root) is False
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="the no-activate style is a Windows window style")
def test_popup_gets_the_style_too() -> None:
    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.deiconify()
        root.update()
        dialog = tk.Toplevel(root)
        dialog.geometry("200x120+150+150")
        dialog.update()
        assert touch_focus.apply(dialog, True) is True
        assert touch_focus.is_no_activate(dialog) is True
        dialog.destroy()
    finally:
        root.destroy()


class _Focus:
    """Stand-ins for the Windows calls, so the hand-off rules can be tested on any platform."""

    def __init__(self, monkeypatch, *, foreground: int | None, accept: bool = True) -> None:
        self.foreground = foreground
        self.accept = accept
        self.calls: list[tuple[str, int | None]] = []
        monkeypatch.setattr(touch_focus, "supported", lambda: True)
        monkeypatch.setattr(touch_focus, "top_level_handle", lambda widget: 100)
        monkeypatch.setattr(touch_focus, "foreground_handle", lambda: self.foreground)
        monkeypatch.setattr(touch_focus, "is_foreground", lambda widget: self.foreground == 100)
        monkeypatch.setattr(touch_focus, "set_foreground", self._set)

    def _set(self, hwnd):
        self.calls.append(("set", hwnd))
        if not hwnd or not self.accept:
            return False
        self.foreground = hwnd
        return True


def test_typing_takes_the_keyboard_and_gives_it_back_after(monkeypatch) -> None:
    focus = _Focus(monkeypatch, foreground=555)  # the mouse is on another window
    typing = touch_focus.TypingFocus(object())

    assert typing.begin() is True
    assert typing.active is True
    assert focus.foreground == 100  # Hive is active while typing

    assert typing.end() is True
    assert typing.active is False
    assert focus.calls[-1] == ("set", 555)  # the previous window gets the keyboard back


def test_begin_twice_remembers_the_first_window(monkeypatch) -> None:
    focus = _Focus(monkeypatch, foreground=555)
    typing = touch_focus.TypingFocus(object())
    typing.begin()
    typing.begin()
    typing.end()
    assert focus.calls[-1] == ("set", 555)


def test_end_does_not_take_focus_from_a_window_the_user_moved_to(monkeypatch) -> None:
    focus = _Focus(monkeypatch, foreground=555)
    typing = touch_focus.TypingFocus(object())
    typing.begin()
    focus.foreground = 777  # the user has clicked another window meanwhile
    assert typing.end() is False
    assert focus.foreground == 777
    assert ("set", 555) not in focus.calls


def test_nothing_happens_when_hive_is_already_active(monkeypatch) -> None:
    focus = _Focus(monkeypatch, foreground=100)
    typing = touch_focus.TypingFocus(object())
    assert typing.begin() is False
    assert typing.active is False
    assert typing.end() is False
    assert focus.calls == []


def test_a_refused_activation_leaves_the_keyboard_where_it_was(monkeypatch) -> None:
    focus = _Focus(monkeypatch, foreground=555, accept=False)
    typing = touch_focus.TypingFocus(object())
    assert typing.begin() is False
    assert typing.active is False
    assert focus.foreground == 555


@pytest.mark.skipif(sys.platform != "win32", reason="window messages are Windows only")
def test_a_click_is_answered_no_activate_only_while_the_option_is_on() -> None:
    """The mouse-activation message gets MA_NOACTIVATE while the option is on (R18), and Tk's normal answer after."""
    import ctypes

    user32 = ctypes.WinDLL("user32")
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.geometry("300x200+100+100")
        root.deiconify()
        root.update()
        hwnd = touch_focus.top_level_handle(root)
        # lParam: the hit-test code (HTCLIENT = 1) in the low word, and the mouse message (WM_LBUTTONDOWN) in the high word.
        lparam = 1 | (0x0201 << 16)

        def answer() -> int:
            return int(user32.SendMessageW(hwnd, touch_focus.WM_MOUSEACTIVATE, hwnd, lparam))

        touch_focus.apply(root, True)
        assert answer() == touch_focus.MA_NOACTIVATE
        touch_focus.apply(root, False)
        assert answer() != touch_focus.MA_NOACTIVATE
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="window messages are Windows only")
def test_a_touch_is_answered_no_activate_only_while_the_option_is_on() -> None:
    """Touch input sends WM_POINTERACTIVATE: it gets PA_NOACTIVATE while the option is on."""
    import ctypes

    user32 = ctypes.WinDLL("user32")
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.geometry("300x200+100+100")
        root.deiconify()
        root.update()
        hwnd = touch_focus.top_level_handle(root)

        def answer() -> int:
            return int(user32.SendMessageW(hwnd, touch_focus.WM_POINTERACTIVATE, hwnd, 0))

        touch_focus.apply(root, True)
        assert answer() == touch_focus.PA_NOACTIVATE
        touch_focus.apply(root, False)
        assert answer() != touch_focus.PA_NOACTIVATE
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="window messages are Windows only")
def test_a_destroyed_window_is_forgotten_by_the_no_activate_set() -> None:
    """A handle Windows reuses must not inherit the no-activate answer of the window before it."""
    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.geometry("200x120+100+100")
        root.deiconify()
        root.update()
        hwnd = touch_focus.top_level_handle(root)
        touch_focus.apply(root, True)
        assert hwnd in touch_focus._no_activate_handles
    finally:
        root.destroy()
    assert hwnd not in touch_focus._no_activate_handles


# --- The mouse pointer goes back after a touch (R18) ---------------------------------------------


@pytest.fixture(autouse=True)
def _no_hook_left_behind():
    """No test leaves the message hook or a touch in progress behind for the next one."""
    yield
    touch_focus.set_pointer_return(False)


class _Touch:
    """Stands in for the Windows touch queries, so a test needs no touch screen."""

    def __init__(self, monkeypatch, *, cursor=(640, 170), finger=True) -> None:
        self.cursor = cursor
        self.down = True
        self.moved: list[tuple[int, int]] = []
        monkeypatch.setattr(touch_focus, "_is_touch", lambda _u, _pid: finger)
        monkeypatch.setattr(touch_focus, "_in_contact", lambda _u, _pid: self.down)
        monkeypatch.setattr(touch_focus, "_cursor_position", lambda _u: self.cursor)
        monkeypatch.setattr(touch_focus, "_move_cursor", lambda _u, position: self.moved.append(position))


def _pump(root: tk.Tk, seconds: float) -> None:
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.01)


def _touch_down_message(root: tk.Tk, pointer_id: int = 7) -> None:
    """Hand the hook a touch-down message, as Windows does when the window thread takes one from its queue.

    Windows refuses to post a pointer message, so the message cannot be put in the queue itself.
    """
    import ctypes

    message = touch_focus._MSG(hwnd=int(root.winfo_id()), message=touch_focus.WM_POINTERDOWN, wParam=pointer_id)
    touch_focus._message_hook(0, touch_focus.PM_REMOVE, ctypes.addressof(message))


@pytest.mark.skipif(sys.platform != "win32", reason="the message hook is a Windows hook")
def test_the_pointer_goes_back_once_the_finger_has_lifted(monkeypatch) -> None:
    touch = _Touch(monkeypatch)
    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.geometry("300x200+100+100")
        root.deiconify()
        root.update()
        assert touch_focus.apply(root, True) is True
        assert touch_focus.returning_pointer() is True

        _touch_down_message(root)
        touch.cursor = (250, 230)  # Windows moves the pointer to the finger after the touch starts
        _pump(root, 0.3)
        assert touch.moved == []  # the finger is still down: a drag is not cut short

        touch.down = False
        _pump(root, 0.4)
        assert touch.moved == [(640, 170)]
        assert touch_focus._pending is None

        # Off: the hook is removed, so Windows hands it no more messages.
        assert touch_focus.apply(root, False) is True
        assert touch_focus.returning_pointer() is False
    finally:
        root.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="the pointer calls are Windows calls")
def test_turning_the_option_off_leaves_a_touch_in_progress_alone(monkeypatch) -> None:
    touch = _Touch(monkeypatch)
    user32 = touch_focus._user32()
    touch_focus._touch_started(user32, 7)
    assert touch_focus._pending is not None

    touch_focus.set_pointer_return(False)
    assert touch_focus._pending is None
    assert touch.moved == []


@pytest.mark.skipif(sys.platform != "win32", reason="the pointer calls are Windows calls")
def test_a_second_finger_keeps_the_position_of_the_first(monkeypatch) -> None:
    touch = _Touch(monkeypatch)
    user32 = touch_focus._user32()
    touch_focus._touch_started(user32, 7)
    touch.cursor = (250, 230)  # where the first finger put the pointer
    touch_focus._touch_started(user32, 8)
    assert touch_focus._pending.position == (640, 170)
    assert touch_focus._pending.pointer_ids == {7, 8}

    touch.down = False
    for _ in range(touch_focus.RETURN_SETTLE_POLLS):
        touch_focus._return_poll(user32)
    assert touch.moved == [(640, 170)]


@pytest.mark.skipif(sys.platform != "win32", reason="the pointer calls are Windows calls")
def test_a_finger_that_comes_back_down_restarts_the_wait(monkeypatch) -> None:
    touch = _Touch(monkeypatch)
    user32 = touch_focus._user32()
    touch_focus._touch_started(user32, 7)
    touch.down = False
    touch_focus._return_poll(user32)
    touch.down = True  # a double tap: the second tap lands before the pointer went back
    touch_focus._return_poll(user32)
    touch.down = False
    touch_focus._return_poll(user32)
    assert touch.moved == []
    touch_focus._return_poll(user32)
    assert touch.moved == [(640, 170)]


@pytest.mark.skipif(sys.platform != "win32", reason="the pointer calls are Windows calls")
def test_a_pen_is_not_followed(monkeypatch) -> None:
    _Touch(monkeypatch, finger=False)
    touch_focus._touch_started(touch_focus._user32(), 7)
    assert touch_focus._pending is None


def test_pointer_return_does_nothing_off_windows(monkeypatch) -> None:
    monkeypatch.setattr(touch_focus, "supported", lambda: False)
    assert touch_focus.set_pointer_return(True) is False
    assert touch_focus.returning_pointer() is False


@pytest.mark.skipif(sys.platform != "win32", reason="the pointer calls are Windows calls")
@pytest.mark.parametrize("number", [touch_focus.WM_POINTERDOWN, touch_focus.WM_NCPOINTERDOWN])
def test_a_touch_inside_a_window_or_on_its_title_bar_is_followed(monkeypatch, number) -> None:
    import ctypes

    _Touch(monkeypatch)
    message = touch_focus._MSG(hwnd=1, message=number, wParam=7)
    touch_focus._message_hook(0, touch_focus.PM_REMOVE, ctypes.addressof(message))
    assert touch_focus._pending is not None
    assert touch_focus._pending.pointer_ids == {7}
    assert touch_focus._pending.position == (640, 170)


@pytest.mark.skipif(sys.platform != "win32", reason="the pointer calls are Windows calls")
def test_a_mouse_press_is_not_followed(monkeypatch) -> None:
    import ctypes

    _Touch(monkeypatch)
    message = touch_focus._MSG(hwnd=1, message=0x0201, wParam=1)  # WM_LBUTTONDOWN
    touch_focus._message_hook(0, touch_focus.PM_REMOVE, ctypes.addressof(message))
    assert touch_focus._pending is None


@pytest.mark.skipif(sys.platform != "win32", reason="the pointer calls are Windows calls")
def test_a_message_that_is_only_looked_at_is_not_counted(monkeypatch) -> None:
    """A peek that leaves the message in the queue is followed by a second, real read of it."""
    import ctypes

    _Touch(monkeypatch)
    message = touch_focus._MSG(hwnd=1, message=touch_focus.WM_POINTERDOWN, wParam=7)
    touch_focus._message_hook(0, 0, ctypes.addressof(message))  # PM_NOREMOVE
    assert touch_focus._pending is None
