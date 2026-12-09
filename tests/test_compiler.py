from __future__ import annotations

import json
from pathlib import Path

import pytest

from hive_planner.chunker import chunk_markdown, chunk_plain_text
from hive_planner.config import RepoPaths
from hive_planner.discovery import discover_sources, doc_id_for_path
from hive_planner.emitter import _score_chunk, emit_cartridge, emit_source_context
from hive_planner.indexer import load_chunk_index, load_document_index
from hive_planner.models import ChunkRecord
from hive_planner.normalizer import normalize_document
from hive_planner.normalizers.text import normalize_text
from hive_planner.pipeline import ingest


def test_doc_id_stable() -> None:
    assert doc_id_for_path("context-library/sources/a.md") == doc_id_for_path(
        "context-library/sources/a.md"
    )


def test_chunk_markdown_preserves_headings() -> None:
    text = "# Alpha\n\none\n\n## Beta\n\ntwo\n"
    chunks = chunk_markdown("abc123", text)
    headings = {c.heading_path for c in chunks}
    assert "Alpha" in headings
    assert "Alpha > Beta" in headings


def test_empty_markdown_produces_no_chunks() -> None:
    assert chunk_markdown("abc123", "   \n") == []
    assert chunk_markdown("abc123", "") == []


def test_heading_only_markdown_produces_no_chunks() -> None:
    assert chunk_markdown("abc123", "# Title Only\n") == []


def test_chunk_markdown_ignores_headings_in_code_blocks() -> None:
    text = "# Real\n\n```python\n# not a heading\nprint(1)\n```\n"
    chunks = chunk_markdown("abc123", text)
    headings = {c.heading_path for c in chunks}
    assert headings == {"Real"}


def test_chunk_markdown_keeps_a_heading_after_an_indented_fence_line() -> None:
    text = "# Real\n\n```\nkeep\n    ```\nstill\n```\n\n# After\n\nvisible\n"
    chunks = chunk_markdown("abc123", text)
    headings = {c.heading_path for c in chunks}
    assert headings == {"Real", "After"}
    real = next(chunk for chunk in chunks if chunk.heading_path == "Real")
    assert "still" in real.text
    after = next(chunk for chunk in chunks if chunk.heading_path == "After")
    assert "visible" in after.text


def test_ingest_keeps_index_when_processing_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sources = tmp_path / "context-library" / "sources"
    sources.mkdir(parents=True)
    good = sources / "good.md"
    bad = sources / "bad.md"
    good.write_text("# Good\n\ncontent\n", encoding="utf-8")
    bad.write_text("# Bad\n\ncontent\n", encoding="utf-8")

    paths = RepoPaths(root=tmp_path)
    ingest(paths)
    assert len(load_document_index(paths.document_index).documents) == 2

    original = normalize_document

    def flaky_normalize(paths_arg: RepoPaths, file_path: Path):
        if file_path.name == "bad.md":
            raise OSError("simulated read failure")
        return original(paths_arg, file_path)

    import hive_planner.pipeline as pipeline_module

    # Unchanged files are reused without re-reading; edit bad.md so it is re-processed and fails.
    bad.write_text("# Bad\n\ncontent changed\n", encoding="utf-8")
    monkeypatch.setattr(pipeline_module, "normalize_document", flaky_normalize)
    report = pipeline_module.ingest(paths)
    assert report.skipped == 1
    assert len(load_document_index(paths.document_index).documents) == 2


def test_normalize_text_markdown_passthrough(tmp_path: Path) -> None:
    md = tmp_path / "note.md"
    md.write_text("# Title\n\nbody text\n", encoding="utf-8")
    result = normalize_text(md)
    assert result.normalized_body == "# Title\n\nbody text\n"
    assert result.title == "Title"


def test_markdown_title_skips_a_heading_inside_a_fence(tmp_path: Path) -> None:
    md = tmp_path / "note.md"
    md.write_text("```\n# not a heading\n```\n\n# Real Title\n\nbody\n", encoding="utf-8")
    result = normalize_text(md)
    assert result.title == "Real Title"
    assert result.normalized_body.startswith("```\n")


def test_normalize_text_plain_wraps_code_fence(tmp_path: Path) -> None:
    txt = tmp_path / "readme.txt"
    txt.write_text("plain content\n", encoding="utf-8")
    result = normalize_text(txt)
    assert result.normalized_body.startswith("# Readme\n\n```text\n")
    assert "plain content" in result.normalized_body


def test_plain_note_with_backticks_keeps_one_fence(tmp_path: Path) -> None:
    txt = tmp_path / "readme.txt"
    txt.write_text("before\n```\nafter\n", encoding="utf-8")
    result = normalize_text(txt)
    assert result.normalized_body.startswith("# Readme\n\n````text\n")
    assert "before\n```\nafter" in result.normalized_body
    assert result.normalized_body.rstrip().endswith("````")


def test_ingest_reads_a_utf16_note(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.ensure_dirs()
    note = paths.sources / "note.md"
    note.write_bytes("# Title\n\nbody text\n".encode("utf-16"))

    report = ingest(paths)

    assert report.processed == 1
    assert load_document_index(paths.document_index).documents[0].title == "Title"
    assert note.read_bytes().startswith(b"\xff\xfe")


def test_ingest_skips_an_undecodable_note(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.ensure_dirs()
    note = paths.sources / "note.md"
    original = b"# caf\xe9\n"
    note.write_bytes(original)

    report = ingest(paths)

    assert report.processed == 0
    assert report.skipped == 1
    assert note.read_bytes() == original


def test_empty_txt_produces_no_chunks(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.ensure_dirs()
    txt = paths.sources / "empty.txt"
    txt.write_text("", encoding="utf-8")
    doc, _, raw = normalize_document(paths, txt)
    assert chunk_plain_text(doc.doc_id, doc.title, raw) == []


def test_normalize_creates_output_dirs(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.sources.mkdir(parents=True)
    sample = paths.sources / "x.md"
    sample.write_text("# X\n\nbody\n", encoding="utf-8")
    normalize_document(paths, sample)
    assert paths.normalized_md.exists()
    assert paths.normalized_meta.exists()


def test_ingest_sample_repo(tmp_path: Path) -> None:
    sources = tmp_path / "context-library" / "sources" / "reference"
    sources.mkdir(parents=True)
    (sources / "sample.md").write_text("# Sample\n\ncompiler pipeline ingest\n", encoding="utf-8")

    paths = RepoPaths(root=tmp_path)
    report = ingest(paths)
    assert report.processed == 1
    assert paths.document_index.exists()
    assert paths.chunk_index.exists()
    assert discover_sources(paths)


def test_discover_ignores_unsupported(tmp_path: Path) -> None:
    sources = tmp_path / "context-library" / "sources"
    sources.mkdir(parents=True)
    (sources / "skip.json").write_text("{}", encoding="utf-8")
    (sources / "keep.md").write_text("# OK\n", encoding="utf-8")
    paths = RepoPaths(root=tmp_path)
    found = discover_sources(paths)
    assert len(found) == 1
    assert found[0].name == "keep.md"


def test_discover_skips_a_junction_to_another_folder(tmp_path: Path) -> None:
    import subprocess

    sources = tmp_path / "context-library" / "sources"
    nested = sources / "notes"
    nested.mkdir(parents=True)
    (nested / "keep.md").write_text("# Keep\n", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("# Secret\n", encoding="utf-8")
    link = sources / "jump"
    created = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
        capture_output=True,
        text=True,
    )
    if created.returncode != 0:
        pytest.skip("directory junction is not permitted")

    found = discover_sources(RepoPaths(root=tmp_path))
    assert [path.name for path in found] == ["keep.md"]


def test_ingest_prunes_deleted_sources(tmp_path: Path) -> None:
    sources = tmp_path / "context-library" / "sources"
    sources.mkdir(parents=True)
    sample = sources / "gone.md"
    sample.write_text("# Gone\n\ncontent\n", encoding="utf-8")

    paths = RepoPaths(root=tmp_path)
    ingest(paths)
    assert load_document_index(paths.document_index).documents
    assert load_chunk_index(paths.chunk_index).chunks

    sample.unlink()
    report = ingest(paths)
    assert report.pruned == 1
    assert len(load_document_index(paths.document_index).documents) == 0
    assert len(load_chunk_index(paths.chunk_index).chunks) == 0


def test_ingest_warns_on_empty_source(tmp_path: Path) -> None:
    sources = tmp_path / "context-library" / "sources"
    sources.mkdir(parents=True)
    (sources / "empty.md").write_text("  \n", encoding="utf-8")

    paths = RepoPaths(root=tmp_path)
    report = ingest(paths)
    assert report.processed == 1
    assert any("No chunks produced" in w for w in report.warnings)
    assert any("empty or whitespace-only" in w for w in report.warnings)
    assert len(load_chunk_index(paths.chunk_index).chunks) == 0


def test_ingest_does_not_call_a_heading_only_note_empty(tmp_path: Path) -> None:
    sources = tmp_path / "context-library" / "sources"
    sources.mkdir(parents=True)
    (sources / "title.md").write_text("# Title Only\n", encoding="utf-8")

    paths = RepoPaths(root=tmp_path)
    report = ingest(paths)

    assert report.processed == 1
    assert any("no body text under the headings" in w for w in report.warnings)
    assert not any("empty or whitespace-only" in w for w in report.warnings)


def test_indexer_tolerates_corrupt_json(tmp_path: Path) -> None:
    indexes = tmp_path / "context-library" / "indexes"
    indexes.mkdir(parents=True)
    (indexes / "document-index.json").write_text("{not json", encoding="utf-8")
    (indexes / "chunk-index.json").write_text('{"chunks": "bad"}', encoding="utf-8")

    paths = RepoPaths(root=tmp_path)
    assert load_document_index(paths.document_index).documents == []
    assert load_chunk_index(paths.chunk_index).chunks == []


def test_score_uses_word_boundaries() -> None:
    chunk = ChunkRecord("c1", "d1", "h", "cartridge compiler pipeline", keywords=[])
    assert _score_chunk(chunk, ["compiler"]) == 1
    assert _score_chunk(chunk, ["art"]) == 0
    assert _score_chunk(chunk, ["car"]) == 0


def test_emit_warns_without_index(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.ensure_dirs()
    _, warnings = emit_cartridge(paths, "cartridge-compiler-v1")
    assert any("No documents indexed" in w for w in warnings)


def test_emit_source_context_merges_a_utf16_manifest(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.ensure_dirs()
    paths.cartridge.mkdir(parents=True, exist_ok=True)
    (paths.cartridge / "manifest.json").write_text(
        json.dumps({"schema_version": "cartridge.v1", "features": ["kept-feature"]}),
        encoding="utf-16",
    )

    emit_source_context(paths, "new-feature")

    data = json.loads((paths.cartridge / "manifest.json").read_text(encoding="utf-8"))
    assert "kept-feature" in data["features"]
    assert "new-feature" in data["features"]


def test_emit_source_context_merges_utf16_le_manifest_without_a_bom(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.ensure_dirs()
    paths.cartridge.mkdir(parents=True, exist_ok=True)
    (paths.cartridge / "manifest.json").write_bytes(
        json.dumps({"schema_version": "cartridge.v1", "features": ["kept-feature"]}).encode("utf-16-le")
    )

    emit_source_context(paths, "new-feature")

    data = json.loads((paths.cartridge / "manifest.json").read_text(encoding="utf-8"))
    assert "kept-feature" in data["features"]
    assert "new-feature" in data["features"]


def test_emit_source_context_recovers_an_undecodable_manifest(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.ensure_dirs()
    paths.cartridge.mkdir(parents=True, exist_ok=True)
    (paths.cartridge / "manifest.json").write_bytes(b"\xff\xfe\x00")

    outputs, _ = emit_source_context(paths, "new-feature")

    data = json.loads((paths.cartridge / "manifest.json").read_text(encoding="utf-8"))
    assert data["features"] == ["new-feature"]
    assert "manifest" in outputs


def test_emit_source_context_replaces_a_json_array_manifest(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.ensure_dirs()
    paths.cartridge.mkdir(parents=True, exist_ok=True)
    (paths.cartridge / "manifest.json").write_text("[1]\n", encoding="utf-8")

    outputs, _ = emit_source_context(paths, "new-feature")

    data = json.loads((paths.cartridge / "manifest.json").read_text(encoding="utf-8"))
    assert data["features"] == ["new-feature"]
    assert "manifest" in outputs


def test_load_document_index_reads_utf16(tmp_path: Path) -> None:
    path = tmp_path / "documents.json"
    payload = {
        "documents": [
            {
                "doc_id": "abc",
                "source_path": "context-library/sources/a.md",
                "format": "md",
                "title": "A",
                "content_hash": "h",
                "category": "reference",
            }
        ]
    }
    path.write_bytes(json.dumps(payload).encode("utf-16"))

    index = load_document_index(path)

    assert [doc.doc_id for doc in index.documents] == ["abc"]
    assert path.read_bytes().startswith(b"\xff\xfe")


def test_load_document_index_reads_utf16_le_without_a_bom(tmp_path: Path) -> None:
    path = tmp_path / "documents.json"
    payload = {
        "documents": [
            {
                "doc_id": "abc",
                "source_path": "context-library/sources/a.md",
                "format": "md",
                "title": "A",
                "content_hash": "h",
                "category": "reference",
            }
        ]
    }
    path.write_bytes(json.dumps(payload).encode("utf-16-le"))
    before = path.read_bytes()

    index = load_document_index(path)

    assert [doc.doc_id for doc in index.documents] == ["abc"]
    assert index.documents[0].title == "A"
    assert path.read_bytes() == before


def test_load_document_index_ignores_an_undecodable_file(tmp_path: Path) -> None:
    path = tmp_path / "documents.json"
    original = b'{"documents": "caf\xe9"}'
    path.write_bytes(original)

    index = load_document_index(path)

    assert index.documents == []
    assert path.read_bytes() == original
