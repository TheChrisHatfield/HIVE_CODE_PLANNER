# Cursor paste — Voice_Bot Moshi mic + real RAG env (post–session 26, 2026-11-16)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
CONTINUE Voice_Bot — Moshi mic autostart + real moshi_rag_env (session 26)

Last chat: 2026-11-16 — fixed moshi_unavailable root cause, stub→production RAG config, operator scripts; real encoder/LLM still down on this host.
Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-voice-moshi-rag-2026-11-16-session26.md — this handoff.
2. docs/specs/Voice_Bot/operator-moshi-rag-env.md — Profile A (loopback) vs B (RunPod hybrid).
3. docs/specs/Voice_Bot/cursor-g7-runpod-handoff.md — encoder :8011, vLLM :8002, Moshi :8998 launch recipes.
4. docs/specs/Voice_Bot/moshi-rag-env-production.example.json — canonical moshi_rag_env shape.
5. .hive/voice-bot/config.json — live operator config (gitignored).
6. src/hive_planner/voice_moshi.py — listen/call gate, preflight refusal codes.
7. src/hive_planner/voice_moshi_server.py — moshi_child_env, SERVER.ensure, reachability probes.
8. scripts/start_moshi_reference_encoder.ps1, scripts/start_moshi_rag_llm.ps1 — operator start (encoder uses stubs+xformers shim on PYTHONPATH).

Verdict (this host, end session 26):
- moshi_unavailable: FIXED for Hive launcher — C:\Users\YoDaddy\AppData\Roaming\HivePlanner\config.json python_executable set to py -3.11 (was Python313 without moshi).
- q8 Moshi autostart: PROVEN earlier — moshi_call_gate None ~64s with stub RAG env; SERVER child + handshake OK.
- Production moshi_rag_env: IN CONFIG — 8011 encoder, 8002 LLM, Qwen/Qwen2.5-3B-Instruct (not stub :8009).
- Reference encoder :8011: FAIL local — server_conditioner OOM on Tesla T10 GPU 1 (~15.24 GiB allocated loading bf16 weights).
- RAG LLM :8002: FAIL local — vLLM not installed in py -3.11; start_moshi_rag_llm.ps1 exits with install/RunPod instructions.
- Ports (verify each session): 8009 stub llm_stub.py still running (orphan, not in config); 8011/8002/8998 not listening at handoff time.
- RunPod: list-pods empty; list-endpoints empty — no remote RAG stack up.
- Scheduled: HIVE_Moshi_Reference_Encoder (logon); HIVE_Moshi_LLM_Stub removed.

Live config snapshot (moshi_rag_env):
REFERENCE_ENCODER_URL http://127.0.0.1:8011
LLM_BASE_URL http://127.0.0.1:8002/v1
LLM_API_KEY dummy
LLM_MODEL_NAME Qwen/Qwen2.5-3B-Instruct
PYTHONPATH moshi-q8-spike\stubs; moshi-rag-src\moshi
gpu_index null in config (was 0 earlier in chat — confirm pin for q8 child)

Pick one micro-task (user must choose if unclear):
A. RunPod hybrid (recommended on T10): start pod per cursor-g7-runpod-handoff.md; point moshi_rag_env REFERENCE_ENCODER_URL and LLM_BASE_URL at https://<POD_ID>-8011.proxy.runpod.net and ...-8002.../v1; keep moshi_url loopback 8998 + q8 autostart local.
B. Install vLLM on Windows + free GPU 1; retry encoder script after killing GPU hogs; likely still OOM — document or abandon local Profile A.
C. Temporary dev fallback: revert moshi_rag_env to stub :8009 for mic connect only (not real RAG) — operator choice, do not ship in deploy pack.
D. E2 docs: wire operator-moshi-rag-env.md into deployment-gaps / launcher Voice card help text.
E. Live proof: encoder+LLM up → py -3.11 autostart_gate_check or moshi_call_gate → mic panel.

Preflight one-liner:
py -3.11 -c "import json; from hive_planner.voice_moshi_server import reference_encoder_reachable,rag_llm_reachable,q8_missing_env; e=json.load(open('.hive/voice-bot/config.json'))['moshi_rag_env']; print(q8_missing_env(e), reference_encoder_reachable(e), rag_llm_reachable(e))"

Rules: one micro-task per turn; integration wiring audit before complete; no git commit unless asked; do not re-diagnose moshi_unavailable on 3.13 unless config regressed.

Do not redo: manual serve_q8.py with missing LLM_BASE_URL; pointing REFERENCE_ENCODER_URL at 9010 (Logitech); claiming mic works without encoder+LLM preflight pass with current config.

Blocked: Real RAG on 2×16GB T10 without RunPod or major offload; vLLM absence on host.

First action: get-pod / user auth RunPod → bring encoder+LLM up OR user picks C for stub dev; then run preflight one-liner until encoder+llm True; then moshi_call_gate test and mic.
```

## CONTINUE (end of session 26)

- **Last chat:** User hit `moshi_unavailable` on mic panel; traced Python 3.13 launcher vs py -3.11; manual Moshi on 8998; permanent autostart path + stub logon task; user asked real encoder/LLM config and status handoff.
- **Verdict:** **Launcher + autostart wiring OK**; **production RAG endpoints configured but not reachable** on this machine.
- **Done this chat:** HivePlanner `python_executable` → `py -3.11`; `.hive/voice-bot/config.json` moshi_rag_env production URLs; removed stub from config; docs `operator-moshi-rag-env.md`, example JSON; scripts `start_moshi_reference_encoder.ps1`, `start_moshi_rag_llm.ps1`; scheduled `HIVE_Moshi_Reference_Encoder`; encoder start attempted (OOM GPU1).
- **Open next:** **A RunPod hybrid** unless user picks B/C; then live gate + mic proof.
- **Files changed:** Roaming `HivePlanner/config.json`, `.hive/voice-bot/config.json`, `docs/specs/Voice_Bot/operator-moshi-rag-env.md`, `docs/specs/Voice_Bot/moshi-rag-env-production.example.json`, `scripts/start_moshi_reference_encoder.ps1`, `scripts/start_moshi_rag_llm.ps1`, this handoff. No repo src/ edits.
- **First action:** Paste block into new chat; default **A**.