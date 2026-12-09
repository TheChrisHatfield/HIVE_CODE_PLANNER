"""Connecting percent: 0–99 while the Moshi gate runs. Never 100."""

from __future__ import annotations

from pathlib import Path

from hive_planner.voice_connect_progress import (
    connecting_percent,
    format_connecting_greeting,
    log_progress_floor,
    time_percent,
)


def test_time_percent_starts_at_zero_and_never_hits_100() -> None:
    assert time_percent(0) == 0
    assert 1 <= time_percent(1) <= 10
    assert 80 <= time_percent(60) <= 99
    assert time_percent(10_000) == 99


def test_log_warmup_and_step_raise_floor() -> None:
    assert log_progress_floor(b"idle") == 0
    assert log_progress_floor(b"warming up the model\n") == 45
    assert log_progress_floor(b"warming up the model\nbatched step (1/1 active) took 77.1ms\n") == 72
    assert log_progress_floor(b"q8 step count=12 window_s=2.00 rate=6.00/s\n") == 72


def test_connecting_percent_uses_log_floor(tmp_path: Path) -> None:
    log = tmp_path / "moshi-server.log"
    log.write_bytes(b"warming up the model\n")
    pct = connecting_percent(0.0, now_mono=0.0, log_path=log)
    assert pct == 45
    log.write_bytes(b"warming up the model\nbatched step (1/1 active) took 77.1ms\n")
    pct = connecting_percent(0.0, now_mono=0.0, log_path=log)
    assert pct == 72
    log.write_bytes(b"q8 step count=3 window_s=1.00 rate=3.00/s\n")
    pct = connecting_percent(0.0, now_mono=0.0, log_path=log)
    assert pct == 72


def test_connecting_percent_ignores_log_bytes_from_before_connect(tmp_path: Path) -> None:
    log = tmp_path / "moshi-server.log"
    old = b"warming up the model\nbatched step (1/1 active) took 77.1ms\n"
    log.write_bytes(old)
    assert connecting_percent(0.0, now_mono=0.0, log_path=log, after_size=len(old)) == 0
    log.write_bytes(old + b"warming up the model\n")
    assert connecting_percent(0.0, now_mono=0.0, log_path=log, after_size=len(old)) == 45


def test_format_connecting_greeting() -> None:
    assert format_connecting_greeting(0) == "Connecting... 0%"
    assert format_connecting_greeting(99) == "Connecting... 99%"
