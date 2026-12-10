# Spec: launcher-shell-style

**Hook:** `spec.flow`, `change.validation`, `integration.wiring_audit`  
**Status:** draft  
**Created:** 2026-12-08  
**Delta:** [launcher-shell-style.md](../../delta/20_micro/launcher-shell-style.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

1. [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) — hook `planning.rosetta`
2. Follow **UNLOCKS**: `spec.flow`, `change.validation`
3. This feature — hook `spec.flow`:
   - **Feature id:** `launcher-shell-style`
   - Delta micro: [`launcher-shell-style.md`](../../delta/20_micro/launcher-shell-style.md)
   - Plan: [`plan.md`](./plan.md)
   - Tasks: [`tasks.md`](./tasks.md)

## What

The launcher keeps its colour palette. Its structure follows the patterns of the Spotify desktop app: separate rounded panels on a base colour, pill chips for tabs, pill buttons, rounded cards, thin scroll bars. The window scales the way that app does: the side panel leaves when the window is narrow, the window can be made smaller than before, and it reopens at the size and place it was closed. A setting turns on touch mode: larger targets and scrolling by dragging.

No Spotify logo, name, icon, or colour is used. Only layout patterns are borrowed.

## Layers

| Layer | This feature |
|-------|----------------|
| Holistic | The launcher looks current and stays usable at more window sizes and on a touch screen. |
| Macro | Shapes and sizes live in `launcher/theme.py`. Window rules live in `launcher/shell_layout.py`. `launcher/app.py` wires them. |
| Micro | Shapes drawn by ttk image elements, one side-panel breakpoint, one saved window state, one touch setting. |

## Requirements

### R1 — The palette does not change

- `theme.COLORS` keeps the same keys and the same values.
- Every colour the new shapes draw is a `COLORS` value, or a blend of two `COLORS` values on the edge pixels of a curve.

### R2 — Surfaces

- Three surfaces: the base is `secondary`, a panel is `bg`, a card is `card`.
- The window background is the base. The content area is one panel. The voice panel sits in a second panel. A gap of 8 px separates the panels from each other and from the window edge.
- Panels and cards have rounded corners. A card keeps a one-pixel `border` line, because `card` on `bg` is too close in tone to read without it.

### R3 — Shapes cost no extra widget

- Rounded shapes are ttk image elements built at run time from `COLORS`. No image file and no third-party package is used.
- A card, a panel, a button, or a tab is still one widget. No corner widget is added.
- The images are opaque. Edge pixels are blended in advance with the surface the widget sits on, so drawing needs no alpha blending.

### R4 — Helpers keep their names and calls

- `card`, `card_title`, `primary_button`, and `secondary_button` keep their names, parameters, and pack behaviour.
- `card` returns a `ttk.Frame`. The two button helpers return a `ttk.Button`. A caller can still set `text`, `state`, and `command`, and can pack the widget.
- A primary button is a `primary` pill with white bold text. Pointer over: `primary_light`. Disabled: `border` with `muted` text.
- A secondary button is a `secondary` pill with `fg` text. Pointer over: `border`. Disabled: `secondary` with `muted` text.
- A button with keyboard focus shows an `fg` ring.

### R5 — Tabs are chips

- A dashboard tab is a pill chip. The selected chip is `fg` with `card` text. Other chips are `secondary` with `fg` text, and `border` under the pointer.
- The box line around the tab page is not drawn.

### R6 — Scroll bars

- A ttk scroll bar is 10 px wide with no arrow buttons. The thumb is a rounded bar in `border`, and `muted` under the pointer.

### R7 — Type

- The window title is 20 pt bold. A card title is 12 pt bold. Body text stays 10 pt and small text 9 pt. The font family does not change.

### R8 — The side panel follows the window width

- The breakpoint is the width at which the content area would get narrower than 780 px with the voice panel shown.
- At or above the breakpoint the voice panel is shown. Below it the voice panel is hidden and the content area takes the whole width.
- A `Voice` button in the dashboard header shows or hides the panel by hand. A choice made by hand holds until the window next crosses the breakpoint. Then the rule above applies again.
- The panel is not hidden by the width rule while a call is live or connecting. Hiding it by hand is still allowed.
- During a still drag (lavd-resize-scheduler R7) the rule is applied once, at the release.

### R9 — Smaller minimum window

- The minimum window size is the content minimum plus the gaps: 808 x 580. Before: 1010 x 580.
- With the voice panel hidden by the width rule, the content area is never narrower than it could be before this feature.

### R10 — The window reopens where it was

- On close the launcher saves the window size, position, and whether it was maximized, in `window-state.json` in the launcher config folder.
- A maximized window saves the maximized flag and keeps the last size it had while not maximized.
- At start the saved size and position are used when the title bar would land on a connected monitor. The size is never under the minimum. Otherwise the default size is used.
- A file that is missing, not JSON, or holds values that are not whole numbers gives the default size. It is never an error.

### R11 — Touch mode is one setting

- The launcher config has `touch_mode`. When it is not saved, the touch screen decides (R15). A saved value wins.
- Settings has a `Display` card with the choice `Touch input` (R17). Changing it saves the setting and applies it at once. No restart is needed.

### R12 — Touch sizes

- With touch mode on, every button made by the helpers and every tab chip is at least 44 px high.
- With touch mode on, a ttk scroll bar is 18 px wide and the Projects sash is 12 px.
- With touch mode on, a text field with the shared look, a drop-down field, and a check box are at least 40 px high.
- With touch mode off, the sizes are those of R4 to R6.
- Tabs, scroll bars, and drop-downs change size at once. The dashboard is rebuilt once so its buttons and fields do too. Text typed into Settings and not yet saved is kept across that rebuild.
- The voice panel, list rows, and text boxes keep their size.

### R13 — Drag to scroll

- With touch mode on, pressing on a scrollable area and moving more than 10 px up or down scrolls that area with the finger.
- A release that ends such a drag does not click the button it started on.
- A press that does not move more than 10 px is a normal click.
- Text fields, text boxes, lists, scroll bars, and the Projects sash keep their own drag behaviour. So does any widget that has its own drag handler.
- An area whose content is all in view does not start a drag, so a press that slips still clicks.
- With touch mode off, a drag does not scroll.

### R14 — The words name an IDE, not one product

Added 2026-12-08 at the user's request: the launcher is used with more than one editor.

- Text the user reads says "IDE": buttons ("Open in IDE"), log lines ("Opened in IDE: ..."), Settings labels ("IDE executable"), tooltips, the user guide, error messages, and CLI help and warnings.
- The continual-learning runtime is named `ide` (the vendored IDE plugin). The old value `cursor` still reads as `ide`, so saved configs and manifests keep working. Its CLI choice and help text say IDE.
- Text that reaches a user project (bootstrap templates, the vendored continual-learning README, the headless workflow) and the Voice_Bot install script's prose say "IDE" or "another IDE".
- The file picker for the IDE executable offers every `.exe`, not one file name.
- `--classic` is passed only when the executable is named `cursor`. Another IDE gets the path alone.
- These keep the word Cursor, because they are names that code or files on disk depend on: config keys (`cursor_executable`, `open_cursor`), class and function names, the `.cursor/` folder and file paths, the search list for `Cursor.exe`, and the window-title match (`- Cursor`). Changing a config key would make a saved config unreadable.
- Project documents and the files written into a new project (`AGENTS.md` "Tool roles", rule files) are not part of this rule.

## Out of scope

An on-screen keyboard. Pinch zoom. Flick momentum. Changing the voice panel's own layout. A dark theme. Dragging the gap between the panels to resize them.

## Acceptance

- Given the launcher, `COLORS` equals the palette recorded in the test.
- Given a card or a helper button, it is one ttk widget and it accepts `text`, `state`, and `command` as before.
- Given a window narrower than the breakpoint, the voice panel is not packed. Given a wider window, it is packed before the content area.
- Given a hand choice and a window that crosses the breakpoint, the width rule decides again.
- Given a live call and a narrow window, the width rule does not hide the panel.
- Given a saved window state whose title bar is on no monitor, the default size is used.
- Given touch mode on, a helper button and a tab chip are at least 44 px high. Given it off, they are smaller than 44 px.
- Given touch mode on and a 30 px drag on the Home content, the content scrolls and the button under the press is not invoked. Given a press and release in place, the button is invoked.

## User Scenarios & Testing

### User Story 1 - The window fits more screens (Priority: P1)

The window is made narrow. The voice panel leaves and the content keeps its width. The window is closed and opened again and comes back at the same size and place.

**Acceptance Scenarios**:

1. **Given** a window under the breakpoint, **When** the layout is applied, **Then** the voice panel is hidden and the content area fills the width.
2. **Given** a saved size and position on a connected monitor, **When** the launcher starts, **Then** the window uses them.

### User Story 2 - The launcher works by touch (Priority: P1)

Touch mode is turned on in Settings. Buttons and tabs become large enough for a finger, and the content scrolls by dragging.

**Acceptance Scenarios**:

1. **Given** touch mode on, **When** a helper button is made, **Then** it is at least 44 px high.
2. **Given** touch mode on, **When** the finger drags 30 px on the content, **Then** the content scrolls and nothing is clicked.

## Success Criteria

- **SC-001**: `COLORS` is unchanged.
- **SC-002**: The Home tab has no more widgets than before this feature, apart from the `Voice` header button and the voice panel host.
- **SC-003**: The minimum window width is 808 px (before: 1010 px).
- **SC-004**: With touch mode on, helper buttons and tab chips measure at least 44 px high.
- **SC-005**: The full test suite passes.

### R15 — A touch screen turns touch mode on by itself

- Automatic (the saved value is none): touch mode is on if Windows reports a touch digitizer (`GetSystemMetrics(SM_MAXIMUMTOUCHES)` > 0), and off otherwise. A touch screen reached through Miracast or a remote display may not report a digitizer here, so Automatic can be off while touch works.
- A saved `true` or `false` always wins. Changing the Settings checkbox saves the choice, so the detection stops then.
- The Settings checkbox shows the setting in force.
- Before this rule, a touch screen with no saved choice got the mouse sizes and no drag to scroll.

### R17 — Touch input is a choice: Automatic, On, or Off

- Settings > Display shows three choices: **Automatic** (the default: it follows R15 and shows what Windows reports), **On** (touch sizes and drag to scroll, whatever Windows reports), and **Off** (mouse sizes).
- On is the way to keep touch when the screen is reached through Miracast or a remote display. It does not depend on the touch screen check.
- Choosing a value saves `touch_mode` (none for Automatic, true for On, false for Off). Choosing Automatic again undoes On or Off.
- The voice panel grab strip changes width with the mode at once (R16).

### R16 — The voice panel width can be changed by hand

- A grab strip, 6 px wide (14 px with touch mode on), runs down the left edge of the voice panel. Dragging it left widens the panel; dragging right narrows it. Mouse and touch both work.
- The width is kept between 230 px (R8, the default) and 520 px.
- The content area keeps its minimum width (R9): the panel never goes wider than the window allows at its current width. When the window is made narrower, the panel narrows with it.
- The width is saved in the config (`voice_panel_width`, 0 for the default) when the drag ends. Other Settings fields are not saved with it.
- The panel's greeting wraps at its own width.

## Assumptions

- The feature id matches the spec folder name.
- Windows reports a touch as mouse press, move, and release events, which is how Tk receives it.
- Pixel sizes are not scaled by the display's DPI setting, as elsewhere in the launcher.

### R18 — Keep the mouse where it is when a touch screen is tapped

Added 2026-12-08 at the user's request: with a touch screen reached through Miracast, a tap made Windows activate the launcher and move the mouse focus to that screen.

A tap does two separate things on Windows, both measured with injected touch input (2026-12-09): it makes the tapped window the active one, and it moves the mouse pointer to the place that was touched. The option stops the first and undoes the second.

- Settings > Display > Touch input has a checkbox: "Keep the mouse where it is when I tap the touch screen". Off by default. It is saved on its own and applies at once.
- When on, the main window does not become the active window when it is tapped or clicked. The window style (WS_EX_NOACTIVATE) alone did not do this: Tk answers the activation messages itself, measured on Windows. So the window procedure is wrapped: WM_MOUSEACTIVATE answers MA_NOACTIVATE and WM_POINTERACTIVATE (touch) answers PA_NOACTIVATE, and every other message goes to Tk unchanged. Applied about 1.5 s after startup so the window opens focused. A tap still reaches the window, and the mouse focus stays where it was.
- When on, the mouse pointer goes back to where it was once the finger has lifted. Added 2026-12-09: the first version stopped the activation only, and the user still saw the pointer pulled to the touch screen. A message hook on the window thread (WH_GETMESSAGE) sees each touch start (WM_POINTERDOWN inside a window, WM_NCPOINTERDOWN on its title bar or frame) while the pointer is still at its old position, and that position is kept. A thread timer then polls the contact (GetPointerInfo) every 40 ms. Two polls after every finger is up, the pointer is put back (SetPhysicalCursorPos). The two polls let Tk handle the click that Windows makes from the tap first, so a button still fires.
  - This covers every window of the launcher's thread: the main window, dialogs, drop-down lists, and the message boxes and file pickers that Windows draws.
  - The pointer follows the finger while it is down, so a drag is not cut short. A second finger or a second tap keeps the first position. A pen is not followed. A mouse click is never changed.
  - Turning the option off removes the hook. A touch in progress at that moment is left alone.
- Popups (dialogs) do not get the style. A dialog must be active to receive typed text, so a tap on a dialog still activates it. Its pointer is still put back.
- Typing still works: a tap in a text box makes Hive active (R19). Until that tap, typed keys go to the window that was active before. The checkbox's tooltip says this.
- Off Windows the checkbox is saved and has no effect; its label says so.
- Code: launcher/touch_focus.py (the Win32 calls: `set_no_activate`, `set_pointer_return`, `apply` for both); app.py (`_on_keep_focus_toggle`, `_apply_keep_focus`, the delayed call in `__init__`).
- Tests: tests/test_touch_focus.py (sets and clears the style on a real window on Windows; the pointer return with the Windows touch queries replaced); test_launcher_shell.py (saves only this setting).
- Verified on this PC with injected touch input (InjectTouchInput), on a plain Tk window and on the real launcher window: a tap, two quick taps, a held drag, a tap on the title bar, a dialog button that closes its dialog, a native message box, and a mouse click. Not verified on a real tablet or through Miracast; confirm on that setup.

### R19 — Typing in Hive takes the keyboard, then hands it back

Added 2026-12-08 at the user's request: with keep-mouse-focus on (R18), typing in Hive must still work, and the previous window must get its focus back afterwards.

- A tap in a text box of the main window (Entry, TEntry, Text, TCombobox) makes Hive the active window, so typed keys reach it. The window that was active before is remembered.
- A tap anywhere else in Hive ends typing: the remembered window is made active again. If the user has already clicked another window, nothing is taken from them.
- Turning keep-mouse-focus off ends typing at once.
- Text boxes in popups are excluded; a dialog keeps its normal focus.
- If Windows refuses the activation (its foreground rules), typing stays with the other window, as before.
- Code: launcher/touch_focus.py (`TypingFocus`, `activate`, `set_foreground`, `is_foreground`); app.py (`_install_typing_hooks`, `_on_text_tap`, `_on_tap_elsewhere`).
- Tests: tests/test_touch_focus.py (hand-off rules, with the Windows calls replaced); tests/test_launcher_shell.py (which taps start and end typing).
- Not verified on the tablet. The hand-off relies on Windows allowing the tap-activated window to take focus.
