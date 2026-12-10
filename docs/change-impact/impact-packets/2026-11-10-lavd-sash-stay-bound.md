# Impact packet — lavd-resize-scheduler sash stays bound

**Primary:** `src/hive_planner/launcher/app.py` (`_place_projects_split_once`, `_apply_projects_split_sash`)

**Tests:** `tests/test_schedule_label_wrap.py`

**Spec:** Launcher `split_reposition` — `projects_split_sash_y` must run on later Configure events. Unbinding after the first `sash_place` left the sash at the first pixel Y.
