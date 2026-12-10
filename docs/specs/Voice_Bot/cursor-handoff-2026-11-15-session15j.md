# Cursor handoff — Voice_Bot session 15j (2026-11-15)

Background: prior handoff `cursor-handoff-2026-11-15-session15i.md`.

## Status

- **Commit `29793c4`** on `main`: "Voice_Bot session 15i: live-call utterance skips moshi listen gate (R37)". Eight files only: `spec.md`, `cursor-handoff-2026-11-15-session15h.md`, `cursor-handoff-2026-11-15-session15i.md`, `voice_bridge.py`, `voice_task.py`, `launcher/voice_panel_controller.py`, `tests/test_voice_moshi.py`, `tests/test_voice_panel_controller.py`.
- **R37 q8 autostart:** PASS (15e, `b707869`). Do not rerun `autostart_gate_check.py` unless `scripts/moshi_q8_server.py` or `voice_moshi*` gate code changes.
- **Gap #1 (utterance vs listen gate):** fixed in code, spec, and tests. Not live-proven.
- **Full voice/acp pytest:** `py -3.11 -m pytest tests -k "voice or acp" -q` → **767 passed** (~5:40), after the 15i fix.
- **Child env (handoff item 4):** no code change. `MoshiServerProcess` calls `Popen` with no `env=`, so the q8 child inherits the parent environment. The operator must export `PYTHONPATH`, `REFERENCE_ENCODER_URL`, `LLM_BASE_URL` (+ `LLM_API_KEY`, `LLM_MODEL_NAME`) before launching Hive. Operator chose this path (parent env only).
- **Wiring audit:** still **open**. Trace and unit tests done; the live step is not. Close only after the live step or an explicit operator waiver recorded in spec/tasks.
- **T056 live mic / duplex:** **open, deferred on purpose.** Operator wants the mic test last, once the full application is wired. Do not record G7 without a real transcript or spoken reply.

## Config / git

- `.hive/voice-bot/config.json` is **gitignored** (`.gitignore` line 60). The q8 keys are **not** in version control. The 15h handoff said they were committed; that was wrong. Do not force-add unless the operator asks to change the ignore rule.
- The working tree has about 65 modified files outside Voice_Bot (bug-hunt, implementation-loop, cartridge, context-library, launcher theme/popup, and more). **Do not sweep them into a Voice_Bot commit.** Stage explicit paths only.
- The 15i handoff's panel path was wrong. The real file is `src/hive_planner/launcher/voice_panel_controller.py`.

## Suggested next (pick with operator)

1. **Operator choice:** what remains for "full app" before the mic test (list it explicitly).
2. **Wiring audit:** close with a live run later, or record a waiver in `tasks.md` / spec.
3. **Impact packet** under `docs/change-impact/impact-packets/` for the 15i `src/` change, if policy requires it.
4. **T056 live** (last): `voice-bot moshi-talk` or launcher mic with operator env + stub LLM on 8009; check `input_device`, speak 30–45 s; record transcript, `text_frames`, and panel utterance → task only if real.

**Rules:** Do not record G7 without real transcript/spoken reply. Do not sweep non–Voice_Bot files into a Voice_Bot commit. Use PowerShell-safe commands (`;` not `&&`).

---

## Paste into next chat

```
Voice_Bot session 15k. Read `docs/specs/Voice_Bot/cursor-handoff-2026-11-15-session15j.md` fully, then R37 in `docs/specs/Voice_Bot/spec.md` (including the live-call `moshi_live_call` bullet).

State: commit 29793c4 (session 15i utterance/listen-gate fix + handoffs). Full voice/acp pytest 767 passed. R37 q8 autostart PASS (15e) — do not rerun autostart_gate_check.py unless moshi_q8_server.py or voice_moshi* gate code changes. Child env: no code change; q8 child inherits parent env (operator exports PYTHONPATH, REFERENCE_ENCODER_URL, LLM_*). config.json q8 keys are gitignored, not committed. Wiring audit open pending live step or waiver. T056 live mic is deferred until the full app is wired — do it last. Do not record G7 without real transcript/spoken reply. Do not sweep non–Voice_Bot files into commits.

Ask me what to do next: (1) list what remains for "full app" before mic, (2) close wiring audit (live later or waiver), (3) impact packet for 15i src change, (4) T056 live mic (when I say app is ready), (5) something else.
```
