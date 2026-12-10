# Impact packet — R40 docs source + Profile A Qwen on 8002

**Date:** 2026-11-24  
**Hook:** `change.validation`, `voice.llamacpp_rag`  
**Spec:** Voice_Bot R40/R41; PersonaPlex_migrate reuses `moshi_rag_env`

## Change

Operator config: `retrieval_sources` is one `docs` folder `.hive/voice-bot/retrieval-docs`. RAG LLM is the existing Profile A GGUF `qwen2.5-1.5b-instruct-q4_k_m.gguf` via `scripts/start_moshi_rag_llm.ps1` on `:8002`. Same `LLM_*` env for `moshi_q8` and `personaplex` children. No speech-child cutover.

## Primary

- `.hive/voice-bot/config.json`
- `.hive/voice-bot/retrieval-docs/hive-rag-kb.md`

## Secondary

- `scripts/start_moshi_rag_llm.ps1` (operator start, unchanged)

## Tests

- MCP `hive_voice_retrieval_check` → `hive_rag_kb` ok
- MCP `hive_voice_status` → `llm` true, `encoder` true
