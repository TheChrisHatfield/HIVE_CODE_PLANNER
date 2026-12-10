# Cursor paste — Voice_Bot deploy audit + moshi_rag_env (post–session 18, 2026-11-15)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot deploy + Moshi-RAG follow-up: q8 quantization confirmed on this host; holistic UI→pipe audit done; option E (moshi_rag_env in config) landed in code — tests + operator config still open. Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-voice-deploy-2026-11-15-session18.md — this handoff (CONTINUE at bottom).
2. docs/specs/Voice_Bot/spec.md — R30, R36–R37, OD-1/E (moshi_rag_env), q8 autostart, deployment readiness.
3. docs/specs/Voice_Bot/next-cursor-prompt-moshi-rag-2026-11-15-session17.md — D1 encoder preflight (still current for wiring).
4. src/hive_planner/voice_bot.py — VoiceBotConfig, MOSHI_RAG_ENV_NAMES, moshi_rag_env validation.
5. src/hive_planner/voice_moshi_server.py — moshi_child_env, preflight probes, MoshiServerProcess.ensure(env=).
6. src/hive_planner/voice_moshi.py — _listen_gate uses merged env for preflight + spawn.
7. src/hive_planner/launcher/voice_panel_controller.py — user path: menu starts bridge manually; mic → moshi_call_gate → talk → utterance → /v1/submit/spoken.
8. scripts/moshi_q8_server.py — quantized checkpoint child (--q8 model.q8.safetensors).

Prior chat verdict (session 18 — production pipeline audit):
- QUANTIZED (double-confirmed on this host): four q8 keys in .hive/voice-bot/config.json → Hive spawns scripts/moshi_q8_server.py with --q8 D:\DRIVE_DOWNLOADS\POD_BACKUPS\irfh4yaasw-q8\model.q8.safetensors. Header: 523 I8 tensors (~10 GB of 12.2 GB), config.local.json has "quantize": true. Without all four q8 keys, fallback is bare python -m moshi.server (bf16), not quantized.
- USER FLOW (traditional): Open project → ⋯ menu → confirm Start bridge (manual) → mic → Connecting… → Moshi call → utterances → STT (faster-whisper) → /v1/submit/spoken → ACP task. Hang-up ends call. Moshi 0x02 = approval replies only. Typed submit via side button.
- WIRED (code): Panel→call gate→q8 autostart→bridge spoken path→task runner; moshi_live_call skips second listen gate (15i). 265 pytest on Moshi/bridge/panel/q8 suite passed in audit run (2026-11-15).
- NEW (E, partial): optional config key `moshi_rag_env` (map of allowed names → strings). `moshi_child_env()` merges inherited os.environ with config; same env for preflight + Popen. Spec R37 OD-1 updated. No dedicated tests yet for config-supplied env passing spawn; operator .hive/voice-bot/config.json does not include moshi_rag_env yet.
- DEPLOYMENT NOT READY for normal end-user: (1) RAG env was empty at User/Machine level — fixed in code path only once config is filled; (2) bridge not auto-started; (3) Hive never starts server_conditioner or LLM — operator must; (4) last moshi-server.log used stub LLM on :8009 — real RAG round-trip unproven; (5) edits_enabled true but operator-production-checklist.md unsigned; (6) deploy-pack has no q8 paths or moshi_rag_env template.

Example moshi_rag_env for operator (add to .hive/voice-bot/config.json; values must match this machine):
"moshi_rag_env": {
  "PYTHONPATH": "D:\\DRIVE_DOWNLOADS\\HIVE_CODE_PLANNER\\src;D:\\DRIVE_DOWNLOADS\\moshi-q8-spike\\stubs;D:\\DRIVE_DOWNLOADS\\moshi-rag-src\\moshi",
  "NO_TORCH_COMPILE": "1",
  "NO_CUDA_GRAPH": "1",
  "REFERENCE_ENCODER_URL": "http://127.0.0.1:8001",
  "LLM_BASE_URL": "http://127.0.0.1:8009/v1",
  "LLM_API_KEY": "unused-spike",
  "LLM_MODEL_NAME": "stub"
}
Encoder and LLM must be listening before mic call or preflight refuses (encoder_unreachable / llm_unreachable / env_missing).

Tests gate (session 18, after E code drop):
py -3.11 -m pytest tests/test_voice_moshi_server.py tests/test_voice_moshi.py tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_bot_bridge.py tests/test_voice_panel_controller.py tests/test_moshi_q8_share.py tests/test_voice_bot_config.py -q

Pick one micro-task (user must choose if unclear):
E1. Tests: moshi_child_env overlay; gate passes with moshi_rag_env when process env empty; ensure() receives env= to fake Popen.
E2. Operator: document moshi_rag_env in deployment-gaps.md or INSTALL.md; optional example in deploy pack (no secrets).
E3. Auto-start bridge when Moshi call starts (product decision).
E4. Live panel: real encoder + LLM + full duplex utterance → task (G7 audio+RAG proof).
E5. Gate edits_enabled until operator checklist signed.
E6. Pack: ship q8 path checklist (weights stay external).

Rules: one micro-task per turn; integration wiring audit before complete; no git commit unless asked; do not re-run full deploy audit from scratch unless regressing.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of session 18 — deploy audit + moshi_rag_env)

- **Last chat:** User asked holistic Voice_Bot + Moshi-RAG audit (quantized model, UI→deployment alignment). User then asked for next-chat handoff.
- **Verdict:** This host is configured for **q8 int8** Moshi when the four q8 paths are set. Code plumbing for voice is wired and heavily tested. **Production for a normal user is not ready** until bridge workflow, RAG services, and `moshi_rag_env` in config are operator-complete; real RAG was only proven with stubs in logs.
- **Done this chat:** Full codebase trace; safetensors dtype proof; deployment gap table; spec E for `moshi_rag_env`; `VoiceBotConfig.moshi_rag_env`, `moshi_child_env()`, `_listen_gate` + `MoshiServerProcess.ensure(env=)`; audit **265** pytest (full Moshi suite); targeted **69** pytest after E code.
- **Open next:** User pick **E1** (tests), **E2** (docs/example config), **E3** (bridge auto-start), **E4** (live proof), **E5** (edits latch vs checklist), **E6** (pack).
- **Do not redo:** Full holistic audit unless asked; re-claim quantization (already confirmed); re-implement D1 encoder preflight; session 17 wiring audit from scratch.
- **Files changed (session 18):** `docs/specs/Voice_Bot/spec.md`, `src/hive_planner/voice_bot.py`, `src/hive_planner/voice_moshi_server.py`, `src/hive_planner/voice_moshi.py`, this handoff. (No tests added for E yet; no config.json change — gitignored.)
- **Blocked:** End-to-end MoshiRAG without operator-run `moshi.moshi.server_conditioner` + LLM; bridge must be started from launcher menu before spoken tasks.
- **First action:** Paste block into new chat; default micro-task **E1** (tests) + **E2** (populate operator example) unless user picks otherwise.

## Supersedes

- `docs/specs/Voice_Bot/next-cursor-prompt-moshi-rag-2026-11-15-session17.md` for **deploy/quantization/user-flow** state — session 17 remains authoritative for D1 encoder preflight detail; session 18 adds deploy audit + E.
- `docs/specs/Voice_Bot/cursor-handoff-2026-11-15-voice-deploy-review.md` — superseded for “next chat paste” by this file if present.