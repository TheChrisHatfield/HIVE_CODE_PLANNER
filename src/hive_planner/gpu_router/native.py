"""Native GPU router: planner-owned occupancy for speech vs encoder (and plugins).

DEV1's DiffCoder router is the compatible backend, not the default job list. Native
sockets are planner jobs (see ``voice.occupy_voice_gpus``). Placement rules still
match the shared contract so the core switch can hot-swap.

Deliberate differences from DEV1 (``docs/specs/gpu-router/spec.md``):

- No nvidia-smi probe. Inventory is injected, seeded from ``voice_gpu.list_gpus``,
  or read from ``HIVE_GPU_INDICES``.
- No Thompson bandit. Ties go to ``picker`` (default: lowest index).
- Two idle GPUs always plan ``split`` in adaptive ``route()`` (dev1 may pick ``share``).
- ``route`` ignores ``skip_monitor_tick``; there is no monitor tick here.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, replace
from typing import Any, Callable

from .contracts import (
    CudaDevice,
    CudaInventory,
    DeviceKind,
    GpuAssignment,
    GpuClaim,
    GpuLanePlan,
    GpuSocket,
    HealthFn,
    LbMember,
    LbSnapshot,
    lane_mode,
)

Picker = Callable[[set[int]], "int | None"]

DEFAULT_SOCKETS: tuple[GpuSocket, ...] = (
    GpuSocket("speech", kind="gpu", exclusive=True, cpu_ok=False, notes="Moshi/PersonaPlex child"),
    GpuSocket("encoder", kind="gpu", exclusive=True, cpu_ok=False, notes="reference encoder; GPU >= 1"),
    GpuSocket("retrieval", kind="gpu", exclusive=True, cpu_ok=True, notes="optional vLLM/retrieval; cpu overflow ok"),
)

ROLE_SOCKETS = {
    "speech": "speech",
    "moshi": "speech",
    "personaplex": "speech",
    "encoder": "encoder",
    "retrieval": "retrieval",
    "vllm": "retrieval",
    "fast": "diffcoder_s1",
    "s1": "diffcoder_s1",
    "primary": "diffcoder_s1",
    "stable": "diffcoder_s2",
    "s2": "diffcoder_s2",
    "secondary": "diffcoder_s2",
}
_LB_LIST_KEYS = ("members", "backends", "upstreams", "servers", "elements", "gpu_sockets")
_DOWN_STATUS = {"down", "unhealthy", "fail", "failed", "drain"}


@dataclass
class _Lane:
    name: str
    gpu: int
    busy: bool


def _min_picker(candidates: set[int]) -> int | None:
    return min(candidates) if candidates else None


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_float(value: Any, default: float = 1.0) -> float:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    raw = str(value).strip().lower()
    if raw in {"1", "true", "yes", "on", "up", "healthy", "ok"}:
        return True
    if raw in {"0", "false", "no", "off", "down", "unhealthy", "fail"}:
        return False
    return default


def _member_from_row(row: Any) -> LbMember | None:
    if not isinstance(row, dict):
        return None
    sid = str(row.get("socket_id") or row.get("id") or row.get("name") or row.get("agent") or "").strip()
    if sid:
        sid = ROLE_SOCKETS.get(sid.lower(), sid)
    else:
        role = str(row.get("role") or row.get("arm") or "").strip().lower()
        sid = ROLE_SOCKETS.get(role, "")
    if not sid:
        return None
    gpu = _as_int(row.get("gpu") if row.get("gpu") is not None else row.get("gpu_index"))
    device = str(row.get("device") or row.get("device_kind") or "").strip().lower()
    if gpu is None and ":" in device and device.startswith(("gpu", "cuda")):
        gpu = _as_int(device.rsplit(":", 1)[-1])
    raw_kind = str(row.get("kind") or "").strip().lower()
    if raw_kind in {"gpu", "cpu", "any"}:
        kind: DeviceKind = raw_kind  # type: ignore[assignment]
    elif gpu is not None:
        kind = "gpu"
    elif device in {"cpu", "cpu_offload"}:
        kind = "cpu"
    else:
        kind = "gpu"
    if "healthy" in row:
        healthy = _as_bool(row.get("healthy"), True)
    else:
        status = str(row.get("status") or "").strip().lower()
        healthy = status not in _DOWN_STATUS
    url = str(row.get("url") or row.get("address") or row.get("endpoint") or row.get("backend") or "").strip()
    queue = row.get("queue_depth")
    if queue is None:
        queue = row.get("queue", row.get("inflight", row.get("connections")))
    return LbMember(
        socket_id=sid,
        url=url,
        gpu=gpu,
        kind=kind,
        healthy=healthy,
        busy=_as_bool(row.get("busy") or row.get("arm_active"), False),
        weight=_as_float(row.get("weight"), 1.0),
        queue_depth=_as_int(queue),
        cpu_ok=_as_bool(row.get("cpu_ok"), kind != "gpu"),
        exclusive=_as_bool(row.get("exclusive"), kind == "gpu"),
        pool=str(row.get("pool") or "").strip(),
        notes=str(row.get("notes") or "load-balancer"),
    )


def _rows_of(payload: Any) -> tuple[list[Any], bool]:
    """Return (rows, has_member_list). Prefers a non-empty list key over an empty one."""
    if isinstance(payload, list):
        return payload, True
    if not isinstance(payload, dict):
        return [], False
    empty: list[Any] | None = None
    for key in _LB_LIST_KEYS:
        rows = payload.get(key)
        if isinstance(rows, list):
            if rows:
                return rows, True
            if empty is None:
                empty = rows
    if empty is not None:
        return empty, True
    nested = payload.get("snapshot")
    if isinstance(nested, dict):
        return _rows_of(nested)
    return [], False


def parse_lb_snapshot(payload: Any, *, source: str = "payload") -> LbSnapshot:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            return LbSnapshot(source=source, ok=False, notes=[f"invalid json: {exc}"])
    rows, has_list = _rows_of(payload)
    if not has_list:
        return LbSnapshot(source=source, ok=False, notes=["no member list"])
    members: list[LbMember] = []
    seen: set[str] = set()
    for row in rows:
        member = _member_from_row(row)
        if member is None or member.socket_id in seen:
            continue
        seen.add(member.socket_id)
        members.append(member)
    notes: list[str] = []
    if isinstance(payload, dict) and payload.get("notes"):
        notes.append(str(payload["notes"]))
    if rows and not members:
        notes.append("member rows did not parse")
        return LbSnapshot(source=source, ok=False, notes=notes)
    return LbSnapshot(source=source, members=members, ok=True, notes=notes)


def _gpu_from_health(health: HealthFn | None) -> _Lane | None:
    if health is None:
        return None
    try:
        data = health() or {}
    except Exception:  # noqa: BLE001 - a dead health probe must not break routing
        return None
    if data.get("gpu") is None:
        return None
    try:
        gpu = int(data["gpu"])
    except (TypeError, ValueError):
        return None
    return _Lane("daemon", gpu, bool(data.get("arm_active") or data.get("busy")))


class NativeGpuRouter:
    backend_name = "native"

    def __init__(self, *, picker: Picker | None = None) -> None:
        self._lock = threading.RLock()
        self._picker: Picker = picker or _min_picker
        self._sockets: dict[str, GpuSocket] = {s.socket_id: s for s in DEFAULT_SOCKETS}
        self._protected = {s.socket_id for s in DEFAULT_SOCKETS}
        self._claims: dict[str, GpuClaim] = {}
        self._inventory = CudaInventory()
        self._lb = LbSnapshot()
        self._lb_ids: set[str] = set()

    # --- sockets -------------------------------------------------------
    def register_socket(self, spec: GpuSocket, *, replace: bool = False) -> GpuSocket:
        sid = str(spec.socket_id).strip()
        if not sid:
            raise ValueError("socket_id required")
        spec = GpuSocket(
            socket_id=sid,
            kind=spec.kind,
            exclusive=bool(spec.exclusive),
            gpu_ok=bool(spec.gpu_ok),
            cpu_ok=bool(spec.cpu_ok),
            notes=spec.notes,
            url=str(spec.url or ""),
        )
        with self._lock:
            if sid in self._sockets and not replace:
                return self._sockets[sid]
            self._sockets[sid] = spec
            return spec

    def sockets(self) -> dict[str, GpuSocket]:
        with self._lock:
            return dict(self._sockets)

    def _ensure_socket(self, socket_id: str) -> GpuSocket:
        with self._lock:
            existing = self._sockets.get(socket_id)
        if existing is not None:
            return existing
        return self.register_socket(
            GpuSocket(
                socket_id=socket_id,
                kind="gpu",
                exclusive=True,
                gpu_ok=True,
                cpu_ok=False,
                notes="auto-registered GPU plugin socket",
            )
        )

    # --- claims --------------------------------------------------------
    def claim(
        self,
        socket_id: str,
        device: str,
        *,
        busy: bool = True,
        exclusive: bool | None = None,
    ) -> GpuClaim:
        sid = str(socket_id).strip()
        dev = str(device).strip().lower()
        if dev.isdigit():
            dev = f"gpu:{dev}"
        if dev.startswith("cuda:"):
            dev = "gpu:" + dev.split(":", 1)[1]
        sock = self._ensure_socket(sid)
        excl = sock.exclusive if exclusive is None else bool(exclusive)
        rec = GpuClaim(socket_id=sid, device=dev, busy=bool(busy), exclusive=excl)
        with self._lock:
            self._claims[sid] = rec
        return rec

    def release(self, socket_id: str) -> None:
        with self._lock:
            self._claims.pop(str(socket_id), None)

    def snapshot_claims(self) -> dict[str, GpuClaim]:
        with self._lock:
            return {k: GpuClaim(v.socket_id, v.device, v.busy, v.exclusive) for k, v in self._claims.items()}

    # --- inventory -----------------------------------------------------
    def set_cuda_inventory(self, inventory: CudaInventory) -> None:
        with self._lock:
            self._inventory = CudaInventory(
                devices=list(inventory.devices),
                probed=inventory.probed,
                source=inventory.source,
                notes=list(inventory.notes),
            )

    def cuda_inventory(self) -> CudaInventory:
        with self._lock:
            return CudaInventory(
                devices=list(self._inventory.devices),
                probed=self._inventory.probed,
                source=self._inventory.source,
                notes=list(self._inventory.notes),
            )

    def note_gpu(self, index: int, *, name: str = "detected") -> None:
        idx = int(index)
        with self._lock:
            if any(d.index == idx for d in self._inventory.devices):
                return
            self._inventory = CudaInventory(
                devices=list(self._inventory.devices) + [CudaDevice(index=idx, name=name, source="observe")],
                probed=True,
                source=self._inventory.source if self._inventory.source != "unset" else "observe",
                notes=list(self._inventory.notes) + [f"detected gpu:{idx}"],
            )

    def gpu_ids(self) -> set[int]:
        inv = self.cuda_inventory()
        if inv.probed:
            return {d.index for d in inv.devices}
        if inv.devices:
            return {d.index for d in inv.devices}
        raw = (os.environ.get("HIVE_GPU_INDICES") or "").strip()
        out = {int(p) for p in (x.strip() for x in raw.split(",")) if p.isdigit()} if raw else set()
        if out:
            return out
        seen: set[int] = set()
        for rec in self.snapshot_claims().values():
            if rec.device.startswith("gpu:"):
                g = _as_int(rec.device.split(":", 1)[1])
                if g is not None:
                    seen.add(g)
        return seen or {0}

    # --- occupancy -----------------------------------------------------
    def _lb_busy(self, members: list[LbMember]) -> set[int]:
        return {int(m.gpu) for m in members if m.healthy and m.busy and m.gpu is not None}

    def busy_gpus(self) -> set[int]:
        with self._lock:
            busy: set[int] = set()
            for c in self._claims.values():
                if c.busy and c.exclusive and c.device.startswith("gpu:"):
                    g = _as_int(c.device.split(":", 1)[1])
                    if g is not None:
                        busy.add(g)
            busy |= self._lb_busy(list(self._lb.members))
            return busy

    # --- placement -----------------------------------------------------
    def _pick_idle_gpu(self, idle: set[int]) -> int | None:
        if not idle:
            return None
        by_gpu: dict[int, list[LbMember]] = {}
        for m in self.lb_snapshot().members:
            if m.healthy and m.gpu is not None and int(m.gpu) in idle:
                by_gpu.setdefault(int(m.gpu), []).append(m)
        ranked: list[tuple[tuple[int, float], int]] = []
        for gpu, rows in by_gpu.items():
            queue = min(m.queue_depth if m.queue_depth is not None else 0 for m in rows)
            weight = max(m.weight for m in rows)
            ranked.append(((int(queue), -float(weight)), gpu))
        if ranked:
            ranked.sort()
            best = ranked[0][0]
            tied = {g for key, g in ranked if key == best}
            if len(tied) == 1:
                return next(iter(tied))
            return self._picker(tied)
        return self._picker(idle)

    def place(self, socket_id: str, *, prefer_gpu: int | None = None, claim: bool = True) -> GpuAssignment:
        sid = str(socket_id).strip()
        sock = self._ensure_socket(sid)
        notes = [f"kind={sock.kind}"]
        if sock.kind == "cpu" or not sock.gpu_ok:
            if claim:
                self.claim(sid, "cpu", busy=True, exclusive=False)
            return GpuAssignment(sid, "cpu", "cpu", "cpu overflow socket", notes)

        ids = self.gpu_ids()
        with self._lock:
            busy = self.busy_gpus()
            mine = self._claims.get(sid)
            if mine is not None and mine.busy and mine.device.startswith("gpu:"):
                own = _as_int(mine.device.split(":", 1)[1])
                if own is not None:
                    busy.discard(own)
            lb_self = next((m for m in self._lb.members if m.socket_id == sid), None)
            if lb_self is not None and lb_self.healthy and lb_self.busy and lb_self.gpu is not None:
                busy.discard(int(lb_self.gpu))
            idle = ids - busy
        notes.append(f"busy_gpus={sorted(busy)}")
        notes.append(f"gpu_ids={sorted(ids)}")

        chosen: int | None = None
        if prefer_gpu is not None and prefer_gpu in idle:
            chosen = int(prefer_gpu)
        elif idle:
            chosen = self._pick_idle_gpu(idle)
            notes.append("lane_pick_or_lb")
        if chosen is not None:
            if claim:
                self.claim(sid, f"gpu:{chosen}", busy=True, exclusive=sock.exclusive)
            return GpuAssignment(sid, f"gpu:{chosen}", "placed", f"gpu:{chosen} idle", notes)
        if sock.cpu_ok or sock.kind == "any":
            if claim:
                self.claim(sid, "cpu", busy=True, exclusive=False)
            return GpuAssignment(sid, "cpu", "cpu", "GPUs busy; cpu_ok overflow", notes)
        return GpuAssignment(sid, None, "deferred", "no idle GPU and cpu_ok=false", notes)

    # --- lane planning -------------------------------------------------
    def route(
        self,
        *,
        parallel_wanted: bool = False,
        pl_verified: bool = False,
        has_second_daemon: bool = False,
        fast_health: HealthFn | None = None,
        stable_health: HealthFn | None = None,
        skip_monitor_tick: bool = False,
    ) -> GpuLanePlan:
        del skip_monitor_tick  # no monitor tick in native; kept for signature parity
        mode = lane_mode()
        fh = _gpu_from_health(fast_health)
        sh = _gpu_from_health(stable_health)
        extras = []
        if fh is not None:
            extras.append(_Lane("diffcoder_s1", fh.gpu, fh.busy))
        if sh is not None:
            extras.append(_Lane("diffcoder_s2", sh.gpu, sh.busy))
        busy = self.busy_gpus()
        for lane in extras:
            if lane.busy:
                busy.add(lane.gpu)
                self.note_gpu(lane.gpu, name=lane.name)
        ids = self.gpu_ids()
        notes = [f"mode={mode}", f"busy_gpus={sorted(busy)}", f"gpu_ids={sorted(ids)}"]

        if mode == "same" or not has_second_daemon or len(ids) < 2:
            gpu = fh.gpu if fh is not None else (max(ids) if ids else 0)
            return GpuLanePlan(
                placement="same",
                s1_gpu=gpu,
                s2_gpu=gpu,
                coincident_generate=False,
                reason="S12 KV loop shares one GPU (gen_lock); second daemon unused",
                share_resident=True,
                notes=notes,
            )

        idle = ids - busy
        if len(idle) == 1:
            g = next(iter(idle))
            return GpuLanePlan(
                placement="steer",
                s1_gpu=g,
                s2_gpu=g,
                coincident_generate=False,
                reason=f"lane {g} idle; keep both DiffCoders off busy GPU {sorted(busy)}",
                share_resident=True,
                use_alt_daemon=bool(sh is not None and sh.gpu == g),
                notes=notes + ["forced_steer"],
            )
        if not idle:
            gpu = fh.gpu if fh is not None else max(ids)
            return GpuLanePlan(
                placement="same",
                s1_gpu=gpu,
                s2_gpu=gpu,
                coincident_generate=False,
                reason="all detected GPU lanes claimed; share one DiffCoder daemon",
                share_resident=True,
                notes=notes,
            )

        s1 = fh.gpu if fh is not None else max(idle)
        remain = (idle - {s1}) or (ids - {s1})
        s2 = sh.gpu if sh is not None and sh.gpu != s1 else (min(remain) if remain else s1)
        if s1 == s2 and remain:
            s2 = min(remain)
        coincident = bool(parallel_wanted and pl_verified)
        return GpuLanePlan(
            placement="split",
            s1_gpu=s1,
            s2_gpu=s2,
            coincident_generate=coincident,
            reason=(
                "split Path A daemons; coincident generate only if PL verified"
                if coincident
                else "each arm on its daemon; sequential S12 (no dual peak)"
            ),
            share_resident=False,
            notes=notes + [f"pl_verified={pl_verified}", "topology=split"],
        )

    # --- load balancer -------------------------------------------------
    def lb_snapshot(self) -> LbSnapshot:
        with self._lock:
            return LbSnapshot(
                source=self._lb.source,
                members=list(self._lb.members),
                ok=self._lb.ok,
                notes=list(self._lb.notes),
            )

    def ingest_load_balancer(self, payload: Any, *, source: str = "payload") -> LbSnapshot:
        snap = parse_lb_snapshot(payload, source=source)
        if not snap.ok:
            with self._lock:
                self._lb = LbSnapshot(
                    source=self._lb.source or source,
                    members=list(self._lb.members),
                    ok=False,
                    notes=list(self._lb.notes) + list(snap.notes),
                )
            return self.lb_snapshot()

        with self._lock:
            to_remove = self._lb_ids - {m.socket_id for m in snap.members}
        new_ids: set[str] = set()
        for member in snap.members:
            new_ids.add(member.socket_id)
            if member.socket_id in self._protected:
                existing = self.sockets().get(member.socket_id)
                if existing is not None and member.url:
                    self.register_socket(replace(existing, url=member.url), replace=True)
                if member.gpu is not None:
                    self.note_gpu(member.gpu, name=member.socket_id)
                continue
            self.register_socket(
                GpuSocket(
                    socket_id=member.socket_id,
                    kind=member.kind,
                    exclusive=member.exclusive,
                    gpu_ok=member.kind != "cpu",
                    cpu_ok=member.cpu_ok,
                    notes=member.notes or "load-balancer",
                    url=member.url,
                ),
                replace=True,
            )
            if member.gpu is not None:
                self.note_gpu(member.gpu, name=member.socket_id)
            if member.healthy and member.busy:
                device = f"gpu:{member.gpu}" if member.gpu is not None else ("cpu" if member.kind == "cpu" else "")
                if device:
                    self.claim(member.socket_id, device, busy=True, exclusive=member.exclusive)
            else:
                self.release(member.socket_id)
        for sid in to_remove:
            if sid not in self._protected:
                self.release(sid)
        with self._lock:
            self._lb = snap
            self._lb_ids = new_ids
        return self.lb_snapshot()
