# Operator appendix: llama.cpp RAG LLM flags (R41)

**Normative spec:** `spec.md` R41, `plan.md` § Local RAG LLM, `tasks.md` LL-T001–LL-T008.  
This file is the CLI checklist, not a second product spec.

## Core (LL-T001) — required for Profile A

```
llama-server
  -m <Qwen2.5-1.5B-Instruct Q4 GGUF>
  --host 127.0.0.1 --port 8002
  --api-key dummy
  --alias Qwen/Qwen2.5-1.5B-Instruct
  -ngl 0
  --parallel 1
  --cache-ram 0
  --fit off
  --ctx-size 4096
  --threads <physical-minus-2>
  --threads-batch <physical>
```

Prefer llama.cpp **1.0+**. Confirm names with `llama-server -h` on the installed build (`--cache-ram` still required). Prompt cache stays default-on (`--cache-prompt`). Do not set `CUDA_VISIBLE_DEVICES`. Profile A 1.5B is dense: **no `--n-cpu-moe`**. Bind `127.0.0.1` only. Do not enable 1.0 unauthenticated tools or `/v1/audio/speech`.

Hive caps (LL-T002/003): server argv `--max-reference-tokens 96`; `LLMClient.__init__` wrapped to `temperature = 0`. No `max_tokens` wrapper. R40 `BLOCK_LABEL` and 3/8/4000 unchanged. No partial-STT prefetch.

## Extras (not R41 close-out)

| Task | When | Flags |
|---|---|---|
| LL-T004 | Always after serve | Record `--version` (1.0+); Moshi-shaped POST + `llama-bench -p 512 -n 96`; sweep threads; optional KV `q8_0` / `f8_e4m3` if listed; never `--n-cpu-moe`; never raise `--parallel` |
| LL-T005 | p95 ≥ 1.2 s | `--spec-type ngram-mod` with short `--spec-ngram-mod-n-match` / `n-min` / `n-max` (not 24/48/64) |
| LL-T006 | 3B still 1.2–1.4 s | `--spec-type draft-simple --spec-draft-n-max 4` (not removed `--draft-max`) |
| LL-T007 | Last | GPU 1 `-ngl` only |
| LL-T008 | After LL-T007; not close-out | Mix then `f8_e4m3` (not `turbo3`); per-tile codebook; fat/thin only if binary can split KV types; GPU 1 `-fa 1` batch 1; keep iff prefix `cache_n` and ITL/wall |

Research watch (not this close-out): OpenAlchemy TurboQuant (`-ctk turbo3`, CUDA+FlashAttention; CPU = correctness only); MoE-APEX and expert LRU (need a MoE GGUF, never GPU 0).

Engine extras after LL-T007 (spec R41, not close-out): mix then mainline `f8_e4m3` (not `turbo3`); per-tile codebook so Slot 0 still hits; fat suffix / thin prefix; GPU 1 `-fa 1` batch 1. Refuse a KV patch that breaks prefix identity. Detail: [`research/turboquant-llamacpp-vllm-proxy.md`](./research/turboquant-llamacpp-vllm-proxy.md).

## Isolation

GPU 0 = q8 Moshi. GPU 1 = encoder. llama.cpp = CPU unless LL-T007.
