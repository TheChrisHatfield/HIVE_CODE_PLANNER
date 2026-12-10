"""Regression: the pinned STT adapter is loaded once per model dir, not once per utterance."""

from __future__ import annotations

from pathlib import Path

from hive_planner import voice_task
from hive_planner.voice_task import VoiceTaskRunner


class _CountingWhisper:
    loads = 0

    def __init__(self, model_dir: Path) -> None:
        type(self).loads += 1
        self.model_dir = model_dir

    def transcribe_file(self, wav_path: Path) -> str:
        return "hello"

    def transcribe(self, audio: bytes) -> str:
        return "hello"


def _runner_stub() -> VoiceTaskRunner:
    # _transcribe_spoken uses no instance state beyond module helpers, so skip __init__.
    return object.__new__(VoiceTaskRunner)


def test_same_model_dir_loads_adapter_once(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(voice_task, "resolve_pinned_model_dir", lambda: tmp_path)
    monkeypatch.setattr(voice_task, "FasterWhisperAdapter", _CountingWhisper)
    monkeypatch.setattr(voice_task, "_STT_ADAPTER_CACHE", {})
    _CountingWhisper.loads = 0
    runner = _runner_stub()
    wav = tmp_path / "a.wav"

    assert runner._transcribe_spoken(None, wav, None, None) == "hello"
    assert runner._transcribe_spoken(None, wav, None, None) == "hello"

    assert _CountingWhisper.loads == 1


def test_injected_adapter_bypasses_cache(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(voice_task, "_STT_ADAPTER_CACHE", {})
    _CountingWhisper.loads = 0

    class _Fake:
        def transcribe_file(self, wav_path: Path) -> str:
            return "injected"

    text = _runner_stub()._transcribe_spoken(None, tmp_path / "a.wav", None, _Fake())

    assert text == "injected"
    assert _CountingWhisper.loads == 0
    assert voice_task._STT_ADAPTER_CACHE == {}
