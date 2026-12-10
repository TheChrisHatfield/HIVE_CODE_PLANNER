# Impact packet — sandbox unused-holdout file keys

**Primary:** `scripts/sandbox_rank_weights.py` (`unused_holdout_rows`)

**Tests:** `tests/test_sandbox_rank_weights.py`

**Change:** `--validate` holdout membership now uses the same path keys as `rows_outside_fit` (casefold, slash fold, drop first folder). A training file written with `/` no longer stays in the holdout when the later row uses `\\` or omits the repo folder.
