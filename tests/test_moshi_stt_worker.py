"""STT worker process protocol (launcher-side, off by default behind HIVE_STT_WORKER=1).

These tests run the worker loop on a thread with a fake STT, so no model or GPU is needed.
They cover the protocol the channel depends on: ordered words, VAD relay, shutdown without
waiting, error isolation, and the channel factory swap. They do not cover the real model build
(`worker_entry`) or a live talk. That needs a rebuilt portable bundle and a live call.
"""

from __future__ import annotations

import asyncio
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest
pytest.importorskip("numpy", reason="optional test dependency: numpy")
pytest.importorskip("psutil", reason="optional test dependency: psutil")

import numpy as np
import psutil

from hive_planner.voice_moshi_stt_worker import (
    SttWorkerClient,
    WorkerHandle,
    install_stt_worker,
    run_worker_loop,
    stt_cpu_enabled,
    stt_device_override,
    stt_int8_enabled,
    stt_no_graph_enabled,
    stt_worker_enabled,
    wrap_stt_get_moshi,
)


class FakeSTT:
    """Mirrors the parts of LocalSpeechToText the worker drives: start_up, send_audio, shutdown, iteration."""

    def __init__(self, vad_callback=None):
        self._vad = vad_callback
        self._out: asyncio.Queue | None = None
        self.frames = 0

    async def start_up(self):
        self._out = asyncio.Queue()
        self.frames = 0

    async def send_audio(self, audio):
        self.frames += 1
        if len(audio) == 2:
            raise RuntimeError("bad frame")
        if self._vad is not None:
            self._vad(0.5)
        self._out.put_nowait(f"w{self.frames}")

    async def shutdown(self):
        self._out.put_nowait(None)

    async def __aiter__(self):
        while True:
            msg = await self._out.get()
            if msg is None:
                break
            yield msg


_STARTED: list[WorkerHandle] = []


@pytest.fixture(autouse=True)
def _quit_workers():
    """The worker loop only returns on a quit command. Send one per started worker after each test."""
    yield
    while _STARTED:
        handle = _STARTED.pop()
        handle.in_q.put(("quit", None))


def _start_worker(make_stt=FakeSTT) -> WorkerHandle:
    in_q: queue.Queue = queue.Queue()
    out_q: queue.Queue = queue.Queue()
    thread = threading.Thread(
        target=lambda: asyncio.run(run_worker_loop(in_q, out_q, make_stt)),
        name="fake-stt-worker",
        daemon=True,
    )
    thread.start()
    handle = WorkerHandle(in_q, out_q)
    _STARTED.append(handle)
    assert handle.wait_ready(5.0), "fake worker never reported ready"
    return handle


def _frame(size: int = 8) -> np.ndarray:
    return np.zeros(size, dtype=np.float32)


def test_flag_is_off_unless_exactly_one():
    assert stt_worker_enabled({}) is False
    assert stt_worker_enabled({"HIVE_STT_WORKER": "0"}) is False
    assert stt_worker_enabled({"HIVE_STT_WORKER": "yes"}) is False
    assert stt_worker_enabled({"HIVE_STT_WORKER": " 1 "}) is True


def test_words_and_vad_come_back_in_order():
    handle = _start_worker()
    vads: list[float] = []

    async def scenario():
        client = SttWorkerClient(handle=handle, vad_callback=vads.append)
        await client.start_up()
        for _ in range(3):
            await client.send_audio(_frame())
        words = []
        async for msg in client:
            words.append(msg)
            if len(words) == 3:
                break
        await client.shutdown()
        return client, words

    client, words = asyncio.run(scenario())
    assert words == ["w1", "w2", "w3"]
    assert vads == [0.5, 0.5, 0.5]
    assert client.sent_samples == 24


def test_shutdown_returns_at_once_and_ends_iteration():
    handle = _start_worker()

    async def scenario():
        client = SttWorkerClient(handle=handle)
        await client.start_up()
        await client.send_audio(_frame())
        await asyncio.wait_for(client.shutdown(), timeout=1.0)  # must not wait for the consumer
        assert client.shutdown_complete.is_set()
        seen = []
        async for msg in client:
            seen.append(msg)
        return seen

    seen = asyncio.run(scenario())
    assert seen in ([], ["w1"])  # the word may or may not land before the end marker


def test_send_audio_rejects_wrong_shape_and_dtype():
    handle = _start_worker()

    async def scenario():
        client = SttWorkerClient(handle=handle)
        with pytest.raises(ValueError):
            await client.send_audio(np.zeros((2, 4), dtype=np.float32))
        with pytest.raises(ValueError):
            await client.send_audio(np.zeros(4, dtype=np.float64))

    asyncio.run(scenario())


def test_worker_error_is_logged_and_next_frame_still_works(caplog):
    handle = _start_worker()
    caplog.set_level(logging.ERROR, logger="hive_planner.voice_moshi_stt_worker")

    async def scenario():
        client = SttWorkerClient(handle=handle)
        await client.start_up()
        await client.send_audio(_frame(2))  # FakeSTT raises on this frame
        await client.send_audio(_frame(8))
        words = []
        async for msg in client:
            words.append(msg)
            if len(words) == 1:
                break
        await client.shutdown()
        return words

    words = asyncio.run(scenario())
    assert words == ["w2"]  # frame count still advanced past the failed frame
    assert any("bad frame" in rec.getMessage() for rec in caplog.records)


def test_install_replaces_channel_factory_with_worker_proxy():
    handle = _start_worker()
    channel_module = types.SimpleNamespace(LocalSpeechToText=object)

    install_stt_worker(channel_module, handle)

    stt = channel_module.LocalSpeechToText(mimi=None, vad_callback=None)
    assert isinstance(stt, SttWorkerClient)
    assert channel_module._hive_stt_worker is handle


def test_int8_flag_is_off_unless_exactly_one():
    assert stt_int8_enabled({}) is False
    assert stt_int8_enabled({"HIVE_STT_INT8": "0"}) is False
    assert stt_int8_enabled({"HIVE_STT_INT8": "true"}) is False
    assert stt_int8_enabled({"HIVE_STT_INT8": "1"}) is True


def test_no_graph_flag_is_off_unless_exactly_one():
    assert stt_no_graph_enabled({}) is False
    assert stt_no_graph_enabled({"HIVE_STT_NO_GRAPH": "0"}) is False
    assert stt_no_graph_enabled({"HIVE_STT_NO_GRAPH": "true"}) is False
    assert stt_no_graph_enabled({"HIVE_STT_NO_GRAPH": "1"}) is True


def test_stt_cpu_flag_is_exact_cpu_only():
    assert stt_cpu_enabled({}) is False
    assert stt_cpu_enabled({"HIVE_STT_DEVICE": "cuda:0"}) is False
    assert stt_cpu_enabled({"HIVE_STT_DEVICE": "cpu"}) is True
    assert stt_cpu_enabled({"HIVE_STT_DEVICE": " CPU "}) is True


def test_stt_device_override_accepts_cpu_and_cuda_index_only():
    assert stt_device_override({}) is None
    assert stt_device_override({"HIVE_STT_DEVICE": "cpu"}) == "cpu"
    assert stt_device_override({"HIVE_STT_DEVICE": "cuda:1"}) == "cuda:1"
    assert stt_device_override({"HIVE_STT_DEVICE": " CUDA:0 "}) == "cuda:0"
    assert stt_device_override({"HIVE_STT_DEVICE": "cuda"}) is None
    assert stt_device_override({"HIVE_STT_DEVICE": "cuda:x"}) is None
    assert stt_device_override({"HIVE_STT_DEVICE": "mps"}) is None


def test_wrap_passes_through_when_int8_off():
    calls = []

    def orig(self, *a, **k):
        calls.append(k)
        return "lm"

    assert wrap_stt_get_moshi(orig, int8=False)(None, dtype="bf16") == "lm"
    assert calls == [{"dtype": "bf16"}]


def test_wrap_loads_fp16_and_quantizes_when_int8_on():
    seen = {}

    def orig(self, *a, **k):
        seen["dtype_arg"] = k.get("dtype")
        return types.SimpleNamespace(name="lm")

    quantized = []
    get = wrap_stt_get_moshi(orig, int8=True, quantize=quantized.append)
    lm = get(None, dtype="bf16", device="cuda:0")
    assert lm.name == "lm"
    assert quantized == [lm]
    # The fp16 override is applied via torch.float16 when torch is importable.
    import torch

    assert seen["dtype_arg"] is torch.float16


# --- R42: the STT worker exits with its parent (2026-11-20) ---------------------------------


def test_parent_watchdog_calls_orphan_once_when_parent_gone():
    from hive_planner.voice_moshi_stt_worker import start_parent_watchdog

    states = iter([True, True, False])
    calls: list[int] = []
    thread = start_parent_watchdog(lambda: next(states, False), lambda: calls.append(1), interval_s=0.001)
    thread.join(2.0)
    assert not thread.is_alive()
    assert calls == [1]


def test_parent_watchdog_does_not_fire_while_parent_alive():
    from hive_planner.voice_moshi_stt_worker import start_parent_watchdog

    alive = threading.Event()
    alive.set()
    calls: list[int] = []
    thread = start_parent_watchdog(alive.is_set, lambda: calls.append(1), interval_s=0.001)
    time.sleep(0.05)
    assert thread.is_alive()
    assert calls == []
    alive.clear()
    thread.join(2.0)
    assert calls == [1]


def test_worker_child_exits_when_its_parent_is_killed(tmp_path):
    """Integration: kill a real spawn parent hard (as the q8 server is stopped on Windows); its guarded child must exit."""
    helper = Path(__file__).with_name("_orphan_guard_helper.py")
    ready = tmp_path / "guard-ready.txt"
    env = {**os.environ, "GUARD_READY_FILE": str(ready)}
    parent = subprocess.Popen(
        [sys.executable, str(helper)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env=env,
    )
    try:
        child_pid = int(parent.stdout.readline().strip())
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline and not ready.exists():
            time.sleep(0.1)
        assert ready.exists(), "guard was never installed in the child (import failed?)"
        assert psutil.pid_exists(child_pid)
        parent.kill()
        parent.wait(timeout=10)
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline and psutil.pid_exists(child_pid):
            time.sleep(0.2)
        assert not psutil.pid_exists(child_pid), "guarded child outlived its killed parent"
    finally:
        if parent.poll() is None:
            parent.kill()
