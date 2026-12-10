# Impact: speaker floor rebuffer

**Date:** 2026-11-19
**Spec:** Voice_Bot speaker preroll / live inspect

## Why

Forced-unmute inspect window (`.hive/inspect/stutter-force-speak-20261119T051530Z.json`): q8 median ~78 ms, `pa_underflows` 0, queue 0→3528 (one mix-rate block), 11 underruns / 44 callbacks. After preroll the live queue never rebuilt, so arrival jitter was stutter.

## Primary

- `src/hive_planner/voice_moshi.py` — `PLAY_FLOOR_FRAMES` / `PLAY_REFILL_FRAMES`; snapshot `floor_samples` / `refill_samples` / `rebuffering`. `open()` must not clear `_muted` (panel can mute before handshake `open()`).
- `src/hive_planner/voice_audio_inspect.py` — `speaker_refill_wait`
- `docs/specs/Voice_Bot/spec.md`

## Tests

- `tests/test_voice_moshi_conversation.py`
- `tests/test_voice_audio_inspect.py`

## Live

Needs a portable rebuild. Live hop 2026-11-19: floor/refill is in the GUI (`floor_samples` 7056 at 44.1 kHz) but refill-wait gulped mid-speech (`underruns` 0). Floor unprime only after 0.5 s idle `play()`. A latched refill still drains when `play()` is live. Unmute after `primed_once` latches refill so the first chunk is not held for keep-8. Confirm `speaker_refill_wait` stays off while `last_play_gap_ms` is ~80. Does not rewrite G7. Does not close T042.
