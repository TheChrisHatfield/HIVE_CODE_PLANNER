"""Helper for tests/test_moshi_stt_worker.py (R42). Not a test module.

Runs as a script: a spawn parent starts one child that installs the STT parent guard.
The child writes GUARD_READY_FILE only after the guard is installed, so a child that
crashes on import can never pass the test. The parent prints the child pid, then sleeps.
The test kills this parent hard (TerminateProcess on Windows, as the q8 server is stopped)
and checks that the guarded child exits.
"""

import multiprocessing as mp
import os
import time
from pathlib import Path


def child_main() -> None:
    from hive_planner.voice_moshi_stt_worker import install_parent_guard

    install_parent_guard()
    ready = os.environ.get("GUARD_READY_FILE")
    if ready:
        Path(ready).write_text("ready", encoding="utf-8")
    time.sleep(120)


if __name__ == "__main__":
    ctx = mp.get_context("spawn")
    proc = ctx.Process(target=child_main, name="guarded-child", daemon=True)
    proc.start()
    print(proc.pid, flush=True)
    time.sleep(120)
