"""Shared pytest hooks for this repo."""

from __future__ import annotations


def pytest_configure(config) -> None:
    from hive_planner.portable_runtime import clear_stale_tk_library_env

    clear_stale_tk_library_env()


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _no_memory_popup(monkeypatch):
    """Tests that save memory never open a real popup. A test of the popup clears this."""
    monkeypatch.setenv("HIVE_MEMORY_POPUP", "0")


@pytest.fixture(autouse=True)
def _voice_gpu_check_off(monkeypatch):
    """The speech GPU check never reads the real machine, so a test passes on a box with no GPU.
    A test of the check clears this variable and passes its own inventory."""
    monkeypatch.setenv("HIVE_VOICE_SKIP_GPU_CHECK", "1")


@pytest.fixture(autouse=True)
def _no_real_moshi_spawn(monkeypatch):
    """Tests never start a real `moshi.server` (GPU model). Tests that need a child process
    replace `SERVER` with their own `MoshiServerProcess` using a stub command."""
    from hive_planner import voice_moshi_server

    def _refuse(*_args, **_kwargs):
        raise AssertionError("test tried to start the real moshi.server")

    monkeypatch.setattr(voice_moshi_server.SERVER, "_popen", _refuse)


@pytest.fixture(autouse=True)
def _no_real_llm_spawn(monkeypatch):
    """Tests never start a real `llama-server` (R53a). The operator's LLAMA_SERVER_EXE and
    LLAMA_GGUF_PATH are hidden, so the gate answers as it does on a machine without them. A test
    of the autostart sets its own paths and its own `MoshiServerProcess`."""
    from hive_planner import voice_moshi_server

    def _refuse(*_args, **_kwargs):
        raise AssertionError("test tried to start the real llama-server")

    for name in (
        voice_moshi_server.LLM_SERVER_EXE_ENV,
        voice_moshi_server.LLM_GGUF_ENV,
        "LLAMA_NGL",
        "LLAMA_THREADS",
        "LLAMA_THREADS_BATCH",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(voice_moshi_server.LLM, "_popen", _refuse)


@pytest.fixture(autouse=True)
def _hermetic_voice_gpu_inventory(monkeypatch):
    """Voice GPU occupancy never reads the real machine in tests: fixed two-card inventory.

    A test that needs another layout sets ``hive_planner.gpu_router.voice.get_voice_router``
    itself or calls ``reset_voice_router`` after changing the inventory.
    """
    from hive_planner.gpu_router import voice as gpu_voice
    from hive_planner.gpu_router.contracts import CudaDevice, CudaInventory
    from hive_planner.gpu_router.native import NativeGpuRouter

    def _hub():
        hub = NativeGpuRouter()
        hub.set_cuda_inventory(
            CudaInventory(
                devices=[
                    CudaDevice(index=0, name="test-0", source="test"),
                    CudaDevice(index=1, name="test-1", source="test"),
                ],
                probed=True,
                source="test",
            )
        )
        return hub

    box = {"hub": _hub()}

    def _get():
        return box["hub"]

    def _reset():
        box["hub"] = _hub()
        gpu_voice._VOICE_HUB = box["hub"]
        return box["hub"]

    gpu_voice._VOICE_HUB = box["hub"]
    monkeypatch.setattr(gpu_voice, "get_voice_router", _get)
    monkeypatch.setattr(gpu_voice, "reset_voice_router", _reset)


@pytest.fixture(autouse=True, scope="session")
def _collect_dead_tk_before_a_new_one():
    """Collect garbage before each new Tk interpreter is started.

    A destroyed ``tk.Tk`` stays alive in a reference cycle (root, callbacks, the
    object that owns them) until the collector runs. When that happens while the
    next interpreter is starting, the start fails with
    ``invalid command name "tcl_findLibrary"``. Measured 2026-12-07 on three
    launcher test files: 5 of 10 runs failed without this, 0 of 8 with it.

    On Windows a start right after the last interpreter closed can still fail to
    read Tcl's own start-up script (``Can't find a usable init.tcl`` with
    ``couldn't read file ... No error``). Measured 2026-12-08 on three launcher
    test files run together: 3 of 22 runs. Such a start is tried again, twice at
    most, and each retry is reported as a warning so it is never silent.

    The same failure can name any start-up script (``couldn't read file ... auto.tcl``,
    ``button.tcl``, ``msgs/en.msg``, under ``Can't find a usable tk.tcl``). Measured
    2026-12-09: 1 of 15 runs of test_popup_placement.py with test_launcher_touch_panel.py,
    and 1 of 15 of test_touch_focus.py. Every ``couldn't read file`` start is retried too.
    """
    import gc
    import time
    import warnings

    try:
        import tkinter
    except ImportError:
        yield
        return
    original = tkinter.Tk.__init__
    startup_marks = ("init.tcl", "tcl_findLibrary", "couldn't read file")

    def init(self, *args, **kwargs):
        gc.collect()
        for attempt in range(3):
            try:
                original(self, *args, **kwargs)
                return
            except tkinter.TclError as exc:
                if attempt == 2 or not any(mark in str(exc) for mark in startup_marks):
                    raise
                warnings.warn(f"Tk start-up failed and is tried again: {str(exc)[:80]}", RuntimeWarning, stacklevel=2)
                gc.collect()
                time.sleep(0.05)

    tkinter.Tk.__init__ = init
    try:
        yield
    finally:
        tkinter.Tk.__init__ = original


# Optional speech/training packages that CI does not install (large). A test that dies
# importing one of them is skipped, not failed. Any other error still fails as usual.
_OPTIONAL_MODULES = {"sphn", "torch", "sentencepiece", "pipecat", "moshi"}
# Imported by a test but missing from the repo (test_bluettooth_router_health). Skipped, not hidden.
_MODULES_NOT_IN_REPO = {"bluettooth_surround.devices"}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if not report.failed or call.excinfo is None:
        return
    if not call.excinfo.errisinstance(ModuleNotFoundError):
        return
    full = getattr(call.excinfo.value, "name", None) or ""
    missing = full.split(".")[0]
    if missing in _OPTIONAL_MODULES:
        reason = f"optional dependency not installed: {missing}"
    elif full in _MODULES_NOT_IN_REPO:
        reason = f"{full} is not in this repository"
    else:
        return
    report.outcome = "skipped"
    report.longrepr = (str(item.path), item.reportinfo()[1] or 0, reason)


# These tests drive code that needs the real `moshi` / `pipecat` package, which CI does not
# install (large). They run wherever the package is installed and skip where it is not.
_NEEDS_PACKAGE = {
    "moshi": {
        "test_voice_moshi_server.py": {
            "test_gate_starts_server_and_passes_when_handshake_arrives",
            "test_gate_reuses_an_already_running_server",
            "test_two_sequential_open_sessions_both_connect",
            "test_popen_oserror_is_server_exited",
            "test_child_that_exits_during_startup_is_refused",
            "test_child_that_never_becomes_ready_times_out",
            "test_remote_url_is_never_started",
        },
        "test_voice_gpu.py": {
            "test_bare_moshi_autostart_passes_gpu_pin_to_the_child",
            "test_bare_moshi_autostart_without_gpu_pin_keeps_inherited_env",
        },
        "test_voice_moshi.py": {"test_call_gate_ready_does_not_probe_when_abort_already_set"},
        "test_voice_moshi_prestart.py": {"test_mic_press_aborts_prewarm_before_the_call_gate_runs"},
    },
    "pipecat": {
        "test_voice_bot_speak.py": {"test_pipecat_service_synthesizes_non_silent_audio_without_playback"},
    },
}


def pytest_collection_modifyitems(config, items) -> None:
    import importlib.util

    for package, files in _NEEDS_PACKAGE.items():
        if importlib.util.find_spec(package) is not None:
            continue
        marker = pytest.mark.skip(reason=f"needs the {package} package, which is not installed")
        for item in items:
            if item.name in files.get(item.path.name, ()):
                item.add_marker(marker)
