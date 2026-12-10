# Impact packet — CL stop hook UTF-16 state

**Primary:** `src/hive_planner/vendor_templates/continual-learning/hooks/continual-learning-stop.py` (`_read_state_text`)

**Tests:** `tests/test_cl_stop_transcript.py`

**Change:** Continual-learning state JSON is read with the same UTF-16-without-BOM path as transcripts. A UTF-16 `continual-learning.json` no longer parses as NUL-padded UTF-8 and reset `turnsSinceLastRun` to 0.
