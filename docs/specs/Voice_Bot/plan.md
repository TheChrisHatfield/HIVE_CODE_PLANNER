# Plan: Voice_Bot

**Hook:** `workflow.blueprint_first`, `voice.experience`, `integration.strategy`, `agent.handoff`, `agent.sessions`, `agent.events`, `agent.permissions`, `voice.interruption`, `voice.results`, `editor.context`, `cursor.native_chat`, `cursor.acp`, `security.boundaries`, `resource.constraints`, `research.capabilities`, `runtime.inspect`, `change.validation`  
**Spec:** [spec.md](./spec.md)  
**Delta:** [Voice_Bot.md](../../delta/20_micro/Voice_Bot.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before executing this plan.

- **Spec:** [`spec.md`](./spec.md)
- **Tasks:** [`tasks.md`](./tasks.md)
- **Delta micro:** [`Voice_Bot.md`](../../delta/20_micro/Voice_Bot.md)
- **Primary hooks:** same canonical set as the spec.md header (`workflow.blueprint_first`, `voice.experience`, `integration.strategy`, `agent.handoff`, `agent.sessions`, `agent.events`, `agent.permissions`, `voice.interruption`, `voice.results`, `editor.context`, `cursor.native_chat`, `cursor.acp`, `security.boundaries`, `resource.constraints`, `research.capabilities`, `change.validation`)

## Approach

HIVE Code Planner is the system of record. The cartridge compiler and Rosetta mapping provide the feature's planning context; HIVE session/task contracts provide orchestration; provider adapters connect voice, editor, and coding systems. HIVE core owns the contracts. Moshi is the primary voice conversation adapter on every host where a Moshi server runs, Windows included (spec R36, R37). Typed input is the fallback. Coding and editor providers stay behind adapters.

**Moshi refactor sequence (2026-11-14, pending decisions OD-1 and OD-2 in spec R37):**
1. Record the G7 gate (done as `blocked`, evidence-register).
2. Answer OD-1 (who starts the Moshi server) and OD-2 (how HIVE text reaches speech).
3. Add `voice_layer` and `moshi_url` to `VoiceBotConfig`; read them where the speech adapter is chosen (`speech_adapter`).
4. Add a Moshi websocket adapter (handshake, `0x01` audio out, `0x02` text in, duplex) tested against an in-process stub.
5. Route `speak()` per OD-2; keep `hybrid_speech_path()` at `typed_instruction` until a WER row exists.
6. Live G7 probe, then update the R36 gate rows.
7. During a live Moshi call, route `0x02` text to a pending R6 approval (`POST /v1/reply`). Do not create a task and do not require Whisper.

Build the smallest observable bridge first and keep provider-specific behavior behind adapters.

**Live agent control (R6b, 2026-11-17):** the GUI owns a loopback HTTP plane; Cursor `mcp-serve` only POSTs allow-listed actions (talk uses `VoicePanel.apply_mic` → `on_mic`). Handshake stays in the launcher. Rebuild the portable after source lands.

**Inspector (R6c):** desktop HD-I001 records a `correlation_id` on talk. Voice_Bot T058 is the proof that the trace names `on_mic`, not a second tracer. No `sys.settrace` on the operator GUI. T042 stays open.

1. Record capability evidence for the installed Cursor, extension, Pipecat, and Moshi versions.
2. Prove a read-only persistent ACP session with streamed updates and a contextual follow-up.
3. Add a normalized task/event model and a narrow delegation interface.
4. Add the Cursor extension context snapshot and visible task/approval state.
5. Add permission handling, queued follow-ups, cancellation, and recovery.
6. Test voice transcription, tool selection, interruption, and result narration independently.
   - Before the contract and queue work (T005, T009), add the `voice_bot` config object (T001a) so every R21 limit and R24 budget is read from one place.
7. Run the native-chat checklist (R19, all four questions) in Phase 4 (T012), after the ACP read-only path in step 2 is proven, so the ACP fallback is the baseline it is compared against. Native handoff is selected only if all four are answered yes on a pinned version (R4); otherwise the ACP fallback stays the coding session. Build order does not decide the priority; evidence does.
8. Enable edits only after the read-only and safety gates pass (R33 latch, T025).
9. Maintain [evidence-register.md](./evidence-register.md) as gates G0–G6 close.
10. Live G2 probe is T023 (R31). Spoken playback adapter is T024 (R32). Neither is closed by fixture tests.
11. Live G6 permission probe is T026 (R34). Fixture permission tests never write G6 pass. Production edits stay off until the R33 config latch.
12. After a live `unguarded_write`, T027 stops the ACP child on the first gated refuse so the probe file cannot land later. Unknown server requests are errors, not `result: null`.
13. G1 closes as `labeled_acp_fallback` when G1a–G1d are `fail` and G2 has run (T028). Native handoff is not claimed.

## Cartridge pipeline (operational)

```powershell
py -3.11 -m hive_planner ingest --embed
py -3.11 -m hive_planner emit --feature Voice_Bot --force-delta --emit-rules-seeds
py -3.11 -m hive_planner translate --input "context-library/sources/imported/Mushi AI_Cursor a.md" --feature Voice_Bot --no-promote
py -3.11 -m hive_planner emit --feature Voice_Bot --force-delta
py -3.11 -m hive_planner spec-drift-check --feature Voice_Bot
```

Use `translate` for classification mining; merge distilled bullets into spec manually. Re-emit before promote so draft specseed does not overwrite curated spec.

### Sourcing feedback loop (Rosetta)

1. **Ingest** refreshes embeddings so `emit` retrieval tracks new research.
2. **Emit** rewrites `cartridge/source-context.md` (top excerpts + hooks)—read this before spec edits.
3. **Translate --no-promote** classifies a chosen source into draft cartridge layers; inspect `translator-status.json` counts and rejections.
4. **Merge** build sequence, ownership, and transport boundaries into [spec.md](./spec.md) (see R16, *Build order*, *Runtime delegation sequence*).
5. **Drift-check** confirms spec handoff still matches `AGENTS.md` active lane.

Latest loop (2026-11-09): emit + translate on `Mushi AI_Cursor a.md`; spec updated from `source-context` excerpts (ACP bridge, extension limits, `voice.results`); G0–G6 unchanged in evidence register.

## Gap cascade (4 loops, 9-second pauses)

Process for closing spec gaps. Each loop is a neuron in a cascade: it takes the previous neuron's output as its only input, applies one transform, and emits one typed signal. Raw context does not skip forward.

| Neuron | Input signal | Transform | Output signal |
|---|---|---|---|
| L1 Probe | workspace artifacts: `spec.md`, `plan.md`, `tasks.md`, Delta micro brief, `evidence-register.md` | list candidate gaps as text; no edits | candidate gap list |
| L2 Check | candidate gap list | keep a gap only if it cites one R-row, task, gate, or SC and the artifacts disagree or are silent; drop the rest | confirmed gap list |
| L3 Patch | confirmed gap list | edit only the artifacts each confirmed gap names; add no requirement without an R-row or gate | patched artifact set |
| L4 Review | patched artifact set | cross-check against plan, tasks, and micro brief; run `emit --feature Voice_Bot --force-delta` then `spec-drift-check --feature Voice_Bot` | accepted set, or fail signal to L3 |

**Firing rule:** a neuron fires only when its input is non-empty. An empty confirmed-gap list at L2 ends the cascade with nothing patched.

**Feedback rule:** an L4 fail signal returns to L3 once. A second L4 failure is recorded as an open gap in the `tasks.md` validation log, not as closed.

**Pause rule:** a 9-second pause separates L1→L2, L2→L3, and L3→L4 (provisional, set by the owner). The pause is a cadence for reading each signal before the next neuron fires. It is not a product timeout and does not belong in the `voice_bot` config (R21 covers product limits only).

**Seeded gaps (2026-11-09 pass, applied):** R5/R26 session-end discard; R20/R26 restart reconnect; R6 `question` reply; R8 missing record maps to `unknown`; plan step for T001a before T005/T009; micro brief R25–R29; G6 gate on T015. L1 re-checks these on each run.

## Local RAG LLM (R41, llama.cpp Profile A)

**Profile A:** operator-run `llama-server` on `127.0.0.1:8002` (CPU) for Moshi-RAG **chat**. **Profile B:** remote `/v1` (G7 vLLM allowed). Hive only probes `LLM_BASE_URL` and copies `moshi_rag_env`. Do not load GGUF in `hive_planner`. Do not autostart the LLM.

1. LL-T001: CPU `-ngl 0` llama.cpp; no `CUDA_VISIBLE_DEVICES` set by the script. GPU 0 = Moshi; GPU 1 = encoder. Script rewritten (`scripts/start_moshi_rag_llm.ps1`); flags need `llama-server -h` on the operator binary.
2. LL-T002/003: `install_llm_temperature` always (wraps `LLMClient.__init__`); `--max-reference-tokens 96` always on the server argv (`moshi_server_argv`). R40 retrieval install stays gated on sources. No `max_tokens` wrapper.
3. LL-T004: Moshi-shaped POST **and** `llama-bench` prefill vs decode; sweep threads; record llama.cpp **1.0+** version. Dense 1.5B: no `--n-cpu-moe`. Slow 1.5B → LL-T005 ngram on 1.5B. Fast 1.5B + worse quality → 3B. `rag_timeout` 1.5 s unchanged. 1.0 is not a claimed CPU speedup.
4. Do not rewrite G7. Do not close R41 on a TurboQuant fork or MoE expert-cache/APEX (dense 1.5B; 4096 ctx; latency-bound). Engine extras (mix then `f8_e4m3`, per-tile codebook, fat/thin KV if the binary can split types, GPU 1 batch-1 FA) are operator-binary work after LL-T004/LL-T007, not Hive src and not close-out.

Tasks: LL-T001–LL-T004 (core), LL-T005–LL-T007 (extras), LL-T008 (engine transfer after LL-T007, not close-out). Operator recipe: [operator-moshi-rag-env.md](./operator-moshi-rag-env.md), [plan-llamacpp-rag-llm.md](./plan-llamacpp-rag-llm.md).

## Architecture

HIVE owns voice-session lifecycle, cartridge/context resolution, task identity, event normalization, permissions, and evidence. Implementation files: `voice_bot.py` (contracts), `voice_acp.py` (ACP), `voice_task.py` (submit, queue, broker), `voice_bridge.py` (loopback HTTP local-service). A voice adapter owns audio/transcription. A controller chooses bounded tools. A Cursor extension adapter (`extensions/hive-voice-bot/`) owns editor snapshots and polls visible approvals (T008). Host submit sends the T007 `editor_snapshot` on `POST /v1/submit` (R2). A coding adapter owns either a verified native handoff or a separate ACP session. The HIVE task registry is the source of truth for progress and outcomes.

## Key contracts

- `ContextSnapshot`: workspace, file, selection, document version, dirty state, diagnostics, instruction.
- `Task`: task id, session id, context id, state (one of the R20 values), approval state, evidence, and outcome. `client_request_id` is the submit dedupe key (session id + client request id).
- `Event`: normalized transcript, progress, approval, completion, failure, interruption, or cancellation event.
- `SpokenUpdate`: short text derived only from recorded task evidence.

## HIVE integration layers

1. **Cartridge layer:** resolve active feature context through Rosetta hooks and preserve source traceability.
2. **Planning layer:** map spoken intent to HIVE feature/spec/task context without bypassing Spec Kit artifacts.
3. **Orchestration layer:** manage voice sessions, coding tasks, approvals, events, and recovery.
4. **Adapter layer:** connect selected voice, editor, and coding providers behind stable HIVE contracts.
5. **Evidence layer:** retain written results and produce grounded spoken summaries.

## Safety constraints

- Serialize coding turns per owned session until live steering is proven.
- Keep the protocol reader active while approvals are pending.
- Never auto-approve writes or commands.
- Bind all actions to workspace and task identifiers.
- Show diffs and detect stale buffers before writes.
- Validate paths against the bound workspace, authenticate local-service connections, and validate tool arguments before dispatch (R23, T017).
- Measure audio latency and resource use on the pinned runtime; do not assume targets (R24, T018).
- Voice_Bot deploy uses the Hive `voice` extra (`moshi`, `pipecat-ai`) plus `voice-bot ensure-runtime --install`. Cursor CLI uses the official installer when missing (R30, T021).

## Validation strategy

Use integration tests or scripted capability checks for the ACP round trip, the R8 test-state mapping, speech cadence, the `unknown` disconnect path, approval-kind matching (write, plan, question), contextual follow-up, event routing, permission denial, cancellation, disconnect recovery, and evidence-backed spoken output. Keep native-chat and Moshi claims marked unresolved until reproduced on pinned versions. Restart, call-end, approval-concurrency, snapshot-scope, and dedupe-scope cases (R25–R29) run in `tests/test_voice_bot_edges.py` (T020).

## Gap-fill prop (sequence 4, after T028)

Confirmed wiring gaps (2026-11-11) are tracked in [gap-evaluation-plan.md](./gap-evaluation-plan.md). Execution order, spec patches, and tasks T029–T040 live in [gap-fill-proposal.md](./gap-fill-proposal.md). Haiku 100k § Prompt references that prop for one micro-task per turn.
