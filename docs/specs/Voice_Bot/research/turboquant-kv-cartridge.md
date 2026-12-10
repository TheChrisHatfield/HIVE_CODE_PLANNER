<!--
meta:title: TurboQuant KV cache distilled cartridge
meta:hook_id: research.turboquant
meta:document_type: research
meta:trust_level: medium
meta:last_updated: 2026-11-16
meta:sources: https://openalchemy.io/en/blog/turboquant-llama-cpp-kv-cache ; https://github.com/ggml-org/llama.cpp/discussions/20969
-->
# Cartridge: TurboQuant KV cache (OpenAlchemy fork)

**Hook:** `research.turboquant`  
**Kind:** Distilled notes. Fork, not assumed llama.cpp mainline.  
**In-repo source:** [`context-library/sources/research/llamacpp-rag/openalchemy-turboquant-kv.md`](../../../../context-library/sources/research/llamacpp-rag/openalchemy-turboquant-kv.md)

## Anchors

- Compresses the **KV cache** (prompt + generated tokens), not GGUF weights. Data-oblivious: no calibration set.
- Idea: rotate (cheap FWHT, not a dense Haar multiply) then Lloyd–Max codebook. Undo on read.
- Fork: `github.com/openalchemy/llama.cpp`. Types `turbo3` / `turbo2` on **`-ctk` / `-ctv`**. Needs **`-fa 1`** (Flash Attention). **Kernels are CUDA today** (`-ngl 99`). CPU path exists for **correctness, not speed**.
- Bytes/value (head_dim 128, incl. block FP16 norm, from their post): FP16 2.00, `q8_0` 1.06, `q4_0` 0.56, `turbo3` 0.39, `turbo2` 0.27.
- Their 14B / 32K / RTX 5080 run: ~4.3 GiB less VRAM vs **FP16 KV**, 1.24× prompt / 1.47× gen vs that FP16 baseline — **not vs `q8_0`**, not this PC.
- `turbo2` is experimental quality. Head dim must be a multiple of 128.
- Other forks have reported **slower** decode when compression enables a longer window. Treat as experimental.

## Profile A

- **Do not install** `openalchemy/llama.cpp` or OpenAlchemy Engine to close R41.
- `-ngl 0` cannot use the CUDA fast path. GPU 0 is Moshi.
- `--ctx-size 4096` plus 96 new tokens is not a 32K VRAM problem; **wall time** is.
- Mainline extras stay `q8_0` / `f8_e4m3` if `-h` lists them.
- Revisit only if: mainline (not fork) ships it, llama.cpp is on **GPU 1** with Flash Attention, context grows far past 4096, and LL-T004 shows **memory** not latency.

**vLLM-proxy transfer:** [`turboquant-llamacpp-vllm-proxy.md`](./turboquant-llamacpp-vllm-proxy.md) — mix-then-`f8_e4m3`, per-block codebook, fat suffix / thin prefix; not the OpenAlchemy binary.

**UNLOCKS:** `research.llamacpp_v1`, `voice.llamacpp_rag`
