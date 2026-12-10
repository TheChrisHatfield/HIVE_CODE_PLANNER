# Cursor handoff — LAVD interlaced drag paint (2026-11-16)

**Feature:** `lavd-resize-scheduler`  
**Prior handoff:** [`cursor-handoff-2026-11-16-resize-sluggishness.md`](./cursor-handoff-2026-11-16-resize-sluggishness.md) (profiling; lazy tabs ruled out)  
**User direction (this session):** Repurpose the scheduler like **interlaced TV paint** — one slice per frame via Thompson-driven chunks, not “debounce only” or “hide everything.”

## Status

- **Shipped (uncommitted):** Spec **R5**, fifth unit kind **`drag_interlace`**, launcher interlace on Home tab during window **size** resize, tests + real-app bench.
- **Measured win (dev machine):** Full-app resize step median **~1086 ms → ~465 ms** with interlace on (left button held during sweep); **1 release** at drag end (was 16 releases/step when idle-only timer).
- **Not done:** User feel on packaged build; interlace on **Projects / Controls** tabs; promote `bench_*.py` to `scripts/`; commit (user must ask).

## Why lazy tabs was rejected (keep for next chat)

| Approach | Median step (approx.) | Notes |
|----------|----------------------|--------|
| Lazy tab build (only visible tab) | No gain vs eager | Hidden tabs still not the repaint cost; visible tab dominates |
| Rotate sections (prototype) | ~539 (2 slices), ~398 (4) | Proved slicing works; integrated into R5 |
| Notebook unmapped during drag | ~191 | Blank content; user wanted interlace, not full hide |
| **R5 interlace (shipped)** | **~465** | Home only; 4 groups of packed sections; partial stale UI during drag |

**Thompson sampling** still picks *which optional scheduler unit* runs in spare budget; **interlacing** is the **`drag_interlace` payload** advancing one section-group per enqueue. Learning posteriors do not speed Tk paint (handlers were already &lt;1 ms).

## What shipped

| Piece | Where |
|-------|--------|
| Kind `drag_interlace`, sensitivity **0.90** | `src/hive_planner/lavd_resize.py` (`UNIT_KINDS`, `SENSITIVITY`) |
| **`INTERLACE_SLICES = 4`**, **`INTERLACE_IDLE_MS = 120`** | `HivePlannerApp` in `src/hive_planner/launcher/app.py` |
| Root `bind("<Configure>", ..., add="+")` | `__init__` |
| `_on_root_configure` | Size change only (ignores pure move); enqueues `_interlace_tick` via `_resize_put("drag_interlace", ...)` |
| `_interlace_tick` / `_interlace_repack` | One group `index % 4 == step % 4`; pack others with `pack_forget` |
| Release | `_interlace_check_release`: **Windows** `GetAsyncKeyState(0x01)` while held → poll 30 ms; else idle 120 ms → `_interlace_release` restores all sections |
| `interlace_visible_indices(count, step, slices)` | Static helper (tested) |
| Spec R5 + launcher table row | `docs/specs/lavd-resize-scheduler/spec.md` |
| Tasks log | `docs/specs/lavd-resize-scheduler/tasks.md` § Interlaced drag paint |

**Still the original four kinds:** `canvas_redraw` (hold 80 ms), `split_reposition`, `label_rewrap`, `scrollbar_pack`.

## Wiring audit

| Class | Finding |
|-------|---------|
| Navigation | Spec R5 before code; traced `Configure` → `_resize_put` → pump → `_interlace_tick`. |
| Scaffold ≠ implementation | `drag_interlace` runs real repack; not a doc-only kind. |
| Layer break | None: enqueue uses same pump as other resize kinds. |
| False success | Bench proves median drop; **UX trade-off**: Home flickers / partly empty while resizing. User must confirm feel. |
| Mid-drag release bug (fixed) | Idle-only timer fired every ~step (~120 ms &lt; ~1 s step) → full repaint each step. Fixed with mouse-up + idle. |

## Validation

```powershell
py -3.11 -m pytest tests/test_lavd_resize.py tests/test_schedule_label_wrap.py tests/test_launcher.py tests/test_launcher_interlace.py -q
```

**Last run:** 379 passed (~21 s).

**New tests:** `tests/test_launcher_interlace.py` (7) — module-scoped `tk_root` (avoids Windows `tcl_findLibrary` flake).

**Ad-hoc bench (temp):**

- `C:\Users\YoDaddy\AppData\Local\Temp\bench_interlace.py` — on/off + simulated held button
- Earlier profiling: `bench_tabs.py`, `bench_subtrees.py`, `bench_rotate.py`, `bench_unmap.py`, `bench_empty.py`

Promote to `scripts/bench_launcher_resize.py` if CI-adjacent repeatability is wanted.

## Open work (suggested next)

1. **User validation** — resize Hive on Home tab; confirm improved responsiveness vs flicker acceptance.
2. **Other tabs** — Projects/Controls have heavy trees; R5 is Home-only (`_home_canvas` viewable). Extend or tab-specific slice roots if profiling warrants.
3. **Keyboard resize** — Non-Windows / no button: release falls back to idle-only (spec documents this).
4. **Outlier chunk** (~498 ms) on `canvas_redraw` / `update_idletasks` — still from prior handoff if hitches correlate with user reports.
5. **Voice orb during drag** — ~140 ms optional bundle (not implemented).
6. **Commit** — only if user asks.

## Rules for next chat

- Minimal diffs; map to `lavd-resize-scheduler` spec/tasks.
- Re-run pytest set above after changes.
- Integration wiring audit before “done.”
- Lay footnote on agent replies.
- PowerShell: `;` not `&&`. Python **3.11**: `py -3.11`.
- **Do not commit** unless user asks.

## Paste into next chat

```
LAVD resize sluggishness — follow `docs/specs/lavd-resize-scheduler/cursor-handoff-2026-11-16-interlace-paint.md` (and profiling context in `cursor-handoff-2026-11-16-resize-sluggishness.md`).

Problem: User felt severe lag resizing/moving Hive Planner. Root cause: Tk repaint of visible content (~1 s/step), not scheduler Python (~<1 ms).

Shipped (uncommitted): Spec R5 + `drag_interlace` unit. On window SIZE change while Home is visible, scheduler runs interlaced paint — 4 groups of Home packed sections, one group per Configure step (~465 ms/step vs ~1086 ms baseline on dev machine). Release when left mouse up + 120 ms idle (Windows GetAsyncKeyState); avoids mid-drag full repaint from idle-only timer. Pure window moves ignored. Lazy tabs measured no resize gain.

Verify: `py -3.11 -m pytest tests/test_lavd_resize.py tests/test_schedule_label_wrap.py tests/test_launcher.py tests/test_launcher_interlace.py -q` (379 passed). Bench: `%TEMP%\bench_interlace.py`.

Next: user feel test; extend interlace beyond Home if needed; optional voice pause / canvas outlier; promote benches to scripts/; commit if user asks.

Read: `docs/specs/lavd-resize-scheduler/spec.md` R5, `src/hive_planner/launcher/app.py` (`_on_root_configure`, `_interlace_*`, ~line 183+).
```