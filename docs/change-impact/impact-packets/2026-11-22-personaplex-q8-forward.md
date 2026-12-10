# Impact packet — PersonaPlex q8 forward (PP11)

**Date:** 2026-11-22  
**Hook:** `change.impact`, `change.validation`

## Change

Working-copy Moshi: QLinear-safe gating and split `in_projs`/`out_projs` (keep NVIDIA pin-KV). Loader auto-detects q8, refuses q8+`--cpu-offload`, expands fat depformer attn keys before the split hook. Export refuses leftover NVIDIA fat attention keys. Follow-up cascade: deleted unused `multi_linear`; hook/`apply_weights_per_step` fail closed. CRIT-5-1: Patch 1 refuses random-init pad when `copy_missing_weights` is False. 100-loop: fat expand fail-closed + `in_proj.weight`; `_checkpoint_looks_q8` does not treat open errors as bf16; depformer gating uses `apply_weights_per_step`; server voice basename / `hf_repo` dist / peername. 200-loop: refuse `file://` `--out`/`--src`; disk peak + write recheck; `load_file(str(dev))`; q8 load topology assert. 20-loop (run-success): export preflight refuses meta/bias Linears; int8 count must match Linear count; leftover Linear after replace refused; QLinear `AssertionError` becomes `SystemExit`; `NO_TORCH_COMPILE` forced.

## Primary

- `code-improvements/personaplex-migrate/moshi/moshi/modules/gating.py`
- `code-improvements/personaplex-migrate/moshi/moshi/modules/transformer.py`
- `code-improvements/personaplex-migrate/moshi/moshi/models/loaders.py`
- `scripts/personaplex_q8_local.py`

## Secondary

- `tests/test_personaplex_q8_local.py`
- `tests/test_personaplex_q8_forward.py`
- `code-improvements/personaplex-migrate/moshi/moshi/server.py` (unchanged; uses auto-detect)

## Tests

- `tests/test_personaplex_q8_local.py`
- `tests/test_personaplex_q8_forward.py`

## Spec

PP11 / PP-T10a–c already require Moshi-RAG QLinear forward and `quantize=True` before q8 load. No new product behavior beyond that.
