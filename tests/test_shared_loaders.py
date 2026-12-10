"""Phase 3 of module-consolidation: one JSON-object loader, one overlay reader, one
installer root resolver (spec R6).

Each adopter test is a file that its loader skipped, crashed on, or read alone before the move.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from hive_planner import text_files as tf
from hive_planner.config import RepoPaths, resolve_project_dir

OBJECT = {"feature": "café-lane", "rows": [{"id": 1}]}
OBJECT_TEXT = json.dumps(OBJECT, ensure_ascii=False)

ENCODINGS = {
    "utf8": OBJECT_TEXT.encode("utf-8"),
    "utf8_bom": b"\xef\xbb\xbf" + OBJECT_TEXT.encode("utf-8"),
    "utf16_le_bom": b"\xff\xfe" + OBJECT_TEXT.encode("utf-16-le"),
    "utf16_be_bom": b"\xfe\xff" + OBJECT_TEXT.encode("utf-16-be"),
    "utf16_le_no_bom": OBJECT_TEXT.encode("utf-16-le"),
}

NOT_AN_OBJECT = {
    "list": b"[1, 2]",
    "number": b"5",
    "string": b'"x"',
    "null": b"null",
    "truncated": b'{"feature": "lane"',
    "empty": b"",
    "not_text": b"\x80abc",
    "cut_mid_character": b"\xff\xfea",
    "nested_too_deep_list": b"[" * 6000 + b"]" * 6000,
    "nested_too_deep_object": b'{"a":' * 6000 + b"1" + b"}" * 6000,
}

# (module, private name). The private name is what the module calls.
ALIASED = [
    ("hive_planner.implementation_loop", "_read_json"),
    ("hive_planner.wiring_audit", "_load_attestation"),
    ("hive_planner.launcher.cursor_chat_delivery", "_read_json_object"),
]


# ---- read_json_object


@pytest.mark.parametrize("name", sorted(ENCODINGS))
def test_read_json_object_reads_an_object_in_every_supported_encoding(tmp_path: Path, name: str) -> None:
    path = tmp_path / "state.json"
    path.write_bytes(ENCODINGS[name])

    assert tf.read_json_object(path) == OBJECT


@pytest.mark.parametrize("name", sorted(NOT_AN_OBJECT))
def test_read_json_object_returns_none_and_leaves_the_file_alone(tmp_path: Path, name: str) -> None:
    path = tmp_path / "state.json"
    path.write_bytes(NOT_AN_OBJECT[name])

    assert tf.read_json_object(path) is None
    assert path.read_bytes() == NOT_AN_OBJECT[name]


def test_read_json_object_returns_none_for_a_missing_file_and_for_a_folder(tmp_path: Path) -> None:
    folder = tmp_path / "state.json"
    folder.mkdir()

    assert tf.read_json_object(tmp_path / "missing.json") is None
    assert tf.read_json_object(folder) is None


def test_read_json_object_returns_an_empty_object_as_an_object(tmp_path: Path) -> None:
    """An empty object is a real answer. A caller that wants a default writes ``or {}``."""
    path = tmp_path / "state.json"
    path.write_bytes(b"{}")

    assert tf.read_json_object(path) == {}
    assert tf.read_json_object(path) is not None


@pytest.mark.parametrize(("module", "name"), ALIASED)
def test_aliased_loader_is_the_shared_function(module: str, name: str) -> None:
    assert getattr(importlib.import_module(module), name) is tf.read_json_object


# ---- read_overlay_block


def test_read_overlay_block_wraps_the_stripped_text_in_two_line_feeds(tmp_path: Path) -> None:
    path = tmp_path / "overlay.md"
    path.write_bytes(b"\r\n  line one\r\nline two  \r\n\r\n")

    assert tf.read_overlay_block(path) == "\nline one\nline two\n"


def test_read_overlay_block_reads_utf16_without_a_bom(tmp_path: Path) -> None:
    path = tmp_path / "overlay.md"
    path.write_bytes("café rule\r\n".encode("utf-16-le"))

    assert tf.read_overlay_block(path) == "\ncafé rule\n"


@pytest.mark.parametrize("raw", [b"", b" \r\n\t\n", b"\x80abc", b"\xff\xfea"])
def test_read_overlay_block_is_empty_for_a_file_with_no_usable_text(tmp_path: Path, raw: bytes) -> None:
    path = tmp_path / "overlay.md"
    path.write_bytes(raw)

    assert tf.read_overlay_block(path) == ""


def test_read_overlay_block_is_empty_for_a_missing_file_and_for_a_folder(tmp_path: Path) -> None:
    folder = tmp_path / "overlay.md"
    folder.mkdir()

    assert tf.read_overlay_block(tmp_path / "missing.md") == ""
    assert tf.read_overlay_block(folder) == ""


@pytest.mark.parametrize("module", ["hive_planner.bug_hunt", "hive_planner.ground_truth_mine"])
def test_installer_overlay_is_the_shared_block(tmp_path: Path, module: str) -> None:
    installer = importlib.import_module(module)
    overlay = tmp_path / installer.OVERLAY_REL
    overlay.parent.mkdir(parents=True)
    overlay.write_bytes("café rule\r\nnext\r\n".encode("utf-16-le"))

    assert installer._read_repo_overlay(tmp_path) == "\ncafé rule\nnext\n"
    assert installer._read_repo_overlay(tmp_path / "missing") == ""


# ---- resolve_project_dir


class _InstallError(Exception):
    pass


def _places(tmp_path: Path) -> Path:
    places = tmp_path / "places"
    (places / "real" / "sub").mkdir(parents=True)
    (places / "file.txt").write_text("x", encoding="utf-8")
    (places / "good.code-workspace").write_text('{"folders": [{"path": "real"}]}', encoding="utf-8")
    (places / "sub.code-workspace").write_text(
        '{"folders": [{"path": "real/sub"}, {"path": "real"}]}', encoding="utf-8"
    )
    (places / "gone.code-workspace").write_text('{"folders": [{"path": "nowhere"}]}', encoding="utf-8")
    (places / "utf16.code-workspace").write_bytes('{"folders": [{"path": "real"}]}'.encode("utf-16-le"))
    return places.resolve()


def test_resolve_project_dir_returns_a_folder_as_itself(tmp_path: Path) -> None:
    places = _places(tmp_path)

    assert resolve_project_dir(places / "real", _InstallError) == places / "real"


def test_resolve_project_dir_resolves_a_workspace_file_to_its_first_folder(tmp_path: Path) -> None:
    places = _places(tmp_path)

    assert resolve_project_dir(places / "good.code-workspace", _InstallError) == places / "real"
    assert resolve_project_dir(places / "sub.code-workspace", _InstallError) == places / "real" / "sub"
    assert resolve_project_dir(places / "utf16.code-workspace", _InstallError) == places / "real"


def test_resolve_project_dir_raises_the_given_error_for_a_workspace_with_no_folder(tmp_path: Path) -> None:
    places = _places(tmp_path)

    with pytest.raises(_InstallError, match="workspace has no folder on disk"):
        resolve_project_dir(places / "gone.code-workspace", _InstallError)


@pytest.mark.parametrize("name", ["missing", "file.txt", "missing.code-workspace"])
def test_resolve_project_dir_raises_the_given_error_for_a_path_that_is_not_a_folder(
    tmp_path: Path, name: str
) -> None:
    places = _places(tmp_path)

    with pytest.raises(_InstallError, match="repo root is not a directory"):
        resolve_project_dir(places / name, _InstallError)


@pytest.mark.parametrize(
    ("module", "resolver", "error"),
    [
        ("hive_planner.bug_hunt", "resolve_bug_hunt_root", "BugHuntError"),
        ("hive_planner.ground_truth_mine", "resolve_ground_truth_root", "GroundTruthMineError"),
    ],
)
def test_each_installer_raises_its_own_error_class(tmp_path: Path, module: str, resolver: str, error: str) -> None:
    installer = importlib.import_module(module)
    places = _places(tmp_path)
    resolve = getattr(installer, resolver)

    assert resolve(places / "good.code-workspace") == places / "real"
    with pytest.raises(getattr(installer, error), match="workspace has no folder on disk"):
        resolve(places / "gone.code-workspace")
    with pytest.raises(getattr(installer, error), match="repo root is not a directory"):
        resolve(places / "file.txt")


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("missing", "Path does not exist"),
        ("missing.code-workspace", "Path does not exist"),
        ("gone.code-workspace", "Workspace file has no folder on disk"),
        ("file.txt", "Path is not a project directory"),
    ],
)
def test_launcher_bug_hunt_install_reports_the_same_message_as_every_other_install(
    tmp_path: Path, name: str, message: str
) -> None:
    from hive_planner.launcher import service

    places = _places(tmp_path)

    assert service.linked_install_directory(places / name) == (None, message)
    assert service.run_project_bug_hunt_install(places / name) == {"ok": False, "error": message}


# ---- adopters


def test_cartridge_manifest_whose_layer_map_is_a_list_gives_no_mapping(tmp_path: Path) -> None:
    """Calling .items() on the list raised AttributeError out of the cartridge import."""
    from hive_planner.cartridge_adapt import _load_manifest_layer_map

    manifest = tmp_path / "manifest.json"
    for raw in (b'{"layer_map": ["x"]}', b'{"layer_map": "micro"}', b'{"layer_map": 3}', b'{"layer_map": null}'):
        manifest.write_bytes(raw)
        assert _load_manifest_layer_map(tmp_path) == {}
        manifest.write_bytes(b"\xff\xfe" + raw.decode("ascii").encode("utf-16-le"))
        assert _load_manifest_layer_map(tmp_path) == {}


def test_cartridge_manifest_saved_as_utf16_gives_its_layer_map(tmp_path: Path) -> None:
    """A UTF-8-only read raised UnicodeDecodeError out of the cartridge import."""
    from hive_planner.cartridge_adapt import _load_manifest_layer_map

    text = '{"layer_map": {"a.md": "micro", "b\\\\c.md": " Macro ", "d.md": "other"}}'
    expected = {"a.md": "micro", "b/c.md": "macro"}
    manifest = tmp_path / "manifest.json"

    manifest.write_bytes(text.encode("utf-8"))
    assert _load_manifest_layer_map(tmp_path) == expected
    manifest.write_bytes(text.encode("utf-16-le"))
    assert _load_manifest_layer_map(tmp_path) == expected
    manifest.write_bytes(b"\x80abc")
    assert _load_manifest_layer_map(tmp_path) == {}
    assert _load_manifest_layer_map(tmp_path / "missing") == {}


def test_cartridge_adapt_has_no_second_manifest_loader() -> None:
    import hive_planner.cartridge_adapt as adapt

    assert not hasattr(adapt, "_load_manifest")


@pytest.mark.parametrize("name", sorted(ENCODINGS))
def test_ci_check_reads_the_loop_feature_in_every_encoding_the_loop_reads(tmp_path: Path, name: str) -> None:
    """The loop reads its state the tolerant way. The commit gate read UTF-8 only and saw no feature."""
    from hive_planner.ci_handoff import _loop_feature
    from hive_planner.implementation_loop import _read_json

    state = tmp_path / ".hive" / "implementation-loop" / "state.json"
    state.parent.mkdir(parents=True)
    state.write_bytes(ENCODINGS[name])

    assert _loop_feature(RepoPaths(root=tmp_path)) == "café-lane"
    assert _read_json(state)["feature"] == "café-lane"


@pytest.mark.parametrize("raw", [b"[1]", b'{"feature": 7}', b'{"feature": "  "}', b"{}", b"\x80abc"])
def test_ci_check_sees_no_loop_feature_in_a_state_file_without_one(tmp_path: Path, raw: bytes) -> None:
    from hive_planner.ci_handoff import _loop_feature

    state = tmp_path / ".hive" / "implementation-loop" / "state.json"
    paths = RepoPaths(root=tmp_path)
    assert _loop_feature(paths) is None

    state.parent.mkdir(parents=True)
    state.write_bytes(raw)
    # 7 is not blank, so it becomes the text "7", as it did before the move.
    assert _loop_feature(paths) == ("7" if raw == b'{"feature": 7}' else None)


@pytest.mark.parametrize("name", sorted(ENCODINGS))
def test_inspector_reads_a_build_stamp_and_a_saved_trace_in_every_encoding(tmp_path: Path, name: str) -> None:
    from hive_planner.launcher import inspect_ring as ring

    stamp = tmp_path / ring.STAMP_REL
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_bytes(ENCODINGS[name])
    trace = tmp_path / ring.TRACE_REL / "t1.json"
    trace.parent.mkdir(parents=True, exist_ok=True)
    trace.write_bytes(ENCODINGS[name])

    assert ring.load_build_stamp(tmp_path) == OBJECT
    assert ring.load_saved_trace(tmp_path, "t1") == OBJECT
    assert ring.load_saved_trace(tmp_path, "t1.json") == OBJECT


def test_inspector_still_refuses_a_trace_name_that_climbs_out_of_the_trace_folder(tmp_path: Path) -> None:
    from hive_planner.launcher import inspect_ring as ring

    outside = tmp_path / ring.TRACE_REL.parent / "secret.json"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_bytes(b'{"secret": 1}')

    assert ring.load_saved_trace(tmp_path, "../secret") is None
    assert ring.load_saved_trace(tmp_path, "..\\secret.json") is None
    assert ring.load_saved_trace(tmp_path, "") is None
    assert ring.load_saved_trace(None, "t1") is None
    assert ring.load_build_stamp(None) is None


@pytest.mark.parametrize("name", ["list", "nested_too_deep_object", "not_text", "truncated"])
def test_emit_starts_from_an_empty_manifest_when_the_saved_one_is_not_an_object(tmp_path: Path, name: str) -> None:
    from hive_planner.emitter import _load_cartridge_manifest

    paths = RepoPaths(root=tmp_path)
    assert _load_cartridge_manifest(paths) == {}

    paths.cartridge.mkdir(parents=True)
    (paths.cartridge / "manifest.json").write_bytes(NOT_AN_OBJECT[name])
    assert _load_cartridge_manifest(paths) == {}

    (paths.cartridge / "manifest.json").write_bytes(ENCODINGS["utf16_le_no_bom"])
    assert _load_cartridge_manifest(paths) == OBJECT


def test_index_rows_are_the_list_under_the_key_or_nothing(tmp_path: Path) -> None:
    from hive_planner.indexer import _load_json_list

    path = tmp_path / "document-index.json"
    assert _load_json_list(path, "rows") == []

    path.write_bytes(ENCODINGS["utf16_le_bom"])
    assert _load_json_list(path, "rows") == [{"id": 1}]
    assert _load_json_list(path, "feature") == []
    assert _load_json_list(path, "absent") == []

    path.write_bytes(NOT_AN_OBJECT["nested_too_deep_list"])
    assert _load_json_list(path, "rows") == []


@pytest.mark.parametrize(
    ("module", "reader", "rel"),
    [
        ("hive_planner.cl_runtime", "read_cl_runtime_manifest", "CL_RUNTIME_MANIFEST"),
        ("hive_planner.vendor_sync", "read_project_pins", "PROJECT_PINS_REL"),
    ],
)
def test_project_record_nested_too_deep_reads_as_absent(tmp_path: Path, module: str, reader: str, rel: str) -> None:
    """The parse raised RecursionError out of a reader whose contract is "or None"."""
    owner = importlib.import_module(module)
    record = tmp_path / getattr(owner, rel)
    record.parent.mkdir(parents=True)
    read = getattr(owner, reader)

    record.write_bytes(NOT_AN_OBJECT["nested_too_deep_object"])
    assert read(tmp_path) is None

    record.write_bytes(ENCODINGS["utf16_le_no_bom"])
    assert read(tmp_path) == OBJECT
