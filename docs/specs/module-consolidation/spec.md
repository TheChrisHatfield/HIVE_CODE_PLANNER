# Spec: module-consolidation

**Hook:** `spec.flow`, `change.validation`, `integration.wiring_audit`  
**Status:** draft  
**Created:** 2026-12-07  
**Delta:** [module-consolidation.md](../../delta/20_micro/module-consolidation.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

1. [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) — hook `planning.rosetta`
2. Follow **UNLOCKS**: `spec.flow`, `change.validation`
3. This feature — hook `spec.flow`:
   - **Feature id:** `module-consolidation`
   - Delta micro: [`module-consolidation.md`](../../delta/20_micro/module-consolidation.md)
   - Plan: [`plan.md`](./plan.md)
   - Tasks: [`tasks.md`](./tasks.md)

## What

The package grew one bug fix at a time. Each fix added a private helper to the module it touched. The same helper now exists in many modules, in versions that differ slightly. A decode bug fixed in one module stays open in the others.

This feature gives each helper family one home, moves every caller to it, and adds a test that fails when a copy comes back.

Measured on 2026-12-07 with an AST scan of `src/hive_planner` (115 modules, about 65,000 lines):

| Family | Modules holding a copy | Distinct behaviors |
|--------|------------------------|--------------------|
| Tolerant text read (UTF-8, UTF-8 with BOM, UTF-16) | 40 | 5 shared policies, 8 one-offs |
| Symlink or junction check (`_is_reparse_dir`) | 8 | 2 |
| Windows reparse tag reader (43 lines) | 2 | 1 |
| File walker that does not re-enter a junction | 3 | 1 |
| hooks.json plain-UTF-8 check | 2 | 1 |
| UTC timestamp and short id (voice modules) | 3 and 2 | 1 |
| Bullet normalize and memory tag patterns | 2 and 3 | 1 |

Functions with an identical body in two or more modules, methods and nested functions included: 21 groups, about 470 lines. Copy-paste is under 1% of the package. The larger cost is the 40 separate text readers, because a reader fixed in one module is still wrong in the next.

## Layers

| Layer | This feature |
|-------|--------------|
| Holistic | One fix reaches every caller. The package stays small enough to hold in view. |
| Macro | Two shared helper modules. Callers import them under the private name they already use. |
| Micro | Policy functions, the adoption list, the standalone exemption, and the guard test. |

## Requirements

### R1 — One home per helper family

- `src/hive_planner/text_files.py` owns tolerant text decoding.
- `src/hive_planner/fs_links.py` owns the symlink and junction checks, the reparse tag reader, and the junction-safe file walker.
- A module that needs a helper imports it under the private name it already uses, for example `from hive_planner.text_files import read_text as _read_json_text`. This is the pattern `pid_check` set. Call sites inside the module do not change. A private name that another module imports (`agents_memory._read_text`, `spec_drift._read_text`) still resolves.
- A helper used by one family only stays in the module that owns the family. The other modules import it from there. `voice_bot` owns `_utc_now` and `_new_id`. `memory_routing` owns `_normalize_bullet_text` and the three memory tag patterns.

### R2 — Phase 1 changes no behavior

Each shared function returns and raises what the copies it replaces returned and raised, for every input. The policies differ on purpose, so Phase 1 keeps all five. R5 then merges them; the tables below record Phase 1.

| Function | Copies replaced | Contract |
|----------|-----------------|----------|
| `read_text` | 7 | UTF-16 with a BOM. UTF-16 LE without a BOM, detected by a NUL byte. Otherwise UTF-8 with or without a BOM. Newlines are not changed. |
| `read_text_lf` | 5 | Same decode. `\r\n` and `\r` become `\n`. |
| `read_text_utf8_first` | 5 | Decodes as UTF-8 first. Bytes that are not valid UTF-8 raise, even when they are valid UTF-16 LE without a BOM. |
| `read_text_strict` | 3 | Same as `read_text`, but raises `UnicodeError` when the UTF-16 LE decode still holds a NUL. The caller leaves the file on disk. |
| `read_text_bom_only` | 10 | UTF-8 read with universal newlines. UTF-16 only with a BOM. UTF-16 LE without a BOM comes back with a NUL between characters. Other bytes raise. |

| Function | Copies replaced | Contract |
|----------|-----------------|----------|
| `is_reparse_dir` | 6 | True for a symlink or any path with the Windows reparse attribute. A cloud placeholder folder counts. |
| `is_link_dir` | 2 | True for a symlink, a mount point, or an unreadable tag. A cloud placeholder folder does not count, so it is walked. |
| `walk_files` | 3 | Files under a root. Takes the directory check as an argument. A junction back into the tree is not walked twice. |

### R3 — Standalone files keep their own copies

Some files are copied into other projects and run there without the package.

- `agnostic_loop.py`, `bug_hunt_continue.py`, and `sandbox_rank_detect.py`. These are the three source files shipped as data in `packaging/hive_planner_portable.spec`.
- Everything under `vendor_templates/` and `bootstrap_templates/`.
- `scripts/sandbox_rank_detect.py` stays byte-identical to the package file. An existing test holds that.

A standalone file does not import `hive_planner` at module top level. On 2026-12-07 the working tree's `bug_hunt_continue.py` imported `hive_planner.pid_check` at the top. In a project where the package is not importable, which includes every project driven by the portable build, that stop hook exited with a traceback and printed no JSON. Cursor reports that as a hook parse error. R3 puts the process check back in the hook as its own copy. A test keeps that copy identical to `pid_check.pid_alive`, the same way an existing test keeps `scripts/sandbox_rank_detect.py` identical to the package file.

### R4 — Guard test

`tests/test_module_consolidation.py` parses every module in `src/hive_planner`.

- It fails when two modules define a top-level function with the same parameter names and body. A body counts when it holds 3 or more statements after the docstring, nested ones included.
- The R3 files are exempt. Any other exemption is one named entry with a written reason.
- It fails when an R3 Python file imports `hive_planner` at module top level.
- It fails when the hook's `_pid_alive` body differs from `pid_check.pid_alive`.
- It fails when the R3 file list differs from the source files shipped as data in the portable spec.

### R5 — Phase 2 converges the text policies

Phase 1 left five read policies and eight one-off readers. Phase 2 leaves three policies over two decoders. This phase changes what some readers return. Each move below was measured first, on the same 469 byte samples, old reader against new.

| Function after Phase 2 | Contract |
|------------------------|----------|
| `read_text` | UTF-16 with a BOM. UTF-16 LE without a BOM, detected by a NUL byte. Otherwise UTF-8 with or without a BOM. Newlines are not changed. |
| `read_text_lf` | `read_text`, then `\r\n` and `\r` become `\n`. |
| `read_text_strict` | Same as `read_text`, but raises `UnicodeError` when the bytes hold a NUL and are not clean UTF-16 LE. Unchanged by Phase 2. |
| `decode_text_flagged` | The `read_text` decode on bytes. Also returns whether the bytes were UTF-16, for a caller that rewrites the file as UTF-8. |

`read_text_utf8_first` and `read_text_bom_only` are removed.

**Decisions**

| Move | Decision | Samples that change | Read before, raises now |
|------|----------|---------------------|-------------------------|
| `read_text_utf8_first` (5 modules) → `read_text` | Yes | 44 raised and are now read | 0 |
| `read_text_bom_only` (10 modules) → `read_text_lf` | Yes | 44 raised and are now read. 70 return different text | 0 |
| `read_text_bom_only` → `read_text_strict` with `\n` newlines | No | — | 58 |
| One-off readers (8) → a shared policy | Yes, per site below | Per site below | 0 |
| `is_reparse_dir` (6 modules) → `is_link_dir` | No. Operator decision, 2026-12-07 | — | — |
| `is_link_dir` (2 modules) → `is_reparse_dir` | Yes. Operator decision, 2026-12-07 (R9) | A cloud placeholder folder is no longer entered | 0 |

- The strict target was the first recommendation. It is rejected. 14 of the 23 calls on `read_text_bom_only` do not catch a decode error in the same function. On the strict reader 58 samples that were read before raise at those calls. Every one is bytes that hold a NUL and are not UTF-16 LE. On `read_text_lf` no sample does that.
- The 70 samples that return different text on `read_text_lf` are two kinds. UTF-16 LE without a BOM now decodes; it came back with a NUL between characters. UTF-16 with a BOM now has `\n` newlines; UTF-8 already did.
- `is_reparse_dir` stays. The operator decided on 2026-12-07 that a scan stays local and does not enter a cloud placeholder folder. Walking one can make the sync client download its files. Both checks already live in `fs_links`, so nothing is copied.
- `map_sync` and `source4s` are the other way round. They use `is_link_dir` and enter a cloud placeholder folder, on purpose, since commits 213d144 and a7d862e, so that a project kept in a synced folder still lists its modules and reference files. The operator decided on 2026-12-07 that these two stay local as well (R9).

**One-off readers**

| Reader | Now | What changes |
|--------|-----|--------------|
| `bug_hunt._read_overlay_text` | `read_text_lf` | A UTF-8 overlay saved with `\r\n` is read with `\n`. UTF-16 already was. |
| `cartridge_adapt._read_markdown` | `read_text_lf`, or `None` when unreadable | UTF-16 LE without a BOM is read. A UTF-16 file cut mid-character returns `None`; it raised out of the import. |
| `memory_routing._read_candidates` | `read_text_lf`, or `ValueError` when unreadable | UTF-16 LE without a BOM is read. A UTF-16 file with a BOM is read with `\n` newlines. |
| `vendor_sync._read_json_text` | `read_text_lf` | UTF-16 LE without a BOM is read. Bytes that are neither encoding raise `UnicodeDecodeError`; some were decoded as UTF-16 into wrong characters. All four calls catch `UnicodeError`. |
| `graph_store._decode_store_bytes` | `decode_text_flagged` | A UTF-16 LE store without a BOM that holds a non-ASCII character is read and rewritten as UTF-8. It refused the append. |
| `launcher/service._read_workspace_text` | `read_text`, or `None` when unreadable | UTF-16 LE without a BOM that holds a non-ASCII character is read. Undecodable bytes return `None`; they returned an empty string. The one caller returns no folders for both. |
| `launcher/service._load_json_object` | `decode_text_flagged` | UTF-16 LE JSON without a BOM is read and rewritten as UTF-8. It returned `None`. |
| `launcher/popup_placement._read_points` | `read_text` | UTF-16 LE JSON without a BOM is read. |

**Limits that stay**

- UTF-16 BE without a BOM is decoded as UTF-16 LE and comes back as wrong characters. Every NUL-aware reader already did this for ASCII text. The moves above extend it to non-ASCII text, which raised before. A caller that parses JSON or looks for a heading still finds nothing.
- One caller answers differently for such a file. `implementation_loop._has_open_task` treated a read that raised as "a task is open". It now reads wrong characters and finds no open task. The feature is still not reported complete: the same text has no wiring-audit checklist, and that gap blocks it. Measured with a `tasks.md` saved again as UTF-16 BE without a BOM, before and after.
- Two decoders remain: `decode_text` and `decode_text_strict`. Merging them either loosens the 3 modules on the strict one or adds a raise to the 33 on the other. Not planned.
- `launcher/mcp_servers` and `vendor_sync._read_cursor_json_text` do not read UTF-16. They refuse it with a message, because Cursor cannot load it. They stay.
- `launcher/service._load_json_object` writes the file when it was UTF-16. That write is not guarded, as before. It now also runs for UTF-16 LE without a BOM.

### R6 — Phase 3: one JSON-object loader, one installer root resolver, one overlay reader

Eleven functions in ten modules each read "a JSON object from a file, or nothing". Two installer modules each carry the same root resolver and the same overlay reader. Phase 3 gives each of the three a single home.

| Shared function | Home | Contract |
|-----------------|------|----------|
| `read_json_object(path)` | `text_files` | The JSON object saved at the path. `None` when the file is missing, is a folder, cannot be decoded, is not JSON, is nested too deep to parse, or holds a JSON value that is not an object. Reads with `read_text`. Never raises for a bad file. |
| `read_overlay_block(path)` | `text_files` | An optional overlay file as a block for a rendered prompt: its text, stripped, between two line feeds. An empty string when the file is missing, empty, or unreadable. Reads with `read_text_lf`. |
| `resolve_project_dir(root, error)` | `config` | The folder that receives installed files. A `.code-workspace` file resolves to its first folder on disk. Raises `error` when that folder is missing or the path is not a folder. |

Each move was measured first on 537 samples (the Phase 2 byte samples, JSON documents in six encodings, a missing file, and a folder at the path).

| Function | Now | Samples that change | Returned before, raises now |
|----------|-----|---------------------|-----------------------------|
| `implementation_loop._read_json` | `read_json_object` | 0 | 0 |
| `cl_runtime.read_cl_runtime_manifest` | `read_json_object` | 5 | 0 |
| `vendor_sync.read_project_pins` | `read_json_object` | 5 | 0 |
| `wiring_audit._load_attestation` | `read_json_object` | 5 | 0 |
| `launcher/cursor_chat_delivery._read_json_object` | `read_json_object` | 5 | 0 |
| `emitter._load_cartridge_manifest` | `read_json_object`, or `{}` | 5 | 0 |
| `indexer._load_json_list` | `read_json_object`, then the list under the key | 5 | 0 |
| `launcher/inspect_ring.load_build_stamp` | `read_json_object` | 25 | 0 |
| `launcher/inspect_ring.load_saved_trace` | `read_json_object` | 25 | 0 |
| `ci_handoff._loop_feature` | `read_json_object`, then the feature | 17 | 0 |
| `cartridge_adapt._load_manifest_layer_map` | `read_json_object`, then the layer map | 347 | 0 |
| `bug_hunt._read_repo_overlay`, `ground_truth_mine._read_repo_overlay` | `read_overlay_block` | 0 | 0 |
| `bug_hunt.resolve_bug_hunt_root`, `ground_truth_mine.resolve_ground_truth_root` | `resolve_project_dir` | 0 of 12 inputs | 0 |

What the changed samples are:

- **5 of them, in every row that has them:** JSON nested thousands of levels deep. The parse raised `RecursionError` out of a function whose contract is "or nothing". It now returns nothing.
- **`inspect_ring` and `ci_handoff`:** these three read UTF-8 only. A file with a BOM or saved as UTF-16 returned nothing. It is now read. For `ci_handoff._loop_feature` this is the loop's own `state.json`, which `implementation_loop` already reads the tolerant way; the two now agree on which feature the loop is working on.
- **`launcher/cursor_chat_delivery`:** it decoded with the strict decoder. For a JSON object the two decoders give the same answer on every sample, because a NUL cannot appear in JSON text.
- **`cartridge_adapt._load_manifest_layer_map`:** it read UTF-8 only and caught only a JSON error. A manifest that was not plain UTF-8 raised `UnicodeDecodeError` out of the cartridge import (338 samples). It is now read, or skipped when it is not text. Three manifests saved with a BOM or as UTF-16 were skipped and are now read. One nested too deep raised `RecursionError`. The other 5 are the defect below.

**A defect found by the measurement, fixed in the same move.** A manifest that is valid JSON but not an object (a list, a number, a string, `null`), or whose `layer_map` is not an object, raised `AttributeError` out of the cartridge import (5 samples). With the shared loader the `layer_map` crash would also have reached manifests saved with a BOM or as UTF-16, which were skipped before. `_load_manifest_layer_map` now returns no mapping in each of those cases.

**Removed as dead:** `cartridge_adapt._load_manifest`. Its one call discarded the result. Its only effect was the `UnicodeDecodeError` above.

**One inline copy inside a module:** `launcher/service.run_project_bug_hunt_install` resolved the project folder with its own copy of `linked_install_directory`, same steps and same three messages. It now calls it, like the 23 other install entries in that file.

**Not moved, and why:**

- Loaders that raise a named error for a bad file: `implementation_loop._read_existing_json_object`, `vendor_sync.load_manifest`, `graph_store.load_manifest`. The caller needs to tell "not JSON" from "not an object".
- `launcher/service._load_json_object`. It rewrites a UTF-16 file as UTF-8.
- `browser_ext._manifest_name`. A browser extension manifest is UTF-8 by rule, and the browser refuses any other.
- The state readers in `bug_hunt` and the `voice_*` modules. Each returns its own type with its own fallback, and those modules belong to active lanes.
- `_write_if_needed` in `bug_hunt` and `ground_truth_mine`. The names match. The behavior does not: one compares before it writes.

### R7 — Phase 4: structure

**`cli.main` becomes one function per command (MC-T13).** `cli.main` is one 2,001-line function: about 770 lines that build the argument parser, then 35 `if args.command == ...` branches.

- `_build_parser()` holds the parser statements, in the same order.
- Each branch becomes `_cmd_<command>(args, paths, root)`, with the branch body moved as it is. Measured before the split: the 34 branches that run after root resolution read only those three names from `main`. `mcp-serve` reads none, so `_cmd_mcp_serve()` takes none.
- `main` parses, runs `mcp-serve` before it resolves the root (as before), resolves the root, and returns what the handler in the `_COMMANDS` table returns. Measured before the split: every branch ends in a `return` or a `raise` on every path, so no branch ever reached the last `return 1`. That statement stays, for a command that has no handler.
- Also measured, because each would make the move inexact: no branch binds a name that another branch reads, no branch holds a string that spans lines, and no comment sits between two branches.
- No behavior change. Proof, in this order: the body of every handler is the same syntax tree as the branch it came from; the parser statements are the same syntax tree; the statements `main` keeps are the same syntax tree; no comment and no string literal is lost or altered; `--help` for the program and for every command and sub-command prints the same text; the read-only commands print the same output on this repo; the full suite passes.

**Package layout is proposed, not moved (MC-T14).** `launcher/app.py` is 9,083 lines, of which one class is 8,894. Twenty-two `voice_*` modules (12,340 lines) sit flat in the package. The proposal is `layout-proposal.md` beside this spec. No file moves in this feature while the working tree holds uncommitted work from other lanes: a move changes the path in every active lane's File targets table, in every test that patches the module by name, and in the portable build spec, and those lanes cannot hand off until all of that lands in one change.

### R8 — A defect found by the standard check

The full suite after Phase 4 failed on `tests/test_voice_record_clip.py`, a file this feature does not touch. The test also failed alone, 5 times in 25, on the committed code.

- **Cause.** `scripts/voice_record_clip.save_clip` names a clip by the clock, to the microsecond, and its docstring says it never overwrites. The Windows clock moves in steps of about a millisecond. Two clips saved inside one step got the same name, and the second replaced the first.
- **Fix.** `save_clip` opens the file so that a taken name is refused, and then uses the next free name: `clip-<stamp>-2.wav`. A clip saved alone keeps the name it had before.
- **Scope.** `scripts/` is out of scope for the consolidation. This one fix is in scope because the operator rule is to fix what a check loop finds.

### R9 — One link check: every scan stays local

Operator decision, 2026-12-07 (MC-T9c): a scan does not enter a cloud placeholder folder. Six scanners already worked that way. `map_sync` and `source4s` did not. They now use `is_reparse_dir` like the other six.

- **What changes.** A sub-folder that carries the Windows reparse attribute is not entered by `impact-sync-maps` or by Source4S. That covers a symlink, a junction, and a cloud placeholder folder (OneDrive and similar). Before, the first two were skipped and the third was entered.
- **What does not change.** The folder a scan starts from is always read. The check applies to the folders inside it. A project that is itself kept in a synced folder is still scanned at its root.
- **What this reverses.** Commits 213d144 and a7d862e, which entered a cloud folder so that it would contribute its modules and reference files. Their two tests now assert the opposite.
- **Cost, stated plainly.** In a project whose `src` or reference folders are cloud placeholders, `impact-sync-maps` lists no module from them and Source4S lists no file from them. Nothing is deleted. The files are not seen until the folder is kept on the device.
- **Measured on this repo.** 60 folders under `src`, `tests`, and `context-library/sources`: 0 carry the reparse attribute. 115 source modules are found before and after.
- **Removed.** `is_link_dir`, `reparse_tag`, and `has_reparse_attribute` have no caller left and are removed from `fs_links`. One check remains.

## Overlap with another feature

Phase 1 edits about 45 files. Several are File targets of active lanes: `implementation_loop.py`, `bug_hunt.py`, `launcher/service.py`, `spec_drift.py`, `voice_task.py`, `voice_bridge.py`. Every Phase 1 edit in those files replaces a private function with an import of the same name. Start through the implementation loop needs **Allow overlap**.

## Out of scope

- Moving, renaming, or splitting a module. Phase 4 splits one function inside `cli.py`; the file stays.
- `vendor/`, `code-improvements/`, `scripts/` probes, and the `.hive/bug-hunt/isolate/` snapshots.
- A change to what a reader returns, other than the moves decided in R5.
- A change to which folders a walker skips, other than R9.
- Helpers of one or two statements, such as `_note_refresh_unchanged`. An import cycle costs more than the two lines.

## Acceptance

- Given the package after Phase 1, the guard test finds no shared function body outside the exemptions.
- Given every byte sample in the comparison run, each shared function returns what the copy it replaced returned, or raises the same exception type. One message differs: the guide reader said "guide is not UTF-8 or UTF-16 text" and now says "file is not…". Its only caller discards the message.
- Given `bug_hunt_continue.py` run with no `hive_planner` on the path, it prints `{}` and exits 0.
- Given the full test suite, the set of failing tests is the same as before Phase 1.
- Given the same byte samples after Phase 2, no reader raises on a sample that it read before Phase 2.
- Given a file saved as UTF-16 LE without a BOM, every reader moved in R5 returns its text.
- Given the 537 samples after Phase 3, no loader raises on a sample that it returned for before Phase 3.
- Given `cli.py` after Phase 4, `--help` for the program, for every command, and for every sub-command prints what it printed before.

## User Scenarios & Testing

### User Story 1 - A decode bug is fixed once (Priority: P1)

A maintainer finds that a file saved by an editor as UTF-16 is misread. The fix goes into one function in `text_files.py`. Every module on that policy gets it.

**Acceptance Scenarios**:

1. **Given** seven modules that read JSON with `read_text`, **When** the function changes, **Then** all seven read the file the new way with no other edit.
2. **Given** a new module that pastes in its own copy of a shared reader, **When** the test suite runs, **Then** the guard test names both modules.

### User Story 2 - A copied hook still fails open (Priority: P1)

Bug hunt installs the stop hook into a project that does not have the package installed.

**Acceptance Scenarios**:

1. **Given** the hook file alone in a folder, **When** it runs with an empty stdin, **Then** stdout is `{}` and the exit code is 0.

## Success Criteria

- **SC-001**: By the R4 rule, function bodies shared by 2 or more non-exempt modules go from 11 groups (41 definitions) to 0, apart from 1 named exemption.
- **SC-002**: Modules that carry their own UTF-16 handling go from 40 to 11 or fewer. The remainder are the R3 files and the Phase 2 one-offs.
- **SC-003**: The full test suite has 0 new failures against the 2026-12-07 baseline.
- **SC-004**: The copied stop hook prints 1 JSON object when `hive_planner` cannot be imported.
- **SC-005**: Read policies in `text_files` go from 5 to 3. Samples that were read before Phase 2 and raise after: 0 of 469 for each move.
- **SC-006**: Modules that carry their own UTF-16 handling go from 11 to 5. Two are R3 files (`agnostic_loop.py`, `bug_hunt_continue.py`). Two refuse UTF-16 with a message (`launcher/mcp_servers`, `vendor_sync._read_cursor_json_text`). One encodes a PowerShell command (`voice_tts`). None of the five is a reader that another module could share.
- **SC-007**: Functions that load a JSON object with their own read, parse, and type check go from 11 to 0 among those listed in R6. Samples that returned before Phase 3 and raise after: 0 of 537 for each move.
- **SC-008**: `cli.main` goes from 2,001 lines to under 60 (measured after: 30). Handler bodies that differ from their branch as a syntax tree: 0 of 35.

## Assumptions

- The feature id matches the spec folder name.
- The working tree holds uncommitted work from other lanes. Phase 1 edits are small enough to review beside it.
- A private name with a leading underscore is not a public contract. Tests that patch a moved helper are updated to patch its new home.
