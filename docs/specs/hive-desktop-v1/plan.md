# Plan: hive-desktop-v1 (R6c inspector)

**Hook:** `workflow.tools`, `runtime.inspect`, `change.validation`  
**Spec:** [spec.md](./spec.md)  
**Delta:** [hive-desktop-v1.md](../../delta/20_micro/hive-desktop-v1.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before editing this plan.

- **Spec:** [`spec.md`](./spec.md)
- **Tasks:** [`tasks.md`](./tasks.md)
- **Delta micro:** [`hive-desktop-v1.md`](../../delta/20_micro/hive-desktop-v1.md)
- **Voice talk PoC:** [`../Voice_Bot/tasks.md`](../Voice_Bot/tasks.md) T058

## Approach

Keep mcp-serve and the GUI as two processes. Add stdlib rings: GUI around **`apply_mic`** and `dispatch_app_action`; mcp-serve around `call_tool`. Do not record GET live/catalog/status. Inspect lookup is GUI then mcp-serve, via **`GET /v1/inspect/runtime`** and **`GET /v1/inspect/trace`** on the existing control plane (same Bearer). Cursor uses `hive_inspect_*` on that token. Do not add OpenTelemetry to the GUI (R5). DAP listen is HD-I005. **HD-I006** is the agent debugger: break/run/step/locals as MCP tools on an mcp-serve worker (`bdb`), sequential wait-for-pause. Never `settrace` the GUI. Never on the operator portable. Invoke returns `correlation_id`; live/catalog do not mint. Set the id on the UI thread before `apply_mic`. `hive_inspect_trace` may `wait_ms`. Build stamp and `_MEIPASS`→`src/` map stay HD-I002.

Voice_Bot owns the talk-path proof (T058). This plan owns the ring, tools, build stamp, compare, and isolation rules.

## File targets

| File | Change |
|------|--------|
| `src/hive_planner/launcher/inspect_ring.py` | Traces/spans, mint id, redaction, wait, frozen→src map (I002) |
| `src/hive_planner/launcher/voice_panel.py` | `apply_mic` records a span (click and MCP) |
| `src/hive_planner/launcher/agent_control.py` | Mint id on dispatch; inspect GET; echo id |
| `src/hive_planner/mcp_server.py` | Wrap `call_tool`; register inspect tools including `hive_inspect_dap`; echo GUI id |
| `scripts/build_portable.ps1` | Write `.hive/launcher/build-stamp.json` |
| `src/hive_planner/launcher/inspect_dap.py` | HD-I005 `debugpy.listen` on mcp-serve |
| `src/hive_planner/launcher/inspect_debug.py` | HD-I006 MCP `bdb` worker debugger |
| `tests/test_inspect_runtime.py` | Ring, redaction, mismatch flag, missing GUI |
| `tests/test_inspect_dap.py` | mcp-serve listen; GUI/portable refuse; `hive_inspect_dap` tool |
| `tests/test_inspect_debug.py` | break/run/locals/continue; hive-only; portable refuse |

## Safety

- Boundary `inspect.stack` only on the operator GUI.
- `HIVE_INSPECTOR=1` is a second process.
- Token and secrets never in inspect payloads.
- Per-root control files so two GUIs cannot steal invoke.
- Do not record ping/inspect tools.
- Durable trace files for compare across rebuild (HD-I004).
- DAP listen is HD-I005. MCP break/step/locals are HD-I006 on an mcp-serve worker only; never `settrace` on the operator GUI or portable; never attach to another pid.

## Validation

Fixture: invoke `voice.talk` on a fake panel records frames through `apply_mic`. `hive_inspect_compare` of two ok talks is not a pass from duration alone. Live portable pin after rebuild is operator-run (Voice_Bot T042 still open).
