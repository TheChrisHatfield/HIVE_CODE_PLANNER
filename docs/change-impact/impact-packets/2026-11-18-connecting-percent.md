# Impact: Connecting percent on the Voice panel

**Date:** 2026-11-18
**Spec:** Voice_Bot listen gate / UX-1

## Why

A cold Moshi gate can sit on "Connecting..." for a minute. The operator cannot tell freeze from load.

## Primary

- `src/hive_planner/voice_connect_progress.py`
- `src/hive_planner/launcher/voice_panel.py`
- `src/hive_planner/launcher/voice_panel_controller.py`
- `src/hive_planner/launcher/app.py`
- `src/hive_planner/launcher/agent_control.py`
- `docs/specs/Voice_Bot/spec.md`

## Tests

- `tests/test_voice_connect_progress.py`
- `tests/test_voice_panel.py`
- `tests/test_voice_panel_task_watch.py` (Connecting... still matches)

## Live

Needs a portable rebuild. Does not rewrite G7. Does not close T042.
