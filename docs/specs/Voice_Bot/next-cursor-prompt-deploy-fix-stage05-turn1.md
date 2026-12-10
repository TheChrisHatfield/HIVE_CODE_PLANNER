# Cursor paste — Voice_Bot deploy-fix stage 5 of 8, turn 1 (D19)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot deploy-fix stage 5 of 8, turn 1 (STT/TTS/WAV, D19). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11.

Context: Stages 1–4 complete (D1–D18). Stage 5 covers D19–D21 from docs/specs/Voice_Bot/cursor-handoff-2026-11-15-voice-deploy-review.md. Grep the D-id only; do not load the full spec. One D-id per turn.

Status:
- Stage 4 closed: D15–D18 DONE. Panel gate `py -3.11 -m pytest tests/test_voice_panel_controller.py tests/test_voice_panel.py tests/test_voice_mic_recorder.py -q` — 105 passed; full voice suite `py -3.11 -m pytest tests -q -k voice` — 810 passed.
- D15 DONE: hang-up stops WAV recorder, discards, no submit (`test_hang_up_during_wav_recording_stops_the_recorder_and_sends_nothing`).
- D16 DONE: second Moshi start refused while prior worker alive (`test_second_mic_start_refused_while_prior_moshi_worker_still_alive`).
- D17 DONE: `notice_feed` → panel (`test_gate_refusal_reaches_panel_message_and_clears_listening`).
- D18 DONE: typed mic submit off Tk via `_start_typed_submit` (`test_typed_mic_submit_runs_off_the_tk_main_thread`, `test_typed_mic_submit_refusal_reaches_the_notice_feed`).
- D19 OPEN: `speak_via_pipecat` synthesizes any string (`voice_tts.py` ~176–180); gate so non-evidence / non-allowlisted text stays no-audio per R14/R32 (see stage-5 haiku).
- D20 OPEN: harden `wav_to_pcm16_mono` + `tests/test_voice_wav_input.py`.
- D21 OPEN: STT adapter WAV validation → `stt_failed`.

Gate after each D-id: `py -3.11 -m pytest tests/test_voice_bot_speak.py tests/test_voice_stt.py tests/test_voice_stt_runtime.py tests/test_voice_wav_input.py -q` (include `test_voice_wav_input.py` once D20 adds it; until then omit if missing).

Each D-id needs a test that fails before the fix and passes after. Trace each change to its caller (wiring audit) before marking done.

Stage 5 close (after D21): re-run `py -3.11 -m pytest tests -q -k voice` before stage 6.

Housekeeping: mark D19 DONE in `docs/specs/Voice_Bot/next-haiku-prompt-deploy-fix-stage05.md` when it lands.

First action: D19. Grep `_say` in `src/hive_planner/voice_task.py` and `PipecatVoiceAdapter.speak` in `src/hive_planner/voice_bot.py` (~1260–1296). Read `speak_via_pipecat` in `voice_tts.py`. Write a failing test that arbitrary / non-evidence canned text does not reach Pipecat TTS when product rules require evidence-only speech.

End every turn with a CONTINUE block: Last chat; Budget left; Verdict; Done this chat; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of stage 4 / prior chat)

- **Last chat:** deploy-fix stage 4 turn 4 (D18).
- **Budget left:** not measured.
- **Verdict:** Stage 4 complete; D18 done; `-k voice` 810 passed.
- **Done prior chat:** `_start_typed_submit` in `voice_panel_controller.py`; `tests/test_voice_typed_submit_thread.py`; async-submit test updates; D18 marked DONE in `next-haiku-prompt-deploy-fix-stage04.md`.
- **Open next:** D19, then D20, D21; stage 5 voice gate; full `-k voice` at stage 5 close.
- **Do not redo:** D1–D18; stage 4 panel/Moshi/notice/submit threading fixes.
- **Files changed (stage 4 tail):** `voice_panel_controller.py`, `voice_panel.py` (D17), `tests/test_voice_typed_submit_thread.py`, `tests/test_voice_panel_controller.py`, `tests/test_voice_mic_recorder.py`, `tests/test_voice_reply_spoken.py`, `next-haiku-prompt-deploy-fix-stage04.md`.
- **Blocked:** none.
- **First action:** D19 — evidence-only gate on `speak_via_pipecat` / `_say` / adapter.