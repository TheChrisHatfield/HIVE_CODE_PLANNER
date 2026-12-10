# Impact packet — PersonaPlex live-loop token labeling (Rule B)

**Date:** 2026-11-24  
**Hook:** `change.impact`, `change.validation`  
**Spec:** `docs/specs/PersonaPlex_migrate/spec.md` PP6 / PP8 / PP-T6

## Change

`opus_loop` no longer passes `speaker="model"` into `TurnManager.feed_token`. Speaker comes from duplex piece prefixes (`user:` / `moshi:`). `scripts/personaplex_server.py` wraps `feed_token` so a forced model label cannot relabel unprefixed continuation tokens. Kyutai chain unchanged: RAGManager → LLMReferenceGenerator → encoder → streaming sum.

## Primary

- `code-improvements/personaplex-migrate/moshi/moshi/server.py`
- `scripts/personaplex_server.py`
- `src/hive_planner/voice_moshi_generation.py`

## Secondary

- `tests/test_personaplex_migrate.py`
- `code-improvements/personaplex-migrate/moshi/moshi/inference_utils/turn_manager.py` (API unchanged)

## Tests

- `py -3.11 -m pytest tests/test_personaplex_migrate.py::test_pp_t6_live_loop_labels_user_tokens_and_fires_rule_b tests/test_personaplex_migrate.py::test_pp_t6_rule_b_taskgroup_wait_steps_zero -q`
