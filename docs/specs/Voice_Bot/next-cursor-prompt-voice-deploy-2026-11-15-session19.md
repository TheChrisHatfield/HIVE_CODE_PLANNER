# Cursor paste — Voice_Bot deploy + moshi_rag_env tests (post–session 19, 2026-11-15)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot deploy + Moshi-RAG follow-up: q8 on this host; UI→pipe audit done; moshi_rag_env (E) in code; E1 tests landed — operator docs/config + live proof still open. Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-voice-deploy-2026-11-15-session19.md — this handoff (CONTINUE at bottom).
2. docs/specs/Voice_Bot/next-cursor-prompt-voice-deploy-2026-11-15-session18.md — deploy audit + E code context.
3. docs/specs/Voice_Bot/spec.md — R30, R36–R37, OD-1/E (moshi_rag_env), q8 autostart, deployment readiness.
4. docs/specs/Voice_Bot/next-cursor-prompt-moshi-rag-2026-11-15-session17.md — D1 encoder preflight (wiring detail).
5. tests/test_voice_moshi_server.py — E1 tests (moshi_child_env, ensure(env=), gate with config-only RAG env).
6. src/hive_planner/voice_bot.py — VoiceBotConfig, MOSHI_RAG_ENV_NAMES.
7. src/hive_planner/voice_moshi_server.py — moshi_child_env, preflight, MoshiServerProcess.ensure(env=).
8. src/hive_planner/voice_moshi.py — _listen_gate merged env for preflight + spawn.
9. src/hive_planner/launcher/voice_panel_controller.py — bridge manual start; mic → moshi_call_gate → spoken submit.
10. scripts/moshi_q8_server.py — q8 child launcher.

Prior verdict (cumulative):
- QUANTIZED: four q8 keys in `.hive/voice-bot/config.json` → `scripts/moshi_q8_server.py` + `model.q8.safetensors` (523 I8 tensors on this host). Missing keys → bare `python -m moshi.server` (bf16).
- USER FLOW: Open project → ⋯ → Start bridge (manual) → mic → Moshi call → STT → `/v1/submit/spoken` → ACP. Hang-up ends call.
- WIRED: Panel → call gate → q8 autostart → bridge spoken path → task runner; `moshi_live_call` skips second listen gate.
- E (config): optional `moshi_rag_env` map; `moshi_child_env()` merges inherited env + config; same env for preflight and Popen.
- E1 (done session 19): seven pytest cases in `test_voice_moshi_server.py` — overlay, blank/null, config validation, `ensure(env=)`, gate passes with config-only RAG env when process env empty, gate refuses when config omits required name.
- DEPLOYMENT NOT READY: operator `.hive/voice-bot/config.json` still has no `moshi_rag_env`; deploy-pack lacks template; bridge not auto-started; Hive does not start encoder/LLM; real RAG round-trip unproven; `edits_enabled`/checklist/pack gaps per session 18.

Example moshi_rag_env (add to `.hive/voice-bot/config.json`; paths/URLs must match the target machine — no secrets in git/pack):
"moshi_rag_env": {
  "PYTHONPATH": "D:\\DRIVE_DOWNLOADS\\HIVE_CODE_PLANNER\\src;D:\\DRIVE_DOWNLOADS\\moshi-q8-spike\\stubs;D:\\DRIVE_DOWNLOADS\\moshi-rag-src\\moshi",
  "NO_TORCH_COMPILE": "1",
  "NO_CUDA_GRAPH": "1",
  "REFERENCE_ENCODER_URL": "http://127.0.0.1:8001",
  "LLM_BASE_URL": "http://127.0.0.1:8009/v1",
  "LLM_API_KEY": "unused-spike",
  "LLM_MODEL_NAME": "stub"
}
Encoder and LLM must be listening before mic call or preflight refuses (`moshi_rag_encoder_unreachable` / `moshi_rag_llm_unreachable` / `moshi_rag_env_missing`).

Tests gate (after E1):
py -3.11 -m pytest tests/test_voice_moshi_server.py tests/test_voice_moshi.py tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_bot_bridge.py tests/test_voice_panel_controller.py tests/test_moshi_q8_share.py tests/test_voice_bot_config.py -q
Expect: 243 passed (2026-11-15 session 19).

Pick one micro-task (user must choose if unclear):
E2. Operator: document `moshi_rag_env` in deployment-gaps.md or INSTALL.md; optional `config.json.example` snippet in deploy pack (no secrets, placeholder paths).
E3. Auto-start bridge when Moshi call starts (product decision).
E4. Live panel: real encoder + LLM + full duplex utterance → task (G7 audio+RAG proof).
E5. Gate `edits_enabled` until operator checklist signed.
E6. Pack: ship q8 path checklist (weights stay external).

Rules: one micro-task per turn; integration wiring audit before complete; no git commit unless asked; do not re-run full deploy audit from scratch unless regressing.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of session 19 — E1 tests)

- **Last chat:** User pasted session 18 handoff; agent ran **E1** (`moshi_rag_env` test coverage). User asked for next-chat handoff prompt.
- **Verdict:** **E1 closed** — config overlay, spawn `env=`, and listen-gate integration for config-only RAG env are tested. **Production for a normal user is still not ready** until operator fills `moshi_rag_env`, runs encoder/LLM, and completes docs/pack/live proof.
- **Done this chat:** Added 7 tests in `tests/test_voice_moshi_server.py`; full Moshi gate command **243 passed**; wrote this handoff (`session19`).
- **Open next:** **E2** (operator docs + deploy-pack example) unless user picks E3–E6.
- **Do not redo:** Full holistic deploy audit; re-claim q8 quantization; re-implement E1; D1 encoder preflight from scratch.
- **Files changed (session 19):** `tests/test_voice_moshi_server.py`, `docs/specs/Voice_Bot/next-cursor-prompt-voice-deploy-2026-11-15-session19.md`. No `config.json` change (gitignored).
- **Blocked:** Live MoshiRAG needs operator-run `server_conditioner` + LLM; bridge still manual from launcher ⋯ menu.
- **First action:** Paste block into new chat; default micro-task **E2**.

## Supersedes

- `docs/specs/Voice_Bot/next-cursor-prompt-voice-deploy-2026-11-15-session18.md` for **next chat paste** — session 18 remains context for deploy audit + E code.
- Session 17 handoff remains authoritative for D1 encoder preflight detail.