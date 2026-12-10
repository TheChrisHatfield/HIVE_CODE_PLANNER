# Cursor paste — Moshi RAG wiring audit + encoder preflight (post–session 17, 2026-11-15)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot Moshi-RAG follow-up: encoder preflight landed (D1); env inherit, PYTHONPATH, live G7 still open. Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/spec.md — OD-1, q8 keys, moshi_rag_env_missing, moshi_rag_encoder_unreachable, moshi_rag_llm_unreachable, R36, R37, D1.
2. docs/specs/Voice_Bot/next-cursor-prompt-moshi-rag-2026-11-15-session17.md — this handoff (CONTINUE at bottom).
3. src/hive_planner/voice_moshi_server.py — q8_missing_env, reference_encoder_reachable, rag_llm_reachable, MoshiServerProcess.
4. src/hive_planner/voice_moshi.py — _listen_gate, MOSHI_SPOKEN, moshi_call_gate.
5. src/hive_planner/launcher/voice_panel_controller.py — _start_moshi_call, _BridgeToolBroker, _on_moshi_utterance.
6. scripts/moshi_q8_server.py — child launcher; needs operator PYTHONPATH + env.

Prior chat verdict (session 17 — wiring audit + D1 encoder preflight):
- WIRED (no code errors found): Panel mic → moshi_call_gate → talk() + _BridgeToolBroker → POST /v1/moshi/tool-line → bridge MoshiToolBroker → VoiceTaskRunner. q8 autostart → scripts/moshi_q8_server.py when four config keys set. Preflight order: q8_missing_env → reference_encoder_reachable → rag_llm_reachable → spawn.
- NEW (D1): `reference_encoder_reachable` + refusal `moshi_rag_encoder_unreachable` + spoken line in MOSHI_SPOKEN. Any HTTP status on REFERENCE_ENCODER_URL = OK; connection failure refuses before LLM probe and before child.
- REGRESSION NOTE: spike env `REFERENCE_ENCODER_URL=http://127.0.0.1:9` now fails preflight (was intentionally dummy in session 15h/16). Operator must run `moshi.moshi.server_conditioner` (or stub listening on that port) for q8 autostart to pass.
- NOT WIRED / OPEN: Hive never starts the reference encoder service (operator-only). PYTHONPATH for moshi-rag not checked pre-spawn. RAG env not in config.json — child inherits parent os.environ only. Moshi-RAG retrieval is upstream LLM, not Hive cartridge/embedding index. CLI moshi-talk has no tool_broker.
- Hive voice context: tool lane exposes get_context_snapshot / task_diff; not MoshiRAG document retrieval.

Tests gate (session 17, after D1):
py -3.11 -m pytest tests/test_voice_moshi_server.py tests/test_voice_moshi.py tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_bot_bridge.py tests/test_voice_panel_controller.py tests/test_moshi_q8_share.py -q
→ 196 passed (~2 min).

Operator env (same shell as Hive / panel; encoder URL must answer HTTP now):
$env:PYTHONPATH='D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER\src;D:\DRIVE_DOWNLOADS\moshi-q8-spike\stubs;D:\DRIVE_DOWNLOADS\moshi-rag-src\moshi'
$env:NO_TORCH_COMPILE='1'; $env:NO_CUDA_GRAPH='1'
$env:REFERENCE_ENCODER_URL='http://127.0.0.1:8001'   # must be listening — not :9
$env:LLM_BASE_URL='http://127.0.0.1:8009/v1'
$env:LLM_API_KEY='unused-spike'; $env:LLM_MODEL_NAME='stub'
(llm_stub.py on 8009 + reference encoder or HTTP stub on REFERENCE_ENCODER_URL.)

Live config (.hive/voice-bot/config.json, gitignored): moshi_autostart true, four q8 paths under D:\DRIVE_DOWNLOADS\..., stt_provider faster-whisper, audio_enabled true; no RAG keys in file.

Known gap (15h): _on_moshi_utterance → submit_spoken may still race second listen gate while live call holds slot — see session15h; fix F still open unless already closed in code (grep moshi_live_call).

Pick one micro-task (user must choose if unclear):
A. Child env from config: `.hive/voice-bot/rag-env.json` or optional keys merged into Popen env (spec + impact packet first); default stay inherit.
B. PYTHONPATH / moshi import preflight before q8 spawn (refuse code + spoken line).
C. moshi-talk --with-tool-lane or document CLI as probe-only.
E. Live G7: moshi-probe --record / panel duplex with real encoder + LLM + evidence row (operator).
F. Fix 15h utterance/slot gap if still present (moshi_live_call path).
G. Optional: start or document operator workflow for server_conditioner alongside q8 autostart (product decision — Hive may document, not auto-start, unless spec says otherwise).

Rules: one micro-task per turn; integration wiring audit before complete; no git commit unless asked; do not re-audit broker attachment or re-claim ML-T4 unwired without reading voice_panel_controller._BridgeToolBroker.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of session 17 — RAG audit + encoder preflight chat)

- **Last chat:** Holistic Moshi-RAG vs Voice_Bot wiring audit; implemented D1 REFERENCE_ENCODER_URL preflight; user asked for next-chat handoff.
- **Verdict:** Core voice bridge + q8 gate wired; RAG stack is operator-managed (encoder service, LLM, PYTHONPATH). D1 closes the “set but dead encoder” gap. Live retrieval round-trip and G7 still unproven.
- **Done this chat:** Full trace panel→bridge→runner; gap list (encoder lifecycle, PYTHONPATH, config env, no cartridge RAG); `reference_encoder_reachable`, `moshi_rag_encoder_unreachable`; spec D1 line; tests updated; **196 pytest** on Moshi/bridge/panel/q8 modules.
- **Open next:** User pick **A** (rag-env.json), **B** (PYTHONPATH preflight), **C** (CLI tool lane), **E** (live G7), **F** (15h utterance), or **G** (conditioner operator story).
- **Do not redo:** Full wiring audit from scratch; broker unwired claim; option D broker tests (already covered); re-implement D1 unless regressing.
- **Files changed (this session, RAG D1):** `src/hive_planner/voice_moshi_server.py`, `src/hive_planner/voice_moshi.py`, `tests/test_voice_moshi_server.py`, `docs/specs/Voice_Bot/spec.md`, this handoff.
- **Blocked:** End-to-end MoshiRAG knowledge injection without operator-run reference encoder + LLM; dummy `:9` encoder URL no longer valid for autostart preflight.
- **First action:** Paste block above into new chat; ask user which micro-task **A/B/C/E/F/G** or run live panel with listening encoder + stub LLM if they want proof.

## Supersedes

- `docs/specs/Voice_Bot/next-cursor-prompt-moshi-rag-2026-11-15-session16.md` — B (encoder preflight) done as D1; session 16 stub `:9` encoder note is stale; use **this file** for the next chat paste block.
- `docs/specs/Voice_Bot/next-cursor-prompt-moshi-rag-wiring-2026-11-15.md` — historical; use session 17 for current state.