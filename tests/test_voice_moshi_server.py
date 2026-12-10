"""Hive-owned Moshi server lifecycle (OD-1 revised 2026-11-14, Option A).

Real child processes and real loopback websockets. The only stand-in is `moshi_stub_server.py`
in place of `python -m moshi.server`, which needs a GPU model. Nothing here loads a model.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import hive_planner.voice_moshi as vm
from hive_planner.voice_bot import VoiceBotConfig, VoiceBotError, voice_bot_config_path
from hive_planner.voice_moshi_server import MoshiServerProcess, is_loopback, server_command

STUB = str(Path(__file__).with_name("moshi_stub_server.py"))


def _closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _stub_command(url: str) -> list[str]:
    from urllib.parse import urlparse

    parsed = urlparse(url)
    return [sys.executable, STUB, "--host", parsed.hostname or "127.0.0.1", "--port", str(parsed.port)]


@pytest.fixture
def stub_server(monkeypatch):
    """Swap the module SERVER for one that runs the stub instead of moshi.server."""
    server = MoshiServerProcess(command=_stub_command, ready_timeout_s=30.0, poll_s=0.1)
    monkeypatch.setattr(vm, "SERVER", server)
    try:
        yield server
    finally:
        server.stop()


def test_server_command_is_moshi_server_on_the_url_host_and_port():
    cmd = server_command("ws://127.0.0.1:9123/api/chat")
    assert cmd[1:] == ["-m", "moshi.server", "--host", "127.0.0.1", "--port", "9123"]


def test_moshi_http_up_opens_origin_not_chat_path(monkeypatch) -> None:
    from hive_planner.voice_moshi_server import moshi_http_up

    seen: list[str] = []

    class _Resp:
        def close(self) -> None:
            return None

    def fake_open(url, timeout=None):  # noqa: ARG001
        seen.append(str(url))
        return _Resp()

    monkeypatch.setattr("hive_planner.voice_moshi_server.open_url", fake_open)
    assert moshi_http_up("ws://127.0.0.1:8998/api/chat") is True
    assert seen == ["http://127.0.0.1:8998/"]


def test_ensure_aborts_wait_without_timeout() -> None:
    abort = threading.Event()
    n = {"n": 0}

    class _Proc:
        def poll(self):
            return None

        def terminate(self):
            return None

        def wait(self, timeout=None):  # noqa: ARG002
            return 0

        def kill(self):
            return None

    def is_ready(_url: str) -> bool:
        n["n"] += 1
        if n["n"] >= 2:
            abort.set()
        return False

    server = MoshiServerProcess(
        popen=lambda *_a, **_k: _Proc(),
        ready_timeout_s=5.0,
        poll_s=0.01,
    )
    url = f"ws://127.0.0.1:{_closed_port()}/api/chat"
    assert server.ensure(url, is_ready, abort=abort.is_set) == "moshi_unreachable"
    assert n["n"] >= 2
    server.stop()


def test_ensure_abort_after_first_ready_is_unreachable() -> None:
    abort = threading.Event()
    spawned = {"n": 0}

    def is_ready(_url: str) -> bool:
        abort.set()
        return True

    def popen(*_a, **_k):  # noqa: ARG001
        spawned["n"] += 1
        raise AssertionError("ensure must not spawn after hang-up")

    server = MoshiServerProcess(popen=popen, ready_timeout_s=5.0, poll_s=0.01)
    url = f"ws://127.0.0.1:{_closed_port()}/api/chat"
    assert server.ensure(url, is_ready, abort=abort.is_set) == "moshi_unreachable"
    assert spawned["n"] == 0
    server.stop()


def test_ensure_abort_during_first_probe_does_not_spawn() -> None:
    abort = threading.Event()
    spawned = {"n": 0}

    def is_ready(_url: str) -> bool:
        abort.set()
        return False

    def popen(*_a, **_k):  # noqa: ARG001
        spawned["n"] += 1
        raise AssertionError("ensure must not spawn after hang-up")

    server = MoshiServerProcess(popen=popen, ready_timeout_s=5.0, poll_s=0.01)
    url = f"ws://127.0.0.1:{_closed_port()}/api/chat"
    assert server.ensure(url, is_ready, abort=abort.is_set) == "moshi_unreachable"
    assert spawned["n"] == 0
    server.stop()


def test_ensure_abort_after_ready_in_wait_is_unreachable() -> None:
    abort = threading.Event()
    n = {"n": 0}

    class _Proc:
        def poll(self):
            return None

        def terminate(self):
            return None

        def wait(self, timeout=None):  # noqa: ARG002
            return 0

        def kill(self):
            return None

    def is_ready(_url: str) -> bool:
        n["n"] += 1
        if n["n"] == 1:
            return False
        abort.set()
        return True

    server = MoshiServerProcess(
        popen=lambda *_a, **_k: _Proc(),
        ready_timeout_s=5.0,
        poll_s=0.01,
    )
    url = f"ws://127.0.0.1:{_closed_port()}/api/chat"
    assert server.ensure(url, is_ready, abort=abort.is_set) == "moshi_unreachable"
    assert n["n"] >= 2
    server.stop()


def test_only_loopback_urls_are_started():
    assert is_loopback("ws://127.0.0.1:8998/api/chat")
    assert is_loopback("ws://localhost:8998/api/chat")
    assert is_loopback("http://127.0.0.1:8011")
    assert is_loopback("http://127.0.0.1:8011/")
    assert not is_loopback("ws://10.0.0.5:8998/api/chat")
    assert not is_loopback("http://10.0.0.5:8011")


def test_gate_starts_server_and_passes_when_handshake_arrives(stub_server):
    port = _closed_port()
    url = f"ws://127.0.0.1:{port}/api/chat"
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url=url, moshi_autostart=True)

    assert moshi_gate(cfg) is None
    assert stub_server.running is True

    stub_server.stop()
    assert stub_server.running is False


def test_gate_reuses_an_already_running_server(stub_server):
    port = _closed_port()
    url = f"ws://127.0.0.1:{port}/api/chat"
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url=url, moshi_autostart=True)

    assert moshi_gate(cfg) is None
    first = stub_server._proc
    assert moshi_gate(cfg) is None  # handshake already answers: no second spawn
    assert stub_server._proc is first


def test_two_sequential_open_sessions_both_connect(stub_server):
    """R37 share point (15d): back-to-back sessions on one server each get a handshake, no sleep."""
    url = f"ws://127.0.0.1:{_closed_port()}/api/chat"
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url=url, moshi_autostart=True)
    assert moshi_gate(cfg) is None  # starts the stub; the probe closes its own socket

    first = vm.open_session(url)
    first.close()
    second = vm.open_session(url)  # immediately after the first session closed
    assert first is not second
    assert second.closed is False
    second.close()


def test_popen_oserror_is_server_exited(monkeypatch):
    def boom(*_a, **_k):
        raise FileNotFoundError("python")

    server = MoshiServerProcess(popen=boom, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi", moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat", moshi_autostart=True
    )
    assert moshi_gate(cfg) == "moshi_server_exited"


def test_child_python_swaps_pythonw_for_console_python(tmp_path, monkeypatch):
    from hive_planner import voice_moshi_server as vms

    py = tmp_path / "python.exe"
    pyw = tmp_path / "pythonw.exe"
    py.write_bytes(b"")
    pyw.write_bytes(b"")
    monkeypatch.setattr(vms.sys, "executable", str(pyw))
    assert Path(vms.child_python()) == py


def test_frozen_child_python_uses_pythonw_not_py(tmp_path, monkeypatch):
    from hive_planner import voice_moshi_server as vms

    pythonw = tmp_path / "pythonw.exe"
    pythonw.write_bytes(b"")
    monkeypatch.setattr(vms.sys, "frozen", True, raising=False)
    monkeypatch.setattr(vms, "_local_python311_windowless", lambda: str(pythonw))
    monkeypatch.setattr(vms.shutil, "which", lambda name: r"C:\Windows\py.exe" if name == "py" else None)
    assert vms.child_python_cmd() == [str(pythonw)]
    assert Path(vms.child_python_cmd()[0]).name.lower() != "py.exe"


def test_argv_for_hidden_child_rewrites_py_launcher_to_python_exe(tmp_path, monkeypatch):
    from hive_planner import voice_moshi_server as vms

    python = tmp_path / "python.exe"
    python.write_bytes(b"")
    vms._PY_EXE_CACHE.clear()
    monkeypatch.setattr(vms, "_local_python311_windowless", lambda: None)
    monkeypatch.setattr(
        vms,
        "_python_exe_for_py",
        lambda _py, _ver: str(python),
    )
    cmd = [r"C:\Windows\py.exe", "-3.11", str(tmp_path / "moshi_q8_server.py"), "--host", "127.0.0.1"]
    assert vms.argv_for_hidden_child(cmd) == [str(python), str(tmp_path / "moshi_q8_server.py"), "--host", "127.0.0.1"]


def test_argv_for_hidden_child_prefers_pythonw_sibling(tmp_path, monkeypatch):
    from hive_planner import voice_moshi_server as vms

    python = tmp_path / "python.exe"
    pythonw = tmp_path / "pythonw.exe"
    python.write_bytes(b"")
    pythonw.write_bytes(b"")
    vms._PY_EXE_CACHE.clear()
    monkeypatch.setattr(vms, "_local_python311_windowless", lambda: None)
    monkeypatch.setattr(vms, "_python_exe_for_py", lambda *_a, **_k: str(python))
    cmd = [r"C:\Windows\py.exe", "-3.11", "moshi_q8_server.py"]
    assert vms.argv_for_hidden_child(cmd) == [str(pythonw), "moshi_q8_server.py"]
    assert vms.argv_for_hidden_child([str(python), "-m", "moshi.server"]) == [str(pythonw), "-m", "moshi.server"]


def test_argv_for_hidden_child_keeps_py_when_resolve_fails(monkeypatch):
    from hive_planner import voice_moshi_server as vms

    vms._PY_EXE_CACHE.clear()
    monkeypatch.setattr(vms, "_local_python311_windowless", lambda: None)
    monkeypatch.setattr(vms, "_python_exe_for_py", lambda *_a, **_k: None)
    cmd = [r"C:\Windows\py.exe", "-3.11", "moshi_q8_server.py"]
    assert vms.argv_for_hidden_child(cmd) == cmd


def test_python_exe_for_py_ignores_nonzero_status(tmp_path, monkeypatch):
    from hive_planner import voice_moshi_server as vms

    python = tmp_path / "python.exe"
    python.write_bytes(b"")
    vms._PY_EXE_CACHE.clear()

    class _R:
        returncode = 1
        stdout = str(python) + "\n"

    monkeypatch.setattr(vms.subprocess, "run", lambda *_a, **_k: _R())
    assert vms._python_exe_for_py("py", "-3.11") is None


def test_python_exe_for_py_drops_stale_cache(tmp_path, monkeypatch):
    from hive_planner import voice_moshi_server as vms

    gone = tmp_path / "gone.exe"
    alive = tmp_path / "python.exe"
    alive.write_bytes(b"")
    vms._PY_EXE_CACHE[("py", "-3.11")] = str(gone)

    class _R:
        returncode = 0
        stdout = str(alive) + "\n"

    monkeypatch.setattr(vms.subprocess, "run", lambda *_a, **_k: _R())
    assert vms._python_exe_for_py("py", "-3.11") == str(alive)


def test_ensure_hides_windows_console(monkeypatch):
    from hive_planner.voice_moshi_server import MoshiServerProcess

    captured: dict = {}

    class _Proc:
        pid = 1

        def poll(self):
            return None

        def terminate(self):
            return None

        def wait(self, timeout=None):  # noqa: ARG002
            return 0

        def kill(self):
            return None

    def popen(cmd, **kwargs):  # noqa: ARG001
        captured["cmd"] = list(cmd)
        captured.update(kwargs)
        return _Proc()

    n = {"n": 0}

    def is_ready(_url: str) -> bool:
        n["n"] += 1
        return n["n"] >= 2

    server = MoshiServerProcess(popen=popen, ready_timeout_s=2.0, poll_s=0.01)
    url = f"ws://127.0.0.1:{_closed_port()}/api/chat"
    py_cmd = [r"C:\Windows\py.exe", "-3.11", "-c", "pass"]
    monkeypatch.setattr(
        "hive_planner.voice_moshi_server.argv_for_hidden_child",
        lambda command: [sys.executable, *command[2:]] if command[:2] == py_cmd[:2] else command,
    )
    assert server.ensure(url, is_ready, launch=lambda _u: py_cmd) is None
    server.stop()
    assert captured.get("cmd") == [sys.executable, "-c", "pass"]
    if sys.platform == "win32":
        assert captured.get("creationflags") == subprocess.CREATE_NO_WINDOW
        assert captured.get("stdin") is subprocess.DEVNULL
        assert "startupinfo" not in captured
    else:
        assert "creationflags" not in captured


def test_q8_launcher_prefers_meipass(tmp_path, monkeypatch):
    from hive_planner import voice_moshi_server as vms

    packed = tmp_path / "scripts"
    packed.mkdir()
    script = packed / "moshi_q8_server.py"
    script.write_text("# packed\n", encoding="utf-8")
    monkeypatch.setattr(vms.sys, "_MEIPASS", str(tmp_path), raising=False)
    assert vms.q8_launcher_path() == script


def test_child_that_exits_during_startup_is_refused(monkeypatch):
    server = MoshiServerProcess(
        command=lambda _url: [sys.executable, "-c", "import sys; sys.exit(3)"],
        ready_timeout_s=10.0,
        poll_s=0.05,
    )
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi", moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat", moshi_autostart=True
    )
    assert moshi_gate(cfg) == "moshi_server_exited"
    assert server.running is False


def test_child_that_never_becomes_ready_times_out(monkeypatch):
    server = MoshiServerProcess(
        command=lambda _url: [sys.executable, "-c", "import time; time.sleep(60)"],
        ready_timeout_s=0.5,
        poll_s=0.1,
    )
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi", moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat", moshi_autostart=True
    )
    try:
        assert moshi_gate(cfg) == "moshi_server_timeout"
    finally:
        server.stop()
    assert server.running is False


def test_remote_url_is_never_started(monkeypatch):
    calls: list[object] = []
    server = MoshiServerProcess(popen=lambda *a, **k: calls.append(a) or None)
    monkeypatch.setattr(vm, "SERVER", server)
    monkeypatch.setattr(vm, "open_session", _raise_unreachable)
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url="ws://10.0.0.5:8998/api/chat", moshi_autostart=True)

    assert moshi_gate(cfg) == "moshi_unreachable"
    assert calls == []


def test_autostart_off_never_starts_a_server(monkeypatch):
    calls: list[object] = []
    server = MoshiServerProcess(popen=lambda *a, **k: calls.append(a) or None)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi", moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat", moshi_autostart=False
    )
    assert moshi_gate(cfg) == "moshi_unreachable"
    assert calls == []


def test_missing_package_is_not_auto_fixed(monkeypatch):
    calls: list[object] = []
    server = MoshiServerProcess(popen=lambda *a, **k: calls.append(a) or None)
    monkeypatch.setattr(vm, "SERVER", server)
    monkeypatch.setattr(vm, "moshi_installed", lambda: False)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
    )

    assert moshi_gate(cfg) == "moshi_unavailable"
    assert calls == []


def test_moshi_autostart_loads_from_repo_config_and_must_be_bool(tmp_path: Path):
    import json

    from voice_turn_support import make_repo

    import hive_planner.voice_bot as vb

    paths = make_repo(tmp_path)
    path = voice_bot_config_path(paths)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"moshi_autostart": False}), encoding="utf-8")
    assert vb.load_voice_bot_config(paths).moshi_autostart is False

    with pytest.raises(VoiceBotError, match="moshi_autostart"):
        VoiceBotConfig(moshi_autostart="yes")  # type: ignore[arg-type]


Q8_KEYS = {
    "moshi_q8_weights": "C:/q8/model.q8.safetensors",
    "moshi_mimi_weights": "C:/bf16/tokenizer.safetensors",
    "moshi_tokenizer": "C:/bf16/tokenizer.model",
    "moshi_model_config": "C:/q8/config.local.json",
}


def test_q8_does_not_spawn_when_websockets_is_missing(monkeypatch):
    """Handshake needs websockets. Missing client is moshi_unavailable; q8 is not started."""

    def _boom():
        raise ImportError("websockets")

    monkeypatch.setattr(vm, "_load_websocket_client", _boom)
    monkeypatch.setattr(vm, "q8_missing_env", lambda env: [])
    monkeypatch.setattr(vm, "moshi_pythonpath_missing", lambda env: [])
    monkeypatch.setattr(vm, "reference_encoder_reachable", lambda env: True)
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: True)
    calls: list[object] = []
    server = MoshiServerProcess(popen=lambda *a, **k: calls.append(a) or None)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url="ws://127.0.0.1:8998/api/chat",
        moshi_autostart=True,
        **Q8_KEYS,
    )
    assert moshi_gate(cfg) == "moshi_unavailable"
    assert calls == []


def test_q8_missing_websockets_still_names_dead_encoder(monkeypatch):
    def _boom():
        raise ImportError("websockets")

    monkeypatch.setattr(vm, "_load_websocket_client", _boom)
    monkeypatch.setattr(vm, "q8_missing_env", lambda env: [])
    monkeypatch.setattr(vm, "moshi_pythonpath_missing", lambda env: [])
    monkeypatch.setattr(vm, "reference_encoder_reachable", lambda env: False)
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: True)
    calls: list[object] = []
    server = MoshiServerProcess(popen=lambda *a, **k: calls.append(a) or None)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url="ws://127.0.0.1:8998/api/chat",
        moshi_autostart=True,
        **Q8_KEYS,
    )
    assert moshi_gate(cfg) == "moshi_rag_encoder_unreachable"
    assert calls == []


def test_q8_autostart_does_not_need_parent_moshi_package(monkeypatch):
    """q8 child imports moshi-rag from PYTHONPATH; Hive's own interpreter need not have `moshi`."""
    monkeypatch.setattr(vm, "moshi_installed", lambda: False)
    monkeypatch.setattr(vm, "q8_missing_env", lambda env: [])
    monkeypatch.setattr(vm, "moshi_pythonpath_missing", lambda env: [])
    monkeypatch.setattr(vm, "reference_encoder_reachable", lambda env: True)
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: True)
    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
        **Q8_KEYS,
    )
    assert moshi_gate(cfg) == "moshi_server_exited"
    assert calls and "moshi_q8_server.py" in calls[0][1]


def test_q8_keys_must_be_set_together():
    with pytest.raises(VoiceBotError, match="all be set together"):
        VoiceBotConfig(moshi_q8_weights="C:/q8/model.q8.safetensors")


def test_q8_keys_all_null_keeps_bare_upstream_command():
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url="ws://127.0.0.1:8998/api/chat")
    assert cfg.moshi_q8_weights is None
    assert server_command(cfg.moshi_url)[1:3] == ["-m", "moshi.server"]


def test_q8_command_runs_the_launcher_with_all_four_paths():
    from hive_planner.voice_moshi_server import Q8_LAUNCHER, q8_server_command

    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url="ws://127.0.0.1:9123/api/chat", **Q8_KEYS)
    cmd = q8_server_command(cfg.moshi_url, cfg)
    from hive_planner.voice_moshi_server import child_python

    assert cmd[0] == child_python()
    assert cmd[1] == str(Q8_LAUNCHER)
    assert Q8_LAUNCHER.is_file()
    assert cmd[cmd.index("--port") + 1] == "9123"
    assert cmd[cmd.index("--q8") + 1] == Q8_KEYS["moshi_q8_weights"]
    assert cmd[cmd.index("--mimi") + 1] == Q8_KEYS["moshi_mimi_weights"]
    assert cmd[cmd.index("--tokenizer") + 1] == Q8_KEYS["moshi_tokenizer"]
    assert cmd[cmd.index("--config") + 1] == Q8_KEYS["moshi_model_config"]


RAG_ENV = {
    "REFERENCE_ENCODER_URL": "http://127.0.0.1:9001",
    "LLM_BASE_URL": "http://127.0.0.1:9002/v1",
    "LLM_API_KEY": "local",
    "LLM_MODEL_NAME": "local-model",
}


def test_gate_with_q8_keys_starts_the_q8_launcher_not_the_bare_command(monkeypatch, live_llm):
    for name, value in RAG_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parent))  # B: an existing dir
    monkeypatch.setenv("LLM_BASE_URL", live_llm)  # the preflight needs a listening LLM endpoint
    monkeypatch.setenv("REFERENCE_ENCODER_URL", live_llm)  # and a listening reference encoder
    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi", moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat", moshi_autostart=True, **Q8_KEYS
    )
    assert moshi_gate(cfg) == "moshi_server_exited"  # the stub child returns None and exits at once
    assert len(calls) == 1
    assert "moshi_q8_server.py" in calls[0][1]
    assert "-m" not in calls[0][:3]


def test_q8_gate_refuses_before_spawn_when_rag_env_missing(monkeypatch):
    import os

    from hive_planner.voice_moshi_server import q8_missing_env

    for name in RAG_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_API_KEY", "   ")  # blank counts as missing
    monkeypatch.setenv("REFERENCE_ENCODER_URL", "http://127.0.0.1:9001")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9002/v1")
    monkeypatch.setenv("LLM_MODEL_NAME", "local-model")
    assert q8_missing_env(__import__("os").environ) == ["LLM_API_KEY"]

    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi", moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat", moshi_autostart=True, **Q8_KEYS
    )
    assert moshi_gate(cfg) == "moshi_rag_env_missing"
    assert calls == []  # the child is never spawned without its env
    assert "moshi_rag_env_missing" in vm.MOSHI_SPOKEN


def test_q8_gate_refuses_before_spawn_when_pythonpath_is_blank(monkeypatch):
    """B: a blank PYTHONPATH refuses before any probe or spawn (the q8 child needs the moshi-rag source)."""
    from hive_planner.voice_moshi_server import moshi_pythonpath_missing

    for name, value in RAG_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PYTHONPATH", "   ")  # blank wins over any inherited value
    assert moshi_pythonpath_missing(__import__("os").environ) == ["PYTHONPATH"]

    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi", moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat", moshi_autostart=True, **Q8_KEYS
    )
    assert moshi_gate(cfg) == "moshi_rag_pythonpath_missing"
    assert calls == []
    assert "moshi_rag_pythonpath_missing" in vm.MOSHI_SPOKEN


def test_pythonpath_check_reports_only_entries_that_are_not_directories(tmp_path):
    from hive_planner.voice_moshi_server import moshi_pythonpath_missing

    good = tmp_path / "moshi-rag-src"
    good.mkdir()
    bad = tmp_path / "not-there"
    raw = f"{good}{os.pathsep}{bad}"
    assert moshi_pythonpath_missing({"PYTHONPATH": raw}) == [str(bad)]
    assert moshi_pythonpath_missing({"PYTHONPATH": str(good)}) == []


def test_q8_gate_refuses_before_spawn_when_llm_endpoint_is_dead(monkeypatch, live_llm):
    from hive_planner.voice_moshi_server import rag_llm_reachable

    for name, value in RAG_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parent))  # B: an existing dir
    monkeypatch.setenv("REFERENCE_ENCODER_URL", live_llm)  # encoder is up; only the LLM is down
    dead = f"http://127.0.0.1:{_closed_port()}/v1"
    monkeypatch.setenv("LLM_BASE_URL", dead)
    assert rag_llm_reachable(__import__("os").environ) is False

    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi", moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat", moshi_autostart=True, **Q8_KEYS
    )
    assert moshi_gate(cfg) == "moshi_rag_llm_unreachable"
    assert calls == []  # the q8 child is never spawned against a dead LLM endpoint
    assert "moshi_rag_llm_unreachable" in vm.MOSHI_SPOKEN


def test_q8_gate_refuses_before_spawn_when_reference_encoder_is_dead(monkeypatch, live_llm):
    """D1: encoder_autostart false keeps probe-only (no Hive encoder child)."""
    from hive_planner.voice_moshi_server import reference_encoder_reachable

    for name, value in RAG_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parent))  # B: an existing dir
    monkeypatch.setenv("LLM_BASE_URL", live_llm)  # LLM is up; only the encoder is down
    dead = f"http://127.0.0.1:{_closed_port()}"
    monkeypatch.setenv("REFERENCE_ENCODER_URL", dead)
    assert reference_encoder_reachable(__import__("os").environ) is False

    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
        encoder_autostart=False,
        **Q8_KEYS,
    )
    assert moshi_gate(cfg) == "moshi_rag_encoder_unreachable"
    assert calls == []
    assert "moshi_rag_encoder_unreachable" in vm.MOSHI_SPOKEN


def test_hive_starts_loopback_encoder_on_gpu_1(monkeypatch, tmp_path):
    from hive_planner import voice_moshi_server as vms

    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")
    cfg_path = tmp_path / "config.json"
    weights = tmp_path / "model.safetensors"
    cfg_path.write_text("{}", encoding="utf-8")
    weights.write_bytes(b"x")
    enc_calls: list[tuple[list[str], dict]] = []
    q8_calls: list[list[str]] = []
    monkeypatch.setattr(
        vms,
        "ENCODER",
        MoshiServerProcess(
            popen=lambda cmd, **k: enc_calls.append((cmd, k)) or None,
            ready_timeout_s=0.2,
            poll_s=0.05,
            log_path=tmp_path / "encoder.log",
        ),
    )
    monkeypatch.setattr(
        vm,
        "SERVER",
        MoshiServerProcess(popen=lambda cmd, **k: q8_calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05),
    )
    monkeypatch.setattr(vm, "q8_missing_env", lambda env: [])
    monkeypatch.setattr(vm, "moshi_pythonpath_missing", lambda env: [])
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: True)
    monkeypatch.setattr(vms, "reference_encoder_reachable", lambda env: False)
    monkeypatch.setattr(vm, "reference_encoder_reachable", lambda env: False)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
        encoder_autostart=True,
        encoder_config=str(cfg_path),
        encoder_weights=str(weights),
        encoder_cuda_device=1,
        moshi_rag_env={
            "REFERENCE_ENCODER_URL": "http://127.0.0.1:8011",
            "LLM_BASE_URL": "http://127.0.0.1:8002/v1",
            "LLM_API_KEY": "dummy",
            "LLM_MODEL_NAME": "stub",
            "PYTHONPATH": str(tmp_path),
        },
        **Q8_KEYS,
    )
    assert moshi_gate(cfg) == "encoder_server_exited"
    assert q8_calls == []
    assert enc_calls and "moshi.server_conditioner" in enc_calls[0][0]
    cmd, kwargs = enc_calls[0]
    assert cmd[cmd.index("--cuda-device") + 1] == "1"
    assert kwargs["env"]["HF_HUB_ENABLE_HF_TRANSFER"] == "0"
    assert not any(str(key).upper() == "CUDA_VISIBLE_DEVICES" for key in kwargs["env"])
    assert "cwd" in kwargs


def test_ensure_loopback_encoder_strips_moshi_pin_on_spawn(monkeypatch, tmp_path):
    from hive_planner import voice_moshi_server as vms
    from hive_planner.voice_moshi_server import ensure_loopback_encoder

    cfg_path = tmp_path / "config.json"
    weights = tmp_path / "model.safetensors"
    cfg_path.write_text("{}", encoding="utf-8")
    weights.write_bytes(b"x")
    captured: dict = {}
    monkeypatch.setattr(
        vms,
        "ENCODER",
        MoshiServerProcess(
            popen=lambda cmd, **k: captured.update(k) or None,
            ready_timeout_s=0.2,
            poll_s=0.05,
            log_path=tmp_path / "encoder.log",
        ),
    )
    monkeypatch.setattr(vms, "reference_encoder_reachable", lambda env: False)
    cfg = VoiceBotConfig(
        encoder_autostart=True,
        encoder_config=str(cfg_path),
        encoder_weights=str(weights),
        encoder_cuda_device=1,
    )
    env = {
        "REFERENCE_ENCODER_URL": "http://127.0.0.1:8011",
        "CUDA_VISIBLE_DEVICES": "0",
        "PATH": "x",
    }
    assert ensure_loopback_encoder(cfg, env) == "encoder_server_exited"
    child = captured.get("env") or {}
    assert not any(str(key).upper() == "CUDA_VISIBLE_DEVICES" for key in child)
    assert child.get("CUDA_DEVICE_ORDER") == "PCI_BUS_ID"
    assert env["CUDA_VISIBLE_DEVICES"] == "0"


def test_encoder_starts_when_moshi_handshake_already_answers(monkeypatch, tmp_path):
    from hive_planner import voice_moshi_server as vms

    cfg_path = tmp_path / "config.json"
    weights = tmp_path / "model.safetensors"
    cfg_path.write_text("{}", encoding="utf-8")
    weights.write_bytes(b"x")
    enc_calls: list[list[str]] = []
    monkeypatch.setattr(vm, "_probe_code", lambda _url: None)
    monkeypatch.setattr(
        vms,
        "ENCODER",
        MoshiServerProcess(popen=lambda cmd, **k: enc_calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05),
    )
    monkeypatch.setattr(vm, "q8_missing_env", lambda env: [])
    monkeypatch.setattr(vm, "moshi_pythonpath_missing", lambda env: [])
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: True)
    monkeypatch.setattr(vms, "reference_encoder_reachable", lambda env: False)
    monkeypatch.setattr(vm, "reference_encoder_reachable", lambda env: False)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url="ws://127.0.0.1:8998/api/chat",
        moshi_autostart=True,
        encoder_autostart=True,
        encoder_config=str(cfg_path),
        encoder_weights=str(weights),
        moshi_rag_env={
            "REFERENCE_ENCODER_URL": "http://127.0.0.1:8011",
            "LLM_BASE_URL": "http://127.0.0.1:8002/v1",
            "LLM_API_KEY": "dummy",
            "LLM_MODEL_NAME": "stub",
            "PYTHONPATH": str(tmp_path),
        },
        **Q8_KEYS,
    )
    assert moshi_gate(cfg) == "encoder_server_exited"
    assert enc_calls and "moshi.server_conditioner" in enc_calls[0]


def test_encoder_cuda_device_zero_is_refused():
    with pytest.raises(VoiceBotError, match="encoder_cuda_device"):
        VoiceBotConfig(encoder_cuda_device=0)


def test_reference_encoder_reachable_counts_any_http_status_as_listening(live_llm):
    from hive_planner.voice_moshi_server import reference_encoder_reachable

    assert reference_encoder_reachable({"REFERENCE_ENCODER_URL": live_llm}) is True
    assert reference_encoder_reachable({"REFERENCE_ENCODER_URL": ""}) is False


def test_rag_llm_reachable_counts_any_http_status_as_listening(live_llm):
    from hive_planner.voice_moshi_server import rag_llm_reachable

    assert rag_llm_reachable({"LLM_BASE_URL": live_llm}) is True
    assert rag_llm_reachable({"LLM_BASE_URL": ""}) is False


def test_rag_llm_reachable_treats_503_loading_as_not_ready():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from hive_planner.voice_moshi_server import rag_llm_reachable

    class _Busy(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(503)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Busy)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}/v1"
        assert rag_llm_reachable({"LLM_BASE_URL": base}) is False
    finally:
        server.shutdown()
        server.server_close()


def test_rag_llm_reachable_treats_401_as_listening():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from hive_planner.voice_moshi_server import rag_llm_reachable

    class _Auth(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(401)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Auth)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}/v1"
        assert rag_llm_reachable({"LLM_BASE_URL": base}) is True
    finally:
        server.shutdown()
        server.server_close()


def test_q8_launcher_refuses_missing_checkpoint_files(tmp_path):
    from hive_planner.voice_moshi_server import Q8_LAUNCHER

    proc = subprocess.run(
        [
            sys.executable, str(Q8_LAUNCHER), "--port", "9",
            "--q8", str(tmp_path / "missing.safetensors"),
            "--mimi", str(tmp_path / "m.safetensors"),
            "--tokenizer", str(tmp_path / "t.model"),
            "--config", str(tmp_path / "c.json"),
        ],
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode != 0
    assert "q8 file not found" in proc.stderr


def moshi_gate(cfg):
    return vm.moshi_listen_gate(cfg)


@pytest.fixture
def live_llm():
    """A real loopback HTTP listener standing in for LLM_BASE_URL (answers 200 to any GET)."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class _Ok(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - http.server naming
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):  # silence test output
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Ok)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def counting_server():
    """Loopback Moshi stand-in: handshake, then hold the socket open. Counts connections."""
    from websockets.sync.server import serve

    from hive_planner.voice_moshi import KIND_HANDSHAKE

    seen: list[int] = []

    def handler(ws):
        seen.append(1)
        ws.send(bytes([KIND_HANDSHAKE]))
        for _msg in ws:
            pass

    server = serve(handler, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.socket.getsockname()[1]
    try:
        yield f"ws://127.0.0.1:{port}/api/chat", seen
    finally:
        vm._pop_held("")  # drop any socket a test left in the holder
        server.shutdown()
        thread.join(timeout=5)


def test_call_gate_hands_its_socket_to_the_next_open_session(counting_server):
    url, seen = counting_server
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url=url, moshi_autostart=False)

    assert vm.moshi_call_gate(cfg) is None
    assert len(seen) == 1  # the probe made the only connection

    session = vm.open_session(url)  # what talk() calls next
    assert len(seen) == 1  # no second connect: the held socket was handed over
    assert session.closed is False
    session.close()


def test_typed_gate_still_closes_its_probe(counting_server):
    url, seen = counting_server
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url=url, moshi_autostart=False)

    assert vm.moshi_listen_gate(cfg) is None
    assert vm._HELD is None  # nothing kept open for a later caller
    vm.open_session(url).close()
    assert len(seen) == 2


def test_held_socket_is_not_reused_for_another_url(counting_server):
    url, seen = counting_server
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url=url, moshi_autostart=False)
    assert vm.moshi_call_gate(cfg) is None

    other = url.replace("/api/chat", "/other")
    vm.open_session(other).close()  # same server, different URL: a real new connect
    assert len(seen) == 2


def test_hold_is_consumed_once(counting_server):
    url, seen = counting_server
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url=url, moshi_autostart=False)
    assert vm.moshi_call_gate(cfg) is None
    vm.open_session(url).close()
    vm.open_session(url).close()  # the slot is empty now: this one connects
    assert len(seen) == 2


def test_server_output_goes_to_the_log_file(tmp_path):
    log = tmp_path / "logs" / "moshi-server.log"
    server = MoshiServerProcess(
        command=lambda _url: [sys.executable, "-c", "import sys; print('out-line'); sys.stderr.write('err-line')"],
        ready_timeout_s=10.0,
        poll_s=0.05,
        log_path=log,
    )
    code = server.ensure("ws://127.0.0.1:1/api/chat", lambda _u: False)
    assert code == "moshi_server_exited"
    text = log.read_text(encoding="utf-8")
    assert "out-line" in text and "err-line" in text


def _raise_unreachable(*_args, **_kwargs):
    raise VoiceBotError("moshi_unreachable")


class _StubbornProc:
    """A child that ignores terminate() and only exits once kill() has run (D24)."""

    pid = 4242

    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.killed = False

    def poll(self):
        return None if not self.killed else 0

    def terminate(self) -> None:
        self.events.append("terminate")

    def kill(self) -> None:
        self.killed = True
        self.events.append("kill")

    def wait(self, timeout=None):
        self.events.append("wait")
        if not self.killed:
            raise subprocess.TimeoutExpired(cmd="moshi", timeout=timeout or 0)
        return 0


def test_stop_awaits_the_child_after_it_is_killed(monkeypatch):
    """D24: a killed child must be reaped before stop() returns, so a restart cannot race it."""
    import hive_planner.voice_moshi_server as vms

    events: list[str] = []
    monkeypatch.setattr(vms, "STOP_TIMEOUT_S", 0.01)
    monkeypatch.setattr(
        vms, "kill_process_tree", lambda proc: (events.append("tree"), proc.kill()), raising=False
    )
    server = MoshiServerProcess(command=lambda _url: [sys.executable, "-c", "pass"])
    server._proc = _StubbornProc(events)  # type: ignore[assignment]

    server.stop()

    assert events == ["terminate", "wait", "tree", "kill", "wait"]
    assert server.running is False


def test_kill_process_tree_uses_taskkill_on_windows_and_kills_the_parent():
    import hive_planner.voice_moshi_server as vms

    runs: list[list[str]] = []
    killed: list[str] = []

    class _Proc:
        pid = 4242

        def kill(self) -> None:
            killed.append("kill")

    vms.kill_process_tree(
        _Proc(),  # type: ignore[arg-type]
        platform="win32",
        run=lambda cmd, **_k: runs.append(cmd),
    )
    assert runs == [["taskkill", "/PID", "4242", "/T", "/F"]]
    assert killed == ["kill"]

    runs.clear()
    vms.kill_process_tree(_Proc(), platform="linux", run=lambda cmd, **_k: runs.append(cmd))  # type: ignore[arg-type]
    assert runs == []
    assert killed == ["kill", "kill"]


# E1 (2026-11-15): `moshi_rag_env` in config feeds the q8 child env, not only the inherited env.

def test_moshi_child_env_overlays_config_on_inherited_env():
    from hive_planner.voice_moshi_server import moshi_child_env

    cfg = VoiceBotConfig(moshi_rag_env={"LLM_BASE_URL": "http://127.0.0.1:8009/v1", "NO_CUDA_GRAPH": "1"})
    inherited = {"LLM_BASE_URL": "http://inherited/v1", "KEEP": "yes"}
    merged = moshi_child_env(inherited, cfg)
    assert merged["LLM_BASE_URL"] == "http://127.0.0.1:8009/v1"  # config wins over inherited
    assert merged["NO_CUDA_GRAPH"] == "1"
    assert merged["KEEP"] == "yes"  # inherited names not in config survive
    assert inherited == {"LLM_BASE_URL": "http://inherited/v1", "KEEP": "yes"}  # caller's mapping untouched


def test_moshi_child_env_passes_cuda_graph_zero_for_realtime():
    from hive_planner.voice_moshi_server import moshi_child_env

    cfg = VoiceBotConfig(moshi_rag_env={"NO_CUDA_GRAPH": "0", "NO_TORCH_COMPILE": "1"})
    merged = moshi_child_env({}, cfg)
    assert merged["NO_CUDA_GRAPH"] == "0"
    assert merged["NO_TORCH_COMPILE"] == "1"


def test_moshi_child_env_ignores_blank_config_values_and_null_config():
    from hive_planner.voice_moshi_server import moshi_child_env

    base = {"LLM_API_KEY": "from-env"}
    cfg = VoiceBotConfig(moshi_rag_env={"LLM_API_KEY": "   "})
    assert moshi_child_env(base, cfg)["LLM_API_KEY"] == "from-env"  # blank does not erase
    # null config adds no rag names; the only key Hive always sets is the retrieval switch (default on)
    from hive_planner.voice_moshi_generation import RETRIEVAL_ENV

    assert moshi_child_env(base, VoiceBotConfig()) == {**base, RETRIEVAL_ENV: "1"}
    assert moshi_child_env(None, VoiceBotConfig()) == {RETRIEVAL_ENV: "1"}
    assert "" not in moshi_child_env({"": "nope", "KEEP": "1"}, VoiceBotConfig())


def test_moshi_rag_env_accepts_hive_stt_worker_flag():
    # Regression: HIVE_STT_WORKER was documented for moshi_rag_env but rejected as an unknown name.
    from hive_planner.voice_moshi_server import moshi_child_env

    cfg = VoiceBotConfig(moshi_rag_env={"HIVE_STT_WORKER": "1"})
    assert moshi_child_env({}, cfg)["HIVE_STT_WORKER"] == "1"


def test_moshi_rag_env_accepts_hive_stt_int8_flag():
    # Regression (2026-11-19): HIVE_STT_INT8 is read by voice_moshi_stt_worker but was rejected as an unknown name,
    # which made the Voice Bot report "Mic off: voice config is invalid".
    from hive_planner.voice_moshi_server import moshi_child_env

    cfg = VoiceBotConfig(moshi_rag_env={"HIVE_STT_INT8": "1"})
    assert moshi_child_env({}, cfg)["HIVE_STT_INT8"] == "1"


def test_moshi_rag_env_accepts_hive_stt_device_flag():
    # 2026-11-19: HIVE_STT_DEVICE=cpu moves the STT worker off the GPU. The name must survive the allowlist.
    from hive_planner.voice_moshi_server import moshi_child_env

    cfg = VoiceBotConfig(moshi_rag_env={"HIVE_STT_DEVICE": "cpu"})
    assert moshi_child_env({}, cfg)["HIVE_STT_DEVICE"] == "cpu"


def test_moshi_rag_env_config_rejects_unknown_names_and_non_strings():
    with pytest.raises(VoiceBotError, match="unknown names"):
        VoiceBotConfig(moshi_rag_env={"NOT_A_RAG_VAR": "x"})
    with pytest.raises(VoiceBotError, match="must be a string"):
        VoiceBotConfig(moshi_rag_env={"NO_CUDA_GRAPH": 1})  # type: ignore[dict-item]
    with pytest.raises(VoiceBotError, match="must be null or an object"):
        VoiceBotConfig(moshi_rag_env=["LLM_BASE_URL"])  # type: ignore[arg-type]


def test_ensure_passes_env_to_popen_and_none_inherits(tmp_path):
    seen: list[dict] = []

    def fake_popen(cmd, **kwargs):
        seen.append(kwargs)
        return None

    server = MoshiServerProcess(popen=fake_popen, ready_timeout_s=0.2, poll_s=0.05)
    child_env = {"PYTHONPATH": str(tmp_path), "LLM_MODEL_NAME": "stub"}
    assert server.ensure("ws://127.0.0.1:1/api/chat", lambda _u: False,
                         lambda _u: ["child"], env=child_env) == "moshi_server_exited"
    assert seen[0]["env"] == child_env

    server.ensure("ws://127.0.0.1:1/api/chat", lambda _u: False, lambda _u: ["child"])
    assert "env" not in seen[1]  # no env argument: Popen inherits the parent environment


def test_gate_spawns_q8_child_with_config_rag_env_when_process_env_is_empty(monkeypatch, live_llm, tmp_path):
    """E1 proof: with no RAG vars in the process env, `moshi_rag_env` alone passes preflight and reaches Popen."""
    for name in (*RAG_ENV, "PYTHONPATH", "NO_CUDA_GRAPH"):
        monkeypatch.delenv(name, raising=False)
    src = tmp_path / "moshi-rag-src"
    src.mkdir()
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
        moshi_rag_env={
            "PYTHONPATH": str(src),
            "REFERENCE_ENCODER_URL": live_llm,
            "LLM_BASE_URL": live_llm,
            "LLM_API_KEY": "unused-spike",
            "LLM_MODEL_NAME": "stub",
            "NO_CUDA_GRAPH": "1",
        },
        **Q8_KEYS,
    )
    calls: list[tuple[list[str], dict]] = []
    server = MoshiServerProcess(
        popen=lambda cmd, **k: calls.append((cmd, k)) or None, ready_timeout_s=0.2, poll_s=0.05
    )
    monkeypatch.setattr(vm, "SERVER", server)

    assert moshi_gate(cfg) == "moshi_server_exited"  # the fake child exits at once; preflight did not refuse
    assert len(calls) == 1
    cmd, kwargs = calls[0]
    assert "moshi_q8_server.py" in cmd[1]
    child_env = kwargs["env"]
    assert child_env["LLM_MODEL_NAME"] == "stub"
    assert child_env["NO_CUDA_GRAPH"] == "1"
    assert child_env["PYTHONPATH"] == str(src)
    assert child_env["REFERENCE_ENCODER_URL"] == live_llm


def test_gate_refuses_when_config_rag_env_lacks_llm_model(monkeypatch, live_llm, tmp_path):
    """E1: the preflight sees the merged env, so a config that omits a required name still refuses."""
    for name in (*RAG_ENV, "PYTHONPATH"):
        monkeypatch.delenv(name, raising=False)
    src = tmp_path / "moshi-rag-src"
    src.mkdir()
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
        moshi_rag_env={
            "PYTHONPATH": str(src),
            "REFERENCE_ENCODER_URL": live_llm,
            "LLM_BASE_URL": live_llm,
            "LLM_API_KEY": "unused-spike",
        },
        **Q8_KEYS,
    )
    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)

    assert moshi_gate(cfg) == "moshi_rag_env_missing"
    assert calls == []


def test_stt_no_graph_flag_reaches_child_env_and_leaves_lm_graphs_on():
    # The STT worker reads HIVE_STT_NO_GRAPH from the q8 child env. The LM keeps NO_CUDA_GRAPH=0.
    from hive_planner.voice_moshi_server import moshi_child_env
    from hive_planner.voice_moshi_stt_worker import stt_no_graph_enabled

    cfg = VoiceBotConfig(moshi_rag_env={"NO_CUDA_GRAPH": "0", "HIVE_STT_NO_GRAPH": "1"})
    merged = moshi_child_env({}, cfg)
    assert merged["HIVE_STT_NO_GRAPH"] == "1"
    assert merged["NO_CUDA_GRAPH"] == "0"
    assert stt_no_graph_enabled(merged) is True


def _pp_t8_files(tmp_path: Path) -> dict[str, str]:
    src = tmp_path / "personaplex-src"
    src.mkdir()
    weights = tmp_path / "w.safetensors"
    mimi = tmp_path / "m.safetensors"
    tok = tmp_path / "t.model"
    for path in (weights, mimi, tok):
        path.write_bytes(b"x")
    return {
        "personaplex_src": str(src),
        "personaplex_weights": str(weights),
        "personaplex_mimi": str(mimi),
        "personaplex_tokenizer": str(tok),
    }


def test_pp_t8_gate_with_leftover_q8_keys_starts_personaplex(monkeypatch, live_llm, tmp_path):
    for name, value in RAG_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("LLM_BASE_URL", live_llm)
    monkeypatch.setenv("REFERENCE_ENCODER_URL", live_llm)
    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
        speech_child="personaplex",
        **_pp_t8_files(tmp_path),
        **Q8_KEYS,
    )
    assert moshi_gate(cfg) == "moshi_server_exited"
    assert len(calls) == 1
    assert "personaplex_server.py" in calls[0][1]
    assert "moshi_q8_server.py" not in calls[0][1]
    assert "--max-reference-tokens" not in calls[0]


def test_pp_t8_missing_voice_prompt_refuses_before_spawn(monkeypatch, tmp_path):
    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
        speech_child="personaplex",
        personaplex_voice_prompt=str(tmp_path / "missing.wav"),
        retrieval_enabled=False,
        **_pp_t8_files(tmp_path),
    )
    assert moshi_gate(cfg) == "personaplex_voice_prompt_missing"
    assert calls == []
    assert "personaplex_voice_prompt_missing" in vm.MOSHI_SPOKEN


def test_pp_t8_rag_off_skips_encoder_and_llm_preflight(monkeypatch, tmp_path):
    for name in RAG_ENV:
        monkeypatch.delenv(name, raising=False)
    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
        speech_child="personaplex",
        retrieval_enabled=False,
        **_pp_t8_files(tmp_path),
    )
    assert moshi_gate(cfg) == "moshi_server_exited"
    assert len(calls) == 1
    assert "personaplex_server.py" in calls[0][1]


def _r53a_gate(monkeypatch, live_llm, tmp_path, answer, **cfg_fields):
    """A PersonaPlex gate whose LLM does not answer. `answer` is what the LLM start returns."""
    for name, value in RAG_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("REFERENCE_ENCODER_URL", live_llm)
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: False)
    asked: list[tuple] = []

    def start(cfg, env, abort=None):
        asked.append((cfg, env.get("LLM_BASE_URL"), abort))
        return answer

    monkeypatch.setattr(vm, "ensure_loopback_llm", start)
    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
        speech_child="personaplex",
        **cfg_fields,
        **_pp_t8_files(tmp_path),
    )
    return moshi_gate(cfg), asked, calls


def test_r53a_personaplex_gate_starts_the_llm_before_the_speech_child(monkeypatch, live_llm, tmp_path):
    code, asked, calls = _r53a_gate(monkeypatch, live_llm, tmp_path, None)
    assert len(asked) == 1 and asked[0][1] == RAG_ENV["LLM_BASE_URL"]
    assert code == "moshi_server_exited"  # the LLM came up; the stand-in speech child then exits
    assert len(calls) == 1


@pytest.mark.parametrize("answer", ["moshi_rag_llm_unreachable", "rag_llm_server_exited", "rag_llm_server_timeout"])
def test_r53a_llm_that_does_not_start_refuses_the_call_before_any_speech_child(monkeypatch, live_llm, tmp_path, answer):
    code, asked, calls = _r53a_gate(monkeypatch, live_llm, tmp_path, answer)
    assert code == answer
    assert len(asked) == 1
    assert calls == []
    assert answer in vm.MOSHI_SPOKEN


def test_r53a_q8_gate_asks_for_the_llm_too(monkeypatch, live_llm):
    for name, value in RAG_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parent))
    monkeypatch.setenv("REFERENCE_ENCODER_URL", live_llm)
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: False)
    asked: list[object] = []
    monkeypatch.setattr(vm, "ensure_loopback_llm", lambda cfg, env, abort=None: asked.append(cfg) or "rag_llm_server_timeout")
    calls: list[list[str]] = []
    server = MoshiServerProcess(popen=lambda cmd, **k: calls.append(cmd) or None, ready_timeout_s=0.2, poll_s=0.05)
    monkeypatch.setattr(vm, "SERVER", server)
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url=f"ws://127.0.0.1:{_closed_port()}/api/chat",
        moshi_autostart=True,
        **Q8_KEYS,
    )
    assert moshi_gate(cfg) == "rag_llm_server_timeout"
    assert len(asked) == 1
    assert calls == []
