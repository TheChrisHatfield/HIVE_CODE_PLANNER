# Impact packet: mic gate `moshi_unavailable` blocked q8 autostart (2026-11-17)

**Feature:** Voice_Bot
**Hooks:** `change.impact`, `change.validation`, `integration.wiring_audit`
**Spec:** R37 listen gate / OD-1 q8 autostart (T053, T056). T042 live mic stays open.

## Defect

Mic click → `VoicePanelController.on_mic(True)` → `_start_moshi_call` → `moshi_call_gate` → `open_session`.

`open_session` required `find_spec("moshi")` in the **Hive** process before any websocket. Hive never imports the model (OD-1). The q8 child gets moshi-rag from `PYTHONPATH`. When the launcher interpreter has no `moshi` package, the probe returned `moshi_unavailable` and **never called** `SERVER.ensure`, so the q8 server never started.

The panel then showed every gate code as `Mic off: Moshi is not reachable (code)`, so `moshi_unavailable` looked like a handshake failure.

## Change

| File | Change |
|---|---|
| `src/hive_planner/voice_moshi.py` | Handshake needs `websockets` only. Missing `moshi` package refuses bare `python -m moshi.server` spawn, not q8 autostart. |
| `src/hive_planner/launcher/voice_panel_controller.py` | `moshi_mic_gate_notice` uses `MOSHI_SPOKEN[code]`. |
| `docs/specs/Voice_Bot/spec.md` + specseed | Gates / listen-gate text updated. |
| tests | Handshake without parent `moshi`; q8 spawn despite missing parent package; notice text. |

## Downstream impact

- Interface: panel notice wording for gate refusals. Codes unchanged.
- Behavior: mic / prestart can spawn q8 when Hive itself has no `moshi` install. Bare upstream spawn still needs `moshi` here.
- T042 / G7 / LL-T004 not closed.

## Directly affected tests

- `tests/test_voice_moshi.py`
- `tests/test_voice_moshi_server.py`
- `tests/test_voice_panel_controller.py`
- `tests/test_voice_panel_task_watch.py`
