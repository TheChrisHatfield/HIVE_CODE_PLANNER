<!--
meta:title: Voice_Bot llama.cpp RAG research Rosetta Stone
meta:hook_id: voice.llamacpp_rag
meta:search: llama.cpp research Rosetta Stone Voice_Bot R41 TurboQuant MoE-APEX
meta:purpose: Legend for tertiary llama.cpp research distilled for Profile A RAG chat
meta:audience: Agentic coding agents, operator
meta:usage: Load after planning.rosetta when R41 extras or research-watch is in scope. Spec R41 remains execution truth.
meta:format: semantic-markdown-with-hook-tags
meta:status: active
meta:scope: Voice_Bot
meta:priority: secondary
meta:anchor_version: v1
-->
# Voice_Bot llama.cpp research — Rosetta Stone

**Hook:** `voice.llamacpp_rag` · **Search:** `llama.cpp research Rosetta Stone`

Tertiary navigation for llama.cpp **research and release notes** used while specifying R41. **Primary truth:** [`spec.md`](./spec.md) R41, [`plan.md`](./plan.md) § Local RAG LLM, [`tasks.md`](./tasks.md) LL-T001–LL-T008. These files do **not** override the spec. **Sources** under `context-library/sources/research/llamacpp-rag/` hold granular archival notes (tables, flags, who measured). **Cartridges** under [`research/`](./research/) merge those notes with Profile A. Not verbatim reprints of the originals.

## How to use

1. Load this file when the task is Profile A llama.cpp, KV cache, MoE offload, or “should we try this paper?”
2. Open the hook’s **PRIMARY FILES** (cartridge markdown in [`research/`](./research/)).
3. Follow **UNLOCKS**. Stop at the spec if the cartridge says **does not apply**.

## Legend

| Field | Role |
|-------|------|
| **HOOK_ID** | Stable concept |
| **PRIMARY FILES** | Distilled cartridge first |
| **UNLOCKS** | Next hooks |
| **PROFILE A** | Apply / skip for this PC’s CPU 1.5B `/v1` chat |

***

## [HOOK:voice.llamacpp_rag]

**HOOK_ID:** `voice.llamacpp_rag`

**Meaning:** Operator-run llama.cpp serves Moshi-RAG **chat** on loopback `:8002` (Profile A). Hive does not import ggml. GPU 0 is q8 Moshi. Research papers are watch items unless R41 lists them as extras.

**PRIMARY FILES:**

- [research/profile-a-applicability-cartridge.md](./research/profile-a-applicability-cartridge.md)
- [research/innovative-insights-cartridge.md](./research/innovative-insights-cartridge.md)
- [research/concept-graph-emergent.md](./research/concept-graph-emergent.md)
- [spec.md](./spec.md) (R41)
- [plan-llamacpp-rag-llm.md](./plan-llamacpp-rag-llm.md)

**UNLOCKS:** `research.llamacpp_v1`, `research.n_cpu_moe`, `research.turboquant`, `research.moe_apex`, `research.moe_expert_cache`, `resource.constraints`

**PROFILE A:** This is the parent. Execution stays in the spec.

**THREAD COVERAGE:** 2026-11-16 Voice_Bot R41 research ingest (v1.0 notes, XDA `--n-cpu-moe`, OpenAlchemy TurboQuant, MoE-APEX, expert LRU).

***

## [HOOK:research.llamacpp_v1]

**HOOK_ID:** `research.llamacpp_v1`

**Meaning:** llama.cpp **1.0.0** (2026-11-13): library ABI versioning, FP8 KV (`f8_e4m3`), MoE expert-cache extras, speculative API in `llama.h`, backend kernels, `/v1/audio/speech`. Not a blanket speedup. Breaking C API (`clip.h` → `mtmd`).

**PRIMARY FILES:**

- [source: HF blog archive](../../../context-library/sources/research/llamacpp-rag/huggingface-ggml-org-llama-cpp-v1.md)
- [source: GitHub v1.0.0 archive](../../../context-library/sources/research/llamacpp-rag/github-release-v1.0.0.md)
- [research/llamacpp-v1-cartridge.md](./research/llamacpp-v1-cartridge.md)

**UNLOCKS:** `voice.llamacpp_rag`, `research.turboquant`, `research.moe_expert_cache`

**PROFILE A:** Prefer 1.0+ `llama-server.exe`. Keep `127.0.0.1`, `--parallel 1`, `--cache-ram 0`. Do not embed `llama.h`. Do not use audio/speech. CUDA kernels wait for LL-T007.

**Sources:** [Hugging Face ggml-org llama.cpp v1](https://huggingface.co/blog/ggml-org/llama-cpp-v1) (archived in-repo), [GitHub release v1.0.0](https://github.com/ggml-org/llama.cpp/releases/tag/v1.0.0)

***

## [HOOK:research.n_cpu_moe]

**HOOK_ID:** `research.n_cpu_moe`

**Meaning:** Static MoE expert tensors of the first N layers stay in RAM (`--n-cpu-moe` / `--cpu-moe`). Attention, shared weights, KV stay on GPU. Dense models have nothing to peel.

**PRIMARY FILES:**

- [source: XDA archive](../../../context-library/sources/research/llamacpp-rag/xda-8gb-n-cpu-moe.md)
- [research/n-cpu-moe-cartridge.md](./research/n-cpu-moe-cartridge.md)

**UNLOCKS:** `research.moe_expert_cache`, `research.moe_apex`, `voice.llamacpp_rag`

**PROFILE A:** **Skip.** Qwen2.5-1.5B is dense. Do not set `--n-cpu-moe`.

**Sources:** [XDA 8GB GPU MoE RAM offload](https://www.xda-developers.com/i-stopped-thinking-my-8gb-gpu-was-too-small-after-learning-to-offload-moe-llm-layers-to-ram/), [llama.cpp PR 15077](https://github.com/ggml-org/llama.cpp/pull/15077)

***

## [HOOK:research.turboquant]

**HOOK_ID:** `research.turboquant`

**Meaning:** Rotate (FWHT) then quantize the **KV cache** (`turbo3` / `turbo2` on `-ctk`/`-ctv`). Fork (OpenAlchemy), not assumed mainline. Fast path is **CUDA + Flash Attention**. CPU path is correctness, not speed.

**PRIMARY FILES:**

- [source: OpenAlchemy archive](../../../context-library/sources/research/llamacpp-rag/openalchemy-turboquant-kv.md)
- [research/turboquant-kv-cartridge.md](./research/turboquant-kv-cartridge.md)
- [research/turboquant-llamacpp-vllm-proxy.md](./research/turboquant-llamacpp-vllm-proxy.md)

**UNLOCKS:** `research.llamacpp_v1`, `voice.llamacpp_rag`

**PROFILE A:** **Skip the OpenAlchemy fork for close-out.** `-ngl 0`, ctx 4096, 1.5 s timeout. Engine transfer (mix then mainline `f8_e4m3`, per-tile codebook, GPU 1 FA) is spec R41 / LL-T008, not this fork.

**Sources:** [OpenAlchemy TurboQuant post](https://openalchemy.io/en/blog/turboquant-llama-cpp-kv-cache), [llama.cpp discussion 20969](https://github.com/ggml-org/llama.cpp/discussions/20969)

***

## [HOOK:research.moe_apex]

**HOOK_ID:** `research.moe_apex`

**Meaning:** Research llama.cpp system (Mar 2026): token-level expert load, layer prefetch, sequence cache, lower-precision miss experts. Benchmarks vs other MoE-offload systems, not vs Profile A.

**PRIMARY FILES:**

- [source: ACM stub](../../../context-library/sources/research/llamacpp-rag/acm-moe-apex.md)
- [research/moe-apex-cartridge.md](./research/moe-apex-cartridge.md)

**UNLOCKS:** `research.moe_expert_cache`, `research.n_cpu_moe`, `voice.llamacpp_rag`

**PROFILE A:** **Skip.** Needs MoE routers.

**Sources:** [ACM MoE-APEX](https://dl.acm.org/doi/10.1145/3779212.3790187)

***

## [HOOK:research.moe_expert_cache]

**HOOK_ID:** `research.moe_expert_cache`

**Meaning:** Dynamic LRU GPU cache for host-resident MoE experts (mainline PR ~29887, Oct 2026). Placement changes as the router fires. Distinct from static `--n-cpu-moe`.

**PRIMARY FILES:**

- [source: developersdigest archive](../../../context-library/sources/research/llamacpp-rag/developersdigest-moe-cache.md)
- [research/moe-expert-cache-cartridge.md](./research/moe-expert-cache-cartridge.md)

**UNLOCKS:** `research.n_cpu_moe`, `research.moe_apex`, `research.llamacpp_v1`

**PROFILE A:** **Skip.** Dense 1.5B. Never GPU 0.

**Sources:** [developersdigest n-cpu-moe vs moe-cache](https://www.developersdigest.tech/blog/llama-cpp-moe-offload-n-cpu-moe-vs-moe-cache-2026), llama.cpp v1.0 MoE cache notes

***

## Coverage

Hooks cover: 1.0 operator pin, static MoE RAM peel, TurboQuant KV forks, APEX research, dynamic expert LRU, and a single Profile A apply/skip map. Spec R41, G7, R40 3/8/4000 are **not** redefined here.
