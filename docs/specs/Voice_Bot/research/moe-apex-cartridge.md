<!--
meta:title: MoE-APEX distilled cartridge
meta:hook_id: research.moe_apex
meta:document_type: research
meta:trust_level: medium
meta:last_updated: 2026-11-16
meta:sources: https://dl.acm.org/doi/10.1145/3779212.3790187
-->
# Cartridge: MoE-APEX (research, llama.cpp-based)

**Hook:** `research.moe_apex`  
**Kind:** Distilled notes. Paper (Mar 2026). Not mainline operator flags.  
**In-repo source:** [`context-library/sources/research/llamacpp-rag/acm-moe-apex.md`](../../../../context-library/sources/research/llamacpp-rag/acm-moe-apex.md) (ACM HTML timed out 2026-11-16; do not treat numbers as measured here).

## Anchors

- Problem: fetching MoE experts that are not already on the accelerator.
- Combines: token-level dynamic expert load; layer-level adaptive prefetch; sequence-level cost-aware cache; **lower-precision** copies of less-critical **cache-miss** experts.
- Shift: not one GGUF quant for the whole model; **which expert representation is loaded** can change during inference.
- Authors report **1.34×–9.75×** decode vs the MoE-offload systems **they** compared, on **their** edge devices. That is not a promised speedup vs Profile A llama.cpp.

## Profile A

- **Skip.** Qwen2.5-1.5B has no expert router.
- Do not vendor APEX into Hive or require a research fork to close R41.
- Relevant only if the operator later chooses a **MoE** GGUF and leftover GPU that is **not GPU 0**.

**UNLOCKS:** `research.moe_expert_cache`, `research.n_cpu_moe`, `voice.llamacpp_rag`
