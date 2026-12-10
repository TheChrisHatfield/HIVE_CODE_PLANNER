# Cursor paste — Voice_Bot deploy-fix stage 4 of 8, turn 2 (D16)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot deploy-fix stage 4 of 8, turn 2 (launcher panel). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11.

Context: Stage 3 is complete (D11–D14). Stage 4 covers D15–D18 from docs/specs/Voice_Bot/cursor-handoff-2026-11-15-voice-deploy-review.md. Grep the D-id only; do not load the full spec. One D-id per turn.

Status:
- D11–D14 DONE (stage 3 bridge trust): last stage gate 79 passed; full voice `-k voice` 805 passed at stage 3 close.
- D15 DONE: `on_end` stops an in-progress WAV take (`mic_active`, not Moshi), discards audio, does not submit; still posts `/v1/call/end` when bridge live. Test: `test_hang_up_during_wav_recording_stops_the_recorder_and_sends_nothing` in `tests/test_voice_panel_controller.py`.
- D16 OPEN: after `_stop_moshi_call` → `join(timeout=5)`, `_talk_thread` is nulled even if worker still alive → second Moshi call can start (`voice_panel_controller.py` ~459–467, ~321–329).
- D17 OPEN: wire `call_notices` → `VoicePanel.show_message` / listening label on gate fail.
- D18 OPEN: move typed mic `_submit_recording` off Tk main thread.

Gate after each D-id: `py -3.11 -m pytest tests/test_voice_panel_controller.py tests/test_voice_panel.py tests/test_voice_mic_recorder.py -q` (last run: 104 passed after D15).

Each D-id needs a test that fails before the fix and passes after. Trace each change to its caller (wiring audit) before marking done.

Stage 4 close (after D18): re-run `py -3.11 -m pytest tests -q -k voice` before moving to stage 5.

Housekeeping: update stage progress in this file or `next-haiku-prompt-deploy-fix-stage04.md` when a turn completes.

First action: D16. Read `_stop_moshi_call`, `_start_moshi_call`, and `on_mic` in `src/hive_planner/launcher/voice_panel_controller.py`. Write a failing test: worker still alive after 5s join → second `on_mic(True)` must not start a second `talk_fn` (refuse or block until prior worker exits).

End every turn with a CONTINUE block: Last chat; Budget left; Verdict; Done this chat; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of prior chat)

- **Last chat:** deploy-fix stage 4 turn 1 (D15).
- **Budget left:** not measured.
- **Verdict:** D15 done; stage 4 gate 104 passed.
- **Done this chat:** D15 test + `on_end` WAV stop; handoff file for turn 2.
- **Open next:** D16, then D17, D18; stage 4 voice suite at close.
- **Do not redo:** D11–D15; stage 3 bridge fixes; D14 `_reject_unauthenticated`.
- **Files changed (cumulative deploy-fix):** `voice_bridge.py`, `tests/test_voice_bot_bridge.py`, `tests/test_voice_bot_bridge_cli.py`, `voice_panel_controller.py`, `tests/test_voice_panel_controller.py`, this handoff.
- **Blocked:** none.
- **First action:** D16 — Moshi join timeout vs second call.