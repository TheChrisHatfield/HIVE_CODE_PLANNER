# Impact: greeting seed + speaker keep buffer

**Date:** 2026-11-18
**Spec:** Voice_Bot speaker preroll; R41 q8 launcher wrap

## Why

Live MCP talk: Moshi `[Display Model]` was English word salad with RAG skipped (`num_turns==0`). Speaker underran while q8 steps were ~78 ms because the queue emptied after preroll.

## Primary

- `src/hive_planner/voice_moshi.py` — re-arm `PLAY_KEEP_FRAMES` only after `PLAY_IDLE_UNPRIME_S` (0.5 s), not the 0.16 s underrun window; snapshot `primed_once` / mix-rate `keep_samples` / `start_samples`
- `src/hive_planner/voice_audio_inspect.py` — `speaker_keep_wait` / `speaker_preroll_wait` only while `open` (hang-up snapshot must not look like a wait)
- `src/hive_planner/voice_moshi_generation.py` — `install_empty_turn_seed`
- `scripts/moshi_q8_server.py` — install seed after R40 wrap
- `docs/specs/Voice_Bot/spec.md`

## Tests

- `tests/test_voice_moshi_conversation.py`
- `tests/test_voice_moshi_generation.py`
- `tests/test_voice_audio_inspect.py`

## Live

Needs q8 child restart (portable rebuild). Does not autostart llama.cpp. Does not rewrite G7. Does not close T042.
