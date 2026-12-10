# Tasks: module-consolidation

<!-- ROSETTA-NAV -->

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before executing tasks.

- **Spec:** [`spec.md`](./spec.md)
- **Plan:** [`plan.md`](./plan.md)
- **Delta micro:** [`module-consolidation.md`](../../delta/20_micro/module-consolidation.md)

## Phase 0 — Spec records

- [x] MC-T0 Write spec, plan, tasks, and Delta micro from the 2026-12-07 scan

## Phase 1 — Extraction with no behavior change

- [x] MC-T1 Add `src/hive_planner/text_files.py` and `tests/test_text_files.py` (R1, R2)
- [x] MC-T2 Compare every private text reader against its shared policy on the byte samples. Remove a copy only after its row passes (plan step 1)
- [x] MC-T3 Move the 30 text readers and the 2 hooks.json checks to `text_files` by alias (R1)
- [x] MC-T4 Add `src/hive_planner/fs_links.py` and `tests/test_fs_links.py`. Move the 8 link checks and the 3 walkers. Repoint the patches in `tests/test_map_sync.py` and `tests/test_source4s.py` (R1, R2)
- [x] MC-T5 In-family helpers: `voice_bridge` and `voice_task` import `_utc_now` and `_new_id` from `voice_bot`. `agents_memory` and `spec_drift` import the bullet normalize and tag patterns from `memory_routing` (R1)
- [x] MC-T6 Put the process check back in `bug_hunt_continue.py` as its own copy of `pid_check.pid_alive`, so the copied hook prints `{}` without the package (R3)
- [x] MC-T7 Add `tests/test_module_consolidation.py` (R4)
- [x] MC-T8 Full test suite against the baseline. Zero new failures (SC-003)

## Phase 2 — Converge the policies (spec R5)

- [x] MC-T9 Decide each row of the spec R5 table from the per-sample comparison. Record the decision in spec.md before code
- [x] MC-T9a Move the 5 `read_text_utf8_first` modules to `read_text` and the 10 `read_text_bom_only` modules to `read_text_lf`. Remove both policies. `decode_text` and `read_text_lf` share one decoder body (`decode_text_flagged`, `lf_newlines`)
- [x] MC-T9b Decide the `is_reparse_dir` row of spec R5. Decided 2026-12-07 by the operator: no change. A scan stays local and does not enter a cloud placeholder folder
- [x] MC-T9c Operator decision, 2026-12-07: every scan stays local. `map_sync` and `source4s` use `is_reparse_dir`. `is_link_dir`, `reparse_tag`, and `has_reparse_attribute` are removed (spec R9)
- [x] MC-T10 Move the 8 one-off readers to a shared policy: `bug_hunt._read_overlay_text`, `cartridge_adapt._read_markdown`, `memory_routing._read_candidates`, `vendor_sync._read_json_text`, `graph_store._decode_store_bytes`, `launcher/service._read_workspace_text`, `launcher/service._load_json_object`, `launcher/popup_placement._read_points`
- [x] MC-T10a Compare the tree before and after: every moved reader as planned, no reader or caller gains a raise, untouched readers identical. Full suite (SC-005)

## Phase 3 — Shared JSON loader and installer helpers (spec R6)

- [x] MC-T11 One "JSON object or nothing" loader, `text_files.read_json_object`, for the 11 functions in 10 modules listed in spec R6. `cartridge_adapt` gets the guard for a manifest that is not an object. `cartridge_adapt._load_manifest` removed as dead
- [x] MC-T12 One root resolver (`config.resolve_project_dir`) and one overlay reader (`text_files.read_overlay_block`) for `bug_hunt` and `ground_truth_mine`. `launcher/service.run_project_bug_hunt_install` calls `linked_install_directory`
- [x] MC-T12a Compare the tree before and after on 537 samples, three check loops, full suite (SC-007)

## Phase 4 — Structure (spec R7)

- [x] MC-T13 Split `cli.main` into `_build_parser`, one `_cmd_<command>` per command, the `_COMMANDS` table, and a 30-line `main`. Done by script, in place; the file does not move
- [x] MC-T13a Three check loops and the full suite for the split (SC-008)
- [x] MC-T14 Propose a package layout for the `voice_*` modules and for `launcher/app.py`: [`layout-proposal.md`](./layout-proposal.md). No file moves. A move waits for a clean working tree in the files it moves, and updates every lane's File targets table in the same change

## Active task

**None.** Phases 1 to 4 and MC-T9c are complete. The moves in `layout-proposal.md` are not tasks of this feature.

## After each implementation task — Integration wiring audit (required)

- [x] Traced caller → handler → core (no layer break)
- [x] No false success when a sub-step failed or was skipped
- [x] Integration-level validation evidence attached
- [x] See `.cursor/rules/integration-wiring-audit.mdc`

## Validation log

```text
2026-12-07 — scan and spec
- AST scan of src/hive_planner: 21 cross-module identical-body groups, 483 lines
- 40 modules define a tolerant text reader (5 shared policies, 8 one-offs)
- baseline test run recorded before any source edit

2026-12-07 — Phase 1 (MC-T1 to MC-T8)
- equivalence: 32 reader rows, 469 byte samples each, all equal in result or exception type
  (one message differs: user_guide "guide is not…" is now "file is not…"; its caller discards it)
- control: the same samples tell the five policies apart
- link checks: 8 checks and 3 walkers equal on real paths, including a real junction
- wiring: 51 of 51 aliased private names resolve to the shared function object
- stop hook: `py -3.11 -I -S bug_hunt_continue.py` exited 1 with ModuleNotFoundError before MC-T6;
  it prints {} and exits 0 after
- modules with their own UTF-16 handling: 40 before, 11 after (SC-002)
- package lines: 64,541 before, 64,066 after
- full suite before: 3788 passed, 0 failed
- full suite after: 3855 passed, 0 failed (67 new tests), 845.59s (SC-003)
- not run, because they write state shared with other lanes: impact-sync-maps, wiring-audit record
- nothing committed

2026-12-07 — Phase 2 (MC-T9, MC-T9a, MC-T10, MC-T10a)
- before any edit: each move classified on 469 byte samples, old reader against planned reader
  read_text_utf8_first -> read_text: 44 raised and are now read, 0 read and now raise
  read_text_bom_only -> read_text_lf: 44 raised and are now read, 70 different text, 0 now raise
  read_text_bom_only -> strict with LF (rejected): 58 read and now raise
- after the edits, snapshot against live tree, 505 samples per row, 57 rows:
  22 moved readers equal the planned result on every sample
  12 callers one level up: 0 gain a raise
  23 readers and checks that Phase 2 must not change: identical on every sample
- caller results that changed all move toward keeping a file:
  cl_migration._plugin_name: unread name was None (removable), is now the name or refused
  cartridge_pack._should_skip_source_map: manual flag in UTF-16 LE without a BOM is now seen
  cartridge_promote._target_writable: raised, now answers not writable
- 22 changed modules each import alone in a new interpreter: 0 failures
- 9 read-only commands on this repo, old code against new: output and exit code identical
  (agents-lint, impact-sync-maps --dry-run, spec-drift-check x3, roadmap-status, status,
  unified-verify, cl-runtime)
- negative control: 5 deliberate breaks of the shared reader in a copy, 5 caught by the tests
- ruff F and I on the 22 changed modules: 34 findings before, 34 after, 0 new
- modules with their own UTF-16 handling: 11 before, 5 after (SC-006)
- read policies in text_files: 5 before, 3 after (SC-005)
- package lines: 64,066 before, 63,967 after
- limit checked: tasks.md saved as UTF-16 BE without a BOM. _has_open_task answered open before
  and no open task after. assess_implementation_readiness reports not ready both times
- full suite before Phase 2: 3855 passed, 0 failed
- full suite after: 3911 passed, 0 failed (56 more tests), 854.53s (SC-005)
- not run, because they write state shared with other lanes: impact-sync-maps, wiring-audit record
- nothing committed

2026-12-07 — Phase 3 (MC-T11, MC-T12, MC-T12a)
- before any edit: each move classified on 537 samples, old function against planned function
  14 of the 15 moves: 0 samples go from a result to a raise
  cartridge_adapt layer map, first plan: 2 samples would newly raise (a list as layer_map, in a
  manifest with a BOM or in UTF-16). Plan changed to add the guard; measured again: 0
- loop 1, static: package compiles; no reference left to a removed name; line ends of the 15
  changed files kept; ruff F and I on the package: 118 findings before, 118 after
  found and fixed: an unused `import json` left in cartridge_adapt; two stale rows in the Phase 2
  wiring test; the three-policies test now names the two loaders
- loop 2, behavior: snapshot against live tree, 20 rows, 537 samples each
  15 moved functions equal the planned result on every sample; 0 gain a raise
  5 that must not change (2 raising loaders, the manual-flag check, both launcher install
  resolvers): identical
- loop 3, whole program: 16 modules each import alone in a new interpreter
  `import hive_planner.config` does not load the launcher
  16 read-only commands on this repo, old code against new: output and exit code identical
  (the 9 of Phase 2, wiring-audit check x2, implementation-loop status x2, bug-hunt --print,
  ground-truth-on-mine --print, graph status); no file in the working tree changed
  negative control: 12 deliberate breaks in a copy, 12 caught by the tests
- JSON-object loaders with their own read, parse, and type check: 11 before, 0 after (SC-007)
- the 15 changed source files: 14,225 lines before, 14,155 after
- full suite before Phase 3: 3911 passed, 0 failed
- full suite after: 3976 passed, 0 failed (65 more tests), 854.64s (SC-007)
- not run, because they write state shared with other lanes: impact-sync-maps, wiring-audit record
- nothing committed

2026-12-07 — Phase 4 (MC-T13, MC-T13a, MC-T14)
- survey before the split, 35 branches of cli.main:
  names of main that a branch reads: args, paths, root only (mcp-serve: none)
  branches that can run off their end: 0; that bind a name another branch reads: 0
  strings that span lines: 0; comments between branches: 0
- the split script writes nothing unless its proofs hold: 35 handler bodies, 0 differ from their
  branch as a syntax tree; 239 parser statements, same tree; the 5 statements main keeps, same
  tree; 9 of 9 comments kept; 942 of 942 string literals kept
- main: 2,001 lines before, 30 after. cli.py: 2,044 lines before, 2,130 after
- loop 1, static: package compiles; cli.py keeps LF line ends; ruff F and I on cli.py:
  11 findings before, 10 after, 0 new
- loop 2, behavior: a second script, independent of the first, compares the snapshot with the
  live file: 0 of 35 handlers differ, as trees and as regenerated source
  `--help` for the program, 35 commands and 40 sub-commands, and 59 wrong invocations:
  135 compared, old tree against new, 0 different in output or exit code
- loop 3, whole program: cli, __main__, frozen_entry, mcp_server each import alone
  19 read-only commands on this repo, old code against new: 18 identical in output and exit code
  ocr-status differed, because it looks for Tesseract beside the package folder and the old
  code ran from a snapshot folder. Old and new both run from a snapshot folder: identical
  no file in the working tree changed
  negative control: 8 deliberate breaks of the dispatch in a copy, 8 caught by the tests
- layout proposal: 22 voice_* modules (12,340 lines) and launcher/app.py (one class, 326
  methods, 8,894 lines) measured; layout, alias step, and gates written. No file moved
- cli.py held 87 uncommitted lines from other lanes before the split. The same script splits
  the last committed cli.py with the same proofs, so the split can be committed apart from them
- full suite before Phase 4: 3976 passed, 0 failed
- full suite after, run 1: 4015 passed, 2 failed. Run 2: 4016 passed, 1 failed
  test_voice_record_clip::test_clip_stats_reports_peak_and_flags_silence failed in both runs
  it also fails alone on the committed code, 5 times in 25: two clips saved on one clock tick
  got one file name (spec R8). Fixed in scripts/voice_record_clip.save_clip, with a test;
  0 failures in 25 runs after; the old script fails the new test
  test_voice_bot_review_fixes::test_prompt_timeout_does_not_block_the_next_task failed in run 1
  only. It gives a task 0.4 s under a full run and passes alone 3 times in 3. Not changed:
  the file holds another lane's uncommitted work
- full suite after the clip fix: 4018 passed, 0 failed (42 more tests), 842.62s (SC-008)
- not run, because they write state shared with other lanes: impact-sync-maps, wiring-audit record
- nothing committed

2026-12-07 - MC-T9c (one link check, spec R9)
- operator decision: a scan stays on this device. map_sync and source4s now use fs_links.is_reparse_dir
- fs_links holds one check and walk_files; is_link_dir, reparse_tag, has_reparse_attribute are removed
- this repo: 0 reparse folders among 60 scanned; discover_src_modules listed 115 modules before and after
- old against new on the same trees: the only differences are the intended ones (a cloud placeholder
  sub-folder is not entered; the folder a scan starts from is always read)
- 5 read-only commands identical before and after
- negative control: a scanner that brings its own check fails the alias-identity tests
- loop 1 found one new I001 in tests/test_fs_links.py (blank lines after imports); fixed
- full suite, with the resize change of the same day: 4066 passed, 0 failed, 863.41s
- nothing committed
```
