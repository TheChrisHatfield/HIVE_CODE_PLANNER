"""launcher-shell-style R15 (touch screen decides when no choice is saved) and R16 (voice panel width)."""

from __future__ import annotations

import tkinter as tk
from types import SimpleNamespace

import pytest

from hive_planner.launcher import config as launcher_config
from hive_planner.launcher import shell_layout
from hive_planner.launcher.voice_panel import PANEL_MAX_WIDTH, PANEL_WIDTH, VoicePanel


# --- R15 ----------------------------------------------------------------


def test_no_saved_choice_follows_a_touch_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher_config, "touch_screen_present", lambda: True)
    assert launcher_config.touch_mode_on(SimpleNamespace(touch_mode=None)) is True
    monkeypatch.setattr(launcher_config, "touch_screen_present", lambda: False)
    assert launcher_config.touch_mode_on(SimpleNamespace(touch_mode=None)) is False


def test_a_saved_choice_wins_over_the_touch_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher_config, "touch_screen_present", lambda: True)
    assert launcher_config.touch_mode_on(SimpleNamespace(touch_mode=False)) is False
    monkeypatch.setattr(launcher_config, "touch_screen_present", lambda: False)
    assert launcher_config.touch_mode_on(SimpleNamespace(touch_mode=True)) is True


def test_unsaved_touch_mode_reads_as_no_choice() -> None:
    assert launcher_config._read_config_bool(None, default=None) is None
    assert launcher_config._read_config_bool(False, default=None) is False


def test_voice_width_reads_only_whole_pixel_counts() -> None:
    assert launcher_config._read_voice_width(None) == 0
    assert launcher_config._read_voice_width(True) == 0
    assert launcher_config._read_voice_width("300") == 0
    assert launcher_config._read_voice_width(-5) == 0
    assert launcher_config._read_voice_width(300) == 300
    assert launcher_config._read_voice_width(50000) == 0


# --- R16 ----------------------------------------------------------------


@pytest.fixture()
def root():
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("no display for Tk")
    r.withdraw()
    yield r
    r.destroy()


def _greeting_wrap(panel: VoicePanel) -> int:
    return int(panel._greeting.cget("wraplength"))


def test_panel_width_is_clamped_between_the_default_and_the_maximum(root) -> None:
    panel = VoicePanel(root)
    assert panel.panel_width() == PANEL_WIDTH
    assert panel.set_panel_width(10) == PANEL_WIDTH
    assert panel.set_panel_width(10_000) == PANEL_MAX_WIDTH
    assert panel.set_panel_width(360) == 360
    assert panel.panel_width() == 360


def test_panel_width_moves_the_drawn_size_and_the_greeting_wrap(root) -> None:
    panel = VoicePanel(root)
    panel.set_panel_width(360)
    panel.update_idletasks()
    assert int(panel.cget("width")) == 360
    assert _greeting_wrap(panel) == 360 - 40
    panel.set_panel_width(PANEL_WIDTH)
    assert _greeting_wrap(panel) == PANEL_WIDTH - 40


def test_default_panel_is_unchanged(root) -> None:
    panel = VoicePanel(root)
    assert int(panel.cget("width")) == PANEL_WIDTH
    assert _greeting_wrap(panel) == PANEL_WIDTH - 40


# --- R16: the grip drives the real handlers ---------------------------------


def _grip_app(monkeypatch, root, saved: list) -> object:
    from hive_planner.launcher import app as appmod
    from hive_planner.launcher import config as configmod

    app = appmod.HivePlannerApp.__new__(appmod.HivePlannerApp)
    app.root = root
    app.config = configmod.LauncherConfig()
    app.voice_panel = VoicePanel(root)
    app._queue_home_log = lambda text: saved.append(("log", text))
    monkeypatch.setattr(appmod, "load_config", lambda: configmod.LauncherConfig())
    monkeypatch.setattr(appmod, "save_config", lambda cfg: saved.append(("save", cfg.voice_panel_width)))
    return app


def _event(x_root: int):
    return SimpleNamespace(x_root=x_root)


def test_dragging_the_grip_left_widens_the_panel_and_release_saves_it(root, monkeypatch) -> None:
    saved: list = []
    app = _grip_app(monkeypatch, root, saved)
    root.deiconify()
    root.geometry("1400x700")
    root.update()
    app._voice_grip_press(_event(500))
    app._voice_grip_drag(_event(440))  # 60 px to the left
    assert app.voice_panel.panel_width() == PANEL_WIDTH + 60
    app._voice_grip_release(_event(440))
    assert saved == [("save", PANEL_WIDTH + 60)]
    assert app.config.voice_panel_width == PANEL_WIDTH + 60


def test_the_panel_never_takes_the_content_minimum_away(root, monkeypatch) -> None:
    from hive_planner.launcher.theme import metrics as shell_metrics

    saved: list = []
    app = _grip_app(monkeypatch, root, saved)
    root.deiconify()
    root.geometry("1200x700")  # wide enough for the panel beside the content minimum (R8, R9)
    root.update()
    app._voice_grip_press(_event(900))
    app._voice_grip_drag(_event(-5000))  # dragged far past the window
    metrics = shell_metrics()
    limit = app._voice_width_limit()
    assert app.voice_panel.panel_width() == min(limit, PANEL_MAX_WIDTH)
    # The window still fits the content minimum beside the panel at this width.
    needed = shell_layout.min_window_width(gap=metrics.gap, padding=app.SHELL_PANEL_PADDING) + shell_layout.side_width(
        app.voice_panel.panel_width(), gap=metrics.gap, padding=app.SHELL_PANEL_PADDING
    )
    assert int(root.winfo_width()) >= needed
    assert app.voice_panel.panel_width() > PANEL_WIDTH  # the grip really widened it at this width


def test_a_grip_move_without_a_press_does_nothing(root, monkeypatch) -> None:
    saved: list = []
    app = _grip_app(monkeypatch, root, saved)
    app._voice_grip_drag(_event(100))
    app._voice_grip_release(_event(100))
    assert app.voice_panel.panel_width() == PANEL_WIDTH
    assert saved == []


def test_a_tap_on_the_grab_strip_saves_nothing(root, monkeypatch) -> None:
    saved: list = []
    app = _grip_app(monkeypatch, root, saved)
    app._voice_grip_press(_event(300))
    app._voice_grip_release(_event(300))
    assert saved == []
    assert app.config.voice_panel_width == 0


def test_the_grab_strip_follows_the_touch_mode(root, monkeypatch) -> None:
    from hive_planner.launcher import theme

    saved: list = []
    app = _grip_app(monkeypatch, root, saved)
    app._voice_grip = tk.Frame(root, width=6)
    app.config.touch_mode = True
    app._apply_touch_mode()
    assert int(app._voice_grip.cget("width")) == 14
    app.config.touch_mode = False
    app._apply_touch_mode()
    assert int(app._voice_grip.cget("width")) == 6
    theme.set_touch_mode(root, False)


def test_narrowing_the_window_narrows_a_wide_panel(root, monkeypatch) -> None:
    from hive_planner.launcher import theme

    saved: list = []
    app = _grip_app(monkeypatch, root, saved)
    app.container = tk.Frame(root)
    app.container.pack(side="left", fill="both", expand=True)
    host = tk.Frame(root)
    app._voice_host = host
    host.pack(side="right", fill="y")
    app._side_rule = shell_layout.SidePanelRule(shell_layout.side_panel_breakpoint(PANEL_WIDTH, gap=8, padding=6))
    app.voice_panel.set_panel_width(360)
    app._apply_side_panel(1200)  # at 1200 px the panel may be up to 372 px (content minimum)
    assert app.voice_panel.panel_width() == 360
    app._apply_side_panel(1000)  # at 1000 px the content minimum leaves 172 px: the panel falls to its default
    assert app.voice_panel.panel_width() == PANEL_WIDTH
    theme.set_touch_mode(root, False)
