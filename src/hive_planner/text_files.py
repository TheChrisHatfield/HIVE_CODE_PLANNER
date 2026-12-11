"""One tolerant text reader for every module (replaces 38 copies).

Windows editors save Hive files as UTF-8, UTF-8 with a byte-order mark, UTF-16 with a
byte-order mark, or UTF-16 LE without one. UTF-16 LE without a mark is the trap: when the
text is ASCII those bytes are also valid UTF-8, because the extra bytes are NULs. A plain
UTF-8 read then returns a null between every character, and the caller sees an empty table,
invalid JSON, or a file it believes it may overwrite.

Two decoders, and a reader for each way a caller uses them:

- ``read_text``: the file as saved.
- ``read_text_lf``: the same text with LF newlines, for text that is compared with or
  copied into another file.
- ``read_text_strict``: refuses bytes that hold a NUL and are not UTF-16, for a caller
  that must leave such a file alone.
- ``decode_text_flagged``: also says whether the bytes were UTF-16, for a caller that
  rewrites the file as UTF-8.

Two loaders built on them, for shapes that many modules need:

- ``read_json_object``: the JSON object in a file, or None. It never raises for a bad file.
- ``read_overlay_block``: an optional text file as a block for a rendered prompt.

Do not paste a copy into another module. Files that are copied into other projects
(``agnostic_loop.py``, ``bug_hunt_continue.py``, ``sandbox_rank_detect.py``) keep their
own reader, because they run without this package.

UTF-16 BE without a byte-order mark is not detected. It is decoded as UTF-16 LE and comes
back as wrong characters.

Spec: docs/specs/module-consolidation/spec.md (R1, R5, R6).
"""

from __future__ import annotations

import codecs
import json
from pathlib import Path

UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")
_UTF8_BOM = b"\xef\xbb\xbf"


def decode_text_flagged(raw: bytes) -> tuple[str, bool]:
    """Decode UTF-8 or UTF-16, and say whether the bytes were UTF-16.

    UTF-8 may have a BOM. UTF-16 has a BOM, or is LE without one. Bytes that hold a NUL
    are tried as UTF-16 LE. When that fails they are decoded as UTF-8, which raises
    ``UnicodeDecodeError`` for bytes that are neither.
    """
    if raw.startswith(UTF16_BOMS):
        return raw.decode("utf-16"), True
    if b"\x00" not in raw:
        return raw.decode("utf-8-sig"), False
    try:
        return raw.decode("utf-16-le"), True
    except UnicodeDecodeError:
        return raw.decode("utf-8-sig"), False


def decode_text(raw: bytes) -> str:
    """Decode UTF-8 (with or without BOM) or UTF-16 (with a BOM, or LE without one)."""
    return decode_text_flagged(raw)[0]


def decode_text_strict(raw: bytes) -> str:
    """Like ``decode_text``, but refuse bytes that are not text in either encoding.

    A UTF-16 LE decode that still holds a NUL raises ``UnicodeError``, so the caller can
    leave the file on disk instead of acting on damaged text.
    """
    if raw.startswith(UTF16_BOMS):
        return raw.decode("utf-16")
    if b"\x00" not in raw:
        return raw.decode("utf-8-sig")
    text = raw.decode("utf-16-le")
    if "\x00" in text:
        raise UnicodeError("file is not UTF-8 or UTF-16 text")
    return text


def lf_newlines(text: str) -> str:
    """Return the text with every CRLF and lone CR as LF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_text(path: Path) -> str:
    """Read a file with ``decode_text``. Newlines are returned as saved."""
    return decode_text(path.read_bytes())


def read_text_lf(path: Path) -> str:
    """Read like ``read_text``, with every CRLF and lone CR returned as LF.

    For text that is compared with a rendered copy or written into another file, where a
    stray carriage return would travel with it.
    """
    return lf_newlines(decode_text(path.read_bytes()))


def read_text_strict(path: Path) -> str:
    """Read a file with ``decode_text_strict``. Newlines are returned as saved."""
    return decode_text_strict(path.read_bytes())


def write_text_like(path: Path, text: str, previous: bytes) -> None:
    """Write ``text`` the way the file was saved before (``previous``): CRLF or LF, and a UTF-8 BOM.
    A UTF-16 file is saved as UTF-8, which every reader here and every agent can open.

    ``Path.write_text`` uses the platform's newlines and drops a BOM, so changing one line of an LF file
    on Windows rewrote every line of it.
    """
    body = lf_newlines(text)
    if "\r\n" in decode_text(previous):
        body = body.replace("\n", "\r\n")
    mark = codecs.BOM_UTF8 if previous.startswith(codecs.BOM_UTF8) else b""
    path.write_bytes(mark + body.encode("utf-8"))


def read_json_object(path: Path) -> dict | None:
    """Return the JSON object saved at ``path``, or None.

    None covers every way the file can fail to hold one: it is missing or is a folder, it
    is not text, it is not JSON, it is nested too deep to parse, or its JSON value is not
    an object. A caller that must tell those apart reads and parses for itself.
    """
    try:
        data = json.loads(read_text(path))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def read_overlay_block(path: Path) -> str:
    """Return an optional overlay file as a block for a rendered prompt.

    The block is the file's text, stripped, between two line feeds. A missing, empty, or
    unreadable file gives an empty string, so the prompt renders without the block.
    """
    if not path.is_file():
        return ""
    try:
        text = read_text_lf(path).strip()
    except (OSError, UnicodeError):
        return ""
    return f"\n{text}\n" if text else ""


def is_plain_utf8(path: Path) -> bool:
    """True when the file is UTF-8 with no BOM and no NUL, so ``JSON.parse`` can read it."""
    raw = path.read_bytes()
    if raw.startswith((_UTF8_BOM, *UTF16_BOMS)):
        return False
    if b"\x00" in raw:
        return False
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True
