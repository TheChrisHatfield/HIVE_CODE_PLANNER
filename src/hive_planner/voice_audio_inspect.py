"""Read-only audio-path inspect payload for Moshi stutter diagnosis (no Moshi 0x00)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_STEP_RE = re.compile(r"batched step \([^)]+\) took ([\d.]+)ms")
_Q8_COUNT_RE = re.compile(r"q8 step count=(\d+) window_s=([\d.]+) rate=([\d.]+)/s")
_Q8_RECV_RE = re.compile(r"q8 recv count=(\d+) window_s=([\d.]+) rate=([\d.]+)/s")
_Q8_LOOP_RE = re.compile(
    r"q8 loop passes=(\d+) ran=(\d+) idle=(\d+) step_ms_mean=([\d.]+) gap_ms_mean=([\d.]+)"
    r" depth_max=(\d+) depth_mean=([\d.]+)"
)
_Q8_STT_RE = re.compile(
    r"q8 stt frames=(\d+) window_s=([\d.]+) mean_ms=([\d.]+) max_ms=([\d.]+)"
)
Q8_LOOP_GAP_MS = 40.0
Q8_LOOP_BACKLOG_DEPTH = 20.0
_STEP_TAIL_BYTES = 80_000
_STEP_HEAD_SCAN = 512_000
_STEP_HEAD_CHUNK = 65_536
_STARTUP_SCAN = 2_000_000
_STARTUP_MARK = b"warming up the model"
_PA_OUTPUT_UNDERFLOW = 4  # PortAudio paOutputUnderflow


def portaudio_output_underflow(status: Any) -> bool:
    """True only when the underflow bit is set. Do not bool() the enum member (always true)."""
    if status is None:
        return False
    try:
        flag = getattr(type(status), "output_underflow", None)
        if flag is not None:
            return bool(status & flag)
    except Exception:
        pass
    try:
        return bool(int(status) & _PA_OUTPUT_UNDERFLOW)
    except (TypeError, ValueError):
        return False

_ACTIVE_IO: Any = None
_LAST_SPEAKER: dict[str, Any] = {"open": False}


def register_audio_io(io: Any | None) -> None:
    global _ACTIVE_IO
    _ACTIVE_IO = io


def store_last_speaker(row: dict[str, Any]) -> None:
    global _LAST_SPEAKER
    _LAST_SPEAKER = dict(row)


def audio_levels() -> tuple[float, float]:
    """(model, user) activity 0..1 from the live call. (0.0, 0.0) when no call is open."""
    io = _ACTIVE_IO
    if io is None or not hasattr(io, "levels"):
        return 0.0, 0.0
    try:
        model, user = io.levels()
        return float(model), float(user)
    except Exception:  # noqa: BLE001 - a meter fault must never break the panel poll
        return 0.0, 0.0


def speaker_snapshot() -> dict[str, Any]:
    io = _ACTIVE_IO
    if io is not None and hasattr(io, "snapshot"):
        return io.snapshot()
    return dict(_LAST_SPEAKER)


def parse_moshi_step_ms(text: str) -> list[float]:
    return [float(m.group(1)) for m in _STEP_RE.finditer(text or "")]


def parse_q8_step_counters(text: str) -> list[dict[str, float]]:
    """Rows from `q8 step count=N window_s=S rate=R/s` lines (written by the q8 step counter)."""
    return [
        {"count": int(m.group(1)), "window_s": float(m.group(2)), "rate": float(m.group(3))}
        for m in _Q8_COUNT_RE.finditer(text or "")
    ]


def parse_q8_recv_counters(text: str) -> list[dict[str, float]]:
    """Rows from `q8 recv count=N window_s=S rate=R/s` lines (written by the q8 recv counter)."""
    return [
        {"count": int(m.group(1)), "window_s": float(m.group(2)), "rate": float(m.group(3))}
        for m in _Q8_RECV_RE.finditer(text or "")
    ]


def parse_q8_loop_rows(text: str) -> list[dict[str, float]]:
    """Rows from `q8 loop passes=...` lines (written by the loop probe)."""
    return [
        {
            "passes": int(m.group(1)),
            "ran": int(m.group(2)),
            "idle": int(m.group(3)),
            "step_ms_mean": float(m.group(4)),
            "gap_ms_mean": float(m.group(5)),
            "depth_max": int(m.group(6)),
            "depth_mean": float(m.group(7)),
        }
        for m in _Q8_LOOP_RE.finditer(text or "")
    ]


def parse_q8_stt_rows(text: str) -> list[dict[str, float]]:
    """Rows from `q8 stt frames=...` lines (written by the STT send_audio timer)."""
    return [
        {
            "frames": int(m.group(1)),
            "window_s": float(m.group(2)),
            "mean_ms": float(m.group(3)),
            "max_ms": float(m.group(4)),
        }
        for m in _Q8_STT_RE.finditer(text or "")
    ]


def _first_step_from_start(handle: Any, *, cap: int) -> list[float]:
    """First batched-step ms from the current handle position, up to `cap` bytes."""
    carry = ""
    read = 0
    while read < cap:
        raw = handle.read(min(_STEP_HEAD_CHUNK, cap - read))
        if not raw:
            break
        read += len(raw)
        text = carry + raw.decode("utf-8", errors="replace")
        steps = parse_moshi_step_ms(text)
        if steps:
            return steps[:1]
        nl = text.rfind("\n")
        carry = text[nl + 1 :] if nl >= 0 else text[-200:]
    return []


def _offset_after_last_startup(handle: Any, size: int) -> int | None:
    """Byte after the last `warming up the model` in the last `_STARTUP_SCAN` bytes.

    The child log is append-only across launches. The first step in the file is an old session.
    """
    if size <= 0:
        return None
    needle = _STARTUP_MARK
    overlap = max(0, len(needle) - 1)
    pos = size
    begin = max(0, size - _STARTUP_SCAN)
    carry = b""
    while pos > begin:
        start = max(begin, pos - _STEP_HEAD_CHUNK)
        handle.seek(start)
        data = handle.read(pos - start)
        window = data + carry
        found = window.rfind(needle)
        if found >= 0:
            return start + found + len(needle)
        carry = window[:overlap]
        if start <= begin:
            break
        pos = start
    return None


def moshi_step_summary(log_path: Path, *, limit: int = 80) -> dict[str, Any]:
    if not log_path.is_file():
        return {"log": str(log_path), "present": False, "steps_ms": [], "count": 0}
    try:
        size = log_path.stat().st_size
        head_steps: list[float] = []
        with log_path.open("rb") as handle:
            mark = _offset_after_last_startup(handle, size)
            if mark is not None:
                handle.seek(mark)
                head_steps = _first_step_from_start(handle, cap=min(_STEP_HEAD_SCAN, max(0, size - mark)))
            elif size > _STEP_TAIL_BYTES:
                handle.seek(0)
                head_steps = _first_step_from_start(handle, cap=min(_STEP_HEAD_SCAN, size))
            if size > _STEP_TAIL_BYTES:
                handle.seek(size - _STEP_TAIL_BYTES)
                raw = handle.read()
                nl = raw.find(b"\n")
                if 0 <= nl < len(raw) - 1:
                    raw = raw[nl + 1 :]
                blob = raw.decode("utf-8", errors="replace")
            else:
                handle.seek(0)
                blob = handle.read().decode("utf-8", errors="replace")
    except OSError as exc:
        return {"log": str(log_path), "present": False, "error": str(exc), "steps_ms": [], "count": 0}
    steps = parse_moshi_step_ms(blob)[-limit:]
    counters = parse_q8_step_counters(blob)
    recv_counters = parse_q8_recv_counters(blob)
    row: dict[str, Any] = {
        "log": str(log_path),
        "present": True,
        "count": len(steps),
        "steps_ms": steps[-12:],
    }
    if counters:
        last = counters[-1]
        row["q8_step_count"] = last["count"]
        row["q8_step_rate_per_s"] = last["rate"]
        row["q8_step_window_s"] = last["window_s"]
    if recv_counters:
        last_recv = recv_counters[-1]
        row["q8_recv_count"] = last_recv["count"]
        row["q8_recv_rate_per_s"] = last_recv["rate"]
        row["q8_recv_window_s"] = last_recv["window_s"]
    # Use the latest busy window (at least half the passes ran); idle windows say nothing about the gap.
    active_loop = [r for r in parse_q8_loop_rows(blob) if r["passes"] and r["ran"] * 2 >= r["passes"]]
    if active_loop:
        last_loop = active_loop[-1]
        row["q8_loop_passes"] = last_loop["passes"]
        row["q8_loop_ran"] = last_loop["ran"]
        row["q8_loop_step_ms_mean"] = last_loop["step_ms_mean"]
        row["q8_loop_gap_ms_mean"] = last_loop["gap_ms_mean"]
        row["q8_loop_depth_max"] = last_loop["depth_max"]
        row["q8_loop_depth_mean"] = last_loop["depth_mean"]
    stt_rows = parse_q8_stt_rows(blob)
    if stt_rows:
        last_stt = stt_rows[-1]
        row["q8_stt_frames"] = last_stt["frames"]
        row["q8_stt_window_s"] = last_stt["window_s"]
        row["q8_stt_mean_ms"] = last_stt["mean_ms"]
        row["q8_stt_max_ms"] = last_stt["max_ms"]
    if steps:
        ordered = sorted(steps)
        row["window_first_ms"] = steps[0]
        row["first_ms"] = steps[0]
        row["last_ms"] = steps[-1]
        row["min_ms"] = ordered[0]
        row["max_ms"] = ordered[-1]
        row["median_ms"] = ordered[len(ordered) // 2]
        row["over_80_ms"] = sum(1 for value in steps if value > 80.0)
        row["over_100_ms"] = sum(1 for value in steps if value > 100.0)
    if head_steps:
        row["log_first_ms"] = head_steps[0]
        row["first_ms"] = head_steps[0]
    elif size <= _STEP_TAIL_BYTES and steps:
        row["log_first_ms"] = steps[0]
    return row


def classify_stutter(speaker: dict[str, Any], moshi: dict[str, Any]) -> dict[str, Any]:
    """Name competing causes. Does not pick a fix. Empty likely means not enough of a live call."""
    likely: list[str] = []
    underruns = int(speaker.get("underruns") or 0)
    pa_under = int(speaker.get("pa_underflows") or 0)
    median = moshi.get("median_ms")
    max_step = moshi.get("max_ms")
    max_gap = speaker.get("max_play_gap_ms")
    max_cb = speaker.get("max_callback_ms")
    play_sr = speaker.get("play_sr")
    mic_sr = speaker.get("mic_sr")
    if underruns > 0 or pa_under > 0:
        if median is not None and float(median) <= 80.0:
            likely.append("speaker_underrun_while_moshi_realtime")
        elif median is not None and float(median) > 85.0:
            likely.append("speaker_underrun_and_moshi_step_slow")
        else:
            likely.append("speaker_underrun")
    if median is not None and float(median) > 85.0:
        likely.append("moshi_gpu_step_over_frame")
    if max_step is not None and float(max_step) > 200.0:
        likely.append("moshi_step_spike")
    log_first = moshi.get("log_first_ms")
    if log_first is not None and float(log_first) > 200.0:
        likely.append("moshi_warmup_step")
    if max_gap is not None and float(max_gap) > 200.0:
        likely.append("model_audio_arrival_gap")
    if max_cb is not None and float(max_cb) > 8.0:
        likely.append("speaker_callback_too_slow")
    loop_ran = moshi.get("q8_loop_ran")
    loop_passes = moshi.get("q8_loop_passes")
    if loop_ran and loop_passes and int(loop_ran) / int(loop_passes) >= 0.9:
        depth_mean = moshi.get("q8_loop_depth_mean")
        if depth_mean is not None and float(depth_mean) > Q8_LOOP_BACKLOG_DEPTH:
            likely.append("q8_loop_backlog")
        gap = moshi.get("q8_loop_gap_ms_mean")
        if gap is not None and float(gap) > Q8_LOOP_GAP_MS:
            likely.append("q8_loop_gap_scheduling")
    if play_sr and mic_sr and int(play_sr) != int(mic_sr):
        likely.append("resample_active")
    keep = int(speaker.get("keep_samples") or 0)
    preroll = int(speaker.get("preroll_samples") or 0)
    queued = int(speaker.get("queued_samples") or 0)
    if speaker.get("open"):
        if speaker.get("muted"):
            likely.append("speaker_muted")
        else:
            refill = int(speaker.get("refill_samples") or 0)
            if speaker.get("rebuffering"):
                if refill and queued < refill:
                    likely.append("speaker_refill_wait")
            elif speaker.get("primed_once") and not speaker.get("primed") and keep and queued < keep:
                likely.append("speaker_keep_wait")
            if not speaker.get("primed_once") and not speaker.get("primed") and preroll and queued < preroll:
                likely.append("speaker_preroll_wait")
    if not speaker.get("open") and not moshi.get("count"):
        likely.append("no_live_call")
    return {
        "likely": likely,
        "note": "likely is evidence tags, not a patch. speaker_underrun is Hive playback holes; moshi_* / q8 step is the speech-child GPU step.",
    }


def audio_inspect_payload(hive_root: Path, *, speaker_source: str = "process") -> dict[str, Any]:
    speaker = speaker_snapshot()
    log_path = Path(hive_root) / ".hive" / "voice-bot" / "moshi-server.log"
    moshi = moshi_step_summary(log_path)
    classified = classify_stutter(speaker, moshi)
    if speaker_source != "gui" and "speaker_counters_not_from_gui" not in classified["likely"]:
        classified["likely"].insert(0, "speaker_counters_not_from_gui")
    from hive_planner.config import RepoPaths
    from hive_planner.voice_bot import VoiceBotError, load_voice_bot_config_for_speech, speech_child_inspect

    try:
        child = speech_child_inspect(load_voice_bot_config_for_speech(RepoPaths(root=hive_root)))
    except (VoiceBotError, OSError):
        child = speech_child_inspect(None)
    return {
        "ok": True,
        "speaker": speaker,
        "speaker_source": speaker_source,
        "moshi_steps": moshi,
        "classify": classified,
        **child,
    }
