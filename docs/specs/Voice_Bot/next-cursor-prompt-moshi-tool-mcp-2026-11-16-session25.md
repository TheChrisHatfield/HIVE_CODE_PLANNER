# Cursor paste — Moshi tool calling + MCP control (post–session 25, 2026-11-16)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot + Moshi_Tool_Lane: M4a done (R39 allow-list + gate + schema subset + binding hash). Default next: M4b (stdio MCP client, call_mcp_tool registry, invoke + R6 approval). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-16-session25.md — this handoff (CONTINUE at bottom).
2. docs/specs/Voice_Bot/spec.md — R6, R18, R23, R27, R36 (M3a enforced), R38, R39 (M4a bullet + M4b gaps).
3. src/hive_planner/voice_mcp_gate.py — mcp_call_gate, validate_mcp_arguments, mcp_binding_hash (no MCP process).
4. tests/test_voice_mcp_gate.py — 23 M4a tests (config, gate flip, schema, hash).
5. src/hive_planner/voice_bot.py — VoiceBotConfig.mcp_allowlist; load_voice_bot_config read site.
6. src/hive_planner/launcher/mcp_servers.py — load_mcp_document for `.cursor/mcp.json` (gate uses server presence only).
7. src/hive_planner/voice_task.py — invoke_controller_tool (no call_mcp_tool branch yet).
8. src/hive_planner/voice_moshi_lane.py — ALLOWED_ARGS / VOICE_CONTROLLER_TOOLS (call_mcp_tool not registered yet).
9. src/hive_planner/voice_intent.py + voice_bridge spoken_intent — R38 voice surface blocked until registry + M4b tests.
10. docs/specs/Moshi_Tool_Lane/spec.md — ML11 (call_mcp_tool + allow-list + schema + R6).

Prior verdict (session 25):
- M3a STILL DONE: Moshi 0x02 → offer only; approvals via R38 speech → spoken_intent → broker.decide.
- M4a DONE: `mcp_allowlist` on VoiceBotConfig (default `{}` = no MCP). `mcp_call_gate(config, root, server, tool)` reads allow-list + `.cursor/mcp.json` server key. Refusals: `mcp_not_allowed`, `mcp_config_unreadable`. `validate_mcp_arguments` (schema subset) → `mcp_schema_invalid`. `mcp_binding_hash` for R6 exact-args binding. Gate is test-only until M4b wires production.
- NOT DONE (M4b): stdio MCP child, `tools/list` + `tools/call`, `call_mcp_tool` in VOICE_CONTROLLER_TOOLS, invoke_controller_tool + MoshiToolBroker approval, R38 grammar for MCP (after typed path tests). G8 not claimed.
- NOT EFFECTIVE LIVE: stt_provider pin; ML-T5/G7 operator Moshi; G8 live allow-listed server + approval record.
- Gate (extended): py -3.11 -m pytest tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_moshi_conversation.py tests/test_voice_panel_controller.py tests/test_voice_bot_bridge.py tests/test_voice_intent.py tests/test_voice_intent_wiring.py tests/test_voice_reply_spoken.py tests/test_voice_moshi.py tests/test_voice_stt_runtime.py tests/test_voice_mcp_gate.py -q → 282 passed (2026-11-16 post-M4a). Broader: py -3.11 -m pytest -k "voice or moshi" -q → 931 passed, 1 skipped.

Micro-task queue (pick one; default M4b):
M4b. Stdio MCP client slice: spawn allow-listed server from `.cursor/mcp.json`; `tools/list` cache per call; validate args with gate; add `call_mcp_tool` to VOICE_CONTROLLER_TOOLS + ALLOWED_ARGS in voice_moshi_lane; dispatch in invoke_controller_tool with mcp_call_gate → schema → R6 approval (mcp_binding_hash) → tools/call; fake MCP in tests; no G8 pass from fixtures.
M5. ML-T5 live row: operator-run Moshi + one real TOOL round trip (ML10 channel).
M4c (optional). R38 spoken grammar for call_mcp_tool after M4b typed-path tests pass.
M3b (optional). Spoken read-only tools when context_snapshots empty.
T033/T042 (optional). Pin stt_provider for live voice approval during Moshi.
M0 (optional hygiene). Re-emit Voice_Bot cartridge/specseed: py -3.11 -m hive_planner emit --feature Voice_Bot --force-delta --emit-rules-seeds.

Rules: one micro-task per turn; integration wiring audit before complete; behavioral rules in spec not AGENTS.md; no git commit unless asked; do not claim G8 or live MCP from fixture tests; mcp_call_gate must run before any approval opens; never skip schema validation; do not restore 0x02 approval without spec change; moshi_tool_line stays panel_bridge–compatible.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of session 25 — M4a)

- **Last chat:** User pasted session-24 handoff; agent implemented M4a (`mcp_allowlist`, `voice_mcp_gate.py`, tests); user asked for next handoff prompt.
- **Verdict:** R39 allow-list and pre-approval validation are fixture-proven. `call_mcp_tool` is not registered and not reachable from runner or voice. G8 not claimed.
- **Done:** `VoiceBotConfig.mcp_allowlist` with validation; `src/hive_planner/voice_mcp_gate.py`; `tests/test_voice_mcp_gate.py` (23); R39 M4a spec bullet. Gate 282 passed; `-k "voice or moshi"` 931 passed, 1 skipped.
- **Open next:** M4b (default): MCP stdio client, registry, invoke + approval wiring.
- **Do not redo:** M4a config/gate/tests; M3a 0x02 retirement; M3 spoken_intent; re-adding Moshi-text approval.
- **Files changed (session 25):** `src/hive_planner/voice_bot.py`, `src/hive_planner/voice_mcp_gate.py` (new), `tests/test_voice_mcp_gate.py` (new), `docs/specs/Voice_Bot/spec.md`, `docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-16-session25.md`.
- **Blocked:** Live speech approval needs `stt_provider` pin; G8 needs M4b + live MCP; G7/ML-T5 needs operator Moshi.
- **First action:** Grep `VOICE_CONTROLLER_TOOLS` and `invoke_controller_tool`; design fake stdio MCP harness; add `call_mcp_tool` with `{server, tool, arguments}` and wire gate → schema (from tools/list) → pending approval → call after approve.

## Supersedes

- For **Moshi tool/MCP next chat paste**, this file supersedes `next-cursor-prompt-moshi-tool-mcp-2026-11-16-session24.md`. Deploy/q8/RAG context remains in `next-cursor-prompt-voice-deploy-2026-11-15-session19.md`.