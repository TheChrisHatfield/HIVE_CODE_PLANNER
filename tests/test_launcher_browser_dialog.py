"""The browser-extension dialog explains itself when no supported browser is installed."""

from __future__ import annotations

import tkinter as tk

import pytest


@pytest.fixture
def app(tmp_path, monkeypatch):
    from hive_planner.launcher import app as appmod

    cfg_dir = tmp_path / "cfg"
    monkeypatch.setattr("hive_planner.launcher.config.default_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("hive_planner.runtime_paths.default_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("hive_planner.launcher.agent_control.start_agent_control", lambda _a: None)
    monkeypatch.setattr(
        "hive_planner.launcher.voice_panel_controller.VoicePanelController.prestart_moshi",
        lambda _s: None,
    )
    from hive_planner.portable_runtime import clear_stale_tk_library_env

    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.geometry("1200x800+100+100")
        instance = appmod.HivePlannerApp(root)
        root.update()
        yield instance, root
    finally:
        for child in list(root.winfo_children()):
            if isinstance(child, tk.Toplevel):
                child.destroy()
        from hive_planner.launcher import theme

        theme.set_touch_mode(root, False)
        root.destroy()


def _labels(widget, out):
    for child in widget.winfo_children():
        try:
            text = str(child.cget("text"))
            if text:
                out.append(text)
        except tk.TclError:
            pass
        _labels(child, out)
    return out


def test_no_browser_found_says_so(app, monkeypatch) -> None:
    from hive_planner import browser_ext

    instance, root = app
    monkeypatch.setattr(browser_ext, "detect_browsers", lambda: {k: None for k in browser_ext.BROWSERS})
    instance._on_install_browser_extension()
    root.update()
    dialogs = [c for c in root.winfo_children() if isinstance(c, tk.Toplevel)]
    assert dialogs
    dialog = dialogs[-1]
    texts = _labels(dialog, [])
    assert any("No supported browser was found" in t for t in texts)
    dialog.update()
    assert dialog.winfo_width() >= dialog.winfo_reqwidth()
    assert dialog.winfo_height() >= dialog.winfo_reqheight()


def test_a_found_browser_gets_no_hint(app, monkeypatch) -> None:
    from pathlib import Path

    from hive_planner import browser_ext

    instance, root = app
    detected = {k: None for k in browser_ext.BROWSERS}
    detected["chrome"] = Path("C:/fake/chrome.exe")
    monkeypatch.setattr(browser_ext, "detect_browsers", lambda: detected)
    instance._on_install_browser_extension()
    root.update()
    dialogs = [c for c in root.winfo_children() if isinstance(c, tk.Toplevel)]
    texts = _labels(dialogs[-1], [])
    assert not any("No supported browser was found" in t for t in texts)
