# Spec: hive-desktop-v1

**Hook:** `workflow.tools`, `workflow.project_bootstrap`, `runtime.inspect`  
**Delta:** [hive-desktop-v1.md](../../delta/20_micro/hive-desktop-v1.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before implementation.

- **Delta micro:** [`hive-desktop-v1.md`](../../delta/20_micro/hive-desktop-v1.md)
- **Plan:** [`plan.md`](./plan.md)
- **Tasks:** [`tasks.md`](./tasks.md)
- **Primary hooks:** `workflow.tools`, `workflow.project_bootstrap`, `runtime.inspect`
- **Voice talk PoC:** [`../Voice_Bot/tasks.md`](../Voice_Bot/tasks.md) T058

## What

Self-contained native desktop window for Hive Planner workflows.

## User Scenarios & Testing

### User Story 1 — MCP talk inspect (Priority: P1)

As a coding agent, I invoke `voice.talk` through MCP and later read the same `correlation_id` with spans that name `apply_mic` and `on_mic`.

**Independent Test:** Fake talk via `hive_agent_invoke` returns one id; `hive_inspect_trace` lists those span names. No live mic.

**Acceptance Scenarios:**

1. **Given** a control plane and a fake panel, **When** MCP `voice.talk` runs, **Then** invoke returns `correlation_id` and the GUI ring has a started or complete trace for that id.
2. **Given** that id, **When** `hive_inspect_trace` runs, **Then** spans name `apply_mic` and `on_mic` and the worker span has `parent_id`.

### User Story 2 — Bare mic inspect (Priority: P1)

As an operator, I press the mic button and the same wrap records a trace without going through MCP.

**Independent Test:** Bare `apply_mic(True)` on a fake panel mints or reuses one id; inspect lists `apply_mic`.

**Acceptance Scenarios:**

1. **Given** the GUI ring, **When** `apply_mic(True)` is called without MCP, **Then** a trace exists and names `apply_mic`.
2. **Given** a gate refusal the panel would show, **When** inspect reads that id, **Then** the notice is on the trace and the id does not change.

### User Story 3 — Instance isolation (Priority: P1)

As an operator running a second experimental GUI, I cannot steal invoke from the daily portable.

**Independent Test:** Two roots do not share a temp sidecar; clash returns `ambiguous_launcher`.

**Acceptance Scenarios:**

1. **Given** two live roots, **When** discover runs without a matching `hive_root`, **Then** the tool does not pick the other instance.
2. **Given** no GUI plane, **When** a GUI-backed inspect tool runs, **Then** the error is `launcher_not_running`.
3. **Given** a bad loopback token, **When** inspect or invoke runs, **Then** the error is unauthorized.

### User Story 4 — Experimental DAP (Priority: P1)

As a coding agent, I attach DAP to a second Hive launcher started with `HIVE_INSPECTOR=1`, and I cannot attach that way through mcp-serve or the operator portable.

**Independent Test:** Fake `maybe_start_dap(role="launcher")` with the env set calls listen on 127.0.0.1; `role="mcp-serve"` and portable runtime do not.

**Acceptance Scenarios:**

1. **Given** `HIVE_INSPECTOR=1` and a non-portable launcher, **When** the GUI starts, **Then** DAP listens on loopback and `hive_inspect_runtime` `mode` is `deep`.
2. **Given** the same env, **When** `mcp-serve` starts, **Then** DAP does not listen.
3. **Given** a portable runtime, **When** the GUI starts with the env set, **Then** DAP does not listen.

### Edge Cases

- `hive_inspect_trace` with `wait_ms` 0–30000 does not treat `started` as a failed call.
- `hive_ping`, `hive_agent_live`, `hive_agent_catalog`, and `hive_inspect_*` are not recorded.
- Frozen `_MEIPASS` paths are allowed until HD-I002; that is not a T058 fail.
- Inspect tools never send Moshi `0x00`. Voice_Bot T042 stays open.

## Requirements

### R1 — Native GUI (no browser)

`hive_planner.launcher` opens a tkinter window. Must not require or open a web browser.

### R2 — VoiceFlow-inspired styling

Reuse KOKORO cream/emerald palette (`#faf8f5`, `#10b981`) and card layout patterns from `tts_overlay_unified.py`.

### R3 — Onboarding + dashboard

First-run wizard; then Home (ci-check, map sync, **Loop controls**, and a **CodeSpec** button, grouped under editable headings; **Arrange groups** moves groups and buttons), Controls (one or more loop blocks, each with its own Run, against the active repo; the spec-task loop is labeled CodeSpec; **+** adds a collapsed block; **Install CodeSpec** targets the Cursor window in front then Enable; typing **code spec** in Loop selects CodeSpec; ▾/▸ hides fields while Loop, Command, and Run stay), Projects (init + recent; the Linked workspaces list sits in a draggable split so it can be resized, with Add link… and Set as active staying on that pane), Settings (paths, install, Agent MCP enable, Arrange Home groups). Under the Controls heading, one plain-language line names each loop: Bug hunt finds and fixes bugs, CodeSpec codes a finished spec, and Agnostic loop picks the next small job. Hover text on Controls says what each button, command, and setting does in one plain sentence. The Command tip follows the command that is selected. Home **CodeSpec** opens Controls on a CodeSpec block. **Loop controls** still opens that same tab. The CodeSpec block has no role picker. A step list on that block shows the pack's order and marks each step waiting, now, done, or stopped. One-pack order is coordinator implements, check runs tests, review, commit. Four-pack order is coder, check, reviewer, coordinator commits. Handoff and Accept use the step the list is on. Pack is still chosen on Enable.

### R4 — Windows launcher

`scripts/HivePlanner.bat` verifies Python, installs editable package if needed, starts native app.

### R5 — Stdlib only

tkinter + existing `hive_planner` APIs; no FastAPI, Electron, or Pyloid.

### R6 — Agent MCP (control Hive Planner)

Hive Planner is a stdio MCP server (`mcp-serve`, Content-Length JSON-RPC, stdlib only — no `mcp` package). Tools wrap existing Hive APIs:

- **Loops (unchanged):** health check, map sync, bug hunt install/status, implementation loop, agnostic loop.
- **Diagnostics (R6b, 2026-11-17):** wiring-audit check/record, spec-drift-check, roadmap-status, agents-lint, bug-hunt continue/rank-row counts (read-only). For an agent to see what is broken before fixing it.
- **Voice (R6b):** `hive_voice_status`, `hive_voice_retrieval_check`, encoder/LLM HTTP reachability, save `mcp_allowlist` / `mcp_timeout_s`.
- **Live launcher (R6b agent control, 2026-11-17):** `hive_agent_catalog`, `hive_agent_live`, `hive_agent_invoke` POST to the running GUI's `127.0.0.1` control plane (token file). Talk/hang-up/end-call/typed submit/bridge/home buttons use the same handlers as the operator. `mcp-serve` does not open Moshi or send `0x00`. No shell tool. GUI not running → `launcher_not_running`. Control JSON includes `hive_root`; the temp sidecar is per-root so a second experimental GUI cannot steal invoke (R6c isolation).
- **Memory (R6b):** `hive_agents_lint`, `hive_agents_propose`, `hive_agents_apply` (apply still requires a passing wiring audit when the project enforces it).

No merge, deploy, or push tools.

Settings **Agent MCP → Enable** writes a `hive-planner` entry into the **active project's** `.cursor/mcp.json` (other servers kept). Disable marks that entry disabled. Status lists every server in that file (name, on/off, command or URL; env values are never shown). Cursor must reload MCP after Enable.

### R6c — Agent runtime inspector (2026-11-17)

Coding agents must observe live MCP and UI actions with source locations, then replay after a rebuild. This is **not** a production debugger and **not** OpenTelemetry in the GUI (R5). Voice talk correlation is also Voice_Bot T058.

**Process split (do not merge):** Cursor talks to `mcp-serve` (stdio). The GUI owns the loopback plane. GUI actions are recorded in the GUI process. Disk tools (`hive_health_check`, maps, loops) are recorded in a **separate** mcp-serve ring. `hive_inspect_trace` looks up the GUI ring first, then the mcp-serve ring. Loopback is `127.0.0.1` and `::1`. Inspect reads the GUI ring over the **same** control plane as invoke: `GET /v1/inspect/runtime` and `GET /v1/inspect/trace` (`correlation_id`, `wait_ms`), same Bearer token. Do not open a second socket family.

**Who mints `correlation_id`:** the GUI mints a UUID for GUI-backed work (including `hive_agent_invoke`) on the control-plane request and returns it on the HTTP response so mcp-serve echoes the **same** id. The UI-thread handler (marshal / `after`) **sets that id before `apply_mic`**. Do not assume a worker `ContextVar` is visible on Tk. mcp-serve mints ids only for tools that never POST to the GUI. `hive_agent_live` and `hive_agent_catalog` do not mint. Two overlapping talks get two ids; they are not merged.

**Boundary tracing (default on when the control plane is up):** no Settings flag (a flag without a read site is dead config). Record at **`VoicePanel.apply_mic`** (operator click **and** MCP talk), at `dispatch_app_action` (other allow-listed actions), and at `mcp_server.call_tool`. Wrapping only `dispatch_app_action` misses the mic button. Each id is a **trace**: an ordered list of **spans** (Tk stack at start, then worker-thread appends for the same id). A span has `source` (`mcp` | `ui`), action or tool name, start/end ms, `ok` / `error`, up to **32** `inspect.stack` frames in `hive_planner.*` (`file`, `func`, `line`, `module`), and `thread_id`. Ring **64 traces** (not 64 spans); oldest trace dropped. No `sys.settrace` on the operator GUI.

**Incomplete work:** `voice.talk` returns when the Tk handler returns, often before `moshi_call_gate` finishes. `hive_agent_invoke` still returns that id immediately. `hive_inspect_trace` takes optional `wait_ms` (default 0, max 30000). Trace `status` is `started`, `complete`, or `dropped`. Do not treat `started` as a failed call.

**`hive_agent_invoke` (R6b amend):** every invoke payload includes `correlation_id` once HD-I001 lands (T057 shipped without it).

**Deep tracing / DAP (HD-I005, required):** `debugpy.listen` on live `mcp-serve` (`HIVE_INSPECTOR=1` or `hive_inspect_dap`) so an external DAP client can attach. That listen is not the agent debugger. GUI never listens. Portable never listens. Missing `debugpy` → `debugpy_unavailable`. Stop is unsupported (`dap_stop_unsupported`).

**MCP-driven debugger (HD-I006, required):** The agent debugs **through MCP tools on the same stdio session** used for live invoke/talk. Cursor MCP is request/response, so the debugger is sequential: `hive_inspect_break` then `hive_inspect_debug_run` (blocks until `paused` / `complete` / `running` up to `wait_ms` 30000) then `hive_inspect_debug` (`continue` | `step` | `next` | `return` | `abort` | `status`) and `hive_inspect_locals`. The run happens on a **worker thread** inside mcp-serve (`sys.settrace` / `bdb` **only there**). Stdio is not left waiting on a second parallel tool call. `tool` is a `hive_*` handler, or `probe` (in-process add, no GUI, no Moshi). Breakpoints must resolve under `hive_planner` (`break_not_in_hive` / `break_bad_path`). Locals are redacted like traces (no token, env, Authorization). Portable → `debug_not_on_portable`. A second run while paused/running → `debug_busy`. Do not attach to another pid. Do not `sys.settrace` the operator GUI. Inspect debug tools are unrecorded (`hive_inspect_*`).

**MCP tools (names stay `hive_*`):**

| Tool | Role | Permission |
|---|---|---|
| `hive_inspect_runtime` | GUI pid if the plane is up, else mcp-serve-only; `mode` `boundary` or `deep`; ring counts; **build stamp** (null / omitted until HD-I002) | Read |
| `hive_inspect_trace` | Args: `correlation_id` (omit = newest), `wait_ms`. GUI ring then mcp-serve ring | Read |
| `hive_inspect_source` | Map one frame to `src/hive_planner/...` plus git sha (HD-I002) | Read |
| `hive_inspect_exception` | Last failure for an id: type, message, traceback text | Read |
| `hive_inspect_metrics` | RSS/CPU via psutil when importable; else `metrics_unavailable` | Read |
| `hive_inspect_audio` | Live speaker counters (queue, underruns, sample rates) plus q8 `batched step` times from the child log. Does not send Moshi `0x00`. Does not start Moshi | Read |
| `hive_inspect_scenario` | One allow-listed invoke, then wait (same `wait_ms` cap) and return id + trace. Does not run pytest | Same allow-list as invoke |
| `hive_inspect_compare` | Two ids: `ok`, duration, span/frame names, talk `speak_now` if present. Does **not** run pytest | Read |
| `hive_inspect_dap` | Opt-in `debugpy.listen` on **this** mcp-serve. `enable: true`. Does not attach to the GUI | Same process |
| `hive_inspect_break` | Set/clear a `hive_planner` breakpoint on mcp-serve | Same process |
| `hive_inspect_debug_run` | Run one tool or `probe` under that debugger; wait for pause/complete | Same process |
| `hive_inspect_debug` | `continue` / `step` / `next` / `return` / `abort` / `status` | Same process |
| `hive_inspect_locals` | Redacted locals for the paused frame | Read |

Disk-tool traces work without a GUI. GUI-backed inspect without a plane → `launcher_not_running`. Unknown id → `trace_not_found`. No shell, no edits-latch bypass, no Moshi `0x00` from inspect tools.

**Source correlation:** PyInstaller `strip=False` keeps lines. Frozen `file` values under `_MEIPASS` map to `src/` by the `hive_planner/` suffix (**HD-I002**). Until then, traces may show frozen paths; that is not a T058 fail. Portable build writes `.hive/launcher/build-stamp.json`: `git_sha` (null if git is missing or the dist is not a checkout), `hive_version`, `built_at`. It does not replace `BUILD-SHA256.txt`. `source_mismatch: true` when `git_sha` is null or ≠ checkout HEAD. Do not claim a dirty tree matches the exe.

**Redaction:** never return the control-plane token, `Authorization` headers, env values, API keys, Moshi weight paths, or full `voice.submit_typed` text (omit or cap at 80 chars). Frame `file` paths only.

**Compare rule:** `hive_inspect_compare` sets `improved: true` only when `ok` matches the baseline (or becomes ok) **and** talk `speak_now` / `listening` do not regress. Duration-only is `improved: false`. Pytest stays on the coding agent / HD task; it is not an MCP tool.

**Isolation:** the operator portable stays up. Experiments use a **second folder** (or `py -3.11 -m hive_planner.launcher` with a distinct app root). Rebuild (`scripts/build_portable.ps1`) is required before a frozen exe shows new inspector code. That script stops leftover children whose cwd or image is under `dist\HivePlannerPortable` (HivePlanner.exe and Moshi `pythonw` encoder/server) before PyInstaller COLLECT; `-ClearOnly` does that stop/rename without building. Fault injection (MCP timeout, missing GUI, bad token) is fixture-tested; it must not crash the stable GUI.

**Instance targeting (R6b amend, 2026-11-17 review 2):** the control file includes `hive_root` (and optional `instance`). The temp sidecar is **per hive_root**, not one global `%TEMP%\hive-planner-agent-control.json` (that last-write-wins and can point MCP at the experimental GUI). `discover_control` only accepts a live pid whose `hive_root` matches the tool `root`. Two live matches → `ambiguous_launcher` (caller must pass the portable vs checkout path). `hive_inspect_runtime` lists `{pid, hive_root, instance}` it can see.

**What is not recorded:** `hive_ping`, `hive_agent_live`, `hive_agent_catalog`, every `hive_inspect_*` tool, and GUI actions `voice.live`, `launcher.catalog`, and `launcher.status` (the GET catalog/live handlers). Recording those fills the 64-trace ring and can recurse. Clock is monotonic milliseconds.

**Spans:** `apply_mic` is the Tk parent. `on_mic` is a **child on the UI thread** (`parent_id` = the `apply_mic` span); it is not a worker thread. A later gate/handshake span on a worker thread appends to the same id with `parent_id` set to that Tk `apply_mic` span (call tree without `sys.settrace`). A talk span may copy the latest **panel notice** text (already shown to the operator). No extra secrets.

**Durable traces (HD-I004):** the in-memory ring dies on restart, so rebuild→compare cannot use two live ids. After a trace reaches `complete` (or `wait_ms` ends), write a redacted JSON file `.hive/launcher/traces/<correlation_id>.json` (cap 32 files, oldest deleted) including `build_stamp`. `hive_inspect_compare` accepts two live ids **or** two filenames / ids that exist on disk. `hive_inspect_scenario` may take `name` (e.g. `voice.talk`) and stores that name on the file. Compare still never sets `improved: true` from duration alone.

**Proof of concept:** `voice.talk` (MCP or mic) → `hive_agent_invoke` returns `correlation_id` → `hive_inspect_trace` lists spans that name `apply_mic` and `on_mic`. Live/catalog stay read-only and do not mint. Repo `src/` mapping is HD-I002. Does not close Voice_Bot T042.

**Rosetta:** hook `runtime.inspect`. Optional later: shared-graph offload of traces (`type: other`, `rel: derived_from` a source path). Git + pytest remain evidence. Fixture tests never write a live inspect pass.

**Out of R6c v1:** OpenTelemetry in the GUI; production DAP on the operator portable; mcp-serve attaching DAP to another pid (listen is in-process only); inspecting Moshi C++/CUDA; `planner.*` aliases; `inspect_scheduler`; MCP-run pytest; `sys.settrace` on the operator GUI; DAP on the GUI process; a Settings inspector checkbox with no read site. HD-I006 `settrace` is mcp-serve worker only.

### R7 — Popup position

By default every Hive Planner dialog window is tethered to the main window: it opens centered on the main window, on the main window's monitor, wherever the main window is. When the user moves a dialog and closes it, Hive Planner remembers that last place, per dialog title, as an offset from the main window's top-left corner, for the rest of this run only. The next time that dialog opens in the same run, it goes to the remembered offset from the main window, on the main window's monitor. When Hive Planner closes, the remembered places are dropped and nothing is written to disk: the next run starts with every dialog tethered to the main window. A dialog the user has never moved stays tethered. A dialog is kept on the monitor that holds the main window. Dialogs already open do not move when the main window moves. Hover tooltips stay beside the pointer. Windows message boxes and file pickers stay with the system placement. Before this change the place was stored as absolute screen coordinates, so a dialog could reopen on another monitor; `popup-placements.json` is no longer read.

## Success Criteria

- **SC-001:** Fake MCP `voice.talk` and bare `apply_mic(True)` each produce one `correlation_id` whose trace names `apply_mic`; the MCP talk trace also names `on_mic` (HD-I001, Voice_Bot T058).
- **SC-002:** `hive_inspect_trace` can wait up to 30000 ms and does not treat `started` as failed.
- **SC-003:** Two live hive roots do not share a control sidecar; a clash is `ambiguous_launcher`.
- **SC-004:** Missing GUI is `launcher_not_running`; a bad token is unauthorized; ping does not add a ring row.
- **SC-005:** Inspect payloads never include the control-plane token, Authorization headers, env values, or API keys.
- **SC-006:** After HD-I002, `hive_inspect_source` maps a fake `_MEIPASS` path to `src/hive_planner/...` and `source_mismatch` is true when `git_sha` is null or not HEAD.
- **SC-007:** After HD-I004, compare of two ok fake talks is not `improved` from duration alone; compare still works from saved files after the in-memory ring is cleared.
- **SC-008:** `HIVE_INSPECTOR=1` or `hive_inspect_dap` on non-portable `mcp-serve` starts `debugpy.listen` on `127.0.0.1`; the GUI/launcher does not listen; a portable runtime does not listen (HD-I005).
- **SC-009:** `hive_inspect_break` on `probe_add` then `hive_inspect_debug_run` `probe` returns `paused` with that frame; `hive_inspect_locals` shows redacted locals; `hive_inspect_debug` `continue` completes with the probe total. A non-hive path is `break_not_in_hive`. Portable is `debug_not_on_portable` (HD-I006).

## Assumptions

- R6b live control (`hive_agent_*`) is already in source (Voice_Bot T057). These slices add the inspector only.
- The operator portable stays up. Experiments use a second folder or `py -3.11 -m hive_planner.launcher`.
- Cursor talks to `mcp-serve` on stdio; the GUI owns the loopback plane. Those processes are not merged.
- Fixture tests never write a live inspect pass and do not close Voice_Bot T042.
- `hive_inspect_runtime` may omit `build_stamp` until HD-I002; that is not an HD-I001 fail.
- HD-I005 is required. DAP listen is on live `mcp-serve` (`HIVE_INSPECTOR=1` or `hive_inspect_dap`), never on the GUI and never in the operator portable.
- HD-I006 is required. The agent drives break/step/locals through MCP on mcp-serve, sequential wait-for-pause, never `settrace` on the GUI.
- Default portable does not ship debugpy. mcp-serve does not attach DAP to another pid.
