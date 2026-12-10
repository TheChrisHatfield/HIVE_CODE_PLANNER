"""Spoken input paths (mic route): only the launcher's recordings folder inside `.hive/` is readable.

Regression for the 2026-11-14 live run: the mic writes WAVs under `.hive/voice-bot/recordings/`, and the
generic `.hive` fence refused every one with `path_protected`, so no spoken instruction ever reached STT.
The fence itself stays: the bridge token lives in `.hive/`.
"""

from __future__ import annotations

import io
import struct
import wave
from pathlib import Path

import pytest

from hive_planner.voice_bot import VoiceBotError
from hive_planner.voice_task import DelegationError
from hive_planner.voice_tts import wav_to_pcm16_mono
from voice_turn_support import make_repo, make_runner


@pytest.fixture
def runner(tmp_path: Path):
    r = make_runner(make_repo(tmp_path))
    yield r
    r.close()


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RIFF-fake")


def test_recording_inside_recordings_folder_is_accepted(runner) -> None:
    root = runner.paths.root
    _touch(root / ".hive" / "voice-bot" / "recordings" / "utt-1.wav")
    assert runner._resolve_wav_input(".hive/voice-bot/recordings/utt-1.wav") == ".hive/voice-bot/recordings/utt-1.wav"


def test_recording_path_with_backslashes_is_accepted(runner) -> None:
    root = runner.paths.root
    _touch(root / ".hive" / "voice-bot" / "recordings" / "utt-2.wav")
    assert runner._resolve_wav_input(".hive\\voice-bot\\recordings\\utt-2.wav") == ".hive/voice-bot/recordings/utt-2.wav"


def test_other_hive_files_stay_protected(runner) -> None:
    root = runner.paths.root
    _touch(root / ".hive" / "voice-bot" / "bridge-token")
    with pytest.raises(DelegationError) as excinfo:
        runner._resolve_wav_input(".hive/voice-bot/bridge-token")
    assert excinfo.value.code == "path_protected"


def test_wav_outside_the_recordings_folder_stays_protected(runner) -> None:
    root = runner.paths.root
    _touch(root / ".hive" / "voice-bot" / "stolen.wav")
    with pytest.raises(DelegationError) as excinfo:
        runner._resolve_wav_input(".hive/voice-bot/stolen.wav")
    assert excinfo.value.code == "path_protected"


def test_traversal_out_of_recordings_is_refused(runner) -> None:
    root = runner.paths.root
    _touch(root / ".hive" / "voice-bot" / "config.wav")
    with pytest.raises(DelegationError):
        runner._resolve_wav_input(".hive/voice-bot/recordings/../config.wav")


def test_missing_recording_is_refused_not_found_in_hive(runner) -> None:
    with pytest.raises(DelegationError) as excinfo:
        runner._resolve_wav_input(".hive/voice-bot/recordings/none.wav")
    assert excinfo.value.code == "path_protected"


def test_ordinary_workspace_wav_still_uses_the_normal_rule(runner) -> None:
    root = runner.paths.root
    _touch(root / "src" / "clip.wav")
    assert runner._resolve_wav_input("src/clip.wav") == "src/clip.wav"


# --- wav_to_pcm16_mono (TTS output decoder, voice_tts.py) -------------------------------------
# Callers: SapiTTSService.run_tts (yields ErrorFrame on VoiceBotError) and synthesize_via_pipecat
# (maps any other exception to tts_failed). Every bad input must raise VoiceBotError("tts_failed").


def _wav(frames: bytes, *, channels: int = 1, width: int = 2, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(frames)
    return buf.getvalue()


def _pcm(values: list[int]) -> bytes:
    return struct.pack(f"<{len(values)}h", *values)


def test_mono_pcm16_passes_through_unchanged() -> None:
    pcm, rate = wav_to_pcm16_mono(_wav(_pcm([1, -2, 300, -32768, 32767])))
    assert rate == 16000
    assert pcm == _pcm([1, -2, 300, -32768, 32767])


def test_stereo_is_downmixed_to_mono_by_averaging_each_frame() -> None:
    # frames: (L=1000, R=3000) -> 2000 ; (L=-400, R=-200) -> -300
    pcm, rate = wav_to_pcm16_mono(_wav(_pcm([1000, 3000, -400, -200]), channels=2))
    assert rate == 16000
    assert pcm == _pcm([2000, -300])


def test_stereo_truncated_mid_frame_is_refused_not_misaligned() -> None:
    # Header promises 2 stereo frames (8 bytes); the file is cut 2 bytes early, so the last
    # left/right pair is half-present. Must refuse, not realign or pad the stereo stream.
    good = _wav(_pcm([1000, 3000, 500, 700]), channels=2)
    with pytest.raises(VoiceBotError) as excinfo:
        wav_to_pcm16_mono(good[:-2])
    assert str(excinfo.value) == "tts_failed"


def test_odd_byte_length_data_is_refused_as_tts_failed() -> None:
    # Header promises 4 mono frames; the file ends 1 byte into the 4th sample.
    good = _wav(_pcm([1, 2, 3, 4]))
    truncated = good[:-3]
    with pytest.raises(VoiceBotError) as excinfo:
        wav_to_pcm16_mono(truncated)
    assert str(excinfo.value) == "tts_failed"


def test_short_data_chunk_is_refused_as_tts_failed() -> None:
    # Header promises 4 mono frames; only 2 samples were written before the file was cut.
    good = _wav(_pcm([1, 2, 3, 4]))
    truncated = good[:-4]
    with pytest.raises(VoiceBotError) as excinfo:
        wav_to_pcm16_mono(truncated)
    assert str(excinfo.value) == "tts_failed"


def test_zero_frame_wav_is_refused_as_tts_failed() -> None:
    with pytest.raises(VoiceBotError) as excinfo:
        wav_to_pcm16_mono(_wav(b""))
    assert str(excinfo.value) == "tts_failed"


@pytest.mark.parametrize(
    "garbage",
    [
        b"",
        b"RIFF",
        b"RIFF\x00\x00\x00\x00WAVE",
        b"not a wav at all, just text",
        b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00",
        b"\x00" * 64,
    ],
    ids=["empty", "riff-only", "riff-no-chunks", "text", "fmt-cut-short", "zeros"],
)
def test_corrupt_or_truncated_header_is_refused_as_tts_failed(garbage: bytes) -> None:
    with pytest.raises(VoiceBotError) as excinfo:
        wav_to_pcm16_mono(garbage)
    assert str(excinfo.value) == "tts_failed"


@pytest.mark.parametrize("width", [1, 3, 4], ids=["8bit", "24bit", "32bit"])
def test_non_16_bit_width_is_refused_as_tts_failed(width: int) -> None:
    raw = bytes(range(16)) * 2
    with pytest.raises(VoiceBotError) as excinfo:
        wav_to_pcm16_mono(_wav(raw, width=width))
    assert str(excinfo.value) == "tts_failed"


def test_run_tts_turns_a_truncated_wav_into_an_error_frame(monkeypatch) -> None:
    # Wiring: SapiTTSService.run_tts must report a corrupt synthesizer output as ErrorFrame(tts_failed),
    # never raise into Pipecat and never yield a TTSAudioRawFrame with bad audio.
    pytest.importorskip("pipecat")
    import asyncio

    from pipecat.frames.frames import ErrorFrame, TTSAudioRawFrame

    from hive_planner import voice_tts

    truncated = _wav(_pcm([1, 2, 3, 4]))[:-4]
    monkeypatch.setattr(voice_tts, "synthesize_wav_sapi", lambda text: truncated)
    service = voice_tts.build_sapi_tts_service()

    async def _drive() -> list:
        return [frame async for frame in service.run_tts("hello", "ctx-1")]

    frames = asyncio.run(_drive())
    assert len(frames) == 1
    assert isinstance(frames[0], ErrorFrame)
    assert not isinstance(frames[0], TTSAudioRawFrame)
    assert str(frames[0].error) == "tts_failed"


def test_zero_channel_header_is_refused_as_tts_failed() -> None:
    # Hand-patch nChannels to 0 in the fmt chunk (offset 22 in a canonical 44-byte header).
    good = bytearray(_wav(_pcm([1, 2])))
    good[22:24] = struct.pack("<H", 0)
    with pytest.raises(VoiceBotError) as excinfo:
        wav_to_pcm16_mono(bytes(good))
    assert str(excinfo.value) == "tts_failed"
