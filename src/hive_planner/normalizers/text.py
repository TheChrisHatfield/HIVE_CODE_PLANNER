from __future__ import annotations

from pathlib import Path

from hive_planner.discovery import infer_title
from hive_planner.models import NormalizeResult
from hive_planner.text_files import read_text_lf as _read_text


def _fence(text: str) -> str:
    """A fence longer than any backtick run in the note, so the note cannot close it."""
    fence = "```"
    while fence in text:
        fence += "`"
    return fence


def normalize_text(file_path: Path) -> NormalizeResult:
    text = _read_text(file_path)
    fmt = file_path.suffix.lower().lstrip(".")
    title = infer_title(text, file_path.stem.replace("-", " ").title())

    if fmt == "md":
        normalized_body = text
    else:
        fence = _fence(text)
        normalized_body = f"# {title}\n\n{fence}text\n{text}\n{fence}\n"

    return NormalizeResult(normalized_body=normalized_body, raw_text=text, title=title)
