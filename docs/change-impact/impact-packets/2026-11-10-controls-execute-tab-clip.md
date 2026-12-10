# Impact packet — Controls Execute tab field clipped

**Date:** 2026-11-10  
**Spec:** `docs/specs/controls-execute/spec.md` FR-001, FR-002, FR-012

## Change

The Tab field sat after an expanding Command box, so a typical Controls width clipped it and Execute showed **not found**. Putting Tab on the Run/Execute row crowded those buttons. Putting it on the Loop/Command line then clipped Command instead. Tab now has its own header row under Loop/Command, with a bordered entry. Folding still leaves that row visible. Execute reads the title with a TclError guard so a dead widget becomes not found instead of a crash. Execute no longer aliases the primary Controls block (that left Run pointed at the wrong loop). Switching the active repo clears the Execute outcome as well as the last line.

## Primary

- `src/hive_planner/launcher/app.py`

## Secondary

- `tests/test_launcher.py`
- `tests/test_cursor_chat_delivery.py`

## Tests

- `tests/test_launcher.py` — Tab is a header row under Loop/Command; entry has a border; fake adapter still maps phrases
- `tests/test_cursor_chat_delivery.py` — mount order and Execute handler still skip the database
