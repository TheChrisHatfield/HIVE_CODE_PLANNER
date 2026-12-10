# Plan: launcher-shell-style

**Hook:** `spec.flow`, `change.validation`, `integration.wiring_audit`  
**Spec:** [spec.md](./spec.md)  
**Status:** draft

<!-- ROSETTA-NAV -->

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before editing this plan.

## Layer mapping

| Layer | Mapping |
|-------|---------|
| Holistic | Same palette, current shapes, more window sizes, touch |
| Macro | `theme.py` owns shapes and sizes. `shell_layout.py` owns window rules. `app.py` wires both |
| Micro | Image elements, a metrics record, a breakpoint function, a window-state store, a drag-scroll binding |

## Approach

### Pass A — look and window scaling (R1-R10)

Shapes are ttk image elements. A rounded rectangle is drawn into a `tk.PhotoImage` row by row, with each edge pixel blended toward the colour of the surface behind it. ttk cuts the image into nine parts and repeats the middle, so one image serves any widget size. The image is opaque, which keeps drawing fast. Because the outside colour is baked in, each shape has one style per surface it can sit on. The helper reads the parent's background and picks the style.

Tk paints an image element by repeating the middle of its image, one draw call per repeat, and a redraw of a widget with many children makes each call slow. So the image holds a large middle: 512 px each way for cards, panels, and tiles, 240 px for pills and chips, 256 px along a scroll thumb. The pixels are worked out in Python only for the smallest image with the same border (`shape_images.rounded_rows`), then stretched to full size by nine native fills (`shape_images.stretch_plan`). Each element states its own minimum size, so a button is not as wide as its image.

The helpers in `theme.py` are the only place most launcher widgets are made (77 buttons, 23 cards), so the change stays in `theme.py`. A check of `app.py` found that callers only set `text`, `state`, and `command` on helper buttons and never recolour a card, so returning ttk widgets is safe.

Sizes come from one `Metrics` record. The helpers and `apply_ttk_style` read it. Element names carry the sizes they were built for, because a ttk element cannot be redefined.

Window rules are pure functions in `shell_layout.py`: the breakpoint, whether the side panel shows, and which saved window state may be used. The launcher calls them from the root size handler it already has. The saved state reuses `popup_placement.titlebar_on_a_monitor` and `list_monitors`.

The voice panel is not edited. It is created inside a rounded host frame, and its own border line is turned off from `app.py`.

### Pass B — touch mode (R11-R13)

A second `Metrics` record holds the touch sizes. `set_touch_mode` swaps the record and applies the styles again. Tabs, scroll bars, and drop-downs share one style each, so they change at once. A pill's style name carries the mode, so a button keeps the size it was made with; the dashboard is rebuilt once after the switch. The rebuild uses the config in memory, and the text in the Settings fields is read before it and put back after it, so nothing typed is lost. The check box saves `touch_mode` alone: it loads the stored config, sets the one field, and saves that.

A pill is at least `2 * pill_radius + 2` px high because that is the minimum size of its image element. In touch mode that is 46 px, whatever the font. Text fields get their height from the border width in `ENTRY_LOOK`, which `apply_ttk_style` updates in place and also writes to the option database, so both `tk.Entry(**ENTRY_LOOK)` and a plain `tk.Entry()` follow the mode. Check boxes get theirs from an option database entry.

Drag to scroll is one set of bindings on the `all` tag, added the first time touch mode is turned on. The handlers do nothing while it is off. A press looks up the scrollable area with the wheel code's own lookup. The first move past 10 px starts the drag and becomes its anchor, so the content does not jump by the slip. A drag cancels the pending click: a ttk button has its `pressed` state cleared, a tk button is sent a `<Leave>`. Tk arms a button again when the pointer comes back onto it with the finger down, so the same cancel runs on `<B1-Enter>`.

### Found on the way

- `attach_combobox_tooltip` forced a layout of the whole half-built window for each drop-down: five times per dashboard build, 0.8 s of a 2.1 s build. A drop-down has no child widget until its list is opened, so the forced layout found nothing. It is removed. The build is now about 1.2 s.
- Starting a Tk interpreter right after the last one closed can fail on Windows with `Can't find a usable init.tcl`. Three launcher test files run together failed 3 of 22 times. The session fixture in `tests/conftest.py` now tries such a start again, twice at most, and reports each retry as a warning. After: 30 of 30 runs pass, 2 with one retry.

## Risks

| Risk | Answer |
|------|--------|
| A caller relies on a `tk.Button` or `tk.Frame` option | Checked in `app.py` before the change. The full suite and screenshots of four tabs after it |
| More paint cost during a window drag | No widget is added. Benchmark before and after, same machine, Home tab. A still drag step is unchanged (about 20 ms). The one layout at the release went from about 410 ms to about 530 ms. A live step went from about 263 ms to about 400 ms; with a 72 px image middle it was 690 ms. The rest of the cost is ttk redrawing a moved widget twice, which a ttk widget cannot avoid |
| A test of another lane pins a widget option | The Controls `Tab` field keeps `relief="solid"`: two controls-execute tests assert it. It is the one text field without the flat look |
| The voice panel hides during a call | The width rule does not hide it while a call is live or connecting |
| A saved window position is off screen after a monitor is unplugged | The title bar must land on a connected monitor, else the default is used |
| A drag in touch mode clicks a button | The click is cancelled when the drag starts and again if the pointer comes back onto the button. Tested with real press, move, and release events on a ttk and a tk button |
| The touch switch is slow | It rebuilds the dashboard: about 2.4 s (1.2 s build, 1.2 s first paint). Before this feature a rebuild was about 1.9 s. The switch is rare, so no partial update was built |
| A drag handle of another feature scrolls the page | A widget with its own `<B1-Motion>` binding keeps it |

## File targets

| File | Change |
|------|--------|
| `src/hive_planner/launcher/theme.py` | Shapes, styles, metrics, helper return types, touch sizes, drag to scroll |
| `src/hive_planner/launcher/shape_images.py` | Pixel rows for one rounded shape, and the plan that stretches them. No Tk |
| `src/hive_planner/launcher/shell_layout.py` | Breakpoint, side-panel rule, window-state store |
| `src/hive_planner/launcher/app.py` | Panels, header button, breakpoint wiring, window state, Display card |
| `src/hive_planner/launcher/config.py` | `touch_mode` field |
| `tests/test_launcher_theme.py` | Palette, helpers, shapes, touch sizes, drag to scroll |
| `tests/test_shell_layout.py` | Breakpoint, side-panel rule, window state |
| `tests/test_launcher_shell.py` | Launcher wiring of the side panel and touch setting |
| `tests/conftest.py` | Retry of a failed Tk start in the session fixture |

## Validation

```powershell
py -3.11 -m pytest tests/test_launcher_theme.py tests/test_shell_layout.py tests/test_launcher_shell.py -q
py -3.11 -m pytest tests/test_launcher.py tests/test_launcher_drag_modes.py tests/test_launcher_interlace.py -q
py -3.11 -m hive_planner spec-drift-check --feature launcher-shell-style
```
