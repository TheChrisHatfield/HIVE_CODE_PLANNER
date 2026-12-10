<!--
meta:title: llama.cpp v1.0.0 archival cartridge
meta:hook_id: research.llamacpp_v1
meta:document_type: research
meta:trust_level: medium
meta:last_updated: 2026-11-16
meta:sources: https://huggingface.co/blog/ggml-org/llama-cpp-v1 ; https://github.com/ggml-org/llama.cpp/releases/tag/v1.0.0
meta:read_date: 2026-11-16
-->
# Archival: llama.cpp / ggml v1.0.0 (2026-11-13)

**Hook:** `research.llamacpp_v1`  
**Kind:** Research archive. Facts taken from the Hugging Face blog and the GitHub release notes. Not a reprint of either page. Spec R41 stays primary.

## Provenance

| Field | Value |
|-------|--------|
| Tag | `v1.0.0` |
| Published | 2026-11-13T10:20:19Z (GitHub Actions) |
| Nightly cited on the tag | `b12359` |
| Blog | https://huggingface.co/blog/ggml-org/llama-cpp-v1 |
| Blog archive (in-repo) | [`context-library/sources/research/llamacpp-rag/huggingface-ggml-org-llama-cpp-v1.md`](../../../../context-library/sources/research/llamacpp-rag/huggingface-ggml-org-llama-cpp-v1.md) |
| Release archive (in-repo) | [`context-library/sources/research/llamacpp-rag/github-release-v1.0.0.md`](../../../../context-library/sources/research/llamacpp-rag/github-release-v1.0.0.md) |
| Release | https://github.com/ggml-org/llama.cpp/releases/tag/v1.0.0 |
| Changelog baseline | since `v0.9.0` |
| Libraries | `libllama` headers `llama.cpp/include/`; `libggml` headers `ggml/include/` |

## What 1.0 is for (blog)

Downstream apps already depend on llama.cpp. v1.0 is a **library contract**, not a claim that every model got faster.

Semantic version (ggml-org projects):

| Bump | When |
|------|------|
| MAJOR | Breaking change to the **public C API** in `./include` |
| MINOR | Backward-compatible feature, backend, model support, or API addition |
| PATCH | Bug fix, no API change |

The blog is explicit: this is about **API/ABI** for embedders. It is **not** a freeze of every CLI flag or `llama-server` behavior.

Distribution channels named: pre-release artifacts (Linux, macOS, Windows, Android, iOS), Docker, Debian, Homebrew, conda-forge, MacPorts, Winget, XCFramework. CI scaled with HF Buckets/Jobs; self-hosted runners named NVIDIA, AMD, Qualcomm, Arm, IBM, Intel. ggml backends can be compiled as dynamic libraries and loaded at runtime. Claimed **>150** architecture variants plus mainstream speculative methods.

Blog comment worth keeping: prefill on huge prompts is still called out as a remaining pain (user `Mr-DS-ML-85`). Matches Profile A: **time prefill separately**.

## Release overview (GitHub, paraphrased)

Removes deprecated public API; promotes NextN/speculative API into `llama.h`; OCP **FP8 KV**; host-memory MoE expert cache with configurable **CPU share**; external **PLE** shards; three text architectures (Kimi-K3.1-Pro, Ripple, xing4_0); drama-3 TTS; MageVL-Cowork and Kimi-K3.1 vision; `llama-server` hardening + `/v1/audio/speech`; redesigned web UI; ggml also v1.0.0.

## API / header changes (granular)

| Change | Detail | PR |
|--------|--------|-----|
| Removed | `llama_set_warmup`, **35** deprecated functions, `defrag_thold` and `--defrag-thold` | #30565 |
| Promoted | NextN API from `llama-ext.h` into `llama.h` | #30565 |
| Renamed | `llama_set_embd_state_src` → `llama_set_ctx_state_src` | #30565 |
| Added params | `moe_cache_size`, `moe_cache_cpu_share` on `llama_context_params` | #30966 |
| mtmd | `MTMD_GEN_AUDIO_TYPE_DRAMA3`, `temp` in `mtmd_helper_gen_audio_inp` | #31613, #31655 |
| mtmd-helper | `mtmd_helper_resampler` (streaming PCM at model sample rate) | #31964 |
| Server HTTP | OpenAI-compatible `/v1/audio/speech`; `temperature` on `/tts` | #31763, #31655 |
| Multimodal | **`clip.h` removed**; model/subcontext in **`mtmd`** | #31865 |

Hive Profile A does **not** call these C APIs. Operator risk is only a matching `llama-server.exe`. Custom C bindings elsewhere would break.

## Core inference (granular)

| Topic | Detail | PR |
|-------|--------|-----|
| FP8 KV | `-ctk` / `-ctv` **`f8_e4m3`**; optional static per-tensor scales | #28392 |
| MoE cache | CPU share for misses; LRFU / ClassLRU replacement; **no CPU wait on cached experts** | #30966, #31233, #31888 |
| PLE | Load external PLE/engram GGUF shards `--shard` / `--ple` | #31185 |
| Windows load | Unbuffered model load (mirrors Linux DirectIO) | #26014 |
| Scheduler | Reuse backend scheduler and graph results across reserves; skip unused graph metadata pages | #32009, #32089, #32043 |
| Sampling | Mark every sampling chain as a graph output (no output aliasing) | #32015 |
| KV copy | Fix on-device state copy sizes for **quantized** KV | #30541 |
| Fit | Account for skipped NextN layers when setting `n_gpu_layers` | #31569 |
| Chat parsers | Honor `response_format` in qwen3-coder / deepseek / ministral3, Muse Spark, gemma4 | #31956, #32017, #31915 |
| JSON schema | `allOf` of plain types; escape control chars; sanitize invalid UTF-8 in **tool arguments** | #31834, #31937, #31861 |

New text models named: Kimi-K3.1-Pro (DSA instead of full-attention MLA), Ripple-65B-Preview dense 65B, xing4_0 (mHC, MLA, MoE, MTP). TTS: drama-3 (fishaudio).

## ggml v1.0.0 backends (same tag)

Pruned deprecated public API and legacy `DIAG_MASK` ops. Added configurable YaRN truncation and FP8. Performance work **by backend** (no single speedup figure):

- CUDA / Metal: few-row quantized matmuls, MoE fusion
- CUDA: few-row MMQ for batch size **2–24** (#31533); OCP FP8 (#28413)
- Vulkan: prefill FlashAttention (Intel FA kernel for prefill, #29357); dequantized KV opt with CM2
- SYCL: device-side MoE scheduler
- OpenCL: decomposed Adreno FlashAttention
- WebGPU / Hexagon: more ops
- CPU: 4×4 simd_gemm tile on ARM NEON; Flash Attention V accumulated in F32 (#29810)

## Server (granular)

| Topic | Detail | PR |
|-------|--------|-----|
| Opt-in danger | `--allow-unauthenticated-tools`, `--media-allow-private-urls` | #32113, #32115 |
| Security fixes | `--cors-origins`, DNS rebinding, CORS proxy SSRF, child instance access | #32098, #32115, #32120 |
| Token scope | `HF_TOKEN` restricted to huggingface.co hosts | #31730 |
| MCP | Cancel tool calls on **client disconnect or timeout**; notify MCP server | #32025 |
| Idle | `--sleep-idle-seconds`: stay awake while a request uses state | #32133 |
| Checkpoints | **Reference-counted** context checkpoints instead of deep copies | #30137 |
| Slots | Visit **parent slots before child** for shared-prefix requests | #30779 |
| Schema | Top-level `response_format.schema`; Responses `text.format` JSON schemas | #28697, #26145 |

## Profile A mapping (Hive Voice_Bot R41)

| 1.0 item | Profile A |
|----------|-----------|
| Prefer 1.0+ `llama-server` | Yes. Record `--version` at LL-T004 |
| ABI / `llama.h` | Unused. Hive is HTTP `/v1` |
| `--host 127.0.0.1` | Keep. Do not set unauthenticated tools or private media URLs |
| `--parallel 1` | Keep. Slot/checkpoint work is not a license to raise parallel |
| `--cache-ram 0` | Confirm on `-h` after upgrade |
| `-ctk f8_e4m3` | Optional extra after LL-T004; not default; not a quality promise |
| MoE cache / `--cpu-moe` | **No** on dense 1.5B |
| CUDA few-row MMQ | **No** at `-ngl 0`. Maybe LL-T007 GPU 1 |
| `/v1/audio/speech` | **No.** Moshi is speech |
| `response_format` / tools | **No** on the one-line RAG call |
| Prefill still hard | Yes. LL-T004 `llama-bench -p` vs `-n` |

## Do not claim

v1.0 makes Qwen2.5-1.5B on CPU faster. The blog’s point is **versioning**. The release’s kernels are **backend-specific**.

**UNLOCKS:** `voice.llamacpp_rag`, `research.turboquant`, `research.moe_expert_cache`
