"""Stop-hook listener for hive-pager: wakes an idle chat when a page arrives (spec pager_system, D19).

Registered as a Stop hook with asyncRewake, with the slot name as its argument:
    py -3.11 scripts/pager_listen_hook.py agent06
Claude Code passes the session JSON on stdin; the listener is bound to the slot's configured session.
Exit 2 (a page arrived) wakes the idle chat. Exit 0 (no page, another listener, or another session) does not.
The core logic lives in src/hive_planner/pager_listen.py; this file only wires stdin and argv to it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_SECONDS = 43000.0  # under the hook timeout (43200 s) so the listener exits on its own first


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        sys.stderr.write("usage: pager_listen_hook.py <slot> [seconds]\n")
        return 1
    sys.path.insert(0, str(REPO / "src"))
    from hive_planner import pager
    from hive_planner.pager_listen import listen, listener_live
    from hive_planner.pager_onboard import hook_root

    pager._utf8_output()  # the wake text holds the project's path; the chat reads it as UTF-8
    root = hook_root(REPO)  # the repo this chat is in, which need not be the one holding this script

    if argv[1] == "--status":  # `pager_listen_hook.py --status <slot>`: exit 0 when the wake chain is live
        if len(argv) < 3:
            sys.stderr.write("usage: pager_listen_hook.py --status <slot>\n")
            return 1
        try:
            _, slot = pager._resolve(root, argv[2])
        except pager.PagerError as exc:
            sys.stderr.write(f"{exc}\n")
            return 1
        live = listener_live(root, slot)
        print(f"listener {slot}: {'live' if live else 'none (chain broken until the next turn ends)'}")
        return 0 if live else 1

    seconds = float(argv[2]) if len(argv) > 2 else DEFAULT_SECONDS
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    session_id = str(payload.get("session_id") or "")

    try:
        from hive_planner.pager_listen import slot_for_session

        slot = slot_for_session(root, argv[1], session_id)  # R75: the slot bound to this chat, not only argv[1]
        return listen(root, slot, session_id, seconds=seconds, out=sys.stderr,
                      agent_id=str(payload.get("agent_id") or ""), prompt_id=str(payload.get("prompt_id") or ""),
                      input_keys=tuple(str(k) for k in payload))
    except (pager.PagerError, OSError):
        return 0  # unknown slot, unreadable config or store: the hook must not block the session


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
