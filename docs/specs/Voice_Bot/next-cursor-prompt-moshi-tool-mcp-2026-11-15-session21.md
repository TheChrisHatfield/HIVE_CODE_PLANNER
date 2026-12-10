# Cursor paste — Moshi tool calling + MCP control (post–session 21, 2026-11-15)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot + Moshi_Tool_Lane: M1 spec landed (R38 user-STT intent, R39 bounded call_mcp_tool); broker wired in fixtures; user-voice path and MCP client not implemented. Default next: M2 (voice_intent parser + tests). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-15-session21.md — this handoff (CONTINUE at bottom).
2. docs/specs/Voice_Bot/spec.md — R18, R23, R36–R39 (R36 superseded bullet for user approvals; 0x02 = model output only).
3. docs/specs/Moshi_Tool_Lane/spec.md — ML1–ML11; ML10/ML11 tie to R38/R39.
4. docs/specs/Moshi_Tool_Lane/tasks.md — ML-T5 open (live tool proof).
5. src/hive_planner/voice_moshi_lane.py — parse_tool_proposal, MoshiToolBroker, R18 allow-list.
6. src/hive_planner/voice_moshi.py — MoshiConversation 0x02 handling, utterance segmenter, TOOL: join (model text only).
7. src/hive_planner/launcher/voice_panel_controller.py — _BridgeToolBroker → POST /v1/moshi/tool-line; utterance → STT → /v1/submit/spoken (not yet intent parser).
8. src/hive_planner/voice_bridge.py — moshi_tool_line, end_moshi_calls, reply/submit routes.
9. code-improvements/moshi/moshi/moshi/server.py — 0x02 is model text_token output, not user STT.
10. tests/test_voice_moshi_lane.py, tests/test_voice_moshi_lane_exec.py — fixture proofs; fake 0x02 as “user” is test theater only.

Prior verdict (session 21 after M1):
- SPEC (M1 done): R38 final-STT transcript → deterministic parser (approval | TOOL-equivalent proposal | none). R39 `call_mcp_tool` with `mcp_allowlist`, schema validation, R6 approval every call; gate G8. R36 user-approval via 0x02 superseded in spec; pre-M1 code still routes 0x02 until M3. Moshi_Tool_Lane ML10–ML11 added.
- WIRED (fixture, unchanged): Moshi model `TOOL:` text → broker → invoke_controller_tool (R18). Not user voice.
- NOT EFFECTIVE: live voice tool calling until M2–M3 + STT pin (T033/T042); bounded MCP until M4; ML-T5 live row needs operator Moshi.
- MCP today: Hive serves (`mcp-serve`); does not call external MCP from voice. `IN_CHAT_MCP_MICROPHONE = false` (G5). R39 is new behavioral spec only.
- Validation session 21: pytest gate 191 passed (five files). spec-drift-check fails on specseed divergence — run `py -3.11 -m hive_planner emit --feature Voice_Bot --force-delta --emit-rules-seeds` after spec work if drift must be green (optional same turn as M2).

Micro-task queue (pick one; default M2):
M2. Design + tests first: `src/hive_planner/voice_intent.py` — map final user transcript to R6 approval reply (exact label + approve/deny), question answer, or parseable TOOL-equivalent / R18 name+args; `tests/test_voice_intent.py` (no Moshi server). Follow R38 grammar; ambiguous → none/reprompt signal.
M3. Panel wiring: after STT on utterance end, route transcript → voice_intent → broker/bridge (not only full instruction to `/v1/submit/spoken`).
M4. MCP client slice: `mcp_allowlist` in VoiceBotConfig + read site; read `.cursor/mcp.json`; `call_mcp_tool` with schema validation + R6 approval; no voice surface until M3.
M5. ML-T5 live row: operator-run Moshi + one real `TOOL:` round trip (label channel: model 0x02 vs user STT per ML10).
M0 (optional hygiene). Re-emit Voice_Bot cartridge/specseed so spec-drift-check passes.

Tests gate (after M2 add tests to gate when present):
py -3.11 -m pytest tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_moshi_conversation.py tests/test_voice_panel_controller.py tests/test_voice_bot_bridge.py tests/test_voice_intent.py -q

Rules: one micro-task per turn; integration wiring audit before complete; behavioral rules in spec not AGENTS.md; no git commit unless asked; do not claim effective voice tool calling until user-STT path is integrated-tested (M3).

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of session 21 — M1 spec)

- **Last chat:** User continued Moshi tool/MCP lane from session 20 handoff; agent ran **M1** (spec only).
- **Verdict:** **Specs now define the target architecture (R38/R39); implementation and live voice tools unchanged.** Broker path remains fixture-only; `0x02` is model output per `server.py`.
- **Done this chat:** Voice_Bot R38, R39, R18/R23/non-goal updates, R36 superseded note. Moshi_Tool_Lane ML10–ML11, approval assumption fix. This handoff file. Gate: 191 pytest passed.
- **Open next:** **M2** (`voice_intent.py` + unit tests) unless user picks M3–M5 or M0 emit.
- **Do not redo:** M1 spec patch; re-audit ML-T4 as missing; claim live tools from 191-test gate or 0x02 fixtures.
- **Files changed (session 21):** `docs/specs/Voice_Bot/spec.md`, `docs/specs/Moshi_Tool_Lane/spec.md`, `docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-15-session21.md`.
- **Blocked:** ML-T5 / G7 without operator Moshi; spoken R38 path without `stt_provider` pin; G8 without M4 + live MCP; effective voice tools without M2+M3.
- **First action:** Paste block into new chat; implement **M2** unless user names another micro-task.

## Supersedes

- For **Moshi tool/MCP next chat paste**, this file supersedes `next-cursor-prompt-moshi-tool-mcp-2026-11-15-session20.md` (M1 queue and audit-only state). Deploy/q8/RAG context remains in `next-cursor-prompt-voice-deploy-2026-11-15-session19.md`.