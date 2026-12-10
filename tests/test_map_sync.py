from __future__ import annotations

import textwrap
from pathlib import Path

from hive_planner.config import RepoPaths
from hive_planner.map_sync import (
    discover_src_modules,
    discover_test_mappings,
    import_module_to_src_path,
    sync_impact_maps,
)


def _write_src_module(paths: RepoPaths, rel: str, body: str) -> None:
    target = paths.root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")


def _write_test(paths: RepoPaths, name: str, body: str) -> None:
    target = paths.root / "tests" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(textwrap.dedent(body), encoding="utf-8")


def _write_project_map(paths: RepoPaths, content: str) -> None:
    ci = paths.root / "docs" / "change-impact"
    ci.mkdir(parents=True, exist_ok=True)
    (ci / "project-map.md").write_text(content, encoding="utf-8")


def _write_test_map(paths: RepoPaths, content: str) -> None:
    ci = paths.root / "docs" / "change-impact"
    ci.mkdir(parents=True, exist_ok=True)
    (ci / "test-map.md").write_text(content, encoding="utf-8")


def test_import_module_to_src_path() -> None:
    assert import_module_to_src_path("hive_planner.emitter") == "src/hive_planner/emitter.py"
    assert import_module_to_src_path("hive_planner.normalizers.pdf") == "src/hive_planner/normalizers/pdf.py"
    assert import_module_to_src_path("other.mod") is None


def test_import_module_to_src_path_resolves_package_init(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    pkg = paths.root / "src" / "hive_planner"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    normalizers = pkg / "normalizers"
    normalizers.mkdir()
    (normalizers / "__init__.py").write_text("", encoding="utf-8")

    assert (
        import_module_to_src_path("hive_planner", repo_root=paths.root)
        == "src/hive_planner/__init__.py"
    )
    assert (
        import_module_to_src_path("hive_planner.normalizers", repo_root=paths.root)
        == "src/hive_planner/normalizers/__init__.py"
    )
    assert import_module_to_src_path("hive_planner.missing", repo_root=paths.root) is None


def test_discover_maps_package_submodule_import(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    pkg = paths.root / "src" / "hive_planner" / "normalizers"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "pdf.py").write_text("pass\n", encoding="utf-8")
    _write_test(paths, "test_pkg.py", "from hive_planner.normalizers import pdf\n")
    mapping = discover_test_mappings(paths)
    assert "tests/test_pkg.py" in mapping["src/hive_planner/normalizers/pdf.py"]


def test_discover_src_modules(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/foo.py", '"""Foo module."""\n')
    _write_src_module(paths, "src/hive_planner/bar/__init__.py", "")
    _write_src_module(paths, "src/hive_planner/bar/baz.py", "x = 1\n")
    _write_src_module(paths, "src/hive_code_planner/app.py", "pass\n")
    modules = discover_src_modules(paths)
    assert "src/hive_planner/foo.py" in modules
    assert "src/hive_planner/bar/baz.py" in modules
    assert "src/hive_planner/bar/__init__.py" not in modules
    assert "src/hive_code_planner/app.py" in modules


def test_discover_src_modules_does_not_enter_a_cloud_placeholder_folder(tmp_path: Path) -> None:
    """Operator decision 2026-12-07 (spec R9): a scan stays on this device."""
    import pytest

    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/local.py", "x = 1\n")
    _write_src_module(paths, "src/hive_planner/cloud/remote.py", "x = 1\n")
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr("hive_planner.map_sync._is_reparse_dir", lambda path: path.name == "cloud")
    try:
        assert discover_src_modules(paths) == ["src/hive_planner/local.py"]
    finally:
        monkeypatch.undo()
    assert discover_src_modules(paths) == ["src/hive_planner/cloud/remote.py", "src/hive_planner/local.py"]


def test_map_sync_uses_the_one_shared_link_check() -> None:
    from hive_planner import fs_links, map_sync

    assert map_sync._is_reparse_dir is fs_links.is_reparse_dir


def test_discover_src_modules_does_not_loop_on_a_directory_junction(tmp_path: Path) -> None:
    import subprocess

    import pytest

    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/foo.py", '"""Foo module."""\n')
    link = tmp_path / "src" / "hive_planner" / "again"
    created = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(tmp_path / "src" / "hive_planner")],
        capture_output=True,
        text=True,
    )
    if created.returncode != 0:
        pytest.skip("directory junction is not permitted")

    modules = discover_src_modules(paths)
    assert modules == ["src/hive_planner/foo.py"]


def test_discover_src_modules_skips_files_behind_an_outward_junction(tmp_path: Path) -> None:
    import subprocess

    import pytest

    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/foo.py", '"""Foo module."""\n')
    outside = tmp_path / "not-src"
    outside.mkdir()
    (outside / "secret.py").write_text("x = 1\n", encoding="utf-8")
    link = tmp_path / "src" / "hive_planner" / "linked"
    created = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
        capture_output=True,
        text=True,
    )
    if created.returncode != 0:
        pytest.skip("directory junction is not permitted")

    modules = discover_src_modules(paths)
    assert modules == ["src/hive_planner/foo.py"]


def test_sync_preserves_other_src_package_rows(tmp_path: Path) -> None:
    """Existing src/** rows outside rediscovered packages must not be dropped."""
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/emitter.py", '"""Emitter."""\n')
    _write_project_map(
        paths,
        "# Project Map\n\n"
        "| Module | Role | Spec / Delta deps |\n"
        "|--------|------|-------------------|\n"
        "| `src/hive_code_planner/__init__.py` | App package stub | `bootstrap` |\n"
        "| `src/other_pkg/orphan.py` | Curated orphan | `manual` |\n",
    )
    _write_test_map(
        paths,
        "# Test Map\n\n| Source module | Tests |\n|---------------|-------|\n"
        "| `src/hive_code_planner/__init__.py` | `tests/test_placeholder.py` |\n"
        "| `src/other_pkg/orphan.py` | `tests/test_orphan.py` |\n",
    )
    sync_impact_maps(paths)
    project_map = (paths.root / "docs" / "change-impact" / "project-map.md").read_text(
        encoding="utf-8"
    )
    test_map = (paths.root / "docs" / "change-impact" / "test-map.md").read_text(
        encoding="utf-8"
    )
    assert "src/hive_code_planner/__init__.py" in project_map
    assert "App package stub" in project_map
    assert "src/other_pkg/orphan.py" in project_map
    assert "src/hive_planner/emitter.py" in project_map
    assert "`tests/test_placeholder.py`" in test_map
    assert "`tests/test_orphan.py`" in test_map


def test_discover_test_mappings(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/emitter.py", "def select_chunks(): pass\n")
    _write_src_module(paths, "src/hive_planner/config.py", "class RepoPaths: pass\n")
    _write_test(
        paths,
        "test_sample.py",
        """
        from hive_planner.emitter import select_chunks
        from hive_planner import config
        """,
    )
    mapping = discover_test_mappings(paths)
    assert "tests/test_sample.py" in mapping["src/hive_planner/emitter.py"]
    assert "tests/test_sample.py" in mapping["src/hive_planner/config.py"]


def test_discover_test_mappings_for_a_bootstrapped_project_package(tmp_path: Path) -> None:
    """A project whose src package is not hive_planner still maps its own tests."""
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/demo/core.py", "def select(): pass\n")
    _write_src_module(paths, "src/demo/util/__init__.py", "")
    _write_test(
        paths,
        "test_core.py",
        """
        from demo.core import select
        import demo.util
        """,
    )
    mapping = discover_test_mappings(paths)
    assert "tests/test_core.py" in mapping["src/demo/core.py"]
    assert "tests/test_core.py" in mapping["src/demo/util/__init__.py"]


def test_sync_links_tests_in_a_bootstrapped_project(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/demo/core.py", '"""Core module."""\n')
    _write_test(paths, "test_core.py", "from demo.core import select\n")

    report = sync_impact_maps(paths)

    test_map = (paths.root / "docs" / "change-impact" / "test-map.md").read_text(
        encoding="utf-8"
    )
    assert "| `src/demo/core.py` | `tests/test_core.py` |" in test_map
    assert "src/demo/core.py" in report.test_added
    assert not any("no mapped tests" in w for w in report.warnings)


def test_sync_dry_run_does_not_write(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/newmod.py", "pass\n")
    _write_project_map(
        paths,
        "# Project Map\n\n| Module | Role | Spec / Delta deps |\n|--------|------|-------------------|\n",
    )
    _write_test_map(
        paths,
        "# Test Map\n\n| Source module | Tests |\n|---------------|-------|\n",
    )
    report = sync_impact_maps(paths, dry_run=True)
    assert "src/hive_planner/newmod.py" in report.project_added
    assert not (paths.root / "docs" / "change-impact" / "project-map.md").read_text().count("newmod")


def test_sync_preserves_manual_project_rows(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/emitter.py", '"""Auto role."""\n')
    _write_project_map(
        paths,
        "# Project Map\n\n"
        "| Module | Role | Spec / Delta deps |\n"
        "|--------|------|-------------------|\n"
        "| `docs/delta/*.md` | Primary planning truth | `context.delta` |\n"
        "| `src/hive_planner/emitter.py` | Curated emitter role | `context.cartridge` |\n",
    )
    _write_test_map(
        paths,
        "# Test Map\n\n| Source module | Tests |\n|---------------|-------|\n"
        "| `src/hive_planner/emitter.py` | `tests/test_manual.py` |\n",
    )
    sync_impact_maps(paths)
    content = (paths.root / "docs" / "change-impact" / "project-map.md").read_text(encoding="utf-8")
    assert "Primary planning truth" in content
    assert "Curated emitter role" in content
    assert "Auto role" not in content


def test_sync_merges_test_imports(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/emitter.py", "pass\n")
    _write_test(paths, "test_auto.py", "from hive_planner.emitter import select_chunks\n")
    _write_test_map(
        paths,
        "# Test Map\n\n| Source module | Tests |\n|---------------|-------|\n"
        "| `src/hive_planner/emitter.py` | `tests/test_manual.py` |\n",
    )
    _write_project_map(
        paths,
        "# Project Map\n\n| Module | Role | Spec / Delta deps |\n|--------|------|-------------------|\n",
    )
    sync_impact_maps(paths)
    test_map = (paths.root / "docs" / "change-impact" / "test-map.md").read_text(encoding="utf-8")
    assert "`tests/test_manual.py`" in test_map
    assert "`tests/test_auto.py`" in test_map


def test_sync_adds_missing_src_module(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/discovery.py", '"""Discovery helpers."""\n')
    _write_project_map(
        paths,
        "# Project Map\n\n| Module | Role | Spec / Delta deps |\n|--------|------|-------------------|\n",
    )
    _write_test_map(
        paths,
        "# Test Map\n\n| Source module | Tests |\n|---------------|-------|\n",
    )
    report = sync_impact_maps(paths)
    assert "src/hive_planner/discovery.py" in report.project_added
    project_map = (paths.root / "docs" / "change-impact" / "project-map.md").read_text(encoding="utf-8")
    assert "Discovery helpers" in project_map


def test_sync_preserves_footer_after_table(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/foo.py", "pass\n")
    _write_project_map(
        paths,
        "# Project Map\n\n"
        "| Module | Role | Spec / Delta deps |\n"
        "|--------|------|-------------------|\n\n"
        "## How to edit\n\n"
        "Keep manual rows above auto-sync.\n",
    )
    _write_test_map(
        paths,
        "# Test Map\n\n| Source module | Tests |\n|---------------|-------|\n",
    )
    sync_impact_maps(paths)
    content = (paths.root / "docs" / "change-impact" / "project-map.md").read_text(encoding="utf-8")
    assert "Keep manual rows above auto-sync" in content
    assert "src/hive_planner/foo.py" in content


def test_sync_escapes_pipe_in_table_cells(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/piped.py", '"""Role | with pipe."""\n')
    _write_project_map(
        paths,
        "# Project Map\n\n| Module | Role | Spec / Delta deps |\n|--------|------|-------------------|\n",
    )
    _write_test_map(
        paths,
        "# Test Map\n\n| Source module | Tests |\n|---------------|-------|\n",
    )
    sync_impact_maps(paths)
    content = (paths.root / "docs" / "change-impact" / "project-map.md").read_text(encoding="utf-8")
    assert "Role \\| with pipe" in content


def test_discover_test_mappings_in_subdirs(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/config.py", "class RepoPaths: pass\n")
    nested = paths.root / "tests" / "integration"
    nested.mkdir(parents=True)
    (nested / "test_nested.py").write_text(
        "from hive_planner.config import RepoPaths\n",
        encoding="utf-8",
    )
    mapping = discover_test_mappings(paths)
    assert "tests/integration/test_nested.py" in mapping["src/hive_planner/config.py"]


def test_utf16_test_file_and_project_map_still_sync(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/config.py", '"""Config holder."""\n')
    test_path = paths.root / "tests" / "test_config.py"
    test_path.parent.mkdir(parents=True)
    test_path.write_text("from hive_planner.config import RepoPaths\n", encoding="utf-16")
    project = (
        "# Project Map\n\n"
        "| Module | Role | Spec / Delta deps |\n"
        "|--------|------|-------------------|\n"
        "| `src/hive_planner/config.py` | Kept role | `docs/specs/config/` |\n"
    )
    target = paths.root / "docs" / "change-impact" / "project-map.md"
    target.parent.mkdir(parents=True)
    target.write_text(project, encoding="utf-16")
    _write_test_map(
        paths,
        "# Test Map\n\n| Source module | Tests |\n|---------------|-------|\n",
    )

    sync_impact_maps(paths)

    project_text = target.read_text(encoding="utf-8")
    test_text = (paths.root / "docs" / "change-impact" / "test-map.md").read_text(encoding="utf-8")
    assert "Kept role" in project_text
    assert "tests/test_config.py" in test_text


def test_sync_blank_docstring_uses_filename_and_keeps_real_role(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/blank.py", '"""\n"""\n')
    _write_src_module(paths, "src/hive_planner/noted.py", '"""Keeps the first line.\n"""\n')
    report = sync_impact_maps(paths)
    project_map = (paths.root / "docs" / "change-impact" / "project-map.md").read_text(encoding="utf-8")
    assert "src/hive_planner/blank.py" in report.project_added
    assert "src/hive_planner/noted.py" in report.project_added
    assert "Keeps the first line." in project_map
    assert "| `src/hive_planner/blank.py` | blank | (auto-sync) |" in project_map


def test_sync_does_not_double_escape_a_pipe_in_a_role(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/split.py", '"""Split a | b.\n"""\n')
    _write_project_map(
        paths,
        "# Project Map\n\n| Module | Role | Spec / Delta deps |\n|--------|------|-------------------|\n",
    )
    _write_test_map(
        paths,
        "# Test Map\n\n| Source module | Tests |\n|---------------|-------|\n",
    )

    sync_impact_maps(paths)
    sync_impact_maps(paths)

    project_map = (paths.root / "docs" / "change-impact" / "project-map.md").read_text(encoding="utf-8")
    assert "| `src/hive_planner/split.py` | Split a \\| b. | (auto-sync) |" in project_map
    assert "\\\\|" not in project_map


def test_bom_test_file_still_maps_its_import(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/emitter.py", "def select_chunks(): pass\n")
    test_file = paths.root / "tests" / "test_bom.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_bytes(b"\xef\xbb\xbf" + b"from hive_planner.emitter import select_chunks\n")

    mapping = discover_test_mappings(paths)

    assert "tests/test_bom.py" in mapping["src/hive_planner/emitter.py"]


def test_undecodable_test_file_does_not_abort_sync(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/emitter.py", "def select_chunks(): pass\n")
    _write_test(paths, "test_ok.py", "from hive_planner.emitter import select_chunks\n")
    bad = paths.root / "tests" / "test_bad.py"
    bad.write_bytes(b"from hive_planner.emitter import select_chunks\n\xff\n")
    _write_project_map(
        paths,
        "# Project Map\n\n| Module | Role | Spec / Delta deps |\n|--------|------|-------------------|\n",
    )
    _write_test_map(
        paths,
        "# Test Map\n\n| Source module | Tests |\n|---------------|-------|\n",
    )

    report = sync_impact_maps(paths)

    assert "src/hive_planner/emitter.py" in report.test_added
    test_map = (paths.root / "docs" / "change-impact" / "test-map.md").read_text(encoding="utf-8")
    assert "tests/test_ok.py" in test_map


def test_undecodable_project_map_is_not_rewritten(tmp_path: Path) -> None:
    import pytest

    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/emitter.py", "pass\n")
    project = paths.root / "docs" / "change-impact" / "project-map.md"
    project.parent.mkdir(parents=True)
    raw = bytearray(b"# Project Map\n\n| `src/kept.py` | keep me | deps |\n")
    raw[1] = 0xFF
    project.write_bytes(bytes(raw))
    before = project.read_bytes()

    with pytest.raises(UnicodeError):
        sync_impact_maps(paths)

    assert project.read_bytes() == before


def test_sync_keeps_a_note_row_and_the_rows_after_it(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    _write_src_module(paths, "src/hive_planner/emitter.py", "pass\n")
    _write_test(paths, "test_auto.py", "from hive_planner.emitter import select_chunks\n")
    _write_project_map(
        paths,
        "# Project Map\n\n| Module | Role | Spec / Delta deps |\n|--------|------|-------------------|\n",
    )
    note = "| `.cursor/hooks/*.py` + hive-continual-learning stop hook | `tests/test_cursor_hooks_compat.py` |"
    _write_test_map(
        paths,
        "# Test Map\n\n"
        "| Source module | Tests |\n"
        "|---------------|-------|\n"
        "| `src/hive_planner/emitter.py` | `tests/test_manual.py` |\n"
        f"{note}\n"
        "| `docs/delta/*.md` | `tests/test_delta.py` |\n",
    )

    sync_impact_maps(paths)
    test_map = (paths.root / "docs" / "change-impact" / "test-map.md").read_text(encoding="utf-8")

    assert note in test_map
    assert "`tests/test_manual.py`" in test_map
    assert "`tests/test_auto.py`" in test_map
    assert "`tests/test_delta.py`" in test_map
    assert test_map.index(note) < test_map.index("##") if "##" in test_map else True
    table = test_map.split("##")[0]
    assert note in table
    assert "`docs/delta/*.md`" in table
