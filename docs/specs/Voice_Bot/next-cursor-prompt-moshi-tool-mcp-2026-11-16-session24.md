# Cursor paste — Moshi tool calling + MCP control (post–session 24, 2026-11-16)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot + Moshi_Tool_Lane: M3a done (R36 enforced: Moshi 0x02 proposal-only; approvals via R38 speech only). Default next: M4 (bounded MCP client slice, R39). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-16-session24.md — this handoff (CONTINUE at bottom).
2. docs/specs/Voice_Bot/spec.md — R6, R18, R23, R27, R36 (M3a enforced bullet), R38 (grammar + router + proof), R39.
3. src/hive_planner/voice_intent.py — parse_user_intent; kinds approval | tool | reprompt | none.
4. tests/test_voice_intent.py — 18 parser unit tests. tests/test_voice_intent_wiring.py — 7 M3 integrated tests (bridge + panel HTTP, stub STT).
5. src/hive_planner/voice_bridge.py — spoken_intent (router), moshi_tool_line (offer only), _broker_for. POST /v1/submit/spoken passes intent_router=spoken_intent.
6. src/hive_planner/voice_task.py — submit_spoken(..., intent_router=); router runs after STT, before submit.
7. src/hive_planner/voice_moshi_lane.py — propose, decide, offer (no reply); MoshiToolBroker.
8. src/hive_planner/launcher/voice_panel_controller.py — _BridgeToolBroker.offer → /v1/moshi/tool-line; _submit_recording → /v1/submit/spoken or /v1/reply/spoken; no Moshi-text approval path.
9. src/hive_planner/voice_moshi.py — MoshiConversation: 0x02 → tool_broker.offer only; no on_text hook.
10. docs/specs/Moshi_Tool_Lane/spec.md — ML1–ML11; ML10 = model 0x02 vs user STT.
11. tests/test_voice_moshi_conversation.py — panel_bridge uses VoiceBridge.moshi_tool_line on SimpleNamespace stub; M3a refusal tests.

Prior verdict (session 24):
- M3a DONE: Removed 0x02 approval routing. Chain: Moshi 0x02 → MoshiConversation._offer_tool_fragment → panel _BridgeToolBroker.offer → POST /v1/moshi/tool-line → bridge.moshi_tool_line → broker.offer. Plain text while pending is dropped (no row) or refused (no_tool_line); another TOOL while pending → approval_already_pending. Approvals: utterance/WAV → submit_spoken/reply_spoken → spoken_intent → parse_user_intent → broker.decide only.
- M3 STILL DONE: STT transcript → spoken_intent → parser → propose/decide; panel intent spoken when payload has intent.
- WIRED: parse_user_intent from voice_bridge.spoken_intent only (production). intent_router only from bridge _spoken handler. No MoshiToolBroker.reply, no _BridgeToolBroker.reply, no _on_moshi_text, no on_text on talk/run_conversation.
- NOT EFFECTIVE LIVE: stt_provider pin (T033/T042) required for real mic transcripts and for voice approvals during Moshi calls; ML-T5 / G7 needs operator Moshi; G8/MCP needs M4. Fixture tests do not write G7/G8 pass.
- Gate (extended): py -3.11 -m pytest tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_moshi_conversation.py tests/test_voice_panel_controller.py tests/test_voice_bot_bridge.py tests/test_voice_intent.py tests/test_voice_intent_wiring.py tests/test_voice_reply_spoken.py tests/test_voice_moshi.py tests/test_voice_stt_runtime.py -q → 259 passed (2026-11-16 post-M3a).

Micro-task queue (pick one; default M4):
M4. MCP client slice: `mcp_allowlist` in VoiceBotConfig + read site; read `.cursor/mcp.json`; `call_mcp_tool` with schema validation + R6 approval (R39). Wire into invoke_controller_tool; voice surface via R38 after tests. Typed control may land first.
M5. ML-T5 live row: operator-run Moshi + one real TOOL: round trip (label channel per ML10).
M3b (optional). Spoken tool calls with no coding task yet: get_context_snapshot / read-only binding when context_snapshots empty — document or bind explicit snapshot.
T033/T042 (optional). Pin stt_provider for real utterance transcripts (unblocks live voice approval during Moshi).
M0 (optional hygiene). Re-emit Voice_Bot cartridge/specseed: py -3.11 -m hive_planner emit --feature Voice_Bot --force-delta --emit-rules-seeds.

Rules: one micro-task per turn; integration wiring audit before complete; behavioral rules in spec not AGENTS.md; no git commit unless asked; do not claim effective live voice tool calling until stt_provider pin + operator evidence; fixture tests never write G7/G8 pass; moshi_tool_line must stay compatible with panel_bridge SimpleNamespace stub OR update stub to implement _broker_for; never restore 0x02 approval without spec change.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of session 24 — M3a)

- **Last chat:** User pasted session-23 handoff; agent implemented M3a (remove Moshi 0x02 approval path, R36); user asked for next handoff prompt.
- **Verdict:** R36 is enforced in code and tests. R38 remains the sole user-intent and approval path for tools. Effective live voice tool calling is still not claimed (`stt_provider`, operator Moshi, M4 for G8).
- **Done:** Removed `MoshiToolBroker.reply`, `_BridgeToolBroker.reply`, panel `_on_moshi_text` / pending poll memo; `moshi_tool_line` offer-only; `MoshiConversation` no `on_text`; rewritten tests in lane_exec, conversation, panel_controller, bridge, reply_spoken; R36/R38 spec updates (M3a enforced, open item closed). Gate 259 passed; broader `-k "voice or moshi"` 909 passed.
- **Open next:** M4 MCP client slice (default). Then ML-T5 or stt pin or M3b.
- **Do not redo:** M3a 0x02 retirement; M3 router in `spoken_intent`; M2 parser; putting `broker.reply` or `on_text` approval back without explicit spec reversal.
- **Files changed (session 24):** `src/hive_planner/voice_moshi.py`, `src/hive_planner/voice_moshi_lane.py`, `src/hive_planner/voice_bridge.py`, `src/hive_planner/launcher/voice_panel_controller.py`, `tests/test_voice_bot_bridge.py`, `tests/test_voice_moshi_lane_exec.py`, `tests/test_voice_moshi_conversation.py`, `tests/test_voice_reply_spoken.py`, `tests/test_voice_panel_controller.py`, `docs/specs/Voice_Bot/spec.md`, `docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-16-session24.md`.
- **Blocked:** Live speech approval needs `stt_provider` pin; G8 needs M4; G7/ML-T5 needs operator Moshi server.
- **First action:** Read R39 in spec; grep `VoiceBotConfig` and `invoke_controller_tool`; add `mcp_allowlist` with read site and a test; sketch `call_mcp_tool` validation before approval.

## Supersedes

- For **Moshi tool/MCP next chat paste**, this file supersedes `next-cursor-prompt-moshi-tool-mcp-2026-11-16-session23.md`. Deploy/q8/RAG context remains in `next-cursor-prompt-voice-deploy-2026-11-15-session19.md`.