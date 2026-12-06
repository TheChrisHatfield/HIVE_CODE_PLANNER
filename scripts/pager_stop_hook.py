"""W2 stop-hook adapter for hive-pager (spec agents-cm-pager, R42, T21).

A runtime that supports a Stop hook runs this when an agent turn ends. If the agent's
slot (HIVE_PAGER_SLOT) has unread pages, it returns a block decision so the turn continues
and the agent calls `hive-pager wait`. Otherwise it returns an empty object. Outside the
core program on purpose: pager.py knows nothing about any runtime.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("HIVE_PAGER_ROOT") or Path.cwd())


def main() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    from hive_planner import pager

    slot = os.environ.get("HIVE_PAGER_SLOT", "").strip()
    if not slot:
        print(json.dumps({}))
        return 0
    try:
        row = pager.status(ROOT, slot)["slots"][0]
    except pager.PagerError:
        print(json.dumps({}))
        return 0
    if row["unread"] > 0:
        reason = f"{row['unread']} unread page(s) on slot {slot}; run `hive-pager wait {slot}` and handle them"
        print(json.dumps({"decision": "block", "reason": reason}))
    else:
        print(json.dumps({}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
