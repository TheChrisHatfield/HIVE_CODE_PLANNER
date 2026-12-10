# Impact: speaker blocksize one Moshi frame

**Date:** 2026-11-18
**Spec:** Voice_Bot speaker preroll / live inspect

## Why

GUI `hive_inspect_audio` on a live call: q8 median ~78 ms, PortAudio underflows 0, underruns ≈ draining callbacks (185/212, 307/337). Each `play()` is one mix-rate frame (3528 at 44.1 kHz). A 4-frame host callback needs four of those per wake; the queue never rebuilt past preroll (`max_queue_samples` = preroll).

## Primary

- `src/hive_planner/voice_moshi.py` — `PLAY_OUT_BLOCK_FRAMES = 1`; snapshot `out_block_samples` is the opened `blocksize` (0 if the host default attempt won), plus `last_callback_samples` / `last_filled_samples`
- `docs/specs/Voice_Bot/spec.md`

## Tests

- `tests/test_voice_moshi_conversation.py` (blocksize uses the constant)
- `tests/test_voice_audio_inspect.py`

## Live

Needs a portable rebuild. Confirm underruns no longer track 1:1 with callbacks. Does not rewrite G7. Does not close T042.
