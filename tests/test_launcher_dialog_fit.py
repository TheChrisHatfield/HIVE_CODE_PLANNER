"""The launcher builds, and its dialogs are tall and wide enough for their contents.

Regression for two faults: a Settings control that was None (the whole app failed to build), and
dialogs whose buttons were cut off at a fixed size (launcher-shell-style R18 follow-up).
"""

from __future__ import annotations

import tkinter as tk

import pytest


@pytest.fixture
def app(tmp_path, monkeypatch):
    from hive_planner.launcher import app as appmod

    cfg_dir = tmp_path / "cfg"
    monkeypatch.setattr("hive_planner.launcher.config.default_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("hive_planner.runtime_paths.default_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("hive_planner.launcher.agent_control.start_agent_control", lambda _app: None)
    monkeypatch.setattr(
        "hive_planner.launcher.voice_panel_controller.VoicePanelController.prestart_moshi",
        lambda _self: None,
    )
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setattr(appmod.HivePlannerApp, "_active_linked_root", lambda _self: proj)
    from hive_planner.launcher import theme
    from hive_planner.portable_runtime import clear_stale_tk_library_env

    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.geometry("1200x800+100+100")
        instance = appmod.HivePlannerApp(root)  # builds the whole dashboard, Settings included
        root.update()
        yield instance, root
    finally:
        for child in list(root.winfo_children()):
            if isinstance(child, tk.Toplevel):
                child.destroy()
        # Building the app turns touch mode on when this PC reports a touch screen. Put the shared
        # sizes back, so the next test starts with the mouse sizes (as the Settings fixtures do).
        theme.set_touch_mode(root, False)
        root.destroy()


def _fit(dialog: tk.Toplevel) -> tuple[int, int, int, int]:
    dialog.update()
    return dialog.winfo_width(), dialog.winfo_height(), dialog.winfo_reqwidth(), dialog.winfo_reqheight()


def test_the_whole_launcher_builds_with_the_settings_display_card(app) -> None:
    instance, _root = app
    assert instance.cfg_touch_keep_focus is not None
    assert instance.cfg_touch_choice is not None


def test_the_features_dialog_is_wide_enough_for_its_buttons(app, monkeypatch) -> None:
    from hive_planner.launcher import app as appmod

    instance, root = app
    monkeypatch.setattr(appmod, "messagebox", type("MB", (), {"showwarning": staticmethod(lambda *a, **k: None)}))
    instance._on_features()
    root.update()
    dialogs = [c for c in root.winfo_children() if isinstance(c, tk.Toplevel) and c.title() == "Features"]
    assert dialogs, "the Features dialog did not open"
    width, height, need_w, need_h = _fit(dialogs[-1])
    assert width >= need_w and height >= need_h
