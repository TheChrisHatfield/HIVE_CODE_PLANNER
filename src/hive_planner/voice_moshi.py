"""T049-T055 / R36-R37: Moshi primary voice layer adapter.

HIVE connects to a Moshi server over websocket. It never imports the model and never downloads
weights. For a loopback URL with `moshi_autostart`, the listen gate starts the server process
through voice_moshi_server (OD-1 revised 2026-11-14). Wire kinds are the first byte of
each binary frame: client sends `0x01` + Opus (mic audio); server sends `0x00` (handshake),
`0x01` + Opus (model audio), `0x02` + UTF-8 (model text). Only the handshake and audio/text
frames are read; any other kind is ignored, never executed (R23).

Moshi text is never evidence (R36). `speak()` delegates HIVE text to the speech-out adapter
(OD-2). Moshi transcription stays untrusted until a WER row exists, so `transcribe` is refused.
`0x02` text never approves or denies anything (R36, M3a 2026-11-16). Approval is decided only by the
user's speech through the pinned STT route (R38, `voice_bridge.spoken_intent`).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from hive_planner.voice_audio_devices import input_device_names, resolve_input_device
from hive_planner.voice_audio_inspect import portaudio_output_underflow, register_audio_io, store_last_speaker
from hive_planner.voice_bot import (
    MOSHI_DEFAULT_URL,
    VoiceAdapter,
    VoiceBotError,
    evidence_register_path,
)
from hive_planner.voice_gpu import SKIP_GPU_CHECK_ENV, gpu_refusal
from hive_planner.voice_moshi_server import (
    ENCODER,
    SERVER,
    STOP_TIMEOUT_S,
    encoder_child_env,
    encoder_gpu_conflict,
    ensure_loopback_encoder,
    ensure_loopback_llm,
    hive_owned_env_stale,
    is_loopback,
    moshi_child_env,
    moshi_http_up,
    moshi_pythonpath_missing,
    moshi_session_url,
    personaplex_server_command,
    q8_missing_env,
    q8_server_command,
    rag_llm_reachable,
    reference_encoder_reachable,
)

def _ensure_sphn_client(sphn_mod: Any) -> None:
    """Hive GUI uses sphn 0.2 append return values; wrap 0.1 so Listen still sends/plays."""
    from hive_planner.voice_moshi_generation import install_sphn_stream_return_compat

    install_sphn_stream_return_compat(sphn_mod)


def _opus_packet_bytes(packet: Any) -> bytes:
    """Normalize sphn 0.1 (None) and 0.2 (bytes) writer output. Never pass None to send_audio."""
    if packet is None:
        return b""
    if isinstance(packet, (bytes, bytearray, memoryview)):
        return bytes(packet)
    return b""


KIND_HANDSHAKE = 0x00
KIND_AUDIO = 0x01
KIND_TEXT = 0x02

CONNECT_TIMEOUT_S = 15.0  # 2026-11-15: local q8 handshake measured 4.9 s; 3 s refused a healthy server
PERSONAPLEX_CONNECT_TIMEOUT_S = 60.0  # 7B prefill; G121 URLs use this instead of 15 s


def handshake_timeout_s(url: str) -> float:
    """PersonaPlex handshake URLs carry `text_prompt=`; those need the longer wait."""
    if "text_prompt=" in str(url):
        return PERSONAPLEX_CONNECT_TIMEOUT_S
    return CONNECT_TIMEOUT_S
MOSHI_PING_TIMEOUT_S = 60.0  # 2026-11-16: keepalive pong wait; the server loop can stall 20+ s under GPU contention
PROBE_FRAMES = 25  # ~2 s of silence at 24 kHz / 1920-sample frames (Moshi's frame size)
PROBE_FRAME_SAMPLES = 1920
PROBE_SAMPLE_RATE = 24_000
# Tesla T10 q8 steps sit ~78–93 ms vs 80 ms frames. Hold 16 frames before the speaker
# callback drains so a 2–13 ms slip is latency, not a gap.
# Live 2026-11-18 (44.1 kHz mix, GUI inspect): ~1 underrun per draining callback,
# pa_underflows 0, q8 median ~78 ms. A 4-frame (~320 ms) host callback asks for
# four play() chunks while Moshi delivers one ~80 ms chunk, so the queue never
# rebuilds after preroll. The host block is one mix-rate Moshi frame.
# Windows mixers are 44.1 or 48 kHz; we resample 24 kHz Moshi PCM in play().
PLAY_PREROLL_FRAMES = 16  # ~1.28 s
PLAY_PREROLL_SAMPLES = PROBE_FRAME_SAMPLES * PLAY_PREROLL_FRAMES
PLAY_OUT_BLOCK_FRAMES = 1  # one Moshi frame at the device rate (~80 ms)
PLAY_KEEP_FRAMES = 8  # ~0.64 s start buffer after a real phrase gap
PLAY_KEEP_SAMPLES = PROBE_FRAME_SAMPLES * PLAY_KEEP_FRAMES  # 24 kHz PCM; play() resamples to mix-rate keep
PLAY_FLOOR_FRAMES = 2  # ~0.16 s; below this after a drain, stop and rebuild
PLAY_REFILL_FRAMES = 4  # ~0.32 s rebuild after a floor dip (keep stays 8 after a 0.5 s gap)
PLAY_RECENT_S = 0.16  # play() this recently: empty callback is an underrun
PLAY_IDLE_UNPRIME_S = 0.50  # re-arm keep only after this quiet; Moshi word gaps exceed 0.16 s
PLAY_BUFFER_MAX_FRAMES = 40  # ~3.2 s at Moshi's 12.5 Hz
PLAY_BUFFER_MAX_SAMPLES = PROBE_FRAME_SAMPLES * PLAY_BUFFER_MAX_FRAMES

# Utterance capture (T056 speech-to-task). Moshi does not return the user's words, so HIVE cuts the
# mic into utterances and sends each one through the pinned STT route (R36, labeled hybrid path).
UTTERANCE_RMS = 0.012  # float32 RMS above this counts as speech (about -38 dBFS)
UTTERANCE_END_SILENCE_S = 0.8  # this much quiet ends an utterance
UTTERANCE_MIN_SPEECH_S = 0.4  # shorter bursts are coughs or clicks, dropped
UTTERANCE_MAX_S = 20.0  # hard cap so a long monologue is still cut
ECHO_MUTE_S = 0.6  # mic is ignored this long after model audio, so the speaker does not loop back
BARGE_IN_LEVEL = 0.10  # block_level 0..1; 0.15 missed raw RMS ~0.03 (scaled ~0.12) conversational barge-in
BARGE_IN_HOLD_S = 0.6  # ignore leftover 0x01 play() this long after loud mic; refresh while the user is still talking
BARGE_IN_TAIL_S = 0.8  # after hold, drop leftover-loud 0x01 at most this long so a silent gap cannot mute the next reply

# Opt-in live trace (2026-11-21). Settings file: <root>/.hive/voice-bot/voice-trace.json, read once
# when the GUI starts (set_trace_root). Shape: {"enabled": true, "dir": "live-trace"}; "dir" is
# relative to the Hive root unless absolute. When enabled, it records wall-clock events
# (voice-trace.jsonl) and the raw mic PCM (mic-int16-24k.raw). Missing or disabled = no recording.
TRACE_SETTINGS_RELPATH = Path(".hive") / "voice-bot" / "voice-trace.json"
_TRACE_LOCK = threading.Lock()
_TRACE_FOLDER: Path | None = None
_TRACE_OK: bool = True  # False after a write or folder error; tracing then stops for this process


def trace_settings_path(root: Path) -> Path:
    return Path(root) / TRACE_SETTINGS_RELPATH


def resolve_trace_folder(root: Path) -> Path | None:
    """Return the trace folder if the settings file enables tracing, else None. Never raises."""
    settings = trace_settings_path(root)
    try:
        doc = json.loads(settings.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("enabled") is not True:
        return None
    raw = str(doc.get("dir") or "live-trace").strip()
    folder = Path(raw)
    return folder if folder.is_absolute() else Path(root) / folder


def set_trace_root(root: Path | None) -> None:
    """Called by the GUI at startup with its Hive root. Reads the trace settings once.

    Creates the trace folder here, not on every audio event. If the folder cannot be created,
    tracing is turned off for this process so the live call is never affected.
    """
    global _TRACE_FOLDER, _TRACE_OK
    _TRACE_OK = True
    folder = resolve_trace_folder(Path(root)) if root is not None else None
    if folder is not None:
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError):  # ValueError: e.g. an embedded NUL in the name
            folder = None
            _TRACE_OK = False
    _TRACE_FOLDER = folder


def _trace_dir() -> Path | None:
    if _TRACE_FOLDER is None or not _TRACE_OK:
        return None
    return _TRACE_FOLDER


def _trace_disable_after_error() -> None:
    """A write failed (disk full, permissions). Stop tracing; never let it reach the live audio path."""
    global _TRACE_OK
    _TRACE_OK = False


def _trace_event(ev: str, **fields: Any) -> None:
    folder = _trace_dir()
    if folder is None:
        return
    line = json.dumps({"t": round(time.time(), 4), "ev": ev, **fields}, ensure_ascii=False)
    try:
        with _TRACE_LOCK, open(folder / "voice-trace.jsonl", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        _trace_disable_after_error()


def _trace_mic_pcm(pcm_f32: Any) -> None:
    folder = _trace_dir()
    if folder is None:
        return
    import numpy as _np  # only needed when tracing

    raw = (_np.clip(_np.asarray(pcm_f32, dtype=_np.float32), -1.0, 1.0) * 32767).astype("<i2").tobytes()
    try:
        with _TRACE_LOCK, open(folder / "mic-int16-24k.raw", "ab") as fh:
            fh.write(raw)
    except OSError:
        _trace_disable_after_error()

MOSHI_SPOKEN = {
    "moshi_unavailable": "The speech child is not installed. Type the instruction.",
    "moshi_unreachable": "The speech child is not reachable. Type the instruction.",
    "moshi_server_exited": "The speech child stopped while starting. Type the instruction.",
    "moshi_server_timeout": "The speech child did not become ready in time. Type the instruction.",
    "moshi_rag_env_missing": "Reference encoder and language-model settings are missing. Type the instruction.",
    "moshi_rag_llm_unreachable": "The RAG language-model endpoint is not answering. Type the instruction.",
    "rag_llm_server_exited": "The language-model server stopped while starting. Type the instruction.",
    "rag_llm_server_timeout": "The language-model server did not become ready in time. Type the instruction.",
    "moshi_rag_encoder_unreachable": "The reference encoder is not answering. Type the instruction.",
    "moshi_rag_pythonpath_missing": "The speech child's source path is missing. Type the instruction.",
    "encoder_paths_missing": "Encoder weight paths are missing. Type the instruction.",
    "encoder_gpu_forbidden": (
        "The reference encoder needs its own graphics card, apart from the speech model's, and this machine has no free one. "
        "Add a second card or type the instruction."
    ),
    "encoder_server_exited": "The reference encoder stopped while starting. Type the instruction.",
    "encoder_server_timeout": "The reference encoder did not become ready in time. Type the instruction.",
    "speech_port_busy": "Something else is already on the speech port. Stop it, then Listen. Type the instruction.",
    "personaplex_voice_prompt_missing": "The PersonaPlex voice prompt file is missing. Type the instruction.",
    "personaplex_paths_missing": "PersonaPlex weight paths are missing. Type the instruction.",
    "gpu_none": (
        "No NVIDIA graphics card that can run the speech model was found (it needs CUDA and an up-to-date driver). "
        "Type the instruction, or point Hive at a speech server on a machine that has one."
    ),
    "gpu_index_missing": (
        "The graphics card chosen in Settings is not on this machine. "
        "Pick another card in Settings. Type the instruction."
    ),
    "gpu_unsupported": (
        "This graphics card is too old to run the speech model (it needs tensor cores, GeForce RTX 20 series or newer). "
        "Type the instruction, or use a speech server on a newer card."
    ),
}


def moshi_installed() -> bool:
    """True when the optional `moshi` package is importable in this process (no model is loaded).

    The websocket client never imports `moshi`. This flag only matters for a bare
    `python -m moshi.server` spawn, which uses this interpreter. The q8 child gets
    moshi-rag from `PYTHONPATH` and does not need the package here.
    """
    return importlib.util.find_spec("moshi") is not None


def _load_websocket_client():
    """Return `(WebSocketException, connect)` or raise ImportError (maps to `moshi_unavailable`)."""
    from websockets.exceptions import WebSocketException
    from websockets.sync.client import connect

    return WebSocketException, connect


TOOL_BUFFER_MAX_CHARS = 4_352  # MAX_ARG_CHARS (4000) + 256; longer unfinished text is dropped
_TOOL_HEAD = re.compile(r"TOOL:\s*[a-z_]+\s*\{", re.IGNORECASE)


def has_tool_marker(text: str) -> bool:
    """True when a Moshi text fragment starts or continues a `TOOL:` line."""
    return "tool:" in text.lower()


def complete_tool_line(buf: str) -> str | None:
    """Return the `TOOL: <name> {json}` line once its JSON object closes; None while incomplete.

    Moshi streams `0x02` text in token fragments, so one line can arrive across several frames.
    Two or more heads in the buffer return the whole buffer, so `parse_tool_proposal` refuses it
    as ambiguous (ML1). This only finds the line text. It never runs a tool.
    """
    heads = list(_TOOL_HEAD.finditer(buf))
    if not heads:
        return None
    if len(heads) > 1:
        return buf
    head = heads[0]
    try:
        _obj, end = json.JSONDecoder().raw_decode(buf, head.end() - 1)
    except json.JSONDecodeError:
        return None
    return buf[head.start() : end]


SEND_COUNTER: dict[str, int] = {}  # diagnostic: process-wide count of 0x01 mic frames sent
RECV_COUNTER: dict[str, Any] = {}  # diagnostic: process-wide websocket receive stats (see _note_recv)
RECV_GAP_BIG_MS = 200.0  # diagnostic: a gap between received frames at or above this is counted
_RECV_LOCK = threading.Lock()


def _note_recv(kind: int, gap_ms: float | None) -> None:
    """Count one received websocket frame; `gap_ms` is the time since the previous frame on this socket."""
    with _RECV_LOCK:
        c = RECV_COUNTER
        key = {KIND_AUDIO: "recv_audio", KIND_TEXT: "recv_text"}.get(kind, "recv_other")
        c[key] = int(c.get(key, 0)) + 1
        c["recv_wall_ts"] = time.time()
        if gap_ms is not None:
            c["last_recv_gap_ms"] = round(gap_ms, 2)
            c["max_recv_gap_ms"] = round(max(float(c.get("max_recv_gap_ms", 0.0)), gap_ms), 2)
            if gap_ms >= RECV_GAP_BIG_MS:
                c["recv_gaps_big"] = int(c.get("recv_gaps_big", 0)) + 1


def _note_recv_timeout() -> None:
    with _RECV_LOCK:
        RECV_COUNTER["recv_timeouts"] = int(RECV_COUNTER.get("recv_timeouts", 0)) + 1
RECV_SLICE_S = 0.02  # D22: socket lock is held at most this long per recv, so mic sends are not starved


class MoshiSession:
    """One open, handshaken websocket to a Moshi server.

    `feed_mic` (send) and the receiver thread (recv) share this socket, so every socket call
    takes `_io_lock`. recv waits in `RECV_SLICE_S` slices; callers that need longer loop on None.
    """

    def __init__(self, ws: Any) -> None:
        self._ws = ws
        self.closed = False
        self._io_lock = threading.Lock()
        self._last_recv_mono: float | None = None  # diagnostic: previous received frame on this socket

    def send_audio(self, opus: bytes) -> None:
        from websockets.exceptions import ConnectionClosed

        if not opus or self.closed:
            return
        try:
            with self._io_lock:
                self._ws.send(bytes([KIND_AUDIO]) + bytes(opus))
        except ConnectionClosed as exc:
            if self.closed:
                return
            raise VoiceBotError("moshi_unreachable") from exc

    def recv_frame(self, timeout: float) -> tuple[int, bytes] | None:
        """Next (kind, payload) or None on timeout. Non-binary or empty frames are skipped."""
        from websockets.exceptions import ConnectionClosed

        if self.closed:
            return None
        try:
            with self._io_lock:
                msg = self._ws.recv(timeout=min(timeout, RECV_SLICE_S))
        except TimeoutError:
            _note_recv_timeout()
            return None
        except ConnectionClosed as exc:
            if self.closed:
                return None
            raise VoiceBotError("moshi_unreachable") from exc
        if not isinstance(msg, bytes) or not msg:
            return None
        now = time.monotonic()
        gap_ms = None if self._last_recv_mono is None else 1000.0 * (now - self._last_recv_mono)
        self._last_recv_mono = now
        _note_recv(msg[0], gap_ms)
        return msg[0], msg[1:]

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self._ws.close()
            except Exception:  # noqa: BLE001 - closing a dead socket must not raise
                pass


HOLD_MAX_AGE_S = 30.0  # R37: a held handshake older than this is closed, not reused
_HOLD_LOCK = threading.Lock()
_HELD: tuple[str, MoshiSession, float] | None = None  # one slot: (url, session, made_at)
_LIVE_LOCK = threading.Lock()
_LIVE: MoshiSession | None = None  # duplex socket the panel hang-up must close (not the held slot)
_ABORT_TLS = threading.local()  # PP-T16: listen/call gate abort while handshake recv waits


def _gate_abort() -> Callable[[], bool] | None:
    return getattr(_ABORT_TLS, "fn", None)


def _peek_fresh(url: str) -> bool:
    with _HOLD_LOCK:
        held = _HELD
    return (
        held is not None
        and held[0] == url
        and not held[1].closed
        and time.monotonic() - held[2] <= HOLD_MAX_AGE_S
    )


def _pop_held(url: str) -> MoshiSession | None:
    """Take the held socket for `url` (R37 handover). A stale or other-URL hold is closed."""
    global _HELD
    with _HOLD_LOCK:
        held, _HELD = _HELD, None
    if held is None:
        return None
    held_url, session, made_at = held
    if held_url == url and not session.closed and time.monotonic() - made_at <= HOLD_MAX_AGE_S:
        return session
    session.close()
    return None


def _connect_handshake(
    url: str,
    timeout: float = CONNECT_TIMEOUT_S,
    abort: Callable[[], bool] | None = None,
) -> MoshiSession:
    """Open a new websocket and wait for `0x00`. Does not take the held call socket.

    Abort (PP17) closes the in-flight socket so working-copy ``is_alive`` stops 7B prefill.
    """
    from hive_planner.voice_personaplex_prefill_abort import (
        HandshakeAborted,
        HandshakeTimedOut,
        recv_handshake_until,
    )

    flag = abort if abort is not None else _gate_abort()

    try:
        WebSocketException, connect = _load_websocket_client()
    except ImportError as exc:
        raise VoiceBotError("moshi_unavailable") from exc
    wait_s = handshake_timeout_s(url) if timeout == CONNECT_TIMEOUT_S else timeout
    try:
        # The q8 server can stall its event loop for 20+ s while the GPU and the RAG LLM share a card,
        # so the default 20 s keepalive ping timeout closed live calls with 1011. Allow 60 s; a server
        # that is truly gone still closes the call, just later.
        ws = connect(
            url,
            open_timeout=wait_s,
            close_timeout=1,
            ping_interval=20,
            ping_timeout=MOSHI_PING_TIMEOUT_S,
        )
    except (OSError, TimeoutError, WebSocketException, ValueError) as exc:
        raise VoiceBotError("moshi_unreachable") from exc
    try:
        first = recv_handshake_until(
            recv=lambda slice_s: ws.recv(timeout=slice_s),
            close=ws.close,
            abort=flag,
            timeout=wait_s,
        )
    except (HandshakeAborted, HandshakeTimedOut) as exc:
        raise VoiceBotError("moshi_unreachable") from exc
    except (TimeoutError, OSError, WebSocketException) as exc:
        ws.close()
        raise VoiceBotError("moshi_unreachable") from exc
    if not isinstance(first, bytes) or first[:1] != bytes([KIND_HANDSHAKE]):
        ws.close()
        raise VoiceBotError("moshi_unreachable")
    return MoshiSession(ws)


def open_session(url: str = MOSHI_DEFAULT_URL, timeout: float = CONNECT_TIMEOUT_S) -> MoshiSession:
    """Connect and wait for the `0x00` handshake. Raises VoiceBotError (never a silent success).

    If the call gate just handshook this URL and kept the socket (`moshi_call_gate`), that same
    socket is returned instead of a second connect, which the q8 server refuses back to back.
    """
    abort = _gate_abort()
    held = _pop_held(url)
    if held is not None:
        if abort is not None and abort():
            held.close()
            raise VoiceBotError("moshi_unreachable")
        return held
    return _connect_handshake(url, timeout)


def _probe_code(url: str) -> str | None:
    """None when a handshake arrives at `url`; else the refusal code. Never raises.

    A socket already held for a call (R37) counts as reachable. This must not pop and close it,
    including when the peek misses a hold that appears before connect.
    """
    abort = _gate_abort()
    if _peek_fresh(url):
        if abort is not None and abort():
            drop_held_session()
            return "moshi_unreachable"
        return None
    try:
        session = _connect_handshake(url)
    except VoiceBotError as exc:
        return str(exc) or "moshi_unreachable"
    if abort is not None and abort():
        session.close()
        return "moshi_unreachable"
    session.close()
    return None


def _probe_hold(url: str) -> str | None:
    """Like `_probe_code`, but a successful handshake stays open in the one-slot holder (R37)."""
    global _HELD
    abort = _gate_abort()
    if _peek_fresh(url):
        if abort is not None and abort():
            drop_held_session()
            return "moshi_unreachable"
        return None
    try:
        # Peek miss: take a hold that appeared (do not close it) or handshake a new socket.
        # A stale hold is closed inside open_session. Do not pop-and-close a fresh leftover here.
        session = open_session(url)
    except VoiceBotError as exc:
        return str(exc) or "moshi_unreachable"
    if abort is not None and abort():
        session.close()
        drop_held_session()
        return "moshi_unreachable"
    with _HOLD_LOCK:
        displaced, _HELD = _HELD, (url, session, time.monotonic())
    if displaced is not None and displaced[1] is not session:
        displaced[1].close()  # D23: a racing probe filled the slot; close its socket, do not leak it
    return None


def drop_held_session() -> None:
    """Close the one-slot held handshake, if any. Call when the server it belongs to is stopped.

    Otherwise `_peek_fresh` would let the next gate pass on a socket to a server that no longer runs.
    """
    global _HELD
    with _HOLD_LOCK:
        held, _HELD = _HELD, None
    if held is not None:
        held[1].close()


def register_live_session(session: MoshiSession) -> None:
    """Remember the duplex socket so mic-off can close it without waiting for the recv loop."""
    global _LIVE
    with _LIVE_LOCK:
        previous, _LIVE = _LIVE, session
    if previous is not None and previous is not session:
        previous.close()


def drop_live_session(session: MoshiSession | None = None) -> None:
    """Clear the live-session slot. Closes only when `session` is omitted."""
    global _LIVE
    with _LIVE_LOCK:
        current = _LIVE
        if session is None or current is session:
            _LIVE = None
    if session is None and current is not None:
        current.close()


def close_live_session() -> None:
    """Hang-up: close the live duplex socket now. The held handshake is a different slot."""
    with _LIVE_LOCK:
        session = _LIVE
    if session is not None:
        session.close()


_GPU_PASSED: set[int | None] = set()


def _gpu_gate(config: Any) -> str | None:
    """Refusal code when a local spawn would run on a machine without a usable GPU, else None.

    Only a loopback speech URL is checked: a remote server brings its own card. Runs before any
    child is started, so the encoder and LLM children are not spawned only to fail on a missing GPU.
    """
    if not is_loopback(str(getattr(config, "moshi_url", "") or "")):
        return None
    index = getattr(config, "gpu_index", None)
    if index in _GPU_PASSED:
        # A card that passed once still passes: `nvidia-smi` can time out while the model has the GPU busy.
        return None
    refused = gpu_refusal(index)
    if refused is None and os.environ.get(SKIP_GPU_CHECK_ENV) is None:
        _GPU_PASSED.add(index)
    return refused


def _q8_preflight(config: Any) -> tuple[str | None, dict[str, str] | None]:
    """Refuse q8 spawn when env/encoder/LLM would fail. May start the loopback encoder. Does not start Moshi or llama.cpp."""
    env = moshi_child_env(os.environ, config)
    no_gpu = _gpu_gate(config)
    if no_gpu:
        return no_gpu, env
    if q8_missing_env(env):
        return "moshi_rag_env_missing", env
    if moshi_pythonpath_missing(env):
        return "moshi_rag_pythonpath_missing", env
    enc_env = encoder_child_env(env, config)
    want_pp = str(enc_env.get("PYTHONPATH", "") or "").strip()
    if (not reference_encoder_reachable(env)) or hive_owned_env_stale(ENCODER, want_pythonpath=want_pp):
        started = ensure_loopback_encoder(config, env)
        if started:
            return started, env
    else:
        conflict = encoder_gpu_conflict(config, env)
        if conflict:
            return conflict, env
    if not rag_llm_reachable(env):
        # R53a: Hive starts the loopback LLM, as it does the encoder. Not started: the old refusal.
        started = ensure_loopback_llm(config, env, abort=_gate_abort())
        if started:
            return started, env
    return None, env


def _personaplex_preflight(config: Any) -> tuple[str | None, dict[str, str] | None]:
    """PersonaPlex spawn checks. RAG-off skips encoder and LLM (G137). Missing voice file refuses (G209)."""
    env = moshi_child_env(os.environ, config)
    no_gpu = _gpu_gate(config)
    if no_gpu:
        return no_gpu, env
    src = str(getattr(config, "personaplex_src", "") or "").strip()
    weights = str(getattr(config, "personaplex_weights", "") or "").strip()
    mimi = str(getattr(config, "personaplex_mimi", "") or "").strip()
    tok = str(getattr(config, "personaplex_tokenizer", "") or "").strip()
    if not src or not Path(src).is_dir() or not Path(weights).is_file() or not Path(mimi).is_file() or not Path(tok).is_file():
        return "personaplex_paths_missing", env
    voice = str(getattr(config, "personaplex_voice_prompt", "") or "").strip()
    if voice and not Path(voice).is_file():
        return "personaplex_voice_prompt_missing", env
    if moshi_pythonpath_missing(env):
        return "moshi_rag_pythonpath_missing", env
    if not bool(getattr(config, "retrieval_enabled", True)):
        return None, env
    if q8_missing_env(env):
        return "moshi_rag_env_missing", env
    enc_env = encoder_child_env(env, config)
    if moshi_pythonpath_missing(enc_env):
        return "moshi_rag_pythonpath_missing", env
    want_pp = str(enc_env.get("PYTHONPATH", "") or "").strip()
    if (not reference_encoder_reachable(env)) or hive_owned_env_stale(ENCODER, want_pythonpath=want_pp):
        started = ensure_loopback_encoder(config, env)
        if started:
            return started, env
    else:
        conflict = encoder_gpu_conflict(config, env)
        if conflict:
            return conflict, env
    if not rag_llm_reachable(env):
        # R53a: Hive starts the loopback LLM, as it does the encoder. Not started: the old refusal.
        started = ensure_loopback_llm(config, env, abort=_gate_abort())
        if started:
            return started, env
    return None, env


def _listen_gate(config: Any, hold: bool, abort: Callable[[], bool] | None = None) -> str | None:
    if config is None or getattr(config, "voice_layer", "typed") != "moshi":
        return None
    if abort is not None and abort():
        drop_held_session()
        return "moshi_unreachable"
    _ABORT_TLS.fn = abort
    try:
        return _listen_gate_body(config, hold, abort)
    finally:
        _ABORT_TLS.fn = None


def _listen_gate_body(config: Any, hold: bool, abort: Callable[[], bool] | None) -> str | None:
    probe = _probe_hold if hold else _probe_code
    child = str(getattr(config, "speech_child", "moshi_q8") or "moshi_q8")
    if child not in ("moshi_q8", "personaplex"):
        return "moshi_unavailable"
    gate_url = moshi_session_url(config.moshi_url, config)
    had_hold = _peek_fresh(gate_url)
    code = probe(gate_url)
    if abort is not None and abort():
        drop_held_session()
        return "moshi_unreachable"

    def _ready(url: str) -> bool:
        if abort is not None and abort():
            drop_held_session()
            return False
        ok = probe(url) is None
        if abort is not None and abort():
            drop_held_session()
            return False
        return ok

    autostart = bool(getattr(config, "moshi_autostart", False))
    if autostart and child in ("personaplex", "moshi_q8"):
        if child == "personaplex":
            want_kind = "personaplex"
        elif bool(getattr(config, "moshi_q8_weights", None)):
            want_kind = "moshi_q8"
        else:
            want_kind = "bare"
        want_pp = None
        if want_kind != "bare":
            want_pp = str(moshi_child_env(os.environ, config).get("PYTHONPATH", "") or "").strip() or None
        if hive_owned_env_stale(SERVER, want_kind=want_kind, want_pythonpath=want_pp):
            SERVER.stop()
            drop_held_session()
            deadline = time.monotonic() + STOP_TIMEOUT_S
            while time.monotonic() < deadline and moshi_http_up(config.moshi_url):
                time.sleep(0.05)
            had_hold = _peek_fresh(gate_url)
            code = probe(gate_url)
    else:
        want_kind = "personaplex" if child == "personaplex" else "moshi_q8"

    def _ours() -> bool:
        return bool(getattr(SERVER, "running", False)) and getattr(SERVER, "_launch_kind", None) == want_kind

    def _port_busy_or_http() -> str:
        if moshi_http_up(config.moshi_url) and not _ours():
            drop_held_session()
            return "speech_port_busy"
        return "moshi_unreachable"

    if autostart and child == "personaplex":
        refused, env = _personaplex_preflight(config)
        if refused:
            if not had_hold:
                drop_held_session()
            return refused
        if abort is not None and abort():
            drop_held_session()
            return "moshi_unreachable"
        if code is None:
            if not _ours() and moshi_http_up(config.moshi_url):
                drop_held_session()
                return "speech_port_busy"
            return None
        if code == "moshi_unavailable":
            return "moshi_unavailable"
        if code == "moshi_unreachable":
            if moshi_http_up(config.moshi_url):
                return _port_busy_or_http()
            launch = lambda u: personaplex_server_command(u, config)  # noqa: E731
            return SERVER.ensure(gate_url, _ready, launch, env=env, abort=abort)
        return code
    q8 = bool(getattr(config, "moshi_q8_weights", None))
    # q8 preflight (including encoder autostart) runs even when Moshi already answers, so a
    # live q8 child is not left without GPU-1 encoder. Spawn still needs a handshake client.
    if autostart and q8:
        refused, env = _q8_preflight(config)
        if refused:
            if not had_hold:
                drop_held_session()
            return refused
        if abort is not None and abort():
            drop_held_session()
            return "moshi_unreachable"
        if code is None:
            if not _ours() and moshi_http_up(config.moshi_url):
                drop_held_session()
                return "speech_port_busy"
            return None
        if code == "moshi_unavailable":
            return "moshi_unavailable"
        if code == "moshi_unreachable":
            if moshi_http_up(config.moshi_url):
                return _port_busy_or_http()
            launch = lambda u: q8_server_command(u, config)  # noqa: E731 - A3c q8 override
            return SERVER.ensure(config.moshi_url, _ready, launch, env=env, abort=abort)
        return code
    if code == "moshi_unreachable" and autostart:
        if moshi_http_up(config.moshi_url):
            return _port_busy_or_http()
        launch = None
        child_env = None
        no_gpu = _gpu_gate(config)
        if no_gpu:
            return no_gpu
        if not moshi_installed():
            return "moshi_unavailable"
        if getattr(config, "gpu_index", None) is not None:
            child_env = moshi_child_env(os.environ, config)
        return SERVER.ensure(
            config.moshi_url, _ready, launch, env=child_env, abort=abort
        )
    return code


def moshi_listen_gate(config: Any, abort: Callable[[], bool] | None = None) -> str | None:
    """T053: None when the spoken listen layer may run; else the refusal code.

    Only `voice_layer == "moshi"` is gated. `typed` and absent configs return None.
    With `moshi_autostart` (default on) and a loopback URL, a missing handshake starts the
    Moshi server through `SERVER` (voice_moshi_server) and waits for it. q8 preflight
    (env, PYTHONPATH, encoder, LLM) runs even when `websockets` is missing so the
    notice names those first. Missing `websockets` still does not spawn. A missing
    `moshi` package blocks only the bare `python -m moshi.server` spawn; q8 autostart
    still runs (the child uses PYTHONPATH).
    This gate closes its probe socket.
    """
    return _listen_gate(config, hold=False, abort=abort)


def moshi_call_gate(config: Any, abort: Callable[[], bool] | None = None) -> str | None:
    """Same refusal rules as `moshi_listen_gate`, but a passing handshake is kept open.

    The next `open_session` for the same URL (the call's `talk()`) takes that socket, so one
    call makes one connection (R37 handover). Use only where a call follows immediately.
    Hang-up may pass `abort` so `SERVER.ensure` does not keep probing after the mic is off.
    """
    return _listen_gate(config, hold=True, abort=abort)


class MoshiVoiceAdapter(VoiceAdapter):
    """Listen and converse through Moshi; speak HIVE text through the speech-out adapter (OD-2)."""

    name = "moshi"
    cancel_on_interruption = False

    def __init__(self, speech_out: VoiceAdapter, url: str = MOSHI_DEFAULT_URL) -> None:
        self.speech_out = speech_out
        self.url = url

    def transcribe(self, audio: bytes) -> str:
        # R36: Moshi transcription is untrusted until a WER row is recorded. Use the pinned STT path.
        raise VoiceBotError("stt_unavailable")

    def connect(self, timeout: float = CONNECT_TIMEOUT_S) -> MoshiSession:
        return open_session(self.url, timeout)

    def speak(self, text: str, *, evidence: bool = False) -> dict[str, Any]:
        payload = dict(self.speech_out.speak(text, evidence=evidence))
        payload["voice_layer"] = "moshi"
        return payload


def moshi_live_probe(
    url: str = MOSHI_DEFAULT_URL,
    *,
    timeout: float = 30.0,
    frames: int = PROBE_FRAMES,
    model_repo: str = "",
) -> dict[str, Any]:
    """T055 G7 probe: handshake, then one audio round trip. Only this probe may write G7 pass.

    Round trip = at least one `0x01` audio or `0x02` text frame after sending silence frames.
    Unreachable or unavailable server is `blocked` (not a failure of the model).
    """
    result: dict[str, Any] = {
        "g7": "blocked",
        "url": url,
        "model_repo": model_repo,
        "moshi_package_installed": moshi_installed(),
        "handshake_ms": None,
        "audio_frames": 0,
        "text_frames": 0,
        "reason": "",
    }
    try:
        started = time.monotonic()
        session = open_session(url, timeout=CONNECT_TIMEOUT_S)
    except VoiceBotError as exc:
        result["reason"] = str(exc)
        return result
    try:
        result["handshake_ms"] = round((time.monotonic() - started) * 1000, 1)
        try:
            import numpy as np
            import sphn
        except ImportError as exc:
            result["g7"] = "blocked"
            result["reason"] = f"probe_dependency_missing:{exc.name}"
            return result
        _ensure_sphn_client(sphn)
        writer = sphn.OpusStreamWriter(PROBE_SAMPLE_RATE)
        silence = np.zeros(PROBE_FRAME_SAMPLES, dtype=np.float32)
        for _ in range(frames):
            session.send_audio(_opus_packet_bytes(writer.append_pcm(silence)))
            time.sleep(PROBE_FRAME_SAMPLES / PROBE_SAMPLE_RATE)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            frame = session.recv_frame(timeout=max(0.1, deadline - time.monotonic()))
            if frame is None:
                continue
            kind, _payload = frame
            if kind == KIND_AUDIO:
                result["audio_frames"] += 1
            elif kind == KIND_TEXT:
                result["text_frames"] += 1
            if result["audio_frames"] or result["text_frames"]:
                break
        if result["audio_frames"] or result["text_frames"]:
            result["g7"] = "pass"
            result["reason"] = "handshake_and_round_trip"
        else:
            result["g7"] = "fail"
            result["reason"] = "no_round_trip"
        return result
    except VoiceBotError as exc:
        result["g7"] = "fail"
        result["reason"] = str(exc)
        return result
    finally:
        session.close()


class UtteranceSegmenter:
    """Energy-based endpointing: turns a mic stream into utterance PCM blocks.

    An utterance starts at the first chunk above `rms_threshold` and ends after `end_silence_s` of
    quiet. Bursts shorter than `min_speech_s` are dropped; a run longer than `max_s` is cut.
    Plain RMS is enough for a push-to-talk style call; it is not a trained VAD.
    """

    def __init__(
        self,
        sample_rate: int,
        *,
        rms_threshold: float = UTTERANCE_RMS,
        end_silence_s: float = UTTERANCE_END_SILENCE_S,
        min_speech_s: float = UTTERANCE_MIN_SPEECH_S,
        max_s: float = UTTERANCE_MAX_S,
    ) -> None:
        import numpy as np

        self._np = np
        self._sr = int(sample_rate)
        self._rms = float(rms_threshold)
        self._end_silence = int(end_silence_s * self._sr)
        self._min_speech = int(min_speech_s * self._sr)
        self._max = int(max_s * self._sr)
        self.reset()

    def reset(self) -> None:
        self._chunks: list[Any] = []
        self._total = 0
        self._speech = 0
        self._quiet = 0
        self._in_speech = False

    def push(self, chunk: Any) -> list[Any]:
        """Feed mic PCM. Returns the utterances (float32 arrays) that completed with this chunk."""
        np = self._np
        x = np.asarray(chunk, dtype=np.float32).reshape(-1)
        if x.size == 0:
            return []
        loud = float(np.sqrt(np.mean(x * x))) >= self._rms
        finished: list[Any] = []
        if loud:
            self._in_speech = True
            self._quiet = 0
            self._speech += x.size
            self._chunks.append(x)
            self._total += x.size
        elif self._in_speech:
            self._quiet += x.size
            self._chunks.append(x)
            self._total += x.size
            if self._quiet >= self._end_silence:
                finished.append(self._finish())
        if self._in_speech and self._total >= self._max:
            finished.append(self._finish())
        return [utt for utt in finished if utt is not None]

    def _finish(self) -> Any:
        pcm = self._np.concatenate(self._chunks) if self._chunks else self._np.zeros(0, dtype=self._np.float32)
        keep = self._speech >= self._min_speech
        self.reset()
        return pcm if keep else None


def pcm_to_wav_bytes(pcm: Any, sample_rate: int) -> bytes:
    """Float32 mono PCM to 16-bit PCM WAV bytes (what the spoken submit route stores and decodes)."""
    import io
    import wave

    import numpy as np

    clipped = np.clip(np.asarray(pcm, dtype=np.float32).reshape(-1), -1.0, 1.0)
    data = (clipped * 32767.0).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(int(sample_rate))
        writer.writeframes(data)
    return buf.getvalue()


class MoshiConversation:
    """T056: duplex conversation over one open session (mic out, model audio in, model text in).

    - Mic PCM (float32 mono at `sample_rate`) is re-framed into `frame_samples` blocks, Opus-encoded,
      and sent as `0x01` frames.
    - Model `0x01` frames are Opus-decoded to PCM for playback.
    - Model `0x02` text is appended to `transcript`. It is never evidence and never creates a
      task (R36). It never approves or denies a pending action (R36, M3a): the tool broker only
      receives `TOOL:` proposals via `tool_broker.offer`. Routing Moshi text as a new instruction
      still needs a recorded WER row.
    The encoder is used only by the sending side and the decoder only by the receiving side, so
    the two threads never share sphn state.
    """

    def __init__(
        self,
        session: MoshiSession,
        *,
        sample_rate: int = PROBE_SAMPLE_RATE,
        frame_samples: int = PROBE_FRAME_SAMPLES,
        tool_broker: Any | None = None,
        on_utterance: Callable[[Any, int], Any] | None = None,
    ) -> None:
        import numpy as np
        import sphn

        _ensure_sphn_client(sphn)
        self._np = np
        self._session = session
        self._tool_broker = tool_broker  # ML-T4: text lines become proposals only; never audio
        # T056 speech-to-task: each finished user utterance (PCM, sample rate) goes to the caller,
        # which sends it through the pinned STT route. Moshi text is never used for this.
        self._on_utterance = on_utterance
        self._segmenter = UtteranceSegmenter(sample_rate) if on_utterance is not None else None
        self._sample_rate = sample_rate
        self._mute_until = 0.0  # monotonic time; mic is ignored for segmentation until then
        self._barge_in_until = 0.0  # loud user speech; echo-mute must not win while this is in the future
        self._skip_agent_tail = False  # after barge-in, drop leftover agent PCM until quiet or tail timeout
        self._skip_agent_until = 0.0
        self.utterances = 0
        self._frame = frame_samples
        self._writer = sphn.OpusStreamWriter(sample_rate)
        self._reader = sphn.OpusStreamReader(sample_rate)
        self._pending = np.zeros(0, dtype=np.float32)
        self.sent_frames = 0
        self.audio_out_samples = 0
        self.transcript: list[str] = []
        self.tool_results: list[dict[str, Any]] = []
        self._tool_buf = ""  # tool-lane text fragments of one unfinished `TOOL:` line

    def _segment(self, chunk: Any) -> None:
        if self._segmenter is None:
            return
        if time.monotonic() < self._mute_until:
            # Model audio is playing; the mic mostly hears the speaker. Drop any half utterance.
            self._segmenter.reset()
            return
        for utterance in self._segmenter.push(chunk):
            self.utterances += 1
            try:
                self._on_utterance(utterance, self._sample_rate)
            except Exception:  # noqa: BLE001 - a failed submit must not drop the live call
                pass

    def feed_mic(self, chunk: Any) -> int:
        """Queue mic PCM and send every complete frame. Returns the number of frames sent."""
        np = self._np
        flat = np.asarray(chunk, dtype=np.float32).reshape(-1)
        if block_level(np, flat) >= BARGE_IN_LEVEL:
            # User talking over the agent: send mic, and do not treat speaker bleed as the user.
            now = time.monotonic()
            self._barge_in_until = now + BARGE_IN_HOLD_S
            self._skip_agent_until = now + BARGE_IN_HOLD_S + BARGE_IN_TAIL_S
            self._mute_until = 0.0
            self._skip_agent_tail = True
        self._segment(chunk)
        self._pending = np.concatenate([self._pending, flat])
        sent = 0
        while self._pending.size >= self._frame:
            frame, self._pending = self._pending[: self._frame], self._pending[self._frame :]
            packet = _opus_packet_bytes(self._writer.append_pcm(frame))
            if packet:
                self._session.send_audio(packet)
                sent += 1
                SEND_COUNTER["frames_sent"] = SEND_COUNTER.get("frames_sent", 0) + 1
        self.sent_frames += sent
        if _trace_dir() is not None:
            _trace_mic_pcm(np.asarray(chunk, dtype=np.float32).reshape(-1))  # every chunk, so the archive has no gaps
        if sent:
            _trace_event("mic_sent", frames=sent)
        return sent

    def handle_frame(self, kind: int, payload: bytes) -> Any:
        """Process one server frame. Returns decoded PCM for `0x01`, else None (text or ignored kind)."""
        if kind == KIND_AUDIO:
            _trace_event("srv_audio", bytes=len(payload))
            decoded = self._reader.append_bytes(bytes(payload))
            if decoded is None:
                return None
            pcm = self._np.asarray(decoded, dtype=self._np.float32).reshape(-1)
            self.audio_out_samples += int(pcm.size)
            level = block_level(self._np, pcm) if pcm.size else 0.0
            leftover = level >= BARGE_IN_LEVEL
            now = time.monotonic()
            if now < self._barge_in_until:
                self._skip_agent_tail = True
                return None
            if self._skip_agent_tail:
                # Hold ended. Drop leftover-loud 0x01 until a quieter frame or the tail timeout.
                # A silent gap (no frames) must not leave skip stuck for the next loud reply.
                if leftover and now < self._skip_agent_until:
                    return None
                self._skip_agent_tail = False
            # Silence 0x01 still arrives at 12.5 Hz. Echo-mute only when the speaker
            # actually has energy, or STT/utterances stay deaf for the whole call.
            if level > 0.0:
                self._mute_until = time.monotonic() + ECHO_MUTE_S
            return pcm if pcm.size else None
        if kind == KIND_TEXT:
            text = bytes(payload).decode("utf-8", errors="replace").strip()
            if text:
                _trace_event("srv_text", text=text)
                self.transcript.append(text)
                if self._tool_broker is not None:
                    self._offer_tool_fragment(text)
        return None

    def _offer_tool_fragment(self, text: str) -> None:
        """ML1: join `0x02` fragments into one `TOOL:` line, then offer that line once it is complete.

        Joins are direct (no spaces) because Moshi splits tokens mid-JSON. Plain speech with no open
        line is dropped here and never reaches the broker. A new `TOOL:` marker restarts the buffer.
        """
        if has_tool_marker(text):
            self._tool_buf = text
        elif self._tool_buf:
            self._tool_buf += text
        else:
            return
        line = complete_tool_line(self._tool_buf)
        if line is None:
            if len(self._tool_buf) > TOOL_BUFFER_MAX_CHARS:
                self._tool_buf = ""  # never closes: drop it, nothing is offered
            return
        self._tool_buf = ""
        row = self._tool_broker.offer(line)
        if row.get("reason") != "no_tool_line":
            self.tool_results.append(row)


def run_conversation(
    url: str,
    *,
    mic_read: Callable[[float], Any],
    speaker: Callable[[Any], None],
    stop: threading.Event,
    timeout: float = CONNECT_TIMEOUT_S,
    sample_rate: int = PROBE_SAMPLE_RATE,
    frame_samples: int = PROBE_FRAME_SAMPLES,
    session: MoshiSession | None = None,
    tool_broker: Any | None = None,
    on_utterance: Callable[[Any, int], Any] | None = None,
) -> dict[str, Any]:
    """Run one full-duplex conversation until `stop` is set or the socket drops.

    `mic_read(timeout)` returns a PCM chunk or None. `speaker(pcm)` plays decoded model audio.
    Raises VoiceBotError only when the handshake fails. A later drop is reported in `error`.
    A caller may pass an already-handshaken `session`; it is closed when this returns.
    `tool_broker` is the Moshi tool lane (`TOOL:` proposals only; `0x02` never approves, R36).
    `on_utterance(pcm, sample_rate)` gets each finished user utterance (speech-to-task, T056).
    """
    if session is None:
        session = open_session(url, timeout=timeout)
    register_live_session(session)
    conv = MoshiConversation(
        session,
        sample_rate=sample_rate,
        frame_samples=frame_samples,
        tool_broker=tool_broker,
        on_utterance=on_utterance,
    )
    state: dict[str, Any] = {"error": "", "speaker_errors": 0}

    def _receive() -> None:
        while not stop.is_set():
            try:
                frame = session.recv_frame(timeout=0.2)
            except VoiceBotError as exc:
                # A close during our own shutdown is expected; only a drop mid-call is an error.
                if not stop.is_set() and not session.closed:
                    state["error"] = str(exc)
                stop.set()
                return
            if session.closed or stop.is_set():
                return
            if frame is None:
                continue
            pcm = conv.handle_frame(*frame)
            if pcm is not None:
                try:
                    speaker(pcm)
                except Exception:  # noqa: BLE001 - a playback fault must not drop the conversation
                    state["speaker_errors"] += 1

    receiver = threading.Thread(target=_receive, name="moshi-recv", daemon=True)
    receiver.start()
    try:
        while not stop.is_set():
            chunk = mic_read(0.2)
            if chunk is not None:
                try:
                    conv.feed_mic(chunk)
                except VoiceBotError as exc:
                    if not stop.is_set():
                        state["error"] = str(exc)
                    stop.set()
    finally:
        stop.set()
        session.close()
        drop_live_session(session)
        receiver.join(timeout=2.0)
    return {
        "sent_frames": conv.sent_frames,
        "utterances": conv.utterances,
        "audio_out_samples": conv.audio_out_samples,
        "text_frames": len(conv.transcript),
        "transcript": list(conv.transcript),
        "speaker_errors": state["speaker_errors"],
        "error": state["error"],
    }


def resample_pcm(np: Any, pcm: Any, src_sr: int, dst_sr: int) -> Any:
    """Linear resample of 1-D float PCM. Same array when rates match or the chunk is empty."""
    src = int(src_sr)
    dst = int(dst_sr)
    chunk = np.asarray(pcm, dtype=np.float32).reshape(-1)
    if chunk.size == 0 or src <= 0 or dst <= 0 or src == dst:
        return chunk
    n_out = int(round(chunk.size * dst / src))
    if n_out <= 0:
        return chunk[:0]
    if chunk.size == 1:
        return np.full(n_out, float(chunk[0]), dtype=np.float32)
    x_in = np.arange(chunk.size, dtype=np.float64)
    x_out = np.linspace(0.0, float(chunk.size - 1), n_out, dtype=np.float64)
    return np.interp(x_out, x_in, chunk).astype(np.float32)


def output_device_samplerate(sounddevice: Any, fallback: int) -> int:
    """WASAPI mix rate for the default output device. Fallback is Moshi's 24 kHz."""
    query = getattr(sounddevice, "query_devices", None)
    if not callable(query):
        return int(fallback)
    try:
        info = query(kind="output")
        if not isinstance(info, dict):
            return int(fallback)
        rate = int(round(float(info.get("default_samplerate") or 0)))
    except Exception:
        return int(fallback)
    return rate if rate >= 8000 else int(fallback)


# Activity meter for the orb (T042 visual): RMS of each audio block, gated and scaled to 0..1.
LEVEL_FLOOR_RMS = 0.01  # below this RMS the block counts as silence (keeps the blob still at rest)
LEVEL_GAIN = 6.0  # RMS above the floor is multiplied by this, then clamped to 1.0
LEVEL_STALE_S = 0.25  # a level older than this reads as 0 (no audio flowing any more)


def block_level(np: Any, block: Any) -> float:
    """Scaled 0..1 activity of one float audio block. Silence and empty blocks read 0.0."""
    arr = np.asarray(block, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(arr * arr)))
    return max(0.0, min(1.0, (rms - LEVEL_FLOOR_RMS) * LEVEL_GAIN))


class SoundDeviceIO:
    """Mic and speaker for `run_conversation` through `sounddevice` (lazy import, voice extra).

    Mic stays at Moshi's 24 kHz. Speaker opens at the device mix rate (usually 48 kHz) so
    Windows does not play 24 kHz PCM as chipmunk or sandpaper. Model audio is a deque of
    resampled chunks so `play()` never concatenates the whole buffer under the callback lock.
    The callback stays silent until sixteen Moshi frames are queued. After 0.5 s with no
    play() it unprimes and waits for eight frames before draining again. If a drain leaves
    fewer than two frames *and* `play()` has been idle 0.5 s, it unprimes and waits for four
    frames. A live feed (play every ~80 ms) must keep draining: refill-wait mid-utterance is
    a gulp, not a fix. If refill-wait is already latched, new `play()` still drains. A short
    last chunk does not re-prime; a Moshi-sized word gap (under 0.5 s) with queue still above
    the floor must not.
    """

    def __init__(self, sample_rate: int = PROBE_SAMPLE_RATE, device: str | None = None, *, sounddevice: Any = None):
        self._sr = sample_rate
        self._play_sr = sample_rate
        self._device = device
        self.device_notice: str | None = None  # R53b: set by open() when the saved microphone is missing
        self._sd = sounddevice
        self._mic: Any = None
        self._out: Any = None
        self._queue: Any = None
        self._chunks: deque[Any] | None = None
        self._queued = 0
        self._primed = False
        self._primed_once = False
        self._rebuffer = False
        self._muted = False
        self._barge_in_until = 0.0
        self._lock = threading.Lock()
        self._mic_blocks = 0  # diagnostic: sounddevice input callbacks (real-time capture count)
        self._mic_reads = 0  # diagnostic: mic_read() calls from run_conversation
        self._reset_audio_stats()

    def _reset_audio_stats(self) -> None:
        self._cb_n = 0
        self._underruns = 0
        self._pa_underflows = 0
        self._play_n = 0
        self._play_samples = 0
        self._max_queue = 0
        self._last_play_mono = 0.0
        self._last_play_gap_ms = 0.0
        self._max_play_gap_ms = 0.0
        self._last_cb_ms = 0.0
        self._max_cb_ms = 0.0
        self._silent_cb_n = 0
        self._idle_cb_n = 0
        self._last_need = 0
        self._last_filled = 0
        self._out_block_samples = 0
        self._mic_level = 0.0  # user activity (mic block), 0..1, set by the input callback
        self._mic_level_at = 0.0
        self._out_level = 0.0  # model activity (speaker block actually played), 0..1
        self._out_level_at = 0.0

    def levels(self) -> tuple[float, float]:
        """(model, user) activity 0..1 for the orb. A level not refreshed within LEVEL_STALE_S reads 0."""
        now = time.monotonic()
        model = self._out_level if now - self._out_level_at < LEVEL_STALE_S else 0.0
        user = self._mic_level if now - self._mic_level_at < LEVEL_STALE_S else 0.0
        return model, user

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            queued = int(self._queued)
            play_sr = int(self._play_sr)
            mic_sr = int(self._sr)
            preroll = int(self._preroll_samples()) if play_sr else 0
            keep = int(self._keep_samples()) if play_sr else 0
            return {
                "open": self._out is not None,
                "mic_sr": mic_sr,
                "play_sr": play_sr,
                "resample_ratio": round(play_sr / mic_sr, 6) if mic_sr else None,
                "primed": bool(self._primed),
                "primed_once": bool(self._primed_once),
                "rebuffering": bool(self._rebuffer),
                "muted": bool(self._muted),
                "barge_in_hold": time.monotonic() < float(self._barge_in_until),
                "queued_samples": queued,
                "queued_ms": round(1000.0 * queued / play_sr, 2) if play_sr else 0.0,
                "preroll_samples": preroll,
                "keep_samples": keep,
                "floor_samples": int(self._floor_samples()) if play_sr else 0,
                "refill_samples": int(self._refill_samples()) if play_sr else 0,
                "start_samples": int(self._start_samples()) if play_sr else 0,
                "callbacks": self._cb_n,
                "silent_callbacks": self._silent_cb_n,
                "idle_callbacks": self._idle_cb_n,
                "underruns": self._underruns,
                "pa_underflows": self._pa_underflows,
                "play_chunks": self._play_n,
                "play_samples": self._play_samples,
                "max_queue_samples": self._max_queue,
                "last_play_gap_ms": round(self._last_play_gap_ms, 2),
                "max_play_gap_ms": round(self._max_play_gap_ms, 2),
                "last_callback_ms": round(self._last_cb_ms, 3),
                "max_callback_ms": round(self._max_cb_ms, 3),
                "out_block_samples": int(self._out_block_samples),
                "last_callback_samples": self._last_need,
                "last_filled_samples": self._last_filled,
                "mic_blocks": int(self._mic_blocks),
                "mic_reads": int(self._mic_reads),
                "frames_sent": int(SEND_COUNTER.get("frames_sent", 0)),
                "recv_audio": int(RECV_COUNTER.get("recv_audio", 0)),
                "recv_text": int(RECV_COUNTER.get("recv_text", 0)),
                "recv_other": int(RECV_COUNTER.get("recv_other", 0)),
                "recv_timeouts": int(RECV_COUNTER.get("recv_timeouts", 0)),
                "last_recv_gap_ms": float(RECV_COUNTER.get("last_recv_gap_ms", 0.0)),
                "max_recv_gap_ms": float(RECV_COUNTER.get("max_recv_gap_ms", 0.0)),
                "recv_gaps_big": int(RECV_COUNTER.get("recv_gaps_big", 0)),
                "recv_wall_ts": float(RECV_COUNTER.get("recv_wall_ts", 0.0)),
            }

    def _play_frame_samples(self) -> int:
        return max(1, int(round(self._play_sr * PROBE_FRAME_SAMPLES / PROBE_SAMPLE_RATE)))

    def _preroll_samples(self) -> int:
        return self._play_frame_samples() * PLAY_PREROLL_FRAMES

    def _keep_samples(self) -> int:
        return self._play_frame_samples() * PLAY_KEEP_FRAMES

    def _floor_samples(self) -> int:
        return self._play_frame_samples() * PLAY_FLOOR_FRAMES

    def _refill_samples(self) -> int:
        return self._play_frame_samples() * PLAY_REFILL_FRAMES

    def set_muted(self, muted: bool) -> None:
        """Silence speaker playback. Does not close the call or the streams.

        Drops queued PCM so unmute does not dump a backlog. Mic still flows.
        """
        with self._lock:
            want = bool(muted)
            if want:
                self._muted = True
                self._primed = False
                self._rebuffer = False
                if self._chunks is not None:
                    self._chunks.clear()
                    self._queued = 0
            else:
                was_muted = self._muted
                self._muted = False
                if was_muted and self._primed_once:
                    # Keep-8 after unmute is a gulp: Moshi resumes one frame at a time.
                    # Only on a true mute→unmute edge. A second unmute must not skip keep-wait.
                    self._rebuffer = True
                    self._last_play_mono = time.monotonic()

    def _start_samples(self) -> int:
        """First phrase waits for preroll. Floor dip waits for refill. Idle gap waits for keep."""
        if not self._primed_once:
            return self._preroll_samples()
        if self._rebuffer:
            return self._refill_samples()
        return self._keep_samples()

    def _buffer_max_samples(self) -> int:
        return max(self._preroll_samples(), self._play_frame_samples() * PLAY_BUFFER_MAX_FRAMES)

    def _speaker_open_attempts(self) -> list[dict[str, Any]]:
        """Mix-rate first (latency+block, block, default), then Moshi 24 kHz if that is different."""

        def pack(rate: int) -> list[dict[str, Any]]:
            play_frame = max(1, int(round(rate * PROBE_FRAME_SAMPLES / PROBE_SAMPLE_RATE)))
            block = play_frame * PLAY_OUT_BLOCK_FRAMES
            base: dict[str, Any] = {"samplerate": int(rate), "channels": 1, "dtype": "float32"}
            return [
                {**base, "blocksize": block, "latency": "high"},
                {**base, "blocksize": block},
                dict(base),
            ]

        attempts = pack(self._play_sr)
        if self._play_sr != self._sr:
            attempts.extend(pack(self._sr))
        return attempts

    def _adopt_output_rate(self, opened_at: int) -> None:
        """Use PortAudio's reported rate only when it is the clock we opened (rounding allowed).

        A WASAPI stream opened at 24 kHz can still *report* 48 kHz. Treating that as the play
        clock would resample Moshi into a 24 kHz callback and the voice would slow and slur.
        """
        raw = getattr(self._out, "samplerate", None)
        try:
            rate = int(round(float(raw)))
        except (TypeError, ValueError):
            return
        if rate < 8000:
            return
        opened = int(opened_at)
        if abs(rate - opened) <= max(1, opened // 100):
            self._play_sr = rate

    def _trim_locked(self) -> None:
        cap = self._buffer_max_samples()
        while self._chunks and self._queued > cap:
            head = self._chunks[0]
            extra = self._queued - cap
            if head.size <= extra:
                self._chunks.popleft()
                self._queued = max(0, self._queued - int(head.size))
            else:
                self._chunks[0] = head[extra:]
                self._queued = max(0, self._queued - extra)
                break

    def _enqueue_mic(self, flat: Any) -> None:
        """Newest-wins mic buffer. Drop the oldest block when the queue is full.

        PersonaPlex Connecting can last tens of seconds. Keeping the oldest blocks
        would throw away the sentence spoken just before Listening.
        """
        import queue as queue_mod

        q = self._queue
        if q is None:
            return
        try:
            q.put_nowait(flat)
        except queue_mod.Full:
            try:
                q.get_nowait()
            except queue_mod.Empty:
                pass
            try:
                q.put_nowait(flat)
            except queue_mod.Full:
                pass

    def _drop_playback_for_barge_in(self) -> None:
        """Clear queued agent audio when the user starts talking over it.

        Non-blocking: the mic callback must not wait on the speaker callback's lock.
        """
        # Hold even if the speaker callback currently owns the lock: play() must
        # still drop leftover 0x01 until the next dump succeeds.
        self._barge_in_until = time.monotonic() + BARGE_IN_HOLD_S
        if not self._lock.acquire(blocking=False):
            return
        try:
            if self._chunks and self._queued > 0:
                self._chunks.clear()
                self._queued = 0
                self._primed = False
                self._rebuffer = True
        finally:
            self._lock.release()

    def open(self) -> None:
        import queue

        import numpy as np

        if self._mic is not None:
            return
        sd = self._sd
        if sd is None:
            try:
                import sounddevice as sd  # noqa: PLC0415 - lazy so the module imports without audio hardware
            except (ImportError, OSError) as exc:
                raise VoiceBotError("moshi_audio_unavailable") from exc
        self._np = np
        self._play_sr = output_device_samplerate(sd, self._sr)
        self._queue = queue.Queue(maxsize=200)
        self._chunks = deque()
        self._queued = 0
        self._primed = False
        self._primed_once = False
        self._rebuffer = False
        self._barge_in_until = 0.0
        self._reset_audio_stats()

        def _in(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
            self._mic_blocks += 1
            flat = np.asarray(indata, dtype=np.float32).reshape(-1)
            self._mic_level = block_level(np, flat)
            self._mic_level_at = time.monotonic()
            if self._mic_level >= BARGE_IN_LEVEL:
                self._drop_playback_for_barge_in()
            self._enqueue_mic(flat.copy())

        def _out(outdata: Any, frames: int, _time: Any, _status: Any) -> None:
            t0 = time.perf_counter()
            buf = outdata[:, 0] if getattr(outdata, "ndim", 1) > 1 else outdata
            need = min(int(frames), int(buf.shape[0]))
            buf[:need] = 0.0
            filled = 0
            want = need
            with self._lock:
                if portaudio_output_underflow(_status):
                    self._pa_underflows += 1
                if self._muted or time.monotonic() < self._barge_in_until:
                    if time.monotonic() < self._barge_in_until and self._chunks is not None:
                        # Hold can start while this callback holds the lock, so dump here too.
                        self._chunks.clear()
                        self._queued = 0
                        self._primed = False
                        self._rebuffer = True
                    self._silent_cb_n += 1
                    self._cb_n += 1
                    self._last_need = int(want)
                    self._last_filled = 0
                    self._out_level = 0.0
                    self._out_level_at = time.monotonic()
                    dt_ms = (time.perf_counter() - t0) * 1000.0
                    self._last_cb_ms = dt_ms
                    if dt_ms > self._max_cb_ms:
                        self._max_cb_ms = dt_ms
                    return
                if self._chunks is not None:
                    waiting = (not self._primed) and self._queued < self._start_samples()
                    if waiting and self._rebuffer and self._last_play_mono:
                        since_play = time.monotonic() - self._last_play_mono
                        if since_play >= PLAY_IDLE_UNPRIME_S:
                            self._rebuffer = False
                            waiting = self._queued < self._start_samples()
                        elif self._queued > 0:
                            # Moshi is feeding again. Waiting for four frames here is the live gulp.
                            waiting = False
                    if waiting:
                        self._silent_cb_n += 1
                        self._cb_n += 1
                    else:
                        if not self._primed:
                            self._primed = True
                            self._primed_once = True
                            self._rebuffer = False
                        had = int(self._queued)
                        while need > 0 and self._chunks:
                            head = self._chunks[0]
                            take_n = min(need, int(head.size))
                            buf[filled : filled + take_n] = head[:take_n]
                            if take_n == head.size:
                                self._chunks.popleft()
                            else:
                                self._chunks[0] = head[take_n:]
                            self._queued = max(0, self._queued - take_n)
                            filled += take_n
                            need -= take_n
                        if self._primed and need > 0:
                            # Phrase-gap silence is idle, not a stutter hole.
                            now = time.monotonic()
                            since = (now - self._last_play_mono) if self._last_play_mono else 1e9
                            recent = since < PLAY_RECENT_S
                            if had > 0 or recent:
                                self._underruns += 1
                            else:
                                self._idle_cb_n += 1
                                if since >= PLAY_IDLE_UNPRIME_S:
                                    self._primed = False
                                    self._rebuffer = False
                        if self._primed and self._queued < self._floor_samples():
                            since_play = (
                                (time.monotonic() - self._last_play_mono) if self._last_play_mono else 1e9
                            )
                            if since_play >= PLAY_IDLE_UNPRIME_S:
                                self._primed = False
                                self._rebuffer = True
                        self._cb_n += 1
                        if self._queued > self._max_queue:
                            self._max_queue = self._queued
                self._last_need = int(want)
                self._last_filled = int(filled)
                # Level of what was actually played (silence while waiting reads 0).
                self._out_level = block_level(np, buf[:filled]) if filled else 0.0
                self._out_level_at = time.monotonic()
                dt_ms = (time.perf_counter() - t0) * 1000.0
                self._last_cb_ms = dt_ms
                if dt_ms > self._max_cb_ms:
                    self._max_cb_ms = dt_ms

        # R53b: Windows renumbers a USB microphone, so the saved name is matched to what is present now.
        mic_device, self.device_notice = resolve_input_device(self._device, input_device_names(sd))
        try:
            self._mic = sd.InputStream(
                samplerate=self._sr, channels=1, dtype="float32", device=mic_device, callback=_in
            )
            last_exc: Exception | None = None
            self._out = None
            opened_at = self._play_sr
            for attempt in self._speaker_open_attempts():
                attempt["callback"] = _out
                try:
                    self._out = sd.OutputStream(**attempt)
                    opened_at = int(round(float(attempt["samplerate"])))
                    self._play_sr = opened_at
                    raw_block = attempt.get("blocksize")
                    self._out_block_samples = int(raw_block) if raw_block else 0
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
            if self._out is None:
                raise last_exc if last_exc is not None else RuntimeError("moshi_speaker")
            self._mic.start()
            self._out.start()
            self._adopt_output_rate(opened_at)
            register_audio_io(self)
        except Exception as exc:  # PortAudioError, bad device name, unsupported sample rate
            self.close()
            raise VoiceBotError(f"moshi_audio_unavailable: {exc}") from exc

    def read(self, timeout: float) -> Any:
        import queue

        self._mic_reads += 1
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def play(self, pcm: Any) -> None:
        if getattr(self, "_np", None) is None:
            return
        chunk = self._np.asarray(pcm, dtype=self._np.float32).reshape(-1)
        if chunk.size == 0:
            return
        chunk = resample_pcm(self._np, self._np.clip(chunk, -1.0, 1.0), self._sr, self._play_sr)
        if chunk.size == 0:
            return
        chunk = self._np.asarray(chunk, dtype=self._np.float32).reshape(-1).copy()
        now = time.monotonic()
        with self._lock:
            if self._out is None or self._chunks is None:
                return
            if self._muted:
                return
            if now < self._barge_in_until:
                return
            if self._last_play_mono:
                gap = (now - self._last_play_mono) * 1000.0
                self._last_play_gap_ms = gap
                if gap > self._max_play_gap_ms:
                    self._max_play_gap_ms = gap
            self._last_play_mono = now
            self._chunks.append(chunk)
            self._queued += int(chunk.size)
            self._play_n += 1
            self._play_samples += int(chunk.size)
            if self._queued > self._max_queue:
                self._max_queue = self._queued
            self._trim_locked()

    def close(self) -> None:
        for stream in (self._mic, self._out):
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:  # noqa: BLE001 - closing an already-failed stream must not raise
                    pass
        self._mic = None
        with self._lock:
            self._out = None
            self._primed = False
            self._primed_once = False
            self._rebuffer = False
            self._muted = False
            self._barge_in_until = 0.0
            self._chunks = None
            self._queued = 0
        snap = self.snapshot()
        snap["open"] = False
        store_last_speaker(snap)
        register_audio_io(None)


def count_utterance_only(pcm: Any, sample_rate: int) -> None:
    """`on_utterance` sink for the `moshi-talk` CLI: the utterance is counted, then dropped.

    Speech-to-task runs on the panel path. The CLI only needs the segmenter running so that
    `utterances` reports real user speech instead of always 0 (T056 evidence).
    """
    return None


WARMUP_S = 3.0  # silence sent after the handshake, before the mic opens; model output is discarded
# Launch-time pre-warm (2026-11-19): a cold q8 child stalled ~90-100 s after its handshake before its
# steps ran at real time. Silence for this long on a throwaway session moves that stall before the mic.
PREWARM_S = 100.0


def warm_up_session(session: MoshiSession, *, seconds: float = WARMUP_S, stop: threading.Event | None = None) -> int:
    """Send paced silence over a fresh session so the server's first model steps run before speech.

    A cold q8 server does its first steps (graph capture) slowly and falls behind real time; the
    first seconds of a call then sound garbled. The frames are sent at real-time pace, and any
    model output that comes back is read and dropped (never played, never evidence). Returns the
    number of frames sent. Raises VoiceBotError when the socket drops.
    """
    import numpy as np
    import sphn

    if seconds <= 0:
        return 0
    _ensure_sphn_client(sphn)
    writer = sphn.OpusStreamWriter(PROBE_SAMPLE_RATE)
    silence = np.zeros(PROBE_FRAME_SAMPLES, dtype=np.float32)
    frame_s = PROBE_FRAME_SAMPLES / PROBE_SAMPLE_RATE
    total = max(1, int(round(seconds / frame_s)))
    sent = 0
    for _ in range(total):
        if stop is not None and stop.is_set():
            break
        packet = _opus_packet_bytes(writer.append_pcm(silence))
        if packet:
            session.send_audio(packet)
            sent += 1
        # Drain whatever the server already returned; nothing from warm-up is played.
        while session.recv_frame(timeout=0.0) is not None:
            pass
        time.sleep(frame_s)
    return sent


def prewarm_moshi_session(
    url: str,
    *,
    seconds: float = PREWARM_S,
    stop: threading.Event | None = None,
    timeout: float = CONNECT_TIMEOUT_S,
) -> int:
    """Launch-time pre-warm: a throwaway handshake, paced silence, then close. Output is never played.

    Runs on a background thread from the launcher, not from `talk()`. Closes the session on every path,
    so the one-slot held handshake is not left open for the next gate. Returns frames sent.
    """
    session = open_session(url, timeout=timeout)
    try:
        return warm_up_session(session, seconds=seconds, stop=stop)
    finally:
        session.close()


def talk(
    url: str,
    io: Any,
    *,
    stop: threading.Event | None = None,
    duration_s: float = 0.0,
    timeout: float = CONNECT_TIMEOUT_S,
    tool_broker: Any | None = None,
    on_utterance: Callable[[Any, int], Any] | None = None,
) -> dict[str, Any]:
    """Open the audio devices, run one conversation, then close the devices.

    `io` has `open()`, `read(timeout)`, `play(pcm)`, and `close()` (see `SoundDeviceIO`). `duration_s`
    of 0 talks until `stop` is set (Ctrl+C in the CLI). Device faults raise VoiceBotError.
    `on_utterance` is forwarded (speech-to-task).
    """
    stop = stop or threading.Event()
    timer: threading.Timer | None = None
    # Handshake first: a dead server must not grab the microphone or speaker.
    session = open_session(url, timeout=timeout)
    register_live_session(session)
    try:
        io.open()
    except VoiceBotError:
        session.close()
        drop_live_session(session)
        raise
    try:
        if duration_s and duration_s > 0:
            timer = threading.Timer(duration_s, stop.set)
            timer.daemon = True
            timer.start()
        return run_conversation(
            url,
            mic_read=io.read,
            speaker=io.play,
            stop=stop,
            timeout=timeout,
            session=session,
            tool_broker=tool_broker,
            on_utterance=on_utterance,
        )
    finally:
        if timer is not None:
            timer.cancel()
        io.close()


def apply_gate_row(text: str, gate: str, result: str, date: str, note: str) -> str:
    """Set the result, date, and note cells of one gate row in the evidence register."""
    if result not in ("pass", "fail", "blocked"):
        raise VoiceBotError(f"invalid {gate} result {result}")
    lines: list[str] = []
    prefix = f"| {gate} |"
    for line in text.splitlines(keepends=True):
        if line.startswith(prefix):
            cells = line.rstrip("\n").split("|")
            if len(cells) >= 8:
                cells[5] = f" **{result}** "
                cells[6] = f" {date} "
                cells[7] = f" {note.replace('|', '/')} "
                line = "|".join(cells) + "\n"
        lines.append(line)
    return "".join(lines)


def record_g7_evidence(paths: Any, result: str, note: str) -> Path:
    """Write the G7 row. Called only by the live probe path with a real handshake result."""
    from datetime import datetime, timezone

    path = evidence_register_path(paths)
    if not path.is_file():
        raise VoiceBotError(f"evidence register missing: {path}")
    date = datetime.now(timezone.utc).date().isoformat()
    updated = apply_gate_row(path.read_text(encoding="utf-8"), "G7", result, date, note)
    path.write_text(updated, encoding="utf-8")
    return path
