"""Clusters: named groups of two or more agents on the pager (spec pager_system, R106).

A cluster is a [clusters.<name>] table in hive-pager.toml with `members` (slot names) and `mode`:
- `all`: a page to the cluster gives every member its own copy, like a pager group call.
- `any`: one member gets it: the readiest (a live idle listener first, then the fewest unread pages), with ties
  taken in turn so the work spreads.
The sender is never paged by its own cluster. The copies of one send share a new thread and a
"<name>/<batch>" tag, so the whole send counts as one hop and a member's card shows where it came from.
Each copy is an ordinary page: wake, one-page card, reply, ack and prune all work unchanged.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from . import pager, pager_onboard

_TABLE = "clusters"


def _state_dir(root: Path) -> Path:
    return pager.store_paths(root)["store"] / "clusters"


def is_cluster(root: Path, name: str) -> bool:
    try:
        return name in pager.load_config(root)["clusters"]
    except pager.PagerError:
        return False


def _members_literal(members: list[str]) -> str:
    return "[" + ", ".join(json.dumps(m) for m in members) + "]"


def _edit(root: Path, change) -> dict:
    """Run `change(text, config) -> text` on hive-pager.toml under the config lock; check and write it."""
    with pager._slot_lock(root, pager_onboard._CONFIG_LOCK):
        config = pager.load_config(root)
        text = change(pager_onboard._read_text(root), config)
        return pager_onboard._write_config(root, text)


def _canonical(config: dict, names: list[str]) -> list[str]:
    out = []
    for name in names:
        slot = config["_names"].get(name)
        if slot is None or slot in pager.RESERVED:
            raise pager.PagerError(f"{name!r} is not a slot that can join a cluster")
        if slot not in out:
            out.append(slot)
    return out


def create(root: Path, name: str, *, mode: str = "all", members: list[str] | None = None) -> dict:
    pager._check_slot_name(name)
    if mode not in pager.CLUSTER_MODES:
        raise pager.PagerError(f"mode must be one of {', '.join(pager.CLUSTER_MODES)}")

    def change(text: str, config: dict) -> str:
        if name in config["clusters"]:
            raise pager.PagerError(f"cluster {name!r} already exists")
        listed = _canonical(config, members or [])
        text = pager_onboard.set_key_text(text, _TABLE, name, "mode", json.dumps(mode))
        return pager_onboard.set_key_text(text, _TABLE, name, "members", _members_literal(listed))

    config = _edit(root, change)
    pager._log(root, "cluster_create", cluster=name, mode=mode, members=config["clusters"][name]["members"])
    return {"cluster": name, **config["clusters"][name]}


def delete(root: Path, name: str) -> dict:
    def change(text: str, config: dict) -> str:
        if name not in config["clusters"]:
            raise pager.PagerError(f"no cluster {name!r}")
        return pager_onboard.remove_table_text(text, name, _TABLE)

    _edit(root, change)
    (_state_dir(root) / f"{name}.last").unlink(missing_ok=True)
    pager._log(root, "cluster_delete", cluster=name)
    return {"deleted": name}


def _set_members(root: Path, name: str, update, *, create_mode: str | None = None) -> dict:
    """Change one cluster's member list with `update(members, config) -> members`. With `create_mode`, a
    missing cluster is created first (join creates; add, remove and leave do not)."""

    def change(text: str, config: dict) -> str:
        cluster = config["clusters"].get(name)
        if cluster is None:
            if create_mode is None:
                raise pager.PagerError(f"no cluster {name!r}; create it first")
            pager._check_slot_name(name)
            text = pager_onboard.set_key_text(text, _TABLE, name, "mode", json.dumps(create_mode))
            cluster = {"members": [], "dangling": []}
        members = update(list(cluster["members"]), config)
        return pager_onboard.set_key_text(text, _TABLE, name, "members", _members_literal(members))

    config = _edit(root, change)
    return {"cluster": name, **config["clusters"][name]}


def add(root: Path, name: str, slots: list[str]) -> dict:
    result = _set_members(root, name, lambda members, config: members + [
        s for s in _canonical(config, slots) if s not in members])
    pager._log(root, "cluster_add", cluster=name, members=result["members"])
    return result


def remove(root: Path, name: str, slots: list[str]) -> dict:
    def update(members: list[str], config: dict) -> list[str]:
        gone = {config["_names"].get(s, s) for s in slots}
        return [m for m in members if m not in gone]

    result = _set_members(root, name, update)
    pager._log(root, "cluster_remove", cluster=name, members=result["members"])
    return result


def _own_slot(root: Path, session: str) -> str:
    slot = pager_onboard.bound_slot_for(pager.load_config(root), session)
    if not slot:
        raise pager.PagerError("this chat has no slot; join the pager first")
    return slot


def join(root: Path, name: str, session: str, *, mode: str = "all") -> dict:
    """The calling chat's slot joins the cluster; a missing cluster is created with `mode`."""
    if mode not in pager.CLUSTER_MODES:
        raise pager.PagerError(f"mode must be one of {', '.join(pager.CLUSTER_MODES)}")
    slot = _own_slot(root, session)
    result = _set_members(root, name, lambda members, config: members + ([slot] if slot not in members else []),
                          create_mode=mode)
    pager._log(root, "cluster_join", cluster=name, slot=slot)
    return {**result, "slot": slot}


def leave(root: Path, name: str, session: str) -> dict:
    slot = _own_slot(root, session)
    result = _set_members(root, name, lambda members, config: [m for m in members if m != slot])
    pager._log(root, "cluster_leave", cluster=name, slot=slot)
    return {**result, "slot": slot}


def listing(root: Path) -> list[dict]:
    config = pager.load_config(root)
    return [{"cluster": name, **body} for name, body in sorted(config["clusters"].items())]


def clusters_of(config: dict, slot: str) -> list[str]:
    return sorted(name for name, body in config["clusters"].items() if slot in body["members"])


# --- sending ----------------------------------------------------------------------


def _pick(root: Path, name: str, candidates: list[str]) -> str:
    """`any` mode: a live idle listener first, then the fewest unread; ties in turn after the last pick."""
    from hive_planner.pager_listen import listener_live

    last_file = _state_dir(root) / f"{name}.last"
    try:
        last = last_file.read_text(encoding="utf-8").strip()
    except OSError:
        last = ""
    order = sorted(candidates)
    if last in order:
        cut = order.index(last) + 1
        order = order[cut:] + order[:cut]
    choice = min(order, key=lambda s: (0 if listener_live(root, s) else 1, pager.unread_count(root, s)))
    last_file.parent.mkdir(parents=True, exist_ok=True)
    pager._write_small(last_file, choice)
    return choice


def page_cluster(root: Path, name: str, sender: str, body: str, **kwargs) -> dict:
    """Send one page to a cluster (R106). Returns the copies written and the members skipped with why."""
    config = pager.load_config(root)
    cluster = config["clusters"].get(name)
    if cluster is None:
        raise pager.PagerError(f"no cluster {name!r}")
    from_slot = pager.resolve_slot(config, sender)
    candidates = [m for m in cluster["members"] if m != from_slot]
    if not candidates:
        raise pager.PagerError(f"cluster {name!r} has no member to page (the sender is not paged by its own cluster)")
    targets = [_pick(root, name, candidates)] if cluster["mode"] == "any" else candidates
    batch = uuid.uuid4().hex[:6]
    thread = None if kwargs.get("reply_to") else uuid.uuid4().hex[:12]
    records, skipped = [], []
    for slot in targets:
        try:
            records.append(pager.page(root, slot, sender, body, thread=thread, cluster=f"{name}/{batch}", **kwargs))
        except pager.PagerError as exc:
            skipped.append({"slot": slot, "error": str(exc)})
    if not records:
        raise pager.PagerError(f"no member of cluster {name!r} took the page: "
                               + "; ".join(f"{s['slot']}: {s['error']}" for s in skipped))
    pager._log(root, "cluster_page", cluster=name, mode=cluster["mode"], batch=batch,
               ids=[r["id"] for r in records], skipped=[s["slot"] for s in skipped], **{"from": from_slot})
    return {"cluster": name, "mode": cluster["mode"], "records": records, "skipped": skipped}
