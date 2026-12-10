"""q8 per-step counter: wrapper emits rate lines; inspect reads them from the child log."""

from __future__ import annotations

import pytest

from hive_planner.voice_audio_inspect import moshi_step_summary, parse_q8_step_counters
from hive_planner.voice_moshi_generation import install_step_counter


class _FakeLMGen:
    def step(self, tokens):  # noqa: ANN001 - mirrors moshi LMGen.step(input_tokens)
        return ("out", tokens)


def test_step_counter_passes_return_through_and_logs_rate() -> None:
    now = {"t": 0.0}
    lines: list[str] = []
    install_step_counter(_FakeLMGen, log_every_s=2.0, emit=lines.append, clock=lambda: now["t"])
    gen = _FakeLMGen()

    assert gen.step(1) == ("out", 1)  # pass-through, no logging yet
    now["t"] = 1.0
    gen.step(2)
    assert lines == []
    now["t"] = 2.0
    gen.step(3)  # window closes: 3 steps over 2 s

    assert lines == ["q8 step count=3 window_s=2.00 rate=1.50/s"]


def test_step_counter_is_idempotent_per_class() -> None:
    class _Once:
        def step(self, tokens):  # noqa: ANN001
            return tokens

    install_step_counter(_Once, emit=lambda _line: None)
    with pytest.raises(RuntimeError):
        install_step_counter(_Once, emit=lambda _line: None)


def test_step_counter_rejects_non_positive_interval() -> None:
    class _Bad:
        def step(self, tokens):  # noqa: ANN001
            return tokens

    with pytest.raises(ValueError):
        install_step_counter(_Bad, log_every_s=0)


def test_parse_q8_step_counters_reads_all_lines() -> None:
    text = (
        "noise\n"
        "q8 step count=10 window_s=5.00 rate=2.00/s\n"
        "q8 step count=25 window_s=5.01 rate=2.99/s\n"
    )
    rows = parse_q8_step_counters(text)
    assert [r["count"] for r in rows] == [10, 25]
    assert rows[-1]["rate"] == pytest.approx(2.99)


def test_moshi_step_summary_exposes_latest_q8_rate(tmp_path) -> None:
    log = tmp_path / "moshi-server.log"
    log.write_text(
        "warming up the model\n"
        "q8 step count=10 window_s=5.00 rate=2.00/s\n"
        "q8 step count=25 window_s=5.01 rate=2.99/s\n",
        encoding="utf-8",
    )
    row = moshi_step_summary(log)
    assert row["present"] is True
    assert row["q8_step_count"] == 25
    assert row["q8_step_rate_per_s"] == pytest.approx(2.99)
    assert row["q8_step_window_s"] == pytest.approx(5.01)

# --- per-frame receive counter (install_recv_counter) ---

from hive_planner.voice_moshi_generation import install_recv_counter  # noqa: E402


def test_sphn_02_compat_adds_read_pcm_and_read_bytes() -> None:
    import numpy as np
    from hive_planner.voice_moshi_generation import install_sphn_stream_read_compat
    from types import SimpleNamespace

    class Reader:
        def append_bytes(self, data):  # noqa: ANN001 - sphn 0.2 returns PCM
            return np.ones(4, dtype=np.float32) if data else np.zeros(0, dtype=np.float32)

    class Writer:
        def append_pcm(self, pcm):  # noqa: ANN001 - sphn 0.2 returns opus bytes
            return b"OPUS"

    mod = SimpleNamespace(OpusStreamReader=Reader, OpusStreamWriter=Writer)
    assert install_sphn_stream_read_compat(mod) is True
    r, w = Reader(), Writer()
    r.append_bytes(b"x")
    pcm = r.read_pcm()
    assert list(pcm) == [1.0, 1.0, 1.0, 1.0]
    assert r.read_pcm().size == 0
    w.append_pcm(np.zeros(8, dtype=np.float32))
    assert w.read_bytes() == b"OPUS"
    assert w.read_bytes() == b""
    assert install_sphn_stream_read_compat(mod) is False


def test_sphn_01_return_compat_makes_append_return_like_02() -> None:
    import numpy as np
    from hive_planner.voice_moshi_generation import install_sphn_stream_return_compat
    from types import SimpleNamespace

    class Reader:
        def __init__(self) -> None:
            self._pcm = None

        def append_bytes(self, data):  # noqa: ANN001 - sphn 0.1 returns None
            self._pcm = np.ones(3, dtype=np.float32) if data else np.zeros(0, dtype=np.float32)
            return None

        def read_pcm(self):
            buf, self._pcm = self._pcm, np.zeros(0, dtype=np.float32)
            return buf if buf is not None else np.zeros(0, dtype=np.float32)

    class Writer:
        def __init__(self) -> None:
            self._b = b""

        def append_pcm(self, pcm):  # noqa: ANN001 - sphn 0.1 returns None
            self._b = b"OPUS"
            return None

        def read_bytes(self):
            data, self._b = self._b, b""
            return data

    mod = SimpleNamespace(OpusStreamReader=Reader, OpusStreamWriter=Writer)
    assert install_sphn_stream_return_compat(mod) is True
    r, w = Reader(), Writer()
    assert list(r.append_bytes(b"x")) == [1.0, 1.0, 1.0]
    assert w.append_pcm(np.zeros(8, dtype=np.float32)) == b"OPUS"
    assert install_sphn_stream_return_compat(mod) is False


def test_sphn_02_read_compat_skips_return_compat() -> None:
    import numpy as np
    from hive_planner.voice_moshi_generation import (
        install_sphn_stream_read_compat,
        install_sphn_stream_return_compat,
    )
    from types import SimpleNamespace

    class Reader:
        def append_bytes(self, data):  # noqa: ANN001
            return np.ones(2, dtype=np.float32)

    class Writer:
        def append_pcm(self, pcm):  # noqa: ANN001
            return b"X"

    mod = SimpleNamespace(OpusStreamReader=Reader, OpusStreamWriter=Writer)
    assert install_sphn_stream_read_compat(mod) is True
    assert install_sphn_stream_return_compat(mod) is False
    r = Reader()
    r.append_bytes(b"x")
    assert list(r.read_pcm()) == [1.0, 1.0]


def test_opus_packet_bytes_drops_none() -> None:
    from hive_planner.voice_moshi import _opus_packet_bytes

    assert _opus_packet_bytes(None) == b""
    assert _opus_packet_bytes(b"ab") == b"ab"


class _FakeReader:
    def append_bytes(self, payload):  # noqa: ANN001 - mirrors sphn OpusStreamReader.append_bytes
        import numpy as np  # noqa: PLC0415 - sphn returns a numpy array

        return np.zeros(1920, dtype=np.float32) if payload else np.zeros(0, dtype=np.float32)


def test_recv_counter_passes_return_through_and_logs_rate() -> None:
    now = {"t": 0.0}
    lines: list[str] = []
    install_recv_counter(_FakeReader, log_every_s=2.0, emit=lines.append, clock=lambda: now["t"])
    reader = _FakeReader()

    assert len(reader.append_bytes(b"a")) == 1920  # pass-through, no logging yet
    now["t"] = 1.0
    reader.append_bytes(b"b")
    assert lines == []
    now["t"] = 2.0
    assert len(reader.append_bytes(b"c")) == 1920  # window closes: 3 frames over 2 s

    assert lines == ["q8 recv count=3 window_s=2.00 rate=1.50/s pcm_samples=5760"]


def test_recv_counter_is_idempotent_per_class() -> None:
    class _Once:
        def append_bytes(self, payload):  # noqa: ANN001
            return payload

    install_recv_counter(_Once, emit=lambda _line: None)
    with pytest.raises(RuntimeError):
        install_recv_counter(_Once, emit=lambda _line: None)


def test_recv_counter_rejects_non_positive_interval() -> None:
    class _Bad:
        def append_bytes(self, payload):  # noqa: ANN001
            return payload

    with pytest.raises(ValueError):
        install_recv_counter(_Bad, log_every_s=0)
