# Cursor paste — Moshi tool calling + MCP control (post–session 20, 2026-11-15)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot + Moshi_Tool_Lane: audit Moshi tool calling, IDE/agent handoff, and MCP control — broker wired but user-voice path and bounded MCP not built. Operator chose user speech via STT for tool intent/approvals + bounded MCP (spec first). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-15-session20.md — this handoff (CONTINUE at bottom).
2. docs/specs/Voice_Bot/spec.md — R3, R18, R23, R36–R37, cursor.mcp non-goal vs coding transport.
3. docs/specs/Moshi_Tool_Lane/spec.md — ML1–ML9; separation from final-transcript path.
4. docs/specs/Moshi_Tool_Lane/tasks.md — ML-T5 open (live tool proof).
5. src/hive_planner/voice_moshi_lane.py — parse_tool_proposal, MoshiToolBroker, R18 allow-list.
6. src/hive_planner/voice_moshi.py — MoshiConversation 0x02 handling, utterance segmenter, TOOL: join (model text only).
7. src/hive_planner/launcher/voice_panel_controller.py — _BridgeToolBroker → POST /v1/moshi/tool-line; _on_moshi_text → /v1/reply (coding R6 only).
8. src/hive_planner/voice_bridge.py — moshi_tool_line, end_moshi_calls.
9. code-improvements/moshi/moshi/moshi/server.py — 0x02 is model output tokens, not user STT.
10. tests/test_voice_moshi_lane.py, tests/test_voice_moshi_lane_exec.py — fixture proofs; note fake 0x02 approvals.

Prior verdict (session 20 audit, no code changes this chat):
- WIRED (fixture): Moshi model text `TOOL: …` → join fragments → `_BridgeToolBroker` → `MoshiToolBroker` → `invoke_controller_tool` (R18); read-only runs; writes need exact approve/deny on label. 114 passed in lane + conversation + panel tests run this chat.
- NOT EFFECTIVE for real voice tool calling: server `0x02` frames are Moshi’s own speech tokens, not the user’s words. User approvals routed via `_on_moshi_text` poll `GET /v1/approval` (coding task R6), not tool-lane broker. User intent for tasks uses utterance segmenter → STT → `/v1/submit/spoken` only when `stt_provider` pinned; default null → spoken tasks off.
- TEST THEATER RISK: `test_voice_moshi_lane_exec.py` injects user-style text as `0x02` frames; does not prove live duplex.
- MCP: Hive **serves** MCP (`mcp-serve`, launcher Settings enables `hive-planner` in `.cursor/mcp.json`). Hive does **not** call external MCP from voice/Moshi. ACP `session/new` uses `mcpServers: []`. `IN_CHAT_MCP_MICROPHONE = false` (G5).
- CODING / IDE: Cursor-first — bridge HTTP + `hive-voice-bot` extension + `agent acp`. G1 native chat **fail**; labeled ACP fallback. Not a generic “any IDE” adapter yet.
- OPERATOR DECISIONS (this chat): (A) **User speech via STT** into broker + deterministic intent parser for tool intent and approvals; Moshi keeps listen/speak. Requires STT pin row (G3 / T042). (B) **Bounded MCP** — new R18 category: configured server + tool allow-list + R6 approval per call; update spec before code.

Micro-task queue (pick one; default M1):
M1. Spec patch: Voice_Bot (and Moshi_Tool_Lane if needed) — document user-STT tool path, deprecate reliance on Moshi `0x02` for user approvals; add bounded `call_mcp_tool` (name TBD) requirements under R18/R23; cursor.mcp hook cross-ref.
M2. Design + tests first: `voice_intent.py` (or similar) — map final user transcript to R18 tool proposal or approval reply (exact-match R6); unit tests without Moshi server.
M3. Panel wiring: after STT on utterance end, route transcript → intent parser → broker/bridge (not only `/v1/submit/spoken` full instruction).
M4. MCP client slice: read `.cursor/mcp.json` allow-listed servers only; one tool call with schema validation + approval; no voice surface until M1 spec lands.
M5. ML-T5 live row: operator-run Moshi + one real `TOOL:` round trip (still model-text channel unless M2–M3 shipped).

Tests gate (baseline after M1+):
py -3.11 -m pytest tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_moshi_conversation.py tests/test_voice_panel_controller.py tests/test_voice_bot_bridge.py -q

Rules: one micro-task per turn; integration wiring audit before complete; behavioral rules in spec not AGENTS.md; no git commit unless asked; do not claim effective voice tool calling until user-STT path is integrated-tested.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of session 20 — Moshi tool + MCP audit)

- **Last chat:** User asked to verify Moshi in the active Voice_Bot pipeline for effective tool calling (Cursor / agnostic IDE / other agents) and MCP control. Agent audited code and specs; user chose **user speech via STT** for tool/approval path and **bounded MCP** (spec-first).
- **Verdict:** **Broker and R18 path are real in tests; live voice tool calling and MCP control are not effective yet.** Root cause: Moshi `0x02` is model output; user voice must drive tools through pinned STT + new intent layer. MCP is serve-only today.
- **Done this chat:** Holistic audit (no product code edits); operator decisions captured; this handoff file.
- **Open next:** **M1** (spec for user-STT tool path + bounded MCP) unless user picks M2–M5.
- **Do not redo:** Re-audit ML-T4 wiring as “missing”; re-run 114 tests as proof of live tools; equate MCP registration with coding handoff.
- **Files changed (session 20):** `docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-15-session20.md` only.
- **Blocked:** ML-T5 live G7/tool proof without operator Moshi stack; STT pin row for spoken path; bounded MCP design needs spec (M1).
- **First action:** Paste block into new chat; run **M1** unless user names another micro-task.

## Supersedes

- For **Moshi tool/MCP next chat paste**, this file supersedes deploy-focused handoffs (session 18–19) on tool-calling scope only. Deploy/q8/RAG context remains in `next-cursor-prompt-voice-deploy-2026-11-15-session19.md`.