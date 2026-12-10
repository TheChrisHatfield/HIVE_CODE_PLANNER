# Project Map

**Hook:** `change.impact`, `next.files`

Manual v1 map of modules → dependencies. Use `impact-sync-maps` to merge new src modules (Stage 5B).

| Module | Role | Spec / Delta deps |
|--------|------|-------------------|
| `docs/delta/*.md` | Primary planning truth | `context.delta` |
| `docs/planning-rosetta-stone.md` | Hook legend | `planning.rosetta` |
| `src/hive_planner/__main__.py` |   main   | (auto-sync) |
| `src/hive_planner/agent_handoff.py` | Unified Spec Kit + Continual Learning deployment profile (symbiotic pair). | (auto-sync) |
| `src/hive_planner/agents_memory.py` | AGENTS.md lint/propose | `agents-memory-ci-v1` |
| `src/hive_planner/agnostic_loop.py` | hive-loop-kit install + pause-cycle chooser | `docs/specs/agnostic-loop` |
| `src/hive_planner/bootstrap.py` | bootstrap | (auto-sync) |
| `src/hive_planner/bootstrap_templates/.cursor/hooks/hive_workspace_open.py` | Cursor workspaceOpen hook — register Hive project-local plugins. | (auto-sync) |
| `src/hive_planner/browser_ext.py` | Bundled ChatGPT Share to Markdown extension: package, install, and browser setup | (auto-sync) |
| `src/hive_planner/bug_hunt.py` | Chat-triggered find/fix/commit loop install | `docs/specs/bug-hunt` |
| `src/hive_planner/bug_hunt_continue.py` | Stop hook: wait the bug-hunt pause, then start the next inference pass. | (auto-sync) |
| `src/hive_planner/call_graph.py` | call graph | (auto-sync) |
| `src/hive_planner/cartridge_adapt.py` | Adapt custom-named cartridge imports into promotable Hive layout. | (auto-sync) |
| `src/hive_planner/cartridge_pack.py` | cartridge pack | (auto-sync) |
| `src/hive_planner/cartridge_promote.py` | Promote draft cartridge files into Delta / Spec Kit and stage CL candidates. | (auto-sync) |
| `src/hive_planner/chunker.py` | Chunking | `compiler.pipeline` |
| `src/hive_planner/ci_handoff.py` | ci handoff | (auto-sync) |
| `src/hive_planner/cl_migration.py` | cl migration | (auto-sync) |
| `src/hive_planner/cl_runtime.py` | Continual Learning runtime profiles — Cursor plugin vs IDE-agnostic headless pat | (auto-sync) |
| `src/hive_planner/cli.py` | CLI entry | `docs/specs/*/tasks.md` |
| `src/hive_planner/config.py` | config | (auto-sync) |
| `src/hive_planner/contract_adaptation.py` | Bounded, evidence-backed cross-layer contract detection for bug hunts. | (auto-sync) |
| `src/hive_planner/delta_emit.py` | Delta → cartridge sync | `cartridge-delta-emit-v1` |
| `src/hive_planner/discovery.py` | discovery | (auto-sync) |
| `src/hive_planner/embeddings.py` | Hybrid retrieval index | `embedding-retrieval-v1` |
| `src/hive_planner/emitter.py` | Cartridge emit | `context.cartridge` |
| `src/hive_planner/format_deps.py` | Optional format dependencies (PDF, etc.) for ingest and Load Sources. | (auto-sync) |
| `src/hive_planner/frozen_entry.py` | PyInstaller entrypoint — GUI by default; CLI via subcommand or --hive-cli. | (auto-sync) |
| `src/hive_planner/fs_links.py` | One link check for every module that scans a folder (replaces 8 copies). | (auto-sync) |
| `src/hive_planner/gpu_router/contracts.py` | Shared GPU router contract (cross-compatible with HIVE_CODE_DEV_1 ``dllm/gpu_lan | (auto-sync) |
| `src/hive_planner/gpu_router/dev1_adapter.py` | Adapter: HIVE_CODE_DEV_1 ``dllm/gpu_lane_router`` behind the shared GPU router c | (auto-sync) |
| `src/hive_planner/gpu_router/native.py` | Native GPU router: planner-owned occupancy for speech vs encoder (and plugins). | (auto-sync) |
| `src/hive_planner/gpu_router/switch.py` | Core switch: pick, swap, and roll back the active GPU router backend. | (auto-sync) |
| `src/hive_planner/gpu_router/voice.py` | Planner voice GPU occupancy: speech vs encoder on two cards. | (auto-sync) |
| `src/hive_planner/graph_store.py` | Shared graph memory stores (hook: memory.shared_graph, representation.graph_nati | (auto-sync) |
| `src/hive_planner/ground_truth_mine.py` | Ground-truth mine agent script (hook: planning.rosetta). | (auto-sync) |
| `src/hive_planner/hidden_process.py` | One home for "start a console program without a console window" on Windows. | (auto-sync) |
| `src/hive_planner/impact.py` | Impact packets | `change-impact-v1` |
| `src/hive_planner/implementation_loop.py` | Post-spec coding loop install and readiness | `docs/specs/implementation-loop` |
| `src/hive_planner/indexer.py` | JSON indexes | `context.metadata` |
| `src/hive_planner/launcher/__main__.py` |   main   | (auto-sync) |
| `src/hive_planner/launcher/agent_control.py` | Loopback GUI control plane for mcp-serve talk/home actions. | `workflow.tools` |
| `src/hive_planner/launcher/agent_prompt_templates.py` | agent prompt templates | (auto-sync) |
| `src/hive_planner/launcher/app.py` | app | (auto-sync) |
| `src/hive_planner/launcher/bootstrap_state.py` | Bootstrap detection for linked Cursor workspaces. | (auto-sync) |
| `src/hive_planner/launcher/chat_target.py` | Chat-target adapter: resolve a display name and deliver one phrase. | (auto-sync) |
| `src/hive_planner/launcher/config.py` | config | (auto-sync) |
| `src/hive_planner/launcher/console_win.py` | console win | (auto-sync) |
| `src/hive_planner/launcher/cursor_chat_delivery.py` | Resolve a Cursor composer header and ask the in-workbench submitter to send a ph | (auto-sync) |
| `src/hive_planner/launcher/cursor_submitter/__main__.py` | Do not run this from Hive to submit a chat. | (auto-sync) |
| `src/hive_planner/launcher/home_groups.py` | Home action groups: headings, saved order, and arrange-mode moves. | (auto-sync) |
| `src/hive_planner/launcher/inspect_dap.py` | HD-I005 debugpy listen on mcp-serve (`hive_inspect_dap` / `HIVE_INSPECTOR=1`). | `runtime.inspect` |
| `src/hive_planner/launcher/inspect_debug.py` | HD-I006 MCP-driven bdb debugger on mcp-serve. | `runtime.inspect` |
| `src/hive_planner/launcher/inspect_ring.py` | R6c in-process GUI and mcp-serve inspect rings (64 traces). | `runtime.inspect` |
| `src/hive_planner/launcher/mcp_servers.py` | Cursor `.cursor/mcp.json` hive-planner enable. | `workflow.tools` |
| `src/hive_planner/launcher/messages_window.py` | Messages (pager_system R111): the pager's traffic as a text-message chat for the | (auto-sync) |
| `src/hive_planner/launcher/pager_panel.py` | hive-pager in the launcher (pager_system R110): clusters drawn as the Hive Plann | (auto-sync) |
| `src/hive_planner/launcher/popup_placement.py` | Dialog windows reopen at their last screen position. | `workflow.tools` |
| `src/hive_planner/launcher/service.py` | service | (auto-sync) |
| `src/hive_planner/launcher/shape_images.py` | Pixel rows for one rounded rectangle (launcher-shell-style R3). | (auto-sync) |
| `src/hive_planner/launcher/shell_layout.py` | Window rules for the launcher shell (launcher-shell-style R8-R10). | (auto-sync) |
| `src/hive_planner/launcher/theme.py` | theme | (auto-sync) |
| `src/hive_planner/launcher/touch_focus.py` | Keep the mouse where it is when a touch screen is tapped (launcher-shell-style R | (auto-sync) |
| `src/hive_planner/launcher/user_guide.py` | user guide | (auto-sync) |
| `src/hive_planner/launcher/voice_art.py` | Antialiased raster art for the HIVE Voice bot panel. | (auto-sync) |
| `src/hive_planner/launcher/voice_mic_recorder.py` | Real microphone recorder for the launcher Voice panel (T042 slice 5d). | (auto-sync) |
| `src/hive_planner/launcher/voice_panel.py` | Right-hand HIVE Voice bot visual panel. | `voice.experience` |
| `src/hive_planner/launcher/voice_panel_controller.py` | Controller between the launcher Voice panel and the Voice_Bot runtime (T042 slic | (auto-sync) |
| `src/hive_planner/launcher/window_still.py` | One still picture of a window's client area (lavd-resize-scheduler R7). | (auto-sync) |
| `src/hive_planner/lavd_resize.py` | Resize-chunk scheduler: virtual deadlines plus Thompson sampling. | (auto-sync) |
| `src/hive_planner/local_http.py` | HTTP requests that may target this computer. | (auto-sync) |
| `src/hive_planner/map_sync.py` | map sync | (auto-sync) |
| `src/hive_planner/mcp_server.py` | Stdio MCP so a Cursor agent can call Hive Planner. | `workflow.tools` |
| `src/hive_planner/memory_routing.py` | Autonomous memory candidate routing — split, route, Thompson-sample arms. | (auto-sync) |
| `src/hive_planner/models.py` | models | (auto-sync) |
| `src/hive_planner/normalizer.py` | Format dispatch | `context.document_sourcing` |
| `src/hive_planner/normalizers/csv.py` | csv | (auto-sync) |
| `src/hive_planner/normalizers/docx.py` | DOCX normalize | `cartridge-compiler-v2` |
| `src/hive_planner/normalizers/html.py` | html | (auto-sync) |
| `src/hive_planner/normalizers/pdf.py` | PDF normalize | `cartridge-compiler-v2` |
| `src/hive_planner/normalizers/pptx.py` | pptx | (auto-sync) |
| `src/hive_planner/normalizers/text.py` | text | (auto-sync) |
| `src/hive_planner/notify.py` | Desktop notices that do not enter an IDE chat. | (auto-sync) |
| `src/hive_planner/ocr_runtime.py` | Portable Tesseract OCR runtime for image-only PDF sources. | (auto-sync) |
| `src/hive_planner/pager.py` | hive-pager: one program for agent-to-agent paging (spec pager_system). | (auto-sync) |
| `src/hive_planner/pager_chat.py` | hive-pager Messages (pager_system R111): the mailboxes read as text-message conv | (auto-sync) |
| `src/hive_planner/pager_claims.py` | Wake claims: one wake per page across every wake path (spec pager_system R97, SC | (auto-sync) |
| `src/hive_planner/pager_clusters.py` | Clusters: named groups of agents on the pager, sealed as silos and paged as a wh | (auto-sync) |
| `src/hive_planner/pager_diag.py` | Diagnostics for the pager daemon and for live tests. | (auto-sync) |
| `src/hive_planner/pager_listen.py` | Listener that wakes an idle chat when a page arrives (spec pager_system, D19). | (auto-sync) |
| `src/hive_planner/pager_nests.py` | Nests: each repo's pager is a Nest, and Nests page each other (spec pager_system | (auto-sync) |
| `src/hive_planner/pager_onboard.py` | One-command onboarding for hive-pager (spec pager_system, R101). | (auto-sync) |
| `src/hive_planner/pager_prune.py` | Pruning for hive-pager: keeps the store from growing without bound (R104, R105). | (auto-sync) |
| `src/hive_planner/pager_sessions.py` | Session list reader for hive-pager (spec pager_system, R92, D41). | (auto-sync) |
| `src/hive_planner/pid_check.py` | One process-liveness check for every module (replaces four copies). | (auto-sync) |
| `src/hive_planner/pipeline.py` | Ingest orchestration | `cartridge-compiler-v2` |
| `src/hive_planner/portable_runtime.py` | Portable / frozen runtime — self-contained Spec Kit + Continual Learning deploy. | (auto-sync) |
| `src/hive_planner/project_profile.py` | project profile | (auto-sync) |
| `src/hive_planner/roadmap_status.py` | roadmap status | (auto-sync) |
| `src/hive_planner/rosetta_eject.py` | Export Rosetta Stone planning session contract for external AI tools (Gemini, Pe | (auto-sync) |
| `src/hive_planner/rosetta_nav.py` | Rosetta Stone navigation blocks for agent handoff artifacts. | (auto-sync) |
| `src/hive_planner/runtime_paths.py` | Frozen / portable path resolution for standalone Hive Planner builds. | (auto-sync) |
| `src/hive_planner/sandbox_rank_detect.py` | Read-only bug detector. Emits rank-rows.jsonl lines for H drive repos. | (auto-sync) |
| `src/hive_planner/source4s.py` | Source4s — upload txt/pdf reference files for cartridge-linked agent retrieval. | (auto-sync) |
| `src/hive_planner/spec_drift.py` | spec drift | (auto-sync) |
| `src/hive_planner/text_files.py` | One tolerant text reader for every module (replaces 38 copies). | (auto-sync) |
| `src/hive_planner/translator.py` | Rule-based cartridge drafts | `cartridge-translator-v1` |
| `src/hive_planner/vendor_sync.py` | Vendor manifest and unified upstream pin verification (Stage 9). | (auto-sync) |
| `src/hive_planner/vendor_templates/continual-learning/hooks/continual-learning-stop.py` | Cursor stop hook for Hive continual-learning (Python runtime). | (auto-sync) |
| `src/hive_planner/vendor_templates/continual-learning/hooks/hive_notify.py` | IDE-agnostic Hive Planner popup. | (auto-sync) |
| `src/hive_planner/voice_acp.py` | ACP JSON-RPC adapter over stdio (Voice_Bot T003; hook: cursor.acp). | (auto-sync) |
| `src/hive_planner/voice_audio_devices.py` | Match the saved microphone name to the devices present now (Voice_Bot R53b). | (auto-sync) |
| `src/hive_planner/voice_audio_inspect.py` | Read-only audio-path inspect payload for Moshi stutter diagnosis (no Moshi 0x00) | (auto-sync) |
| `src/hive_planner/voice_bot.py` | Voice_Bot contracts: HIVE-owned session, task, context, and evidence. | (auto-sync) |
| `src/hive_planner/voice_bridge.py` | Local bridge: exposes the pending approval and accepts replies over loopback HTTP. | (auto-sync) |
| `src/hive_planner/voice_connect_progress.py` | Connecting percent for the Voice panel (0–99 while the Moshi gate runs). | (auto-sync) |
| `src/hive_planner/voice_gpu.py` | GPU detection and selection for the local Moshi server (Settings `gpu_index`). | (auto-sync) |
| `src/hive_planner/voice_intent.py` | User-speech intent parser (M2, spec R38). Pure and deterministic; no model call, | (auto-sync) |
| `src/hive_planner/voice_lock.py` | Cross-process runner lock for Voice_Bot (closes the bridge start race). | (auto-sync) |
| `src/hive_planner/voice_mcp_client.py` | Stdio MCP client for Voice_Bot R39 (M4b). Spec: docs/specs/Voice_Bot/spec.md § R | (auto-sync) |
| `src/hive_planner/voice_mcp_gate.py` | Bounded MCP call gate (Voice_Bot R39, M4a). Spec: docs/specs/Voice_Bot/spec.md § | (auto-sync) |
| `src/hive_planner/voice_moshi.py` | T049-T055 / R36-R37: Moshi primary voice layer adapter. | (auto-sync) |
| `src/hive_planner/voice_moshi_generation.py` | R41 generation caps for the Moshi-RAG chat LLM (Qwen). No moshi-rag-src edit. | (auto-sync) |
| `src/hive_planner/voice_moshi_lane.py` | Moshi tool lane (separate from the final-transcript path). Spec: docs/specs/Mosh | (auto-sync) |
| `src/hive_planner/voice_moshi_retrieval.py` | R40 Moshi-turn injection: retrieval snippets into the Kyutai Moshi-RAG reference | (auto-sync) |
| `src/hive_planner/voice_moshi_server.py` | Hive-owned Moshi server lifecycle (OD-1 revised 2026-11-14, operator choice: Hiv | (auto-sync) |
| `src/hive_planner/voice_moshi_stt_worker.py` | Run local speech-to-text in a persistent worker process (launcher-side, no upstr | (auto-sync) |
| `src/hive_planner/voice_personaplex_cutover.py` | PP-T11 / PP13: default `speech_child` flips only when live gates hold (SC-PP8). | (auto-sync) |
| `src/hive_planner/voice_personaplex_prefill_abort.py` | PP-T16 / PP17: Hive abort closes the in-flight handshake so child ``is_alive`` s | (auto-sync) |
| `src/hive_planner/voice_retrieval.py` | R40: read-only retrieval sources for Moshi-RAG and coding (web, SQLite, Postgres | (auto-sync) |
| `src/hive_planner/voice_stt.py` | T042 / T033 S1: faster-whisper STT adapter behind `stt_provider` (Windows, CPU). | (auto-sync) |
| `src/hive_planner/voice_task.py` | Voice_Bot task runner: delegation, state machine, approvals, queue, results. | (auto-sync) |
| `src/hive_planner/voice_tts.py` | Local speech-out for Voice_Bot (R32, OD-2): Pipecat TTS service backed by Window | (auto-sync) |
| `src/hive_planner/wiring_audit.py` | Machine-enforceable Integration wiring audit attestation (CL pre-flight gate). | (auto-sync) |
