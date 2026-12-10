"""Session list reader for hive-pager (spec pager_system, R92, D41).

The documented source is `claude agents --json`: "Print active sessions (interactive and background) as a JSON
array and exit (for scripts; works without a terminal)". Only the documented row keys are kept; nothing from a
transcript is read. When the command is missing or fails, the read-only session registry (one <pid>.json per
running session under ~/.claude/sessions) is the fallback (D22). The binary is `HIVE_PAGER_CLAUDE` when set,
else `claude` on PATH. No wake decision depends on `status` alone (D41).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from . import pager
from .hidden_process import hidden_process_kwargs

ROW_KEYS = ("sessionId", "status", "name", "kind", "pid", "cwd", "startedAt")  # R92, observed on 2.1.337
TIMEOUT_S = 10.0


def _claude_bin() -> str | None:
    named = os.environ.get("HIVE_PAGER_CLAUDE", "").strip()
    return named or shutil.which("claude")


def _run_agents() -> str | None:
    exe = _claude_bin()
    if not exe:
        return None
    try:
        done = subprocess.run([exe, "agents", "--json"], capture_output=True, text=True, timeout=TIMEOUT_S,
                              stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                              **hidden_process_kwargs())  # the MCP server and GUI callers have no console
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def parse_agents(text: str | None) -> list[dict] | None:
    """Rows of `claude agents --json`, documented keys only. None when the output is not a JSON array."""
    try:
        data = json.loads(text or "")
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    return [{k: row[k] for k in ROW_KEYS if k in row} for row in data if isinstance(row, dict)]


def _registry_rows(sessions_dir: Path | None = None) -> list[dict]:
    base = sessions_dir or pager._claude_sessions_dir()
    rows = []
    for entry in sorted(base.glob("*.json")) if base.is_dir() else []:
        try:
            data = json.loads(entry.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("sessionId"):
            rows.append({k: data[k] for k in ROW_KEYS if k in data})
    return rows


def list_sessions(run: Callable[[], str | None] | None = None, sessions_dir: Path | None = None) -> dict:
    """`{"source": "agents" | "registry", "rows": [...]}`; the registry when `claude agents --json` is unusable."""
    rows = parse_agents((run or _run_agents)())
    if rows is not None:
        return {"source": "agents", "rows": rows}
    return {"source": "registry", "rows": _registry_rows(sessions_dir)}


def session_status(session_id: str, listing: dict) -> dict:
    """The bound session's row status: `{"status": <busy|idle|...> or "not_listed", "source": ...}`."""
    row = next((r for r in listing["rows"] if r.get("sessionId") == session_id), None)
    return {"status": str(row.get("status") or "unknown") if row else "not_listed", "source": listing["source"]}


def notify_name(root: Path, slot: str, listing: dict | None = None) -> str | None:
    """R95, TL85: the W6 target name for a slot, looked up at send time and never stored. Both sources carry the
    session's `name` (the registry rows had it live on 2.1.339); None when the slot is unbound or not listed."""
    session = pager.load_config(root)["slots"].get(slot, {}).get("session")
    if not session:
        return None
    listing = listing or list_sessions()
    row = next((r for r in listing["rows"] if r.get("sessionId") == session), None)
    name = row.get("name") if row else None
    return name if isinstance(name, str) and name else None


def peer_notice(root: Path, rec: dict, listing: dict | None = None) -> dict | None:
    """R95, R96: the W6 notice a Claude sender passes to SendMessage, or None when no notice is needed.

    Needed only when the target slot is bound and nothing else covers the page: no live listener (W4) and no
    live watch (W1). The W6 wake claim is taken here (R97), so a listener that starts later stays quiet for
    this page. Returned only when the claim is won and the target is listed by name; ids only, no body (R40)."""
    from hive_planner import pager_claims
    from hive_planner.pager_listen import listener_live, reader_live

    slot = rec["to"]
    if listener_live(root, slot) or reader_live(root, slot):
        return None
    name = notify_name(root, slot, listing)
    if not name or not pager_claims.claim(root, slot, rec, "W6")["won"]:
        return None
    cmd = f'py -3.11 -m hive_planner.pager --root "{root.resolve()}"'
    # R100: one page; the card `wait --one` prints names the reply and ack commands
    message = (f"Page {rec['id']} from {rec['from']} is waiting for slot {slot}.\n"
               f"Take it with: {cmd} wait {slot} --one --timeout 30\n"
               "Then handle it as your own task allows and follow the card's reply and ack lines.")
    return {"to": name, "message": message, "page_id": rec["id"]}
