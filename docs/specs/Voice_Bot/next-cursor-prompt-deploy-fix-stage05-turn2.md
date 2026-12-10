# Cursor paste — Voice_Bot deploy-fix stage 5 of 8, turn 2 (D20)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot deploy-fix stage 5 of 8, turn 2 (STT/TTS/WAV, D20). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11.

Context: Stages 1–4 complete (D1–D18). Stage 5 covers D19–D21 from docs/specs/Voice_Bot/cursor-handoff-2026-11-15-voice-deploy-review.md. Grep the D-id only; do not load the full spec. One D-id per turn.

Status:
- Stage 4 closed: D15–D18 DONE. Panel gate 105 passed; full voice suite baseline 810 passed (pre–stage 5).
- D19 DONE: evidence-only Pipecat gate — `PipecatVoiceAdapter.speak(text, *, evidence=False)` returns no-audio for canned lines; `_say(..., evidence=True)` only on completed/failed outcome summaries; Moshi forwards flag. Tests: `test_pipecat_speak_refuses_canned_text_without_evidence`, `test_pipecat_speak_with_evidence_synthesizes_and_plays`, `test_runner_speech_event_uses_audio_enabled_adapter` (evidence flag wiring). Post-D19 gate 75 passed; full `-k voice` 812 passed.
- D20 OPEN: harden `wav_to_pcm16_mono` in `src/hive_planner/voice_tts.py` (~74–94); add decoder cases to `tests/test_voice_wav_input.py` (file exists for mic path fence — add `wav_to_pcm16_mono` section: stereo downmix, odd frame length, bad RIFF/header, non-16-bit width).
- D21 OPEN: STT adapter WAV validation → `stt_failed`.

Gate after each D-id: `py -3.11 -m pytest tests/test_voice_bot_speak.py tests/test_voice_stt.py tests/test_voice_stt_runtime.py tests/test_voice_wav_input.py -q`

Each D-id needs a test that fails before the fix and passes after. Trace each change to its caller (wiring audit): `wav_to_pcm16_mono` is used by `SapiTTSService.run_tts` and `synthesize_via_pipecat` in `voice_tts.py`.

Stage 5 close (after D21): re-run `py -3.11 -m pytest tests -q -k voice` before stage 6.

Housekeeping: mark D20 DONE in `docs/specs/Voice_Bot/next-haiku-prompt-deploy-fix-stage05.md` when it lands.

First action: D20. Read `wav_to_pcm16_mono` and callers (`build_sapi_tts_service` / `synthesize_via_pipecat`). Write failing tests in `tests/test_voice_wav_input.py` for stereo, truncated/odd PCM, and corrupt WAV before changing the decoder.

Open product note (from D19, do not reopen unless spec says so): with `audio_enabled`, canned lines stay silent; only evidence outcome text may synthesize.

End every turn with a CONTINUE block: Last chat; Budget left; Verdict; Done this chat; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of stage 5 turn 1 / prior chat)

- **Last chat:** deploy-fix stage 5 turn 1 (D19).
- **Budget left:** not measured.
- **Verdict:** D19 done; stage 5 gate 75 passed; full `-k voice` 812 passed.
- **Done prior chat:** `evidence` kw on `VoiceAdapter.speak`; `PipecatVoiceAdapter` no-audio when `evidence=False`; `_say` evidence on outcome only; Moshi delegate; speak/interrupt/moshi test stub updates; D19 marked DONE in `next-haiku-prompt-deploy-fix-stage05.md`.
- **Open next:** D20, then D21; stage 5 voice gate; full `-k voice` at stage 5 close.
- **Do not redo:** D1–D19; evidence-only TTS gate and `_say` wiring.
- **Files changed (D19):** `src/hive_planner/voice_bot.py`, `src/hive_planner/voice_moshi.py`, `src/hive_planner/voice_task.py`, `tests/test_voice_bot_speak.py`, `tests/test_voice_bot_interrupt.py`, `tests/test_voice_moshi.py`, `docs/specs/Voice_Bot/next-haiku-prompt-deploy-fix-stage05.md`.
- **Blocked:** none (optional product question: speak approval/question prompts when audio on).
- **First action:** D20 — failing WAV decoder tests, then harden `wav_to_pcm16_mono`.