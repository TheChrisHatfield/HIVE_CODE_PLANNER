# Plan: Moshi_Tool_Lane

**Spec:** [spec.md](./spec.md)
**Tasks:** [tasks.md](./tasks.md)
**Delta:** [Moshi_Tool_Lane.md](../../delta/20_micro/Moshi_Tool_Lane.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before executing this plan.

## Approach

1. Parse Moshi text into a proposal (ML1–ML3). Pure function, no I/O: `src/hive_planner/voice_moshi_lane.py`.
2. Mark approval per tool (ML4). Done in the same parser.
3. Tests: `tests/test_voice_moshi_lane.py`, including a check that Moshi text frames never reach audio out or the task path.
4. Execution (ML-T4, done): `MoshiToolBroker` runs read-only proposals at once and holds others for one exact approval, then calls the runner's `invoke_controller_tool`. Moshi text hooks in through `MoshiConversation(tool_broker=...)`.
5. Live proof (ML-T5): blocked on an operator-run Moshi server (G7).
