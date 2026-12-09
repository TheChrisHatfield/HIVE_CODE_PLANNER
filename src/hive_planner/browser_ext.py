"""Bundled ChatGPT Share to Markdown extension: package, install, and browser setup.

Browsers cannot add an unpacked extension silently. This module copies the bundled
extension to a stable folder, finds installed Chromium browsers, and opens the chosen
one on its extensions page. The user still clicks Developer mode → Load unpacked once.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import NamedTuple

EXTENSION_DIR_NAME = "chatgpt-share-to-markdown"
MANIFEST_NAME = "manifest.json"
STABLE_SUBDIR = Path("HivePlanner") / "browser-extension"


class BrowserExtError(Exception):
    """Bundled extension missing, install target invalid, or browser set-up failed."""


class Browser(NamedTuple):
    name: str
    exes: tuple[str, ...]
    # Windows locations, relative to Program Files or %LOCALAPPDATA%.
    win_paths: tuple[str, ...]
    # None means unsupported (Firefox needs its own port of this extension).
    page: str | None
    # Generic exe names (launcher.exe) are not matched on PATH, since an unrelated
    # program could share the name. Only the registry and known folders are used.
    path_lookup: bool = True


BROWSERS: dict[str, Browser] = {
    "chrome": Browser("Google Chrome", ("chrome.exe",), (r"Google\Chrome\Application\chrome.exe",), "chrome://extensions"),
    "edge": Browser("Microsoft Edge", ("msedge.exe",), (r"Microsoft\Edge\Application\msedge.exe",), "edge://extensions"),
    "brave": Browser("Brave", ("brave.exe",), (r"BraveSoftware\Brave-Browser\Application\brave.exe",), "brave://extensions"),
    "opera": Browser("Opera", ("opera.exe", "launcher.exe"), (r"Programs\Opera\launcher.exe", r"Opera\launcher.exe"),
                     "opera://extensions", path_lookup=False),
    "vivaldi": Browser("Vivaldi", ("vivaldi.exe",), (r"Vivaldi\Application\vivaldi.exe",), "vivaldi://extensions"),
    "firefox": Browser("Firefox", ("firefox.exe",), (r"Mozilla Firefox\firefox.exe",), None),
}


# --- bundled extension ------------------------------------------------------

def bundled_extension_dir() -> Path:
    """Return the unpacked extension shipped inside hive_planner."""
    path = Path(__file__).resolve().parent / "browser_extension" / EXTENSION_DIR_NAME
    if not (path / MANIFEST_NAME).is_file():
        raise BrowserExtError(f"Bundled extension missing manifest: {path}")
    return path


def read_manifest(ext_dir: Path | None = None) -> dict:
    return json.loads(((ext_dir or bundled_extension_dir()) / MANIFEST_NAME).read_text(encoding="utf-8"))


def package_extension(out_zip: Path, ext_dir: Path | None = None) -> Path:
    """Write the extension as a zip with manifest.json at the archive root."""
    root = (ext_dir or bundled_extension_dir()).resolve()
    out_zip = Path(out_zip).resolve()
    if out_zip.is_relative_to(root):
        raise BrowserExtError("Write the zip outside the extension folder.")
    files = sorted(p for p in root.rglob("*") if p.is_file())  # before the zip exists
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in files:
            zf.write(file_path, file_path.relative_to(root).as_posix())
    return out_zip


def _manifest_name(folder: Path) -> str | None:
    try:
        data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("name") if isinstance(data, dict) else None


def install_extension(target: Path, ext_dir: Path | None = None) -> Path:
    """Copy the unpacked extension to ``target``, ready for "Load unpacked".

    An earlier copy is replaced only when it is readable and is this extension.
    The copy is staged first, so a failed copy never destroys a working one.
    """
    staging: Path | None = None
    try:
        root = (ext_dir or bundled_extension_dir()).resolve()
        dest = Path(target).resolve()
        if dest == root or root in dest.parents or dest in root.parents:
            raise BrowserExtError("Install target must not overlap the bundled source folder.")
        if dest.exists():
            if not dest.is_dir():
                raise BrowserExtError(f"Install target is a file: {dest}")
            if _manifest_name(dest) != read_manifest(root).get("name"):
                raise BrowserExtError(
                    f"Refusing to overwrite {dest}: it is not a readable copy of this extension. "
                    "Delete that folder by hand, then try again."
                )
        staging = dest.with_name(dest.name + ".installing")
        backup = dest.with_name(dest.name + ".previous")
        shutil.rmtree(staging, ignore_errors=True)
        shutil.copytree(root, staging)
        # Move the old copy aside by renaming it, not by deleting it: Windows refuses a rename of a
        # folder that is in use, and a delete that fails part-way would leave the old copy broken.
        shutil.rmtree(backup, ignore_errors=True)
        had_old = dest.exists()
        if had_old:
            dest.rename(backup)
        try:
            staging.rename(dest)
        except OSError:
            if had_old:
                try:
                    backup.rename(dest)  # put the working copy back
                except OSError as restore_exc:
                    raise OSError(f"{restore_exc}; the working copy is kept at {backup}") from restore_exc
            raise
        if had_old:
            shutil.rmtree(backup, ignore_errors=True)
        return dest
    except (OSError, ValueError) as exc:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
        raise BrowserExtError(f"Could not install to {target}: {exc}") from exc


# --- browser detection and set-up ------------------------------------------

def _registry_exe(exe_name: str) -> Path | None:
    """Look up an executable in the Windows App Paths registry keys."""
    if sys.platform != "win32":
        return None
    import winreg

    subkey = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, subkey) as key:
                value = winreg.QueryValueEx(key, "")[0]
        except OSError:
            continue
        if checked := _checked_registered_path(exe_name, value):
            return checked
    return None


def _checked_registered_path(exe_name: str, value: object) -> Path | None:
    """Accept a registry value only if it names the exe we asked for and the file exists.

    HKCU is writable by any program the user runs, so the value is not trusted as-is.
    """
    if not value:
        return None
    path = Path(str(value).strip('"'))
    return path if path.name.lower() == exe_name.lower() and path.is_file() else None


def find_browser_exe(browser: Browser) -> Path | None:
    for exe_name in browser.exes:
        if registered := _registry_exe(exe_name):
            return registered
        if browser.path_lookup and (on_path := shutil.which(exe_name)):
            return Path(on_path)
    roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    for root in filter(None, roots):
        for rel in browser.win_paths:
            if (Path(root) / rel).is_file():
                return Path(root) / rel
    return None


def detect_browsers() -> dict[str, Path | None]:
    """Map each browser key to its executable, or None when it is not installed."""
    return {key: find_browser_exe(browser) for key, browser in BROWSERS.items()}


def set_up_for_browser(key: str, detected: dict[str, Path | None] | None = None) -> tuple[Path, list[str]]:
    """Copy the extension, open the browser on its extensions page, and open the folder.

    Returns the extension folder and the steps the user should see. Browsers cannot be
    made to load the extension silently, so the last step stays with the user.
    """
    browser = BROWSERS.get(key)
    if browser is None:
        raise BrowserExtError(f"Unknown browser: {key}")
    if browser.page is None:
        raise BrowserExtError(f"{browser.name} is not supported yet: it needs its own port of this extension.")
    exe = (detected if detected is not None else detect_browsers()).get(key)
    if exe is None:
        raise BrowserExtError(f"{browser.name} was not found on this computer.")

    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    folder = install_extension(Path(base) / STABLE_SUBDIR / EXTENSION_DIR_NAME)
    steps = [f"Copied the extension to {folder}."]
    try:
        subprocess.Popen([str(exe), browser.page])
    except OSError as exc:
        raise BrowserExtError(f"Could not start {browser.name}: {exc}") from exc
    steps.append(f"Opened {browser.name} on {browser.page}.")
    if sys.platform == "win32":
        try:
            os.startfile(str(folder))  # type: ignore[attr-defined]
            steps.append("Opened the extension folder in File Explorer.")
        except OSError:
            pass
    steps.append("In the browser: turn on Developer mode, click Load unpacked, and choose that folder.")
    steps.append("If the extension was already loaded before, click Reload on its card instead.")
    return folder, steps
