<!--
meta:title: Innovative insights from llama.cpp research × Hive RAG path
meta:hook_id: voice.llamacpp_rag
meta:document_type: research
meta:last_updated: 2026-11-17
meta:trust_level: high
meta:promotion: micro (R41 research-watch; does not change R40 3/8/4000)
-->
# Cartridge: innovative insights (Profile A)

**Hook:** `voice.llamacpp_rag`  
Mined 2026-11-17 from the in-repo sources/cartridges **against** `LLMClient._build_messages`, `LLMReferenceGenerator`, `RAGManager`, and the R40 wrap. Spec R41 remains primary.

These are **not** “install TurboQuant / MoE cache.” Those stay skip.

## 1. Two clocks, not one (highest leverage)

`rag_timeout` (1.5 s) is **`llm_call_timeout` around `llm.generate` only** (`RAGManager` → `wait_for` on the executor). The R40 wrap runs `lines_for` (**1.0 s**) **before** `orig_generate`. Retrieval timeout is swallowed into a timeout line; it does **not** share the 1.5 s wait.

Wall clock for one Moshi reference with sources on: **up to ~1.0 s retrieve + ~1.5 s LLM ≈ 2.5 s**, then the duplex continues. Spec language that “1.5 s bounds the reference” is true only for the **LLM** slice.

Do not lower 96 or 3/8/4000 to “fix” this. If live turns feel late, shorten the **retrieval** budget or skip snippets, not decode.

## 2. Prefill is the uncached tail, not the KV cache

`create()` messages are: optional **system**, then **user** = `llm.prompt` + `context`. Hive retrieval is prepended onto **processed context**, so the stable prefix is **system + template**. Slot 0 / prompt cache can hold that. Every turn still prefills: **retrieval block + conversation turns + `Reference:`**.

TurboQuant/FP8 attack **KV bytes**. At `--ctx-size 4096` and 96 new tokens that is the wrong bottleneck. The HF v1 comment (huge **prefill**) and XDA’s `-p` vs `-n` split match this path.

LL-T004 should treat a **4000-char retrieval-sized user tail** as the prefill case, not a 32K FA demo. If prefill dominates: later extra is a **shorter retrieval tail**, not `-ctk turbo3`.

Do **not** move retrieval into `llm.prompt` or the system message (that busts the cached prefix).

## 3. CPU extras have an order

| Extra | Why |
|-------|-----|
| `--threads` / `--threads-batch` sweep | Prefill uses batch threads; short `stop=\n` decode is small |
| `--spec-type ngram-mod` (LL-T005) | Speculation **without** a second GGUF; unique CPU-friendly lever from the dense-model writeups |
| Draft 0.5B (LL-T006) | Second model **shares the same CPU**; only after ngram and only if 3B was promoted |
| KV `q8_0` / `f8_e4m3` | Tiny at 4096; do not burn the first LL-T004 on this |
| GPU 1 `-ngl` (LL-T007) | Then 1.0 **few-row CUDA MMQ (BS 2–24)** may matter; keep `--parallel 1` / small batch. Do not raise batch to mimic vLLM |
| TurboQuant / `--moe-cache-mib` | CUDA+FA 32K or MoE routers — skip |

## 4. Warm the cached prefix before the first voice turn

Upstream `LLMClient.warmup` is `generate(..., context="", max_new_tokens=5)` — that is exactly **system + template**, the cacheable prefix. If q8 Moshi starts before llama-server is warm, the first live reference pays full prefill inside 1.5 s.

Wired order: **llama-server up → `GET /v1/models` (preflight) → q8 child → upstream `LLMClient.warmup`.** `start_moshi_rag_llm.ps1` does not POST. An extra operator POST after listen is optional. Do not clamp warmup to 96 (R41 already leaves `max_new_tokens=5`).

## 5. If a future GGUF is MoE (not now)

developersdigest pick-by-task: long RAG-like prompts want **`--fit` + modest cache**, not `-cmoe` (prefill dropped 0.73× when all experts left the GPU). Cache only helps **≤32-token** batches (decode). Profile A is still dense 1.5B; this is a **watch** if the operator ever switches MoE on GPU 1.

## 6. Structure is `stop=\n` + temperature 0

1.0 JSON-schema / `response_format` / tools are for coding agents. Moshi wants one line. Do not add schema.

## Non-insights (already decided)

No ggml in Hive. No GPU 0. No llama.cpp audio. No `--fit on`. No TurboQuant fork. No `--n-cpu-moe` on 1.5B.

Principle transfer (not 1:1 flags) is [`concept-graph-emergent.md`](./concept-graph-emergent.md).
