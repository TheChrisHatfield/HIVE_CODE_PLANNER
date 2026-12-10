# Cursor paste — Moshi tool calling + MCP control (post–session 22, 2026-11-15)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot + Moshi_Tool_Lane: M2 done (R38 user-transcript intent parser, src/hive_planner/voice_intent.py + tests, 18 tests, bugs fixed). Parser NOT wired to the panel yet. Default next: M3 (panel wiring). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-15-session22.md — this handoff (CONTINUE at bottom).
2. docs/specs/Voice_Bot/spec.md — R6, R18, R23, R27, R36 (superseded bullet), R38, R39.
3. src/hive_planner/voice_intent.py — parse_user_intent(transcript, pending_label=...); kinds approval | tool | reprompt | none.
4. tests/test_voice_intent.py — 18 fixture tests (no Moshi, no STT).
5. src/hive_planner/voice_moshi_lane.py — MoshiToolBroker (offer, reply, pending, action_label), validate_args, NEGATION_RE reuse.
6. src/hive_planner/launcher/voice_panel_controller.py — utterance → STT → /v1/submit/spoken (the M3 wiring site; today no intent parser).
7. src/hive_planner/voice_bridge.py — moshi_tool_line, reply/submit routes.
8. docs/specs/Moshi_Tool_Lane/spec.md — ML1–ML11; ML10 = label channel (model 0x02 vs user STT).
9. code-improvements/moshi/moshi/moshi/server.py — 0x02 is model text_token output, not user STT.

Prior verdict (session 22):
- M2 DONE: parse_user_intent is pure. Approval needs the exact pending label as a whole token plus exactly one of approve/deny, no negation. Pending label "" still blocks tool grammar (R27). Tool phrases: task status, show diff, cancel task, what file am I in. Partial phrases and any speech while approval pending reprompt. No execution.
- Bugs found and fixed in review: substring label match approved a longer id; label inside a longer word matched; empty pending label dropped the pending-approval block. Regression tests added.
- WIRED: nothing calls parse_user_intent outside tests (wiring audit, 2026-11-15). The Moshi model TOOL text path (0x02 → broker → invoke_controller_tool) is still fixture-only.
- NOT EFFECTIVE: live voice tool calling until M3 (panel wiring) + stt_provider pin (T033/T042); bounded MCP until M4; ML-T5 live row needs operator Moshi.
- Gate: py -3.11 -m pytest tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_moshi_conversation.py tests/test_voice_panel_controller.py tests/test_voice_bot_bridge.py tests/test_voice_intent.py -q → 209 passed (2026-11-15).

Micro-task queue (pick one; default M3):
M3. Panel wiring: on final STT transcript at utterance end (voice_panel_controller.py), call parse_user_intent(transcript, pending_label=broker.pending label or None). Route: approval → broker.reply(); tool → broker.offer() or the bridge equivalent; reprompt → spoken re-prompt, no task; none → existing /v1/submit/spoken path unchanged. Integrated test through the utterance path with a stub STT. Only then can any claim of voice tool intent be made.
M2b (small, before or with M3). Write the M2 grammar (phrases, approval rule, reprompt rule) into docs/specs/Voice_Bot/spec.md R38 so the spec matches the code. Behavioral grammar belongs in the spec, not AGENTS.md.
M4. MCP client slice: mcp_allowlist in VoiceBotConfig + read site; read .cursor/mcp.json; call_mcp_tool with schema validation + R6 approval (R39). No voice surface until M3.
M5. ML-T5 live row: operator-run Moshi + one real TOOL: round trip (label channel per ML10).
M0 (optional hygiene). Re-emit Voice_Bot cartridge/specseed: py -3.11 -m hive_planner emit --feature Voice_Bot --force-delta --emit-rules-seeds (spec-drift-check currently fails on specseed divergence).

Rules: one micro-task per turn; integration wiring audit before complete (trace call sites, not helper-only tests); behavioral rules in spec not AGENTS.md; no git commit unless asked; do not claim effective voice tool calling until M3 integrated test passes; fixture tests never write a pass for G7/G8.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of session 22 — M2 done, bug-review fixes)

- **Last chat:** User asked to review the M2 implementation for bugs and fix them; then asked for a handoff prompt.
- **Verdict:** M2 parser is correct on its fixture tests and fixed for three review bugs. It is not connected to live voice. Effective voice tool calling is still not claimed.
- **Done:** `src/hive_planner/voice_intent.py` (new). `tests/test_voice_intent.py` (new, 18 tests). Review fixes: whole-token label match in approval; `pending_label is not None` so an empty pending label still blocks tool grammar. Gate: 209 passed. Lints clean. Wiring audit: no call sites outside tests.
- **Open next:** M3 panel wiring (default). M2b spec grammar in R38 before or with M3.
- **Do not redo:** M2 parser design; the three bug fixes; the M1 spec patch; re-auditing the broker's R6 logic.
- **Files changed (session 22):** `src/hive_planner/voice_intent.py`, `tests/test_voice_intent.py`, `docs/specs/Voice_Bot/next-cursor-prompt-moshi-tool-mcp-2026-11-15-session22.md`. Session 21 handoff is superseded by this file.
- **Blocked:** effective voice tools need M3 and the stt_provider pin (T033/T042); G8 needs M4 and live MCP; ML-T5 / G7 needs an operator-run Moshi server.
- **First action:** open `src/hive_planner/launcher/voice_panel_controller.py` and find where the final utterance transcript is posted to `/v1/submit/spoken`; add the parse_user_intent branch there (M3).

## Supersedes

- For **Moshi tool/MCP next chat paste**, this file supersedes `next-cursor-prompt-moshi-tool-mcp-2026-11-15-session21.md`. Deploy/q8/RAG context remains in `next-cursor-prompt-voice-deploy-2026-11-15-session19.md`.
