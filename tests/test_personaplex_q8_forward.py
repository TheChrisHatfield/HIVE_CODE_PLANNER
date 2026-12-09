"""QLinear-safe gating / attention split (PP11). CPU only, no GPU export."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")

_MOSHI_ROOT = (
    Path(__file__).resolve().parents[1]
    / "code-improvements"
    / "personaplex-migrate"
    / "moshi"
)


@contextmanager
def _working_moshi():
    import importlib

    root = str(_MOSHI_ROOT)
    saved = {key: sys.modules[key] for key in list(sys.modules) if key == "moshi" or key.startswith("moshi.")}
    for key in saved:
        del sys.modules[key]
    saved_path = list(sys.path)
    while root in sys.path:
        sys.path.remove(root)
    sys.path.insert(0, root)
    importlib.invalidate_caches()
    try:
        yield
    finally:
        for key in list(sys.modules):
            if key == "moshi" or key.startswith("moshi."):
                del sys.modules[key]
        sys.modules.update(saved)
        sys.path[:] = saved_path


@pytest.fixture(autouse=True)
def _isolate_working_moshi():
    with _working_moshi():
        yield


def test_gating_uses_module_forward_when_not_linear():
    from moshi.modules.gating import ActivationGating

    gate = ActivationGating(8, 32, torch.nn.functional.silu)
    calls: list[str] = []

    class _Stub(torch.nn.Module):
        def __init__(self, inner: torch.nn.Module, tag: str) -> None:
            super().__init__()
            self.inner = inner
            self.tag = tag

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            calls.append(self.tag)
            return self.inner(x)

    gate.linear_in = _Stub(gate.linear_in, "in")  # type: ignore[assignment]
    gate.linear_out = _Stub(gate.linear_out, "out")  # type: ignore[assignment]
    y = gate(torch.zeros(1, 2, 8))
    assert y.shape == (1, 2, 8)
    assert calls == ["in", "out"]


def test_apply_weights_per_step_rejects_oob():
    from moshi.modules.transformer import apply_weights_per_step

    mods = torch.nn.ModuleList([torch.nn.Linear(4, 4, bias=False) for _ in range(2)])
    x = torch.zeros(1, 2, 4)
    with pytest.raises(RuntimeError, match="out of range"):
        apply_weights_per_step(mods, x, offset=1)


def test_mha_load_hook_rejects_undivisible_fat_key():
    from moshi.modules.transformer import StreamingMultiheadAttention

    loaded = StreamingMultiheadAttention(embed_dim=8, num_heads=2, weights_per_step=2)
    bad = torch.zeros(3, 8)
    with pytest.raises(RuntimeError, match="not divisible"):
        loaded.load_state_dict({"in_proj_weight": bad}, strict=False)


def test_checkpoint_looks_q8_from_filename():
    from moshi.models.loaders import _checkpoint_looks_q8

    assert _checkpoint_looks_q8("model.q8.safetensors")
    assert not _checkpoint_looks_q8("model.safetensors")


def test_checkpoint_looks_q8_from_weight_scb_peek(tmp_path: Path):
    from safetensors.torch import save_file
    from moshi.models.loaders import _checkpoint_looks_q8

    path = tmp_path / "model.safetensors"
    save_file({"blk.0.weight_scb": torch.zeros(1)}, path)
    assert _checkpoint_looks_q8(path)

    plain = tmp_path / "bf16.safetensors"
    save_file({"transformer.layers.0.self_attn.in_projs.0.weight": torch.zeros(1)}, plain)
    assert not _checkpoint_looks_q8(plain)


def test_checkpoint_looks_q8_raises_on_unreadable_safetensors(tmp_path: Path):
    from moshi.models.loaders import _checkpoint_looks_q8

    bad = tmp_path / "broken.safetensors"
    bad.write_bytes(b"not-a-safetensors-file")
    with pytest.raises(RuntimeError, match="Could not inspect"):
        _checkpoint_looks_q8(bad)


def test_mha_load_hook_splits_nvidia_fat_keys():
    from moshi.modules.transformer import StreamingMultiheadAttention

    m = StreamingMultiheadAttention(embed_dim=8, num_heads=2, weights_per_step=2)
    sd = m.state_dict()
    fat_in = torch.cat([sd["in_projs.0.weight"], sd["in_projs.1.weight"]], dim=0)
    fat_out = torch.cat([sd["out_projs.0.weight"], sd["out_projs.1.weight"]], dim=0)
    loaded = StreamingMultiheadAttention(embed_dim=8, num_heads=2, weights_per_step=2)
    missing, unexpected = loaded.load_state_dict(
        {"in_proj_weight": fat_in, "out_proj.weight": fat_out},
        strict=False,
    )
    assert not any("in_projs" in k for k in missing)
    assert "in_proj_weight" not in unexpected
    assert torch.equal(loaded.in_projs[0].weight, sd["in_projs.0.weight"])
    assert torch.equal(loaded.out_projs[1].weight, sd["out_projs.1.weight"])


class _DepSelfAttn(torch.nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.depformer = torch.nn.Module()
        self.depformer.self_attn = torch.nn.Linear(4, 8, bias=False)


def test_patch1_refuses_short_float_when_copy_missing_off():
    from moshi.models.loaders import _patch_depformer_self_attn_shapes

    model = _DepSelfAttn()
    short = torch.zeros(4, 4)
    state = {"depformer.self_attn.weight": short}
    with pytest.raises(RuntimeError, match="copy_missing_weights is False"):
        _patch_depformer_self_attn_shapes(model, state, False)


def test_patch1_duplicates_when_copy_missing_on():
    from moshi.models.loaders import _patch_depformer_self_attn_shapes

    model = _DepSelfAttn()
    half = torch.ones(4, 4)
    state = {"depformer.self_attn.weight": half}
    _patch_depformer_self_attn_shapes(model, state, True)
    assert state["depformer.self_attn.weight"].shape == (8, 4)
    assert torch.equal(state["depformer.self_attn.weight"][:4], half)


def test_expand_fat_refuses_when_copy_missing_off():
    from moshi.models.loaders import _expand_depformer_fat_attn
    from moshi.modules.transformer import StreamingMultiheadAttention

    class _Root(torch.nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.depformer = StreamingMultiheadAttention(
                embed_dim=8, num_heads=2, weights_per_step=2
            )

    model = _Root()
    short = torch.zeros(8, 8)
    state = {"depformer.in_proj_weight": short}
    with pytest.raises(RuntimeError, match="copy_missing_weights is False"):
        _expand_depformer_fat_attn(model, state, False)


def test_patch1_refuses_short_int8():
    from moshi.models.loaders import _patch_depformer_self_attn_shapes

    model = _DepSelfAttn()
    state = {"depformer.self_attn.weight": torch.zeros(4, 4, dtype=torch.int8)}
    with pytest.raises(RuntimeError, match="quantized shape"):
        _patch_depformer_self_attn_shapes(model, state, False)


def test_expand_fat_refuses_in_proj_dot_weight_when_copy_missing_off():
    from moshi.models.loaders import _expand_depformer_fat_attn
    from moshi.modules.transformer import StreamingMultiheadAttention

    class _Root(torch.nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.depformer = StreamingMultiheadAttention(
                embed_dim=8, num_heads=2, weights_per_step=2
            )

    model = _Root()
    short = torch.zeros(8, 8)
    state = {"depformer.in_proj.weight": short}
    with pytest.raises(RuntimeError, match="copy_missing_weights is False"):
        _expand_depformer_fat_attn(model, state, False)


def test_pp_t10a_qlinear_g7_and_replace_twice():
    """PP-T10a: Kyutai QLinear + G7 float SCB; replace twice; graphs after replace."""
    import inspect

    from moshi.models.lm import LMGen, LMModel
    from moshi.modules.transformer import StreamingTransformer
    from moshi.utils import quantize as qmod

    qsrc = inspect.getsource(qmod)
    assert "assert linear.bias is None" in qsrc
    assert "self.weight_scb.float()" in qsrc
    assert "has_fp16_weights = False" in qsrc
    assert "x.half()" in qsrc
    assert "child.float()" in qsrc
    assert qsrc.count("replace_linear_with_qlinear") >= 1

    lm_init = inspect.getsource(LMModel.__init__)
    assert "quantize: bool = False" in lm_init
    assert "replace_linear_with_qlinear(self)" in lm_init
    assert "quantize=quantize" in lm_init

    tr_init = inspect.getsource(StreamingTransformer.__init__)
    assert "quantize: bool = False" in tr_init
    assert "replace_linear_with_qlinear(self.layers[-1])" in tr_init
    assert "self.layers[-1].to(device=device, dtype=dtype)" in tr_init

    gen_init = inspect.getsource(LMGen._init_streaming_state)
    assert "CUDAGraphed" in gen_init
    assert "lm_model.forward_codes" in gen_init
    # G97: graphs wrap an already-constructed LMModel (replace ran in LMModel.__init__).
    assert "replace_linear_with_qlinear" not in gen_init


def test_assert_q8_attn_load_topology_missing_in_projs():
    from moshi.models.loaders import _assert_q8_attn_load_topology

    class _Inc:
        missing_keys = ["transformer.layers.0.self_attn.in_projs.0.weight"]
        unexpected_keys = []

    with pytest.raises(RuntimeError, match="missing split attention"):
        _assert_q8_attn_load_topology(_Inc(), quantize=True)
    _assert_q8_attn_load_topology(_Inc(), quantize=False)
