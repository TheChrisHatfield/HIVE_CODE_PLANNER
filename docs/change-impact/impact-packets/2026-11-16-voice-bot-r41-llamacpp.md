# Impact packet: Voice_Bot R41 llama.cpp Profile A (2026-11-16)

**Feature:** Voice_Bot  
**Hooks:** `spec.flow`, `resource.constraints`, `change.impact`, `change.validation`  
**Spec:** R41 (new); R40 prefix/caps unchanged

## Change (docs / spec this turn)

Operator addendum: local Moshi-RAG **chat** LLM is CPU `llama-server` on `:8002`, not WSL vLLM on GPU 0. Hive wrapper will cap `max_tokens=96` and `temperature=0`. No code this turn.

| File | Change |
|---|---|
| `docs/specs/Voice_Bot/spec.md` | R41, R12 row, non-goals, SC-015, AC 23 |
| `docs/specs/Voice_Bot/plan.md` | § Local RAG LLM |
| `docs/specs/Voice_Bot/tasks.md` | Phase 8 LL-T001–LL-T007; active task LL-T001 |
| `docs/specs/Voice_Bot/operator-moshi-rag-env.md` | Profile A llama.cpp |
| `docs/specs/Voice_Bot/moshi-rag-env-production.example.json` | `LLM_MODEL_NAME` 1.5B |
| `docs/specs/Voice_Bot/plan-llamacpp-rag-llm.md` | Flag appendix |
| `docs/specs/Voice_Bot/acceptance-crosswalk.md` | AC 23 / SC-015 open |
| `docs/delta/20_micro/Voice_Bot.md` | In/out scope R41 |

## Downstream impact

- **Behavior (after LL-T002):** q8 child generation caps even without R40 sources. Operator must run llama.cpp (or another `/v1`) before preflight `llm True`.
- **Interface:** no new config keys. `LLM_MODEL_NAME` default for Profile A examples is 1.5B; live `.hive/voice-bot/config.json` is operator-owned (gitignored) — operator must match `--alias`.
- **G7:** unchanged (pod vLLM 3B).
- **Not this turn:** `start_moshi_rag_llm.ps1` still documents vLLM until LL-T001.

## Directly affected tests (when implementing)

- `tests/test_voice_retrieval_moshi.py` (LL-T002/LL-T003)
- Operator: `scripts/start_moshi_rag_llm.ps1` (LL-T001)

## Primary / secondary / tertiary

- Primary: Voice_Bot spec/plan/tasks, operator RAG env, q8 launcher + `voice_moshi_retrieval.py` (code later)
- Secondary: `rag_llm_reachable`, moshi-rag `LLMClient` (read-only)
- Tertiary: GGUF on operator disk
