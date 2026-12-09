"""Run the hive-pager daemon with no console and no command wrapper (used by the HivePagerDaemon task).

Why: the daemon stopped repeatedly when started through `cmd.exe /c` by the scheduled task, always with a
Ctrl+C exit and no record from the daemon. Running pythonw directly, with no console, removes the wrapper
from the picture. Startup errors (which pythonw would otherwise discard) go to .hive/pager/daemon.err.
"""

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
ERR = REPO / ".hive" / "pager" / "daemon.err"
ERR.parent.mkdir(parents=True, exist_ok=True)
sys.stderr = open(ERR, "a", encoding="utf-8", buffering=1)  # pythonw has no stderr; keep startup errors
sys.stdout = sys.stderr

from hive_planner import pager  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(pager.main(["--root", str(REPO), "serve", "--interval", "5"]))
