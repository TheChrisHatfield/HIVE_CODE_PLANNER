"""In-process inspect rings for R6c (HD-I001–I004). No sys.settrace."""

from __future__ import annotations

import json
import os
import re
import inspect as pyinspect
import subprocess
from hive_planner.hidden_process import hidden_process_kwargs
import threading
import time
import traceback
import uuid
from collections import OrderedDict
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from hive_planner.text_files import read_json_object

RING_SIZE = 64
MAX_FRAMES = 32
MAX_WAIT_MS = 30000
TRACE_FILE_CAP = 32
STAMP_REL = Path(".hive") / "launcher" / "build-stamp.json"
TRACE_REL = Path(".hive") / "launcher" / "traces"
_SECRET_RE = re.compile(
    r"(token|authorization|api[_-]?key|secret|password|HIVE_|MOSHI_.*PATH)",
    re.IGNORECASE,
)
_SECRET_VALUE_RE = re.compile(
    r"(?i)\b(token|authorization|api[_-]?key|secret|password)\s*[:=]\s*\S+"
)
_BEARER_RE = re.compile(r"(?i)Bearer\s+\S+")

HIVE_INSPECT_ID: ContextVar[str | None] = ContextVar("hive_inspect_id", default=None)

UNRECORDED_TOOLS = frozenset({"hive_ping", "hive_agent_live", "hive_agent_catalog"})
UNRECORDED_ACTIONS = frozenset({"voice.live", "launcher.catalog", "launcher.status"})


def tool_unrecorded(name: str) -> bool:
    return name in UNRECORDED_TOOLS or name.startswith("hive_inspect_")


def clamp_wait_ms(raw: Any) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 0
    return max(0, min(value, MAX_WAIT_MS))


def mint_id() -> str:
    return str(uuid.uuid4())


def ensure_correlation_id() -> str:
    existing = HIVE_INSPECT_ID.get()
    if existing:
        return existing
    return mint_id()


def capture_frames() -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    for fr in pyinspect.stack()[1:]:
        module = str(fr.frame.f_globals.get("__name__") or "")
        if not module.startswith("hive_planner"):
            continue
        frames.append(
            {
                "file": fr.filename,
                "func": fr.function,
                "line": int(fr.lineno),
                "module": module,
            }
        )
        if len(frames) >= MAX_FRAMES:
            break
    return frames


def _now_ms() -> float:
    return time.monotonic() * 1000.0


class InspectRing:
    def __init__(self, name: str) -> None:
        self.name = name
        self._lock = threading.Lock()
        self._traces: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def clear(self) -> None:
        with self._lock:
            self._traces.clear()

    def counts(self) -> dict[str, int]:
        with self._lock:
            started = complete = dropped = 0
            for row in self._traces.values():
                status = str(row.get("status") or "")
                if status == "started":
                    started += 1
                elif status == "complete":
                    complete += 1
                elif status == "dropped":
                    dropped += 1
            return {
                "traces": len(self._traces),
                "started": started,
                "complete": complete,
                "dropped": dropped,
            }

    def ids(self) -> set[str]:
        with self._lock:
            return set(self._traces)

    def newest(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._traces:
                return None
            cid = next(reversed(self._traces))
            return deepcopy(self._traces[cid])

    def get(self, correlation_id: str | None) -> dict[str, Any] | None:
        if not correlation_id:
            return None
        with self._lock:
            row = self._traces.get(correlation_id)
            return deepcopy(row) if row is not None else None

    def start(
        self,
        correlation_id: str,
        name: str,
        *,
        source: str,
        parent_id: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        span: dict[str, Any] = {
            "span_id": mint_id(),
            "name": name,
            "parent_id": parent_id,
            "source": source,
            "status": "started",
            "ok": None,
            "error": None,
            "started_ms": _now_ms(),
            "duration_ms": None,
            "thread_id": threading.get_ident(),
            "stack": capture_frames(),
        }
        if extra:
            span["extra"] = dict(extra)
        with self._lock:
            self._evict_unlocked()
            row = self._traces.get(correlation_id)
            if row is None:
                row = {
                    "correlation_id": correlation_id,
                    "status": "started",
                    "ok": None,
                    "error": None,
                    "notice": None,
                    "exception": None,
                    "speak_now": None,
                    "listening": None,
                    "name": None,
                    "started_ms": span["started_ms"],
                    "duration_ms": None,
                    "spans": [],
                }
                self._traces[correlation_id] = row
            else:
                self._traces.move_to_end(correlation_id)
            row["spans"].append(span)
            row["status"] = "started"
            row["ok"] = None
        return span

    def finish(
        self,
        correlation_id: str,
        span: dict[str, Any],
        *,
        ok: bool = True,
        error: str | None = None,
    ) -> None:
        span_id = str(span.get("span_id") or "")
        with self._lock:
            row = self._traces.get(correlation_id)
            if row is None:
                return
            for item in row["spans"]:
                if item.get("span_id") != span_id:
                    continue
                if item.get("status") != "started":
                    break
                item["status"] = "complete"
                item["ok"] = bool(ok)
                item["error"] = None if ok else (redact_text(str(error)) if error else None)
                started = float(item.get("started_ms") or _now_ms())
                item["duration_ms"] = int(max(0.0, _now_ms() - started))
                break
            self._refresh_unlocked(row)

    def set_notice(self, correlation_id: str, text: str | None) -> None:
        with self._lock:
            row = self._traces.get(correlation_id)
            if row is None:
                return
            row["notice"] = None if text in (None, "") else str(text)[:80]

    def set_talk_flags(self, correlation_id: str, *, speak_now: Any = None, listening: Any = None) -> None:
        with self._lock:
            row = self._traces.get(correlation_id)
            if row is None:
                return
            if speak_now is not None:
                row["speak_now"] = bool(speak_now)
            if listening is not None:
                row["listening"] = bool(listening)

    def set_name(self, correlation_id: str, name: str | None) -> None:
        with self._lock:
            row = self._traces.get(correlation_id)
            if row is None:
                return
            row["name"] = None if not name else str(name)

    def record_exception(self, correlation_id: str, exc: BaseException) -> None:
        payload = {
            "type": type(exc).__name__,
            "message": redact_text(str(exc)),
            "traceback": redact_text(traceback.format_exc()),
        }
        with self._lock:
            row = self._traces.get(correlation_id)
            if row is None:
                return
            row["exception"] = payload
            for item in reversed(row.get("spans") or []):
                if str(item.get("status")) == "started":
                    item["error"] = payload["message"]
                    break

    def wait(self, correlation_id: str | None, wait_ms: int) -> dict[str, Any] | None:
        budget = clamp_wait_ms(wait_ms)
        deadline = time.monotonic() + (budget / 1000.0)
        while True:
            row = self.get(correlation_id)
            if row is not None and str(row.get("status")) in {"complete", "dropped"}:
                return row
            if budget <= 0 or time.monotonic() >= deadline:
                return row
            time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))

    def _evict_unlocked(self) -> None:
        while len(self._traces) >= RING_SIZE:
            _cid, old = self._traces.popitem(last=False)
            if str(old.get("status")) == "started":
                old["status"] = "dropped"

    def _refresh_unlocked(self, row: dict[str, Any]) -> None:
        spans = list(row.get("spans") or [])
        if any(str(item.get("status")) == "started" for item in spans):
            row["status"] = "started"
            row["ok"] = None
            return
        row["status"] = "complete"
        row["ok"] = all(item.get("ok") is not False for item in spans)
        errors = [str(item.get("error")) for item in spans if item.get("error")]
        row["error"] = errors[-1] if errors else None
        started = float(row.get("started_ms") or _now_ms())
        row["duration_ms"] = int(max(0.0, _now_ms() - started))


GUI_RING = InspectRing("gui")
MCP_RING = InspectRing("mcp")
_GUI_HIVE_ROOT: Path | None = None


def public_trace(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return redact_obj(deepcopy(row))


def span_names(row: dict[str, Any] | None) -> list[str]:
    if not row:
        return []
    return [str(item.get("name") or "") for item in row.get("spans") or []]


def redact_text(text: str) -> str:
    out = _BEARER_RE.sub("Bearer [redacted]", str(text))
    out = _SECRET_VALUE_RE.sub(lambda match: f"{match.group(1)}=[redacted]", out)
    return out[:4000]


def redact_obj(value: Any) -> Any:
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if _SECRET_RE.search(str(key)):
                continue
            cleaned[str(key)] = redact_obj(item)
        return cleaned
    if isinstance(value, list):
        return [redact_obj(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def map_source_path(file_path: str) -> str:
    raw = str(file_path or "").replace("\\", "/")
    parts = [part for part in Path(raw).parts if part not in {"/", "\\"}]
    if "hive_planner" in parts:
        idx = parts.index("hive_planner")
        mapped = Path("src").joinpath(*parts[idx:])
        return str(mapped).replace("\\", "/")
    return raw


def checkout_head(root: Path | None = None) -> str | None:
    cwd = str(Path(root).resolve()) if root is not None else None
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            **hidden_process_kwargs(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    sha = (proc.stdout or "").strip()
    return sha or None


def write_build_stamp(
    dest_root: Path,
    *,
    git_sha: str | None = None,
    hive_version: str | None = None,
    built_at: str | None = None,
) -> Path:
    path = Path(dest_root) / STAMP_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    if hive_version is None:
        try:
            from importlib.metadata import version

            hive_version = version("hive-planner")
        except Exception:
            hive_version = "1.4.0"
    payload = {
        "git_sha": git_sha,
        "hive_version": hive_version,
        "built_at": built_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def load_build_stamp(root: Path | None) -> dict[str, Any] | None:
    if root is None:
        return None
    return read_json_object(Path(root) / STAMP_REL)


def source_mismatch(stamp: dict[str, Any] | None, root: Path | None) -> bool:
    sha = None if stamp is None else stamp.get("git_sha")
    if not sha:
        return True
    head = checkout_head(root)
    return head is None or str(sha) != head


def inspect_source_payload(file_path: str, root: Path | None = None) -> dict[str, Any]:
    stamp = load_build_stamp(root)
    mapped = map_source_path(file_path)
    sha = None if stamp is None else stamp.get("git_sha")
    return {
        "ok": True,
        "file": mapped,
        "git_sha": sha,
        "source_mismatch": source_mismatch(stamp, root),
        "build_stamp": stamp,
    }


def discovered_hive_root(root: Path | None) -> Path | None:
    if root is None:
        return None
    try:
        from hive_planner.launcher.agent_control import discover_control

        doc = discover_control(root)
    except Exception:
        return None
    if not isinstance(doc, dict):
        return None
    extra = doc.get("hive_root")
    if not extra:
        return None
    path = Path(str(extra))
    try:
        if Path(root).resolve() == path.resolve():
            return None
    except OSError:
        return path
    return path


def inspect_metrics_payload(root: Path | None = None) -> dict[str, Any]:
    try:
        import psutil
    except ImportError:
        return {"ok": True, "error": "metrics_unavailable", "role": "mcp-serve"}
    proc = psutil.Process(os.getpid())
    out: dict[str, Any] = {
        "ok": True,
        "role": "mcp-serve",
        "pid": os.getpid(),
        "rss": int(proc.memory_info().rss),
        "cpu_percent": float(proc.cpu_percent(interval=0.0)),
    }
    try:
        from hive_planner.launcher.agent_control import discover_control

        doc = discover_control(root)
    except Exception:
        doc = None
    if isinstance(doc, dict) and doc.get("pid"):
        try:
            gui = psutil.Process(int(doc["pid"]))
            out["gui_pid"] = int(doc["pid"])
            out["gui_rss"] = int(gui.memory_info().rss)
        except (TypeError, ValueError, psutil.Error):
            pass
    return out


def persist_trace(root: Path | None, row: dict[str, Any] | None) -> Path | None:
    if root is None or row is None:
        return None
    cid = str(row.get("correlation_id") or "").strip()
    if not cid or ".." in cid or "/" in cid or "\\" in cid:
        return None
    folder = Path(root) / TRACE_REL
    folder.mkdir(parents=True, exist_ok=True)
    stamp = load_build_stamp(root)
    payload = public_trace(row) or {}
    payload["build_stamp"] = stamp
    path = folder / f"{cid}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    files = sorted(folder.glob("*.json"), key=lambda item: item.stat().st_mtime)
    while len(files) > TRACE_FILE_CAP:
        oldest = files.pop(0)
        try:
            oldest.unlink()
        except OSError:
            break
    return path


def persist_trace_copies(root: Path | None, row: dict[str, Any] | None) -> None:
    persist_trace(root, row)
    extra = discovered_hive_root(root)
    if extra is not None:
        persist_trace(extra, row)


def set_gui_hive_root(root: Path | None) -> None:
    global _GUI_HIVE_ROOT
    try:
        _GUI_HIVE_ROOT = Path(root).resolve() if root is not None else None
    except OSError:
        _GUI_HIVE_ROOT = None


def persist_gui_trace(correlation_id: str | None) -> None:
    cid = str(correlation_id or "").strip()
    if not cid or _GUI_HIVE_ROOT is None:
        return
    persist_trace(_GUI_HIVE_ROOT, GUI_RING.get(cid))


def load_saved_trace(root: Path | None, identity: str) -> dict[str, Any] | None:
    text = str(identity or "").strip()
    if not text or root is None or ".." in text.replace("\\", "/"):
        return None
    name = Path(text.replace("\\", "/")).name
    if not name or name in {".", ".."}:
        return None
    if not name.endswith(".json"):
        name = f"{name}.json"
    return read_json_object(Path(root) / TRACE_REL / name)


def resolve_trace(root: Path | None, identity: str) -> dict[str, Any] | None:
    cid = str(identity or "").strip()
    live = GUI_RING.get(cid) or MCP_RING.get(cid)
    if live is not None:
        return live
    found = load_saved_trace(root, cid)
    if found is not None:
        return found
    extra = discovered_hive_root(root)
    if extra is not None:
        return load_saved_trace(extra, cid)
    return None


def compare_traces(baseline: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    base_ok = bool(baseline.get("ok"))
    cur_ok = bool(current.get("ok"))
    base_speak = baseline.get("speak_now")
    cur_speak = current.get("speak_now")
    base_listen = baseline.get("listening")
    cur_listen = current.get("listening")
    speak_regressed = base_speak is True and cur_speak is False
    listen_regressed = base_listen is True and cur_listen is False
    duration_only = (
        span_names(baseline) == span_names(current)
        and base_ok == cur_ok
        and base_speak == cur_speak
        and base_listen == cur_listen
        and baseline.get("duration_ms") != current.get("duration_ms")
    )
    improved = False
    if cur_ok and base_ok and not speak_regressed and not listen_regressed and not duration_only:
        improved = span_names(baseline) != span_names(current)
    return {
        "ok": True,
        "baseline_ok": base_ok,
        "current_ok": cur_ok,
        "duration_ms": {
            "baseline": baseline.get("duration_ms"),
            "current": current.get("duration_ms"),
        },
        "span_names": {"baseline": span_names(baseline), "current": span_names(current)},
        "speak_now": {"baseline": base_speak, "current": cur_speak},
        "listening": {"baseline": base_listen, "current": cur_listen},
        "improved": improved,
    }
