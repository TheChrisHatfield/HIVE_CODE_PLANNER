# Impact packet — Hive barge-in hold (drop leftover agent play)

**Date:** 2026-11-24  
**Hook:** `change.impact`, `change.validation`  
**Spec:** `docs/specs/PersonaPlex_migrate/spec.md` PP21 live barge-in

## Change

Loud mic still dumps the speaker queue. Incoming `0x01` `play()` is dropped for `BARGE_IN_HOLD_S` (refreshed while the mic stays loud). Echo-mute does not extend during that hold, so leftover agent frames cannot refill the speaker or keep STT deaf. `BARGE_IN_LEVEL` is 0.10 so conversational raw RMS ~0.03 still dumps; hold starts even when the speaker callback holds the lock. The output callback also silences and clears leftover queue during hold. `open()`/`close()` clear the hold so the next Listen is not deaf. After the timed hold, decoded `0x01` is still dropped while leftover agent PCM stays at `BARGE_IN_LEVEL`, at most `BARGE_IN_TAIL_S`. A quieter frame or that timeout ends the skip so a silent gap cannot mute the next loud reply.

## Primary

- `src/hive_planner/voice_moshi.py`

## Secondary

- `docs/specs/PersonaPlex_migrate/spec.md`
- `tests/test_voice_moshi_conversation.py`

## Tests

- `py -3.11 -m pytest tests/test_voice_moshi_conversation.py::test_sounddevice_io_barge_in_drops_queued_agent_audio tests/test_voice_moshi_conversation.py::test_sounddevice_io_barge_in_drops_late_play_until_hold_ends tests/test_voice_moshi_conversation.py::test_feed_mic_loud_clears_echo_mute_and_blocks_new_mute tests/test_voice_moshi_conversation.py::test_silence_model_audio_does_not_echo_mute_the_mic tests/test_voice_moshi_conversation.py::test_mic_is_ignored_for_utterances_while_model_audio_plays -q`
