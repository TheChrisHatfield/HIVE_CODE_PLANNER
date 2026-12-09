"""Console programs started by the app must not flash a console window on Windows."""

import subprocess

from hive_planner import hidden_process, voice_gpu


def test_on_windows_the_child_gets_no_console_window(monkeypatch):
    monkeypatch.setattr(hidden_process.sys, "platform", "win32")

    assert hidden_process.hidden_process_kwargs() == {
        "creationflags": subprocess.CREATE_NO_WINDOW,
    }


def test_off_windows_nothing_is_added(monkeypatch):
    monkeypatch.setattr(hidden_process.sys, "platform", "linux")

    assert hidden_process.hidden_process_kwargs() == {}


def test_gpu_detection_hides_the_nvidia_smi_window(monkeypatch):
    monkeypatch.setattr(hidden_process.sys, "platform", "win32")
    seen = {}

    def fake_run(cmd, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")

    assert voice_gpu.list_gpus(run=fake_run) == []
    assert seen["creationflags"] == subprocess.CREATE_NO_WINDOW
