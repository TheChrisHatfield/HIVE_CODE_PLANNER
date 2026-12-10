# Cursor handoff — Voice_Bot session 16 (R40 retrieval sources, 2026-11-16)

**Purpose:** Continue **Voice_Bot** after **R40 scaffold** (user-configured retrieval sources + connectivity checks). Injection into Moshi-RAG / coding turns is **not** done.

## Status

- **Branch:** `lavd-resize-scheduler`
- **HEAD (committed):** `193cb78` — CHANGELOG (does **not** include R40)
- **R40 work:** **uncommitted** in working tree (see paths below)

### Files touched (R40)

| Path | Role |
|------|------|
| `docs/specs/Voice_Bot/spec.md` | **R40** requirement block |
| `src/hive_planner/voice_retrieval.py` | **NEW** — validate, `check_source`, `check_all`, `retrieve` (web, custom_http, sqlite, postgres, docs) |
| `src/hive_planner/voice_bot.py` | `VoiceBotConfig.retrieval_sources` + validation in `__post_init__` |
| `src/hive_planner/launcher/voice_panel_controller.py` | `status()` rows; `set_voice_setting_json("retrieval_sources")`; `retrieval_check_rows()` |
| `src/hive_planner/launcher/app.py` | Settings card JSON row + card line `_voice_retrieval_text` |
| `src/hive_planner/cli.py` | `voice-bot retrieval-check` |
| `tests/test_voice_retrieval.py` | **NEW** — 26+ tests (validation, real sqlite/docs/http, settings save path) |

### What R40 does today

- Operator saves a **JSON list** under `retrieval_sources` in `.hive/voice-bot/config.json` (or via launcher Settings row).
- **Kinds:** `web`, `custom_http`, `sqlite`, `postgres`, `docs`. Postgres DSN via env var **name** in `target`; optional `api_key_env` for HTTP kinds.
- **CLI:** `py -3.11 -m hive_planner voice-bot retrieval-check` — prints JSON per source; **exit 1** if any **enabled** source is not `ok` or `disabled`.
- **Card:** shows name, kind, on/off; live status is **`not checked`** (no network on card refresh).
- **Moshi-RAG env** (`moshi_rag_env`) unchanged — still separate; reference encoder + LLM pre-spawn checks in `voice_moshi.py` when q8 weights set.

### What R40 does **not** do (spec says follow-up)

- No call to `retrieve()` from Moshi conversation, q8 child, ACP/coding turn, or `emitter.py` hybrid retrieval.
- No gate in `evidence-register.md` for live retrieval.
- Launcher Tk row not manually verified (Tcl fails in CI/agent env).
- Live Postgres / real web search need operator endpoints + `psycopg` on host.

### Validation (this session)

- `py -3.11 -m pytest tests/test_voice_retrieval.py tests/test_voice_settings_exposure.py tests/test_voice_bot_settings_card.py -q` → **61 passed**
- `py -3.11 -m pytest tests -k "voice or launcher or retrieval or cli" -q` → **1397 passed**, 2 warnings (~7 min)
- E2E CLI (temp project): docs source `ok`, dead HTTP `unreachable`, exit **1**
- `py_compile` on touched launcher/controller modules → OK

### Example `retrieval_sources` (operator)

```json
[
  {
    "name": "kb",
    "kind": "sqlite",
    "target": "D:/path/kb.sqlite",
    "sql": "SELECT body FROM facts WHERE topic = :query"
  },
  {
    "name": "search",
    "kind": "web",
    "target": "https://api.example/search?q={query}",
    "api_key_env": "WEB_SEARCH_KEY"
  },
  {
    "name": "notes",
    "kind": "docs",
    "target": "D:/path/project/docs"
  }
]
```

### Wiring audit (R40)

| Class | Finding |
|-------|---------|
| Navigation | Spec R40 added before code |
| Scaffold vs implementation | Config + UI + CLI + `retrieve()` **exist**; **no read site** in voice/Moshi/coding path → injection is dead until wired |
| Layer break | UI → `set_voice_setting_json` → `save_voice_bot_config` → `VoiceBotConfig.__post_init__` → `validate_sources` ✓ |
| False success | Card does not imply live OK (status `not checked`); CLI is truthful |
| Dead config | `retrieval_sources` empty by default — harmless |
| Tests | Integration: sqlite, local HTTP server, controller save; not Moshi inject |

### Operator context (from prior thread)

- User wanted **settings** to reconnect **web search, DBs, custom HTTP, docs** when coding; Moshi-RAG stack docs live under `docs/specs/Voice_Bot/cursor-g7-runpod-handoff.md` and session 12–15 spike notes (q8 local load, `moshi-rag-src` on D:).

### Not done this session

- `tasks.md` row for R40
- Impact packet under `docs/change-impact/impact-packets/`
- Commit (operator did not request)
- `spec-drift-check` / `emit --feature Voice_Bot`

## Paste into next chat

```
Voice_Bot session 16b — R40 retrieval wiring (follow cursor-handoff-2026-11-16-session16-r40-retrieval.md).

Read that handoff fully, then spec R40 and R36–R37 in docs/specs/Voice_Bot/spec.md.

State: branch lavd-resize-scheduler, HEAD 193cb78. R40 is UNCOMMITTED: voice_retrieval.py, test_voice_retrieval.py, config key retrieval_sources, launcher Settings row, voice-bot retrieval-check CLI. Validated: test_voice_retrieval + voice/launcher suite 1397 passed (agent run). Gap: retrieve() is never called from Moshi-RAG child, voice_moshi conversation, or coding/emitter path — user asked for connectivity WHEN coding; injection is the next micro-task.

Pick one micro-task (spec first if behavior changes):
1. Wire retrieve(query) into coding turn (e.g. voice bridge submit or ACP preflight) with a fixture test proving snippets reach the prompt.
2. Wire retrieved context into Moshi-RAG side (conditioner / moshi_rag_env path) — may need spec bullet + G7/q8 evidence.
3. Launcher: “Check retrieval” button calling retrieval_check_rows() or CLI; manual Tcl verify.
4. tasks.md + impact packet + explicit-path commit for R40 scaffold only.

Rules: integration wiring audit before done; tests on behavior; PowerShell use ; not &&; lay footnote; do not claim live Moshi/G7 without artifacts.
```