"""Show the Markdown user guide as headings, lists and bold text, not as markup.

Only what the guide uses is understood: headings, paragraphs, bullet and numbered lists,
tables, code blocks, bold, inline code and links. A table becomes one short entry per row,
which stays readable in a narrow window where columns would not.
"""

from __future__ import annotations

import re
import tkinter as tk

from hive_planner.launcher.settings_layout import px
from hive_planner.launcher.theme import COLORS

# Bold must hug its words, so "2 ** 3" keeps its stars.
_INLINE = re.compile(r"(\*\*(?=\S).+?(?<=\S)\*\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))")
_LIST_ITEM = re.compile(r"^(\s*)([-*]|\d+\.)\s+(.*)$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def inline_parts(text: str) -> list[tuple[str, str]]:
    """``text`` as (words, style) runs. Style is "", "bold" or "code"."""
    parts: list[tuple[str, str]] = []
    for piece in _INLINE.split(text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            parts.append((piece[2:-2].replace("`", ""), "bold"))
        elif piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
            parts.append((piece[1:-1], "code"))
        elif piece.startswith("[") and "](" in piece:
            label, url = piece[1:-1].split("](", 1)
            parts.append((f"{label} ({url})" if url.startswith("http") else label, ""))
        else:
            parts.append((piece, ""))
    return parts


def plain(text: str) -> str:
    return "".join(words for words, _style in inline_parts(text))


def _cells(line: str) -> list[str]:
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def parse_guide(markdown: str) -> list[tuple]:
    """The guide as blocks: ("heading", level, text), ("paragraph", text),
    ("item", marker, text), ("row", name, [(column, value)]) or ("code", text)."""
    blocks: list[tuple] = []
    paragraph: list[str] = []
    lines = markdown.splitlines()

    def flush() -> None:
        if paragraph:
            blocks.append(("paragraph", " ".join(paragraph)))
            paragraph.clear()

    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        heading = _HEADING.match(stripped)
        item = _LIST_ITEM.match(line)
        if stripped.startswith("```"):
            flush()
            code: list[str] = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code.append(lines[index])
                index += 1
            blocks.append(("code", "\n".join(code)))
        elif stripped.startswith("|"):
            flush()
            table: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                table.append(lines[index])
                index += 1
            index -= 1
            ruled = len(table) > 1 and re.fullmatch(r"[\s|:-]+", table[1].strip())
            columns = _cells(table[0]) if ruled else []
            for row in table[2 if ruled else 0 :]:
                name, *values = _cells(row)
                headings = columns[1:] + [""] * len(values)  # a cell without a heading still shows
                blocks.append(("row", name, list(zip(headings, values))))
        elif heading:
            flush()
            blocks.append(("heading", len(heading.group(1)), heading.group(2)))
        elif not stripped or re.fullmatch(r"-{3,}", stripped):
            flush()
        elif item:
            flush()
            marker = item.group(2) if item.group(2)[0].isdigit() else "•"
            blocks.append(("item", marker, item.group(3)))
        elif blocks and blocks[-1][0] == "item" and line.startswith(" ") and not paragraph:
            blocks[-1] = ("item", blocks[-1][1], f"{blocks[-1][2]} {stripped}")
        else:
            paragraph.append(stripped)
        index += 1
    flush()
    return blocks


def _configure_tags(widget: tk.Text) -> None:
    def space(size: int) -> int:
        return px(widget, size)

    widget.tag_configure("h1", font=("Segoe UI", 16, "bold"), spacing3=space(8))
    widget.tag_configure("h2", font=("Segoe UI", 13, "bold"), spacing1=space(20), spacing3=space(8))
    widget.tag_configure("h3", font=("Segoe UI", 11, "bold"), spacing1=space(10), spacing3=space(6))
    widget.tag_configure("body", spacing2=space(3), spacing3=space(8))
    widget.tag_configure("item", lmargin1=space(8), lmargin2=space(30), spacing2=space(3), spacing3=space(5))
    widget.tag_configure("name", font=("Segoe UI", 10, "bold"), lmargin1=space(8), lmargin2=space(8))
    widget.tag_configure("detail", lmargin1=space(24), lmargin2=space(24), spacing2=space(3), spacing3=space(8))
    widget.tag_configure(
        "block", font=("Consolas", 10), lmargin1=space(16), lmargin2=space(16),
        background=COLORS["card"], spacing3=space(8),
    )
    # Last, so they win over the font of the block they sit in.
    widget.tag_configure("bold", font=("Segoe UI", 10, "bold"))
    widget.tag_configure("code", font=("Consolas", 10), background=COLORS["card"])


def render_guide(widget: tk.Text, markdown: str) -> list[tuple[str, str]]:
    """Fill ``widget`` with the guide. Returns (section title, position) for each ``##`` heading."""
    _configure_tags(widget)
    widget.delete("1.0", "end")
    sections: list[tuple[str, str]] = []

    def write(text: str, block: str) -> None:
        for words, style in inline_parts(text):
            widget.insert("end", words, (block, style) if style else (block,))

    for block in parse_guide(markdown):
        kind = block[0]
        if kind == "heading":
            level, title = min(block[1], 3), plain(block[2])
            if level == 2:
                sections.append((title, widget.index("end-1c")))
            widget.insert("end", f"{title}\n", (f"h{level}",))
        elif kind == "paragraph":
            write(block[1], "body")
            widget.insert("end", "\n", ("body",))
        elif kind == "item":
            widget.insert("end", f"{block[1]}  ", ("item",))
            write(block[2], "item")
            widget.insert("end", "\n", ("item",))
        elif kind == "row":
            widget.insert("end", f"{plain(block[1])}\n", ("name",))
            for number, (column, value) in enumerate(block[2]):
                if len(block[2]) > 1 and column:
                    widget.insert("end", f"{plain(column)}: ", ("detail", "bold"))
                write(value, "detail")
                if number < len(block[2]) - 1:
                    widget.insert("end", "\n", ("detail",))
            widget.insert("end", "\n", ("detail",))
        else:
            widget.insert("end", f"{block[1]}\n", ("block",))
    return sections
