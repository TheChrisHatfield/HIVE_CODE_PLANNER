# Cursor paste — Moshi live evaluation (garbled / inconsistent voice, 2026-11-19)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot: Continue Moshi live evaluation. User reports connect/disconnect cycles where replies are sometimes sensible and sometimes garbage. Your job this chat: correlate probe turns with server + RAG LLM logs, produce a readable results table, then recommend one fix target (LLM cold start, reference text, retrieval, STT worker — not speaker preroll unless logs disprove). Live test before new harness code in src/. Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Active lane: Voice_Bot.

Read first (order):
1. docs/specs/Voice_Bot/next-cursor-prompt-moshi-eval-2026-11-19.md — this handoff (CONTINUE at bottom).
2. .hive/voice-bot/continue-2026-11-19-eval-handoff.txt — full session notes.
3. .hive/voice-bot/live-transcribe/same-prompt-results.json — post-restart 3× same prompt transcripts.
4. .hive/voice-bot/live-transcribe/results.json — 4-turn multi-prompt transcripts.
5. dist/HivePlannerPortable/.hive/voice-bot/moshi-server.log — LIVE child log (not repo-root .hive/voice-bot/moshi-server.log when portable runs).
6. .hive/voice-bot/rag_llm_8002.log.err — llama-server slot timings (cold ~9.7s prompt eval vs warm ~130ms seen).
7. src/hive_planner/voice_moshi_retrieval.py — R40 injector (retrieval_sources [] in config = off).
8. .hive/voice-bot/config.json — voice_layer moshi, moshi_rag_env, q8 paths.

Findings already proven (do not re-litigate without new evidence):
- q8 child sends zero 0x02 text frames; judge reply quality via STT on captured 0x01 audio (scripts exist).
- During 2026-11-19 probes on live portable child: batched step ~84 ms mean, ~11 steps/s, queue depth ~3 (real-time). An older 18:07 log window showed 450–900 ms steps — different window, not default cite.
- Multi-turn probe: turn 1 France OK; turns 2–4 often gibberish on same process.
- After killing child PID 2684 + moshi_listen_gate restart (~127s): same prompt on 3 fresh websockets → gibberish / partial Paris / off-topic. Not “first turn always good.”
- Throwaway probes: .hive/voice-bot/live-transcribe-probe.py, live-same-prompt.py, live-now-probe.py; WAVs under .hive/voice-bot/live-transcribe/turn*.wav.

Default micro-task (do this unless user redirects):
E1. For turns in results.json and same-prompt-results.json (101–103), slice portable moshi-server.log + rag LLM log for each probe window. Extract [Display Model] tokens, any user/STT lines, batched step stats, llama prompt/eval timings. Output table: turn | prompt | reference/LLM snippet | display tokens | STT transcript | step_ms_mean. State whether bad audio aligns with bad reference or LLM cold start.

Optional next after E1:
E2. Add UTC start/end per turn to live-transcribe-probe.py JSON (minimal diff) and re-run one turn.
E3. retrieval_enabled off A/B one prompt (config only, with operator go).
E4. Promote repeatable eval into scripts/ or hive_planner CLI only after E1 table exists.

Rules: one micro-task per turn; no git commit unless asked; no build_portable.ps1 without operator go; do not set NO_CUDA_GRAPH=1 (tested worse); live audio needs operator go; behavioral findings go to spec not AGENTS.md; end turn with CONTINUE block (Last chat; Verdict; Done; Open next; Do not redo; Files changed; Blocked; First action).

Commands:
- Confirm child: Get-NetTCPConnection -LocalPort 8998 → OwningProcess → Win32_Process CommandLine.
- Re-transcribe probe: py -3.11 .hive/voice-bot/live-transcribe-probe.py (operator go).
- Gate + restart: py -3.11 .hive/voice-bot/live-same-prompt.py (operator go; ~2 min cold gate).
```

## CONTINUE (end of session — Moshi eval probes)

- **Last chat:** User wanted live Moshi evaluation before harness code; ran websocket probes + STT on model audio; restart + same-prompt test; asked for handoff prompt.
- **Verdict:** Server can keep real-time step rate during probes; reply **content** is inconsistent and not explained by multi-turn state alone. Root cause **open** — correlate RAG/reference LLM next.
- **Done:** live-now-probe.json; live-transcribe/results.json + WAVs; same-prompt-results.json after child restart; continue-2026-11-19-eval-handoff.txt; this file.
- **Open next:** E1 log correlation table (default).
- **Do not redo:** claiming 450–900 ms as steady state; source moshi-server.log while portable child runs; full src harness before E1.
- **Files changed:** `.hive/voice-bot/*.py` (throwaway probes only); `docs/specs/Voice_Bot/next-cursor-prompt-moshi-eval-2026-11-19.md`.
- **Blocked:** None for read-only log work; live re-probe needs operator go.
- **First action:** Load same-prompt-results.json; grep portable moshi-server.log for [Display Model] around 2026-11-19 ~19:2x UTC; match rag_llm_8002.log.err slot timings to those windows.

## Supersedes

- For **Moshi garbled-response evaluation**, this file supersedes `.hive/voice-bot/continue-2026-11-19-probe-handoff.txt` and warmth-prestart continue for **evaluation scope only**. Warm-up/prestart engineering context remains in `continue-2026-11-19-warmup-prestart.txt`.