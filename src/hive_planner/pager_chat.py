"""hive-pager Messages (pager_system R111): the mailboxes read as text-message conversations for the end user.

Every slot mailbox is append-only and a page's newest line holds its status, so one pass over the mailboxes
gives each page once: its first line (when it was sent, its seq for read receipts) and its newest status. Copies
of one group page (the same `cluster` batch tag) become one message with several recipients.

Conversations:
  cluster:<name>  a cluster's group chat: its group pages, and every page on a thread one of them started
  dm:<a>|<b>      two slots paging each other directly (the operator is `You`)
  nest:<peer>     traffic with another repo's Nest, both ways: pages that came in from it, and pages this repo
                  sent to it (read from that repo's store, with their receipts). You can write here (R114):
                  to its gateway, or as the answer to one of its agents' pages to you. nest:<peer>:<cluster>
                  is the same chat, writing to that cluster.
  alerts          escalations and closes the pager wrote to the operator
The operator, the person at the launcher, sends with trust `human`: the launcher is its own confirmation."""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import pager

ME = pager.OPERATOR_SLOT
MESSAGE_KINDS = ("page", "reply", "ping")
ALERT_KINDS = ("escalation", "close")


# --- reading ----------------------------------------------------------------------------------------------


_HISTORY_NAME = re.compile(r"^(?P<slot>.+)-\d{4}-\d{2}$")


def _history(root: Path) -> dict[str, list[Path]]:
    """Each slot's compacted months (R105: prune moves old closed pages to history/<slot>-<YYYY-MM>.jsonl), so a
    conversation keeps its older messages for as long as the pager keeps them (prune.history_days)."""
    folder = pager.store_paths(root)["store"] / "history"
    found: dict[str, list[Path]] = {}
    for path in sorted(folder.glob("*.jsonl")) if folder.is_dir() else []:
        match = _HISTORY_NAME.match(path.stem)
        if match and match["slot"] != pager.ARCHIVE_SLOT:
            found.setdefault(match["slot"], []).append(path)
    return found


_HISTORY_CACHE: dict[str, tuple[tuple[int, int], list[dict]]] = {}


def _history_records(paths: list[Path]) -> list[dict]:
    """The records of these history files. A file is parsed again only when its size or time changed: the
    Messages window reads on every mailbox change, and months of history must not be parsed each time."""
    records = []
    for path in paths:
        try:
            stat = path.stat()
        except OSError:
            continue
        mark = (stat.st_size, stat.st_mtime_ns)
        cached = _HISTORY_CACHE.get(str(path))
        if cached is None or cached[0] != mark:
            parsed = []
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()  # damage spoils one row
            except OSError:
                lines = []
            for line in lines:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue  # a torn line in a history file: skip it, the rest still reads
                if isinstance(rec, dict) and rec.get("id"):
                    parsed.append(rec)
            cached = _HISTORY_CACHE[str(path)] = (mark, parsed)
        records.extend(cached[1])
    return records


def _mailboxes(root: Path) -> list[str]:
    folder = pager.store_paths(root)["slots"]
    live = {p.stem for p in folder.glob("*.jsonl")} if folder.is_dir() else set()
    return sorted((live | set(_history(root))) - {pager.ARCHIVE_SLOT})


def signature(root: Path) -> tuple:
    """Changes whenever a mailbox, a read cursor or the config changes, here or in a linked Nest's store (what
    this repo sent there, and its receipts, are read from that store). The window redraws only then."""
    peers = []
    try:
        config = pager.load_config(root)
    except (pager.PagerError, OSError):
        config = None
    for _, peer_root in _nest_peers(config) if config else []:
        peers.append(_store_marks(peer_root))
    return _store_marks(root), tuple(peers)


def _nest_peers(config: dict) -> list[tuple[str, Path]]:
    """Each linked Nest whose folder still holds a pager config: (name, folder)."""
    out = []
    for peer, row in sorted(config["nests"].items()):
        peer_root = Path(row["root"])
        if (peer_root / pager.CONFIG_NAME).is_file():
            out.append((peer, peer_root))
    return out


def _store_marks(root: Path) -> tuple:
    folder = pager.store_paths(root)["slots"]
    marks = []
    for path in sorted(folder.glob("*")) if folder.is_dir() else []:
        if path.suffix in (".jsonl", ".cursor"):
            try:
                stat = path.stat()
            except OSError:
                continue
            marks.append((path.name, stat.st_size, stat.st_mtime_ns))
    try:
        cfg = (root / pager.CONFIG_NAME).stat().st_mtime_ns
    except OSError:
        cfg = 0
    return cfg, tuple(marks)


_RECEIVABLE = pager.UNREAD_STATES | {"delivered"}  # not queued or blocked: the cursor passes those unseen


def _copies(root: Path) -> list[dict]:
    """Each page in each mailbox once: sent time and seq from its first line, status from its newest."""
    copies = []
    history = _history(root)
    for slot in _mailboxes(root):
        try:
            live, _ = pager.read_slot(pager.slot_mailbox(root, slot))
        except pager.PagerError:
            live = []  # a corrupt mailbox is the pager's to report; the chat shows the rest
        # older months first: a page compacted twice (a crash between the two writes) merges by id below
        records = _history_records(history.get(slot, [])) + live
        cursor = pager.read_cursor(root, slot)
        first: dict[str, dict] = {}
        last: dict[str, dict] = {}
        seen: set[str] = set()  # pages the agent received: its cursor passed a record it could take
        for rec in records:
            first.setdefault(rec["id"], rec)
            last[rec["id"]] = rec
            if rec.get("status") in _RECEIVABLE and cursor >= int(rec.get("seq") or 0):
                seen.add(rec["id"])
        for page_id, head in first.items():
            newest = last[page_id]
            copies.append({"id": page_id, "mailbox": slot, "from": head.get("from"), "to": head.get("to"),
                           "kind": head.get("kind"), "status": newest.get("status"), "ts": head.get("ts_utc"),
                           "seq": head.get("seq", 0), "thread": head.get("thread") or page_id,
                           "reply_to": head.get("reply_to"), "cluster": head.get("cluster"),
                           "from_cluster": head.get("from_cluster"), "from_nest": head.get("from_nest"),
                           # a ping carries no text, and an empty bubble reads as a fault
                           "body": head.get("body") or ("(ping)" if head.get("kind") == "ping" else ""),
                           "trust": head.get("trust"),
                           # retargeted away: the page lives on in its new mailbox (same id)
                           "moved": newest.get("kind") == "retarget",
                           "read": newest.get("status") == "acked" or page_id in seen})
    return copies


def _receipt(recipients: list[dict]) -> str:
    """What the sender sees under its newest message (R111)."""
    if any(r["status"] in ("cancelled", "blocked") for r in recipients):
        return "Not delivered"
    if all(r["read"] for r in recipients):
        return "Read"
    if all(r["status"] == "queued" for r in recipients):
        return "Queued"
    return "Delivered"


def messages(root: Path) -> list[dict]:
    """Every message once, oldest first, each with its conversation key."""
    groups: dict[str, list[dict]] = {}
    for copy in _copies(root):
        key = f"batch:{copy['cluster']}" if copy["cluster"] else f"id:{copy['id']}"
        groups.setdefault(key, []).append(copy)
    out = []
    for copies in groups.values():
        head = min(copies, key=lambda c: (c["ts"] or "", c["seq"]))  # the first copy keeps the time it was sent
        # a page moved to another slot counts once, where it is now: its old copy is not "Not delivered"
        copies = [c for c in copies if not c["moved"]] or copies
        recipients = [{"slot": c["to"], "status": c["status"], "read": c["read"], "id": c["id"]} for c in copies]
        out.append({**{k: head[k] for k in ("id", "from", "kind", "ts", "thread", "reply_to", "from_cluster",
                                            "from_nest", "body", "trust")},
                    "cluster": head["cluster"].split("/", 1)[0] if head["cluster"] else None,
                    "to": sorted({c["to"] for c in copies}), "recipients": recipients,
                    "open": any(c["status"] in pager.SLOT_WORK_STATES for c in copies),
                    "receipt": _receipt(recipients)})
    out.sort(key=lambda m: (m["ts"] or "", m["id"]))
    cluster_threads = {m["thread"]: m["cluster"] for m in out if m["cluster"]}
    for m in out:
        m["conv"] = _conv_of(m, cluster_threads)
        m["to_nest"] = None
    return out


def _mine(m: dict) -> bool:
    """Written by the person at this launcher: the operator slot here, not the operator of another Nest."""
    return m["from"] == ME and not m["from_nest"]


def _sent_to_nests(root: Path, config: dict) -> list[dict]:
    """What this repo sent to each linked Nest (R114). Those pages live in the other repo's store, so they are
    read from there, with the receipts the other repo's agents produced, and filed under nest:<peer> here."""
    from . import pager_nests

    me = pager_nests.nest_name(root, config)
    sent = _outbox_ids(root)
    out = []
    for peer, peer_root in _nest_peers(config):
        try:
            theirs = messages(peer_root)
        except (pager.PagerError, OSError):
            continue  # an unreadable store is that repo's to report; this chat shows the rest
        for m in theirs:
            # Only pages this repo's outbox shows it sent: the other store is not ours, and a record there that
            # merely claims to come from this Nest must never show here as this repo's (or as yours).
            if m["from_nest"] == me and any(sent.get(r["id"]) == peer for r in m["recipients"]):
                out.append({**m, "from_nest": None, "to_nest": peer, "conv": f"nest:{peer}"})
    return out


def _outbox_ids(root: Path) -> dict[str, str]:
    """id -> Nest for every page this repo delivered to another Nest (pager_nests keeps the outbox, R108)."""
    from . import pager_nests

    ids: dict[str, str] = {}
    try:
        lines = pager_nests._outbox(root).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ids
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("id") and row.get("to_nest"):
            ids[row["id"]] = row["to_nest"]
    return ids


def all_messages(root: Path, config: dict | None = None) -> list[dict]:
    """This store's messages and what it sent to other Nests, oldest first."""
    config = config or pager.load_config(root)
    local = messages(root)
    # An answer sent across joins the chat its thread already lives in here: a page from another Nest to one of
    # this repo's clusters is answered in that cluster's chat, not split off into the Nest's chat.
    where = {m["thread"]: m["conv"] for m in local if m["from_nest"]}
    sent = [{**m, "conv": where.get(m["thread"], m["conv"])} for m in _sent_to_nests(root, config)]
    out = local + sent
    out.sort(key=lambda m: (m["ts"] or "", m["id"]))
    return out


def _conv_of(m: dict, cluster_threads: dict) -> str:
    if m["kind"] in ALERT_KINDS or (_mine(m) and m["to"] == [ME]):
        return "alerts"
    if m["cluster"]:
        return f"cluster:{m['cluster']}"
    if m["thread"] in cluster_threads:
        return f"cluster:{cluster_threads[m['thread']]}"
    if m["from_nest"]:
        return f"nest:{m['from_nest']}"
    pair = sorted({m["from"], *m["to"]})
    return "dm:" + "|".join(pair if len(pair) > 1 else pair * 2)


# --- conversations ----------------------------------------------------------------------------------------


def _name(config: dict, slot: str) -> str:
    if slot == ME:
        return "You"
    body = config["slots"].get(slot) or {}
    return body.get("display") or slot


def conversations(root: Path, msgs: list[dict] | None = None) -> list[dict]:
    """The list on the left: newest first, then every cluster that has no message yet."""
    config = pager.load_config(root)
    convs: dict[str, dict] = {}
    for m in all_messages(root, config) if msgs is None else msgs:
        conv = convs.setdefault(m["conv"], {"key": m["conv"], "last_ts": None, "preview": "", "waiting": 0,
                                            "count": 0})
        conv["count"] += 1
        conv["last_ts"] = m["ts"]
        sender = _name(config, m["from"]) if not m["from_nest"] else f"{m['from']}@{m['from_nest']}"
        group = m["conv"].startswith(("cluster:", "nest:"))
        conv["preview"] = f"{sender}: {m['body']}" if group else m["body"]
        if ME in m["to"] and m["open"] and not _mine(m) and not m["to_nest"]:
            conv["waiting"] += 1
    empty = [f"cluster:{name}" for name in config["clusters"]] + [f"nest:{peer}" for peer in config["nests"]]
    for key in empty:  # a cluster or linked Nest with no message yet still has its chat
        convs.setdefault(key, {"key": key, "last_ts": None, "preview": "", "waiting": 0, "count": 0})
    rows = [{**conv, **describe(config, conv["key"])} for conv in convs.values()]
    rows.sort(key=lambda c: (c["last_ts"] is None, "" if c["last_ts"] is None else _neg(c["last_ts"]), c["title"]))
    return rows


def _neg(ts: str) -> str:
    """Sort key that puts the newest ISO time first."""
    return "".join(chr(0x10FFFF - ord(ch)) for ch in ts)


SUBTITLE_NAMES = 8  # a cluster's header names this many members; its chips list every one


def _member_line(names: list[str]) -> str:
    if not names:
        return "no members"
    shown = ", ".join(names[:SUBTITLE_NAMES])
    return shown + (f" and {len(names) - SUBTITLE_NAMES} more" if len(names) > SUBTITLE_NAMES else "")


def describe(config: dict, key: str) -> dict:
    """Title, subtitle, members and whether (and where) the operator may send in this conversation."""
    kind, _, rest = key.partition(":")
    if kind == "cluster":
        body = config["clusters"].get(rest)
        members = body["expanded"] if body else []
        flags = (" · silo" if body and body["silo"] else "") + (f" · gateway {body['gateway']}"
                                                                   if body and body["gateway"] else "")
        return {"kind": "cluster", "title": rest, "members": members,
                "names": {s: _name(config, s) for s in members},
                "subtitle": _member_line([_name(config, s) for s in members]) + flags,
                "target": rest if body else None,
                "readonly": None if body else "This cluster no longer exists."}
    if kind == "dm":
        a, _, b = rest.partition("|")
        b = b or a  # a malformed key names one slot: read it as that slot with itself
        if ME in (a, b):
            other = b if a == ME else a
            known = other in config["slots"]
            return {"kind": "dm", "title": _name(config, other), "members": [other],
                    "subtitle": other if _name(config, other) != other else "agent",
                    "target": other if known and other != ME else None,
                    "readonly": None if known else "This agent is no longer on the pager."}
        return {"kind": "dm", "title": f"{_name(config, a)} & {_name(config, b)}", "members": [a, b],
                "subtitle": "two agents", "target": None,
                "readonly": "Two agents' direct chat: you can read it, not write in it."}
    if kind == "nest":
        peer, _, cluster = rest.partition(":")
        if peer not in config["nests"]:
            readonly = "This Nest is no longer linked. Link it again in Settings to write here."
        elif not config["nest"]["enabled"]:
            readonly = "Nest communication is off in this repo. Turn it on in Settings to write here."
        elif not (Path(config["nests"][peer]["root"]) / pager.CONFIG_NAME).is_file():
            readonly = f"That repo is not reachable at {config['nests'][peer]['root']}. Link it again in Settings."
        else:
            readonly = None
        return {"kind": "nest", "title": f"Nest {peer}" + (f" · {cluster}" if cluster else ""), "members": [],
                "subtitle": f"another repo · you write to {('its cluster ' + cluster) if cluster else 'its gateway'}"
                            ", or answer the agent that paged you",
                "target": rest if readonly is None else None, "peer": peer, "readonly": readonly}
    if kind == "new":
        target = rest
        is_cluster = target in config["clusters"]
        return {"kind": "cluster" if is_cluster else "dm", "title": target, "members": [],
                "subtitle": "new message", "target": target, "readonly": None}
    return {"kind": "alerts", "title": "Pager alerts", "members": [], "subtitle": "escalations and closes",
            "target": None, "readonly": "Alerts come from the pager itself."}


def conversation(root: Path, key: str, msgs: list[dict] | None = None) -> dict:
    """One conversation, oldest message first, with who sent each and the receipt on the operator's newest."""
    config = pager.load_config(root)
    if key.startswith("new:") and _is_nest_address(root, key[4:]):
        peer, _, cluster = key[4:].partition(":")
        if peer not in config["nests"]:
            raise pager.PagerError(f"there is no linked Nest called {peer!r}")
        key = f"nest:{peer}" + (f":{cluster}" if cluster else "")  # R114: that Nest's chat, writing to target
    if key.startswith("new:"):
        target = key[4:]
        if target in pager.RESERVED:
            raise pager.PagerError(f"{target!r} is the pager's own slot, not someone to message")
        if target not in config["clusters"] and target not in config["_names"]:
            raise pager.PagerError(f"there is no agent or cluster called {target!r}")
        # an alias names the same agent: its chat is the slot's own one
        key = f"cluster:{target}" if target in config["clusters"] else dm_key(config["_names"][target])
    shared = key if not key.startswith("nest:") else "nest:" + key[5:].partition(":")[0]
    # rows are changed below (mine, sender): copies, so a list shared with conversations() stays as read
    rows = [dict(m) for m in (all_messages(root, config) if msgs is None else msgs) if m["conv"] == shared]
    for m in rows:
        m["mine"] = _mine(m)
        m["sender"] = (f"{m['from']}@{m['from_nest']}" if m["from_nest"] else _name(config, m["from"]))
        if m["from_cluster"]:
            m["sender"] += f" (for {m['from_cluster']})"
        if m["to_nest"] and not m["mine"]:  # one of this repo's agents writing to the other Nest
            m["sender"] += f" → {', '.join(m['to'])}"
        m["system"] = m["conv"] == "alerts"
    mine = [m for m in rows if m["mine"]]
    for m in rows:
        m["show_receipt"] = bool(mine) and m is mine[-1]
    return {"key": key, **describe(config, key), "messages": rows}


def _is_nest_address(root: Path, target: str) -> bool:
    from . import pager_nests

    return pager_nests.is_address(root, target)


def dm_key(slot: str) -> str:
    """The key of your (the operator's) private chat with one agent (R113)."""
    return "dm:" + "|".join(sorted({ME, slot}))


def only_member(chat: dict, member: str) -> dict:
    """A cluster chat narrowed to one member (R113): what that member said, and what you sent to the cluster.
    Nothing is changed in the pager; the receipt moves to your newest message still in view."""
    # A page from another Nest names that Nest's slot, which may share a local member's name: not this member.
    rows = [dict(m) for m in chat["messages"] if (m["from"] == member and not m["from_nest"]) or m["mine"]]
    mine = [m for m in rows if m["mine"]]
    for m in rows:
        m["show_receipt"] = bool(mine) and m is mine[-1]
    return {**chat, "messages": rows, "member": member}


# --- sending ----------------------------------------------------------------------------------------------


def send(root: Path, key: str, body: str) -> dict:
    """Send as the operator into a conversation (R111): to its cluster or agent, on its thread, answering the
    newest open page the operator received there."""
    body = body.strip()
    if not body:
        raise pager.PagerError("type a message first")
    chat = conversation(root, key)
    if chat["readonly"] or not chat["target"]:
        raise pager.PagerError(chat["readonly"] or "nobody to send to in this conversation")
    rows = chat["messages"]
    answer = next((m for m in reversed(rows) if ME in m["to"] and not m["mine"] and not m["to_nest"]
                   and m["kind"] != "escalation"), None)
    human = dict(trust="human", operator_confirm=True)
    if chat["kind"] == "nest":
        return _send_to_nest(root, chat, rows, answer, body, human)
    # A closed thread (R48) takes no more pages: writing in its chat starts a new thread, as a new text would.
    # The hop limit guards against agents paging each other in a loop; a message from the person is the person
    # in the loop, so at the limit it opens a fresh thread instead of being refused (and escalated to itself).
    limit = pager.load_config(root)["timing"]["hop_limit"]

    def spent(t: str | None) -> bool:
        return bool(t) and (pager._closed(root, t) or pager._hops(root, t) >= limit - 1)

    thread = rows[-1]["thread"] if rows else None
    if spent(thread):
        thread = None
    if answer is not None and spent(answer["thread"]):
        answer = None
    if chat["kind"] == "cluster":
        from . import pager_clusters

        out = pager_clusters.page_cluster(root, chat["target"], ME, body, thread=thread, **human)
        _settle(root, rows)
        return {"conv": chat["key"], "records": out["records"], "skipped": out["skipped"]}
    if answer is not None:
        record = pager.page(root, chat["target"], ME, body, reply_to=next(
            r["id"] for r in answer["recipients"] if r["slot"] == ME), **human)
    else:
        record = pager.page(root, chat["target"], ME, body, thread=thread, **human)
    _settle(root, rows)
    return {"conv": chat["key"], "records": [record], "skipped": []}


def _send_to_nest(root: Path, chat: dict, rows: list[dict], answer: dict | None, body: str, human: dict) -> dict:
    """Write in a Nest chat (R114). An open page to you from one of that Nest's agents is answered, straight to
    that agent (the Nest rule lets an answer reach a single agent); otherwise the page goes to the chat's target,
    the Nest's gateway or the cluster it names (a chat opened at one cluster always writes to it). The other
    Nest's own rules (link, switch, gateway) still apply."""
    from . import pager_nests

    peer = chat["peer"]
    if answer is not None and _spent_there(root, peer, answer["thread"]):
        answer = None  # its thread is closed or at its hop limit over there: write as a new text instead
    target = chat["target"]  # a chosen cluster is written to as asked
    # Nothing takes a page to a Nest with no gateway: without this, one answer after theirs and the chat was
    # stuck until they wrote again. It goes on with whoever answered, answered or not.
    stuck = target == peer and not _has_gateway(root, peer)
    if answer is not None and (answer["open"] or stuck) and target == peer:
        reply_to = next(r["id"] for r in answer["recipients"] if r["slot"] == ME)
        out = pager_nests.send(root, f"{peer}:{answer['from']}", ME, body, reply_to=reply_to, **human)
    else:
        if stuck:  # their thread is spent: the cluster this chat last wrote to, if it wrote to one
            last = next((m["cluster"] for m in reversed(rows) if m["to_nest"] and m["cluster"]), None)
            target = f"{peer}:{last}" if last else target
        if target == peer and stuck and (teams := _peer_clusters(root, peer)):
            raise pager.PagerError(f"{peer} has nobody set to take messages for the whole repo. Press New message "
                                   f"and pick one of its teams: {', '.join(f'{peer}:{t}' for t in teams)}")
        out = pager_nests.send(root, target, ME, body, **human)
    _settle(root, rows)
    return {"conv": chat["key"], "records": out["records"], "skipped": out["skipped"]}


def _peer_clusters(root: Path, peer: str) -> list[str]:
    try:
        peer_root = Path(pager.load_config(root)["nests"][peer]["root"])
        return sorted(pager.load_config(peer_root)["clusters"])
    except (KeyError, pager.PagerError, OSError):
        return []


def _has_gateway(root: Path, peer: str) -> bool:
    try:
        peer_root = Path(pager.load_config(root)["nests"][peer]["root"])
        return bool(pager.load_config(peer_root)["nest"]["gateway"])
    except (KeyError, pager.PagerError, OSError):
        return True  # unreachable: the send itself reports why


def _spent_there(root: Path, peer: str, thread: str) -> bool:
    """Would one more page across be refused on this thread: closed in either repo, or at the hop limit, which
    counts the pages in both (R118)? Refusing would also escalate to the operator, so the answer turns into a new
    text before it gets that far (as R111 does here)."""
    try:
        config = pager.load_config(root)
        peer_root = Path(config["nests"][peer]["root"])
        peer_limit = pager.load_config(peer_root)["timing"]["hop_limit"]
        here, there = pager._all_records(root), pager._all_records(peer_root)
    except (KeyError, pager.PagerError, OSError):
        return False  # unreachable: the send itself reports why
    if pager._closed(root, thread, here) or pager._closed(peer_root, thread, there):
        return True
    theirs = pager._hops(peer_root, thread, there)
    total = pager._hops(root, thread, here) + theirs
    return total >= config["timing"]["hop_limit"] - 1 or theirs >= peer_limit - 1


_SETTLE_FROM = frozenset({"pending", "delivered", "overdue"})


def _settle(root: Path, rows: list[dict]) -> list[str]:
    """You answered in this chat: the pages it holds for you are handled (acked), so its waiting count clears
    and the pager stops treating them as open (R111). Only your own mailbox is touched, page by page under its
    lock; a page whose state already moved (acked, cancelled, escalated) is left as it is."""
    settled = []
    for m in rows:
        if m["mine"] or ME not in m["to"] or not m["open"] or m.get("to_nest"):
            continue  # to_nest: a page to another Nest's person lives in that store, never in this operator's
        for r in m["recipients"]:
            if r["slot"] == ME and pager._transition_if(root, ME, r["id"], _SETTLE_FROM, "acked", ack_by=None):
                settled.append(r["id"])
    return settled
