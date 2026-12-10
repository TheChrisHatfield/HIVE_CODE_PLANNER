"""Planner GPU router: shared contract, native backend, dev1 adapter, and core switch.

Entry point: ``get_gpu_router()`` returns a ``GpuRouterSwitch`` that behaves like one router.
Backend selection: ``HIVE_GPU_ROUTER_BACKEND`` = ``auto`` | ``native`` | ``dev1``.
"""

from .contracts import (
    CONTRACT_VERSION,
    REQUIRED_METHODS,
    CudaDevice,
    CudaInventory,
    GpuAssignment,
    GpuClaim,
    GpuLanePlan,
    GpuSocket,
    LbMember,
    LbSnapshot,
    check_backend,
    export_state,
    import_state,
    parity_mismatches,
)
from .native import NativeGpuRouter
from .switch import ENV_BACKEND, GpuRouterSwitch, SwitchStatus, get_gpu_router, reset_gpu_router
from .voice import (
    VoiceGpuPlan,
    get_voice_router,
    occupy_voice_gpus,
    reset_voice_router,
    resolved_encoder_device,
)

__all__ = [
    "CONTRACT_VERSION",
    "REQUIRED_METHODS",
    "CudaDevice",
    "CudaInventory",
    "ENV_BACKEND",
    "GpuAssignment",
    "GpuClaim",
    "GpuLanePlan",
    "GpuRouterSwitch",
    "GpuSocket",
    "LbMember",
    "LbSnapshot",
    "NativeGpuRouter",
    "SwitchStatus",
    "VoiceGpuPlan",
    "get_voice_router",
    "occupy_voice_gpus",
    "reset_voice_router",
    "resolved_encoder_device",
    "check_backend",
    "export_state",
    "get_gpu_router",
    "import_state",
    "parity_mismatches",
    "reset_gpu_router",
]
