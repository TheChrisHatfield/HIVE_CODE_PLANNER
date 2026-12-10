# Tasks: hive-desktop-v1 (R6c inspector)

**Spec:** [spec.md](./spec.md)  
**Plan:** [plan.md](./plan.md)

<!-- ROSETTA-NAV -->

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before executing tasks.

- **Spec:** [`spec.md`](./spec.md)
- **Plan:** [`plan.md`](./plan.md)
- **Delta micro:** [`hive-desktop-v1.md`](../../delta/20_micro/hive-desktop-v1.md)
- **Primary hooks:** `workflow.tools`, `runtime.inspect`

R6b live control (`hive_agent_*`) is already in source (Voice_Bot T057). These tasks add the inspector. Do not close Voice_Bot T042.

- [x] **HD-I001** Boundary ring (M1). `inspect_ring.py`: 64 **traces**, UUID minted by the GUI for invoke, echoed by mcp-serve. Wrap **`apply_mic`**, `dispatch_app_action`, and `call_tool`. Two rings (GUI then mcp-serve). Spans + `parent_id` + `status` `started`/`complete`/`dropped`. `apply_mic` is the Tk parent; `on_mic` is a UI-thread child; later gate/handshake spans may be workers with that parent. Set the invoke id on the UI thread before `apply_mic` (marshal/`after`). Do **not** record `hive_ping`, `hive_agent_live`, `hive_agent_catalog`, `hive_inspect_*`, `voice.live`, `launcher.catalog`, or `launcher.status`. Per-root control sidecar (`hive_root` in JSON); discover must not pick another instance (`ambiguous_launcher` on clash). `hive_agent_invoke` returns `correlation_id` (live/catalog do not mint). MCP: `hive_inspect_runtime` (list instances; no build stamp until HD-I002), `hive_inspect_trace` (`wait_ms` 0–30000). Control-plane GET `/v1/inspect/runtime` and `/v1/inspect/trace`, same Bearer as R6b. No `sys.settrace`. Proof: `tests/test_inspect_runtime.py` — fake talk (dispatch **and** bare `apply_mic`) names `apply_mic` and `on_mic`; a panel refusal notice is on that trace; ping does not add a trace; two roots do not share a temp file; missing GUI → `launcher_not_running`; bad token → unauthorized; `wait_ms` does not treat `started` as failed. PoC: `voice.talk` (Voice_Bot T058). Frozen paths allowed until HD-I002.

- [x] **HD-I002** Build stamp and source map (M2). Portable build writes `.hive/launcher/build-stamp.json` (`git_sha`, `hive_version`, `built_at`). `hive_inspect_source` maps `_MEIPASS` / frozen paths to `src/hive_planner/...`. If sha ≠ checkout HEAD, `source_mismatch: true`. Proof: unit map of a fake `_MEIPASS` path; stamp file after a dry write. Do not require a full portable rebuild in CI.

- [x] **HD-I003** Exceptions and metrics (M3). `call_tool` / dispatch failures store traceback text (stdlib `traceback`) under the same id. `hive_inspect_exception` returns type, message, traceback; redacts token/env. `hive_inspect_metrics` uses psutil when importable, else `metrics_unavailable`. Proof: handler raise → inspect_exception contains the function name; no token substring in payload.

- [x] **HD-I004** Scenario and compare (M4). `hive_inspect_scenario` is invoke + wait, not pytest; optional `name`. On complete, write redacted `.hive/launcher/traces/<id>.json` (cap 32) with `build_stamp`. `hive_inspect_compare` diffs two live ids **or** two saved files (`ok`, duration, span names, talk `speak_now`). Duration-only → `improved: false`. Proof: compare still works after the in-memory ring is cleared; two fake ok talks are not `improved` from duration; failed vs ok is not `improved`.

- [x] **HD-I005** Experimental DAP (M5, required, MCP). `inspect_dap.py`: non-portable `mcp-serve` with `HIVE_INSPECTOR=1` calls `debugpy.listen(("127.0.0.1", port))` (port `HIVE_INSPECTOR_PORT` or 5678), no `wait_for_client`. MCP tool `hive_inspect_dap` (`enable: true`) starts the same listen on a live mcp-serve. `hive_inspect_runtime` `mode` is `deep` and `dap.process` is `mcp-serve` when listening (overlay even if a GUI plane is up). GUI/`launcher` never starts DAP. Portable/`HivePlanner.exe` never starts DAP. Missing debugpy → `debugpy_unavailable`; MCP still serves. No `sys.settrace` on the operator GUI. PyInstaller `excludes` includes `debugpy`. Proof: `tests/test_inspect_dap.py` — mcp-serve+env listens; `hive_inspect_dap` listens; launcher+env does not; portable+env does not.

- [x] **HD-I006** MCP-driven debugger (M6, required). `inspect_debug.py`: worker-thread `bdb` on mcp-serve only. Tools `hive_inspect_break`, `hive_inspect_debug_run`, `hive_inspect_debug`, `hive_inspect_locals`. Sequential pause/continue so the agent can debug while using MCP without a parallel DAP client. `probe` target for no-GUI tests. Hive-only breakpoints. Redacted locals. Portable refused. No GUI `settrace`. No Moshi `0x00`. Proof: `tests/test_inspect_debug.py` (SC-009).

- [x] **HD-I007** Audio stutter inspect (2026-11-18). `hive_inspect_audio` + `GET /v1/inspect/audio`. Speaker counters on `SoundDeviceIO`; q8 step times from the child log; `classify.likely` splits Hive underrun vs GPU step. Unrecorded. No `0x00`. Proof: `tests/test_voice_audio_inspect.py`. Does not close Voice_Bot T042. Portable rebuild required before a frozen GUI hop returns live counters.

## Isolation (all slices)

Operator portable stays running. Experiments use a second folder or `py -3.11 -m hive_planner.launcher`. Inspect tools never send Moshi `0x00`. No merge/push tools.

## Integration wiring audit

- [x] Traced caller → handler → core (no layer break): MCP `voice.talk` / bare `apply_mic` → GUI ring → `hive_inspect_trace`; mcp-serve `call_tool` → mcp-serve ring. See `.cursor/rules/integration-wiring-audit.mdc`.
- [x] No false success when a sub-step failed or was skipped (`started` is not failed; missing GUI is `launcher_not_running`).
- [x] Integration-level validation evidence attached (`tests/test_inspect_runtime.py` on HD-I001). **2026-11-18:** `py -3.11 -m pytest tests/test_inspect_runtime.py tests/test_inspect_dap.py tests/test_inspect_debug.py tests/test_mcp_server.py::test_initialize_and_tools_list` → 27 passed. Fixture only; not a live inspect pass; does not close Voice_Bot T042.
- [x] Ping / inspect tools are not recorded; no Moshi `0x00` from inspect.

2026-11-18 — MCP inspect gap cascade (4 loops, 9-second pauses L1→L2, L2→L3, L3→L4; timed `time.sleep(9)` logged).
- L1 probe: 47 MCP tools match 47 handlers.
- L2 check: `wait_ms: 0` was treated as 30000 (`or 30000`); non-int `line` could raise; skip_line used raw vs canonic paths.
- L3 patch: `_inspect_wait_ms`; `break_bad_line`; canonic skip_line.
- L4 review: `tests/test_inspect_debug.py` + DAP + runtime + tools list → 28 passed. T042 stays open.

2026-11-18 — MCP inspect gap cascade re-run (4 loops, 9-second pauses logged).
- L1 probe: DAP stop payload; probe `left`/`right` ints; DAP port parse.
- L2 check: `hive_inspect_dap` `enable: false` overwrote `error` with `**row`; bad port/`left` could raise.
- L3 patch: `{**row, error: dap_stop_unsupported}`; `dap_bad_port`; `debug_bad_probe`.
- L4 review: 29 passed. T042 stays open.

2026-11-18 — Two four-loop cascades (debugger, then general MCP). 9-second pauses logged between loops in each set.
- Debugger L1–L2: `hive_inspect_debug` `status` waited the default 30 s when idle and reported `running`.
- Debugger L3–L4: idle returns immediately as `status: idle`; reset clears `settrace`. 16 debugger/DAP tests passed.
- MCP L1–L2: newline `voice_mcp_client` parse errors were answered with Content-Length.
- MCP L3–L4: `_FrameError` keeps newline framing on bad JSON lines. Combined inspect + `test_mcp_server` → 77 passed. T042 stays open.

2026-11-18 — Live MCP probe (`scripts/live_mcp_probe.py`, real `mcp-serve` stdio child, newline JSON-RPC). `ok: true`, 47 tools, ping, inspect runtime, debug `idle`, DAP stop code kept, `hive_agent_live` `launcher_not_running` (GUI not up), voice_status ok, probe complete total 5, bad JSON stayed newline. No G8 pass. T042 stays open.

2026-12-08 — Popups tethered to the main window (R7)
- Problem: a dialog reopened at its last absolute screen place, which could be on another monitor from the main window. Dialogs with no saved place centred on the main window only when the main window was on screen.
- Fix (src/hive_planner/launcher/popup_placement.py): each dialog title stores its place as an offset from the main window's top-left (`popup-offsets.json`). The offset is applied to wherever the main window is, clamped to the monitor that holds the main window; with no offset the dialog centres on the main window. Placement waits one callback after the window is made, because Tk reports a 1x1 size before then and the old clamp used the requested size of the wrong window (found by test: a 300x200 dialog at x=1720 on a 1920 screen).
- The old `popup-placements.json` is no longer read; each dialog centres on the main window once, then remembers its new offset.
- Spec: docs/specs/hive-desktop-v1/spec.md R7 amended; docs/delta/20_micro/hive-desktop-v1.md edge-case line amended.
- Tests: tests/test_popup_placement.py dialog block rewritten (offset, follows the main window to a second monitor, pulled back onto the main window's monitor, shared memory, unsaved centring, destroy save). 17 passed.
- Live on this PC (real monitor list, 4 monitors): with the main window at two places, the dialog landed on the main window's monitor both times.
- Not run: a real drag of a dialog between monitors; Windows message boxes stay with the system.

2026-12-08 — Tethered by default; last moved place remembered (R7, follow-up)
- Default: a dialog opens centered on the main window every time. Before this change a dialog saved its place on close even when the user never moved it, so the default was overridden after the first open.
- Fix: a dialog saves only after the user moves it (`moved` flag in `_track_moves`). A dialog moved and then closed keeps its place as an offset from the main window.
- Tests: tests/test_popup_placement.py: a dialog never moved saves nothing and stays tethered after the main window moves (new). 18 passed.
- Decision to confirm: a remembered place is an offset from the main window, so it moves with the main window. An absolute screen place was the alternative.

2026-12-08 — Popup memory for this run only (R7, follow-up 2)
- Change: the remembered place of a moved dialog is kept in memory (`SessionPlacementStore`, the default). Nothing is written to `popup-offsets.json`, and a new run starts with every dialog tethered to the main window.
- Note: a `popup-offsets.json` written by the earlier build stays on disk unread; it can be deleted.
- Tests: tests/test_popup_placement.py: default store is session-only and writes nothing; a new run forgets moved places; blank titles and overflow are ignored. 20 passed.
