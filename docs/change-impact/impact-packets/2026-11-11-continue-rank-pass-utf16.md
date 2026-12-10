# Impact packet — continue hook UTF-16 rank-pass

**Primary:** `src/hive_planner/bug_hunt_continue.py` (`_queue_has_candidate`)

**Tests:** `tests/test_bug_hunt_continue_source.py`

**Change:** Queue presence for stop/recovery uses the same UTF-16-safe reader as `continue.json`. A UTF-16 `rank-pass.json` no longer looks empty, which had stopped the hunt after two empties even when qualifying files remained.
