"""Nests: each repo's pager is a Nest, and Nests page each other (spec pager_system, R108).

A Nest holds a repo's slots and clusters. Its name is `[nest] name`, or the repo folder's name made into a
slot-style name. Nests on one machine are linked by folder: `[nests.<peer>] root = "<the other repo>"`. A
link must go both ways: a Nest takes a page only from a peer it lists, whose listed folder is the folder the
page really came from, so one Nest cannot pose as another.

Addresses: `<peer>:<cluster>` reaches that cluster in the other Nest (through its gateway, R107); `<peer>`
alone reaches the other Nest's gateway (`[nest] gateway`, a cluster or slot). A single slot in another Nest
can be paged only as an answer: when it is the page's reply target and the other Nest's outbox shows that
slot sent the page being answered to this Nest. Nests are sealed from each other the way silos are.

Delivery writes the page into the other repo's mailboxes with that repo's config, so its own listener wakes
its agent. Each send is noted in the sender's outbox (store/nests/outbox.jsonl): the answer check above uses
it, and `wait-reply --id` still works because the answer's reply_to is the id the sender was given. The
copies carry `from_nest` (and `from_cluster` with `--as`), and the card's reply line answers across.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
from pathlib import Path

from . import pager, pager_onboard

_NEST_LOCK = "_nests"
_OUTBOX_WAIT_S = 10.0  # how long an answer waits for the sender's outbox row ...
_FRESH_PAGE_S = 60.0  # ... when the page it answers arrived within this long


def _outbox(root: Path) -> Path:
    return pager.store_paths(root)["store"] / "nests" / "outbox.jsonl"


def nest_name(root: Path, config: dict | None = None) -> str:
    """This repo's Nest name: [nest] name, else the folder's name in slot-name form."""
    config = config or pager.load_config(root)
    if config["nest"]["name"]:
        return config["nest"]["name"]
    raw = re.sub(r"[^a-z0-9_-]+", "-", Path(root).resolve().name.lower()).strip("-_")
    raw = re.sub(r"^[^a-z]+", "", raw)[:32].rstrip("-_")
    return raw or "nest"


def _same_folder(a: Path | str, b: Path | str) -> bool:
    return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))


def _peer_view(root: Path, me: str, name: str, body: dict) -> dict:
    """What this Nest knows of one linked peer: reachable, its real name, and whether it links back."""
    peer_root = Path(body["root"])
    view = {"nest": name, "root": body["root"], "reachable": False, "name_matches": False, "links_back": False,
            "enabled": False, "handshake": False}
    if not (peer_root / pager.CONFIG_NAME).is_file():
        return view
    try:
        theirs = pager.load_config(peer_root)
    except pager.PagerError as exc:
        return {**view, "error": str(exc)}
    back = theirs["nests"].get(me)
    view.update(reachable=True, name_matches=nest_name(peer_root, theirs) == name,
                links_back=bool(back) and _same_folder(back["root"], root), enabled=theirs["nest"]["enabled"])
    view["handshake"] = view["name_matches"] and view["links_back"] and view["enabled"]  # R109
    return view


def handshake_gap(view: dict) -> str:
    """Why a peer's handshake does not hold, in a few words (R110 Nest map); '' when it holds."""
    for key, words in (("reachable", "not reachable"), ("name_matches", "name changed"),
                       ("links_back", "no link back"), ("enabled", "switched off there")):
        if not view.get(key):
            return words
    return ""


def show(root: Path) -> dict:
    config = pager.load_config(root)
    me = nest_name(root, config)
    return {"nest": me, "root": str(Path(root).resolve()), "gateway": config["nest"]["gateway"],
            "enabled": config["nest"]["enabled"], "clusters": sorted(config["clusters"]),
            "peers": [_peer_view(root, me, n, b) for n, b in sorted(config["nests"].items())]}


def _write_peer(root: Path, peer: str, peer_root: Path | None) -> None:
    def change(text: str, config: dict) -> str:
        if peer_root is None:
            if peer not in config["nests"]:
                raise pager.PagerError(f"no linked Nest {peer!r}")
            return pager_onboard.remove_table_text(text, peer, "nests")
        return pager_onboard.set_key_text(text, "nests", peer, "root", pager_onboard.toml_str(peer_root.as_posix()))

    with pager._slot_lock(root, pager_onboard._CONFIG_LOCK):
        config = pager.load_config(root)
        pager_onboard._write_config(root, change(pager_onboard._read_text(root), config))


def _check_name_free(root: Path, name: str, folder: Path) -> None:
    """A link name already used for another live repo is not taken over: that repo's pages would start
    bouncing with nothing to say why. A link to a folder that is gone (the repo moved) may be replaced."""
    old = pager.load_config(root)["nests"].get(name)
    if old is None:
        return
    held = root / old["root"]
    if (held / pager.CONFIG_NAME).is_file() and not _same_folder(held, folder):
        raise pager.PagerError(f"{root.resolve().name} already has a Nest called {name!r} linked, at "
                               f"{held.resolve().as_posix()}. Unlink it first (`nest unlink {name}`), or give one "
                               "of the two repos another name (`nest set --name`).")


def link(root: Path, peer: str, peer_root: str | Path, *, both: bool = False) -> dict:
    """Link this Nest to the Nest in another repo folder. With `both`, the other repo links back too."""
    pager._check_slot_name(peer)
    if not str(peer_root).strip():
        raise pager.PagerError("name the other repo's folder (a blank folder would mean wherever this runs)")
    # A relative folder is taken from this repo, not from the process's working folder (an MCP server's may be
    # any repo, and `both` writes into the folder found).
    peer_root = (Path(root) / Path(peer_root)).resolve()
    if not (peer_root / pager.CONFIG_NAME).is_file():
        raise pager.PagerError(f"{peer_root} holds no {pager.CONFIG_NAME}; it is not a Nest yet")
    if _same_folder(peer_root, root):
        raise pager.PagerError("a Nest cannot link to itself")
    theirs = nest_name(peer_root)
    if theirs != peer:
        raise pager.PagerError(f"the Nest in {peer_root} is called {theirs!r}, not {peer!r}")
    me = nest_name(root)
    _check_name_free(Path(root), peer, peer_root)  # both sides are checked before either is written
    if both:
        _check_name_free(peer_root, me, Path(root).resolve())
    _write_peer(root, peer, peer_root)
    if both:
        _write_peer(peer_root, me, Path(root).resolve())
    pager._log(root, "nest_link", peer=peer, peer_root=peer_root.as_posix(), both=both)
    return {"nest": me, "linked": peer, "root": peer_root.as_posix(), "both": both,
            "peer": _peer_view(root, me, peer, {"root": peer_root.as_posix()})}


def unlink(root: Path, peer: str) -> dict:
    _write_peer(root, peer, None)
    pager._log(root, "nest_unlink", peer=peer)
    return {"unlinked": peer}


def configure(root: Path, *, name: str | None = None, gateway: str | None = None,
              clear_gateway: bool = False, enabled: bool | None = None, operator_confirm: bool = False) -> dict:
    """Set this Nest's name, gateway or communication switch (R109). Renaming breaks peers' links until they
    link the new name."""
    def change(text: str) -> str:
        if enabled is not None:
            text = pager_onboard.set_key_text(text, "nest", "", "enabled", "true" if enabled else "false")
        if name is not None:
            text = pager_onboard.set_key_text(text, "nest", "", "name", pager_onboard.toml_str(pager._check_slot_name(name)))
        if clear_gateway:
            text = pager_onboard.set_key_text(text, "nest", "", "gateway", None)
        elif gateway is not None:
            text = pager_onboard.set_key_text(text, "nest", "", "gateway", pager_onboard.toml_str(gateway))
        return text

    opened = []
    with pager._slot_lock(root, pager_onboard._CONFIG_LOCK):
        if gateway is not None and not clear_gateway:
            # a misspelled gateway would only show up later, as a refusal in the other repo
            config = pager.load_config(root)
            slot = config["_names"].get(gateway)
            if gateway not in config["clusters"] and (slot is None or slot in pager.RESERVED):
                raise pager.PagerError(f"gateway {gateway!r} is not a cluster or agent in this repo")
            # a single agent as the gateway can be paged from other repos, past any seal around it
            already = config["_names"].get(config["nest"]["gateway"]) == slot
            if gateway not in config["clusters"] and pager.silos_of(config, slot) and not already:
                from hive_planner import pager_clusters

                opened = [f"lets other repos page sealed agent {slot!r} directly"]
                pager_clusters.ask_user(opened, operator_confirm)
        pager_onboard._write_config(root, change(pager_onboard._read_text(root)))
    if opened:
        pager._log(root, "seal_change_permitted", changes=opened)
    return show(root)


# --- sending ----------------------------------------------------------------------


def parse_address(address: str) -> tuple[str, str | None]:
    peer, _, target = address.partition(":")
    return peer, (target or None)


def is_address(root: Path, address: str) -> bool:
    """`peer:target`, or a bare linked Nest's name that is not also a local slot or cluster (local wins)."""
    if ":" in address:
        return True
    cfg = pager.load_config(root)
    # a local name always wins: a slot, any of its aliases, or a cluster
    return address in cfg["nests"] and address not in cfg["_names"] and address not in cfg["clusters"]


def _note_sent(root: Path, rows: list[dict]) -> None:
    path = _outbox(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with pager._slot_lock(root, _NEST_LOCK):
        with open(path, "ab") as fh:
            fh.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8"))


def _sent_by(root: Path, page_id: str) -> dict | None:
    """The outbox row for a page this Nest delivered elsewhere, or None."""
    try:
        lines = _outbox(root).read_text(encoding="utf-8", errors="replace").splitlines()  # damage spoils one row
    except OSError:
        return None
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("id") == page_id:  # a torn line may parse as a number
            return row
    return None


def _just_arrived(page: dict) -> bool:
    when = pager._parse_or_none(page.get("ts_utc"))
    return when is not None and (pager._now() - when).total_seconds() < _FRESH_PAGE_S


def _sent_row(remote_root: Path, reply_to: str, parent: dict | None) -> dict | None:
    """The other Nest's outbox row for `reply_to`. It is written just after the page is delivered, so a quick
    answer can get here first: for a page that has only just arrived, wait for the row instead of refusing."""
    sent = _sent_by(remote_root, reply_to)
    if sent is None and parent is not None and _just_arrived(parent):
        deadline = time.monotonic() + _OUTBOX_WAIT_S
        while sent is None and time.monotonic() < deadline:
            time.sleep(0.1)
            sent = _sent_by(remote_root, reply_to)
    return sent


def _target(remote_root: Path, remote: dict, me: str, target: str | None, reply_to: str | None,
            parent: dict | None = None) -> tuple[str, str]:
    """('cluster' | 'slot', name) in the other Nest, or a refusal (R108 sealing). `parent` is the page being
    answered, as this Nest received it."""
    gateway = remote["nest"]["gateway"]
    if target is None:
        if not gateway:
            raise pager.PagerError(f"the other Nest has no gateway; page <nest>:<cluster> "
                                   f"(clusters: {', '.join(sorted(remote['clusters'])) or 'none'})")
        target = gateway
    if target in remote["clusters"]:
        return "cluster", target
    slot = remote["_names"].get(target)
    if slot is None:
        raise pager.PagerError(f"the other Nest has no cluster or slot {target!r}")
    answers_it = parent is not None and parent.get("from") == slot
    sent = _sent_row(remote_root, reply_to, parent if answers_it else None) if reply_to else None
    if sent and sent.get("from") == slot and sent.get("to_nest") == me:
        # an answer to the slot that paged this Nest; that may be the person there (its operator slot, R114),
        # which the other Nest's own outbox proves wrote the page
        return "slot", slot
    if slot == pager.OPERATOR_SLOT:
        raise pager.PagerError("the person at the other Nest can only be answered (reply to their own page), "
                               "not paged first")
    if slot in pager.RESERVED:
        raise pager.PagerError(f"the other Nest has no cluster or slot {target!r}")
    if gateway and remote["_names"].get(gateway) == slot:
        return "slot", slot
    raise pager.PagerError("Nests reach each other's clusters or gateway, not single agents: page "
                           "<nest>:<cluster> (a single agent only as the answer to its own page)")


def send(root: Path, address: str, sender: str, body: str, *, as_cluster: str | None = None,
         reply_to: str | None = None, **kwargs) -> dict:
    """Page another Nest (R108). Returns what was delivered there, with the ids the sender may wait on."""
    if kwargs.get("after"):
        raise pager.PagerError("--after names a page in one Nest; it cannot cross to another")
    config = pager.load_config(root)
    me = nest_name(root, config)
    peer, target = parse_address(address)
    if not config["nest"]["enabled"]:
        raise pager.PagerError("Nest communication is off in this repo; turn it on in Settings or `nest set --on`")
    link_row = config["nests"].get(peer)
    if link_row is None:
        raise pager.PagerError(f"no linked Nest {peer!r}; link it with `nest link {peer} <folder>`")
    remote_root = Path(link_row["root"])
    if not (remote_root / pager.CONFIG_NAME).is_file():
        raise pager.PagerError(f"linked Nest {peer!r} is not reachable at {remote_root}")
    try:
        remote = pager.load_config(remote_root)
    except pager.PagerError as exc:  # say whose file it is: "cannot read hive-pager.toml" reads as this repo's
        raise pager.PagerError(f"linked Nest {peer!r} at {remote_root} has a settings problem: {exc}") from exc
    if nest_name(remote_root, remote) != peer:
        raise pager.PagerError(f"the Nest at {remote_root} is no longer called {peer!r}")
    back = remote["nests"].get(me)
    if not back or not _same_folder(back["root"], root):
        raise pager.PagerError(f"Nest {peer!r} does not take pages from {me!r}: it must link back "
                               f"(`nest link {me} {Path(root).resolve().as_posix()}` in that repo, or link --both)")
    if not remote["nest"]["enabled"]:
        raise pager.PagerError(f"Nest {peer!r} has Nest communication switched off")
    from_slot = pager.resolve_slot(config, sender)
    bound = pager.bound_slot()
    if bound and from_slot != bound:
        raise pager.PagerError(f"HIVE_PAGER_SLOT is {bound!r}; this session may not send as {from_slot!r}")
    if as_cluster is not None:
        if as_cluster not in config["clusters"] or from_slot not in config["clusters"][as_cluster]["expanded"]:
            raise pager.PagerError(f"{from_slot!r} is not inside cluster {as_cluster!r}, so it cannot send as it")
    thread = parent = None
    if reply_to:
        _, parent = pager._lookup(root, reply_to)
        if parent.get("from_nest") != peer:
            raise pager.PagerError(f"page {reply_to!r} did not come from Nest {peer!r}")
        thread = parent.get("thread") or parent["id"]
        # Each repo holds only the pages delivered to it, so a conversation across two is judged on both:
        # without this it ran to twice the hop limit, and closing it here did not stop replies from here.
        pager._thread_gate(root, thread, config["timing"], extra_hops=pager._hops(remote_root, thread))
    kind, name = _target(remote_root, remote, me, target, reply_to, parent)
    common = dict(reply_to=reply_to, thread=thread, from_nest=me, **kwargs)
    if kind == "cluster":
        from hive_planner import pager_clusters
        out = pager_clusters.page_cluster(remote_root, name, from_slot, body, as_cluster=as_cluster, **common)
        records = out["records"]
        skipped = out["skipped"]
    else:
        records = [pager.page(remote_root, name, from_slot, body, from_cluster=as_cluster, **common)]
        skipped = []
    now = pager._iso(pager._now())
    try:
        _note_sent(root, [{"id": r["id"], "from": from_slot, "to_nest": peer, "to": r["to"], "thread": r["thread"],
                           "ts": now} for r in records])
    except (OSError, pager.PagerError) as exc:
        # the page is already in the other repo: reporting a failure here would have the sender send it twice
        pager._log(root, "nest_outbox_failed", to_nest=peer, ids=[r["id"] for r in records], error=str(exc))
    pager._log(root, "nest_send", to_nest=peer, target=name, ids=[r["id"] for r in records], **{"from": from_slot})
    pager._log(remote_root, "nest_receive", from_nest=me, target=name, ids=[r["id"] for r in records])
    return {"nest": peer, "target": name, "kind": kind, "records": records, "skipped": skipped}


def prune_outbox(root: Path, cutoff: dt.datetime, dry_run: bool = False) -> int:
    """Drop outbox rows older than `cutoff` (R105 history_days). Returns how many (would) go."""
    path = _outbox(root)
    if not path.is_file():
        return 0
    with pager._slot_lock(root, _NEST_LOCK):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        keep = []
        for line in lines:
            try:
                row = json.loads(line)
                when = pager._parse_or_none(row.get("ts")) if isinstance(row, dict) else None
            except ValueError:
                when = None
            if when is None or when >= cutoff:
                keep.append(line)
        gone = len(lines) - len(keep)
        if gone and not dry_run:
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_bytes("".join(line + "\n" for line in keep).encode("utf-8"))
            try:
                os.replace(tmp, path)
            except OSError:
                # a reader holds it this instant (Windows; Messages reads the outbox on every refresh): the
                # next prune trims it, and the rest of this prune still runs
                tmp.unlink(missing_ok=True)
                return 0
    return gone
