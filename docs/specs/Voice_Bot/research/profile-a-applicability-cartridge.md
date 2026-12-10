<!--
meta:title: Profile A applicability map (llama.cpp research)
meta:hook_id: voice.llamacpp_rag
meta:document_type: research
meta:trust_level: high
meta:last_updated: 2026-11-16
meta:promotion: micro (R41 research-watch only; spec remains primary)
-->
# Cartridge: Profile A vs llama.cpp research

**Hook:** `voice.llamacpp_rag`  
**Normative:** [`../spec.md`](../spec.md) R41. This table is tertiary.

Profile A = native Windows `llama-server`, `-ngl 0`, Qwen2.5-1.5B-Instruct Q4, `--ctx-size 4096`, `--parallel 1`, loopback `:8002`, `rag_timeout` 1.5 s, `--max-reference-tokens 96`.

| Hook | Technique | Apply now? | Why |
|------|-----------|------------|-----|
| `research.llamacpp_v1` | 1.0+ binary, loopback, confirm `-h` | **Yes** (operator pin) | HTTP `/v1` only; ABI unused |
| `research.llamacpp_v1` | Keep `--fit off` | **Yes** | 1.0 default is `--fit on`; would fight `--ctx-size 4096` |
| `research.llamacpp_v1` | `--sleep-idle-seconds` | Confirm on `-h` | Do not let process sleep add to 1.5 s RAG |
| `research.llamacpp_v1` | `f8_e4m3` / `q8_0` KV | Extra after LL-T004 | Optional; not default; not TurboQuant |
| `research.llamacpp_v1` | `/v1/audio/speech`, JSON tools, MCP, unauthenticated tools | **No** | Moshi is speech; RAG is one line |
| `research.n_cpu_moe` | `--n-cpu-moe` / `-ngl 99` | **No** | Dense model; GPU 0 is Moshi |
| `research.turboquant` | `-ctk turbo3` fork | **No** | CUDA+FA; CPU = correctness; ctx 4096 |
| `research.moe_apex` | Adaptive expert precision | **No** | Needs MoE; PDF not fetched |
| `research.moe_expert_cache` | `--moe-cache-mib` | **No** | Needs MoE; never GPU 0; 2.2× is a 5090 PR-author MoE run |

**Measurement still required (LL-T004):** prefill vs decode on a **retrieval-sized tail**, thread sweep, Moshi-shaped POST. Warmup POST after listen. KV quant is last, not first. Nested clocks: R40 1.0 s + LLM 1.5 s. See [`innovative-insights-cartridge.md`](./innovative-insights-cartridge.md).

**Rosetta:** [`../llamacpp-research-rosetta-stone.md`](../llamacpp-research-rosetta-stone.md)
