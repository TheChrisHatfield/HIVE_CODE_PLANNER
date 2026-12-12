"""Audio inspect payload: speaker underruns vs Moshi GPU step times. No Moshi 0x00."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
pytest.importorskip("numpy", reason="optional test dependency: numpy")

import numpy as np

from hive_planner.mcp_server import call_tool, list_tool_names
from hive_planner.voice_audio_inspect import (
    audio_inspect_payload,
    classify_stutter,
    moshi_step_summary,
    parse_moshi_step_ms,
    portaudio_output_underflow,
    register_audio_io,
    speaker_snapshot,
    store_last_speaker,
)
from hive_planner.voice_moshi import PLAY_OUT_BLOCK_FRAMES, PLAY_PREROLL_SAMPLES, SoundDeviceIO


@pytest.fixture(autouse=True)
def _isolate_default_hive_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "_isolated_hive_root"
    empty.mkdir(exist_ok=True)
    monkeypatch.setattr("hive_planner.runtime_paths.default_hive_root", lambda: empty)


class _Stream:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.samplerate = kwargs.get("samplerate")

    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None

    def close(self) -> None:
        return None


class _FakeSd:
    def __init__(self) -> None:
        self.inputs: list[_Stream] = []
        self.outputs: list[_Stream] = []

    def InputStream(self, **kwargs):  # noqa: N802
        stream = _Stream(**kwargs)
        self.inputs.append(stream)
        return stream

    def OutputStream(self, **kwargs):  # noqa: N802
        stream = _Stream(**kwargs)
        self.outputs.append(stream)
        return stream


def test_portaudio_underflow_ignores_unset_enum_member() -> None:
    from enum import IntFlag

    class _Flags(IntFlag):
        output_underflow = 4

    assert portaudio_output_underflow(None) is False
    assert portaudio_output_underflow(0) is False
    assert portaudio_output_underflow(4) is True
    assert portaudio_output_underflow(_Flags(0)) is False
    assert portaudio_output_underflow(_Flags(4)) is True


def test_moshi_step_summary_reads_warmup_from_log_head(tmp_path) -> None:
    log = tmp_path / "moshi-server.log"
    warmup = "batched step (1/1 active) took 481.2ms\n"
    later = "batched step (1/1 active) took 77.1ms\n"
    log.write_text(warmup + ("x" * 90_000) + later, encoding="utf-8")
    row = moshi_step_summary(log)
    assert row["log_first_ms"] == 481.2
    assert row["first_ms"] == 481.2
    assert row["window_first_ms"] == 77.1
    tagged = classify_stutter({"open": True, "underruns": 0}, row)
    assert "moshi_warmup_step" in tagged["likely"]


def test_moshi_step_summary_uses_warmup_after_last_child_start(tmp_path) -> None:
    log = tmp_path / "moshi-server.log"
    old = "warming up the model\nbatched step (1/1 active) took 655.7ms\n"
    new = "warming up the model\nbatched step (1/1 active) took 481.2ms\n"
    later = "batched step (1/1 active) took 77.1ms\n"
    log.write_text(old + ("z" * 90_000) + new + later, encoding="utf-8")
    row = moshi_step_summary(log)
    assert row["log_first_ms"] == 481.2
    assert row["first_ms"] == 481.2
    assert 655.7 not in row.get("steps_ms", [])


def test_moshi_step_summary_does_not_use_tail_as_warmup_when_session_has_no_step(tmp_path) -> None:
    log = tmp_path / "moshi-server.log"
    later = "batched step (1/1 active) took 250.0ms\n"
    log.write_text("warming up the model\n" + ("n" * 600_000) + later, encoding="utf-8")
    row = moshi_step_summary(log)
    assert "log_first_ms" not in row
    tagged = classify_stutter({"open": True, "underruns": 0}, row)
    assert "moshi_warmup_step" not in tagged["likely"]


def test_moshi_step_summary_finds_warmup_after_long_traceback(tmp_path) -> None:
    log = tmp_path / "moshi-server.log"
    prefix = "traceback line\n" * 8000
    warmup = "batched step (1/1 active) took 481.2ms\n"
    later = "batched step (1/1 active) took 77.1ms\n"
    log.write_text(prefix + warmup + ("y" * 90_000) + later, encoding="utf-8")
    assert log.stat().st_size > 100_000
    row = moshi_step_summary(log)
    assert row["log_first_ms"] == 481.2
    assert row["first_ms"] == 481.2


def test_moshi_step_summary_reports_latest_q8_recv_and_step_rates(tmp_path) -> None:
    log = tmp_path / "moshi-server.log"
    log.write_text(
        "q8 step count=1358 window_s=5.06 rate=6.52/s\n"
        "q8 recv count=2812 window_s=5.05 rate=12.49/s pcm_samples=120960\n"
        "q8 step count=1390 window_s=5.06 rate=6.32/s\n"
        "q8 recv count=2875 window_s=5.00 rate=12.60/s pcm_samples=120960\n",
        encoding="utf-8",
    )
    row = moshi_step_summary(log)
    assert row["q8_recv_count"] == 2875
    assert row["q8_recv_rate_per_s"] == 12.6
    assert row["q8_recv_window_s"] == 5.0
    assert row["q8_step_rate_per_s"] == 6.32
    assert row["q8_step_count"] == 1390


def test_moshi_step_summary_omits_recv_keys_without_recv_lines(tmp_path) -> None:
    log = tmp_path / "moshi-server.log"
    log.write_text("q8 step count=10 window_s=5.00 rate=2.00/s\n", encoding="utf-8")
    row = moshi_step_summary(log)
    assert "q8_recv_rate_per_s" not in row
    assert row["q8_step_rate_per_s"] == 2.0


def test_parse_moshi_step_ms_from_log_text() -> None:
    text = (
        "16:39:39.47 WARNING batched step (1/1 active) took 481.2ms\n"
        "16:39:41.32 WARNING batched step (1/1 active) took 77.1ms\n"
        "16:39:42.29 WARNING batched step (1/1 active) took 77.2ms\n"
    )
    assert parse_moshi_step_ms(text) == [481.2, 77.1, 77.2]


def test_classify_separates_speaker_hole_from_slow_gpu() -> None:
    speaker = {"underruns": 4, "pa_underflows": 0, "open": True, "play_sr": 48000, "mic_sr": 24000}
    fast = classify_stutter(speaker, {"median_ms": 77.0, "max_ms": 78.0, "count": 20})
    slow = classify_stutter(speaker, {"median_ms": 92.0, "max_ms": 510.0, "count": 20})
    assert "speaker_underrun_while_moshi_realtime" in fast["likely"]
    assert "moshi_gpu_step_over_frame" in slow["likely"]
    assert "resample_active" in fast["likely"]
    assert "speech-child GPU step" in fast["note"]
    assert "q8 child GPU step" not in fast["note"]
    keep = classify_stutter(
        {
            "underruns": 0,
            "pa_underflows": 0,
            "open": True,
            "play_sr": 44100,
            "mic_sr": 24000,
            "primed": False,
            "primed_once": True,
            "queued_samples": 100,
            "keep_samples": 28224,
        },
        {"median_ms": 78.0, "max_ms": 79.0, "count": 10},
    )
    assert "speaker_keep_wait" in keep["likely"]
    refill = classify_stutter(
        {
            "underruns": 0,
            "open": True,
            "play_sr": 44100,
            "mic_sr": 24000,
            "primed": False,
            "primed_once": True,
            "rebuffering": True,
            "queued_samples": 100,
            "keep_samples": 28224,
            "refill_samples": 14112,
        },
        {"median_ms": 78.0, "max_ms": 79.0, "count": 10},
    )
    assert "speaker_refill_wait" in refill["likely"]
    assert "speaker_keep_wait" not in refill["likely"]
    filling = classify_stutter(
        {
            "underruns": 0,
            "open": True,
            "play_sr": 44100,
            "mic_sr": 24000,
            "primed": False,
            "primed_once": True,
            "rebuffering": True,
            "queued_samples": 20000,
            "keep_samples": 28224,
            "refill_samples": 14112,
        },
        {"median_ms": 78.0, "count": 10},
    )
    assert "speaker_refill_wait" not in filling["likely"]
    assert "speaker_keep_wait" not in filling["likely"]
    muted = classify_stutter(
        {
            "underruns": 0,
            "open": True,
            "muted": True,
            "play_sr": 44100,
            "mic_sr": 24000,
            "primed": False,
            "primed_once": True,
            "queued_samples": 0,
            "keep_samples": 28224,
            "preroll_samples": 56448,
            "refill_samples": 14112,
            "rebuffering": False,
        },
        {"median_ms": 78.0, "count": 4},
    )
    assert "speaker_muted" in muted["likely"]
    assert "speaker_keep_wait" not in muted["likely"]
    assert "speaker_refill_wait" not in muted["likely"]
    assert "speaker_preroll_wait" not in muted["likely"]
    hung_up = classify_stutter(
        {
            "underruns": 0,
            "open": False,
            "primed": False,
            "primed_once": True,
            "queued_samples": 100,
            "keep_samples": 28224,
            "play_sr": 44100,
            "mic_sr": 24000,
        },
        {"count": 0},
    )
    assert "speaker_keep_wait" not in hung_up["likely"]
    preroll = classify_stutter(
        {
            "underruns": 0,
            "open": True,
            "primed": False,
            "primed_once": False,
            "queued_samples": 10,
            "preroll_samples": 56448,
            "play_sr": 44100,
            "mic_sr": 24000,
        },
        {"median_ms": 78.0, "count": 4},
    )
    assert "speaker_preroll_wait" in preroll["likely"]
    assert "speaker_keep_wait" not in preroll["likely"]


def test_sounddevice_io_counts_preroll_silence_and_underrun() -> None:
    fake = _FakeSd()
    io = SoundDeviceIO(sample_rate=24000, sounddevice=fake)
    io.open()
    out_cb = fake.outputs[-1].kwargs["callback"]
    hole = np.zeros((32, 1), dtype=np.float32)
    io._last_cb_ms = -1.0
    out_cb(hole, 32, None, None)
    snap = io.snapshot()
    assert snap["silent_callbacks"] >= 1
    assert snap["last_callback_ms"] >= 0.0, "preroll silence must still record callback time"
    assert snap["underruns"] == 0
    assert PLAY_OUT_BLOCK_FRAMES == 1
    assert snap["out_block_samples"] == 1920 * PLAY_OUT_BLOCK_FRAMES
    assert snap["keep_samples"] == 1920 * 8
    assert snap["primed_once"] is False
    assert snap["last_callback_samples"] == 32
    assert snap["last_filled_samples"] == 0
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.2, dtype=np.float32))
    drain = np.zeros((PLAY_PREROLL_SAMPLES + 64, 1), dtype=np.float32)
    out_cb(drain, PLAY_PREROLL_SAMPLES + 64, None, None)
    snap = io.snapshot()
    assert snap["underruns"] >= 1
    assert snap["last_callback_samples"] == PLAY_PREROLL_SAMPLES + 64
    assert snap["last_filled_samples"] == PLAY_PREROLL_SAMPLES
    holes = snap["underruns"]
    assert snap["rebuffering"] is False
    assert snap["primed"] is True
    io._last_play_mono = time.monotonic() - 1.0
    idle = np.zeros((32, 1), dtype=np.float32)
    out_cb(idle, 32, None, None)
    snap = io.snapshot()
    assert snap["underruns"] == holes, "silence after speech must not count as a stutter hole"
    assert snap["primed"] is False
    assert snap["primed_once"] is True
    assert snap["rebuffering"] is False
    assert snap["start_samples"] == snap["keep_samples"]
    io._primed = True
    io._rebuffer = False
    io._last_play_mono = time.monotonic() - 1.0
    idle2 = np.zeros((32, 1), dtype=np.float32)
    out_cb(idle2, 32, None, None)
    snap = io.snapshot()
    assert snap["idle_callbacks"] >= 1
    assert snap["start_samples"] == snap["keep_samples"]
    io.close()
    last = speaker_snapshot()
    assert last["underruns"] >= 1
    assert last["open"] is False


def test_hive_inspect_audio_is_listed_and_does_not_need_gui(tmp_path) -> None:
    assert "hive_inspect_audio" in list_tool_names()
    register_audio_io(None)
    store_last_speaker({"open": False, "underruns": 0})
    row = call_tool("hive_inspect_audio", {"root": str(tmp_path)})
    assert row.get("ok") is True
    assert "speaker" in row and "classify" in row
    assert "moshi_steps" in row
    assert row.get("speaker_source") == "stale_local"
    assert "speaker_counters_not_from_gui" in row["classify"]["likely"]
    payload = audio_inspect_payload(tmp_path)
    assert payload["moshi_steps"]["present"] is False
    assert payload["speech_label"] == "Moshi-RAG q8"
    assert row["speech_label"] == "Moshi-RAG q8"


def test_hive_inspect_audio_falls_back_to_hive_personaplex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hive = tmp_path / "HIVE"
    hive.mkdir()
    cfg_dir = hive / ".hive" / "voice-bot"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "config.json").write_text(
        json.dumps(
            {
                "speech_child": "personaplex",
                "personaplex_src": "C:/src",
                "personaplex_weights": "C:/w.safetensors",
                "personaplex_mimi": "C:/m.safetensors",
                "personaplex_tokenizer": "C:/t.model",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("hive_planner.runtime_paths.default_hive_root", lambda: hive)
    project = tmp_path / "proj"
    project.mkdir()
    register_audio_io(None)
    store_last_speaker({"open": False, "underruns": 0})
    payload = audio_inspect_payload(project)
    assert payload["speech_label"] == "PersonaPlex"
    assert payload["speech_child"] == "personaplex"


_Q8_EVIDENCE_LOG = (
    "q8 recv count=566 window_s=5.08 rate=12.60/s pcm_samples=122880\n"
    "q8 step count=276 window_s=5.08 rate=6.30/s\n"
    "q8 loop passes=32 ran=32 idle=0 step_ms_mean=74.8 gap_ms_mean=83.4 depth_max=305 depth_mean=289.41\n"
    "q8 loop passes=522 ran=13 idle=509 step_ms_mean=73.4 gap_ms_mean=7.7 depth_max=313 depth_mean=7.71\n"
)


def test_parse_q8_loop_and_stt_rows_from_evidence_lines() -> None:
    from hive_planner.voice_audio_inspect import parse_q8_loop_rows, parse_q8_stt_rows

    loops = parse_q8_loop_rows(_Q8_EVIDENCE_LOG)
    assert len(loops) == 2
    assert loops[0]["gap_ms_mean"] == 83.4
    assert loops[0]["depth_max"] == 305
    assert loops[1]["idle"] == 509
    stt = parse_q8_stt_rows("q8 stt frames=60 window_s=5.01 mean_ms=38.20 max_ms=91.75\n")
    assert stt == [{"frames": 60, "window_s": 5.01, "mean_ms": 38.2, "max_ms": 91.75}]


def test_moshi_step_summary_uses_last_active_loop_window_not_idle(tmp_path) -> None:
    log = tmp_path / "moshi-server.log"
    log.write_text(
        _Q8_EVIDENCE_LOG
        + "q8 stt frames=60 window_s=5.01 mean_ms=38.20 max_ms=91.75\n",
        encoding="utf-8",
    )
    row = moshi_step_summary(log)
    assert row["q8_loop_ran"] == 32
    assert row["q8_loop_gap_ms_mean"] == 83.4
    assert row["q8_loop_depth_max"] == 305
    assert row["q8_stt_mean_ms"] == 38.2
    assert row["q8_stt_frames"] == 60


def test_classify_tags_loop_backlog_and_gap_when_loop_busy() -> None:
    from hive_planner.voice_audio_inspect import classify_stutter

    row = {
        "count": 32,
        "q8_loop_passes": 32,
        "q8_loop_ran": 32,
        "q8_loop_gap_ms_mean": 83.4,
        "q8_loop_depth_mean": 289.41,
        "q8_loop_depth_max": 305,
    }
    tagged = classify_stutter({"open": True, "underruns": 0}, row)
    assert "q8_loop_backlog" in tagged["likely"]
    assert "q8_loop_gap_scheduling" in tagged["likely"]


def test_classify_ignores_idle_loop_and_small_gap() -> None:
    from hive_planner.voice_audio_inspect import classify_stutter

    idle = {"count": 0, "q8_loop_passes": 522, "q8_loop_ran": 13, "q8_loop_gap_ms_mean": 7.7, "q8_loop_depth_mean": 7.71}
    tagged = classify_stutter({"open": False}, idle)
    assert "q8_loop_backlog" not in tagged["likely"]
    assert "q8_loop_gap_scheduling" not in tagged["likely"]
    small = {"count": 10, "q8_loop_passes": 10, "q8_loop_ran": 10, "q8_loop_gap_ms_mean": 12.0, "q8_loop_depth_mean": 3.0}
    tagged = classify_stutter({"open": True, "underruns": 0}, small)
    assert "q8_loop_backlog" not in tagged["likely"]
    assert "q8_loop_gap_scheduling" not in tagged["likely"]


def test_install_stt_timer_logs_window_and_passes_result_through() -> None:
    import asyncio

    from hive_planner.voice_moshi_generation import install_stt_timer

    now = {"t": 0.0}
    costs = iter([0.040, 0.060, 5.0])  # third frame closes the 5 s window

    class _FakeSTT:
        async def send_audio(self, audio):
            # Inner work advances the fake clock by this frame's cost (wall time of the sync compute).
            now["t"] += next(costs)
            return ("sent", len(audio))

    lines: list[str] = []
    install_stt_timer(_FakeSTT, log_every_s=5.0, emit=lines.append, clock=lambda: now["t"])

    async def drive() -> list:
        stt = _FakeSTT()
        out = []
        for _ in range(3):
            out.append(await stt.send_audio(b"x" * 4))
        return out

    results = asyncio.run(drive())
    assert results == [("sent", 4)] * 3
    assert len(lines) == 1
    assert lines[0].startswith("q8 stt frames=3 ")
    assert "mean_ms=1700.00" in lines[0]  # (0.04 + 0.06 + 5.0) / 3 s
    assert "max_ms=5000.00" in lines[0]
    assert _FakeSTT._hive_stt_timer_wrapped is True
    import pytest

    with pytest.raises(RuntimeError):
        install_stt_timer(_FakeSTT, emit=lines.append)
