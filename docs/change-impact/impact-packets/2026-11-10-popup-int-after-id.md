# Impact packet — popup Destroy save with integer after ids

**Primary:** `src/hive_planner/launcher/popup_placement.py` (`_track_moves`)

**Tests:** `tests/test_popup_placement.py`

**Spec:** Same class as lavd sash unbind: a later event (Destroy / Configure) ignored the live listener when the token was not a string. Tk `after` ids may be ints.
