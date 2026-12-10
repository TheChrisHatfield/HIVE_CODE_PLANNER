<!--
meta:hook_id: voice.moshi
meta:status: active
-->

# Feature Micro Brief: Moshi_Tool_Lane

**Hook:** `voice.moshi`, `agent.handoff`, `security.boundaries`, `agent.permissions`, `change.validation`  
**Parent feature:** [Voice_Bot](../../specs/Voice_Bot/spec.md) (R18, R23, R36, R37)

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before using this feature brief.

- **Spec:** [`docs/specs/Moshi_Tool_Lane/spec.md`](../../specs/Moshi_Tool_Lane/spec.md)
- **Plan:** [`docs/specs/Moshi_Tool_Lane/plan.md`](../../specs/Moshi_Tool_Lane/plan.md)
- **Tasks:** [`docs/specs/Moshi_Tool_Lane/tasks.md`](../../specs/Moshi_Tool_Lane/tasks.md)

## Scope

Moshi text frames (`0x02`) that contain one `TOOL: <name> {json}` line become proposals. Read-only
tools run at once. Every other tool waits for one exact spoken or typed approval (R6), then runs
through the runner's `invoke_controller_tool`. Moshi never sets the workspace, snapshot, or
dedupe key (R23). The final-transcript path is unchanged.

## Code map

| Piece | File |
|---|---|
| Parser, argument validation, approval broker | `src/hive_planner/voice_moshi_lane.py` |
| Text-frame hook (`tool_broker`, no audio out) | `src/hive_planner/voice_moshi.py` (`MoshiConversation`) |
| Unit and integration tests | `tests/test_voice_moshi_lane.py`, `tests/test_voice_moshi_lane_exec.py` |

## Edge rules

- One pending approval at a time (R27). A second proposal while one waits is refused.
- Reply must contain the exact action label and one of approve or deny. Negations re-prompt (R6).
- Timeout (`approval_timeout_s`) records `timed_out` and runs nothing.
- `agent` mode is refused in the lane before any approval (R6, G6).
- Session close drops any pending approval (R25).

## Open

- ML-T5: live G7 tool-call evidence needs an operator-run Moshi server (R37).
- Spoken approval replies depend on a verified speech-to-text path (R10, G3). Until then the reply is typed.
