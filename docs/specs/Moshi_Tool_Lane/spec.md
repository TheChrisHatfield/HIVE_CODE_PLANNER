# Spec: Moshi_Tool_Lane

**Parent:** [Voice_Bot spec](../Voice_Bot/spec.md) (R18, R23, R36, R37)
**Status:** active lane (AGENTS.md slot added 2026-11-14). Proposals run through the broker after approval (ML-T4). Live G7 tool-call proof is still open (ML-T5).

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before implementation.

- **Delta micro:** [`Moshi_Tool_Lane.md`](../../delta/20_micro/Moshi_Tool_Lane.md)
- **Plan:** [`plan.md`](./plan.md)
- **Tasks:** [`tasks.md`](./tasks.md)

## Goal

Give Moshi a path to request HIVE tools, without changing the final-transcript path.

## Separation rule

- The final-transcript path (`transcribe` → `submit_coding_task`, gated by `stt_provider` and the R36 WER row) is unchanged.
- This lane reads only Moshi text frames (`0x02`). It never reads the user's final transcript and never submits a task directly.

## Requirements

- **ML1:** A Moshi tool request is one line `TOOL: <name> <json-object>` in Moshi text. Exactly one line per utterance; zero or several is refused. Moshi may stream that one line as several `0x02` text frames: the conversation joins the fragments (no added spaces), a new `TOOL:` marker restarts the join, and the line is offered to the broker only once its JSON object closes. Plain speech with no open `TOOL:` line is never offered. An unfinished line is dropped once it passes 4,352 characters.
- **ML2:** `<name>` must be one of the R18 `VOICE_CONTROLLER_TOOLS`. Any other name is refused as `unknown_tool`.
- **ML3:** Arguments are a JSON object of at most 4,000 characters (R21 instruction limit).
- **ML4:** Read-only tools (`task_status`, `task_diff`, `get_context_snapshot`) are proposals with `requires_approval: false`. All other tools require an R6 approval bound to the exact tool and arguments.
- **ML5:** A proposal is never executed by this lane. Execution is a later task that goes through the bridge and the R6 broker (R23 command separation).
- **ML6:** Moshi text is never spoken back as evidence (R36).
- **ML10 (M1, 2026-11-15):** The lane's **intent source** for real voice is the user's final STT transcript, mapped by the deterministic parser in Voice_Bot R38. Moshi `0x02` text remains a *model-text* channel. It may be parsed for a `TOOL:` proposal only as a fixture or legacy path, and it never proves user intent. The live proof (ML-T5) must state which channel it used.
- **ML11 (M1, 2026-11-15):** MCP tools are not a lane tool set. A proposal for `call_mcp_tool` (Voice_Bot R39) is allowed only when the server and tool are in `mcp_allowlist`, its arguments validate against the tool schema, and the R6 approval is bound to the exact arguments. Read-only status of an MCP call never skips approval.

## Execution (ML-T4)

- **ML7:** Read-only proposals run through the runner's `invoke_controller_tool` at once. Other proposals run only after an exact approval reply (label plus approve), within `approval_timeout_s`.
- **ML8:** HIVE binds `workspace`, `context_snapshot_id`, and the `submit_coding_task` `client_request_id`. Moshi args that set them are refused (`binding_not_allowed`).
- **ML9:** Args are checked against a per-tool allow-list and required-field list (`unknown_arg`, `missing_arg`, `bad_arg_type`). `agent` mode is refused (`agent_mode_refused`).

## User Scenarios & Testing

### User Story 1 — Read-only lookup by voice (Priority: P1)

As a developer, I can ask Moshi for a task's status and get the result with no approval step.

**Independent Test:** Offer `TOOL: task_status {"task_id": ...}` on a real runner; the result is returned and no approval is opened.

### User Story 2 — Approved write request (Priority: P1)

As a developer, I can ask Moshi to start or cancel coding work, and nothing runs until I approve that exact action.

**Independent Test:** Offer a submit proposal; no task exists; deny runs nothing; approve creates exactly one task.

## Assumptions

- The runner (`VoiceTaskRunner`) is the only execution path; the lane holds no provider handles.
- Approval replies arrive as typed `reply`, or as the user's speech after the final STT transcript (R38 of Voice_Bot). They do **not** arrive as Moshi `0x02` text: that channel is Moshi's own output (`code-improvements/moshi/moshi/moshi/server.py`). The pre-M1 code still calls `MoshiToolBroker.reply` from `0x02` until M3 moves the path to R38; that code path is not user-voice proof.
- The Moshi server is operator-run (R36 OD-1). Fixture tests use the in-process conversation, not a live server.

## Success Criteria

- **SC-ML1:** A read-only proposal executes with no approval (ML7; `test_read_only_proposal_runs_without_approval`).
- **SC-ML2:** A write proposal executes only after its exact approval (ML7; `test_write_proposal_waits_for_exact_approval_then_runs`).
- **SC-ML3:** Deny, timeout, and reprompt create no task (`test_deny_runs_nothing`, `test_timeout_records_timed_out_and_runs_nothing`).
- **SC-ML4:** Moshi cannot set binding fields or unknown args (ML8, ML9).
- **SC-ML5:** Moshi text never produces audio out or a task by itself (`test_moshi_text_frame_becomes_pending_proposal_and_no_audio`).
- **SC-ML6:** A `TOOL:` line split across `0x02` frames is offered once, whole, and executes once (ML1; `test_tool_line_split_across_text_frames_executes_once` in-process, `test_moshi_tool_line_split_across_frames_reaches_bridge_once` through `VoiceBridge.moshi_tool_line`).

## Out of scope (this lane)

- Live Moshi tool-call proof. G7 is still `blocked` until an operator runs the Moshi server.
- Changing the R36 WER gate or the final-transcript path.
