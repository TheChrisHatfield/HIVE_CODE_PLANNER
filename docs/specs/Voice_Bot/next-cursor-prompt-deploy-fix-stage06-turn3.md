# Cursor paste — Voice_Bot deploy-fix stage 6 of 8, turn 3 (D24–D25)

Copy the fenced block below into a **new** Composer chat. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

## Paste block

```
Voice_Bot deploy-fix stage 6 of 8, turn 3 (Moshi/ACP children outlive parent, D24; ACP CREATE_NO_WINDOW, D25). Repo: D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER. Python: py -3.11.

Context: Stages 1–5 complete (D1–D21). Stage 6 covers D22–D25 from docs/specs/Voice_Bot/cursor-handoff-2026-11-15-voice-deploy-review.md. Grep the D-id only; do not load the full spec. One D-id per turn.

Status:
- Stage 5 closed: D19–D21 DONE. Full `py -3.11 -m pytest tests -q -k voice` = 836 passed at stage 5 close.
- D22 DONE: `MoshiSession` in `src/hive_planner/voice_moshi.py` has `_io_lock` around `send_audio` and the recv call; recv waits in `RECV_SLICE_S` (0.02 s) slices. Tests appended to `tests/test_voice_moshi_conversation.py` (overlap + short slices).
- D23 DONE: `_probe_hold` swaps `_HELD` under `_HOLD_LOCK` and closes the displaced session. Test `test_probe_hold_closes_the_hold_it_displaces` in `tests/test_voice_moshi.py`.
- Gate last run: `py -3.11 -m pytest tests/test_voice_moshi.py tests/test_voice_moshi_conversation.py tests/test_voice_acp.py tests/test_voice_moshi_server.py -q` = 82 passed.
- D24 OPEN: Moshi/ACP children outlive parent on Windows. Files: `voice_moshi_server.py`, `voice_acp.py`. Autostart: wait after kill; job-or-`stop()` contract; reduce orphan GPU. Pick the smallest fix that is testable; if a Windows job object is too large, document and test the `stop()` contract.
- D25 OPEN: ACP `Popen` on win32 needs `CREATE_NO_WINDOW` like the Moshi server. File: `voice_acp.py`.

Gate after each D-id: `py -3.11 -m pytest tests/test_voice_moshi.py tests/test_voice_moshi_conversation.py tests/test_voice_acp.py tests/test_voice_moshi_server.py -q`

Each D-id needs a test that fails before the fix and passes after. Prefer minimal locks/waits over large refactors. Trace each change to its callers (wiring audit).

Open product notes: with `audio_enabled`, canned lines stay silent; only evidence outcome text may synthesize (D19, do not reopen).

First action: D24. Grep `moshi_autostart`, `_listen_gate`, `Popen`, `kill`, `stop` in `src/hive_planner/voice_moshi_server.py` and `src/hive_planner/voice_acp.py`. Write a failing test in `tests/test_voice_acp.py` (or `tests/test_voice_moshi_server.py`) that shows the kill is not awaited before restart, or the child outlives `stop()`, before adding the fix.

Housekeeping: mark D24 DONE (then D25) in `docs/specs/Voice_Bot/next-haiku-prompt-deploy-fix-stage06.md` when each lands.

End every turn with a CONTINUE block: Last chat; Budget left; Verdict; Done this chat; Open next; Do not redo; Files changed; Blocked; First action.
```

## CONTINUE (end of stage 6 turn 2, prior chat)

- **Last chat:** Voice_Bot deploy-fix stage 6 of 8, turns 1–2 (D22, D23).
- **Budget left:** not measured.
- **Verdict:** D22 and D23 DONE; stage 6 gate 82 passed.
- **Done prior chats:** D22 socket lock + recv slices; D23 displaced-hold close in `_probe_hold`. Both marked DONE in `next-haiku-prompt-deploy-fix-stage06.md`.
- **Open next:** D24, then D25; stage 6 gate.
- **Do not redo:** D1–D23.
- **Files changed (D22–D23):** `src/hive_planner/voice_moshi.py`, `tests/test_voice_moshi_conversation.py`, `tests/test_voice_moshi.py`, `docs/specs/Voice_Bot/next-haiku-prompt-deploy-fix-stage06.md`.
- **Blocked:** none.
- **First action:** D24 as described in the paste block.
