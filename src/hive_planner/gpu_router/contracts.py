"""Shared GPU router contract (cross-compatible with HIVE_CODE_DEV_1 ``dllm/gpu_lane_router``).

Any backend that exposes ``REQUIRED_METHODS`` and a ``backend_name`` can be plugged
into ``GpuRouterSwitch``. The dataclasses here mirror the field names used by the
dev1 router, so results can be converted by name (see ``coerce``).

Contract scope (v1): socket registry, occupancy claims, placement, same/split/steer
lane planning, load-balancer snapshot ingest, and state export/import for hot swap.
Not in contract (dev1-only for now): CUDA probing via nvidia-smi, host power governor,
Thompson bandits, Moshi env occupancy, observation ingest, env socket discovery.
"""

from __future__ import annotations

import dataclasses
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, TypeVar

CONTRACT_VERSION = 1

DeviceKind = Literal["gpu", "cpu", "any"]
HealthFn = Callable[[], "dict[str, Any] | None"]
T = TypeVar("T")

REQUIRED_METHODS: tuple[str, ...] = (
    "register_socket",
    "sockets",
    "claim",
    "release",
    "snapshot_claims",
    "busy_gpus",
    "gpu_ids",
    "set_cuda_inventory",
    "cuda_inventory",
    "note_gpu",
    "place",
    "route",
    "ingest_load_balancer",
    "lb_snapshot",
)


def lane_mode() -> str:
    raw = (os.environ.get("HIVE_GPU_LANE_MODE") or "adaptive").strip().lower()
    if raw in {"same", "same_gpu", "shared"}:
        return "same"
    if raw in {"split", "split_gpu", "dual"}:
        return "split"
    return "adaptive"


@dataclass(frozen=True)
class GpuSocket:
    """Plug-in occupancy slot. Id is NN-agnostic."""

    socket_id: str
    kind: DeviceKind = "gpu"
    exclusive: bool = True
    gpu_ok: bool = True
    cpu_ok: bool = False
    notes: str = ""
    url: str = ""


@dataclass
class GpuClaim:
    socket_id: str
    device: str  # gpu:0 | gpu:1 | cpu
    busy: bool = True
    exclusive: bool = True


@dataclass
class GpuAssignment:
    socket_id: str
    device: str | None
    status: str  # placed | deferred | cpu
    reason: str
    notes: list[str] = field(default_factory=list)

    @property
    def gpu_index(self) -> int | None:
        if self.device and self.device.startswith("gpu:"):
            try:
                return int(self.device.split(":", 1)[1])
            except ValueError:
                return None
        return None


@dataclass
class GpuLanePlan:
    placement: str  # same | split | steer
    s1_gpu: int | None
    s2_gpu: int | None
    coincident_generate: bool
    reason: str
    share_resident: bool
    use_alt_daemon: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass
class CudaDevice:
    index: int
    name: str
    compute_cap: str | None = None
    multiprocessors: int | None = None
    cuda_cores_est: int | None = None
    memory_mb: float | None = None
    source: str = "probe"


@dataclass
class CudaInventory:
    devices: list[CudaDevice] = field(default_factory=list)
    probed: bool = False
    source: str = "unset"
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class LbMember:
    socket_id: str
    url: str = ""
    gpu: int | None = None
    kind: DeviceKind = "gpu"
    healthy: bool = True
    busy: bool = False
    weight: float = 1.0
    queue_depth: int | None = None
    cpu_ok: bool = False
    exclusive: bool = True
    pool: str = ""
    notes: str = ""


@dataclass
class LbSnapshot:
    source: str = "unset"
    members: list[LbMember] = field(default_factory=list)
    ok: bool = True
    notes: list[str] = field(default_factory=list)


def check_backend(backend: Any) -> None:
    """Raise ``TypeError`` when a backend does not satisfy the contract."""
    missing = [m for m in REQUIRED_METHODS if not callable(getattr(backend, m, None))]
    if not isinstance(getattr(backend, "backend_name", None), str):
        missing.append("backend_name")
    if missing:
        raise TypeError(f"GPU router backend missing contract members: {', '.join(missing)}")


def coerce(obj: Any, target: type[T]) -> T:
    """Copy same-named dataclass fields from ``obj`` into ``target`` (flat, shallow)."""
    kwargs: dict[str, Any] = {}
    for f in dataclasses.fields(target):
        if hasattr(obj, f.name):
            value = getattr(obj, f.name)
            kwargs[f.name] = list(value) if isinstance(value, list) else value
    return target(**kwargs)


def export_state(backend: Any) -> dict[str, Any]:
    """Serialize a backend's occupancy state (JSON-safe) for hot swap."""
    inv = backend.cuda_inventory()
    lb = backend.lb_snapshot()
    return {
        "version": CONTRACT_VERSION,
        "sockets": [dataclasses.asdict(s) for s in backend.sockets().values()],
        "claims": [dataclasses.asdict(c) for c in backend.snapshot_claims().values()],
        "inventory": dataclasses.asdict(inv),
        "lb": {
            "source": lb.source,
            "ok": lb.ok,
            "notes": list(lb.notes),
            "members": [dataclasses.asdict(m) for m in lb.members],
        },
    }


def import_state(backend: Any, state: dict[str, Any]) -> None:
    """Replay ``export_state`` output into a fresh backend."""
    if state.get("version") != CONTRACT_VERSION:
        raise ValueError(f"state version {state.get('version')!r} != {CONTRACT_VERSION}")
    for row in state.get("sockets", []):
        backend.register_socket(GpuSocket(**row), replace=True)
    inv = state.get("inventory") or {}
    backend.set_cuda_inventory(
        CudaInventory(
            devices=[CudaDevice(**d) for d in inv.get("devices", [])],
            probed=bool(inv.get("probed")),
            source=str(inv.get("source", "unset")),
            notes=list(inv.get("notes", [])),
        )
    )
    lb = state.get("lb") or {}
    members = lb.get("members") or []
    if members:
        backend.ingest_load_balancer({"members": members}, source=str(lb.get("source") or "state"))
    for row in state.get("claims", []):
        backend.claim(
            row["socket_id"],
            row["device"],
            busy=bool(row["busy"]),
            exclusive=bool(row["exclusive"]),
        )


def parity_mismatches(a: Any, b: Any) -> list[str]:
    """Compare occupancy-relevant state between two backends. Empty list = parity."""
    out: list[str] = []
    if set(a.gpu_ids()) != set(b.gpu_ids()):
        out.append(f"gpu_ids {sorted(a.gpu_ids())} != {sorted(b.gpu_ids())}")
    if set(a.busy_gpus()) != set(b.busy_gpus()):
        out.append(f"busy_gpus {sorted(a.busy_gpus())} != {sorted(b.busy_gpus())}")
    ca = {k: (v.device, v.busy) for k, v in a.snapshot_claims().items()}
    cb = {k: (v.device, v.busy) for k, v in b.snapshot_claims().items()}
    if ca != cb:
        out.append(f"claims {ca} != {cb}")
    return out
