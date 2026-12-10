<!--
meta:hook_id: voice.moshi
meta:status: listed
-->

# Feature Micro Brief: PersonaPlex_migrate

**Hook:** `voice.moshi`, `voice.pipeline`, `voice.llamacpp_rag`, `change.validation`  
**Related:** Replaces Voice_Bot Moshi-RAG **speech**. R40 retrieve + R41 llama.cpp LLM remain. Voice_Bot R52 points here.

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before using this feature brief.

- **Spec:** [`docs/specs/PersonaPlex_migrate/spec.md`](../../specs/PersonaPlex_migrate/spec.md)
- **Plan:** [`docs/specs/PersonaPlex_migrate/plan.md`](../../specs/PersonaPlex_migrate/plan.md)
- **Tasks:** [`docs/specs/PersonaPlex_migrate/tasks.md`](../../specs/PersonaPlex_migrate/tasks.md)

## Scope

Replace Voice_Bot Moshi-RAG speech with PersonaPlex after **Kyutai-level RAG port** and **proper q8** (PP11 follow-up: QLinear, loader dtype, graphs, bf16 vs q8). Forced text is not RAG close-out. Hive panel. Cutover PP13.

## Code map (target)

| Piece | Where |
|---|---|
| NVIDIA snapshot (read-only) | `code-improvements/personaplex` |
| Working copy | `code-improvements/personaplex-migrate` (PP-T2) |
| Proper q8 | working copy `utils/quantize.py`, `loaders.py`; Hive `scripts/personaplex_q8_local.py` (PP-T10a–e) |
| Moshi-RAG (RAG ground truth, read-only) | `D:\DRIVE_DOWNLOADS\moshi-rag-src` |
| Retrieve | `src/hive_planner/voice_retrieval.py` |
| RAG condition | working copy `conditioners/` + `LMGen.update_streaming_sum_tensors` |
| Hive panel / gate | Step into `_listen_gate` / `_q8_preflight` / `moshi_child_env` (PP10 + **PP20**). Selective child wraps. No second autostart. No copy of `moshi_q8_server.py`. |

## Edge rules

- Nested 1.0 s retrieve + 1.5 s LLM; R41 launcher wraps; `retrieval_enabled` / `install_retrieval_off`; `HIVE_REF_DISABLE`. Wired loop: Rule B → `HIVE_RETRIEVAL_SOURCES` → `collect_lines` (today `hive_rag_kb` docs) → Qwen `:8002` (no tools) → `/embed` → `streaming_sum`. Live web = `kind` `web` on `retrieve()`, not Qwen/PersonaPlex (spec PP3 loop).
- Pin voice+role only; NVIDIA **context 2048** (not Moshi-RAG 3000); streaming_sum additive (SC-PP3 prefix **frame count**); R46 one-frame-then-zero on **≥2** steps for SC-PP2; `cfg_coef` 1.0. `collect_lines` in `voice_retrieval`; wrap `voice_moshi_retrieval.install_from_env`. Empty or whitespace-only `text_prompt` uses the NVIDIA teacher role (no CS demo rotation); empty `voice_prompt` clears leftover `.pt`; Hive skips 100 s silence-prewarm on PersonaPlex. Listen opens the mic during Connecting so prefill wait is not a deaf window. Live `opus_loop` keeps ~1 s of mic (12 columns, drop older), steps one leftover column even when Opus is quiet, and does not `await` Rule B on that loop; Hive dumps leftover agent playback when the mic is loud.
- Cutover (PP13) after SC-PP2, SC-PP3, SC-PP6, SC-PP7, SC-PP11, PP-T9. PP-T8 handshake smoke ≠ SC-PP7.
- Isolated `moshi` `PYTHONPATH`; `hive_planner` from site-packages.
- R43 A/B on text-token speaker change; R44/R45 = PP14.
- Dim mismatch fail-closed (no train in this feature).
- PP15: pin = identity; streaming_sum = knowledge (neither upstream tree ships both).
- PP16 local `.pt` voice; PP17 prefill abort on hold drop.
- Listing this lane does not start CodeSpec.
- PP21: after `0x00`, 12.5 Hz; no STT in `opus_loop`; skip live `other_mimi` codec; R49/R50 on this server (not assumed fixed).
- PP22: I1–I10 inject sites; apply_pending in `step`; graph-arg streaming_sum (G170–G173).
- PP23: `hive_inspect_audio` keeps `q8 step`/`q8 recv` lines. Voice change = reconnect + query (no mid-call opcode).
