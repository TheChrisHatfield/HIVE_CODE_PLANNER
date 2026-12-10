"""Warm-up: paced silence after a handshake, output dropped. Used by the launch-time pre-warm, not by talk()."""

from __future__ import annotations

import threading

import pytest

import hive_planner.voice_moshi as vm


class _FakeSession:
    def __init__(self, replies: list[tuple[int, bytes]] | None = None) -> None:
        self.sent: list[bytes] = []
        self._replies = list(replies or [])
        self.closed = False

    def send_audio(self, opus: bytes) -> None:
        self.sent.append(opus)

    def recv_frame(self, timeout: float):
        return self._replies.pop(0) if self._replies else None

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr(vm.time, "sleep", lambda _s: None)


def test_warm_up_sends_paced_silence_frames_and_drops_model_output(no_sleep):
    session = _FakeSession(replies=[(vm.KIND_AUDIO, b"\x00" * 8), (vm.KIND_TEXT, b"hi")])
    sent = vm.warm_up_session(session, seconds=0.5)
    assert sent == len(session.sent) >= 1
    # Replies were read and dropped: nothing is left in the fake socket queue.
    assert session._replies == []


def test_warm_up_frame_count_matches_seconds(no_sleep, monkeypatch):
    calls: list[float] = []
    monkeypatch.setattr(vm.time, "sleep", lambda s: calls.append(s))
    session = _FakeSession()
    sent = vm.warm_up_session(session, seconds=2.0)
    frame_s = vm.PROBE_FRAME_SAMPLES / vm.PROBE_SAMPLE_RATE
    assert len(calls) == round(2.0 / frame_s)
    assert all(abs(s - frame_s) < 1e-9 for s in calls)
    assert sent == len(session.sent)


def test_warm_up_zero_seconds_sends_nothing(no_sleep):
    session = _FakeSession()
    assert vm.warm_up_session(session, seconds=0.0) == 0
    assert session.sent == []


def test_warm_up_stops_when_stop_is_set(no_sleep):
    stop = threading.Event()
    stop.set()
    session = _FakeSession()
    assert vm.warm_up_session(session, seconds=5.0, stop=stop) == 0


def test_talk_does_not_warm_up_and_opens_devices_after_handshake(no_sleep, monkeypatch):
    # Decision (2026-11-19): warm-up left talk(). It added 3 s per call and did not fix the first call.
    order: list[str] = []
    session = _FakeSession()

    monkeypatch.setattr(vm, "open_session", lambda url, timeout=0: session)

    def spy_warm(sess, **kw):
        order.append("warm")
        return 0

    monkeypatch.setattr(vm, "warm_up_session", spy_warm)

    def fake_run(url, *, mic_read, speaker, stop, timeout, session, tool_broker, on_utterance):
        order.append("run")
        stop.set()
        return {"error": ""}

    monkeypatch.setattr(vm, "run_conversation", fake_run)

    class _IO:
        def open(self):
            order.append("open")

        def read(self, timeout):
            return None

        def play(self, pcm):
            pass

        def close(self):
            order.append("close")

    vm.talk("ws://127.0.0.1:1/api/chat", _IO(), duration_s=0.0)
    assert order == ["open", "run", "close"]


def test_prewarm_sends_silence_on_a_throwaway_session_then_closes(no_sleep, monkeypatch):
    session = _FakeSession()
    monkeypatch.setattr(vm, "open_session", lambda url, timeout=0: session)
    sent = vm.prewarm_moshi_session("ws://127.0.0.1:1/api/chat", seconds=0.5)
    assert sent >= 1
    assert session.closed is True


def test_prewarm_closes_session_when_warm_up_fails(monkeypatch):
    session = _FakeSession()
    monkeypatch.setattr(vm, "open_session", lambda url, timeout=0: session)

    def boom(*a, **k):
        raise vm.VoiceBotError("moshi_unreachable")

    monkeypatch.setattr(vm, "warm_up_session", boom)
    with pytest.raises(vm.VoiceBotError):
        vm.prewarm_moshi_session("ws://127.0.0.1:1/api/chat", seconds=1.0)
    assert session.closed is True  # a failed pre-warm must not leak the handshaken socket


def test_prewarm_default_length_covers_the_observed_cold_stall():
    # The cold q8 stall was about 90-100 s after the handshake. Pre-warm must cover that window.
    assert vm.PREWARM_S >= 100.0
