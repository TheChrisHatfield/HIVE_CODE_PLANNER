"""Start the unified loop script.

Behavior lives in ``scripts/agnostic_loop.py``. This path remains so older
commands keep working.
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

_TARGET = Path(__file__).with_name("agnostic_loop.py")

if __name__ == "__main__":
    sys.argv[0] = str(_TARGET)
    raise SystemExit(runpy.run_path(str(_TARGET), run_name="__main__"))
