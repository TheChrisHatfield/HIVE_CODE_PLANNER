=== PASTE INTO HAIKU ===

Voice_Bot **deploy-fix stage 2 of 8** — snapshots + secrets (`voice_bot.py`). Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

Review map: D6–D10 in `cursor-handoff-2026-11-15-voice-deploy-review.md`. Grep R2/R22/R23 in spec only if needed.

One **D-id** per turn. Stage ends when D10 done → new chat with `next-haiku-prompt-deploy-fix-stage03.md`.

| Turn | Id | Fix target |
|------|-----|------------|
| 1 | **D6** | Cap reads: stream/chunk instead of full `read_bytes()` before truncate (`create_context_snapshot` ~1536) |
| 2 | **D7** | Secret filename on **resolved** path; symlink case in tests |
| 3 | **D8** | `_read_workspace_text` / fs path: same secret deny-list as snapshots |
| 4 | **D9** | `validate_context_snapshot`: reject NUL, absolute, UNC like submit path |
| 5 | **D10** | `.hive` anywhere under workspace rel path, not only first segment |

Stage pytest gate: `py -3.11 -m pytest tests/test_voice_bot_safety.py tests/test_voice_bot_security.py tests/test_voice_bot_config.py -q`

**First action:** **D6** — read `create_context_snapshot` refill; match `_read_workspace_text` cap pattern.

CONTINUE block: set `Deploy-fix: stage 2 of 8`; `Open next` = D7…D10 or `stage 3`.

=== END PASTE ===