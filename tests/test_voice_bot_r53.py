"""Voice_Bot R53: connection and audio faults found on 2026-12-08.

R53a Hive starts the loopback RAG LLM. R53b the saved microphone name survives a new USB
number. R53c the first start has 600 s. R53d a hang-up is not a server error. R53e the
Connecting percent moves through a cold start. No model, no audio device, no real child.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from hive_planner import voice_moshi as vm
from hive_planner import voice_moshi_server as vms
from hive_planner.voice_audio_devices import (
    device_key,
    input_device_names,
    resolve_input_device,
)
from hive_planner.voice_bot import VoiceBotConfig, VoiceBotError
from hive_planner.voice_connect_progress import (
    COLD_CEILING,
    cold_time_percent,
    connecting_percent,
    time_percent,
)
from hive_planner.voice_moshi_server import MoshiServerProcess

REPO = Path(__file__).resolve().parents[1]
OLD = "Microphone (9- C-Media USB Head"
NEW = "Microphone (7- C-Media USB Head"


# --- R53b: microphone name -------------------------------------------------------------


def test_device_key_drops_the_usb_number_only() -> None:
    assert device_key(OLD) == device_key(NEW) == "microphone (c-media usb head"
    assert device_key("Microphone (Realtek Audio)") == "microphone (realtek audio)"
    assert device_key("Line 2 - In") == "line 2 - in"


def test_present_name_is_opened_as_saved() -> None:
    assert resolve_input_device(NEW, [NEW, "Other"]) == (NEW, None)
    assert resolve_input_device("C-Media", [NEW]) == ("C-Media", None)


def test_new_usb_number_opens_the_same_microphone_without_a_notice() -> None:
    assert resolve_input_device(OLD, ["Stereo Mix", NEW]) == (NEW, None)


def test_missing_microphone_opens_the_default_and_says_so() -> None:
    device, notice = resolve_input_device("Gone Mic", ["Stereo Mix", NEW])
    assert device is None
    assert notice == "The saved microphone 'Gone Mic' was not found. The system default microphone is used."


def test_no_saved_name_and_no_device_list_change_nothing() -> None:
    assert resolve_input_device(None, [NEW]) == (None, None)
    assert resolve_input_device("  ", [NEW]) == (None, None)
    assert resolve_input_device(OLD, []) == (OLD, None)


class _Devices:
    def __init__(self, rows=None, error: Exception | None = None) -> None:
        self._rows = rows or []
        self._error = error

    def query_devices(self):
        if self._error is not None:
            raise self._error
        return self._rows


def test_input_device_names_lists_recording_devices_once() -> None:
    rows = [
        {"name": NEW, "max_input_channels": 1},
        {"name": "Speakers", "max_input_channels": 0},
        {"name": NEW, "max_input_channels": 2},
        {"name": "", "max_input_channels": 2},
        {"max_input_channels": 2},
    ]
    assert input_device_names(_Devices(rows)) == [NEW]
    assert input_device_names(_Devices(error=RuntimeError("PortAudio"))) == []
    assert input_device_names(object()) == []


class _Stream:
    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs

    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None

    def close(self) -> None:
        return None


class _Sound(_Devices):
    def __init__(self, rows) -> None:
        super().__init__(rows)
        self.inputs: list[_Stream] = []

    def InputStream(self, **kwargs):
        stream = _Stream(**kwargs)
        self.inputs.append(stream)
        return stream

    def OutputStream(self, **kwargs):
        return _Stream(**kwargs)


def test_call_audio_opens_the_renumbered_microphone() -> None:
    fake = _Sound([{"name": NEW, "max_input_channels": 1}])
    io = vm.SoundDeviceIO(sample_rate=24000, device=OLD, sounddevice=fake)
    io.open()
    try:
        assert fake.inputs[0].kwargs["device"] == NEW
        assert io.device_notice is None
    finally:
        io.close()


def test_call_audio_falls_back_to_the_default_with_a_notice() -> None:
    fake = _Sound([{"name": "Stereo Mix", "max_input_channels": 2}])
    io = vm.SoundDeviceIO(sample_rate=24000, device=OLD, sounddevice=fake)
    io.open()
    try:
        assert fake.inputs[0].kwargs["device"] is None
        assert io.device_notice is not None and OLD in io.device_notice
    finally:
        io.close()


def test_recorder_opens_the_renumbered_microphone() -> None:
    from hive_planner.launcher.voice_mic_recorder import (
        WavMicRecorder,
        list_input_devices,
    )

    fake = _Sound([{"name": NEW, "max_input_channels": 1}])
    rec = WavMicRecorder(lambda: OLD, sounddevice=fake)
    rec.start()
    try:
        assert fake.inputs[0].kwargs["device"] == NEW
        assert rec.device_notice is None
    finally:
        rec.stop()
    assert list_input_devices(sounddevice=fake) == [NEW]


def test_controller_shows_the_device_notice_once_per_open() -> None:
    from hive_planner.launcher.voice_panel_controller import VoicePanelController

    ctrl = VoicePanelController(lambda: None, post=lambda route, body: (200, {}))

    class _Source:
        device_notice = "The saved microphone 'X' was not found. The system default microphone is used."

    ctrl._note_device(_Source())
    ctrl._note_device(object())
    assert [n for n in ctrl.call_notices if "saved microphone" in n] == [_Source.device_notice]


# --- R53c: first start wait ------------------------------------------------------------


def test_first_start_wait_covers_a_measured_cold_start() -> None:
    assert vms.READY_TIMEOUT_S == 600.0
    assert MoshiServerProcess()._ready_timeout_s == 600.0


# --- R53e: connecting percent ----------------------------------------------------------


def test_cold_percent_moves_for_four_minutes_and_stays_under_the_ceiling() -> None:
    assert cold_time_percent(0) == 0
    seen = [cold_time_percent(s) for s in (10, 60, 120, 180, 231)]
    assert seen == sorted(seen) and len(set(seen)) == len(seen)
    assert cold_time_percent(100_000) == COLD_CEILING - 1
    assert time_percent(120) == 99  # the warm curve is spent long before a cold start ends


def test_cold_connect_uses_the_cold_curve_and_the_log_still_raises_it(tmp_path: Path) -> None:
    assert connecting_percent(0.0, now_mono=120.0, cold=True) == cold_time_percent(120)
    assert connecting_percent(0.0, now_mono=120.0) == 99
    log = tmp_path / "moshi-server.log"
    log.write_bytes(b"q8 step count=3 window_s=1.00 rate=3.00/s\n")
    assert connecting_percent(0.0, now_mono=1.0, log_path=log, cold=True) == 72


def test_controller_marks_a_connect_cold_only_when_hive_has_no_speech_child(monkeypatch) -> None:
    import threading

    from hive_planner.launcher import voice_panel_controller as vpc

    release = threading.Event()

    def gate(_cfg, abort=None):
        release.wait(5.0)
        return "moshi_unreachable"

    class _IO:
        device_notice = None

        def open(self) -> None:
            return None

        def close(self) -> None:
            return None

    class _Running:
        running = True

    def cold_after_call_start(running: bool, autostart: bool) -> bool:
        monkeypatch.setattr(vpc, "SERVER", _Running() if running else object())
        ctrl = vpc.VoicePanelController(
            lambda: None,
            post=lambda route, body: (200, {}),
            talk_fn=lambda *a, **k: {"error": ""},
            io_factory=lambda device: _IO(),
            listen_gate=gate,
        )
        assert ctrl._connect_cold is False
        try:
            assert ctrl._start_moshi_call(VoiceBotConfig(voice_layer="moshi", moshi_autostart=autostart)) is None
            return bool(ctrl._connect_cold)
        finally:
            ctrl.on_mic(False)
            release.set()
            thread = ctrl._talk_thread
            if thread is not None:
                thread.join(5.0)
            release.clear()

    assert cold_after_call_start(running=False, autostart=True) is True
    assert cold_after_call_start(running=True, autostart=True) is False
    assert cold_after_call_start(running=False, autostart=False) is False  # Hive loads nothing: a short wait


# --- R53a: loopback LLM ----------------------------------------------------------------


def _llm_env(tmp_path: Path, **extra: str) -> dict[str, str]:
    exe = tmp_path / "llama-server.exe"
    gguf = tmp_path / "model.gguf"
    exe.write_bytes(b"x")
    gguf.write_bytes(b"x")
    env = {
        "LLAMA_SERVER_EXE": str(exe),
        "LLAMA_GGUF_PATH": str(gguf),
        "LLM_BASE_URL": "http://127.0.0.1:8002/v1",
        "LLM_API_KEY": "dummy",
        "LLM_MODEL_NAME": "Qwen/Qwen2.5-1.5B-Instruct",
        "REFERENCE_ENCODER_URL": "http://127.0.0.1:8011",
        "CUDA_VISIBLE_DEVICES": "0",
    }
    env.update(extra)
    return env


def test_llm_command_carries_the_operator_script_flags(tmp_path: Path) -> None:
    env = _llm_env(tmp_path, LLAMA_THREADS="6", LLAMA_THREADS_BATCH="8")
    cmd = vms.rag_llm_server_command(env, gpu=None)
    assert cmd is not None
    assert cmd[0] == env["LLAMA_SERVER_EXE"]
    assert cmd[1:] == [
        "-m", env["LLAMA_GGUF_PATH"],
        "--host", "127.0.0.1",
        "--port", "8002",
        "--api-key", "dummy",
        "--alias", "Qwen/Qwen2.5-1.5B-Instruct",
        "-ngl", "0",
        "--parallel", "1",
        "--cache-ram", "0",
        "--fit", "off",
        "--ctx-size", "4096",
        "--threads", "6",
        "--threads-batch", "8",
    ]


def test_llm_runs_on_cpu_unless_the_operator_asks_for_gpu_layers(tmp_path: Path) -> None:
    plain = _llm_env(tmp_path)
    gpu = _llm_env(tmp_path, LLAMA_NGL="99")

    def layers(env: dict[str, str], card: int | None) -> str:
        cmd = vms.rag_llm_server_command(env, gpu=card)
        return cmd[cmd.index("-ngl") + 1]

    assert layers(plain, 1) == "0"
    assert layers(gpu, 1) == "99"
    assert layers(gpu, None) == "0"
    assert "CUDA_VISIBLE_DEVICES" not in vms.rag_llm_child_env(plain, gpu=1)
    assert "CUDA_VISIBLE_DEVICES" not in vms.rag_llm_child_env(gpu, gpu=None)
    child = vms.rag_llm_child_env(gpu, gpu=1)
    assert child["CUDA_VISIBLE_DEVICES"] == "1"  # never the speech card the gate env names
    assert child["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID"


def test_llm_paths_need_both_files(tmp_path: Path) -> None:
    env = _llm_env(tmp_path)
    assert vms.rag_llm_paths(env) == (env["LLAMA_SERVER_EXE"], env["LLAMA_GGUF_PATH"])
    assert vms.rag_llm_paths({**env, "LLAMA_GGUF_PATH": str(tmp_path / "missing.gguf")}) is None
    assert vms.rag_llm_paths({**env, "LLAMA_SERVER_EXE": ""}) is None
    assert vms.rag_llm_server_command({**env, "LLAMA_SERVER_EXE": ""}, gpu=None) is None


def _dead_llm(monkeypatch, tmp_path: Path) -> list[tuple[list[str], dict]]:
    """Nothing answers on any port; the LLM child is a recorder that exits at once."""
    calls: list[tuple[list[str], dict]] = []
    monkeypatch.setattr(vms, "rag_llm_reachable", lambda env, timeout=0.0: False)
    monkeypatch.setattr(vms, "_any_http_answer", lambda base, timeout: False)
    monkeypatch.setattr(vms, "reference_encoder_reachable", lambda env, timeout=0.0: False)
    monkeypatch.setattr(
        vms,
        "LLM",
        MoshiServerProcess(
            popen=lambda cmd, **k: calls.append((cmd, k)) or None,
            ready_timeout_s=0.2,
            poll_s=0.05,
            log_path=tmp_path / "rag_llm_hive.log",
        ),
    )
    return calls


@pytest.mark.parametrize(
    "change",
    [
        {"cfg": {"llm_autostart": False}},
        {"env": {"LLM_BASE_URL": "http://10.0.0.5:8002/v1"}},
        {"env": {"LLM_BASE_URL": ""}},
        {"env": {"LLAMA_SERVER_EXE": ""}},
        {"env": {"LLAMA_GGUF_PATH": "Z:/no/such/model.gguf"}},
    ],
)
def test_llm_is_not_started_without_leave_to_start_it(monkeypatch, tmp_path: Path, change: dict) -> None:
    calls = _dead_llm(monkeypatch, tmp_path)
    env = {**_llm_env(tmp_path), **change.get("env", {})}
    cfg = VoiceBotConfig(**change.get("cfg", {}))
    assert vms.ensure_loopback_llm(cfg, env) == "moshi_rag_llm_unreachable"
    assert calls == []


def test_llm_is_started_with_its_own_env_and_a_dead_child_is_named(monkeypatch, tmp_path: Path) -> None:
    calls = _dead_llm(monkeypatch, tmp_path)
    env = _llm_env(tmp_path)
    assert vms.ensure_loopback_llm(VoiceBotConfig(), env) == "rag_llm_server_exited"
    assert len(calls) == 1
    cmd, kwargs = calls[0]
    assert cmd[0] == env["LLAMA_SERVER_EXE"]
    assert not any(str(key).upper() == "CUDA_VISIBLE_DEVICES" for key in kwargs["env"])
    assert "cwd" in kwargs


def test_llm_start_stops_when_the_call_was_hung_up(monkeypatch, tmp_path: Path) -> None:
    calls = _dead_llm(monkeypatch, tmp_path)
    assert vms.ensure_loopback_llm(VoiceBotConfig(), _llm_env(tmp_path), abort=lambda: True) == "moshi_rag_llm_unreachable"
    assert calls == []


def test_a_loading_llm_someone_else_started_is_waited_for(monkeypatch, tmp_path: Path) -> None:
    calls = _dead_llm(monkeypatch, tmp_path)
    answers = iter([False, False, True])
    monkeypatch.setattr(vms, "_any_http_answer", lambda base, timeout: True)  # bound, answers 503
    monkeypatch.setattr(vms, "rag_llm_reachable", lambda env, timeout=0.0: next(answers))
    monkeypatch.setattr(vms, "POLL_S", 0.01)
    assert vms.ensure_loopback_llm(VoiceBotConfig(), _llm_env(tmp_path)) is None
    assert calls == []


def test_a_loading_llm_that_never_answers_is_a_timeout(monkeypatch, tmp_path: Path) -> None:
    calls = _dead_llm(monkeypatch, tmp_path)
    monkeypatch.setattr(vms, "_any_http_answer", lambda base, timeout: True)
    monkeypatch.setattr(vms, "POLL_S", 0.01)
    monkeypatch.setattr(vms, "LLM_READY_TIMEOUT_S", 0.05)
    assert vms.ensure_loopback_llm(VoiceBotConfig(), _llm_env(tmp_path)) == "rag_llm_server_timeout"
    assert calls == []


class _FakeLlm:
    running = False
    _log_path = None

    def __init__(self, code: str | None = None) -> None:
        self.code = code
        self.ensured: list[dict] = []
        self.stopped = 0

    def ensure(self, url, is_ready, **kwargs):
        self.ensured.append({"url": url, **kwargs})
        return self.code

    def stop(self) -> None:
        self.stopped += 1


def test_llm_ready_returns_none_and_leaves_it_running(monkeypatch, tmp_path: Path) -> None:
    _dead_llm(monkeypatch, tmp_path)
    fake = _FakeLlm()
    monkeypatch.setattr(vms, "LLM", fake)
    monkeypatch.setattr(vms, "reference_encoder_reachable", lambda env, timeout=0.0: True)
    assert vms.ensure_loopback_llm(VoiceBotConfig(), _llm_env(tmp_path)) is None
    assert fake.stopped == 0
    assert fake.ensured[0]["url"] == "http://127.0.0.1:8002/v1"
    assert fake.ensured[0]["launch"]("ignored")[0].endswith("llama-server.exe")


def test_llm_that_takes_the_encoder_down_is_stopped(monkeypatch, tmp_path: Path) -> None:
    _dead_llm(monkeypatch, tmp_path)
    fake = _FakeLlm()
    monkeypatch.setattr(vms, "LLM", fake)
    encoder = iter([True, False])
    monkeypatch.setattr(vms, "reference_encoder_reachable", lambda env, timeout=0.0: next(encoder))
    assert vms.ensure_loopback_llm(VoiceBotConfig(), _llm_env(tmp_path)) == "moshi_rag_encoder_unreachable"
    assert fake.stopped == 1


@pytest.mark.parametrize(
    ("code", "want"),
    [("moshi_server_timeout", "rag_llm_server_timeout"), ("moshi_unreachable", "moshi_rag_llm_unreachable")],
)
def test_llm_child_codes_are_named_for_the_llm(monkeypatch, tmp_path: Path, code: str, want: str) -> None:
    _dead_llm(monkeypatch, tmp_path)
    monkeypatch.setattr(vms, "LLM", _FakeLlm(code))
    assert vms.ensure_loopback_llm(VoiceBotConfig(), _llm_env(tmp_path)) == want


def test_new_refusals_have_spoken_text() -> None:
    for code in ("rag_llm_server_exited", "rag_llm_server_timeout"):
        assert "language-model server" in vm.MOSHI_SPOKEN[code]
        assert vm.MOSHI_SPOKEN[code].endswith("Type the instruction.")


def test_llm_autostart_is_a_checked_setting() -> None:
    assert VoiceBotConfig().llm_autostart is True
    assert VoiceBotConfig.from_dict({"llm_autostart": False}).llm_autostart is False
    with pytest.raises(VoiceBotError):
        VoiceBotConfig.from_dict({"llm_autostart": "no"})


# --- R53d: hang-up ---------------------------------------------------------------------


def test_speech_server_ends_a_session_on_hang_up_without_raising() -> None:
    source = (REPO / "code-improvements" / "personaplex-migrate" / "moshi" / "moshi" / "server.py").read_text(
        encoding="utf-8"
    )
    start = source.index("async def send_or_end(")
    body = source[start : source.index("async def opus_loop", start)]
    assert "except (ConnectionError, aiohttp.ClientConnectionError):" in body
    assert "close = True" in body and "return False" in body
    chat = source[source.index("async def handle_chat") :]
    chat = chat[: chat.index("clog.log(\"info\", \"accepted connection\")")]
    after_helper = chat[chat.index("async def opus_loop") :]
    assert "ws.send_bytes(" not in after_helper  # both loops send through the helper
    assert after_helper.count("if not await send_or_end(") == 2
