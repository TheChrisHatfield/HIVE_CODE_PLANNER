# Impact packet — inspector speech-child labels

**Date:** 2026-11-24  
**Hook:** `change.validation`, `voice.moshi`  
**Spec:** PersonaPlex_migrate PP10 / PP20 (inspectors name the active speech child)

## Change

MCP `hive_voice_status` and `hive_inspect_runtime` report `speech_child` / `speech_label` / `speech_launcher`. PersonaPlex is labeled when that child is active. `moshi_http` and encoder/Qwen fields stay. Tool descriptions no longer say the speech hop is only Moshi.

## Primary

- `src/hive_planner/voice_bot.py` (`speech_child_inspect`)
- `src/hive_planner/mcp_server.py`
- `src/hive_planner/launcher/voice_panel_controller.py`

## Tests

- `py -3.11 -m pytest tests/test_mcp_server.py::test_voice_status_and_inspect_runtime_name_speech_child tests/test_mcp_server.py::test_voice_timeout_and_status_round_trip -q`
