# Impact packet: Voice_Bot R40/R41 spec-to-code review (2026-11-17)

**Feature:** Voice_Bot  
**Hooks:** `change.impact`, `change.validation`, `resource.constraints`  
**Spec:** R40 wrap; R41 isolation / generation caps

## Change

| File | Change |
|---|---|
| `src/hive_planner/voice_moshi_retrieval.py` | Query printable-strip matches upstream; second `install` refused |
| `scripts/start_moshi_rag_llm.ps1` | Clear inherited `CUDA_VISIBLE_DEVICES` for llama.cpp child only |
| `tests/test_voice_retrieval_moshi.py` | Printable query, timeout prepend, second install |
| `docs/specs/Voice_Bot/spec.md` | Isolation: start script clears inherited CUDA env |

## Tests

`tests/test_voice_retrieval_moshi.py`, `tests/test_voice_moshi_generation.py` (and existing retrieval coding tests).

## Downstream

No API change. Operator llama.cpp spawn no longer inherits a GPU 0 pin from the parent shell.

Fifth pass (2026-11-17): `start_moshi_rag_llm.ps1` probes `/v1/models` before `Get-NetTCPConnection` so a silent nettcp miss cannot spawn a second process and then treat the first listener as “Started”. A blank `moshi_rag_llm_remote.txt` no longer skips Profile A. `--threads` / `--threads-batch` of 0 clamp to 1. PID file is written only if the child is still alive after HTTP ready.

Sixth pass (2026-11-17): LL-T004(c) thread sweep on 36 physical cores. Uncached mixed-tail POST (new retrieval block) ~3.1 s at 32/32 vs ~4.0 s at 8/8. Identical-prompt warm ~0.56 s at 8/8 is cache hit, not Moshi. Default `--threads` / `--threads-batch` capped at 32. Operator User env set to 32/32. `scripts/ll_t004_thread_sweep.py` scores cold `prompt_ms`. `llama-bench` / p95 still open; LL-T004 not closed. `rag_timeout` 1.5 s unchanged.

Seventh pass (2026-11-17): LL-T007 GPU 1 CUDA `llama-server` (b12359 cuda-12.4). `LLAMA_NGL>0` sets `CUDA_VISIBLE_DEVICES=1` never 0. Mixed-tail median 169.5 ms vs CPU ~2.07 s. Encoder survived. G7 not rewritten.

Eighth pass (2026-11-17): 503 Loading model is not ready (start script wait; `rag_llm_reachable` false). 401 still counts. Do not spawn a second llama.cpp during CUDA load even if Get-NetTCPConnection misses.

Ninth pass (2026-11-17): if `:8011` was up before GPU llama.cpp start and is down after, the start script kills the new llama.cpp and fails (LL-T007 encoder OOM abort). PID file is not written.

Cascade 2026-11-17: start script logs under repo `.hive/voice-bot` (not a hardcoded D: path); spawn that exits immediately is reported as failure, not “Started”.

Second cascade: `collect_lines` skips an oversize snippet instead of dropping later hits; start script alias falls back to `config.json` `moshi_rag_env.LLM_MODEL_NAME`; port 8002 in use only counts as already-up if `/v1/models` answers HTTP.

PersonaPlex infra tweak: operator LLM (`:8002`) and encoder (`:8011`) start scripts wait for HTTP (any status) before printing Started; port-in-use without HTTP is a failure. q8 already waits on `0x00`. Not a 7B merge.

Fourth pass (2026-11-17 morning): `src/hive_planner/voice_acp.py` `terminate()` records `provider_terminated` before the kill, so the reader's EOF cannot win the first-reason race (was failing about 2 runs in 5 on `test_terminate_kills_child_and_fails_pending`; 8/8 green after). `scripts/start_moshi_reference_encoder.ps1` clears stale redirect files, uses `$encArgs` (not `$args`), and fails on immediate exit. Every `tests/test_voice*.py` file run on its own: all green. Running the whole voice selection as one pytest process hung (not reproduced per file); not yet investigated.

Third cascade: oversize skip is exercised via a monkeypatched `retrieve` (docs lines are capped at 500 chars, so they never trip 4000). Blank snippets are skipped and do not count toward 8. `scripts/start_moshi_rag_llm.ps1` deletes existing stdout/stderr redirect files before `Start-Process` (PowerShell 5.1 refuses redirect to a file that already exists).
