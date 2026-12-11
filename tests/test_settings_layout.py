"""The Settings tab: a category list with one page at a time."""
from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from hive_planner.launcher.app import HivePlannerApp
from hive_planner.launcher.config import LauncherConfig
from hive_planner.launcher.voice_panel_controller import VoicePanelController
from hive_planner.portable_runtime import clear_stale_tk_library_env

PAGES = ["general", "projects", "display", "pager", "agents", "voice"]


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "_hive_root"
    empty.mkdir()
    monkeypatch.setattr("hive_planner.runtime_paths.default_hive_root", lambda: empty)


@pytest.fixture
def root():
    clear_stale_tk_library_env()
    try:
        window = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no Tk: {exc}")
    window.withdraw()
    yield window
    window.destroy()


class _ProbeApp(HivePlannerApp):
    """The real Settings builder; everything else it reaches for is stubbed."""

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        mock = MagicMock(name=name)
        object.__setattr__(self, name, mock)
        return mock


def _build(root, project: Path, **attributes) -> _ProbeApp:
    app = _ProbeApp.__new__(_ProbeApp)
    app.root = root
    app.config = LauncherConfig(active_project=str(project))
    app.voice_controller = VoicePanelController(app._voice_project_root)
    for name, value in attributes.items():
        setattr(app, name, value)
    app._build_settings_tab(tk.Frame(root))
    return app


def _showing(app) -> list[str]:
    return [key for key, page in app._settings_pages.pages.items() if page.winfo_manager()]


def test_categories_and_one_page_at_a_time(root, tmp_path: Path) -> None:
    app = _build(root, tmp_path)
    assert list(app._settings_pages.pages) == PAGES
    assert _showing(app) == ["general"]
    for key in PAGES:
        app._settings_pages.buttons[key].invoke()
        assert _showing(app) == [key]


def test_a_rebuild_returns_to_the_open_page(root, tmp_path: Path) -> None:
    first = _build(root, tmp_path)
    first._settings_pages.show("display")
    assert first._settings_section == "display"
    again = _build(root, tmp_path, _settings_section="display")
    assert _showing(again) == ["display"]


def test_an_unknown_page_falls_back_to_the_first(root, tmp_path: Path) -> None:
    assert _showing(_build(root, tmp_path, _settings_section="gone")) == ["general"]


def test_every_saved_setting_still_has_its_control(root, tmp_path: Path) -> None:
    app = _build(root, tmp_path)
    for name in (
        "cfg_hive", "cfg_python", "cfg_cursor", "cfg_profile", "cfg_agent_handoff", "cfg_home_arrange",
        "cfg_touch_choice", "cfg_touch_keep_focus", "voice_input_device_var", "voice_gpu_var",
        "voice_mcp_var", "voice_mcp_timeout_var", "voice_rag_var", "voice_retrieval_var",
    ):
        assert isinstance(app.__dict__[name], tk.Variable), name


def test_voice_details_fold_away_until_asked(root, tmp_path: Path) -> None:
    app = _build(root, tmp_path)
    assert not app.voice_card_label.winfo_manager()
    app._voice_details_button.invoke()
    assert app.voice_card_label.winfo_manager()
    app._voice_details_button.invoke()
    assert not app.voice_card_label.winfo_manager()


def test_a_broken_voice_config_is_shown_without_asking(root, tmp_path: Path) -> None:
    config = tmp_path / ".hive" / "voice-bot" / "config.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"not_a_real_key": 1}), encoding="utf-8")
    app = _build(root, tmp_path)
    assert app.voice_card_label.winfo_manager()
    assert app.voice_card_label.cget("text").startswith("Config error")


def _all_widgets(widget):
    for child in widget.winfo_children():
        yield child
        yield from _all_widgets(child)


def test_labels_move_above_controls_when_space_runs_short(root, tmp_path: Path) -> None:
    from hive_planner.launcher import settings_layout as layout

    form = layout.Form(tk.Frame(root))
    name, controls = form.field("Label")
    note = form.help("Explanation")
    assert (name.grid_info()["row"], controls.grid_info()["column"]) == (controls.grid_info()["row"], 1)
    form.stack(True)
    assert controls.grid_info()["row"] == name.grid_info()["row"] + 1
    assert controls.grid_info()["column"] == 0 and note.grid_info()["column"] == 0
    form.stack(False)
    assert controls.grid_info()["row"] == name.grid_info()["row"]
    assert controls.grid_info()["column"] == 1 and note.grid_info()["column"] == 1


def test_enter_opens_a_category(root, tmp_path: Path) -> None:
    app = _build(root, tmp_path)
    assert app._settings_pages.buttons["display"].bind("<Return>")


def test_only_controls_listen_for_focus(root, tmp_path: Path) -> None:
    """Tk turns anything with a focus binding into a Tab stop, so boxes and labels must have none."""
    app = _build(root, tmp_path)
    listening = {w.winfo_class() for w in _all_widgets(app._settings_pages.body) if w.bind("<FocusIn>")}
    assert listening
    assert not listening & {"Frame", "TFrame", "Label"}
