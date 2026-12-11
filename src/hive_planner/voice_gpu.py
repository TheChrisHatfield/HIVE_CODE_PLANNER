"""GPU detection and selection for the local Moshi server (Settings `gpu_index`).

Detection uses `nvidia-smi` so the launcher never imports torch. It is fail-soft: a missing
`nvidia-smi` or a parse failure returns an empty list and the Settings dropdown offers only the default.

Selection works by environment, not by command line: the Moshi child gets `CUDA_VISIBLE_DEVICES=<index>`
and `CUDA_DEVICE_ORDER=PCI_BUS_ID` (so CUDA numbering matches `nvidia-smi`). Inside the child the chosen
card is `cuda:0`, which both the q8 launcher (`--device cuda:0`) and the upstream server already use.
"""

from __future__ import annotations

import os
import re
import subprocess
from hive_planner.hidden_process import hidden_process_kwargs
from dataclasses import dataclass
from typing import Any, Callable, Mapping

GPU_ORDER_ENV = "CUDA_DEVICE_ORDER"
GPU_VISIBLE_ENV = "CUDA_VISIBLE_DEVICES"
NVIDIA_SMI_TIMEOUT_S = 5.0

# Fallback for a machine whose driver is installed but whose PATH lacks `nvidia-smi` (older Windows drivers).
_NVIDIA_SMI_FALLBACKS = (r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe",)

# Tensor cores arrived with compute capability 7.0 (Volta). The speech model is tensor math, so a card
# below that (Pascal and older) cannot run it at a usable speed, if at all.
MIN_COMPUTE_CAPABILITY = 7.0
# Set to 1 to skip the check (a card `nvidia-smi` cannot report on, or a build known to run on older cards).
SKIP_GPU_CHECK_ENV = "HIVE_VOICE_SKIP_GPU_CHECK"

CODE_GPU_NONE = "gpu_none"
CODE_GPU_INDEX_MISSING = "gpu_index_missing"
CODE_GPU_UNSUPPORTED = "gpu_unsupported"
# A retry cannot fix these: only a different card, driver or server can.
GPU_REFUSAL_CODES = frozenset({CODE_GPU_NONE, CODE_GPU_INDEX_MISSING, CODE_GPU_UNSUPPORTED})


@dataclass(frozen=True)
class GpuInfo:
    index: int
    name: str
    memory_mib: int | None
    compute_capability: float | None = None


_CC_RE = re.compile(r"^\d+\.\d+$")


def parse_nvidia_smi(text: str) -> list[GpuInfo]:
    """Parse `nvidia-smi --query-gpu=index,name,memory.total[,compute_cap] --format=csv,noheader,nounits`.

    The last column is read as the compute capability when it looks like `7.5`. Malformed lines are
    skipped. Duplicate indexes keep the first row.
    """
    gpus: list[GpuInfo] = []
    seen: set[int] = set()
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        index = int(parts[0])
        if index in seen:
            continue
        seen.add(index)
        cc: float | None = None
        if len(parts) >= 4 and (_CC_RE.match(parts[-1]) or parts[-1].startswith("[")):
            # Last column is compute_cap: a number, or `[N/A]` / `[Not Supported]` when the driver has none.
            cc = float(parts[-1]) if _CC_RE.match(parts[-1]) else None
            parts = parts[:-1]
        mem = int(parts[-1]) if len(parts) >= 3 and parts[-1].isdigit() else None
        name = ",".join(parts[1:-1]) if mem is not None else parts[1]
        gpus.append(GpuInfo(index=index, name=name, memory_mib=mem, compute_capability=cc))
    return gpus


_QUERIES = ("index,name,memory.total,compute_cap", "index,name,memory.total")


def list_gpus(*, run: Callable[..., Any] = subprocess.run) -> list[GpuInfo]:
    """Detected NVIDIA GPUs in `nvidia-smi` order. Returns [] when detection is unavailable.

    Older drivers reject the `compute_cap` field, so a failed query is retried without it.
    """
    for exe in ("nvidia-smi", *_NVIDIA_SMI_FALLBACKS):
        for query in _QUERIES:
            try:
                result = run(
                    [exe, f"--query-gpu={query}", "--format=csv,noheader,nounits"],
                    capture_output=True,
                    text=True,
                    timeout=NVIDIA_SMI_TIMEOUT_S,
                    **hidden_process_kwargs(),
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                break  # this exe is not there; try the next one
            if getattr(result, "returncode", 1) != 0:
                continue
            gpus = parse_nvidia_smi(getattr(result, "stdout", "") or "")
            if gpus:
                return gpus
    return []


def gpu_refusal(
    gpu_index: int | None,
    *,
    environ: Mapping[str, str] | None = None,
    gpus: list[GpuInfo] | None = None,
) -> str | None:
    """Refusal code when this machine cannot run the local speech model's tensor math, else None.

    `gpu_none`: no NVIDIA CUDA card was detected (no card, an AMD or Intel card, or no driver).
    `gpu_index_missing`: Settings names a card that is not there. `gpu_unsupported`: the chosen card
    (or, with no choice, every card) is older than tensor cores. A card whose capability is unknown is
    never refused. `gpus` is injected by tests.
    """
    env = os.environ if environ is None else environ
    if str(env.get(SKIP_GPU_CHECK_ENV, "") or "").strip().lower() in ("1", "true", "yes", "on"):
        return None
    found = list_gpus() if gpus is None else gpus
    if not found:
        return CODE_GPU_NONE
    if gpu_index is not None:
        chosen = [g for g in found if g.index == gpu_index]
        if not chosen:
            return CODE_GPU_INDEX_MISSING
    else:
        chosen = found
    if all(g.compute_capability is not None and g.compute_capability < MIN_COMPUTE_CAPABILITY for g in chosen):
        return CODE_GPU_UNSUPPORTED
    return None


def gpu_env_overlay(gpu_index: int | None) -> dict[str, str]:
    """Env vars that pin the Moshi child to one GPU. Empty when `gpu_index` is null (CUDA default)."""
    if gpu_index is None:
        return {}
    return {GPU_ORDER_ENV: "PCI_BUS_ID", GPU_VISIBLE_ENV: str(gpu_index)}


def drop_cuda_env_keys(env: Mapping[str, str]) -> dict[str, str]:
    """Copy of *env* without CUDA visible/order names (any capitalization). Skips empty keys."""
    drop = {GPU_VISIBLE_ENV.upper(), GPU_ORDER_ENV.upper()}
    out: dict[str, str] = {}
    for key, value in env.items():
        name = str(key)
        if not name or name.upper() in drop:
            continue
        out[name] = str(value)
    return out


def collapse_cuda_env_keys(env: Mapping[str, str]) -> dict[str, str]:
    """One canonical CUDA visible/order name each. Last value wins. Skips empty keys.

    Windows `Popen` rejects two keys that differ only by case. Null `gpu_index` still
    inherits CUDA *values*; this only folds spellings so the child can spawn.
    """
    visible: str | None = None
    order: str | None = None
    seen_visible = False
    seen_order = False
    out: dict[str, str] = {}
    vis_u = GPU_VISIBLE_ENV.upper()
    ord_u = GPU_ORDER_ENV.upper()
    for key, value in env.items():
        name = str(key)
        if not name:
            continue
        upper = name.upper()
        if upper == vis_u:
            visible = str(value)
            continue
        if upper == ord_u:
            order = str(value)
            continue
        out[name] = str(value)
    # A blank CUDA value means "unset": keeping "" would hide every GPU from the child.
    if visible is not None and visible.strip():
        out[GPU_VISIBLE_ENV] = visible
    if order is not None and order.strip():
        out[GPU_ORDER_ENV] = order
    return out


def apply_gpu_env(env: Mapping[str, str], gpu_index: int | None) -> dict[str, str]:
    """Copy of `env` with the GPU pin applied. Null leaves inherited CUDA values (canonical names).

    When pinning, drop every spelling of the CUDA visible/order names first, then overlay.
    """
    merged = collapse_cuda_env_keys(env)
    overlay = gpu_env_overlay(gpu_index)
    if overlay:
        merged = drop_cuda_env_keys(merged)
        merged.update(overlay)
    return merged
