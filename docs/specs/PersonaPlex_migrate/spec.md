# Spec: PersonaPlex_migrate

**Feature Branch:** `PersonaPlex_migrate`  
**Created:** 2026-11-21  
**Feature id:** `PersonaPlex_migrate`  
**Hook:** `voice.moshi`, `voice.pipeline`, `voice.llamacpp_rag`, `change.validation`  
**Status:** listed lane (AGENTS.md). Listing does not start CodeSpec. Spec Kit sections below are filled (User Scenarios, Edge Cases, Functional Requirements, Key Entities, Success Criteria, Assumptions).  
**Delta:** [PersonaPlex_migrate.md](../../delta/20_micro/PersonaPlex_migrate.md)  
**Related:** Voice_Bot R36 (duplex still Moshi-family), R40 (`collect_lines`), R41 (llama.cpp remains the RAG **LLM**). Voice_Bot R52 points here. This feature **replaces** Moshi-RAG as Voice_Bot’s speech backend.  
**Trees:** Moshi-RAG `D:\DRIVE_DOWNLOADS\moshi-rag-src` (**RAG modification ground truth**, read-only). NVIDIA snapshot `code-improvements/personaplex` (read-only). Working copy default `code-improvements/personaplex-migrate`.

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before implementation.

- **Delta micro:** [`PersonaPlex_migrate.md`](../../delta/20_micro/PersonaPlex_migrate.md)
- **Plan:** [`plan.md`](./plan.md)
- **Tasks:** [`tasks.md`](./tasks.md)
- **Pipeline scan:** [`../Voice_Bot/research/personaplex-pipeline.md`](../Voice_Bot/research/personaplex-pipeline.md)

## Goal

Replace Voice_Bot’s Moshi-RAG **speech server** with a quantized PersonaPlex working copy that has had **the same class of RAG work Kyutai did when they turned Moshi into Moshi-RAG** — not a prompt or forced-text workaround.

Ground truth is `D:\DRIVE_DOWNLOADS\moshi-rag-src` (read-only): `conditioners/`, `ConditionFuser` / `streaming_sum` in `models/lm.py`, `server_conditioner.py`, `RAGManager`, `LLMReferenceGenerator`, `channel._async_update_reference`. Diligence is a **file-and-tensor delta** of that tree versus PersonaPlex, then **porting those modules** into `personaplex-migrate` until retrieve → LLM → **encoder → `update_streaming_sum_tensors`** is a real path.

(1) Inventory that delta (PP0). (2) Port architecture + encoder contract (PP2). (3) **Proper q8** of 7B linears with the same diligence as Hive/Kyutai Moshi-RAG quantize (PP11), not a one-shot export. (4) Hive Voice_Bot (PP10). (5) Cutover (PP13).

`step_reference_text` / stuffing `Information:` into `text_prompt` is **not** RAG close-out (PP12). R41 llama.cpp stays the RAG chat LLM. R36 stays Moshi-family duplex in Hive.

## Separation rule

- After close-out, Hive does not run moshi-rag as the speech server. `moshi-rag-src` stays **read-only ground truth** for RAG code shape (PP0). Do not edit that tree.
- Hive `collect_lines` (R40) is reused from `hive_planner.voice_retrieval`. After `LLMReferenceGenerator` is **ported into the working copy**, the q8 launcher wrap **`voice_moshi_retrieval.install_from_env` still applies** (same as Moshi-RAG). “Wrap does not apply” is wrong.
- NVIDIA snapshot stays unmodified. Work in `code-improvements/personaplex-migrate`.

## Tree map (2026-11-21 scan)

Both packages install as `moshi` (`python -m moshi.server`). **PYTHONPATH chooses the tree.** Mixing them is refused (PP7).

```text
moshi-rag-src/moshi/moshi/          personaplex/moshi/moshi/
  server.py                         server.py
  server_conditioner.py             (none)
  run_inference.py                  offline.py
  inference_utils/                  (none)
  reference/                        (none)
  llm/                              (none)
  stt/                              (none)
  conditioners/                     (none)
  models/  lm.py loaders.py         models/  lm.py loaders.py
  modules/ streaming transformer    modules/ streaming transformer
  quantization/  (Mimi VQ)          quantization/  (Mimi VQ)
  utils/  quantize.py (QLinear)     utils/  compile.py  (no QLinear)
```

Moshi-RAG RAG chain (**ground truth** — this is the architecture to port, not a list of nicknames):

| Step | File | Role |
|---|---|---|
| Context | `inference_utils/turn_manager.py` | `user:` / `moshi:` lines |
| Trigger | `inference_utils/rag_manager.py` | background generate, 1.5 s LLM bound |
| Write line | `reference/llm_reference_generator.py` | `process_reference_text` then `LLMClient.generate` |
| Hive retrieve | `voice_retrieval.collect_lines` + `voice_moshi_retrieval.install_from_env` | prepend lines; wrap `generate_reference_text` |
| Encode line | `server_conditioner.py` + `conditioners/` | ARC HTTP |
| Live condition | `channel.py` `_async_update_reference` | `update_streaming_sum_tensors` |

PersonaPlex talk chain (modify in the working copy):

| Step | File | Role |
|---|---|---|
| Persona | `server.py` query `text_prompt` / `voice_prompt` | `<system>` wrap |
| Prefill | `models/lm.py` `step_system_prompts_async` | voice, silence, text tokens, silence |
| Pin | `lm.py` `_finish_system_prompts` | pin KV of that prefix |
| Duplex | `server.py` `opus_loop` | Mimi encode → `LMGen.step` → decode; recv kind 1 only |

```text
Kyutai Moshi-RAG (ground truth):
  context -> retrieve -> LLM -> ARC encoder -> streaming_sum on LMGen
PersonaPlex today:
  voice+role prefill -> pin -> audio step  (no conditioners package)
Due diligence:
  port conditioners + fuser + RAGManager + encoder contract into the working copy
  prove tensors on a step, then Hive cutover
Refused as RAG:
  forced text tokens / system-prompt facts as a stand-in for streaming_sum
```

## Requirements

### PP0 — Moshi-RAG is the modification ground truth (same diligence as Kyutai)

`D:\DRIVE_DOWNLOADS\moshi-rag-src` is the **ground truth** for how Moshi was made Moshi-RAG. Implementers shall:

1. **Diff** PersonaPlex `models/lm.py` / `loaders.py` against Moshi-RAG’s (condition_provider, fuser methods `sum` / `cross` / `prepend` / `streaming_sum`, `update_streaming_sum_tensors`).
2. **Port** the packages Kyutai added: `conditioners/`, `reference/`, `llm/`, `inference_utils/` (RAG pieces), `server_conditioner.py` (or Hive-owned encoder child with the same HTTP contract).
3. **Load (PP0.3)** conditioner/ARC weights the Moshi-RAG **encoder** way (PP19): separate child, `reference_with_time` keys only, Hive frombuffer reader. Voice_Bot R49: ~184 `condition_provider` tensors are **not** the speech LM file. Do **not** `load_state_dict` those keys into PersonaPlex 7B. Working-copy `PYTHONPATH` for that child, not `moshi-rag-src`. Weight **files** may still be the Moshi-RAG ARC checkpoint on disk (read-only).
4. **Prove** one turn: retrieve + LLM + encoder tensor + `LMGen.update_streaming_sum_tensors` **and** `apply_pending_streaming_sum_condition` consumed on **at least two** `LMGen.step` calls (R46 one-frame-then-zero). Update-only without per-step consume does not prove PP2.

Do not edit `moshi-rag-src`. Do not treat a missing `ConditionProvider` on NVIDIA 7B as permission to skip the fuser. If dims or weights mismatch, **fail closed** (record the dim table in PP-T12; SC-PP2 does not pass). Scan (2026-11-21): Moshi-RAG `config-rag.json` and PersonaPlex `_lm_kwargs` both set transformer **`dim` 4096**; ARC `out_dim` is 4096. That is a kwargs match, **not** SC-PP2. Live `update_streaming_sum_tensors` can still fail (missing `condition_provider` tensors on NVIDIA 7B, dtype, device). **Training** a new conditioner is a **new spec row**, not this feature’s close-out, and not a text-token bypass.

| Ground-truth | Role |
|---|---|
| `conditioners/` + `loaders.get_conditioner_provider` | Condition tensors |
| `models/lm.py` fuser + `update_streaming_sum_tensors` | Live RAG condition |
| `server_conditioner.py` / ARC HTTP | Encode reference text |
| `rag_manager.py` + `llm_reference_generator.py` | Trigger + LLM line |
| `inference_utils/reference_hold.py` | R48 disable + R47 hold (default 1) |
| Hive `voice_retrieval.collect_lines` + `voice_moshi_retrieval.install_from_env` | R40 caps 3/8/4000; wrap after port |

### PP1 — Working copy only

Edits land in `code-improvements/personaplex-migrate` (or another operator-named folder), copied from `code-improvements/personaplex`. Do not edit `D:\DRIVE_DOWNLOADS\moshi-rag-src`. Do not edit the NVIDIA snapshot in place.

### PP2 — RAG last hop is Moshi-RAG conditioning (not a text workaround)

The working-copy **7B `LMGen`** shall grow Moshi-RAG **pending + consume** (`streaming_sum` buffers, `update_streaming_sum_tensors`, `apply_pending_streaming_sum_condition` inside `step`) and the **embedding add**. `ConditionProvider` / ARC **`get_conditioner_provider` live in the encoder child** (PP19), not as weights loaded into the 7B. The 7B does **not** construct `ConditionFuser` as a second encoder. After `generate_reference_text`, the server shall POST `/embed` (PP18) and apply that tensor on the live stream, same as `channel._async_update_reference`.

Per-slot `update_streaming_sum_tensors` requires **`cfg_coef == 1.0`** (moshi-rag `LMGen` assert). Hive shall not enable classifier-free guidance on this path.

**Consumption (inherit Voice_Bot R46):** encoder tensor is `[1, T, dim]`; `apply_pending_streaming_sum_condition` uses **one frame per step**, then zeros. That is upstream Moshi-RAG, not a PersonaPlex bug. **R47** `HIVE_REF_HOLD_FACTOR` (repeat frames) may be ported with **default 1 (off)**. Hold is an experiment. It does **not** satisfy PP2, SC-PP2, or close-out.

A helper that only forces tokenizer ids (`step_reference_text`) may exist as a **debug probe**. It does **not** satisfy PP2, SC-PP2, or feature close-out.

### PP3 — Retrieve then LLM, same clocks as Voice_Bot R40/R41

On a user-turn trigger: last `user:` line → `collect_lines` (1.0 s, caps 3 / 8 / 4000, `BLOCK_LABEL` unchanged) → chat LLM at `LLM_BASE_URL` (1.5 s, `max_tokens` 96, temperature 0). Nested clocks. Timeout or failure yields empty reference; duplex continues.

The PersonaPlex **launcher** (`scripts/personaplex_server.py`, created in **PP-T8**, not PP-T4) installs the same wraps as `moshi_q8_server.py` **after** those classes exist in the working copy (**PP-T4** ports `llm/` + `reference/` only). Wraps: `install_llm_temperature` **always**, R41 cap **96 on the LLM client** (do **not** pass `--max-reference-tokens` into NVIDIA `server.main`), R40 `voice_moshi_retrieval.install_from_env` when `HIVE_RETRIEVAL_SOURCES` is set, `install_empty_turn_seed` always. When Voice_Bot `retrieval_enabled` is false, the parent sets `HIVE_RETRIEVAL_ENABLED=0` and the launcher installs **`install_retrieval_off` last** (same as `moshi_q8_server.py`). Voice_Bot **R40/R41 prose** names `retrieval_sources` / `HIVE_RETRIEVAL_SOURCES`; the **Settings switch** `retrieval_enabled` is Hive **code** (`moshi_child_env`) even if those R-rows do not title it — this feature still inherits that switch. Ported RAGManager honors **`HIVE_REF_DISABLE=1`** in the **working copy** (same env as Voice_Bot R48; R48’s “no Hive code changes” applies to `hive_planner`, not to the port). Duplex continues. Two switches; Hive Settings uses `retrieval_enabled`. Neither is a text-token RAG stand-in.

Port Kyutai `llm/` + `reference/` **with** `clean_reference_text` (strip `Reference:` / empty on `Human:` echo) and the **prompt template files** next to that package. `LLMClient` still talks `LLM_BASE_URL`. Do not reimplement a second HTTP client.

**Loop as wired (2026-11-24, operator `speech_child=personaplex`, one `docs` source):** this is one retrieve-then-LLM-then-encoder path, not a tool loop.

1. Working-copy `moshi/server.py` `handle_chat`: duplex text-token speaker change user→model → `maybe_trigger_rule_b` (PP6 / Voice_Bot R43 Rule B) → `RAGManager.trigger` (`wait_steps=0`).
2. Parent `moshi_child_env` writes validated `retrieval_sources` to child env `HIVE_RETRIEVAL_SOURCES`. `scripts/personaplex_server.py` installs `voice_moshi_retrieval.install_from_env` on `LLMReferenceGenerator` when that var is set.
3. The wrap’s `collect_lines` (`voice_retrieval.py`) uses the last `user:` line as the query. Configured source today is `hive_rag_kb`, `kind` `docs`, target `.hive/voice-bot/retrieval-docs` (local `.txt`/`.md` only).
4. Snippets prepend onto `process_reference_text` output under R40 `BLOCK_LABEL` (caps 3 / 8 / 4000, 1.0 s budget). Then `LLMClient.generate` POSTs `chat.completions` to Profile A llama.cpp on `:8002` (Qwen). That call has **no** `tools` / function-calling array. Hive R41: `max_tokens` 96, temperature 0, first line only, `rag_timeout` 1.5 s on the LLM.
5. `_handle_reference` → `async_update_reference` → `POST {REFERENCE_ENCODER_URL}/embed` (PP18).
6. Encoder tensor → `LMGen.update_streaming_sum_tensors` (PP2). Duplex continues.

There is **no** PersonaPlex → Qwen → web-tool → back hop. Qwen never searches. PersonaPlex `TOOL:` lines are the Moshi_Tool_Lane coding/MCP proposals, not RAG retrieve.

**`kind` `web` gap:** adding a `retrieval_sources` entry `kind` `web` (or `custom_http`) with `{query}` in an `http(s)` `target` changes **only** step 3: `retrieve()` does HTTP GET, parses JSON snippets (`voice_retrieval.retrieve`). Same prepend, same Qwen one-liner, same `/embed`, same `streaming_sum`. A failed GET adds `- [name] retrieval failed: …` and the turn still runs (R40). Do not treat that GET as Qwen tool-use. Do not autostart llama.cpp. Do not invent a second retriever inside PersonaPlex.

**Live-web placement:** Perplexity-scale live web retrieval belongs in a search backend or Hive `retrieval_sources` of `kind` `web`, not inside Qwen (`LLMClient` has no tools; 96 tokens / 1.5 s) and not inside PersonaPlex (Rule B still calls this same `RAGManager`). Fetch outside both; Qwen writes the short reference paragraph; PersonaPlex speaks after encoder inject.

### PP4 — LLM and retrieve stay off GPU 0

The 7B stays on the Moshi GPU. The RAG **encoder** is required for PP2 (GPU 1 / loopback HTTP, same role as Voice_Bot D1). llama.cpp stays off GPU 0 (R41).

### PP5 — Pin persona, not RAG

`--pin-system-prompt` may pin voice + original role. Streaming-sum RAG frames follow Moshi-RAG’s per-turn update, not a pinned system-prompt dump of retrieved text.

Keep NVIDIA **`context` 2048** (and existing `max_pinned_frames`). Do **not** silently copy Moshi-RAG `config-rag.json` **context 3000**. Pin length is the persona prefix in this 2048-window model.

**SC-PP3** means the **persona prefix length** (pinned KV frames) is unchanged after a RAG sum. Streaming_sum is **additive** on later steps (`pending_streaming_sums`, port with PP2). If pin KV is rewritten or dropped after sum, SC-PP3 fails — do not redefine “unchanged” as “sounds similar.”

Kyutai had no pin. Diligence: **do not** `update_streaming_sum_tensors` during `step_system_prompts_async` / pin. First RAG apply is after `0x00`, on duplex `step` only (G80). Embedding-add does not call `pin_kv_prefix` again.

### PP6 — RAG is not on the 80 ms audio step

`opus_loop` shall not await retrieve+LLM inside `LMGen.step`. Background generate (RAGManager); then encoder + `update_streaming_sum_tensors` between frames, as Moshi-RAG does.

**When (inherits Voice_Bot R43):** Rule A — no RAG generate while the user is speaking. Rule B — one generate when the turn hands from user to model, using completed `user:` text. Port `reference_trigger_policy` + the `turn_manager` pieces those rules need into the **working copy** (not into `hive_planner`; R43 “Hive does not vendor” still holds for Hive src). PersonaPlex has no Gradium STT VAD. Until a VAD exists in the working copy, the user/model boundary is the duplex **text-token speaker change** (user text tokens stop / model text tokens start). R44 pause and R45 empty-buffer hand-back **need VAD**; they are **PP14**, not SC-PP2 close-out.

Moshi-RAG also triggers on **`rag_token_id` 4** while the model speaks. PersonaPlex loaders have **no** `rag_token_id`. SC-PP2 / live Hive RAG **do not** require that token. Do not invent vocab id 4. Optional later if a measured 7B text piece equals `[RET]`.

`RAGManager.trigger` needs an **`asyncio.TaskGroup`** (moshi-rag `Channel.run`). NVIDIA `handle_chat` only uses `asyncio.create_task` + `wait FIRST_COMPLETED`. Working-copy `handle_chat` shall host a **session `TaskGroup`** that `trigger` uses (`async with`). Do not invent a second scheduler. **`RAGManager.step()`** runs once per audio frame when `wait_steps > 0` (clock only; **not** the LLM). Rule B uses **`wait_steps=0`** (same as moshi-rag channel turn-end).

### PP18 — Encoder HTTP is Moshi-RAG’s `/embed` (named)

Live last hop after the LLM line is **`get_conditioning_remote_async`** (`inference_utils/utils.py`): `POST {REFERENCE_ENCODER_URL}/embed` JSON `{"text": ...}`, response **safetensors** key `tensor`, shape `[1, T, dim]`. Then squeeze to `[T, dim]`, optional R47 hold (default 1), `update_streaming_sum_tensors([tensor])` for slot 0.

Empty text still posts (moshi-rag does). Timeout/HTTP failure: no tensor update; duplex continues. Do not invent a second encoder API.

Hive does **not** need moshi-rag UI frames `\x07` / `\x09` (`referencetext`). Those are Kyutai web UI. Skip them.

### RAG compatibility map (vs Moshi-RAG — 2026-11-21)

Same **behavior**, not the same **Channel/STT/batch** process. Port organs into NVIDIA `opus_loop` / `LMGen.step`.

| Moshi-RAG organ | PersonaPlex today | Spec |
|---|---|---|
| `LLMReferenceGenerator.process_reference_text` | none | Port **same method name** (Hive `install_from_env` wraps it). Caps 96 via Hive wrap, not upstream 512. |
| `RAGManager.trigger` + `async with` | none | Port; TaskGroup in `handle_chat` (G60). |
| `get_conditioning_remote_async` `/embed` | none | **PP18** (was unnamed). |
| `LMGen.update_streaming_sum_tensors` | none | PP2. |
| `apply_pending_streaming_sum_condition` **inside each step** (`batch_runner`) | none | **Must be inside working-copy `LMGen.step`** (G61). Setting pending without consuming per frame is not Moshi-RAG. |
| `ConditionFuser` streaming_sum in transformer forward | none | PP19 / I4: **add** after `embed_codes` before `transformer`. Encoder owns fuser map. |
| `loaders.get_conditioner_provider` | none | **Encoder child**, not 7B `get_moshi_lm`. 7B file has no `condition_provider.*`. |
| `first_speaker` LUT prepend | NVIDIA pin | Skip (PP19). |
| `channel._handle_reference_text` UI `\x07` | NVIDIA has no extra opcodes | **Out of scope** for Hive. |
| `rag_token_id` 4 trigger | no kwargs | **Not** SC-PP2 (G62). |
| `Channel` + STT + `batch_runner` | `opus_loop` slot 1 | Do not port those processes. Copy the **functions** into `server.py` / `lm.py`. |

**Improvements (adopted):** PP18 HTTP named; apply_pending-in-step required; Hive wrap method name frozen; no UI opcodes; no fake rag token; TaskGroup named.

### PP19 — Split like Kyutai: ARC in the encoder process, add on the 7B (diligence)

Kyutai did **not** run `multi_arc_encoder` inside the live speech step. They:

1. **Encoder child** (`server_conditioner.py`): `conditioners/` + fuser map `streaming_sum: ["reference_with_time"]`. Weights from moshi checkpoint keys `condition_provider.conditioners.reference_with_time.*` (Hive **frombuffer** load, session 27 — port that, not vanilla `load_file`).
2. **Speech LM:** `forward_text` does `input_ = input_ + streaming_sum_condition` with **one frame** `[B, 1, dim]` (lm.py). `LMGen` holds `condition_streaming_sum` + `pending_streaming_sums`.

PersonaPlex equivalent: **after** `apply_pending` in `LMGen.step`, add one frame **after `embed_codes`, before `transformer`**, shape `[B,1,4096]` (PP22 **I4**). NVIDIA `forward_embeddings` today is **transformer-only** — do not treat that name as the add site. Capture a wrapper that takes `(sequence, streaming_sum)` (G170). Do **not** construct `ArcEncoderConditioner` on GPU 0. Do **not** load 184 `condition_provider` tensors into the 7B file. Fail closed if `/embed` tensor dim ≠ 4096.

Kyutai **`first_speaker` LUT prepend** is **not** required. PersonaPlex identity is pin + voice prompt (PP15). Do not prepend `SPEAKER_MAIN` as RAG close-out.

Graphed `CUDAGraphed(forward_codes)` must see the **same** add (PP22 I4: pass the sum tensor as a **graph argument**, like Kyutai `graphed_main(..., condition_streaming_sum)`). If graphs ignore a mutated-only buffer, live path is `NO_CUDA_GRAPH=1` (PP11.8). Do not assume in-place `condition_streaming_sum[b,0] = …` is visible inside an already-captured `forward_codes(sequence)` graph.

### PP22 — Primary projection injection sites (3-loop contract)

Each row is one inject/refuse site. Loop 1 = probe, 2 = inherit/improve, 3 = close or task. PersonaPlex has **no** `batch_runner`; Kyutai applies pending **there**, immediately before `lm_gen.step`. Hive puts that call **inside** working-copy `LMGen.step` so `opus_loop` cannot skip it (G61/G171).

| Id | Site (file / call) | Loop 1 probe | Loop 2 improve | Loop 3 |
|---|---|---|---|---|
| **I1** | Encoder `POST /embed` → safetensors `tensor` | PP18; Hive frombuffer (G72); dim 4096 fail-closed | Empty text still posts; HTTP fail → no update, duplex continues | Cast to 7B device/dtype at I2 (encoder often fp32; q8 LM is fp16) **G172** |
| **I2** | `LMGen.update_streaming_sum_tensors` | Kyutai: list len `batch_size`, each `[T, dim]` or None; `cfg_coef == 1.0` | Hive slot 1: list of **one**. Squeeze `[1,T,dim]` → `[T,dim]` before pending **G173** | None = skip that slot; do not pass unsqueezed encoder output |
| **I3** | `apply_pending_streaming_sum_condition` | Kyutai: `batch_runner` before `step`; copies `pending[0]` then shifts; else **zero** the live buffer (R46) | PersonaPlex: **first lines of `LMGen.step`**, always (no exec_mask / slot 0 only) **G171** | Zeroing when pending empty is required; skipping the call leaves a stale frame |
| **I4** | Add on embeddings, then transformer | NVIDIA `forward_embeddings` is transformer-only; `graphed_main = CUDAGraphed(forward_codes)` takes **sequence only**. Kyutai `graphed_main(input_, …, condition_streaming_sum)` | Add **after** `embed_codes`, **before** `transformer`, shape `[B,1,4096]`, `S==1`. Capture a wrapper that takes `(sequence, streaming_sum)` **G170** | `step_embeddings` / `graphed_embeddings` is prefill; **no** RAG add on that path (G80). Live duplex uses `step` → `graphed_main` |
| **I5** | Pin KV (`pin_kv_prefix`) | After `step_system_prompts_async`, before `0x00` | RAG add does **not** call pin again; SC-PP3 = prefix frame count unchanged | Closed G80 / PP5 / PP15 |
| **I6** | `opus_loop` Mimi → `step` → decode | Dual encode/decode; `tokens[:, 1:9]` | Skip live `other_mimi` (PP21); keep 8-book decode (G163) | One `step` per Mimi time column; I3 runs inside that `step` |
| **I7** | QLinear on 7B Linears | No `quantize.py`; loader `.to(dtype)` all tensors | PP11: LM-only, before state_dict, before graph capture | Mimi/encoder never QLinear (G91) |
| **I8** | Hive WS query `text_prompt` / `voice_prompt` | NVIDIA KeyError if missing; voice is basename + dir | PP20: every probe/hold/open URL (G121/G140) | Empty allowed; not RAG (PP12) |
| **I9** | `process_reference_text` + LLM wrap | Hive `install_from_env` / temp / seed / retrieval_off | Same **method name** after port (PP3) | `collect_lines` stays in `hive_planner` |
| **I10** | `RAGManager.trigger` | Needs TaskGroup; not inside 80 ms `step` | `handle_chat` TaskGroup (G60); Rule A/B PP6 | `wait_steps=0` on Rule B |

**Adopted improvements:** I3 inside `step` (safer than a forgotten `opus_loop` call); I4 graph **argument** not buffer-only; I1→I2 dtype cast; I2 squeeze; I6 skip discarded codec.

### PP7 — Isolated `moshi` package

Child `PYTHONPATH` is only the working copy’s `moshi/` root. Not `moshi-rag-src`. That isolates the **`moshi` import**. Hive `hive_planner.voice_moshi_retrieval` is imported from the **same interpreter’s site-packages** (`py -3.11`), as `moshi_q8_server.py` does today. Do not put Hive `src/` on `PYTHONPATH`. Hive `scripts/moshi_q8_server.py` is **not edited**. Cutover (PP13) starts a **new** `scripts/personaplex_server.py`. Rollback is the existing four q8 keys + moshi-rag `PYTHONPATH`.

### PP8 — Transcript source

RAG context is `user:` / `moshi:` lines from the **duplex LM text tokens** (PersonaPlex text codebook), same Moshi-family split as R36. Empty context skips the LLM.

Do **not** port moshi-rag `stt/` to fill RAG context. Hive **R38** STT remains the **tool-intent** path; `0x02` is never user approval (M3a). RAG `moshi:` lines may be built from model text tokens; they are not R38 transcripts.

### PP9 — Recv path

RAG shall not depend on Hive sending a new WS opcode. The LLM client lives in the server process (env).

### PP10 — Hive Voice_Bot integration (required)

The migrated server shall be usable from **Hive Voice_Bot**, not only from NVIDIA’s client.

This is the Voice_Bot Moshi conversation **replacement**, not a second product.

- **Config (named):** `voice_layer` stays `moshi` | `typed`. Mid-migrate: `speech_child` = `moshi_q8` | `personaplex` (default `moshi_q8` until PP13). After PP13 default `personaplex`. Reuse `moshi_url`, `moshi_autostart`, `moshi_rag_env` (`REFERENCE_ENCODER_URL`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL_NAME`, `PYTHONPATH`, `NO_TORCH_COMPILE`, `NO_CUDA_GRAPH`). Add `personaplex_src`, `personaplex_weights`, `personaplex_mimi`, `personaplex_tokenizer`, `personaplex_text_prompt`, `personaplex_voice_prompt` (PP20). Empty prompts allowed. No NVIDIA `--config` key. Hive does **not** download Hugging Face weights (R36). `HF_TOKEN` is operator-only, not a Hive autostart requirement.
- **Launch:** Hive autostart for `speech_child=personaplex` runs `scripts/personaplex_server.py`, not `scripts/moshi_q8_server.py`. Isolated `PYTHONPATH` (PP7). Every Hive handshake URL **must** include query keys `text_prompt` and `voice_prompt` (empty string allowed) so NVIDIA `request.query[...]` does not KeyError. NVIDIA **10 s idle close is the Vite client**, not the server; Hive panel already uses **60 s ping** — do not invent a server idle patch. Vite stays out of scope. Working copy: fix `seed = int(request["seed"])` to read **`request.query`** (PP-T13).
- **Preflight:** `LLM_BASE_URL` when RAG is on (PP3, R41). **Encoder URL required** for RAG-on (PP2, SC-PP2, SC-PP7). Handshake-only (User Story 2 / q8 load proof) may omit encoder. Hive-started loopback encoder (D1 class) uses the **ported** conditioner entry (PP0.3). When `speech_child=personaplex`, encoder child **`PYTHONPATH` is the working copy** (same tree as the speech child), **not** `moshi-rag-src`. Encoder **weight files** may still be the Moshi-RAG ARC checkpoint. Mid-migrate `speech_child=moshi_q8` keeps today’s rag encoder path. Not moshi-rag’s **speech** weights.
- **Talk path:** existing panel mic / hold-socket / `0x00` / `0x01` / `0x02` (R36). Handshake budget: **15 s** (`CONNECT_TIMEOUT_S`) for `moshi_q8` URLs, and **60 s** (`PERSONAPLEX_CONNECT_TIMEOUT_S`) for any PersonaPlex URL that carries `text_prompt` / `voice_prompt` (operator decision 2026-11-24: 7B system-prompt prefill runs past 15 s; G46 still open for a measured time-to-`0x00`). Ping is 60 s on both. PersonaPlex sends `0x00` **after** voice+text prefill and optional pin. Windows: `NO_TORCH_COMPILE=1`, `CREATE_NO_WINDOW` / `pythonw` as Voice_Bot Moshi child (R37).
- **TOOL:** `0x02` `TOOL:` still parses (Moshi_Tool_Lane). This feature does **not** claim 7B tool quality and does not train TOOL:. A live break is recorded, not SC-PP7.
- **Order:** **Close-out** Hive talk (SC-PP7) is after SC-PP2 **and** SC-PP6 (q8). **Incremental** PP-T8 may land the discriminator, query URL, and launcher **before** q8 so handshake/RAG-off smoke can run (Story 4 scenarios 1–2). That smoke is **not** SC-PP7. Close-out is SC-PP7 plus PP13/SC-PP8 (and SC-PP11 on the live PP-T9 path). Does not rewrite Voice_Bot G7 history; a new evidence row is this feature’s live proof. R36 **OD-2** stays: Hive `spoken_update` / typed-adapter `speak()` is **not** PersonaPlex; this child is duplex `0x01` only. Skip Voice_Bot **R42** (STT parent guard) — no STT worker.

**Integration step-in (reuse Voice_Bot; do not add a second autostart):**

Hive already listens, holds one websocket, prefights RAG, and starts a child. PersonaPlex **steps into those functions**. It does not add a parallel panel, opcode, or listen gate.

| Step | Today (q8 Moshi-RAG) | PersonaPlex (`speech_child=personaplex`) |
|---|---|---|
| 1 Config | `VoiceBotConfig` four `moshi_q8_*` keys | Same dataclass: add `speech_child` + `personaplex_*`. Unknown fields still refuse (`test_voice_bot_config.py`). |
| 2 Env | `moshi_child_env` + `retrieval_enabled` → `HIVE_RETRIEVAL_ENABLED` + `HIVE_RETRIEVAL_SOURCES` | **Same function.** Overlay working-copy `PYTHONPATH`. Do not fork a second env builder. |
| 3 Preflight | `_q8_preflight` → `q8_missing_env`, `moshi_pythonpath_missing`, `ensure_loopback_encoder`, `rag_llm_reachable` | **Same order** when RAG on. Encoder spawn stays `encoder_server_command` / `ensure_loopback_encoder`; only its `PYTHONPATH` is the working copy (G57). |
| 4 Launch | `_listen_gate`: `q8 = bool(moshi_q8_weights)` → `q8_server_command` | Same `_listen_gate`. New branch: `speech_child==personaplex` → `personaplex_server_command` (mirror of `q8_server_command` in `voice_moshi_server.py`). `SERVER.ensure(..., abort=abort)` unchanged. |
| 5 Handshake | `_connect_handshake` / `open_session` on `moshi_url` (`ws://127.0.0.1:8998/api/chat`) | Same sockets, `CONNECT_TIMEOUT_S` 15, `MOSHI_PING_TIMEOUT_S` 60. Append `?text_prompt=&voice_prompt=` (config values) **only** for PersonaPlex. Do not change the q8 URL. |
| 6 Hold / abort | `_peek_fresh` / `drop_held_session`; `abort` on ensure | Same hold. PP17: `abort()` must stop working-copy `step_system_prompts_async` (`is_alive`). |
| 7 Frames | `0x00` / `0x01` / `0x02`; Moshi_Tool_Lane on `0x02` | Unchanged. |
| 8 Tests | `tests/test_voice_moshi_server.py`, `test_voice_moshi.py`, `test_voice_bot_config.py` | Extend those; do not add a second listen-gate module. |

Rollback: `speech_child=moshi_q8` keeps the left column exactly.

### PP20 — Hive integration refactor (do not clone the q8 launcher)

PersonaPlex **steps into** Voice_Bot. It does not copy `moshi_q8_server.py` and search-replace. Ground truth for *parent* behavior is `_listen_gate` / `VoiceBotConfig` / `moshi_child_env`. Ground truth for *child wraps* is the install list in `moshi_q8_server.py`, applied only where the working copy has the same class.

**Parent (Hive `src/`, PP-T8):**

1. **Discriminator:** `_listen_gate` today is `q8 = bool(moshi_q8_weights)`. That must become `speech_child` first. `speech_child=personaplex` launches `personaplex_server_command` even if the four q8 keys are still set (rollback copies stay on disk). `speech_child=moshi_q8` (default until PP13) keeps today’s `q8` branch **byte-identical**. Refuse unknown `speech_child`.
2. **Keys:** `PERSONAPLEX_KEYS` all-or-nothing like `MOSHI_Q8_KEYS`: `personaplex_weights`, `personaplex_mimi`, `personaplex_tokenizer`. Prompts may be empty strings. Add `personaplex_src` (working-copy directory that contains the `moshi` package). `VoiceBotConfig.__post_init__` fallthrough treats unlisted fields as **positive integers** — new string/enum fields **must** have explicit branches or config load raises (G151). Unknown-field tests still refuse extras (`test_voice_bot_config.py`). No `personaplex_model_config` unless a file is actually passed (NVIDIA server has no `--config`).
3. **PYTHONPATH overlay:** `moshi_child_env` when `speech_child=personaplex` sets `PYTHONPATH` to `personaplex_src` (existing dirs only). Do not leave moshi-rag on that path. Encoder spawn reuses that env then `encoder_child_env` (drop CUDA pin) — G57. Do **not** put Hive `src/` on `PYTHONPATH`.
4. **Handshake URL:** helper used by `_probe_code`, `_probe_hold`, `open_session`, and `SERVER.ensure` ready probes. For personaplex only, every websocket URL includes `text_prompt` and `voice_prompt` (empty allowed). Hold-slot URL match must use that **same** string. Do not change the q8 URL.
5. **Voice prompt:** NVIDIA joins `request.query["voice_prompt"]` onto `--voice-prompt-dir`. Hive passes `--voice-prompt-dir` = parent of `personaplex_voice_prompt` and the query **basename** (or empty). Do not put a Windows absolute path in the query as if it were a filename.
6. **Preflight:** `retrieval_enabled` true → same `_q8_preflight` order (env, PYTHONPATH, encoder, LLM). `retrieval_enabled` false → skip encoder and LLM probes (handshake / q8-load proof). Do not require `Q8_RAG_ENV` for that skip path.
7. **Launcher path:** `personaplex_launcher_path()` mirrors `q8_launcher_path` (`_MEIPASS` / repo `scripts/` / frozen). `personaplex_server_command` flags are NVIDIA’s, not `--q8` / `--config`.
8. **Tests:** extend `test_voice_moshi.py`, `test_voice_moshi_server.py`, `test_voice_bot_config.py`. Existing `test_gate_with_q8_keys_starts_the_q8_launcher` must stay green on default `speech_child`. New tests: personaplex branch vs q8 keys still set; query on probe URL; PYTHONPATH overlay; argv has no `--max-reference-tokens`. Impact packet + test-map on first `src/` edit (G34).

**Child (`scripts/personaplex_server.py` + working copy, not an edit of `moshi_q8_server.py`):**

| Install from q8 launcher | PersonaPlex |
|---|---|
| `stream_load` / signal no-op / eval freeze / TF32 | **Yes** |
| `sys.path.insert` Hive `src/` for `hive_planner` | **Yes** (PYTHONPATH stays working copy) |
| `install_llm_temperature` / `install_from_env` / `install_empty_turn_seed` / `install_retrieval_off` | **Yes**, after those classes exist in the working copy (PP-T4) |
| `install_step_counter` on `LMGen` / `install_recv_counter` on `sphn` | **Yes** — keep the exact log prefixes `q8 step count=` and `q8 recv count=` so `hive_inspect_audio` / `voice_audio_inspect.py` still parse `.hive/voice-bot/moshi-server.log` (G180). Do not rename the line to `personaplex step` without a parser change. |
| `CheckpointInfo.get_moshi` share + freeze | **No** — wrap `loaders.get_moshi_lm` / `get_mimi` |
| `LocalSpeechToText`, `install_stt_timer`, STT worker, `channel` | **No** — PersonaPlex has no `stt/` (PP8) |
| `install_loop_probe` (`ServerState.run_one_step`) | **No** unless an `opus_loop` adapter is written; do not call `run_one_step` |
| `moshi_server_argv` (`--config`, `--batch-size`, `--max-reference-tokens`) | **No** — NVIDIA argparse would exit. Own argv. Token cap stays the LLM wrap (R41), not a flag |

**Working copy (must, for Hive to connect without HF):**

- Skip `hf_hub_download("config.json")` / `voices.tgz` / `dist.tgz` when local `--moshi-weight` / `--mimi-weight` / `--tokenizer` / `--voice-prompt-dir` / `--static none` are set (NVIDIA `main()` downloads `config.json` even with local weights today).
- `seed` from `request.query` (PP-T13).
- Empty `text_prompt` / `voice_prompt` must not KeyError (query keys present). Empty or whitespace-only `voice_prompt` with `--voice-prompt-dir` set **skips** load and **clears** leftover `.pt`/wav on the shared `LMGen` **after** `async with self.lock` (NVIDIA today `FileNotFoundError`s; comment promised an s0 fallback that the code does **not** do) (G181). A missing basename after prepare closes the websocket, then `FileNotFoundError` (not a silent s0 fallback). Empty or whitespace-only `text_prompt` pins NVIDIA’s assistant role (wise teacher) so pickup/hang-up does not rotate demo CS personas; a non-empty config value still wins. Hive does **not** 100 s silence-prewarm PersonaPlex (that feed is what ran the demo voices).

`--cpu-offload` is not this close-out. Do not teach `moshi_q8_server.py` about PersonaPlex.

### PP11 — Proper quantization (follow-up, same diligence as Moshi-RAG q8)

Quantize is a **tracked path**, not a single export. Ground truth for the *recipe*: Kyutai `utils/quantize.py` `QLinear` / `replace_linear_with_qlinear`, Hive `scripts/moshi_rag_q8_local.py`, and the G7 scale-float lesson (`docs/specs/Voice_Bot/pod-artifacts/G7-q8-quantize-patch.md`). Do **not** point those scripts at PersonaPlex unchanged. Do **not** load Hive moshika-rag `model.q8.safetensors` as this 7B.

Required steps (all of them):

1. **Port `QLinear`** into the working copy (`utils/quantize.py`). Diff against moshi-rag `quantize.py` (G7 `weight_scb.float()`, `x.half()`, `has_fp16_weights=False`, `assert linear.bias is None`). Second recursive pass `child.float()` on existing QLinear (Kyutai comment: call twice). Port Moshi-RAG **`quantize` kwarg**: `LMModel.__init__` calls `replace_linear_with_qlinear(self)` at end; `StreamingTransformer` quantizes **layer by layer** (`layer.to(device)` then replace) so init RAM stays bounded. Serve path must **build QLinear modules before** `load_state_dict` of int8. Do **not** run `QLinear(Linear)` on **meta** tensors (PersonaPlex bf16 meta init is incompatible with that ctor).
2. **Dedicated export** `scripts/personaplex_q8_local.py` (Hive tree). **Do not** run `moshi_rag_q8_local.py` on this 7B: that script requires an HF repo, `CheckpointInfo.get_moshi(fuse_lora=True)`, and rewrites Moshi-RAG `moshi_name` / `conditioners` keys PersonaPlex JSON does not have. PersonaPlex has **no LoRA** to fuse. Args: **local** bf16 safetensors path (already downloaded) + output folder. **No Hugging Face download** in this script. If the gated repo returns a permission error, point `--weights` at the local file that was already fetched. **Export is a RunPod GPU job** (one pass; do not bounce between pod restarts). Windows CPU bnb often has no int8 kernel. `torch.no_grad()` + `eval()` + `requires_grad=False` before save.
3. **LM-only replace.** Call `replace_linear_with_qlinear` on the **`LMModel`**, never on `ServerState`, never on either Mimi, never on the encoder. Export script must **not** call `get_mimi`. Mimi `ProjectedTransformer` and VQ `nn.Linear` stay float. Dual Mimi stay float at serve time. `StreamingTransformer` must take an explicit `quantize` argument (Moshi-RAG); do not leak `quantize` through `**kwargs` into `StreamingTransformerLayer` (PersonaPlex layer `__init__` has no `**kwargs` — TypeError).
4. **Order (export):** load bf16 with **`copy_missing_weights=True`** so `dep_q` 16 expansion happens on **float** tensors; **then** replace Linear → QLinear **once** (Kyutai `export_quantized.py`; a second pass `child.float()` would recast int8 CB to float32); **then** `save_file`. Embeddings/norms stay unquantized in the same file (Moshi-RAG pattern). Do **not** bake conditioner/ARC into this file. Call replace **twice** only on **serve init** (`quantize=True` layer-by-layer then `LMModel` end) **before** `load_state_dict`.
5. **Order (q8 load):** set `quantize=True` so modules are QLinear **before** load. `copy_missing_weights=False` (int8 concat / duplicated SCB is refuse). Skip Patch 1 `torch.concat` on non-float (depformer self_attn expand). Skip `.to(..., dtype=)` for int8, uint8, and `weight_scb` keys; skip a trailing `model.to(dtype=)` that would recast SCB. Same skip on `_get_moshi_lm_with_offload` (offload is still not PP11 close-out). Non-quant tensors: **float16** at serve (QLinear activations/`x.half()` / KV), not a full-model bfloat16 cast. Prefer Hive-style **streaming** safetensors load for the 7B q8 file (CPU RAM).
6. **Serve:** `scripts/personaplex_server.py` (PP-T8) carries the three Windows fixes from `moshi_q8_server.py` (`stream_load` device, signal-handler no-op, eval freeze). **Do not edit** `moshi_q8_server.py`. Config flag `quantize: true` in **PersonaPlex** JSON shape, not a Moshi-RAG `moshi_name` rewrite. `PYTHONPATH` = working copy.
7. **Load proof:** one `LMGen.step` on GPU; first matmul must not raise the G7 SCB dtype error. `replace_linear` on the LM **before** CUDA graph capture (`graphed_main` wraps `forward_codes`, which hits QLinear).
8. **Realtime:** graphs on vs `NO_CUDA_GRAPH`; bitsandbytes int8 + graphs recorded; 12.5 Hz gate. If graphs **plus** live `update_streaming_sum_tensors` fail, live = `NO_CUDA_GRAPH=1` (recorded); allowed for PP-T10d.
9. **Quality:** same prompt/WAV, **bf16 vs q8**, offline then live (R49/R50 split). Text-token judge. A recorded quality gap **fails SC-PP6** and **blocks PP13**.

Fixture RAG (SC-PP2) may run on bf16. **Live Hive talk and cutover (PP-T9, PP13) require this q8 path** unless the operator’s GPU holds bf16 7B + dual Mimi + conditioner and that is written as a measured exception.

`--cpu-offload`, load-time bitsandbytes without a saved q8 file, int4/torchao, and walking the whole Server with `replace_linear_with_qlinear` are research extras / refuses, not PP11 close-out.

### PP21 — Duplex delay and garble (Voice_Bot lessons vs NVIDIA `opus_loop`)

This does **not** auto-clear Moshi-RAG’s live delay or garbled audio. PersonaPlex is a **different live pipeline**. Measure both after `0x00`. Connect-time prefill (G46) is not duplex lag. Hive still **opens the mic during Connecting** (rolling newest-wins queue) so speech before Listening is sent after `0x00`. Echo-mute for speech-to-task only on audible model PCM, not silence `0x01`.

Voice_Bot evidence to inherit (do not rewrite those rows):

- **Delay:** q8 Moshi-RAG `hive_inspect_audio` 2026-11-19: recv ~12.8/s vs step ~6.4/s; STT-in-loop then STT worker still left `step_ms` > 80 ms (evidence-register T-inspect-recv / Q8-STT-worker). Backlog, not “the model thinks slowly.”
- **Garble:** R49 bf16 offline was intelligible. Nested **R50 ladder** (under R49, not a peer `### R50`): offline q8 on the same WAV was coherent (`int8_act` and `weight_only`). Live q8 **server** still garbled. Verdict: **pipeline**, not proven weight rounding. R51 Opus transport did not implicate sphn.

NVIDIA `opus_loop` vs that pipeline:

| Moshi-RAG live cause | PersonaPlex snapshot | Hive working copy |
|---|---|---|
| STT / Channel on GPU 0 inside the step loop | **None** in `opus_loop` (PCM → Mimi → `LMGen.step` → decode) | **Do not port** moshi-rag `stt/` or STT worker into this loop (PP8). That is the main delay we can **structurally** drop. |
| RAG / LLM inside the 80 ms step | not present | PP6 / SC-PP4: background only. |
| `other_mimi.encode` **and** `.decode` every frame; results discarded | `server.py` lines 231–238 | **Skip both** on the live Hive path (keep one Mimi for encode/decode). Leaving them in **will** spend ~2× codec time on 16 GB and can recreate step > 80 ms. Warmup may still touch `other_mimi`. G10 is VRAM **and** this. |
| Recv faster than step; queue never drains | `while all_pcm_data >= frame_size` catch-up with almost no `await` | If `LMGen.step` > 80 ms, PCM piles up → late `0x01` and barge-in hears the past. Live path **keeps ~1 s of mic** (`keep_live_pcm`, 12 columns). Loud incoming (RMS ≥ 0.03) **drops leading quiet frames** so barge-in is not heard late; a loud tail already in pending is kept (a whole-buffer flush would drop the start of the sentence). Already-loud pending concatenates so a sentence can fill one 80 ms column. **Steps one column per loop**, including when `read_pcm` is empty (leftover barge-in must not sit). Rule B is `create_task`, not `await` on the step loop. Hive dumps the speaker queue on loud mic (`BARGE_IN_LEVEL` 0.10, conversational raw RMS ~0.03) and drops leftover `0x01` `play()` for `BARGE_IN_HOLD_S` (refreshed while the mic stays loud) so the websocket cannot refill the agent utterance. Echo-mute does not extend during that hold. Yield after each column (G161). Live gate: **12.5 Hz** after `0x00` (PP-T10d / PP-T9). |
| CUDA graphs + live sum | `CUDAGraphed(forward_codes)` | PP11.8 / G17; `NO_CUDA_GRAPH=1` if graphs ignore streaming_sum. |
| q8 loader / SCB / wrong file | no QLinear today | PP11.3–7. Wrong dtype or moshika-rag weights **will** garble or crash. Same QLinear as Moshi-RAG; offline vs live split **required** (PP-T10e). |
| Decode `tokens[:, 1:9]` (8 Mimi books, `dep_q` 16) | NVIDIA | **Keep.** Do not decode 16 books “to use dep_q” without a measured row (likely garble). |

**Cannot claim “won’t happen” until:** PP-T10e (bf16 vs q8, offline then **this** `opus_loop` live, text-token judge + listen note) **and** PP-T9 (12.5 Hz after handshake, RAG not in `step`). A quality gap **fails SC-PP6**. Step rate < 12.5 Hz after `0x00` **fails SC-PP11** and **blocks PP13** (same gate as SC-PP6). Offline vs live split is Voice_Bot **R49** including nested **R50 ladder results** (Voice_Bot has no `### R50` heading).

### PP12 — Session-only facts are not RAG close-out

`Information:` in connect `text_prompt`, and any forced-text-only `step_reference_text` path, are smoke/debug only. They do not satisfy PP2 or SC-PP2.

### PP13 — Cutover replaces Moshi-RAG speech

When SC-PP2, SC-PP3, SC-PP6, SC-PP7, **SC-PP11**, and live PP-T9 pass, Voice_Bot **default** speech child is PersonaPlex_migrate. SC-PP9/SC-PP10 (local `.pt`, prefill abort) are **P2** product rows; they do **not** block this default switch. Hive shall not require moshi-rag PYTHONPATH or moshika-rag q8 **speech** weights. llama.cpp remains the RAG LLM. The **encoder** remains (ported contract). Moshi-RAG speech server may stay on disk as rollback only.

### PP14 — VAD / pause / stuck-turn (deferred)

R44 user-pause trigger and R45 empty-buffer hand-back need a VAD (Moshi-RAG `turn_manager` + STT worker). Not SC-PP2 / SC-PP7. After SC-PP2 on Rule A/B (PP6), this row may port VAD into the working copy or reuse Hive STT **only as VAD**, never as RAG last hop.

### PP15 — Hive composition: pin identity, stream knowledge (innovation)

NVIDIA PersonaPlex pins voice+role. Kyutai Moshi-RAG streams retrieved text as a conditioner. **Neither tree ships both.** This feature’s architecture is that split:

```text
local wav or .pt + role text
        -> prefill + PIN KV     (identity; session-constant; PP5)
        -> duplex 80 ms step
        -> bg retrieve+LLM
        -> ARC encoder
        -> streaming_sum        (knowledge; per turn; PP2 / R46)
```

Pin is not a dump of retrieved facts. Streaming_sum is not a rewrite of the persona prefix. SC-PP3 proves prefix length after the first live sum. This is the Hive-only product, not a text-token workaround.

### PP16 — Prefetched voice embeddings (innovation)

NVIDIA can load a **`.pt` voice-prompt embedding** instead of encoding a wav at connect. Hive `personaplex_voice_prompt` MAY be a local `.pt` or wav. Prefer `.pt` so handshake does not pay wav-prefill (helps G46). A working-copy **offline export** may write that `.pt` from a local wav. Hive autostart still does **not** download from Hugging Face.

**Voice change (confirmed in NVIDIA `server.py` / `LMGen`):** yes, **per new websocket**. `handle_chat` reads `request.query["voice_prompt"]`, joins `--voice-prompt-dir`, and if the path differs from `lm_gen.voice_prompt` calls `load_voice_prompt` (wav) or `load_voice_prompt_embeddings` (`.pt`), then prefills and pins. Recv loop accepts **kind 1 audio only** — there is **no** mid-call opcode to swap voice (G182). Hive slot 1: change voice = set `personaplex_voice_prompt` (basename + dir) and **reconnect** (new `0x00`). Same for `text_prompt` role. Missing file raises `FileNotFoundError` (no silent s0 pick). Local voice files only (PP20); `voices.tgz` HF fetch is refused when `--voice-prompt-dir` is set.

**NVIDIA demo pull-down (Vite `client/`, not the Python server):** `Queue.tsx` has a **Voice** `<select>` of **18** `.pt` files (`NATF0.pt`…`NATM3.pt`, `VARF0.pt`…`VARM4.pt`; default `NATF0.pt` in `useModelParams.ts`). `ModelParams.tsx` repeats that list; the control is **`disabled={isConnected}`** — pick **before** Connect, not during a call. Role is a text box plus **preset chips** (Assistant / Medical office / Bank / Astronaut), not the voice select. Connect builds `ws://…/api/chat?…&voice_prompt=NATF0.pt&text_prompt=…`. That UI is **out of scope** for Hive (Vite / 10 s idle already refused). Hive’s equivalent is `personaplex_voice_prompt` + `personaplex_text_prompt` (Settings/config), same query on handshake. A Hive panel dropdown that lists those local `.pt` names is **optional later**, not SC-PP7/SC-PP9 (G184).

### PP23 — Inspect still works (same log file, same prefixes)

Hive inspect does **not** need a second audio inspector for PersonaPlex.

| Surface | Works with PersonaPlex? |
|---|---|
| `hive_inspect_audio` speaker / PortAudio | **Yes** — parent `voice_moshi.py` IO; independent of speech child. |
| `hive_inspect_audio` step/recv rates | **Yes if** `personaplex_server.py` installs step+recv counters and they still print `q8 step` / `q8 recv` into `moshi-server.log` (same `SERVER` log path). |
| `q8 loop` / `q8 stt` lines | **No STT** (PP8/PP21). Loop probe skipped (no `run_one_step`). SC-PP11 uses **`q8 step` rate ≥ 12.5** after `0x00`, not loop-probe depth. |
| `hive_inspect_runtime` `stack` | **Yes** — probes `moshi_url` HTTP + encoder/LLM env; not q8-key-specific. |
| hive-desktop `hive_inspect_trace` / DAP | **Yes** — GUI/mcp rings; not the Moshi child. Not SC-PP2 close-out. |

Do not parse a new log filename. Do not require `install_loop_probe` for inspect.

### PP17 — Prefill abort when the Hive hold drops (innovation)

NVIDIA `step_system_prompts_async` can abort via `is_alive`. Hive’s hold-socket / cancelled mic **must** abort that prefill so **slot 1** frees. Do not leave a 7B prefill running after the panel dropped (q8 second-handshake OOM class). Not a Vite feature.

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Offline reference step (Priority: P1)

As a developer, I can prove retrieve → LLM → encoder tensor → `update_streaming_sum_tensors` **and** `apply_pending` on **≥2** `LMGen.step` calls on a fixture turn without a live mic.

**Why this priority:** This is the RAG MVP. Without it, later stories are prompt hacks.

**Independent Test:** `py -3.11 -m pytest tests/test_personaplex_migrate.py -q` fails if only text inject ran, and fails if `update_streaming_sum_tensors` ran without consume on ≥2 steps (SC-PP2). `moshi-rag-src` git-clean.

**Acceptance Scenarios:**

1. **Given** fixture context `user: what is X` and reachable `LLM_BASE_URL` plus encoder, **When** one generate runs, **Then** `update_streaming_sum_tensors` is called with `cfg_coef == 1.0` **and** `apply_pending_streaming_sum_condition` runs on **≥2** steps (R46).
2. **Given** the same fixture, **When** only `step_reference_text` / `Information:` runs, **Then** SC-PP2 **fails**.
3. **Given** the same fixture, **When** update runs but pending is never applied on a second step, **Then** SC-PP2 **fails**.

---

### User Story 2 — q8 serve (Priority: P1)

As an operator, I can load the working-copy **q8** 7B, handshake `0x00`, and take one `LMGen.step` without using moshika-rag speech weights.

**Why this priority:** Live Hive talk cannot close on bf16 7B on a 16 GB card.

**Independent Test:** Patched loader; one GPU step; SCB stays float; encoder **omitted**. Mimi stays float.

**Acceptance Scenarios:**

1. **Given** exported PersonaPlex q8 linears and the patched `get_moshi_lm`, **When** the child loads, **Then** int8/scales are not `.to(bfloat16)` and one `LMGen.step` does not raise the G7 SCB dtype error.
2. **Given** that load, **When** a client completes handshake, **Then** it receives `0x00` (encoder not required for this story).

---

### User Story 3 — Live duplex with RAG (Priority: P2)

As a speaker, I talk on the working-copy server; after my turn, retrieve+LLM+encoder condition the next speech via streaming_sum, while persona pin stays.

**Why this priority:** This is the talk path. It depends on Stories 1–2.

**Independent Test:** **PP-T7 / Story 1** may pass streaming_sum on **bf16** fixture (no mic). **Live mic `0x01`** is **PP-T9** after SC-PP6 q8 + PP2; then logs show retrieve, encoder, `update_streaming_sum_tensors` **and** per-step consume; pin prefix length unchanged (SC-PP3). Evidence **PP-E1**, not Voice_Bot G7. Do not require q8 for PP-T3–T7 wiring.

**Acceptance Scenarios:**

1. **Given** q8 child + encoder + LLM, **When** a user turn ends (R43 B / text-token boundary), **Then** background generate does not block `LMGen.step` (SC-PP4).
2. **Given** a live sum apply, **When** SC-PP3 is measured, **Then** pinned persona frames are the same count as before the sum.

---

### User Story 4 — Hive Voice_Bot (Priority: P1)

As a developer, I set `speech_child=personaplex`, press the Hive mic, and complete handshake plus one audio round trip **without** the NVIDIA web UI.

**Why this priority:** Replacement is not done if only NVIDIA’s client works. Handshake/RAG-off smoke (scenarios 1–2) may land in PP-T8 **before** SC-PP6. **SC-PP7** (RAG-conditioned Hive turn on q8) waits on Stories 1–3 / SC-PP2+SC-PP6. **PP13 / SC-PP8** also needs SC-PP3, SC-PP11, and live PP-T9 (scenario 3).

**Independent Test:** Hive listen gate with `speech_child=personaplex` starts `scripts/personaplex_server.py`; query keys present; encoder and LLM preflight when RAG is on. **Default cutover** is Story 4 scenario 3 / PP-T11 (SC-PP8), not this story’s handshake proof.

**Acceptance Scenarios:**

1. **Given** `speech_child=personaplex` and loopback `moshi_url`, **When** the listen gate runs, **Then** Hive starts the PersonaPlex child and query keys `text_prompt` and `voice_prompt` are present (empty allowed).
2. **Given** RAG on, **When** encoder or LLM is missing, **Then** preflight refuses before a silent half-RAG child.
3. **Given** SC-PP2, SC-PP3, SC-PP6, SC-PP7, SC-PP11, and PP-T9, **When** PP13 cutover runs, **Then** default autostart is PersonaPlex; moshika-rag **speech** weights are not required.

---

### User Story 5 — Local persona without Hugging Face (Priority: P2)

As an operator, I point Hive at a **local** role string and a local wav or **`.pt` voice embedding** so the session sounds like that persona. Hive does not download weights at autostart.

**Why this priority:** This is PersonaPlex’s product surface (query-string persona) inside Hive, not the NVIDIA demo.

**Independent Test:** Config `personaplex_text_prompt` + `personaplex_voice_prompt` on a local path; handshake uses those query values; no HF fetch in the Hive parent.

**Acceptance Scenarios:**

1. **Given** a local `.pt` embedding path, **When** Hive connects, **Then** the working copy loads embeddings (PP16) and does not require a wav encode for that connect.
2. **Given** missing local paths, **When** autostart would download from Hugging Face, **Then** Hive **refuses** (R36); it does not fetch.
3. **Given** `personaplex_voice_prompt` set to a path whose file is missing, **When** Hive would connect, **Then** **Hive preflight refuses** (no silent empty voice). If the query basename is missing **after** handshake, the child `FileNotFoundError` is not a silent s0 fallback (PP16 / G181).

---

### User Story 6 — Dropped mic during 7B prefill (Priority: P2)

As an operator, if I cancel Connecting while 7B is still prefilling, the GPU slot frees so the next mic can start.

**Why this priority:** 7B prefill is long (G46). A stuck slot is an OOM class failure.

**Independent Test:** Abort the Hive hold during `step_system_prompts_async`; child `is_alive` stops prefill; a second handshake can acquire slot 1 (PP17).

**Acceptance Scenarios:**

1. **Given** prefill in progress, **When** the hold socket closes, **Then** prefill aborts and slot 1 is free.
2. **Given** a completed pin, **When** the session later applies streaming_sum, **Then** PP15/SC-PP3 still hold (abort is connect-time only).

---

### Edge Cases

- Empty `user:` context skips the LLM; duplex continues.
- Encoder or LLM timeout: empty reference; duplex continues (no 80 ms await).
- `retrieval_enabled` false → `install_retrieval_off`; `HIVE_REF_DISABLE=1` skips generate. Two switches.
- Mixed `PYTHONPATH` (working copy + moshi-rag-src): documented refuse (PP7).
- Missing `text_prompt` / `voice_prompt` query keys: NVIDIA `KeyError` — Hive always sends both (empty allowed).
- Measured dim/weight mismatch: **fail closed**; no train in this feature.
- `cfg_coef != 1`: must not call Moshi-RAG `update_streaming_sum_tensors`.
- bf16 7B + dual Mimi on 16 GB: not assumed; q8 path required for live unless a measured exception.
- `speech_child=moshi_q8`: rollback; four q8 keys + moshi-rag PYTHONPATH. PersonaPlex keys unused.
- `speech_child=personaplex` with q8 keys still on disk: launch PersonaPlex (G120); do not spawn `moshi_q8_server.py`.
- Voice prompt query is the **basename** under `--voice-prompt-dir` (G140).
- `TOOL:` on `0x02` still parses; this feature does not claim 7B tool quality.
- Second websocket while slot 1 is held: reject; do not start a second 7B.
- Vite 10 s idle does not apply to the Hive panel (60 s ping).

### Functional Requirements *(mandatory)*

PP-n rows above are the behavioral source. Spec Kit **FR** aliases:

- **FR-001:** Diff and port Moshi-RAG conditioner/fuser/streaming_sum/encoder into the working copy (PP0–PP2).
- **FR-002:** Nested retrieve 1.0 s + LLM 1.5 s / 96 tokens / temp 0; R40 `collect_lines` in `voice_retrieval`; wrap `voice_moshi_retrieval.install_from_env`; port `clean_reference_text` + `reference/` prompt templates (PP3).
- **FR-003:** 7B on GPU 0; encoder GPU 1; llama.cpp off GPU 0 (PP4).
- **FR-004:** Pin persona/voice only; RAG is per-turn streaming_sum (PP5, PP15).
- **FR-005:** RAG generate is not inside the 80 ms `LMGen.step` (PP6).
- **FR-006:** Isolated `moshi` PYTHONPATH; `hive_planner` from site-packages (PP7).
- **FR-007:** RAG context from duplex LM text tokens; R38 STT is tools (PP8).
- **FR-008:** No new WS opcode (PP9).
- **FR-009:** Hive Voice_Bot integration and cutover (PP10, PP13). Incremental PP-T8 smoke ≠ SC-PP7. **SC-PP7** after SC-PP2 and SC-PP6. **PP13** after SC-PP2, SC-PP3, SC-PP6, SC-PP7, SC-PP11, PP-T9.
- **FR-010:** Proper q8 follow-up, not one-shot export (PP11).
- **FR-011:** Forced text / `Information:` is not RAG close-out (PP12).
- **FR-012:** Local `.pt` or wav persona; no Hive HF download (PP16, Story 5).
- **FR-013:** Prefill abort on Hive hold drop (PP17, Story 6).
- **FR-014:** Encoder PYTHONPATH = working copy when `speech_child=personaplex` (G57).
- **FR-015:** Hive parent steps in per PP20 (`speech_child` discriminator, query URL, NVIDIA argv, selective launcher wraps). Not a copy of `moshi_q8_server.py`.
- **FR-016:** Duplex after `0x00` meets 12.5 Hz without STT-in-loop or live `other_mimi` codec; q8 live quality is the R49/R50 split on this `opus_loop` (PP21).
- **FR-017:** Injection sites I1–I10 (PP22): pending apply in `step`, graph-arg add, encoder dtype/squeeze, no RAG on pin/`step_embeddings`.
- **FR-018:** Inspect via existing `hive_inspect_audio` prefixes (PP23). Voice **and** `text_prompt` role change = new handshake + query (PP16); no mid-call opcode.
- **FR-019:** Edits only in the working copy (PP1). Do not edit `moshi-rag-src` or the NVIDIA snapshot.

### Key Entities

- **Working copy:** `code-improvements/personaplex-migrate` (edits). NVIDIA snapshot and `moshi-rag-src` are read-only.
- **Speech child:** Hive-started process; `speech_child` = `moshi_q8` | `personaplex`.
- **Persona prefix:** Voice+role tokens whose KV is **pinned** for the session.
- **Reference line:** LLM string after retrieve; encoded by ARC; **not** pinned.
- **Condition tensor:** Encoder output applied via `update_streaming_sum_tensors` (R46 one-frame-then-zero).
- **PP-E1:** This feature’s live evidence row (not Voice_Bot G7).

## Assumptions

- 16 GB is not assumed to hold bf16 7B + dual Mimi. Live `opus_loop` **skips** discarded `other_mimi` encode/decode (PP21). Dual Mimi objects may still exist until a VRAM row says drop the second load. Slot **1**, `batch_size` **1**; do not port `batch_runner` for Hive.
- Keep PersonaPlex **`dep_q` 16** (NVIDIA loader override) and **`context` 2048**. Do not silently force Moshi-RAG’s `dep_q` 8 or **context 3000**. Streaming_sum is on transformer **dim**, not `dep_q`. Kwargs **dim 4096** on both trees (G47); still fail closed on a **measured** mismatch.
- New weight/persona fields are `VoiceBotConfig` keys (`personaplex_*`, `speech_child`), **not** extra `moshi_rag_env` names. `MOSHI_RAG_ENV_NAMES` stays the Voice_Bot E allowlist unless a new **env** var is required (then add it to that allowlist in the same PP-T8 change).
- `LLM_BASE_URL` may use Voice_Bot Profile A/B when present.
- `collect_lines` stays in `hive_planner.voice_retrieval`. Child wrap stays `hive_planner.voice_moshi_retrieval.install_from_env` (imports `collect_lines`).
- Live evidence for this server is **PP-E1** (this feature’s register row), never Voice_Bot G7 / SC-015.

## Success Criteria

- **SC-PP1:** Tree map matches the two checkouts.
- **SC-PP2:** One fixture turn: retrieve + LLM + encoder tensor + `update_streaming_sum_tensors` with `cfg_coef == 1.0`, **and** `apply_pending_streaming_sum_condition` on **≥2** `LMGen.step` calls (R46). `moshi-rag-src` git-clean. Text-only inject does not pass. R47 hold ≠ pass. Update-without-consume does not pass.
- **SC-PP3:** After the first live sum, pinned KV **frame count** equals the count taken immediately after pin (PP5 / PP-T12). Same integer. “Sounds similar” is not a pass (G6 until measured).
- **SC-PP4:** Audio `LMGen.step` is not blocked on `LLM_BASE_URL` (PP6).
- **SC-PP5:** Mixed `PYTHONPATH` is a documented refuse (PP7).
- **SC-PP6:** Proper q8 (PP11): dedicated `personaplex_q8_local.py` export (LM-only, Mimi float, `copy_missing` on bf16 then off on q8 load), loader does not bf16-cast int8/scales, one GPU step, graphs on/off recorded. **Judge (PP-T10e):** same prompt/WAV, bf16 vs q8, offline then live. **Fail** if q8 text tokens are unintelligible vs that bf16, or if live q8 garbles while offline q8 is clean (Voice_Bot R49 ladder). A written “quality gap” note is not a pass. Not `moshi_rag_q8_local.py`. Not moshika-rag weights. Not cpu-offload.
- **SC-PP7:** Hive Voice_Bot starts the PersonaPlex **q8** child (SC-PP6), handshakes `0x00`, exchanges `0x01`, and completes a RAG-conditioned turn (PP10). Encoder URL required when RAG is on. Handshake-only / RAG-off is Story 4, not this criterion. Live **bf16** on 16 GB is **not** this criterion unless a **new spec row** records measured VRAM headroom; without that row, fail closed to q8.
- **SC-PP8:** After cutover (PP13), default Voice_Bot autostart is the PersonaPlex working copy. moshika-rag speech weights are not required. Encoder + llama.cpp remain for RAG.
- **SC-PP9:** Local `.pt` voice prompt loads at connect without a wav encode (PP16, Story 5). Missing configured voice path: **Hive preflight refuses**. No Hive HF download. Child must not silent-s0 a missing basename.
- **SC-PP10:** Closing the Hive hold during 7B prefill aborts `step_system_prompts_async` and frees slot 1 (PP17, Story 6).
- **SC-PP11:** After `0x00`, duplex holds **12.5 Hz** `LMGen.step` (or recorded `NO_CUDA_GRAPH` path that still meets 12.5 Hz). Fail **blocks PP13**. Not connect-time prefill (G46). Not Moshi-RAG STT-in-loop. PP21 / PP-T9.

## Open gaps (mined 2026-11-21)

Loop 3 closed inherit rows. **Open** = still silent or unproven. **Deferred** = named PP14 / measured row.

| Id | Status | Notes |
|---|---|---|
| G1 | **closed** | PP8: duplex LM text tokens; no moshi-rag `stt/` for RAG context; R38 stays tools. |
| G2 | **partial** | PP6: R43 A/B on text-token speaker change. R44/R45 → PP14. |
| G3 | **closed** | Fail closed at PP-T12; training out of scope. |
| G4 | **closed** | PP7: site-packages `hive_planner`; PYTHONPATH = moshi only. |
| G5 | **closed** | PP10 named keys + `speech_child`. |
| G6 | **open** | SC-PP3 defined; pin+sum still unproven (needs PP-T12/T5). **PP13 gate.** **Not** Voice_Bot R5/G6 (agent mode). |
| G7 | **closed** | New launcher; q8 script unread; rollback = four q8 keys. |
| G8 | **closed** | PP3 launcher wraps + empty-turn seed. |
| G9 | **closed** | Story 2 encoder optional; RAG-on required. |
| G10 | **tasked** | PP21: skip live `other_mimi` encode/decode; VRAM drop of the second load still measured. |
| G11 | **closed** | Slot 1, batch 1; no `batch_runner`. |
| G12 | **closed** | SC-PP6 cannot pass on a gap note; text-token judge. |
| G13 | **closed** | TOOL: parse; no quality claim. |
| G14 | **closed** | Windows child flags named in PP10. |
| G15 | **closed** | Working-copy conditioner; ARC files read-only. |
| G16 | **closed** | Local paths; no Hive HF download. |
| G17 | **tasked** | PP-T10d: graphs **with** live streaming_sum; else `NO_CUDA_GRAPH=1`. |
| G18 | **closed** | Evidence **PP-E1**. |
| G19 | **closed** | Research: “Do not port” = Hive q8 wrap; migrate working copy is the replacement. |
| G20 | **closed** | Merge G3 fail-closed. |
| G22 | **closed** | Port into working copy; not `hive_planner`. |
| G24 | **closed** | Empty-turn seed in PP3. |
| G25 | **closed** | `HIVE_REF_DISABLE` in PP3. |
| G26 | **closed** | 10 s idle = Vite client; Hive 60 s ping. No server idle patch. |
| G33 | **closed** | Keep `dep_q` 16. |
| G34 | **deferred** | Impact packet + test-map row on first `src/` edit (PP-T8). |
| G35 | **closed** | Weights in `VoiceBotConfig`; rag_env allowlist unchanged unless new env. |
| G27 | **tasked** | PP-T13: `request["seed"]` → `request.query`; Hive always sends `text_prompt` / `voice_prompt`. |
| G29 | **closed** | Loop 10 both cascade runs: `emit --feature PersonaPlex_migrate --force-delta` wrote cartridge; `spec-drift-check` that feature **ok**. Voice_Bot spec-drift not re-run (pre-existing template). |
| G30 | **closed** | Crosswalk R52 row: open, owned by PersonaPlex_migrate, not AC 1–23. |
| G32 | **closed** | PP8 vs R38 split. |
| G42 | **closed** | PP2 inherits R46 one-frame-then-zero; R47 hold is not close-out. |
| G43 | **closed** | PP2: port `reference_hold` default 1 (off). |
| G44 | **closed** | PP3: `retrieval_enabled` / `install_retrieval_off` and `HIVE_REF_DISABLE`. |
| G45 | **closed** | PP2: `cfg_coef == 1.0` on the sum-update path. |
| G46 | **open** | PersonaPlex budget is 60 s (operator decision 2026-11-24, see PP10 talk path); q8 stays 15 s. 7B time-to-`0x00` still unmeasured. PP16 `.pt` may help; still measure. |
| G47 | **closed** | PP0: kwargs dim 4096=4096 named; live tensor still SC-PP2. |
| G49 | **closed** | Plan query/seed label (idle retracted). |
| G52 | **closed** | This G6 ≠ Voice_Bot agent-mode G6. |
| G53 | **closed** | PP5 / assumptions: keep context 2048. |
| G54 | **closed** | `dep_q` 16. `copy_missing_weights` on **bf16 export only**; q8 load is G92. |
| G55 | **closed** | PP-T8: `VoiceBotConfig` unknown-field tests for new keys. |
| G57 | **tasked** | PP-T8: encoder PYTHONPATH = working copy when `speech_child=personaplex`. |
| G60 | **tasked** | `RAGManager.trigger` needs TaskGroup; NVIDIA `handle_chat` has none (PP6). |
| G61 | **tasked** | `apply_pending_streaming_sum_condition` must run **inside** each `LMGen.step`, not only `update_*` (PP2 / PP-T12). |
| G62 | **closed** | Do not require `rag_token_id` 4; Rule B on text-token turn. |
| G63 | **closed** | Encoder HTTP = PP18 `/embed` safetensors. Kyutai `\x07` UI out of scope. |
| G70 | **closed** | PP19: no `multi_arc_encoder` on 7B GPU 0. |
| G71 | **closed** | Fuser `reference_with_time` → `streaming_sum` on **encoder**; 7B only adds frames. |
| G72 | **tasked** | PP-T12 encoder: Hive frombuffer load, not `load_file`. |
| G74 | **closed** | LLM line is not 7B text-card tokens. |
| G75 | **tasked** | PP19/I4: add after `embed_codes` before `transformer`; NVIDIA `forward_embeddings` is transformer-only (G203). |
| G76 | **closed** | Skip Kyutai `first_speaker` LUT prepend. |
| G77 | **closed** | PP3: port `clean_reference_text`. |
| G78 | **closed** | PP3: port LLM prompt template files with `reference/`. |
| G79 | **closed** | PP3: same `LLMClient` / `LLM_BASE_URL`. |
| G80 | **closed** | PP5: no streaming_sum during prefill/pin; add only on post-handshake `step`. |
| G90 | **tasked** | PP-T10b: `scripts/personaplex_q8_local.py` local path; refuse `moshi_rag_q8_local.py` / HF `CheckpointInfo` / `fuse_lora`. |
| G91 | **tasked** | PP-T10b: `replace_linear_with_qlinear` on `LMModel` only; never Mimi ×2, encoder, or Server. |
| G92 | **tasked** | PP-T10b/c: `copy_missing_weights=True` only on **bf16 export**; **False** on q8 load (no int8 concat). |
| G93 | **tasked** | PP-T10c: skip `.to(dtype)` for int8/uint8/`weight_scb`; skip trailing `model.to(dtype)` after q8; same on offload path. |
| G94 | **closed** | LM `bias_proj` default False / not in `_lm_kwargs`; QLinear `bias is None` holds for 7B. Mimi linears must not be replaced (G91). |
| G95 | **tasked** | PP-T10b: if Windows CPU bnb quant kernel missing, export on CUDA; record device. |
| G96 | **tasked** | PP-T8: `personaplex_server.py` stream_load + eval freeze + Windows signal no-op; do not edit `moshi_q8_server.py`. |
| G97 | **tasked** | PP-T10a/d: QLinear replace **before** CUDA graph capture (`graphed_main` / `forward_codes`). |
| G98 | **tasked** | PP-T10b: PersonaPlex `quantize: true` in its config shape; do not rewrite Moshi-RAG `moshi_name` / hf:// mimi. |
| G99 | **closed** | Conditioner/ARC stay a separate encoder load (already PP11.2 / PP19). |
| G108 | **tasked** | PP-T10a/c: port `quantize` into `LMModel` + layer-by-layer transformer replace; QLinear **before** int8 `load_state_dict`; no QLinear ctor on meta. |
| G109 | **tasked** | PP-T10c: skip depformer `torch.concat` expand when tensor is not floating (q8 load). |
| G110 | **tasked** | PP-T10c: q8 serve dtype for remaining floats = fp16 (not `dtype=bfloat16` default). |
| G111 | **tasked** | PP-T10b: export never loads Mimi; `quantize` is an explicit transformer arg, not layer kwargs. |
| G112 | **closed** | PP19 already: no ARC Linears on 7B; q8 walk cannot see encoder modules. |
| G120 | **tasked** | PP-T8: `_listen_gate` branches on `speech_child`, not `bool(moshi_q8_weights)` alone. |
| G121 | **tasked** | PP-T8: same query URL on probe, hold, open, ensure; hold match that string. |
| G122 | **tasked** | PP-T8: `PERSONAPLEX_KEYS` all-or-nothing; `speech_child` enum; unknown-field tests. |
| G123 | **tasked** | PP-T8: `moshi_child_env` overlays `personaplex_src` PYTHONPATH (G57 encoder inherits). |
| G126 | **tasked** | PP-T8: `personaplex_server.py` must not import STT / `CheckpointInfo` / `moshi_server_argv`. |
| G137 | **tasked** | PP-T8: RAG-off / handshake skips encoder+LLM preflight. |
| G140 | **tasked** | PP-T8: `--voice-prompt-dir` + query basename; not an absolute path as filename. |
| G143 | **tasked** | PP-T2/T13: working copy skips HF downloads when local argv is complete (`--static none`). |
| G150 | **tasked** | PP-T8: NVIDIA argv only; no `--config` / `--batch-size` / `--max-reference-tokens` on `server.main`. |
| G151 | **tasked** | PP-T8: `VoiceBotConfig.__post_init__` explicit types for `speech_child` / `personaplex_*` (no integer fallthrough). |
| G152 | **closed** | PersonaPlex already sends `0x02` text; Moshi_Tool_Lane needs no new opcode. |
| G160 | **tasked** | PP21: do not port STT/Channel into `opus_loop`. |
| G161 | **tasked** | PP21 / PP-T9: after `0x00`, 12.5 Hz; one live column per loop; keep ~1 s of mic. |
| G162 | **tasked** | PP-T10e: R49/R50 split on **this** server; live garble fails SC-PP6. Offline-clean is not live-clean. |
| G163 | **closed** | Keep NVIDIA `tokens[:, 1:9]` 8-book Mimi decode. |
| G170 | **tasked** | PP22 I4 / PP-T12: `CUDAGraphed` wrapper args include streaming_sum (Kyutai), not sequence-only `forward_codes`. |
| G171 | **tasked** | PP22 I3: `apply_pending` at start of `LMGen.step` (no `batch_runner`). |
| G172 | **tasked** | PP22 I1/I2: encoder tensor `.to(device, dtype)` of the 7B (fp16 on q8). |
| G173 | **tasked** | PP22 I2: squeeze `[1,T,dim]` → `[T,dim]` before pending. |
| G180 | **tasked** | PP-T8: keep `q8 step` / `q8 recv` prefixes on PersonaPlex child so `hive_inspect_audio` parses. |
| G181 | **tasked** | PP-T13: empty `voice_prompt` skips load; do not `FileNotFoundError`. |
| G182 | **closed** | Voice change = new WS + query + prefill/pin. No mid-call opcode. Slot 1 reconnect. NVIDIA Vite `<select>` is pre-connect only. |
| G184 | **deferred** | Hive Settings dropdown listing local NAT*/VAR* `.pt` names. Not close-out. Vite client not ported. |
| G201 | **closed** | PP2: 7B pending+add; `ConditionProvider` encoder-only (PP19). |
| G202 | **closed** | `collect_lines` in `voice_retrieval`; wrap `voice_moshi_retrieval.install_from_env`. |
| G203 | **closed** | Canonical add = I4 (after embed_codes). |
| G204 | **closed** | PP13 + US4.3: SC-PP3 + SC-PP11; SC-PP9/10 P2 not cutover. |
| G205 | **closed** | SC-PP2 requires apply_pending on ≥2 steps. |
| G206 | **closed** | PP-T8 smoke ≠ SC-PP7. SC-PP7 after SC-PP2+SC-PP6. PP13 is G204 (full gate set). |
| G207 | **closed** | FR-002 includes `clean_reference_text` + templates. |
| G208 | **closed** | PP0 item 3 labeled **PP0.3**. |
| G209 | **closed** | Missing voice path: Hive preflight refuse (SC-PP9). |
| G210 | **closed** | Session `TaskGroup` required; no “equivalent.” |
| G221 | **closed** | PP-T3–T7 fixture/bf16; live mic = PP-T9 after q8. |
| G223 | **closed** | PP-T4 ports packages; launcher wraps = PP-T8. |
| G226 | **closed** | SC-PP7 is q8 Hive talk unless measured bf16 exception. |
| G230 | **closed** | Story 4 Independent Test no longer swallows PP13. |
| G232 | **closed** | FR-018: role reconnect with voice. |
| G241 | **closed** | `retrieval_enabled` inherited from Hive code; Voice_Bot R40 titles sources. |
| G243 | **closed** | `HIVE_REF_DISABLE` in working-copy RAGManager; R48 “no hive_planner edits.” |
| G246 | **closed** | Separation rule: `install_from_env` **does** apply after port. |
| G250 | **closed** | R50 ladder nested under Voice_Bot R49 (no `### R50`). |
| G260 | **closed** | Plan I4 add site = after `embed_codes` (not `forward_embeddings` name). |
| G261 | **closed** | Plan step 7 cutover includes live PP-T9. |
| G262 | **closed** | Plan: encoder child owns provider/fuser; 7B pending+add only. |
| G270 | **closed** | US1 + plan Validation require ≥2-step `apply_pending` (same as SC-PP2 / PP-T7). |
| G280 | **closed** | SC-PP3 observable = pinned KV frame count before vs after first sum. |
| G281 | **closed** | SC-PP6 fail if q8 unintelligible vs bf16 or live garbles while offline clean. |
| G282 | **closed** | SC-PP7: no implicit bf16 exception; needs a new spec row. |
| G284 | **closed** | US4 Why: SC-PP7 vs PP13 gates named separately. |
| G285 | **closed** | FR-009 lists SC-PP7 vs PP13 gates. |
| G287 | **closed** | FR-019 = PP1 working copy only. |

## Out of scope

- Shipping **forced text tokens** or connect-time `Information:` as the RAG implementation (PP12).
- Editing `moshi-rag-src` or the NVIDIA snapshot in place.
- Treating NVIDIA 7B safetensors as already containing Moshi-RAG `condition_provider` (they do not; port and load like Kyutai).
- Keeping Moshi-RAG as the shipped **speech** server after PP13.
- Dual production speech servers after cutover.
- Vite client, HTTPS, and NVIDIA client 10 s idle (Hive panel ping is 60 s). The Voice `<select>` / role chips live in that client; Hive uses config keys, not a port of `client/`.
- Closing historic Voice_Bot G7 / SC-015 as if they were this server.
- Calling Moshi-RAG live delay/garble “solved” because PersonaPlex is a different tree, without PP-T9 / PP-T10e.
- Porting moshi-rag `stt/` or STT worker into `opus_loop`.
- Decoding `dep_q` 16 Mimi books instead of NVIDIA `tokens[:, 1:9]`.
- Calling an unpatched PersonaPlex `.to(bfloat16)` load “q8.”
- Using `--cpu-offload` or load-time 8-bit without a saved working-copy q8 as PP11 close-out.
- Copying `moshi_q8_server.py` wholesale or teaching it PersonaPlex flags.
- Passing `moshi_server_argv` into NVIDIA `server.main`.
- `install_loop_probe` on a class without `run_one_step`.
- Running `scripts/moshi_rag_q8_local.py` or Kyutai `export_quantized.py` against PersonaPlex.
- `replace_linear_with_qlinear` on Mimi or the whole server object.
- `copy_missing_weights` on an already-int8 state_dict.
- Closing I4 with a closed-over buffer only (`CUDAGraphed(forward_codes)` sequence-only) without G170 or a recorded `NO_CUDA_GRAPH=1` live path.
- Putting ARC / `condition_provider` Linear layers on the 7B so q8 replace walks them (PP19: encoder child only).
- **Training** a new ARC / conditioner for 7B (new spec if fail-closed at PP-T12).
- A mid-session WS opcode to change PersonaPlex voice (repo has none; reconnect only).
- Closing Moshi_Tool_Lane or claiming TOOL: quality on 7B.
- Hugging Face download-on-start from Hive autostart.
- Porting moshi-rag `stt/` for RAG context (PP8).
- R44/R45 until PP14 (VAD).
- Voice_Bot **R42** STT parent guard (no STT worker on this child).
- Treating Voice_Bot nested R50 ladder as a peer `### R50` row.
- Vendoring `inference_utils` into `hive_planner` (working copy only).
- Using R47 hold-factor as RAG close-out (PP2 / R46).
- Changing `CONNECT_TIMEOUT_S` (q8 stays 15 s) or `PERSONAPLEX_CONNECT_TIMEOUT_S` (60 s) without a new measured 7B `0x00` row (G46).
- Classifier-free guidance (`cfg_coef != 1`) on the live streaming_sum update path.
- hive-desktop inspector spans as close-out (optional later; not SC-PP2).
- Moshi-RAG web UI opcodes `\x07` / `\x09` and `rag_token_id` 4 as Hive RAG close-out.
