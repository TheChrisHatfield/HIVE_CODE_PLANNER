# Cursor handoff — Voice_Bot session 15k (2026-11-15)

Background: prior handoff `cursor-handoff-2026-11-15-session15j.md`.

## Status

- **Last commit:** `29793c4` on `main` (session 15i utterance/listen-gate fix, R37 `moshi_live_call`).
- **Uncommitted (session 15k), Voice_Bot only:**
  - `src/hive_planner/launcher/voice_panel_controller.py`: `_submit_recording` starts the task watcher (`_start_task_watch`) when `/v1/submit/spoken` returns 200 with `task_id` and `context_snapshot_id`. Closes the T042 slice 5e gap: WAV and Moshi utterance submits now update the greeting like typed submits.
  - `tests/test_voice_panel_task_watch.py`: two new tests, `test_spoken_submit_starts_task_watch` and `test_spoken_submit_without_task_starts_no_watch`.
- **Validation:** `py -3.11 -m pytest tests/test_voice_panel_task_watch.py tests/test_voice_panel_controller.py -q` → 73 passed. `py -3.11 -m pytest tests -k "voice or acp" -q` → **769 passed** (~5:44).
- **Not done in 15k:** no commit, no spec/tasks edit. The T042 slice 5e note in `tasks.md` still says spoken submit does not start the watcher. Update it when committing.
- **R37 q8 autostart:** PASS (15e, `b707869`). Do not rerun `autostart_gate_check.py` unless `scripts/moshi_q8_server.py` or `voice_moshi*` gate code changes.
- **Child env:** no code change. `MoshiServerProcess` calls `Popen` with no `env=`, so the q8 child inherits the parent environment. The operator exports `PYTHONPATH`, `REFERENCE_ENCODER_URL`, `LLM_BASE_URL` (+ `LLM_API_KEY`, `LLM_MODEL_NAME`) before launching Hive.
- **Config:** `.hive/voice-bot/config.json` is gitignored. The q8 keys are not in version control.
- **Wiring audit:** still **open** (trace and unit tests done; live step or operator waiver pending).
- **T056 live mic / duplex:** **open, deferred on purpose.** Operator wants it last, once the full app is wired. Do not record G7 without a real transcript or spoken reply.

## Open items before the mic test (from session 15j review)

1. T042 slice 5d: mic → WAV → `submit_spoken`. In Moshi mode the mic uses the duplex call instead. Decide whether 5d is still needed.
2. T042 slice 5e gap: **closed in code 15k** (spoken submit starts the watcher). Spec and tasks note still to update.
3. Client-side utterance count in the `moshi-talk` CLI (`utterances 0` is expected: CLI passes no `on_utterance`). Diagnostic only; panel path already counts utterances.
4. T042 slice 5f: tasks validation and wiring audit.
5. Wiring audit (T056 closing note): live run or recorded waiver.
6. Moshi server holds one lock per connection: a second client during a live call gets `moshi_unreachable`. Confirm the spoken-submit gate and probes do not collide with an active call.
7. G7 live proof: needs a real transcript or spoken reply from the server.

Operator has not defined "full app". Ask before assuming.

## Rules

- Do not sweep non-Voice_Bot files into commits. The working tree has many unrelated modified files (bug-hunt, implementation-loop, cartridge, context-library, launcher theme). Stage explicit paths only.
- Use PowerShell-safe commands (`;` not `&&`).
- Every change maps to a spec or micro task (T042 / R37 / T056).
- Do not claim live proof without the artifact.

## Paste into next chat

```
Voice_Bot session 15l. Read `docs/specs/Voice_Bot/cursor-handoff-2026-11-15-session15k.md` fully, then R37 in `docs/specs/Voice_Bot/spec.md` (including the live-call `moshi_live_call` bullet).

State: commit 29793c4. Session 15k has uncommitted changes: spoken submit now starts the task watcher (voice_panel_controller.py `_submit_recording`, tests in test_voice_panel_task_watch.py). Full voice/acp pytest 769 passed. R37 q8 autostart PASS — do not rerun autostart_gate_check.py unless moshi_q8_server.py or voice_moshi* gate code changes. Wiring audit open. T056 live mic last; do not record G7 without real transcript/spoken reply. Do not sweep non–Voice_Bot files into commits. Stage explicit paths only.

First: confirm the 15k diff (git diff on the two files), update the T042 5e note in tasks.md, then ask what to do next: (1) commit 15k with explicit paths, (2) list what remains for "full app", (3) close wiring audit (live later or waiver), (4) impact packet for the 15i src change, (5) T056 live mic when I say the app is ready, (6) something else.
```
