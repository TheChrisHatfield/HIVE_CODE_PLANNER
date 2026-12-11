"""Pruning for hive-pager: keeps the store from growing without bound (R104, R105).

`prune` shows the plan; `prune --apply` carries it out; `auto` runs it on its own at most once per
prune.every_hours (from the SessionStart hook and the daemon). Steps:

Housekeeping (scope `safe`, the automatic default; never touches a binding):
- Mailbox compaction: the records of pages closed longer than prune.keep_closed_days ago move from the slot's
  mailbox to history/<slot>-<YYYY-MM>.jsonl. Kept always: every record of an open page, pages an open page
  depends on (`after`) or answers (`reply_to`), thread-close records, and the mailbox's newest record (new
  seqs are max + 1, so dropping it would reuse a seq and a new page could read as already read).
- Files in the store for slots that are no longer configured are orphans: mailboxes move to retired/, the
  small state files (cursor, notify, lock, heartbeats, listener state, wake logs) are deleted.
- Wake claims of closed pages go (pager_claims.prune); a pager.log over LOG_MAX_BYTES rotates to pager.log.1.
- history/ and retired/ files older than prune.history_days are deleted, so the store has a ceiling.

Bindings (scope `full`; `prune --apply` by hand is full):
- A running chat is never touched.
- A binding is stale when its chat is not running and either its transcript is gone or the slot has been idle
  longer than prune.idle_days. A stale binding is removed; the slot and its mail stay.
- A slot named after an agent id (ag-...) is retired when it is unbound (or stale), has no open pages and has
  been idle that long: its table leaves hive-pager.toml and its mailbox moves to retired/. Slots with chosen
  names are only unbound.
- A session bound to two slots (a hand edit) keeps the sorted-first slot, the one the hooks serve (R75).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
import tomllib
from pathlib import Path

from . import pager, pager_claims, pager_nests, pager_onboard

LOG_MAX_BYTES = 5 * 1024 * 1024
_STORE_FILE = re.compile(r"^(listen|wake|watch)-([a-z][a-z0-9_-]{0,31})\.(beat|json|log)$")
_PRUNE_LOCK = "_prune"
_KEEP_STEMS = {"daemon", pager_onboard._CONFIG_LOCK, pager.WAKE_LOCK, pager_nests._NEST_LOCK, _PRUNE_LOCK}
SCOPES = ("safe", "full")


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


def _has_open(mailbox: Path) -> bool:
    """True when the mailbox holds an open page, or cannot be read (then it is kept, never guessed at)."""
    try:
        records, _ = pager.read_slot(mailbox)
    except (pager.PagerError, OSError):
        return True
    return any(r["status"] in pager.OPEN_STATES for r in pager.latest_states(records).values())


def _open_pages(root: Path, slot: str) -> int:
    records, _ = pager.read_slot(pager.slot_mailbox(root, slot))
    return sum(1 for r in pager.latest_states(records).values() if r["status"] in pager.OPEN_STATES)


# --- compaction -----------------------------------------------------------------


def _pinned_ids(root: Path) -> set[str]:
    """Page ids an open page still points at (`after`, `reply_to`), in any mailbox: they stay."""
    pinned: set[str] = set()
    for _, rec in pager._all_records(root):
        if rec["status"] in pager.OPEN_STATES:
            pinned.update(str(rec[k]) for k in ("after", "reply_to") if rec.get(k))
    return pinned


def split_records(records: list[dict], cutoff: dt.datetime, pinned: set[str]) -> tuple[list[dict], list[dict]]:
    """(keep, drop) for one mailbox. Dropped: records of pages whose latest state is closed and older than
    `cutoff`, unless pinned, a thread close, or the mailbox's newest record (the seq floor)."""
    if not records:
        return [], []
    newest = max(r["seq"] for r in records)
    gone = set()
    for page_id, rec in pager.latest_states(records).items():
        when = pager._parse_or_none(rec.get("ts_utc"))
        if (rec["status"] not in pager.OPEN_STATES and rec.get("kind") != "close" and page_id not in pinned
                and when is not None and when < cutoff):
            gone.add(page_id)
    keep = [r for r in records if r["id"] not in gone or r["seq"] == newest]
    drop = [r for r in records if r["id"] in gone and r["seq"] != newest]
    return keep, drop


def _mailboxes(root: Path, config: dict) -> list[str]:
    folder = pager.store_paths(root)["slots"]
    return sorted(s for s in config["slots"] if (folder / f"{s}.jsonl").is_file())


def _compact_plan(root: Path, config: dict, cutoff: dt.datetime) -> list[dict]:
    pinned = _pinned_ids(root)
    rows = []
    for slot in _mailboxes(root, config):
        records, _ = pager.read_slot(pager.slot_mailbox(root, slot))
        keep, drop = split_records(records, cutoff, pinned)
        if drop:
            rows.append({"slot": slot, "drop": len(drop), "keep": len(keep)})
    return rows


def _compact(root: Path, slot: str, cutoff: dt.datetime, now: dt.datetime) -> int:
    """Move one mailbox's old closed records to history/, under the slot lock. Returns how many moved."""
    with pager._slot_lock(root, slot):
        path = pager.slot_mailbox(root, slot)
        records, valid = pager.read_slot(path)
        if valid != path.stat().st_size:
            return 0  # a torn tail: leave it to the writer's repair, compact next time
        keep, drop = split_records(records, cutoff, _pinned_ids(root))
        if not drop:
            return 0
        history = pager.store_paths(root)["store"] / "history"
        history.mkdir(parents=True, exist_ok=True)
        lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in drop).encode("utf-8")
        with open(history / f"{slot}-{now:%Y-%m}.jsonl", "ab") as fh:  # history first: a crash keeps both
            fh.write(lines)
            fh.flush()
            os.fsync(fh.fileno())
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep).encode("utf-8"))
        try:
            os.replace(tmp, path)
        except OSError:
            tmp.unlink(missing_ok=True)  # a reader holds it open this instant (Windows); next run
            return 0
        return len(drop)


def _expired(root: Path, cutoff_ts: float) -> list[Path]:
    store = pager.store_paths(root)["store"]
    out = []
    for folder in (store / "history", store / "retired"):
        if folder.is_dir():
            for path in folder.iterdir():
                try:
                    if path.is_file() and path.stat().st_mtime < cutoff_ts:
                        out.append(path)
                except OSError:
                    pass
    return out


# --- plan and apply -------------------------------------------------------------


def plan(root: Path, *, idle_days: int | None = None, now: float | None = None, scope: str = "full",
         projects_dir: Path | None = None, sessions_dir: Path | None = None) -> dict:
    """What `prune --apply` would do, without changing anything."""
    if scope not in SCOPES:
        raise pager.PagerError(f"prune scope must be one of {', '.join(SCOPES)}")
    config = pager.load_config(root)
    settings = config["prune"]
    days = idle_days if idle_days is not None else settings["idle_days"]
    if days < 1:  # as the config and the CLI: at 0 or below, every chat that is not running counts as idle
        raise pager.PagerError("idle_days must be a positive integer")
    now = time.time() if now is None else now
    cutoff = now - days * 86400
    unbind, retire, duplicates = [], [], []
    seen: dict[str, str] = {}
    for slot in sorted(config["slots"]) if scope == "full" else []:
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
            if pager_onboard.is_other_ide(session):  # R120: Claude Code knows nothing about it
                if idle:
                    stale, why = True, f"agent from another IDE, idle over {days} days"
            elif not transcript_exists(session, projects_dir):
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
        # R54: a removed slot's open (blocked) pages stay visible to the daemon and senders, so its mailbox
        # and lock stay until every page in it is closed
        held = {p.stem for p in store["slots"].glob("*.jsonl") if p.stem not in known and _has_open(p)}
        orphans += [p for p in store["slots"].iterdir() if p.is_file()
                    and p.name.split(".", 1)[0] not in known | _KEEP_STEMS | held]
    if store["store"].is_dir():
        orphans += [p for p in store["store"].iterdir() if p.is_file()
                    and (m := _STORE_FILE.match(p.name)) and m.group(2) not in known]
    log = store["pager_log"]
    closed_cutoff = dt.datetime.fromtimestamp(now - settings["keep_closed_days"] * 86400, dt.timezone.utc)
    return {
        "scope": scope,
        "idle_days": days,
        "unbind": unbind,
        "retire": retire,
        "duplicates": duplicates,
        "compact": _compact_plan(root, config, closed_cutoff),
        # R106: cluster members that name no slot (a retired or removed slot); housekeeping in every scope
        "dangling": [{"cluster": n, "members": c["dangling"]} for n, c in sorted(config["clusters"].items())
                     if c["dangling"]],
        "orphans": sorted(str(p.relative_to(store["store"])).replace("\\", "/") for p in orphans),
        "expired": sorted(str(p.relative_to(store["store"])).replace("\\", "/")
                          for p in _expired(root, now - settings["history_days"] * 86400)),
        "claims": pager_claims.prune(root, dry_run=True),
        # R108: outbox rows past history_days; linked Nests whose folder is gone (reported, never unlinked)
        "outbox": pager_nests.prune_outbox(root, dt.datetime.fromtimestamp(
            now - settings["history_days"] * 86400, dt.timezone.utc), dry_run=True),
        "unreachable_nests": sorted(n for n, b in config["nests"].items()
                                    if not (Path(b["root"]) / pager.CONFIG_NAME).is_file()),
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


def apply(root: Path, *, now: float | None = None, **kwargs) -> dict:
    """Carry out the plan. The config edit runs under the config lock and is re-planned there, so a chat that
    joined or woke since the plan was shown is not unbound."""
    now = time.time() if now is None else now
    with pager._slot_lock(root, pager_onboard._CONFIG_LOCK):
        steps = plan(root, now=now, **kwargs)
        retired = {r["slot"] for r in steps["retire"]}
        stuck: set[str] = set()
        if steps["unbind"] or retired or steps["dangling"]:
            text = pager_onboard._read_text(root)
            for row in steps["unbind"]:
                if row["slot"] not in retired:
                    try:
                        text = pager_onboard.set_session_text(text, row["slot"], None)
                    except pager.PagerError:
                        stuck.add(row["slot"])  # hand-written in a form this cannot edit: left as it is
            for slot in sorted(retired):
                edited = pager_onboard.remove_table_text(text, slot)
                if slot in tomllib.loads(edited).get("slots", {}):
                    retired.discard(slot)  # still defined, so its mail stays where it is
                    stuck.add(slot)
                else:
                    text = edited
            # R106: drop cluster members that name no slot, retired slots included, in the same edit
            parsed = pager.parse_config(tomllib.loads(text))
            for name, cluster in parsed["clusters"].items():
                if cluster["dangling"]:
                    kept = cluster["members"] + cluster["children"]  # R107: member clusters stay
                    literal = "[" + ", ".join(pager_onboard.toml_str(m) for m in kept) + "]"
                    text = pager_onboard.set_key_text(text, "clusters", name, "members", literal)
                    if any(d.startswith("gateway:") for d in cluster["dangling"]):
                        text = pager_onboard.set_key_text(text, "clusters", name, "gateway", None)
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
    settings = pager.load_config(root)["prune"]
    now_dt = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    closed_cutoff = now_dt - dt.timedelta(days=settings["keep_closed_days"])
    compacted = {}
    for row in steps["compact"]:
        try:
            moved = _compact(root, row["slot"], closed_cutoff, now_dt)
        except (pager.PagerError, OSError):
            moved = 0  # a busy lock or unreadable mailbox: the next run compacts it
        if moved:
            compacted[row["slot"]] = moved
    expired = []
    for rel in steps["expired"]:
        try:
            (store / rel).unlink()
            expired.append(rel)
        except OSError:
            pass
    claims = pager_claims.prune(root)
    outbox = pager_nests.prune_outbox(root, now_dt - dt.timedelta(days=settings["history_days"]))
    rotated = False
    log = pager.store_paths(root)["pager_log"]
    if steps["rotate_log"]:
        try:
            os.replace(log, log.with_name(log.name + ".1"))
            rotated = True
        except OSError:
            pass
    result = {"scope": steps["scope"], "dangling": steps["dangling"], "unbound": [r["slot"] for r in steps["unbind"] if r["slot"] not in retired | stuck],
              "retired": sorted(retired), "compacted": compacted, "files": removed, "expired": expired,
              "claims": claims, "outbox": outbox, "rotated_log": rotated}
    pager._log(root, "prune", **result)
    return result


def auto(root: Path, *, now: float | None = None, **kwargs) -> dict | None:
    """R105: the automatic prune. Runs when prune.auto is not `off` and the last run is older than
    prune.every_hours; one run at a time (a busy lock means another process is pruning). Returns the result,
    or None when it did not run. Callers swallow errors: a hook or the daemon never fails on it."""
    config = pager.load_config(root)
    mode = config["prune"]["auto"]
    if mode == "off":
        return None
    now = time.time() if now is None else now
    stamp = pager.ensure_store(root)["store"] / "prune.stamp"

    def due() -> bool:
        try:
            return now - stamp.stat().st_mtime >= config["prune"]["every_hours"] * 3600
        except OSError:
            return True

    if not due():
        return None
    try:
        with pager._slot_lock(root, _PRUNE_LOCK, 0.0):
            if not due():
                return None  # another process ran it while this one waited
            pager._write_small(stamp, pager._iso(pager._now()))
            os.utime(stamp, (now, now))
            return apply(root, now=now, scope=mode, **kwargs)
    except pager.LockBusy:
        return None


def plan_text(steps: dict) -> str:
    lines = [f"prune plan ({steps['scope']}, idle limit {steps['idle_days']} days); run `prune --apply` to carry it out"]
    for row in steps["unbind"]:
        lines.append(f"  unbind {row['slot']}: {row['reason']}")
    for row in steps["retire"]:
        lines.append(f"  retire {row['slot']}: {row['reason']}")
    for row in steps["compact"]:
        lines.append(f"  compact {row['slot']}: {row['drop']} old closed record(s) to history, {row['keep']} kept")
    for key, label in (("orphans", "orphan files"), ("expired", "expired history/retired files")):
        if steps[key]:
            shown = ", ".join(steps[key][:6]) + (", ..." if len(steps[key]) > 6 else "")
            lines.append(f"  {label}: {len(steps[key])} ({shown})")
    if steps["claims"]:
        lines.append(f"  wake claims of closed pages: {steps['claims']}")
    for row in steps["dangling"]:
        lines.append(f"  cluster {row['cluster']}: drop members that name no slot ({', '.join(row['members'])})")
    if steps["outbox"]:
        lines.append(f"  Nest outbox rows older than history_days: {steps['outbox']}")
    if steps["unreachable_nests"]:
        lines.append(f"  linked Nests not reachable (check or unlink): {', '.join(steps['unreachable_nests'])}")
    if steps["rotate_log"]:
        lines.append(f"  rotate pager.log (over {LOG_MAX_BYTES // (1024 * 1024)} MB)")
    if len(lines) == 1:
        lines.append("  nothing to prune")
    return "\n".join(lines)
