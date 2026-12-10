# Impact packet: q8 step counter (Voice_Bot, 2026-11-19)

## Change
- `src/hive_planner/voice_moshi_generation.py`: new `install_step_counter` (wraps `LMGen.step`, logs `q8 step count=... rate=.../s`).
- `scripts/moshi_q8_server.py`: installs the counter before `server.main()`.
- `src/hive_planner/voice_audio_inspect.py`: `parse_q8_step_counters`; `moshi_step_summary` exposes `q8_step_count`, `q8_step_rate_per_s`, `q8_step_window_s`.
- `tests/test_voice_moshi_step_counter.py` (new, 5 tests).
- `docs/specs/Voice_Bot/spec.md` (Audit inspect bullet, 2026-11-19 row).

## Effects
- Primary: q8 child log gains one line about every 5 s; `hive_inspect_audio` `moshi_steps` gains three keys.
- Secondary: `classify_stutter` does not read the new keys (no behavior change there).
- Tertiary: the q8 child now wraps `LMGen.step` in-process. Pass-through only; no change to the generated tokens.

## Tests
- `py -3.11 -m pytest tests/test_voice_moshi_step_counter.py tests/test_voice_audio_inspect.py tests/test_voice_moshi_conversation.py -q` -> 55 passed.

## Not yet proven
- The portable bundle copies `scripts/moshi_q8_server.py` at build time. The portable child will not emit the counter until the portable is rebuilt.
- No live GPU probe yet. The hive-planner MCP server was not connected this chat.

## Downstream impact
- Interface: `moshi_steps` gains optional keys. Existing keys unchanged.
- Docs: spec Audit inspect bullet updated. `docs/change-impact/*-map.md` not regenerated.
