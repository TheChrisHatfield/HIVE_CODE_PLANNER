"""Planner voice GPU occupancy: speech vs encoder on two cards.

This is the native use of the GPU router. DEV1 DiffCoder sockets stay a compatible
backend; they are not the jobs this function places.

Speech follows Settings ``gpu_index`` (null still means no CUDA_VISIBLE pin; occupancy
still claims the lowest idle GPU so the encoder can take the other card). Encoder must
stay off GPU 0 (existing Voice_Bot rule) and off the speech card when another legal GPU
exists. If the only leftover GPU is 0, encoder is deferred instead of stacking.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Mapping

from .contracts import CudaDevice, CudaInventory

SPEECH_SOCKET = "speech"
ENCODER_SOCKET = "encoder"
RETRIEVAL_SOCKET = "retrieval"
ENCODER_MIN_GPU = 1


@dataclass(frozen=True)
class VoiceGpuPlan:
    speech_gpu: int | None
    encoder_gpu: int | None
    speech_status: str
    encoder_status: str
    reason: str
    # Physical GPU indexes the probe reported. None when the inventory is not probed.
    known_gpus: frozenset[int] | None = None


def seed_inventory(backend: Any, *, gpus: list[Any] | None = None) -> None:
    """Fill CUDA inventory from ``voice_gpu.list_gpus`` when the backend has none."""
    inv = backend.cuda_inventory()
    if inv.probed:
        return
    if gpus is None:
        from hive_planner.voice_gpu import list_gpus

        gpus = list_gpus()
    if not gpus:
        backend.set_cuda_inventory(
            CudaInventory(devices=[], probed=True, source="voice_gpu-empty")
        )
        return
    backend.set_cuda_inventory(
        CudaInventory(
            devices=[
                CudaDevice(
                    index=int(g.index),
                    name=str(g.name),
                    memory_mb=float(g.memory_mib) if getattr(g, "memory_mib", None) is not None else None,
                    source="voice_gpu",
                )
                for g in gpus
            ],
            probed=True,
            source="voice_gpu",
        )
    )


_VOICE_HUB: Any | None = None
_VOICE_HUB_LOCK = threading.Lock()


def get_voice_router() -> Any:
    """Planner-native occupancy hub for speech/encoder. Distinct from the DEV1 switch default."""
    global _VOICE_HUB
    with _VOICE_HUB_LOCK:
        if _VOICE_HUB is None:
            from .native import NativeGpuRouter

            _VOICE_HUB = NativeGpuRouter()
        return _VOICE_HUB


def reset_voice_router() -> Any:
    global _VOICE_HUB
    from .native import NativeGpuRouter

    with _VOICE_HUB_LOCK:
        _VOICE_HUB = NativeGpuRouter()
        return _VOICE_HUB


def cuda_visible_index(environ: Mapping[str, str] | None) -> int | None:
    """First index in CUDA_VISIBLE_DEVICES, or None when unset/blank/non-numeric."""
    if not environ:
        return None
    raw = ""
    for key, value in environ.items():
        if str(key).upper() == "CUDA_VISIBLE_DEVICES":
            raw = str(value or "").strip()
    if not raw:
        return None
    first = raw.split(",")[0].strip()
    return int(first) if first.isdigit() else None


def occupy_voice_gpus(
    cfg: Any = None,
    *,
    backend: Any | None = None,
    environ: Mapping[str, str] | None = None,
) -> VoiceGpuPlan:
    """Claim speech then encoder. Does not change Settings; callers apply the pin themselves.

    Speech prefer is Settings ``gpu_index``, else the first CUDA_VISIBLE_DEVICES index in
    ``environ`` when that mapping is passed (speech-child env, not the stripped encoder env).
    Process ``os.environ`` is not read: callers must pass the env they will spawn with.
    Never invents a GPU: a prefer index the probe did not report is refused.
    """
    hub = backend or get_voice_router()
    seed_inventory(hub)
    # Encoder must not pin a card that a later speech prefer needs.
    hub.release(ENCODER_SOCKET)
    hub.release(SPEECH_SOCKET)
    inv = hub.cuda_inventory()
    known = frozenset(d.index for d in inv.devices) if inv.probed else None
    prefer = getattr(cfg, "gpu_index", None) if cfg is not None else None
    if prefer is None:
        prefer = cuda_visible_index(environ)
    if prefer is not None:
        prefer = int(prefer)
    if prefer is not None and known is not None and prefer not in known:
        return VoiceGpuPlan(
            speech_gpu=None,
            encoder_gpu=None,
            speech_status="unknown_gpu",
            encoder_status="deferred",
            reason=f"Settings gpu_index {prefer} is not a detected GPU {sorted(known)}",
            known_gpus=known,
        )
    speech = hub.place(SPEECH_SOCKET, prefer_gpu=prefer)
    speech_gpu = speech.gpu_index
    ids = hub.gpu_ids()
    busy = hub.busy_gpus()
    candidates = sorted(
        g for g in ids if g >= ENCODER_MIN_GPU and g != speech_gpu and g not in busy
    )
    if not candidates:
        return VoiceGpuPlan(
            speech_gpu=speech_gpu,
            encoder_gpu=None,
            speech_status=speech.status,
            encoder_status="deferred",
            reason="no encoder GPU at index >= 1 distinct from speech",
            known_gpus=known,
        )
    encoder = hub.place(ENCODER_SOCKET, prefer_gpu=candidates[0])
    if encoder.gpu_index is None or encoder.gpu_index < ENCODER_MIN_GPU:
        hub.release(ENCODER_SOCKET)
        return VoiceGpuPlan(
            speech_gpu=speech_gpu,
            encoder_gpu=None,
            speech_status=speech.status,
            encoder_status="deferred",
            reason="encoder refused GPU 0 and had no other idle card",
            known_gpus=known,
        )
    return VoiceGpuPlan(
        speech_gpu=speech_gpu,
        encoder_gpu=encoder.gpu_index,
        speech_status=speech.status,
        encoder_status=encoder.status,
        reason=f"speech gpu:{speech_gpu}; encoder gpu:{encoder.gpu_index}",
        known_gpus=known,
    )


def encoder_conflicts_with_speech(plan: VoiceGpuPlan) -> bool:
    """True when speech is on a real card and encoder had no other legal idle GPU."""
    return (
        plan.speech_status == "placed"
        and plan.speech_gpu is not None
        and plan.encoder_status == "deferred"
    )


def resolved_encoder_device(cfg: Any, plan: VoiceGpuPlan) -> int | None:
    """Encoder CUDA index, or None when occupancy did not place a legal card.

    No config fallback: a deferred plan must not start the encoder on GPU 0, on the
    speech card, or on a busy/phantom index from ``encoder_cuda_device``.
    """
    del cfg
    if plan.encoder_gpu is not None and plan.encoder_gpu >= ENCODER_MIN_GPU:
        return int(plan.encoder_gpu)
    return None
