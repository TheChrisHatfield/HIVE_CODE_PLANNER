# Impact: hive_inspect_audio

**Date:** 2026-11-18
**Spec:** hive-desktop-v1 HD-I007 / Voice_Bot audio inspect

## Why

Speaker-buffer tweaks changed pitch and still stuttered. Inspect had no underrun vs GPU-step split.

## Primary

- `src/hive_planner/voice_audio_inspect.py`
- `src/hive_planner/voice_moshi.py` (counters)
- `src/hive_planner/launcher/agent_control.py` (`GET /v1/inspect/audio`)
- `src/hive_planner/mcp_server.py` (`hive_inspect_audio`)

## Tests

- `tests/test_voice_audio_inspect.py`
- `tests/test_mcp_server.py` (tool listed)

## Live

Rebuild portable GUI so the hop reads counters from the call process. Does not rewrite G7. Does not close T042.

`log_first_ms` is the first `batched step` after the last `warming up the model` in the append-only child log, not the first step ever written to that file. A late window step is not used as warmup when this launch has not logged a step yet.
