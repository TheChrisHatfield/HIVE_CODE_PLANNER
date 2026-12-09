"""Phase 4 of module-consolidation: `cli.main` is a parser, a table, and one handler per
command (spec R7).

These tests hold the shape. A new command that is added as a branch of `main`, or a
sub-command with no handler, fails here.
"""

from __future__ import annotations

import argparse
import inspect
from pathlib import Path

import pytest

from hive_planner import cli
from hive_planner.config import RepoPaths

EARLY = "mcp-serve"  # main runs it before it resolves the root


def _commands() -> set[str]:
    parser = cli._build_parser()
    actions = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    assert len(actions) == 1
    return set(actions[0].choices)


def test_every_command_has_one_handler_and_every_handler_has_a_command() -> None:
    assert set(cli._COMMANDS) | {EARLY} == _commands()
    assert EARLY not in cli._COMMANDS


@pytest.mark.parametrize("command", sorted(cli._COMMANDS))
def test_handler_is_named_for_its_command_and_takes_args_paths_root(command: str) -> None:
    handler = cli._COMMANDS[command]

    assert handler.__name__ == "_cmd_" + command.replace("-", "_")
    assert getattr(cli, handler.__name__) is handler
    assert list(inspect.signature(handler).parameters) == ["args", "paths", "root"]


def test_main_stays_small() -> None:
    """A command body belongs in its handler. `main` was 2,001 lines before the split."""
    assert len(inspect.getsource(cli.main).splitlines()) < 60
    assert list(inspect.signature(cli._cmd_mcp_serve).parameters) == []


def test_main_returns_what_the_handler_returns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def fake(args: argparse.Namespace, paths: RepoPaths, root: Path) -> int:
        seen.update(command=args.command, paths=paths, root=root)
        return 7

    monkeypatch.setitem(cli._COMMANDS, "status", fake)

    assert cli.main(["--root", str(tmp_path), "status"]) == 7
    assert seen == {"command": "status", "paths": RepoPaths(root=tmp_path.resolve()), "root": tmp_path.resolve()}


def test_main_returns_1_for_a_command_with_no_handler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(cli._COMMANDS, "status")

    assert cli.main(["--root", str(tmp_path), "status"]) == 1


def test_mcp_serve_runs_before_the_root_is_resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    """The MCP server must not print the root warning: its stdout is the protocol."""

    def no_root(_root: Path | None) -> tuple[Path, bool]:
        raise AssertionError("mcp-serve resolved the root")

    monkeypatch.setattr(cli, "resolve_root", no_root)
    monkeypatch.setattr(cli, "_cmd_mcp_serve", lambda: 5)

    assert cli.main([EARLY]) == 5


def test_a_missing_workspace_file_stops_before_any_handler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def never(args: argparse.Namespace, paths: RepoPaths, root: Path) -> int:
        raise AssertionError("the handler ran")

    monkeypatch.setitem(cli._COMMANDS, "status", never)

    assert cli.main(["--root", str(tmp_path / "gone.code-workspace"), "status"]) == 1
    assert "Workspace file not found" in capsys.readouterr().err


def test_a_workspace_file_resolves_to_its_folder_for_the_handler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = tmp_path / "project"
    project.mkdir()
    workspace = tmp_path / "hive.code-workspace"
    workspace.write_text('{"folders": [{"path": "project"}]}', encoding="utf-8")
    seen: list[Path] = []

    def fake(args: argparse.Namespace, paths: RepoPaths, root: Path) -> int:
        seen.extend([root, paths.root])
        return 0

    monkeypatch.setitem(cli._COMMANDS, "status", fake)

    assert cli.main(["--root", str(workspace), "status"]) == 0
    assert seen == [project.resolve(), project.resolve()]
