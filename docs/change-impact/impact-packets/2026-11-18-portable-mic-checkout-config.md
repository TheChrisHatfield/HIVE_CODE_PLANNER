# Impact: portable mic missed checkout Moshi config

**Date:** 2026-11-18  
**Hook:** `voice.experience`, `runtime.inspect`, `change.validation`  
**Spec:** Voice_Bot 2026-11-17 mic without project (Hive checkout config, else R21 defaults)

## Live

Rebuilt GUI pid 48456. `hive_inspect_scenario` `voice.talk` returned listening/speak_now with `stt_not_configured`, then the worker gate set `moshi_unavailable` and the mic went off. Portable hive_root has no `.hive/voice-bot/config.json`; defaults have no q8 weights, so frozen `moshi_installed()` fails.

## Primary

- `src/hive_planner/voice_bot.py` — `resolve_voice_bot_config_root` walks parents for checkout config
- `src/hive_planner/launcher/voice_panel_controller.py` — mic/prestart uses that root
- `src/hive_planner/mcp_server.py` — inspect stack uses the same root; scenario waits out `connecting`

## Tests

- `tests/test_voice_panel_controller.py`
- `tests/test_inspect_runtime.py`
