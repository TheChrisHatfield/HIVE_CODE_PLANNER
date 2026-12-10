# Impact packet — isolate commit new-file index

**Primary:** `src/hive_planner/bug_hunt.py` (`commit_isolated_fix`)

**Tests:** `tests/test_bug_hunt.py` (`test_commit_isolated_fix_adds_a_new_file_to_the_index`)

**Spec:** bug-hunt isolate commit must leave the real index matching HEAD for this fix's paths. `git update-index --cacheinfo` without `--add` refused new files, so the command returned failure after a successful commit.
