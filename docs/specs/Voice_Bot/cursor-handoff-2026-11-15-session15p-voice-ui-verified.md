# Cursor handoff — Voice_Bot session 15p (2026-11-15)

**Prior:** `cursor-handoff-2026-11-15-session15o-voice-ui-wiring.md` (code-only audit). **This thread:** same wiring map + **real Tk widget clicks** and broader pytest (no product code edits).

## Status

- **Branch:** `lavd-resize-scheduler`
- **HEAD:** `193cb78` (verify with `git rev-parse --short HEAD`)
- **This session:** lookup + wiring verification only; **no commit**, no spec/tasks edits.

### Validation (this thread)

- `py -3.11 -m pytest` voice panel/controller/Moshi/bridge/settings suites, `-k "not loopback_echo"` → **274 passed**, 1 deselected.
- `tests/test_voice_panel_controller.py -q` → **64 passed** (includes `test_moshi_call_runs_real_talk_over_loopback_echo_server` ~3.3s alone).
- One **large combined** run once **stalled** in loopback test at `_stop_moshi_call` → `thread.join` — **not reproduced** on isolated / controller-only runs (same class as UI-2).

### Real UI click probe (ad hoc, not in repo)

- Script: `C:\Users\YoDaddy\AppData\Local\Temp\voice_ui_probe.py` (Windows temp; recreate from 15p chat if missing).
- Requires clearing portable Tcl env for terminal runs: unset `TCL_LIBRARY` / `TK_LIBRARY` if they point at `dist/HivePlannerPortable/_internal/...` (else `Tk()` fails with Tcl 8.6.12 vs 8.6.15).
- **Scenario 1 (Moshi down):** mic shows ~2s “Listening…” while gate probes; then notice `Mic off: Moshi is not reachable (moshi_unreachable)` and `mic_active=False`.
- **Scenario 2 (loopback Moshi):** mic on → `io.opened`; mic off → hang-up in ~0.5s, `io.closed`, `listening=False`.
- **Scenario 3:** side → typed dialog + `bridge_not_running`; ⋯ menu → “Start the bridge now?”; hang-up → bridge not running message.

## Wiring audit (confirmed)

| Control | Handler | Runtime hop |
|---------|---------|-------------|
| Mic (footer) | `voice_controller.on_mic` | Moshi: `moshi_call_gate` → worker `talk()`; typed: `WavMicRecorder` → `/v1/submit/spoken` |
| Side (footer) | `app._voice_on_side` → `submit_typed` | `POST /v1/submit` (needs live bridge) |
| ⋯ menu (header) | `app._voice_on_menu` | `start_bridge` / `stop_bridge` (launcher-owned process) |
| Hang-up | `app._voice_on_end` → `on_end` | Moshi stop + `POST /v1/call/end`, playback interrupt if `audio_enabled` |
| Back | `app._voice_on_back` | `container.focus_set()` only |
| Settings tab mic combobox | `_on_voice_input_device_selected` → `set_input_device` | writes `input_device` in `.hive/voice-bot/config.json` |

**Primary files:** `launcher/app.py` (424–500, 3240–3335), `launcher/voice_panel.py`, `launcher/voice_panel_controller.py`, `launcher/voice_mic_recorder.py`, `voice_moshi.py`, `voice_bridge.py`.

**Workspace config (this repo root):** `.hive/voice-bot/config.json` — `stt_provider: faster-whisper`, `voice_layer` default **moshi**, `moshi_autostart: true`, q8 weight paths present on disk. Moshi packages import OK (`moshi`, `pipecat`, `faster_whisper`).

**Note:** There is no gear icon on the panel. “Settings” for voice = **Settings notebook tab** (read-only card + mic dropdown), not the ⋯ menu.

### Corrections vs 15o

- **UI-1 (mic enumeration) is wired:** `list_input_devices()` + `_refresh_voice_input_device_list` on Settings tab select + `_voice_input_device_choices` (T042 UI-1). Do not re-implement unless enumeration is broken on host.

## Open gaps (fix candidates)

| Id | Sev | Issue | Primary files |
|----|-----|--------|----------------|
| UI-2 | M | Tk main-thread blocking: `start_bridge` poll loop; `_stop_moshi_call` `join(5)` from mic-off/hang-up; can freeze launcher and stress tests. | `voice_panel_controller.py` |
| UX-1 | M | Moshi unreachable: panel flips to “Listening…” immediately; refusal arrives ~2s later via `notice_feed` (false start). | `voice_panel.py`, `voice_panel_controller.py` |
| UI-3 | L | `submit_typed` uses `REQUEST_TIMEOUT_S = 1.0` — slow bridge may false-fail. | `voice_panel_controller.py` |
| UI-4 | L | Duplicate Moshi error: worker notice + `_stop_moshi_call` return string. | `voice_panel_controller.py` |
| UI-5 | L | Loopback test flake in huge batches. | `tests/test_voice_panel_controller.py` |
| TEST-1 | L | No in-repo **widget click** integration test; only controller method calls. | new test or port `voice_ui_probe.py` |
| ENV-1 | L | `TCL_LIBRARY`/`TK_LIBRARY` from portable build breaks pytest/probes from some shells. | operator env / launcher bootstrap |

## Rules (next chat)

- One micro-task at a time; wiring audit before “done”.
- Behavior changes → tests; no commit unless operator asks.
- Map to **Voice_Bot** / T042 in `docs/specs/Voice_Bot/spec.md` + `tasks.md`.
- PowerShell: `;` not `&&`.
- Lay footnote on agent replies.

## Paste into next chat

```
Voice_Bot session 15q (follow 15p verified UI wiring). Read fully:
docs/specs/Voice_Bot/cursor-handoff-2026-11-15-session15p-voice-ui-verified.md
Then T042 in docs/specs/Voice_Bot/spec.md and tasks.md.

State: branch lavd-resize-scheduler, HEAD 193cb78 (verify). Prior thread: Voice panel + Moshi wiring verified — panel callbacks traced, 274 voice-related pytest passed (-k "not loopback_echo"), real Tk clicks via temp probe (mic/side/⋯/hang-up). No commits.

Confirmed wired: mic → on_mic (Moshi talk or WAV+spoken); side → submit_typed; ⋯ → bridge start/stop; hang-up → on_end; Settings mic combobox → set_input_device (UI-1 done: list_input_devices on Settings open).

Not proven this thread: live Moshi server + bridge + spoken task on operator mic (needs running bridge, Moshi, active project in launcher).

Open (pick one micro-task):
1. UI-2: move bridge start/stop wait and Moshi thread join off Tk main thread; post result via notice_feed / after().
2. UX-1: don’t show “Listening…” until moshi_call_gate returns (or show “Connecting…” until worker accepts).
3. TEST-1: add tests/test_voice_panel_widget_wiring.py from voice_ui_probe patterns (stub messagebox; clear TCL_LIBRARY in fixture).
4. UI-3/UI-4/UI-5: timeouts, duplicate error, loopback test isolation.
5. Operator: end-to-end — launcher with HIVE as active project, start bridge from ⋯, live Moshi with config.json paths; record clip in .hive/voice-bot/recordings.

Read first: launcher/voice_panel_controller.py (on_mic, _start_moshi_call, _stop_moshi_call, start_bridge), voice_panel.py (_toggle_listening, _sync_notices), app.py voice panel init + Settings mic row.

After code change: targeted pytest then py -3.11 -m pytest tests -k "voice_panel or voice_mic or settings_card" -q.

If Tk fails in terminal: remove TCL_LIBRARY/TK_LIBRARY pointing at dist/HivePlannerPortable.

Rules: one micro-task; wiring audit in reply; lay footnote; no commit unless asked.
```