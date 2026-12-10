"""Connecting percent for the Voice panel (0–99 while the Moshi gate runs).

100% is Listening, never a stuck Connecting 100. Time is an exponential curve
so a cold q8 load (~60 s) still moves. The Moshi child log can raise a floor.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

CONNECT_TAU_S = 26.0  # ~90% at 60 s; never reaches 100
# R53e: a cold PersonaPlex start reads weights for about 200 s (231 s measured to the handshake).
# The warm curve would show 99% for the last two minutes of that. The cold curve stays under
# COLD_CEILING until the child log shows the model warming up, and it still moves at 230 s.
COLD_TAU_S = 100.0
COLD_CEILING = 70
LOG_TAIL_BYTES = 32_768
FLOOR_WARMUP = 45
FLOOR_STEP = 72
_WARMUP = b"warming up the model"
_STEP = b"batched step"
_Q8_STEP = b"q8 step"  # PersonaPlex / Hive step counter (G180); working copy has no Moshi-RAG batch_runner line

_log_cache: tuple[str, int, int, int, int] | None = None  # path, mtime_ns, size, after_size, floor


def time_percent(elapsed_s: float) -> int:
    elapsed = max(0.0, float(elapsed_s))
    return min(99, int(round(100.0 * (1.0 - math.exp(-elapsed / CONNECT_TAU_S)))))


def cold_time_percent(elapsed_s: float) -> int:
    """Percent for a start that has to load the model first. Always below COLD_CEILING."""
    elapsed = max(0.0, float(elapsed_s))
    return min(COLD_CEILING - 1, int(round(COLD_CEILING * (1.0 - math.exp(-elapsed / COLD_TAU_S)))))


def log_progress_floor(text: bytes) -> int:
    floor = 0
    if _WARMUP in text:
        floor = FLOOR_WARMUP
    if _STEP in text or _Q8_STEP in text:
        floor = max(floor, FLOOR_STEP)
    return floor


def _tail_bytes(path: Path, cap: int = LOG_TAIL_BYTES, *, after_size: int = 0) -> bytes:
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        start = max(0, min(int(after_size), size))
        begin = max(start, size - cap)
        if begin >= size:
            return b""
        handle.seek(begin)
        return handle.read(size - begin)


def log_file_floor(path: Path | None, *, after_size: int = 0) -> int:
    """Floor from new bytes in the Moshi child log. 0 when missing or unchanged since connect."""
    global _log_cache
    if path is None:
        return 0
    try:
        st = path.stat()
    except OSError:
        return 0
    size = int(st.st_size)
    after = max(0, int(after_size))
    if size <= after:
        return 0
    key = (str(path), int(getattr(st, "st_mtime_ns", 0) or 0), size, after)
    cached = _log_cache
    if cached is not None and cached[:4] == key:
        return cached[4]
    try:
        floor = log_progress_floor(_tail_bytes(path, after_size=after))
    except OSError:
        floor = 0
    _log_cache = (*key, floor)
    return floor


def connecting_percent(
    started_mono: float,
    *,
    now_mono: float | None = None,
    log_path: Path | None = None,
    after_size: int = 0,
    clock: Any = None,
    cold: bool = False,
) -> int:
    """0–99 while Connecting. Does not return 100 (that is Listening).

    `cold` says Hive has no speech child running, so this connect loads the model (R53e).
    """
    import time

    now = float(now_mono) if now_mono is not None else float((clock or time.monotonic)())
    elapsed = now - float(started_mono)
    timed = cold_time_percent(elapsed) if cold else time_percent(elapsed)
    floor = log_file_floor(log_path, after_size=after_size)
    return max(0, min(99, max(timed, floor)))


def format_connecting_greeting(percent: int, *, prefix: str = "Connecting...") -> str:
    return f"{prefix} {max(0, min(99, int(percent)))}%"
