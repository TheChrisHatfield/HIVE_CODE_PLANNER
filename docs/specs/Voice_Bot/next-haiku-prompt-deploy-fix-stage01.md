=== PASTE INTO HAIKU ===

Voice_Bot **deploy-fix stage 1 of 8** — approval + write gating. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

**Review map:** `docs/specs/Voice_Bot/cursor-handoff-2026-11-15-voice-deploy-review.md` (grep D1–D5 only; do not load whole spec.md).

Verdict: read-only=READY; **full-agent=NOT READY** until stages 1–3 minimum are done. G0–G6 register unchanged unless your fix touches evidence rows.

**One D-id per turn** (order below). Per turn: read → integrated trace → minimal fix → targeted pytest → short wiring audit. When D5 done, `Open next: stage 2 — paste next-haiku-prompt-deploy-fix-stage02.md` in a **new** Haiku chat.

Do not redo: full `pytest tests -k voice` (780 passed 2026-11-15) unless you touch shared fixtures.

| Turn | Id | Fix target |
|------|-----|------------|
| 1 | **D1** | Approve must prefer `allow_once`, not first `startswith("allow")` (`voice_task.py` ~1318, ~1277) |
| 2 | **D2** | Mis-labeled `question` must not execute writes (`voice_task.py` `_approval_kind`, reply path) |
| 3 | **D3** | `READ_ONLY_TOOL_KINDS` must not hide `execute` / shell writes (`_is_write_call`; update `test_voice_bot_code_review_2026_11_13.py` if behavior was wrong test) |
| 4 | **D4** | Downgrade agent session before ask/plan (`_ensure_session`) |
| 5 | **D5** | `show_diff` must not queue `written_result` when latch off (`voice_task.py` ~1998) |

**First action (turn 1):** **D1** — read `_resolve_spoken_approval` / allow option selection; require explicit once-session policy per R6; add test that `allow_always` is not chosen by default.

Every turn **MUST** end with:

```
CONTINUE Voice_Bot
Last chat: <date>
Budget left: <low|unknown>
Verdict: read-only=READY full-agent=NOT READY
Deploy-fix: stage 1 of 8
Done this chat: <D-id + summary>
Open next: <D2|D3|D4|D5|stage 2>
Do not redo: <pytest commands that passed>
Files changed: <paths>
Blocked: <or none>
First action: <one line>
```

=== END PASTE ===