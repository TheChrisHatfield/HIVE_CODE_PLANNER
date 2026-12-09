"""Tests for the bundled browser extension: packaging, install, detection, set-up, CLI, home button."""

from __future__ import annotations

import zipfile

import pytest

from hive_planner import browser_ext
from hive_planner.browser_ext import (
    BROWSERS,
    BrowserExtError,
    bundled_extension_dir,
    detect_browsers,
    install_extension,
    package_extension,
    read_manifest,
    set_up_for_browser,
)
from hive_planner.cli import main
from hive_planner.launcher.home_groups import HOME_ACTIONS, default_home_groups, normalize_home_groups


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """No real registry, PATH, browsers, or Explorer windows; LOCALAPPDATA is a temp folder."""
    local = tmp_path / "local"
    local.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "pf"))
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path / "pf86"))
    monkeypatch.setattr(browser_ext, "_registry_exe", lambda _name: None)
    monkeypatch.setattr(browser_ext.shutil, "which", lambda _name: None)
    monkeypatch.setattr(browser_ext.os, "startfile", lambda _p: None, raising=False)
    return local


# --- bundle, packaging, install ---------------------------------------------

def test_bundled_manifest_is_mv3_chatgpt_extension():
    manifest = read_manifest()
    assert manifest["manifest_version"] == 3
    assert manifest["name"] == "ChatGPT Share to Markdown"
    assert (bundled_extension_dir() / "content" / "content.js").is_file()


def test_package_puts_manifest_at_zip_root(tmp_path):
    out = package_extension(tmp_path / "ext.zip")
    with zipfile.ZipFile(out) as zf:
        names = set(zf.namelist())
    assert "manifest.json" in names and "content/api.js" in names
    assert not any(name.endswith(".zip") for name in names)


def test_package_refuses_output_inside_bundle():
    inside = bundled_extension_dir() / "out.zip"
    with pytest.raises(BrowserExtError, match="outside the extension folder"):
        package_extension(inside)
    assert not inside.exists()


def test_install_copies_and_replaces_own_copy(tmp_path):
    target = tmp_path / "ext"
    install_extension(target)
    (target / "stale.txt").write_text("old", encoding="utf-8")
    install_extension(target)
    assert not (target / "stale.txt").exists()
    assert (target / "manifest.json").is_file()
    assert not (tmp_path / "ext.installing").exists()


def test_install_refuses_unrelated_folder(tmp_path):
    target = tmp_path / "other"
    target.mkdir()
    (target / "keep.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(BrowserExtError, match="not a readable copy"):
        install_extension(target)
    assert (target / "keep.txt").exists()


def test_install_refuses_corrupt_copy_with_clear_message(tmp_path):
    target = tmp_path / "ext"
    install_extension(target)
    (target / "manifest.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(BrowserExtError, match="Delete that folder by hand"):
        install_extension(target)


def test_install_refuses_target_inside_bundle():
    with pytest.raises(BrowserExtError, match="overlap"):
        install_extension(bundled_extension_dir() / "nested")


def test_failed_copy_keeps_working_copy(tmp_path, monkeypatch):
    target = tmp_path / "ext"
    install_extension(target)
    (target / "marker.txt").write_text("keep me", encoding="utf-8")

    def locked(*_a, **_kw):
        raise PermissionError("locked by another program")

    monkeypatch.setattr(browser_ext.shutil, "copytree", locked)
    with pytest.raises(BrowserExtError, match="Could not install"):
        install_extension(target)
    assert (target / "marker.txt").read_text(encoding="utf-8") == "keep me"
    assert not (tmp_path / "ext.installing").exists()


# --- detection and set-up -----------------------------------------------------

def test_detects_chrome_from_program_files(tmp_path):
    exe = tmp_path / "pf" / "Google" / "Chrome" / "Application" / "chrome.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    assert detect_browsers()["chrome"] == exe
    assert detect_browsers()["edge"] is None


def test_detects_opera_from_local_appdata(isolated_env):
    exe = isolated_env / "Programs" / "Opera" / "launcher.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    assert detect_browsers()["opera"] == exe


def test_opera_generic_name_not_matched_on_path(tmp_path, monkeypatch):
    rogue = tmp_path / "launcher.exe"
    rogue.write_text("", encoding="utf-8")
    monkeypatch.setattr(browser_ext.shutil, "which", lambda _name: str(rogue))
    assert detect_browsers()["opera"] is None


def test_firefox_is_unsupported():
    assert BROWSERS["firefox"].page is None
    with pytest.raises(BrowserExtError, match="not supported yet"):
        set_up_for_browser("firefox", detected={})


def test_unknown_and_missing_browsers_are_rejected():
    with pytest.raises(BrowserExtError, match="Unknown browser"):
        set_up_for_browser("netscape", detected={})
    with pytest.raises(BrowserExtError, match="not found"):
        set_up_for_browser("chrome", detected={"chrome": None})


def test_set_up_opens_extensions_page_and_returns_steps(tmp_path, monkeypatch):
    exe = tmp_path / "chrome.exe"
    exe.write_text("", encoding="utf-8")
    launched: list[list[str]] = []
    monkeypatch.setattr(browser_ext.subprocess, "Popen", lambda args, **_kw: launched.append(args))

    folder, steps = set_up_for_browser("chrome", detected={"chrome": exe})

    assert launched == [[str(exe), "chrome://extensions"]]
    assert (folder / "manifest.json").is_file()
    assert any("Load unpacked" in step for step in steps)
    assert any("Reload" in step for step in steps)


def test_set_up_reports_browser_start_failure(tmp_path, monkeypatch):
    exe = tmp_path / "chrome.exe"
    exe.write_text("", encoding="utf-8")

    def cannot_start(*_a, **_kw):
        raise OSError("access denied")

    monkeypatch.setattr(browser_ext.subprocess, "Popen", cannot_start)
    with pytest.raises(BrowserExtError, match="Could not start Google Chrome"):
        set_up_for_browser("chrome", detected={"chrome": exe})


# --- CLI ----------------------------------------------------------------------

def test_cli_path_install_package(tmp_path, capsys):
    assert main(["browser-ext", "path"]) == 0
    assert "chatgpt-share-to-markdown" in capsys.readouterr().out
    assert main(["browser-ext", "install", "--to", str(tmp_path / "loaded")]) == 0
    assert (tmp_path / "loaded" / "manifest.json").is_file()
    assert main(["browser-ext", "package", "--out", str(tmp_path / "ext.zip")]) == 0
    assert (tmp_path / "ext.zip").is_file()


def test_cli_removed_pages_command_is_gone():
    with pytest.raises(SystemExit):
        main(["browser-ext", "pages"])


# --- home button ----------------------------------------------------------------

def test_button_has_label_and_tooltip():
    spec = HOME_ACTIONS["install_browser_ext"]
    assert spec["label"] and spec["tooltip"]


def test_default_layout_places_button_after_features_in_project():
    project = next(g for g in default_home_groups() if g["id"] == "project")
    assert project["actions"].index("install_browser_ext") == project["actions"].index("features") + 1


def test_saved_layout_without_button_gets_it_after_features():
    saved = [
        {"id": "project", "title": "Project", "actions": ["ci_check", "features", "explore"]},
        {"id": "setup", "title": "Setup", "actions": ["verify_pins"]},
    ]
    project = normalize_home_groups(saved)[0]
    assert project["actions"] == ["ci_check", "features", "install_browser_ext", "explore"]


def test_registry_value_must_name_the_expected_exe(tmp_path):
    real = tmp_path / "chrome.exe"
    real.write_text("", encoding="utf-8")
    evil = tmp_path / "evil.exe"
    evil.write_text("", encoding="utf-8")
    assert browser_ext._checked_registered_path("chrome.exe", str(real)) == real
    assert browser_ext._checked_registered_path("chrome.exe", str(evil)) is None
    assert browser_ext._checked_registered_path("chrome.exe", str(tmp_path / "missing" / "chrome.exe")) is None
    assert browser_ext._checked_registered_path("chrome.exe", None) is None


def test_a_failed_install_keeps_the_working_copy(tmp_path, monkeypatch):
    """If the new copy cannot be moved into place, the old working copy is put back, not lost."""
    from pathlib import Path as _Path

    target = tmp_path / "ext"
    install_extension(target)
    (target / "keep.txt").write_text("working", encoding="utf-8")
    real_rename = _Path.rename

    def refuse_the_new_copy(self, new):
        if self.name.endswith(".installing"):
            raise OSError("folder in use")
        return real_rename(self, new)

    monkeypatch.setattr(_Path, "rename", refuse_the_new_copy)
    with pytest.raises(BrowserExtError, match="Could not install"):
        install_extension(target)
    monkeypatch.undo()
    assert (target / "keep.txt").read_text(encoding="utf-8") == "working"
    assert (target / "manifest.json").is_file()
    assert not (tmp_path / "ext.previous").exists()


def test_a_locked_old_copy_is_left_alone(tmp_path, monkeypatch):
    """If the old copy cannot be moved aside (Windows: folder in use), nothing else is touched."""
    from pathlib import Path as _Path

    target = tmp_path / "ext"
    install_extension(target)
    (target / "keep.txt").write_text("working", encoding="utf-8")
    real_rename = _Path.rename

    def refuse_the_old_copy(self, new):
        if self.name == "ext":
            raise OSError("folder in use")
        return real_rename(self, new)

    monkeypatch.setattr(_Path, "rename", refuse_the_old_copy)
    with pytest.raises(BrowserExtError, match="Could not install"):
        install_extension(target)
    monkeypatch.undo()
    assert (target / "keep.txt").read_text(encoding="utf-8") == "working"
    assert not (tmp_path / "ext.installing").exists()


def test_a_failed_restore_says_where_the_working_copy_is(tmp_path, monkeypatch):
    """If the new copy and the restore both fail, the message names the folder holding the old copy."""
    from pathlib import Path as _Path

    target = tmp_path / "ext"
    install_extension(target)
    real_rename = _Path.rename

    def refuse_both_moves(self, new):
        if self.name.endswith(".installing") or self.name.endswith(".previous"):
            raise OSError("folder in use")
        return real_rename(self, new)

    monkeypatch.setattr(_Path, "rename", refuse_both_moves)
    with pytest.raises(BrowserExtError, match=r"kept at .*\.previous"):
        install_extension(target)
    monkeypatch.undo()
    assert (tmp_path / "ext.previous" / "manifest.json").is_file()
