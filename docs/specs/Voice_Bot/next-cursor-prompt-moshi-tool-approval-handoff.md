# Cursor paste — Voice_Bot Moshi tool-lane approval (panel path)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
CONTINUE Voice_Bot — Moshi tool-lane approval + wiring (2026-11-15, post-fix)

Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER | py -3.11
Active lanes: Voice_Bot, Moshi_Tool_Lane (ML-T4 panel path)

Read first (order):
1. src/hive_planner/launcher/voice_panel_controller.py — `_BridgeToolBroker`, `_start_moshi_call`, `_on_moshi_text`, `_add_notice`, `notice_feed`.
2. src/hive_planner/voice_moshi.py — `MoshiConversation.handle_frame` (broker.pending → reply; else offer fragment).
3. src/hive_planner/voice_bridge.py — `moshi_tool_line` (broker.pending → reply else offer).
4. src/hive_planner/voice_moshi_lane.py — `MoshiToolBroker.offer` / `reply`, `spoken` on `pending_approval`.
5. tests/test_voice_moshi_conversation.py — panel-path block (`test_panel_*`).
6. docs/specs/Moshi_Tool_Lane/spec.md — R6 approval, TOOL: contract.

Prior chat verdict (2026-11-15):
- MISDIAGNOSIS: `handle_frame` already routes to `tool_broker.reply` when `broker.pending` is set. Local `MoshiToolBroker` path was green (`test_moshi_text_frame_replies_to_pending_lane_approval`).
- REAL BUG: Panel uses `_BridgeToolBroker`, which always returned `pending = None` and had only `offer()`. Plain approval text ("approve …") went to `_offer_tool_fragment` and was dropped. Bridge-side broker could be pending while the panel thought nothing was waiting.
- FIX (done, uncommitted): `_BridgeToolBroker` mirrors `pending_approval` from `/v1/moshi/tool-line` responses; implements `reply()` with fragment join (`REPLY_BUFFER_MAX_CHARS`); `notify=self._add_notice` surfaces `spoken` / approve / deny outcomes. Wired in `_start_moshi_call`.
- NO CHANGE: `voice_moshi.py` — not needed once panel proxy exposes pending.

Wiring audit (this chat):
- Panel mic → `talk()` → `MoshiConversation` + `_BridgeToolBroker` → HTTP `POST /v1/moshi/tool-line` → `VoiceBridge.moshi_tool_line` → `MoshiToolBroker` → `invoke_controller_tool` → ACP.
- Runner R6 approvals (non-tool-lane): still `on_text` → `_on_moshi_text` → `GET /v1/approval` + `POST /v1/reply` (unchanged).
- Notices: `call_notices` ← `_add_notice` ← broker `notify`; UI polls `notice_feed()` in `voice_panel.py`.

Tests (validated this chat):
py -3.11 -m pytest tests/test_voice_moshi_conversation.py tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py -q → 50 passed (46 baseline + 4 new panel tests).
py -3.11 -m pytest tests/test_voice_panel_controller.py tests/test_voice_bot_bridge.py tests/test_voice_reply_spoken.py tests/test_voice_typed_submit_thread.py tests/test_voice_mic_recorder.py -q → 162 passed.

Open next (pick one micro-task):
A. HTTP integration test: panel `fake_post` currently calls `VoiceBridge.moshi_tool_line` in-process — add one test through real loopback HTTP to prove `/v1/moshi/tool-line` approval reply over the socket.
B. `reprompt` UX: broker `reply` returns `spoken` on reprompt but panel broker does not `_notify` — confirm whether UI should show re-prompt text.
C. Dual pending clarity: runner `pending_approval_view` vs Moshi tool broker pending — document or test that `_on_moshi_text` and tool-lane approvals do not fight on the same call.
D. Spec/tasks: update Moshi_Tool_Lane or Voice_Bot tasks for panel approval path; align stale handoff in `next-cursor-prompt-pipe-moshi-rag-wiring.md` (broker *was* wired; approval mirroring was missing).
E. q8 RAG env preflight / live G7 (operator-run only unless user asks).

Rules:
- Integration wiring audit before marking complete.
- One micro-task per turn; targeted pytest after behavior change.
- No live Moshi/G7 unless user asks.
- No git commit unless user asks.

Gate after changes:
py -3.11 -m pytest tests/test_voice_moshi_conversation.py tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_panel_controller.py -q

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of prior chat — Moshi tool-lane approval fix)

- **Last chat:** User CONTINUE on Moshi/RAG/Cursor wiring; fix tool-lane spoken approval drop + surface `pending_approval` in panel notices.
- **Verdict:** Panel proxy bug fixed; `handle_frame` was not the failure point. Tool lane + spoken approve/deny works through `_BridgeToolBroker` when tests drive the real bridge method.
- **Done this chat:** `_BridgeToolBroker.pending`/`reply`/`notify`; four panel-path tests in `test_voice_moshi_conversation.py`; pytest 50 + 162 adjacent passed.
- **Open next:** HTTP-level integration test (A), reprompt notices (B), dual-approval doc/test (C), spec/handoff doc refresh (D), q8/G7 operator work (E).
- **Do not redo:** Re-diagnose `handle_frame` drop unless panel proxy regresses; local `MoshiToolBroker` approval path is already covered in `test_voice_moshi_lane_exec.py`.
- **Files changed:** `src/hive_planner/launcher/voice_panel_controller.py`; `tests/test_voice_moshi_conversation.py`; `docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-approval-handoff.md` (this file).
- **Blocked:** Live duplex Moshi call; moshi-rag env on operator machine; no commit requested.
- **First action:** Read `_BridgeToolBroker.reply` + `test_panel_split_approval_text_is_joined_before_the_reply`; if pursuing (A), extend `test_voice_bot_bridge.py` with approval-after-offer over HTTP without in-process shortcut.