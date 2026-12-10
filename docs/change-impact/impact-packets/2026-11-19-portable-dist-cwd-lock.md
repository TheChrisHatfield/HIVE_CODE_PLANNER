# Impact: portable dist cwd lock

**Date:** 2026-11-19
**Spec:** hive-desktop-v1 Isolation / portable rebuild

## Why

`scripts/build_portable.ps1` failed with Access Denied on `dist\HivePlannerPortable` after HivePlanner.exe was already gone. Moshi `pythonw -m moshi.server_conditioner` still had cwd `dist\HivePlannerPortable\.hive\voice-bot`, so Windows refused delete and rename-aside.

## Primary

- `scripts/build_portable.ps1` — `Get-PortableDistLockers` / `Stop-PortableDistLockers`; `-ClearOnly`
- `docs/specs/hive-desktop-v1/spec.md` — Isolation: stop cwd/image lockers before COLLECT

## Tests

- Live: `powershell -File scripts/build_portable.ps1 -ClearOnly` then confirm `dist\HivePlannerPortable` is gone or renamed.

## Live

Stopping the encoder child ends the 8011 loopback until the next portable/dev autostart. Does not rewrite G7. Does not close Voice_Bot T042.
