"""Nothing is left holding the GPU: not a model server's workers after a stop, not the server after the app is
killed, and nothing after the app closes."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hive_planner.launcher import voice_panel_controller as controller_module
from hive_planner.voice_moshi_server import MoshiServerProcess

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="job objects are Windows")
PY = getattr(sys, "_base_executable", sys.executable)
SRC = str(Path(__file__).resolve().parents[1] / "src")
# stands in for a model server that starts a worker of its own
SERVER_CODE = ("import os, subprocess, sys, time\n"
               "w = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
               "open(sys.argv[1], 'w').write(f'{os.getpid()} {w.pid}')\n"
               "time.sleep(60)\n")
OWNER_CODE = ("import sys, time; sys.path.insert(0, sys.argv[1])\n"
              "from pathlib import Path\n"
              "from hive_planner.voice_moshi_server import MoshiServerProcess\n"
              "f = Path(sys.argv[2])\n"
              "s = MoshiServerProcess(command=lambda u: [sys.executable, '-c', sys.argv[3], str(f)], poll_s=0.1)\n"
              "s.ensure('ws://127.0.0.1:1', lambda u: f.is_file() and f.stat().st_size > 0)\n"
              "time.sleep(60)\n")


def _alive(pid: int) -> bool:
    k32 = ctypes.WinDLL("kernel32")
    handle = k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return False
    try:
        return k32.WaitForSingleObject(handle, 0) == 0x102  # still running
    finally:
        k32.CloseHandle(handle)


def _pids(path: Path) -> list[int]:
    deadline = time.monotonic() + 20
    while not (path.is_file() and path.stat().st_size):
        assert time.monotonic() < deadline, "stand-in server never started"
        time.sleep(0.05)
    time.sleep(0.2)
    return [int(p) for p in path.read_text().split()]


def _gone(pids: list[int]) -> bool:
    deadline = time.monotonic() + 10
    while any(_alive(p) for p in pids) and time.monotonic() < deadline:
        time.sleep(0.1)
    left = [p for p in pids if _alive(p)]
    for p in left:  # never leave a test process behind
        subprocess.run(["taskkill", "/PID", str(p), "/F"], capture_output=True)
    return not left


@windows_only
def test_stop_also_ends_the_workers_the_server_started(tmp_path: Path):
    pidfile = tmp_path / "pids"
    server = MoshiServerProcess(command=lambda url: [PY, "-c", SERVER_CODE, str(pidfile)], poll_s=0.1)
    assert server.ensure("ws://127.0.0.1:1", lambda url: pidfile.is_file() and pidfile.stat().st_size > 0) is None
    pids = _pids(pidfile)
    assert all(_alive(p) for p in pids)
    server.stop()
    assert _gone(pids)


@windows_only
def test_killing_the_app_ends_the_server_and_its_workers(tmp_path: Path):
    pidfile = tmp_path / "pids"
    owner = subprocess.Popen([PY, "-c", OWNER_CODE, SRC, str(pidfile), SERVER_CODE], env=dict(os.environ))
    try:
        pids = _pids(pidfile)
        owner.kill()  # a crash, or End Task: no cleanup code runs
        owner.wait(10)
        assert _gone(pids)
    finally:
        if owner.poll() is None:
            owner.kill()


def test_app_close_unloads_every_speech_model_even_if_one_step_fails(monkeypatch):
    stopped: list[str] = []

    class Fake:
        def __init__(self, name: str, fails: bool = False) -> None:
            self.name, self.fails = name, fails

        def stop(self) -> None:
            stopped.append(self.name)
            if self.fails:
                raise OSError("stuck")

    monkeypatch.setattr(controller_module, "SERVER", Fake("speech", fails=True))
    monkeypatch.setattr(controller_module, "LLM", Fake("llm"))
    monkeypatch.setattr(controller_module, "ENCODER", Fake("encoder"))
    monkeypatch.setattr(controller_module, "drop_held_session", lambda: None)
    ctrl = controller_module.VoicePanelController.__new__(controller_module.VoicePanelController)
    ctrl._talk_thread = None
    ctrl._stop_prewarm = lambda: stopped.append("prewarm")
    ctrl._stop_owned = lambda *, kill: stopped.append("bridge")
    ctrl.shutdown()
    assert stopped == ["prewarm", "bridge", "speech", "llm", "encoder"]


def test_a_stop_does_not_kill_a_server_restarted_while_it_waited():
    class Job:
        ended = False

        def end(self) -> None:
            self.ended = True

    server = MoshiServerProcess()
    old, new = Job(), Job()

    class OldChild:
        def poll(self):
            return None

        def terminate(self) -> None:
            pass

        def wait(self, timeout=None) -> None:
            server._proc, server._job = object(), new  # a restart lands while the old child is exiting

    server._proc, server._job = OldChild(), old
    server.stop()
    assert old.ended and not new.ended
