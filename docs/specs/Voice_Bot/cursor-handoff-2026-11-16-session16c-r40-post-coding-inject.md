# Cursor handoff — Voice_Bot session 16c (R40 after coding injection, 2026-11-16)

**Purpose:** Continue **Voice_Bot** after **R40 coding-turn injection** (session 16b). **Default next fix:** the **Moshi side still does not use `retrieve()`** — wire R40 into Moshi-RAG / live conversation (spec first). Launcher check button and R40 packaging remain secondary.

**Prior handoffs:** [session 16 scaffold](./cursor-handoff-2026-11-16-session16-r40-retrieval.md) (config + CLI + `retrieve()` scaffold).

## Status

- **Branch:** `lavd-resize-scheduler`
- **HEAD (committed):** `193cb78` — CHANGELOG (does **not** include R40)
- **R40 work:** **uncommitted** (scaffold from session 16 + injection from session 16b)

### Session 16b done (coding turn)

| Path | Role |
|------|------|
| `docs/specs/Voice_Bot/spec.md` | R40 **Coding-turn injection** bullet + narrowed "not yet done" (Moshi only) |
| `src/hive_planner/voice_task.py` | `_retrieval_lines`, `_prompt_text(..., retrieved=)`, `_launch` calls retrieval **outside** lock |
| `tests/test_voice_retrieval_coding.py` | **NEW** — wire-level `session/prompt` proof + empty/broken/sqlite/caps (5 tests) |

**Chain:** `submit` → `_launch` → `_retrieval_lines` → `voice_retrieval.retrieve` → `_prompt_text` → `_run_prompt` → ACP `session/prompt`. Planning questions skip ACP (no retrieval).

**Caps (code + spec):** 3 snippets/source, 8 total, 4000 chars; per-source failures as `- [name] retrieval failed: …`; task never fails on retrieval errors.

### Session 16 scaffold (still uncommitted)

| Path | Role |
|------|------|
| `src/hive_planner/voice_retrieval.py` | validate, `check_source`, `check_all`, `retrieve` |
| `src/hive_planner/voice_bot.py` | `retrieval_sources` on `VoiceBotConfig` |
| `src/hive_planner/launcher/voice_panel_controller.py` | status rows, `retrieval_check_rows()`, JSON save |
| `src/hive_planner/launcher/app.py` | Settings card row `retrieval_sources` |
| `src/hive_planner/cli.py` | `voice-bot retrieval-check` |
| `tests/test_voice_retrieval.py` | validation + sqlite/docs/http + settings path |

### What R40 does today

- Config: JSON list `retrieval_sources` in `.hive/voice-bot/config.json` (launcher Settings row).
- **CLI:** `py -3.11 -m hive_planner voice-bot retrieval-check` (exit 1 if any enabled source not `ok`/`disabled`).
- **Coding:** enabled sources queried with `task.instruction` when a non-planning coding task dispatches; snippets prefixed in the ACP prompt (fixture-proven only).
- **Card:** names/kinds/on-off; status **`not checked`** on refresh (no network).

### Known gap (fix next)

**Moshi side still doesn't use retrieval.** `voice_retrieval.retrieve()` is only called from `voice_task._retrieval_lines` (coding ACP prompt). Grep shows **no** `retrieve` / `retrieval_sources` read sites in `voice_moshi.py`, `voice_moshi_server.py` (child env only checks encoder/LLM URLs), Moshi conversation, or q8 launcher scripts. Operator expectation: the same `retrieval_sources` list should augment Moshi-RAG / voice conversation context when talking, not only when submitting a coding task.

**Likely touch points (start here, verify in repo):**

| Area | Files |
|------|--------|
| Gate / spawn env | `voice_moshi_server.py` (`moshi_child_env`, encoder preflight comment re "retrieval silently unable to inject") |
| Listen / call | `voice_moshi.py` (`moshi_listen_gate`, live call utterance path) |
| Conversation | `voice_moshi_lane.py`, `launcher/voice_panel_controller.py` (utterance → bridge) |
| Upstream q8 | `scripts/moshi_q8_server.py` (only if Hive injects text into RAG conditioner — may be fixture-only) |

Mirror coding caps and "data not instructions" labeling from R40 coding-turn bullet unless spec says otherwise.

### What R40 does **not** do

- No `retrieve()` in Moshi-RAG q8 child, conditioner, or `moshi_rag_env` injection path (**primary gap**).
- No `retrieve()` on Moshi live conversation / STT transcript path (**primary gap**).
- No launcher **Check retrieval** button (controller has `retrieval_check_rows()`; UI not wired).
- No `evidence-register.md` gate for live retrieval.
- `tasks.md` row, impact packet, commit not done.
- Config reload: runner reads config at **start** only; edits need new runner/bridge session.

### Validation (session 16b)

- `py -3.11 -m pytest tests/test_voice_retrieval_coding.py tests/test_voice_bot_prompt_mode.py tests/test_voice_retrieval.py -q` → **34 passed**
- `py -3.11 -m pytest tests -k "voice or retrieval" -q` → **985 passed**, 2 warnings (~6.7 min)
- Do **not** claim live Moshi/G7/q8 retrieval without artifacts.

### Wiring audit (post-16b)

| Class | Finding |
|-------|---------|
| Navigation | Spec bullet before 16b code |
| Scaffold vs implementation | Coding path **wired**; Moshi-RAG/conversation **not** |
| Layer break | Config → runner `self.config.retrieval_sources` → `_retrieval_lines` → prompt ✓ |
| False success | Empty list skips `retrieve`; failures visible in prompt lines |
| Dead config | Empty default OK; non-empty without runner restart still stale until new runner |
| Test theater | `test_voice_retrieval_coding` records real `AcpClient.request` for `session/prompt` |

### Operator context

- User wanted retrieval **when coding** (wired in 16b). Moshi-RAG stack: `docs/specs/Voice_Bot/cursor-g7-runpod-handoff.md`, q8 keys, `moshi_rag_env`.

## Paste into next chat

```
Voice_Bot session 16c — R40 Moshi retrieval wiring (follow docs/specs/Voice_Bot/cursor-handoff-2026-11-16-session16c-r40-post-coding-inject.md).

Read that handoff fully (section "Known gap (fix next)"), then spec R40, R36–R37 in docs/specs/Voice_Bot/spec.md. Coding-turn injection is DONE (session 16b); Moshi side still doesn't use retrieval — that is the fix for this chat unless the user picks otherwise.

State: branch lavd-resize-scheduler, HEAD 193cb78. R40 UNCOMMITTED: scaffold (voice_retrieval.py, retrieval_sources config/launcher/CLI, test_voice_retrieval.py) + coding inject (voice_task._retrieval_lines, test_voice_retrieval_coding.py). Validated: 34 focused retrieval/coding tests; 985 passed -k "voice or retrieval". retrieve() is ONLY called from voice_task (ACP prompt). ZERO call sites in voice_moshi*, Moshi conversation, or q8 child — operator config is dead on the Moshi path.

Default micro-task (spec first): Wire retrieval_sources into the Moshi side — call retrieve(query) on user utterance or RAG prefill (pick one integration point after reading voice_moshi_server.py, voice_moshi.py, voice_moshi_lane.py; add R40 "Moshi-turn injection" spec bullet; fixture test proving snippets reach the chosen hook). Reuse coding caps/labeling unless spec revises. No live G7/q8 pass without artifacts.

Alternates if blocked on Moshi design:
- Launcher "Check retrieval" button → retrieval_check_rows().
- tasks.md + impact packet + explicit-path commit for R40 only (do not stage unrelated dirty tree).

Rules: integration wiring audit before done; tests on behavior; PowerShell use ; not &&; lay footnote; do not claim live Moshi/G7 without artifacts.
```