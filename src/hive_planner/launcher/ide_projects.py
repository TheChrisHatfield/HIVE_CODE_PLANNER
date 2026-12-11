"""How each IDE names a project, where it lists recent ones, and how it is told to open one.

Used by Add link and Open in IDE. Sources, checked 2026-12-11: see
docs/specs/controls-execute/ide-support.md ("Workspaces and projects"). Adding an IDE is one entry in EDITORS.
"""

from __future__ import annotations

import glob
import json
import os
import sqlite3
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from hive_planner.launcher.ide_targets import find_program

# A project can be a folder or one of these files.
LIST_SUFFIXES = (".code-workspace", ".sublime-project")  # JSON with a "folders" list
SOLUTION_SUFFIXES = (".sln", ".slnx")  # the project is the folder the file sits in
WORKSPACE_SUFFIXES = LIST_SUFFIXES + SOLUTION_SUFFIXES
_KIND_WORDS = {".code-workspace": "Workspace", ".sublime-project": "Project", ".sln": "Solution", ".slnx": "Solution"}
BROWSE_FILE_TYPES = (
    ("Project files", " ".join("*" + suffix for suffix in WORKSPACE_SUFFIXES)),
    ("All files", "*.*"),
)


def is_workspace_file(path: Path) -> bool:
    return Path(path).suffix.lower() in WORKSPACE_SUFFIXES


def file_display_name(path: Path) -> str:
    path = Path(path)
    return f"{path.stem} ({_KIND_WORDS.get(path.suffix.lower(), 'Workspace')})"


@dataclass(frozen=True)
class Editor:
    key: str
    name: str
    family: str  # "vscode", "jetbrains", "zed", "visualstudio" or "sublime"
    commands: tuple[str, ...]  # names looked for on PATH
    exe: str = ""  # the Windows program file beside, or instead of, the command
    folders: tuple[str, ...] = ()  # install folder names (wildcards allowed)
    data: tuple[str, ...] = ()  # settings folder names that hold the recent list


def _vscode(key: str, name: str, command: str, exe: str, folder: str, data: tuple[str, ...]) -> Editor:
    return Editor(key, name, "vscode", (command,), exe, (folder,), data)


def _jetbrains(key: str, name: str, command: str, data: tuple[str, ...], folder: str = "") -> Editor:
    return Editor(key, name, "jetbrains", (command + "64", command), command + "64.exe", (folder or name + "*",), data)


EDITORS: tuple[Editor, ...] = (
    _vscode("cursor", "Cursor", "cursor", "Cursor.exe", "cursor", ("Cursor",)),
    _vscode("vscode", "VS Code", "code", "Code.exe", "Microsoft VS Code", ("Code",)),
    _vscode("vscode-insiders", "VS Code Insiders", "code-insiders", "Code - Insiders.exe",
            "Microsoft VS Code Insiders", ("Code - Insiders",)),
    _vscode("windsurf", "Windsurf", "windsurf", "Windsurf.exe", "Windsurf", ("Windsurf",)),
    _vscode("vscodium", "VSCodium", "codium", "VSCodium.exe", "VSCodium", ("VSCodium",)),
    Editor("zed", "Zed", "zed", ("zed",), "zed.exe", ("Zed/bin", "Zed")),
    Editor("visualstudio", "Visual Studio", "visualstudio", ("devenv",), "devenv.exe"),
    _jetbrains("idea", "IntelliJ IDEA", "idea", ("IntelliJIdea", "IdeaIC"), "IntelliJ IDEA*"),
    _jetbrains("pycharm", "PyCharm", "pycharm", ("PyCharm",)),
    _jetbrains("webstorm", "WebStorm", "webstorm", ("WebStorm",)),
    _jetbrains("rider", "Rider", "rider", ("Rider",), "*Rider*"),
    _jetbrains("clion", "CLion", "clion", ("CLion",)),
    _jetbrains("goland", "GoLand", "goland", ("GoLand",)),
    _jetbrains("phpstorm", "PhpStorm", "phpstorm", ("PhpStorm",)),
    _jetbrains("rustrover", "RustRover", "rustrover", ("RustRover",)),
    _jetbrains("rubymine", "RubyMine", "rubymine", ("RubyMine",)),
    _jetbrains("androidstudio", "Android Studio", "studio", ("AndroidStudio",), "Android Studio*"),
    Editor("sublime", "Sublime Text", "sublime", ("subl",), "subl.exe", ("Sublime Text",)),
)

_BY_KEY = {editor.key: editor for editor in EDITORS}


def editor_for(key: str) -> Editor | None:
    return _BY_KEY.get(key or "")


def editor_for_program(program: str) -> str:
    """The key of the IDE whose program file or command this is, or "" for one Hive does not know."""
    stem = Path(program).stem.lower()
    for editor in EDITORS:
        if stem == Path(editor.exe).stem.lower() or stem in editor.commands:
            return editor.key
    return ""


def editor_name(key: str) -> str:
    editor = editor_for(key)
    return editor.name if editor else key


# --- finding the program ----------------------------------------------------


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name, "")
    return Path(value) if value else None


def _install_roots(editor: Editor) -> list[Path]:
    roots: list[Path] = []
    local = _env_path("LOCALAPPDATA")
    if local:
        roots.append(local / "Programs")
    for name in ("ProgramFiles", "ProgramFiles(x86)"):
        base = _env_path(name)
        if base:
            roots.append(base)
            if editor.family == "jetbrains":
                roots.append(base / "JetBrains")
                roots.append(base / "Android")
    return roots


# The command inside each app bundle. The bundle names differ from the Windows folder names.
_MAC_PROGRAMS = {
    "cursor": "Cursor.app/Contents/Resources/app/bin/cursor",
    "vscode": "Visual Studio Code.app/Contents/Resources/app/bin/code",
    "vscode-insiders": "Visual Studio Code - Insiders.app/Contents/Resources/app/bin/code",
    "windsurf": "Windsurf.app/Contents/Resources/app/bin/windsurf",
    "vscodium": "VSCodium.app/Contents/Resources/app/bin/codium",
    "zed": "Zed.app/Contents/MacOS/cli",
    "sublime": "Sublime Text.app/Contents/SharedSupport/bin/subl",
}


def _installed_program(editor: Editor) -> str | None:
    """The program in its usual install folder. Newest version folder first."""
    if sys.platform == "darwin":
        inside = _MAC_PROGRAMS.get(editor.key)
        if inside:
            for base in (Path("/Applications"), Path.home() / "Applications"):
                if (base / inside).is_file():
                    return str(base / inside)
            return None
        for folder in editor.folders:
            pattern = f"/Applications/{folder.split('/')[0]}*.app/Contents/MacOS/{editor.commands[-1]}"
            found = sorted(glob.glob(pattern), reverse=True)
            if found:
                return found[0]
        return None
    if sys.platform != "win32":
        return None
    inner = f"bin/{editor.exe}" if editor.family == "jetbrains" else editor.exe
    for root in _install_roots(editor):
        for folder in editor.folders:
            found = sorted(glob.glob(os.path.join(glob.escape(str(root)), folder, inner)), reverse=True)
            if found:
                return str(Path(found[0]))
    return None


def _visual_studio_program() -> str | None:
    """vswhere is the installer's own list of Visual Studio installs."""
    base = _env_path("ProgramFiles(x86)")
    if sys.platform != "win32" or not base:
        return None
    vswhere = base / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not vswhere.is_file():
        return None
    try:
        proc = subprocess.run(
            [str(vswhere), "-latest", "-prerelease", "-property", "productPath"],
            capture_output=True, text=True, timeout=10, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    lines = (proc.stdout or "").strip().splitlines()
    return lines[0] if lines and Path(lines[0]).is_file() else None


def _beside_command(editor: Editor, command_path: str) -> str:
    """A VS Code style `bin\\code.cmd` starts the program two folders up. Start that program itself:
    a .cmd file would read characters such as & in a folder name as commands."""
    path = Path(command_path)
    if path.suffix.lower() not in (".cmd", ".bat") or editor.family != "vscode":
        return command_path
    for up in (path.parent.parent, path.parent.parent.parent.parent):
        candidate = up / editor.exe
        if candidate.is_file():
            return str(candidate)
    return command_path


def find_editor_program(key: str) -> str | None:
    editor = editor_for(key)
    if editor is None:
        return None
    if editor.family == "visualstudio":
        return _visual_studio_program() or find_program("devenv")
    for command in editor.commands:
        found = find_program(command)
        if found and not found.lower().endswith((".cmd", ".bat")):
            return found
        if found:
            beside = _beside_command(editor, found)
            if beside != found:
                return beside
            return _installed_program(editor) or found
    installed = _installed_program(editor)
    if installed:
        return installed
    local = _env_path("LOCALAPPDATA")
    if editor.family == "jetbrains" and local:
        script = local / "JetBrains" / "Toolbox" / "scripts" / f"{editor.commands[-1]}.cmd"
        if script.is_file():
            return str(script)
    if key == "cursor":  # Cursor also names its folder in its own logs and Start menu shortcut
        from hive_planner.launcher.service import find_cursor_executable

        return find_cursor_executable()
    return None


_SCAN_KEPT_SECONDS = 30
_last_scan: tuple = ()  # (what was searched, when, what was found)


def installed_editors() -> list[Editor]:
    """Looking takes over half a second on Windows, and Add link and Settings both ask, so the answer
    is kept for a short while."""
    global _last_scan
    searched = (find_editor_program, find_program, os.environ.get("PATH", ""))
    if _last_scan and _last_scan[0] == searched and time.monotonic() - _last_scan[1] < _SCAN_KEPT_SECONDS:
        return list(_last_scan[2])
    found = [editor for editor in EDITORS if find_editor_program(editor.key)]
    _last_scan = (searched, time.monotonic(), found)
    return list(found)


# --- recent projects --------------------------------------------------------


def _user_config_root() -> Path | None:
    if sys.platform == "win32":
        return _env_path("APPDATA")
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return _env_path("XDG_CONFIG_HOME") or Path.home() / ".config"


def vscode_state_databases(key: str) -> list[Path]:
    """VS Code 1.1xx moved the list to a shared folder in the home directory; older builds and the
    other editors of the family keep it with their settings."""
    editor = editor_for(key)
    root = _user_config_root()
    found: list[Path] = []
    shared = {"vscode": ".vscode-shared", "vscode-insiders": ".vscode-insiders-shared"}.get(key)
    if shared:
        found.append(Path.home() / shared / "sharedStorage" / "state.vscdb")
    if editor and root:
        found.extend(root / name / "User" / "globalStorage" / "state.vscdb" for name in editor.data)
    return [db for db in found if db.is_file()]


def _vscode_recent(key: str) -> list[Path]:
    from hive_planner.launcher.service import file_uri_to_path, read_recent_entries

    paths: list[Path] = []
    for db in vscode_state_databases(key):
        for entry in read_recent_entries(db):
            if not isinstance(entry, dict):
                continue
            workspace = entry.get("workspace")
            if isinstance(workspace, dict):
                uri = str(workspace.get("configPath") or workspace.get("configURIPath") or "")
            else:
                uri = str(entry.get("folderUri") or "")
            raw = file_uri_to_path(uri) if uri else None
            if raw:
                paths.append(Path(raw))
    return paths


def _zed_databases() -> list[Path]:
    if sys.platform == "win32":
        local = _env_path("LOCALAPPDATA")
        base = local / "Zed" / "db" if local else None
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Zed" / "db"
    else:
        base = Path.home() / ".local" / "share" / "zed" / "db"
    if base is None:
        return []
    return [db for db in (base / "0-stable" / "db.sqlite", base / "0-preview" / "db.sqlite") if db.is_file()]


def _zed_recent() -> list[Path]:
    """Each row is one window's project; several folders are one per line. Remote projects are skipped."""
    paths: list[Path] = []
    for db in _zed_databases():
        try:
            conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.2)
        except (OSError, sqlite3.Error):
            continue
        try:
            rows = conn.execute(
                "SELECT paths FROM workspaces WHERE remote_connection_id IS NULL ORDER BY timestamp DESC"
            ).fetchall()
        except sqlite3.Error:
            rows = []
        finally:
            conn.close()
        for (text,) in rows:
            first = str(text or "").split("\n")[0].strip()
            if first:
                paths.append(Path(first))
    return paths


def _jetbrains_list_files(editor: Editor) -> list[Path]:
    root = _user_config_root()
    if not root:
        return []
    vendor = root / ("Google" if editor.key == "androidstudio" else "JetBrains")
    files: list[Path] = []
    for prefix in editor.data:
        # the digit keeps PyCharm's pattern off another product that starts with the same letters
        for folder in sorted(glob.glob(os.path.join(glob.escape(str(vendor)), prefix + "[0-9C]*")), reverse=True):
            for name in ("recentProjects.xml", "recentSolutions.xml"):
                candidate = Path(folder) / "options" / name
                if candidate.is_file():
                    files.append(candidate)
    return files


def _entry_time(entry: ET.Element) -> int:
    stamps = [0]
    for option in entry.iter("option"):
        if option.get("name") in ("activationTimestamp", "projectOpenTimestamp"):
            value = option.get("value") or ""
            if value.isdigit():
                stamps.append(int(value))
    return max(stamps)


def _jetbrains_recent(editor: Editor) -> list[Path]:
    """The project path is the key of each entry in the `additionalInfo` map."""
    found: list[tuple[int, str]] = []
    for list_file in _jetbrains_list_files(editor):
        try:
            tree = ET.parse(list_file)
        except (OSError, ET.ParseError):
            continue
        for option in tree.getroot().iter("option"):
            if option.get("name") != "additionalInfo":
                continue
            for entry in option.iter("entry"):
                key = entry.get("key") or ""
                if key:
                    found.append((_entry_time(entry), key.replace("$USER_HOME$", str(Path.home()))))
    found.sort(key=lambda item: item[0], reverse=True)
    return [Path(path) for _stamp, path in found]


def _visual_studio_recent() -> list[Path]:
    """`CodeContainers.Offline` in each instance's ApplicationPrivateSettings.xml holds a JSON list."""
    local = _env_path("LOCALAPPDATA")
    if sys.platform != "win32" or not local:
        return []
    found: list[tuple[str, str]] = []
    pattern = os.path.join(glob.escape(str(local / "Microsoft" / "VisualStudio")), "*", "ApplicationPrivateSettings.xml")
    for name in glob.glob(pattern):
        if Path(name).parent.name.startswith("SettingsBackup_"):
            continue
        try:
            tree = ET.parse(name)
        except (OSError, ET.ParseError):
            continue
        for collection in tree.getroot().iter("collection"):
            if collection.get("name") != "CodeContainers.Offline":
                continue
            value = collection.find("value")
            try:
                items = json.loads((value.text if value is not None else "") or "[]")
            except json.JSONDecodeError:
                continue
            for item in items if isinstance(items, list) else []:
                try:
                    detail = item["Value"]
                    full = str(detail["LocalProperties"]["FullPath"])
                    when = str(detail.get("LastAccessed") or "")
                except (KeyError, TypeError, AttributeError):
                    continue
                if full:
                    found.append((when, full))
    found.sort(key=lambda item: item[0], reverse=True)
    return [Path(path) for _when, path in found]


def _linkable(path: Path) -> Path:
    """Visual Studio and Rider also list a single project file (.csproj, .vcxproj). Link its folder."""
    try:
        if path.is_file() and not is_workspace_file(path):
            return path.parent
    except (OSError, ValueError):
        pass
    return path


def recent_paths(key: str) -> list[Path]:
    """Folders and project files this IDE opened lately, newest first. Sublime Text: none (Browse)."""
    editor = editor_for(key)
    if editor is None:
        return []
    try:
        if editor.family == "vscode":
            return _vscode_recent(key)
        if editor.family == "zed":
            return _zed_recent()
        if editor.family == "jetbrains":
            return [_linkable(path) for path in _jetbrains_recent(editor)]
        if editor.family == "visualstudio":
            return [_linkable(path) for path in _visual_studio_recent()]
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError):
        # another program's file, in a shape this code does not expect: that IDE just lists nothing
        return []
    return []


# --- opening ----------------------------------------------------------------


def open_arguments(key: str, project: Path) -> list[str]:
    """What follows the program name to open `project` (a folder or a project file) in this IDE."""
    from hive_planner.launcher.service import list_workspace_roots, workspace_primary_folder

    editor = editor_for(key)
    family = editor.family if editor else ""
    suffix = project.suffix.lower() if project.is_file() else ""
    if suffix == ".code-workspace" and family == "vscode":
        return [str(project)]
    if suffix == ".sublime-project" and family == "sublime":
        return ["--project", str(project)]
    if suffix in SOLUTION_SUFFIXES and (family == "visualstudio" or key == "rider"):
        return [str(project)]
    if suffix:
        # this IDE does not read that file: give it the folders the file names
        folders = [str(root) for root in list_workspace_roots(project) if root.is_dir()]
        primary = workspace_primary_folder(project)
        if family in ("zed", "sublime") and folders:
            return folders
        return [str(primary or project.parent)]
    if family == "visualstudio":
        solutions = sorted(p for p in project.iterdir() if p.suffix.lower() in SOLUTION_SUFFIXES and p.is_file())
        if len(solutions) == 1:
            return [str(solutions[0])]
    return [str(project)]
