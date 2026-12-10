# Impact: portable bridge `--hive-cli`

**Date:** 2026-11-18
**Spec:** Voice_Bot portable bridge spawn / T042 5c

## Why

Live `hive_inspect_scenario` `voice.bridge_start` on HivePlanner.exe returned `bridge_start_failed` in 734 ms with no exception. Repro: frozen exe `-m hive_planner` → GUI argparse exit 2. `--hive-cli` stayed up until stdin closed.

## Primary

- `src/hive_planner/launcher/voice_panel_controller.py` (`bridge_command`)
- `docs/specs/Voice_Bot/spec.md`
- `tests/test_voice_panel_controller.py`

## Tests

- `tests/test_voice_panel_controller.py` (dev `-m` unchanged; frozen `--hive-cli`)

## Live

Needs a portable rebuild. Does not close T042. Does not send Moshi `0x00`.

Start wait is 30 s: a hidden `--hive-cli` child on this machine became live at ~8 s, so a 10 s deadline would still report `bridge_start_failed`. Child stderr appends to `.hive/voice-bot/bridge-stderr.log`. The file object is kept on the Popen so Windows GC cannot close the child's stderr. The mic notice includes `BridgeResult.message`.
