# Cursor paste — Moshi RAG env + live gate (post–session 16, 2026-11-15)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot Moshi-RAG follow-up: RAG env not in config, child inherit, q8 autostart preflight, bridge tool lane, live G7. Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lanes: Voice_Bot, Moshi_Tool_Lane.

Read first (order):
1. docs/specs/Voice_Bot/spec.md — OD-1, q8 keys, moshi_rag_env_missing, moshi_rag_llm_unreachable, R36, R37.
2. docs/specs/Voice_Bot/cursor-handoff-2026-11-15-session15h.md — operator env block; gap #1 (utterance vs second listen gate).
3. docs/specs/Moshi_Tool_Lane/spec.md — ML-T4; ML-T5 live G7 (blocked).
4. src/hive_planner/voice_moshi_server.py — q8_missing_env, rag_llm_reachable, MoshiServerProcess (Popen has no env=).
5. src/hive_planner/voice_moshi.py — _listen_gate, moshi_call_gate.
6. src/hive_planner/launcher/voice_panel_controller.py — _start_moshi_call, _BridgeToolBroker, _on_moshi_utterance.
7. scripts/moshi_q8_server.py — child launcher.

Prior chats verdict:
- WIRED: Panel mic → moshi_call_gate → talk() + _BridgeToolBroker → POST /v1/moshi/tool-line → bridge MoshiToolBroker → runner. q8 autostart → scripts/moshi_q8_server.py. Preflight: missing RAG env → moshi_rag_env_missing; dead LLM_BASE_URL → moshi_rag_llm_unreachable.
- RAG settings are NOT in VoiceBotConfig / config.json. Hive reads os.environ at preflight; MoshiServerProcess child inherits parent env only. Fresh shells without exports → moshi_rag_env_missing before spawn.
- Option D (broker integration test): already covered — test_moshi_read_only_tool_line_over_bridge_runs_task_status, test_moshi_tool_line_split_across_frames_reaches_bridge_once, panel _BridgeToolBroker tests.
- Session 16 live (operator env in-process, stub 8009, dummy REFERENCE_ENCODER_URL=http://127.0.0.1:9): moshi_listen_gate → GATE None after ~76s; child running; moshi-server.log shows LLM warmup 200, websocket slot acquire/release. Not G7 (no duplex speech, no real encoder).

Operator env (same shell as Hive / panel / gate check):
$env:PYTHONPATH='D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER\src;D:\DRIVE_DOWNLOADS\moshi-q8-spike\stubs;D:\DRIVE_DOWNLOADS\moshi-rag-src\moshi'
$env:NO_TORCH_COMPILE='1'; $env:NO_CUDA_GRAPH='1'
$env:REFERENCE_ENCODER_URL='http://127.0.0.1:9'; $env:LLM_BASE_URL='http://127.0.0.1:8009/v1'
$env:LLM_API_KEY='unused-spike'; $env:LLM_MODEL_NAME='stub'
(llm_stub.py on 8009 must be running for preflight and warmup.)

Live config (.hive/voice-bot/config.json, gitignored): moshi_autostart true, four q8 paths under D:\DRIVE_DOWNLOADS\..., stt_provider faster-whisper, audio_enabled true; no RAG keys in file.

Known gap (15h): _on_moshi_utterance → submit_spoken may call moshi_listen_gate while live call holds q8 slot 1 — spec-backed fix still open.

Tests gate (last green, no code changes session 16):
py -3.11 -m pytest tests/test_voice_moshi_server.py tests/test_voice_moshi.py tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_bot_bridge.py tests/test_voice_panel_controller.py -q

Pick one micro-task (user must choose if unclear):
A. Child env from config: .hive/voice-bot/rag-env.json or optional keys merged into Popen env (spec + impact packet first); default stay inherit.
B. REFERENCE_ENCODER_URL preflight (product rule first; spike dummy URL).
C. moshi-talk --with-tool-lane or document CLI as probe-only.
E. Live G7: moshi-probe --record / panel duplex with env + evidence row (operator).
F. Fix 15h gap #1: utterance during live Moshi call without second websocket / listen gate.

Rules: one micro-task per turn; wiring audit before complete; no git commit unless asked; do not re-audit broker attachment or re-run full 213 suite unless code changes.

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of session 16 — RAG env + live gate chat)

- **Last chat:** Confirmed how RAG env reaches the q8 child; ran live `moshi_listen_gate` with operator env; no repo code edits.
- **Verdict:** RAG vars are process env only, not `config.json`. Autostart + preflight + handshake live-proven in this session; G7 / ML-T5 and real encoder still open.
- **Done this chat:** Spec/code read order; 213 pytest pass (unchanged); explained env path; live probe `GATE None` ~76.2s; log shows stub LLM warmup; documented stub vs encoder limits.
- **Open next:** User choice A (rag-env.json), B (encoder preflight), C (CLI tool lane), E (G7), or F (utterance/slot gap). D done.
- **Do not redo:** Full wiring audit; broker unwired claim; option D tests; autostart_gate_check unless gate/launcher code changes; session 16 live gate unless reproducing regression.
- **Files changed:** This handoff only (unless user asked commit).
- **Blocked:** G7 needs duplex speech + evidence; real REFERENCE_ENCODER stack optional for spike; panel live needs same env as parent + bridge + stub 8009.
- **First action:** If user wants persistence → spec then micro-task A. If user wants mic duplex → F or T056 with 15h env + gap #1. If user only asked env → done; wait for A–F pick.

## Supersedes

- `docs/specs/Voice_Bot/next-cursor-prompt-moshi-rag-wiring-2026-11-15.md` — add session 16 RAG-not-in-config + live listen_gate + D already covered; use **this file** for the next chat paste block.

## Ad hoc probe (not in repo)

Session 16 used `C:\Users\YoDaddy\AppData\Local\Temp\rag_live_probe.py` (sets env, `load_voice_bot_config`, `moshi_listen_gate`). Delete or recreate for reruns; prefer `autostart_gate_check.py` for back-to-back handover unless only testing listen gate once.