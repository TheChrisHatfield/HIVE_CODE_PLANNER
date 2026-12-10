# Impact: Windows Moshi CUDA graphs for realtime audio

**Date:** 2026-11-18
**Hook:** `change.impact`, `change.validation`
**Spec:** `docs/specs/Voice_Bot/spec.md` (Windows realtime graphs)

## Why

Live Tesla T10 q8 Moshi `batched step` times were 476–692 ms (need ~80 ms). `NO_CUDA_GRAPH=1` forced the eager path. `NO_TORCH_COMPILE=1` stays (Windows Triton).

## Primary

- `.hive/voice-bot/config.json` `moshi_rag_env.NO_CUDA_GRAPH` → `"0"` (gitignored operator config)
- `docs/specs/Voice_Bot/moshi-rag-env-production.example.json`
- `docs/specs/Voice_Bot/operator-moshi-rag-env.md`
- `scripts/moshi_q8_server.py` (comment)

## Secondary

- Live q8 child must restart to pick up env. Do not edit `moshi-rag-src`.

## Tests

- `tests/test_voice_moshi_server.py::test_moshi_child_env_passes_cuda_graph_zero_for_realtime`

## Out of scope

G7 rewrite, T042, llama.cpp autostart, GPU 0 for llama.
