# Cursor handoff — Voice_Bot deployment code review (2026-11-15)

**Source:** Cursor deployment review (read-only code, not spec-truth). **Tests at review:** `py -3.11 -m pytest tests -k "voice or moshi" -q` → **780 passed**, 0 failed (~5m44s).

**Verdict at review:** **NOT READY** for deployment. Read-only typed preview is closest to usable; full `agent` lane and live Moshi path have blocking issues.

**Fix loop:** staged Haiku prompts — `docs/specs/Voice_Bot/haiku-deploy-fix-handoff.md` + `next-haiku-prompt-deploy-fix-stage01.md` … `stage08.md`.

## Stage map (operator)

| Stage | Focus | Primary paths |
|-------|--------|----------------|
| 1 | Approval + write gating | `voice_task.py` |
| 2 | Snapshots + secrets | `voice_bot.py` |
| 3 | Bridge trust | `voice_bridge.py` |
| 4 | Launcher / panel | `launcher/voice_panel*.py`, `voice_panel_controller.py` |
| 5 | STT / TTS / WAV | `voice_stt.py`, `voice_tts.py` |
| 6 | Moshi + ACP lifecycle | `voice_moshi.py`, `voice_moshi_server.py`, `voice_acp.py` |
| 7 | VS Code extension | `extensions/hive-voice-bot/src/{core,extension}.js` |
| 8 | Closeout + docs | impact packet, `tasks.md`, full voice pytest |

## Findings index (grep by D-id in stage prompts)

| Id | Sev | Summary | Lines (approx) |
|----|-----|---------|----------------|
| D1 | H | Approve picks first `allow*` → can grant `allow_always` | `voice_task.py:1318-1320` |
| D2 | H | Provider `kind: question` can bypass write approval | `voice_task.py:1105-1301` |
| D3 | H | `READ_ONLY_TOOL_KINDS` hides shell/file writes | `voice_task.py:1033-1040` |
| D4 | H | Agent write session reused for ask/plan | `voice_task.py:731-924` |
| D5 | M | `show_diff` falls back to `written_result` when latch off | `voice_task.py:1998-2018` |
| D6 | H | Snapshot refill `read_bytes()` before cap | `voice_bot.py:1536-1549` |
| D7 | H | Secret check on requested basename, not resolved target | `voice_bot.py:1123-1165` |
| D8 | H | ACP `fs/read` no secret deny-list | `voice_bot.py:1926-1952` |
| D9 | M | `validate_context_snapshot` weak on NUL/UNC/absolute | `voice_bot.py:578-595` |
| D10 | M | `.hive` exclusion first segment only | `voice_bot.py:1137-1151` |
| D11 | H | `bridge_is_live` = TCP only; stale token to wrong process | `voice_bridge.py:390-407` |
| D12 | M | `queue_full` HTTP 400 not 429 | `voice_bridge.py:623-648` |
| D13 | M | `VoiceBridge.start()` skips live gate | `voice_bridge.py:350-365` |
| D14 | M | Unauthenticated POST drains 1 MiB | `voice_bridge.py:565-585` |
| D15 | H | Hang-up does not `recorder.stop()` | `voice_panel_controller.py:532-537` |
| D16 | H | `join(5s)` then null thread → second Moshi call | `voice_panel_controller.py:459-467` |
| D17 | H | `call_notices` not shown in `VoicePanel` | `voice_panel.py` + controller |
| D18 | M | Typed mic stop blocks Tk on STT HTTP 120s | controller + panel |
| D19 | H | `speak_via_pipecat` speaks any string | `voice_tts.py:176-180` |
| D20 | M | `wav_to_pcm16_mono` fragile; no tests | `voice_tts.py:74-94` |
| D21 | M | STT accepts non-WAV bytes | `voice_stt.py` |
| D22 | H | Moshi WS send/recv not locked | `voice_moshi.py:70-565` |
| D23 | H | Concurrent `moshi_call_gate` leaks held socket | `voice_moshi.py:176-190` |
| D24 | H | Moshi/ACP children outlive parent on Windows | `voice_moshi_server.py`, `voice_acp.py` |
| D25 | M | ACP child no `CREATE_NO_WINDOW` | `voice_acp.py` |
| D26 | H | Extension `fetch` no timeout → stuck pollers | `core.js` |
| D27 | H | Pollers only after extension-spawned bridge | `extension.js:184-247` |
| D28 | H | Client snapshot: selection on dirty; no secret tag | `core.js:168-209` |
| D29 | H | 120s approval timeout leaves orphan modal | `core.js` + `extension.js` |
| D30 | M | `followTask` keeps stale bridge client after restart | `core.js:430-443` |
| D31 | M | `moshi_live_call` any token holder can set; snapshot id mismatch on `invoke_controller_tool` | `voice_task.py` + bridge |
| D32 | M | Moshi `TOOL:` runs read-only tools without R6 | `voice_moshi_lane.py` — **spec decision** |
| D33 | L | Duplicate R17 events; state/config atomicity; deny-list gaps | various |

## Rules for fix chats

- One **D-id** (or one coherent sub-fix) per Haiku **turn**; stage complete → new chat with next `stageNN` paste file.
- Read **only** files named in the stage table; grep spec by R-number, no full `spec.md`.
- Targeted pytest after each item; stage end runs stage-scoped `-k` grep, not full repo unless stage 8.
- No `edits_enabled` on unfamiliar hosts; no live probes unless the D-id requires it.
- End every Haiku turn with **CONTINUE Voice_Bot** (shape in `haiku-100k-handoff.md`).