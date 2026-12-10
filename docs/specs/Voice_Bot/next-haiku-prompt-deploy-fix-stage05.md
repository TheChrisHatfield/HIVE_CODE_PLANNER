=== PASTE INTO HAIKU ===

Voice_Bot **deploy-fix stage 5 of 8** — STT / TTS / WAV. Files: `voice_tts.py`, `voice_stt.py`, `voice_bot.py` (adapter wiring).

D19–D21. R14/R32: spoken text from evidence path only where product requires; if spec conflict, fix code + test, note in Continue.

| Turn | Id | Fix target |
|------|-----|------------|
| 1 | ~~**D19**~~ **DONE** | Gate `speak_via_pipecat` / `_say` so non-evidence canned lines stay no-audio unless explicitly allowed (`PipecatVoiceAdapter.speak(text, evidence=False)`; tests `test_pipecat_speak_refuses_canned_text_without_evidence`, `test_pipecat_speak_with_evidence_synthesizes_and_plays`, `test_runner_speech_event_uses_audio_enabled_adapter`) |
| 2 | ~~**D20**~~ **DONE** | Harden `wav_to_pcm16_mono` + add `tests/test_voice_wav_input.py` cases (stereo, odd length, bad header) |
| 3 | ~~**D21**~~ **DONE** | STT adapter: validate WAV/PCM before faster-whisper; map errors to `stt_failed` |

Gate: `py -3.11 -m pytest tests/test_voice_bot_speak.py tests/test_voice_stt.py tests/test_voice_stt_runtime.py tests/test_voice_wav_input.py -q` — after D19: 75 passed; full `-k voice` 812 passed.

Cursor paste (next chat): `docs/specs/Voice_Bot/next-cursor-prompt-deploy-fix-stage05-turn2.md` (stage 5, D20).

**First action:** stage 5 close — run `py -3.11 -m pytest tests -q -k voice` (D19–D21 DONE).

CONTINUE: `Deploy-fix: stage 5 of 8`.

=== END PASTE ===