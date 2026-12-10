"""Regression: a failed CUDA graph capture must not leave a half-built graph behind.

Before the fix, `CUDAGraphed.__call__` assigned `self._graph` before capture. If capture
raised, every later call replayed that broken graph. The fix publishes the graph only on
success and falls back to eager calls.

The repo copy of Moshi is used directly (it is not the pip-installed package).
"""

import sys
from pathlib import Path

import pytest

MOSHI_SRC = (
    Path(__file__).resolve().parents[1]
    / ".hive" / "voice-bot" / "upstream-moshi-rag" / "moshi"
)

torch = pytest.importorskip("torch")


@pytest.fixture()
def compile_mod(monkeypatch):
    monkeypatch.setenv("NO_CUDA_GRAPH", "0")
    monkeypatch.syspath_prepend(str(MOSHI_SRC))
    sys.modules.pop("moshi.utils.compile", None)
    sys.modules.pop("moshi", None)
    try:
        import moshi.utils.compile as mod
    except ImportError as exc:  # pragma: no cover - environment without the Moshi deps
        pytest.skip(f"repo Moshi not importable here: {exc!r}")
    if getattr(mod, "__file__", "") and not str(Path(mod.__file__)).startswith(str(MOSHI_SRC)):
        pytest.skip("imported a different moshi package than the repo copy")
    return mod


def _failing_capture(monkeypatch, torch_mod):
    def failing_graph(*_a, **_k):
        raise RuntimeError("simulated capture failure")

    monkeypatch.setattr(torch_mod.cuda, "graph", failing_graph)


def test_failed_capture_without_fallback_raises_and_never_publishes(monkeypatch, compile_mod):
    # LM step (fallback_eager=False): a failed capture must surface, and no broken graph is kept.
    if not torch.cuda.is_available():
        pytest.skip("needs CUDA to exercise the graph path")
    _failing_capture(monkeypatch, torch)

    fn = compile_mod.CUDAGraphed(lambda x: x * 2, warmup_steps=0)
    x = torch.ones(3, device="cuda")
    with pytest.raises(RuntimeError, match="simulated capture failure"):
        fn(x)
    assert fn._graph is None
    assert fn.disable is False  # no silent eager fallback for this object


def test_failed_capture_falls_back_to_eager_and_never_replays(monkeypatch, compile_mod):
    # Mimi encoder (fallback_eager=True): fall back to eager, and never replay the broken graph.
    if not torch.cuda.is_available():
        pytest.skip("needs CUDA to exercise the graph path")

    calls = {"n": 0}
    _failing_capture(monkeypatch, torch)

    def eager(x):
        calls["n"] += 1
        return x * 2

    fn = compile_mod.CUDAGraphed(eager, warmup_steps=0, fallback_eager=True)
    x = torch.ones(3, device="cuda")

    out1 = fn(x)  # capture fails here; must still return the eager result
    assert calls["n"] >= 1
    assert fn._graph is None  # the half-built graph is never published
    assert fn.disable is True

    before = calls["n"]
    out2 = fn(x)  # must run eagerly, not replay a broken graph
    assert calls["n"] == before + 1
    assert torch.equal(out1, x * 2) and torch.equal(out2, x * 2)


def test_successful_capture_still_graphs(compile_mod):
    if not torch.cuda.is_available():
        pytest.skip("needs CUDA to exercise the graph path")

    def fn_raw(x):
        return x + 1

    fn = compile_mod.CUDAGraphed(fn_raw, warmup_steps=0)
    x = torch.zeros(4, device="cuda")
    out = fn(x)
    assert fn._graph is not None  # capture published on success
    assert fn.disable is False
    assert torch.equal(out, torch.ones(4, device="cuda"))
