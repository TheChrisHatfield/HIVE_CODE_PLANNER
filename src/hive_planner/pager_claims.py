"""Wake claims: one wake per page across every wake path (spec pager_system R97, SC-016, TL81).

Before a path wakes a chat for a page it creates `wakes/<page id>.<repage_count>` in the store
with an exclusive create. The first path to create the file fires and logs `wake` with its path;
every other path logs `wake_skipped` and stays quiet. A re-page raises `repage_count`, so it gets
a new claim. The daemon removes the claims of pages that are no longer open (`prune`).

Kept out of `pager.py` (D34: the core stays there; this is a small store helper that the listener,
the watcher, the CLI and the daemon share, loaded lazily like `pager_diag`).
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from hive_planner import pager

WAKE_PATHS = ("W1", "W2", "W4", "W5", "W6")  # R96: armed watch, continuation, listener, mod, peer notice
PRUNE_GRACE_S = 120.0  # a claim this young may belong to a page sent after prune read the mailboxes
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # page ids are hex; anything else never reaches a file name


def claims_dir(root: Path) -> Path:
    return pager.store_paths(root)["store"] / "wakes"


def _repage(rec: dict) -> int:
    return int(rec.get("repage_count") or 0)


def _holder(path: Path) -> tuple[str, str | None]:
    """The wake path and slot that hold a claim file ("?" and None while it is being written or unreadable)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return str(data.get("path") or "?"), data.get("slot")
    except (OSError, ValueError, AttributeError):
        return "?", None  # the winner is still writing its file, or the file is unreadable


def _winner(path: Path) -> str:
    return _holder(path)[0]


def claim(root: Path, slot: str, rec: dict, path: str, **trace: str) -> dict:
    """Take the wake claim for one page record. `won` is False when another path already holds it.
    `trace` adds non-empty fields (such as `prompt_id`, R93) to the `wake` or `wake_skipped` line."""
    trace = {k: v for k, v in trace.items() if v}
    if path not in WAKE_PATHS:
        raise pager.PagerError(f"unknown wake path {path!r}; one of {', '.join(WAKE_PATHS)}")
    page_id = str(rec["id"])
    if not _SAFE_ID.match(page_id):
        raise pager.PagerError(f"page id {page_id!r} cannot be claimed (unexpected characters)")
    repage = _repage(rec)
    folder = claims_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    base = folder / f"{page_id}.{repage}"
    # A page moved to another slot (retarget after its slot was removed) keeps its id and repage count, so the
    # claim its old slot won must not silence the new one: there the claim falls back to a slot-scoped file,
    # still taken with O_EXCL, so the new slot's readers still share exactly one wake.
    for target in (base, folder / f"{page_id}.{repage}.{slot}"):
        try:
            fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            winner, held_for = _holder(target)
            if target is base and held_for is not None and held_for != slot:
                continue
            pager._log(root, "wake_skipped", slot=slot, id=page_id, seq=rec.get("seq"), repage=repage, path=path,
                       winner=winner, **trace)
            return {"won": False, "winner": winner, "id": page_id, "repage": repage}
    try:
        os.write(fd, json.dumps({"path": path, "slot": slot, "pid": os.getpid(),
                                 "at": pager._iso(pager._now())}).encode("utf-8"))
    finally:
        os.close(fd)
    pager._log(root, "wake", slot=slot, id=page_id, seq=rec.get("seq"), repage=repage, path=path, **trace)
    return {"won": True, "id": page_id, "repage": repage}


def claim_wake(root: Path, name: str, page_id: str, path: str) -> dict:
    """The `claim-wake` command: claim by page id for a slot. A closed page is nothing to do (won False)."""
    _, slot = pager._resolve(root, name)
    records, _ = pager.read_slot(pager.slot_mailbox(root, slot))
    rec = pager.latest_states(records).get(page_id)
    if rec is None:
        raise pager.PagerError(f"page {page_id!r} is not in slot {slot!r}")
    if rec["status"] not in pager.OPEN_STATES:
        return {"won": False, "winner": None, "reason": "closed", "id": page_id, "repage": _repage(rec)}
    if rec["status"] not in pager.UNREAD_STATES:  # queued or blocked: nothing to take yet, so no wake now
        return {"won": False, "winner": None, "reason": "not_ready", "id": page_id, "repage": _repage(rec)}
    return claim(root, slot, rec, path)


def claim_unread(root: Path, name: str, path: str, **trace: str) -> list[dict]:
    """Claim every unread open page of a slot for one path; returns the claims it won (R72, D46: W2 uses
    this before it continues a turn, so the idle listener stays quiet for those pages)."""
    _, slot = pager._resolve(root, name)
    records, _ = pager.read_slot(pager.slot_mailbox(root, slot))
    cursor = pager.read_cursor(root, slot)
    unread = sorted((r for r in pager.latest_states(records).values()
                     if r["status"] in pager.OPEN_STATES and pager._unread(r, cursor)), key=lambda r: r["seq"])
    return [c for c in (claim(root, slot, r, path, **trace) for r in unread) if c["won"]]


def _open_ids(root: Path) -> set[str] | None:
    """Ids of every open page in every mailbox, or None when a mailbox cannot be read (prune nothing then)."""
    found: set[str] = set()
    for mailbox in pager.ensure_store(root)["slots"].glob("*.jsonl"):
        try:
            states = pager.latest_states(pager.read_slot(mailbox)[0]).values()
        except pager.PagerError:
            return None
        found.update(str(r["id"]) for r in states if r["status"] in pager.OPEN_STATES)
    return found


def prune(root: Path, grace_s: float = PRUNE_GRACE_S, dry_run: bool = False) -> int:
    """Remove the claims of pages that are closed (acked, cancelled) or gone. Returns how many were removed
    (with `dry_run`, how many would be; nothing is removed).

    Only claims older than `grace_s` go: the open ids are read first, so a page sent and claimed after that
    read is not in them yet, and removing its claim would let a second path wake the chat again."""
    folder = claims_dir(root)
    if not folder.is_dir():
        return 0
    open_ids = _open_ids(root)
    if open_ids is None:
        return 0
    cutoff = time.time() - grace_s
    removed = 0
    for entry in folder.iterdir():
        page_id = entry.name.split(".", 1)[0]  # <id>.<repage> or, after a move, <id>.<repage>.<slot>
        try:
            young = entry.stat().st_mtime > cutoff
        except OSError:
            continue
        if entry.is_file() and page_id not in open_ids and not young:
            if dry_run:
                removed += 1
                continue
            try:
                entry.unlink()
                removed += 1
            except OSError:
                pass  # held open by a writer this instant; the next cycle removes it
    return removed
