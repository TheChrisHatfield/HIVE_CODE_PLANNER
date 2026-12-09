"""Core switch: pick, swap, and roll back the active GPU router backend.

Backend names (``HIVE_GPU_ROUTER_BACKEND`` or the ``backend`` argument):

- ``auto``   (default) dev1 if it loads, otherwise native. Degrades with a recorded reason.
- ``dev1``   dev1 required. Raises ``RuntimeError`` when it does not load.
- ``native`` planner-owned router only.

``switch_to`` exports the active backend's state, imports it into the target,
checks parity, and swaps only on success. A failed import or parity mismatch keeps
the old backend active and records ``rollback`` in the status.

``GpuRouterSwitch`` delegates every contract method to the active backend, so
callers use it exactly like a single router.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from .contracts import check_backend, export_state, import_state, parity_mismatches
from .native import NativeGpuRouter

ENV_BACKEND = "HIVE_GPU_ROUTER_BACKEND"
VALID_BACKENDS = ("auto", "native", "dev1")


@dataclass
class SwitchStatus:
    requested: str
    active: str
    fallback_reason: str = ""
    history: list[str] = field(default_factory=list)


def _resolve_name(name: str | None) -> str:
    raw = (name or os.environ.get(ENV_BACKEND) or "auto").strip().lower()
    if raw not in VALID_BACKENDS:
        raise ValueError(f"unknown GPU router backend {raw!r}; expected one of {VALID_BACKENDS}")
    return raw


class GpuRouterSwitch:
    def __init__(
        self,
        backend: str | None = None,
        *,
        dev1_loader: Callable[[], Any] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._dev1_loader = dev1_loader
        self._backend: Any = None
        self._status = SwitchStatus(requested="", active="")
        name = _resolve_name(backend)
        self._backend, self._status = self._build(name)

    # --- construction --------------------------------------------------
    def _build(self, name: str) -> tuple[Any, SwitchStatus]:
        if name == "native":
            return NativeGpuRouter(), SwitchStatus(requested=name, active="native", history=["native"])
        try:
            from .dev1_adapter import Dev1GpuRouterAdapter

            dev1 = Dev1GpuRouterAdapter(loader=self._dev1_loader)
            check_backend(dev1)
        except Exception as exc:  # noqa: BLE001 - any load failure is a recorded reason
            if name == "dev1":
                raise RuntimeError(f"dev1 GPU router unavailable: {exc}") from exc
            return NativeGpuRouter(), SwitchStatus(
                requested=name,
                active="native",
                fallback_reason=f"dev1 unavailable: {exc}",
                history=["native"],
            )
        return dev1, SwitchStatus(requested=name, active="dev1", history=["dev1"])

    # --- status --------------------------------------------------------
    @property
    def backend_name(self) -> str:
        return str(self._backend.backend_name)

    def status(self) -> SwitchStatus:
        with self._lock:
            return SwitchStatus(
                requested=self._status.requested,
                active=self._status.active,
                fallback_reason=self._status.fallback_reason,
                history=list(self._status.history),
            )

    # --- hot swap ------------------------------------------------------
    def switch_to(self, target: str | Any) -> SwitchStatus:
        """Swap to another backend (name or instance) without losing occupancy state."""
        with self._lock:
            if isinstance(target, str):
                try:
                    name = _resolve_name(target)
                    if name == self.backend_name:
                        return self.status()
                    new_backend, built = self._build(name)
                except Exception as exc:  # noqa: BLE001
                    self._status.fallback_reason = f"switch refused: {exc}"
                    return self.status()
                requested = built.requested
                active = built.active
                reason = built.fallback_reason
            else:
                try:
                    check_backend(target)
                except TypeError as exc:
                    self._status.fallback_reason = f"switch refused: {exc}"
                    return self.status()
                new_backend = target
                requested = "instance"
                active = str(target.backend_name)
                reason = ""

            old = self._backend
            try:
                import_state(new_backend, export_state(old))
                mismatches = parity_mismatches(old, new_backend)
                if mismatches:
                    raise RuntimeError("; ".join(mismatches))
            except Exception as exc:  # noqa: BLE001 - keep old backend on any failure
                self._status.fallback_reason = f"rollback: {exc}"
                return self.status()

            self._backend = new_backend
            history = self._status.history + [active]
            self._status = SwitchStatus(
                requested=requested,
                active=active,
                fallback_reason=reason,
                history=history,
            )
            return self.status()

    # --- contract delegation -------------------------------------------
    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        backend = self.__dict__.get("_backend")
        if backend is None:
            raise AttributeError(name)
        return getattr(backend, name)


_SWITCH: GpuRouterSwitch | None = None
_SWITCH_LOCK = threading.Lock()


def get_gpu_router() -> GpuRouterSwitch:
    """Process-wide switch. Backend chosen from ``HIVE_GPU_ROUTER_BACKEND`` (default auto)."""
    global _SWITCH
    with _SWITCH_LOCK:
        if _SWITCH is None:
            _SWITCH = GpuRouterSwitch()
        return _SWITCH


def reset_gpu_router(backend: str | None = None, *, dev1_loader: Callable[[], Any] | None = None) -> GpuRouterSwitch:
    global _SWITCH
    with _SWITCH_LOCK:
        _SWITCH = GpuRouterSwitch(backend, dev1_loader=dev1_loader)
        return _SWITCH
