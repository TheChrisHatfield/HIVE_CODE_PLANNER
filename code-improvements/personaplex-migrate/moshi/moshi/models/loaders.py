# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: MIT
#
# Permission is hereby granted, free of charge, to any person obtaining a
# copy of this software and associated documentation files (the "Software"),
# to deal in the Software without restriction, including without limitation
# the rights to use, copy, modify, merge, publish, distribute, sublicense,
# and/or sell copies of the Software, and to permit persons to whom the
# Software is furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
# THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
# FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
# DEALINGS IN THE SOFTWARE.

# Copyright (c) Kyutai, all rights reserved.
# This source code is licensed under the license found in the
# LICENSE file in the root directory of this source tree.
"""Retrieves the pretrained models for Moshi and Mimi."""
from pathlib import Path
import logging

from safetensors.torch import load_model, load_file
import torch

logger = logging.getLogger(__name__)

from .compression import MimiModel
from .lm import LMModel
from ..modules import SEANetEncoder, SEANetDecoder, transformer
from ..quantization import SplitResidualVectorQuantizer

SAMPLE_RATE = 24000
FRAME_RATE = 12.5

TEXT_TOKENIZER_NAME = 'tokenizer_spm_32k_3.model'
MOSHI_NAME = 'model.safetensors'
MIMI_NAME = 'tokenizer-e351c8d8-checkpoint125.safetensors'
DEFAULT_REPO = 'nvidia/personaplex-7b-v1'


_seanet_kwargs = {
    "channels": 1,
    "dimension": 512,
    "causal": True,
    "n_filters": 64,
    "n_residual_layers": 1,
    "activation": "ELU",
    "compress": 2,
    "dilation_base": 2,
    "disable_norm_outer_blocks": 0,
    "kernel_size": 7,
    "residual_kernel_size": 3,
    "last_kernel_size": 3,
    # We train using weight_norm but then the weights are pre-processed for inference so
    # that we can use a normal convolution.
    "norm": "none",
    "pad_mode": "constant",
    "ratios": [8, 6, 5, 4],
    "true_skip": True,
}
_quantizer_kwargs = {
    "dimension": 256,
    "n_q": 32,
    "bins": 2048,
    "input_dimension": _seanet_kwargs["dimension"],
    "output_dimension": _seanet_kwargs["dimension"],
}
_transformer_kwargs = {
    "d_model": _seanet_kwargs["dimension"],
    "num_heads": 8,
    "num_layers": 8,
    "causal": True,
    "layer_scale": 0.01,
    "context": 250,
    "conv_layout": True,
    "max_period": 10000,
    "gating": "none",
    "norm": "layer_norm",
    "positional_embedding": "rope",
    "dim_feedforward": 2048,
    "input_dimension": _seanet_kwargs["dimension"],
    "output_dimensions": [_seanet_kwargs["dimension"]],
}

_lm_kwargs = {
    "dim": 4096,
    "text_card": 32000,
    "existing_text_padding_id": 3,
    "n_q": 16,
    "dep_q": 8,
    "card": _quantizer_kwargs["bins"],
    "num_heads": 32,
    "num_layers": 32,
    "hidden_scale": 4.125,
    "causal": True,
    "layer_scale": None,
    "context": 2048,
    "max_period": 10000,
    "gating": "silu",
    "norm": "rms_norm_f32",
    "positional_embedding": "rope",
    "depformer_dim": 1024,
    "depformer_dim_feedforward": int(4.125 * 1024),
    "depformer_num_heads": 16,
    "depformer_num_layers": 6,
    "depformer_causal": True,
    "depformer_layer_scale": None,
    "depformer_multi_linear": True,
    "depformer_context": 8,
    "depformer_max_period": 10000,
    "depformer_gating": "silu",
    "depformer_pos_emb": "none",
    "depformer_weights_per_step": True,
    "delays": [0, 0, 1, 1, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1, 1, 1],
}


def _is_safetensors(path: Path | str) -> bool:
    return Path(path).suffix.lower() in (".safetensors", ".sft", ".sfts")


def _is_q8_stored_tensor(key: str, tensor: torch.Tensor) -> bool:
    """Int8 codes, uint8, and SCB scales must not be recast (G93)."""
    if str(key).endswith("weight_scb"):
        return True
    dt = getattr(tensor, "dtype", None)
    return dt in (torch.int8, torch.uint8)


def _q8_serve_dtype(quantize: bool, dtype: torch.dtype) -> torch.dtype:
    """Remaining floats at q8 serve are fp16, not the bf16 default (G110)."""
    if quantize and dtype == torch.bfloat16:
        return torch.float16
    return dtype


def _cast_loaded_tensor(
    key: str, tensor: torch.Tensor, device: torch.device | str, dtype: torch.dtype
) -> torch.Tensor:
    if _is_q8_stored_tensor(key, tensor):
        return tensor.to(device=device)
    return tensor.to(device=device, dtype=dtype)


def _checkpoint_looks_q8(filename: str | Path) -> bool:
    """True if the file is a PersonaPlex/Moshi q8 checkpoint (PP-T10c)."""
    path = Path(filename)
    name = path.name.lower()
    if ".q8." in name:
        return True
    if not _is_safetensors(path):
        return False
    if not path.is_file():
        return False
    try:
        from safetensors import safe_open
        with safe_open(str(path), framework="pt") as fh:
            return any(key.endswith("weight_scb") for key in fh.keys())
    except Exception as exc:
        raise RuntimeError(
            f"Could not inspect {path} for q8 weight_scb keys."
        ) from exc


def _expand_depformer_fat_attn(
    model: LMModel, state_dict: dict, copy_missing_weights: bool
) -> None:
    """8→16 expand on NVIDIA fat `in_proj_weight` / `out_proj.weight` before the split hook."""
    expected: dict[str, tuple[int, int]] = {}
    for name, module in model.named_modules():
        if "depformer" not in name:
            continue
        in_projs = getattr(module, "in_projs", None)
        out_projs = getattr(module, "out_projs", None)
        mult = getattr(module, "mult", 0)
        if not in_projs or not out_projs or not mult:
            continue
        iw = in_projs[0].weight
        ow = out_projs[0].weight
        fat_in = (int(mult * iw.shape[0]), int(iw.shape[1]))
        expected[f"{name}.in_proj_weight"] = fat_in
        expected[f"{name}.in_proj.weight"] = fat_in
        expected[f"{name}.out_proj.weight"] = (int(mult * ow.shape[0]), int(ow.shape[1]))
    for name, tensor in list(state_dict.items()):
        want = expected.get(name)
        if want is None or not isinstance(tensor, torch.Tensor):
            continue
        if tuple(tensor.shape) == want:
            continue
        print(f"Expanding {name}")
        if not tensor.is_floating_point():
            raise RuntimeError(
                f"{name} quantized shape {tuple(tensor.shape)} != expected {want}; "
                "refusing fat attn expand on int8/uint8 (G109)."
            )
        extra = want[0] - tensor.shape[0]
        if extra <= 0:
            raise RuntimeError(
                f"{name} shape {tuple(tensor.shape)} != expected {want}; "
                "refusing fat attn expand."
            )
        if not copy_missing_weights:
            raise RuntimeError(
                f"{name} shape {tuple(tensor.shape)} != expected {want}; "
                "refusing to pad with random init when copy_missing_weights is False."
            )
        pad = extra // tensor.shape[0]
        pieces = [tensor] * (1 + pad)
        rem = extra % tensor.shape[0]
        if rem:
            pieces.append(tensor[:rem])
        state_dict[name] = torch.concat(pieces, dim=0)[: want[0]]


def _patch_depformer_self_attn_shapes(
    model: LMModel, state_dict: dict, copy_missing_weights: bool
) -> dict:
    """8→16 expand on split depformer attn keys. Never pad with random init (CRIT-5-1)."""
    model_sd = model.state_dict()
    for name, tensor in list(state_dict.items()):
        if "depformer" not in name or "self_attn" not in name:
            continue
        if name not in model_sd:
            continue
        want = model_sd[name]
        if tensor.shape == want.shape:
            continue
        print(f"Expanding {name}")
        if isinstance(tensor, torch.Tensor) and not tensor.is_floating_point():
            raise RuntimeError(
                f"{name} quantized shape {tuple(tensor.shape)} != {tuple(want.shape)}; "
                "refusing Patch 1 expand on int8/uint8 (G109)."
            )
        if not copy_missing_weights:
            raise RuntimeError(
                f"{name} shape {tuple(tensor.shape)} != {tuple(want.shape)}; "
                "refusing to pad with random init when copy_missing_weights is False."
            )
        missing = tensor
        state_dict[name] = torch.concat([tensor, missing], dim=0)
    return model_sd


_FAT_ATTN_KEY_SUFFIXES = (
    "in_proj_weight",
    "in_proj.weight",
    "out_proj.weight",
)


def _assert_q8_attn_load_topology(incompatible, *, quantize: bool) -> None:
    """Serve fail-closed: split in_projs/out_projs + SCB must load (PP11)."""
    if not quantize:
        return
    unexpected = list(getattr(incompatible, "unexpected_keys", []) or [])
    missing = list(getattr(incompatible, "missing_keys", []) or [])
    stale_fat = [k for k in unexpected if k.endswith(_FAT_ATTN_KEY_SUFFIXES)]
    if stale_fat:
        raise RuntimeError(
            "q8 serve: unsplit NVIDIA fat attention keys in checkpoint "
            f"({stale_fat[:8]!r}). File must use in_projs/out_projs pieces only."
        )
    bad_missing = [
        k
        for k in missing
        if "in_projs" in k or "out_projs" in k or k.endswith("weight_scb")
    ]
    if bad_missing:
        raise RuntimeError(
            f"q8 serve: missing split attention or SCB weights ({bad_missing[:8]!r})."
        )


def get_mimi(filename: str | Path,
             device: torch.device | str = 'cpu') -> MimiModel:
    """Return a pretrained Mimi model."""
    encoder = SEANetEncoder(**_seanet_kwargs)
    decoder = SEANetDecoder(**_seanet_kwargs)
    encoder_transformer = transformer.ProjectedTransformer(
        device=device, **_transformer_kwargs
    )
    decoder_transformer = transformer.ProjectedTransformer(
        device=device, **_transformer_kwargs
    )
    quantizer = SplitResidualVectorQuantizer(
        **_quantizer_kwargs,
    )
    model = MimiModel(
        encoder,
        decoder,
        quantizer,
        channels=1,
        sample_rate=SAMPLE_RATE,
        frame_rate=FRAME_RATE,
        encoder_frame_rate=SAMPLE_RATE / encoder.hop_length,
        causal=True,
        resample_method="conv",
        encoder_transformer=encoder_transformer,
        decoder_transformer=decoder_transformer,
    ).to(device=device)
    model.eval()
    if _is_safetensors(filename):
        load_model(model, filename)
    else:
        pkg = torch.load(filename, "cpu")
        model.load_state_dict(pkg["model"])
    model.set_num_codebooks(8)
    return model


def get_moshi_lm(
    filename: str | Path | None,
    copy_missing_weights: bool = True,
    device: torch.device | str = "cpu",
    dtype: torch.dtype = torch.bfloat16,
    delays=None,
    cpu_offload: bool = False,
    quantize: bool = False,
) -> LMModel:
    """Return a pretrained Moshi LM model.

    Args:
        filename: Path to model weights.
        copy_missing_weights: Whether to copy missing weights from existing layers.
        device: Target device for the model.
        dtype: Data type for model weights.
        delays: Optional custom delays configuration.
        cpu_offload: If True, offload model layers to CPU when GPU memory is
                     insufficient. Uses accelerate's device_map="auto".
    """
    # Copy to avoid mutating a shared/global dict
    lm_kwargs = dict(_lm_kwargs)
    lm_kwargs["dep_q"] = 16
    if delays is not None:
        lm_kwargs["delays"] = delays

    if filename is not None and not quantize and _checkpoint_looks_q8(filename):
        quantize = True
    if quantize:
        copy_missing_weights = False
        dtype = _q8_serve_dtype(True, dtype)

    if cpu_offload and filename is not None:
        if quantize:
            raise RuntimeError(
                "cpu_offload is not supported with q8 checkpoints (PP11 / PP-T10c)."
            )
        return _get_moshi_lm_with_offload(
            filename, copy_missing_weights, device, dtype, lm_kwargs
        )

    # QLinear cannot be constructed on meta tensors (PP11). q8 inits on CPU, then `.to(device)`.
    # Loading the state dict onto CUDA while the empty q8 model is already on CUDA OOMs a 16 GiB card
    # (inspect: child log CUDA OOM at stream_load / get_moshi_lm; ~15 GiB allocated, 0 free).
    if filename is not None and not quantize:
        init_device = "meta"
    elif quantize:
        init_device = "cpu"
    else:
        init_device = device
    model = LMModel(device=init_device, dtype=dtype, quantize=quantize, **lm_kwargs)
    if filename is None:
        model.to(device=device, dtype=dtype)
        model.eval()
        return model

    filename = str(filename)

    # Load state_dict
    if _is_safetensors(filename):
        # safetensors does not support mps directly
        dev = torch.device(device) if isinstance(device, str) else device
        state_dict = load_file(filename, device="cpu")
    else:
        # torch checkpoint
        with open(filename, "rb") as f:
            state_dict = torch.load(f, map_location="cpu")
    _expand_depformer_fat_attn(model, state_dict, copy_missing_weights)
    model_sd = _patch_depformer_self_attn_shapes(
        model, state_dict, copy_missing_weights
    )

    # Patch 2: fill missing keys by copying 0..7 -> 8..15 for certain groups
    if copy_missing_weights:
        to_replace = ["gating", "linears", "depformer_in", "depformer_emb"]
        for name in model_sd.keys():
            if name in state_dict:
                continue
            replaced = False
            for old, new in zip(range(8), range(8, 16)):
                for rep in to_replace:
                    needle = f"{rep}.{new}."
                    if needle in name:
                        src = name.replace(needle, f"{rep}.{old}.")
                        if src in state_dict:
                            print(f"Replacing {name} <- {src}")
                            state_dict[name] = state_dict[src]
                            replaced = True
                        break
                if replaced:
                    break
            if not replaced:
                print(f"Missing {name}")

    # Assign weights. Skip dtype recast on int8 / SCB (G93 / PP-T10c).
    # Cast on CPU for q8 so CUDA holds one copy (the `.to(device)` below), not empty model + state dict.
    dev = torch.device(device) if isinstance(device, str) else device
    cast_dev = torch.device("cpu") if quantize else dev
    for key in state_dict:
        state_dict[key] = _cast_loaded_tensor(key, state_dict[key], cast_dev, dtype)

    incompatible = model.load_state_dict(state_dict, strict=False, assign=True)
    _assert_q8_attn_load_topology(incompatible, quantize=quantize)
    model.eval()
    if any(_is_q8_stored_tensor(k, t) for k, t in state_dict.items()):
        return model.to(device=device)
    return model.to(device=device, dtype=dtype)


def _get_moshi_lm_with_offload(
    filename: str | Path,
    copy_missing_weights: bool,
    device: torch.device | str,
    dtype: torch.dtype,
    lm_kwargs: dict,
) -> LMModel:
    """Load Moshi LM with CPU offloading using accelerate.

    This function distributes model layers across GPU and CPU based on
    available GPU memory. Layers that don't fit on GPU are kept on CPU
    and moved to GPU only during forward pass.
    """
    try:
        from accelerate import infer_auto_device_map, dispatch_model
    except ImportError:
        raise ImportError(
            "CPU offloading requires the 'accelerate' package. "
            "Install it with: pip install accelerate"
        )

    filename = str(filename)
    logger.info("Loading model with CPU offloading enabled")

    # First, create model on CPU to get the architecture
    model = LMModel(device="cpu", dtype=dtype, **lm_kwargs)

    # Load state_dict to CPU
    if _is_safetensors(filename):
        state_dict = load_file(filename, device="cpu")
    else:
        with open(filename, "rb") as f:
            state_dict = torch.load(f, map_location="cpu")

    _expand_depformer_fat_attn(model, state_dict, copy_missing_weights)
    model_sd = _patch_depformer_self_attn_shapes(
        model, state_dict, copy_missing_weights
    )

    if copy_missing_weights:
        to_replace = ["gating", "linears", "depformer_in", "depformer_emb"]
        for name in model_sd.keys():
            if name in state_dict:
                continue
            replaced = False
            for old, new in zip(range(8), range(8, 16)):
                for rep in to_replace:
                    needle = f"{rep}.{new}."
                    if needle in name:
                        src = name.replace(needle, f"{rep}.{old}.")
                        if src in state_dict:
                            logger.info(f"Replacing {name} <- {src}")
                            state_dict[name] = state_dict[src]
                            replaced = True
                        break
                if replaced:
                    break
            if not replaced:
                logger.warning(f"Missing {name}")

    for key in state_dict:
        state_dict[key] = _cast_loaded_tensor(key, state_dict[key], "cpu", dtype)

    model.load_state_dict(state_dict, strict=False, assign=True)

    # Determine target device
    dev = torch.device(device) if isinstance(device, str) else device

    if dev.type != "cuda":
        # If not using CUDA, just move to the target device without offloading
        logger.info(f"CPU offload requested but device is {dev}, skipping offload")
        model.to(dev)
        model.eval()
        return model

    # Infer device map based on available GPU memory
    device_map = infer_auto_device_map(
        model,
        max_memory=None,  # Let accelerate auto-detect available memory
        no_split_module_classes=["StreamingTransformerLayer"],
        dtype=dtype,
    )

    # Log the device distribution
    gpu_layers = sum(1 for v in device_map.values() if v == 0 or v == "cuda:0")
    cpu_layers = sum(1 for v in device_map.values() if v == "cpu")
    logger.info(f"Device map: {gpu_layers} modules on GPU, {cpu_layers} modules on CPU")

    # Dispatch model across devices
    model = dispatch_model(
        model,
        device_map=device_map,
        offload_dir="offload_weights",  # Directory for disk offload if needed
    )

    model.eval()
    return model


def hf_get(
    filename: str | Path,
    hf_repo: str | None = None,
    check_local_file_exists: bool = False,
    revision: str | None = None,
) -> Path:
    """Resolve a local path, ``file://``, or ``hf://`` URI. Moshi-RAG encoder uses this."""
    if isinstance(filename, Path):
        return filename
    text = str(filename)
    if text.startswith("hf://"):
        from huggingface_hub import hf_hub_download

        parts = text.removeprefix("hf://").split("/")
        repo_name = parts[0] + "/" + parts[1]
        name = "/".join(parts[2:])
        return Path(hf_hub_download(repo_name, name, revision=revision))
    if text.startswith("file://"):
        return Path(text.removeprefix("file://"))
    if hf_repo is not None:
        if check_local_file_exists and Path(text).exists():
            return Path(text)
        from huggingface_hub import hf_hub_download

        return Path(hf_hub_download(hf_repo, text, revision=revision))
    return Path(text)


def get_conditioner(output_dim: int, device: torch.device | str, conditioner_cfg: dict):
    """Instantiate one text/ARC/tensor conditioner from LM JSON (encoder child)."""
    conditioner_type = conditioner_cfg["type"]
    conditioner_kwargs = dict(conditioner_cfg[conditioner_type])
    conditioner_kwargs.update({"output_dim": output_dim, "device": device})
    if conditioner_type == "t5":
        from ..conditioners.text import T5Conditioner

        return T5Conditioner(**conditioner_kwargs)
    if conditioner_type == "multi_t5":
        from ..conditioners.text import MultiT5Conditioner

        return MultiT5Conditioner(**conditioner_kwargs)
    if conditioner_type == "lut":
        from ..conditioners.text import LUTConditioner

        return LUTConditioner(**conditioner_kwargs)
    if conditioner_type == "arc_encoder":
        from ..conditioners.arc_encoder import ArcEncoderConditioner

        return ArcEncoderConditioner(**conditioner_kwargs)
    if conditioner_type == "multi_arc_encoder":
        from ..conditioners.arc_encoder import MultiArcEncoderConditioner

        return MultiArcEncoderConditioner(**conditioner_kwargs)
    if conditioner_type == "tensor":
        from ..conditioners.tensors import TensorConditioner

        return TensorConditioner(**conditioner_kwargs)
    raise RuntimeError(f"Unknow conditioner type {conditioner_type}.")


def get_conditioner_provider(output_dim: int, device: torch.device | str, cfg: dict):
    from ..conditioners import ConditionProvider

    conditioners = {}
    for cond, cond_cfg in cfg["conditioners"].items():
        conditioners[cond] = get_conditioner(output_dim, device, cond_cfg)
    return ConditionProvider(conditioners, device=device)


def get_condition_fuser(cfg: dict):
    from ..conditioners import ConditionFuser

    fuser_cfg = cfg["fuser"]
    fuser_methods = ["sum", "cross", "prepend", "streaming_sum"]
    fuse2cond = {k: fuser_cfg.get(k, []) for k in fuser_methods}
    kwargs = {k: v for k, v in fuser_cfg.items() if k not in fuser_methods}
    return ConditionFuser(fuse2cond=fuse2cond, **kwargs)
