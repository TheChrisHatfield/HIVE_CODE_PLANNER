"""T056 / R36-R37: duplex Moshi conversation loop tests.

The server is a real loopback websocket that echoes the real Opus frames HIVE sends, so Opus
encode and decode run through `sphn` on both sides. This proves the loop wiring, not model
quality. Only `voice-bot moshi-probe --record` against a real Moshi server may set G7 pass.
Model text is recorded in the transcript and must never create a task.
"""

from __future__ import annotations

import socket
import threading
import time

import pytest
pytest.importorskip("numpy", reason="optional test dependency: numpy")
pytest.importorskip("websockets", reason="optional test dependency: websockets")

import numpy as np
from websockets.sync.server import serve

from hive_planner.voice_moshi import (
    BARGE_IN_HOLD_S,
    BARGE_IN_LEVEL,
    KIND_AUDIO,
    KIND_HANDSHAKE,
    KIND_TEXT,
    MoshiConversation,
    MoshiSession,
    PLAY_FLOOR_FRAMES,
    PLAY_IDLE_UNPRIME_S,
    PLAY_KEEP_SAMPLES,
    PLAY_OUT_BLOCK_FRAMES,
    PLAY_PREROLL_SAMPLES,
    PLAY_REFILL_FRAMES,
    PROBE_FRAME_SAMPLES,
    SoundDeviceIO,
    block_level,
    open_session,
    output_device_samplerate,
    resample_pcm,
    run_conversation,
)
from hive_planner.voice_bot import VoiceBotError

SR = 24_000


def _sine(samples: int) -> np.ndarray:
    t = np.arange(samples, dtype=np.float32) / SR
    return (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def _serve(handler):
    server = serve(handler, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.socket.getsockname()[1]
    return server, thread, f"ws://127.0.0.1:{port}/api/chat"


@pytest.fixture
def echo_server():
    """Handshake, then echo each mic `0x01` frame back as model audio and send one text frame."""

    def handler(ws):
        ws.send(bytes([KIND_HANDSHAKE]))
        for msg in ws:
            if isinstance(msg, bytes) and msg[:1] == bytes([KIND_AUDIO]):
                ws.send(bytes([KIND_AUDIO]) + msg[1:])
                ws.send(bytes([KIND_TEXT]) + "heard you".encode("utf-8"))

    server, thread, url = _serve(handler)
    try:
        yield url
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_full_duplex_round_trip_sends_mic_and_plays_model_audio(echo_server):
    played: list[np.ndarray] = []
    stop = threading.Event()
    feeds = {"n": 0}

    def mic_read(timeout: float):
        feeds["n"] += 1
        if feeds["n"] > 400 or (played and feeds["n"] > 5):
            stop.set()
            return None
        time.sleep(0.02)
        # Quiet mic: the echo server returns this as model audio. Loud mic is barge-in and
        # is correctly dropped (see test_sounddevice_io_barge_in_*), so keep it below the level.
        return (_sine(SR // 10) * 0.1).astype(np.float32)  # 100 ms blocks

    def speaker(pcm):
        played.append(np.asarray(pcm, dtype=np.float32))

    result = run_conversation(
        echo_server, mic_read=mic_read, speaker=speaker, stop=stop, timeout=3.0
    )

    assert result["error"] == ""
    assert result["sent_frames"] > 0, "mic audio must reach the server as 0x01 frames"
    assert played, "model audio must be decoded and handed to the speaker"
    assert sum(p.size for p in played) == result["audio_out_samples"]
    assert result["transcript"] and result["transcript"][0] == "heard you"
    assert result["speaker_errors"] == 0


def test_run_conversation_records_model_text_as_transcript_only(echo_server):
    # R36 (M3a): model text is recorded, never routed to an approval or a task.
    stop = threading.Event()
    feeds = {"n": 0}

    def mic_read(timeout: float):
        feeds["n"] += 1
        if feeds["n"] > 100:
            stop.set()
            return None
        time.sleep(0.02)
        return _sine(SR // 10)

    result = run_conversation(
        echo_server,
        mic_read=mic_read,
        speaker=lambda pcm: None,
        stop=stop,
        timeout=3.0,
    )
    assert result["error"] == ""
    assert "heard you" in result["transcript"]
    assert result["text_frames"] == len(result["transcript"])


class _FakeSession:
    closed = False

    def send_audio(self, _opus):
        raise AssertionError("no mic audio was fed")


def test_model_text_is_transcript_only_not_evidence():
    conv = MoshiConversation(_FakeSession())
    assert conv.handle_frame(KIND_TEXT, "open the auth file".encode("utf-8")) is None
    assert conv.transcript == ["open the auth file"]
    assert conv.handle_frame(0x05, b"unknown kind") is None
    assert conv.transcript == ["open the auth file"], "unknown kinds are ignored, not recorded"


def test_model_approval_text_is_transcript_only_and_creates_no_task():
    # R36 (M3a): nothing in the conversation can approve; text without a tool broker stays a transcript line.
    conv = MoshiConversation(_FakeSession())
    assert conv.handle_frame(KIND_TEXT, b"approve edit src/app.py") is None
    assert conv.transcript == ["approve edit src/app.py"]
    assert conv.tool_results == []


def test_tool_line_is_offered_to_the_broker_and_transcript_is_kept():
    class _Broker:
        pending = None
        offered: list[str] = []

        def offer(self, text: str):
            self.offered.append(text)
            return {"status": "refused", "reason": "no_tool_line"}

    broker = _Broker()
    conv = MoshiConversation(_FakeSession(), tool_broker=broker)
    conv.handle_frame(KIND_TEXT, b'TOOL: submit_coding_task {"instruction": "x", "mode": "ask"}')
    assert broker.offered == ['TOOL: submit_coding_task {"instruction": "x", "mode": "ask"}']
    assert conv.transcript[-1].startswith("TOOL:")


def test_recv_frame_after_local_close_is_silent() -> None:
    class _Ws:
        def recv(self, timeout=0.0):  # noqa: ARG002
            raise AssertionError("recv must not run after local close")

        def close(self) -> None:
            return None

        def send(self, data) -> None:  # noqa: ARG002
            raise AssertionError("send must not run after local close")

    sess = MoshiSession(_Ws())
    sess.close()
    assert sess.recv_frame(0.1) is None
    sess.send_audio(b"x")


def test_recv_frame_treats_peer_close_during_hangup_as_idle() -> None:
    from websockets.exceptions import ConnectionClosed

    class _Ws:
        def __init__(self) -> None:
            self.owner: MoshiSession | None = None

        def recv(self, timeout=0.0):  # noqa: ARG002
            if self.owner is not None:
                self.owner.closed = True
            raise ConnectionClosed(None, None)

        def close(self) -> None:
            return None

        def send(self, data) -> None:  # noqa: ARG002
            return None

    ws = _Ws()
    sess = MoshiSession(ws)
    ws.owner = sess
    assert sess.recv_frame(0.1) is None


def test_close_live_session_stops_duplex_socket() -> None:
    from hive_planner.voice_moshi import (
        MoshiSession,
        close_live_session,
        drop_live_session,
        register_live_session,
    )

    class _Ws:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True

    sess = MoshiSession(_Ws())
    register_live_session(sess)
    try:
        close_live_session()
        assert sess.closed is True
    finally:
        drop_live_session(sess)


def test_stop_event_ends_a_silent_conversation_promptly():
    def handler(ws):
        ws.send(bytes([KIND_HANDSHAKE]))
        for _msg in ws:
            pass

    server, thread, url = _serve(handler)
    try:
        stop = threading.Event()
        threading.Timer(0.5, stop.set).start()
        started = time.monotonic()
        result = run_conversation(
            url,
            mic_read=lambda timeout: (time.sleep(0.05), _sine(SR // 10))[1],
            speaker=lambda _pcm: None,
            stop=stop,
            timeout=3.0,
        )
        assert time.monotonic() - started < 4.0
        assert result["error"] == ""
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_server_drop_mid_call_reports_unreachable_and_stops():
    def handler(ws):
        ws.send(bytes([KIND_HANDSHAKE]))
        ws.close()

    server, thread, url = _serve(handler)
    try:
        stop = threading.Event()
        started = time.monotonic()
        result = run_conversation(
            url,
            mic_read=lambda timeout: (time.sleep(0.05), _sine(SR // 10))[1],
            speaker=lambda _pcm: None,
            stop=stop,
            timeout=3.0,
        )
        assert time.monotonic() - started < 5.0, "a dropped socket must not hang the loop"
        assert result["error"] == "moshi_unreachable"
        assert stop.is_set()
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_handshake_missing_refuses_before_any_audio_is_sent():
    def handler(ws):
        for _msg in ws:
            pass

    server, thread, url = _serve(handler)
    try:
        with pytest.raises(VoiceBotError, match="moshi_unreachable"):
            run_conversation(
                url,
                mic_read=lambda timeout: None,
                speaker=lambda _pcm: None,
                stop=threading.Event(),
                timeout=2.0,
            )
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_closed_port_refuses_as_unreachable():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(VoiceBotError, match="moshi_unreachable"):
        open_session(f"ws://127.0.0.1:{port}/api/chat", timeout=1.0)


class _FakeStream:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.started = False
        self.samplerate = kwargs.get("samplerate")

    def start(self):
        self.started = True

    def stop(self):
        self.started = False

    def close(self):
        pass


class _FakeSoundDevice:
    def __init__(self):
        self.inputs: list[_FakeStream] = []
        self.outputs: list[_FakeStream] = []

    def InputStream(self, **kwargs):  # noqa: N802 - mirrors the sounddevice API name
        stream = _FakeStream(**kwargs)
        self.inputs.append(stream)
        return stream

    def OutputStream(self, **kwargs):  # noqa: N802
        stream = _FakeStream(**kwargs)
        self.outputs.append(stream)
        return stream


def test_sounddevice_io_routes_mic_blocks_and_drains_playback():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, device="Test Mic", sounddevice=fake)
    io.open()
    assert fake.inputs[0].kwargs["device"] == "Test Mic"
    assert fake.inputs[0].kwargs["samplerate"] == SR
    assert fake.outputs[0].kwargs.get("samplerate") == SR
    assert fake.outputs[0].kwargs.get("blocksize") == PROBE_FRAME_SAMPLES * PLAY_OUT_BLOCK_FRAMES
    assert fake.outputs[0].kwargs.get("latency") == "high"

    in_cb = fake.inputs[0].kwargs["callback"]
    in_cb(np.ones((480, 1), dtype=np.float32), 480, None, None)
    block = io.read(timeout=0.5)
    assert block is not None and block.size == 480
    io._barge_in_until = 0.0  # loud mic opened a barge-in hold; end it so playback is under test

    out_cb = fake.outputs[0].kwargs["callback"]
    outdata = np.zeros((16, 1), dtype=np.float32)
    io.play(np.full(10, 0.5, dtype=np.float32))
    out_cb(outdata, 16, None, None)
    assert np.allclose(outdata, 0.0), "speaker stays silent until preroll"

    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    out_cb(outdata, 16, None, None)
    assert np.allclose(outdata[:, 0], 0.5)

    drain = np.zeros((PLAY_PREROLL_SAMPLES, 1), dtype=np.float32)
    out_cb(drain, PLAY_PREROLL_SAMPLES, None, None)
    out_cb(outdata, 16, None, None)
    assert np.allclose(outdata, 0.0), "underrun pads with silence"
    snap = io.snapshot()
    assert snap["rebuffering"] is False
    assert snap["primed"] is True, "a live play() must not gulp for refill mid-utterance"
    assert snap["floor_samples"] == PROBE_FRAME_SAMPLES * PLAY_FLOOR_FRAMES

    io.play(np.full(PROBE_FRAME_SAMPLES * 3, 0.35, dtype=np.float32))
    below = int(io.snapshot()["queued_samples"]) - PROBE_FRAME_SAMPLES
    out_cb(np.zeros((below, 1), dtype=np.float32), below, None, None)
    snap = io.snapshot()
    assert snap["queued_samples"] < snap["floor_samples"]
    assert snap["primed"] is True
    assert snap["rebuffering"] is False
    live = np.zeros((16, 1), dtype=np.float32)
    out_cb(live, 16, None, None)
    assert np.allclose(live[:, 0], 0.35), "leftover below the floor must keep playing while play() is live"

    io.play(np.full(PROBE_FRAME_SAMPLES * PLAY_FLOOR_FRAMES, 0.25, dtype=np.float32))
    io._last_play_mono = time.monotonic() - (PLAY_IDLE_UNPRIME_S + 0.05)
    out_cb(
        np.zeros((PROBE_FRAME_SAMPLES * PLAY_FLOOR_FRAMES, 1), dtype=np.float32),
        PROBE_FRAME_SAMPLES * PLAY_FLOOR_FRAMES,
        None,
        None,
    )
    snap = io.snapshot()
    assert snap["rebuffering"] is True
    assert snap["primed"] is False
    assert snap["start_samples"] == snap["refill_samples"] == PROBE_FRAME_SAMPLES * PLAY_REFILL_FRAMES

    io.play(np.full(16, 0.25, dtype=np.float32))
    out_cb(outdata, 16, None, None)
    assert np.allclose(outdata[:, 0], 0.25), "new play() after an idle floor dip must not gulp for refill"

    io.play(np.full(PROBE_FRAME_SAMPLES * PLAY_REFILL_FRAMES, 0.25, dtype=np.float32))
    out_cb(outdata, 16, None, None)
    assert np.allclose(outdata[:, 0], 0.25), "refill of four frames starts drain again"

    assert io.snapshot()["primed"] is True
    assert io.snapshot()["queued_samples"] > io.snapshot()["floor_samples"]
    time.sleep(0.18)
    still = np.zeros((16, 1), dtype=np.float32)
    out_cb(still, 16, None, None)
    assert np.allclose(still[:, 0], 0.25), "a Moshi-sized gap above the floor must keep draining"

    rest = int(io.snapshot()["queued_samples"])
    if rest:
        out_cb(np.zeros((rest, 1), dtype=np.float32), rest, None, None)
    time.sleep(PLAY_IDLE_UNPRIME_S + 0.05)
    idle = np.zeros((16, 1), dtype=np.float32)
    out_cb(idle, 16, None, None)
    io.set_muted(False)
    io.play(np.full(16, 0.4, dtype=np.float32))
    wait = np.zeros((16, 1), dtype=np.float32)
    out_cb(wait, 16, None, None)
    assert np.allclose(wait, 0.0), "after a phrase gap the speaker waits for the keep buffer"
    io.play(np.full(PLAY_KEEP_SAMPLES, 0.4, dtype=np.float32))
    again = np.zeros((16, 1), dtype=np.float32)
    out_cb(again, 16, None, None)
    assert np.allclose(again[:, 0], 0.4)
    assert io.snapshot()["primed_once"] is True
    assert io.snapshot()["start_samples"] == io.snapshot()["keep_samples"]
    io.close()
    assert io.snapshot()["muted"] is False
    assert io.snapshot()["rebuffering"] is False
    io.play(np.ones(8, dtype=np.float32))  # late packet after close must not raise


def test_sounddevice_io_counts_mic_blocks_and_reads_for_probe():
    """Diagnostic counters: mic capture callbacks and mic_read calls appear in the snapshot."""
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    in_cb = fake.inputs[0].kwargs["callback"]
    in_cb(np.ones((480, 1), dtype=np.float32), 480, None, None)
    in_cb(np.ones((480, 1), dtype=np.float32), 480, None, None)
    io.read(timeout=0.01)
    io.read(timeout=0.01)
    io.read(timeout=0.01)
    snap = io.snapshot()
    assert snap["mic_blocks"] == 2
    assert snap["mic_reads"] == 3
    assert "frames_sent" in snap
    io.close()


def test_sounddevice_io_second_open_keeps_the_mic_queue():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    in_cb = fake.inputs[0].kwargs["callback"]
    in_cb(np.ones((480, 1), dtype=np.float32), 480, None, None)
    io.open()
    assert len(fake.inputs) == 1
    got = io.read(timeout=0.01)
    assert got is not None and got.size == 480
    io.close()


def test_sounddevice_io_mic_queue_keeps_newest_when_full():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    io._queue = __import__("queue").Queue(maxsize=2)
    io._enqueue_mic(np.array([1.0], dtype=np.float32))
    io._enqueue_mic(np.array([2.0], dtype=np.float32))
    io._enqueue_mic(np.array([3.0], dtype=np.float32))
    first = io.read(timeout=0.01)
    second = io.read(timeout=0.01)
    third = io.read(timeout=0.01)
    assert list(first) == [2.0] and list(second) == [3.0]
    assert third is None
    io.close()


def test_sounddevice_io_barge_in_drops_queued_agent_audio():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    assert io.snapshot()["queued_samples"] > 0
    in_cb = fake.inputs[0].kwargs["callback"]
    quiet = np.full((480, 1), 0.001, dtype=np.float32)
    in_cb(quiet, 480, None, None)
    assert io.snapshot()["queued_samples"] > 0
    loud = np.full((480, 1), 0.5, dtype=np.float32)
    assert block_level(np, loud) >= BARGE_IN_LEVEL
    in_cb(loud, 480, None, None)
    assert io.snapshot()["queued_samples"] == 0
    io.close()


def test_sounddevice_io_conversational_level_still_dumps_agent_audio():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    in_cb = fake.inputs[0].kwargs["callback"]
    talk = np.full((480, 1), 0.03, dtype=np.float32)
    assert block_level(np, talk) >= BARGE_IN_LEVEL
    in_cb(talk, 480, None, None)
    assert io.snapshot()["queued_samples"] == 0
    io.close()


def test_sounddevice_io_barge_in_hold_starts_when_speaker_lock_is_busy():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    io._lock.acquire()
    try:
        io._drop_playback_for_barge_in()
        assert io._barge_in_until > time.monotonic()
    finally:
        io._lock.release()
    io.play(np.full(16, 0.5, dtype=np.float32))
    assert io.snapshot()["queued_samples"] == 0
    io.close()


def test_sounddevice_io_out_callback_discards_leftover_during_barge_in_hold():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    io._barge_in_until = time.monotonic() + 5.0
    heard = np.ones((16, 1), dtype=np.float32)
    fake.outputs[0].kwargs["callback"](heard, 16, None, None)
    assert np.allclose(heard, 0.0)
    assert io.snapshot()["queued_samples"] == 0
    io.close()


def test_sounddevice_io_close_clears_barge_in_hold():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    io._barge_in_until = time.monotonic() + 5.0
    io.close()
    io.open()
    io.play(np.full(16, 0.5, dtype=np.float32))
    assert io.snapshot()["queued_samples"] == 16
    io.close()


def test_sounddevice_io_barge_in_drops_late_play_until_hold_ends():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    in_cb = fake.inputs[0].kwargs["callback"]
    loud = np.full((480, 1), 0.5, dtype=np.float32)
    in_cb(loud, 480, None, None)
    assert io.snapshot()["barge_in_hold"] is True
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.9, dtype=np.float32))
    assert io.snapshot()["queued_samples"] == 0
    io._barge_in_until = time.monotonic() - 0.01
    io.play(np.full(16, 0.5, dtype=np.float32))
    assert io.snapshot()["queued_samples"] == 16
    io.close()


def test_feed_mic_loud_clears_echo_mute_and_blocks_new_mute():
    class _Reader:
        def __init__(self, pcm: np.ndarray) -> None:
            self.pcm = pcm

        def append_bytes(self, payload):  # noqa: ARG002
            return self.pcm

    loud = np.full(1920, 0.2, dtype=np.float32)
    quiet = np.zeros(1920, dtype=np.float32)
    conv = MoshiConversation(_FakeSession())
    conv._reader = _Reader(loud)
    conv._mute_until = time.monotonic() + 5.0
    conv.feed_mic(np.full(480, 0.5, dtype=np.float32))
    assert conv._mute_until == 0.0
    assert conv.handle_frame(KIND_AUDIO, b"y") is None
    assert conv._mute_until == 0.0
    conv._barge_in_until = time.monotonic() - 0.01
    assert conv.handle_frame(KIND_AUDIO, b"z") is None
    hiss = np.full(1920, 0.02, dtype=np.float32)
    assert block_level(np, hiss) < BARGE_IN_LEVEL
    conv._reader = _Reader(hiss)
    assert conv.handle_frame(KIND_AUDIO, b"h") is not None
    assert conv._skip_agent_tail is False
    conv._reader = _Reader(quiet)
    conv.handle_frame(KIND_AUDIO, b"s")
    conv._reader = _Reader(loud)
    played = conv.handle_frame(KIND_AUDIO, b"n")
    assert played is not None and played.size == 1920
    assert conv._mute_until > time.monotonic()


def test_skip_agent_tail_expires_so_a_new_loud_reply_plays():
    class _Reader:
        def append_bytes(self, payload):  # noqa: ARG002
            return np.full(1920, 0.2, dtype=np.float32)

    conv = MoshiConversation(_FakeSession())
    conv._reader = _Reader()
    conv.feed_mic(np.full(480, 0.5, dtype=np.float32))
    conv._barge_in_until = time.monotonic() - 0.01
    conv._skip_agent_until = time.monotonic() - 0.01
    played = conv.handle_frame(KIND_AUDIO, b"n")
    assert played is not None and played.size == 1920
    assert conv._skip_agent_tail is False


def test_sounddevice_io_preopen_mute_survives_open():
    """Panel mutes the IO at factory time; talk() then open() after handshake."""
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.set_muted(True)
    io.open()
    out_cb = fake.outputs[0].kwargs["callback"]
    assert io.snapshot()["muted"] is True
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    heard = np.ones((16, 1), dtype=np.float32)
    out_cb(heard, 16, None, None)
    assert np.allclose(heard, 0.0)
    assert io.snapshot()["queued_samples"] == 0
    io.close()


def test_sounddevice_io_mute_drops_play_without_closing():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    out_cb = fake.outputs[0].kwargs["callback"]
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    out_cb(np.zeros((PLAY_PREROLL_SAMPLES, 1), dtype=np.float32), PLAY_PREROLL_SAMPLES, None, None)
    io.set_muted(True)
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.9, dtype=np.float32))
    silent = np.ones((16, 1), dtype=np.float32)
    out_cb(silent, 16, None, None)
    assert np.allclose(silent, 0.0)
    assert io.snapshot()["muted"] is True
    assert io.snapshot()["queued_samples"] == 0
    assert io.snapshot()["rebuffering"] is False
    io.set_muted(False)
    assert io.snapshot()["rebuffering"] is True
    io.play(np.full(16, 0.5, dtype=np.float32))
    heard = np.zeros((16, 1), dtype=np.float32)
    out_cb(heard, 16, None, None)
    assert np.allclose(heard[:, 0], 0.5), "unmute must not wait for the keep buffer"
    io.close()


def test_sounddevice_io_falls_back_if_latency_rejected():
    class _Flaky:
        def __init__(self) -> None:
            self.inputs: list[_FakeStream] = []
            self.outputs: list[_FakeStream] = []
            self.calls = 0

        def InputStream(self, **kwargs):  # noqa: N802
            stream = _FakeStream(**kwargs)
            self.inputs.append(stream)
            return stream

        def OutputStream(self, **kwargs):  # noqa: N802
            self.calls += 1
            if "latency" in kwargs:
                raise RuntimeError("latency not supported")
            stream = _FakeStream(**kwargs)
            self.outputs.append(stream)
            return stream

    fake = _Flaky()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    assert fake.calls == 2
    assert "latency" not in fake.outputs[0].kwargs
    assert fake.outputs[0].kwargs.get("blocksize") == PROBE_FRAME_SAMPLES * PLAY_OUT_BLOCK_FRAMES
    io.close()


def test_sounddevice_io_resamples_24k_to_device_48k():
    class _FortyEight(_FakeSoundDevice):
        def query_devices(self, kind=None):  # noqa: ARG002
            return {"default_samplerate": 48000}

    fake = _FortyEight()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    assert fake.inputs[0].kwargs["samplerate"] == SR
    assert fake.outputs[0].kwargs.get("samplerate") == 48000
    assert fake.outputs[0].kwargs.get("blocksize") == 3840 * PLAY_OUT_BLOCK_FRAMES
    snap = io.snapshot()
    assert snap["out_block_samples"] == 3840 * PLAY_OUT_BLOCK_FRAMES
    assert snap["keep_samples"] == 3840 * 8
    assert snap["preroll_samples"] == 3840 * 16
    assert snap["floor_samples"] == 3840 * PLAY_FLOOR_FRAMES
    assert snap["refill_samples"] == 3840 * PLAY_REFILL_FRAMES
    assert snap["start_samples"] == snap["preroll_samples"]
    assert snap["primed_once"] is False

    out_cb = fake.outputs[0].kwargs["callback"]
    # 16 Moshi frames at 24 kHz become 16 * 3840 samples at 48 kHz.
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    outdata = np.zeros((32, 1), dtype=np.float32)
    out_cb(outdata, 32, None, None)
    assert np.allclose(outdata[:, 0], 0.5)
    io.close()
    doubled = resample_pcm(np, np.ones(1920, dtype=np.float32), 24000, 48000)
    assert doubled.size == 3840
    assert io._play_sr == 48000
    assert resample_pcm(np, np.ones(PLAY_KEEP_SAMPLES, dtype=np.float32), 24000, 48000).size == snap["keep_samples"]


def test_sounddevice_io_keep_wait_at_48k_uses_24k_play_length():
    class _FortyEight(_FakeSoundDevice):
        def query_devices(self, kind=None):  # noqa: ARG002
            return {"default_samplerate": 48000}

    fake = _FortyEight()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    out_cb = fake.outputs[0].kwargs["callback"]
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    out_cb(np.zeros((32, 1), dtype=np.float32), 32, None, None)
    rest = int(io.snapshot()["queued_samples"])
    out_cb(np.zeros((rest, 1), dtype=np.float32), rest, None, None)
    time.sleep(PLAY_IDLE_UNPRIME_S + 0.05)
    out_cb(np.zeros((32, 1), dtype=np.float32), 32, None, None)
    assert io.snapshot()["primed"] is False
    assert io.snapshot()["start_samples"] == io.snapshot()["keep_samples"]
    io.play(np.full(16, 0.4, dtype=np.float32))
    wait = np.zeros((32, 1), dtype=np.float32)
    out_cb(wait, 32, None, None)
    assert np.allclose(wait, 0.0), "mix-rate keep is larger than 16 Moshi samples"
    io.play(np.full(PLAY_KEEP_SAMPLES, 0.4, dtype=np.float32))
    again = np.zeros((32, 1), dtype=np.float32)
    out_cb(again, 32, None, None)
    assert np.allclose(again[:, 0], 0.4)
    io.close()


def test_sounddevice_io_opens_one_frame_block_at_44100():
    class _FortyOne(_FakeSoundDevice):
        def query_devices(self, kind=None):  # noqa: ARG002
            return {"default_samplerate": 44100}

    fake = _FortyOne()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    assert fake.outputs[0].kwargs.get("samplerate") == 44100
    assert fake.outputs[0].kwargs.get("blocksize") == 3528 * PLAY_OUT_BLOCK_FRAMES
    snap = io.snapshot()
    assert snap["out_block_samples"] == 3528 * PLAY_OUT_BLOCK_FRAMES
    assert snap["play_sr"] == 44100
    assert snap["keep_samples"] == 3528 * 8
    assert snap["floor_samples"] == 3528 * PLAY_FLOOR_FRAMES
    assert snap["refill_samples"] == 3528 * PLAY_REFILL_FRAMES
    assert snap["start_samples"] == snap["preroll_samples"] == 3528 * 16
    io.close()


def test_sounddevice_io_snapshot_zero_block_when_host_default_opens():
    class _NoBlock(_FakeSoundDevice):
        def OutputStream(self, **kwargs):  # noqa: N802
            if "blocksize" in kwargs:
                raise RuntimeError("blocksize rejected")
            return super().OutputStream(**kwargs)

    fake = _NoBlock()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    assert "blocksize" not in fake.outputs[0].kwargs
    assert io.snapshot()["out_block_samples"] == 0
    io.close()


def test_output_device_samplerate_rounds_float_mix_rate():
    class _Q:
        def query_devices(self, kind=None):  # noqa: ARG002
            return {"default_samplerate": 47999.6}

    assert output_device_samplerate(_Q(), 24000) == 48000
    assert output_device_samplerate(object(), 24000) == 24000


def test_sounddevice_io_falls_back_to_model_rate_if_mix_rate_rejected():
    class _MixFail(_FakeSoundDevice):
        def query_devices(self, kind=None):  # noqa: ARG002
            return {"default_samplerate": 48000}

        def OutputStream(self, **kwargs):  # noqa: N802
            if kwargs.get("samplerate") != SR:
                raise RuntimeError("mix rate not supported")
            return super().OutputStream(**kwargs)

    fake = _MixFail()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    assert fake.outputs[0].kwargs.get("samplerate") == SR
    assert io._play_sr == SR
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    out_cb = fake.outputs[0].kwargs["callback"]
    outdata = np.zeros((8, 1), dtype=np.float32)
    out_cb(outdata, 8, None, None)
    assert np.allclose(outdata[:, 0], 0.5), "24 kHz fallback must not resample"
    io.close()


def test_sounddevice_io_ignores_stream_rate_that_does_not_match_open():
    class _Lie(_FakeSoundDevice):
        def OutputStream(self, **kwargs):  # noqa: N802
            stream = super().OutputStream(**kwargs)
            stream.samplerate = 48000
            return stream

    fake = _Lie()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    assert fake.outputs[0].kwargs.get("samplerate") == SR
    assert io._play_sr == SR
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    out_cb = fake.outputs[0].kwargs["callback"]
    outdata = np.zeros((8, 1), dtype=np.float32)
    out_cb(outdata, 8, None, None)
    assert np.allclose(outdata[:, 0], 0.5)
    io.close()


def test_sounddevice_io_fills_mono_1d_outdata_and_late_callback_after_close():
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.5, dtype=np.float32))
    out_cb = fake.outputs[0].kwargs["callback"]
    flat = np.zeros(16, dtype=np.float32)
    out_cb(flat, 16, None, None)
    assert np.allclose(flat, 0.5)
    io.close()
    leftover = np.ones((8, 1), dtype=np.float32)
    out_cb(leftover, 8, None, None)
    assert np.allclose(leftover, 0.0)


def test_talk_runs_the_loop_through_audio_io_end_to_end(echo_server):
    """Integration: fake audio devices feed mic blocks, the echo server answers, playback receives audio."""
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)

    from hive_planner.voice_moshi import talk

    feeder_stop = threading.Event()

    def feed_mic_forever():
        in_cb = None
        while not feeder_stop.is_set():
            if fake.inputs and in_cb is None:
                in_cb = fake.inputs[0].kwargs["callback"]
            if in_cb is not None:
                in_cb(_sine(SR // 10).reshape(-1, 1), SR // 10, None, None)
            time.sleep(0.02)

    feeder = threading.Thread(target=feed_mic_forever, daemon=True)
    feeder.start()
    try:
        result = talk(echo_server, io, duration_s=2.5, timeout=3.0)
    finally:
        feeder_stop.set()
        feeder.join(timeout=2)

    assert result["error"] == ""
    assert result["sent_frames"] > 0
    assert result["audio_out_samples"] > 0, "model audio must reach the playback buffer"
    assert result["transcript"][:1] == ["heard you"]
    assert fake.inputs[0].started is False and fake.outputs[0].started is False, "devices closed"


def test_talk_with_dead_server_refuses_before_opening_audio_devices():
    from hive_planner.voice_moshi import talk

    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(VoiceBotError, match="moshi_unreachable"):
        talk(f"ws://127.0.0.1:{port}/api/chat", io, duration_s=1.0, timeout=1.0)
    assert fake.inputs == [] and fake.outputs == [], "no mic or speaker opened without a handshake"


def test_sounddevice_io_refuses_when_audio_cannot_open():
    class _Broken(_FakeSoundDevice):
        def InputStream(self, **kwargs):  # noqa: N802
            raise OSError("no such device")

    io = SoundDeviceIO(sample_rate=SR, device="Missing", sounddevice=_Broken())
    with pytest.raises(VoiceBotError, match="moshi_audio_unavailable"):
        io.open()

# --- T056 speech-to-task: utterance capture (R36) -------------------------------------------

from hive_planner.voice_moshi import (  # noqa: E402 - appended block keeps the imports above intact
    ECHO_MUTE_S,
    UtteranceSegmenter,
    pcm_to_wav_bytes,
    run_conversation as _run_conversation,
)


def _tone(seconds: float) -> np.ndarray:
    return _sine(int(seconds * SR))


def _quiet(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * SR), dtype=np.float32)


def test_segmenter_cuts_one_utterance_at_the_end_of_speech():
    seg = UtteranceSegmenter(SR)
    out = []
    for chunk in (_tone(0.6), _quiet(1.0)):
        out.extend(seg.push(chunk))
    assert len(out) == 1
    # Speech (0.6 s) plus the trailing quiet block that ended it. Quiet is kept whole, so length is
    # speech + one quiet chunk; it is bounded, not trimmed (harmless for transcription).
    assert 0.6 < out[0].size / SR <= 1.6 + 1e-6


def test_segmenter_drops_a_click_shorter_than_min_speech():
    seg = UtteranceSegmenter(SR)
    out = []
    for chunk in (_tone(0.1), _quiet(1.0)):
        out.extend(seg.push(chunk))
    assert out == []


def test_segmenter_cuts_a_run_longer_than_max():
    seg = UtteranceSegmenter(SR, max_s=1.0)
    out = []
    for _ in range(3):
        out.extend(seg.push(_tone(0.5)))
    assert len(out) >= 1, "a long monologue is cut at the cap"


def test_pcm_to_wav_bytes_round_trips_rate_and_length(tmp_path):
    import io
    import wave

    wav = pcm_to_wav_bytes(_tone(0.5), SR)
    with wave.open(io.BytesIO(wav), "rb") as reader:
        assert reader.getframerate() == SR
        assert reader.getnchannels() == 1
        assert reader.getsampwidth() == 2
        assert reader.getnframes() == int(0.5 * SR)


def test_model_text_never_creates_an_utterance():
    fired: list[int] = []
    conv = MoshiConversation(_FakeSession(), on_utterance=lambda pcm, sr: fired.append(sr))
    conv.handle_frame(KIND_TEXT, b"create a file named hello dot py")
    assert fired == []
    assert conv.utterances == 0


def test_mic_is_ignored_for_utterances_while_model_audio_plays():
    import time as _time

    fired: list[int] = []
    conv = MoshiConversation(_FakeSession(), on_utterance=lambda pcm, sr: fired.append(sr))
    conv._mute_until = _time.monotonic() + ECHO_MUTE_S + 5.0  # as if model audio just arrived
    conv._segment(_tone(0.6))
    conv._segment(_quiet(1.0))
    assert fired == [], "speaker bleed must not become a user task"


def test_silence_model_audio_does_not_echo_mute_the_mic():
    import time as _time

    class _Reader:
        def __init__(self, pcm: np.ndarray) -> None:
            self.pcm = pcm

        def append_bytes(self, payload):  # noqa: ARG002
            return self.pcm

    conv = MoshiConversation(_FakeSession())
    conv._reader = _Reader(np.zeros(1920, dtype=np.float32))
    conv.handle_frame(KIND_AUDIO, b"x")
    assert conv._mute_until <= _time.monotonic()
    conv._reader = _Reader(np.full(1920, 0.2, dtype=np.float32))
    conv.handle_frame(KIND_AUDIO, b"y")
    assert conv._mute_until > _time.monotonic()


def test_loopback_speech_in_gives_one_utterance_per_spoken_phrase():
    def handler(ws):
        ws.send(bytes([KIND_HANDSHAKE]))
        for _msg in ws:
            pass

    server, thread, url = _serve(handler)
    utterances: list[tuple[int, int]] = []
    script = [_tone(1.0), _quiet(1.2), _tone(1.0), _quiet(1.2)]
    try:
        stop = threading.Event()

        def mic_read(timeout: float):
            if not script:
                stop.set()
                return None
            return script.pop(0)

        result = _run_conversation(
            url,
            mic_read=mic_read,
            speaker=lambda pcm: None,
            stop=stop,
            timeout=3.0,
            on_utterance=lambda pcm, sr: utterances.append((int(np.asarray(pcm).size), sr)),
        )
    finally:
        server.shutdown()
        thread.join(timeout=5)
    assert result["error"] == ""
    assert result["utterances"] == 2
    assert len(utterances) == 2
    assert all(sr == SR for _size, sr in utterances)


class _ScriptedIO:
    """Fake mic and speaker for `talk()`: mic blocks come from a script, model audio is recorded."""

    def __init__(self, script: list[np.ndarray]) -> None:
        self._script = list(script)
        self.played: list[np.ndarray] = []

    def open(self) -> None:
        return None

    def read(self, timeout: float):
        time.sleep(0.02)
        return self._script.pop(0) if self._script else None

    def play(self, pcm) -> None:
        self.played.append(np.asarray(pcm, dtype=np.float32))

    def close(self) -> None:
        return None


def test_cli_moshi_talk_counts_user_utterances(tmp_path, monkeypatch, capsys):
    """T056: `voice-bot moshi-talk` must pass `on_utterance`, so `utterances` counts real speech."""
    import json

    from hive_planner import voice_moshi
    from hive_planner.cli import main

    def handler(ws):
        ws.send(bytes([KIND_HANDSHAKE]))
        for _msg in ws:
            pass

    server, thread, url = _serve(handler)
    script = [_tone(1.0), _quiet(1.2), _tone(1.0), _quiet(1.2)]
    fake = _ScriptedIO(script)
    monkeypatch.setattr(voice_moshi, "SoundDeviceIO", lambda *a, **k: fake)
    (tmp_path / "START_HERE.md").write_text("# repo\n", encoding="utf-8")
    try:
        code = main(["--root", str(tmp_path), "voice-bot", "moshi-talk", "--url", url, "--duration", "3", "--timeout", "3"])
    finally:
        server.shutdown()
        thread.join(timeout=5)

    out = capsys.readouterr().out
    payload = json.loads(out[out.index("{") :])
    assert code == 0
    assert payload["error"] == ""
    assert payload["sent_frames"] > 0
    assert payload["utterances"] == 2, "two spoken phrases must count as two utterances, not 0"


# --- Tool-lane approval through the panel path (bridge-held broker) ---------------------------
# The panel never holds the MoshiToolBroker: `_BridgeToolBroker` forwards each line to the bridge.
# These tests drive the real panel call (`VoicePanelController._start_moshi_call`) and the real
# `VoiceBridge.moshi_tool_line` (bound to a stand-in object), so plain approval speech must reach
# the bridge-side broker and the panel must show the approval as a notice.

from types import SimpleNamespace  # noqa: E402 - appended block

from hive_planner.launcher.voice_panel_controller import VoicePanelController  # noqa: E402
from hive_planner.voice_bridge import VoiceBridge  # noqa: E402
from voice_turn_support import make_repo, make_runner  # noqa: E402

SUBMIT_LINE = 'TOOL: submit_coding_task {"instruction": "add a test", "mode": "ask"}'


@pytest.fixture
def panel_bridge(tmp_path):
    runner = make_runner(make_repo(tmp_path))
    stub = SimpleNamespace(
        runner=runner,
        paths=SimpleNamespace(root=runner.paths.root),
        _moshi_broker=None,
        _moshi_lock=threading.Lock(),
    )
    yield stub, runner
    if stub._moshi_broker is not None:
        stub._moshi_broker.close()
    runner.close()


def _run_panel_call(tmp_path, stub, frames: list[bytes]) -> VoicePanelController:
    """One panel call: each frame is a `0x02` text frame, routed through the real panel proxy."""

    def fake_post(route: str, body: dict):
        if route == "/v1/moshi/tool-line":
            return 200, VoiceBridge.moshi_tool_line(stub, body["text"], body.get("context_snapshot_id", ""))
        return 404, {}

    def talk_fn(url, io, *, stop, on_utterance, tool_broker):
        conv = MoshiConversation(None, tool_broker=tool_broker)
        for payload in frames:
            conv.handle_frame(KIND_TEXT, payload)
        return {"error": "", "tool_results": conv.tool_results}

    ctrl = VoicePanelController(
        lambda: tmp_path,
        post=fake_post,
        talk_fn=talk_fn,
        io_factory=lambda device: None,
        listen_gate=lambda cfg: None,
    )
    cfg = SimpleNamespace(moshi_url="ws://127.0.0.1:1/api/chat", input_device=None, stt_provider="")
    ctrl._start_moshi_call(cfg)
    ctrl._talk_thread.join(timeout=10)
    return ctrl


# R36 (M3a): Moshi `0x02` text is Moshi's output, not the user's words. Approval text in it must never
# approve, deny, or run the pending proposal. The user's speech (R38) is the only approval route.


def test_panel_moshi_approval_text_never_runs_the_proposal(tmp_path, panel_bridge):
    stub, runner = panel_bridge
    _run_panel_call(tmp_path, stub, [SUBMIT_LINE.encode(), b"approve submit coding task"])
    assert len(runner.state.coding_tasks) == 0, "0x02 approval text must not run the pending proposal"
    assert stub._moshi_broker.pending is not None, "the approval stays open for the user's speech"


def test_panel_split_moshi_approval_text_never_runs_the_proposal(tmp_path, panel_bridge):
    stub, runner = panel_bridge
    _run_panel_call(tmp_path, stub, [SUBMIT_LINE.encode(), b"approve submit", b" coding task"])
    assert len(runner.state.coding_tasks) == 0
    assert stub._moshi_broker.pending is not None


def test_panel_moshi_deny_text_changes_nothing(tmp_path, panel_bridge):
    stub, runner = panel_bridge
    _run_panel_call(tmp_path, stub, [SUBMIT_LINE.encode(), b"deny submit coding task"])
    assert len(runner.state.coding_tasks) == 0
    assert stub._moshi_broker.pending is not None


def test_panel_surfaces_pending_approval_as_a_notice(tmp_path, panel_bridge):
    stub, _runner = panel_bridge
    ctrl = _run_panel_call(tmp_path, stub, [SUBMIT_LINE.encode()])
    assert any("Approval needed to submit coding task" in n for n in ctrl.call_notices), ctrl.call_notices


# --- D22: one Moshi websocket is shared by feed_mic (send) and the receiver thread (recv) -------

from hive_planner.voice_moshi import MoshiSession  # noqa: E402 - appended block


class _SerialWS:
    """Fake websocket that flags any send/recv entered while another call is still inside it."""

    def __init__(self) -> None:
        self.busy = False
        self.overlaps = 0
        self.recv_timeouts: list[float | None] = []

    def _enter(self) -> None:
        if self.busy:
            self.overlaps += 1
        self.busy = True

    def send(self, _data) -> None:
        self._enter()
        try:
            time.sleep(0.001)
        finally:
            self.busy = False

    def recv(self, timeout=None):
        self._enter()
        try:
            self.recv_timeouts.append(timeout)
            time.sleep(0.001)
            raise TimeoutError
        finally:
            self.busy = False

    def close(self) -> None:
        return None


def test_mic_send_and_receiver_recv_never_overlap_on_one_socket():
    ws = _SerialWS()
    session = MoshiSession(ws)
    stop = threading.Event()

    def pump_recv() -> None:
        while not stop.is_set():
            session.recv_frame(timeout=0.2)

    receiver = threading.Thread(target=pump_recv, daemon=True)
    receiver.start()
    try:
        for _ in range(200):
            session.send_audio(b"\x01")
    finally:
        stop.set()
        receiver.join(timeout=5)
    assert ws.overlaps == 0, "send and recv must take turns on the shared websocket"


def test_recv_frame_waits_in_short_slices_so_mic_sends_are_not_starved():
    ws = _SerialWS()
    session = MoshiSession(ws)
    assert session.recv_frame(timeout=5.0) is None
    assert ws.recv_timeouts, "recv_frame must reach the socket"
    assert max(ws.recv_timeouts) <= 0.05, "the socket lock is held per slice, not per caller timeout"

# --- receive-side websocket counters (diagnostic; no behavior change) ---------------------------

class _ScriptedWS:
    """Fake websocket that returns scripted frames, with a TimeoutError for each None entry."""

    def __init__(self, script) -> None:
        self._script = list(script)

    def recv(self, timeout=None):
        item = self._script.pop(0) if self._script else None
        if item is None:
            raise TimeoutError
        return item

    def close(self) -> None:
        return None


def test_recv_frame_counts_frames_by_kind_timeouts_and_gaps():
    from hive_planner import voice_moshi as vm

    vm.RECV_COUNTER.clear()
    ws = _ScriptedWS([b"\x01aa", None, b"\x02t", b"\x01bb", b"\x07zz"])
    session = MoshiSession(ws)
    assert session.recv_frame(timeout=0.1) == (0x01, b"aa")
    assert session.recv_frame(timeout=0.1) is None
    assert session.recv_frame(timeout=0.1) == (0x02, b"t")
    time.sleep(0.25)  # a real gap between two received frames
    assert session.recv_frame(timeout=0.1) == (0x01, b"bb")
    assert session.recv_frame(timeout=0.1) == (0x07, b"zz")

    c = vm.RECV_COUNTER
    assert c["recv_audio"] == 2
    assert c["recv_text"] == 1
    assert c["recv_other"] == 1
    assert c["recv_timeouts"] == 1
    assert c["recv_gaps_big"] == 1
    assert c["max_recv_gap_ms"] >= 200.0
    assert c["recv_wall_ts"] > 0


def test_sounddevice_snapshot_exposes_recv_counters():
    from hive_planner import voice_moshi as vm

    snap = vm.SoundDeviceIO(sample_rate=24000).snapshot()
    for key in ("recv_audio", "recv_text", "recv_other", "recv_timeouts",
                "last_recv_gap_ms", "max_recv_gap_ms", "recv_gaps_big", "recv_wall_ts"):
        assert key in snap


# --- speaking indicator: the audio callbacks report model and user activity ---


def test_block_level_is_silence_for_quiet_and_scaled_for_speech() -> None:
    from hive_planner.voice_moshi import block_level

    assert block_level(np, np.zeros(480, dtype=np.float32)) == 0.0
    assert block_level(np, np.zeros(0, dtype=np.float32)) == 0.0
    assert block_level(np, np.full(480, 0.005, dtype=np.float32)) == 0.0  # under the floor
    assert 0.2 < block_level(np, np.full(480, 0.05, dtype=np.float32)) < 1.0
    assert block_level(np, np.full(480, 0.9, dtype=np.float32)) == 1.0


def test_sounddevice_io_levels_follow_mic_and_played_audio() -> None:
    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    in_cb = fake.inputs[0].kwargs["callback"]
    out_cb = fake.outputs[0].kwargs["callback"]
    assert io.levels() == (0.0, 0.0)

    in_cb(np.full((480, 1), 0.3, dtype=np.float32), 480, None, None)
    model, user = io.levels()
    assert model == 0.0 and user > 0.5
    io._barge_in_until = 0.0  # loud mic opened a barge-in hold; end it so played audio is measured

    io.play(np.full(PLAY_PREROLL_SAMPLES, 0.4, dtype=np.float32))
    out_cb(np.zeros((PLAY_PREROLL_SAMPLES, 1), dtype=np.float32), PLAY_PREROLL_SAMPLES, None, None)
    model, _user = io.levels()
    assert model > 0.5, "audio actually played to the speaker counts as the model speaking"

    io.set_muted(True)
    out_cb(np.zeros((16, 1), dtype=np.float32), 16, None, None)
    assert io.levels()[0] == 0.0
    io.close()


def test_levels_go_quiet_after_the_stale_window(monkeypatch) -> None:
    import hive_planner.voice_moshi as vm

    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    in_cb = fake.inputs[0].kwargs["callback"]
    in_cb(np.full((480, 1), 0.3, dtype=np.float32), 480, None, None)
    now = io._mic_level_at
    monkeypatch.setattr(vm.time, "monotonic", lambda: now + vm.LEVEL_STALE_S + 0.1)
    assert io.levels()[1] == 0.0
    io.close()


def test_audio_levels_reads_the_registered_call_and_defaults_to_zero() -> None:
    from hive_planner.voice_audio_inspect import audio_levels

    fake = _FakeSoundDevice()
    io = SoundDeviceIO(sample_rate=SR, sounddevice=fake)
    io.open()
    fake.inputs[0].kwargs["callback"](np.full((480, 1), 0.3, dtype=np.float32), 480, None, None)
    try:
        assert audio_levels()[1] > 0.5
    finally:
        io.close()  # close() unregisters the IO
    assert audio_levels() == (0.0, 0.0)
