<!--
meta:title: Dynamic MoE expert LRU cache distilled cartridge
meta:hook_id: research.moe_expert_cache
meta:document_type: research
meta:trust_level: medium
meta:last_updated: 2026-11-16
meta:sources: https://www.developersdigest.tech/blog/llama-cpp-moe-offload-n-cpu-moe-vs-moe-cache-2026 ; llama.cpp v1.0.0 notes
-->
# Cartridge: dynamic MoE expert cache (vs static `--n-cpu-moe`)

**Hook:** `research.moe_expert_cache`  
**Kind:** Distilled notes.  
**In-repo source (tables, flags, hit rates):** [`context-library/sources/research/llamacpp-rag/developersdigest-moe-cache.md`](../../../../context-library/sources/research/llamacpp-rag/developersdigest-moe-cache.md)

Headline 2.2× is the **PR author’s RTX 5090** `-cmoe --moe-cache-mib 19000` vs `--fit` (67.8 vs 30.8 t/s, 89% hit). Cache is **≤32-token batches**, default `--moe-cache-mib 0`. 1.0 default **`--fit on`**; Profile A keeps **`--fit off`**. GLM 5.3 Flash 2-GPU report: gen halved at ~44% hit. Do not add `--moe-cache-mib` to dense 1.5B.

## Anchors

| Approach | During inference |
|----------|------------------|
| Static `--n-cpu-moe` | Expert placement is fixed (first N layers’ experts in RAM). |
| Dynamic expert cache | GPU residency **changes** as the router selects experts (LRU of host-resident experts; PR ~29887, merge reported 2026-10-07). |
| MoE-APEX | Load + prefetch + cache + **miss precision** together (research). |

- v1.0 continued expert-cache replacement policies and CPU compute on misses.
- Needs a **MoE** checkpoint and enough RAM for parked experts.

## Profile A

- **Skip** on 1.5B dense.
- Never put llama.cpp experts on **GPU 0**.
- Do not raise `--parallel` because of shared-prefix slot work in 1.0.

**UNLOCKS:** `research.n_cpu_moe`, `research.moe_apex`, `research.llamacpp_v1`
