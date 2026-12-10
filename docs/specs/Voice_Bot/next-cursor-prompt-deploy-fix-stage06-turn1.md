# Cursor paste — Voice_Bot deploy-fix stage 6 of 8, turn 1 (D22)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot deploy-fix stage 6 of 8, turn 1 (Moshi duplex + child processes, D22). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11.

Context: Stages 1–5 complete (D1–D21). Stage 6 covers D22–D25 from docs/specs/Voice_Bot/cursor-handoff-2026-11-15-voice-deploy-review.md. Grep the D-id only; do not load the full spec. One D-id per turn.

Status:
- Stage 5 closed: D19–D21 DONE. Full `py -3.11 -m pytest tests -q -k voice` = 836 passed.
- D19: evidence-only Pipecat gate (canned lines silent with audio_enabled; only evidence outcome text synthesizes).
- D20: `wav_to_pcm16_mono` hardened in `src/hive_planner/voice_tts.py` (truncated data, mid-frame stereo, zero frames refused as tts_failed). Tests in `tests/test_voice_wav_input.py`.
- D21: `validate_wav` in `src/hive_planner/voice_stt.py`; both `transcribe` and `transcribe_file` refuse non-16-bit-PCM/corrupt WAV as stt_failed before the model runs. Tests in `tests/test_voice_stt.py`.
- D22 OPEN: lock around `MoshiSession` websocket send/recv (race between feed_mic and recv_frame / run_conversation).
- D23–D25 OPEN (later turns): `_probe_hold` closes previous held socket; Moshi autostart + ACP wait-after-kill / job-or-stop() contract; ACP Popen CREATE_NO_WINDOW on win32.

Gate after each D-id: `py -3.11 -m pytest tests/test_voice_moshi.py tests/test_voice_moshi_conversation.py tests/test_voice_acp.py tests/test_voice_moshi_server.py -q`

Each D-id needs a test that fails before the fix and passes after. Prefer minimal locks/waits over large refactors. Trace each change to its callers (wiring audit).

First action: D22. Grep `feed_mic`, `recv_frame`, `run_conversation` and `MoshiSession` in `src/hive_planner/voice_moshi.py` to find the shared socket use. Write a failing concurrency test in `tests/test_voice_moshi_conversation.py` (or `tests/test_voice_moshi.py`) before adding the lock.

Housekeeping: mark D22 DONE in `docs/specs/Voice_Bot/next-haiku-prompt-deploy-fix-stage06.md` when it lands.

Open product notes: with `audio_enabled`, canned lines stay silent; only evidence outcome text may synthesize (D19, do not reopen).

End every turn with a CONTINUE block: Last chat; Budget left; Verdict; Done this chat; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of stage 5, prior chat)

- **Last chat:** deploy-fix stage 5 (D19–D21), closed.
- **Budget left:** not measured.
- **Verdict:** stage 5 closed; `-k voice` 836 passed.
- **Done prior chat:** D20 decoder hardening + tests; D21 `validate_wav` + tests; both marked DONE in `next-haiku-prompt-deploy-fix-stage05.md`.
- **Open next:** D22 (stage 6), then D23–D25; stage 6 gate.
- **Do not redo:** D1–D21.
- **Files changed (D20–D21):** `src/hive_planner/voice_tts.py`, `src/hive_planner/voice_stt.py`, `tests/test_voice_wav_input.py`, `tests/test_voice_stt.py`, `docs/specs/Voice_Bot/next-haiku-prompt-deploy-fix-stage05.md`.
- **Blocked:** none.
- **First action:** D22 as described in the paste block.
</contents>
