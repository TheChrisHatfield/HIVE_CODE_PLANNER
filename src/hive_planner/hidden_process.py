"""One home for "start a console program without a console window" on Windows.

A GUI app that starts a console program (nvidia-smi, git, a voice agent, a
terminal tool) flashes a console window unless the child is created with
CREATE_NO_WINDOW. Use these kwargs on every such call that the launcher or a
background worker can reach. Do not set STARTF_USESHOWWINDOW: on Windows 11 that
still opens Windows Terminal.
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def hidden_process_kwargs() -> dict[str, Any]:
    """Keyword arguments for subprocess.run/Popen that keep the child's window hidden."""
    if sys.platform != "win32":
        return {}
    return {"creationflags": CREATE_NO_WINDOW}
