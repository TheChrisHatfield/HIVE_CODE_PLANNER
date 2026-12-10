# Feature Micro Brief: launcher-shell-style

**Hook:** `spec.flow`, `change.validation`, `integration.wiring_audit`  
**Status:** draft

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before coding from this brief.

- **Hooks:** `spec.flow`, `change.validation`, `integration.wiring_audit`
- **Spec Kit:** [`spec.md`](../../specs/launcher-shell-style/spec.md), [`plan.md`](../../specs/launcher-shell-style/plan.md), [`tasks.md`](../../specs/launcher-shell-style/tasks.md)

## Feature Name

Launcher shell style — same palette, rounded panels and pills, a window that scales, and a touch mode.

## Scope

| In scope | Out of scope |
|----------|--------------|
| Rounded panels, cards, pill buttons, chip tabs, thin scroll bars | A dark theme or any palette change |
| Voice panel hides under a width breakpoint; `Voice` header button | Changing the voice panel's own layout |
| Smaller minimum window; saved window size and place | Dragging the gap between panels |
| `touch_mode` setting: larger targets, drag to scroll | On-screen keyboard, pinch zoom, flick momentum |

**Files:** `src/hive_planner/launcher/theme.py`, `src/hive_planner/launcher/shape_images.py`, `src/hive_planner/launcher/shell_layout.py`, `src/hive_planner/launcher/app.py`, `src/hive_planner/launcher/config.py`, `tests/test_launcher_theme.py`, `tests/test_shell_layout.py`, `tests/test_launcher_shell.py`, `tests/conftest.py`

## Acceptance Criteria

- [x] `COLORS` is unchanged (R1)
- [x] A card and a helper button are each one ttk widget and keep `text`, `state`, `command` (R3, R4)
- [x] Tabs are chips; ttk scroll bars are thin with no arrows (R5, R6)
- [x] Under the breakpoint the voice panel is hidden; a hand choice holds until the breakpoint is crossed; a live call blocks the automatic hide (R8)
- [x] Minimum window 808 x 580; the window reopens at its saved size and place when that is on a monitor (R9, R10)
- [x] `touch_mode` applies at once from Settings (R11)
- [x] With touch mode on, buttons and chips are at least 44 px high and a drag scrolls without clicking (R12, R13)

## Validation

```powershell
py -3.11 -m pytest tests/test_launcher_theme.py tests/test_shell_layout.py tests/test_launcher_shell.py -q
py -3.11 -m pytest tests/test_launcher.py tests/test_launcher_drag_modes.py tests/test_launcher_interlace.py -q
py -3.11 -m hive_planner spec-drift-check --feature launcher-shell-style
```
