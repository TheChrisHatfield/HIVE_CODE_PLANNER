=== PASTE INTO HAIKU ===

Voice_Bot **deploy-fix stage 4 of 8** — launcher panel (`src/hive_planner/launcher/`). Python: `py -3.11`.

D15–D18 in deploy-review handoff. Files: `voice_panel_controller.py`, `voice_panel.py`, `app.py`, `voice_mic_recorder.py`.

| Turn | Id | Fix target |
|------|-----|------------|
| 1 | **D15** | ~~`on_end` / hang-up calls `recorder.stop()`~~ **DONE** |
| 2 | ~~**D16** | After `join(timeout=5)`: do not start new Moshi until prior worker finished (flag or join policy)~~ **DONE** (test `test_second_mic_start_refused_while_prior_moshi_worker_still_alive`) |
| 3 | ~~**D17** | Wire `call_notices` → `VoicePanel.show_message` / clear listening label on gate fail~~ **DONE** (test `test_gate_refusal_reaches_panel_message_and_clears_listening`) |
| 4 | ~~**D18** | Move typed mic `_submit_recording` off Tk main thread (`threading` + `after`)~~ **DONE** (tests `test_typed_mic_submit_runs_off_the_tk_main_thread`, `test_typed_mic_submit_refusal_reaches_the_notice_feed`) |

Gate: `py -3.11 -m pytest tests/test_voice_panel_controller.py tests/test_voice_panel.py tests/test_voice_mic_recorder.py -q` — **stage closed** (105 passed; full `-k voice` 810 passed).

Cursor paste (next chat): `docs/specs/Voice_Bot/next-cursor-prompt-deploy-fix-stage05-turn1.md` (stage 5, D19).

CONTINUE: `Deploy-fix: stage 4 complete → stage 5 of 8`.

=== END PASTE ===