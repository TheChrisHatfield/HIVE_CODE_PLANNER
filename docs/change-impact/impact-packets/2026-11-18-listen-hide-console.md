# Impact: hide Listen Moshi/encoder console

**Date:** 2026-11-18
**Spec:** Voice_Bot listen gate

## Why

Listen/prestart spawn `py -3.11` (console launcher). Windows Terminal then looks like PowerShell. `CREATE_NO_WINDOW` on `py.exe` does not hide the python.exe it starts. `STARTF_USESHOWWINDOW` still opens Windows Terminal on Win11; a `py -c` helper exits 0 and leaves two empty tabs (Moshi + encoder).

## Primary

- `src/hive_planner/voice_moshi_server.py` — `CREATE_NO_WINDOW` only; frozen spawn is `pythonw.exe`, never `py.exe`
- `src/hive_planner/launcher/service.py` — same hide flags for the bridge
- `docs/specs/Voice_Bot/spec.md` listen gate

## Tests

- `tests/test_voice_moshi_server.py`

## Live

Needs a portable rebuild. Does not rewrite G7. Does not close T042. Does not autostart llama.cpp.
