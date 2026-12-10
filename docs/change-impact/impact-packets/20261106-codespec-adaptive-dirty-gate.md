# Impact packet — CodeSpec adaptive dirty gate

**Date:** 2026-11-06  
**Hook:** `change.impact`, `spec.flow`, `change.validation`  
**Change:** Classify dirty paths by active-spec scope and deterministic confidence before CodeSpec start.

## Primary

- `src/hive_planner/implementation_loop.py`
- `src/hive_planner/launcher/app.py`
- `docs/specs/implementation-loop/spec.md`

## Secondary

- `tests/test_implementation_loop_coordinator.py`
- `tests/test_launcher.py`

## Behavior

- Feature-scoped paths always pass the scope gate.
- Documentation-only outside paths auto-start at medium confidence.
- Outside executable, test, configuration, hook, or package paths remain low confidence and require explicit approval.
- Root `AGENTS.md` is hard-risk (spec R13): it is never auto-approved by the preflight and blocks start at `low` until `--allow-dirty`. Commit still refuses while it is dirty.

## Wiring audit

- Chain: `run_project_implementation_loop_start` → `coordinator_start` → `_assess_dirty_scope` → `_is_start_blocking_dirty` → `dirty_auto_start` / `dirty_confidence_tier` on the report.
- Gap fixed: root AGENTS.md passed through the passing-preflight branch (spec violation). Removed the dead commit-gated reason branch.
- Preflight is a four-loop cascade (`DIRTY_PREFLIGHT_LOOP_COUNT` = 4, `DIRTY_PREFLIGHT_PAUSE_SECONDS` = 9). Each loop is one neuron that runs `build` (or `test:quick`) and fires the next loop only on pass. Any failure stops fail-closed; an unresolved command stops at loop 1 with no pause. A failed preflight stays `low`.
- Interface impact: `start` may now take roughly 27 seconds longer when unrelated dirt reaches the preflight (3 pauses), plus up to four check runs.
- Feature-id grammar is one shared pattern (`config.FEATURE_ID_RE`) used by the launcher and `implementation_loop._validate_feature_id`. The two `invalid_feature` launcher failures came from the uncommitted loosening of that grammar, not from pre-existing state. They passed on clean HEAD.
- Validation: `tests/test_implementation_loop_coordinator.py`, `tests/test_implementation_loop.py`, `tests/test_launcher.py`, `tests/test_security_validation.py`, `tests/test_spec_drift.py` (557 pass).
- Baseline isolation continues to exclude pre-existing product files from the task commit.

## Validation

- Coordinator gate tests
- Controls summary test
- Implementation-loop spec drift
- Bug-hunt spec drift
- Linter and `git diff --check`

## Review addendum — 2026-11-09

- Superseded: the 2026-11-06 notes that root `AGENTS.md` is hard-risk and that executable dirt is low by default. Current decision: root `AGENTS.md` is documentation-class (medium, no preflight); R13 governs infrastructure and executable dirt.
- Gap fixed: `_assess_dirty_scope` classified `.cursor/**` and `.github/**` markdown as documentation and skipped the preflight. Infrastructure paths are now always `risky`, so the four-loop cascade runs for them.
- Regression: `test_start_blocks_infrastructure_markdown_when_preflight_fails`; `test_start_auto_allows_unrelated_agent_configuration_after_preflight` now asserts the 9-second pauses.
- Test runtime: tests that run the real preflight patch `time.sleep` (previously two tests slept ~29 seconds each).
- Validation: `tests/test_implementation_loop_coordinator.py` + `tests/test_implementation_loop.py` (141 passed); `tests/test_launcher.py -k implementation_loop` (12 passed).
- Open: T031 stays unchecked in `tasks.md` until the wiring audit and loop check run.
