"""Pruning for hive-pager: stale bindings, retired agent slots, orphan store files, wake claims, the log (R104).

`prune` shows the plan; `prune --apply` carries it out. Rules:
- A running chat is never touched.
- A binding is stale when its chat is not running and either its transcript is gone or the slot has been idle
  longer than onboard.prune_idle_days. A stale binding is removed; the slot and its mail stay.
- A slot named after an agent id (ag-..., made by `join` with no name or by self_join = auto) is retired when
  it is unbound (or its binding is stale), has no open pages, and has been idle that long: its table leaves
  hive-pager.toml and its mailbox moves to the store's retired/ folder. Slots with chosen names are never
  retired, only unbound.
- A session bound to two slots (a hand edit) keeps the sorted-first slot, the one the hooks serve (R75).
- Files in the store for slots that are no longer configured are orphans: mailboxes move to retired/, the
  small state files (cursor, notify, lock, heartbeats, listener state, wake logs) are deleted.
- Wake claims of closed pages go (pager_claims.prune), and a pager.log over LOG_MAX_BYTES rotates once.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

from . import pager, pager_claims, pager_onboard

LOG_MAX_BYTES = 5 * 1024 * 1024
_STORE_FILE = re.compile(r"^(listen|wake|watch)-([a-z][a-z0-9_-]{0,31})\.(beat|json|log)$")
_KEEP_STEMS = {"daemon", "_config", pager.WAKE_LOCK}


def _projects_dir() -> Path:
    return Path.home() / ".claude" / "projects"


def transcript_exists(session: str, projects_dir: Path | None = None) -> bool:
    """True when Claude Code still keeps the chat's transcript (any project folder)."""
    base = projects_dir or _projects_dir()
    return base.is_dir() and any(base.glob(f"*/{session}.jsonl"))


def _slot_files(root: Path, slot: str) -> list[Path]:
    store = pager.store_paths(root)
    files = [p for p in store["slots"].glob(f"{slot}.*") if p.name.split(".", 1)[0] == slot]
    files += [p for p in store["store"].glob(f"*-{slot}.*") if (m := _STORE_FILE.match(p.name)) and m.group(2) == slot]
    return files


def last_activity(root: Path, slot: str) -> float:
    """Newest modification time of any of the slot's files (mail, cursor, heartbeats, listener state); 0 if none."""
    times = []
    for path in _slot_files(root, slot):
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            pass
    return max(times, default=0.0)


def _open_pages(root: Path, slot: str) -> int:
    records, _ = pager.read_slot(pager.slot_mailbox(root, slot))
    return sum(1 for r in pager.latest_states(records).values() if r["status"] in pager.OPEN_STATES)


def plan(root: Path, *, idle_days: int | None = None, now: float | None = None,
         projects_dir: Path | None = None, sessions_dir: Path | None = None) -> dict:
    """What `prune --apply` would do, without changing anything."""
    config = pager.load_config(root)
    days = idle_days if idle_days is not None else config["onboard"]["prune_idle_days"]
    now = time.time() if now is None else now
    cutoff = now - days * 86400
    unbind, retire, duplicates = [], [], []
    seen: dict[str, str] = {}
    for slot in sorted(config["slots"]):
        if slot in pager.RESERVED:
            continue
        session = config["slots"][slot].get("session")
        idle = last_activity(root, slot) < cutoff
        stale = False
        if session:
            if session in seen:
                duplicates.append({"slot": slot, "kept": seen[session]})
                unbind.append({"slot": slot, "reason": f"duplicate binding; {seen[session]} keeps the chat"})
                continue
            seen[session] = slot
            if pager.session_live(session, sessions_dir):
                continue
            if not transcript_exists(session, projects_dir):
                stale, why = True, "chat is gone (no transcript)"
            elif idle:
                stale, why = True, f"chat not running and idle over {days} days"
            if stale:
                unbind.append({"slot": slot, "reason": why})
        auto_named = slot.startswith(pager.AGENT_ID_PREFIX)
        if auto_named and (not session or stale) and idle and _open_pages(root, slot) == 0:
            retire.append({"slot": slot, "reason": f"agent-id slot, unbound, no open pages, idle over {days} days"})
    store = pager.store_paths(root)
    known = set(config["slots"]) | set(pager.RESERVED)
    orphans = []
    if store["slots"].is_dir():
        orphans += [p for p in store["slots"].iterdir() if p.is_file()
                    and p.name.split(".", 1)[0] not in known | _KEEP_STEMS]
    if store["store"].is_dir():
        orphans += [p for p in store["store"].iterdir() if p.is_file()
                    and (m := _STORE_FILE.match(p.name)) and m.group(2) not in known]
    log = store["pager_log"]
    return {
        "idle_days": days,
        "unbind": unbind,
        "retire": retire,
        "duplicates": duplicates,
        "orphans": sorted(str(p.relative_to(store["store"])).replace("\\", "/") for p in orphans),
        "claims": pager_claims.prune(root, dry_run=True),
        "rotate_log": log.is_file() and log.stat().st_size > LOG_MAX_BYTES,
    }


def _retire_file(root: Path, path: Path) -> None:
    """Mailboxes with mail move to retired/ (history kept); every other orphan file is deleted."""
    if path.suffix == ".jsonl" and path.stat().st_size:
        folder = pager.store_paths(root)["store"] / "retired"
        folder.mkdir(parents=True, exist_ok=True)
        os.replace(path, folder / f"{path.stem}-{time.strftime('%Y%m%d-%H%M%S')}.jsonl")
    else:
        path.unlink()


def apply(root: Path, **kwargs) -> dict:
    """Carry out the plan. The config edit runs under the config lock and is re-planned there, so a chat that
    joined or woke since the plan was shown is not unbound."""
    with pager._slot_lock(root, pager_onboard._CONFIG_LOCK):
        steps = plan(root, **kwargs)
        retired = {r["slot"] for r in steps["retire"]}
        if steps["unbind"] or retired:
            text = pager_onboard._read_text(root)
            for row in steps["unbind"]:
                if row["slot"] not in retired:
                    text = pager_onboard.set_session_text(text, row["slot"], None)
            for slot in retired:
                text = pager_onboard.remove_table_text(text, slot)
            pager_onboard._write_config(root, text)
    store = pager.store_paths(root)["store"]
    removed = []
    for slot in sorted(retired):
        for path in _slot_files(root, slot):
            try:
                _retire_file(root, path)
                removed.append(path.name)
            except OSError:
                pass  # held open this instant; the next prune takes it
    for rel in steps["orphans"]:
        try:
            _retire_file(root, store / rel)
            removed.append(rel)
        except OSError:
            pass
    claims = pager_claims.prune(root)
    rotated = False
    log = pager.store_paths(root)["pager_log"]
    if steps["rotate_log"]:
        try:
            os.replace(log, log.with_name(log.name + ".1"))
            rotated = True
        except OSError:
            pass
    result = {"unbound": [r["slot"] for r in steps["unbind"] if r["slot"] not in retired],
              "retired": sorted(retired), "files": removed, "claims": claims, "rotated_log": rotated}
    pager._log(root, "prune", **result)
    return result


def plan_text(steps: dict) -> str:
    lines = [f"prune plan (idle limit {steps['idle_days']} days); run `prune --apply` to carry it out"]
    for row in steps["unbind"]:
        lines.append(f"  unbind {row['slot']}: {row['reason']}")
    for row in steps["retire"]:
        lines.append(f"  retire {row['slot']}: {row['reason']}")
    if steps["orphans"]:
        lines.append(f"  orphan files: {len(steps['orphans'])} ({', '.join(steps['orphans'][:6])}"
                     + (", ..." if len(steps["orphans"]) > 6 else "") + ")")
    if steps["claims"]:
        lines.append(f"  wake claims of closed pages: {steps['claims']}")
    if steps["rotate_log"]:
        lines.append(f"  rotate pager.log (over {LOG_MAX_BYTES // (1024 * 1024)} MB)")
    if len(lines) == 1:
        lines.append("  nothing to prune")
    return "\n".join(lines)
