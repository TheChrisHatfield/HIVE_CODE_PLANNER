"""Add link and Open in IDE across IDEs: project files, recent lists, and which IDE opens a link."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

from hive_planner.config import resolve_project_dir
from hive_planner.launcher import ide_projects, service
from hive_planner.launcher.config import (
    LauncherConfig,
    linked_project_exists,
    load_config,
    normalize_project_path,
    save_config,
)


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty computer: no IDE settings, no IDE programs."""
    base = tmp_path / "home"
    base.mkdir()
    for name in ("APPDATA", "LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)", "XDG_CONFIG_HOME"):
        folder = base / name.replace("(x86)", "86")
        folder.mkdir()
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: base))
    return base


def _installed(monkeypatch: pytest.MonkeyPatch, *keys: str) -> None:
    monkeypatch.setattr(
        ide_projects, "find_editor_program", lambda key: f"C:/ide/{key}.exe" if key in keys else None
    )
    monkeypatch.setattr(
        service, "find_cursor_executable", lambda config=None: "C:/ide/cursor.exe" if "cursor" in keys else None
    )
    monkeypatch.setattr(service, "_cursor_from_config", lambda config: None)


def _launches(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    seen: list[list[str]] = []
    monkeypatch.setattr(service.subprocess, "Popen", lambda cmd, **_kwargs: seen.append(cmd))
    return seen


def _solution(tmp_path: Path, suffix: str = ".sln") -> Path:
    folder = tmp_path / "app"
    folder.mkdir(exist_ok=True)
    solution = folder / f"app{suffix}"
    solution.write_text("Microsoft Visual Studio Solution File\n", encoding="utf-8")
    return solution


# --- project files ------------------------------------------------------------


@pytest.mark.parametrize("suffix", [".sln", ".slnx"])
def test_a_solution_file_stands_for_its_folder(tmp_path: Path, suffix: str) -> None:
    solution = _solution(tmp_path, suffix)
    assert service.workspace_primary_folder(solution) == solution.parent.resolve()
    assert linked_project_exists(solution)
    assert resolve_project_dir(solution, ValueError) == solution.parent.resolve()
    assert service.linked_install_directory(solution) == (solution.parent.resolve(), None)
    assert service.classify_workspace(solution).name == "app (Solution)"


def test_a_sublime_project_lists_its_folders(tmp_path: Path) -> None:
    code = tmp_path / "code"
    code.mkdir()
    project = tmp_path / "thing.sublime-project"
    project.write_text(json.dumps({"folders": [{"path": "code"}]}), encoding="utf-8")
    assert service.workspace_primary_folder(project) == code.resolve()
    assert service.classify_workspace(project).name == "thing (Project)"


# --- recent lists -------------------------------------------------------------


def _state_db(path: Path, *folders: Path) -> None:
    path.parent.mkdir(parents=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE ItemTable (key TEXT, value BLOB)")
    entries = [{"folderUri": folder.as_uri()} for folder in folders]
    entries.append({"fileUri": (folders[0] / "a.txt").as_uri()})
    conn.execute(
        "INSERT INTO ItemTable VALUES (?, ?)",
        ("history.recentlyOpenedPathsList", json.dumps({"entries": entries})),
    )
    conn.commit()
    conn.close()


def test_vscode_recent_comes_from_the_shared_database(home: Path, tmp_path: Path) -> None:
    project = tmp_path / "from-code"
    project.mkdir()
    _state_db(home / ".vscode-shared" / "sharedStorage" / "state.vscdb", project)
    assert ide_projects.recent_paths("vscode") == [project]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows folder layout")
def test_zed_recent_skips_remote_projects(home: Path, tmp_path: Path) -> None:
    db = home / "LOCALAPPDATA" / "Zed" / "db" / "0-stable" / "db.sqlite"
    db.parent.mkdir(parents=True)
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE workspaces (paths TEXT, remote_connection_id INTEGER, timestamp TEXT)")
    conn.executemany(
        "INSERT INTO workspaces VALUES (?, ?, ?)",
        [("C:\\old", None, "2026-01-01"), ("C:\\new\nC:\\second", None, "2026-02-01"), ("/srv", 1, "2026-03-01")],
    )
    conn.commit()
    conn.close()
    assert ide_projects.recent_paths("zed") == [Path("C:\\new"), Path("C:\\old")]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows folder layout")
def test_jetbrains_recent_is_newest_first_and_knows_the_home_macro(home: Path) -> None:
    options = home / "APPDATA" / "JetBrains" / "PyCharm2026.2" / "options"
    options.mkdir(parents=True)

    def entry(key: str, when: int) -> str:
        return (
            f'<entry key="{key}"><value><RecentProjectMetaInfo>'
            f'<option name="projectOpenTimestamp" value="{when}" />'
            "</RecentProjectMetaInfo></value></entry>"
        )

    (options / "recentProjects.xml").write_text(
        '<application><component name="RecentProjectsManager"><option name="additionalInfo"><map>'
        + entry("$USER_HOME$/older", 1)
        + entry("C:/newer", 2)
        + "</map></option></component></application>",
        encoding="utf-8",
    )
    assert ide_projects.recent_paths("pycharm") == [Path("C:/newer"), Path(str(home) + "/older")]
    assert ide_projects.recent_paths("webstorm") == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows folder layout")
def test_visual_studio_recent(home: Path) -> None:
    instance = home / "LOCALAPPDATA" / "Microsoft" / "VisualStudio" / "17.0_abc"
    instance.mkdir(parents=True)
    items = [
        {"Key": "a", "Value": {"LocalProperties": {"FullPath": "C:\\a\\a.sln"}, "LastAccessed": "2026-01-01"}},
        {"Key": "b", "Value": {"LocalProperties": {"FullPath": "C:\\b"}, "LastAccessed": "2026-05-01"}},
        {"Key": "broken"},
    ]
    text = json.dumps(items).replace("&", "&amp;").replace("<", "&lt;")
    (instance / "ApplicationPrivateSettings.xml").write_text(
        f'<content><indexed><collection name="CodeContainers.Offline"><value name="value">{text}'
        "</value></collection></indexed></content>",
        encoding="utf-8",
    )
    assert ide_projects.recent_paths("visualstudio") == [Path("C:\\b"), Path("C:\\a\\a.sln")]


@pytest.mark.parametrize("editor", [e.key for e in ide_projects.EDITORS])
def test_an_ide_that_is_not_there_lists_nothing(home: Path, editor: str) -> None:
    assert ide_projects.recent_paths(editor) == []


def test_a_damaged_list_is_not_an_error(home: Path) -> None:
    db = home / ".vscode-shared" / "sharedStorage" / "state.vscdb"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"not a database")
    assert ide_projects.recent_paths("vscode") == []


@pytest.mark.parametrize("value", ["[1, 2]", "7", "null", '"text"'])
def test_a_list_of_the_wrong_shape_is_not_an_error(home: Path, value: str) -> None:
    db = home / ".vscode-shared" / "sharedStorage" / "state.vscdb"
    db.parent.mkdir(parents=True)
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE ItemTable (key TEXT, value BLOB)")
    conn.execute("INSERT INTO ItemTable VALUES (?, ?)", ("history.recentlyOpenedPathsList", value))
    conn.commit()
    conn.close()
    assert ide_projects.recent_paths("vscode") == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows folder layout")
def test_a_jetbrains_file_in_an_unknown_encoding_is_not_an_error(home: Path) -> None:
    options = home / "APPDATA" / "JetBrains" / "PyCharm2026.2" / "options"
    options.mkdir(parents=True)
    (options / "recentProjects.xml").write_text('<?xml version="1.0" encoding="nope"?><a/>', encoding="utf-8")
    assert ide_projects.recent_paths("pycharm") == []


def test_the_picker_says_which_ide_listed_a_project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(service, "discover_cursor_workspaces", lambda: [])
    monkeypatch.setattr(ide_projects, "recent_paths", lambda key: [tmp_path, tmp_path] if key == "zed" else [])
    found = service.discover_workspaces()
    assert [(w.source, w.path) for w in found] == [("zed", str(tmp_path.resolve()))]
    from hive_planner.launcher.app import format_workspace_picker_label

    assert format_workspace_picker_label(found[0]).split("  ·  ")[1] == "Zed"


# --- which IDE opens a link ---------------------------------------------------


def test_the_choice_for_a_link_wins_over_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _installed(monkeypatch, "cursor", "vscode", "zed")
    config = LauncherConfig(ide="vscode", project_ides={normalize_project_path(tmp_path): "zed"})
    assert service.ide_for_project(tmp_path, config) == ("zed", None)


def test_settings_decides_when_the_link_has_no_choice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _installed(monkeypatch, "cursor", "vscode")
    assert service.ide_for_project(tmp_path, LauncherConfig(ide="vscode")) == ("vscode", None)


def test_a_link_choice_that_was_uninstalled_falls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _installed(monkeypatch, "vscode")
    config = LauncherConfig(ide="vscode", project_ides={normalize_project_path(tmp_path): "zed"})
    assert service.ide_for_project(tmp_path, config) == ("vscode", None)


def test_a_settings_choice_that_is_missing_is_said_not_swapped(tmp_path: Path, monkeypatch) -> None:
    _installed(monkeypatch, "cursor")
    key, error = service.ide_for_project(tmp_path, LauncherConfig(ide="zed"))
    assert key == "" and "Zed was not found" in error


def test_automatic_prefers_cursor_then_any_installed_ide(tmp_path: Path, monkeypatch) -> None:
    _installed(monkeypatch, "cursor", "zed")
    assert service.ide_for_project(tmp_path, LauncherConfig()) == ("", None)
    _installed(monkeypatch, "zed")
    assert service.ide_for_project(tmp_path, LauncherConfig()) == ("zed", None)


def test_automatic_sends_a_solution_to_visual_studio(tmp_path: Path, monkeypatch) -> None:
    _installed(monkeypatch, "cursor", "visualstudio")
    assert service.ide_for_project(_solution(tmp_path), LauncherConfig()) == ("visualstudio", None)


def test_the_ide_program_in_settings_beats_the_file_type(tmp_path: Path, monkeypatch) -> None:
    _installed(monkeypatch, "cursor", "visualstudio")
    monkeypatch.setattr(service, "_cursor_from_config", lambda config: "C:/mine/editor.exe")
    assert service.ide_for_project(_solution(tmp_path), LauncherConfig()) == ("", None)


def test_every_recent_cursor_project_is_offered(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    many = [service.classify_workspace(tmp_path / f"p{number}") for number in range(60)]
    monkeypatch.setattr(service, "discover_cursor_workspaces", lambda: many)
    monkeypatch.setattr(ide_projects, "recent_paths", lambda key: [])
    assert len(service.discover_workspaces()) == 60


@pytest.mark.skipif(sys.platform != "win32", reason="Windows folder layout")
def test_a_single_project_file_in_a_recent_list_links_its_folder(home: Path, tmp_path: Path) -> None:
    project = tmp_path / "thing" / "thing.csproj"
    project.parent.mkdir()
    project.write_text("<Project/>", encoding="utf-8")
    instance = home / "LOCALAPPDATA" / "Microsoft" / "VisualStudio" / "17.0_abc"
    instance.mkdir(parents=True)
    items = [{"Value": {"LocalProperties": {"FullPath": str(project)}}}]
    (instance / "ApplicationPrivateSettings.xml").write_text(
        f'<content><collection name="CodeContainers.Offline"><value>{json.dumps(items)}</value></collection></content>',
        encoding="utf-8",
    )
    assert ide_projects.recent_paths("visualstudio") == [project.parent]


def test_vscode_is_found_inside_its_mac_app(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    program = home / "Applications" / "Visual Studio Code.app" / "Contents" / "Resources" / "app" / "bin" / "code"
    program.parent.mkdir(parents=True)
    program.write_bytes(b"")
    monkeypatch.setattr(ide_projects.sys, "platform", "darwin")
    found = ide_projects._installed_program(ide_projects.editor_for("vscode"))
    assert found and Path(found).name == "code"


# --- opening ------------------------------------------------------------------


def test_open_uses_the_chosen_ide(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _installed(monkeypatch, "zed")
    launched = _launches(monkeypatch)
    result = service.open_in_cursor(tmp_path, config=LauncherConfig(ide="zed"))
    assert result["ok"] and result["ide"] == "Zed"
    assert launched == [["C:/ide/zed.exe", str(tmp_path.resolve())]]


def test_visual_studio_gets_the_one_solution_in_a_folder(tmp_path: Path) -> None:
    solution = _solution(tmp_path)
    assert ide_projects.open_arguments("visualstudio", solution.parent) == [str(solution)]
    _solution(tmp_path, ".slnx")  # two: let Visual Studio show the folder
    assert ide_projects.open_arguments("visualstudio", solution.parent) == [str(solution.parent)]


def test_each_ide_gets_a_form_of_the_project_it_reads(tmp_path: Path) -> None:
    solution = _solution(tmp_path)
    folder = str(solution.parent.resolve())
    assert ide_projects.open_arguments("rider", solution) == [str(solution)]
    assert ide_projects.open_arguments("vscode", solution) == [folder]
    two = tmp_path / "two.code-workspace"
    (tmp_path / "one").mkdir()
    (tmp_path / "other").mkdir()
    two.write_text(json.dumps({"folders": [{"path": "one"}, {"path": "other"}]}), encoding="utf-8")
    assert ide_projects.open_arguments("vscode", two) == [str(two)]
    assert ide_projects.open_arguments("zed", two) == [
        str((tmp_path / "one").resolve()),
        str((tmp_path / "other").resolve()),
    ]
    assert len(ide_projects.open_arguments("pycharm", two)) == 1
    project = tmp_path / "s.sublime-project"
    project.write_text(json.dumps({"folders": [{"path": "one"}]}), encoding="utf-8")
    assert ide_projects.open_arguments("sublime", project) == ["--project", str(project)]


def test_cursor_gets_the_folder_of_a_solution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = tmp_path / "Cursor.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(service, "find_cursor_executable", lambda config=None: str(exe))
    monkeypatch.setattr(ide_projects, "find_editor_program", lambda key: None)
    launched = _launches(monkeypatch)
    solution = _solution(tmp_path)
    config = LauncherConfig(project_ides={normalize_project_path(solution): "cursor"})
    assert service.open_in_cursor(solution, config=config)["ok"]
    assert launched[0][-1] == str(solution.parent.resolve())


@pytest.mark.parametrize(("program", "gets_the_folder"), [("Code.exe", True), ("devenv.exe", False), ("my.exe", False)])
def test_an_ide_program_gets_a_form_of_the_project_it_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, program: str, gets_the_folder: bool
) -> None:
    exe = tmp_path / program
    exe.write_bytes(b"")
    launched = _launches(monkeypatch)
    solution = _solution(tmp_path)
    assert service.open_in_cursor(solution, config=LauncherConfig(cursor_executable=str(exe)))["ok"]
    expected = solution.parent if gets_the_folder else solution
    assert launched[0][-1] == str(expected.resolve())


@pytest.mark.skipif(sys.platform != "win32", reason="cmd.exe")
def test_a_script_launcher_refuses_a_path_cmd_would_run(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(ide_projects, "find_editor_program", lambda key: "C:\\ide\\idea.cmd")
    launched = _launches(monkeypatch)
    odd = tmp_path / "a&calc"
    odd.mkdir()
    result = service.open_in_cursor(odd, config=LauncherConfig(ide="idea"))
    assert result["ok"] is False and launched == []


# --- finding programs ---------------------------------------------------------


@pytest.mark.skipif(sys.platform != "win32", reason="Windows folder layout")
def test_vscode_is_started_by_its_program_not_its_script(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = home / "vs"
    (app / "bin").mkdir(parents=True)
    (app / "Code.exe").write_bytes(b"")
    (app / "bin" / "code.cmd").write_bytes(b"")
    monkeypatch.setenv("PATH", str(app / "bin"))
    monkeypatch.setenv("PATHEXT", ".EXE;.CMD")
    assert Path(ide_projects.find_editor_program("vscode")) == app / "Code.exe"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows folder layout")
def test_a_jetbrains_ide_is_found_in_its_newest_folder(home: Path) -> None:
    for version in ("2025.3", "2026.2"):
        folder = home / "ProgramFiles" / "JetBrains" / f"PyCharm {version}" / "bin"
        folder.mkdir(parents=True)
        (folder / "pycharm64.exe").write_bytes(b"")
    assert "2026.2" in ide_projects.find_editor_program("pycharm")
    assert ide_projects.find_editor_program("goland") is None


# --- saved choices ------------------------------------------------------------


def test_the_choices_are_saved_and_forgotten_with_the_link(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr("hive_planner.launcher.config.config_path", lambda: tmp_path / "launcher.json")
    project = tmp_path / "p"
    project.mkdir()
    key = normalize_project_path(project)
    config = LauncherConfig(ide="zed", recent_projects=[key], project_ides={key: "vscode"})
    save_config(config)
    loaded = load_config()
    assert loaded.ide == "zed" and loaded.project_ides == {key: "vscode"}
    loaded.remove_recent_project(project)
    assert loaded.project_ides == {}


@pytest.mark.parametrize(
    "text",
    ['{"folders": 5}', '{"folders": true}', "[" * 100000, '{"folders": [{"path": "' + "a" * 40000 + '"}]}'],
    ids=["number", "true", "nested", "long-path"],
)
def test_a_damaged_project_file_gives_no_folders(tmp_path: Path, text: str) -> None:
    from hive_planner.launcher.service import read_code_workspace_folders

    file = tmp_path / "x.code-workspace"
    file.write_text(text, encoding="utf-8")
    assert read_code_workspace_folders(file) == []
