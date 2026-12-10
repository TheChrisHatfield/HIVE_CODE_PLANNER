=== PASTE INTO HAIKU ===

Voice_Bot **deploy-fix stage 8 of 8** — closeout. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

**One item per turn** (docs may be last).

| Turn | Id | Fix target |
|------|-----|------------|
| 1 | **D31** | `moshi_live_call` restrict to panel-proven path; `invoke_controller_tool` snapshot id bind; optional `sessionId` drop metrics in `_on_update` |
| 2 | **D32** | **Operator decision:** Moshi read-only `TOOL:` without R6 — either add approval queue or record spec deviation in `deployment-gaps.md` |
| 3 | **D33** | Pick **one** low item: duplicate R17 events, atomic `save_voice_bot_config`, or deny-list gap — smallest diff |
| 4 | **CLOSE** | Impact packet `docs/change-impact/impact-packets/2026-11-15-voice-deploy-fix-closeout.md`; `tasks.md` validation log row; optional one paragraph in spec § Deployment readiness (no full rewrite) |

**Full gate:** `py -3.11 -m pytest tests -k "voice or moshi" -q` must pass.

Do not commit unless operator asked.

**First action:** **D31** — grep `moshi_live_call` and `invoke_controller_tool` in `voice_task.py` + bridge.

CONTINUE: `Deploy-fix: stage 8 of 8`; `Open next: deploy-fix-complete` when CLOSE done.

=== END PASTE ===