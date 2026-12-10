# Cursor paste — Voice_Bot launcher prestart + dual-GPU RAG (post–session 29, 2026-11-16)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
CONTINUE Voice_Bot — launcher Moshi prestart + dual-GPU RAG (session 29)

Last chat: 2026-11-16 — live mic partial success; pinned STT downloaded; Moshi autostart at launcher open (code); websocket keepalive 60s; WSL LLM move to GPU 1 failed (encoder already ~11.8 GiB on cuda:1).
Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-voice-moshi-rag-2026-11-16-session29.md — this handoff.
2. docs/specs/Voice_Bot/next-cursor-prompt-voice-moshi-rag-2026-11-16-session28.md — active_project + first live gate.
3. docs/specs/Voice_Bot/operator-moshi-rag-env.md — Profile A; **needs dual-GPU WSL LLM section** (open).
4. .hive/voice-bot/config.json — live operator config (gitignored).
5. src/hive_planner/launcher/app.py — calls `voice_controller.prestart_moshi()` after panel build.
6. src/hive_planner/launcher/voice_panel_controller.py — `prestart_moshi()` (daemon thread, same listen gate as mic).
7. src/hive_planner/voice_moshi_server.py — `SERVER.ensure` serialized by lock; q8 child log `.hive/voice-bot/moshi-server.log`.
8. src/hive_planner/voice_moshi.py — `MOSHI_PING_TIMEOUT_S = 60` on websocket connect (was default 20s → 1011 keepalive).

Verdict (this host, end session 29):
- **Code shipped (Hive repo):** Launcher **prestarts** local q8 Moshi when `voice_layer=moshi` and `moshi_autostart=true` (~50s to :8998 in one live launch, no mic press). `tests/test_voice_moshi_prestart.py` + `test_voice_moshi_keepalive.py`. Spec bullet in `docs/specs/Voice_Bot/spec.md`.
- **`stt_model_missing` fixed (operator cache, not code):** Pinned `Systran/faster-whisper-base.en` @ `3d3d5dee…` was absent from HF cache; downloaded once. `resolve_pinned_model_dir()` now returns snapshot path (re-verify after cache wipe).
- **Live mic (session 29):** User heard audio spurts; then `stt_model_missing` (before STT download); later `moshi_unavailable` when :8998 down; after prestart, call connected but **client died** with `websockets` **1011 keepalive ping timeout** while server log showed **0.5–0.8s batched steps** and a **~21s stall** (19:37:01–19:37:22). Server buffered user text "Can you hear me?"; slot released on disconnect.
- **Root cause of stalls / 1011:** **GPU 0 contention** — q8 Moshi (~16 GiB) + WSL vLLM 1.5B both on **Windows GPU 0** (`CUDA_VISIBLE_DEVICES=0` in old operator recipe). Keepalive fix widens client tolerance; does not speed inference.
- **Dual-GPU attempt:** User asked to use **both T10 cards**. Encoder stays **cuda:1** :8011 (~11.8 GiB). Moving **1.5B vLLM to WSL GPU 1** failed: `ValueError: No available memory for the cache blocks` at `gpu_memory_utilization=0.25` (only ~5.6 GiB free beside encoder). Retry `0.32` + `--enforce-eager` did not bring :8002 up in follow-up check.
- **Launcher `active_project`:** Still `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER` (session 28 fix holds). Backup: `C:\Users\YoDaddy\AppData\Roaming\HivePlanner\config.json.bak_session28`.
- **Preflight at handoff write:** `[] True False` — encoder :8011 up; **RAG LLM :8002 down**; **Moshi :8998 down** (restart launcher to prestart, or start stack below).

CUDA map (Windows, unchanged):
- **cuda:0** — q8 Moshi child (`scripts/moshi_q8_server.py`, Hive prestart).
- **cuda:1** — reference encoder `server_conditioner` :8011; **target** for WSL reference LLM when co-located (tight VRAM).

Confirm launcher project (must print Hive repo):
py -3.11 -c "from hive_planner.launcher.config import load_config; print(load_config().active_project)"

Preflight one-liner:
py -3.11 -c "import json; from hive_planner.voice_moshi_server import reference_encoder_reachable,rag_llm_reachable,q8_missing_env; e=json.load(open('.hive/voice-bot/config.json'))['moshi_rag_env']; print(q8_missing_env(e), reference_encoder_reachable(e), rag_llm_reachable(e))"

STT pin one-liner:
py -3.11 -c "from hive_planner.voice_stt import resolve_pinned_model_dir; print(resolve_pinned_model_dir())"

Operator stack — dual-GPU goal (order matters):
1. Encoder (if down): powershell -ExecutionPolicy Bypass -File scripts\start_moshi_reference_encoder.ps1
2. **Reference LLM on GPU 1** (pick one; document winner in operator-moshi-rag-env.md):
   - **Try A (smaller, fits beside encoder):** wsl -e env CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=1 /home/yodaddy/hive-vllm/bin/vllm serve Qwen/Qwen2.5-0.5B-Instruct --host 127.0.0.1 --port 8002 --api-key dummy --gpu-memory-utilization 0.22 --max-model-len 2048 --dtype half --enforce-eager
   - **Try B (1.5B on GPU 1):** only if encoder VRAM reduced or encoder moved; session 29 proved 1.5B + encoder on same 16 GiB card fails KV alloc at 0.25–0.32 util.
   - **Try C (legacy, contested):** wsl -e env CUDA_VISIBLE_DEVICES=0 … 1.5B … 0.3 … — works for preflight but **contends with Moshi on GPU 0**; avoid for live duplex.
3. Launcher: py -3.11 -m hive_planner.launcher — wait for :8998 (~60s first load); **no mic press required** for server start.
4. Mic proof: Voice card → mic; expect "Connecting…" only if server still loading; watch log for `batched step` <100ms ideally after GPU split.

Pick one micro-task (user must choose if unclear):
A. **Dual-GPU operator recipe + live mic** — get :8002 up on GPU 1 (0.5B or documented 1.5B split), preflight `True True`, launcher mic with log + nvidia-smi both cards.
B. **Document dual-GPU in operator-moshi-rag-env.md** — Profile A variant: Moshi GPU0, encoder+LLM GPU1, WSL `CUDA_DEVICE_ORDER=PCI_BUS_ID`; retire session-28 `CUDA_VISIBLE_DEVICES=0` one-liner or mark contested.
C. **RAG reference quality** — `finish_reason=length` / `Human: How can I` warm-up line (token cap, prompt).
D. **Launcher UX** — warn when `active_project` lacks voice config / `stt_provider`.
E. **Bridge prestart** — mirror Moshi: start voice-bot bridge at launcher open (today: bridge on first mic, E3).

Rules: one micro-task per turn; integration wiring audit before complete; no git commit unless asked; do not change launcher `active_project` without user go-ahead; external moshi-rag-src edits stay operator-local.

Do not redo: re-download faster-whisper pin unless `resolve_pinned_model_dir()` is None; blame mic before STT pin + active_project; mic-only Moshi start (prestart exists); default 20s websocket ping on live calls; 1.5B vLLM on GPU 1 **with encoder still at 11.8 GiB** without shrinking one side.

Blocked / caveats: Two 16 GiB T10 — **cannot** run full encoder + 1.5B vLLM + headroom on one card without tradeoff; keepalive 60s is client-only; launcher must restart to pick up `voice_moshi.py` ping change if already running old build; stale python PIDs — no mass-kill without user approval.

First action: confirm `active_project` + STT pin + preflight; if user wants **both GPUs**, **A** — start LLM on GPU 1 (0.5B try first), then launcher + mic proof.
```

## CONTINUE (end of session 29)

- **Last chat:** User wanted Moshi up before mic press; reported keepalive 1011; asked to use both NVIDIA cards.
- **Verdict:** **Launcher Moshi prestart + keepalive fix landed in code**; **live duplex still blocked by RAG LLM down and GPU 0 contention** until GPU1 LLM recipe works.
- **Done:** `prestart_moshi()`, `SERVER` start lock, `MOSHI_PING_TIMEOUT_S`, tests; pinned STT HF download; live prestart :8998 ~50s; diagnosed 1011 vs server stall + dual load on GPU 0; failed GPU1 1.5B vLLM beside encoder.
- **Open next:** **A dual-GPU mic proof** or **B ops doc**; optional C/D/E.
- **Files changed (Hive repo):** `src/hive_planner/launcher/app.py`, `voice_panel_controller.py`, `voice_moshi_server.py`, `voice_moshi.py`, `docs/specs/Voice_Bot/spec.md`, `tests/test_voice_moshi_prestart.py`, `tests/test_voice_moshi_keepalive.py`, this handoff. Operator: HF STT cache; `.hive/voice-bot/moshi-server.log`, `vllm-gpu1.err.log` (if present).
- **First action:** Paste block into new chat; bring :8002 up on GPU 1; launcher + **A** mic proof.