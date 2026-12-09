"""Real microphone recorder for the launcher Voice panel (T042 slice 5d).

Contract with `voice_panel_controller.VoicePanelController`:
- `start()` opens the input device and begins capture. Raises OSError when capture cannot start.
- `stop()` ends capture and returns WAV bytes (16 kHz, mono, 16-bit PCM).

`sounddevice` is imported lazily, so the launcher still starts when it is not installed.
Declared under the `voice` extra in pyproject.toml.
"""

from __future__ import annotations

import io
import threading
import wave
from collections.abc import Callable
from typing import Any

from hive_planner.voice_audio_devices import input_device_names, resolve_input_device

SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH_BYTES = 2  # int16


class WavMicRecorder:
    """Records one utterance from the configured input device into memory as WAV bytes."""

    def __init__(self, device_getter: Callable[[], str | None] | None = None, *, sounddevice: Any = None) -> None:
        # device_getter returns the saved `input_device` name, or None for the system default.
        self._device_getter = device_getter or (lambda: None)
        self._sd = sounddevice  # injectable for tests; None means import on start
        self._stream: Any = None
        self._chunks: list[bytes] = []
        self._lock = threading.Lock()
        self.device_notice: str | None = None  # R53b: set by start() when the saved microphone is missing

    def _load_sounddevice(self) -> Any:
        if self._sd is not None:
            return self._sd
        try:
            import sounddevice  # noqa: PLC0415 - lazy so a missing optional dep does not break the launcher
        except (ImportError, OSError) as exc:
            raise OSError(f"sounddevice is not installed ({exc}). Install the voice extra.") from exc
        return sounddevice

    def start(self) -> None:
        if self._stream is not None:
            return
        sd = self._load_sounddevice()
        # R53b: Windows renumbers a USB microphone, so the saved name is matched to what is present now.
        device, self.device_notice = resolve_input_device(self._device_getter(), input_device_names(sd))
        with self._lock:
            self._chunks = []

        def _callback(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
            with self._lock:
                self._chunks.append(bytes(indata))

        try:
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                device=device,
                callback=_callback,
            )
            stream.start()
        except Exception as exc:  # PortAudioError, ValueError for an unknown device name, etc.
            raise OSError(f"could not open microphone {device or 'default'}: {exc}") from exc
        self._stream = stream

    def stop(self) -> bytes:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()
        with self._lock:
            pcm = b"".join(self._chunks)
            self._chunks = []
        return _wav_bytes(pcm)


def list_input_devices(*, sounddevice: Any = None) -> list[str]:
    """T042 UI-1: names of input-capable devices in PortAudio order, de-duplicated.

    Fail-soft: returns [] when sounddevice is missing or enumeration fails, so the Settings
    dropdown still works with the saved value alone.
    """
    try:
        sd = sounddevice
        if sd is None:
            import sounddevice as sd  # noqa: PLC0415 - lazy so a missing optional dep does not break the launcher
    except Exception:
        return []
    return input_device_names(sd)


def _wav_bytes(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(CHANNELS)
        wav.setsampwidth(SAMPLE_WIDTH_BYTES)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm)
    return buf.getvalue()
