"""Shared tolerant text readers (spec module-consolidation R1, R5)."""

from __future__ import annotations

from pathlib import Path

import pytest

from hive_planner import text_files as tf

TEXT = "héllo\r\nworld\n"
ENCODED = {
    "utf8": TEXT.encode("utf-8"),
    "utf8_bom": b"\xef\xbb\xbf" + TEXT.encode("utf-8"),
    "utf16_le_bom": b"\xff\xfe" + TEXT.encode("utf-16-le"),
    "utf16_be_bom": b"\xfe\xff" + TEXT.encode("utf-16-be"),
    "utf16_le_no_bom": TEXT.encode("utf-16-le"),
}
ALL_READERS = [tf.read_text, tf.read_text_lf, tf.read_text_strict]


def _saved(tmp_path: Path, raw: bytes) -> Path:
    path = tmp_path / "saved.txt"
    path.write_bytes(raw)
    return path


def test_text_files_has_three_read_policies() -> None:
    """A fourth policy needs a spec edit first (R5). The two weaker ones stay removed."""
    readers = {name for name in vars(tf) if name.startswith("read_")}
    policies = {name for name in readers if name.startswith("read_text")}

    assert policies == {"read_text", "read_text_lf", "read_text_strict"}
    # The loaders of R6 are built on a policy. They are not a fourth way to decode.
    assert readers - policies == {"read_json_object", "read_overlay_block"}


@pytest.mark.parametrize("reader", ALL_READERS)
@pytest.mark.parametrize("encoding", sorted(ENCODED))
def test_every_policy_reads_utf8_and_utf16(tmp_path: Path, reader, encoding: str) -> None:
    text = reader(_saved(tmp_path, ENCODED[encoding]))

    assert text.replace("\r\n", "\n") == "héllo\nworld\n"


@pytest.mark.parametrize("encoding", sorted(ENCODED))
def test_read_text_returns_newlines_as_saved(tmp_path: Path, encoding: str) -> None:
    assert tf.read_text(_saved(tmp_path, ENCODED[encoding])) == TEXT
    assert tf.read_text_strict(_saved(tmp_path, ENCODED[encoding])) == TEXT


@pytest.mark.parametrize("encoding", sorted(ENCODED))
def test_read_text_lf_returns_only_line_feeds(tmp_path: Path, encoding: str) -> None:
    assert tf.read_text_lf(_saved(tmp_path, ENCODED[encoding])) == "héllo\nworld\n"


def test_read_text_lf_turns_a_lone_carriage_return_into_a_line_feed(tmp_path: Path) -> None:
    assert tf.read_text_lf(_saved(tmp_path, b"a\rb")) == "a\nb"
    assert tf.read_text_lf(_saved(tmp_path, "a\rb".encode("utf-16-le"))) == "a\nb"
    assert tf.lf_newlines("a\r\nb\rc\nd\r\n") == "a\nb\nc\nd\n"


@pytest.mark.parametrize("raw", sorted(ENCODED.values()) + [b"", b"a\x00b", b"plain\rtext"])
def test_read_text_lf_is_read_text_with_line_feeds(tmp_path: Path, raw: bytes) -> None:
    path = _saved(tmp_path, raw)

    assert tf.read_text_lf(path) == tf.lf_newlines(tf.read_text(path))


@pytest.mark.parametrize("reader", ALL_READERS)
def test_every_policy_reads_non_ascii_utf16_le_without_a_bom(tmp_path: Path, reader) -> None:
    """Not valid UTF-8, so a UTF-8-first read raised here before Phase 2."""
    assert reader(_saved(tmp_path, "café".encode("utf-16-le"))) == "café"


def test_utf8_text_with_a_nul_is_read_as_utf8_except_by_the_strict_policy(tmp_path: Path) -> None:
    # An odd byte count cannot be UTF-16, so the NUL is a character of UTF-8 text.
    path = _saved(tmp_path, b"a\x00b")

    assert tf.read_text(path) == "a\x00b"
    assert tf.read_text_lf(path) == "a\x00b"
    with pytest.raises(UnicodeError):
        tf.read_text_strict(path)


def test_read_text_strict_refuses_a_decode_that_still_holds_a_nul(tmp_path: Path) -> None:
    path = _saved(tmp_path, "a\x00b".encode("utf-16-le"))

    with pytest.raises(UnicodeError, match="not UTF-8 or UTF-16"):
        tf.read_text_strict(path)
    assert tf.read_text(path) == "a\x00b"


def test_utf16_be_without_a_bom_is_not_detected(tmp_path: Path) -> None:
    """The documented limit: the bytes are decoded as UTF-16 LE and are not the saved text."""
    path = _saved(tmp_path, "ab".encode("utf-16-be"))

    for reader in ALL_READERS:
        assert reader(path) == "愀戀"


@pytest.mark.parametrize("reader", ALL_READERS)
@pytest.mark.parametrize("raw", [b"\x80abc", "café".encode("latin-1"), b"\xff\xfea"])
def test_every_policy_raises_on_bytes_that_are_not_text(tmp_path: Path, reader, raw: bytes) -> None:
    with pytest.raises(UnicodeDecodeError):
        reader(_saved(tmp_path, raw))


@pytest.mark.parametrize("reader", ALL_READERS)
def test_every_policy_reads_an_empty_file(tmp_path: Path, reader) -> None:
    assert reader(_saved(tmp_path, b"")) == ""


def test_byte_level_decoders_match_the_path_readers(tmp_path: Path) -> None:
    for raw in (*ENCODED.values(), "café".encode("utf-16-le"), b"", b"a\x00b"):
        path = _saved(tmp_path, raw)
        assert tf.decode_text(raw) == tf.read_text(path)
        assert tf.decode_text_flagged(raw)[0] == tf.read_text(path)
    for raw in (*ENCODED.values(), "café".encode("utf-16-le"), b""):
        assert tf.decode_text_strict(raw) == tf.read_text_strict(_saved(tmp_path, raw))
    with pytest.raises(UnicodeError):
        tf.decode_text_strict("a\x00b".encode("utf-16-le"))


@pytest.mark.parametrize(
    ("raw", "utf16"),
    [
        (ENCODED["utf8"], False),
        (ENCODED["utf8_bom"], False),
        (ENCODED["utf16_le_bom"], True),
        (ENCODED["utf16_be_bom"], True),
        (ENCODED["utf16_le_no_bom"], True),
        (b"", False),
        # A NUL in bytes that are not UTF-16 (odd count): read as UTF-8, so nothing to convert.
        (b"a\x00b", False),
        # A lone BOM is an empty UTF-16 file.
        (b"\xff\xfe", True),
    ],
)
def test_decode_text_flagged_says_when_the_bytes_were_utf16(raw: bytes, utf16: bool) -> None:
    assert tf.decode_text_flagged(raw)[1] is utf16


def test_decode_text_flagged_raises_on_bytes_that_are_not_text() -> None:
    with pytest.raises(UnicodeDecodeError):
        tf.decode_text_flagged(b"\x80abc")
    # Holds a NUL, is not UTF-16 LE (lone surrogate), and is not UTF-8.
    with pytest.raises(UnicodeDecodeError):
        tf.decode_text_flagged(b"\x00\xd8\x41\x00")


def test_is_plain_utf8_accepts_only_utf8_without_a_bom_or_nul(tmp_path: Path) -> None:
    assert tf.is_plain_utf8(_saved(tmp_path, '{"hooks": {}}'.encode("utf-8"))) is True
    assert tf.is_plain_utf8(_saved(tmp_path, "café".encode("utf-8"))) is True
    assert tf.is_plain_utf8(_saved(tmp_path, b"")) is True
    assert tf.is_plain_utf8(_saved(tmp_path, ENCODED["utf8_bom"])) is False
    assert tf.is_plain_utf8(_saved(tmp_path, ENCODED["utf16_le_bom"])) is False
    assert tf.is_plain_utf8(_saved(tmp_path, ENCODED["utf16_be_bom"])) is False
    assert tf.is_plain_utf8(_saved(tmp_path, "{}".encode("utf-16-le"))) is False
    assert tf.is_plain_utf8(_saved(tmp_path, b"\x80abc")) is False
