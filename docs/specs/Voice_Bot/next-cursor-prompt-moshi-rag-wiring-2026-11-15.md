# Cursor paste — Moshi RAG / q8 / bridge wiring (post-audit, 2026-11-15)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot Moshi-RAG follow-up: q8 autostart, upstream RAG env, bridge tool lane, live G7. Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/spec.md — grep: OD-1, q8 keys, moshi_rag_env_missing, moshi_rag_llm_unreachable, R36, R37.
2. docs/specs/Moshi_Tool_Lane/spec.md — ML-T4 / TOOL: line contract; ML-T5 live G7.
3. src/hive_planner/voice_moshi_server.py — q8_missing_env, rag_llm_reachable, MoshiServerProcess.ensure.
4. src/hive_planner/voice_moshi.py — _listen_gate, moshi_call_gate, MoshiConversation.handle_frame.
5. src/hive_planner/launcher/voice_panel_controller.py — _start_moshi_call, _BridgeToolBroker, _on_moshi_text / _on_moshi_utterance.
6. src/hive_planner/voice_bridge.py — moshi_tool_line, end_moshi_calls.
7. scripts/moshi_q8_server.py — child launcher; operator PYTHONPATH + env.

Prior chat verdict (2026-11-15, wiring audit + one code fix):
- WIRED: Panel mic → moshi_call_gate (hold socket R37) → talk() with _BridgeToolBroker → POST /v1/moshi/tool-line → bridge MoshiToolBroker → same VoiceTaskRunner as tasks. Moshi 0x02 for R6 pending approval → /v1/reply. User utterances → /v1/submit/spoken + STT. Call end → /v1/call/end → end_moshi_calls. q8 autostart when four config keys set → scripts/moshi_q8_server.py. Preflight: missing REFERENCE_ENCODER_URL / LLM_* → moshi_rag_env_missing; dead LLM_BASE_URL → moshi_rag_llm_unreachable (GET {LLM_BASE_URL}/models, any HTTP status = OK).
- SUPERSEDED (old handoff): "MoshiToolBroker never constructed in production" — false as of panel _BridgeToolBroker (~456) + bridge moshi_tool_line.
- OPEN (operator): RAG env + PYTHONPATH not in config.json; child inherits parent shell. Spike used REFERENCE_ENCODER_URL=http://127.0.0.1:9 and LLM stub on 8009 — see cursor-handoff-2026-11-15-session15h.md env block.
- OPEN (design): No preflight for REFERENCE_ENCODER_URL reachability (spike deliberately uses dummy URL; product choice needed).
- OPEN (CLI): hive_planner voice-bot moshi-talk — no tool_broker; TOOL: lines ignored on CLI path only.
- OPEN (live): G7 / full RAG round trip unproven; ML-T5 blocked on operator-run Moshi + real retrieval stack.

Live config (.hive/voice-bot/config.json, local, gitignored): moshi_autostart true, four q8 paths under D:\DRIVE_DOWNLOADS\..., stt_provider faster-whisper, audio_enabled true.

Tests gate (last chat):
py -3.11 -m pytest tests/test_voice_moshi_server.py tests/test_voice_moshi.py tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_bot_bridge.py tests/test_voice_panel_controller.py -q

Suggested next work (pick one micro-task):
A. Child env from config: optional keys or .hive/voice-bot/rag-env.json merged into Popen env for q8 spawn (spec + impact packet first); keep inherit as default.
B. REFERENCE_ENCODER_URL preflight: same pattern as rag_llm_reachable — only if operator opts in or URL is not the spike dummy (needs product rule in spec).
C. moshi-talk tool lane: optional --with-tool-lane that uses HTTP bridge like panel (or document CLI as probe-only).
D. Integration test: panel path or bridge route asserts TOOL: task_status {"task_id":"..."} executed (broker already wired; strengthen regression).
E. Live G7: operator-run probe only when user asks — moshi-probe --record, evidence-register row.

Rules:
- Integration wiring audit before marking complete.
- One micro-task per turn; targeted pytest after behavior change.
- No git commit unless user asks.
- Do not rerun full RAG audit from scratch unless code touched the bridge/Moshi path.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of 2026-11-15 Moshi RAG audit chat)

- **Last chat:** Full Moshi-RAG wiring audit; fixed LLM endpoint preflight (`rag_llm_reachable`, `moshi_rag_llm_unreachable`).
- **Verdict:** Core pipeline wired including ML-T4 via `_BridgeToolBroker`; moshi-rag still operator env + optional reference encoder + live proof.
- **Done this chat:** Traced panel → Moshi → bridge → runner; added LLM GET preflight before q8 spawn; tests + spec C2 line; 213 pytest on listed modules.
- **Open next:** Child env from config (A), REFERENCE_ENCODER preflight policy (B), CLI tool lane (C), broker integration test (D), live G7 (E, operator).
- **Do not redo:** Re-audit broker attachment; re-claim ML-T4 unwired without reading `voice_panel_controller._BridgeToolBroker`.
- **Files changed:** `src/hive_planner/voice_moshi_server.py`, `src/hive_planner/voice_moshi.py`, `tests/test_voice_moshi_server.py`, `docs/specs/Voice_Bot/spec.md`, this handoff.
- **Blocked:** Live Moshi/G7 and real REFERENCE_ENCODER + LLM services unless operator starts them and exports env.
- **First action:** Ask user which micro-task (A–E) or run live panel test with session15h env block if they want end-to-end proof.

## Supersedes

- `docs/specs/Voice_Bot/next-cursor-prompt-pipe-moshi-rag-wiring.md` — broker gap and "202 passed / task A wire broker" items are stale; use this file for the next chat.