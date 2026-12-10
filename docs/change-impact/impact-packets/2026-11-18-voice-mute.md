# Impact: voice panel speaker mute

**Date:** 2026-11-18
**Spec:** Voice_Bot R39 operator-parity `voice.mute`; speaker preroll mute

## Why

The panel could start and hang up a Moshi call but could not silence playback without ending the call.

## Primary

- `src/hive_planner/voice_moshi.py` — `SoundDeviceIO.set_muted`; snapshot `muted`
- `src/hive_planner/launcher/voice_panel.py` — mute button → `apply_mute` → `on_mute`
- `src/hive_planner/launcher/voice_panel_controller.py` — `on_mute` on live `_talk_io`
- `src/hive_planner/launcher/app.py` — `on_mute=`
- `src/hive_planner/launcher/agent_control.py` — `voice.mute`
- `src/hive_planner/mcp_server.py` — invoke/inspect `muted` arg
- `docs/specs/Voice_Bot/spec.md`

## Tests

- `tests/test_voice_panel.py`
- `tests/test_voice_panel_controller.py`
- `tests/test_agent_control.py`
- `tests/test_voice_moshi_conversation.py`
- `tests/test_voice_art.py`
- `tests/test_voice_audio_inspect.py` (`speaker_muted`)

Hang-up does not unmute before `_stop_moshi_call`. A dead panel still skips `on_end`. The app icon syncs only when `speaker_muted` is false. A completed stop with an error is a notice (`on_mic` returns None) so the icon can unmute. `mic_live` falling after hang-up clears mute even when notice seq does not change; idle mute is not cleared. `mic_active` stays true across a join timeout so that poll does not unmute a still-playing worker. Hang-up re-checks `is_alive` after that timeout so a worker that died in the gap is not marked live again. Mic start while the mute icon is on sets mute before `on_mic` (factory) and again after (IO exists). `voice.hangup` refusal clears `speak_now`. Hang-up join timeout returns `call_still_shutting_down` and does not POST `/v1/call/end`. MCP `voice.end_call` and `voice.hangup` are not ok while `mic_active` is still true. `voice.toggle` hangs up in that state even if the panel is not Listening. MCP hang-up retries `on_mic(False)` when Listening is already off. The panel mic button retries stop instead of starting a second call. A broken notice feed does not start a second call. `voice.mute` live `muted` and mute toggle use the same OR as inspect. `speak_now` follows panel Listening, not leftover `mic_active`. Speaker callback is a no-op while muted. A leftover dead worker is reaped before a new start. `SERVER.ensure` re-checks hang-up abort after every `is_ready` (first probe and wait loop) so hang-up is not a successful start and does not spawn a child. Gate `_ready` returns before opening another handshake when hang-up is already set. The listen gate probes with a new socket and does not pop a held call handshake, even when the freshness peek misses. The call gate on a peek miss takes that hold back into the slot instead of closing it as leftover.

## Live

Does not autostart llama.cpp. Does not rewrite G7. Does not close T042.
