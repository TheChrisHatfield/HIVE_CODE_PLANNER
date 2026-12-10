<!--
meta:title: TurboQuant principles → llama.cpp as vLLM proxy
meta:hook_id: research.turboquant
meta:document_type: research
meta:last_updated: 2026-11-17
meta:trust_level: medium
meta:diagrams: monochrome printable short labels
meta:sources: OpenAlchemy TurboQuant post; llama.cpp v1.0 FP8 KV; vLLM prefix caching; vLLM quantized KV; vLLM 2026-04-22 FP8 KV blog
-->
# TurboQuant → llama.cpp (vLLM proxy)

**Hook:** `research.turboquant` · **Also:** `research.llamacpp_v1`, `voice.llamacpp_rag`  
Profile A is llama.cpp standing in for Profile B’s vLLM `/v1`. The job is **not** to vendor `openalchemy/llama.cpp` or to raise `--parallel`. It is to take **what vLLM spends silicon on**, and **what TurboQuant invented**, and ask what to **change inside llama.cpp** so the proxy is closer on the **same axes**.

R41 CPU `-ngl 0`, GPU 0 Moshi, R40 3/8/4000, G7 row: unchanged. These are engine experiments (operator binary / GPU 1 extra / mainline-shaped patches), not Hive wrap.

## What each stack actually invented

| Stack | Mechanism | Axis it wins |
|-------|-----------|----------------|
| vLLM | PagedAttention: KV in **blocks**; prefix cache is **hash of (prefix tokens + this block)**; reuse complete blocks only | Prefill of a **shared prefix**; capacity under **many** sequences |
| vLLM FP8 KV | Store KV as **e4m3**; default **uncalibrated scale = 1.0**; optional random-batch or llm-compressor **per-head** scales; attention can run in FP8 | **Decode ITL** when memory-bound; less KV RAM. Prefill can **regress** at `head_dim=256`. Short context: stay BF16 |
| llama.cpp 1.0 | Slot + **parent-before-child** prefix; **refcounted** checkpoints; `-ctk f8_e4m3` with **optional static per-tensor scales**; FA + few-row CUDA MMQ on GPU | Single-slot `/v1`; prefix = **same bytes in Slot 0**, not a block hash |
| TurboQuant (fork) | **FWHT mix** then Lloyd–Max **codebook** on KV; **no calibration set**; undo on read; CUDA + **`-fa 1`**; CPU = correctness | Outlier-heavy KV **bytes and bandwidth** without a dataset. Their 1.24×/1.47× is vs **FP16 KV** at **32K**, not vs vLLM FP8 |

vLLM’s FP8 and llama.cpp’s `f8_e4m3` are cousins (OCP e4m3, often one scale). TurboQuant’s **new** move is the **rotation before the codebook**, because a single scale dies on outliers. That is the piece neither default vLLM FP8 nor mainline llama.cpp FP8 applies.

## Concept graph (engine lane)

```mermaid
flowchart LR
  subgraph V["vLLM efficiency"]
    page["Page KV into hashable blocks"]
    pfx["Reuse complete prefix blocks"]
    fp8["e4m3 KV for decode traffic"]
    calib["Calibrate scales when outliers win"]
  end
  subgraph T["TurboQuant principles"]
    mix["Mix then clip"]
    obl["No dataset"]
    grow["Compress what grows"]
    fa["Dequant in the FA tile"]
  end
  subgraph L["llama.cpp proxy mods"]
    rot["FWHT then f8_e4m3"]
    blk["Quant per shareable block"]
    split["Full-prec suffix codebook prefix"]
    b1["Batch-1 FA decode not parallel"]
  end
  page --> blk
  pfx --> blk
  fp8 --> rot
  calib --> obl
  mix --> rot
  mix --> split
  obl --> rot
  grow --> split
  fa --> b1
```

## Emergent modifications (not 1:1 flags)

### 1. Mix, then use the FP8 vLLM already standardized

vLLM’s documented escape hatch when uncalibrated FP8 drifts is **calibration** (dataset or per-head). Hive may swap GGUFs; there is no Moshi-RAG calib set. TurboQuant’s answer to the same outlier problem is **oblivious mix**, not a dataset.

**llama.cpp change to try:** before storing mainline `f8_e4m3`, Walsh-Hadamard on **head_dim** (must be a multiple of 128, which Qwen2.5 is). Then the existing e4m3 path. Compare quality and ITL to raw `f8_e4m3` on a **retrieval-sized tail**, not a 32K demo.

This is Quant **applied to llama.cpp**, not `-ctk turbo3`. It is also how the proxy tracks vLLM FP8 **without** llm-compressor.

### 2. Quantize the unit of prefix reuse

vLLM only reuses **complete** hashed blocks (default 16 tokens). llama.cpp reuses **Slot 0 / parent** bytes. A **sequence-global** codebook (or a scale fitted on the whole prompt) makes two turns with the same system+template **not equal**, so the proxy loses the one vLLM feature that actually matches Moshi (stable prefix).

**llama.cpp change to try:** codebook / scale / FWHT tile **per block or per 128-value tile**, never one codebook for the whole context. Prefix identity stays. That is PagedAttention’s block invariant transferred onto llama.cpp slots.

### 3. Codebook the cold prefix; keep the hot suffix fat

vLLM’s 2026-04 FP8 writeup: decode-heavy + memory-bound → FP8; short context → BF16; `head_dim=256` prefill can slow down. Moshi is **one** 96-token line plus a **new retrieval tail** every turn. Compressing the **entire** 4096 KV with TurboQuant attacks the wrong timescale.

**llama.cpp change to try:** store **cached prefix** (system + `llm.prompt`) in mixed+quant form; keep the **last decode window** (and optionally the new retrieval tokens until they age) in `q8_0` / FP16. Hot path stays wide; growth is compressed. Stack of TurboQuant “compress what grows” and vLLM “FP8 is a decode-bandwidth tool.”

### 4. Proxy vLLM’s decode bandwidth, not its scheduler

vLLM wins throughput with **continuous batching**. Spec already forbids raising `--parallel` to mimic that. TurboQuant’s generation lift is **one sequence’s KV read**. OpenAlchemy’s own roadmap is **fuse dequant into the FA tile**.

**llama.cpp change to try (GPU 1 extra only):** `-fa 1` + fused dequant + 1.0 few-row MMQ at **batch 1**. Do not import vLLM’s many-seq scheduler. GPU 0 stays Moshi.

### 5. Where the CPU proxy already is vLLM

On `-ngl 0`, TurboQuant’s CUDA path does not exist. The vLLM feature Profile A already proxies is **prefix caching**: retrieval stays **out of** `llm.prompt`; Slot 0 fill is q8 `LLMClient.warmup`, not `start_moshi_rag_llm.ps1`. That is hash-prefix reuse without pages. Mixing+clip on CPU KV is a **correctness port**, not an efficiency port (their post). Do not spend LL-T004 on it.

## Feedback loop

```text
vLLM axis (prefix reuse | decode KV traffic | capacity)
  → TurboQuant principle (mix, oblivious, grow, FA tile)
  → llama.cpp object (slot prefix, f8_e4m3, FA kernel, not --parallel)
  → measure Moshi-shaped POST (4000-char tail, 96 tokens)
  → keep only if prefix still hits and ITL drops
```

A patch that shrinks KV but **misses** Slot 0 / parent prefix is a regression vs vLLM, even if bytes look like turbo3.

## Not this file

Install OpenAlchemy to close R41. `-ctk turbo3` on CPU. `--kv-cache-dtype fp8` as a copied flag. Raising `--parallel`. G7 rewrite. GPU 0.
