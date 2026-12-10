# Cursor paste — Moshi tool-lane fragment buffer (after ML-T4 bridge wiring)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot wiring follow-up: Moshi TOOL: fragment buffer (open item 1 after ML-T4 bridge wiring). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lane: Voice_Bot (+ Moshi_Tool_Lane). One micro-task.

Read first (order):
1. docs/specs/Moshi_Tool_Lane/spec.md — ML1 (exactly one TOOL: line per utterance); ML-T4 / ML7 execution.
2. src/hive_planner/voice_moshi.py — MoshiConversation.handle_frame (KIND_TEXT): on_text first, then tool_broker.offer/reply per frame. No join buffer for TOOL lines.
3. src/hive_planner/launcher/voice_panel_controller.py — `_on_moshi_text` already joins fragments while an R6 approval is pending (`_moshi_approval_buf`). `_BridgeToolBroker` + talk(tool_broker=) (~127–148, ~390–405). Do not change `_on_moshi_text`.
4. src/hive_planner/voice_bridge.py — VoiceBridge.moshi_tool_line, POST /v1/moshi/tool-line, end_moshi_calls on /v1/call/end.
5. src/hive_planner/voice_moshi_lane.py — MoshiToolBroker.offer / parse_tool_proposal (whole-line regex).
6. tests/test_voice_moshi_lane_exec.py — handle_frame tests send the full TOOL line in one 0x02 frame.

Prior chat (2026-11-15, this Composer): option A-ii done. Broker lives on the bridge runner, not in the panel process.
- WIRED: panel `_start_moshi_call` → talk(tool_broker=_BridgeToolBroker) → handle_frame → offer → POST /v1/moshi/tool-line → MoshiToolBroker → runner.invoke_controller_tool. Call end closes the broker (R25).
- GAP (highest, this micro-task): Moshi streams 0x02 across frames. Broker parses one frame. A split `TOOL: task_status {"task_id":"..."}` never matches. Approval path already buffers; tool-lane path does not.
- Still open (do not do this turn unless this task is already done): RAG env preflight (C); AGENTS.md / spec still say ML-T4 done / live G7 blocked (D); CLI moshi-talk has no broker; snapshot id empty until first task (`_task_ref`).
- Do not construct MoshiToolBroker in the panel. Do not attach the broker to the panel's runner (there is none).

Tests last chat:
py -3.11 -m pytest tests/test_voice_moshi.py tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_moshi_server.py tests/test_voice_bot_bridge.py tests/test_voice_panel_controller.py tests/test_voice_moshi_conversation.py -q → 229 passed.
Gate after this task:
py -3.11 -m pytest tests/test_voice_moshi.py tests/test_voice_moshi_conversation.py tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_panel_controller.py -q

This turn (only):
Join 0x02 fragments into a line before tool_broker.offer (and before reply if pending). Mirror `_on_moshi_text` buffering: keep a buffer while the line is incomplete; offer once a complete TOOL: … {json} line is present (or clear on a finished non-TOOL utterance). Add a test that splits `TOOL: task_status {"task_id":"..."}` across three text frames and asserts executed/pending on a real broker (must fail before the buffer, pass after). Plain speech across frames must still not become a proposal.

Rules:
- Integration wiring audit before marking complete: trace 0x02 frames → buffer → offer → broker → invoke_controller_tool.
- One micro-task; targeted pytest after behavior change.
- Do not run live G7 probe unless user asks.
- No git commit unless user asks.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of prior chat — ML-T4 bridge wiring)

- **Last chat:** Wired `MoshiToolBroker` on the bridge (`POST /v1/moshi/tool-line`); panel `_BridgeToolBroker` passed into `talk()`.
- **Verdict:** Production broker path exists. Live TOOL: still fails if Moshi splits the line across frames.
- **Done this chat:** Bridge broker + HTTP route + call-end close; panel adapter; tests (bridge HTTP + panel talk kwarg). Suite 229 passed.
- **Open next:** Fragment buffer in `MoshiConversation.handle_frame` (this prompt); then RAG env preflight; then AGENTS/spec wording (ML-T5 live G7 still open).
- **Do not redo:** Do not put the broker on the panel process. Do not rewrite `_on_moshi_text`.
- **Files changed (prior chat):** `src/hive_planner/voice_bridge.py`, `src/hive_planner/launcher/voice_panel_controller.py`, `tests/test_voice_bot_bridge.py`, `tests/test_voice_panel_controller.py`.
- **Blocked:** Live G7 needs operator-run Moshi; operator RAG env still unset.
- **First action:** Read `handle_frame` + `_on_moshi_text` buffer; add a three-frame split test, then the join buffer.
