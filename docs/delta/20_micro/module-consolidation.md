# Feature Micro Brief: module-consolidation

**Hook:** `spec.flow`, `change.validation`, `integration.wiring_audit`  
**Status:** draft

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before coding from this brief.

- **Hooks:** `spec.flow`, `change.validation`, `integration.wiring_audit`
- **Spec Kit:** [`spec.md`](../../specs/module-consolidation/spec.md), [`plan.md`](../../specs/module-consolidation/plan.md), [`tasks.md`](../../specs/module-consolidation/tasks.md)

## Feature Name

Module consolidation — one home for each helper that the package copied from module to module.

## Scope

| In scope | Out of scope |
|----------|--------------|
| `text_files.py`: three read policies over two decoders | A change to which folders a walker skips (open row in spec R5) |
| `fs_links.py`: one link check, junction-safe walker. Every scan stays out of a cloud placeholder folder (spec R9) | Moving or renaming a module |
| Callers alias the shared helper to their existing private name | `vendor/`, `code-improvements/`, `.hive/bug-hunt/isolate/` |
| Phase 2: 15 modules and 8 one-off readers move onto the three policies (spec R5) | Merging the lenient and strict decoders |
| Phase 3: one JSON-object loader, one overlay reader, one installer root resolver (spec R6) | Loaders that raise a named error, or rewrite the file |
| Phase 4: `cli.main` split into one handler per command (spec R7) | Moving `voice_*` modules or splitting `launcher/app.py` (proposal only) |
| Standalone files keep their own copies; the stop hook owns its process check again | Single-statement helpers |
| Guard test that fails when a copy comes back | |

**Files:** `src/hive_planner/text_files.py`, `src/hive_planner/fs_links.py`, `tests/test_text_files.py`, `tests/test_text_policy_convergence.py`, `tests/test_shared_loaders.py`, `tests/test_cli_dispatch.py`, `tests/test_fs_links.py`, `tests/test_module_consolidation.py`, and the adopting modules in the plan's File targets table.

## Acceptance Criteria

- [x] No function body is shared by two non-exempt modules
- [x] Each shared function matches the copy it replaced on every byte sample
- [x] The copied stop hook prints `{}` when the package cannot be imported
- [x] The full suite has no new failure against the baseline
- [x] Phase 2: every moved reader returns what spec R5 says, on every byte sample
- [x] Phase 2: nothing that a reader or its caller returned before now raises
- [x] Phase 2: the full suite has no failure
- [x] Phase 3: every moved loader returns what spec R6 says, on every sample, and none gains a raise
- [x] Phase 3: the full suite has no failure
- [x] Phase 4: every handler body is the same syntax tree as its branch, and `--help` is unchanged for every command
- [x] Phase 4: the full suite has no failure

## Validation

```powershell
py -3.11 -m pytest tests/test_text_files.py tests/test_text_policy_convergence.py tests/test_shared_loaders.py tests/test_cli_dispatch.py tests/test_fs_links.py tests/test_module_consolidation.py -q
py -3.11 -m pytest -q
py -3.11 -m hive_planner spec-drift-check --feature module-consolidation
```
