<!--
meta:title: Concept graph — principles transferred across lanes
meta:hook_id: voice.llamacpp_rag
meta:document_type: research
meta:last_updated: 2026-11-17
meta:trust_level: medium
meta:diagrams: monochrome printable short labels
-->
# Concept graph: principles, not flag copies

**Hook:** `voice.llamacpp_rag`  
The sources are a **catalyst**. Do not port `--n-cpu-moe` or `turbo3` into Profile A. Extract the **principle**, then try it in a **different lane** (retrieval wrap, RAG history, snippet store, idle warmup, source mixing). Spec R41 / R40 3/8/4000 stay until an experiment is accepted.

## Graph (principles → foreign lane)

```mermaid
flowchart LR
  subgraph P["Principles"]
    mix["Mix before you clip"]
    hot["Keep the hot path fast"]
    miss["Cheap path on a miss"]
    scales["Separate timescales"]
    share["Share the prefix do not copy"]
    draft["Local stats as a draft"]
    grow["Compress what grows"]
  end
  subgraph L["Hive lanes not llama.cpp flags"]
    src["Source mix in 4000 chars"]
    lru["Query-ngram snippet LRU"]
    hist["Old Reference lines as codebook"]
    skip["Skip LLM on high ngram hit"]
    idle["Keep prefix warm while silent"]
    missp["Empty prompt on retrieval miss"]
  end
  mix --> src
  mix --> hist
  hot --> idle
  miss --> missp
  miss --> skip
  scales --> missp
  share --> lru
  draft --> skip
  draft --> lru
  grow --> hist
```

## Principles (what the sources actually invented)

| Node | Source spark | Principle in one line |
|------|----------------|------------------------|
| Mix before you clip | TurboQuant: rotate/FWHT then a dumb codebook | Outliers steal the budget; spread energy, then clip |
| Keep the hot path fast | `--n-cpu-moe`: attention+KV stay on GPU; idle experts peel | Always-on path stays on the fast device; idle work may be slow |
| Cheap path on a miss | APEX: lower precision only for **cache-miss** experts | A miss should get a cheaper representation, not the full load |
| Separate timescales | APEX: token / layer / sequence | Do not use one policy for fetch, for generate, and for the session |
| Share the prefix | v1.0 refcounted checkpoints; parent slot before child | Immutable prefix is a pointer, not a deep copy |
| Local stats as a draft | ngram-mod; expert LRU hit-rate | Guess from recent local counts; skip the expensive expert if the guess is hot |
| Compress what grows | KV cache, not weights | Weights are static; the thing that grows per turn is what to shrink |

## Emergent (not in any one paper)

Crossing **draft ngrams × expert LRU × miss precision** in the **Hive wrap**, not in `llama-server`:

1. **Snippet LRU keyed by query ngrams** (lane: `voice_moshi_retrieval`, not `--moe-cache-mib`). If the last user line shares a high-order ngram with a recent query, reuse the snippet block. That is “hot experts stay resident” applied to **docs**, not MoE tensors. Hit-rate idea from the 75% cache thread: if hits stay rare, **disable** the LRU (same as a too-small `--moe-cache-mib`).

2. **Mix sources before the 4000-char clip** — **already shipped** in `collect_lines` (3 per source, 8 total, 4000 chars). Not a new wrap. Do not retell this as an open experiment.

3. **History is the real KV** (lane: `RAGManager._history` / `process_reference_text`, not `-ctk`). Past `Reference:` lines grow every turn and sit in the uncached tail. Lossy codebook: keep the last 1–2 full lines; older ones collapse to a short tag. That is TurboQuant’s “compress the growing state” on **Moshi reference history**, not attention matrices.

4. **Miss-path prompt** (lane: wrap, not APEX GPU). Retrieval timeout or empty match: call the LLM with **template + user only** (cheap prefill), not timeout-line plus a long empty-ish block. Miss gets **lower context precision**. Do not add a timeout novel into the hot prompt.

5. **Skip generate on a hot ngram** (lane: wrap, not speculative CLI). If snippet LRU hits **and** the last Moshi reference for that key is fresh, return that one-liner and **do not call** `:8002`. Local stats draft a full reference. Measure false reuse (wrong snippet) before enabling. This is ngram speculation of the **answer**, not of tokens inside llama.cpp.

6. **Idle = keep the prefix, not the query** (lane: operator / q8, not partial STT). Forbidden: prefetch retrieval from partial speech. Allowed: while the user is silent, a tiny `context=""` generate to keep Slot 0 / scheduler graphs resident (`--sleep-idle-seconds` inverse). Prefetch **compute**, not **intent**.

## Feedback loop (how to mine next)

```text
source principle → name the Hive object that plays that role
  → experiment in THAT object
  → measure hit rate / wall / wrong reuse
  → keep or disable (like a too-small expert cache)
```

Do not score an experiment by whether llama.cpp already has a flag for it.

**Engine lane (llama.cpp as vLLM proxy):** mix-then-`f8_e4m3`, per-block codebook, fat suffix / thin prefix, batch-1 FA — [`turboquant-llamacpp-vllm-proxy.md`](./turboquant-llamacpp-vllm-proxy.md). Not Hive wrap; not OpenAlchemy install.

## Not this graph

Copying `turbo3`, `--cpu-moe`, `--moe-cache-mib`, `/v1/audio/speech`, JSON schema, or raising `--parallel`. Those are 1:1 ports. GPU 0, R40 labels, 3/8/4000 totals, no partial-STT prefetch: unchanged.
