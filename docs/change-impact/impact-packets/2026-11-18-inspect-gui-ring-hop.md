# Impact: inspector GUI ring hop (next portable)

**Date:** 2026-11-18  
**Hook:** `runtime.inspect`, `change.validation`  
**Spec:** hive-desktop-v1 HD-I001–I004 (no behavior rewrite)

## Primary

- `src/hive_planner/mcp_server.py` — `hive_inspect_scenario` / `hive_inspect_exception` fetch GUI traces over loopback; persist copies; clamp debug `wait_ms`
- `src/hive_planner/launcher/inspect_ring.py` — saved traces basename-only; resolve GUI `hive_root`; metrics label mcp-serve + optional GUI RSS

## Secondary

- `tests/test_inspect_runtime.py`
- Compare still uses `resolve_trace` (now also the portable hive_root sidecar folder)

## Tertiary

- Portable rebuild still required to ship this into `HivePlanner.exe`
- T042 live mic remains open

## Six-loop cascade (2026-11-18)

- Debug worker errors redacted; invoke body cap 1MB; scenario `inspect_error` when GUI trace hop fails.
- Runtime stack uses the live GUI `hive_root` config, not only the MCP checkout.
- GUI persist of completed talks only while the control server is up (`set_gui_hive_root`); mic clicks do not write the checkout `.hive` folder in tests.

## Review 2 (2026-11-18)

- Mic-button `ensure_correlation_id` must not write the context var; only `dispatch_app_action` sets it, or every click reused one id on the Tk thread.
- Span `finish` redacts errors; `apply_mic` stores `record_exception`; `hive_inspect_trace` falls back to saved `.hive/launcher/traces` when the GUI ring missed.

## Tests

- `tests/test_inspect_runtime.py`
- `tests/test_inspect_debug.py` (`wait_ms` clamp)
