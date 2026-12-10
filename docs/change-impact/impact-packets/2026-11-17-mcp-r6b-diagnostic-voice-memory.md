# Impact: MCP R6b diagnostic / voice / memory tools

**Date:** 2026-11-17  
**Hook:** `workflow.tools`, `change.validation`  
**Spec:** `docs/specs/hive-desktop-v1/spec.md` R6b; Voice_Bot R39 note

## Primary

- `src/hive_planner/mcp_server.py` — new tools wrap existing APIs (no new domain logic); allowlist required in schema; known-tool crashes return `{ok:false}` not JSON-RPC -32603; wiring record skipped is not ok; accept role validated like handoff

## Secondary

- hive-desktop spec/delta, Voice_Bot spec, `user_guide.py`
- Cursor must reload MCP to see new tools

## Tests

- `tests/test_mcp_server.py`

## Out of scope

Merge/deploy/push; Voice mic/talk/live-prompt/Moshi handshake from MCP.
