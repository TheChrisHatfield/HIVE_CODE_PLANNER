# Impact: live launcher agent control (R6b)

**Date:** 2026-11-17  
**Spec:** Voice_Bot T057 / R6b; hive-desktop-v1 R6b  
**Hook:** `workflow.tools`, `voice.experience`, `change.impact`

## Primary

- `src/hive_planner/launcher/agent_control.py` — loopback HTTP plane + token file
- `src/hive_planner/launcher/app.py` — start/stop plane with the GUI
- `src/hive_planner/launcher/voice_panel.py` — `apply_mic` (same as the mic button)
- `src/hive_planner/mcp_server.py` — `hive_agent_catalog` / `hive_agent_live` / `hive_agent_invoke`

## Secondary

- Spec/plan/tasks/delta for Voice_Bot and hive-desktop-v1 R6b
- Tests: `tests/test_agent_control.py`, `tests/test_mcp_server.py`, `tests/test_voice_panel.py`

## Tertiary

- Portable rebuild required before the running `HivePlanner.exe` serves the plane
- Cursor must reload hive-planner MCP to list the new tools

## Risk

- Token file in `%TEMP%` is process-scoped; tests override `HIVE_AGENT_CONTROL_FILE`
- mcp-serve still does not send Moshi `0x00`
- T042 live mic remains open
