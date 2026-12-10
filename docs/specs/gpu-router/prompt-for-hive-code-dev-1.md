# Paste-ready prompt: dual development for HIVE_CODE_DEV_1 GPU router

Paste everything below the line into a Cursor chat opened on `E:\DRIVE_DOWNLOADS\HIVE_CODE_DEV_1`.

---

Goal: make `src/hive_code_dev_1/dllm/gpu_lane_router.py` cross-compatible with the planner GPU router contract, so the planner's `GpuRouterSwitch` can use either router and hot-swap between them. This is dual development: keep dev1 as the richer backend, and keep the contract shape stable.

Read first, in this order:
1. `AGENTS.md` (HIVE_FACE boundary: do not touch HIVE_FACE files or Blender saves).
2. `docs/specs/dllm-coding/` spec, plan, tasks (the active feature for this router).
3. The planner contract: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER\docs\specs\gpu-router\spec.md` and `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER\src\hive_planner\gpu_router\contracts.py`.

Contract to satisfy (`CONTRACT_VERSION = 1`). `GpuRouter` (the hub) must expose all of these with the same names and semantics:
`register_socket`, `sockets`, `claim`, `release`, `snapshot_claims`, `busy_gpus`, `gpu_ids`, `set_cuda_inventory`, `cuda_inventory`, `note_gpu`, `place`, `route` (on `GpuLaneRouter`, and also on the hub as a thin delegate so the planner adapter can call one object), `ingest_load_balancer`, `lb_snapshot`, plus a `backend_name = "dev1"` attribute.

Do these in order, one micro task at a time:
1. Confirm `lb_snapshot()` on `GpuRouter` exists with no required arguments and returns a copy of the load-balancer snapshot. It already exists in dev1; change nothing unless the signature differs.
2. Add `backend_name = "dev1"` as a class attribute on `GpuRouter`.
3. Add a `route(...)` delegate on `GpuRouter` that builds `GpuLaneRouter(hub=self).route(...)`, so the planner adapter needs one object.
4. Confirm `place`, `claim`, `release`, `busy_gpus`, `gpu_ids`, `note_gpu`, `set_cuda_inventory`, `cuda_inventory`, `register_socket`, `sockets`, `snapshot_claims`, `ingest_load_balancer` signatures match the contract. Do not change behavior; only names and signatures.
5. Add a contract test in dev1 (`tests/test_gpu_router_contract.py`): assert every contract member exists and is callable on `GpuRouter`, and that `backend_name == "dev1"`.
6. Add a parity scenario file in dev1 that mirrors the planner scenarios in `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER\tests\test_gpu_router_switch.py`. Cover: place prefers idle GPU, CPU overflow, deferred when GPU-only and full, steer off busy GPU, steer to stable when GPU1 claimed, split when both idle with PL, split sequential without PL, same mode, all-busy share, LB attach and claim, LB least-loaded place, removed member releases, unhealthy member does not claim, status-only payload keeps members, invalid JSON keeps members, note_gpu beyond two.

Constraints:
- Do not change routing decisions to make a test pass. If a planner scenario disagrees with dev1 behavior, record the disagreement in `docs/specs/dllm-coding/` as an open question and stop for review.
- Keep dev1's Thompson bandits, nvidia-smi probe, and governor. These are dev1-only and documented as known divergences in the planner spec.
- Do not edit the planner repo. Report planner-side issues in your reply.
- Do not promote memory into `AGENTS.md` without running Continual Learning per the repo rules.

Validation evidence required before you say done:
- `py -3.11 -m pytest tests/test_gpu_router_contract.py tests/test_dllm_gpu_lane_router.py -q` passes.
- The new parity scenario file passes.
- Paste the pytest summary line into your reply.
- For each changed contract signature, list the downstream callers you checked (grep the repo for call sites).

Reply format: a short summary, changed files, pytest output, and any open questions for the planner side.
