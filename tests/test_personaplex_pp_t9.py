"""PP-T9: skip live other_mimi codec; SC-PP11 / PP-E1 fail closed without live Hz."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest

_MOSHI_SERVER = (
    Path(__file__).resolve().parents[1]
    / "code-improvements"
    / "personaplex-migrate"
    / "moshi"
    / "moshi"
    / "server.py"
)
_JUDGE = Path(__file__).resolve().parents[1] / "scripts" / "personaplex_sc_pp11_judge.py"


def _opus_loop_fn(tree: ast.AST) -> ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "opus_loop":
            return node
    raise AssertionError("opus_loop missing")


def _warmup_fn(tree: ast.AST) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "warmup":
            return node
    raise AssertionError("warmup missing")


def _calls_other_mimi(fn: ast.AST) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Attribute) and node.attr in {"encode", "decode"}:
            val = node.value
            if isinstance(val, ast.Attribute) and val.attr == "other_mimi":
                return True
    return False


def test_pp_t9_opus_loop_skips_other_mimi_and_stt():
    src = _MOSHI_SERVER.read_text(encoding="utf-8")
    tree = ast.parse(src)
    loop = _opus_loop_fn(tree)
    assert _calls_other_mimi(loop) is False
    assert _calls_other_mimi(_warmup_fn(tree)) is True
    assert "from moshi.stt" not in src
    assert "install_stt" not in src
    assert "run_one_step" not in src
    text = ast.get_source_segment(src, loop) or ast.unparse(loop)
    assert "tokens[:, 1:9]" in text or "tokens[:,1:9]" in text.replace(" ", "")
    assert "asyncio.sleep(0)" in text
    assert "keep_live_pcm(" in text
    assert "while all_pcm_data" not in text
    assert "LIVE_PCM_KEEP_FRAMES = 12" in src
    assert "if pcm.size:" in text
    assert "if pcm.size == 0:" not in text
    assert "tg.create_task(rag_coro)" in text


def test_pp_t9_keep_live_pcm_drops_oldest_samples():
    import numpy as np

    src = _MOSHI_SERVER.read_text(encoding="utf-8")
    start = src.index("LIVE_PCM_KEEP_FRAMES")
    end = src.index("@dataclass", start)
    ns: dict = {"np": np}
    exec(src[start:end], ns)  # noqa: S102 - isolated helper from the working-copy server
    keep = ns["keep_live_pcm"]
    pending = np.arange(1920 * 4, dtype=np.float32)
    quiet = np.full(100, 0.001, dtype=np.float32)
    got = keep(pending, quiet, 1920, keep_frames=2)
    assert got.size == 1920 * 2
    assert float(got[-1]) == pytest.approx(0.001, rel=1e-5)
    assert float(got[0]) != 0.0


def test_pp_t9_keep_live_pcm_flushes_catchup_on_loud_barge_in():
    import numpy as np

    src = _MOSHI_SERVER.read_text(encoding="utf-8")
    start = src.index("LIVE_PCM_KEEP_FRAMES")
    end = src.index("@dataclass", start)
    ns: dict = {"np": np}
    exec(src[start:end], ns)  # noqa: S102 - isolated helper from the working-copy server
    keep = ns["keep_live_pcm"]
    pending = np.full(1920 * 4, 0.001, dtype=np.float32)
    incoming = np.full(500, 0.1, dtype=np.float32)
    got = keep(pending, incoming, 1920, keep_frames=12)
    assert got.size == 500
    assert float(got[0]) == pytest.approx(0.1, rel=1e-5)


def test_pp_t9_keep_live_pcm_keeps_loud_tail_when_flushing_quiet_prefix():
    import numpy as np

    src = _MOSHI_SERVER.read_text(encoding="utf-8")
    start = src.index("LIVE_PCM_KEEP_FRAMES")
    end = src.index("@dataclass", start)
    ns: dict = {"np": np}
    exec(src[start:end], ns)  # noqa: S102 - isolated helper from the working-copy server
    keep = ns["keep_live_pcm"]
    quiet = np.full(1920 * 3, 0.001, dtype=np.float32)
    tail = np.full(400, 0.1, dtype=np.float32)
    pending = np.concatenate((quiet, tail))
    incoming = np.full(500, 0.1, dtype=np.float32)
    got = keep(pending, incoming, 1920, keep_frames=12)
    assert got.size == 900
    assert float(got[0]) == pytest.approx(0.1, rel=1e-5)


def test_pp_t9_keep_live_pcm_concatenates_loud_followup_chunks():
    import numpy as np

    src = _MOSHI_SERVER.read_text(encoding="utf-8")
    start = src.index("LIVE_PCM_KEEP_FRAMES")
    end = src.index("@dataclass", start)
    ns: dict = {"np": np}
    exec(src[start:end], ns)  # noqa: S102 - isolated helper from the working-copy server
    keep = ns["keep_live_pcm"]
    pending = np.full(800, 0.1, dtype=np.float32)
    incoming = np.full(800, 0.1, dtype=np.float32)
    got = keep(pending, incoming, 1920, keep_frames=12)
    assert got.size == 1600


def test_pp_t9_sc_pp11_and_pp_e1_fail_closed_without_live_hz():
    spec = importlib.util.spec_from_file_location("personaplex_sc_pp11_judge", _JUDGE)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.sc_pp11_holds(after_handshake=True, step_hz=12.5) is True
    assert mod.sc_pp11_holds(after_handshake=True, step_hz=6.4) is False
    assert mod.sc_pp11_holds(after_handshake=True, step_hz=None) is False
    assert mod.sc_pp11_holds(after_handshake=True, step_hz=12.5, is_prefill=True) is False
    assert mod.sc_pp11_holds(after_handshake=True, step_hz=12.5, stt_in_loop=True) is False
    assert mod.sc_pp11_holds(after_handshake=True, step_hz=12.5, labeled_g7=True) is False
    assert (
        mod.pp_e1_holds(
            live_mic=True,
            retrieve=True,
            encoder=True,
            streaming_sum=True,
            consume_steps=2,
            step_hz=12.5,
        )
        is True
    )
    assert (
        mod.pp_e1_holds(
            live_mic=False,
            retrieve=True,
            encoder=True,
            streaming_sum=True,
            consume_steps=2,
            step_hz=12.5,
        )
        is False
    )
    assert (
        mod.pp_e1_holds(
            live_mic=True,
            retrieve=True,
            encoder=True,
            streaming_sum=True,
            consume_steps=2,
            step_hz=12.5,
            labeled_g7=True,
        )
        is False
    )


def test_pp_t9_record_is_fail_closed():
    spec = importlib.util.spec_from_file_location("personaplex_sc_pp11_judge", _JUDGE)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    record = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "specs"
        / "PersonaPlex_migrate"
        / "pp-t9-sc-pp11-record.json"
    )
    row = mod.verdict_from_record(record)
    assert row["holds"] is False
    assert row["sc_pp11"] is False
    assert row["pp_e1"] is False
