# Cursor handoff — LAVD resize sluggishness (2026-11-16)

**Feature:** `lavd-resize-scheduler` (launcher uses `ResizeScheduler` in `src/hive_planner/lavd_resize.py`).  
**User report:** Window **resize** and **move** still feel super sluggish after scheduler wiring and a debounce/pump fix.

## Status

- **Prior session (same topic):** Implemented scheduler debounce + pump floor; user still reports sluggish feel.
- **This session:** Measured end-to-end with local benchmarks (no packaged-build test on user machine yet). **Conclusion:** Python resize handlers are cheap; **visible Tk repaints** dominate (~500 ms/step baseline on this machine; full app ~1.0–1.25 s/step).
- **User chose next direction:** **Profile heavy widgets / simplify or lazy-build expensive UI** (not “pause orb only”; not “stop and wait for packaged build”).
- **Handoff artifact only** unless next chat edits code.

## Already shipped in repo (prior turn — verify with tests)

| Change | Where | Why |
|--------|--------|-----|
| Trailing debounce for `canvas_redraw` | `launcher/app.py` → `_resize_put(..., hold_ms=drag_pause_ms)` (80 ms) | Scheduler commit had dropped old drag pause; every `<Configure>` queued immediate canvas layout. |
| `hold_ms` on `ResizeScheduler.enqueue` | `lavd_resize.py` | Debounce restarts deadline; held units not Thompson filler before due. |
| Pump timer floor 4 ms | `launcher/app.py` `_RESIZE_PUMP_MIN_MS` | Windows `after(1)` ~10 ms avg in测量. |
| Spec/tasks validation log | `docs/specs/lavd-resize-scheduler/spec.md`, `tasks.md` | Documents debounce + floor. |

**Validation (last green run in prior session):**

```powershell
py -3.11 -m pytest tests/test_lavd_resize.py tests/test_schedule_label_wrap.py tests/test_launcher.py -q
```

(370 passed in that run.)

## Measurements (this session — Windows, `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`)

Run with `py -3.11` after `clear_stale_tk_library_env()` and (for apples-to-apples with `run_app`) `enable_windows_dpi_awareness()` from `launcher/theme.py`.

| Test | Median per resize / sash step |
|------|-------------------------------|
| All instrumented resize handlers (`_place_projects_split_once`, sash, scroll sync, label wrap, `_run_resize_chunk`) | **< 1 ms** each |
| Layout only, window **withdrawn** (~350 widgets) | **~4 ms** |
| Bare Tk, ~350 packed rows, **visible** | **~510 ms** |
| Full `HivePlannerApp`, any notebook tab | **~880–1250 ms** |
| Full app, voice orb animation **cancelled** | **~960 ms** (vs ~1100 ms with orb) |
| Projects sash 40 steps, `opaqueresize` True vs False | **268 vs 275 ms** (no win) |
| `update_idletasks` only on bare 350-row window (visible) | **~118 ms** |

**Interpretation**

1. **Not a LAVD wiring bug** in the sense of handlers running heavy Python per Configure: scheduler chunk median **~0.32 ms** (max chunk spike **~498 ms** once — investigate that outlier if it correlates with user hitch).
2. **Primary cost is painting** a large visible Tk tree on this host (even a minimal app is ~500 ms/step). Launcher adds roughly **2×** that vs bare baseline (355 widgets, 268 mapped; many `wraplength` labels).
3. **`opaqueresize`** on Projects split is **not** the sash lag lever here.
4. **Voice panel:** `VoicePanel._animate` every `FRAME_MS` (40 ms), `_draw_orb` when viewable — modest contributor (~140 ms/step in one A/B), not root cause.
5. Hardware note (informational): multiple GPUs including DisplayLink listed; **bare-window slow on all tested monitor positions** (~510–560 ms) — do not assume DisplayLink-only without re-test on user’s primary daily monitor.

**Ad-hoc benchmark scripts (temp, not in repo):**  
`C:\Users\YoDaddy\AppData\Local\Temp\bench_resize.py`, `bench_tree.py`, `bench_baseline.py`, `bench_anim.py`, `bench_paint.py`, `bench_dpi.py`, `bench_sash.py`, `bench_cascade.py` — copy back into `scripts/` if next chat wants repeatable CI-adjacent checks.

## Architecture reminder

- Four kinds: `canvas_redraw`, `split_reposition`, `label_rewrap`, `scrollbar_pack`.
- Pump: `_arm_resize_pump` → `_run_resize_chunk` → payloads → `observe(hitches)`.
- Projects tab: `PanedWindow` + nested scrollable canvases + `<Configure>` on hub/form for label wrap; **all four tabs stay built** in one notebook (hidden tabs still in widget tree → still paint on root resize).
- Entry: `run_app()` → `enable_windows_dpi_awareness()`, `clear_stale_tk_library_env()`.

## Open work (user direction: tabs / heavy widgets)

**Goal:** Cut **repaint cost** and/or **mapped widget count** during window geometry changes without breaking UX.

**Candidate strategies (prioritize with profiling, not guessing):**

1. **Lazy tab build** — build Home/Controls/Projects/Settings content on first `<<NotebookTabChanged>>`; empty placeholder until selected. Measure mapped count and resize median before/after.
2. **Reduce paint surface** — identify heaviest subtrees (Controls ScrolledText? multiple canvases? VoicePanel on Home?). Profile by `pack_forget` / `grid_remove` on candidates during scripted `root.geometry` sweep.
3. **Label `wraplength`** — many labels system-wide; ensure wrap work stays on scheduler (already) and avoid synchronous mass `configure` on unrelated Configure storms.
4. **Voice orb during resize** — optional: pause `_animate` while `root` is in Configure drag (user did **not** choose this alone; OK as part of a bundle).
5. **Outlier chunk** — grep why one `_run_resize_chunk` hit ~500 ms (canvas `update_idletasks` in `_apply_width`?).

**Do not** re-litigate “only scheduler budget” unless new evidence; debounce/pump fixes are necessary but insufficient for user-perceived lag.

## Wiring audit (current)

| Class | Finding |
|-------|---------|
| Navigation skipped | N/A — loaded spec + `app.py` resize paths. |
| Scaffold ≠ implementation | Scheduler **is** wired; sluggishness ≠ dead enqueue. |
| Layer break | Configure → `_resize_put` → pump → payload — traced; cost is Tk paint + app widget count. |
| False success | Tests pass; user feel still bad — measure before declaring done. |

## Rules for next chat

- Minimal diffs; map to `lavd-resize-scheduler` spec or new micro task in `tasks.md` if behavior changes.
- Add/adjust tests for lazy-build or resize-guard behavior; re-run pytest set above.
- Integration wiring audit before complete.
- Lay footnote on agent replies.
- PowerShell: `;` not `&&`. Python **3.11**: `py -3.11`.
- **Do not commit** unless user asks.

## Paste into next chat

```
LAVD / launcher resize sluggishness — follow `docs/specs/lavd-resize-scheduler/cursor-handoff-2026-11-16-resize-sluggishness.md`.

Problem: User still feels severe lag resizing or moving the Hive Planner window.

Done already: canvas_redraw trailing debounce (hold_ms=80), ResizeScheduler hold_ms + held-not-filler, resize pump min delay 4 ms; spec/tasks updated. pytest lavd + schedule_label_wrap + launcher was 370 passed.

Measured on dev machine: Python resize handlers <1 ms; withdrawn layout ~4 ms; bare visible Tk ~350 rows ~510 ms/step; full HivePlannerApp ~1.0–1.25 s/step. Voice orb off ~140 ms improvement. opaqueresize on Projects sash no help. Root issue is large visible widget tree + Tk repaint cost, not broken LAVD enqueue.

User wants next: profile heavy widgets / lazy tab build or simplify expensive subtrees (not debounce-only, not stop for packaged build only).

Start by: (1) script that profiles resize median with each notebook tab lazy vs eager; (2) map widget counts per tab; (3) implement smallest high-impact change (likely lazy notebook tab construction in `HivePlannerApp` / `_build_*_tab` call sites in `app.py`). Validate with new test + geometry sweep benchmark. Temp benchmarks under `%TEMP%\bench_*.py` — can promote to `scripts/bench_launcher_resize.py`.

Read: `docs/specs/lavd-resize-scheduler/spec.md`, `src/hive_planner/launcher/app.py` (notebook build ~line 1007), `voice_panel.py` (FRAME_MS animate). Optional: `docs/delta/20_micro/lavd-resize-scheduler.md`.
```