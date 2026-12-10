# Impact: Moshi speaker device rate + 320 ms callback

**Date:** 2026-11-18
**Spec:** Voice_Bot R37 speaker preroll

## Why

Live T10 q8 after graphs sat at 80–85 ms/frame. The user still could not understand playback. Mic path was fine (Moshi transcribed speech). An 80 ms PortAudio callback at 24 kHz on a 48 kHz Windows mixer punches holes and plays at the wrong speed.

## Primary

- `src/hive_planner/voice_moshi.py` — mix-rate output, linear resample, 16-frame preroll, 320 ms blocksize

## Tests

- `tests/test_voice_moshi_conversation.py` (preroll drain, latency fallback, 24 kHz → 48 kHz resample)

## Live

GUI must rebuild/restart. Does not rewrite G7. Does not close T042.
