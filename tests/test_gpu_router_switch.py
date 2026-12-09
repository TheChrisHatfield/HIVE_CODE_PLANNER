"""Planner GPU router: shared scenario suite (native + dev1 when loadable) and switch behavior."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from hive_planner.gpu_router import (
    CudaDevice,
    CudaInventory,
    GpuRouterSwitch,
    GpuSocket,
    NativeGpuRouter,
    check_backend,
    export_state,
    import_state,
    parity_mismatches,
    reset_gpu_router,
)
from hive_planner.gpu_router.dev1_adapter import ENV_DEV1_SRC, Dev1GpuRouterAdapter, load_dev1_module

_DEV1_SIBLING = Path(r"E:\DRIVE_DOWNLOADS\HIVE_CODE_DEV_1\src")
if not os.environ.get(ENV_DEV1_SRC) and _DEV1_SIBLING.is_dir():
    os.environ[ENV_DEV1_SRC] = str(_DEV1_SIBLING)

try:
    load_dev1_module()
    DEV1_AVAILABLE = True
except Exception:  # noqa: BLE001
    DEV1_AVAILABLE = False

_CLEAR_ENV = (
    "HIVE_MOSHI_LANE_BUSY",
    "HIVE_MOSHI_LANE_GPU",
    "HIVE_MOSHI_CUDA_VISIBLE",
    "HIVE_GPU_SOCKETS",
    "HIVE_GPU_LB_URL",
    "HIVE_GPU_LB_FILE",
    "HIVE_GPU_LB_JSON",
    "HIVE_GPU_INDICES",
    "HIVE_GPU_COUNT",
    "HIVE_CUDA_INVENTORY",
)


def _two_gpu_inventory() -> CudaInventory:
    return CudaInventory(
        devices=[
            CudaDevice(index=0, name="test-gpu0", source="test"),
            CudaDevice(index=1, name="test-gpu1", source="test"),
        ],
        probed=True,
        source="test",
    )


def _native() -> NativeGpuRouter:
    return NativeGpuRouter()


def _dev1() -> Dev1GpuRouterAdapter:
    return Dev1GpuRouterAdapter()


_FACTORIES = [pytest.param(_native, id="native")]
if DEV1_AVAILABLE:
    _FACTORIES.append(pytest.param(_dev1, id="dev1"))


@pytest.fixture(params=_FACTORIES)
def router(request, monkeypatch):
    for name in _CLEAR_ENV:
        monkeypatch.delenv(name, raising=False)
    # split (not adaptive): dev1 adaptive draws split-vs-share from a Thompson sampler,
    # which would make the two-idle-GPU assertions non-deterministic.
    monkeypatch.setenv("HIVE_GPU_LANE_MODE", "split")
    backend = request.param()
    backend.set_cuda_inventory(_two_gpu_inventory())
    return backend


# ---------------------------------------------------------------------------
# Shared suite: every backend must produce these outcomes.
# ---------------------------------------------------------------------------


def test_contract_surface(router):
    check_backend(router)
    assert router.backend_name in {"native", "dev1"}


def test_place_prefers_requested_idle_gpu(router):
    asg = router.place("diffcoder_s1", prefer_gpu=1)
    assert asg.status == "placed"
    assert asg.device == "gpu:1"


def test_cpu_overflow_when_gpus_busy(router):
    router.claim("moshi", "gpu:0", busy=True)
    router.claim("ctm", "gpu:1", busy=True)
    router.register_socket(GpuSocket("plugin_nn", kind="gpu", exclusive=True, cpu_ok=True))
    asg = router.place("plugin_nn")
    assert asg.device == "cpu"
    assert asg.status == "cpu"


def test_deferred_when_gpu_only_and_full(router):
    router.claim("moshi", "gpu:0", busy=True)
    router.claim("ctm", "gpu:1", busy=True)
    asg = router.place("diffcoder_s1")
    assert asg.status == "deferred"
    assert asg.device is None


def test_auto_registered_socket_does_not_overflow_to_cpu(router):
    router.claim("diffcoder_s1", "gpu:0", busy=True)
    router.claim("diffcoder_s2", "gpu:1", busy=True)
    asg = router.place("unknown_plugin")
    assert asg.status == "deferred"
    assert router.sockets()["unknown_plugin"].cpu_ok is False


def test_steer_off_busy_moshi_lane(router):
    router.claim("moshi", "gpu:0", busy=True)
    plan = router.route(
        parallel_wanted=True,
        pl_verified=True,
        has_second_daemon=True,
        fast_health=lambda: {"gpu": 1, "busy": False},
        stable_health=lambda: {"gpu": 0, "busy": False},
    )
    assert plan.placement == "steer"
    assert plan.s1_gpu == 1
    assert plan.s2_gpu == 1
    assert plan.use_alt_daemon is False
    assert plan.coincident_generate is False


def test_steer_to_stable_daemon_when_gpu1_claimed(router):
    router.claim("ctm", "gpu:1", busy=True)
    plan = router.route(
        parallel_wanted=True,
        pl_verified=True,
        has_second_daemon=True,
        fast_health=lambda: {"gpu": 1, "busy": False},
        stable_health=lambda: {"gpu": 0, "busy": False},
    )
    assert plan.placement == "steer"
    assert plan.s1_gpu == 0
    assert plan.use_alt_daemon is True


def test_split_when_both_idle_and_pl_verified(router):
    plan = router.route(
        parallel_wanted=True,
        pl_verified=True,
        has_second_daemon=True,
        fast_health=lambda: {"gpu": 1, "busy": False},
        stable_health=lambda: {"gpu": 0, "busy": False},
    )
    assert plan.placement == "split"
    assert plan.share_resident is False
    assert plan.coincident_generate is True
    assert {plan.s1_gpu, plan.s2_gpu} == {0, 1}


def test_split_sequential_without_pl(router):
    plan = router.route(
        parallel_wanted=True,
        pl_verified=False,
        has_second_daemon=True,
        fast_health=lambda: {"gpu": 1, "busy": False},
        stable_health=lambda: {"gpu": 0, "busy": False},
    )
    assert plan.placement == "split"
    assert plan.coincident_generate is False


def test_same_mode_shares_one_gpu(router, monkeypatch):
    monkeypatch.setenv("HIVE_GPU_LANE_MODE", "same")
    plan = router.route(
        parallel_wanted=True,
        pl_verified=True,
        has_second_daemon=True,
        fast_health=lambda: {"gpu": 1, "busy": False},
        stable_health=lambda: {"gpu": 0, "busy": False},
    )
    assert plan.placement == "same"
    assert plan.share_resident is True
    assert plan.coincident_generate is False
    assert plan.s1_gpu == plan.s2_gpu


def test_all_busy_shares_fast_home_not_hardcoded(router):
    router.claim("moshi", "gpu:0", busy=True)
    router.claim("ctm", "gpu:1", busy=True)
    plan = router.route(
        parallel_wanted=True,
        pl_verified=True,
        has_second_daemon=True,
        fast_health=lambda: {"gpu": 0, "busy": False},
        stable_health=lambda: {"gpu": 1, "busy": False},
    )
    assert plan.placement == "same"
    assert plan.s1_gpu == 0
    assert plan.share_resident is True


def test_lb_members_attach_and_claim_gpu(router):
    router.ingest_load_balancer(
        {
            "elements": [
                {"socket_id": "diffcoder_s1", "url": "http://127.0.0.1:8766", "gpu": 1, "busy": True},
                {"id": "vision_net", "url": "http://127.0.0.1:9100", "gpu": 0, "busy": True, "queue_depth": 3},
            ]
        }
    )
    assert 1 in router.busy_gpus()
    assert 0 in router.busy_gpus()
    assert router.snapshot_claims()["vision_net"].device == "gpu:0"
    assert router.sockets()["diffcoder_s1"].url == "http://127.0.0.1:8766"
    if router.backend_name == "dev1":
        assert "diffcoder_s1" not in router.snapshot_claims()


def test_lb_place_picks_least_loaded_idle_gpu(router):
    router.ingest_load_balancer(
        {
            "backends": [
                {"id": "pool_a", "gpu": 0, "healthy": True, "queue_depth": 8, "weight": 1},
                {"id": "pool_b", "gpu": 1, "healthy": True, "queue_depth": 1, "weight": 1},
            ]
        }
    )
    asg = router.place("plugin_nn")
    assert asg.device == "gpu:1"
    assert asg.status == "placed"


def test_removed_lb_member_releases_claim(router):
    router.ingest_load_balancer({"members": [{"id": "vision_net", "gpu": 0, "busy": True}]})
    assert 0 in router.busy_gpus()
    router.ingest_load_balancer({"members": []})
    assert 0 not in router.busy_gpus()
    assert "vision_net" not in router.snapshot_claims()


def test_unhealthy_lb_member_does_not_claim_gpu(router):
    router.ingest_load_balancer({"members": [{"id": "sick_net", "gpu": 0, "busy": True, "healthy": False}]})
    assert 0 not in router.busy_gpus()
    assert "sick_net" not in router.snapshot_claims()


def test_status_only_payload_keeps_members(router):
    router.ingest_load_balancer({"members": [{"id": "kept_net", "gpu": 1, "busy": True}]})
    snap = router.ingest_load_balancer({"status": "ok"})
    assert any(m.socket_id == "kept_net" for m in snap.members)
    assert 1 in router.busy_gpus()
    assert snap.ok is False
    assert "no member list" in snap.notes


def test_invalid_json_payload_keeps_members(router):
    router.ingest_load_balancer({"members": [{"id": "kept_net", "gpu": 1, "busy": True}]})
    snap = router.ingest_load_balancer("{not-json")
    assert any(m.socket_id == "kept_net" for m in snap.members)
    assert 1 in router.busy_gpus()
    assert snap.ok is False


def test_unparsed_member_rows_do_not_wipe_members(router):
    router.ingest_load_balancer({"members": [{"id": "kept_net", "gpu": 1, "busy": True}]})
    snap = router.ingest_load_balancer({"members": [{"status": "up", "gpu": 1}]})
    assert any(m.socket_id == "kept_net" for m in snap.members)
    assert 1 in router.busy_gpus()
    assert snap.ok is False
    assert "member rows did not parse" in snap.notes


def test_note_gpu_extends_inventory_beyond_two(router):
    router.note_gpu(2, name="extra")
    assert 2 in router.gpu_ids()
    router.claim("plugin", "gpu:2", busy=True)
    assert 2 in router.busy_gpus()


def test_route_health_does_not_release_diffcoder_claims(router):
    router.claim("diffcoder_s1", "gpu:1", busy=True)
    router.claim("diffcoder_s2", "gpu:0", busy=True)
    router.route(
        parallel_wanted=True,
        pl_verified=True,
        has_second_daemon=True,
        fast_health=lambda: {"gpu": 1, "busy": False},
        stable_health=lambda: {"gpu": 0, "busy": False},
    )
    claims = router.snapshot_claims()
    assert claims["diffcoder_s1"].device == "gpu:1"
    assert claims["diffcoder_s2"].device == "gpu:0"


def test_state_round_trip_preserves_occupancy(router):
    router.claim("moshi", "gpu:0", busy=True)
    router.ingest_load_balancer({"members": [{"id": "vision_net", "gpu": 1, "busy": True}]})
    state = export_state(router)
    fresh = NativeGpuRouter()
    import_state(fresh, state)
    assert parity_mismatches(router, fresh) == []


# ---------------------------------------------------------------------------
# Switch behavior (independent of which backends are installed).
# ---------------------------------------------------------------------------


def _unavailable_dev1():
    raise ImportError("dev1 not installed (test)")


@pytest.fixture
def clean_env(monkeypatch):
    for name in _CLEAR_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HIVE_GPU_LANE_MODE", "adaptive")
    monkeypatch.delenv("HIVE_GPU_ROUTER_BACKEND", raising=False)


def test_native_is_forced_when_requested(clean_env):
    sw = GpuRouterSwitch("native")
    assert sw.backend_name == "native"
    assert sw.status().fallback_reason == ""


def test_auto_falls_back_to_native_when_dev1_missing(clean_env):
    sw = GpuRouterSwitch("auto", dev1_loader=_unavailable_dev1)
    assert sw.backend_name == "native"
    assert "dev1 unavailable" in sw.status().fallback_reason


def test_explicit_dev1_raises_when_missing(clean_env):
    with pytest.raises(RuntimeError, match="dev1 GPU router unavailable"):
        GpuRouterSwitch("dev1", dev1_loader=_unavailable_dev1)


def test_unknown_backend_name_rejected(clean_env):
    with pytest.raises(ValueError, match="unknown GPU router backend"):
        GpuRouterSwitch("quantum")


def test_env_selects_backend(clean_env, monkeypatch):
    monkeypatch.setenv("HIVE_GPU_ROUTER_BACKEND", "native")
    sw = reset_gpu_router()
    assert sw.backend_name == "native"


def test_switch_delegates_contract_methods(clean_env):
    sw = GpuRouterSwitch("native")
    sw.claim("moshi", "gpu:0")
    assert 0 in sw.busy_gpus()


def test_hot_swap_preserves_state_between_instances(clean_env):
    sw = GpuRouterSwitch("native")
    sw.set_cuda_inventory(_two_gpu_inventory())
    sw.claim("moshi", "gpu:0")
    sw.ingest_load_balancer({"members": [{"id": "vision_net", "gpu": 1, "busy": True}]})
    before = NativeGpuRouter()
    import_state(before, export_state(sw))

    status = sw.switch_to(NativeGpuRouter())
    assert status.requested == "instance"
    assert status.active == "native"
    assert status.fallback_reason == ""
    assert parity_mismatches(before, sw) == []
    assert sw.busy_gpus() == {0, 1}


def test_swap_to_dev1_keeps_parity_when_available(clean_env):
    if not DEV1_AVAILABLE:
        pytest.skip("HIVE_CODE_DEV_1 router not importable")
    sw = GpuRouterSwitch("native")
    sw.set_cuda_inventory(_two_gpu_inventory())
    sw.claim("moshi", "gpu:0")
    sw.ingest_load_balancer({"members": [{"id": "vision_net", "gpu": 1, "busy": True}]})
    status = sw.switch_to("dev1")
    assert status.active == "dev1"
    assert sw.backend_name == "dev1"
    assert status.fallback_reason == ""
    plan = sw.route(
        parallel_wanted=True,
        pl_verified=True,
        has_second_daemon=True,
        fast_health=lambda: {"gpu": 0, "busy": False},
        stable_health=lambda: {"gpu": 1, "busy": False},
    )
    assert plan.placement == "same"


def test_rollback_keeps_old_backend_when_import_fails(clean_env):
    class FailingNative(NativeGpuRouter):
        backend_name = "failing"

        def set_cuda_inventory(self, inventory):  # import_state always replays inventory
            raise RuntimeError("boom")

    sw = GpuRouterSwitch("native")
    sw.set_cuda_inventory(_two_gpu_inventory())
    sw.claim("moshi", "gpu:0")
    status = sw.switch_to(FailingNative())
    assert status.fallback_reason.startswith("rollback:")
    assert sw.backend_name == "native"
    assert 0 in sw.busy_gpus()


def test_rollback_on_parity_mismatch(clean_env):
    class DriftingNative(NativeGpuRouter):
        backend_name = "drift"

        def claim(self, socket_id, device, *, busy=True, exclusive=None):
            return super().claim(socket_id, "gpu:1", busy=busy, exclusive=exclusive)

    sw = GpuRouterSwitch("native")
    sw.set_cuda_inventory(_two_gpu_inventory())
    sw.claim("moshi", "gpu:0")
    status = sw.switch_to(DriftingNative())
    assert status.fallback_reason.startswith("rollback:")
    assert sw.backend_name == "native"


def test_switch_refuses_non_contract_backend(clean_env):
    class Partial:
        backend_name = "partial"

        def busy_gpus(self):
            return set()

    sw = GpuRouterSwitch("native")
    status = sw.switch_to(Partial())
    assert "switch refused" in status.fallback_reason
    assert sw.backend_name == "native"


def test_check_backend_lists_missing_members():
    class Partial:
        backend_name = "partial"

    with pytest.raises(TypeError, match="missing contract members"):
        check_backend(Partial())


def test_socket_model_is_shared_across_backends(clean_env):
    sw = GpuRouterSwitch("native")
    assert {s.socket_id for s in sw.sockets().values()} >= {"speech", "encoder", "retrieval"}
