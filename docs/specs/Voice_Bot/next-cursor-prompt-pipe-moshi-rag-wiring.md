# Cursor paste — Voice_Bot interconnectivity (Pipecat / Moshi / moshi-rag / bridge)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot wiring follow-up: Pipecat speech-out, Moshi listen/call, moshi-rag q8 launcher, bridge, and Moshi tool lane (ML-T4). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lane: Voice_Bot (+ Moshi_Tool_Lane for the broker gap).

Read first (order):
1. docs/specs/Voice_Bot/spec.md — grep only: moshi-rag env, q8 keys, OD-2 (Moshi listen / Pipecat speak), R36, R37.
2. docs/specs/Moshi_Tool_Lane/spec.md — ML-T4 / TOOL: line contract.
3. src/hive_planner/launcher/voice_panel_controller.py — `_on_moshi_text`, `_on_moshi_utterance`, `talk()` call (~370–377).
4. src/hive_planner/voice_moshi.py — `MoshiConversation.handle_frame`, `run_conversation`, gates.
5. src/hive_planner/voice_moshi_lane.py — `MoshiToolBroker`.
6. scripts/moshi_q8_server.py — q8 child; share point; operator env.

Prior chat verdict (2026-11-15, read-only wiring audit):
- WIRED: Extension spawns bridge (stdio pipes) → loopback HTTP + token → VoiceTaskRunner; panel `moshi_call_gate` → `talk()`; Moshi 0x02 → pending R6 only via `/v1/reply`; utterances → `/v1/submit/spoken` with `moshi_live_call=true` + STT; `speech_adapter().speak()` → Pipecat when `audio_enabled`; ACP via `voice_acp.py` stdio JSON-RPC; q8 autostart via `voice_moshi_server.SERVER` + `moshi_q8_server.py` when four config keys set.
- GAP (highest): `MoshiToolBroker` is never constructed in production. Panel `talk()` passes `on_text` / `on_utterance` only — no `tool_broker=`. CLI `moshi-talk` same. `TOOL:` lines on live calls are ignored. Tests pass with hand-built broker (`tests/test_voice_moshi_lane_exec.py`) only — integration wiring audit flags this as test theater. AGENTS.md ML-T4 done overstates live path.
- GAP (operator): moshi-rag is the Kyutai model bundle, not a Hive retrieval pipeline. Spec: q8 launcher needs REFERENCE_ENCODER_URL, LLM_BASE_URL, LLM_API_KEY, LLM_MODEL_NAME, PYTHONPATH (moshi-rag source + xformers shim). Hive does not set them; missing env → child exit → `moshi_server_exited`. Live config: `.hive/voice-bot/config.json` has `moshi_autostart`, four q8 paths, `stt_provider: faster-whisper`, `audio_enabled: true`; `voice_layer` absent (defaults apply).

Tests run in prior chat (not live Moshi):
py -3.11 -m pytest tests/test_voice_moshi.py tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_moshi_server.py tests/test_voice_bot_bridge.py tests/test_voice_panel_controller.py -q → 202 passed.

Suggested next work (pick one micro-task):
A. Wire broker: in panel call start, build `MoshiToolBroker(runner_proxy, workspace, context_snapshot_id)` — bridge has runner only on Python side; panel uses HTTP today, so either (i) expose runner on bridge for lane, or (ii) construct broker inside bridge and add WS/route for TOOL lines, or (iii) pass `tool_broker` from a test-only path. Minimal fix per spec: broker must call `invoke_controller_tool` on the same runner the bridge owns.
B. Integration test: one test that starts panel controller path (or `run_conversation` with real broker) and asserts `TOOL: task_status {"task_id":"..."}` reaches pending/executed — must fail before A, pass after.
C. RAG env preflight: before `MoshiServerProcess.ensure` spawns q8 launcher, check required env vars; return stable refusal code + spoken hint in panel notice (no silent `moshi_server_exited`).
D. Doc/AGENTS: clarify ML-T5 live G7 blocked vs ML-T4 broker wired only in tests.

Rules:
- Integration wiring audit before marking complete: trace UI/event → handler → domain → persistence; no scaffold-only success.
- One micro-task per turn; targeted pytest after behavior change.
- Do not run live G7 probe unless user asks.
- No git commit unless user asks.

Gate after broker wiring:
py -3.11 -m pytest tests/test_voice_moshi_lane.py tests/test_voice_moshi_lane_exec.py tests/test_voice_panel_controller.py -q

End turn with CONTINUE block: Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of prior chat — pipe/Moshi/RAG wiring audit)

- **Last chat:** Read-only interconnectivity audit (user asked to check wiring of pipe/Pipecat, Moshi, moshi-rag, Voice_Bot). No code changes.
- **Verdict:** Core voice path is connected; Moshi tool lane code exists but is not attached to live `talk()`; moshi-rag env is operator-owned.
- **Done this chat:** Traced extension → bridge → runner → Moshi/ACP/Pipecat; documented gaps; pytest 202 passed on listed modules.
- **Open next:** Wire `MoshiToolBroker` into panel or bridge (A), integration test (B), q8 env preflight (C).
- **Do not redo:** Full re-audit of every bridge route unless a fix touches it.
- **Files changed:** `docs/specs/Voice_Bot/next-cursor-prompt-pipe-moshi-rag-wiring.md` (this handoff only).
- **Blocked:** Live Moshi/G7 requires operator-run server; RAG URLs not in repo env.
- **First action:** Read `voice_panel_controller.py` call start + `docs/specs/Moshi_Tool_Lane/spec.md`; design smallest broker attachment that reuses the bridge's single runner lock.