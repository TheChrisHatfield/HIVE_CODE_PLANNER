"""W2 stop-hook adapter for hive-pager (spec pager_system, R42, T21).

A runtime that supports a Stop hook runs this when an agent turn ends. If the agent's
slot (HIVE_PAGER_SLOT) has unread pages, it asks the runtime to continue the turn so the
agent calls `hive-pager wait`. Otherwise it returns an empty object.

Runtime-agnostic: the core logic is the same for every runtime. Only the reply shape differs:
  claude  -> {"decision": "block", "reason": ...}     (Claude Code Stop hook; source-checked, not run live)
  codex   -> {"decision": "block", "reason": ...}     (Codex Stop hook; partial, not run live)
  cursor  -> {"followup_message": ...}                 (Cursor stop hook; source-checked, not run live)
  gemini  -> {"decision": "deny", "reason": ...}      (Gemini CLI AfterAgent; partial)
  none    -> {}                                        (no continuation, when no unread pages)
Pick the runtime with the first argument or HIVE_PAGER_RUNTIME (default: claude).
Outside the core program on purpose: pager.py knows nothing about any runtime.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent  # imports come from this hook's own checkout, not from cwd
ROOT = Path(os.environ.get("HIVE_PAGER_ROOT") or Path.cwd())  # refined in main(): the chat's pager repo


def _stop_input() -> dict:
    """The Stop hook's stdin JSON, or {} when it is missing or not an object."""
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except (ValueError, OSError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _already_continued(payload: dict) -> bool:
    """Claude Code sets stop_hook_active on the stdin JSON when this hook already continued the turn.

    Blocking again would loop forever if the agent never reads its pages, so skip the block then.
    """
    return bool(payload.get("stop_hook_active"))


# Reply shape per runtime. "source-checked" means the official docs were read, not that the runtime
# was run; "partial" means a third-party copy of the schema was used and the live runtime has not been run yet.
RUNTIMES = {
    "claude": ("decision_block", "source-checked"),   # Claude Code Stop hook
    "codex": ("decision_block", "partial"),     # Codex Stop hook: block continues the run
    "cursor": ("followup", "source-checked"),         # Cursor stop hook: followup_message on stdout
    "gemini": ("deny", "partial"),              # Gemini CLI AfterAgent: deny forces a retry turn
}


def _reply(runtime: str, reason: str | None) -> str:
    if reason is None:
        return json.dumps({})
    shape = RUNTIMES.get(runtime, RUNTIMES["claude"])[0]
    if shape == "followup":
        return json.dumps({"followup_message": reason})
    if shape == "deny":
        return json.dumps({"decision": "deny", "reason": reason})
    return json.dumps({"decision": "block", "reason": reason})


def main() -> int:
    global ROOT
    sys.path.insert(0, str(REPO / "src"))
    from hive_planner import pager, pager_claims
    from hive_planner.pager_onboard import hook_root

    # as the other two hooks: the chat's project first (its shell may have moved elsewhere), then the folder
    ROOT = hook_root(pager.discover_root(Path.cwd()))

    runtime = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("HIVE_PAGER_RUNTIME", "claude")).strip().lower()
    slot = os.environ.get("HIVE_PAGER_SLOT", "").strip()
    payload = _stop_input()
    # R93: agent_id marks a Stop inside a subagent or in-process teammate; the slot is the main agent's.
    if not slot or _already_continued(payload) or payload.get("agent_id"):
        print(_reply(runtime, None))
        return 0
    try:
        # R72, D46: continue only for pages this path wins; a page the idle listener (W4) or a watch (W1)
        # already woke the chat for is not continued for again.
        won = pager_claims.claim_unread(ROOT, slot, "W2", prompt_id=str(payload.get("prompt_id") or ""))
    except (pager.PagerError, OSError):  # a store that cannot be read or written: answer {}, never a traceback
        print(_reply(runtime, None))
        return 0
    if won:
        # R100: one page at a time, each from its own short card
        reason = (f"{len(won)} unread page(s) on slot {slot}; run `py -3.11 -m hive_planner.pager --root \"{ROOT}\" wait {slot} --one` and handle that "
                  "page, then the next the same way")
        print(_reply(runtime, reason))
    else:
        print(_reply(runtime, None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
