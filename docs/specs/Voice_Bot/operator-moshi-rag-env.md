# Operator: Moshi-RAG encoder + LLM (`moshi_rag_env`)

Hive autostarts **local q8 Moshi** on `ws://127.0.0.1:8998/api/chat` and the **loopback reference encoder** on `:8011` (GPU 1) when `encoder_autostart` is true. It does **not** start the RAG LLM. The LLM must already answer HTTP before the q8 child spawns. The Windows logon task is optional backup, not the control path.

## Required config keys

In `.hive/voice-bot/config.json`, set `moshi_rag_env` (see `moshi-rag-env-production.example.json` in this folder):

| Key | Role |
|-----|------|
| `REFERENCE_ENCODER_URL` | HTTP base for `moshi.server_conditioner` (G7 uses port **8011**, not 8001) |
| `LLM_BASE_URL` | OpenAI-compatible API root (G7 uses **http://127.0.0.1:8002/v1**) |
| `LLM_API_KEY` | API key the LLM server expects (G7 used `dummy` for local vLLM) |
| `LLM_MODEL_NAME` | Model id for chat completions; must equal `llama-server --alias`. Local Profile A default: `Qwen/Qwen2.5-1.5B-Instruct`. G7 pod used `Qwen/Qwen2.5-3B-Instruct` |
| `PYTHONPATH` | `moshi-q8-spike\stubs` + `moshi-rag-src\moshi` on Windows |
| `NO_TORCH_COMPILE` | `1` on Windows (Triton/Inductor missing) |
| `NO_CUDA_GRAPH` | `0` on Windows for realtime (~80 ms frames). `1` is the eager fallback if graph capture fails |

Preflight refuses with `moshi_rag_encoder_unreachable` / `moshi_rag_llm_unreachable` when either URL does not answer.

## Profile A — loopback (this PC)

1. **Reference encoder** (GPU 1): Hive starts `moshi.server_conditioner` from the listen/prestart gate when `REFERENCE_ENCODER_URL` is loopback and `encoder_config` / `encoder_weights` are set. Manual script (debug only):

   ```powershell
   powershell -ExecutionPolicy Bypass -File D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER\scripts\start_moshi_reference_encoder.ps1
   ```

   Scheduled task name: `HIVE_Moshi_Reference_Encoder` (logon) — not required once Hive owns the child.

2. **LLM (R41 Profile A)** — start **before** the q8 Moshi child (preflight needs `llm True`). Native Windows **llama.cpp** `llama-server` on **8002**, CPU `-ngl 0`. Hive does not start this process. Script: `scripts/start_moshi_rag_llm.ps1` (LL-T001). `scripts/start_moshi_rag_llm.ps1` does **not** warmup. The wired first prefix fill is the q8 child’s upstream `LLMClient.warmup` (`max_new_tokens=5`) after preflight. An extra operator POST after listen is optional. Flag surface and extras: [`plan-llamacpp-rag-llm.md`](plan-llamacpp-rag-llm.md). Dense 1.5B: no `--n-cpu-moe`. Do **not** put the LLM on GPU 0 with q8 Moshi. Do **not** install a TurboQuant fork on this CPU recipe. LL-T008 engine transfer (mix then `f8_e4m3`, GPU 1 FA) is after LL-T007, not close-out. G7/RunPod vLLM remains Profile B only.

   Thread default is physical cores minus 2, **capped at 32**. CPU 1.5B mixed-tail was ~2.1 s (above `rag_timeout`). **LL-T007 (this host, 2026-11-17):** CUDA `llama-server` b12359, `LLAMA_NGL=99`, `CUDA_VISIBLE_DEVICES=1` (Tesla T10, encoder card). Mixed-tail n=8 wall **~0.17 s**. Encoder stayed up; GPU 0 had no llama.cpp. First CUDA graph can take ~90 s then later turns are fast. Do not pin device 0. Abort if the encoder OOMs.

3. Confirm before mic:

   ```powershell
   py -3.11 -c "from hive_planner.voice_moshi_server import reference_encoder_reachable, rag_llm_reachable; import json; cfg=json.load(open('.hive/voice-bot/config.json')); e=cfg['moshi_rag_env']; print('encoder', reference_encoder_reachable(e)); print('llm', rag_llm_reachable(e))"
   ```

## Profile B — RunPod encoder + LLM, local q8 Moshi

Keep `moshi_url` at loopback `8998`. Point RAG env at Runpod HTTP proxies (verify `get-pod` + ports with `ss -ltnp`):

```json
"REFERENCE_ENCODER_URL": "https://<POD_ID>-8011.proxy.runpod.net",
"LLM_BASE_URL": "https://<POD_ID>-8002.proxy.runpod.net/v1",
"LLM_API_KEY": "dummy",
"LLM_MODEL_NAME": "Qwen/Qwen2.5-3B-Instruct"
```

Launch recipes: `docs/specs/Voice_Bot/cursor-g7-runpod-handoff.md`.

## Do not use

- `llm_stub.py` on **8009** for production — it is not a model; it only satisfies HTTP checks.
- `REFERENCE_ENCODER_URL` pointing at the stub — retrieval will not encode real text.