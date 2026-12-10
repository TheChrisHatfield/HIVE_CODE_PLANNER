# Impact: MCP Settings list + timeout

**Date:** 2026-11-17  
**Hook:** `workflow.tools`, `change.validation`  
**Spec:** `docs/specs/hive-desktop-v1/spec.md` R6; `docs/specs/Voice_Bot/spec.md` R39 settings exposure

## Primary

- `src/hive_planner/launcher/mcp_servers.py` — `format_mcp_server_summary`
- `src/hive_planner/launcher/service.py` — `peek_hive_planner_mcp` includes `servers`
- `src/hive_planner/launcher/app.py` — Agent MCP status lists servers; Voice Bot `mcp_timeout_s`
- `src/hive_planner/launcher/voice_panel_controller.py` — `status` + `set_mcp_timeout_s`

## Secondary

- `docs/specs/hive-desktop-v1/spec.md`, `docs/delta/20_micro/hive-desktop-v1.md`, Voice_Bot spec, `user_guide.py`
- Active project `.cursor/mcp.json` (read-only list; Enable/Disable still only hive-planner)

## Tests

- `tests/test_mcp_servers.py`
- `tests/test_voice_settings_exposure.py`

## Out of scope

Editing arbitrary third-party MCP env/args; per-tool Cursor allow-list; spawning `mcp-serve` from Settings to ping.
