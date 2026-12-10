# Impact: encoder spawn ignores Moshi CUDA pin

**Date:** 2026-11-18  
**Hook:** `voice.experience`, `change.validation`  
**Spec:** Voice_Bot D1 encoder GPU ≥ 1; Moshi `gpu_index` is GPU 0 by default

## Live

During Moshi playback GPU 1 sat ~93%. `nvidia-smi` maps llama-server to GPU 1; encoder is also `--cuda-device 1`. Moshi q8 is `--device cuda:0` with `gpu_index` null (physical GPU 0). Audio spurts match Moshi batched steps ~500 ms while RAG waits on GPU 1 (encoder + operator LLM). Hive does not start llama.cpp.

## Primary

- `src/hive_planner/voice_moshi_server.py` — `encoder_child_env` strips `CUDA_VISIBLE_DEVICES` so a Moshi pin cannot hide GPU 1 from the encoder

## Tests

- `tests/test_voice_gpu.py`
