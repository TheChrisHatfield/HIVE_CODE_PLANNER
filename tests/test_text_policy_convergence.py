"""Phase 2 of module-consolidation: readers moved onto three shared policies (spec R5).

Each test here is a file that a reader misread, refused, or raised on before the move.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from hive_planner import text_files as tf

# (module, private name, shared function). The private name is what the module calls.
MOVED = [
    ("hive_planner.bootstrap", "_read_hooks_json_text", "read_text"),
    ("hive_planner.bug_hunt", "_read_hooks_json_text", "read_text"),
    ("hive_planner.implementation_loop", "_read_text", "read_text"),
    ("hive_planner.cl_migration", "_plugin_manifest_text", "read_text"),
    ("hive_planner.launcher.config", "_read_json_text", "read_text"),
    ("hive_planner.agent_handoff", "_read_text", "read_text_lf"),
    ("hive_planner.agents_memory", "_read_text", "read_text_lf"),
    ("hive_planner.cartridge_pack", "_read_json_text", "read_text_lf"),
    ("hive_planner.cartridge_promote", "_read_text", "read_text_lf"),
    ("hive_planner.map_sync", "_read_text", "read_text_lf"),
    ("hive_planner.translator", "_read_text", "read_text_lf"),
    ("hive_planner.normalizers.csv", "_read_text", "read_text_lf"),
    ("hive_planner.normalizers.html", "_read_text", "read_text_lf"),
    ("hive_planner.normalizers.text", "_read_text", "read_text_lf"),
    ("hive_planner.vendor_sync", "_read_json_text", "read_text_lf"),
    ("hive_planner.graph_store", "_decode_store_bytes", "decode_text_flagged"),
]


def _utf16_no_bom(text: str) -> bytes:
    return text.encode("utf-16-le")


@pytest.mark.parametrize(("module", "name", "shared"), MOVED)
def test_moved_reader_is_the_shared_function(module: str, name: str, shared: str) -> None:
    assert getattr(importlib.import_module(module), name) is getattr(tf, shared)


def test_cartridge_note_saved_as_utf16_without_a_bom_is_read(tmp_path: Path) -> None:
    from hive_planner.cartridge_adapt import _read_markdown

    note = tmp_path / "note.md"
    note.write_bytes(_utf16_no_bom("# Café\r\nbody\r\n"))

    assert _read_markdown(note) == "# Café\nbody\n"


def test_cartridge_note_cut_mid_character_is_skipped_not_raised(tmp_path: Path) -> None:
    from hive_planner.cartridge_adapt import _read_markdown

    note = tmp_path / "note.md"
    note.write_bytes(b"\xff\xfea")

    assert _read_markdown(note) is None
    assert _read_markdown(tmp_path / "missing.md") is None


def test_cl_candidates_saved_as_utf16_are_read_with_line_feeds(tmp_path: Path) -> None:
    from hive_planner.memory_routing import _read_candidates

    path = tmp_path / "cl-candidates.md"
    path.write_bytes(_utf16_no_bom("- café fact\r\n"))
    assert _read_candidates(path) == "- café fact\n"

    path.write_bytes(b"\xff\xfe" + _utf16_no_bom("- fact\r\n- next\r\n"))
    assert _read_candidates(path) == "- fact\n- next\n"


@pytest.mark.parametrize("raw", [b"\x80abc", b"\xff\xfea"])
def test_cl_candidates_that_are_not_text_raise_the_named_error(tmp_path: Path, raw: bytes) -> None:
    from hive_planner.memory_routing import _read_candidates

    path = tmp_path / "cl-candidates.md"
    path.write_bytes(raw)

    with pytest.raises(ValueError, match="cl-candidates.md could not be read"):
        _read_candidates(path)
    assert path.read_bytes() == raw


def test_project_pins_saved_as_utf16_without_a_bom_are_read(tmp_path: Path) -> None:
    from hive_planner.vendor_sync import PROJECT_PINS_REL, read_project_pins

    pins = tmp_path / PROJECT_PINS_REL
    pins.parent.mkdir(parents=True)
    pins.write_bytes(_utf16_no_bom('{"schema": 1}'))
    assert read_project_pins(tmp_path) == {"schema": 1}

    # Neither encoding: refused, not decoded as UTF-16 into other characters.
    pins.write_bytes("café!".encode("latin-1") + b"x")
    assert read_project_pins(tmp_path) is None


def test_overlay_rev_marker_saved_with_crlf_still_equals_the_rendered_rev(tmp_path: Path) -> None:
    from hive_planner.vendor_sync import _read_json_text

    marker = tmp_path / ".hive-overlay-rev"
    marker.write_bytes(b"rev-7\r\n")

    assert _read_json_text(marker) == "rev-7\n"


def test_graph_store_append_keeps_rows_of_a_utf16_store_without_a_bom(tmp_path: Path) -> None:
    from hive_planner.graph_store import _append_jsonl, _read_jsonl

    store = tmp_path / "nodes.jsonl"
    first = {"id": "a", "label": "café"}
    store.write_bytes(_utf16_no_bom(json.dumps(first, ensure_ascii=False) + "\r\n"))

    _append_jsonl(store, [{"id": "b"}])

    rows, warnings = _read_jsonl(store)
    assert rows == [first, {"id": "b"}]
    assert warnings == []
    assert tf.is_plain_utf8(store)


def test_graph_store_append_still_refuses_bytes_that_are_not_text(tmp_path: Path) -> None:
    from hive_planner.graph_store import GraphStoreError, _append_jsonl

    store = tmp_path / "nodes.jsonl"
    store.write_bytes(b"\x80abc\n")

    with pytest.raises(GraphStoreError, match="not UTF-8 or UTF-16"):
        _append_jsonl(store, [{"id": "b"}])
    assert store.read_bytes() == b"\x80abc\n"


def test_workspace_file_saved_as_utf16_with_a_non_ascii_folder_lists_it(tmp_path: Path) -> None:
    from hive_planner.launcher.service import read_code_workspace_folders

    workspace = tmp_path / "hive.code-workspace"
    workspace.write_bytes(_utf16_no_bom('{"folders": [{"path": "café"}]}'))

    assert read_code_workspace_folders(workspace) == [(tmp_path / "café").resolve()]


@pytest.mark.parametrize("raw", [b"\x80abc", b"\xff\xfea", b""])
def test_workspace_file_that_is_not_text_lists_no_folders(tmp_path: Path, raw: bytes) -> None:
    from hive_planner.launcher.service import read_code_workspace_folders

    workspace = tmp_path / "hive.code-workspace"
    workspace.write_bytes(raw)

    assert read_code_workspace_folders(workspace) == []
    assert read_code_workspace_folders(tmp_path / "missing.code-workspace") == []


def test_manifest_saved_as_utf16_without_a_bom_is_read_and_rewritten_as_utf8(tmp_path: Path) -> None:
    from hive_planner.launcher.service import _load_json_object

    manifest = tmp_path / "manifest.json"
    manifest.write_bytes(_utf16_no_bom('{"name": "café",\r\n "n": 1}'))

    assert _load_json_object(manifest) == {"name": "café", "n": 1}
    assert manifest.read_bytes() == '{"name": "café",\n "n": 1}'.encode("utf-8")


def test_manifest_already_utf8_is_read_and_left_as_saved(tmp_path: Path) -> None:
    from hive_planner.launcher.service import _load_json_object

    manifest = tmp_path / "manifest.json"
    saved = b'\xef\xbb\xbf{"n": 1}\r\n'
    manifest.write_bytes(saved)

    assert _load_json_object(manifest) == {"n": 1}
    assert manifest.read_bytes() == saved


@pytest.mark.parametrize("raw", [_utf16_no_bom("[1, 2]"), _utf16_no_bom("{not json"), b"\x80abc", b"\xff\xfea"])
def test_manifest_that_is_not_a_json_object_returns_none_and_is_left_alone(tmp_path: Path, raw: bytes) -> None:
    from hive_planner.launcher.service import _load_json_object

    manifest = tmp_path / "manifest.json"
    manifest.write_bytes(raw)

    assert _load_json_object(manifest) is None
    assert manifest.read_bytes() == raw
    assert _load_json_object(tmp_path / "missing.json") is None


def test_popup_points_saved_as_utf16_without_a_bom_are_read(tmp_path: Path) -> None:
    from hive_planner.launcher.popup_placement import _read_points

    path = tmp_path / "popups.json"
    path.write_bytes(_utf16_no_bom('{"Settings": {"x": 10, "y": 20}}'))
    assert _read_points(path) == {"Settings": (10, 20)}

    path.write_bytes(b"\x80abc")
    assert _read_points(path) == {}


def test_bug_hunt_overlay_saved_with_crlf_is_installed_with_line_feeds(tmp_path: Path) -> None:
    from hive_planner.bug_hunt import OVERLAY_REL, _read_repo_overlay

    overlay = tmp_path / OVERLAY_REL
    overlay.parent.mkdir(parents=True)
    overlay.write_bytes(b"line one\r\nline two\r\n")

    assert _read_repo_overlay(tmp_path) == "\nline one\nline two\n"


def test_build_file_saved_as_utf16_with_a_non_ascii_character_is_read(tmp_path: Path) -> None:
    from hive_planner.implementation_loop import _read_command_source

    build = tmp_path / "pyproject.toml"
    build.write_bytes(_utf16_no_bom('[project]\nname = "café"\n'))

    assert _read_command_source(build) == '[project]\nname = "café"\n'


def test_plugin_named_with_a_non_ascii_character_is_not_taken_for_a_missing_name(tmp_path: Path) -> None:
    """A missing name marks the tree as removable. An unread name used to count as missing."""
    from hive_planner.cl_migration import _plugin_name

    manifest = tmp_path / ".cursor-plugin" / "plugin.json"
    manifest.parent.mkdir()
    manifest.write_bytes(_utf16_no_bom('{"name": "café-tools"}'))

    assert _plugin_name(tmp_path) == "café-tools"


def test_manual_source_map_saved_as_utf16_without_a_bom_is_kept(tmp_path: Path) -> None:
    """The manual flag was not seen in this encoding, so the next emit overwrote the file."""
    from hive_planner.cartridge_pack import _should_skip_source_map

    target = tmp_path / "source-map.json"
    target.write_bytes(_utf16_no_bom('{"_manual": true}'))

    skip, _reason = _should_skip_source_map(target, force=False)

    assert skip is True
