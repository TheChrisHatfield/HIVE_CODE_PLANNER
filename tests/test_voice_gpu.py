"""GPU selection for the local Moshi server: detection, child env pin, config field, controller save."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from hive_planner import voice_moshi as vm
from hive_planner.config import RepoPaths
from hive_planner.launcher.voice_panel_controller import CODE_GPU_CALL_ACTIVE, CODE_GPU_SAVED, VoicePanelController
from hive_planner.voice_bot import VoiceBotConfig, VoiceBotError, load_voice_bot_config, voice_bot_config_path
from hive_planner.voice_gpu import GpuInfo, apply_gpu_env, gpu_env_overlay, gpu_refusal, list_gpus, parse_nvidia_smi
from hive_planner.voice_moshi_server import moshi_child_env

SMI_TWO_GPUS = "0, NVIDIA GeForce RTX 4090, 24564\n1, NVIDIA GeForce RTX 3060, 12288\n"


def test_parse_nvidia_smi_reads_index_name_and_memory():
    gpus = parse_nvidia_smi(SMI_TWO_GPUS)
    assert [(g.index, g.name, g.memory_mib) for g in gpus] == [
        (0, "NVIDIA GeForce RTX 4090", 24564),
        (1, "NVIDIA GeForce RTX 3060", 12288),
    ]


def test_parse_nvidia_smi_skips_malformed_and_duplicate_rows():
    text = "garbage line\n0, Card A, 8000\n0, Card A again, 8000\nx, bad, 1\n"
    gpus = parse_nvidia_smi(text)
    assert [g.index for g in gpus] == [0]
    assert gpus[0].name == "Card A"


def test_list_gpus_is_fail_soft_when_nvidia_smi_is_missing():
    def missing(*_a, **_k):
        raise FileNotFoundError("nvidia-smi")

    assert list_gpus(run=missing) == []


def test_list_gpus_is_empty_when_nvidia_smi_fails():
    def failing(*_a, **_k):
        return subprocess.CompletedProcess(args=[], returncode=9, stdout="", stderr="no driver")

    assert list_gpus(run=failing) == []


def test_list_gpus_parses_successful_output():
    def ok(*_a, **_k):
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=SMI_TWO_GPUS, stderr="")

    assert [g.index for g in list_gpus(run=ok)] == [0, 1]


def test_null_gpu_index_leaves_cuda_env_alone():
    env = {"CUDA_VISIBLE_DEVICES": "2", "KEEP": "1"}
    assert gpu_env_overlay(None) == {}
    assert apply_gpu_env(env, None) == {"CUDA_VISIBLE_DEVICES": "2", "KEEP": "1"}


def test_gpu_index_pins_child_to_that_card_in_nvidia_smi_order():
    merged = apply_gpu_env({"KEEP": "1"}, 1)
    assert merged["CUDA_VISIBLE_DEVICES"] == "1"
    assert merged["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID"
    assert merged["KEEP"] == "1"


def test_null_gpu_index_collapses_mixed_case_cuda_keys():
    merged = apply_gpu_env(
        {"cuda_visible_devices": "1", "CUDA_VISIBLE_DEVICES": "0", "KEEP": "1"},
        None,
    )
    assert merged == {"CUDA_VISIBLE_DEVICES": "0", "KEEP": "1"}


def test_blank_inherited_cuda_visible_devices_is_treated_as_unset():
    # An empty CUDA_VISIBLE_DEVICES would hide every GPU from the Moshi child. Drop it instead.
    merged = apply_gpu_env({"cuda_visible_devices": "", "KEEP": "1"}, None)
    assert merged == {"KEEP": "1"}
    pinned = apply_gpu_env({"CUDA_VISIBLE_DEVICES": "  ", "KEEP": "1"}, 0)
    assert pinned["CUDA_VISIBLE_DEVICES"] == "0"


def test_gpu_index_pin_collapses_mixed_case_cuda_keys():
    merged = apply_gpu_env(
        {"KEEP": "1", "cuda_visible_devices": "3", "cuda_device_order": "FASTEST_FIRST"},
        0,
    )
    assert merged["CUDA_VISIBLE_DEVICES"] == "0"
    assert merged["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID"
    assert merged["KEEP"] == "1"
    assert not any(key != "CUDA_VISIBLE_DEVICES" and key.upper() == "CUDA_VISIBLE_DEVICES" for key in merged)
    assert not any(key != "CUDA_DEVICE_ORDER" and key.upper() == "CUDA_DEVICE_ORDER" for key in merged)


@pytest.mark.parametrize("bad", [-1, True, "0", 1.5])
def test_gpu_index_rejects_bad_values(bad):
    with pytest.raises(VoiceBotError):
        VoiceBotConfig(gpu_index=bad)


def test_gpu_index_accepts_zero_and_null():
    assert VoiceBotConfig(gpu_index=0).gpu_index == 0
    assert VoiceBotConfig(gpu_index=None).gpu_index is None


def test_moshi_child_env_carries_the_gpu_pin():
    env = moshi_child_env({"PATH": "x"}, VoiceBotConfig(gpu_index=2))
    assert env["CUDA_VISIBLE_DEVICES"] == "2"
    assert env["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID"


def test_moshi_child_env_without_gpu_pin_does_not_set_visible_devices():
    env = moshi_child_env({"PATH": "x"}, VoiceBotConfig())
    assert "CUDA_VISIBLE_DEVICES" not in env


def test_encoder_child_env_drops_moshi_gpu_pin():
    from hive_planner.voice_moshi_server import encoder_child_env

    moshi = moshi_child_env({"PATH": "x", "CUDA_VISIBLE_DEVICES": "0"}, VoiceBotConfig(gpu_index=0))
    assert moshi["CUDA_VISIBLE_DEVICES"] == "0"
    enc = encoder_child_env(moshi)
    assert "CUDA_VISIBLE_DEVICES" not in enc
    assert enc["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID"
    assert enc["PATH"] == "x"
    mixed = encoder_child_env({"PATH": "x", "cuda_visible_devices": "0"})
    assert not any(key.upper() == "CUDA_VISIBLE_DEVICES" for key in mixed)
    orders = encoder_child_env({"PATH": "x", "cuda_device_order": "FASTEST_FIRST", "CUDA_DEVICE_ORDER": "PCI_BUS_ID"})
    order_keys = [key for key in orders if key.upper() == "CUDA_DEVICE_ORDER"]
    assert order_keys == ["CUDA_DEVICE_ORDER"]
    assert orders["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID"
    assert encoder_child_env(None)["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID"
    blank_hf = encoder_child_env({"PATH": "x", "HF_HUB_ENABLE_HF_TRANSFER": "  "})
    assert blank_hf["HF_HUB_ENABLE_HF_TRANSFER"] == "0"
    assert "" not in encoder_child_env({"": "nope", "PATH": "x"})


def test_gpu_index_round_trips_through_config_json(tmp_path: Path):
    paths = RepoPaths(root=tmp_path)
    ctrl = VoicePanelController(lambda: tmp_path)
    result = ctrl.set_gpu_index(1)
    assert result.ok and result.code == CODE_GPU_SAVED and result.gpu_index == 1
    stored = json.loads(voice_bot_config_path(paths).read_text(encoding="utf-8"))
    assert stored["gpu_index"] == 1
    assert load_voice_bot_config(paths).gpu_index == 1
    assert ctrl.status()["gpu_index"] == 1


def test_set_gpu_index_none_saves_the_default(tmp_path: Path):
    ctrl = VoicePanelController(lambda: tmp_path)
    ctrl.set_gpu_index(3)
    result = ctrl.set_gpu_index(None)
    assert result.ok and result.gpu_index is None
    assert load_voice_bot_config(RepoPaths(root=tmp_path)).gpu_index is None


def test_set_gpu_index_refuses_without_a_project():
    result = VoicePanelController(lambda: None).set_gpu_index(0)
    assert result.ok is False


def test_set_gpu_index_refuses_during_a_live_call(tmp_path: Path):
    import threading

    ctrl = VoicePanelController(lambda: tmp_path)
    release = threading.Event()
    ctrl._talk_thread = threading.Thread(target=release.wait, daemon=True)
    ctrl._talk_thread.start()
    try:
        result = ctrl.set_gpu_index(1)
        assert result.ok is False
        assert result.code == CODE_GPU_CALL_ACTIVE
        assert "Moshi call" not in result.message
        assert "call before changing the GPU" in result.message
        assert load_voice_bot_config(RepoPaths(root=tmp_path)).gpu_index is None
    finally:
        release.set()


def test_set_gpu_index_refuses_broken_config_without_overwriting(tmp_path: Path):
    paths = RepoPaths(root=tmp_path)
    cfg = voice_bot_config_path(paths)
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text("{not json", encoding="utf-8")
    result = VoicePanelController(lambda: tmp_path).set_gpu_index(0)
    assert result.ok is False
    assert cfg.read_text(encoding="utf-8") == "{not json"


class _FakeServer:
    def __init__(self) -> None:
        self.env = "unset"

    def ensure(self, url, is_ready, launch=None, env=None, **_kwargs):
        self.env = env
        return "moshi_server_timeout"


def test_bare_moshi_autostart_passes_gpu_pin_to_the_child(monkeypatch):
    fake = _FakeServer()
    monkeypatch.setattr(vm, "SERVER", fake)
    monkeypatch.setattr(vm, "_probe_code", lambda url: "moshi_unreachable")
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url="ws://127.0.0.1:1/api/chat", gpu_index=1)

    vm._listen_gate(cfg, hold=False)

    assert fake.env is not None
    assert fake.env["CUDA_VISIBLE_DEVICES"] == "1"


def test_bare_moshi_autostart_without_gpu_pin_keeps_inherited_env(monkeypatch):
    fake = _FakeServer()
    monkeypatch.setattr(vm, "SERVER", fake)
    monkeypatch.setattr(vm, "_probe_code", lambda url: "moshi_unreachable")
    cfg = VoiceBotConfig(voice_layer="moshi", moshi_url="ws://127.0.0.1:1/api/chat")

    vm._listen_gate(cfg, hold=False)

    assert fake.env is None


def test_q8_autostart_child_env_carries_the_gpu_pin_and_rag_env(monkeypatch, tmp_path):
    """Wiring risk 1: the q8 spawn env is the same merge as the RAG checks, so it must include the GPU pin."""
    src = tmp_path / "moshi-rag"
    src.mkdir()
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url="ws://127.0.0.1:1/api/chat",
        gpu_index=2,
        moshi_rag_env={
            "PYTHONPATH": str(src),
            "REFERENCE_ENCODER_URL": "http://127.0.0.1:9",
            "LLM_BASE_URL": "http://127.0.0.1:9/v1",
            "LLM_API_KEY": "unused",
            "LLM_MODEL_NAME": "stub",
        },
        moshi_q8_weights="C:/q8/model.q8.safetensors",
        moshi_mimi_weights="C:/q8/mimi.safetensors",
        moshi_tokenizer="C:/q8/tokenizer.model",
        moshi_model_config="C:/q8/config.json",
    )
    fake = _FakeServer()
    monkeypatch.setattr(vm, "SERVER", fake)
    monkeypatch.setattr(vm, "_probe_code", lambda url: "moshi_unreachable")
    monkeypatch.setattr(vm, "reference_encoder_reachable", lambda env: True)
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: True)

    assert vm._listen_gate(cfg, hold=False) == "moshi_server_timeout"

    assert fake.env["CUDA_VISIBLE_DEVICES"] == "2"
    assert fake.env["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID"
    assert fake.env["LLM_MODEL_NAME"] == "stub"
    assert fake.env["PYTHONPATH"] == str(src)


class _RunningServer:
    def __init__(self) -> None:
        self.running = True
        self.stopped = 0

    def stop(self) -> None:
        self.stopped += 1


def test_gpu_change_stops_the_running_server_so_next_start_uses_the_new_card(monkeypatch, tmp_path):
    from hive_planner.launcher import voice_panel_controller as vpc

    server = _RunningServer()
    monkeypatch.setattr(vpc, "SERVER", server)
    result = VoicePanelController(lambda: tmp_path).set_gpu_index(1)
    assert result.ok and server.stopped == 1


def test_gpu_change_drops_the_held_handshake_for_the_old_server(monkeypatch, tmp_path):
    """A held socket to the stopped server would make the next gate pass without a restart (R37 hold)."""
    import time

    from hive_planner.launcher import voice_panel_controller as vpc

    class _Ws:
        closed_calls = 0

        def close(self) -> None:
            self.closed_calls += 1

    ws = _Ws()
    session = vm.MoshiSession(ws)
    monkeypatch.setattr(vm, "_HELD", ("ws://127.0.0.1:8998/api/chat", session, time.monotonic()))
    monkeypatch.setattr(vpc, "SERVER", _RunningServer())

    assert VoicePanelController(lambda: tmp_path).set_gpu_index(1).ok
    assert vm._HELD is None
    assert session.closed and ws.closed_calls == 1

# --- GPU-X1: a live bridge owns its own Moshi child, so a GPU save must reach it too ---


def test_gpu_change_asks_a_live_bridge_to_stop_its_server(monkeypatch, tmp_path):
    from hive_planner.launcher import voice_panel_controller as vpc

    calls: list[tuple[str, dict]] = []
    monkeypatch.setattr(vpc, "SERVER", _RunningServer())
    ctrl = VoicePanelController(lambda: tmp_path)
    monkeypatch.setattr(ctrl, "bridge_running", lambda: True)
    monkeypatch.setattr(
        ctrl, "_post_to_bridge", lambda route, body: (calls.append((route, body)) or (200, {"status": "stopped"})),
    )

    result = ctrl.set_gpu_index(1)
    assert result.ok and result.code == CODE_GPU_SAVED
    assert calls == [("/v1/moshi/server/stop", {"workspace": str(tmp_path)})]


def test_gpu_change_without_a_live_bridge_does_not_post(monkeypatch, tmp_path):
    from hive_planner.launcher import voice_panel_controller as vpc

    monkeypatch.setattr(vpc, "SERVER", _RunningServer())
    ctrl = VoicePanelController(lambda: tmp_path)
    monkeypatch.setattr(ctrl, "bridge_running", lambda: False)
    monkeypatch.setattr(ctrl, "_post_to_bridge", lambda route, body: pytest.fail("no bridge, no post"))

    assert ctrl.set_gpu_index(1).ok


def test_gpu_change_reports_failure_when_the_bridge_cannot_stop_its_server(monkeypatch, tmp_path):
    """The config is saved, but the bridge may still run the old card, so this must not read as success."""
    from hive_planner.launcher import voice_panel_controller as vpc
    from hive_planner.launcher.voice_panel_controller import CODE_GPU_BRIDGE_STOP_FAILED

    monkeypatch.setattr(vpc, "SERVER", _RunningServer())
    ctrl = VoicePanelController(lambda: tmp_path)
    monkeypatch.setattr(ctrl, "bridge_running", lambda: True)
    monkeypatch.setattr(ctrl, "_post_to_bridge", lambda route, body: (0, {"error": "bridge_unreachable"}))

    result = ctrl.set_gpu_index(1)
    assert not result.ok and result.code == CODE_GPU_BRIDGE_STOP_FAILED
    assert result.gpu_index == 1  # saved to config.json
    assert load_voice_bot_config(RepoPaths(root=tmp_path)).gpu_index == 1
    assert "bridge_unreachable" in result.message


def test_gpu_change_reaches_a_real_bridge_over_http_and_stops_its_child(monkeypatch, tmp_path):
    """Integrated: controller -> authenticated POST -> real VoiceBridge route -> its SERVER stopped and hold dropped."""
    import time

    from hive_planner import voice_bridge as vb
    from hive_planner.launcher import voice_panel_controller as vpc
    from hive_planner.voice_bridge import VoiceBridge
    from voice_turn_support import make_repo, make_runner

    repo = make_repo(tmp_path)
    runner = make_runner(repo)
    bridge = VoiceBridge(runner)
    bridge.start()
    try:
        bridge_server = _RunningServer()
        launcher_server = _RunningServer()
        monkeypatch.setattr(vb, "SERVER", bridge_server)
        monkeypatch.setattr(vpc, "SERVER", launcher_server)

        class _Ws:
            closed_calls = 0

            def close(self) -> None:
                self.closed_calls += 1

        session = vm.MoshiSession(_Ws())
        monkeypatch.setattr(vm, "_HELD", ("ws://127.0.0.1:8998/api/chat", session, time.monotonic()))

        ctrl = VoicePanelController(lambda: repo.root)
        assert ctrl.bridge_running(), "the bridge must answer its own probe before the GPU save"

        result = ctrl.set_gpu_index(1)

        assert result.ok and result.code == CODE_GPU_SAVED, result.message
        assert bridge_server.stopped == 1
        assert launcher_server.stopped == 1
        assert vm._HELD is None and session.closed
    finally:
        bridge.close()
        runner.close()


def test_bridge_stop_route_refuses_without_the_token(monkeypatch, tmp_path):
    import urllib.error
    import urllib.request

    from hive_planner import voice_bridge as vb
    from hive_planner.voice_bridge import VoiceBridge
    from voice_turn_support import make_repo, make_runner

    repo = make_repo(tmp_path)
    runner = make_runner(repo)
    bridge = VoiceBridge(runner)
    bridge.start()
    try:
        server = _RunningServer()
        monkeypatch.setattr(vb, "SERVER", server)
        body = json.dumps({"workspace": str(repo.root)}).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{bridge.port}/v1/moshi/server/stop", data=body, method="POST",
            headers={"Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(req, timeout=10)
        assert err.value.code == 401
        assert server.stopped == 0
    finally:
        bridge.close()
        runner.close()


NEW = GpuInfo(0, "RTX 4090", 24564, 8.9)
OLD = GpuInfo(1, "GTX 1080", 8192, 6.1)


def test_gpu_refusal_none_when_no_gpu_is_detected():
    assert gpu_refusal(None, environ={}, gpus=[]) == "gpu_none"


def test_gpu_refusal_when_the_chosen_card_is_missing():
    assert gpu_refusal(3, environ={}, gpus=[NEW, OLD]) == "gpu_index_missing"


def test_gpu_refusal_when_every_card_lacks_tensor_cores():
    assert gpu_refusal(None, environ={}, gpus=[OLD]) == "gpu_unsupported"


def test_gpu_refusal_checks_only_the_chosen_card():
    assert gpu_refusal(1, environ={}, gpus=[NEW, OLD]) == "gpu_unsupported"
    assert gpu_refusal(0, environ={}, gpus=[NEW, OLD]) is None


def test_gpu_refusal_passes_with_one_capable_card_and_no_choice():
    assert gpu_refusal(None, environ={}, gpus=[OLD, NEW]) is None


def test_gpu_refusal_small_memory_is_not_a_reason():
    assert gpu_refusal(None, environ={}, gpus=[GpuInfo(0, "RTX 2060", 6144, 7.5)]) is None


def test_gpu_refusal_boundary_is_volta():
    assert gpu_refusal(None, environ={}, gpus=[GpuInfo(0, "V100", 16384, 7.0)]) is None
    assert gpu_refusal(None, environ={}, gpus=[GpuInfo(0, "P100", 16384, 6.0)]) == "gpu_unsupported"


def test_gpu_refusal_never_refuses_unknown_capability():
    assert gpu_refusal(None, environ={}, gpus=[GpuInfo(0, "X", 8000, None)]) is None


def test_gpu_refusal_skip_comes_from_the_environment():
    assert gpu_refusal(None, environ={"HIVE_VOICE_SKIP_GPU_CHECK": "1"}, gpus=[]) is None


def test_parse_reads_compute_capability_and_names_with_commas():
    gpus = parse_nvidia_smi("0, NVIDIA RTX A2000, 12GB edition, 12282, 8.6\n1, Old Card, 4096\n")
    assert [(g.name, g.memory_mib, g.compute_capability) for g in gpus] == [
        ("NVIDIA RTX A2000,12GB edition", 12282, 8.6),
        ("Old Card", 4096, None),
    ]


def test_list_gpus_retries_without_compute_cap_on_an_old_driver():
    queries: list[str] = []

    def run(args, **_k):
        queries.append(args[1])
        if "compute_cap" in args[1]:
            return subprocess.CompletedProcess(args=args, returncode=2, stdout="", stderr="Field not found")
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=SMI_TWO_GPUS, stderr="")

    gpus = list_gpus(run=run)
    assert [g.compute_capability for g in gpus] == [None, None]
    assert len(queries) == 2


def test_list_gpus_falls_back_to_the_driver_folder_copy():
    seen: list[str] = []

    def run(args, **_k):
        seen.append(args[0])
        if args[0] == "nvidia-smi":
            raise FileNotFoundError(args[0])
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=SMI_TWO_GPUS, stderr="")

    assert [g.index for g in list_gpus(run=run)] == [0, 1]
    assert seen[0] == "nvidia-smi" and seen[-1] != "nvidia-smi"


@pytest.mark.parametrize("child", ["moshi_q8", "personaplex"])
def test_listen_gate_refuses_before_any_child_starts_when_no_gpu(monkeypatch, child):
    monkeypatch.delenv("HIVE_VOICE_SKIP_GPU_CHECK", raising=False)
    monkeypatch.setattr(vm, "_GPU_PASSED", set())
    monkeypatch.setattr("hive_planner.voice_gpu.list_gpus", lambda **_k: [])
    cfg = VoiceBotConfig(
        voice_layer="moshi", speech_child=child, moshi_autostart=True,
        moshi_q8_weights="w.safetensors", moshi_mimi_weights="m.safetensors",
        moshi_tokenizer="t.model", moshi_model_config="c.json",
        personaplex_src="s", personaplex_weights="w", personaplex_mimi="m", personaplex_tokenizer="t",
    )
    started: list[str] = []
    monkeypatch.setattr(vm, "ensure_loopback_encoder", lambda *a, **k: started.append("encoder"))
    monkeypatch.setattr(vm, "_probe_code", lambda _url: "moshi_unreachable")
    assert vm.moshi_listen_gate(cfg) == "gpu_none"
    assert started == []


def test_remote_speech_url_skips_the_gpu_check(monkeypatch):
    monkeypatch.delenv("HIVE_VOICE_SKIP_GPU_CHECK", raising=False)
    monkeypatch.setattr("hive_planner.voice_gpu.list_gpus", lambda **_k: [])
    cfg = VoiceBotConfig(moshi_url="ws://example.com:8998/api/chat")
    assert vm._gpu_gate(cfg) is None


def test_every_gpu_refusal_has_spoken_text():
    for code in ("gpu_none", "gpu_index_missing", "gpu_unsupported"):
        assert "ype the instruction" in vm.MOSHI_SPOKEN[code]


def test_prestart_notice_says_what_is_wrong_and_does_not_promise_a_retry(tmp_path):
    ctl = VoicePanelController(lambda: tmp_path)
    notices: list[str] = []
    ctl._add_notice = notices.append  # type: ignore[method-assign]
    ctl._listen_config = lambda: VoiceBotConfig(voice_layer="moshi", moshi_autostart=True)  # type: ignore[method-assign]
    thread = ctl.prestart_moshi(gate=lambda _cfg: "gpu_unsupported")
    assert thread is not None
    thread.join(5)
    assert len(notices) == 1
    assert "too old" in notices[0] and "gpu_unsupported" in notices[0]
    assert "try again" not in notices[0]


def test_a_card_that_passed_once_is_not_refused_when_nvidia_smi_later_fails(monkeypatch):
    monkeypatch.delenv("HIVE_VOICE_SKIP_GPU_CHECK", raising=False)
    monkeypatch.setattr(vm, "_GPU_PASSED", set())
    cfg = VoiceBotConfig()
    monkeypatch.setattr("hive_planner.voice_gpu.list_gpus", lambda **_k: [NEW])
    assert vm._gpu_gate(cfg) is None
    monkeypatch.setattr("hive_planner.voice_gpu.list_gpus", lambda **_k: [])  # smi timed out under load
    assert vm._gpu_gate(cfg) is None
    monkeypatch.setattr(vm, "_GPU_PASSED", set())
    assert vm._gpu_gate(cfg) == "gpu_none"


def test_plain_moshi_autostart_is_refused_without_a_gpu_before_the_bare_spawn(monkeypatch):
    monkeypatch.delenv("HIVE_VOICE_SKIP_GPU_CHECK", raising=False)
    monkeypatch.setattr(vm, "_GPU_PASSED", set())
    monkeypatch.setattr("hive_planner.voice_gpu.list_gpus", lambda **_k: [])
    monkeypatch.setattr(vm, "_probe_code", lambda _url: "moshi_unreachable")
    monkeypatch.setattr(vm, "moshi_http_up", lambda _url: False)
    cfg = VoiceBotConfig(voice_layer="moshi", speech_child="moshi_q8", moshi_autostart=True)
    assert vm.moshi_listen_gate(cfg) == "gpu_none"
