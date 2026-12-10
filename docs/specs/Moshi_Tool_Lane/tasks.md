# Tasks: Moshi_Tool_Lane

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before executing these tasks. Spec: [spec.md](./spec.md). Plan: [plan.md](./plan.md).

- [x] ML-T1 Parser: `parse_tool_proposal` with R18 allow-list, size limit, JSON-object check (ML1–ML3).
- [x] ML-T2 Approval flag per tool (ML4).
- [x] ML-T3 Tests in `tests/test_voice_moshi_lane.py` (parse, refusals, separation).
- [x] ML-T4 Execute approved proposals through the runner and R6 broker (ML5). `MoshiToolBroker` in `voice_moshi_lane.py`; Moshi text hook in `voice_moshi.py`. Tests: `tests/test_voice_moshi_lane_exec.py` (12, real ACP child).
  - Note (ML1, no new task id): `0x02` fragments of one `TOOL:` line are joined in `MoshiConversation` before `offer`. Test: `test_moshi_tool_line_split_across_frames_reaches_bridge_once` (SC-ML6).
- [ ] ML-T5 Live Moshi tool-call evidence row. Blocked on an operator-run Moshi server (G7).

## Validation log

- 2026-11-14: `py -3.11 -m pytest tests -q -k "voice or moshi"` → 686 passed, 2 skipped (includes the 12 ML-T4 tests).

## Integration wiring audit

- [x] Chain traced: Moshi text frame → `MoshiConversation.handle_frame` → `MoshiToolBroker.offer` → `parse_tool_proposal`/`validate_args` → approval (`reply`) → `VoiceTaskRunner.invoke_controller_tool` → task state. Each link is called in `test_voice_moshi_lane_exec.py`.
- [x] Gaps found: live G7 still open (ML-T5). Conversation `0x02` text now calls `MoshiToolBroker.reply` when a lane approval is pending (Voice_Bot R36 call-mode exception).
- [x] Success reporting: `approved` is returned only with an `execution` row; a refused execution keeps its refusal reason.
- [ ] Live G7 proof (ML-T5) not run.
