# Plan: module-consolidation

**Hook:** `spec.flow`, `change.validation`, `integration.wiring_audit`  
**Spec:** [spec.md](./spec.md)  
**Status:** draft

<!-- ROSETTA-NAV -->

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before editing this plan.

## Layer mapping

| Layer | Mapping |
|-------|---------|
| Holistic | One fix reaches every caller |
| Macro | `text_files.py` and `fs_links.py` hold the shared helpers. Callers alias them to the private name they already use |
| Micro | Three text policies over two decoders, two loaders built on them, one installer root resolver, two link checks, one walker, the standalone exemption, the guard test, one handler per command in `cli.py` |

## Approach

### Phase 1

Phase 1 is a pure extraction. No reader changes what it returns.

1. **Prove equivalence before deleting a copy.** A script imports each module's private helper and the new shared function, feeds both the same byte samples, and compares the result or the exception type. A copy is removed only after its row passes. The samples cover UTF-8, UTF-8 with a BOM, UTF-16 with either BOM, UTF-16 LE without a BOM (ASCII and non-ASCII), mixed newlines, an odd byte count, invalid UTF-8, and an empty file.
2. **Alias, do not rename.** The private definition is replaced by `from hive_planner.text_files import read_text as _read_json_text`. No call site inside the module changes. This keeps each diff to a few lines in files that other lanes have open.
3. **Keep the policies apart.** `read_text_utf8_first` and `read_text_bom_only` are weaker than `read_text`, but a caller may rely on the raise. Merging them is Phase 2, below.
4. **Move the test seam with the code.** `tests/test_map_sync.py` and `tests/test_source4s.py` patch `_has_reparse_attribute` and `_reparse_tag` on the module. Those two now live in `fs_links`, so the tests patch them there.
5. **Leave standalone files alone**, except `bug_hunt_continue.py`. It gets its own copy of the process check back, taken from `pid_check.pid_alive`, and a test holds the two bodies equal. A guarded import with a weaker fallback was considered and dropped: the fallback decides whether a lock is stolen, so it has to be the real check.
6. **Add the guard test last**, once the package is at zero, so it starts green and stays a ratchet.

### Phase 2

Phase 2 changes what some readers return (spec R5). It is done the same way round: measure, then move.

1. **Classify every sample before a move.** For each move a script runs the old reader and the planned one on the byte samples and sorts each sample into: same, different text, raised and now read, read and now raises. A move is made only when the last group is empty, because most calls do not catch a decode error.
2. **Pick the target by that table, not by name.** `read_text_bom_only` was first aimed at the strict reader. That put 58 samples in the last group, so it goes to `read_text_lf`, which puts none there.
3. **One decoder body.** `decode_text_flagged` holds the lenient decode and also returns whether the bytes were UTF-16. `decode_text` is its first value. `read_text_lf` is `read_text` plus `lf_newlines`. A caller that rewrites a UTF-16 file as UTF-8 uses the flag in place of its own detection.
4. **One-off readers keep their return shape.** A reader that returned `None` or raised `ValueError` for an unreadable file still does. Only the decode inside it is shared.
5. **Compare the tree before and after.** A second script dumps every moved reader, every reader that must not change, and twelve callers one level up, on the snapshot and on the live tree. The live result must equal the planned one, and no row may gain a raise.
6. **The link checks do not move in Phase 2.** `is_reparse_dir` and `is_link_dir` both stay (spec R5). After Phase 4 the operator decided that every scan stays local, so `is_link_dir` and its tag reader are removed (spec R9).

### Phase 3

Phase 3 gives three more shapes a single home (spec R6). Same order as Phase 2: measure, then move.

1. **Find the family by shape, not by name.** A scan lists every function that reads a file, parses JSON, and returns the object or a fallback. Eleven share the contract "the object, or nothing". Loaders that raise a named error, and the one that rewrites the file, are a different contract and stay.
2. **Classify every sample before a move.** Old function against planned function on 537 samples: the Phase 2 byte samples, eleven JSON documents in six encodings, a missing file, and a folder at the path. A move is made only when no sample goes from a result to a raise.
3. **Fix what the measurement finds in the same move.** The table for `cartridge_adapt` showed a crash on a manifest that is not an object. The shared loader would have widened it, so the guard goes in with the move and the planned result is measured again.
4. **The installer resolver takes the error class.** `bug_hunt` and `ground_truth_mine` raise their own error. `resolve_project_dir(root, error)` raises the class it is given, so each caller catches what it always caught. It lives in `config` and imports the launcher inside the function, so `config` still imports without the launcher.
5. **Compare the tree before and after**, as in Phase 2. The loaders that must not change are in the same run.

### Phase 4

Phase 4 changes structure only (spec R7).

1. **Survey before the split.** For each of the 35 branches of `cli.main`: which names of `main` it reads, whether it can run off its end, whether it binds a name another branch reads, whether a string spans lines. Each answer decides whether a plain move is exact.
2. **Split by script, and write nothing unless the proofs hold.** The script moves the text of each branch into `_cmd_<command>` and dedents it by one level. It then parses the result and compares each handler body, the parser statements, and the statements `main` keeps with the original, as syntax trees. It also compares the comments and the string literals.
3. **Compare the command line.** `--help` for the program, each command, and each sub-command, and a set of wrong invocations, old tree against new tree.
4. **Layout is a proposal.** `layout-proposal.md` holds the measured import graph and what a move would touch. No file moves.

## Risk

| Risk | Handling |
|------|----------|
| A shared function differs from one copy on a rare input | Step 1 compares every copy on every sample before removal. A control run confirms the samples tell the five policies apart |
| A test reads a module's source text for a decode literal | Full suite before and after; `bug_hunt_continue.py` keeps its inline reader |
| Import cycle from a new top-level import | `text_files` and `fs_links` import the standard library only |
| Portable build misses a new module | Both are imported statically, so PyInstaller finds them. No `hiddenimports` entry is needed |
| Edits land in files with uncommitted lane work | Each edit removes one private function and adds one import line. Nothing is committed by this feature |
| Phase 2: a caller treated "unreadable" as a safe default and now gets text | The caller comparison in step 5. Each changed result was read: none moves toward deleting or overwriting a file |
| Phase 2: a file that is not text now decodes as UTF-16 LE | Only bytes that hold a NUL and are valid UTF-16 LE. Random bytes almost always hold an unpaired surrogate and still raise |
| Phase 3: a loader that skipped a file now reads it, and its caller acts on the content | The file is the caller's own record in another encoding. The three callers that change (`inspect_ring` twice, `ci_handoff`) were read: each shows or checks what the record says |
| Phase 3: `config` gains an import of the launcher | The import is inside `resolve_project_dir`. A check confirms `import hive_planner.config` does not load the launcher |
| Phase 4: a moved branch reads a name that was a local of `main` | The survey lists every such name. The split script asserts the list is `args`, `paths`, `root` and stops otherwise |
| Phase 4: a dedent changes a string that spans lines | The script stops when a branch holds one. It also compares every string literal before and after |

## File targets

| File | Change |
|------|--------|
| `src/hive_planner/text_files.py` | New. Three read policies, `decode_text`, `decode_text_strict`, `decode_text_flagged`, `lf_newlines`, `is_plain_utf8`, `read_json_object`, `read_overlay_block` |
| `src/hive_planner/config.py` | `resolve_project_dir` (Phase 3) |
| `src/hive_planner/cli.py` | Phase 4: `_build_parser`, one `_cmd_<command>` per command, the `_COMMANDS` table, a small `main` |
| `src/hive_planner/fs_links.py` | New. `is_reparse_dir`, `walk_files`. `is_link_dir`, `reparse_tag`, and `has_reparse_attribute` were added in Phase 1 and removed by R9 |
| `src/hive_planner/ci_handoff.py` | `_read_text` → `read_text`; `_loop_feature` loads with `read_json_object` |
| `src/hive_planner/cl_runtime.py` | `_read_manifest_text` → `read_text`; `read_cl_runtime_manifest` loads with `read_json_object` |
| `src/hive_planner/embeddings.py` | `_read_json_text` → `read_text` |
| `src/hive_planner/emitter.py` | `_load_cartridge_manifest` loads with `read_json_object` |
| `src/hive_planner/impact.py` | `_read_packet_text` → `read_text` |
| `src/hive_planner/indexer.py` | `_load_json_list` loads with `read_json_object` |
| `src/hive_planner/source4s.py` | `_read_json_text` → `read_text`; link check and walker → `fs_links`; the link check is `is_reparse_dir` (R9) |
| `src/hive_planner/delta_emit.py` | `_read_text` → `read_text_lf` |
| `src/hive_planner/ground_truth_mine.py` | Root resolver → `config.resolve_project_dir`; overlay → `read_overlay_block` |
| `src/hive_planner/project_profile.py` | `_read_meta_text` → `read_text_lf` |
| `src/hive_planner/rosetta_eject.py` | `_read_text` → `read_text_lf` |
| `src/hive_planner/rosetta_nav.py` | `_read_text` → `read_text_lf` |
| `src/hive_planner/agent_handoff.py` | `_read_text` → `read_text_lf` |
| `src/hive_planner/agents_memory.py` | `_read_text` → `read_text_lf`; bullet normalize and tag patterns from `memory_routing` |
| `src/hive_planner/cartridge_pack.py` | `_read_json_text` → `read_text_lf` |
| `src/hive_planner/cartridge_promote.py` | `_read_text` → `read_text_lf` |
| `src/hive_planner/map_sync.py` | `_read_text` → `read_text_lf`; link check and walker → `fs_links`; the link check is `is_reparse_dir` (R9) |
| `src/hive_planner/translator.py` | `_read_text` → `read_text_lf` |
| `src/hive_planner/wiring_audit.py` | `_load_attestation` → `read_json_object` |
| `src/hive_planner/normalizers/csv.py` | `_read_text` → `read_text_lf` |
| `src/hive_planner/normalizers/html.py` | `_read_text` → `read_text_lf` |
| `src/hive_planner/normalizers/text.py` | `_read_text` → `read_text_lf` |
| `src/hive_planner/bootstrap.py` | `_read_hooks_json_text` → `read_text`; `_hooks_json_is_plain_utf8` → `is_plain_utf8` |
| `src/hive_planner/bug_hunt.py` | `_read_hooks_json_text` → `read_text`; `_hooks_json_is_plain_utf8` → `is_plain_utf8`; root resolver → `config.resolve_project_dir`; overlay → `read_overlay_block` |
| `src/hive_planner/implementation_loop.py` | `_read_text` → `read_text`; `_read_json` → `read_json_object` |
| `src/hive_planner/cl_migration.py` | `_plugin_manifest_text` → `read_text` |
| `src/hive_planner/launcher/config.py` | `_read_json_text` → `read_text` |
| `src/hive_planner/spec_drift.py` | `_read_text` → `read_text_strict`; tag patterns from `memory_routing` |
| `src/hive_planner/launcher/user_guide.py` | `_read_guide_text` → `read_text_strict` |
| `src/hive_planner/launcher/cursor_chat_delivery.py` | `_decode_saved_text` → `decode_text_strict`; `_read_json_object` → `read_json_object` |
| `src/hive_planner/launcher/inspect_ring.py` | `load_build_stamp` and `load_saved_trace` load with `read_json_object` |
| `src/hive_planner/call_graph.py` | `_is_reparse_dir` → `is_reparse_dir` |
| `src/hive_planner/cartridge_adapt.py` | `_is_reparse_dir` → `is_reparse_dir`; `_read_markdown` reads with `read_text_lf`; `_load_manifest_layer_map` loads with `read_json_object`; `_load_manifest` removed |
| `src/hive_planner/discovery.py` | `_is_reparse_dir` → `is_reparse_dir` |
| `src/hive_planner/ocr_runtime.py` | `_is_reparse_dir` → `is_reparse_dir` |
| `src/hive_planner/vendor_sync.py` | `_is_reparse_dir` → `is_reparse_dir`; `_read_json_text` → `read_text_lf`; `read_project_pins` loads with `read_json_object` |
| `src/hive_planner/launcher/service.py` | `_is_reparse_dir` → `is_reparse_dir`; cartridge walker → `walk_files`; `_read_workspace_text` reads with `read_text`; `_load_json_object` decodes with `decode_text_flagged`; `run_project_bug_hunt_install` calls `linked_install_directory` |
| `src/hive_planner/launcher/popup_placement.py` | `_read_points` reads with `read_text` |
| `src/hive_planner/memory_routing.py` | `_read_candidates` reads with `read_text_lf` |
| `src/hive_planner/graph_store.py` | `_decode_store_bytes` → `decode_text_flagged` |
| `src/hive_planner/voice_bridge.py` | `_utc_now` from `voice_bot` |
| `src/hive_planner/voice_task.py` | `_now` and `_new_id` from `voice_bot` |
| `src/hive_planner/bug_hunt_continue.py` | Own copy of the process check; no top-level package import (R3) |
| `scripts/voice_record_clip.py` | `save_clip` no longer overwrites a clip saved on the same clock tick (spec R8) |
| `tests/test_voice_record_clip.py` | One test for two clips on the same clock tick |
| `tests/test_text_files.py` | New. One test per policy |
| `tests/test_text_policy_convergence.py` | New. One test per file that a moved reader misread, refused, or raised on |
| `tests/test_shared_loaders.py` | New. The two loaders, the root resolver, and one test per file that an adopter skipped or crashed on |
| `tests/test_cli_dispatch.py` | New. Every command has a handler; `main` stays small |
| `tests/test_fs_links.py` | New. Link checks and walker |
| `tests/test_module_consolidation.py` | New. Guard test (R4) and the stop-hook fail-open test |
| `tests/test_map_sync.py` | A cloud placeholder folder is not entered (R9) |
| `tests/test_source4s.py` | A cloud placeholder folder is not entered (R9) |

## Standard check after a code change

Operator rule, 2026-12-07. It applies to every phase of this feature.

After a code change, run at least three check loops. Pause 2 seconds between loops. Fix what a loop finds, then run the loops again from the first one. Go on to the next phase only when all three are clean.

| Loop | Checks |
|------|--------|
| 1. Static | Every package file compiles. No reference to a removed name. Line endings of each changed file are kept. Lint findings before and after are the same set |
| 2. Behavior | The code before and the code after, on the same inputs. Nothing that returned before raises now. What must not change is identical |
| 3. Whole program | Each changed module imports alone in a new interpreter. Read-only commands on this repo give the same output before and after. A deliberate break is caught by the tests. The full suite passes |

## Validation

```powershell
py -3.11 -m pytest tests/test_text_files.py tests/test_text_policy_convergence.py tests/test_shared_loaders.py tests/test_cli_dispatch.py tests/test_fs_links.py tests/test_module_consolidation.py -q
py -3.11 -m pytest -q
py -3.11 -m hive_planner spec-drift-check --feature module-consolidation
```
