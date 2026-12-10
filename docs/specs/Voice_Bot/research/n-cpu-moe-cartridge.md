<!--
meta:title: --n-cpu-moe archival cartridge (XDA 2026-10-22)
meta:hook_id: research.n_cpu_moe
meta:document_type: research
meta:trust_level: medium
meta:last_updated: 2026-11-16
meta:sources: https://www.xda-developers.com/i-stopped-thinking-my-8gb-gpu-was-too-small-after-learning-to-offload-moe-llm-layers-to-ram/ ; https://github.com/ggml-org/llama.cpp/pull/15077
meta:read_date: 2026-11-16
-->
# Archival: static MoE expert RAM offload (`--n-cpu-moe`)

**Hook:** `research.n_cpu_moe`  
**Kind:** Research archive. One author’s laptop. Not this host. Not a reprint of the XDA article.  
**In-repo source:** [`context-library/sources/research/llamacpp-rag/xda-8gb-n-cpu-moe.md`](../../../../context-library/sources/research/llamacpp-rag/xda-8gb-n-cpu-moe.md)

## Provenance

| Field | Value |
|-------|--------|
| Article | “I changed one llama.cpp flag, and my 8GB laptop GPU now runs a 35B model faster than I can read” |
| Author | Abhinav Raj |
| Published | 2026-10-22 16:30 EDT |
| URL | https://www.xda-developers.com/i-stopped-thinking-my-8gb-gpu-was-too-small-after-learning-to-offload-moe-llm-layers-to-ram/ |
| Flag origin | llama.cpp PR [#15077](https://github.com/ggml-org/llama.cpp/pull/15077) (`--cpu-moe` all experts; `--n-cpu-moe N` first N layers). Implemented as tensor overrides; earlier `--override-tensor` still wins if set first. |

Live URL uses **`8gb`** in the path. A shortened `8ab` URL 404s.

## Hardware the author used

| Machine | GPU | VRAM | Role in the piece |
|---------|-----|------|-------------------|
| Desktop | RTX 4070 Ti Super | 16 GB GDDR6X | Prior “fast” box. Qwen3.6-35B-A3B IQ4_XS, 32K ctx; file ~**17.7 GB** on 16 GB VRAM |
| Laptop | Lenovo Legion 5, RTX **3070 Mobile** | **8 GB** | The experiment. Also **32 GB** system RAM implied by comments / later XDA sibling (treat RAM as required, not measured here) |

## Mechanism (as stated)

- MoE: 35B total, ~**3B active** per token; unused experts can live in **RAM**.
- `-ngl 99`: try to put every **layer** on the GPU.
- `--n-cpu-moe N`: peel **expert tensors of the first N layers** back to host RAM (tensor overrides).
- Stay on GPU: attention, embeddings, shared weights, **KV cache** (generation-critical).
- Experts copy to GPU when the router selects them.

Dense models have no idle expert set. The author ran a dense 27B **as a control**, not as a candidate for this flag.

## Benchmark command (author)

```
.\llama-bench.exe -m Qwen3.6-27B-IQ4_XS.gguf -m Qwen3.6-35B-A3B-UD-IQ4_XS.gguf -ngl 99 -ncmoe 0,28 -p 512 -n 128 -r 3 -ctk q8_0 -ctv q8_0
```

Flag notes from the article:

| Flag | Meaning in this run |
|------|---------------------|
| `-ngl 99` | Attempt all layers on GPU |
| `-ncmoe 0,28` | Sweep **0** (no peel) and **28** (28 layers’ experts in RAM). Short form of `--n-cpu-moe` |
| `-p 512` | Prefill 512 tokens (llama-bench default) |
| `-n 128` | Generate 128 tokens |
| `-r 3` | Three repeats |
| `-ctk q8_0 -ctv q8_0` | 8-bit KV (commenters asked about quality; this is **cache** quant, not weight quant) |

## Author’s `llama-bench` table

| Model | File size (author) | MoE layers in RAM | Prompt tok/s | Generation tok/s |
|-------|--------------------|-------------------|--------------|------------------|
| Qwen3.6-27B dense IQ4_XS | 14.37 GiB | n/a (dense) | 38.83 | **0.75** |
| Qwen3.6-35B-A3B UD-IQ4_XS | 16.50 GiB | 0 | 109.66 | **4.02** |
| Qwen3.6-35B-A3B UD-IQ4_XS | 16.50 GiB | **28** | **341.37** | **32.82** |

Read as: same laptop GPU, MoE with 28-layer expert peel is ~**8×** generation vs MoE with no peel; dense 27B generation is unusable (0.75 tok/s). Prompt processing also jumped 109 → 341 tok/s on the MoE.

## What to copy as **method**, not as **our numbers**

1. Sweep with `llama-bench`, not a single lucky chat.
2. Report **prefill and decode separately**.
3. Repeat (`-r`).
4. Dense control if claiming a MoE-only flag.
5. KV quant in the bench must be labelled (here `q8_0`).

## Comment threads (archive, not facts)

- KV quant vs “model precision”: the bench quantized **KV**, weights were already IQ4_XS / UD-IQ4_XS.
- iGPU + NPU: unanswered in the piece.
- RAM floor: commenter claimed 32 GB+ for something “semi-worth using”; not measured in the table.

## Profile A (Hive)

| Item | Decision |
|------|----------|
| `--n-cpu-moe` / `--cpu-moe` | **Do not set.** Qwen2.5-1.5B-Instruct is **dense** |
| `-ngl 99` | **No.** GPU 0 is q8 Moshi. Profile A is `-ngl 0` |
| `llama-bench -p 512 -n 96 -r 3` | **Yes** at LL-T004 (token counts aligned to our 96 cap) |
| Thread / KV extras | Measure; do not import 32.82 tok/s |
| Promote to 3B to “go faster” | Still forbidden if 1.5B is already slow |

**UNLOCKS:** `research.moe_expert_cache`, `research.moe_apex`, `voice.llamacpp_rag`
