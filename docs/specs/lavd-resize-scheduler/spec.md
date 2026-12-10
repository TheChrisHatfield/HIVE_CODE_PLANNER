# Spec: lavd-resize-scheduler

**Hook:** `spec.flow`, `change.validation`, `integration.wiring_audit`  
**Status:** draft  
**Created:** 2026-10-28  
**Delta:** [lavd-resize-scheduler.md](../../delta/20_micro/lavd-resize-scheduler.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

1. [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) — hook `planning.rosetta`
2. Follow **UNLOCKS**: `spec.flow`, `change.validation`
3. This feature — hook `spec.flow`:
   - **Feature id:** `lavd-resize-scheduler`
   - Delta micro: [`lavd-resize-scheduler.md`](../../delta/20_micro/lavd-resize-scheduler.md)
   - Plan: [`plan.md`](./plan.md)
   - Tasks: [`tasks.md`](./tasks.md)

## What

A library scheduler that smooths resize hitching, called by the launcher. Each resize-related task is one schedulable unit. The unit gets a virtual deadline from how latency-sensitive it is. Each short time chunk runs the earliest due unit, then fills any leftover budget with not-yet-due units chosen by Thompson sampling. The hitch cost of each kind is observed on its own.

The four units are the resize jobs in the launcher. Configure handlers enqueue a kind. They do not start their own `after` debounce. The scheduler's pump runs the chunk.

| Unit | Launcher job it stands for | Latency sensitivity |
|------|----------------------------|---------------------|
| `canvas_redraw` | Canvas width sync and scroll-region measure in `_scrollable_tab` | 1.00 |
| `split_reposition` | Projects sash place | 0.55 |
| `label_rewrap` | Hub and form `wraplength` updates | 0.35 |
| `scrollbar_pack` | Show or hide a scrollbar with `pack` / `pack_forget` | 0.15 |
| `drag_interlace` | Paint one slice of the Home content per drag event (interlaced redraw) | 0.90 |

Higher sensitivity means a tighter virtual deadline. `scrollbar_pack` can wait, because packing a scrollbar mid-drag is what retriggers layout. `canvas_redraw` is a trailing debounce: it runs 80 ms after the last `<Configure>` (the drag pause), so a drag does not force a full layout on every mouse move. During a window drag it waits for the release (R6).

A window drag is painted in one of three modes: `live`, `interlace` (R5), or `still` (R7). `DragGovernor` picks the mode for each drag from what this host measured (R8).

## Layers

| Layer | This feature |
|-------|----------------|
| Holistic | A resize drag stays responsive by deferring work that has been hitching. |
| Macro | One scheduler module. The launcher enqueues the four resize jobs and runs each chunk from one deadline timer. |
| Micro | Queue, virtual deadline, one-unit default budget, per-kind hitch update. One drag mode per drag, picked from the measured layout cost. |

## Requirements

### R1 — One pending unit per kind

- The only kinds are `canvas_redraw`, `split_reposition`, `label_rewrap`, `scrollbar_pack`, and `drag_interlace`.
- Enqueueing a kind that is already pending keeps the earlier deadline and replaces the payload.
- A kind that is not pending is stamped with `deadline_ms = now_ms + base_window_ms * (1 - sensitivity)`.
- `base_window_ms` defaults to 16 (about one frame), so sash, wrap, and scrollbar catch up during a drag instead of lagging 2-3 frames. Sensitivity is the table above.
- `cancel` drops that kind. The launcher uses it when a wrap is too narrow to apply.
- `enqueue(..., hold_ms=N)` makes the kind a trailing debounce. Its deadline is `now + max(slack, N)`, and every later enqueue of that kind restarts it. A held kind is never used as optional filler before its deadline. `hold_ms=0` (default) keeps the rules above.

### R2 — Virtual deadline inside a chunk

- `plan_chunk(now_ms)` returns the units that run in this chunk.
- The earliest due unit (`deadline_ms <= now_ms`) runs even when its cost exceeds the chunk budget.
- Further due units run only while `unit_cost_ms` still fits. A late tick must not empty a queue of due units in one chunk.
- Units that are not due fill whatever budget remains, earliest Thompson draw first. With the default budget they do not fit after the one due unit, so the deadline holds them.

### R3 — Thompson sampling for optional units

- Each kind has a Beta posterior, prior Beta(1, 1), for the chance that running it stays under the hitch limit.
- Optional units are ordered by one draw from that kind's Beta, highest draw first. The draw uses an injectable random source so tests can fix the sequence.
- A unit runs only while `unit_cost_ms` still fits in the remaining budget. `unit_cost_ms` defaults to 4. The chunk budget defaults to 4, the same as one unit, so the first chunk of a full queue runs the one due unit and leaves the rest pending.
- Kinds with no pending unit are not sampled.

### R4 — Hitch observation

- `observe(hitches)` takes one measurement per kind. It updates only kinds returned by the last `plan_chunk` that are present in that mapping.
- Each kind is compared to `hitch_limit_ms` (default 8) on its own. A hitch at or below the limit increments that kind's alpha by 1. A hitch above the limit increments that kind's beta by 1.
- A kind that ran but is omitted from the mapping is left unchanged. A kind that did not run is ignored, even if the mapping names it.
- `observe` before any plan, or after a plan that ran nothing, changes no posterior.
- A second `observe` without a new plan changes nothing.

### R5 — Interlaced drag paint

- When a drag's mode is `interlace` (R8), the Home content is painted in interlaced slices, not all at once. The Home inner frame's packed sections are split into groups by index. The group count is chosen for each drag by `SliceChooser` (arms 2, 4, 8) with Thompson sampling. Before any data the launcher's `INTERLACE_SLICES` (4) is used.
- Feedback for `SliceChooser`: each interlace step after the first in a drag measures the gap since the previous step, in ms. Tk paints on its idle loop after the payload returns, so timing the payload alone would miss the paint. The reference is the median of the last 60 gaps across all arms. A gap at or under the reference is a success for the drag's slice count, and a slower gap is a miss. No vote is cast until 5 gaps exist. The reference is relative, not a fixed millisecond target, because a fixed target can sit below what every arm achieves on a slow host (live run: 422 to 633 ms medians, none under 250). Posteriors persist across drags, and a reset of the Home view does not clear them. While a drag is active, in any mode, the Voice orb skips its redraw (its animation state still advances); the orb resumes when the drag releases or the dashboard resets.
- In `interlace` mode, each root `<Configure>` that changes the window **size** enqueues `drag_interlace` (no hold). A move (position only) is ignored, because it does not repaint the content. The payload shows one group (the group for the current step, then advances the step) and packs the other groups out of the layout. Visible sections keep their original pack order.
- The scheduler's Thompson sampling still only orders optional units. The `SliceChooser` Thompson draw is separate: it picks the slice count, not the order of units. The slicing comes from the payload advancing one group per unit run. Each unit is one chunk at the default budget.
- The drag ends, and every section is packed back in its original order, only when the left mouse button is up and no size change has arrived for `INTERLACE_IDLE_MS` (120 ms). While the button is held, the release check polls every 30 ms and does not release. This is needed because one step can take longer than 120 ms. Without the button check, a timer alone released once per step and repainted everything. The button is read with `GetAsyncKeyState` on Windows. Elsewhere it reads as up, so the idle timer decides. Keyboard resize therefore releases after the idle window.
- The release check is a single `after` timer, the only work outside the scheduler.
- Home is interlaced only while its canvas is viewable and its inner frame has at least two packed sections. Other tabs are never interlaced.
- Trade-off, by design: during a drag, sections outside the current group are not drawn, so the Home area can look partly stale or flicker. The benchmark for this spec compares per-step cost, not picture quality.

### R6 — Canvas layout waits for the drag to end

- A drag starts at the first root `<Configure>` that changes the window size. It ends at the release in R5: left button up and 120 ms with no size change. This holds on every tab and in every drag mode.
- While a drag is active on a view the governor has not measured as fast (R8), a due `canvas_redraw` does not run its layout. It restarts its hold. It is left out of that chunk's `observe` mapping, so its posterior does not move.
- On a view measured as fast, the 80 ms hold alone decides, as before. The content then catches up when the hand pauses with the button held.
- The release runs every waiting `canvas_redraw` at once. That work is inside the time the release measures (R8).
- Scroll restore still flushes at once, drag or not.
- Reason, measured 2026-12-07 on the Home tab with a 12-step sweep: one step took about 467 ms. That is longer than the 80 ms hold, so the hold ran out inside every step and the full canvas layout ran in 10 of 11 steps. With the layout held to the release, a `live` step took about 257 ms and an `interlace` step about 182 ms (378 ms before).

### R7 — Still picture drag mode

- In `still` mode the launcher takes one picture of the window's client area when the drag starts. It takes the voice panel and the content area out of the layout and shows the picture in one label at the top-left corner. Each step then repaints one widget.
- The picture covers the smaller of the old and the new client size in each direction. At the first size event the old layout is still on screen, and the newly uncovered strip is not painted yet. Area outside the picture shows the window background.
- The release removes the picture, packs the voice panel and the content area back in their original order with their original options, and gives keyboard focus back to the widget that had it.
- `still` is available only when the left mouse button is held at the start of the drag, the platform is Windows, and the picture can be taken. A keyboard resize and a maximize are therefore not still drags. A picture that fails leaves the layout untouched, the drag uses another mode, and `still` is not tried again in that process.
- A dashboard rebuild during a still drag ends the drag first. The layout is restored before the content is rebuilt.
- The picture is copied from the screen with GDI in `launcher/window_still.py`. No third-party package is needed.
- Trade-off, by design: during a still drag the content does not follow the window edge. It is laid out once, at the release.
- Measured 2026-12-07 on the Home tab: a step takes about 20 ms in `still` mode. The same step took about 505 ms `live` and 349 ms in `interlace` before R6. The picture takes about 40 ms, once per drag.

### R8 — Drag governor

- `DragGovernor` picks one mode for each drag: `live` (every step lays out and paints the real content), `interlace` (R5), or `still` (R7). The mode does not change during a drag.
- The governor keeps the cost of one full layout, in ms, per view. A view is the selected dashboard tab, or one shared view when no dashboard is shown. The estimate for a view is the median of its last 5 samples.
- A release from `interlace` or `still` gives one sample. It is timed from the restore until the Tk event loop is idle again: the layout is forced with `update_idletasks`, then two idle callbacks in a row wait for the repaint.
- A `live` drag has no restore to time. When it had at least 4 step gaps, the lower quartile of those gaps is its sample. A gap is also long when the hand moves slowly, so the shortest gaps are the ones closest to the cost of a step.
- Choice at the start of a drag: an estimate at or under `target_ms` (50) gives `live`. With no estimate yet, or an estimate above the target, the mode is `still` when it is available (R7), else `interlace` when Home can be interlaced (R5), else `live`.
- The first drag on a view is therefore a still drag where `still` is available. Its release gives the first sample.
- Estimates last for the life of the process. A dashboard rebuild keeps them.

## Launcher

The four resize jobs enqueue through `ResizeScheduler` instead of their own `<Configure>` timers. One pump on the Hive window wakes at the next virtual deadline, runs that chunk, and records each kind's own duration as its hitch. The pump's Tk timer is never armed below 4 ms, because Windows timers below that fire late (measured: `after(1)` averaged about 10 ms, with spikes near 144 ms). Canvas scroll-restore still flushes immediately so a saved scroll position is not left waiting on the deadline.

| Unit | Launcher entry |
|------|----------------|
| `canvas_redraw` | `_bind_scrolling_canvas` |
| `split_reposition` | `_place_projects_split_once` |
| `label_rewrap` | `_schedule_label_wrap` |
| `scrollbar_pack` | `_sync_projects_top_scroll` and `_schedule_recent_scrollbar` |
| `drag_interlace` | `_on_root_configure` and `_interlace_tick` (R5) |

Drag modes are not scheduler units. `_on_root_configure` starts the drag, `_drag_release` ends it, and `DragGovernor` in `lavd_resize.py` picks the mode (R6-R8).

## Overlap with another feature

Start and feature switch go through the implementation loop's file-overlap gate ([implementation-loop R11](../implementation-loop/spec.md)). The paths this feature declares are the File targets table in [plan.md](./plan.md). A shared path with the feature already in the loop blocks start until **Allow overlap** is checked on the CodeSpec block. Force feature and Allow dirty start do not clear that block.

`src/hive_planner/launcher/app.py` is also a controls-execute path. A switch between these two features stops on that file until overlap is allowed.

## Out of scope

Installing a kernel scheduler. Android. Persisting posteriors across process restarts.

## Acceptance

- Given an empty queue, `plan_chunk` returns no units.
- Given all four kinds queued at the same time and the default budget, the chunk runs `canvas_redraw` only. The other three keep their deadlines.
- Given a fixed random sequence, two calls with the same posteriors and the same queue return the same optional order, and the default budget does not return every queued kind.
- Given two kinds that ran in one chunk and two different hitch measurements, each posterior moves on its own measurement. A hitch named for a kind that did not run does not move that posterior.
- Given a drag in progress on a view not measured as fast and a due `canvas_redraw`, the canvas layout does not run and the kind stays queued. Given the release, it runs once.
- Given a view with no estimate and `still` available, the governor picks `still`. Given an estimate at or under the target, it picks `live`. Given an estimate above the target and `still` not available, it picks `interlace` when Home can be interlaced, else `live`.
- Given a still drag, the voice panel and the content area are out of the layout and one picture label is shown. Given the release, both are packed back in their original order and the label is gone.
- Given a picture that cannot be taken, the layout is unchanged and the drag is not a still drag.

## User Scenarios & Testing

### User Story 1 - A resize drag stays responsive (Priority: P1)

The window is dragged. Canvas redraw can run on the next scheduler tick. The sash, label wrap, and scrollbar wait for their virtual deadlines instead of all running in that same tick.

**Acceptance Scenarios**:

1. **Given** all four resize kinds queued at the same time, **When** the default chunk is planned, **Then** only `canvas_redraw` runs and the other three stay queued.
2. **Given** a chunk that ran two kinds, **When** each kind reports its own hitch, **Then** each posterior moves from its own measurement.

## Success Criteria

- **SC-001**: With the default budget, the first chunk of a full queue returns one kind.
- **SC-002**: `observe` never applies one hitch number to every kind that ran.
- **SC-003**: Canvas, sash, wrap, and scrollbar Configure paths enqueue on `ResizeScheduler`.
- **SC-004**: During a drag on a view not measured as fast, the canvas layout runs 0 times. Measured before: 10 of 11 steps.
- **SC-005**: On the host measured on 2026-12-07 a Home drag step in `still` mode takes under 50 ms. Measured before: about 505 ms `live`, 349 ms `interlace`.
- **SC-006**: After a still drag is released, the window's packed children and their pack options are the same as before the drag.

## Assumptions

- The feature id matches the spec folder name.
- Callers share one monotonic clock with `enqueue` and `plan_chunk`.
- A kind's hitch is the time its own payload took, in milliseconds.
- During a border drag the launcher window is the foreground window, so a copy of its screen rectangle is a picture of the launcher. A window another program keeps always on top of it would be in the picture until the release.
