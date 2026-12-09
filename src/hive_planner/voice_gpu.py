"""GPU detection and selection for the local Moshi server (Settings `gpu_index`).

Detection uses `nvidia-smi` so the launcher never imports torch. It is fail-soft: a missing
`nvidia-smi` or a parse failure returns an empty list and the Settings dropdown offers only the default.

Selection works by environment, not by command line: the Moshi child gets `CUDA_VISIBLE_DEVICES=<index>`
and `CUDA_DEVICE_ORDER=PCI_BUS_ID` (so CUDA numbering matches `nvidia-smi`). Inside the child the chosen
card is `cuda:0`, which both the q8 launcher (`--device cuda:0`) and the upstream server already use.
"""

from __future__ import annotations

import subprocess
from hive_planner.hidden_process import hidden_process_kwargs
from dataclasses import dataclass
from typing import Any, Callable, Mapping

GPU_ORDER_ENV = "CUDA_DEVICE_ORDER"
GPU_VISIBLE_ENV = "CUDA_VISIBLE_DEVICES"
NVIDIA_SMI_TIMEOUT_S = 5.0


@dataclass(frozen=True)
class GpuInfo:
    index: int
    name: str
    memory_mib: int | None


def parse_nvidia_smi(text: str) -> list[GpuInfo]:
    """Parse `nvidia-smi --query-gpu=index,name,memory.total --format=csv,noheader,nounits` output.

    Malformed lines are skipped. Duplicate indexes keep the first row.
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
        mem = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else None
        gpus.append(GpuInfo(index=index, name=",".join(parts[1:-1]) if mem is not None else parts[1], memory_mib=mem))
    return gpus


def list_gpus(*, run: Callable[..., Any] = subprocess.run) -> list[GpuInfo]:
    """Detected NVIDIA GPUs in `nvidia-smi` order. Returns [] when detection is unavailable."""
    try:
        result = run(
            ["nvidia-smi", "--query-gpu=index,name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=NVIDIA_SMI_TIMEOUT_S,
            **hidden_process_kwargs(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if getattr(result, "returncode", 1) != 0:
        return []
    return parse_nvidia_smi(getattr(result, "stdout", "") or "")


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
