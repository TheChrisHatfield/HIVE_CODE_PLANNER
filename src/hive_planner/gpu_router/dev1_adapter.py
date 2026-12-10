"""Adapter: HIVE_CODE_DEV_1 ``dllm/gpu_lane_router`` behind the shared GPU router contract.

Loading order for the dev1 package:
1. ``HIVE_GPU_ROUTER_DEV1_SRC`` (e.g. ``E:\\DRIVE_DOWNLOADS\\HIVE_CODE_DEV_1\\src``) is put on ``sys.path``.
2. ``hive_code_dev_1.dllm.gpu_lane_router`` is imported.

Each adapter owns its own dev1 ``GpuRouter`` hub (not the process singleton), so
switching backends never shares dev1 global state.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from .contracts import (
    CudaDevice,
    CudaInventory,
    GpuAssignment,
    GpuClaim,
    GpuLanePlan,
    GpuSocket,
    HealthFn,
    LbMember,
    LbSnapshot,
    coerce,
)

ENV_DEV1_SRC = "HIVE_GPU_ROUTER_DEV1_SRC"
DEV1_MODULE = "hive_code_dev_1.dllm.gpu_lane_router"


def load_dev1_module() -> ModuleType:
    """Import dev1 router module. Raises ``ImportError`` when unavailable."""
    src = (os.environ.get(ENV_DEV1_SRC) or "").strip()
    if src:
        path = str(Path(src))
        if Path(path).is_dir() and path not in sys.path:
            sys.path.insert(0, path)
    return importlib.import_module(DEV1_MODULE)


class Dev1GpuRouterAdapter:
    backend_name = "dev1"

    def __init__(self, *, loader: Any = None) -> None:
        mod = (loader or load_dev1_module)()
        self._mod = mod
        self._hub = mod.GpuRouter()
        self._lanes = mod.GpuLaneRouter(hub=self._hub)

    # --- helpers -------------------------------------------------------
    def _inv_to_dev1(self, inv: CudaInventory) -> Any:
        return self._mod.CudaInventory(
            devices=[coerce(d, self._mod.CudaDevice) for d in inv.devices],
            probed=inv.probed,
            source=inv.source,
            notes=list(inv.notes),
        )

    def _inv_from_dev1(self, inv: Any) -> CudaInventory:
        return CudaInventory(
            devices=[coerce(d, CudaDevice) for d in inv.devices],
            probed=bool(inv.probed),
            source=str(inv.source),
            notes=list(inv.notes),
        )

    def _lb_from_dev1(self, snap: Any) -> LbSnapshot:
        return LbSnapshot(
            source=str(snap.source),
            members=[coerce(m, LbMember) for m in snap.members],
            ok=bool(snap.ok),
            notes=list(snap.notes),
        )

    # --- contract ------------------------------------------------------
    def register_socket(self, spec: GpuSocket, *, replace: bool = False) -> GpuSocket:
        out = self._hub.register_socket(coerce(spec, self._mod.GpuSocket), replace=replace)
        return coerce(out, GpuSocket)

    def sockets(self) -> dict[str, GpuSocket]:
        return {k: coerce(v, GpuSocket) for k, v in self._hub.sockets().items()}

    def claim(self, socket_id: str, device: str, *, busy: bool = True, exclusive: bool | None = None) -> GpuClaim:
        return coerce(self._hub.claim(socket_id, device, busy=busy, exclusive=exclusive), GpuClaim)

    def release(self, socket_id: str) -> None:
        self._hub.release(socket_id)

    def snapshot_claims(self) -> dict[str, GpuClaim]:
        return {k: coerce(v, GpuClaim) for k, v in self._hub.snapshot_claims().items()}

    def busy_gpus(self) -> set[int]:
        return set(self._hub.busy_gpus())

    def gpu_ids(self) -> set[int]:
        return set(self._hub.gpu_ids())

    def set_cuda_inventory(self, inventory: CudaInventory) -> None:
        self._hub.set_cuda_inventory(self._inv_to_dev1(inventory))

    def cuda_inventory(self) -> CudaInventory:
        return self._inv_from_dev1(self._hub.cuda_inventory())

    def note_gpu(self, index: int, *, name: str = "detected") -> None:
        self._hub.note_gpu(index, name=name)

    def place(self, socket_id: str, *, prefer_gpu: int | None = None, claim: bool = True) -> GpuAssignment:
        return coerce(self._hub.place(socket_id, prefer_gpu=prefer_gpu, claim=claim), GpuAssignment)

    def route(
        self,
        *,
        parallel_wanted: bool = False,
        pl_verified: bool = False,
        has_second_daemon: bool = False,
        fast_health: HealthFn | None = None,
        stable_health: HealthFn | None = None,
        skip_monitor_tick: bool = True,
    ) -> GpuLanePlan:
        # skip_monitor_tick defaults True: dev1 monitor_tick would run env pulls and the
        # optional host governor. The switch ingests load balancers explicitly instead.
        plan = self._lanes.route(
            parallel_wanted=parallel_wanted,
            pl_verified=pl_verified,
            has_second_daemon=has_second_daemon,
            fast_health=fast_health,
            stable_health=stable_health,
            skip_monitor_tick=skip_monitor_tick,
        )
        return coerce(plan, GpuLanePlan)

    def ingest_load_balancer(self, payload: Any, *, source: str = "payload") -> LbSnapshot:
        return self._lb_from_dev1(self._hub.ingest_load_balancer(payload, source=source))

    def lb_snapshot(self) -> LbSnapshot:
        return self._lb_from_dev1(self._hub.lb_snapshot())
