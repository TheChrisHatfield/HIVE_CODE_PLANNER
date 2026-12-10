# Voice_Bot — Haiku 100k handoff

**Trigger (this repo, Cursor agent):** `haiku handoff`  
Also: `haiku 100k`, `formulate haiku prompt`, `haiku continue`, `/haiku-100k`.

That trigger makes **another agent** (not Haiku) read `.cursor/commands/haiku-100k.md` and **write a paste-ready prompt** for Claude Haiku. It does not implement Voice_Bot. After Haiku replies, paste Haiku’s **Continue block** back here and say **haiku continue** so the same agent can write the **next** new-chat prompt.

Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Truth: `docs/specs/Voice_Bot/{spec.md,plan.md,tasks.md,evidence-register.md,deployment-gaps.md}`. Python: `py -3.11`.

## Operator quick ref

| You want | You do |
|---|---|
| Start **new** Haiku chat on Voice_Bot gap-fill | In **Cursor**: say **`haiku handoff`**. Copy only the `=== PASTE INTO HAIKU ===` block into a **new** Claude Haiku chat. |
| After Haiku finishes a turn | Copy Haiku’s **`CONTINUE Voice_Bot`** block at the end of its reply. |
| Get the **next** Haiku prompt | Back in **Cursor**: paste that Continue block and say **`haiku continue`**. Cursor updates this file § Prompt and prints a fresh `=== PASTE INTO HAIKU ===`. |

**If you skip the Continue block**, the next prompt cannot be generated safely — use **`tasks.md` validation log** and Phase 5 checkboxes as a manual fallback.

## Loop

```
[you]  "haiku handoff"
[Cursor]  === PASTE INTO HAIKU ===  (compact prompt)
[you]  new Claude Haiku chat, paste that only
[Haiku]  work + mandatory CONTINUE Voice_Bot block
[you]  "haiku continue" + paste that Continue block
[Cursor]  updates this file § Prompt, then === PASTE INTO HAIKU === for chat N+1
```

Budget: ~**100k tokens per Haiku chat** (formulated prompt + Haiku’s reads + replies). Grep/outline; no whole `spec.md`, `HIVE_PLANNING_DEV.md`, or `src/` trees.

## Rules (baked into every formulated prompt)

- **Execution mode (operator 2026-11-19):** Work through the open checklist in **normal agent flow** — multiple related steps per chat are OK. Do **not** force one micro-task per turn or stop after a single grep unless blocked. Optional `CONTINUE Voice_Bot` at end when handing off to another chat; not required every turn.
- Spec before behavior. No `AGENTS.md` product rules. Commits only if asked.
- **Operator 2026-11-12:** R33 latch and **real `voice-bot live-write` are authorized on this host** (`D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`). `edits_enabled: true` already set; do not flip latch on other machines without explicit OK.
- Do not re-prove T001–T040, G0–G6 register rows, fake-ACP T047 tests, or full pytest/npm unless your edit can regress them.
- **Continue block:** Optional at end of turn when switching chats or budget is low. Batch mode may skip it when the next agent can read `next-haiku-prompt.md` directly.

## § Prompt (source of truth for the next paste; Cursor rewrites Done/Next on continue)

Voice_Bot — q8 stall gap_ms attribution (recv ~2× step). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11. Verdict: read-only=READY full-agent=READY.

**Execution:** Normal multi-step flow; complete open checklist when practical. No one-micro-task-per-turn. Optional CONTINUE when switching chats.

**Done (skip):** recv+step counters; loop probe live in dist log; backlog diagnosis (depth rises, gap~80ms step~75ms); portable sync; q8 restart + install confirmation line; 30s talk + grep interpreted.

**Open:** Attribute `gap_ms_mean` to moshi-rag asyncio tasks (channel/Opus/loop sleep); optional `voice_audio_inspect` q8 loop parse + evidence row.

**Blocked:** none if child logs `q8 loop probe installed wrapped=True`.

First: read `channel.py` + `_step_loop`; tail dist log `q8 loop` vs recv/step.

Every turn MUST end with a filled block exactly in this shape:

```

CONTINUE Voice_Bot
Last chat: <date>
Budget left: <low|unknown>
Verdict: read-only=<READY|NOT> full-agent=<READY|NOT>
G0–G6: <one-liners if changed>
Done this chat: <1–3 bullets>
Open next: <exactly one micro-task>
Do not redo: <commands that passed>
Files changed: <paths>
Blocked: <or none>
First action: <one line>

```

### Last Continue (Cursor 2026-11-19 — loop probe live + backlog verdict)

```
CONTINUE Voice_Bot
Last chat: 2026-11-19 (talk window; q8 restart; loop probe live; backlog diagnosis)
Budget left: unknown
Verdict: read-only=READY full-agent=READY
G0–G6: not evaluated this chat
Done this chat:
- Confirmed post-sync import path; 30s+ talk; grep q8 loop vs recv/step after q8 restart (PID 55804).
- Verdict steady state: input queue backlog (depth_mean/max rise); gap_ms_mean ~80–100 with step_ms ~75 → event-loop scheduling dominates wall time alongside saturated step loop.
- Added startup `q8 loop probe installed wrapped=True` in scripts/moshi_q8_server.py (portable copy); updated next-haiku-prompt.md.
Open next: Attribute gap_ms to moshi-rag channel/step-loop tasks; optional voice_audio_inspect q8 loop parse + evidence-register.
Do not redo: recv/step rate proof; loop probe unit tests; portable SHA sync; interpret depth vs gap table from log ~946–1110.
Files changed: scripts/moshi_q8_server.py, dist/HivePlannerPortable/_internal/scripts/moshi_q8_server.py, docs/specs/Voice_Bot/next-haiku-prompt.md, docs/specs/Voice_Bot/haiku-100k-handoff.md
Blocked: none
First action: Read moshi-rag channel.py recv/output loops vs ServerState._step_loop; grep dist moshi-server.log tail for q8 loop.
```

### Last Continue (Cursor 2026-11-19 — batch handoff + portable sync)

```
CONTINUE Voice_Bot
Last chat: 2026-11-19 (operator: batch mode; handoff)
Budget left: unknown
Verdict: read-only=READY full-agent=READY
Done: Relaxed handoff rules; portable sync for loop probe; voice talk started; child PID 32388 on portable script; updated next-haiku-prompt + haiku rules.
Open: Speech window + grep q8 loop; interpret; optional inspect parse.
Blocked: q8 loop count 0 in log until speech after load.
First: grep dist moshi-server.log; hive_inspect_audio.
```

### Last Continue (Cursor 2026-11-19 — handoff loop probe + recv arc)

```
CONTINUE Voice_Bot
Last chat: 2026-11-19 (recv arc, inspect parse, loop probe, handoff)
Budget left: unknown
Verdict: read-only=READY full-agent=READY
G0–G6: not evaluated this chat
Done this chat:
- Proved q8 recv present in dist log (12.5/s vs step 6.4/s); added q8_recv parse + MCP confirm + evidence row.
- Read moshi-rag step loop; added install_loop_probe (64 pytest passed); updated spec + handoff docs.
Open next: Sync portable _internal for loop probe; q8 restart; 30s talk; grep q8 loop vs recv/step.
Do not redo: recv missing diagnosis; recv parser; evidence row; loop probe code; pytest 64 passed.
Files changed: voice_audio_inspect.py, voice_moshi_generation.py, moshi_q8_server.py, test_voice_* , evidence-register.md, spec.md, next-haiku-prompt.md, haiku-100k-handoff.md
Blocked: no q8 loop lines until post-sync child restart.
First action: Diff/copy dist _internal vs repo for install_loop_probe; restart q8; talk + grep log.
```

### Last Continue (Cursor 2026-11-19 — handoff after restart + inspect_audio)

```
CONTINUE Voice_Bot
Last chat: 2026-11-19 (moshi-rag read; q8 restart; operator talk; hive_inspect_audio)
Budget left: unknown
Verdict: read-only=READY full-agent=READY
G0–G6: not evaluated this chat
Done this chat:
- Explained recv vs step: unbounded input_queue; recv real-time; step one frame per gather — earlier “2× GPU” was wrong for current run (median step 78 ms).
- Restarted q8 via GUI voice.talk; live log under dist portable; inspect: steps 6.36/s, recv_audio ≈ half frames_sent, no q8 recv lines in log.
- Wrote next-haiku-prompt.md + haiku § Prompt for missing recv counter.
Open next: Prove/fix missing `q8 recv` in dist log; timed talk comparing recv vs step.
Do not redo: portable rebuild; channel/batch_runner; pytest voice trio -q (58 passed); talk until recv logs.
Files changed: docs/specs/Voice_Bot/next-haiku-prompt.md, docs/specs/Voice_Bot/haiku-100k-handoff.md
Blocked: q8 recv not in dist moshi-server.log this session.
First action: Grep install_recv_counter in dist _internal moshi_q8_server.py vs repo.
```

### Last Continue (Cursor 2026-11-19 — live recv vs step + batched-loop handoff)

```
CONTINUE Voice_Bot
Last chat: 2026-11-19 (live recv vs step; moshi-rag batched loop identified)
Budget left: unknown
Verdict: read-only=READY full-agent=READY
G0–G6: not evaluated this chat
Done this chat:
- Confirmed q8 child on portable `moshi_q8_server.py`; live talk: recv ~12.5/s, steps ~6.4/s, underruns 135; counters not artifact.
- Identified pacing in moshi-rag `ServerState._step_loop` / `batch_runner`, not PyPI `recv_loop`.
- Updated spec.md q8 step/recv bullets; refreshed `next-haiku-prompt.md` and haiku § Prompt.
Open next: Read moshi-rag channel recv → `input_queue` and `batch_runner.run_step`; explain recv 2× step (queue, batch size, blocking).
Do not redo: portable rebuild; q8 restart; live talk recv/step unless after fix; pytest voice trio -q (58 passed); stock moshi recv_loop as model.
Files changed: docs/specs/Voice_Bot/spec.md, docs/specs/Voice_Bot/next-haiku-prompt.md, docs/specs/Voice_Bot/haiku-100k-handoff.md
Blocked: none
First action: Grep `input_queue.put` in `D:\DRIVE_DOWNLOADS\moshi-rag-src\moshi\moshi\inference_utils\channel.py` and read `batch_runner.py` `run_step`.
```

### Last Continue (Cursor 2026-11-19 — timed stall + install_recv_counter)

```
CONTINUE Voice_Bot
Last chat: 2026-11-19 (mic path, live MCP probe, 96.9s timed test, server recv counter)
Budget left: unknown
Verdict: read-only=READY full-agent=READY (Moshi child restart only; portable rebuild already done by operator)
G0–G6: not evaluated this chat
Done this chat:
Verified sphn OpusStreamWriter returns one non-empty packet per 1920-sample block (library test).
Mic InputStream 24 kHz, callback queues blocks (maxsize 200, drop on full); feed_mic sends only full 1920-sample frames.
Live MCP: voice.talk/hangup, hive_inspect_audio, hive_agent_live on GUI pid 29608 port 50443.
Timed test window 96.9s (03:57:22.42–03:58:59.33): frames_sent +1212 → 12.5/s; q8 steps +624 → 6.4/s; recv_audio +622 → 6.4/s; underruns +334 → 3.4/s. Client at real-time; Moshi steps ~half rate → stall is server-side receive→step path, not mic/GPU step ms (~78).
Added install_recv_counter (wraps sphn.OpusStreamReader.append_bytes, logs `q8 recv count=... rate=.../s pcm_samples=...`); wired in scripts/moshi_q8_server.py after install_step_counter; 3 tests in test_voice_moshi_step_counter.py.
Operator already ran portable rebuild (`scripts\build_portable.ps1` or equivalent); dist/HivePlannerPortable should include recv counter—do not rebuild unless source changed again after that build.
Open next: Restart Moshi q8 child only (old process may still be pre-rebuild; kill pid or GUI hang-up + stack restart so child loads new `_internal`). Repeat timed voice.talk: tail `dist/HivePlannerPortable/.hive/voice-bot/moshi-server.log` for `q8 recv` vs `q8 step count` in same window; compare with GUI frames_sent delta. If recv ≈12.5/s and step ≈6.4/s, loss is inside server PCM→step loop (not WebSocket client send). Optionally parse `q8 recv` in hive_inspect_audio.
Do not redo: scripts\build_portable.ps1 or full portable rebuild (operator already rebuilt); manual copy of scripts into dist; sphn 1920 packet probe; pytest tests/test_voice_moshi_step_counter.py tests/test_voice_audio_inspect.py tests/test_voice_moshi_conversation.py -q (58 passed); timed 96.9s baseline unless after live recv lines; reread voice_moshi.py 1055–1180 for blocksize unless code changes
Files changed: src/hive_planner/voice_moshi_generation.py, scripts/moshi_q8_server.py, tests/test_voice_moshi_step_counter.py, docs/specs/Voice_Bot/haiku-100k-handoff.md
Blocked: `q8 recv` log lines until Moshi child restarts from post-rebuild portable; hive_inspect_audio does not surface recv rate yet
First action: Confirm q8 child command line points at `dist/HivePlannerPortable/_internal/scripts/moshi_q8_server.py`; restart that child; MCP voice.talk + 30s speech + grep log for `q8 recv` and `q8 step count`
```

### Last Continue (Cursor 2026-11-13 — T042 slice 5a)

```
CONTINUE Voice_Bot
Last chat: 2026-11-13 (T042 slice 5a, launcher panel wiring)
Budget left: unknown
Verdict: read-only=READY full-agent=NOT READY (unchanged; G3 not claimed)
G0–G6: unchanged
Done this chat: voice_panel_controller.py added; on_back/on_menu/on_mic/on_end wired in app.py; mic refusal reverts and shows reason; end-call hits /v1/call/end (+ playback interrupt when audio on); tasks.md slice 5 bullet; 43 panel/controller tests + 403 launcher/voice-panel tests passing
Open next: 5b — side button typed-instruction fallback (voice_panel.py side canvas → controller → POST /v1/submit path)
Do not redo: pytest tests/test_voice_panel.py tests/test_voice_panel_controller.py -q (43 passed); pytest tests -q -k "launcher or voice_panel" (403 passed, 2 skipped)
Files changed: src/hive_planner/launcher/voice_panel_controller.py, src/hive_planner/launcher/voice_panel.py, src/hive_planner/launcher/app.py, tests/test_voice_panel.py, tests/test_voice_panel_controller.py, docs/specs/Voice_Bot/tasks.md
Blocked: none
First action: read voice_panel.py _build_footer side canvas and controller status; add on_side callback and a typed-instruction entry that calls the bridge submit route
```

### Last Continue (Cursor 2026-11-12 — polish tier prompts)

```
CONTINUE Voice_Bot
Last chat: 2026-11-12
Budget left: unknown
Verdict: polish-queue=active; start Tier 1 T1-doc
Done this chat: haiku-polish-handoff.md + next-haiku-prompt-tier1..5.md; next-haiku-prompt.md = tier1
Open next: T1-doc (paste tier1 into new Haiku chat)
Do not redo: writing tier prompts
Files changed: docs/specs/Voice_Bot/haiku-polish-handoff.md, next-haiku-prompt-tier*.md, next-haiku-prompt.md, .hive/voice-bot/continue-polish-tier1.txt
Blocked: none
First action: open next-haiku-prompt-tier1.md and paste into Haiku
```

### Last Continue (Cursor 2026-11-12 — U10 execute-write handoff seed)

```
CONTINUE Voice_Bot
Last chat: 2026-11-12
Budget left: unknown
Verdict: read-only=READY full-agent=NOT READY for production use (U10 open: execute-kind writes may bypass unguarded_write)
G0–G6: unchanged; R35 live-write had permissions=[]
Done this chat: deployment eval found execute tool_call not counted in write_events; handoff CLI wrote next-haiku-prompt.md
Open next: U10 — R22 execute write counting (voice_task.py + test_voice_bot_unguarded_write.py)
Do not redo: U6 tests (8 pass); full voice or acp suite unless U10 regresses shared paths
Files changed: docs/specs/Voice_Bot/next-haiku-prompt.md, docs/specs/Voice_Bot/haiku-100k-handoff.md, .hive/voice-bot/continue-u10-execute-write.txt
Blocked: none
First action: read voice_task.py WRITE_TOOL_KINDS and _ingest_tool_call; add execute to write detection; one fake-ACP test
```

### Last Continue (Cursor 2026-11-12 — sequence 17 ci-check + maps)

```
CONTINUE Voice_Bot
Last chat: 2026-11-12
Budget left: unknown
Verdict: read-only=READY full-agent=READY
G0–G6: unchanged (not re-proven this chat)
Done this chat: impact-sync-maps applied; ci-check 10/10 ok (2231 passed, 2 skipped); fixed truncated Voice_Bot cells in project-map.md; dry-run empty
Open next: T042 close-out — R13 running-task interruption test + tasks.md / deployment-gaps A sync
Do not redo: impact-sync-maps; ci-check full run (passed earlier 2026-11-12); R24 rss_reader default in tests/voice_turn_support.py
Files changed: docs/change-impact/project-map.md, docs/change-impact/test-map.md
Blocked: none
First action: read tasks.md T042 + test_voice_bot_interrupt.py; grep R13 audio_enabled patterns in test_voice_bot_speak.py; add minimal integrated test
```

### Last Continue (Cursor 2026-11-12 — after sequence 16 pytest isolation)

```
CONTINUE Voice_Bot
Last chat: 2026-11-12
Budget left: unknown
Verdict: read-only=READY full-agent=READY; ci-check pytest GREEN; whole ci-check blocked on impact-map-drift only
G0–G6: unchanged
Done this chat: pytest polluter = default RSS reader measuring pytest host (>100 MB); fixed tests/voice_turn_support.py default rss_reader; full pytest 2231 passed 2 skipped; ci-check pytest ok
Open next: impact-sync-maps + curate project-map/test-map until impact-map-drift passes; re-run ci-check for ok: true
Do not redo: py -3.11 -m pytest tests -q (2231 passed); ci-check except impact-map step; bisect on r24/sc010
Files changed: tests/voice_turn_support.py
Blocked: none
First action: py -3.11 -m hive_planner impact-sync-maps --dry-run; read diff vs docs/change-impact/*-map.md; apply sync and validate ci-check
```

### Last Continue (Cursor 2026-11-12 — CI isolation handoff seed)

```
CONTINUE Voice_Bot
Last chat: 2026-11-12
Budget left: unknown
Verdict: read-only=READY full-agent=READY; ship blocked on full ci-check pytest only (4 tests)
G0–G6: unchanged; Voice slice 368 passed isolated
Done this chat: deployment eval; documented ci-check fail; no code fix yet
Open next: bisect/repro pytest pollution for r24_runtime + sc010; minimal test or prod fix
Do not redo: voice-only pytest 368 passed; spec-drift-check ok; isolated 6/6 on the four tests
Files changed: docs/specs/Voice_Bot/haiku-100k-handoff.md (§ Prompt only)
Blocked: none
First action: run full pytest with last-failed or bisect; grep monkeypatch/time/config on voice_task and voice_bot across tests/
```

### Last Continue (from Composer 2026-11-12, after T042 slice 3)

```
CONTINUE Voice_Bot
Last chat: 2026-11-12
Budget left: unknown
Verdict: read-only=READY full-agent=READY; T042 slice 3 DONE (bridge spoken route); criterion 4 partial; audio_enabled NOT wired
G0–G6: G3 typed on host; spoken HTTP path exists; speak playback still typed-only; others unchanged
Done this chat: POST /v1/submit/spoken schema+handler; bridge test wav_path → transcript → task instruction
Open next: T042 slice 4 audio_enabled config read site + _say gate; speak.py tests
Do not redo: slice 3 bridge test; test_voice_stt_runtime 10; bridge+stt 79 passed 2 skipped
Files changed: src/hive_planner/voice_bridge.py; tests/test_voice_bot_bridge.py
Blocked: live mic; real faster-whisper over HTTP; extension spoken caller
First action: read spec audio_enabled; add field to VoiceBotConfig and wire _say adapter choice
```

### Last Continue (from Composer 2026-11-12, after T042 slice 2 — archived)

```
CONTINUE Voice_Bot
Last chat: 2026-11-12
Budget left: unknown
Verdict: read-only=READY full-agent=READY; T042 slice 2 runtime entry DONE; bridge/mic NOT wired
G0–G6: G3 typed on host; runtime entry exists but no HTTP caller; others unchanged
Done this chat: submit_spoken; resolve_pinned_model_dir; hybrid_speech_path model gate; test_voice_stt_runtime.py (10)
Open next: wire submit_spoken into local bridge; bridge test transcript → task
Do not redo: T033 WER; slice-2 pytest (23+17+21 passed); faster-whisper venv install
Files changed: voice_task.py, voice_stt.py, voice_bot.py, tests/test_voice_stt_runtime.py, tests/test_voice_stt.py
Blocked: live mic; choose audio transport (path vs bytes) for bridge body schema
First action: read voice_bridge.py POST routes; add spoken submit route → submit_spoken
```

### Last Continue (from Composer 2026-11-12, after T042 slice 1 — archived)

```
CONTINUE Voice_Bot
Last chat: 2026-11-12
Budget left: unknown
Verdict: read-only=READY full-agent=READY; gap B=T043 CLOSED; gap A=criteria 1–3 CLOSED (T033 pin); T042 slice 1 DONE; runtime capture NOT wired; criterion 4 partial
G0–G6: G0 pass; G1 fallback pass; G2 pass; G3 typed (stt_provider null on host); G4 pass (T043); G5 pass; G6 pass
Done this chat: stt_provider config read site; hybrid_speech_path(config); voice_stt.py FasterWhisperAdapter; wer.py; test_voice_stt.py; gates updated; register/tasks T042 partial
Open next: runtime capture calling adapter behind stt_provider; hybrid_speech_path must not lie (stt only when transcribe path exists)
Do not redo: T043 EDH 18/18; T033 fixtures/WER unless fixtures change; faster-whisper venv install; gate+speak 40 passed (2 skipped global)
Files changed: src/hive_planner/voice_stt.py, voice_bot.py, scripts/stt_pin/*, tests/test_voice_stt.py, test_voice_bot_gates.py, evidence-register.md, tasks.md
Blocked: audio speak + live interruption rows; .hive/stt-pin/.venv not gitignored
First action: read voice_task.py for voice turn submit; minimal capture entry → FasterWhisperAdapter.transcribe
```

## Haiku reply format

1. Verdict (read-only vs full)  
2. G0–G6 one-liners  
3. Commands + counts  
4. Files touched  
5. Wiring audit  
6. Footnote (one plain paragraph)  
7. **Continue block (required, last)**

## Continue block (Haiku fills every turn — copy this shape exactly)

```
CONTINUE Voice_Bot
Last chat: <date>
Budget left: <low|unknown>
Verdict: read-only=<READY|NOT> full-agent=<READY|…>
G0–G6: <one-liners if changed>
Done this chat: <1–3 bullets>
Open next: <next bug-hunt focus: file/surface, or "another full pass", or none>
Do not redo: <commands that passed>
Files changed: <paths>
Blocked: <or none>
First action: <one line>
```

## Wiring chain

typed instruction → `VoiceTaskRunner.submit` → `agent acp` → evidence → `spoken_update` / `written_result`; editor snapshot → bridge `editor_snapshot` → R22 stale check; T031 → `POST /v1/playback/interrupt` | `POST /v1/call/end` → runner → `state.json`.

## Do not paste into Haiku

This whole file except § Prompt; `docs/HIVE_PLANNING_DEV.md`; full `spec.md`; full `src/`; `node --test test/` (four named files only).
