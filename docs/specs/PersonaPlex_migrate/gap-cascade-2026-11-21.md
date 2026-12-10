# Gap cascade — PersonaPlex_migrate (10 loops, 9 s pause)

Process: Voice_Bot plan gap cascade (L1 probe → L2 check → L3 patch → L4 review), repeated. Pause 9 s between loops. Listing a lane does not start CodeSpec.

## Loop 1 — L1 Probe (2026-11-21)

Input: `spec.md` G1–G20, `plan.md`, `tasks.md`, Delta micro, Voice_Bot `spec.md` (R38, R40, R41, R43–R45), `voice_bot.py` config, moshi-rag `rag_manager` / `channel`.

Candidate (new):

- C21: PersonaPlex_migrate and Voice_Bot **delta** cite **R52**; Voice_Bot `spec.md` has **no `### R52`**.
- C22: Voice_Bot R43 says Hive does **not** vendor `inference_utils`; PP0 says **port** those packages into the working copy.
- C23: R43–R45 need Moshi-RAG **VAD / turn_manager**; PersonaPlex `opus_loop` has none. G2 is incomplete without a VAD substitute.
- C24: R41 `install_empty_turn_seed` unnamed (PP3 clocks only).
- C25: `HIVE_REF_DISABLE` unnamed.
- C26: NVIDIA 10 s idle close vs Hive 60 s ping (idle close is out of scope as a product, but the **server still closes** unless patched).
- C27: NVIDIA `server.py` seed/query-string bugs (pipeline scan) not a PP row.
- C28: Hive R36: Hive **never downloads weights**; NVIDIA HF download-on-start vs local paths (G16 related).
- C29: `emit --feature PersonaPlex_migrate` / spec-drift not in plan validation.
- C30: Voice_Bot acceptance-crosswalk has no R52 cell.
- C31: Dual Mimi `other_mimi` discarded every frame (pipeline) vs G10.
- C32: RAG context `moshi:` lines vs R38 (`0x02` is not user intent) — need split: RAG transcript vs tool intent.

No edits this loop.

Pause 9 s → Loop 2.

## Loop 2 — L2 Check

Keep only if it cites PP/SC/task/R-row and artifacts disagree or are silent.

| Confirmed | Cite | Keep? |
|---|---|---|
| G21 | R52 claimed vs Voice_Bot spec silent | yes |
| G22 | PP0 port vs R43 “Hive does not vendor” | yes — working copy vs hive_planner |
| G23 | PP6 / R43–R45 VAD missing | yes (tightens G2) |
| G24 | PP3 / R41 empty-turn seed | yes |
| G25 | PP3 vs HIVE_REF_DISABLE | yes |
| G26 | PP10 60 s ping vs NVIDIA 10 s idle | yes (out-of-scope idle vs live close) |
| G27 | PP10 query-string vs NVIDIA seed bugs | yes |
| G28 | PP10 / R36 no Hive download vs HF hub | merge G16 |
| G29 | plan Validation vs spec-drift | yes |
| G30 | Voice_Bot AC vs R52 | yes |
| G31 | PP4 dual Mimi discarded | merge G10 |
| G32 | PP8 vs R38 | yes |

Drop: none of C21–C32 were flavor. Pause 9 s → Loop 3 (L3 inherit patches).

## Loop 3 — L3 Patch

Dropped **G21** (Voice_Bot `### R52` exists at spec.md ~805).

Patched `spec.md`: PP0 fail-closed, PP3 wraps + `HIVE_REF_DISABLE`, PP5 SC-PP3 meaning, PP6 R43 A/B + PP14, PP7 site-packages + new launcher, PP8 text tokens vs R38, PP10 named keys, PP11.5–6 quality/graphs, PP13, PP14, Story 2 encoder optional, SC-PP6, assumptions PP-E1 / slot 1, out-of-scope training/stt/HF, G table statuses.

Pause 9 s → Loop 4.

## Loop 4 — L4 Review

Aligned tasks PP-T3–T14, plan file targets + spec-drift note, Delta edge rules, research “Do not port” scope, Voice_Bot R52 `speech_child`, acceptance-crosswalk R52 row. G19/G30 closed. Fail if emit/spec-drift still undone (G29) → Loop 10.

Pause 9 s → Loop 5.

## Loop 5 — L1 Probe (second pass)

- C33: PersonaPlex `loaders.py` forces **`dep_q` 16**; Moshi-RAG default **8**. Streaming_sum is transformer dim, not dep_q — still unnamed (keep 16).
- C34: No change-impact packet / test-map row for `voice_bot.py` `speech_child`.
- C35: `MOSHI_RAG_ENV_NAMES` allowlist — new child env names refused unless listed (PP10 vs `voice_bot.py`).
- C36: NVIDIA 10 s idle is **Vite client** (pipeline table); Hive panel already 60 s ping. PP10/PP-T13 “must patch server idle” may be **wrong**.
- C37: `other_mimi` still computed and discarded (G10).
- C38: Hive tests `test_voice_bot_config.py` unknown-field refuse — `speech_child` needs that test in PP-T8.

Pause 9 s → Loop 6.

## Loop 6 — L2 Check (second pass)

| Id | Keep |
|---|---|
| G33 dep_q 16 | yes — PP2 silent |
| G34 impact packet | yes — change.impact hook, plan silent |
| G35 MOSHI_RAG_ENV allowlist | yes — PP10 vs Voice_Bot E |
| G36 idle close site | yes — PP10 over-specified |
| G37 other_mimi | merge G10 |
| G38 config tests | merge PP-T8 |

Pause 9 s → Loop 7.

## Loop 7 — L3 Patch (second pass)

Retracted server idle-close requirement (G26). Named `dep_q` 16 (G33), config vs `moshi_rag_env` (G35), impact packet deferred to first src edit (G34). PP-T13 seed/query only. Research “must drop idle” corrected.

Pause 9 s → Loop 8.

## Loop 8 — L1 Probe (third pass)

- C39: `server.py` `seed = int(request["seed"])` — wrong object; should be `request.query`. PP-T13 names this line.
- C40: `request.query["text_prompt"]` / `voice_prompt` **KeyError** if Hive omits the keys. PP10 must send both (empty allowed).
- C41: G17 tasked as PP-T10d live sum — can mark **tasked** not open.

Pause 9 s → Loop 9.

## Loop 9 — L3 Patch (third pass)

PP10: always send query keys. PP-T13: seed from `request.query`. G17/G27 tasked. Remaining **open**: G6 (unproven pin+sum), G10 VRAM, G29 emit/spec-drift, G2 partial (PP14). G34 deferred to src.

Pause 9 s → Loop 10 (emit + spec-drift).

## Loop 10 — L4 Review (emit)

- `py -3.11 -m hive_planner emit --feature PersonaPlex_migrate --force-delta` — **ok** (cartridge micro + specseed).
- `hive_spec_drift_check` PersonaPlex_migrate — **ok**, handoff missing [].
- Voice_Bot spec-drift — **fail** (cannot read spec / missing User Scenarios in checker). Pre-existing Voice_Bot size/template; not patched this cascade.

**Still open (proof, not wording):** G6 pin+sum, G10 VRAM, G2/PP14 VAD. **Tasked:** G17, G27, PP-T2+. **CodeSpec not started.**

Cascade complete (10 loops, 9 s pauses).

---

# Second run — 2026-11-21 (10 loops, 9 s pause)

Do not delete the first run. Spec mining only; listing does not start CodeSpec.

## Loop 1 — L1 Probe (second run)

Input: prior G table, spec PP0–PP14, plan/tasks/delta, Voice_Bot R38/R40/R41/R43–R48/R52, pipeline scan, NVIDIA `server.py` / `loaders.py` / `lm.py` (read-only), moshi-rag `channel.py` / `lm.py` / `config-rag.json` (read-only), Hive `moshi_child_env` / `moshi_q8_server.py`.

Candidate (new):

- C42: Voice_Bot **R46** — streaming_sum is one encoder frame per step then zero; PersonaPlex spec silent (could re-invent R47 hold as “the RAG fix”).
- C43: Voice_Bot **R47** `HIVE_REF_HOLD_FACTOR` lives in moshi-rag `reference_hold.py`; PP0 ports `inference_utils` but does not name hold-as-experiment (default 1).
- C44: Voice_Bot **`retrieval_enabled` → `HIVE_RETRIEVAL_ENABLED` + `install_retrieval_off`** (Hive launcher). PP3 names only **`HIVE_REF_DISABLE`** (R48 in checkout). Two switches; Hive Settings would miss the wrap.
- C45: moshi-rag `update_streaming_sum_tensors` **asserts `cfg_coef == 1.0`**. PersonaPlex `LMGen` / PP2 silent.
- C46: PP10 **15 s** handshake vs PersonaPlex **0x00 after 7B voice+text prefill + pin** (1.5B q8 was ~4.9 s). Unproven, not a product timeout invention.
- C47: Both trees **`dim` 4096** (`config-rag.json` vs PersonaPlex `_lm_kwargs`). PP0 fail-closed is still right if measured mismatch; the dim table can start 4096=4096. Encoder **weights** still Moshi-RAG ARC (no 7B `condition_provider` in NVIDIA safetensors).
- C48: NVIDIA `seed = int(request["seed"]) if "seed" in request.query` — still wrong object when key present (G27/PP-T13 already tasked).
- C49: Plan file-target label **“Idle/query”** after G26 retracted idle patch.
- C50: Recv **kind 1 only** vs Hive sending **0x01** only (R36) — likely inherit OK, not a new opcode.
- C51: R5 async conversation vs NVIDIA **one `asyncio.Lock`** — Voice_Bot already one speech session; drop unless artifacts disagree.

No edits this loop (probe only).

Pause 9 s → Loop 2.

## Loop 2 — L2 Check (second run)

Keep only if it cites PP/SC/task/R-row and artifacts disagree or are silent.

| Id | Cite | Keep? |
|---|---|---|
| G42 | R46 vs PP2 silent on one-frame-then-zero | yes — inherit, refuse hold-as-close-out |
| G43 | R47 / PP0 `inference_utils` silent on hold factor | yes — port helper default 1; not SC-PP2 |
| G44 | PP3 `HIVE_REF_DISABLE` vs Voice_Bot `retrieval_enabled` / `install_retrieval_off` | yes |
| G45 | PP2 vs moshi-rag `cfg_coef == 1.0` | yes |
| G46 | PP10 15 s vs 7B prefill+pin 0x00 | yes — **open proof**, do not invent a new timeout |
| G47 | PP0 fail-closed vs both loaders `dim` 4096 | yes — name the scan; live tensor still required |
| G48 | PP-T13 seed line | merge G27 (already tasked) |
| G49 | plan “Idle/query” vs G26 | yes — label only |
| G50 | PP9 / R36 recv 0x01 | drop — artifacts agree |
| G51 | R5 vs session lock | drop — Voice_Bot already one speech session |

Prior leftovers unchanged: G6 open, G10 deferred, PP14 deferred, PP-T2/T10d/T13 tasked.

Pause 9 s → Loop 3 (L3 inherit patches).

## Loop 3 — L3 Patch (second run)

Patched `spec.md`: PP0 dim-4096 scan + fail-closed still live; PP2 R46 consumption, R47 hold default 1 not close-out, `cfg_coef == 1.0`; PP3 `install_retrieval_off` + `HIVE_REF_DISABLE`; PP10 15 s kept, G46 named; G table G42–G47/G49; out-of-scope hold/timeout/cfg. `plan.md` query/seed label. `tasks.md` PP-T4/T5/T8/T12. Delta edge rules. No Voice_Bot rewrite. No src.

Pause 9 s → Loop 4.

## Loop 4 — L4 Review (second run)

Cross-check: PP0 table lists `reference_hold.py`; SC-PP2 requires `cfg_coef == 1.0` and rejects hold-as-pass; tasks PP-T4/T5/T8/T12 match; delta edges match; plan G46 listed as CodeSpec blocker. Research pipeline pointer (not Voice_Bot spec): R46 / cfg 1 / dim 4096. R52 already names `speech_child` — no Voice_Bot spec edit. Remaining **open/proof**: G6, G10, G46, G2/PP14. **Tasked**: G17, G27, PP-T2.

Pause 9 s → Loop 5.

## Loop 5 — L1 Probe (second run, pass 2)

- C52: Voice_Bot **R5/G6** (agent mode) vs this feature’s **G6** (pin+sum) — same id, different meaning.
- C53: Moshi-RAG `config-rag.json` **context 3000** vs PersonaPlex `_lm_kwargs` **context 2048** (PP5 pin window). Spec silent (dep_q was named; context was not).
- C54: NVIDIA `copy_missing_weights` default True (dep_q 8→16 copy). PP11 export silent on keeping that architecture.
- C55: First-run G38 `test_voice_bot_config` unknown-field / `speech_child` — PP-T8 still does not name that test.
- C56: Dual Mimi / pin+sum / VAD — already G10, G6, PP14; do not re-open wording.

Pause 9 s → Loop 6.

## Loop 6 — L2 Check (second run, pass 2)

| Id | Keep? |
|---|---|
| G52 Voice_Bot G6 vs PP G6 | yes — naming; not a product row |
| G53 context 2048 vs 3000 | yes — PP5 silent |
| G54 copy_missing_weights | yes — PP11 silent |
| G55 config unknown-field tests | yes — PP-T8 silent after G38 merge |
| C56 | drop — already open |

Pause 9 s → Loop 7.

## Loop 7 — L3 Patch (second run, pass 2)

Named G6 ≠ Voice_Bot agent G6. PP5/assumptions **context 2048**. PP11/`PP-T10b` `copy_missing_weights`. PP-T8 config tests. G52–G55 closed. GPU-proof gaps untouched.

Pause 9 s → Loop 8.

## Loop 8 — L1 Probe (second run, pass 3)

- C57: PP0.3 / PP10 encoder **process** = working-copy `server_conditioner` + working-copy `PYTHONPATH`. Hive `encoder_argv` today is `moshi.server_conditioner` with the **q8 child’s** moshi-rag `PYTHONPATH`. PP-T8 does not say to switch encoder PYTHONPATH when `speech_child=personaplex`. Mid-migrate `moshi_q8` stays rag path.
- C58: Plan validation still omits G46 / context 2048 (spec has them).
- C59: Cartridge specseed stale until loop-10 emit (G29 closed last run).

Pause 9 s → Loop 9.

## Loop 9 — L3 Patch (second run, pass 3)

PP10 + PP-T8 + plan: encoder PYTHONPATH = working copy when `speech_child=personaplex` (G57 tasked). Plan lists G46 + context 2048. C59 → Loop 10 emit.

Remaining **open/proof**: G6, G10, G46, G2/PP14. **Tasked**: G17, G27, G57, PP-T2+.

Pause 9 s → Loop 10 (emit + spec-drift).

## Loop 10 — L4 Review (second run, emit)

- `py -3.11 -m hive_planner emit --feature PersonaPlex_migrate --force-delta` — **ok** (micro, specseed, source-map, manifest).
- `hive_spec_drift_check` PersonaPlex_migrate — **ok**, `behavioral` [], `drift_items` [], handoff missing [].
- `hive_wiring_audit_check` — **fail** (expected): attestation still Voice_Bot; tasks checklist 2 unchecked (working-copy + Hive not implemented). Not recorded as done. CodeSpec not started.

**Still open (proof):** G6 pin+sum, G10 VRAM, G46 7B `0x00` time, G2/PP14 VAD. **Tasked:** G17, G27, G57, PP-T2+. **Closed this run:** G42–G45, G47, G49, G52–G55.

Second-run cascade complete (10 loops, 9 s pauses).

---

# Moshi→Moshi-RAG diligence vs PersonaPlex (9 loops, 9 s) — 2026-11-21

Focus: Kyutai file/tensor delta, not Hive panel. Pause 9 s between loops. No CodeSpec.

## Loop 1 — L1 Probe (Kyutai organs)

Moshi-RAG `get_moshi_lm`: builds `condition_provider` from `config-rag.json` `conditioners`, `fuser` via `get_condition_fuser`, loads `condition_provider.*` / `fuser.*` as **float** `strict=False`. Live talk still uses **remote** `/embed` (`server_conditioner.encode` → `get_streaming_sum`). Encoder loads **only** `condition_provider.conditioners.reference_with_time.*` (Hive Windows frombuffer patch).

PersonaPlex `get_moshi_lm`: no `conditioners`/`fuser`; `dep_q` 16; casts **all** tensors (later PP11). `lm.py` has no `ConditionFuser`. `opus_loop` has no RAG.

Candidates:
- C70: Putting `multi_arc_encoder` on the **7B process** would duplicate GPU 0 ARC. Kyutai live path is **remote tensor + LM fuser buffers**.
- C71: `config-rag.json` fuser maps `reference_with_time` → `streaming_sum`; LUT `first_speaker`. Unnamed as encoder-vs-LM split.
- C72: Encoder weight load must keep Hive **frombuffer** (session 27 AV), not vanilla `load_file`.
- C73: `n_q` 16 / `dep_q` 8 vs PersonaPlex `dep_q` 16 — fuser dim 4096 is independent; do not copy dep_q.
- C74: `text_card` 32000 vs NVIDIA tokenizer — RAG does not retokenize reference into LM text card.
- C75: `LMGen.step` fusion point vs Moshi-RAG `_step` + `batch_runner.apply_pending`.
- C76: Kyutai `first_speaker` LUT prepend vs NVIDIA pin.

Pause 9 s → Loop 2.

## Loop 2 — L2 Check (Moshi→RAG diligence)

Keep G70 (no ARC on 7B GPU 0), G71 (fuser map), G72 (frombuffer), G74 (no retokenize), G75 (`input_ + streaming_sum` in `forward_text`), G76 (skip LUT prepend). Drop C73 as already dep_q 16.

Pause 9 s → Loop 3.

## Loop 3 — L3 Patch

PP19: encoder ARC vs 7B add. PP0.3 load = encoder only. G70–G76. `forward_embeddings` is the NVIDIA add site. Tasks PP-T12.

Pause 9 s → Loop 4.

## Loop 4 — L1 Probe (`llm/` + `reference/`)

Kyutai added `llm/client.py` `LLMClient.generate` and `reference/llm_reference_generator.py` (`process_reference_text`, `clean_reference_text` Hive strip `Reference:` / `Human:`). Hive wraps those **class methods** in `personaplex_server.py`.

C77: `clean_reference_text` unnamed in PersonaPlex spec.
C78: Prompt templates `REFERENCE_PROMPT_TEMPLATE_FILE*` must copy with the package.
C79: `get_llm` / env `LLM_BASE_URL` same as Moshi-RAG.

Pause 9 s → Loop 5.

## Loop 5 — L2 Check (`llm/`)

Keep G77–G79 (PP3).

Pause 9 s → Loop 6.

## Loop 6 — L3 Patch

PP3: `clean_reference_text` + prompt templates + `LLMClient`. G77–G79 closed.

Pause 9 s → Loop 7.

## Loop 7 — Pin vs add

Kyutai had no pin. G80: no streaming_sum during prefill; add only on post-handshake `step`.

Pause 9 s → Loop 8.

## Loop 8 — L4 Review

PP19, PP18, PP3 templates, G80, PP-T12/T4. Proof still G6/G10/G46.

Pause 9 s → Loop 9.

## Loop 9 — Emit

`emit --feature PersonaPlex_migrate --force-delta` — **ok**. spec-drift after emit.

Moshi→Moshi-RAG diligence cascade complete (9 loops, 9 s pauses). CodeSpec not started.

---

# Q8 diligence vs Moshi-RAG quantize (9 loops, 9 s) — 2026-11-21

Ground truth: `moshi-rag-src/moshi/moshi/utils/quantize.py`, `scripts/moshi_rag_q8_local.py`, G7 `weight_scb.float()`, Hive `moshi_q8_server.py` stream_load. No CodeSpec.

## Loop 1 — L1 Probe

PersonaPlex has **no** `utils/quantize.py`. `get_moshi_lm` does `state_dict[key].to(device, dtype)` then `model.to(..., dtype=dtype)` — G7 class. `replace_linear_with_qlinear` walks **all** Linear; Mimi (×2) must stay float. Hive export script requires **HF repo** + `CheckpointInfo.get_moshi(fuse_lora=True)` + mutates `conditioners` in config — PersonaPlex has neither LoRA path nor those JSON keys. `copy_missing_weights` 8→16 on **int8** concat is unsafe. QLinear.forward uses `x.half()`. CUDA graphs wrap `forward_codes` which would hit QLinear.

Candidates C90–C98.

Pause 9 s → Loop 2.

## Loop 2 — L2 Probe (recipe vs NVIDIA loaders)

- `get_moshi_lm` forces `dep_q=16` then `copy_missing_weights` copies gating/linears/depformer_in/depformer_emb 0..7 → 8..15.
- Then **every** tensor `.to(device, dtype)` including future int8/SCB.
- Then `model.to(..., dtype=dtype)` again (G7 class).
- `_lm_kwargs` still ships `dep_q: 8`; expansion is load-time only.
- `QLinear.__init__` `assert linear.bias is None`. PersonaPlex `bias_proj` default False and not in `_lm_kwargs` — LM linears OK. Mimi `ProjectedTransformer` / VQ `nn.Linear` **have** projection linears; walking Server would hit those.
- Hive `moshi_rag_q8_local.py`: HF repo, `fuse_lora=True`, `CheckpointInfo.get_moshi`, rewrites `moshi_name` + `quantize` + hf:// mimi. PersonaPlex loaders have **no** CheckpointInfo; `DEFAULT_REPO` is nvidia/personaplex.
- `quantize.py` comment: replace **before** state_dict load for serving; for **export**, replace **after** bf16 load. Call twice so `child.float()` on SCB.
- `moshi_q8_server.stream_load` maps I8/U8/BF16; `eval`+`requires_grad=False`. PP-T8 forbids editing that file; `personaplex_server.py` must carry the same three Windows fixes.

Pause 9 s → Loop 3.

## Loop 3 — Inherit + PP11 rewrite

Patched spec PP11 steps 1–9: dedicated export, LM-only, copy_missing **export vs load**, loader skips, personaplex_server stream_load, graphs-before-replace, quality. G90–G99. G54 narrowed. Out-of-scope: moshi_rag_q8_local, Mimi replace, int8 copy_missing. Tasks PP-T10a–c; plan; delta micro.

Pause 9 s → Loop 4.

## Loop 4 — Serve-time QLinear modules

Moshi-RAG `LMModel` `if quantize: replace_linear_with_qlinear(self)` and transformer **per-layer** `to(device)` then replace. PersonaPlex has neither. Loading int8 into `nn.Linear` fails. QLinear ctor on **meta** (PersonaPlex bf16 trick) would quantize empty meta weights. G108.

Pause 9 s → Loop 5.

## Loop 5 — Loader Patch 1 + Mimi leak

`torch.concat` on depformer self_attn when shapes differ: on q8 this mixes int8 with a float slice. G109. Export must not `get_mimi`. `quantize` must not fall through to `StreamingTransformerLayer` (no `**kwargs`). G111.

Pause 9 s → Loop 6.

## Loop 6 — Dtype / graphs / freeze

Hive STT q8 bench loads **fp16** then replace (KV cache follows in_proj). PersonaPlex `get_moshi_lm` default **bfloat16** — G110. Serve: eval + requires_grad False (moshi_q8_server: `pcm.numpy()` else fails). QLinear.forward `x.half()`; graphs capture that. G97 + G17.

Pause 9 s → Loop 7.

## Loop 7 — Pin vs add vs q8

PP19: no `condition_provider` on 7B. Q8 replace would otherwise int8 the encoder/fuser. G112 closed inherit. streaming_sum buffers are not Linear. Prefill/pin stays bf16-or-fp16 embeddings, not QLinear.

Pause 9 s → Loop 8.

## Loop 8 — L4 Review

PP11 1–9, SC-PP6, PP-T10a–c/T8 G96, G90–G112, G54 narrowed. Proof still G6/G10/G46/PP14. No CodeSpec. Plan: do not edit `moshi_q8_server.py` / `moshi_rag_q8_local.py`.

Pause 9 s → Loop 9.

## Loop 9 — Emit

`emit --feature PersonaPlex_migrate --force-delta` — **ok**. `spec-drift-check --feature PersonaPlex_migrate` — **ok** (`drift_items` []).

Q8 diligence cascade complete (9 loops, 9 s pauses). CodeSpec not started.

Tasked: G90–G93, G95–G98, G108–G111. Closed: G94, G99, G112. Unchanged proof: G6, G10, G46, PP14.

---

# Hive integration diligence (9 loops, 9 s) — 2026-11-21

Ground truth: Hive `_listen_gate` / `VoiceBotConfig` / `moshi_q8_server.py` wraps vs NVIDIA `server.py`. No CodeSpec.

## Loop 1 — L1 Probe

`_listen_gate` spawn is `q8 = bool(moshi_q8_weights)` only — `speech_child` is unread. Both-set would still launch moshi-rag. Handshake `_connect_handshake(url)` has **no query**. NVIDIA `request.query["text_prompt"]` / `["voice_prompt"]` required; `voice_prompt` is a **filename under `--voice-prompt-dir`**, not a Hive absolute path. NVIDIA `main()` always `hf_hub_download(config.json)` and voices.tgz unless dir set. `moshi_q8_server` imports `LocalSpeechToText`, `CheckpointInfo.get_moshi`, `run_one_step` loop probe — PersonaPlex has none. `Q8_RAG_ENV` always requires encoder+LLM even for handshake-only. `MOSHI_Q8_KEYS` all-or-nothing; no personaplex key tuple. `install_loop_probe` binds `ServerState.run_one_step`; NVIDIA is `opus_loop`.

Candidates C120–C135.

Pause 9 s → Loop 2.

## Loop 2 — L2 Probe (argv / wrap / URL)

`moshi_server_argv` injects `--config`, `--batch-size`, `--max-reference-tokens` into `moshi.server.main()`. NVIDIA argparse **rejects** those. `personaplex_server.py` needs its own argv: `--moshi-weight`, `--mimi-weight`, `--tokenizer`, `--voice-prompt-dir`, `--static none`, `--device`. Probe/hold/open all use the same `moshi_url` string — query must be on **every** connect including `_probe_code`, `_peek_fresh` URL match. Held URL with query vs without query would miss the hold. `encoder_child_env` drops CUDA pin (keep). `sys.path.insert(.../src)` in launcher is how `hive_planner` imports while PYTHONPATH is moshi-only — copy that, do not put `src/` on child PYTHONPATH. Tests: `test_gate_with_q8_keys_starts_the_q8_launcher` must stay green when `speech_child` default is `moshi_q8`.

Pause 9 s → Loop 3.

## Loop 3 — Inherit PP20

Wrote PP20 parent+child wrap table. G120–G123, G126, G137, G140, G143, G150. FR-015. PP-T8/T13. Plan/delta. Out-of-scope: wholesale q8 launcher copy, `moshi_server_argv` into NVIDIA, loop_probe without `run_one_step`.

Pause 9 s → Loop 4.

## Loop 4 — Config fallthrough + 0x02

`VoiceBotConfig.__post_init__` last branch is “positive integer”. New strings without a `continue` arm fail load. G151. NVIDIA `opus_loop` already emits `\x02` text tokens — tool lane stays. G152 closed.

Pause 9 s → Loop 5.

## Loop 5 — PP10 vs PP20 keys

PP10 listed no `personaplex_src` and implied a config json. Aligned PP10 to PP20 (`personaplex_src`, no `--config`). Inspect MCP q8 log prefixes are operator-only, not SC-PP7.

Pause 9 s → Loop 6.

## Loop 6 — Tests / slot / GPU

Extend `test_voice_moshi.py` / `test_voice_moshi_server.py` / `test_voice_bot_config.py` / `test_voice_gpu.py` (q8+gpu fixtures). Default `speech_child=moshi_q8` keeps those green. Encoder still GPU 1 via `encoder_child_env`. Slot 1: wrap `get_moshi_lm` share optional; NVIDIA already one WS. G34 packet on first src edit.

Pause 9 s → Loop 7.

## Loop 7 — Handshake is the RAG/persona connect

NVIDIA `handle_chat` reads query then prefills then sends `0x00`. Hive’s **first** websocket (probe or hold) is that request. Missing query → KeyError → `moshi_unreachable` even if the child is up. G121 is load-bearing. Pin (PP5) happens on that same socket; streaming_sum later (PP19/G80).

Pause 9 s → Loop 8.

## Loop 8 — L4 Review

PP20, FR-015, PP-T8/T13, G120–G123/G126/G137/G140/G143/G150–G152. Proof still G6/G10/G46/PP14. Do not CodeSpec. q8 tests stay default path.

Pause 9 s → Loop 9.

## Loop 9 — Emit

`emit --feature PersonaPlex_migrate --force-delta` — **ok**. `spec-drift-check --feature PersonaPlex_migrate` — **ok**.

Hive integration cascade complete (9 loops, 9 s pauses). CodeSpec not started.

Tasked: G120–G123, G126, G137, G140, G143, G150, G151. Closed: G152. Unchanged proof: G6, G10, G46, PP14.

---

# Delay + garble vs PersonaPlex opus_loop (2026-11-21)

Voice_Bot: live delay = step slower than 12.5 Hz (STT-in-loop); live garble = server pipeline (R50 offline q8 clean). NVIDIA `opus_loop`: no STT; **does** `other_mimi.encode`+`decode` every frame and discards; PCM `while` catch-up; `tokens[:, 1:9]`. PP21 + SC-PP11. Cannot claim cleared until PP-T9 / PP-T10e. CodeSpec not started.

---

# Injection-site 3-loops (I1–I10) — 2026-11-21

## I1 Encoder `/embed`

L1: PP18 + frombuffer. L2: empty text posts; fail → no update. L3: **G172** cast to 7B dtype.

## I2 `update_streaming_sum_tensors`

L1: list × batch, `[T,dim]`. L2: slot 1. L3: **G173** squeeze `[1,T,dim]`.

## I3 `apply_pending`

L1: Kyutai `batch_runner` before `step`. L2: PersonaPlex has no runner. L3: **G171** first lines of `LMGen.step`; zero if empty (R46).

## I4 embedding add + graphs

L1: NVIDIA `graphed_main(input_)` sequence-only; Kyutai passes `condition_streaming_sum`. L2: add after `embed_codes`, before transformer, `[B,1,4096]`. L3: **G170** graph **argument**. No add on `step_embeddings` (pin).

## I5 pin KV

L1–L3: after prefill, before `0x00`; RAG does not re-pin. Closed G80.

## I6 `opus_loop`

L1: dual codec. L2: skip `other_mimi` (PP21). L3: 8-book decode; I3 inside `step`.

## I7 QLinear

L1–L3: PP11; LM-only; before load and graphs.

## I8 Hive query

L1–L3: PP20 G121/G140; not RAG.

## I9 LLM wrap

L1–L3: `process_reference_text` name frozen; `collect_lines` in hive_planner.

## I10 `RAGManager.trigger`

L1–L3: TaskGroup G60; not in 80 ms step; Rule B `wait_steps=0`.

Injection 3-loop set complete. CodeSpec not started.

---

# Inspect + voice change (2026-11-21)

Inspect: `hive_inspect_audio` parses `q8 step`/`q8 recv` in `moshi-server.log`; PersonaPlex child must keep those prefixes (G180). Speaker IO is parent. No STT/loop lines. `hive_inspect_runtime` stack probes `moshi_url` HTTP.

Voice: NVIDIA `handle_chat` loads wav/`.pt` from query+dir when path ≠ `lm_gen.voice_prompt`, then prefill+pin. Recv kind 1 only — **no mid-call voice opcode**. Hive: new connect. Empty query must skip (G181), not FileNotFoundError.

NVIDIA **Vite pull-down:** `client/src/pages/Queue/Queue.tsx` Voice `<select>` 18 `.pt` (NAT*/VAR*); disabled while connected. Role = chips + textarea. Not in Python `moshi.server`. Hive = config, not port `client/` (G184 deferred). CodeSpec not started.

---

# Spec-only inspection cascade (10 loops, 9 s, attempt each loop) — 2026-11-21

Process: L1 probe → L2 check → L3 patch → L4 review, repeated. Independent attempt-run each probe loop. No CodeSpec. Spec wording only.

## Loop 1 — L1 Probe (three attempt-runs)

Attempts: [PP0–PP9](ff972809-3710-47d3-93f4-04b06a506842), [PP10–out](3752b0fb-4c20-46e1-a8d4-6372b1ab25ba), [Voice_Bot R-rows](7025a63a-d119-4bf5-ab70-9a371006dbdb).

Candidates: C201–C210, C221–C232, C241–C250 (see those reports). Strongest: ConditionProvider on 7B vs encoder; `collect_lines` two modules; Separation wrap contradiction; SC-PP2 update-only; PP13 missing SC-PP11; Story 3 q8 vs T3–T7; T4 launcher vs T8 file; SC-PP7 vs Story 4; R50 heading.

No edits this loop.

Pause 9 s → Loop 2.

## Loop 2 — L2 Check

| Id | Keep? |
|---|---|
| G201 ConditionProvider | yes |
| G202 collect_lines names | yes (merge C222/C247) |
| G203 add site name | yes |
| G204 PP13 gates | yes (merge C227/C228) |
| G205 SC-PP2 consume | yes |
| G206 Hive smoke vs close-out | yes (merge C224/C225/C231) |
| G207 FR-002 templates | yes |
| G208 PP0.3 label | yes |
| G209 SC-PP9 refuse locus | yes |
| G210 TaskGroup | yes |
| G221 Story 3 q8 | yes |
| G223 T4 vs T8 | yes |
| G226 SC-PP7 q8 | yes |
| G230 Story 4 IT | yes |
| G232 FR-018 role | yes |
| G241 retrieval_enabled | yes — inherit Hive code |
| G243 R48 scope | yes |
| G246 Separation wrap | yes |
| G250 R50 nested | yes |
| C242 cfg_coef | drop — moshi-rag, already PP2 |
| C244 rag_token | drop — G62 |
| C245 argv cap | drop — G150 |
| C248 R42 | drop as product; name skip in out-of-scope |
| C249 R36 OD-2 | inherit sentence in PP10 |

Pause 9 s → Loop 3.

## Loop 3 — L3 Patch

Patched `spec.md` / `plan.md` / `tasks.md` / delta micro as G201–G250 closed rows. PP13 + US4.3 include SC-PP3 and SC-PP11. CodeSpec not started.

Pause 9 s → Loop 4.

## Loop 4 — L4 Review

Cross-check: PP2 encoder-only provider; I4 add site; SC-PP2 ≥2 steps; PP-T4 no launcher file; PP-T8 creates wraps; SC-PP7 q8; Story 3 fixture vs PP-T9 live. Proof still G6/G10/G46/PP14.

Pause 9 s → Loop 5.

## Loop 5 — L1 Probe (attempt-run)

Attempt: [rescan patched spec](48dd8ed0-6f30-4155-9c8d-9f0a96a49485).

Leftover: C260–C262 all in `plan.md` (I4 add site still `forward_embeddings`; cutover omitted PP-T9; grow LMGen like Moshi-RAG without encoder split). Spec/tasks/delta aligned.

Pause 9 s → Loop 6.

## Loop 6 — L2 Check

Keep G260–G262. Drop further Story/FR nits as closed. Proof G6/G10/G46/PP14 unchanged.

Pause 9 s → Loop 7.

## Loop 7 — L3 Patch

`plan.md` PP19 I4 wording; step 7 includes PP-T9; approach item 3 encoder-child split. `tasks.md` PP-T4 no longer claims RAGManager (PP-T6). G260–G262 closed.

Pause 9 s → Loop 8.

## Loop 8 — L1 Probe

Grep: plan/spec I4 agree. Historical cascade line about `forward_embeddings` add site left as archive. No new C.

Pause 9 s → Loop 9.

## Loop 9 — L3 (none)

No further wording patch. Remaining open = proof only.

Pause 9 s → Loop 10.

## Loop 10 — L4 Review (emit)

- `py -3.11 -m hive_planner emit --feature PersonaPlex_migrate --force-delta` — **ok**.
- `hive_spec_drift_check` PersonaPlex_migrate after emit — **ok** (`behavioral` [], `drift_items` [], `spec_actions` [], handoff missing []).
- CodeSpec **not** started.

**Still open (proof):** G6 pin+sum, G10 VRAM, G46 7B `0x00`, G2/PP14 VAD.

**Closed this cascade (wording):** G201–G210, G221, G223, G226, G230, G232, G241, G243, G246, G250, G260–G262.

Spec-only inspection cascade complete (10 loops, 9 s pauses, independent attempt each probe loop).

---

# Spec-only inspection cascade — fourth run (10 loops, 9 s) — 2026-11-21

Do not delete prior runs. Independent attempt each probe. No CodeSpec.

## Loop 1 — L1 Probe

Attempts: [C270+](595f822c-f7b0-4237-a191-605d1621b4b5), [C280+](c49400b3-0961-4278-9ba0-87efe61089a2).

Keep: C270/C283 US1 vs SC-PP2; C280 SC-PP3 observable; C281 SC-PP6 judge; C282 unbounded bf16 exception; C284–C285 SC-PP7 vs PP13 shorthand; C287 PP1 no FR. Drop archive/proof.

Pause 9 s → Loop 2.

## Loop 2 — L2 Check

Keep G270, G280–G282, G284, G285, G287. Merge C271 into G270. C286 absorbed into G206 note.

Pause 9 s → Loop 3.

## Loop 3 — L3 Patch

US1 + plan Validation ≥2 consume; SC-PP3 frame count; SC-PP6 fail rules; SC-PP7 no implicit bf16; FR-009 split; FR-019 PP1; US4 Why; delta; G table.

Pause 9 s → Loop 4.

## Loop 4 — L4 Review

Patched rows match PP-T7. Proof still G6/G10/G46/PP14.

Pause 9 s → Loop 5.

## Loop 5 — L1 Probe

Attempt: [rescan](33986127-000d-44f9-964b-4d9a354cc3ef). **C290+ none.**

Pause 9 s → Loop 6.

## Loop 6 — L2 Check

No new keep. Pause 9 s → Loop 7.

## Loop 7 — L3

None. Pause 9 s → Loop 8.

## Loop 8 — L1

None besides proof. Pause 9 s → Loop 9.

## Loop 9 — L3

None. Pause 9 s → Loop 10.

## Loop 10 — emit

- `py -3.11 -m hive_planner emit --feature PersonaPlex_migrate --force-delta` — **ok**.
- `hive_spec_drift_check` PersonaPlex_migrate after emit — **ok**.
- CodeSpec **not** started.

**Still open (proof):** G6, G10, G46, G2/PP14.

Fourth-run cascade complete.

























