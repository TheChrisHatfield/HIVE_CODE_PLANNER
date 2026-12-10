# Micro delta: gpu-router

**Spec:** `docs/specs/gpu-router/spec.md`
**Prompt for the other repo:** `docs/specs/gpu-router/prompt-for-hive-code-dev-1.md`

## Scope

Planner-side GPU router with a shared contract, a native backend, an adapter for the
`HIVE_CODE_DEV_1` router, and a core switch with hot swap and rollback.

## Files

| Path | Role |
|---|---|
| `src/hive_planner/gpu_router/contracts.py` | Contract members, dataclasses, state export/import, parity check |
| `src/hive_planner/gpu_router/native.py` | Native backend |
| `src/hive_planner/gpu_router/dev1_adapter.py` | Adapter over `hive_code_dev_1.dllm.gpu_lane_router` |
| `src/hive_planner/gpu_router/switch.py` | `GpuRouterSwitch`, `get_gpu_router()`, `switch_to` |
| `tests/test_gpu_router_switch.py` | Shared scenario suite (native + dev1) and switch behavior |

## Interfaces

- Env: `HIVE_GPU_ROUTER_BACKEND` = `auto` | `native` | `dev1`; `HIVE_GPU_ROUTER_DEV1_SRC` = optional dev1 `src` path.
- Entry: `hive_planner.gpu_router.get_gpu_router()` returns a delegating switch.
- Downstream impact: none in this repo yet. The DiffCoder cascade in `HIVE_CODE_DEV_1` is the consumer and is not changed by this delta.

## Validation

- `py -3.11 -m pytest tests/test_gpu_router_switch.py tests/test_gpu_router_voice_plan.py`.
- Native sockets are speech/encoder/retrieval. `occupy_voice_gpus` splits two cards; encoder spawn uses that plan.
