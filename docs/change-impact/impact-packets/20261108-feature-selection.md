# Impact packet — Feature selection in the Features dialog

**Date:** 2026-11-08  
**Spec:** `docs/specs/hive-desktop-v1/spec.md` Home

## Change

Selecting a feature in the Home **Features** dialog now promotes that lane to
the first active feature while preserving other listed lanes. Creating a lane
and then selecting it follows the same path.

## Primary

- `src/hive_planner/spec_drift.py`
- `src/hive_planner/launcher/app.py`

## Secondary

- `AGENTS.md` active-feature parsing and downstream implementation-loop feature resolution

## Tests

- `tests/test_spec_drift.py`
- `tests/test_launcher.py` (launcher regression suite; unrelated pre-existing failures remain)
