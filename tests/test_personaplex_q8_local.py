"""PP-T10b path guards for PersonaPlex q8 export. No GPU, no HF download."""

from __future__ import annotations

from pathlib import Path

import pytest


def _load_script():
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "scripts" / "personaplex_q8_local.py"
    spec = importlib.util.spec_from_file_location("personaplex_q8_local", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_refuse_hf_and_http_weight_urls():
    mod = _load_script()
    with pytest.raises(SystemExit, match="Refuse Hugging Face"):
        mod.refuse_remote_weights(Path("hf://nvidia/personaplex-7b-v1/model.safetensors"))
    with pytest.raises(SystemExit, match="Refuse Hugging Face"):
        mod.refuse_remote_weights(Path("https://huggingface.co/nvidia/personaplex-7b-v1/resolve/main/model.safetensors"))
    with pytest.raises(SystemExit, match="Refuse Hugging Face"):
        mod.refuse_remote_weights("file:///tmp/model.safetensors")


def test_local_path_with_huggingface_in_name_is_allowed(tmp_path: Path):
    mod = _load_script()
    folder = tmp_path / "cache" / "huggingface.co" / "nvidia"
    folder.mkdir(parents=True)
    path = folder / "model.safetensors"
    path.write_bytes(b"x")
    assert mod.refuse_remote_weights(path) == path.resolve()


def test_refuse_missing_local_file(tmp_path: Path):
    mod = _load_script()
    missing = tmp_path / "model.safetensors"
    with pytest.raises(SystemExit, match="Local weights missing"):
        mod.refuse_remote_weights(missing)


def test_refuse_non_safetensors(tmp_path: Path):
    mod = _load_script()
    bin_path = tmp_path / "model.bin"
    bin_path.write_bytes(b"x")
    with pytest.raises(SystemExit, match="safetensors"):
        mod.refuse_remote_weights(bin_path)


def test_accept_local_safetensors(tmp_path: Path):
    mod = _load_script()
    path = tmp_path / "model.safetensors"
    path.write_bytes(b"x")
    assert mod.refuse_remote_weights(path) == path.resolve()


def test_lm_size_bounds_exclude_rag_q8_and_mimi():
    mod = _load_script()
    assert mod.MIN_PERSONAPLEX_LM_BYTES == 14_000_000_000
    assert mod.MAX_PERSONAPLEX_LM_BYTES == 20_000_000_000
    assert 11_400_000_000 < mod.MIN_PERSONAPLEX_LM_BYTES  # Moshi-RAG q8 ~11.4 GB
    assert 384_644_900 < mod.MIN_PERSONAPLEX_LM_BYTES  # Mimi
    assert mod.MIN_Q8_LINEAR_PAIRS == 32


def test_resolve_working_copy_moshi():
    mod = _load_script()
    root = mod.resolve_moshi_root(None)
    assert (root / "moshi" / "models" / "loaders.py").is_file()
    assert "personaplex-migrate" in str(root)


def test_resolve_missing_src(tmp_path: Path):
    mod = _load_script()
    with pytest.raises(SystemExit, match="Working copy moshi"):
        mod.resolve_moshi_root(tmp_path)


def test_resolve_src_requires_quantize_py(tmp_path: Path):
    mod = _load_script()
    pkg = tmp_path / "moshi" / "models"
    pkg.mkdir(parents=True)
    (pkg / "loaders.py").write_text("# stub\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="quantize.py"):
        mod.resolve_moshi_root(tmp_path)


def test_refuse_out_same_dir_as_weights(tmp_path: Path):
    mod = _load_script()
    weights = tmp_path / "model.safetensors"
    weights.write_bytes(b"x")
    with pytest.raises(SystemExit, match="separate directory"):
        mod.refuse_out_overwrites_source(tmp_path, weights)


def test_refuse_out_nvidia_config(tmp_path: Path):
    mod = _load_script()
    weights = tmp_path / "src" / "model.safetensors"
    weights.parent.mkdir()
    weights.write_bytes(b"x")
    out = tmp_path / "out"
    out.mkdir()
    (out / "config.json").write_text(
        '{"model_type": "personaplex", "version": "7b-v1"}', encoding="utf-8"
    )
    with pytest.raises(SystemExit, match="non-q8 config"):
        mod.refuse_out_overwrites_source(out, weights)


def test_accept_dedicated_out_dir(tmp_path: Path):
    mod = _load_script()
    weights = tmp_path / "src" / "model.safetensors"
    weights.parent.mkdir()
    weights.write_bytes(b"x")
    out = tmp_path / "q8-out"
    assert mod.refuse_out_overwrites_source(out, weights) == out.resolve()


def test_require_bitsandbytes_message():
    mod = _load_script()
    import sys
    from unittest.mock import patch

    with patch.dict(sys.modules, {"bitsandbytes": None}):
        with pytest.raises(SystemExit, match="bitsandbytes is not installed"):
            mod.require_bitsandbytes()


def test_refuse_out_same_dir_case_insensitive(tmp_path: Path):
    mod = _load_script()
    weights = tmp_path / "model.safetensors"
    weights.write_bytes(b"x")
    # On Windows, D:\Foo vs d:\foo must still refuse.
    alt = Path(str(tmp_path.resolve()).swapcase())
    with pytest.raises(SystemExit, match="separate directory"):
        mod.refuse_out_overwrites_source(alt, weights)


def test_refuse_out_when_out_is_a_file(tmp_path: Path):
    mod = _load_script()
    weights = tmp_path / "src" / "model.safetensors"
    weights.parent.mkdir()
    weights.write_bytes(b"x")
    out_file = tmp_path / "not-a-dir"
    out_file.write_bytes(b"x")
    with pytest.raises(SystemExit, match="must be a directory"):
        mod.refuse_out_overwrites_source(out_file, weights)


def test_accept_safetensors_suffix_case(tmp_path: Path):
    mod = _load_script()
    path = tmp_path / "model.SAFETENSORS"
    path.write_bytes(b"x")
    with pytest.raises(SystemExit, match="safetensors"):
        mod.refuse_remote_weights(path)
    with pytest.raises(SystemExit, match="lowercase .safetensors"):
        mod.require_loader_safetensors_path(path)


def test_loader_path_lowercase_suffix(tmp_path: Path):
    mod = _load_script()
    path = tmp_path / "model.safetensors"
    path.write_bytes(b"x")
    assert mod.require_loader_safetensors_path(path.resolve()).endswith(".safetensors")


def test_cuda_device_index():
    mod = _load_script()
    assert mod.cuda_device_index("cuda") is None
    assert mod.cuda_device_index("cuda:0") == 0
    assert mod.cuda_device_index("cuda:1") == 1


def test_require_export_device_cuda_only():
    mod = _load_script()
    assert mod.require_export_device("cuda") == "cuda"
    assert mod.require_export_device("cuda:0") == "cuda:0"
    assert mod.require_export_device("CUDA") == "cuda"
    with pytest.raises(SystemExit, match="requires --device cuda"):
        mod.require_export_device("cpu")
    with pytest.raises(SystemExit, match="requires --device cuda"):
        mod.require_export_device("cuda0")
    with pytest.raises(SystemExit, match="requires --device cuda"):
        mod.require_export_device("cuda:")


def test_refuse_q8_named_weights(tmp_path: Path):
    mod = _load_script()
    path = tmp_path / "model.q8.safetensors"
    path.write_bytes(b"x" * 8)
    with pytest.raises(SystemExit, match="already-quantized"):
        mod.refuse_remote_weights(path)


def test_refuse_small_weights_when_min_bytes(tmp_path: Path):
    mod = _load_script()
    path = tmp_path / "model.safetensors"
    path.write_bytes(b"x" * 8)
    with pytest.raises(SystemExit, match="too small"):
        mod.refuse_remote_weights(path, min_bytes=100)


def test_refuse_too_large_weights(tmp_path: Path, monkeypatch):
    mod = _load_script()
    path = tmp_path / "model.safetensors"
    path.write_bytes(b"x" * 8)
    monkeypatch.setattr(mod, "MAX_PERSONAPLEX_LM_BYTES", 4)
    with pytest.raises(SystemExit, match="too large"):
        mod.refuse_remote_weights(path, min_bytes=1)


def test_resolve_src_personaplex_migrate_parent():
    mod = _load_script()
    parent = mod._repo_root() / "code-improvements" / "personaplex-migrate"
    root = mod.resolve_moshi_root(parent)
    assert (root / "moshi" / "models" / "loaders.py").is_file()


def test_write_json_atomic(tmp_path: Path):
    mod = _load_script()
    path = tmp_path / "config.json"
    mod.write_json_atomic(path, {"quantize": True, "moshi_name": "model.q8.safetensors"})
    assert path.is_file()
    assert not (tmp_path / "config.json.tmp").exists()
    text = path.read_text(encoding="utf-8")
    assert '"quantize": true' in text
    assert text.endswith("\n")
    assert text.index('"moshi_name"') < text.index('"quantize"')  # sort_keys


def test_refuse_out_unreadable_config(tmp_path: Path):
    mod = _load_script()
    weights = tmp_path / "src" / "model.safetensors"
    weights.parent.mkdir()
    weights.write_bytes(b"x")
    out = tmp_path / "out"
    out.mkdir()
    (out / "config.json").write_text("{not-json", encoding="utf-8")
    with pytest.raises(SystemExit, match="unreadable config"):
        mod.refuse_out_overwrites_source(out, weights)


def test_refuse_out_accepts_utf8_bom_q8_config(tmp_path: Path):
    mod = _load_script()
    weights = tmp_path / "src" / "model.safetensors"
    weights.parent.mkdir()
    weights.write_bytes(b"x")
    out = tmp_path / "q8-out"
    out.mkdir()
    (out / "config.json").write_bytes(
        b'\xef\xbb\xbf{"quantize": true, "moshi_name": "model.q8.safetensors"}'
    )
    assert mod.refuse_out_overwrites_source(out, weights) == out.resolve()


def test_accept_out_existing_q8_config(tmp_path: Path):
    mod = _load_script()
    weights = tmp_path / "src" / "model.safetensors"
    weights.parent.mkdir()
    weights.write_bytes(b"x")
    out = tmp_path / "q8-out"
    out.mkdir()
    (out / "config.json").write_text('{"quantize": true, "moshi_name": "model.q8.safetensors"}', encoding="utf-8")
    assert mod.refuse_out_overwrites_source(out, weights) == out.resolve()


def test_require_q8_state_dict_rejects_float_only():
    mod = _load_script()
    with pytest.raises(SystemExit, match="no int8"):
        mod.require_q8_state_dict({"a.weight": object()})


def test_require_q8_state_dict_accepts_int8_and_scb():
    mod = _load_script()

    class _T:
        def __init__(self, dtype: str) -> None:
            self.dtype = dtype

    state = {}
    for i in range(mod.MIN_Q8_LINEAR_PAIRS):
        state[f"blk.{i}.weight"] = _T("torch.int8")
        state[f"blk.{i}.weight_scb"] = _T("torch.float32")
    mod.require_q8_state_dict(state)


def test_require_q8_state_dict_too_few_pairs():
    mod = _load_script()

    class _T:
        def __init__(self, dtype: str) -> None:
            self.dtype = dtype

    with pytest.raises(SystemExit, match="too few Linears"):
        mod.require_q8_state_dict(
            {
                "blk.weight": _T("torch.int8"),
                "blk.weight_scb": _T("torch.float32"),
            }
        )


def test_require_q8_state_dict_rejects_uint8_codes():
    mod = _load_script()

    class _T:
        def __init__(self, dtype: str) -> None:
            self.dtype = dtype

    state = {}
    for i in range(mod.MIN_Q8_LINEAR_PAIRS):
        state[f"blk.{i}.weight"] = _T("torch.uint8")
        state[f"blk.{i}.weight_scb"] = _T("torch.float32")
    with pytest.raises(SystemExit, match="no int8"):
        mod.require_q8_state_dict(state)


def test_int8_dtype_does_not_match_uint8():
    mod = _load_script()
    assert mod._is_int8_dtype("torch.int8")
    assert mod._is_int8_dtype("int8")
    assert not mod._is_int8_dtype("torch.uint8")
    assert not mod._is_int8_dtype("uint8")
    assert mod._is_floating_dtype("torch.bfloat16")
    assert mod._is_floating_dtype("torch.float32")
    assert not mod._is_floating_dtype("torch.int8")


def test_require_q8_state_dict_rejects_int_scb():
    mod = _load_script()

    class _T:
        def __init__(self, dtype: str) -> None:
            self.dtype = dtype

    with pytest.raises(SystemExit, match="floating-point SCB"):
        mod.require_q8_state_dict(
            {
                "blk.weight": _T("torch.int8"),
                "blk.weight_scb": _T("torch.int8"),
            }
        )


def test_purge_imported_moshi_drops_stub():
    mod = _load_script()
    import sys
    import types

    sys.modules["moshi"] = types.ModuleType("moshi")
    sys.modules["moshi.models"] = types.ModuleType("moshi.models")
    mod.purge_imported_moshi()
    assert "moshi" not in sys.modules
    assert "moshi.models" not in sys.modules


def test_require_q8_state_dict_scb_without_weight_sibling():
    mod = _load_script()

    class _T:
        def __init__(self, dtype: str) -> None:
            self.dtype = dtype

    with pytest.raises(SystemExit, match="no int8 sibling"):
        mod.require_q8_state_dict(
            {
                "blk.weight_scb": _T("torch.float32"),
                "other.weight": _T("torch.int8"),
            }
        )


def test_require_q8_state_dict_rejects_fat_in_proj_weight():
    mod = _load_script()

    class _T:
        def __init__(self, dtype: str) -> None:
            self.dtype = dtype

    state = {}
    for i in range(mod.MIN_Q8_LINEAR_PAIRS):
        state[f"blk.{i}.weight"] = _T("torch.int8")
        state[f"blk.{i}.weight_scb"] = _T("torch.float32")
    state["transformer.layers.0.self_attn.in_proj_weight"] = _T("torch.bfloat16")
    with pytest.raises(SystemExit, match="fat attention"):
        mod.require_q8_state_dict(state)


def test_require_q8_state_dict_rejects_fat_in_proj_dot_weight():
    mod = _load_script()

    class _T:
        def __init__(self, dtype: str) -> None:
            self.dtype = dtype

    state = {}
    for i in range(mod.MIN_Q8_LINEAR_PAIRS):
        state[f"blk.{i}.weight"] = _T("torch.int8")
        state[f"blk.{i}.weight_scb"] = _T("torch.float32")
    state["transformer.layers.0.self_attn.in_proj.weight"] = _T("torch.bfloat16")
    with pytest.raises(SystemExit, match="fat attention"):
        mod.require_q8_state_dict(state)


def test_require_q8_state_dict_mismatch():
    mod = _load_script()

    class _T:
        def __init__(self, dtype: str) -> None:
            self.dtype = dtype

    with pytest.raises(SystemExit, match="mismatch"):
        mod.require_q8_state_dict(
            {
                "a.weight": _T("torch.int8"),
                "b.weight": _T("torch.int8"),
                "a.weight_scb": _T("torch.float32"),
            }
        )


def test_require_out_disk_space_ok(tmp_path: Path):
    mod = _load_script()
    mod.require_out_disk_space(tmp_path / "q8-out", min_free=1, peak_tmp_bytes=1)
    assert (tmp_path / "q8-out").is_dir()


def test_require_out_disk_space_refuses(tmp_path: Path):
    mod = _load_script()
    with pytest.raises(SystemExit, match="free space"):
        mod.require_out_disk_space(tmp_path, min_free=10**18)


def test_require_out_disk_space_counts_existing_q8(tmp_path: Path, monkeypatch):
    mod = _load_script()
    existing = tmp_path / "model.q8.safetensors"
    existing.write_bytes(b"x" * 100)

    def fake_usage(_path):
        return type("U", (), {"free": 150})()

    monkeypatch.setattr(mod.shutil, "disk_usage", fake_usage)
    with pytest.raises(SystemExit, match="free space"):
        mod.require_out_disk_space(
            tmp_path, min_free=1, existing_q8=existing, peak_tmp_bytes=100
        )
    monkeypatch.setattr(mod.shutil, "disk_usage", lambda _p: type("U", (), {"free": 250})())
    mod.require_out_disk_space(
        tmp_path, min_free=1, existing_q8=existing, peak_tmp_bytes=100
    )


def test_refuse_remote_cli_path_file_uri():
    mod = _load_script()
    with pytest.raises(SystemExit, match="file://"):
        mod.refuse_remote_cli_path("file:///D:/models/q8-out", flag="--out")
    with pytest.raises(SystemExit, match="file://"):
        mod.refuse_remote_cli_path("https://example.com/moshi", flag="--src")


def test_require_q8_file_size(tmp_path: Path):
    mod = _load_script()
    path = tmp_path / "model.q8.safetensors"
    path.write_bytes(b"tiny")
    with pytest.raises(SystemExit, match="too small"):
        mod.require_q8_file_size(path, min_bytes=100)
    path.write_bytes(b"x" * 50)
    with pytest.raises(SystemExit, match="too large"):
        mod.require_q8_file_size(path, min_bytes=1, max_bytes=10)
    assert mod.MAX_Q8_OUT_BYTES == 14_000_000_000


def test_fsync_path_does_not_raise(tmp_path: Path):
    mod = _load_script()
    path = tmp_path / "blob.bin"
    path.write_bytes(b"ok")
    mod.fsync_path(path)
    assert path.read_bytes() == b"ok"
    mod.fsync_path(tmp_path / "missing-file.bin")


def test_q8_export_config_keeps_nvidia_shape():
    mod = _load_script()
    cfg = mod.q8_export_config("model.q8.safetensors", "model.safetensors")
    assert cfg["model_type"] == "personaplex"
    assert cfg["version"] == "7b-v1"
    assert cfg["quantize"] is True
    assert cfg["moshi_name"] == "model.q8.safetensors"
    assert cfg["source_weights"] == "model.safetensors"


def test_cpu_state_dict_skips_non_tensors():
    mod = _load_script()

    class _T:
        def detach(self):
            return self

        def to(self, _device):
            return self

        def contiguous(self):
            return self

        def clone(self):
            return "cloned"

    class _M:
        def state_dict(self):
            return {"ok": _T(), "skip": 123}

    assert mod.cpu_state_dict(_M()) == {"ok": "cloned"}


def test_refuse_q8_overwrites_same_file(tmp_path: Path):
    mod = _load_script()
    weights = tmp_path / "model.safetensors"
    weights.write_bytes(b"x")
    with pytest.raises(SystemExit, match="overwrite source weights"):
        mod.refuse_q8_overwrites_weights(weights, weights)
    other = tmp_path / "model.q8.safetensors"
    other.write_bytes(b"y")
    mod.refuse_q8_overwrites_weights(other, weights)


def test_write_q8_checkpoint_replaces(tmp_path: Path):
    mod = _load_script()
    out = tmp_path / "model.q8.safetensors"
    out.write_bytes(b"old")

    def fake_save(_state, dest: str) -> None:
        Path(dest).write_bytes(b"new-q8")

    mod.write_q8_checkpoint(out, {}, fake_save, min_bytes=1)
    assert out.read_bytes() == b"new-q8"
    assert not (tmp_path / "model.q8.safetensors.tmp").exists()


def test_write_q8_checkpoint_keeps_old_if_tmp_too_small(tmp_path: Path):
    mod = _load_script()
    out = tmp_path / "model.q8.safetensors"
    out.write_bytes(b"good-old")

    def fake_save(_state, dest: str) -> None:
        Path(dest).write_bytes(b"tiny")

    with pytest.raises(SystemExit, match="temp file is too small"):
        mod.write_q8_checkpoint(out, {}, fake_save, min_bytes=100)
    assert out.read_bytes() == b"good-old"
    assert not (tmp_path / "model.q8.safetensors.tmp").exists()


def test_write_q8_checkpoint_keeps_old_if_save_raises(tmp_path: Path):
    mod = _load_script()
    out = tmp_path / "model.q8.safetensors"
    out.write_bytes(b"good-old")

    def fake_save(_state, dest: str) -> None:
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        mod.write_q8_checkpoint(out, {}, fake_save, min_bytes=1)
    assert out.read_bytes() == b"good-old"
    assert not (tmp_path / "model.q8.safetensors.tmp").exists()


def test_write_q8_checkpoint_keeps_old_if_tmp_too_large(tmp_path: Path):
    mod = _load_script()
    out = tmp_path / "model.q8.safetensors"
    out.write_bytes(b"good-old")

    def fake_save(_state, dest: str) -> None:
        Path(dest).write_bytes(b"x" * 50)

    with pytest.raises(SystemExit, match="temp file is too large"):
        mod.write_q8_checkpoint(out, {}, fake_save, min_bytes=1, max_bytes=10)
    assert out.read_bytes() == b"good-old"
    assert not (tmp_path / "model.q8.safetensors.tmp").exists()


def test_require_q8_state_dict_expected_pairs_mismatch():
    mod = _load_script()

    class _T:
        def __init__(self, dtype: str) -> None:
            self.dtype = dtype

    state = {}
    for i in range(mod.MIN_Q8_LINEAR_PAIRS):
        state[f"blk.{i}.weight"] = _T("torch.int8")
        state[f"blk.{i}.weight_scb"] = _T("torch.float32")
    with pytest.raises(SystemExit, match="Linear count"):
        mod.require_q8_state_dict(state, expected_pairs=mod.MIN_Q8_LINEAR_PAIRS + 1)
    mod.require_q8_state_dict(state, expected_pairs=mod.MIN_Q8_LINEAR_PAIRS)


def test_refuse_unready_linears_bias_and_count():
    torch = pytest.importorskip("torch")
    nn = torch.nn
    mod = _load_script()

    class Few(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.lin = nn.Linear(4, 4, bias=False)

    with pytest.raises(SystemExit, match="Only 1 nn.Linear"):
        mod.refuse_unready_linears(Few())

    class Biased(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.layers = nn.ModuleList(
                [nn.Linear(4, 4, bias=True) for _ in range(mod.MIN_Q8_LINEAR_PAIRS)]
            )

    with pytest.raises(SystemExit, match="has bias"):
        mod.refuse_unready_linears(Biased())

    class Ready(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.layers = nn.ModuleList(
                [nn.Linear(4, 4, bias=False) for _ in range(mod.MIN_Q8_LINEAR_PAIRS)]
            )

    assert mod.refuse_unready_linears(Ready()) == mod.MIN_Q8_LINEAR_PAIRS
