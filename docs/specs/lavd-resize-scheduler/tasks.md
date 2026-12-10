# Tasks: lavd-resize-scheduler

<!-- ROSETTA-NAV -->

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before executing tasks.

- **Spec:** [`spec.md`](./spec.md)
- **Plan:** [`plan.md`](./plan.md)
- **Delta micro:** [`lavd-resize-scheduler.md`](../../delta/20_micro/lavd-resize-scheduler.md)

## Phase 1 — Spec records

- [x] T001 Write spec, plan, tasks, and Delta micro for the four resize units

## Phase 2 — Scheduler

- [x] T002 Implement `ResizeScheduler` in `src/hive_planner/lavd_resize.py` and `tests/test_lavd_resize.py` per spec R1–R4

## Phase 3 — Launcher

- [x] T003 Route canvas, sash, wrap, and scrollbar work through `ResizeScheduler`. Default budget is one unit. `observe` takes one hitch per kind.

## Active task

**None.** T001–T003 are complete. 2026-11-10: `_apply_projects_split_sash` no longer unbinds `<Configure>`, so a later window resize still places the sash from `projects_split_sash_y`.

## After each implementation task — Integration wiring audit

- [x] Traced Configure handler → `_resize_put` → `plan_chunk` → payload → `observe`
- [x] A chunk that runs one kind does not report success for the kinds still queued
- [x] Integration-level validation: scheduler tests plus launcher canvas tick and wrap harness
- [x] See `.cursor/rules/integration-wiring-audit.mdc`

## Validation log

```text
2026-10-28 — spec written
- docs/specs/lavd-resize-scheduler/
- docs/delta/20_micro/lavd-resize-scheduler.md

2026-11-01 — T003 wired the scheduler into the launcher
- default budget 4 ms holds not-due kinds
- observe updates each ran kind from its own hitch
- canvas, sash, wrap, and scrollbar enqueue through one deadline pump

2026-11-10 — sash Configure stay-bound
- `_apply_projects_split_sash` no longer unbinds `<Configure>` after the first place
- nested Configure during `sash_place` is ignored via `_projects_split_placing`
- a later height change still places from `projects_split_sash_y`
- tests/test_schedule_label_wrap.py — `test_projects_sash_stays_bound_so_a_later_resize_places_again`

2026-11-16 — drag sluggishness fix
- canvas_redraw is a trailing debounce again (`hold_ms` = drag pause, 80 ms); the scheduler commit had dropped it, so every Configure ran a full layout
- held units are not used as optional filler before their deadline
- resize pump Tk timer floor raised from 1 ms to 4 ms (measured Windows timer jitter)
- validation: tests/test_lavd_resize.py, tests/test_schedule_label_wrap.py, tests/test_launcher.py (370 passed)
```

## Interlaced drag paint (R5)

- [x] Spec R5 and unit drag_interlace (sensitivity 0.90) added to spec.md before code.
- [x] lavd_resize.py: drag_interlace kind; default-budget test order updated.
- [x] launcher/app.py: root <Configure> size changes enqueue drag_interlace; tick shows one of 4 section groups; release on left button up plus 120 ms idle.
- [x] Tests: `tests/test_lavd_resize.py` (kind + rotation), `tests/test_launcher_interlace.py` (pack order, release, held button, move ignored).
- [x] Real-app check: `%TEMP%\bench_interlace.py`. Median step 1086 ms off, 465 ms on, one release per drag.
- [x] Handoff: `cursor-handoff-2026-11-16-interlace-paint.md`

```text
2026-11-16 — R5 interlaced drag paint
- drag_interlace kind; Home sections painted in 4 rotating groups during size resize
- release: mouse up + 120 ms idle (button held while slow steps)
- validation: 379 passed (includes test_launcher_interlace.py)

2026-11-16 — Thompson slice count (SliceChooser)
- arms 2/4/8; gap-between-interlace-ticks feedback; relative reference (median of last 60 gaps, min 5) replaces fixed 250 ms target after live run
- handoff: cursor-handoff-2026-11-16-slice-chooser.md
- validation: 384 passed (test_lavd_resize + test_launcher_interlace slice tests)
```

## Drag modes (R6-R8)

- [x] T004 Spec R6, R7, and R8 written before code (2026-12-07).
- [x] T005 `lavd_resize.py`: `DragGovernor`. One layout estimate per view; picks live, interlace, or still.
- [x] T006 `launcher/window_still.py`: one picture of a screen rectangle with GDI. No third-party package.
- [x] T007 `launcher/app.py`: one drag state for every tab, still mode, canvas layout held to the release on a view not measured as fast, release timed for the governor.
- [x] T008 Tests: `tests/test_launcher_drag_modes.py`, `tests/test_window_still.py`. Renamed calls in `tests/test_launcher_interlace.py`.
- [x] T009 `tests/conftest.py`: collect garbage before each new Tk interpreter. The check loop found the start-up flake.

```text
2026-12-07 - drag modes (R6, R7, R8)
- measured before, Home tab, 12-step sweep, ms per step: live 467 to 505, interlace 349 to 378
- cause 1: canvas_redraw's 80 ms hold ran out inside every step, so the canvas layout ran in 10 of 11 steps
- cause 2: every visible widget is laid out and repainted on each step (131 viewable on Home)
- tried and not used: content frozen in place 163 ms per step; content covered but still laid out 258 ms
- measured after, ms per step in still mode: Home 12 to 14, Controls 16, Projects 21 to 25, Settings 21 to 23
- measured after with R6 alone: live 257, interlace 181 to 205; canvas layouts during a drag: 0
- one release costs 230 to 430 ms, once, at mouse up; the picture costs about 40 ms, once per drag
- pack order and pack options after each still drag equal those before it (5 of 5 benchmark runs)
- scheduler checked while it ran: handlers enqueue, the pump runs one kind per chunk, each posterior
  moves on its own hitch, the slice chooser votes. Thompson filler does not run at the default
  one-unit budget; that is R2 and R3 as written, not a defect
- loop 1 static: compile, line ends kept, ruff F,I,B,E9 23 before and 23 after, no old method name left
- loop 2 behaviour: 433 related tests pass; 16 of 16 negative controls caught
- loop 2 also found a Tk start-up flake, `invalid command name "tcl_findLibrary"`: 2 of 14 runs of
  three launcher test files before this change, 5 of 10 after it. Cause: a destroyed Tk interpreter
  is freed by the garbage collector while the next one starts. Fixed in tests/conftest.py: 0 of 20 runs after
- benchmark: scratch script bench_resize.py (not in the repo)
- loop 3 whole program: 115 modules import alone, 35 of 35 sub-commands print help,
  full suite 4066 passed, 0 failed, 863.41s; spec-drift-check ok
- final benchmark, 2 drags per tab, ms per step in still mode: Home 16, Controls 12 to 14,
  Projects 12 to 14, Settings 17; canvas layouts during a drag 0; layout restored 4 of 4
- nothing committed
```
