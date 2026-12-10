# Plan: lavd-resize-scheduler

**Hook:** `spec.flow`, `change.validation`, `integration.wiring_audit`  
**Spec:** [spec.md](./spec.md)  
**Status:** draft

<!-- ROSETTA-NAV -->

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before editing this plan.

## Layer mapping

| Layer | Mapping |
|-------|---------|
| Holistic | Defer resize work that has been hitching; run latency-critical work on its virtual deadline |
| Macro | Launcher handlers enqueue the four kinds. One pump runs `plan_chunk` at the next virtual deadline |
| Micro | `lavd_resize.py` queue, deadlines, one-unit budget, per-kind Beta update |

## Approach

Implement `ResizeScheduler` as a pure Python object. The launcher enqueues one of the four unit kinds, the pump asks for the next chunk at that chunk's virtual deadline, runs the returned payloads, then reports each kind's hitch in milliseconds. The scheduler does not import Tk.

The default chunk budget equals one unit (4 ms). The earliest due unit runs. Anything else waits until a later chunk has room or its own deadline is the earliest due unit. Virtual deadline uses the sensitivity table in the spec. Optional units inside the leftover budget are ordered by one Beta draw per pending kind (Thompson sampling). A hitch above 8 ms is a miss (beta) for that kind only; otherwise a hit (alpha).

### Drag modes (R6-R8)

A drag is tracked once for the whole window. The first root size `<Configure>` starts it. The release check (left button up and 120 ms idle) ends it. `DragGovernor` is pure Python like the scheduler: the launcher reports layout costs and asks for a mode. It does not import Tk and holds no clock.

In `still` mode the launcher takes its two packed areas (voice panel, content area) out of the layout and places one label with a picture of the window. The release packs them back, forces the layout with `update_idletasks`, runs the held canvas work, removes the picture, and times all of it for the governor. The picture comes from `window_still.grab_ppm`: GDI through `ctypes`, returned as PPM bytes that `tk.PhotoImage` reads. Pillow is not needed.

Measured before choosing (Home tab, ms per step): content frozen in place 163, content covered but still laid out 258, content out of the layout with a picture 20. So the areas leave the layout.

## File targets

| File | Change |
|------|--------|
| `src/hive_planner/lavd_resize.py` | Scheduler |
| `src/hive_planner/launcher/app.py` | Enqueue the four resize jobs and run the chunk pump. Drag state, still mode, canvas hold (R5-R8) |
| `src/hive_planner/launcher/window_still.py` | One picture of a screen rectangle (R7) |
| `tests/test_lavd_resize.py` | Default budget holds the queue, seeded Thompson order, per-kind hitch |
| `tests/test_schedule_label_wrap.py` | Wrap and the other three handlers wait on virtual deadlines |
| `tests/test_launcher.py` | Canvas width applies on the scheduler tick; flush still applies immediately |
| `tests/test_launcher_interlace.py` | Interlace mode on a real canvas (R5) |
| `tests/test_launcher_drag_modes.py` | Governor choice, still drag, canvas hold, release sample (R6-R8) |
| `tests/test_window_still.py` | Pixel order, size guard, a failed copy gives None (R7) |
| `tests/conftest.py` | Collect garbage before each new Tk interpreter |

## Validation

```powershell
py -3.11 -m pytest tests/test_lavd_resize.py tests/test_schedule_label_wrap.py tests/test_launcher_interlace.py tests/test_launcher_drag_modes.py tests/test_window_still.py -q
py -3.11 -m pytest tests/test_launcher.py -q -k "scrollable_canvas or flush_scroll"
py -3.11 -m hive_planner spec-drift-check --feature lavd-resize-scheduler
```
