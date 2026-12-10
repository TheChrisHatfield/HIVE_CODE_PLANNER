# Impact packet: mic talk without an open project (2026-11-17)

**Feature:** Voice_Bot
**Hooks:** `change.impact`, `change.validation`, `integration.wiring_audit`
**Spec:** R37 mic without an open project. T042 stays open.

## Change

The launcher mic button no longer requires `active_project`. Prestart uses the same config fallback (open project, else Hive checkout `.hive/voice-bot/config.json`, else R21 defaults). Bridge autostart is skipped with no project. Hang-up stops a live Moshi call and reports `call_ended` instead of `no_project`. Typed submit, Settings, and spoken-task WAV still refuse `no_project`.

## Directly affected tests

- `tests/test_voice_panel_controller.py`
- `tests/test_voice_moshi_prestart.py`
