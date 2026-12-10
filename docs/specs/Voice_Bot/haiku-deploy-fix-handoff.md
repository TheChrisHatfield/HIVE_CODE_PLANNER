# Voice_Bot — Haiku deploy-fix stages (2026-11-15 review)

**Use with:** Cursor **`haiku handoff`** (start) and **`haiku continue`** (after each Haiku Continue block), or paste stage files directly.

**Review artifact:** [`cursor-handoff-2026-11-15-voice-deploy-review.md`](./cursor-handoff-2026-11-15-voice-deploy-review.md) (D-id index only — do not paste whole file into Haiku).

**Repo:** `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. **Python:** `py -3.11`. **Budget:** ~100k tokens per Haiku chat — one micro-task per turn; stop when budget low.

## Operator loop

```
Open new Haiku chat → paste next-haiku-prompt-deploy-fix-stage0N.md (=== PASTE === block only)
→ Haiku fixes one D-id → CONTINUE block
→ Cursor "haiku continue" OR manually open stage file / bump § Prompt in haiku-100k-handoff.md
→ repeat until stage done → next stage file
```

After **stage 8**, operator may run Cursor implementation loop or commit with explicit paths.

## Stages

| Stage | Paste file | Owns D-ids | Done when |
|-------|------------|------------|-----------|
| 1 | `next-haiku-prompt-deploy-fix-stage01.md` | D1–D5 | All five fixed + `pytest tests/test_voice_bot_permissions.py tests/test_voice_bot_unguarded_write.py tests/test_voice_bot_prompt_mode.py tests/test_voice_bot_write_gate.py tests/test_voice_bot_delegation.py -q` |
| 2 | `next-haiku-prompt-deploy-fix-stage02.md` | D6–D10 | `tests/test_voice_bot_safety.py` + security/snapshot tests green |
| 3 | `next-haiku-prompt-deploy-fix-stage03.md` | D11–D14 | `tests/test_voice_bot_bridge.py tests/test_voice_bot_bridge_cli.py -q` |
| 4 | `next-haiku-prompt-deploy-fix-stage04.md` | D15–D18 | `tests/test_voice_panel_controller.py tests/test_voice_panel.py tests/test_voice_mic_recorder.py -q` |
| 5 | `next-haiku-prompt-deploy-fix-stage05.md` | D19–D21 | `tests/test_voice_bot_speak.py tests/test_voice_stt.py tests/test_voice_stt_runtime.py -q` |
| 6 | `next-haiku-prompt-deploy-fix-stage06.md` | D22–D25 | `tests/test_voice_moshi*.py tests/test_voice_acp.py tests/test_voice_moshi_server.py -q` |
| 7 | `next-haiku-prompt-deploy-fix-stage07.md` | D26–D30 | `cd extensions/hive-voice-bot && npm test` (or named js tests) |
| 8 | `next-haiku-prompt-deploy-fix-stage08.md` | D31–D33 + docs | `pytest tests -k "voice or moshi" -q`; impact packet + `tasks.md` row |

**Continue seed (optional):** `.hive/voice-bot/continue-deploy-fix-stage01.txt` — copy from Haiku’s last Continue when using `py -3.11 scripts/haiku_handoff.py --continue-file`.

## Do not paste into Haiku

Full `spec.md`, `HIVE_PLANNING_DEV.md`, this handoff file, or entire `src/` trees. Use D-id + path from the stage paste file only.