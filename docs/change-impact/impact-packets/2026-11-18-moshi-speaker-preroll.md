# Impact: Moshi speaker preroll + TF32

**Date:** 2026-11-18
**Spec:** Voice_Bot R37 speaker preroll

## Why

After CUDA graphs, live T10 steps are ~78–87 ms vs 80 ms frames. The speaker callback drained immediately, so each slip was a gap. User still heard stutter.

## Primary

- `src/hive_planner/voice_moshi.py` — 4-frame preroll, prime once per open, 2 s cap
- `scripts/moshi_q8_server.py` — TF32 matmul

## Tests

- `tests/test_voice_moshi_conversation.py::test_sounddevice_io_routes_mic_blocks_and_drains_playback`

## Live

GUI must restart to load preroll. q8 child must restart to load TF32. Does not hide a 4 s ARC encode.
