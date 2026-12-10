# Cursor paste — Voice_Bot mic panel + active project fix (post–session 28, 2026-11-16)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
CONTINUE Voice_Bot — mic panel + q8 Moshi live proof (session 28)

Last chat: 2026-11-16 — fixed launcher `active_project`; diagnosed stt_not_configured; live `moshi_call_gate` → None with q8 child; launcher mic UI still needs operator proof.
Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-voice-moshi-rag-2026-11-16-session28.md — this handoff.
2. docs/specs/Voice_Bot/next-cursor-prompt-voice-moshi-rag-2026-11-16-session27.md — RAG stack + WSL vLLM context.
3. docs/specs/Voice_Bot/operator-moshi-rag-env.md — Profile A (loopback) vs B (RunPod hybrid).
4. .hive/voice-bot/config.json — live operator config (gitignored).
5. src/hive_planner/launcher/app.py (`_voice_project_root`) + launcher/config.py — active project drives panel config path.
6. scripts/moshi_q8_server.py — q8 child (not `python -m moshi.server` alone when q8 keys set).

Verdict (this host, end session 28):
- **Root cause of `stt_not_configured`:** Launcher `active_project` was `E:\DRIVE_DOWNLOADS\STABLE_FLOW_SPZ_UVSEAM` (no `stt_provider`). `VoicePanelController` reads that repo’s `.hive/voice-bot/config.json`.
- **Fix applied:** `active_project` set to `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER` via launcher `add_recent_project` + `save_config`. Backup: `C:\Users\YoDaddy\AppData\Roaming\HivePlanner\config.json.bak_session28`.
- **Panel config (new root):** `stt_provider` = `faster-whisper`, `config_error` = None, mic = C-Media USB index 1; requires **launcher restart** to pick up `active_project` in a running GUI.
- **Mic hardware:** Real audio on device index 1 — noise floor ~0.005, speech peaks ~0.07–0.12 (session 28).
- **Preflight:** `[] True True` — encoder :8011, WSL LLM :8002 (re-verify after reboot).
- **OOM in moshi-server.log (older lines):** Tracebacks through `site-packages\moshi\server.py` + warning `kyutai/moshiko-pytorch-bf16` = **upstream 7B bf16** (~15 GiB on cuda:0), not the Hive q8 launcher. q8 path loads explicit `--moshi-weight` / `moshi_q8_server.py`.
- **Live gate (session 28, ~17:14–17:17):** q8 child started, RAG warm-up OK (encoder + Qwen 1.5B), log lines `new WebSocket client connected` + `[Slot] acquired slot 0`, **`moshi_call_gate` → None**. Artifacts: `.hive/voice-bot/gate-run-session28.out` (`GATE None`). Port **8998 closes** when the gate’s child exits — launcher mic click starts server again.
- **CUDA map (Windows):** cuda:0 = bus AF:00.0 (T10, q8 Moshi); cuda:1 = bus D8:00.0 (~11.8 GiB encoder). WSL vLLM device not verified via nvidia-smi in WSL.
- **Caveat:** RAG reference LLM returned `Human: How can I` with `finish_reason=length` during warm-up — quality/tuning, not a mic wiring blocker.

Confirm launcher project (must print Hive repo):
py -3.11 -c "from hive_planner.launcher.config import load_config; print(load_config().active_project)"

Preflight one-liner:
py -3.11 -c "import json; from hive_planner.voice_moshi_server import reference_encoder_reachable,rag_llm_reachable,q8_missing_env; e=json.load(open('.hive/voice-bot/config.json'))['moshi_rag_env']; print(q8_missing_env(e), reference_encoder_reachable(e), rag_llm_reachable(e))"

Gate one-liner (RepoPaths — do not pass bare Path to `load_voice_bot_config`):
py -3.11 -c "from pathlib import Path; from hive_planner.config import RepoPaths; from hive_planner.voice_bot import load_voice_bot_config; from hive_planner.voice_moshi import moshi_call_gate; c=load_voice_bot_config(RepoPaths(root=Path(r'D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER'))); print(moshi_call_gate(c))"

Operator restart (after reboot):
Encoder: powershell -ExecutionPolicy Bypass -File scripts\start_moshi_reference_encoder.ps1
WSL vLLM: wsl -e env CUDA_VISIBLE_DEVICES=0 /home/yodaddy/hive-vllm/bin/vllm serve Qwen/Qwen2.5-1.5B-Instruct --host 127.0.0.1 --port 8002 --api-key dummy --gpu-memory-utilization 0.3 --max-model-len 4096 --dtype half

Pick one micro-task (user must choose if unclear):
A. **Launcher live mic proof** — restart launcher under py -3.11; Voice card → mic; confirm no `stt_not_configured`, watch `.hive/voice-bot/moshi-server.log` + nvidia-smi for client/slot during speech.
B. **Launcher UX** — warn or block mic when `active_project` ≠ repo with voice config / missing `stt_provider` (product change → spec first).
C. **Moshi server persistence** — keep :8998 up across gate exit (launcher-owned child vs one-shot gate spawn) if mic still loses server between clicks.
D. **RAG reference quality** — token cap / prompt for 1.5B reference line (`finish_reason=length`).
E. **Handoff / ops** — document active_project requirement in operator-moshi-rag-env.md; optional stale Python process note (many Nov 11–12 PIDs on host).

Rules: one micro-task per turn; integration wiring audit before complete; no git commit unless asked; do not change launcher `active_project` without user go-ahead; external moshi-rag-src edits stay operator-local.

Do not redo: blaming mic hardware before checking `load_config().active_project`; using `load_voice_bot_config(Path(...))` (wrong — use `RepoPaths`); reading OOM on `moshiko-pytorch-bf16` as q8 failure; full 15 GB encoder `load_file` on Windows; bf16 ARC on 16 GB T10 without fp16.

Blocked / caveats: ~100 stale `python` processes on host (Nov 11–12) — do not mass-kill without user approval; 3B + q8 on same 16 GiB GPU 0 without RunPod or smaller LLM.

First action: confirm `active_project` is Hive repo; run preflight; if user ready, **A** — live mic with log tail during click.
```

## CONTINUE (end of session 28)

- **Last chat:** User wanted live runs for diagnostics; agent fixed launcher project root and ran background `moshi_call_gate`.
- **Verdict:** **`stt_not_configured` explained and fixed in saved launcher config**; **q8 RAG gate proven None in background**; **launcher mic UI not yet validated by operator**.
- **Done:** `active_project` → `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`; config backup `.bak_session28`; panel status check with correct `RepoPaths`; live gate log 17:14–17:17; distinguished plain 7B OOM vs q8 path.
- **Open next:** **A launcher mic proof**; optional B/C/D/E.
- **Files changed (Hive repo):** `docs/specs/Voice_Bot/next-cursor-prompt-voice-moshi-rag-2026-11-16-session28.md` (this file). Operator-only: `C:\Users\YoDaddy\AppData\Roaming\HivePlanner\config.json`, `.hive/voice-bot/gate-run-session28.*`.
- **First action:** Paste block into new chat; verify `active_project` + preflight; **A** mic + log watch.