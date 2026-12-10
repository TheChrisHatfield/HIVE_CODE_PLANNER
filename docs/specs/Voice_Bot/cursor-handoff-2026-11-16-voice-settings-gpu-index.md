# Cursor handoff — Voice_Bot Settings Moshi GPU (`gpu_index`, 2026-11-16)

**Purpose:** Continue **Voice_Bot** after **Settings Moshi GPU** (`gpu_index`) wiring audit and one bug fix.

**Active lane:** Voice_Bot (`AGENTS.md`). Hook: `spec.flow`, `change.validation`.

## Status

- **Branch:** `lavd-resize-scheduler` (verify with `git status` / `git log -1`)
- **This slice:** wiring audit **completed** in audit chat; code changes **may be uncommitted** — isolate GPU files if committing
- **Spec:** `docs/specs/Voice_Bot/spec.md` — **R37 bullet added** for `gpu_index` (save, pin, refuse during call, stop server + drop hold)

### What is wired (unchanged from slice + audit)

| Path | Role |
|------|------|
| `src/hive_planner/voice_gpu.py` | `list_gpus()`, `apply_gpu_env` → `CUDA_VISIBLE_DEVICES` + `CUDA_DEVICE_ORDER=PCI_BUS_ID` |
| `src/hive_planner/voice_bot.py` | `VoiceBotConfig.gpu_index` (null or int ≥ 0) → `config.json` |
| `src/hive_planner/voice_moshi_server.py` | `moshi_child_env` → `apply_gpu_env` |
| `src/hive_planner/voice_moshi.py` | `_listen_gate` → q8 or bare child env; **`drop_held_session()`** (audit fix) |
| `src/hive_planner/launcher/voice_panel_controller.py` | `set_gpu_index` → save, `drop_held_session`, `SERVER.stop` when idle |
| `src/hive_planner/launcher/app.py` | Settings combobox; `GPU_DEFAULT_LABEL` → null; refresh on Settings tab |
| `tests/test_voice_gpu.py` | **25+ tests** including q8+pin, stop on save, held-handshake drop |

**Runtime model:** Child gets `CUDA_VISIBLE_DEVICES=<index>`; inside child visible card is `cuda:0` (`Q8_DEVICE` unchanged).

### Audit chat — done

| Item | Outcome |
|------|---------|
| Integration wiring audit (`integration-wiring-audit.mdc`) | Pass with one fix + one **deferred** |
| **Fixed:** held handshake after GPU change | `drop_held_session()` before `SERVER.stop` in `set_gpu_index` |
| **Fixed:** no q8 + `gpu_index` ensure test | `test_q8_autostart_child_env_carries_the_gpu_pin_and_rag_env` |
| **Spec** | R37 `gpu_index` bullet (no AGENTS.md) |

**Validation (audit chat):**

```text
py -3.11 -m pytest tests/test_voice_gpu.py tests/test_voice_moshi_server.py tests/test_voice_panel_controller.py -q
→ 120 passed

py -3.11 -m pytest tests -q -k "moshi or voice_gpu or voice_panel"
→ 281 passed, 1 skipped
```

**Not proven:** multi-GPU live load (operator picks GPU 1, nvidia-smi shows Moshi on that card). Launcher Tcl UI not exercised in CI.

### Open — pick with operator decision

| Id | Sev | Issue | Options |
|----|-----|--------|---------|
| **GPU-X1** | **H** | **Bridge process owns a separate `SERVER`.** Spoken submit / `moshi_listen_gate` in the bridge may start Moshi; launcher `set_gpu_index` does not stop that child. Next panel call probe can pass on old card. | (a) HTTP stop route on bridge when GPU saved; (b) bridge gate compares pinned env to `gpu_index` and restarts child |
| GPU-X2 | L | Invalid `config.json` — GPU dropdown shows "default" while true saved index unknown (config error line shown) | Cosmetic; optional UX |
| GPU-X3 | L | `test_voice_bot_settings_card.py` — no GPU combobox assertion (mic pattern exists) | Optional test |
| GPU-X4 | L | Non-NVIDIA: only default in dropdown (`nvidia-smi` fail-soft) | By design unless AMD path requested |
| GPU-X5 | L | Operator-started q8 ignores Settings | Documented in handoff; not Hive spawn |

### Prior Voice_Bot context (elsewhere)

R40 Moshi retrieval, G7 live q8, ML-T5 — see `cursor-handoff-2026-11-16-session16c-r40-post-coding-inject.md`. GPU slice does not close those.

---

## === PASTE INTO NEXT CURSOR CHAT ===

```text
CONTINUE Voice_Bot — Moshi Settings GPU (`gpu_index`) after wiring audit

Repo: d:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER
Read first: docs/specs/Voice_Bot/cursor-handoff-2026-11-16-voice-settings-gpu-index.md
Then: docs/specs/Voice_Bot/spec.md (R37 gpu_index bullet), tasks.md only if adding a task row

Done (audit + prior slice):
- gpu_index: Settings → config.json → moshi_child_env → SERVER.ensure(env=) for q8 and bare autostart
- Fix: set_gpu_index calls drop_held_session() before SERVER.stop (stale R37 hold could skip restart)
- Spec R37 bullet; tests/test_voice_gpu.py (+ q8 pin, stop server, drop hold)
- Audit deferred GPU-X1: bridge subprocess has its own SERVER — GPU change in launcher may not stop bridge-started Moshi

Your job (unless user redirects):
1. Operator choice on GPU-X1: implement (a) bridge stop on GPU save or (b) gate restart when pin differs — minimal diff + integrated test through bridge path.
2. Optional: tasks.md row for gpu_index; test_voice_bot_settings_card GPU combobox smoke (GPU-X3).
3. Live multi-GPU proof only if user has 2+ NVIDIA GPUs and asks (nvidia-smi during call).
4. Do not commit or touch AGENTS.md unless user asks.

Quick validate:
py -3.11 -m pytest tests/test_voice_gpu.py tests/test_voice_moshi_server.py tests/test_voice_panel_controller.py -q
```

---

## Reference — error-check prompt (already run)

The § error-check block in the prior version of this file was executed in the audit chat. Re-run only after new edits to the scoped paths listed there.