# Feature Micro Brief: lavd-resize-scheduler

**Hook:** `spec.flow`, `change.validation`, `integration.wiring_audit`  
**Status:** draft

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before coding from this brief.

- **Hooks:** `spec.flow`, `change.validation`, `integration.wiring_audit`
- **Spec Kit:** [`spec.md`](../../specs/lavd-resize-scheduler/spec.md), [`plan.md`](../../specs/lavd-resize-scheduler/plan.md), [`tasks.md`](../../specs/lavd-resize-scheduler/tasks.md)

## Feature Name

LAVD resize scheduler — virtual deadlines plus Thompson sampling for resize units.

## Scope

| In scope | Out of scope |
|----------|--------------|
| Four unit kinds with fixed latency sensitivity | Linux sched_ext / `scx_lavd` |
| Virtual deadline from sensitivity | Android |
| One-unit default chunk budget so deadlines hold not-due work | Persisting posteriors |
| Per-kind hitch update | |
| Launcher enqueue and one deadline pump | |
| One paint mode per window drag (live, interlace, still), picked from measured layout cost | |
| Canvas layout held to the release during a drag on a view not measured as fast | |

**Files:** `src/hive_planner/lavd_resize.py`, `src/hive_planner/launcher/app.py`, `src/hive_planner/launcher/window_still.py`, `tests/test_lavd_resize.py`, `tests/test_schedule_label_wrap.py`, `tests/test_launcher_interlace.py`, `tests/test_launcher_drag_modes.py`, `tests/test_window_still.py`

## Acceptance Criteria

- [x] One pending unit per kind; a repeat enqueue keeps the earlier deadline
- [x] Default budget runs the earliest due unit and leaves the others queued
- [x] Optional units follow a seeded Thompson draw and stop when the budget is spent
- [x] Each kind that ran updates from its own hitch; a kind that did not run stays put
- [x] Launcher canvas, sash, wrap, and scrollbar jobs enqueue through the scheduler
- [x] A due canvas layout does not run during a drag on a view not measured as fast; the release runs it once (R6)
- [x] A still drag shows one picture; the release packs the voice panel and the content area back in their original order (R7)
- [x] A picture that cannot be taken leaves the layout alone (R7)
- [x] The governor picks live for a view at or under 50 ms, else still, else interlace, else live (R8)

## Validation

```powershell
py -3.11 -m pytest tests/test_lavd_resize.py tests/test_schedule_label_wrap.py tests/test_launcher_interlace.py tests/test_launcher_drag_modes.py tests/test_window_still.py -q
py -3.11 -m pytest tests/test_launcher.py -q -k "scrollable_canvas or flush_scroll"
py -3.11 -m hive_planner spec-drift-check --feature lavd-resize-scheduler
```
