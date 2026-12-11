"""Launcher wiring of the shell rules: side panel and window memory (launcher-shell-style R8, R10)."""

from __future__ import annotations

import random
import tkinter as tk
from types import SimpleNamespace

import pytest

from hive_planner.launcher import shell_layout, theme, window_still
from hive_planner.launcher.shell_layout import SidePanelRule, WindowState
from hive_planner.lavd_resize import ResizeScheduler

BREAKPOINT = 1058


@pytest.fixture(scope="module")
def tk_root():
    from hive_planner.portable_runtime import clear_stale_tk_library_env

    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.attributes("-alpha", 0)
    except tk.TclError:
        pass
    root.geometry("320x240")
    theme.apply_ttk_style(root)
    yield root
    root.destroy()


@pytest.fixture()
def shell(monkeypatch, tk_root):
    """A launcher object with only the shell parts: the voice host, the content panel, and the rule."""
    from hive_planner.launcher import app as appmod

    monkeypatch.setattr(appmod.HivePlannerApp, "_arm_resize_pump", lambda self: None)
    button = {"down": False}
    monkeypatch.setattr(appmod.HivePlannerApp, "_mouse_button_down", staticmethod(lambda: button["down"]))
    monkeypatch.setattr(appmod.sys, "platform", "win32")
    monkeypatch.setattr(
        appmod.window_still, "grab_ppm", lambda x, y, w, h: window_still.bgrx_to_ppm(bytes(4 * 4 * 4), 4, 4)
    )
    root = tk_root
    root.geometry("320x240")
    host = theme.panel(root, fill=theme.COLORS["card"])
    voice = tk.Frame(host, width=60)
    container = theme.panel(root)
    app = appmod.HivePlannerApp.__new__(appmod.HivePlannerApp)
    try:
        app.root = root
        app._resize_scheduler = ResizeScheduler(rng=random.Random(0))
        app._resize_slots = {}
        app._resize_pump_job = None
        app._resize_in_chunk = False
        app._resize_hitch_clock = lambda: 0.0
        app._resize_clock = lambda: 1000.0
        app._drag_reset()
        voice.pack(fill="both", expand=True)
        host.pack(side="right", fill="y", padx=(0, 8), pady=8)
        container.pack(fill="both", expand=True, padx=8, pady=8)
        app.voice_panel = voice
        app._voice_host = host
        app.container = container
        app._side_rule = SidePanelRule(BREAKPOINT)
        root.update()
        yield SimpleNamespace(app=app, root=root, host=host, voice=voice, container=container, button=button)
    finally:
        app._drag_cancel_release()
        app._still_drop_cover(app._still_restore())
        host.destroy()
        container.destroy()
        root.update()


def _shown(s) -> bool:
    return s.host.winfo_manager() == "pack"


# ----------------------------------------------------------------- side panel (R8)


def test_a_narrow_window_hides_the_voice_panel_and_a_wide_one_brings_it_back_in_place(shell) -> None:
    s = shell
    before = [(widget, widget.pack_info()) for widget in s.root.pack_slaves()]
    assert [widget for widget, _info in before] == [s.host, s.container]

    s.app._apply_side_panel(BREAKPOINT - 1)

    assert s.root.pack_slaves() == [s.container]

    s.app._apply_side_panel(BREAKPOINT)

    # Packed before the content again, so it keeps the right edge and its full height.
    assert [(widget, widget.pack_info()) for widget in s.root.pack_slaves()] == before


def test_applying_the_same_width_twice_changes_nothing(shell) -> None:
    s = shell
    s.app._apply_side_panel(900)
    s.app._apply_side_panel(900)
    assert not _shown(s)

    s.app._apply_side_panel(1200)
    s.app._apply_side_panel(1200)
    assert s.root.pack_slaves() == [s.host, s.container]


def test_a_live_call_keeps_the_panel_in_a_narrow_window(shell) -> None:
    s = shell
    s.voice._listening = True

    s.app._apply_side_panel(900)

    assert _shown(s)

    s.voice._listening = False
    s.app._apply_side_panel(901)

    assert not _shown(s)


def test_a_call_that_is_still_connecting_counts_as_live(shell) -> None:
    s = shell
    s.app.voice_controller = SimpleNamespace(mic_connecting=True)

    s.app._apply_side_panel(900)

    assert _shown(s)


def test_the_header_button_hides_and_shows_the_panel_by_hand(shell, monkeypatch) -> None:
    s = shell
    # The window in this test is 320 px wide; make that count as wide.
    s.app._side_rule = SidePanelRule(300)
    s.app._apply_side_panel()
    assert _shown(s)

    s.app._toggle_side_panel()
    assert not _shown(s)

    s.app._apply_side_panel(400)  # same side of the breakpoint: the choice holds
    assert not _shown(s)

    s.app._toggle_side_panel()
    assert _shown(s)


def test_crossing_the_breakpoint_ends_a_choice_made_by_hand(shell) -> None:
    s = shell
    s.app._apply_side_panel(1200)
    s.app._side_rule.toggle(shown_now=True)
    s.app._apply_side_panel(1200)
    assert not _shown(s)

    s.app._apply_side_panel(900)
    s.app._apply_side_panel(1200)

    assert _shown(s)


def test_a_window_size_event_applies_the_rule(shell) -> None:
    s = shell

    s.app._on_root_configure(SimpleNamespace(widget=s.root, width=900, height=600))

    assert not _shown(s)

    s.app._on_root_configure(SimpleNamespace(widget=s.root, width=1200, height=600))

    assert _shown(s)


def test_a_size_event_from_a_child_widget_is_ignored(shell) -> None:
    s = shell

    s.app._on_root_configure(SimpleNamespace(widget=s.container, width=900, height=600))

    assert _shown(s)


def test_a_launcher_without_the_shell_parts_ignores_the_rule(shell) -> None:
    s = shell
    s.app._side_rule = None

    s.app._apply_side_panel(900)
    s.app._toggle_side_panel()

    assert _shown(s)


# ----------------------------------------------------------------- with a still drag (R8, lavd R7)


def test_a_still_drag_takes_the_rounded_host_not_the_panel_inside_it(shell) -> None:
    s = shell
    s.button["down"] = True

    s.app._on_root_configure()

    assert s.app._drag_mode == "still"
    assert s.root.pack_slaves() == []
    assert s.voice.winfo_manager() == "pack"  # still inside its host


def test_the_rule_waits_for_the_release_of_a_still_drag(shell) -> None:
    s = shell
    s.app._side_rule = SidePanelRule(300)  # the 320 px test window is wide
    s.app._apply_side_panel(200)
    assert s.root.pack_slaves() == [s.container]
    s.button["down"] = True
    s.app._on_root_configure()
    assert s.app._drag_mode == "still"

    s.app._apply_side_panel(400)  # a step of the drag: the layout is held

    assert s.root.pack_slaves() == []

    s.button["down"] = False
    s.app._drag_release()

    assert s.root.pack_slaves() == [s.host, s.container]
    assert s.root.place_slaves() == []


def test_a_still_drag_that_crosses_and_comes_back_keeps_a_choice_made_by_hand(shell) -> None:
    s = shell
    s.app._side_rule = SidePanelRule(300)  # the 320 px test window is wide
    s.app._apply_side_panel()
    s.app._toggle_side_panel()  # hidden by hand in a wide window
    assert s.root.pack_slaves() == [s.container]
    s.button["down"] = True
    s.app._on_root_configure()
    assert s.app._drag_mode == "still"

    s.app._apply_side_panel(200)  # steps of the drag: only where it ends counts
    s.app._apply_side_panel(400)
    s.button["down"] = False
    s.app._drag_release()

    assert s.app._side_rule.choice is False
    assert s.root.pack_slaves() == [s.container]


def test_a_still_drag_that_ends_narrow_hides_the_panel_at_the_release(shell) -> None:
    s = shell
    assert _shown(s)
    s.button["down"] = True
    s.app._on_root_configure()

    s.button["down"] = False
    s.app._drag_release()  # the real window is 320 px wide: under the 1058 px breakpoint

    assert s.root.pack_slaves() == [s.container]


# ----------------------------------------------------------------- window memory (R10)


class _Window:
    """Stands in for the root window: a state and a geometry string."""

    def __init__(self, state: str, geometry: str) -> None:
        self._state = state
        self._geometry = geometry
        self.asked: list[str] = []

    def state(self, new: str | None = None) -> str:
        if new is not None:
            self._state = new
        return self._state

    def geometry(self, new: str | None = None) -> str:
        if new is not None:
            self._geometry = new
            self.asked.append(new)
        return self._geometry


@pytest.fixture()
def memory(monkeypatch, tmp_path):
    from hive_planner.launcher import app as appmod

    cfg_dir = tmp_path / "cfg"
    monkeypatch.setattr("hive_planner.launcher.config.default_config_dir", lambda: cfg_dir)
    monkeypatch.setattr(appmod, "list_monitors", lambda: [(0, 0, 1920, 1080)])
    app = appmod.HivePlannerApp.__new__(appmod.HivePlannerApp)
    return SimpleNamespace(app=app, path=cfg_dir / shell_layout.WINDOW_STATE_FILE)


def test_closing_a_normal_window_saves_its_size_and_place(memory) -> None:
    m = memory
    m.app.root = _Window("normal", "1300x720+30+40")

    m.app._save_window_state()

    assert shell_layout.read_window_state(m.path) == WindowState(1300, 720, 30, 40)


def test_closing_a_maximized_window_saves_the_size_it_had_before(memory) -> None:
    m = memory
    m.app.root = _Window("normal", "1300x720+30+40")
    m.app._note_window_normal()
    m.app.root = _Window("zoomed", "1920x1040+-8+-8")
    m.app._note_window_normal()  # a maximized size is not remembered as the normal one

    m.app._save_window_state()

    assert shell_layout.read_window_state(m.path) == WindowState(1300, 720, 30, 40, maximized=True)


def test_closing_a_minimized_window_keeps_what_was_saved_before(memory) -> None:
    m = memory
    shell_layout.write_window_state(m.path, WindowState(1000, 700, 5, 6))
    m.app.root = _Window("iconic", "1300x720+-32000+-32000")

    m.app._save_window_state()

    assert shell_layout.read_window_state(m.path) == WindowState(1000, 700, 5, 6)


def test_start_uses_the_saved_place_and_maximizes_when_it_was_maximized(memory) -> None:
    m = memory
    shell_layout.write_window_state(m.path, WindowState(1300, 720, 30, 40, maximized=True))
    window = _Window("normal", "1x1+0+0")
    m.app.root = window

    m.app._restore_window_state((808, 580), (1198, 680))

    assert window.asked == ["1300x720+30+40"]
    assert window.state() == "zoomed"
    # Un-maximizing and closing later still saves the remembered normal size.
    assert m.app._window_normal == WindowState(1300, 720, 30, 40, maximized=True)


def test_start_with_nothing_saved_uses_the_default_size(memory) -> None:
    m = memory
    window = _Window("normal", "1x1+0+0")
    m.app.root = window

    m.app._restore_window_state((808, 580), (1198, 680))

    assert window.asked == ["1198x680"]
    assert window.state() == "normal"


def test_start_with_a_saved_place_off_every_monitor_uses_the_default_size(memory) -> None:
    m = memory
    shell_layout.write_window_state(m.path, WindowState(1300, 720, 5000, 40))
    window = _Window("normal", "1x1+0+0")
    m.app.root = window

    m.app._restore_window_state((808, 580), (1198, 680))

    assert window.asked == ["1198x680"]


def test_a_damaged_state_file_does_not_stop_the_start(memory) -> None:
    m = memory
    m.path.parent.mkdir(parents=True)
    m.path.write_text("{ not json", encoding="utf-8")
    window = _Window("normal", "1x1+0+0")
    m.app.root = window

    m.app._restore_window_state((808, 580), (1198, 680))

    assert window.asked == ["1198x680"]


def test_a_state_file_that_cannot_be_written_does_not_stop_the_close(memory, monkeypatch) -> None:
    m = memory
    m.app.root = _Window("normal", "1300x720+30+40")

    def refuse(path, state):
        raise PermissionError("read only")

    monkeypatch.setattr(shell_layout, "write_window_state", refuse)

    m.app._save_window_state()  # no exception

    assert not m.path.exists()


# ----------------------------------------------------------------- touch setting (R11, R12)


@pytest.fixture()
def settings(monkeypatch, tmp_path, tk_root):
    """A launcher object with a config folder of its own and a dashboard that records its rebuilds."""
    from hive_planner.launcher import app as appmod
    from hive_planner.launcher import config as configmod

    cfg_dir = tmp_path / "cfg"
    monkeypatch.setattr("hive_planner.launcher.config.default_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("hive_planner.runtime_paths.default_config_dir", lambda: cfg_dir)
    saved = configmod.LauncherConfig(onboarding_complete=True, cursor_executable="saved.exe")
    configmod.save_config(saved)
    app = appmod.HivePlannerApp.__new__(appmod.HivePlannerApp)
    app.root = tk_root
    app.config = configmod.load_config()
    app.notebook = object()
    app.cfg_touch_choice = tk.StringVar(master=tk_root, value="off")
    app.cfg_touch_keep_focus = tk.BooleanVar(master=tk_root, value=False)
    app.cfg_cursor = tk.StringVar(master=tk_root, value="saved.exe")
    rebuilds: list[bool] = []

    def show_dashboard() -> None:
        # The real rebuild makes new Settings variables from the config in memory.
        rebuilds.append(bool(app._keep_config_on_show))
        app._keep_config_on_show = False
        app.cfg_cursor = tk.StringVar(master=tk_root, value=app.config.cursor_executable)

    app._show_dashboard = show_dashboard
    logged: list[str] = []
    app._queue_home_log = logged.append
    yield SimpleNamespace(app=app, rebuilds=rebuilds, logged=logged, configmod=configmod, root=tk_root)
    theme.set_touch_mode(tk_root, False)


def test_touch_mode_is_a_config_field_with_no_choice_saved_by_default(settings) -> None:
    """R15: None means no choice is saved, so a touch screen decides."""
    s = settings

    assert s.configmod.LauncherConfig().touch_mode is None
    assert s.configmod.load_config().touch_mode is None


@pytest.mark.parametrize(("stored", "expected"), [(True, True), (False, False), ("on", True), (None, None)])
def test_touch_mode_is_read_from_the_config_file(settings, stored, expected) -> None:
    import json

    s = settings
    path = s.configmod.config_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    data["touch_mode"] = stored
    path.write_text(json.dumps(data), encoding="utf-8")

    assert s.configmod.load_config().touch_mode is expected


def test_the_check_box_saves_the_setting_and_applies_it_at_once(settings) -> None:
    s = settings
    s.app.cfg_touch_choice.set("on")

    s.app._on_touch_choice()
    s.root.update()  # the rebuild runs when the callback has returned (R17)

    assert s.configmod.load_config().touch_mode is True
    assert theme.touch_mode() is True
    assert s.rebuilds == [True]  # one rebuild, from the config in memory

    s.app.cfg_touch_choice.set("off")
    s.app._on_touch_choice()
    s.root.update()  # the rebuild runs when the callback has returned (R17)

    assert s.configmod.load_config().touch_mode is False
    assert theme.touch_mode() is False
    assert s.rebuilds == [True, True]


def test_automatic_saves_no_value_so_the_touch_screen_decides_again(settings, monkeypatch) -> None:
    """R17: Automatic stores None. A later Off or On can be undone by choosing Automatic again."""
    s = settings
    s.app.cfg_touch_choice.set("on")
    s.app._on_touch_choice()
    s.root.update()  # the rebuild runs when the callback has returned (R17)
    assert s.configmod.load_config().touch_mode is True

    monkeypatch.setattr(s.configmod, "touch_screen_present", lambda: False)
    s.app.cfg_touch_choice.set("auto")
    s.app._on_touch_choice()
    s.root.update()  # the rebuild runs when the callback has returned (R17)

    assert s.configmod.load_config().touch_mode is None
    assert theme.touch_mode() is False  # no touch screen reported: the mouse sizes
    monkeypatch.setattr(s.configmod, "touch_screen_present", lambda: True)
    assert s.configmod.touch_mode_on(s.app.config) is True


def test_the_settings_rebuild_waits_for_the_callback_to_return(settings) -> None:
    """The radio button that asked for the change is destroyed by the rebuild; it must not be during its command."""
    s = settings
    s.app.cfg_touch_choice.set("on")

    s.app._on_touch_choice()
    assert s.rebuilds == []  # queued, not run inside the callback
    s.root.update()
    assert s.rebuilds == [True]


def test_on_works_whatever_windows_reports(settings, monkeypatch) -> None:
    """R17: On is not tied to the touch screen check, so a Miracast or remote touch screen still gets the sizes."""
    s = settings
    monkeypatch.setattr(s.configmod, "touch_screen_present", lambda: False)
    s.app.cfg_touch_choice.set("on")

    s.app._on_touch_choice()
    s.root.update()  # the rebuild runs when the callback has returned (R17)

    assert s.configmod.load_config().touch_mode is True
    assert theme.touch_mode() is True


def test_keep_mouse_focus_is_saved_and_applied_at_once(settings, monkeypatch) -> None:
    """R18: the Display checkbox saves its own setting and applies the no-activate style to the main window."""
    from hive_planner.launcher import touch_focus

    s = settings
    applied: list[tuple[object, bool]] = []
    monkeypatch.setattr(touch_focus, "apply", lambda widget, on: applied.append((widget, on)) or True)
    s.app.config.cursor_executable = "changed-in-memory.exe"
    s.app.cfg_touch_keep_focus.set(True)

    s.app._on_keep_focus_toggle()

    stored = s.configmod.load_config()
    assert stored.touch_keep_focus is True
    assert stored.cursor_executable == "saved.exe"  # only this setting was written
    assert applied[-1] == (s.root, True)

    s.app.cfg_touch_keep_focus.set(False)
    s.app._on_keep_focus_toggle()
    assert s.configmod.load_config().touch_keep_focus is False
    assert applied[-1] == (s.root, False)


def test_the_check_box_saves_only_the_touch_setting(settings) -> None:
    s = settings
    s.app.config.cursor_executable = "changed-in-memory.exe"
    s.app.cfg_touch_choice.set("on")

    s.app._on_touch_choice()
    s.root.update()  # the rebuild runs when the callback has returned (R17)

    stored = s.configmod.load_config()
    assert stored.touch_mode is True
    assert stored.cursor_executable == "saved.exe"


def test_text_typed_into_settings_and_not_saved_survives_the_rebuild(settings) -> None:
    s = settings
    s.app.cfg_cursor.set("typed-not-saved.exe")
    before = s.app.cfg_cursor
    s.app.cfg_touch_choice.set("on")

    s.app._on_touch_choice()
    s.root.update()  # the rebuild runs when the callback has returned (R17)

    assert s.app.cfg_cursor is not before  # the dashboard was rebuilt
    assert s.app.cfg_cursor.get() == "typed-not-saved.exe"


def test_applying_the_mode_already_in_force_does_not_rebuild(settings) -> None:
    s = settings
    # The mode in force is the one the config gives: a saved choice, or the touch screen (R15).
    theme.set_touch_mode(s.root, s.configmod.touch_mode_on(s.app.config))

    s.app._apply_touch_mode()

    assert s.rebuilds == []


def test_no_dashboard_means_no_rebuild(settings) -> None:
    s = settings
    s.app.notebook = None
    s.app.config.touch_mode = True

    s.app._apply_touch_mode()

    assert theme.touch_mode() is True
    assert s.rebuilds == []


def test_a_save_that_fails_still_applies_the_mode_and_says_so(settings, monkeypatch) -> None:
    from hive_planner.launcher import app as appmod

    s = settings

    def refuse(_config) -> None:
        raise PermissionError("read only")

    monkeypatch.setattr(appmod, "save_config", refuse)
    s.app.cfg_touch_choice.set("on")

    s.app._on_touch_choice()
    s.root.update()  # the rebuild runs when the callback has returned (R17)

    assert theme.touch_mode() is True
    assert s.rebuilds == [True]
    assert len(s.logged) == 1 and "read only" in s.logged[0]


def test_the_saved_mode_is_in_force_before_the_first_widget_is_made() -> None:
    import inspect

    from hive_planner.launcher import app as appmod

    source = inspect.getsource(appmod.HivePlannerApp.__init__)

    assert source.index("self.config = load_config()") < source.index("set_touch_mode(root,")
    assert source.index("set_touch_mode(root,") < source.index("panel(root")


def test_the_projects_sash_and_the_display_card_follow_the_setting() -> None:
    import inspect

    from hive_planner.launcher import app as appmod

    projects = inspect.getsource(appmod.HivePlannerApp._build_projects_tab)
    settings_tab = inspect.getsource(appmod.HivePlannerApp._build_settings_tab)
    display_page = inspect.getsource(appmod.HivePlannerApp._build_display_settings)

    assert "split.configure(sashwidth=shell_metrics().sash)" in projects
    assert "self._build_display_settings(" in settings_tab
    assert "command=self._on_touch_choice" in display_page


def test_typing_hooks_begin_only_for_a_text_box_in_the_main_window(settings) -> None:
    import tkinter as tk
    from types import SimpleNamespace

    s = settings

    class _Typing:
        active = False

        def __init__(self):
            self.began = 0
            self.ended = 0

        def begin(self):
            self.began += 1
            return True

        def end(self):
            self.ended += 1
            return True

    typing = _Typing()
    s.app._typing = typing
    s.app.config.touch_keep_focus = True
    main_entry = tk.Entry(s.root)
    dialog = tk.Toplevel(s.root)
    dialog_entry = tk.Entry(dialog)

    s.app._on_text_tap(SimpleNamespace(widget=main_entry))
    s.app._on_text_tap(SimpleNamespace(widget=dialog_entry))
    assert typing.began == 1  # the dialog's own text box is left alone

    s.app.config.touch_keep_focus = False
    s.app._on_text_tap(SimpleNamespace(widget=main_entry))
    assert typing.began == 1  # option off: nothing

    dialog.destroy()


def test_a_tap_outside_the_text_boxes_ends_typing(settings) -> None:
    import tkinter as tk
    from types import SimpleNamespace

    s = settings

    class _Typing:
        active = True
        ended = 0

        def end(self):
            self.ended += 1
            return True

    typing = _Typing()
    s.app._typing = typing
    entry = tk.Entry(s.root)
    button = tk.Button(s.root)

    s.app._on_tap_elsewhere(SimpleNamespace(widget=entry))
    assert typing.ended == 0  # still typing in a text box

    s.app._on_tap_elsewhere(SimpleNamespace(widget=button))
    assert typing.ended == 1
