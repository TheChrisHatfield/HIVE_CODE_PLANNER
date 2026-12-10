# Cursor handoff — Voice_Bot session 15l (2026-11-15)

Background: `cursor-handoff-2026-11-15-session15k.md` (spoken submit → task watch, committed as `fbcde6a`).

## Status

- **Last commit:** `fbcde6a` — Voice_Bot session 15k (T042 5e task watcher on spoken submit).
- **Uncommitted (this session), Voice_Bot only:**
  - `src/hive_planner/launcher/voice_panel_controller.py` — Moshi call worker fixes:
    1. **Stop during cold gate:** if `stop` is set after `moshi_call_gate` returns OK but before `talk()`, the worker exits without opening audio devices.
    2. **Dropped call UX:** worker `finally` clears `mic_active` and adds a notice when `_talk_result["error"]` is set without user stop (not for gate refusal — `refused` flag).
    3. **Approval poll memo:** `PENDING_POLL_TTL_S = 0.5`, `_pending_cache`, `_cached_pending_approval()`; cache cleared only on terminal reply statuses, not on `reprompt`.
  - `tests/test_voice_panel_controller.py` — three regression tests + loopback test waits for `fake_io.opened` before stop (stop-during-gate covered by new test).
- **Validation:**
  - `py -3.11 -m pytest tests/test_voice_panel_controller.py tests/test_voice_panel_task_watch.py tests/test_voice_mic_recorder.py tests/test_voice_panel.py tests/test_voice_moshi_conversation.py tests/test_voice_moshi.py -q` → **161 passed**.
  - Pre-fix baseline: `py -3.11 -m pytest tests -k "voice or acp or launcher" -q` → **1134 passed** (~6:08).
  - Post-fix full suite: `py -3.11 -m pytest tests -k "voice or acp or launcher" -q` → **1137 passed**, 2 warnings (~6:02) — **+3** (the new controller tests).
- **Not done:** no commit, no `tasks.md` / spec edit, no impact packet, no `spec-drift-check` / emit.
- **R37 q8 autostart:** PASS (15e). Do not rerun `autostart_gate_check.py` unless `scripts/moshi_q8_server.py` or `voice_moshi*` gate code changes.

## Review findings (not fixed — document only)

| Item | Notes |
|------|--------|
| Default `stt_provider: null` | Live Moshi utterances → `submit_spoken` → `stt_not_configured`. Speech-to-task needs pinned STT or operator config (T042 / S1). |
| `ECHO_MUTE_S` in `voice_moshi.py` | Mic segmentation muted while model audio plays; likely intentional for echo, limits barge-in. |
| Bridge `moshi_live_call` | Schema enforces bool; runner skips `moshi_listen_gate` when true (R37 15i). Wiring OK. |

## Wiring audit (this session)

- **Chain traced:** panel `on_mic` → worker → `moshi_call_gate` / `talk` → `MoshiConversation.handle_frame` → `_on_moshi_text` → `_cached_pending_approval` → `POST /v1/reply`; utterances → `_submit_recording(..., moshi_live_call=True)` → bridge → `submit_spoken` (gate skipped).
- **Gaps fixed:** stop-during-gate opens devices; dropped call leaves `mic_active` true; per-token HTTP poll on receive thread.
- **Gaps open:** live duplex + STT pin; wiring audit live step / G7 transcript; T042 checkbox and deployment gaps unchanged.

## Rules

- Do not sweep non–Voice_Bot files into commits (large dirty tree: bug-hunt, cartridge, implementation-loop, etc.).
- Stage explicit paths only. PowerShell: `;` not `&&`.
- Map edits to T042 / T056 / R37. End replies with lay footnote per repo rules.
- Do not claim live G7 or mic proof without artifacts.

## Paste into next chat

```
Voice_Bot session 15m (follow 15l voice code review). Read `docs/specs/Voice_Bot/cursor-handoff-2026-11-15-session15l-voice-review.md` fully, then R36–R37 in `docs/specs/Voice_Bot/spec.md`.

State: HEAD `fbcde6a`. Uncommitted Moshi panel fixes in `voice_panel_controller.py` (+ tests in `test_voice_panel_controller.py`): stop during listen gate, dropped-call mic state + notice, 0.5s memo on pending-approval poll. Validation: targeted 161 passed; full `voice or acp or launcher` **1137 passed** (post-fix, +3 tests). R37 q8 autostart PASS — do not rerun autostart_gate_check unless q8 launcher/gate code changes.

First: `git diff` the two files; then ask operator: (1) commit 15l with explicit paths + optional impact packet `docs/change-impact/impact-packets/2026-11-15-voice-panel-moshi-call-fixes.md`, (2) append `tasks.md` validation log row, (3) continue Voice_Bot wiring audit / T042 / live mic when app ready, (4) hunt more issues in bridge/extension path, (5) other.
```