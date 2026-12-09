"""Antialiased raster art for the HIVE Voice bot panel.

Tk canvas primitives (ovals, lines, polygons) are not antialiased, so the orb,
mic, and hang-up icons look jagged on screen. This module draws the same shapes
with Pillow at `SS` times the on-screen size and downsamples them with LANCZOS,
so edges come out smooth at the panel's real pixel size.

Every `*_image` function takes `out_scale`. With `out_scale=4` the result is a
4x high-resolution image, which `scripts/assets/build_voice_art.py` exports as
PNG files for inspection and reuse.

Pillow is optional. When it is missing `AVAILABLE` is False and the panel keeps
its original vector drawing.
"""

from __future__ import annotations

import math
from typing import Callable

from hive_planner.launcher.theme import COLORS

try:
    from PIL import Image, ImageDraw

    AVAILABLE = True
except ImportError:  # pragma: no cover - the vector fallback is tested by monkeypatching this flag
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    AVAILABLE = False

SS = 4  # internal supersampling factor
MIC_SIZE = 56
HANGUP_SIZE = 34
SIDE_SIZE = 34

WHITE = (255, 255, 255, 255)


def _rgba(color: str) -> tuple[int, int, int, int]:
    if color == "white":
        return WHITE
    h = color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)


def blob_points(cx: float, cy: float, radius: float, phase: float, amp: float, steps: int = 16) -> list[float]:
    """Return a closed, wobbly ring of points for a smooth polygon."""
    points: list[float] = []
    for i in range(steps):
        theta = 2 * math.pi * i / steps
        wobble = 1 + amp * math.sin(3 * theta + phase) + 0.5 * amp * math.sin(5 * theta - phase * 1.3)
        r = radius * wobble
        points.extend((cx + r * math.cos(theta), cy + r * math.sin(theta)))
    return points


def _canvas(size: int):
    return Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))


def _finish(img, out_size: int):
    return img.resize((out_size, out_size), Image.LANCZOS)


def _box(x0: float, y0: float, x1: float, y1: float) -> list[float]:
    return [x0 * SS, y0 * SS, x1 * SS, y1 * SS]


def _stroke(draw, p0: tuple[float, float], p1: tuple[float, float], color, width: float) -> None:
    """A line with round caps, so line ends are smooth too."""
    w = width * SS
    draw.line([p0[0] * SS, p0[1] * SS, p1[0] * SS, p1[1] * SS], fill=color, width=round(w))
    r = w / 2
    for x, y in (p0, p1):
        draw.ellipse([x * SS - r, y * SS - r, x * SS + r, y * SS + r], fill=color)


def _build(size: int, out_scale: int, paint: Callable) -> object:
    img = _canvas(size)
    paint(ImageDraw.Draw(img))
    return _finish(img, size * out_scale)


def mic_image(listening: bool, out_scale: int = 1):
    """Mic toggle: green disc, white capsule with U cradle and stem. Listening adds a ring."""

    def paint(d) -> None:
        fill = COLORS["primary_light"] if listening else COLORS["primary"]
        d.ellipse(_box(2, 2, 54, 54), fill=_rgba(fill))
        if listening:
            d.ellipse(_box(5, 5, 51, 51), outline=WHITE, width=round(2 * SS))
        d.ellipse(_box(24, 11, 32, 19), fill=WHITE)
        d.rectangle(_box(24, 15, 32, 27), fill=WHITE)
        d.ellipse(_box(24, 23, 32, 31), fill=WHITE)
        # Lower half of a ring: PIL angles run clockwise from 3 o'clock, so 0..180 is the bottom.
        d.arc(_box(18, 16, 38, 38), start=0, end=180, fill=WHITE, width=round(2 * SS))
        _stroke(d, (28, 38), (28, 43), WHITE, 2)
        _stroke(d, (22, 43), (34, 43), WHITE, 2)

    return _build(MIC_SIZE, out_scale, paint)


def hangup_image(out_scale: int = 1):
    """End-call button: red disc with a white X."""

    def paint(d) -> None:
        d.ellipse(_box(2, 2, 32, 32), fill=_rgba(COLORS["error"]))
        _stroke(d, (12, 12), (22, 22), WHITE, 2)
        _stroke(d, (22, 12), (12, 22), WHITE, 2)

    return _build(HANGUP_SIZE, out_scale, paint)


def mute_image(muted: bool, out_scale: int = 1):
    """Speaker mute: small disc with a cone. A slash when playback is off."""

    def paint(d) -> None:
        fill = COLORS["error"] if muted else COLORS["muted"]
        d.ellipse(_box(2, 2, 32, 32), fill=_rgba(fill))
        d.rectangle(_box(9, 13, 14, 21), fill=WHITE)
        d.polygon(
            [14 * SS, 13 * SS, 22 * SS, 9 * SS, 22 * SS, 25 * SS, 14 * SS, 21 * SS],
            fill=WHITE,
        )
        if muted:
            _stroke(d, (10, 10), (24, 24), WHITE, 2)

    return _build(HANGUP_SIZE, out_scale, paint)


def side_image(out_scale: int = 1):
    """Side button: a small outlined card with two text lines (typed-instruction flow)."""

    def paint(d) -> None:
        muted = _rgba(COLORS["muted"])
        d.rectangle(_box(9, 9, 25, 25), outline=muted, width=round(2 * SS))
        _stroke(d, (13, 15), (21, 15), muted, 2)
        _stroke(d, (13, 19), (19, 19), muted, 2)

    return _build(SIDE_SIZE, out_scale, paint)


# Accent tint for the orb while the user (mic) is the active speaker. The model keeps the green.
USER_SPEAKING_TINT = "#38bdf8"


def _unit(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def orb_amp(listening: bool, model_level: float = 0.0, user_level: float = 0.0) -> float:
    """Wobble amplitude. Model speech widens it most; user speech adds a little."""
    return (0.09 if listening else 0.05) + 0.07 * _unit(model_level) + 0.03 * _unit(user_level)


def orb_accent(model_level: float = 0.0, user_level: float = 0.0) -> str:
    """Tint of the second orb layer: sky blue when the user is louder than the model, else green."""
    if _unit(user_level) > _unit(model_level) and _unit(user_level) > 0.0:
        return USER_SPEAKING_TINT
    return COLORS["primary_light"]


def orb_image(
    listening: bool,
    phase: float,
    size: int,
    out_scale: int = 1,
    *,
    model_level: float = 0.0,
    user_level: float = 0.0,
):
    """The breathing orb: four layered blobs. Transparent behind, so the card shows through.

    `model_level` (the assistant talking) makes the wobble bigger. `user_level` (the mic)
    adds a little wobble and switches the accent layer to a blue tint, so the two speakers look different.
    """
    cx = cy = size / 2
    amp = orb_amp(listening, model_level, user_level)
    accent = orb_accent(model_level, user_level)
    breathe = 1 + 0.04 * math.sin(phase)
    base = size * 0.40 * breathe
    layers = (
        (0.0, 0.0, 1.00, phase, "#c9ccd2"),
        (-10.0, -8.0, 0.78, phase * 1.3 + 1.0, accent),
        (8.0, 6.0, 0.52, phase * 0.9 + 2.0, "#9ca3af"),
        (-14.0, -14.0, 0.26, phase * 1.1, "#eef2f0"),
    )

    def paint(d) -> None:
        for dx, dy, scale, ph, fill in layers:
            pts = blob_points(cx + dx, cy + dy, base * scale, ph, amp, steps=64)
            d.polygon([v * SS for v in pts], fill=_rgba(fill))

    return _build(size, out_scale, paint)


def to_photo(pil_image, master):
    """Wrap a PIL image for a Tk canvas. Keep the returned object alive while it is shown."""
    from PIL import ImageTk

    return ImageTk.PhotoImage(pil_image, master=master)
