"""Clusters: named groups of agents on the pager, sealed as silos and paged as a whole (R106, R107).

A cluster is a [clusters.<name>] table in hive-pager.toml:
- `members`: slot names, and other cluster names (nesting: a cluster of clusters). Aliases and agent ids are
  resolved to slot names when added.
- `mode`: `all` gives every member a copy (a pager group call); `any` gives one member the page, the readiest
  (a live idle listener first, then the fewest unread), with ties taken in turn.
- `silo = true` seals the cluster: its slots may page each other, and nothing outside unless a gate is open
  (R117); outsiders reach them only by paging the cluster. A reply to a page you received always goes back.
- `opens`: the clusters outside a sealed cluster that its members may page. Opening a gate needs the user's
  permission; closing it does not.
- `gateway`: the member slot that receives pages sent from outside the cluster; it passes work on inside.
  Without a gateway the mode decides. A send from inside the cluster ignores the gateway.

Routing a send to a cluster: from outside, its gateway if it has one; otherwise its members by mode, where a
member cluster is routed the same way (so a nested cluster is reached through its own gateway). The sender is
never paged by its own send. `as_cluster` sends as a whole cluster (R107): the copies carry `from_cluster`, and
the card's reply line answers as the receiving cluster, so the reply reaches the sender's gateway.
The copies of one send share a new thread and a "<name>/<batch>" tag, so the whole send counts as one hop.
"""

from __future__ import annotations

import tomllib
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
    return "[" + ", ".join(pager_onboard.toml_str(m) for m in members) + "]"


def _edit(root: Path, change, operator_confirm: bool = False) -> dict:
    """Run `change(text, config) -> text` on hive-pager.toml under the config lock; check and write it.
    A change that loosens a seal is refused without the user's permission (R115)."""
    with pager._slot_lock(root, pager_onboard._CONFIG_LOCK):
        config = pager.load_config(root)
        text = change(pager_onboard._read_text(root), config)
        loosened = _guard_seals(config, pager.parse_config(tomllib.loads(text)), operator_confirm)
        written = pager_onboard._write_config(root, text)
    if loosened:
        pager._log(root, "seal_change_permitted", changes=loosened)
    return written


def _walls(config: dict) -> dict[str, set[str]]:
    """Each sealed slot and the sealed clusters it is inside."""
    out: dict[str, set[str]] = {}
    for name, body in config["clusters"].items():
        if body["silo"]:
            for slot in body["expanded"]:
                out.setdefault(slot, set()).add(name)
    return out


def _loosened(before: dict, after: dict) -> list[str]:
    """What a change does to the seals that exist now. Empty: no seal is opened or entered."""
    found = []
    for name, body in sorted(before["clusters"].items()):
        if not body["silo"]:
            continue
        new = after["clusters"].get(name)
        if new is None:
            found.append(f"deletes sealed cluster {name!r}")
        elif not new["silo"]:
            found.append(f"unseals cluster {name!r}")
        elif set(new["expanded"]) != set(body["expanded"]):
            found.append(f"changes who is inside sealed cluster {name!r}")
    for name, new in sorted(after["clusters"].items()):  # gates (R117): opening one, or widening where it leads
        if not new["silo"]:
            continue
        was_open = set(before["clusters"].get(name, {}).get("opens", []))
        for target in new["opens"]:
            if target not in was_open:
                found.append(f"opens a gate from sealed cluster {name!r} to {target!r}")
                continue
            had = set(before["clusters"].get(target, {}).get("expanded", []))
            if set(after["clusters"].get(target, {}).get("expanded", [])) - had:
                found.append(f"adds agents to {target!r}, which sealed cluster {name!r} has a gate open to")
    if found:
        return found
    # a new seal around an already sealed slot would give it a way to agents it could not page before
    old, now = _walls(before), _walls(after)
    for a in sorted(old):
        for b in sorted(before["slots"]):
            if a == b or b in pager.RESERVED or old[a] & old.get(b, set()):
                continue
            if now.get(a, set()) & now.get(b, set()) or (a not in now and b not in now):
                return [f"lets sealed agent {a!r} page {b!r} directly"]
    # paging a cluster is always allowed, so listing a sealed slot in another one is a way around its seal
    for name, body in sorted(after["clusters"].items()):
        listed = set(before["clusters"].get(name, {}).get("members", []))
        for slot in sorted(set(body["members"]) - listed):
            if slot in old:
                return [f"gives agents outside the seal a way to reach {slot!r} through cluster {name!r}"]
    return []


def _guard_seals(before: dict, after: dict, operator_confirm: bool) -> list[str]:
    found = _loosened(before, after)
    ask_user(found, operator_confirm)
    return found


def ask_user(found: list[str], operator_confirm: bool) -> None:
    """Refuse a change to a seal that does not carry the user's permission, saying how to get it (R115)."""
    if found and not operator_confirm:
        raise pager.PagerError(
            f"permission needed: this {'; '.join(found)}. A seal is the user's decision. If you are an agent, "
            "do not do this on your own: tell the user what you want to change and why, and only after they "
            "say yes run it again with --operator-confirm (MCP: operator_confirm true).")


def _listed(cluster: dict) -> list[str]:
    """A cluster's members as written: slots, then member clusters."""
    return list(cluster["members"]) + list(cluster["children"])


def _canonical(config: dict, names: list[str], owner: str | None = None) -> list[str]:
    """Slot names (aliases and agent ids resolved) or cluster names; a cluster may not contain itself."""
    out = []
    for name in names:
        slot = config["_names"].get(name)
        if slot is not None and slot not in pager.RESERVED:
            entry = slot
        elif name in config["clusters"] and name != owner:
            entry = name
        else:
            raise pager.PagerError(f"{name!r} is not a slot or another cluster that can join a cluster")
        if entry not in out:
            out.append(entry)
    return out


def create(root: Path, name: str, *, mode: str = "all", members: list[str] | None = None, silo: bool = False,
           gateway: str | None = None, operator_confirm: bool = False) -> dict:
    pager._check_slot_name(name)
    if mode not in pager.CLUSTER_MODES:
        raise pager.PagerError(f"mode must be one of {', '.join(pager.CLUSTER_MODES)}")

    def change(text: str, config: dict) -> str:
        if name in config["clusters"]:
            raise pager.PagerError(f"cluster {name!r} already exists")
        listed = _canonical(config, members or [], name)
        text = pager_onboard.set_key_text(text, _TABLE, name, "mode", pager_onboard.toml_str(mode))
        text = pager_onboard.set_key_text(text, _TABLE, name, "members", _members_literal(listed))
        if silo:
            text = pager_onboard.set_key_text(text, _TABLE, name, "silo", "true")
        if gateway:
            text = pager_onboard.set_key_text(text, _TABLE, name, "gateway", pager_onboard.toml_str(gateway))
            # checked before the write: a refused create must leave no cluster behind to block the retry
            _check_gateway_took(pager.parse_config(tomllib.loads(text)), name, gateway)
        return text

    config = _edit(root, change, operator_confirm)
    pager._log(root, "cluster_create", cluster=name, mode=mode, members=_listed(config["clusters"][name]),
               silo=silo, gateway=config["clusters"][name]["gateway"])
    return {"cluster": name, **config["clusters"][name]}


def _check_gateway_took(config: dict, name: str, gateway: str | None) -> None:
    if gateway and config["clusters"][name]["gateway"] is None:
        raise pager.PagerError(f"gateway {gateway!r} is not a slot inside cluster {name!r}")


def configure(root: Path, name: str, *, mode: str | None = None, silo: bool | None = None,
              gateway: str | None = None, clear_gateway: bool = False, operator_confirm: bool = False) -> dict:
    """Change a cluster's mode, silo flag or gateway. A gateway must be a slot inside the cluster."""
    if mode is not None and mode not in pager.CLUSTER_MODES:
        raise pager.PagerError(f"mode must be one of {', '.join(pager.CLUSTER_MODES)}")

    def change(text: str, config: dict) -> str:
        if name not in config["clusters"]:
            raise pager.PagerError(f"no cluster {name!r}")
        if mode is not None:
            text = pager_onboard.set_key_text(text, _TABLE, name, "mode", pager_onboard.toml_str(mode))
        if silo is not None:
            text = pager_onboard.set_key_text(text, _TABLE, name, "silo", "true" if silo else None)
        if clear_gateway:
            text = pager_onboard.set_key_text(text, _TABLE, name, "gateway", None)
        elif gateway is not None:
            text = pager_onboard.set_key_text(text, _TABLE, name, "gateway", pager_onboard.toml_str(gateway))
        return text

    with pager._slot_lock(root, pager_onboard._CONFIG_LOCK):
        config = pager.load_config(root)
        text = change(pager_onboard._read_text(root), config)
        new = pager.parse_config(tomllib.loads(text))
        _check_gateway_took(new, name, gateway if not clear_gateway else None)
        loosened = _guard_seals(config, new, operator_confirm)
        config = pager_onboard._write_config(root, text)
    if loosened:
        pager._log(root, "seal_change_permitted", changes=loosened)
    body = config["clusters"][name]
    pager._log(root, "cluster_set", cluster=name, mode=body["mode"], silo=body["silo"], gateway=body["gateway"])
    return {"cluster": name, **body}


def delete(root: Path, name: str, *, operator_confirm: bool = False) -> dict:
    def change(text: str, config: dict) -> str:
        if name not in config["clusters"]:
            raise pager.PagerError(f"no cluster {name!r}")
        return pager_onboard.remove_table_text(text, name, _TABLE)

    _edit(root, change, operator_confirm)  # a parent that listed it keeps the name as dangling until prune drops it
    (_state_dir(root) / f"{name}.last").unlink(missing_ok=True)
    pager._log(root, "cluster_delete", cluster=name)
    return {"deleted": name}


def _set_members(root: Path, name: str, update, *, create_mode: str | None = None,
                 operator_confirm: bool = False) -> dict:
    """Change one cluster's member list with `update(listed, config) -> listed`. With `create_mode`, a missing
    cluster is created first (join creates; add, remove and leave do not)."""

    def change(text: str, config: dict) -> str:
        cluster = config["clusters"].get(name)
        if cluster is None:
            if create_mode is None:
                raise pager.PagerError(f"no cluster {name!r}; create it first")
            pager._check_slot_name(name)
            text = pager_onboard.set_key_text(text, _TABLE, name, "mode", pager_onboard.toml_str(create_mode))
            cluster = {"members": [], "children": []}
        listed = update(_listed(cluster), config)
        return pager_onboard.set_key_text(text, _TABLE, name, "members", _members_literal(listed))

    config = _edit(root, change, operator_confirm)
    return {"cluster": name, **config["clusters"][name]}


def add(root: Path, name: str, entries: list[str], *, operator_confirm: bool = False) -> dict:
    result = _set_members(root, name, lambda listed, config: listed + [
        e for e in _canonical(config, entries, name) if e not in listed], operator_confirm=operator_confirm)
    pager._log(root, "cluster_add", cluster=name, members=_listed(result))
    return result


def remove(root: Path, name: str, entries: list[str], *, operator_confirm: bool = False) -> dict:
    def update(listed: list[str], config: dict) -> list[str]:
        gone = {config["_names"].get(e, e) for e in entries}
        return [m for m in listed if m not in gone]

    result = _set_members(root, name, update, operator_confirm=operator_confirm)
    pager._log(root, "cluster_remove", cluster=name, members=_listed(result))
    return result


def open_gate(root: Path, name: str, target: str, *, operator_confirm: bool = False) -> dict:
    """Let the members of sealed cluster `name` page cluster `target` outside it, until the gate is closed."""
    def change(text: str, config: dict) -> str:
        cluster = config["clusters"].get(name)
        if cluster is None or not cluster["silo"]:
            raise pager.PagerError(f"{name!r} is not a sealed cluster; only a seal has gates")
        if target not in config["clusters"] or target == name:
            raise pager.PagerError(f"{target!r} is not another cluster a gate can open to")
        opens = cluster["opens"] + ([target] if target not in cluster["opens"] else [])
        return pager_onboard.set_key_text(text, _TABLE, name, "opens", _members_literal(opens))

    config = _edit(root, change, operator_confirm)
    pager._log(root, "gate_open", cluster=name, target=target)
    return {"cluster": name, **config["clusters"][name]}


def close_gate(root: Path, name: str, target: str) -> dict:
    """Seal it again. Closing never needs permission."""
    def change(text: str, config: dict) -> str:
        cluster = config["clusters"].get(name)
        if cluster is None or target not in cluster["opens"]:
            raise pager.PagerError(f"cluster {name!r} has no gate open to {target!r}")
        opens = [o for o in cluster["opens"] if o != target]
        return pager_onboard.set_key_text(text, _TABLE, name, "opens", _members_literal(opens) if opens else None)

    config = _edit(root, change)
    pager._log(root, "gate_close", cluster=name, target=target)
    return {"cluster": name, **config["clusters"][name]}


def _check_gate(root: Path, config: dict, name: str, sender: str, reply_to: str | None) -> None:
    """A sealed sender pages a cluster holding outsiders only through an open gate, or to answer it (R117).
    Without this, any cluster made around an outsider would be a way out of the seal."""
    walls = pager.silos_of(config, sender)
    if not walls or sender == pager.OPERATOR_SLOT:
        return
    outside = [s for s in config["clusters"][name]["expanded"]
               if s != sender and not walls & pager.silos_of(config, s)]
    if not outside or any(name in config["clusters"][w]["opens"] for w in walls):
        return
    if reply_to:
        owner, parent = pager._lookup(root, reply_to)
        # a page from another Nest names that repo's agents and clusters: it opens nothing in this one
        if owner == sender and not parent.get("from_nest") and (
                parent.get("from_cluster") == name or outside == [parent.get("from")]):
            return
    wall = sorted(walls)[0]
    raise pager.PagerError(
        f"{sender!r} is sealed in silo {wall} and cluster {name!r} is outside it. If you need to reach it, ask "
        f"the user to open a gate; only after they say yes run: cluster open {wall} {name} --operator-confirm "
        f"(MCP: action open, name {wall}, target {name}, operator_confirm true).")


def _own_slot(root: Path, session: str) -> str:
    slot = pager_onboard.bound_slot_for(pager.load_config(root), session)
    if not slot:
        raise pager.PagerError("this chat has no slot; join the pager first")
    return slot


def join(root: Path, name: str, session: str, *, mode: str = "all", operator_confirm: bool = False) -> dict:
    """The calling chat's slot joins the cluster; a missing cluster is created with `mode`. A chat that is not
    on the pager yet joins it first, under its agent id, so one request does both."""
    if mode not in pager.CLUSTER_MODES:
        raise pager.PagerError(f"mode must be one of {', '.join(pager.CLUSTER_MODES)}")
    config = pager.load_config(root)
    slot = pager_onboard.bound_slot_for(config, session)
    onboarded = not slot
    if onboarded:
        if name not in config["clusters"]:  # a name that cannot be a cluster is refused before anything changes
            pager._check_slot_name(name)
            owner = config["_names"].get(name)
            if owner is not None:
                raise pager.PagerError(f"cluster name {name!r} is already used by slot {owner!r}")
        slot = pager_onboard.join(root, None, session)["slot"]
    try:
        result = _set_members(root, name, lambda listed, config: listed + ([slot] if slot not in listed else []),
                              create_mode=mode, operator_confirm=operator_confirm)
    except pager.PagerError as exc:
        if not onboarded:
            raise
        raise pager.PagerError(f"{exc} (This chat did join the pager, as {slot!r}; only the cluster step was "
                               "refused.)") from exc
    pager_onboard.note_activity(root, slot)  # R120
    pager._log(root, "cluster_join", cluster=name, slot=slot)
    extra = {"joined_pager": True, "hooks": pager_onboard.hooks_installed(root)} if onboarded else {}
    return {**result, "slot": slot, **extra}


def leave(root: Path, name: str, session: str, *, operator_confirm: bool = False) -> dict:
    slot = _own_slot(root, session)
    result = _set_members(root, name, lambda listed, config: [m for m in listed if m != slot],
                          operator_confirm=operator_confirm)
    pager_onboard.note_activity(root, slot)  # R120
    pager._log(root, "cluster_leave", cluster=name, slot=slot)
    return {**result, "slot": slot}


def listing(root: Path) -> list[dict]:
    config = pager.load_config(root)
    return [{"cluster": name, **body} for name, body in sorted(config["clusters"].items())]


def clusters_of(config: dict, slot: str) -> list[str]:
    """Every cluster a slot is inside, directly or through nesting."""
    return sorted(name for name, body in config["clusters"].items() if slot in body["expanded"])


# --- sending ----------------------------------------------------------------------


def _readiness(root: Path, config: dict, slots: list[str]) -> tuple[int, int]:
    """(tier, fewest unread among them): lower is readier. Tier 0: a live idle listener. 1: someone holds the
    slot (a chat, a wake command or a watching reader). 2: nobody does, such as an agent that left."""
    from hive_planner.pager_listen import listener_live, reader_live

    def tier(slot: str) -> int:
        if listener_live(root, slot):
            return 0
        body = config["slots"].get(slot, {})
        return 1 if body.get("session") or body.get("wake") or reader_live(root, slot) else 2

    if not slots:
        return (3, 0)
    return min((tier(s), pager.unread_count(root, s)) for s in slots)


def _pick(root: Path, config: dict, name: str, entries: list[str], sender: str) -> str:
    """`any` mode: the readiest entry (a slot, or a member cluster judged by its slots); ties in turn."""
    last_file = _state_dir(root) / f"{name}.last"
    try:
        last = last_file.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):  # ValueError: damaged, so the turn order starts over; the send goes on
        last = ""
    order = sorted(entries)
    if last in order:
        cut = order.index(last) + 1
        order = order[cut:] + order[:cut]

    def slots_of(entry: str) -> list[str]:
        if entry in config["clusters"]:
            return [s for s in config["clusters"][entry]["expanded"] if s != sender]
        return [entry]

    choice = min(order, key=lambda e: _readiness(root, config, slots_of(e)))
    last_file.parent.mkdir(parents=True, exist_ok=True)
    pager._write_small(last_file, choice)
    return choice


def route(root: Path, config: dict, name: str, sender: str | None) -> list[str]:
    """The slots one send to cluster `name` reaches (R106, R107). See the module docstring. A sender of None
    is outside every cluster here: a page from another Nest (R108)."""
    body = config["clusters"][name]
    inside = sender is not None and sender in body["expanded"]
    if body["gateway"] and not inside:
        return [body["gateway"]]
    entries = [m for m in body["members"] if m != sender]
    entries += [c for c in body["children"]
                if any(s != sender for s in config["clusters"][c]["expanded"])]
    if body["mode"] == "any" and entries:
        entries = [_pick(root, config, name, entries, sender)]
    out: list[str] = []
    for entry in entries:
        for slot in route(root, config, entry, sender) if entry in config["clusters"] else [entry]:
            if slot != sender and slot not in out:
                out.append(slot)
    return out


def page_cluster(root: Path, name: str, sender: str, body: str, *, as_cluster: str | None = None,
                 from_nest: str | None = None, **kwargs) -> dict:
    """Send one page to a cluster. Returns the copies written and the members skipped with why.

    With `from_nest` (R108) the page comes from another Nest: the sender and `as_cluster` are that Nest's
    (checked there), and routing treats the sender as outside every cluster here."""
    config = pager.load_config(root)
    if name not in config["clusters"]:
        raise pager.PagerError(f"no cluster {name!r}")
    from_slot = pager._check_slot_name(sender) if from_nest else pager.resolve_slot(config, sender)
    if as_cluster is not None and not from_nest:
        if as_cluster not in config["clusters"]:
            raise pager.PagerError(f"no cluster {as_cluster!r} to send as")
        if from_slot not in config["clusters"][as_cluster]["expanded"]:
            raise pager.PagerError(f"{from_slot!r} is not inside cluster {as_cluster!r}, so it cannot send as it")
        if as_cluster == name:
            raise pager.PagerError(f"to reach your own cluster, page {name!r} without --as")
    if not from_nest:
        _check_gate(root, config, name, from_slot, kwargs.get("reply_to"))
    targets = route(root, config, name, None if from_nest else from_slot)
    if not targets:
        raise pager.PagerError(f"cluster {name!r} has no member to page (the sender is not paged by its own send)")
    # 12 hex like a page id: the chat merges a send's copies by <cluster>/<batch>, and at 6 a busy cluster was
    # likely to draw one batch twice within a few thousand sends, folding two messages into one
    batch = uuid.uuid4().hex[:12]
    thread = kwargs.pop("thread", None) or (None if kwargs.get("reply_to") and not from_nest
                                            else uuid.uuid4().hex[:12])
    # The thread is checked once for the whole send, before any copy: a closed or spent thread refuses it with
    # one escalation, not one per member. Each copy's own check then counts this send as the one hop it is.
    on_thread = thread
    if on_thread is None:  # a reply joins its parent's thread
        parent = pager._lookup(root, kwargs["reply_to"])[1]
        on_thread = parent.get("thread") or parent["id"]
    pager._thread_gate(root, on_thread, config["timing"])
    records, skipped = [], []
    for slot in targets:
        try:
            records.append(pager.page(root, slot, sender, body, thread=thread, cluster=f"{name}/{batch}",
                                      from_cluster=as_cluster, from_nest=from_nest, **kwargs))
        except pager.PagerError as exc:
            skipped.append({"slot": slot, "error": str(exc)})
    if not records:
        raise pager.PagerError(f"no member of cluster {name!r} took the page: "
                               + "; ".join(f"{s['slot']}: {s['error']}" for s in skipped))
    mode = config["clusters"][name]["mode"]
    pager._log(root, "cluster_page", cluster=name, mode=mode, batch=batch, ids=[r["id"] for r in records],
               skipped=[s["slot"] for s in skipped], **{"from": from_slot},
               **({"as": as_cluster} if as_cluster else {}))
    return {"cluster": name, "mode": mode, "records": records, "skipped": skipped,
            **({"as": as_cluster} if as_cluster else {})}
