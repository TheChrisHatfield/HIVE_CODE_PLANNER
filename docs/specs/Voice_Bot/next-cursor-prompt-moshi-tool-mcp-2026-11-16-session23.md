# Cursor paste — Moshi tool calling + MCP control (post–session 23, 2026-11-16)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot + Moshi_Tool_Lane: M3 done (R38 router wired: STT transcript → bridge spoken_intent → parse_user_intent → MoshiToolBroker propose/decide; panel shows router spoken; M2b grammar in R38). Default next: M3a (remove Moshi 0x02 approval path, R36). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-16-session23.md — this handoff (CONTINUE at bottom).
2. docs/specs/Voice_Bot/spec.md — R6, R18, R23, R27, R36 (superseded bullet), R38 (grammar + router + M3 proof + open item), R39.
3. src/hive_planner/voice_intent.py — parse_user_intent; kinds approval | tool | reprompt | none.
4. tests/test_voice_intent.py — 18 parser unit tests. tests/test_voice_intent_wiring.py — 7 M3 integrated tests (bridge + panel HTTP, stub STT).
5. src/hive_planner/voice_bridge.py — spoken_intent (router), _broker_for; moshi_tool_line still self-contained (panel test stub). POST /v1/submit/spoken passes intent_router=spoken_intent.
6. src/hive_planner/voice_task.py — submit_spoken(..., intent_router=); router runs after STT, before submit.
7. src/hive_planner/voice_moshi_lane.py — propose (validated proposal), decide (parser-matched approval), offer/reply (Moshi TOOL: and legacy 0x02 substring reply).
8. src/hive_planner/launcher/voice_panel_controller.py — _on_moshi_text + _BridgeToolBroker → /v1/moshi/tool-line (0x02 still approves; R36 violation). _submit_recording → /v1/submit/spoken; returns spoken when payload has intent.
9. docs/specs/Moshi_Tool_Lane/spec.md — ML1–ML11; ML10 = model 0x02 vs user STT.
10. tests/test_voice_moshi_conversation.py — panel_bridge uses VoiceBridge.moshi_tool_line bound to SimpleNamespace stub.

Prior verdict (session 23):
- M3 DONE: User speech → WAV/utterance → bridge submit_spoken → STT → spoken_intent → parser → broker. Approval uses broker.decide (exact label from parser). Tool phrase uses broker.propose (read-only runs; others pending_approval). reprompt/none unchanged task path. Panel shows router spoken, not generic "Heard you", when intent is set.
- M2b DONE: R38 documents M2 grammar, M3 router placement, proof file name, and open item (0x02 approval).
- WIRED: parse_user_intent called from voice_bridge.spoken_intent only (production). intent_router only from bridge _spoken handler.
- STILL WRONG (R36): Moshi 0x02 text can still approve via moshi_tool_line → broker.reply (substring label) and panel _BridgeToolBroker.reply during a call. User approval must be STT/R38 only; removing 0x02 approval is default next (M3a).
- NOT EFFECTIVE LIVE: stt_provider pin (T033/T042) still required for real mic transcripts; ML-T5 / G7 needs operator Moshi; MCP needs M4. M3 proves wiring with stub STT only — does not write G7/G8 pass.
- Gate (extended): py -3.11 -m pytest tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_moshi_conversation.py tests/test_voice_panel_controller.py tests/test_voice_bot_bridge.py tests/test_voice_intent.py tests/test_voice_intent_wiring.py tests/test_voice_reply_spoken.py tests/test_voice_moshi.py tests/test_voice_stt_runtime.py -q → 263 passed (2026-11-16).

Micro-task queue (pick one; default M3a):
M3a. R36 enforcement: stop routing Moshi 0x02 user-like text to broker.reply for approvals. Options: moshi_tool_line only accepts TOOL: proposals when pending (reject or reprompt on plain text); panel _BridgeToolBroker stops forwarding approval replies on 0x02; redirect to STT path when stt_provider set. Rewrite tests in test_voice_moshi_conversation.py (panel_bridge) and any reply_spoken vs 0x02 overlap. Wiring audit after.
M4. MCP client slice: mcp_allowlist in VoiceBotConfig + read site; read .cursor/mcp.json; call_mcp_tool with schema validation + R6 approval (R39). Voice surface exists only after M3; live still needs stt pin.
M5. ML-T5 live row: operator-run Moshi + one real TOOL: round trip (label channel per ML10).
M3b (optional). Spoken tool calls with no coding task yet: get_context_snapshot / read-only binding when context_snapshots empty — document or bind explicit snapshot.
M0 (optional hygiene). Re-emit Voice_Bot cartridge/specseed: py -3.11 -m hive_planner emit --feature Voice_Bot --force-delta --emit-rules-seeds.

Rules: one micro-task per turn; integration wiring audit before complete; behavioral rules in spec not AGENTS.md; no git commit unless asked; do not claim effective live voice tool calling until stt_provider pin + operator evidence; fixture tests never write G7/G8 pass; moshi_tool_line must stay compatible with panel_bridge SimpleNamespace stub OR update stub to implement _broker_for.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of session 23 — M3 + M2b)

- **Last chat:** User pasted session-22 handoff; agent implemented M3 panel/bridge wiring and M2b spec grammar; user asked for next handoff.
- **Verdict:** Spoken R38 tool intent is wired and integration-tested with stub STT. Effective **live** voice tool calling is still not claimed (stt_provider, Moshi live). Moshi `0x02` approval path remains and violates R36 — tracked as M3a default.
- **Done:** `voice_task.submit_spoken` intent_router hook; `VoiceBridge.spoken_intent` + `_broker_for`; `MoshiToolBroker.propose` / `decide`; panel intent spoken notice; `tests/test_voice_intent_wiring.py` (7 tests); R38 grammar/router/proof/open item in spec. Gate 263 passed.
- **Open next:** M3a remove 0x02 approval routing (default). Then M4 or stt pin or ML-T5.
- **Do not redo:** M2 parser; M3 router placement (bridge not panel-local parser); M2b grammar text; reverting moshi_tool_line to call-only `_broker_for` without updating panel stub tests.
- **Files changed (session 23):** `src/hive_planner/voice_moshi_lane.py`, `src/hive_planner/voice_task.py`, `src/hive_planner/voice_bridge.py`, `src/hive_planner/launcher/voice_panel_controller.py`, `tests/test_voice_intent_wiring.py`, `docs/specs/Voice_Bot/spec.md`, `docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-16-session23.md`.
- **Blocked:** Live mic tools need `stt_provider` pin (T033/T042); G8 needs M4; G7/ML-T5 needs operator Moshi server.
- **First action:** Read `voice_bridge.moshi_tool_line` and `voice_panel_controller._BridgeToolBroker` / `_on_moshi_text`; design M3a so pending Moshi broker approvals accept only R38/STT replies, not 0x02 plain text; update `tests/test_voice_moshi_conversation.py` accordingly.

## Supersedes

- For **Moshi tool/MCP next chat paste**, this file supersedes `next-cursor-prompt-moshi-tool-mcp-2026-11-15-session22.md`. Deploy/q8/RAG context remains in `next-cursor-prompt-voice-deploy-2026-11-15-session19.md`.