# Impact packet: Moshi start spawn + post-start utterance (2026-11-17)

**Feature:** Voice_Bot
**Hooks:** `change.impact`, `change.validation`, `integration.wiring_audit`
**Spec:** R37 OD-1 autostart, T056 talk loop. T042 live mic stays open.

## Loop 1 — start wiring (confirmed)

Mic button → `VoicePanel._toggle_listening` → `on_mic(True)` → `_start_moshi_call` → `moshi_call_gate` → (q8 preflight) → `SERVER.ensure` → `Popen(q8_server_command)` → wait `0x00` → hold socket → `talk()`.

Launcher also calls `prestart_moshi()` at panel build (same call gate). `ensure` is locked so prestart and mic cannot spawn two children.

## Defects found in that start code

1. `Popen` `OSError` (missing interpreter/script) escaped the gate as `moshi_call_failed`.
2. A `pythonw.exe` parent would spawn a windowed child, which is a poor fit for the log file.

## Loop 2 — after the server is up

Held socket → `talk()` `open_session` pop → devices → `run_conversation` (mic `0x01` out, model `0x01`/`0x02` in) → utterances to `/v1/submit/spoken` (`moshi_live_call`) → `TOOL:` to `/v1/moshi/tool-line`.

WAV conversion on the utterance path could raise on the mic thread and was swallowed with no notice.

## Change

| File | Change |
|---|---|
| `voice_moshi_server.py` | `child_python()`; `Popen` `OSError` → `moshi_server_exited` |
| `voice_panel_controller.py` | utterance WAV convert failure is a notice |
| tests | OSError, pythonw swap, utterance WAV notice |

## Directly affected tests

- `tests/test_voice_moshi_server.py`
- `tests/test_voice_panel_controller.py`
