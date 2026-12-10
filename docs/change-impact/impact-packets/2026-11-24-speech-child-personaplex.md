# Impact packet — operator `speech_child=personaplex`

**Date:** 2026-11-24  
**Hook:** `change.validation`, `voice.moshi`  
**Spec:** PersonaPlex_migrate PP10 / PP20 / PP-T8 (explicit config, not PP13 default); PP3 loop + `kind` `web` gap (2026-11-24)

## Change

`.hive/voice-bot/config.json` sets `speech_child` to `personaplex` with `personaplex_src` + q8 weights/mimi/tokenizer. q8 Moshi keys stay on disk for rollback. Hive Python default remains `moshi_q8` until SC-PP8 gates pass.

## Primary

- `.hive/voice-bot/config.json`
- `src/hive_planner/voice_moshi_server.py` (`encoder_child_env` keeps the speech child's `PYTHONPATH`: PersonaPlex working copy, not `moshi-rag-src`; PersonaPlex keeps xformers stubs; PersonaPlex child gets `HIVE_STT_WORKER=0`)
- `src/hive_planner/voice_moshi.py` (Listen recycles Hive speech child on kind or PYTHONPATH mismatch; preflight calls encoder ensure when HTTP is up but Hive PYTHONPATH is stale)
- `src/hive_planner/voice_moshi.py` (`close_live_session`: mic-off closes the duplex socket, not only the held handshake; recv loop does not play after stop; local close is not `moshi_unreachable`)
- `src/hive_planner/launcher/voice_panel_controller.py` (hang-up mutes, sets stop, then closes live session so RAG/greeting audio cannot start a second persona)
- `src/hive_planner/launcher/voice_panel_controller.py` (no 100 s silence-prewarm when `speech_child=personaplex`; that feed ran NVIDIA demo CS voices)
- `src/hive_planner/launcher/voice_panel_controller.py` (open mic before the Listen gate so Connecting speech is queued)
- `src/hive_planner/voice_moshi.py` (second `open()` keeps the queue; mic queue drops oldest; echo-mute STT only on audible playback; loud mic dumps speaker queue)
- `code-improvements/personaplex-migrate/moshi/moshi/server.py` (`keep_live_pcm`: ~1 s of pending mic; loud incoming drops leading quiet frames and keeps a loud tail; loud follow-up concatenates; one column per loop even when Opus is quiet; Rule B `create_task`)
- `code-improvements/personaplex-migrate/moshi/moshi/server.py` (empty/whitespace `voice_prompt` clears leftover NAT/VAR `.pt` **inside** `self.lock`; missing file closes the WS then raises; empty or whitespace-only `text_prompt` pins teacher role; opus/send loops tolerate None sphn reads)
- `code-improvements/personaplex-migrate/moshi/moshi/models/lm.py` (`clear_voice_prompt`)
- `src/hive_planner/voice_moshi_server.py` (Hive-owned encoder recycles on PYTHONPATH mismatch for PersonaPlex and q8)
- `src/hive_planner/voice_audio_inspect.py` (speech-child labels on `hive_inspect_audio`)
- `src/hive_planner/cli.py` (`moshi-talk` / `moshi-probe` use G121 session URL when `--url` is omitted)
- `packaging/hive_planner_portable.spec` (packs `scripts/personaplex_server.py` next to q8)
- `src/hive_planner/voice_connect_progress.py` (Connecting floor treats Hive `q8 step` lines; PersonaPlex has no Moshi-RAG `batched step`)
- `src/hive_planner/launcher/agent_control.py` (GUI inspect reports Hive-owned launch kind vs configured child)
- `src/hive_planner/launcher/voice_panel_controller.py` (Listen/prestart: project voice file if present, else Hive checkout PersonaPlex; Settings seed from that same file so a first GPU save does not write q8 defaults)
- `src/hive_planner/voice_bot.py` (`voice_bot_config_search_root` / `load_voice_bot_config_for_speech`)
- `src/hive_planner/mcp_server.py` (`hive_voice_status` reachability, retrieval-check, inspect stack use the same search as Listen)
- `src/hive_planner/cli.py` (`moshi-talk` / `moshi-probe` / `retrieval-check` use `load_voice_bot_config_for_speech`)
- `src/hive_planner/launcher/agent_control.py` / `src/hive_planner/voice_audio_inspect.py` (same speech-config search)
- `src/hive_planner/voice_moshi_generation.py` (`install_reference_max_tokens` — R41 96 on PersonaPlex `RAGManager`)
- `scripts/personaplex_server.py` (calls that wrap; still no `--max-reference-tokens` on NVIDIA argv)
- `scripts/start_moshi_reference_encoder.ps1` (`PYTHONPATH` = `personaplex_src` when `speech_child=personaplex`)
- `code-improvements/personaplex-migrate/moshi/moshi/models/loaders.py` (`hf_get` + conditioner factories so `server_conditioner` can boot)
- `src/hive_planner/voice_moshi.py` (`speech_port_busy` leftover port; PersonaPlex handshake 60 s; spoken notices say speech child / RAG, not Moshi)
- `src/hive_planner/voice_moshi_server.py` (`voice_stack_probe`: `rag_stack_reachable` vs idle speech)
- `src/hive_planner/mcp_server.py` (status/inspect use `voice_stack_probe` + overlay PYTHONPATH)
- `src/hive_planner/launcher/voice_panel_controller.py` (unknown gate fallback and GPU-in-call copy use speech child, not Moshi)
- `src/hive_planner/voice_task.py` (spoken listen-gate fallbacks)
- `src/hive_planner/launcher/app.py` (Settings Speech GPU label)
- `src/hive_planner/launcher/agent_control.py` (`want_pythonpath` on inspect_runtime_view; `voice.talk` catalog)
- `src/hive_planner/voice_audio_inspect.py` (stutter note names speech-child GPU step)
- `docs/specs/PersonaPlex_migrate/spec.md` (PP3 wired loop + web-source gap)
- `docs/delta/20_micro/PersonaPlex_migrate.md` (loop pointer)
- `docs/specs/Voice_Bot/spec.md` (R40 Moshi-turn cross-link)
- `code-improvements/personaplex-migrate/moshi/moshi/server.py` (`if __name__` so `personaplex_server` import does not start a second 7B load)
- `code-improvements/personaplex-migrate/moshi/moshi/models/loaders.py` (q8 init + safetensors load on CPU, then `.to(device)`; inspect child OOM was two CUDA copies)
- `src/hive_planner/voice_moshi_generation.py` (`install_sphn_stream_read_compat`: sphn 0.2 has no `read_pcm`/`read_bytes`; handshake then WS close)
- `src/hive_planner/voice_moshi_generation.py` (`install_sphn_stream_return_compat`: sphn 0.1 append returns None; Hive GUI uses 0.2 returns)
- `src/hive_planner/voice_moshi.py` (install return_compat on Listen/probe/warm-up; ignore None opus)
- `scripts/personaplex_server.py` / `scripts/moshi_q8_server.py` (`prepend_hive_planner_import_path`: walk to checkout `src`; skip partial portable `_internal/hive_planner`)

## Tests

- `VoiceBotConfig.from_dict` on the file; `moshi_child_env` PYTHONPATH overlay; `encoder_child_env` keeps PersonaPlex working-copy `PYTHONPATH`
- audio inspect carries `speech_label`; stutter note is speech-child GPU step
- unknown `moshi_mic_gate_notice` fallback; GPU save refused during a call; inspect `want_pythonpath`; Settings card Speech GPU label
