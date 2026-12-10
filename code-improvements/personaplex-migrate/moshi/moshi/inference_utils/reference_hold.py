# Hive R47 (2026-11-20): experiment to hold the reference conditioning for more model steps.
#
# Off by default (factor 1). Set HIVE_REF_HOLD_FACTOR=N to repeat each encoder frame N times.
# Upstream applies one frame per model step and then zeroes the condition (lm.py, unchanged).

import os

import torch

ENV_VAR = "HIVE_REF_HOLD_FACTOR"


def reference_hold_factor() -> int:
    """Read HIVE_REF_HOLD_FACTOR. Unset means 1 (off). Invalid values raise ValueError."""
    raw = os.environ.get(ENV_VAR, "1")
    try:
        factor = int(raw)
    except ValueError as exc:
        raise ValueError(f"{ENV_VAR} must be an integer, got {raw!r}") from exc
    if factor < 1:
        raise ValueError(f"{ENV_VAR} must be >= 1, got {factor}")
    return factor


DISABLE_ENV_VAR = "HIVE_REF_DISABLE"


def reference_disabled() -> bool:
    """R48: True when HIVE_REF_DISABLE is 1, which turns off all reference triggers. Unset means False."""
    return os.environ.get(DISABLE_ENV_VAR, "0") == "1"


def hold_reference_frames(frames: torch.Tensor, factor: int) -> torch.Tensor:
    """Repeat each [T, dim] frame `factor` times along time. Factor 1 returns the input unchanged."""
    if factor < 1:
        raise ValueError(f"factor must be >= 1, got {factor}")
    if factor == 1:
        return frames
    return frames.repeat_interleave(factor, dim=0)
