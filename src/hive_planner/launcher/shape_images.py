"""Pixel rows for one rounded rectangle (launcher-shell-style R3).

The launcher draws its rounded cards, panels, pill buttons, and tab chips with
ttk image elements. This module makes the pixels for one such image. It does not
import Tk, so the shape can be tested as plain data.

The image is opaque. A pixel on the curve is a blend of the shape's colour and
the colour of the surface behind it, so Tk never has to blend at draw time.

Spec: docs/specs/launcher-shell-style/spec.md (R1, R3).
"""

from __future__ import annotations

import math


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    """``#rrggbb`` to three 0-255 numbers."""
    text = color.strip()
    if len(text) != 7 or not text.startswith("#"):
        raise ValueError(f"not a #rrggbb colour: {color!r}")
    try:
        return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)
    except ValueError:
        raise ValueError(f"not a #rrggbb colour: {color!r}") from None


def mix(first: str, second: str, share: float) -> str:
    """Blend of two colours. ``share`` 0 is all ``first``, 1 is all ``second``."""
    t = min(1.0, max(0.0, float(share)))
    a, b = hex_to_rgb(first), hex_to_rgb(second)
    red, green, blue = (round(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return f"#{red:02x}{green:02x}{blue:02x}"


def _coverage(px: float, py: float, left: float, top: float, right: float, bottom: float, radius: float) -> float:
    """How much of the pixel centred at (px, py) lies inside the rounded rectangle, 0 to 1."""
    half_w, half_h = (right - left) / 2.0, (bottom - top) / 2.0
    if half_w <= 0 or half_h <= 0:
        return 0.0
    r = min(radius, half_w, half_h)
    qx = abs(px - (left + half_w)) - (half_w - r)
    qy = abs(py - (top + half_h)) - (half_h - r)
    outside = math.hypot(max(qx, 0.0), max(qy, 0.0))
    distance = outside + min(max(qx, qy), 0.0) - r
    return min(1.0, max(0.0, 0.5 - distance))


def rounded_rows(
    width: int,
    height: int,
    radius: float,
    *,
    fill: str,
    outside: str,
    line: str | None = None,
    line_width: float = 1.0,
    inset: tuple[int, int, int, int] = (0, 0, 0, 0),
) -> list[list[str]]:
    """Rows of ``#rrggbb`` pixels: a rounded rectangle of ``fill`` on ``outside``.

    ``line`` draws a border of ``line_width`` just inside the edge. ``inset`` is
    (left, top, right, bottom) pixels of ``outside`` kept around the shape.
    """
    width, height = int(width), int(height)
    if width < 1 or height < 1:
        raise ValueError("width and height must be at least 1")
    if radius < 0 or line_width < 0 or any(part < 0 for part in inset):
        raise ValueError("radius, line_width, and inset must not be negative")
    left, top = float(inset[0]), float(inset[1])
    right, bottom = float(width - inset[2]), float(height - inset[3])
    blends: dict[tuple[float, float], str] = {}
    rows: list[list[str]] = []
    for y in range(height):
        row: list[str] = []
        for x in range(width):
            px, py = x + 0.5, y + 0.5
            outer = _coverage(px, py, left, top, right, bottom, radius)
            if line is None:
                inner = outer
            else:
                inner = _coverage(
                    px, py, left + line_width, top + line_width, right - line_width, bottom - line_width,
                    max(0.0, radius - line_width),
                )
            key = (round(outer, 3), round(inner, 3))
            colour = blends.get(key)
            if colour is None:
                colour = mix(outside, line if line is not None else fill, key[0])
                if line is not None:
                    colour = mix(colour, fill, key[1] / key[0]) if key[0] > 0 else colour
                blends[key] = colour
            row.append(colour)
        rows.append(row)
    return rows


def stretch_plan(
    rows: list[list[str]],
    border: tuple[int, int, int, int],
    size: tuple[int, int],
) -> list[tuple[list[list[str]], tuple[int, int, int, int]]]:
    """Pieces that paint ``rows`` at the larger ``size`` by repeating its middle.

    ``border`` is (left, top, right, bottom): the parts that keep their size, as in
    a ttk image element. Each piece is (pixel rows, (x1, y1, x2, y2)); a piece
    smaller than its box repeats to fill it, which is what ``PhotoImage.put`` does
    with ``to=``. So a large image costs nine small ``put`` calls, not one per pixel.

    Tk paints an image element by repeating the middle of its image. A small
    middle on a wide card is hundreds of repeats at every redraw, so the launcher
    stretches its shapes once, here, to a large middle.
    """
    left, top, right, bottom = (int(part) for part in border)
    width, height = int(size[0]), int(size[1])
    if not rows or not rows[0]:
        raise ValueError("rows must hold at least one pixel")
    small_w, small_h = len(rows[0]), len(rows)
    if min(left, top, right, bottom) < 0:
        raise ValueError("border must not be negative")
    if small_w <= left + right or small_h <= top + bottom:
        raise ValueError("rows must be larger than their border")
    if width < small_w or height < small_h:
        raise ValueError("size must not be smaller than rows")
    columns = [(0, left, 0, left), (left, small_w - right, left, width - right), (small_w - right, small_w, width - right, width)]
    lines = [(0, top, 0, top), (top, small_h - bottom, top, height - bottom), (small_h - bottom, small_h, height - bottom, height)]
    pieces: list[tuple[list[list[str]], tuple[int, int, int, int]]] = []
    for from_y1, from_y2, to_y1, to_y2 in lines:
        for from_x1, from_x2, to_x1, to_x2 in columns:
            if from_x2 <= from_x1 or from_y2 <= from_y1:
                continue
            block = [row[from_x1:from_x2] for row in rows[from_y1:from_y2]]
            pieces.append((block, (to_x1, to_y1, to_x2, to_y2)))
    return pieces


def put_data(rows: list[list[str]]) -> str:
    """The rows in the form ``PhotoImage.put`` takes: one braced list per row."""
    return " ".join("{" + " ".join(row) + "}" for row in rows)
