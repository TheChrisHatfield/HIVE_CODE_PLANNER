"""Diagnostics for the pager daemon and for live tests.

Everything here writes to the same audit log the pager already keeps (`pager.log`), so one file tells the
whole story. Nothing here changes behaviour: console handlers log and then return False, which hands the
event to the default handling.

Records written:
  daemon_start    pid, parent pid, argv, cwd, python, processes sharing this console
  console_event   which console control event arrived (Ctrl+C, Ctrl+Break, close, logoff, shutdown) and
                  the processes attached to the console at that moment
  daemon_exit     why the loop ended: max_cycles, KeyboardInterrupt, SystemExit, or an exception with traceback
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

from hive_planner import pager

_CONSOLE_EVENTS = {0: "CTRL_C", 1: "CTRL_BREAK", 2: "CTRL_CLOSE", 5: "CTRL_LOGOFF", 6: "CTRL_SHUTDOWN"}
_handler_ref = None  # keep the ctypes callback alive for the life of the process


def _console_pids() -> list[int]:
    """Processes attached to this process's console (Windows). Empty when there is no console."""
    if os.name != "nt":
        return []
    import ctypes

    kernel = ctypes.WinDLL("kernel32")
    buf = (ctypes.c_ulong * 64)()
    count = kernel.GetConsoleProcessList(buf, 64)
    if count == 0 or count > 64:
        return []
    return [int(buf[i]) for i in range(min(count, 64))]


def _ppid() -> int | None:
    try:
        return os.getppid()
    except (AttributeError, OSError):
        return None


def _warn(what: str, exc: BaseException) -> None:
    """Diagnostics never change the daemon's behaviour: a failure is reported on stderr and otherwise ignored."""
    try:
        sys.stderr.write(f"pager diagnostics: {what} failed: {exc}\n")
    except Exception:  # noqa: BLE001 - nothing left to report to
        pass


def start(root: Path) -> None:
    """Record who started the daemon and install a console-event logger (Windows). Never raises."""
    try:
        _start(root)
    except Exception as exc:  # noqa: BLE001 - see _warn
        _warn("daemon_start", exc)


def _start(root: Path) -> None:
    pager._log(root, "daemon_start", pid=os.getpid(), ppid=_ppid(), argv=sys.argv, cwd=os.getcwd(),
               python=sys.executable, console_pids=_console_pids())
    if os.name != "nt":
        return
    import ctypes

    global _handler_ref
    handler_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_uint)

    def _on_console_event(event: int) -> bool:
        try:
            pager._log(root, "console_event", pid=os.getpid(), control=_CONSOLE_EVENTS.get(event, str(event)),
                       console_pids=_console_pids())
        except Exception:  # noqa: BLE001 - a logging failure must never change how the event is handled
            pass
        return False  # not handled here: the default handler still runs (Ctrl+C still stops the loop)

    _handler_ref = handler_type(_on_console_event)
    ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(_handler_ref, True)


def exit_reason(root: Path, reason: str, cycles: int, exc: BaseException | None = None) -> None:
    """Record why the daemon stopped. Never raises, so it can never replace the real stop reason."""
    try:
        fields = {"pid": os.getpid(), "reason": reason, "cycles": cycles}
        if exc is not None:
            fields["exception"] = type(exc).__name__
            fields["traceback"] = "".join(traceback.format_exception(exc))[-2000:]
        pager._log(root, "daemon_exit", **fields)
    except Exception as err:  # noqa: BLE001 - see _warn
        _warn("daemon_exit", err)


def _tail_events(root: Path, prefixes: tuple[str, ...], limit: int) -> list[dict]:
    log = pager.store_paths(root)["pager_log"]
    if not log.exists():
        return []
    events = []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and str(rec.get("event", "")).startswith(prefixes):  # a torn line may parse as a number
            events.append(rec)
    return events[-limit:]


def report(root: Path, limit: int = 30) -> dict:
    """What a person needs to see after a live test: daemon lifecycle and the last errors."""
    lock = pager.store_paths(root)["store"] / "daemon.lock"
    return {
        "daemon_lock_present": lock.exists(),
        "lifecycle": _tail_events(root, ("daemon_", "console_"), limit),
        "errors": _tail_events(root, ("daemon_error", "notify_failed", "wake_failed"), limit),
    }


def trace(root: Path, slot: str, limit: int = 60) -> list[dict]:
    """Every audit line that touches one slot: pages in, reads, acks, re-pages, escalations, wakes."""
    log = pager.store_paths(root)["pager_log"]
    if not log.exists():
        return []
    rows = []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and slot in (rec.get("slot"), rec.get("to"), rec.get("from")):
            rows.append(rec)
    return rows[-limit:]


PAGE_STAGES = ("page", "wake", "turn_start", "take", "ack")
_TURN_PATHS = ("W4", "W5", "W6")  # paths that start a new turn; W1 notifies and W2 continues the same turn


def page_trace(root: Path, page_id: str) -> dict:
    """R88: one page's events in log order, and the first stage it is missing (None when complete).

    A line belongs to the page when its `id` is the page id or `take` lists it in `ids`. `turn_start` carries
    no page id, so it joins by slot: the first `turn_start` on the page's slot after the winning `wake` line.
    It is expected only when that wake's path starts a turn (W4, W5, W6)."""
    log = pager.store_paths(root)["pager_log"]
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else []
    events, wake = [], None
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        name = rec.get("event")
        if rec.get("id") == page_id or (name == "take" and page_id in (rec.get("ids") or [])):
            events.append(rec)
            if name == "wake" and wake is None:
                wake = rec
        elif (name == "turn_start" and wake is not None and rec.get("slot") == wake.get("slot")
              and not any(e.get("event") == "turn_start" for e in events)):
            events.append(rec)
    seen = {e.get("event") for e in events}
    expected = [s for s in PAGE_STAGES
                if s != "turn_start" or wake is None or wake.get("path") in _TURN_PATHS]
    missing = next((s for s in expected if s not in seen), None)
    return {"page": page_id, "events": events, "missing": missing}


# --- analysis: read a store and say what is wrong (or suspicious) ----------------------

SEVERITY = {"error": 0, "warn": 1, "info": 2}


def analyze(root: Path) -> dict:
    """Read-only health check of a whole store. Never writes, never takes a slot lock.

    Findings are things a person should look at: `error` means an invariant is broken; `warn` means the
    system is working but something is stuck, slow or near a limit; `info` is context.
    """
    findings: list[dict] = []

    def add(severity: str, check: str, slot: str | None, detail: str) -> None:
        findings.append({"severity": severity, "check": check, "slot": slot, "detail": detail})

    try:
        config = pager.load_config(root)
    except pager.PagerError as exc:
        # The broken config is exactly what an operator needs reported, so report it instead of raising.
        add("error", "config_invalid", None, f"{exc}; the daemon keeps the last valid config, this report cannot check slots")
        return {"store": str(root), "config": None, "slots": {}, "daemon": {}, "findings": findings,
                "counts": {sev: sum(1 for f in findings if f["severity"] == sev) for sev in SEVERITY},
                "verdict": "FAIL"}
    timing, slots = config["timing"], config["slots"]

    per_slot: dict[str, dict] = {}
    all_latest: dict[str, tuple[str, dict]] = {}
    now = pager._now()
    for name in sorted(set(slots) | {p.stem for p in pager.ensure_store(root)["slots"].glob("*.jsonl")}):
        mailbox = pager.slot_mailbox(root, name)
        if not mailbox.exists():
            continue
        try:
            records, valid = _stable_read(mailbox)
        except pager.PagerError as exc:
            add("error", "corrupt_mailbox", name, str(exc))
            continue
        if valid != mailbox.stat().st_size:
            add("error", "torn_bytes", name, f"{mailbox.stat().st_size - valid} bytes after the last valid record")
        seqs = sorted(r["seq"] for r in records)
        if seqs != list(range(1, len(seqs) + 1)):
            add("error", "seq_gap", name, "sequence numbers are not contiguous")
        latest = pager.latest_states(records)
        counts: dict[str, int] = {}
        for rec in latest.values():
            counts[rec["status"]] = counts.get(rec["status"], 0) + 1
            prior = all_latest.get(rec["id"])  # a retargeted page has records in two slots: the newer one counts
            if prior is None or (prior[1]["ts_utc"], prior[1]["seq"]) < (rec["ts_utc"], rec["seq"]):
                all_latest[rec["id"]] = (name, rec)
        cursor = pager.read_cursor(root, name)
        depth = sum(counts.get(s, 0) for s in pager.SLOT_WORK_STATES)
        per_slot[name] = {"records": len(records), "latest": counts, "cursor": cursor, "slot_work": depth}
        if name not in pager.RESERVED and depth >= timing["depth_limit"] * 0.8:
            add("warn", "near_depth_limit", name, f"{depth} of {timing['depth_limit']} slots of work in use")
        # one per page id: every state change (delivered, acked) repeats the body in a new record
        bodies = list({r["id"]: r["body"] for r in records if r.get("kind") == "escalation"}.values())
        dup = sorted({b for b in bodies if bodies.count(b) > 1})
        if dup:
            add("error", "duplicate_escalation", name, f"{len(dup)} escalation message(s) written more than once")
        for rec in latest.values():
            if rec["status"] == "overdue" and (pager._parse_or_none(rec.get("ack_by")) or now) < now:
                add("warn", "overdue_page", name, f"{rec['id']} overdue since {rec['ack_by']} (repages={rec['repage_count']})")

    # dependency health across slots
    for page_id, (slot, rec) in all_latest.items():
        if rec["status"] != "queued" or not rec.get("after"):
            continue
        dep = all_latest.get(rec["after"])
        if dep is None:
            add("warn", "queued_on_unknown_dependency", slot, f"{page_id} waits on {rec['after']}, which is not in the store")
        elif dep[1]["status"] == "acked":
            add("error", "promotion_missed", slot, f"{page_id} is queued but its dependency {rec['after']} is acked")
        elif dep[1]["status"] in ("cancelled", "blocked", "escalated"):
            add("error", "queued_behind_dead_dependency", slot,
                f"{page_id} is queued behind {dep[1]['status']} page {rec['after']} and can never run")

    # daemon health
    lifecycle = _tail_events(root, ("daemon_", "console_"), 500)
    starts = [e for e in lifecycle if e.get("event") == "daemon_start"]
    exits = [e for e in lifecycle if e.get("event") == "daemon_exit"]
    console = [e for e in lifecycle if e.get("event") == "console_event"]
    errors = _tail_events(root, ("daemon_error", "notify_failed", "wake_failed", "config_invalid"), 500)
    daemon_beat = pager._read_beat(root, "daemon", "heartbeat")  # not status(): no session listing needed here
    beat = {"alive": pager._fresh(daemon_beat, now)}
    if not beat.get("alive"):
        add("warn", "daemon_not_alive", None, "no fresh daemon heartbeat; repages and escalations are not happening")
    if errors:
        add("warn", "daemon_errors", None, f"{len(errors)} error record(s); last: {errors[-1].get('event')} {errors[-1].get('error', '')[:120]}")
    if console:
        add("info", "console_events", None, f"{len(console)} console control event(s) logged: {[c.get('control') for c in console][-5:]}")
    if len(starts) > len(exits) + 1:
        add("info", "unexplained_daemon_stops", None,
            f"{len(starts)} starts and {len(exits)} clean exit records: {len(starts) - len(exits)} stop(s) left no exit record")

    return {
        "store": str(root),
        "config": {"timing": timing, "slots": sorted(slots)},
        "slots": per_slot,
        "daemon": {"alive": beat.get("alive"), "starts": len(starts), "clean_exits": len(exits)},
        "findings": sorted(findings, key=lambda f: (SEVERITY[f["severity"]], f["check"])),
        "counts": {sev: sum(1 for f in findings if f["severity"] == sev) for sev in SEVERITY},
        "verdict": "FAIL" if any(f["severity"] == "error" for f in findings) else "PASS",
    }


def _stable_read(mailbox: Path, pause_s: float = 0.25):
    """Read a mailbox for analysis without the slot lock. A live writer can be mid-append, so a torn tail
    is re-read after a short pause and only reported if it is still there (never a false FAIL)."""
    import time

    records, valid = pager.read_slot(mailbox)
    if valid != mailbox.stat().st_size:
        time.sleep(pause_s)
        records, valid = pager.read_slot(mailbox)
    return records, valid

