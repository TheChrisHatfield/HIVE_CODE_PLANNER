# GPU Router — Cross-Compatible Core Switch (spec)

**Feature:** `gpu-router`
**Status:** v1 contract + native backend + dev1 adapter + core switch (this repo).
**Counterpart:** `HIVE_CODE_DEV_1` `src/hive_code_dev_1/dllm/gpu_lane_router.py` (dev1 router).

## Problem

Two GPU routers exist in different development states. One lives in `HIVE_CODE_DEV_1`
(`dllm/gpu_lane_router.py`, with Thompson lane/topology bandits, nvidia-smi probing, a
host power governor, and load-balancer ingest). The other is this repo's planner-owned
router. Shipping one monolithic router means picking a winner. We want both to plug into
one switch so whichever is finished (or healthier) can serve traffic.

## Requirements

1. **Shared contract.** Both backends expose `REQUIRED_METHODS` (see
   `src/hive_planner/gpu_router/contracts.py`) and a `backend_name`.
2. **Core switch.** `GpuRouterSwitch` delegates every contract method to the active
   backend. Callers use it like a single router.
3. **Backend selection.** `HIVE_GPU_ROUTER_BACKEND`:
   - `auto` (default): dev1 if it loads, otherwise native. The fallback reason is recorded.
   - `dev1`: dev1 required. Raises `RuntimeError` if it does not load.
   - `native`: planner router only.
4. **Hot swap with state migration.** `switch_to(name_or_instance)` exports occupancy
   state (sockets, claims, inventory, load-balancer members), imports it into the target,
   and checks parity (`gpu_ids`, `busy_gpus`, claims). Socket registries may differ
   (native speech/encoder vs DEV1 DiffCoder). It swaps only when occupancy matches.
   Otherwise it keeps the old backend and records `rollback:`.
5. **Refuse non-contract backends.** A candidate missing contract members is refused
   with `switch refused:` and the active backend is unchanged.
6. **Scenario parity.** One scenario suite (`tests/test_gpu_router_switch.py`) runs against
   every installed backend. The same placement and lane outcomes are required.

## Contract (v1)

| Area | Members |
|---|---|
| Sockets | `register_socket`, `sockets` |
| Occupancy | `claim`, `release`, `snapshot_claims`, `busy_gpus`, `gpu_ids`, `note_gpu` |
| Inventory | `set_cuda_inventory`, `cuda_inventory` |
| Placement | `place` → `GpuAssignment` |
| Lanes | `route` → `GpuLanePlan` (same / split / steer) |
| Load balancer | `ingest_load_balancer`, `lb_snapshot` |
| Identity | `backend_name` |

`CONTRACT_VERSION = 1`. Export and import state carry this version and refuse a mismatch.

## Known divergences (parity gaps, by design in v1)

| Topic | dev1 | native |
|---|---|---|
| GPU detection | nvidia-smi probe, cached | injected inventory or `HIVE_GPU_INDICES` |
| Topology choice (adaptive, 2 idle GPUs) | Thompson split vs share | always split |
| Lane pick tie-break | Thompson | lowest index (`picker` is injectable) |
| Monitor tick | env LB pull, host governor (`HIVE_GPU_GOVERNOR=1`) | none |
| Observation ingest, env socket discovery, Moshi env occupancy | yes | not in v1 |

The adapter passes `skip_monitor_tick=True` to dev1. Load-balancer members reach dev1
only through `ingest_load_balancer` (or state import), so switching does not trigger
dev1's env-driven side effects.

## Parity check caveat

`parity_mismatches` calls `gpu_ids()`. On a dev1 backend whose inventory is unprobed,
that call runs the nvidia-smi probe on the real machine. A state exported from a native
router with no inventory can therefore show different GPU ids after a swap to dev1, and
the swap rolls back. This is intended: it refuses a swap that would change placement.
Inject an inventory before switching if you want the swap to succeed.

## Acceptance

- `py -3.11 -m pytest tests/test_gpu_router_switch.py` passes. On this machine the suite runs
  against both `native` and `dev1` (55 tests).
- `py -3.11 -c "from hive_planner.gpu_router import get_gpu_router; print(get_gpu_router().backend_name)"`
  reports `dev1` when dev1 is importable and `native` otherwise.
- Switch-level tests cover: forced native, auto fallback, explicit dev1 failure, env
  selection, hot swap, rollback on import failure, rollback on parity mismatch, refused
  non-contract backend.

## Planner jobs (native)

Native default sockets are **speech**, **encoder**, and **retrieval** (not DiffCoder Path A).
`occupy_voice_gpus` claims speech first (Settings `gpu_index` when set), then encoder on a
different GPU with index ≥ 1. Encoder spawn (`encoder_cuda_device_for_spawn`) uses that plan.
If the only leftover GPU is 0, encoder is deferred instead of stacking on the speech card.
A probe that finds no devices is recorded as empty (not GPU 0). Encoder is not started on a
card nvidia-smi did not list, on GPU 0, or on a busy card. `resolved_encoder_device` does not
fall back to config `encoder_cuda_device` when occupancy deferred. `occupy_voice_gpus` releases
prior speech/encoder claims first so a later Settings pin can take the card the encoder had.

`route()` remains on the contract for DEV1 DiffCoder lane plans. It is not how Hive voice
picks cards.

## Out of scope (v1)

- Porting the dev1 Thompson bandits or the power governor into native.
- Cross-process state sharing. The switch swaps within one process.
- Pinning `moshi_child_env` through occupancy: Settings `gpu_index` still wins for CUDA_VISIBLE_DEVICES.

## Dual development

The other repo's side of the contract is in
`docs/specs/gpu-router/prompt-for-hive-code-dev-1.md`. Keep both repos on the same
`CONTRACT_VERSION` and the same scenario suite.
