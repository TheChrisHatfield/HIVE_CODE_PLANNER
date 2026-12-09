"""Planner GPU occupancy: speech vs encoder on two cards."""

from __future__ import annotations

import pytest

from hive_planner.gpu_router import CudaDevice, CudaInventory, NativeGpuRouter
from hive_planner.gpu_router.voice import occupy_voice_gpus, reset_voice_router, resolved_encoder_device
from hive_planner.voice_bot import VoiceBotConfig


@pytest.fixture(autouse=True)
def _reset_voice_hub():
    reset_voice_router()
    yield
    reset_voice_router()


def _inv(*indexes: int) -> CudaInventory:
    return CudaInventory(
        devices=[CudaDevice(index=i, name=f"gpu{i}", source="test") for i in indexes],
        probed=True,
        source="test",
    )


def test_native_default_sockets_are_planner_jobs():
    hub = NativeGpuRouter()
    assert set(hub.sockets()) >= {"speech", "encoder", "retrieval"}
    assert "diffcoder_s1" not in hub.sockets()


def test_two_cards_put_speech_on_zero_and_encoder_on_one():
    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0, 1))
    plan = occupy_voice_gpus(VoiceBotConfig(), backend=hub)
    assert plan.speech_gpu == 0
    assert plan.encoder_gpu == 1
    assert plan.encoder_status == "placed"


def test_speech_gpu_index_one_does_not_stack_encoder_on_the_same_card():
    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0, 1))
    plan = occupy_voice_gpus(VoiceBotConfig(gpu_index=1), backend=hub)
    assert plan.speech_gpu == 1
    assert plan.encoder_gpu is None
    assert plan.encoder_status == "deferred"
    assert resolved_encoder_device(VoiceBotConfig(gpu_index=1, encoder_cuda_device=1), plan) is None


def test_three_cards_encoder_takes_a_legal_card_when_speech_is_on_one():
    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0, 1, 2))
    plan = occupy_voice_gpus(VoiceBotConfig(gpu_index=1), backend=hub)
    assert plan.speech_gpu == 1
    assert plan.encoder_gpu == 2


def test_empty_probe_does_not_invent_gpu_zero_or_one(monkeypatch):
    from hive_planner import voice_gpu

    monkeypatch.setattr(voice_gpu, "list_gpus", lambda **_k: [])
    hub = NativeGpuRouter()
    assert hub.cuda_inventory().probed is False
    plan = occupy_voice_gpus(VoiceBotConfig(), backend=hub)
    assert hub.cuda_inventory().probed is True
    assert hub.gpu_ids() == set()
    assert plan.speech_gpu is None
    assert plan.encoder_gpu is None
    assert resolved_encoder_device(VoiceBotConfig(encoder_cuda_device=1), plan) is None


def test_settings_gpu_index_not_detected_is_refused_not_invented():
    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0, 1))
    plan = occupy_voice_gpus(VoiceBotConfig(gpu_index=3), backend=hub)
    assert plan.speech_status == "unknown_gpu"
    assert plan.speech_gpu is None
    assert plan.encoder_gpu is None
    assert hub.gpu_ids() == {0, 1}
    assert resolved_encoder_device(VoiceBotConfig(encoder_cuda_device=1), plan) is None


def test_one_detected_card_never_spawns_encoder_on_a_phantom_gpu_one():
    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0))
    plan = occupy_voice_gpus(VoiceBotConfig(encoder_cuda_device=1), backend=hub)
    assert plan.speech_gpu == 0
    assert plan.encoder_gpu is None
    assert resolved_encoder_device(VoiceBotConfig(encoder_cuda_device=1), plan) is None
    assert hub.gpu_ids() == {0}


def test_replanning_moves_speech_onto_the_card_encoder_had():
    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0, 1))
    first = occupy_voice_gpus(VoiceBotConfig(), backend=hub)
    assert (first.speech_gpu, first.encoder_gpu) == (0, 1)
    second = occupy_voice_gpus(VoiceBotConfig(gpu_index=1), backend=hub)
    assert second.speech_gpu == 1
    assert second.encoder_gpu is None
    assert "encoder" not in hub.snapshot_claims()


def test_repeated_planning_is_stable():
    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0, 1))
    first = occupy_voice_gpus(VoiceBotConfig(), backend=hub)
    second = occupy_voice_gpus(VoiceBotConfig(), backend=hub)
    assert (first.speech_gpu, first.encoder_gpu) == (second.speech_gpu, second.encoder_gpu) == (0, 1)


def test_inherited_cuda_visible_is_treated_as_the_speech_card():
    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0, 1))
    plan = occupy_voice_gpus(
        VoiceBotConfig(),
        backend=hub,
        environ={"CUDA_VISIBLE_DEVICES": "1", "PATH": "x"},
    )
    assert plan.speech_gpu == 1
    assert plan.encoder_gpu is None
    assert resolved_encoder_device(VoiceBotConfig(encoder_cuda_device=1), plan) is None


def test_encoder_is_not_placed_on_gpu_zero_when_gpu_one_is_busy():
    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0, 1))
    hub.claim("retrieval", "gpu:1", busy=True)
    plan = occupy_voice_gpus(VoiceBotConfig(), backend=hub)
    assert plan.speech_gpu == 0
    assert plan.encoder_gpu is None
    assert plan.encoder_status == "deferred"
    assert resolved_encoder_device(VoiceBotConfig(encoder_cuda_device=1), plan) is None
    rec = hub.snapshot_claims().get("encoder")
    assert rec is None or rec.device != "gpu:0"


def test_live_encoder_is_stopped_when_speech_needs_its_only_legal_card(monkeypatch):
    from hive_planner import voice_moshi_server as vms

    class FakeEnc:
        running = True
        stopped = 0

        def stop(self) -> None:
            self.stopped += 1
            self.running = False

    fake = FakeEnc()
    monkeypatch.setattr(vms, "ENCODER", fake)
    monkeypatch.setattr(vms, "reference_encoder_reachable", lambda env: True)
    cfg = VoiceBotConfig(gpu_index=1, encoder_autostart=True)
    env = {"REFERENCE_ENCODER_URL": "http://127.0.0.1:8011"}
    assert vms.ensure_loopback_encoder(cfg, env) == "encoder_gpu_forbidden"
    assert fake.stopped == 1


def test_invalid_gpu_index_does_not_kill_an_encoder_that_is_already_up(monkeypatch):
    from hive_planner import voice_moshi_server as vms

    class FakeEnc:
        running = True
        stopped = 0

        def stop(self) -> None:
            self.stopped += 1

    fake = FakeEnc()
    monkeypatch.setattr(vms, "ENCODER", fake)
    monkeypatch.setattr(vms, "reference_encoder_reachable", lambda env: True)
    cfg = VoiceBotConfig(gpu_index=2, encoder_autostart=True)
    env = {"REFERENCE_ENCODER_URL": "http://127.0.0.1:8011"}
    assert vms.ensure_loopback_encoder(cfg, env) is None
    assert fake.stopped == 0


def test_spawn_helper_uses_speech_env_not_stripped_encoder_env(monkeypatch):
    from hive_planner import voice_moshi_server as vms

    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0, 1))
    monkeypatch.setattr(
        vms,
        "occupy_voice_gpus",
        lambda cfg, environ=None: occupy_voice_gpus(cfg, backend=hub, environ=environ),
    )
    cfg = VoiceBotConfig(encoder_cuda_device=1)
    assert vms.encoder_cuda_device_for_spawn(cfg, {"CUDA_VISIBLE_DEVICES": "1"}) is None
    assert vms.encoder_cuda_device_for_spawn(cfg, {"PATH": "x"}) == 1


def test_spawn_helper_refuses_encoder_when_it_would_stack(monkeypatch):
    from hive_planner import voice_moshi_server as vms

    hub = NativeGpuRouter()
    hub.set_cuda_inventory(_inv(0, 1))
    monkeypatch.setattr(
        vms,
        "occupy_voice_gpus",
        lambda cfg, environ=None: occupy_voice_gpus(cfg, backend=hub, environ=environ),
    )
    cfg = VoiceBotConfig(gpu_index=1, encoder_cuda_device=1)
    assert vms.encoder_cuda_device_for_spawn(cfg) is None
