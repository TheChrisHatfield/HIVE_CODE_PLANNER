# Cursor paste — Voice_Bot Moshi mic + real RAG env (post–session 27, 2026-11-16)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
CONTINUE Voice_Bot — Moshi mic + local RAG stack on 2×T10 (session 27)

Last chat: 2026-11-16 — encoder :8011 up (patched moshi-rag-src), vLLM 1.5B on WSL :8002, moshi_call_gate None ~210s; mic panel not live-tested.
Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-voice-moshi-rag-2026-11-16-session27.md — this handoff.
2. docs/specs/Voice_Bot/operator-moshi-rag-env.md — Profile A (loopback) vs B (RunPod hybrid).
3. docs/specs/Voice_Bot/next-cursor-prompt-voice-moshi-rag-2026-11-16-session26.md — prior session context.
4. .hive/voice-bot/config.json — live operator config (gitignored).
5. src/hive_planner/voice_moshi.py, voice_moshi_server.py — gates + reachability probes.
6. External patches (not in Hive repo): D:\DRIVE_DOWNLOADS\moshi-rag-src\moshi\moshi\server_conditioner.py, conditioners\arc_encoder.py (.orig_session27 backups beside each).
7. WSL vLLM: /home/yodaddy/hive-vllm (vllm==0.8.5, transformers==4.51.3, torch 2.6+cu124).

Verdict (this host, end session 27):
- Preflight (verify each session): py -3.11 one-liner → expect [] True True when encoder+LLM up.
- moshi_call_gate: PROVEN once → GATE: None (~210s) with encoder+WSL vLLM+production moshi_rag_env URLs.
- Reference encoder :8011: WORKS on cuda:1 after Session 27 patches (~11.8 GiB on GPU 1).
- RAG LLM :8002: WORKS via WSL vLLM on cuda:0, Qwen/Qwen2.5-1.5B-Instruct, gpu-memory-utilization 0.3 (dev shrink; not production 3B).
- q8 Moshi :8998: autostart child + handshake OK at gate time; do not assume still running after reboot/shell close.
- Native Windows vLLM: no wheel — use WSL or RunPod.
- C: was 0 GB mid-session (ENOSPC); user freed ~151 GB — no H: move required.
- RunPod: not used this session.

Live config snapshot (moshi_rag_env):
REFERENCE_ENCODER_URL http://127.0.0.1:8011
LLM_BASE_URL http://127.0.0.1:8002/v1
LLM_API_KEY dummy
LLM_MODEL_NAME Qwen/Qwen2.5-1.5B-Instruct  ← dev; example JSON still 3B
PYTHONPATH D:\DRIVE_DOWNLOADS\moshi-q8-spike\stubs;D:\DRIVE_DOWNLOADS\moshi-rag-src\moshi
gpu_index null in config (q8 child uses GPU 0; encoder script cuda:1; vLLM CUDA_VISIBLE_DEVICES=0)

Session 27 encoder fixes (external moshi-rag-src):
- server_conditioner.py: byte-range safetensors read for conditioner keys only (avoids Windows load_file AV on 15 GB checkpoint).
- arc_encoder.py: fp16 embedder/bridge, load_weights via CPU then cast fp16; autocast bfloat16→float16 for T10 sm_75.

Operator restart (after reboot — ports die with shells):
Encoder (Windows py -3.11):
  powershell -ExecutionPolicy Bypass -File scripts\start_moshi_reference_encoder.ps1
RAG LLM (WSL):
  wsl -e env CUDA_VISIBLE_DEVICES=0 /home/yodaddy/hive-vllm/bin/vllm serve Qwen/Qwen2.5-1.5B-Instruct --host 127.0.0.1 --port 8002 --api-key dummy --gpu-memory-utilization 0.3 --max-model-len 4096 --dtype half
If vLLM JSONDecodeError on config: rm -rf /home/yodaddy/.cache/huggingface/hub/models--Qwen--Qwen2.5-1.5B-Instruct and re-run.
If WSL wedged: wsl --shutdown (may take several minutes) then relaunch vLLM.

Pick one micro-task (user must choose if unclear):
A. Live mic panel proof — launcher Voice card → connect mic; confirm audio + RAG path (E).
B. Operator docs/scripts — WSL vLLM start script, Session 27 patch notes in operator-moshi-rag-env.md (D).
C. Return to production 3B LLM — RunPod hybrid or GPU budget change; update LLM_MODEL_NAME + vLLM flags (user choice).
D. Persist services — scheduled tasks / logon for encoder + WSL vLLM wrapper.
E. Handoff hygiene — export session-27 patches into a tracked fork or patch file under docs/specs/Voice_Bot/.

Preflight one-liner:
py -3.11 -c "import json; from hive_planner.voice_moshi_server import reference_encoder_reachable,rag_llm_reachable,q8_missing_env; e=json.load(open('.hive/voice-bot/config.json'))['moshi_rag_env']; print(q8_missing_env(e), reference_encoder_reachable(e), rag_llm_reachable(e))"

Gate one-liner:
py -3.11 -c "import json; from hive_planner.voice_moshi import moshi_call_gate; cfg=json.load(open('.hive/voice-bot/config.json')); print(moshi_call_gate(type('C',(),{'__getattr__':lambda s,k: cfg.get(k)})()))"

Rules: one micro-task per turn; integration wiring audit before complete; no git commit unless asked; external moshi-rag-src edits are operator-local until promoted to a fork/patch doc.

Do not redo: full 15 GB load_file on Windows encoder; bf16 ARC load on 16 GB T10 without fp16; claiming mic works without fresh preflight True True + gate None same session.

Blocked / caveats: 3B vLLM + q8 on same 16 GB GPU 0 without RunPod or smaller LLM; mic UI not validated in session 27.

First action: run preflight; if False restart encoder/vLLM per above; default micro-task A (live mic proof).
```

## CONTINUE (end of session 27)

- **Last chat:** User chose local path B→WSL vLLM→encoder debug fp16; C: ENOSPC then freed; no H: migration.
- **Verdict:** **Loopback RAG preflight + call gate pass**; **mic panel still open**.
- **Done:** WSL `~/hive-vllm` with vllm 0.8.5; encoder+LLM reachable; `moshi_call_gate` None; `.hive/voice-bot/config.json` LLM 1.5B; moshi-rag-src Session 27 patches + `.orig_session27` backups.
- **Open next:** **A live mic proof**; document WSL/encoder restart (B/D); optional 3B/RunPod (C).
- **Files changed (Hive repo):** `.hive/voice-bot/config.json` (gitignored), `docs/specs/Voice_Bot/next-cursor-prompt-voice-moshi-rag-2026-11-16-session27.md`. External: `moshi-rag-src` two Python files only.
- **First action:** Paste block into new chat; verify preflight; **A** mic panel.