from __future__ import annotations

from pathlib import Path

import pytest

from hive_planner.config import RepoPaths
from hive_planner.ocr_runtime import ocr_pdf_enabled
from hive_planner.pipeline import ingest


def _count_normalize(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    import hive_planner.pipeline as pipeline

    calls: list[str] = []
    original = pipeline.normalize_document

    def counting(paths, file_path):
        calls.append(file_path.name)
        return original(paths, file_path)

    monkeypatch.setattr(pipeline, "normalize_document", counting)
    return calls


def test_ingest_skips_unchanged_source_on_second_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.sources.mkdir(parents=True)
    (paths.sources / "notes.md").write_text("# Notes\n\nSome body text here.\n", encoding="utf-8")

    first = ingest(paths)
    assert first.processed == 1

    calls = _count_normalize(monkeypatch)
    second = ingest(paths)
    assert calls == []
    assert second.processed == 1
    assert second.skipped == 0
    assert second.warnings == []


def test_ingest_reprocesses_source_when_content_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = RepoPaths(root=tmp_path)
    paths.sources.mkdir(parents=True)
    note = paths.sources / "notes.md"
    note.write_text("# Notes\n\nFirst version body.\n", encoding="utf-8")
    ingest(paths)

    note.write_text("# Notes\n\nSecond version body, edited.\n", encoding="utf-8")
    calls = _count_normalize(monkeypatch)
    ingest(paths)
    assert calls == ["notes.md"]


def test_ingest_reuses_text_only_pdf_when_ocr_setting_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fitz = pytest.importorskip("fitz")
    paths = RepoPaths(root=tmp_path)
    paths.sources.mkdir(parents=True)
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "embedded text layer for the report")
    doc.save(paths.sources / "report.pdf")
    doc.close()

    ingest(paths)  # OCR on (default)
    calls = _count_normalize(monkeypatch)

    token = ocr_pdf_enabled.set(False)
    try:
        ingest(paths)
    finally:
        ocr_pdf_enabled.reset(token)
    assert calls == []


def test_ingest_reprocesses_pdf_with_ocr_skipped_pages_when_ocr_turns_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fitz = pytest.importorskip("fitz")
    paths = RepoPaths(root=tmp_path)
    paths.sources.mkdir(parents=True)
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "page one has a text layer")
    doc.new_page()  # page two is blank: no text layer, needs OCR
    doc.save(paths.sources / "mixed.pdf")
    doc.close()

    token = ocr_pdf_enabled.set(False)
    try:
        ingest(paths)  # OCR off: page two recorded as ocr_disabled_pages
    finally:
        ocr_pdf_enabled.reset(token)
    calls = _count_normalize(monkeypatch)

    ingest(paths)  # OCR on (default)
    assert calls == ["mixed.pdf"]


def _meta_path(paths: RepoPaths) -> Path:
    return next(paths.normalized_meta.glob("*.json"))


def test_ingest_reprocesses_when_normalizer_version_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    paths = RepoPaths(root=tmp_path)
    paths.sources.mkdir(parents=True)
    (paths.sources / "notes.md").write_text("# Notes\n\nBody text.\n", encoding="utf-8")
    ingest(paths)

    meta_file = _meta_path(paths)
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    meta["normalizer_version"] = 0  # output from an older normalizer
    meta_file.write_text(json.dumps(meta), encoding="utf-8")

    calls = _count_normalize(monkeypatch)
    ingest(paths)
    assert calls == ["notes.md"]


def test_ingest_reprocesses_pdf_whose_ocr_pages_were_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    paths = RepoPaths(root=tmp_path)
    paths.sources.mkdir(parents=True)
    (paths.sources / "scan.txt").write_text("# Scan\n\nplain text body.\n", encoding="utf-8")
    ingest(paths)

    meta_file = _meta_path(paths)
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    meta["ocr_skipped_pages"] = [1]  # cached while Tesseract was missing
    meta_file.write_text(json.dumps(meta), encoding="utf-8")

    calls = _count_normalize(monkeypatch)
    ingest(paths)
    assert calls == ["scan.txt"]


def test_run_cartridge_load_sources_passes_ocr_flag_into_ingest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hive_planner.launcher import service
    from hive_planner.launcher.service import run_cartridge_load_sources

    seen: dict[str, bool] = {}
    real_ingest = service.ingest

    def spy_ingest(paths, *, embed=False):
        seen["ocr"] = ocr_pdf_enabled.get()
        return real_ingest(paths, embed=embed)

    monkeypatch.setattr(service, "ingest", spy_ingest)

    project = tmp_path / "proj"
    project.mkdir()
    (project / "START_HERE.md").write_text("# start\n", encoding="utf-8")
    (project / "docs").mkdir()
    (project / "docs" / "planning-rosetta-stone.md").write_text("# rosetta\n", encoding="utf-8")
    RepoPaths(root=project).ensure_dirs()
    source = tmp_path / "notes.md"
    source.write_text("# Research\n\nSubsystem workflow for OCR flag test.\n", encoding="utf-8")

    run_cartridge_load_sources(project, [source], "my-feature", ocr_pdf=False)
    assert seen["ocr"] is False
    run_cartridge_load_sources(project, [source], "my-feature", ocr_pdf=True)
    assert seen["ocr"] is True
    assert ocr_pdf_enabled.get() is True
