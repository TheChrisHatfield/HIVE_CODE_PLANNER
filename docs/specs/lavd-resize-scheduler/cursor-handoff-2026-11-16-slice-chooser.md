# Cursor handoff — Thompson slice count for interlace (2026-11-16)

**Feature:** `lavd-resize-scheduler`  
**Prior handoffs:** [`cursor-handoff-2026-11-16-interlace-paint.md`](./cursor-handoff-2026-11-16-interlace-paint.md), [`cursor-handoff-2026-11-16-resize-sluggishness.md`](./cursor-handoff-2026-11-16-resize-sluggishness.md)

**User direction (this session):** Implement **Thompson sampling** to pick the **interlace slice count** (2, 4, or 8) from measured Tk redraw cost per step — not the scheduler’s optional-unit Thompson draw.

## Status

- **Shipped (uncommitted):** `SliceChooser` in `lavd_resize.py`; launcher wires choose-at-drag-start and observe gap-between-steps; spec R5 updated; 5 new tests (**384 passed**).
- **Still uncommitted from prior chat:** R5 interlace baseline (~465 ms/step median at fixed 4 slices on dev machine).
- **Not done:** User feel test on real resize; tune `INTERLACE_STEP_TARGET_MS` (250) against measured ~465 ms/step at 4 slices; posteriors not persisted across restarts; commit only if user asks.

## What shipped this session

| Piece | Where |
|-------|--------|
| `SliceChooser`, arms `(2, 4, 8)`, default target 250 ms | `src/hive_planner/lavd_resize.py` |
| Per-drag: `choose()` → `_interlace_slice_count`; tick uses count instead of fixed `INTERLACE_SLICES` | `launcher/app.py` (`_on_root_configure`, `_interlace_tick`) |
| Feedback: gap between consecutive interlace ticks vs `INTERLACE_STEP_TARGET_MS` | `_interlace_tick` → `chooser.observe(arm, gap_ms)` |
| Posterior survives `_interlace_reset` (dashboard rebuild clears drag only) | `_interlace_reset` |
| Spec R5: chooser + timing semantics | `docs/specs/lavd-resize-scheduler/spec.md` |
| Unit tests (3) + launcher tests (2); fixture pins `arms=(4,)` for deterministic group tests | `tests/test_lavd_resize.py`, `tests/test_launcher_interlace.py` |

**Why gap-between-steps, not payload hitch:** Tk repaints on the idle loop after `_interlace_tick` returns. LAVD hitch on the payload would under-measure paint; Configure-to-Configure gap proxies step cost including paint.

**Caveats for next chat**

- Fast host: all arms may “succeed” at 250 ms → choice is noisy; may pick 8 and hide more UI than needed.
- Slow host at ~465 ms/step with 4 slices: many steps register as misses → learner should favor finer slices (2 or 4) after data; confirm on user machine.
- Scheduler Thompson (optional units) unchanged; **two** Thompson uses: unit order vs slice count.

## Wiring audit

| Class | Finding |
|-------|---------|
| Navigation | Spec R5 updated before/with code; traced configure → choose → tick → observe. |
| Scaffold ≠ implementation | `SliceChooser` called on drag start and every tick after the first. |
| Layer break | None; chooser is orthogonal to `ResizeScheduler.observe` for `drag_interlace`. |
| False success | Tests green; bench not re-run with adaptive slices; user feel still open. |

## Validation

```powershell
py -3.11 -m pytest tests/test_lavd_resize.py tests/test_schedule_label_wrap.py tests/test_launcher.py tests/test_launcher_interlace.py -q
```

**Last run:** 384 passed (~19 s). Intermittent Windows Tcl `init.tcl` flake on full suite: rerun if `test_launcher_interlace` errors at module `tk_root` setup.

## Open work (suggested next)

1. **User validation** — resize on Home; note slice count feel vs flicker; adjust `INTERLACE_STEP_TARGET_MS` if arms never learn.
2. **Re-bench** — extend `%TEMP%\bench_interlace.py` or promote `scripts/bench_launcher_resize.py` to log chosen arm and gap ms per step.
3. **Interlace on other tabs** — unchanged from prior handoff.
4. **Persist posteriors** — out of current spec scope; document if product wants cross-session learning.
5. **Commit** — only if user asks.

## Rules for next chat

- Minimal diffs; map to `lavd-resize-scheduler` spec/tasks.
- Re-run pytest set above after changes.
- Integration wiring audit before “done.”
- Lay footnote on agent replies.
- PowerShell: `;` not `&&`. Python **3.11**: `py -3.11`.
- **Do not commit** unless user asks.

## Paste into next chat

```
LAVD resize / interlace + Thompson slice count — follow `docs/specs/lavd-resize-scheduler/cursor-handoff-2026-11-16-slice-chooser.md` (profiling in `cursor-handoff-2026-11-16-resize-sluggishness.md`, interlace baseline in `cursor-handoff-2026-11-16-interlace-paint.md`).

Problem: Tk repaint during window resize dominates (~1 s/step full Home); scheduler Python is cheap. R5 interlace paints Home in groups per Configure step. User asked for Thompson sampling to adjust slice count (2/4/8) from measured redraw cost.

Shipped (uncommitted): `SliceChooser` in lavd_resize.py; each drag draws slice count from Beta posteriors on arms 2/4/8; success if interlace step gap ≤ INTERLACE_STEP_TARGET_MS (250 ms), else miss; gap measured between consecutive interlace ticks (includes Tk paint). Fixed 4-slice default only before learning / in tests. Prior interlace: size-only Configure, mouse-up+120 ms release, Home viewable only.

Verify: `py -3.11 -m pytest tests/test_lavd_resize.py tests/test_schedule_label_wrap.py tests/test_launcher.py tests/test_launcher_interlace.py -q` (384 passed). Bench not updated for adaptive slices.

Next: user feel; tune 250 ms target vs ~465 ms measured at 4 slices; re-bench with logged arm/gap; extend interlace beyond Home if needed; commit if user asks.

Read: spec.md R5, `src/hive_planner/lavd_resize.py` (`SliceChooser`), `src/hive_planner/launcher/app.py` (`_interlace_slice_chooser`, `_interlace_tick`, ~line 420+).
```