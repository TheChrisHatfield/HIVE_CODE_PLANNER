"""Local int8 (q8) export for PersonaPlex 7B. No Hugging Face download (PP-T10b / G90).

Run this on a RunPod GPU (PP11). Windows CPU bitsandbytes often has no int8 kernel.

Usage:
  py -3.11 scripts/personaplex_q8_local.py --weights <local model.safetensors> --out <dir>
  On RunPod, also pass --src <personaplex-migrate/moshi> so the working copy is on PYTHONPATH.

If HF permission fails, point --weights at the already-downloaded local file.
Never call hf_hub_download. Never import moshi_rag_q8_local. Never fuse_lora.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import re
import shutil
import sys
from pathlib import Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _working_copy_moshi() -> Path:
    return _repo_root() / "code-improvements" / "personaplex-migrate" / "moshi"


# PersonaPlex 7B LM is ~16.7 GB. Mimi ~385 MB; Moshi-RAG q8 ~11.4 GB — refuse those.
MIN_PERSONAPLEX_LM_BYTES = 14_000_000_000
MAX_PERSONAPLEX_LM_BYTES = 20_000_000_000
MIN_Q8_OUT_BYTES = 1_000_000_000
MAX_Q8_OUT_BYTES = 14_000_000_000  # ~8–10 GB expected; 16.7 GB means replace did not shrink
MIN_FREE_BYTES_FOR_Q8 = 12_000_000_000
# PersonaPlex 7B has 32 transformer layers; one pair is a failed/partial replace.
MIN_Q8_LINEAR_PAIRS = 32
NVIDIA_CONFIG_MODEL_TYPE = "personaplex"
NVIDIA_CONFIG_VERSION = "7b-v1"
_CUDA_DEVICE_RE = re.compile(r"^cuda(:\d+)?$")


def resolve_moshi_root(src: Path | None) -> Path:
    base = (src or _working_copy_moshi()).expanduser().resolve()
    candidates = [base]
    nested = base / "moshi"
    if nested.is_dir():
        candidates.append(nested)
    for moshi_root in candidates:
        loaders = moshi_root / "moshi" / "models" / "loaders.py"
        quantize = moshi_root / "moshi" / "utils" / "quantize.py"
        if loaders.is_file() and quantize.is_file():
            return moshi_root
    raise SystemExit(
        f"Working copy moshi package not found under {base} "
        "(need moshi/models/loaders.py and moshi/utils/quantize.py — use personaplex-migrate, not the NVIDIA snapshot)."
    )


def refuse_remote_weights(weights: Path | str, *, min_bytes: int | None = None) -> Path:
    raw = str(weights).replace("\\", "/")
    lowered = raw.lower()
    if lowered.startswith(("hf:", "hf:/", "https://", "http://", "https:", "http:", "file:")):
        raise SystemExit(
            "Refuse Hugging Face / HTTP paths. Point --weights at a local .safetensors file."
        )
    if "huggingface.co" in lowered:
        maybe_local = Path(weights).expanduser()
        if not maybe_local.is_file():
            raise SystemExit(
                "Refuse Hugging Face / HTTP paths. Point --weights at a local .safetensors file."
            )
    path = Path(weights).expanduser().resolve()
    if not path.is_file():
        raise SystemExit(
            f"Local weights missing: {path}\n"
            "Do not re-download from Hugging Face. Use the gated copy already on disk."
        )
    if path.suffix != ".safetensors":
        raise SystemExit(f"Expected a .safetensors file, got {path}")
    if ".q8." in path.name.lower():
        raise SystemExit(
            f"Refuse already-quantized weights ({path.name}). Point --weights at bf16 model.safetensors."
        )
    size = path.stat().st_size
    if min_bytes is not None and size < min_bytes:
        raise SystemExit(
            f"Weights look too small for PersonaPlex 7B LM ({size} bytes). "
            f"Expected ~16.7 GB model.safetensors (min {min_bytes} bytes), not Mimi, tokenizer, or q8."
        )
    if min_bytes is not None and size > MAX_PERSONAPLEX_LM_BYTES:
        raise SystemExit(
            f"Weights look too large for PersonaPlex 7B LM ({size} bytes). "
            f"Expected ~16.7 GB (max {MAX_PERSONAPLEX_LM_BYTES} bytes)."
        )
    return path


def require_bitsandbytes() -> None:
    try:
        import bitsandbytes  # noqa: F401
        from bitsandbytes import functional as bnbF
    except Exception as exc:
        raise SystemExit(
            "bitsandbytes is not installed or not usable. Install it before loading weights: "
            "pip install -r scripts/personaplex_q8_requirements.txt\n"
            f"({type(exc).__name__}: {exc})"
        ) from exc
    if not callable(getattr(bnbF, "int8_vectorwise_quant", None)):
        raise SystemExit(
            "bitsandbytes lacks int8_vectorwise_quant. Install a CUDA-capable bitsandbytes "
            "(see scripts/personaplex_q8_requirements.txt) before loading weights."
        )


def require_export_device(device: str) -> str:
    d = str(device).strip().lower()
    if not _CUDA_DEVICE_RE.fullmatch(d):
        raise SystemExit(
            "PP11 export requires --device cuda or cuda:N (CPU bitsandbytes has no reliable int8 kernel)."
        )
    return d


def cuda_device_index(device: str) -> int | None:
    if ":" not in device:
        return None
    return int(device.split(":", 1)[1])


def require_loader_safetensors_path(path: Path) -> str:
    """get_moshi_lm uses str.endswith('.safetensors') — mixed-case suffix would torch.load a safetensors file."""
    text = str(path)
    if not text.endswith(".safetensors"):
        raise SystemExit(
            f"Loader requires a lowercase .safetensors suffix (got {path.name}). "
            "A mixed-case name would be read as a torch pickle and crash or corrupt the load."
        )
    return text


def _same_dir(a: Path, b: Path) -> bool:
    if os.path.normcase(str(a)) == os.path.normcase(str(b)):
        return True
    if a.exists() and b.exists():
        try:
            return a.samefile(b)
        except OSError:
            return False
    return False


def refuse_remote_cli_path(value: str | Path, *, flag: str) -> Path:
    """Argparse Path() on Windows turns file:///D:/... into a bogus local path."""
    raw = str(value).replace("\\", "/").lower()
    if raw.startswith(("hf:", "https://", "http://", "https:", "http:", "file:")):
        raise SystemExit(
            f"Refuse Hugging Face / HTTP / file:// for {flag}. Use a local path."
        )
    return Path(value).expanduser().resolve()


def refuse_out_overwrites_source(out_dir: Path, weights: Path) -> Path:
    """Write q8 artifacts only to a dedicated folder. Never overwrite NVIDIA config.json."""
    out = Path(out_dir).expanduser().resolve()
    src_dir = weights.resolve().parent
    if out.exists() and not out.is_dir():
        raise SystemExit(f"--out must be a directory, not a file: {out}")
    if _same_dir(out, src_dir):
        raise SystemExit(
            f"--out must be a separate directory from the source weights ({src_dir}). "
            "Refusing to overwrite NVIDIA config.json next to model.safetensors."
        )
    existing = out / "config.json"
    if existing.is_file():
        try:
            data = json.loads(existing.read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, OSError):
            raise SystemExit(
                f"Refusing to overwrite unreadable config.json at {existing}. "
                "Point --out at a dedicated q8 output directory."
            )
        if not (isinstance(data, dict) and data.get("quantize") is True):
            raise SystemExit(
                f"Refusing to overwrite non-q8 config.json at {existing}. "
                "Point --out at a dedicated q8 output directory."
            )
    return out


def refuse_q8_overwrites_weights(out_path: Path, weights: Path) -> None:
    if not out_path.exists():
        return
    try:
        same = out_path.samefile(weights)
    except OSError:
        return
    if same:
        raise SystemExit(
            f"Refusing to overwrite source weights ({weights}) with q8 output {out_path}."
        )


def cpu_state_dict(model) -> dict:
    out = {}
    for k, v in model.state_dict().items():
        if not hasattr(v, "detach"):
            continue
        # clone so safetensors does not see shared storage from dep_q copies
        out[k] = v.detach().to("cpu").contiguous().clone()
    return out


def purge_imported_moshi() -> None:
    """Drop a previously imported moshi so PYTHONPATH working copy wins (not site-packages)."""
    for name in list(sys.modules):
        if name == "moshi" or name.startswith("moshi."):
            del sys.modules[name]


def _dtype_str(dt) -> str:
    return str(dt).lower()


def _is_int8_dtype(dt) -> bool:
    """True for torch.int8 only — not uint8 (which also contains the letters 'int8')."""
    s = _dtype_str(dt)
    return s == "int8" or s.endswith(".int8")


def _is_floating_dtype(dt) -> bool:
    s = _dtype_str(dt)
    return "float" in s or s in {"half", "double"}


def refuse_unready_linears(model) -> int:
    """Refuse QLinear replace if any nn.Linear is still meta or has bias (QLinear asserts)."""
    from torch import nn

    n = 0
    for name, mod in model.named_modules():
        if not isinstance(mod, nn.Linear):
            continue
        n += 1
        weight = getattr(mod, "weight", None)
        device = getattr(weight, "device", None)
        if bool(getattr(weight, "is_meta", False)) or getattr(device, "type", None) == "meta":
            raise SystemExit(
                f"Linear {name!r} is still on meta after load. "
                "Refusing QLinear replace (int8_vectorwise_quant cannot run on meta)."
            )
        if getattr(mod, "bias", None) is not None:
            raise SystemExit(
                f"Linear {name!r} has bias; QLinear requires bias is None (G94). Refusing replace."
            )
    if n < MIN_Q8_LINEAR_PAIRS:
        raise SystemExit(
            f"Only {n} nn.Linear modules on the loaded LM (min {MIN_Q8_LINEAR_PAIRS}). "
            "Refusing QLinear replace."
        )
    return n


def require_q8_state_dict(state: dict, expected_pairs: int | None = None) -> None:
    """Refuse to write if replace_linear never produced int8 CB / SCB (would be a fake q8)."""
    n_int8 = 0
    n_scb = 0
    for key, tensor in state.items():
        if str(key).endswith("weight_scb"):
            n_scb += 1
            dt = getattr(tensor, "dtype", None)
            if dt is None or not _is_floating_dtype(dt):
                raise SystemExit(
                    f"{key} must be floating-point SCB for G7 (got {dt}). Refusing to write."
                )
            wkey = str(key)[: -len("weight_scb")] + "weight"
            sibling = state.get(wkey)
            sdt = getattr(sibling, "dtype", None) if sibling is not None else None
            if sibling is None or not _is_int8_dtype(sdt):
                raise SystemExit(
                    f"{key} has no int8 sibling {wkey}. Refusing to write."
                )
            continue
        dt = getattr(tensor, "dtype", None)
        if dt is not None and _is_int8_dtype(dt):
            n_int8 += 1
    if n_int8 == 0 or n_scb == 0:
        raise SystemExit(
            f"q8 export produced no int8/weight_scb tensors (int8={n_int8}, scb={n_scb}). "
            "Refusing to write a float checkpoint as model.q8.safetensors."
        )
    if n_int8 != n_scb:
        raise SystemExit(
            f"q8 export int8/SCB count mismatch (int8={n_int8}, scb={n_scb}). Refusing to write."
        )
    if n_int8 < MIN_Q8_LINEAR_PAIRS:
        raise SystemExit(
            f"q8 export replaced too few Linears ({n_int8}, min {MIN_Q8_LINEAR_PAIRS}). "
            "Refusing a partial quantize."
        )
    leftover_fat = [
        str(key)
        for key in state
        if str(key).endswith(("in_proj_weight", "in_proj.weight", "out_proj.weight"))
    ]
    if leftover_fat:
        raise SystemExit(
            "q8 export left NVIDIA fat attention keys unsplit/unquantized "
            f"({leftover_fat[:8]!r}). Refusing to write."
        )
    if expected_pairs is not None and n_int8 != expected_pairs:
        raise SystemExit(
            f"q8 export int8 count {n_int8} != Linear count {expected_pairs} before replace. "
            "Refusing a partial quantize."
        )


def fsync_path(path: Path) -> None:
    """Flush file data. Windows rejects fsync on some read-only handles (errno 9)."""
    fd = None
    binflag = os.O_BINARY if hasattr(os, "O_BINARY") else 0
    try:
        try:
            fd = os.open(path, os.O_RDWR | binflag)
        except OSError:
            fd = os.open(path, os.O_RDONLY | binflag)
        os.fsync(fd)
    except OSError:
        pass
    finally:
        if fd is not None:
            os.close(fd)


def write_q8_checkpoint(
    out_path: Path,
    state: dict,
    save_file,
    *,
    min_bytes: int = MIN_Q8_OUT_BYTES,
    max_bytes: int = MAX_Q8_OUT_BYTES,
) -> None:
    """Write via .tmp then os.replace so a crash cannot truncate a previous good file."""
    tmp = out_path.with_name(out_path.name + ".tmp")
    try:
        tmp.unlink(missing_ok=True)
        save_file(state, str(tmp))
        fsync_path(tmp)
        size = tmp.stat().st_size
        if size < min_bytes:
            raise SystemExit(
                f"q8 temp file is too small ({size} bytes, min {min_bytes}). "
                "Leaving any previous model.q8.safetensors in place."
            )
        if size > max_bytes:
            raise SystemExit(
                f"q8 temp file is too large ({size} bytes, max {max_bytes}). "
                "Looks like unquantized bf16. Leaving any previous model.q8.safetensors in place."
            )
        os.replace(tmp, out_path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def require_out_disk_space(
    out_dir: Path,
    min_free: int = MIN_FREE_BYTES_FOR_Q8,
    existing_q8: Path | None = None,
    peak_tmp_bytes: int | None = None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    peak = MAX_Q8_OUT_BYTES if peak_tmp_bytes is None else peak_tmp_bytes
    if existing_q8 is not None and existing_q8.is_file():
        # dest + full .tmp coexist until os.replace
        need = existing_q8.stat().st_size + peak
    else:
        need = max(min_free, peak)
    free = shutil.disk_usage(out_dir).free
    if free < need:
        raise SystemExit(
            f"Not enough free space in {out_dir} ({free} bytes free, need {need} for q8 write)."
        )


def require_q8_file_size(
    path: Path,
    min_bytes: int = MIN_Q8_OUT_BYTES,
    max_bytes: int = MAX_Q8_OUT_BYTES,
) -> None:
    size = path.stat().st_size
    if size < min_bytes:
        raise SystemExit(
            f"q8 file is too small ({size} bytes, min {min_bytes}). Export looks incomplete."
        )
    if size > max_bytes:
        raise SystemExit(
            f"q8 file is too large ({size} bytes, max {max_bytes}). Looks like unquantized bf16, not q8."
        )


def q8_export_config(out_name: str, source_name: str) -> dict:
    """PersonaPlex JSON plus quantize/moshi_name. NVIDIA server uses --moshi-weight, not this file."""
    return {
        "model_type": NVIDIA_CONFIG_MODEL_TYPE,
        "version": NVIDIA_CONFIG_VERSION,
        "quantize": True,
        "moshi_name": out_name,
        "source_weights": source_name,
    }


def write_json_atomic(path: Path, payload: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        fsync_path(tmp)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser("personaplex_q8_local")
    parser.add_argument(
        "--weights",
        required=True,
        help="Local bf16 PersonaPlex LM safetensors (already downloaded). Not an HF repo id.",
    )
    parser.add_argument(
        "--out",
        type=lambda v: refuse_remote_cli_path(v, flag="--out"),
        required=True,
        help="Folder to write model.q8.safetensors + config.json",
    )
    parser.add_argument("--device", default="cuda", help="Quantize device (must be cuda or cuda:N)")
    parser.add_argument(
        "--src",
        type=lambda v: refuse_remote_cli_path(v, flag="--src"),
        default=None,
        help="Working-copy directory that contains the moshi package (default personaplex-migrate/moshi)",
    )
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        raise SystemExit(f"Use Python 3.11+ (this is {sys.version.split()[0]}).")

    weights = refuse_remote_weights(args.weights, min_bytes=MIN_PERSONAPLEX_LM_BYTES)
    out_dir = refuse_out_overwrites_source(args.out, weights)
    device = require_export_device(args.device)
    moshi_root = resolve_moshi_root(args.src)
    moshi_path = str(moshi_root)
    if sys.path[:1] != [moshi_path]:
        sys.path.insert(0, moshi_path)

    os.environ["NO_TORCH_COMPILE"] = "1"
    os.environ.setdefault("PYTHONUNBUFFERED", "1")

    import torch
    from safetensors.torch import save_file

    require_bitsandbytes()
    try:
        import einops  # noqa: F401
    except ImportError:
        raise SystemExit(
            "einops is not installed. Install it before loading weights: "
            "pip install -r scripts/personaplex_q8_requirements.txt"
        )
    if not torch.cuda.is_available():
        raise SystemExit("CUDA not available. PP11 export is a RunPod GPU job, not this Windows box.")
    idx = cuda_device_index(device)
    if idx is not None:
        n = torch.cuda.device_count()
        if idx < 0 or idx >= n:
            raise SystemExit(f"--device {device} but this machine has {n} CUDA device(s).")
        torch.cuda.set_device(idx)

    purge_imported_moshi()
    from moshi.models.loaders import get_moshi_lm
    from moshi.utils.quantize import QLinear, replace_linear_with_qlinear

    out_name = "model.q8.safetensors"
    out_path = out_dir / out_name
    refuse_q8_overwrites_weights(out_path, weights)
    require_out_disk_space(out_dir, existing_q8=out_path)
    print(f"Loading local bf16 LM (copy_missing_weights=True) from {weights}", flush=True)
    model = None
    state = None
    try:
        model = get_moshi_lm(
            require_loader_safetensors_path(weights),
            copy_missing_weights=True,
            device=device,
            dtype=torch.bfloat16,
            cpu_offload=False,
            quantize=False,
        )
        model.eval()
        for p in model.parameters():
            p.requires_grad_(False)

        n_linear = refuse_unready_linears(model)

        # Kyutai export_quantized.py replaces once. A second pass would child.float()
        # int8 CB into float32 and produce a bad q8 file. Twice is LM *init* only (serve).
        print("Replacing LM Linear with QLinear (once). Mimi is not loaded.", flush=True)
        try:
            with torch.no_grad():
                replace_linear_with_qlinear(model)
        except AssertionError as exc:
            raise SystemExit(
                f"QLinear replace failed ({exc}). "
                "LM Linears must be bias-free floating weights on CUDA."
            ) from exc

        from torch import nn as _nn

        n_qlinear = sum(1 for m in model.modules() if isinstance(m, QLinear))
        leftover_linear = [
            name for name, m in model.named_modules() if isinstance(m, _nn.Linear)
        ]
        if leftover_linear:
            raise SystemExit(
                f"replace_linear left {len(leftover_linear)} nn.Linear modules "
                f"({leftover_linear[:8]!r}). Refusing to write."
            )
        if n_qlinear != n_linear:
            raise SystemExit(
                f"QLinear count {n_qlinear} != Linear count {n_linear} before replace. "
                "Refusing to write."
            )

        state = cpu_state_dict(model)
        require_q8_state_dict(state, expected_pairs=n_linear)
    finally:
        del model
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    if state is None:
        raise SystemExit("q8 export did not produce a state_dict.")

    print(f"Writing {out_path}", flush=True)
    try:
        require_out_disk_space(out_dir, existing_q8=out_path if out_path.is_file() else None)
        write_q8_checkpoint(out_path, state, save_file)
        require_q8_file_size(out_path)
        print(f"Checkpoint size: {out_path.stat().st_size / 1e9:.2f} GB", flush=True)
        write_json_atomic(out_dir / "config.json", q8_export_config(out_name, weights.name))
    finally:
        del state
        gc.collect()
    print(f"Done. Serve with working-copy PYTHONPATH and --moshi-weight {out_path}", flush=True)


if __name__ == "__main__":
    main()
