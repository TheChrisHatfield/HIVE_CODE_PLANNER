"""hive-pager: one program for agent-to-agent paging (spec agents-cm-pager).

Store: .hive/pager/ (per-slot append-only mailboxes, cursors, notify and heartbeat flags, pager.log).
Every state change is an appended record; a page's state is its latest record. Stdlib only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

try:  # Windows lock
    import msvcrt
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None
try:  # POSIX lock
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

# Single source of defaults (plan section 2, spec Defaults table).
DEFAULTS: dict[str, int] = {
    "ack_within_s": 120,
    "repage_every_s": 180,
    "escalate_after": 3,
    "hop_limit": 20,
    "wake_rate": 10,
    "depth_limit": 50,
    "body_cap_bytes": 8192,
    "daily_wake_budget": 200,
    "archive_review_mb": 50,
}
RATE_WINDOW_S = 600  # wake_rate is per 10 minutes
HEARTBEAT_STALE_S = 60
CONFIG_NAME = "hive-pager.toml"
STORE_SUBDIR = Path(".hive") / "pager"
OPERATOR_SLOT = "operator"  # reserved; escalations and reports (R46, R58)
ARCHIVE_SLOT = "archive"  # reserved; holds imported legacy lines
RESERVED = (OPERATOR_SLOT, ARCHIVE_SLOT)
_SLOT_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
SCHEMA_VERSION = 1
LOCK_WAIT_S = 5.0  # bounded retry for the per-slot lock (R3)
RECORD_KINDS = frozenset({"page", "reply", "ping", "repage", "escalation", "cancel", "release",
                          "retarget", "close", "legacy"})
RECORD_STATUSES = frozenset({"queued", "pending", "delivered", "acked", "overdue", "escalated", "blocked", "cancelled"})
OPEN_STATES = frozenset({"queued", "pending", "delivered", "overdue", "escalated", "blocked"})
TRUST_TIERS = frozenset({"human", "agent", "system"})
PAGE_FIELDS = ("from", "to", "kind", "thread", "reply_to", "after", "ack_by", "repage_count", "trust", "task", "body")
EXIT_OK, EXIT_REFUSED, EXIT_TIMEOUT = 0, 1, 3


class PagerError(Exception):
    """A refusal with a message for the operator. Maps to exit code 1."""


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(when: dt.datetime) -> str:
    return when.isoformat(timespec="microseconds")


def _parse(text: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(text) if text else None


def store_paths(root: Path) -> dict[str, Path]:
    """Paths of the data directory (plan section 1). Nothing is created here."""
    store = root / STORE_SUBDIR
    return {"store": store, "slots": store / "slots", "pager_log": store / "pager.log",
            "archive": store / "archive" / "AGENTS_CM.md"}


def ensure_store(root: Path) -> dict[str, Path]:
    paths = store_paths(root)
    paths["slots"].mkdir(parents=True, exist_ok=True)
    paths["archive"].parent.mkdir(parents=True, exist_ok=True)
    return paths


def _check_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise PagerError(f"timing.{name} must be a positive integer, got {value!r}")
    return value


def _check_slot_name(name: str) -> str:
    if not _SLOT_RE.match(name):
        raise PagerError(f"slot name {name!r} must match {_SLOT_RE.pattern}")
    return name


def parse_config(data: dict) -> dict:
    """Validate a parsed TOML document. Returns timing (merged with defaults) and slots."""
    timing = dict(DEFAULTS)
    for key, value in (data.get("timing") or {}).items():
        if key not in DEFAULTS:
            raise PagerError(f"unknown timing key {key!r}")
        timing[key] = _check_int(key, value)
    slots: dict[str, dict] = {r: {"aliases": [], "display": r.title()} for r in RESERVED}
    seen_names: dict[str, str] = {r: r for r in RESERVED}  # alias or name -> canonical slot
    for name, body in (data.get("slots") or {}).items():
        _check_slot_name(name)
        if name in RESERVED:
            raise PagerError(f"the {name} slot is reserved and cannot be configured")
        if not isinstance(body, dict):
            raise PagerError(f"slots.{name} must be a table")
        aliases = body.get("aliases", [])
        if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
            raise PagerError(f"slots.{name}.aliases must be a list of strings")
        display = body.get("display", name)
        if not isinstance(display, str):
            raise PagerError(f"slots.{name}.display must be a string")
        for key in [name, *aliases]:
            owner = seen_names.get(key)
            if owner is not None:
                raise PagerError(f"{key!r} is already used by slot {owner!r}")
            seen_names[key] = name
        slots[name] = {"aliases": list(aliases), "display": display}
    return {"timing": timing, "slots": slots, "_names": seen_names}


def load_config(root: Path) -> dict:
    """Load hive-pager.toml from the project root. Missing file means defaults and the reserved slots."""
    path = root / CONFIG_NAME
    if not path.exists():
        return parse_config({})
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise PagerError(f"cannot read {CONFIG_NAME}: {exc}") from exc
    return parse_config(data)


def resolve_slot(config: dict, name: str) -> str:
    """Canonical slot for a name or alias. Unknown names are refused (R11)."""
    canonical = config["_names"].get(name)
    if canonical is None:
        raise PagerError(f"unknown slot {name!r}; configure it in {CONFIG_NAME}")
    return canonical


def _public(config: dict) -> dict:
    return {"timing": config["timing"], "slots": config["slots"]}


def slot_mailbox(root: Path, slot: str) -> Path:
    return store_paths(root)["slots"] / f"{slot}.jsonl"


def _state_file(root: Path, slot: str, suffix: str) -> Path:
    return store_paths(root)["slots"] / f"{slot}.{suffix}"


def _log(root: Path, event: str, **fields) -> None:
    """Append one audit line to pager.log (R2: every page, ack, re-page, escalation)."""
    line = json.dumps({"ts": _iso(_now()), "event": event, **fields}, ensure_ascii=False)
    with open(ensure_store(root)["pager_log"], "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


# --- locking ---------------------------------------------------------------------


def _lock_once(fd: int) -> None:
    if msvcrt is not None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:  # pragma: no cover - POSIX
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(fd: int) -> None:
    if msvcrt is not None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:  # pragma: no cover - POSIX
        fcntl.flock(fd, fcntl.LOCK_UN)


def _acquire(fd: int, what: str) -> None:
    """Exclusive lock with bounded retry (R3). Refuses rather than waiting forever."""
    deadline = time.monotonic() + LOCK_WAIT_S
    while True:
        try:
            _lock_once(fd)
            return
        except OSError:
            if time.monotonic() >= deadline:
                raise PagerError(f"{what} is locked by another writer; retry") from None
            time.sleep(0.05)


@contextmanager
def _slot_lock(root: Path, slot: str) -> Iterator[None]:
    lock_fd = os.open(ensure_store(root)["slots"] / f"{slot}.lock", os.O_RDWR | os.O_CREAT)
    try:
        _acquire(lock_fd, f"slot {slot!r}")
        try:
            yield
        finally:
            _unlock(lock_fd)
    finally:
        os.close(lock_fd)


# --- mailbox I/O -----------------------------------------------------------------


def read_slot(path: Path) -> tuple[list[dict], int]:
    """Parse a mailbox. Returns (records, valid_length_in_bytes).

    A torn final line (no newline, or not JSON) is skipped and reported through
    valid_length < file size. A corrupt line before the last one refuses the slot (R61).
    """
    if not path.exists():
        return [], 0
    raw = path.read_bytes()
    valid_length = raw.rfind(b"\n") + 1  # bytes up to and including the last newline
    records: list[dict] = []
    body = raw[:valid_length].split(b"\n")[:-1] if valid_length else []
    for index, line in enumerate(body, 1):
        try:
            records.append(json.loads(line.decode("utf-8")))
        except (ValueError, UnicodeDecodeError) as exc:
            raise PagerError(f"{path.name}: corrupt record on line {index}; writes to this slot are refused") from exc
    return records, valid_length


def _write_line(path: Path, valid_length: int, line: bytes) -> None:
    """Truncate any torn tail, append one line, fsync. On failure nothing partial is kept."""
    mode = "r+b" if path.exists() else "w+b"
    with open(path, mode) as fh:
        fh.truncate(valid_length)
        fh.seek(valid_length)
        try:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())
        except OSError as exc:
            try:
                fh.truncate(valid_length)
            except OSError:
                pass
            raise PagerError(f"write refused: {exc}") from exc


def _append_unlocked(root: Path, slot: str, fields: dict) -> dict:
    """Append one record. The caller must hold the slot lock. An explicit id joins a page's history."""
    if fields.get("kind") not in RECORD_KINDS:
        raise PagerError(f"kind must be one of {sorted(RECORD_KINDS)}")
    if fields.get("status") not in RECORD_STATUSES:
        raise PagerError(f"status must be one of {sorted(RECORD_STATUSES)}")
    mailbox = slot_mailbox(root, slot)
    records, valid_length = read_slot(mailbox)
    seq = max((int(r.get("seq", 0)) for r in records), default=0) + 1
    record = {"v": SCHEMA_VERSION, "seq": seq, "id": uuid.uuid4().hex[:12], "ts_utc": _iso(_now()), **fields}
    line = (json.dumps(record, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
    _write_line(mailbox, valid_length, line)
    return record


def append_record(root: Path, slot: str, fields: dict) -> dict:
    """Append one record to a slot's mailbox under lock. Returns the stored record (R2, R3)."""
    ensure_store(root)
    with _slot_lock(root, slot):
        return _append_unlocked(root, slot, fields)


UNREAD_STATES = frozenset({"pending", "overdue", "escalated"})  # never waited on: still unread, even after re-page or escalation


def _created(records: list[dict]) -> dict[str, int]:
    """A page's position in its slot: the seq of its first record (its state changes keep this)."""
    created: dict[str, int] = {}
    for rec in records:
        created[rec["id"]] = min(created.get(rec["id"], rec["seq"]), rec["seq"])
    return created


def latest_states(records: list[dict]) -> dict[str, dict]:
    """Latest record per page id. The mailbox is the only source of state (R2)."""
    latest: dict[str, dict] = {}
    for rec in sorted(records, key=lambda r: r["seq"]):
        latest[rec["id"]] = rec
    return latest


def _all_records(root: Path) -> list[tuple[str, dict]]:
    """Every record of every mailbox, including slots removed from the config (R54)."""
    out: list[tuple[str, dict]] = []
    slots_dir = ensure_store(root)["slots"]
    for mailbox in sorted(slots_dir.glob("*.jsonl")):
        records, _ = read_slot(mailbox)
        out.extend((mailbox.stem, rec) for rec in records)
    return out


def _global_latest(root: Path) -> dict[str, tuple[str, dict]]:
    """Latest (slot, record) per page id across all slots, ordered by time then seq."""
    latest: dict[str, tuple[str, dict]] = {}
    for slot, rec in sorted(_all_records(root), key=lambda p: (p[1]["ts_utc"], p[1]["seq"])):
        latest[rec["id"]] = (slot, rec)
    return latest


def _write_small(path: Path, text: str) -> None:
    """Replace a small flag file. Windows refuses a replace while a reader holds the file open,
    so retry briefly, then fall back to an in-place write rather than failing the caller."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    for _ in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.05)
    tmp.unlink(missing_ok=True)
    path.write_text(text, encoding="utf-8")


def read_cursor(root: Path, slot: str) -> int:
    try:
        return int(_state_file(root, slot, "cursor").read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


def _resolve(root: Path, name: str) -> tuple[dict, str]:
    config = load_config(root)
    return config, resolve_slot(config, name)


def _notify(root: Path, slot: str, seq: int) -> None:
    """Notify flag: the watcher and stop hook read it (R37). The operator slot never wakes (R58)."""
    if slot != OPERATOR_SLOT:
        _write_small(_state_file(root, slot, "notify"), str(seq))


def _transition(root: Path, slot: str, rec: dict, status: str, **over) -> dict:
    """Append a new state for an existing page: same id, same fields, new status."""
    fields = {k: rec.get(k) for k in PAGE_FIELDS}
    fields.update(id=rec["id"], status=status, **over)
    record = append_record(root, slot, fields)
    if status == "pending":
        _notify(root, slot, record["seq"])
    return record


def _lookup(root: Path, page_id: str) -> tuple[str, dict]:
    found = _global_latest(root).get(page_id)
    if found is None:
        raise PagerError(f"no page with id {page_id!r}")
    return found


# --- wake limits (R39, R49, R51) ------------------------------------------------


def _wake_allowed(root: Path, slot: str, timing: dict, now: dt.datetime) -> bool:
    """Per-slot rate window and daily budget. Over-limit pages are deferred, not dropped (R49)."""
    if slot == OPERATOR_SLOT:
        return True
    records, _ = read_slot(slot_mailbox(root, slot))
    window_start = now - dt.timedelta(seconds=RATE_WINDOW_S)
    recent = sum(1 for r in records if r["status"] == "pending" and _parse(r["ts_utc"]) >= window_start)
    if recent >= timing["wake_rate"]:
        return False
    today = now.date()
    daily = sum(1 for _, r in _all_records(root)
                if r["status"] == "pending" and _parse(r["ts_utc"]).date() == today)
    return daily < timing["daily_wake_budget"]


def _promote_ready(root: Path, config: dict, now: dt.datetime) -> int:
    """Promote queued pages whose dependency is acked or whose wake window reopened (R23, R49)."""
    latest = _global_latest(root)
    promoted = 0
    for page_id, (slot, rec) in latest.items():
        if rec["status"] != "queued":
            continue
        if rec.get("after"):
            dep = latest.get(rec["after"])
            if dep is None or dep[1]["status"] != "acked":
                continue
        if not _wake_allowed(root, slot, config["timing"], now):
            continue
        ack_by = _iso(now + dt.timedelta(seconds=config["timing"]["ack_within_s"]))
        _transition(root, slot, rec, "pending", ack_by=ack_by)
        _log(root, "promote", id=page_id, slot=slot)
        promoted += 1
    return promoted


def _block_dependents(root: Path, page_id: str) -> list[str]:
    """Dependents of a cancelled or escalated page become blocked (R27, R47)."""
    blocked = []
    for dep_id, (slot, rec) in _global_latest(root).items():
        if rec.get("after") == page_id and rec["status"] in ("queued", "pending", "delivered", "overdue"):
            _transition(root, slot, rec, "blocked")
            blocked.append(dep_id)
    return blocked


def _closed(root: Path, thread: str) -> bool:
    return any(r.get("kind") == "close" and r.get("thread") == thread for _, r in _all_records(root))


def _hops(root: Path, thread: str) -> int:
    return len({r["id"] for _, r in _all_records(root) if r.get("thread") == thread})


def _escalate(root: Path, text: str, *, thread: str | None = None) -> dict:
    """Write an escalation page to the operator slot (R46). Never wakes anyone (R58)."""
    return append_record(root, OPERATOR_SLOT, {
        "from": OPERATOR_SLOT, "to": OPERATOR_SLOT, "kind": "escalation", "status": "pending",
        "thread": thread, "reply_to": None, "after": None, "ack_by": None, "repage_count": 0,
        "trust": "system", "task": None, "body": text,
    })


# --- paging commands (T3, T5, T7, T9a-f, T10) -----------------------------------


def page(root: Path, to: str, sender: str, body: str, *, kind: str = "page",
         ack_within: int | None = None, reply_to: str | None = None, after: str | None = None,
         trust: str = "agent", operator_confirm: bool = False, task: str | None = None) -> dict:
    """Send a page (R22). Writes the record under lock, then the notify flag. Refusals write nothing."""
    config = load_config(root)
    timing = config["timing"]
    to_slot = resolve_slot(config, to)
    from_slot = resolve_slot(config, sender)
    if trust not in TRUST_TIERS:
        raise PagerError(f"trust must be one of {sorted(TRUST_TIERS)}")
    if trust == "human" and not operator_confirm:
        raise PagerError("trust=human needs --operator-confirm")
    if kind not in ("page", "ping", "reply"):
        raise PagerError("kind must be page, ping, or reply")
    if kind == "ping":
        body = ""  # ack-only liveness page (R44)
    size = len(body.encode("utf-8"))
    if size > DEFAULTS["body_cap_bytes"]:
        raise PagerError(f"body is {size} bytes; cap is {DEFAULTS['body_cap_bytes']}")
    within = timing["ack_within_s"] if ack_within is None else ack_within
    if within <= 0:
        raise PagerError("ack_within must be a positive number of seconds")
    now = _now()
    page_id = uuid.uuid4().hex[:12]
    thread = page_id
    if reply_to:
        _, parent = _lookup(root, reply_to)
        thread = parent.get("thread") or parent["id"]
        kind = "reply"
    if _closed(root, thread):
        raise PagerError(f"thread {thread} is closed")
    if _hops(root, thread) >= timing["hop_limit"]:
        _escalate(root, f"thread {thread} reached its hop limit; thread paused", thread=thread)
        _log(root, "hop_limit", thread=thread)
        raise PagerError(f"thread {thread} reached its hop limit ({timing['hop_limit']}); escalated to operator")
    if after:
        _lookup(root, after)
    deferred = after is not None or not _wake_allowed(root, to_slot, timing, now)
    status = "queued" if deferred else "pending"
    ack_by = None if deferred else _iso(now + dt.timedelta(seconds=within))
    fields = {"id": page_id, "from": from_slot, "to": to_slot, "kind": kind, "status": status,
              "thread": thread, "reply_to": reply_to, "after": after, "ack_by": ack_by, "repage_count": 0,
              "trust": trust, "task": task, "body": body}
    with _slot_lock(root, to_slot):
        depth = sum(1 for r in latest_states(read_slot(slot_mailbox(root, to_slot))[0]).values()
                    if r["status"] in OPEN_STATES)
        if depth >= timing["depth_limit"]:
            raise PagerError(f"slot {to_slot!r} is at its depth limit ({timing['depth_limit']}); nothing written")
        record = _append_unlocked(root, to_slot, fields)
    if status == "pending":
        _notify(root, to_slot, record["seq"])
    _log(root, "page", id=page_id, to=to_slot, status=status)
    return record


def ack(root: Path, name: str, upto: int) -> list[dict]:
    """Mark open pages through seq `upto` as handled (R53). Refuses pages not yet read or blocked."""
    config, slot = _resolve(root, name)
    with _slot_lock(root, slot):
        records, _ = read_slot(slot_mailbox(root, slot))
        cursor = read_cursor(root, slot)
        latest = list(latest_states(records).values())
        created = {}  # a page's position is its first record's seq, not its latest state's (R53)
        for rec in records:
            created[rec["id"]] = min(created.get(rec["id"], rec["seq"]), rec["seq"])
        blocking = [r for r in latest if created[r["id"]] <= upto and (
            r["status"] in ("queued", "blocked") or (r["status"] == "pending" and created[r["id"]] > cursor))]
        if blocking:
            ids = ", ".join(sorted(r["id"] for r in blocking))
            raise PagerError(f"refused: pages not yet read or blocked through seq {upto}: {ids}")
        targets = sorted((r for r in latest if created[r["id"]] <= upto and r["status"] in OPEN_STATES - {"queued", "blocked"}),
                         key=lambda r: r["seq"])
        acked = [_append_unlocked(root, slot, {**{k: r.get(k) for k in PAGE_FIELDS}, "id": r["id"],
                                               "status": "acked", "ack_by": None}) for r in targets]
    for rec in acked:
        _log(root, "ack", id=rec["id"], slot=slot)
    _promote_ready(root, config, _now())
    return acked


def wait(root: Path, name: str, timeout: float) -> list[dict]:
    """Block until new pages arrive, then return them and advance the read cursor (R4, R5, R23).

    Returns an empty list on timeout. Pages are returned in seq order, one per page id (R38).
    """
    _, slot = _resolve(root, name)
    deadline = time.monotonic() + timeout
    while True:
        with _slot_lock(root, slot):
            records, _ = read_slot(slot_mailbox(root, slot))
            cursor = read_cursor(root, slot)
            created = _created(records)
            fresh = sorted((r for r in latest_states(records).values()
                            if created[r["id"]] > cursor and r["status"] in UNREAD_STATES), key=lambda r: r["seq"])
            if fresh:
                _write_small(_state_file(root, slot, "cursor"), str(max(created[r["id"]] for r in fresh)))
                return _unique(fresh)
        if time.monotonic() >= deadline:
            return []
        time.sleep(0.2)


def wait_reply(root: Path, name: str, page_id: str, timeout: float) -> list[dict]:
    """Block until a reply to page_id arrives on this slot. The read cursor is not moved (R25, R4)."""
    _, slot = _resolve(root, name)
    deadline = time.monotonic() + timeout
    while True:
        records, _ = read_slot(slot_mailbox(root, slot))
        replies = [r for r in records if r.get("reply_to") == page_id and r["status"] == "pending"]
        if replies:
            return _unique(sorted(replies, key=lambda r: r["seq"]))
        if time.monotonic() >= deadline:
            return []
        time.sleep(0.2)


def _unique(records: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out = []
    for rec in records:
        if rec["id"] not in seen:
            seen.add(rec["id"])
            out.append(rec)
    return out


def read_open(root: Path, name: str) -> list[dict]:
    """Open pages for the slot. Does not move the read cursor (R5, R52)."""
    _, slot = _resolve(root, name)
    records, _ = read_slot(slot_mailbox(root, slot))
    open_pages = [r for r in latest_states(records).values() if r["status"] in OPEN_STATES]
    return sorted(open_pages, key=lambda r: r["seq"])


def cancel(root: Path, page_id: str) -> dict:
    """Cancel a page; its dependents become blocked (R47)."""
    slot, rec = _lookup(root, page_id)
    if rec["status"] in ("acked", "cancelled"):
        raise PagerError(f"page {page_id} is already {rec['status']}")
    done = _transition(root, slot, rec, "cancelled")
    blocked = _block_dependents(root, page_id)
    _log(root, "cancel", id=page_id, blocked=blocked)
    return {"cancelled": done["id"], "blocked": blocked}


def release(root: Path, page_id: str) -> dict:
    """Clear blocked on a page whose dependency is now acked (R57)."""
    config = load_config(root)
    slot, rec = _lookup(root, page_id)
    if rec["status"] != "blocked":
        raise PagerError(f"page {page_id} is {rec['status']}, not blocked")
    _transition(root, slot, rec, "queued")
    _promote_ready(root, config, _now())
    return {"released": page_id, "status": _lookup(root, page_id)[1]["status"]}


def retarget(root: Path, page_id: str, to: str) -> dict:
    """Move a queued or blocked page to another registered slot; trust is kept (R57)."""
    config = load_config(root)
    new_slot = resolve_slot(config, to)
    slot, rec = _lookup(root, page_id)
    if rec["status"] not in ("queued", "blocked"):
        raise PagerError(f"page {page_id} is {rec['status']}; only queued or blocked pages move")
    _transition(root, slot, rec, "cancelled", kind="retarget", body=f"retargeted to {new_slot}")
    moved = append_record(root, new_slot, {**{k: rec.get(k) for k in PAGE_FIELDS}, "to": new_slot,
                                           "id": page_id, "status": rec["status"]})
    _log(root, "retarget", id=page_id, to=new_slot)
    return {"retargeted": page_id, "to": new_slot, "seq": moved["seq"]}


def close_thread(root: Path, thread: str) -> dict:
    """End a thread; later pages on it are refused (R48)."""
    config = load_config(root)
    record = append_record(root, OPERATOR_SLOT, {"from": OPERATOR_SLOT, "to": OPERATOR_SLOT, "kind": "close",
                                                 "status": "cancelled", "thread": thread, "reply_to": None,
                                                 "after": None, "ack_by": None, "repage_count": 0,
                                                 "trust": "system", "task": None, "body": "thread closed"})
    _log(root, "close", thread=thread)
    _ = config
    return {"closed": thread, "seq": record["seq"]}


def status(root: Path, name: str | None = None) -> dict:
    """Per-slot summary: cursor, unread, open, overdue, offline (R64), queued; plus daemon heartbeat (R50)."""
    config = load_config(root)
    now = _now()
    slots = [resolve_slot(config, name)] if name else sorted(config["slots"])
    rows = []
    for slot in slots:
        records, _ = read_slot(slot_mailbox(root, slot))
        latest = latest_states(records).values()
        cursor = read_cursor(root, slot)
        created = _created(records)
        overdue = sum(1 for r in latest if r["status"] in ("pending", "overdue", "delivered")
                      and r.get("ack_by") and _parse(r["ack_by"]) < now)
        beat = _read_beat(root, slot, "heartbeat")
        rows.append({
            "slot": slot, "cursor": cursor,
            "unread": sum(1 for r in latest if created[r["id"]] > cursor and r["status"] in UNREAD_STATES),
            "open": sum(1 for r in latest if r["status"] in OPEN_STATES),
            "queued": sum(1 for r in latest if r["status"] == "queued"),
            "overdue": overdue,
            "offline": slot not in RESERVED and not _fresh(beat, now),
        })
    return {"slots": rows, "daemon": {"heartbeat": _read_beat(root, "daemon", "heartbeat") and "present",
                                      "alive": _fresh(_read_beat(root, "daemon", "heartbeat"), now)}}


def _read_beat(root: Path, slot: str, suffix: str) -> str | None:
    try:
        return _state_file(root, slot, suffix).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _fresh(beat: str | None, now: dt.datetime) -> bool:
    when = _parse(beat)
    return when is not None and (now - when).total_seconds() < HEARTBEAT_STALE_S


def _beat(root: Path, slot: str, suffix: str) -> None:
    try:
        _write_small(_state_file(root, slot, suffix), _iso(_now()))
    except OSError:
        pass  # a missed heartbeat is reported as offline by status; it must not kill the watcher


# --- daemon and watcher (T6, T19, T21m, T21g) ------------------------------------


def watch(root: Path, name: str, timeout: float, emit=None) -> int:
    """Print one PAGE line per new page (or re-page) for the slot until timeout (T19, R37, R38).

    Starts from the newest existing record, so pages sent before the watch began are not announced.
    The watcher does not move the read cursor: the agent still calls wait to take the page.
    Each loop writes the slot's heartbeat so status can show the watcher is alive (R64).
    """
    _, slot = _resolve(root, name)
    if emit is None:  # flush each line: a runtime reads the watcher as a live stream
        def emit(line: str) -> None:
            print(line, flush=True)
    records, _ = read_slot(slot_mailbox(root, slot))
    seen = max((r["seq"] for r in records), default=0)
    deadline = time.monotonic() + timeout
    announced = 0
    while time.monotonic() < deadline:
        _beat(root, slot, "heartbeat")
        records, _ = read_slot(slot_mailbox(root, slot))
        for rec in sorted((r for r in records if r["seq"] > seen), key=lambda r: r["seq"]):
            if rec["status"] == "pending" or (rec["kind"] == "repage" and rec["status"] == "overdue"):
                emit(f"PAGE {slot} seq={rec['seq']} id={rec['id']} from={rec['from']}")
                announced += 1
            seen = rec["seq"]
        time.sleep(0.2)
    return announced


def serve_once(root: Path, now: dt.datetime | None = None, procs: dict | None = None) -> dict:
    """One daemon cycle: reload config, block removed slots, promote, re-page or escalate, supervise watchers."""
    now = now or _now()
    ensure_store(root)
    try:
        config = load_config(root)
    except PagerError as exc:
        _log(root, "config_invalid", error=str(exc))  # last valid config stays in force (R63)
        return {"config": "invalid", "error": str(exc)}
    timing = config["timing"]
    report = {"repaged": 0, "escalated": 0, "blocked": 0, "promoted": 0, "restarted": []}
    known = set(config["slots"])
    for mailbox in sorted(ensure_store(root)["slots"].glob("*.jsonl")):
        slot = mailbox.stem
        if slot in known:
            continue
        for rec in latest_states(read_slot(mailbox)[0]).values():  # removed slot (R54)
            if rec["status"] in OPEN_STATES:
                _transition(root, slot, rec, "blocked")
                report["blocked"] += 1
                _log(root, "blocked_removed_slot", id=rec["id"], slot=slot)
    report["promoted"] = _promote_ready(root, config, now)
    for slot in sorted(known - set(RESERVED)):
        records, _ = read_slot(slot_mailbox(root, slot))
        for rec in latest_states(records).values():
            if rec["status"] not in ("pending", "overdue", "delivered") or not rec.get("ack_by"):
                continue
            last = _parse(rec["ts_utc"]) if rec["repage_count"] else _parse(rec["ack_by"])
            if now < last + dt.timedelta(seconds=0 if rec["repage_count"] == 0 else timing["repage_every_s"]):
                continue
            if rec["repage_count"] >= timing["escalate_after"]:
                _transition(root, slot, rec, "escalated")
                _escalate(root, f"page {rec['id']} to {slot} unacked after {rec['repage_count']} re-pages")
                _block_dependents(root, rec["id"])
                report["escalated"] += 1
                _log(root, "escalation", id=rec["id"], slot=slot)
            else:
                repaged = _transition(root, slot, rec, "overdue", repage_count=rec["repage_count"] + 1)
                _notify(root, slot, repaged["seq"])
                report["repaged"] += 1
                _log(root, "repage", id=rec["id"], slot=slot, count=repaged["repage_count"])
    if procs is not None:
        has_open = {slot for slot in known - set(RESERVED)
                    if any(r["status"] in OPEN_STATES for r in latest_states(read_slot(slot_mailbox(root, slot))[0]).values())}
        for slot in sorted(has_open):  # supervise only slots that have pages waiting (R55)
            proc = procs.get(slot)
            if proc is not None and proc.poll() is None:
                continue
            if _fresh(_read_beat(root, slot, "heartbeat"), now):
                continue
            log_path = store_paths(root)["store"] / f"watch-{slot}.log"
            with open(log_path, "ab") as out:
                procs[slot] = subprocess.Popen(
                    [sys.executable, "-m", "hive_planner.pager", "--root", str(root), "watch", slot,
                     "--timeout", "86400"], stdout=out, stderr=subprocess.STDOUT)
            report["restarted"].append(slot)
            _log(root, "watcher_restart", slot=slot)
    _beat(root, "daemon", "heartbeat")
    return report


def serve(root: Path, interval: float = 5.0, max_cycles: int | None = None) -> int:
    """Long-running daemon (T6). Only one runs at a time (R50): it holds daemon.lock."""
    paths = ensure_store(root)
    lock_fd = os.open(paths["store"] / "daemon.lock", os.O_RDWR | os.O_CREAT)
    try:
        _acquire(lock_fd, "daemon")
    except PagerError as exc:
        os.close(lock_fd)
        raise PagerError("another daemon is running (daemon.lock is held)") from exc
    procs: dict = {}
    cycles = 0
    try:
        while max_cycles is None or cycles < max_cycles:
            serve_once(root, procs=procs)
            cycles += 1
            time.sleep(interval)
    finally:
        _unlock(lock_fd)
        os.close(lock_fd)
    return cycles


# --- archive and import (T11, T12) -----------------------------------------------

_LEGACY_RE = re.compile(r"^TO:([^\s|]+)\s*\|\s*FROM:([^\s|]+)\s*\|\s*([^|]*)\|\s*(.*)$")


def archive(root: Path) -> dict:
    """Regenerate archive/AGENTS_CM.md from every mailbox (R16). Read-only with respect to state."""
    paths = ensure_store(root)
    lines = []
    records = sorted(_all_records(root), key=lambda p: (p[1]["ts_utc"], p[1]["seq"]))
    for slot, rec in records:
        lines.append(f"{rec['ts_utc']} TO:{rec['to']} | FROM:{rec['from']} | {rec['kind']} {rec['status']} | {rec['body']}")
    text = "\n".join(lines) + ("\n" if lines else "")
    _write_small(paths["archive"], text)
    size_mb = len(text.encode("utf-8")) / (1024 * 1024)
    warn = size_mb > DEFAULTS["archive_review_mb"]
    return {"path": str(paths["archive"]), "records": len(lines), "size_mb": round(size_mb, 3), "review": warn}


def import_legacy(root: Path, source: Path) -> dict:
    """One-time import of an AGENTS_CM.md file into the archive slot (T12). Unparsed lines kept as legacy."""
    parsed = unparsed = 0
    for raw in source.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        match = _LEGACY_RE.match(line)
        if match:
            to, sender, task, body = match.groups()
            body_text = body.strip()
            kind_task = task.strip() or None
            parsed += 1
        else:
            to, sender, kind_task, body_text = ARCHIVE_SLOT, ARCHIVE_SLOT, None, line
            unparsed += 1
        append_record(root, ARCHIVE_SLOT, {"from": sender if match else ARCHIVE_SLOT, "to": to if match else ARCHIVE_SLOT,
                                           "kind": "legacy", "status": "acked", "thread": None, "reply_to": None,
                                           "after": None, "ack_by": None, "repage_count": 0, "trust": "system",
                                           "task": kind_task, "body": body_text})
    return {"parsed": parsed, "unparsed": unparsed}


# --- CLI -------------------------------------------------------------------------


def _slot_for_cli(args: argparse.Namespace) -> str:
    """Slot binding (R56): read, wait, and ack default to HIVE_PAGER_SLOT and may not reach another slot."""
    bound = os.environ.get("HIVE_PAGER_SLOT", "").strip()
    given = getattr(args, "slot", None)
    if not bound:
        if given is None:
            raise PagerError("HIVE_PAGER_SLOT is not set; name the slot or set the variable")
        return given
    if given is None:
        return bound
    if given != bound:
        raise PagerError(f"HIVE_PAGER_SLOT is {bound!r}; this session may not use slot {given!r}")
    return given


def _emit(args: argparse.Namespace, ok: bool, payload: dict) -> None:
    if args.json:
        print(json.dumps({"ok": ok, **payload}))
    else:
        print(json.dumps(payload, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hive-pager", description="Agent-to-agent paging.")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="project root (default: cwd)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("slots", help="list configured slots and aliases")
    resolve = sub.add_parser("resolve", help="resolve a slot name or alias")
    resolve.add_argument("name")
    page_p = sub.add_parser("page", help="send a page to a slot")
    page_p.add_argument("to")
    page_p.add_argument("--from", dest="sender", required=True)
    page_p.add_argument("--body", default="")
    page_p.add_argument("--kind", default="page", choices=("page", "ping", "reply"))
    page_p.add_argument("--ack-within", type=int)
    page_p.add_argument("--reply-to")
    page_p.add_argument("--after")
    page_p.add_argument("--trust", default="agent", choices=sorted(TRUST_TIERS))
    page_p.add_argument("--operator-confirm", action="store_true")
    page_p.add_argument("--task")
    for name in ("wait", "read"):
        p = sub.add_parser(name, help="wait for new pages" if name == "wait" else "list open pages (no cursor move)")
        p.add_argument("slot", nargs="?")
        if name == "wait":
            p.add_argument("--timeout", type=float, default=60.0)
    reply_p = sub.add_parser("wait-reply", help="wait for a reply to a page (cursor unchanged)")
    reply_p.add_argument("slot", nargs="?")
    reply_p.add_argument("--id", dest="page_id", required=True)
    reply_p.add_argument("--timeout", type=float, default=60.0)
    ack_p = sub.add_parser("ack", help="mark pages through seq as handled")
    ack_p.add_argument("slot", nargs="?")
    ack_p.add_argument("--upto", type=int, required=True)
    watch_p = sub.add_parser("watch", help="print a PAGE line for each new page (notify path)")
    watch_p.add_argument("slot")
    watch_p.add_argument("--timeout", type=float, default=3600.0)
    serve_p = sub.add_parser("serve", help="daemon: re-page, escalate, supervise watchers")
    serve_p.add_argument("--interval", type=float, default=5.0)
    serve_p.add_argument("--cycles", type=int, default=None)
    cancel_p = sub.add_parser("cancel", help="cancel a page; dependents become blocked")
    cancel_p.add_argument("id")
    release_p = sub.add_parser("release", help="clear blocked on a page")
    release_p.add_argument("id")
    retarget_p = sub.add_parser("retarget", help="move a queued or blocked page to another slot")
    retarget_p.add_argument("id")
    retarget_p.add_argument("--to", required=True)
    close_p = sub.add_parser("close", help="close a thread")
    close_p.add_argument("thread")
    status_p = sub.add_parser("status", help="cursor, unread, open, overdue, offline counts")
    status_p.add_argument("slot", nargs="?")
    sub.add_parser("archive", help="regenerate archive/AGENTS_CM.md")
    import_p = sub.add_parser("import", help="one-time import of an AGENTS_CM.md file")
    import_p.add_argument("file", type=Path)
    args = parser.parse_args(argv)
    root = args.root
    try:
        if args.command == "slots":
            payload = _public(load_config(root))
        elif args.command == "resolve":
            payload = {"slot": _resolve(root, args.name)[1]}
        elif args.command == "page":
            payload = {"record": page(root, args.to, args.sender, args.body, kind=args.kind,
                                      ack_within=args.ack_within, reply_to=args.reply_to, after=args.after,
                                      trust=args.trust, operator_confirm=args.operator_confirm, task=args.task)}
        elif args.command in ("wait", "read", "wait-reply", "ack"):
            slot = _slot_for_cli(args)
            if args.command == "wait":
                pages = wait(root, slot, args.timeout)
                if not pages:
                    _emit(args, False, {"timeout": True, "pages": []})
                    return EXIT_TIMEOUT
                payload = {"pages": pages, "untrusted": True}
            elif args.command == "read":
                payload = {"pages": read_open(root, slot), "untrusted": True}
            elif args.command == "wait-reply":
                replies = wait_reply(root, slot, args.page_id, args.timeout)
                if not replies:
                    _emit(args, False, {"timeout": True, "replies": []})
                    return EXIT_TIMEOUT
                payload = {"replies": replies, "untrusted": True}
            else:
                payload = {"acked": ack(root, slot, args.upto)}
        elif args.command == "watch":
            payload = {"announced": watch(root, args.slot, args.timeout)}
        elif args.command == "serve":
            payload = {"cycles": serve(root, args.interval, args.cycles)}
        elif args.command == "cancel":
            payload = cancel(root, args.id)
        elif args.command == "release":
            payload = release(root, args.id)
        elif args.command == "retarget":
            payload = retarget(root, args.id, args.to)
        elif args.command == "close":
            payload = close_thread(root, args.thread)
        elif args.command == "archive":
            payload = archive(root)
        elif args.command == "import":
            payload = import_legacy(root, args.file)
        else:
            payload = status(root, args.slot)
    except PagerError as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}))
        else:
            print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    _emit(args, True, payload)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
