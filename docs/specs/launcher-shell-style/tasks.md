# Tasks: launcher-shell-style

<!-- ROSETTA-NAV -->

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before executing tasks.

- **Spec:** [`spec.md`](./spec.md)
- **Plan:** [`plan.md`](./plan.md)
- **Delta micro:** [`launcher-shell-style.md`](../../delta/20_micro/launcher-shell-style.md)

## Phase 1 — Spec records

- [x] LS-T1 Write spec, plan, tasks, and Delta micro

## Phase 2 — Pass A: look and window scaling

- [x] LS-T2 `theme.py`, `shape_images.py`: rounded image elements, surfaces, metrics, ttk helpers, chip tabs, thin scroll bars, type scale (R1-R7)
- [x] LS-T3 `shell_layout.py`: breakpoint, side-panel rule, window-state store (R8-R10)
- [x] LS-T4 `app.py`: panels with gaps, `Voice` header button, breakpoint wiring, window state on close and start (R2, R8-R10)
- [x] LS-T5 Tests for Pass A, three check loops, screenshots of the four tabs

## Phase 3 — Pass B: touch mode

- [x] LS-T6 `config.py` `touch_mode`; Settings `Display` card (R11)
- [x] LS-T7 `theme.py`: touch metrics and drag to scroll (R12, R13)
- [x] LS-T8 Tests for Pass B, three check loops, screenshots with touch mode on

## After each implementation task — Integration wiring audit

- [x] Traced window size event -> `_on_root_configure` -> `_apply_side_panel` -> `SidePanelRule` -> host packed or forgotten
- [x] Traced close -> `_save_window_state` -> `window-state.json` -> start -> `_restore_window_state` -> `root.geometry`
- [x] Traced `Touch mode` check box -> `_on_toggle_touch_mode` -> config file -> `set_touch_mode` -> styles -> dashboard rebuild
- [x] Traced press -> `_touch_press` -> wheel target lookup -> `_touch_motion` -> `yview_moveto`, and the cancelled click
- [x] Integration-level validation: real launcher run with a copy of the config (sizes, drag, tap, saved file), and screenshots
- [x] See `.cursor/rules/integration-wiring-audit.mdc`

## Active task

None. LS-T1 to LS-T8 are done.

## Validation log

```text
2026-12-08 — spec written
- docs/specs/launcher-shell-style/
- docs/delta/20_micro/launcher-shell-style.md

2026-12-08 — Pass A (LS-T2 to LS-T5)
- New tests: test_launcher_theme.py 36, test_shell_layout.py 39, test_launcher_shell.py 21. All pass.
- Negative controls: 34 of 34 caught (each rule R1-R10 broken once on purpose).
- Launcher-related test files (62 files): 1467 passed, 1 failed. The failure is
  test_voice_moshi_conversation::test_stop_event_ends_a_silent_conversation_promptly, a local
  websocket handshake that timed out while the app was being launched beside the run. Alone: 59 passed, 3 of 3 runs.
- Lint: 36 findings in the touched files, the same 36 as before the change.
- SC-002: 362 widgets before, 364 after (the Voice button and the voice panel host).
- SC-003: minimum window 808 x 580.
- Drag benchmark, Home tab, same machine, before -> after:
  still step 20 ms -> 20 ms; layout at the release 410 ms -> 530 ms; live step 263 ms -> 400 ms.
  With a 72 px image middle the live step was 690 ms. The middle is now 512 px (plan, Approach).
- Kept as it was: the Controls Tab field's solid border. Two controls-execute tests assert it.
- Screenshots of the four tabs at 1198x680 and 900x600 checked by eye.

2026-12-08 — Pass B (LS-T6 to LS-T8), after a 9 second pause
- Tests now: test_launcher_theme.py 67, test_shell_layout.py 39, test_launcher_shell.py 34. All 140 pass.
- Negative controls: Pass A 34 of 34, Pass B 33 of 33.
- Real launcher, copy of the config: pills 31 -> 46 -> 31 px, tabs 30 -> 46 -> 30 px, scroll bar 10 -> 18 -> 10 px,
  Projects sash 8 -> 12 -> 8 px. Settings tab stays selected. Unsaved Settings text kept. Only touch_mode saved.
  A 120 px drag on Home scrolled 105 px (the first 15 px step is the anchor). A drag from a button did not run it;
  a tap did. The real config file was not changed.
- Dashboard rebuild: 2.1 s build before the tooltip fix, 1.2 s after; with first paint about 2.4 s
  (before this feature about 1.9 s). The touch switch is one rebuild.
- Tk start retry in tests/conftest.py: 3 of 22 combined runs errored before, 0 of 30 after (2 with one retry).
- Full suite, first run: 4197 passed, 1 failed. The failure was
  test_launcher.py::test_projects_split_sash_gives_the_workspace_list_a_draggable_pane, which asserts the source
  text `sashwidth=8`. The sash is now made with 8 and then configured from the metrics. That test passes.
- Lint: 36 findings in app.py and theme.py, the same 36 as before the feature. The new files have no finding.
- Full suite, second run, after the sash fix: 4198 passed, 0 failed (13 min 50 s). SC-005.
- spec-drift-check --feature launcher-shell-style: ok.

2026-12-08 — IDE wording (R14)
- Words on screen and in printed messages say "IDE" where they said "Cursor": launcher app.py, home_groups.py,
  user_guide.py, agent_prompt_templates.py; cli.py, mcp_server.py, cl_migration.py, vendor_sync.py,
  agent_handoff.py, bootstrap.py.
- launcher/service.py: `--classic` is passed only when the program's file name is `cursor`.
- Kept: config keys (cursor_executable, open_cursor), names in code, `.cursor/` paths, the Cursor.exe search list,
  the window-title match, comments, and bootstrap templates that name Cursor as one tool.
- Tests: test_launcher.py::test_open_in_ide_passes_classic_only_to_cursor is new (8 open-in tests pass). Wording
  asserts changed in test_launcher.py, test_launcher_theme.py, test_cl_migration.py, test_cl_runtime.py,
  test_voice_bot_acp_probe.py.
- Full suite: 4246 passed, 0 failed (14 min 48 s).
- Runtime name: `cl_runtime` value is now `ide` (CL_RUNTIME_IDE); `cursor` is read as `ide` (LEGACY_CL_RUNTIME_CURSOR).
  requires_cursor_plugin renamed requires_ide_plugin. CLI `cl-runtime set ide`; headless workflow and repair text say IDE.
  Voice_Bot install prose says "another IDE". Tests: test_cl_runtime.py (alias test added), test_launcher.py,
  test_service_workspace.py, test_cl_migration.py, test_unified_handoff.py, test_voice_bot_self_contained.py.
- spec-drift-check --feature launcher-shell-style: ok.
- Not run: the portable build. It shows the old words until it is rebuilt.
```

2026-12-08 — Touch screen and voice panel width (R15, R16)
- R15: with no `touch_mode` saved, touch mode is on when Windows reports a touch digitizer (`GetSystemMetrics(95)` > 0). Config: `touch_mode` is None by default; `touch_mode_on(cfg)` resolves it. This PC reports a digitizer, so touch sizes and drag to scroll are on here. A saved true or false still wins.
- R16: a 6 px grab strip (14 px in touch mode) on the voice panel's left edge; drag to resize between 230 and 520 px. Saved as `voice_panel_width` on release. The content minimum (R9) caps the width; narrowing the window narrows the panel.
- Files: src/hive_planner/launcher/config.py, app.py (grip handlers, `_voice_width_limit`, clamp in `_apply_side_panel`), voice_panel.py (`panel_width`, `set_panel_width`).
- Tests: tests/test_launcher_touch_panel.py new (10 passed); tests/test_launcher_shell.py: three tests moved from "off by default" to R15 (41 passed with the new file).
- Broad set: launcher, theme, voice panel, controller, shell layout, DPI, drag modes, interlace, config encoding, voice config: 726 passed.
- Check loops: 1 static (compile, line endings, ruff, agents-lint 0); 2 real config (saved touch_mode None, in force True, width 0); 3 rerun of the broad set (726 passed).
- Not run: a real touch screen tap or drag; the grip in the running app at 1198x680 by eye; full suite (last full run 4246 passed, before this change).

2026-12-08 — Touch input choice and review (R15, R17)
- Review of the touch code. Found and fixed:
  1. The Settings checkbox wrote an explicit value on its first tick, so Automatic could never come back.
  2. Miracast or a remote touch screen may not report a digitizer, so Automatic alone could leave touch off.
  3. The voice panel grab strip kept the width it was built with when the mode changed.
- Fix: Settings > Display shows Automatic / On / Off (R17). On works whatever Windows reports. Choosing a value saves none / true / false. The grab strip follows the mode (R16).
- Files: config.py (`touch_choice_of`, `touch_mode_from_choice`), app.py (`_on_touch_choice` replaces `_on_toggle_touch_mode`; grip width in `_apply_touch_mode`), tests/test_launcher_shell.py (choice tests; new Automatic and On tests).
- Tests: test_launcher_shell.py + test_launcher_touch_panel.py 46 passed. Broad set 728 passed.
- Check loops: 1 static (compile, endings, agents-lint 0; ruff: one pre-existing unused `os` import in config.py, left as it was); 2 real config (saved Automatic, in force on, digitizer reported on this PC); 3 broad rerun (728 passed).
- Not run: Miracast session on a real PC; a real touch tap. Full suite.

2026-12-08 — Review of this session's changes (R15–R17)
- Found and fixed: (1) releasing the voice panel grab strip with no move still saved the config; now a tap saves nothing. (2) The grab strip width after a touch-mode change had no test; added. (3) No test for a window narrowing under a wide panel; added (the panel falls to its default, and a 1200 px window holds at most 372 px). (4) A test asserted a trivial bound; removed. (5) An unused import in the new test file; removed.
- Reviewed and found fine: the touch choice handler (saves none / true / false, one value only), the drag handlers (absolute screen x, grip returns "break"), the Settings card rebuild on a mode change.
- Known, not changed: the Settings radio that changes touch mode rebuilds the Settings card from inside its own command. The old checkbox did the same; it works under test but has not been run on a live window.
- Tests: test_launcher_touch_panel.py + test_launcher_shell.py 49 passed. Broad set 731 passed (after the fixes). ruff on new tests clean; agents-lint 0.
- Not run: a live drag with a real touch or mouse; a Miracast session.

2026-12-08 — Settings rebuild after a touch change runs after its callback
- The Settings touch radio rebuilt its own card from inside its command. The rebuild is now queued with after_idle (`_rebuild_settings_after_touch`), so Tk does not destroy a widget while its command runs.
- Tests: test_launcher_shell.py: the rebuild waits for the callback to return (new); the three Settings tests run the event loop after the choice. 50 passed with test_launcher_touch_panel.py.
- Check loops: static, a real Settings run in the test fixture, broad set (791 passed with the popup and related tests below).

2026-12-08 — Five check loops over this session's code (9 s pauses)
- Loop 1 static: compile; ruff E/F on the changed files; git diff --check; line endings; agents-lint 0. Found and fixed: `touch_cb` was undefined in `_build_settings_tab` after the Settings change (a NameError on every Settings build; no test built that card). The tooltip now attaches to the "Touch input" label. Left as they were (already in the committed file or another lane's work): E402 from `_RESIZE_PUMP_MIN_MS` (resize-scheduler lane), unused `LauncherConfig`, `summarize_project`, `stop_agent_control`, `os` in config.py, E402 in test_popup_placement.py.
- Loop 2 tests: 356 passed (shell, touch panel, popup, voice panel, controller, shell layout, theme, voice R53, PersonaPlex R53f, app icon).
- Loop 3 live: saved touch choice auto, in force on; popup probe: moved place kept in one run, a new run tethered again; llama-server 8002 answers (401 without key), encoder 8011 answers.
- Loop 4 leftovers: removed the unused `_window_width` in popup_placement.py; no references to `cfg_touch_mode` or `_on_toggle_touch_mode`; the old `popup-placements.json` appears only as a temp name in tests and in historic docs.
- Loop 5 broad: 836 passed (launcher, popup, voice R53, PersonaPlex R53f).
- Partial build of the Settings tab with a real Tk window: the touch card builds; the probe then stopped at the voice card (stubs only). Not a full app run.
- Gap: no test builds the Settings card; add one before relying on the Settings tab.
- Not run: the full suite (about 15 min; last full run 4246 passed, before these launcher and popup changes).

2026-12-08 — Sprawl check after the module-consolidation rule
- Guard tests (test_module_consolidation.py, test_text_policy_convergence.py, test_fs_links.py, test_shared_loaders.py, test_text_files.py, test_cli_dispatch.py): 230 passed. No helper body is copied between package modules.
- Removed my own duplicate: popup_placement.py had a second centring path (`_center_on_parent`, `_is_at_screen_origin`) that only ran when the tethering code had already given up. `_tethered_target` is now the only path.
- Removed a duplicate: the grab strip width is one method, `_voice_grip_width`, in app.py.
- Broad set after the cleanup: 844 passed.
- Left: the `tk_root` / `root` fixtures are written in three test files (test_launcher_shell.py, test_popup_placement.py, test_launcher_touch_panel.py). Test-only; a shared fixture would be a later tidy-up.
