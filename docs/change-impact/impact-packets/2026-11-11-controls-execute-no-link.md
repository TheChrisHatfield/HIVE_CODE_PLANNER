# Impact packet — Controls Execute with no linked project

**Primary:** `src/hive_planner/launcher/app.py` (`_on_controls_execute`)

**Secondary:** none (handler only)

**Tests:** `tests/test_controls_execute_nolink.py`

**Spec:** `docs/specs/controls-execute/spec.md` US2 — a skipped submit must not keep a prior **sent** on the block. Execute with no active link now sets **failed** on that block.
