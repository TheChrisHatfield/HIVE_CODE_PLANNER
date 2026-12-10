"""R41 generation caps for the Moshi-RAG chat LLM (Qwen). No moshi-rag-src edit.

Applied by `scripts/moshi_q8_server.py` and `scripts/personaplex_server.py` before the speech child starts:

1. Token cap 96. q8: `--max-reference-tokens` on `moshi.server.main()` argv. PersonaPlex NVIDIA argv
   cannot take that flag, so `install_reference_max_tokens` wraps `RAGManager.__init__`. Warmup stays
   `max_new_tokens=5` on `LLMClient.generate`.
2. Temperature: upstream `LLMClient.__init__` sets `self.temperature = 1.0` on each instance, so a
   class attribute is shadowed. `install_llm_temperature` wraps `__init__` so every client built
   later (the default and `_llm_by_id` clients) gets temperature 0. Do not also pass `temperature=`
   through kwargs; `chat.completions.create` already receives `self.temperature`.
3. Empty-turn seed: when `generate_reference_text` skips the LLM (`num_turns==0`), still pass a
   short spoken English line to the encoder. Not an R40 retrieval block. Does not call llama.cpp.

Upstream summarization is off by construction in Hive (the server does not pass `summarization=True`),
so the summarization second call and its missing `rag_timeout` are not reached.
"""

from __future__ import annotations

import inspect
import time
from collections.abc import Callable, Sequence
from typing import Any

REFERENCE_MAX_TOKENS = 96
REFERENCE_TEMPERATURE = 0.0
# Encoder reference when Moshi-RAG skips the LLM (no user turns yet). Spoken content, not instructions.
GREETING_SEED = "Hello. How can I help you today?"


def install_llm_temperature(llm_cls: type, temperature: float = REFERENCE_TEMPERATURE) -> None:
    """Wrap `llm_cls.__init__` so each new instance has `temperature` set after upstream init.

    Idempotent per class: a second call is refused so one class is never wrapped twice.
    """
    if getattr(llm_cls, "_hive_temperature_wrapped", False):
        raise RuntimeError("LLMClient temperature wrap already installed")
    orig_init: Callable[..., None] = llm_cls.__init__

    def __init__(self: Any, *args: Any, **kwargs: Any) -> None:
        orig_init(self, *args, **kwargs)
        self.temperature = temperature

    llm_cls.__init__ = __init__
    llm_cls._hive_temperature_wrapped = True


def install_reference_max_tokens(rag_cls: type, max_tokens: int = REFERENCE_MAX_TOKENS) -> None:
    """Force `RAGManager.max_tokens` to the R41 cap. PersonaPlex has no `--max-reference-tokens`.

    Idempotent per class: a second call is refused. Does not wrap `LLMClient.generate`, so warmup
    (`max_new_tokens=5`) is unchanged.
    """
    if max_tokens < 1 or max_tokens > REFERENCE_MAX_TOKENS:
        raise ValueError(f"max_tokens must be 1..{REFERENCE_MAX_TOKENS}")
    if getattr(rag_cls, "_hive_max_tokens_wrapped", False):
        raise RuntimeError("RAGManager max_tokens wrap already installed")
    orig_init: Callable[..., None] = rag_cls.__init__
    cap = int(max_tokens)

    def __init__(self: Any, *args: Any, **kwargs: Any) -> None:
        kwargs = dict(kwargs)
        if len(args) >= 3:
            args = args[:2] + (cap,) + args[3:]
            kwargs.pop("max_tokens", None)
        else:
            kwargs["max_tokens"] = cap
        orig_init(self, *args, **kwargs)

    rag_cls.__init__ = __init__
    rag_cls._hive_max_tokens_wrapped = True


def install_empty_turn_seed(gen_cls: type, seed: str = GREETING_SEED) -> None:
    """When upstream skips the LLM (num_turns==0), still pass a short English seed to the encoder.

    Idempotent per class. Does not call llama.cpp. Does not change R40 3/8/4000.
    """
    if getattr(gen_cls, "_hive_seed_wrapped", False):
        raise RuntimeError("empty-turn seed wrap already installed")
    orig: Callable[..., Any] = gen_cls.generate_reference_text
    text = str(seed).strip()
    if not text:
        raise ValueError("greeting seed must be non-empty")

    async def generate_reference_text(self: Any, *args: Any, **kwargs: Any) -> Any:
        result = orig(self, *args, **kwargs)
        if inspect.isawaitable(result):
            result = await result
        if not isinstance(result, tuple) or len(result) != 4:
            return result
        ctx, ref, nturns, label = result
        try:
            turns = int(nturns or 0)
        except (TypeError, ValueError):
            return result
        if turns == 0 and not str(ref or "").strip():
            return ctx, text, nturns, "hive_greeting_seed"
        return ctx, ref, nturns, label

    gen_cls.generate_reference_text = generate_reference_text
    gen_cls._hive_seed_wrapped = True


RETRIEVAL_ENV = "HIVE_RETRIEVAL_ENABLED"


def install_retrieval_off(gen_cls: type) -> None:
    """Make reference generation a no-op: no LLM call, no reference text, no greeting seed.

    Install this LAST (after install_empty_turn_seed) so it also blocks the seed. Returns the same
    shape as upstream's own skipped path (context, "", 0, ""), so history is never appended.
    Idempotent per class. Only the launcher calls this, and only when `HIVE_RETRIEVAL_ENABLED=0`.
    """
    if getattr(gen_cls, "_hive_retrieval_off_wrapped", False):
        raise RuntimeError("retrieval-off wrap already installed")

    async def generate_reference_text(self: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: ARG001
        context = args[0] if args else kwargs.get("context", "")
        return context, "", 0, ""

    gen_cls.generate_reference_text = generate_reference_text
    gen_cls._hive_retrieval_off_wrapped = True


def install_duplex_text_speaker(
    turn_manager_cls: type,
    speaker_from_piece: Callable[[str], str | None],
) -> None:
    """PersonaPlex live loop: speaker from `user:` / `moshi:` pieces only (PP8).

    `scripts/personaplex_server.py` installs this so a forced `speaker=\"model\"` cannot
    relabel unprefixed continuation tokens and block Rule B. Not used by the q8 launcher.
    """
    if getattr(turn_manager_cls, "_hive_duplex_speaker_wrapped", False):
        raise RuntimeError("TurnManager duplex-speaker wrap already installed")
    orig_feed: Callable[..., bool] = turn_manager_cls.feed_token

    def feed_token(self: Any, token_id: int, piece: str, speaker: str | None = None) -> bool:
        del speaker
        return orig_feed(self, token_id, piece, speaker=speaker_from_piece(piece))

    turn_manager_cls.feed_token = feed_token
    turn_manager_cls._hive_duplex_speaker_wrapped = True


STEP_COUNT_LOG_EVERY_S = 5.0


def install_step_counter(
    gen_cls: type,
    *,
    log_every_s: float = STEP_COUNT_LOG_EVERY_S,
    emit: Callable[[str], Any] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Count every `step()` call on the LM generator and log a rolling rate line.

    Line shape: `q8 step count=N window_s=S rate=R/s` (parsed by voice_audio_inspect).
    Read-only observation: the wrapped return value is passed through unchanged.
    Idempotent per class.
    """
    if getattr(gen_cls, "_hive_step_counter_wrapped", False):
        raise RuntimeError("step counter already installed")
    if log_every_s <= 0:
        raise ValueError("log_every_s must be positive")
    orig: Callable[..., Any] = gen_cls.step
    out: Callable[[str], Any] = emit if emit is not None else (lambda line: print(line, flush=True))
    state = {"count": 0, "window_start": clock(), "window_count": 0}

    def step(self: Any, *args: Any, **kwargs: Any) -> Any:
        result = orig(self, *args, **kwargs)
        state["count"] += 1
        state["window_count"] += 1
        now = clock()
        window_s = now - state["window_start"]
        if window_s >= log_every_s:
            rate = state["window_count"] / window_s
            out(f"q8 step count={state['count']} window_s={window_s:.2f} rate={rate:.2f}/s")
            state["window_start"] = now
            state["window_count"] = 0
        return result

    gen_cls.step = step
    gen_cls._hive_step_counter_wrapped = True


def install_sphn_stream_read_compat(sphn_mod: Any) -> bool:
    """Add sphn 0.1 `read_pcm` / `read_bytes` when the installed sphn is 0.2+ (kaudio API).

    sphn 0.2 `OpusStreamReader.append_bytes` returns PCM and has no `read_pcm`.
    `OpusStreamWriter.append_pcm` returns Ogg/Opus bytes and has no `read_bytes`.
    NVIDIA / PersonaPlex `server.py` still calls the 0.1 names. Handshake succeeds, then
    opus_loop/send_loop raise AttributeError and the websocket closes.

    No-op when `read_pcm` and `read_bytes` already exist. Idempotent per class.
    """
    reader_cls = sphn_mod.OpusStreamReader
    writer_cls = sphn_mod.OpusStreamWriter
    if getattr(reader_cls, "_hive_sphn01_compat", False) and getattr(writer_cls, "_hive_sphn01_compat", False):
        return False
    need_reader = not hasattr(reader_cls, "read_pcm")
    need_writer = not hasattr(writer_cls, "read_bytes")
    if not need_reader and not need_writer:
        reader_cls._hive_sphn01_compat = True
        writer_cls._hive_sphn01_compat = True
        return False

    import numpy as np  # noqa: PLC0415 - only when sphn 0.2 is on the child

    pcm_buf: dict[int, Any] = {}
    byte_buf: dict[int, bytes] = {}

    if need_reader:
        orig_append = reader_cls.append_bytes

        def append_bytes(self: Any, data: Any, *args: Any, **kwargs: Any) -> Any:
            result = orig_append(self, data, *args, **kwargs)
            arr = np.asarray(result, dtype=np.float32).reshape(-1)
            key = id(self)
            prev = pcm_buf.get(key)
            pcm_buf[key] = arr if prev is None or prev.size == 0 else np.concatenate((prev, arr))
            return result

        def read_pcm(self: Any) -> Any:
            key = id(self)
            buf = pcm_buf.pop(key, None)
            if buf is None or getattr(buf, "size", 0) == 0:
                return np.zeros(0, dtype=np.float32)
            return buf

        reader_cls.append_bytes = append_bytes
        reader_cls.read_pcm = read_pcm

    if need_writer:
        orig_pcm = writer_cls.append_pcm

        def append_pcm(self: Any, pcm: Any, *args: Any, **kwargs: Any) -> Any:
            result = orig_pcm(self, pcm, *args, **kwargs)
            chunk = bytes(result) if result is not None else b""
            key = id(self)
            byte_buf[key] = byte_buf.get(key, b"") + chunk
            return result

        def read_bytes(self: Any) -> bytes:
            key = id(self)
            data = byte_buf.pop(key, b"")
            return data

        writer_cls.append_pcm = append_pcm
        writer_cls.read_bytes = read_bytes

    reader_cls._hive_sphn01_compat = True
    writer_cls._hive_sphn01_compat = True
    return True


def install_sphn_stream_return_compat(sphn_mod: Any) -> bool:
    """Make sphn 0.1 `append_*` return PCM/Opus like sphn 0.2 (Hive GUI client).

    `MoshiConversation.feed_mic` / `handle_frame` use the 0.2 return values. Native 0.1
    `append_pcm` is None (no mic sent) and `append_bytes` is None (`asarray(None)` on playback).
    Skip when `install_sphn_stream_read_compat` already ran (append already returns 0.2 values)
    or when `read_pcm` / `read_bytes` are missing (native 0.2). Do not install this on the
    PersonaPlex child: that loop still calls `read_pcm` / `read_bytes` after `append_*`.
    Idempotent per class.
    """
    reader_cls = sphn_mod.OpusStreamReader
    writer_cls = sphn_mod.OpusStreamWriter
    if getattr(reader_cls, "_hive_sphn02_return_compat", False) and getattr(
        writer_cls, "_hive_sphn02_return_compat", False
    ):
        return False
    if getattr(reader_cls, "_hive_sphn01_compat", False):
        reader_cls._hive_sphn02_return_compat = True
        writer_cls._hive_sphn02_return_compat = True
        return False
    if not hasattr(reader_cls, "read_pcm") or not hasattr(writer_cls, "read_bytes"):
        return False

    orig_bytes = reader_cls.append_bytes
    orig_pcm = writer_cls.append_pcm

    def append_bytes(self: Any, data: Any, *args: Any, **kwargs: Any) -> Any:
        orig_bytes(self, data, *args, **kwargs)
        return self.read_pcm()

    def append_pcm(self: Any, pcm: Any, *args: Any, **kwargs: Any) -> Any:
        orig_pcm(self, pcm, *args, **kwargs)
        return self.read_bytes()

    reader_cls.append_bytes = append_bytes
    writer_cls.append_pcm = append_pcm
    reader_cls._hive_sphn02_return_compat = True
    writer_cls._hive_sphn02_return_compat = True
    return True


def install_recv_counter(
    reader_cls: type,
    *,
    log_every_s: float = STEP_COUNT_LOG_EVERY_S,
    emit: Callable[[str], Any] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Count every audio message the server feeds to the Opus reader.

    One `append_bytes` call is one client audio frame received. Line shape:
    `q8 recv count=N window_s=S rate=R/s pcm_samples=P` (P = decoded PCM samples in the window).
    Read-only observation: the wrapped return value is passed through unchanged.
    Idempotent per class.
    """
    if getattr(reader_cls, "_hive_recv_counter_wrapped", False):
        raise RuntimeError("recv counter already installed")
    if log_every_s <= 0:
        raise ValueError("log_every_s must be positive")
    orig: Callable[..., Any] = reader_cls.append_bytes
    out: Callable[[str], Any] = emit if emit is not None else (lambda line: print(line, flush=True))
    state = {"count": 0, "window_start": clock(), "window_count": 0, "window_pcm": 0}

    def append_bytes(self: Any, *args: Any, **kwargs: Any) -> Any:
        result = orig(self, *args, **kwargs)
        state["count"] += 1
        state["window_count"] += 1
        shape = getattr(result, "shape", None)
        if shape:
            state["window_pcm"] += int(shape[-1])
        now = clock()
        window_s = now - state["window_start"]
        if window_s >= log_every_s:
            rate = state["window_count"] / window_s
            out(
                f"q8 recv count={state['count']} window_s={window_s:.2f} "
                f"rate={rate:.2f}/s pcm_samples={state['window_pcm']}"
            )
            state["window_start"] = now
            state["window_count"] = 0
            state["window_pcm"] = 0
        return result

    reader_cls.append_bytes = append_bytes
    reader_cls._hive_recv_counter_wrapped = True


STT_TIMER_LOG_EVERY_S = 5.0


def install_stt_timer(
    stt_cls: type,
    *,
    log_every_s: float = STT_TIMER_LOG_EVERY_S,
    emit: Callable[[str], Any] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Time each `send_audio` call on the local STT and log a rolling line (log-only, no behavior change).

    `send_audio` runs Mimi encode plus the STT LM step synchronously on the asyncio loop, so its
    wall time is the per-frame cost the receive loop pays before it queues the frame for the batched
    step. Line shape: `q8 stt frames=N window_s=S mean_ms=M max_ms=X` (parsed by voice_audio_inspect).
    The wrapped coroutine result is passed through unchanged. Idempotent per class.
    """
    if getattr(stt_cls, "_hive_stt_timer_wrapped", False):
        raise RuntimeError("stt timer already installed")
    if log_every_s <= 0:
        raise ValueError("log_every_s must be positive")
    orig: Callable[..., Any] = stt_cls.send_audio
    out: Callable[[str], Any] = emit if emit is not None else (lambda line: print(line, flush=True))

    def _new_window(now: float) -> dict[str, float]:
        return {"window_start": now, "frames": 0, "sum_s": 0.0, "max_s": 0.0}

    state: dict[str, Any] = _new_window(clock())

    async def send_audio(self: Any, *args: Any, **kwargs: Any) -> Any:
        start = clock()
        result = await orig(self, *args, **kwargs)
        elapsed = clock() - start
        state["frames"] += 1
        state["sum_s"] += elapsed
        state["max_s"] = max(state["max_s"], elapsed)
        now = clock()
        window_s = now - state["window_start"]
        if window_s >= log_every_s and state["frames"]:
            mean_ms = 1000.0 * state["sum_s"] / state["frames"]
            out(
                f"q8 stt frames={state['frames']} window_s={window_s:.2f} "
                f"mean_ms={mean_ms:.2f} max_ms={1000.0 * state['max_s']:.2f}"
            )
            state.update(_new_window(now))
        return result

    stt_cls.send_audio = send_audio
    stt_cls._hive_stt_timer_wrapped = True


LOOP_PROBE_LOG_EVERY_S = 5.0


def install_loop_probe(
    state_cls: type,
    *,
    log_every_s: float = LOOP_PROBE_LOG_EVERY_S,
    emit: Callable[[str], Any] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Wrap `ServerState.run_one_step` (one pass of the batched step loop) and log a rolling line.

    Read-only: the wrapped return value is passed through unchanged. Each pass records whether a
    step ran (`ran`) or the loop idled, the wall time of the pass, the gap since the previous pass
    (sleep and yield time), and the summed input-queue depth across occupied slots before the pass.

    Line shape: `q8 loop passes=P ran=R idle=I step_ms_mean=M gap_ms_mean=G depth_max=D depth_mean=E`.
    Idempotent per class.
    """
    if getattr(state_cls, "_hive_loop_probe_wrapped", False):
        raise RuntimeError("loop probe already installed")
    if log_every_s <= 0:
        raise ValueError("log_every_s must be positive")
    orig: Callable[..., Any] = state_cls.run_one_step
    out: Callable[[str], Any] = emit if emit is not None else (lambda line: print(line, flush=True))

    def _new_window(now: float) -> dict[str, float]:
        return {
            "window_start": now,
            "passes": 0,
            "ran": 0,
            "step_s": 0.0,
            "gap_s": 0.0,
            "gap_n": 0,
            "depth_max": 0,
            "depth_sum": 0,
        }

    state: dict[str, Any] = _new_window(clock())
    state["last_end"] = None

    def _queue_depth(self: Any) -> int:
        total = 0
        for occupant in getattr(self, "slots", []) or []:
            if occupant is None:
                continue
            q = getattr(occupant, "input_queue", None)
            if q is not None and hasattr(q, "qsize"):
                total += int(q.qsize())
        return total

    async def run_one_step(self: Any, *args: Any, **kwargs: Any) -> Any:
        start = clock()
        if state["last_end"] is not None:
            state["gap_s"] += start - state["last_end"]
            state["gap_n"] += 1
        depth = _queue_depth(self)
        result = await orig(self, *args, **kwargs)
        end = clock()
        state["last_end"] = end
        state["passes"] += 1
        state["depth_sum"] += depth
        state["depth_max"] = max(state["depth_max"], depth)
        if result:
            state["ran"] += 1
            state["step_s"] += end - start
        window_s = end - state["window_start"]
        if window_s >= log_every_s:
            passes = int(state["passes"])
            ran = int(state["ran"])
            step_ms = 1000.0 * state["step_s"] / ran if ran else 0.0
            gap_ms = 1000.0 * state["gap_s"] / state["gap_n"] if state["gap_n"] else 0.0
            depth_mean = state["depth_sum"] / passes if passes else 0.0
            out(
                f"q8 loop passes={passes} ran={ran} idle={passes - ran} "
                f"step_ms_mean={step_ms:.1f} gap_ms_mean={gap_ms:.1f} "
                f"depth_max={int(state['depth_max'])} depth_mean={depth_mean:.2f}"
            )
            last_end = state["last_end"]
            state.clear()
            state.update(_new_window(end))
            state["last_end"] = last_end
        return result

    state_cls.run_one_step = run_one_step
    state_cls._hive_loop_probe_wrapped = True


def moshi_server_argv(
    *,
    host: str,
    port: int,
    device: str,
    config: str,
    q8: str,
    mimi: str,
    tokenizer: str,
    max_reference_tokens: int = REFERENCE_MAX_TOKENS,
) -> list[str]:
    """argv for `moshi.server.main()`, with the R41 reference token cap always present."""
    if max_reference_tokens < 1 or max_reference_tokens > REFERENCE_MAX_TOKENS:
        raise ValueError(f"max_reference_tokens must be 1..{REFERENCE_MAX_TOKENS}")
    return [
        "moshi.server",
        "--host", host,
        "--port", str(port),
        "--device", device,
        "--config", config,
        "--moshi-weight", q8,
        "--mimi-weight", mimi,
        "--tokenizer", tokenizer,
        "--batch-size", "1",
        "--log-level", "INFO",
        "--max-reference-tokens", str(max_reference_tokens),
    ]


def argv_has_reference_cap(argv: Sequence[str], expected: int = REFERENCE_MAX_TOKENS) -> bool:
    """True when `--max-reference-tokens` appears once with the expected value."""
    values = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "--max-reference-tokens"]
    return values == [str(expected)]
