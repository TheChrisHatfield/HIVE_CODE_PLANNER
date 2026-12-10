# Micro: hive-desktop-v1

**Hook:** `workflow.tools`, `workflow.project_bootstrap`, `runtime.inspect`  
**Status:** active (Stage 9A)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before coding from this brief.

- **Spec:** [`docs/specs/hive-desktop-v1/spec.md`](../../specs/hive-desktop-v1/spec.md)
- **Plan:** [`docs/specs/hive-desktop-v1/plan.md`](../../specs/hive-desktop-v1/plan.md)
- **Tasks:** [`docs/specs/hive-desktop-v1/tasks.md`](../../specs/hive-desktop-v1/tasks.md)

## What

Native desktop app for Hive Planner (tkinter) — cream/emerald palette borrowed from KOKORO VoiceFlow / `tts_overlay_unified.py`. No browser. The GUI loopback control plane (R6b/R6c, `127.0.0.1` / `::1`) is not a public HTTP server.

## Commands

```powershell
scripts\HivePlanner.bat
py -3.11 -m hive_planner.launcher
```

Config: `%APPDATA%\HivePlanner\config.json`

## UI

- First-run onboarding wizard (4 steps)
- Tabbed dashboard: Home, Controls, Projects, Settings
- Home **Loop controls** opens the Controls tab (no separate Enable/Loop status rows on Home)
- Home **CodeSpec** opens that same tab and ensures a CodeSpec block is present
- Home command buttons sit in titled groups (Project, Loops, Sources, Memory, Setup). **Arrange groups** (Home or Settings) lets the user rename headings and move groups or buttons; the layout is stored in `config.json`
- Controls tab: one or more loop blocks (＋ adds, − removes, the last block stays). Each block has its own loop, command, Run, and settings. **Execute** (tab name plus post into that chat) is specified in [controls-execute](../../specs/controls-execute/spec.md). CodeSpec Start also has **Allow overlap**, separate from Force feature and Allow dirty start ([implementation-loop R11](../../specs/implementation-loop/spec.md)). **＋** adds a collapsed block; **Install CodeSpec** targets the Cursor window in front then Enable; typing **code spec** in Loop selects CodeSpec; ▾/▸ hides fields while Loop, Command, and Run stay. The heading lists a one-line summary of each loop: Bug hunt, CodeSpec, and Agnostic loop. Hover text on each button, command, and setting says what it does in one plain sentence, and the Command tip follows the selected command. A CodeSpec block lists that pack's steps and marks the one that is running or stopped. It does not ask for a role. All blocks run on the active linked repo
- Projects: a drag sash resizes the Linked workspaces list. Add link… and Set as active stay on that pane
- Native folder picker (`Browse…`)
- Dialog windows open tethered to the main window (centered on it, on its monitor). A dialog the user moves and closes keeps that place as an offset from the main window for this run only; a new run starts tethered again. A dialog never moved saves nothing. Hover tooltips stay beside the pointer.
- Background threads for install / ci-check (UI stays responsive)
- Settings **Agent MCP**: Enable/Disable writes `hive-planner` into the active project's `.cursor/mcp.json` so a Cursor agent can call this Hive Planner (`mcp-serve` stdio JSON-RPC). Status lists every server in that file (name, on/off, command or URL). MCP tools cover loops plus diagnostics, Voice Bot status/retrieval/allow-list, live launcher talk/home control (localhost plane), runtime inspect (`hive_inspect_*`, R6c including `hive_inspect_dap` and HD-I006 break/step/locals on mcp-serve), and Continual Learning lint/propose/apply (R6b)

## Out of scope (v1)

Pyloid/React shell, system tray. Portable PyInstaller onedir is in use (`dist/HivePlannerPortable`); R6c inspect still needs a rebuild to appear in that exe. DAP listen is on live `mcp-serve` (`HIVE_INSPECTOR=1` or `hive_inspect_dap`); the portable GUI does not ship debugpy.
