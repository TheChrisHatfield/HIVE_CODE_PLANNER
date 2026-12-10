"""Session hooks for hive-pager: bind the chat's environment and trace each turn (spec pager_system, R56, R87).

Two modes, each with the slot name as its argument:
    py -3.11 scripts/pager_session_hook.py session-start agent06   (SessionStart hook)
    py -3.11 scripts/pager_session_hook.py turn agent06            (UserPromptSubmit hook, log only)

Both act only for the chat whose session id the slot is bound to; every other chat gets exit 0 and nothing.
Exception (R103): with onboard.self_join = "auto", session-start first joins a new, unbound chat under its
agent id, so it is bound by the time the rest runs.
- session-start appends `export HIVE_PAGER_SLOT=<slot>` and `export HIVE_PAGER_SESSION=<session_id>` to
  CLAUDE_ENV_FILE (S17), so `wait` in that chat's Bash commands can name its session on the `take` line.
- turn writes one `turn_start` line (slot, session, prompt_id) to pager.log, so a wake joins to the turn it
  started (R65, R93). It prints nothing: UserPromptSubmit stdout would be added to the prompt.
The store root is HIVE_PAGER_ROOT when set (tests), else the pager repo the chat is in (`hook_root`). Errors
never block the session.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent  # imports come from this checkout; the store may be elsewhere
_SAFE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")  # a value written into a shell `export` line


def _payload() -> dict:
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[1] not in ("session-start", "turn"):
        sys.stderr.write("usage: pager_session_hook.py {session-start|turn} <slot>\n")
        return 1
    sys.path.insert(0, str(REPO / "src"))
    from hive_planner import pager
    from hive_planner.pager_onboard import hook_root

    root = hook_root(REPO)

    payload = _payload()
    session_id = str(payload.get("session_id") or "")
    if argv[1] == "session-start" and session_id and not payload.get("agent_id"):
        try:  # R103: with onboard.self_join = auto a new chat joins under its agent id; other modes do nothing
            from hive_planner.pager_onboard import auto_join

            auto_join(root, session_id, str(payload.get("source") or ""))
        except Exception:  # noqa: BLE001 - a hook never blocks the session
            pass
    if argv[1] == "session-start" and not payload.get("agent_id"):
        try:  # R105: throttled automatic prune (once per prune.every_hours), so the store never grows unbounded
            from hive_planner.pager_prune import auto

            auto(root)
        except Exception:  # noqa: BLE001 - a hook never blocks the session
            pass
    try:
        from hive_planner.pager_listen import slot_for_session

        config, slot = pager._resolve(root, slot_for_session(root, argv[2], session_id))  # R75, as the listener
    except (pager.PagerError, OSError):
        return 0  # unknown slot or unreadable config: the hook must not block the session
    if not session_id or config["slots"][slot].get("session") != session_id:
        return 0  # not the bound chat
    if payload.get("agent_id"):
        return 0  # R93: a subagent's or teammate's event is not the bound chat's turn

    if argv[1] == "turn":
        prompt_id = str(payload.get("prompt_id") or "")
        pager._log(root, "turn_start", slot=slot, session=session_id, **({"prompt_id": prompt_id} if prompt_id else {}))
        return 0

    env_file = os.environ.get("CLAUDE_ENV_FILE", "").strip()
    if not env_file or not (_SAFE.match(slot) and _SAFE.match(session_id)):
        return 0
    try:
        with open(env_file, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(f"export HIVE_PAGER_SLOT={slot}\nexport HIVE_PAGER_SESSION={session_id}\n")
    except OSError:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
