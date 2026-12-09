"""Listener that wakes an idle chat when a page arrives (spec pager_system, D19).

A Stop hook runs this with asyncRewake, so it starts when an agent turn ends and blocks in the background.
When an unread page for the bound slot arrives it writes the page lines to stderr and returns 2. Claude Code
turns exit 2 into a wake of the idle session, and the wake text tells the agent to run `wait`.
Otherwise it returns 0 at its deadline.

Rules:
- Bound by session: the slot's `session` in hive-pager.toml must equal the hook's session_id. Any other
  session in the project gets exit 0 and nothing else, so one hook serves every chat safely.
- Read-only: it never moves the read cursor. The agent still takes its pages with `wait`.
- Wakes once per page: the newest woken seq is saved, so a page already announced does not wake again.
- One listener per slot: a live heartbeat from another listener means this one exits 0.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import TextIO

from . import pager, pager_claims

BEAT_STALE_S = 15.0  # a heartbeat older than this belongs to a dead listener
POLL_S = 1.0
WAKE_LINES = 20  # TL69: PAGE lines in one wake text; the rest are counted


def _json_read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _number(data: dict, key: str) -> float:
    """A number from a listener state file; a garbled value reads as 0 (stale beat, nothing woken yet)."""
    try:
        return float(data.get(key, 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def listener_live(root: Path, slot: str) -> bool:
    """True when a listener for this slot wrote its heartbeat recently (a Stop-hook listener is waiting).

    A listener that timed out while the chat sat idle is not replaced until the chat's next turn ends,
    so this is the signal that the wake chain is broken (Rosetta execution.listener_rearming)."""
    beat = pager.store_paths(root)["store"] / f"listen-{slot}.beat"
    prior = _json_read(beat)
    return time.time() - _number(prior, "at") < BEAT_STALE_S


def reader_live(root: Path, slot: str) -> bool:
    """True while a `watch` for this slot writes its heartbeat, the same test the daemon uses before an owned
    wake. Trace only for the listener (R98, D45): it never stops listening because of it. The two heartbeats
    keep their own formats on purpose (R69): the listener's names its pid so a listener can tell itself from
    another (15 s window); the watch's is a UTC time that `status` and the daemon read (60 s)."""
    return pager._fresh(pager._read_beat(root, slot, "heartbeat"), pager._now())


def _fresh_unread(root: Path, slot: str, woke_seq: int) -> list[dict]:
    """Unread pages newer than the last page this listener woke for, oldest first."""
    records, _ = pager.read_slot(pager.slot_mailbox(root, slot))
    cursor = pager.read_cursor(root, slot)
    return sorted((r for r in pager.latest_states(records).values()
                   if pager._unread(r, cursor) and r["seq"] > woke_seq), key=lambda r: r["seq"])


def slot_for_session(root: Path, hint: str, session_id: str) -> str:
    """The slot this session's listener serves (R75: binding is by session id).

    The hook command names one slot, but Claude Code snapshots hooks at session start, so one registered
    command must serve every chat in the project. The named slot wins when it is bound to this session;
    otherwise the slot whose `session` is this session id; otherwise the named slot (which stays silent)."""
    if not session_id:
        return hint
    config = pager.load_config(root)
    named = config["_names"].get(hint)
    if named and config["slots"][named].get("session") == session_id:
        return named
    bound = sorted(name for name, body in config["slots"].items() if body.get("session") == session_id)
    return bound[0] if bound else hint


def listen(root: Path, slot_name: str, session_id: str, *, seconds: float, out: TextIO,
           poll: float = POLL_S, clock=time.monotonic, agent_id: str = "", prompt_id: str = "",
           input_keys: tuple[str, ...] = ()) -> int:
    """Block until a page for the bound slot arrives (return 2) or `seconds` pass (return 0).

    `agent_id` (S17 common input) is set when the Stop fired inside a subagent or an in-process teammate; the
    bound chat is the main agent, so such a Stop never starts a listener (R93). `prompt_id` is the prompt
    whose turn just ended; it goes on `listen_start` and on this listener's `wake` lines (R93, R87)."""
    config, slot = pager._resolve(root, slot_name)
    trace = {"prompt_id": prompt_id} if prompt_id else {}

    def end(reason: str, code: int) -> int:
        # R87, TL72: every exit writes one `listen_end` naming its reason
        pager._log(root, "listen_end", slot=slot, session=session_id, reason=reason, **trace)
        return code

    bound = config["slots"][slot].get("session")
    if not bound or not session_id or bound != session_id:
        return end("unbound", 0)  # not this slot's session: no wake
    if agent_id:
        return end("subagent", 0)  # a subagent's or teammate's Stop: the main agent's own Stop starts the listener
    if config["slots"][slot].get("wake_path", pager.DEFAULT_WAKE_PATH) != "listen":
        return end("mod_path", 0)  # R96: the slot's idle path is W5 (mod); W4 stays off so one idle path serves it

    store = pager.store_paths(root)["store"]
    store.mkdir(parents=True, exist_ok=True)
    beat = store / f"listen-{slot}.beat"
    state = store / f"listen-{slot}.json"
    me = os.getpid()

    prior = _json_read(beat)
    if time.time() - _number(prior, "at") < BEAT_STALE_S and prior.get("pid") != me:
        return end("other_listener", 0)  # a live listener already covers this slot

    woke = int(_number(_json_read(state), "woke_seq"))
    pager._log(root, "listen_start", slot=slot, session=session_id, pid=me, keys=sorted(input_keys), **trace)
    deadline = clock() + seconds
    try:
        noted = False
        while clock() < deadline:
            # R98, D45: a live watch does not stop the listener (a killed watch leaves a fresh-looking beat for
            # up to 60 s); the wake claim (R97) gives one wake. The first sighting is noted for the trace only.
            if not noted and reader_live(root, slot):
                pager._log(root, "listen_note", slot=slot, session=session_id, reason="reader_live")
                noted = True
            pager._write_small(beat, json.dumps({"pid": me, "at": time.time()}))
            try:
                fresh = _fresh_unread(root, slot, woke)
            except pager.PagerError:
                fresh = []  # a corrupt mailbox is reported by status; keep listening
            if fresh:
                pager._write_small(state, json.dumps({"woke_seq": fresh[-1]["seq"]}))
                woke = fresh[-1]["seq"]
                # R97: wake only for pages whose claim this listener wins; another path already woke the rest
                fresh = [rec for rec in fresh if pager_claims.claim(root, slot, rec, "W4", **trace)["won"]]
            if fresh:
                # TL69, R79: the take command first, then at most WAKE_LINES page lines, so the wake text stays
                # far under the hook output cap however many pages wait
                out.write(f'Take them with: py -3.11 -m hive_planner.pager --root "{root}" wait {slot}\n')
                for rec in fresh[:WAKE_LINES]:
                    out.write(f"PAGE {slot} seq={rec['seq']} id={rec['id']} from={rec['from']}\n")
                if len(fresh) > WAKE_LINES:
                    out.write(f"and {len(fresh) - WAKE_LINES} more\n")
                out.flush()
                return end("woke", 2)
            time.sleep(poll)
        return end("deadline", 0)
    finally:
        if _json_read(beat).get("pid") == me:
            try:
                beat.unlink()
            except OSError:
                pass
