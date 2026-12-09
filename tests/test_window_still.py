"""One still picture of a screen rectangle (lavd-resize-scheduler R7)."""

from __future__ import annotations

import sys

import pytest

from hive_planner.launcher import window_still


def test_bgrx_rows_become_rgb_ppm() -> None:
    # Two pixels: blue-green-red-pad order in, red-green-blue order out.
    pixels = bytes([10, 20, 30, 0, 40, 50, 60, 255])

    assert window_still.bgrx_to_ppm(pixels, 2, 1) == b"P6\n2 1\n255\n" + bytes([30, 20, 10, 60, 50, 40])


def test_bgrx_to_ppm_rejects_a_buffer_of_the_wrong_size() -> None:
    with pytest.raises(ValueError):
        window_still.bgrx_to_ppm(bytes(7), 2, 1)
    with pytest.raises(ValueError):
        window_still.bgrx_to_ppm(b"", 0, 1)


@pytest.mark.parametrize("size", [(0, 10), (10, 0), (-4, 10), (window_still.MAX_SIDE + 1, 10)])
def test_grab_refuses_a_size_that_is_not_a_real_client_area(size, monkeypatch) -> None:
    def fail(*_args):
        raise AssertionError("the screen must not be read for a bad size")

    monkeypatch.setattr(window_still, "_grab_bgrx", fail)

    assert window_still.grab_ppm(0, 0, *size) is None


def test_grab_returns_none_off_windows(monkeypatch) -> None:
    monkeypatch.setattr(window_still.sys, "platform", "linux")
    monkeypatch.setattr(window_still, "_grab_bgrx", lambda *_args: bytes(4 * 4 * 4))

    assert window_still.grab_ppm(0, 0, 4, 4) is None


@pytest.mark.parametrize("error", [OSError("gdi"), AttributeError("windll"), MemoryError()])
def test_a_failed_gdi_call_gives_none_not_an_exception(error, monkeypatch) -> None:
    monkeypatch.setattr(window_still.sys, "platform", "win32")

    def boom(*_args):
        raise error

    monkeypatch.setattr(window_still, "_grab_bgrx", boom)

    assert window_still.grab_ppm(0, 0, 4, 4) is None


def test_grab_wraps_the_pixels_it_was_given(monkeypatch) -> None:
    monkeypatch.setattr(window_still.sys, "platform", "win32")
    seen: list[tuple] = []

    def fake(x, y, width, height):
        seen.append((x, y, width, height))
        return bytes([1, 2, 3, 0]) * (width * height)

    monkeypatch.setattr(window_still, "_grab_bgrx", fake)

    ppm = window_still.grab_ppm(5, 6, 3, 2)

    assert seen == [(5, 6, 3, 2)]
    assert ppm == b"P6\n3 2\n255\n" + bytes([3, 2, 1]) * 6


@pytest.mark.skipif(sys.platform != "win32", reason="GDI screen copy is Windows only")
def test_real_screen_copy_has_the_asked_size() -> None:
    ppm = window_still.grab_ppm(0, 0, 8, 6)

    # A session with no desktop cannot be copied. Then the answer is None, never a wrong picture.
    if ppm is not None:
        header = b"P6\n8 6\n255\n"
        assert ppm.startswith(header)
        assert len(ppm) == len(header) + 8 * 6 * 3
