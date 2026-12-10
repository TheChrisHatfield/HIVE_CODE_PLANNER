# PersonaPlex q8 RunPod checklist (PP-T10b)

One-pass export. Do not restart the pod to fetch missing files. Do not `hf_hub_download`. Listing this file does not start CodeSpec.

## Checkpoint (already done)

1. Copy tree → `code-improvements/personaplex-migrate` (PP-T2). NVIDIA snapshot untouched.
2. Write local q8 script → `scripts/personaplex_q8_local.py`.
3. Measure weights → HF listing **16.7 GB** `model.safetensors`; **on disk** at `models/personaplex/model.safetensors` (copied from Downloads; 16742874000 bytes).
4. Report **before** creating a pod or running export.

## (1) Script review

| Piece | Status |
|---|---|
| `personaplex_q8_local.py` | Local `--weights` only (suffix **exactly** `.safetensors`; size **14–20 GB**; refuse `.q8.` names); int8 dtype match **not** uint8; `--device` `cuda`/`cuda:N` with `set_device`; purge imported `moshi`; SCB float; ≥32 int8/SCB pairs; tmp **1–14 GB** before replace; Windows `fsync` does not close an unopened fd; UTF-8 BOM config ok; disk free 12 GB plus existing q8; replace Linear **once**. |
| Working-copy `utils/quantize.py` | G7 `weight_scb.float()`; **serve init** replace twice (`child.float()` on existing QLinear). **Export** replace once. |
| `LMModel` / `StreamingTransformer` `quantize=` | Ported; no QLinear on meta. |
| `get_moshi_lm` | Export: `copy_missing=True`, then replace. q8 load: `quantize=True` → `copy_missing=False`; skip int8/SCB dtype recast. |
| Tests | `tests/test_personaplex_q8_local.py`. |
| Do not upload | `moshi_rag_q8_local.py`, moshika-rag `model.safetensors` / `model.q8.safetensors`, NVIDIA snapshot. |

## (2) Upload set (self-contained export)

Upload **all** of these in the first copy:

| Item | Why |
|---|---|
| `code-improvements/personaplex-migrate/moshi/` | Working-copy `moshi` package (`--src`) |
| `scripts/personaplex_q8_local.py` | Export entry |
| `scripts/personaplex_q8_requirements.txt` | `bitsandbytes` (not in NVIDIA requirements) |
| **Local** `model.safetensors` (~16.7 GB) | PersonaPlex 7B bf16. Path: `models/personaplex/model.safetensors`. |

Optional on the **same** pod if you also want a first `LMGen.step` without a second upload: Mimi **385 MB**, tokenizer **553 kB**. Not required for PP-T10b export.

Do **not** upload Moshi-RAG 14.35 GB or `POD_BACKUPS\irfh4yaasw-q8`.

## (3) Pod size

| Resource | Need |
|---|---|
| GPU | **48 GB** (16.7 GB bf16 + bnb workspace). 24 GB is too tight. |
| Disk | **~100 GB** volume (16.7 in + ~8–10 GB q8 out + image/workspace). Script refuses `--out` with **<12 GB** free. Container **50 GB+**. |
| Catalog (last live read) | Secure **A40** **$0.59/hr**, stock HIGH **EU-SE-1**. Account pods were empty. |
| This Windows box (2026-11-23) | Tesla T10 **17.18 GB** ×2; CUDA yes; `bitsandbytes` 0.50.2. **Too small** to load 16.7 GB bf16. Do not run export here. |

## (4) Local q8 script + measurements

- Script: `py -3.11 scripts/personaplex_q8_local.py --weights models/personaplex/model.safetensors --out <dedicated-q8-dir> --src code-improvements/personaplex-migrate/moshi`
- HF file list: LM 16.7 GB, Mimi 385 MB, tokenizer 553 kB, voices 6.1 MB.
- Local file: `models/personaplex/model.safetensors` (16.7 GB). Mimi + tokenizer + NVIDIA `config.json` sit in the same folder — **do not** `--out` there.

## (5) Do not start until

- Operator says **go** to create the A40 (hourly price quoted above). Weights path is known: `models/personaplex/model.safetensors`.
- Then: pip install requirements → run export once with `--out` **not** `models/personaplex` (writes `model.q8.safetensors.tmp` then replaces) → pull `model.q8.safetensors` down. No HF on the pod. `--weights` must be the 16.7 GB LM, not Mimi.

## Missing for a self-contained upload

1. Operator **go** to create the pod (not created). Network volume not created.
2. PP-T10c–e (serve dtype fp16, graphs, quality) after the q8 file exists.

## (6) Watchdog (download → verify → terminate)

**Existing (generic):** `scripts/pod_download_watchdog.py` — `mark` on pod, `check` over SSH (no terminate).

**PersonaPlex q8 (added):**

| Script | Where | Role |
|---|---|---|
| `scripts/personaplex_q8_pod_finish.py` | Pod, after export | `manifest.json` + `.download_complete.json` |
| `scripts/personaplex_q8_fetch_verify.ps1` | Operator | scp download + local sha256 verify |
| `scripts/personaplex_q8_watchdog.ps1` | Operator | Poll `check` → fetch/verify → `runpodctl remove pod` |

Pod after successful export (`--out` e.g. `/workspace/q8-out`):

```text
py -3.11 scripts/personaplex_q8_pod_finish.py --root /workspace/q8-out --pod-id <PodId>
```

Operator (before starting export, in a second terminal):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\personaplex_q8_watchdog.ps1 `
  -PodId <PodId> `
  -SshTarget "<PodId>-<hash>@ssh.runpod.io" `
  -RemoteRoot "/workspace/q8-out" `
  -LocalDir "models\personaplex\q8-export-<tag>"
```

Dry run: add `-NoTerminate`. One-shot fetch: `personaplex_q8_fetch_verify.ps1` with the same SSH args.

Also see Voice_Bot R49 pattern: `scripts/r49-watchdog.ps1` + `r49-fetch-verify.ps1` (HTTP proxy, not q8).
