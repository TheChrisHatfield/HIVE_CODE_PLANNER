"""Guard: one home per helper (spec module-consolidation R3, R4).

A helper that two modules need lives in one of them, or in ``text_files`` / ``fs_links``,
and the other imports it under its old private name. These tests fail when a copy comes
back, and when a file that is copied into other projects starts to need the package.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PACKAGE = REPO / "src" / "hive_planner"

# Copied into other projects and run there without the package, so each keeps its own helpers.
STANDALONE_FILES = {"agnostic_loop.py", "bug_hunt_continue.py", "sandbox_rank_detect.py"}
# Deployed as files, never imported from the package.
TEMPLATE_DIRS = {"vendor_templates", "bootstrap_templates", "browser_extension"}
# Bodies that match but are separate things. One entry per group: the names, then the reason.
ALLOWED_SHARED_BODIES: dict[frozenset[str], str] = {
    frozenset({"implementation_loop._read_command_source", "spec_drift._read_saved_text"}): (
        "Same 'read or empty string' wrapper over the two decoders (read_text and "
        "read_text_strict). Spec R5 keeps both decoders, so the wrappers stay apart."
    ),
}
# A body counts once it holds this many statements after the docstring, nested ones included.
# One- and two-statement helpers stay local: an import cycle costs more than they do.
MIN_STATEMENTS = 3

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


def _package_files() -> list[Path]:
    files = []
    for path in sorted(PACKAGE.rglob("*.py")):
        parts = set(path.relative_to(PACKAGE).parts)
        if parts & TEMPLATE_DIRS or "__pycache__" in parts:
            continue
        files.append(path)
    return files


def _module_name(path: Path) -> str:
    return ".".join(path.relative_to(PACKAGE).with_suffix("").parts)


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _body(function: FunctionNode) -> list[ast.stmt]:
    body = function.body
    first = body[0] if body else None
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return body[1:]
    return body


def _statement_count(function: FunctionNode) -> int:
    return sum(isinstance(node, ast.stmt) for stmt in _body(function) for node in ast.walk(stmt))


def _body_dump(function: FunctionNode) -> str:
    """Parameter names and body. Annotations are left out, so a typed copy still matches."""
    args = function.args
    names = [arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
    names += [extra.arg for extra in (args.vararg, args.kwarg) if extra is not None]
    return ",".join(names) + "|" + "".join(ast.dump(node) for node in _body(function))


def _top_level_function(tree: ast.Module, name: str) -> FunctionNode:
    found = [node for node in tree.body if isinstance(node, FunctionNode) and node.name == name]
    assert len(found) == 1, f"expected one top-level def {name}, found {len(found)}"
    return found[0]


def _constant(tree: ast.Module, name: str) -> object:
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} is not assigned at module level")


def _shared_bodies() -> list[list[str]]:
    """Groups of ``module.function`` names whose bodies are the same in two or more modules."""
    owners: dict[str, list[str]] = defaultdict(list)
    for path in _package_files():
        if path.name in STANDALONE_FILES:
            continue
        for node in _parse(path).body:
            if isinstance(node, FunctionNode) and _statement_count(node) >= MIN_STATEMENTS:
                owners[_body_dump(node)].append(f"{_module_name(path)}.{node.name}")
    groups = []
    for names in owners.values():
        if len({name.rsplit(".", 1)[0] for name in names}) > 1:
            groups.append(sorted(names))
    return sorted(groups)


def _module_level_imports(tree: ast.Module) -> list[ast.Import | ast.ImportFrom]:
    """Imports that run at import time, including ones nested in a top-level try or if."""
    found: list[ast.Import | ast.ImportFrom] = []

    def visit(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            if isinstance(child, (ast.Import, ast.ImportFrom)):
                found.append(child)
            visit(child)

    visit(tree)
    return found


def test_no_function_body_is_shared_by_two_modules() -> None:
    shared = [group for group in _shared_bodies() if frozenset(group) not in ALLOWED_SHARED_BODIES]

    assert not shared, (
        "The same function body is defined in more than one module:\n"
        + "\n".join("  " + ", ".join(group) for group in shared)
        + "\nKeep one definition and import it under the old name "
        "(see docs/specs/module-consolidation/spec.md R1)."
    )


def test_every_allowed_shared_body_still_exists() -> None:
    current = {frozenset(group) for group in _shared_bodies()}
    stale = [sorted(names) for names in ALLOWED_SHARED_BODIES if names not in current]

    assert not stale, f"Remove the exemption that no longer matches a shared body: {stale}"


@pytest.mark.parametrize("name", sorted(STANDALONE_FILES))
def test_standalone_file_does_not_import_the_package_at_module_level(name: str) -> None:
    offenders = []
    for node in _module_level_imports(_parse(PACKAGE / name)):
        modules = [node.module or ""] if isinstance(node, ast.ImportFrom) else [alias.name for alias in node.names]
        if any(module.split(".")[0] == "hive_planner" for module in modules):
            offenders.append(node.lineno)

    assert not offenders, (
        f"{name} is copied into projects that do not have hive_planner. "
        f"Move the import at line {offenders} inside the function that needs it, in a try block."
    )


def test_standalone_list_matches_the_portable_spec() -> None:
    spec = (REPO / "packaging" / "hive_planner_portable.spec").read_text(encoding="utf-8")
    # A datas row: (str(pkg / "name.py"), "hive_planner"). The entry script is not one.
    shipped_as_source = set(re.findall(r'\(str\(pkg / "([A-Za-z0-9_]+\.py)"\), "hive_planner"\)', spec))

    assert shipped_as_source == STANDALONE_FILES


def test_stop_hook_process_check_matches_pid_check() -> None:
    hook = _parse(PACKAGE / "bug_hunt_continue.py")
    shared = _parse(PACKAGE / "pid_check.py")

    assert _body_dump(_top_level_function(hook, "_pid_alive")) == _body_dump(
        _top_level_function(shared, "pid_alive")
    ), "bug_hunt_continue._pid_alive must stay a copy of pid_check.pid_alive"
    for name in ("_STILL_ACTIVE", "_ACCESS_DENIED", "_PROCESS_QUERY_LIMITED_INFORMATION"):
        assert _constant(hook, name) == _constant(shared, name)


def test_copied_stop_hook_prints_json_without_the_package(tmp_path: Path) -> None:
    from hive_planner.bug_hunt import render_continue_hook

    isolated = [sys.executable, "-I", "-S"]
    probe = subprocess.run(
        [*isolated, "-c", "import hive_planner"], capture_output=True, text=True, cwd=tmp_path, check=False
    )
    if probe.returncode == 0:
        pytest.skip("this interpreter can import hive_planner without site-packages")
    hooks_dir = tmp_path / ".cursor" / "hooks"
    hooks_dir.mkdir(parents=True)
    # hooks.json marks tmp_path as the project root, so the hook does not look in a parent folder.
    (tmp_path / ".cursor" / "hooks.json").write_text('{"version": 1, "hooks": {}}', encoding="utf-8")
    hook = hooks_dir / "bug_hunt_continue.py"
    hook.write_text(render_continue_hook(), encoding="utf-8")

    done = subprocess.run(
        [*isolated, str(hook)], input="", capture_output=True, text=True, cwd=tmp_path, check=False, timeout=60
    )

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {}
