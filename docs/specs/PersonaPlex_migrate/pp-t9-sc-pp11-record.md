# PP-T9 — SC-PP11 / PP-E1

**Date:** 2026-11-23

| Item | Result |
|---|---|
| Live `other_mimi` encode/decode in `opus_loop` | **skipped** (warmup may still call it) |
| STT in `opus_loop` | **not present** |
| PCM catch-up yield | `await asyncio.sleep(0)` after each frame |
| Live 12.5 Hz after `0x00` | **not measured** (no q8 live Hive talk) |
| SC-PP11 | **fail closed** |
| PP-E1 | **fail closed** (not Voice_Bot G7) |
| Blocks | PP-T11 / PP13 until a live step-rate row holds |

Do not treat this file as an SC-PP11 or PP-E1 pass.

## Live step rate, 2026-12-08 (Voice_Bot R53f)

First measurement of the live rate. One PC, two Tesla T10, q8 weights, CUDA graphs on, default prompt (37 frames). The mic was a recorded sentence sent in real time through the Hive gate and `talk()`; no sound device.

| Item | Before | After |
|---|---|---|
| `q8 step` rate in 5 s windows after `0x00` | 9.34 to 9.65 a second | 12.45 to 13.08 a second |
| Frames returned | 379 of 500 in 40 s | 748 of 750 in 60 s, twice |
| Gap between frames at the client, median | 109 ms | 78 ms |
| One frame on the model alone | 104.1 ms | 74.2 ms (with 128 pinned slots) |
| 12.5 Hz step rate (the SC-PP11 number) | not met; never measured before this date | **met on this run** |

What changed in the working copy: the depformer skips the caller's 8 books when they are already provided (25.0 ms to 12.0 ms); the pinned prompt re-encodes whole blocks of 64 slots in use, not all 512 (about 12 ms to about 1.5 ms); the frame loop skips its 1 ms wait when a frame is in hand. Detail, proofs of equal output, and three rejected approaches: Voice_Bot `spec.md` R53f.

Limits of this row: one PC, one prompt length, 2 minutes of calls, no microphone or speaker. A prompt over 64 frames re-encodes more slots and was not timed. `pp-t9-sc-pp11-record.json` is unchanged and still fail-closed: its row needs a live microphone, and this run had none. PP-E1 is not claimed here.
