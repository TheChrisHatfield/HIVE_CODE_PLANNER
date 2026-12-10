# Cursor handoff — Voice_Bot session 15o (2026-11-15)

Background: `cursor-handoff-2026-11-15-session15n.md`. This thread: **read-only wiring audit** of launcher Voice panel + Settings voice card (no code edits).

## Status

- **Branch:** `lavd-resize-scheduler` (ahead of origin).
- **HEAD:** `30a0258` — Voice_Bot session 15m (start-of-call notice when `stt_provider` is null).
- **This session:** lookup + integration wiring audit only; **no commit**, no spec/tasks edits, no impact packet.

### Validation (this thread)

- `py -3.11 -m pytest tests/test_voice_panel.py tests/test_voice_panel_controller.py tests/test_voice_bot_settings_card.py tests/test_voice_input_device_config.py tests/test_voice_mic_recorder.py tests/test_voice_panel_task_watch.py tests/test_voice_typed_submit_thread.py -q -k "not loopback_echo"` → **142 passed**, 1 skipped.
- `tests/test_voice_panel_controller.py -q` → **64 passed**; with `test_voice_panel.py` → **97 passed**, 1 skipped.
- One combined run **hung** in `test_moshi_call_runs_real_talk_over_loopback_echo_server` at `_stop_moshi_call` → `thread.join` (faulthandler dump). **Did not reproduce** on four later runs; same class of risk as **UI-thread / blocking join** in production code.

### Uncommitted launcher tree (not authored this thread; verify before commit)

- `src/hive_planner/launcher/app.py`, `voice_panel.py`, `voice_panel_controller.py`, `theme.py`, plus `mcp_servers.py`, `popup_placement.py`.
- `tests/test_voice_panel_controller.py`, `tests/test_voice_panel_task_watch.py`.

## Wiring audit (UI + Settings)

### Chain traced (OK)

| Layer | Path |
|-------|------|
| Panel shell | `launcher/voice_panel.py` — presentation; mic/end/side/back/menu → callbacks only |
| Controller | `launcher/voice_panel_controller.py` — bridge POST/GET, Moshi worker, notices, task watch |
| Bridge | `voice_bridge.py` — routes used by controller registered |
| Mic WAV | `launcher/voice_mic_recorder.py` ← `app.py` `WavMicRecorder(lambda: status()["input_device"])` |
| Settings | `app.py` T042 card — read-only status via `voice_controller.status()`; mic save via `set_input_device` |

**Controller HTTP routes** (all present on bridge): `/v1/submit`, `/v1/submit/spoken`, `/v1/reply`, `/v1/reply/spoken`, `/v1/approval`, `/v1/task`, `/v1/call/end`, `/v1/playback/interrupt`, `/v1/moshi/tool-line`.

**Prior deploy-review items on this path (now wired in code):**

- **D15:** `on_end` stops active WAV capture when hang-up (`voice_panel_controller.py`).
- **D16:** refuses second Moshi start while prior worker still alive after join timeout.
- **D17:** `notice_feed()` polled in `voice_panel._sync_notices`.
- **D18:** typed mic stop → `_start_typed_submit` on worker thread.

### Gaps open (fix candidates — not done)

| Id | Sev | Issue | Primary files |
|----|-----|--------|----------------|
| UI-1 | M | **Mic dropdown scaffold:** Settings combobox values are only `["", saved]` — no `sounddevice.query_devices()` (or similar). User cannot pick devices from a list; manual name entry only. | `launcher/app.py` ~3253–3312 |
| UI-2 | M | **Tk main-thread blocking:** `start_bridge` polls up to 10s with `time.sleep`; `stop_bridge` waits on process; `_stop_moshi_call` joins worker up to 5s — called from mic/off and hang-up. Menu/mic/end can freeze launcher. | `voice_panel_controller.py` |
| UI-3 | L | **`submit_typed` timeout:** `REQUEST_TIMEOUT_S = 1.0` for non-spoken POSTs — slow bridge may false-fail while task still queues. | `voice_panel_controller.py` |
| UI-4 | L | **Duplicate Moshi error UX:** worker `finally` adds notice on error; `_stop_moshi_call` also returns error string on mic-off → user may see same failure twice. | `voice_panel_controller.py` |
| UI-5 | L | **Test flake:** combined suite occasionally blocks in loopback Moshi test at `thread.join` — correlate with UI-2 / worker lifecycle. | `tests/test_voice_panel_controller.py` |

### Settings card scope (by design)

- Card is **read-only** for `stt_provider`, `audio_enabled`, `edits_enabled`, bridge status — edits live in `.hive/voice-bot/config.json` (not launcher Settings UI except `input_device`).
- `voice_layer` / `moshi_url` / `moshi_autostart` shown indirectly via menu text and Moshi path; not on Settings card.

## Rules

- **This handoff is audit-only** unless next chat implements UI-1..UI-5.
- Stage **explicit paths only** on a dirty tree. PowerShell: `;` not `&&`.
- Map fixes to **T042** (panel/settings). Behavior changes need tests.
- Integration wiring audit before marking micro-tasks complete.
- **R37 q8 autostart:** PASS (15e) — do not rerun `autostart_gate_check.py` unless q8 server/gate code changes.
- No live Moshi/G7/mic proof without artifacts.
- Lay footnote on agent replies.

## Paste into next chat

```
Voice_Bot session 15p (follow 15o UI wiring audit). Read `docs/specs/Voice_Bot/cursor-handoff-2026-11-15-session15o-voice-ui-wiring.md` fully, then skim T042 in `docs/specs/Voice_Bot/spec.md` and `tasks.md`.

State: HEAD `30a0258` on `lavd-resize-scheduler`. Prior thread: read-only audit of launcher Voice panel + Settings voice card — no commits. Validation: panel/controller/settings/mic tests **142 passed** (loopback excluded once); controller **64 passed** on re-run. Intermittent hang in `test_moshi_call_runs_real_talk_over_loopback_echo_server` when run in large batch (join in `_stop_moshi_call`).

Wiring OK: panel → `VoicePanelController` → bridge routes; D15–D18 present; mic save ↔ config.json ↔ `WavMicRecorder`.

Open gaps (pick one micro-task):
1. UI-1: enumerate microphones in Settings (`sounddevice.query_devices` or lazy on Settings open); keep fail-soft when voice extra missing.
2. UI-2: move bridge start/stop poll and Moshi `join` off Tk thread (async notice/result back to panel).
3. UI-3: separate timeout for `/v1/submit` or retry/queued UX for `submit_typed`.
4. UI-4: clear or suppress duplicate Moshi error on mic-off after worker notice.
5. UI-5: harden loopback test (shorter join in test, or isolate mark) if flake recurs.
6. Operator: commit uncommitted launcher voice work + handoff docs — explicit paths only.
7. Continue deploy-review D-ids in `cursor-handoff-2026-11-15-voice-deploy-review.md` (stages 1–8).

Read first: `launcher/app.py` (voice card + panel init), `voice_panel_controller.py` (`on_end`, `start_bridge`, `_stop_moshi_call`, `submit_typed`), `voice_panel.py` (`_sync_notices`).

After behavior change: targeted pytest then `py -3.11 -m pytest tests -k "voice or acp or launcher" -q` if scope is broad.

Rules: one micro-task; wiring audit in reply; no commit unless operator asks; lay footnote.
```