# Cursor handoff — Voice_Bot session 16d (R40 Moshi-turn injection + review, 2026-11-16)

**Purpose:** Continue **Voice_Bot** after **R40 Moshi-turn injection** (session 16c, operator choice **child_wrap**). **Default next chat:** **code review** (bugs + logic), then **impact packet + tasks.md + explicit-path commit** for R40 only; optionally live smoke or launcher **Check retrieval** button.

**Prior handoffs:**

- [session 16c pre-Moshi](./cursor-handoff-2026-11-16-session16c-r40-post-coding-inject.md)
- [session 16 scaffold](./cursor-handoff-2026-11-16-session16-r40-retrieval.md)

## Status

- **Branch:** `lavd-resize-scheduler`
- **HEAD (committed):** `193cb78` — CHANGELOG (does **not** include R40)
- **R40 work:** **uncommitted** — sessions 16 (scaffold), 16b (coding inject), **16c (Moshi inject + refactor)**

### Session 16c done (Moshi-turn injection)

| Path | Role |
|------|------|
| `docs/specs/Voice_Bot/spec.md` | R40 **Moshi-turn injection** bullet (replaces Moshi-only “not yet done”) |
| `src/hive_planner/voice_retrieval.py` | `collect_lines`, `sources_env_value`, `SOURCES_ENV`, shared caps constants |
| `src/hive_planner/voice_moshi_retrieval.py` | **NEW** — `RetrievalInjector`, `install` / `install_from_env`, daemon-thread budget |
| `src/hive_planner/voice_moshi_server.py` | `moshi_child_env` sets/unsets `HIVE_RETRIEVAL_SOURCES` |
| `scripts/moshi_q8_server.py` | Conditional `install_from_env(LLMReferenceGenerator, …)` before `server.main()` |
| `src/hive_planner/voice_task.py` | `_retrieval_lines` → `collect_lines`; caps imported from `voice_retrieval` |
| `tests/test_voice_retrieval_moshi.py` | **NEW** — 12 tests (env, timeout, wrapped prompt, install_from_env) |
| `tests/test_voice_retrieval_coding.py` | Monkeypatch `voice_retrieval.retrieve` (was `voice_task.retrieve`) |

**Chain (Moshi):** config `retrieval_sources` → runner start → `moshi_listen_gate` / call gate → `moshi_child_env` → q8 child env `HIVE_RETRIEVAL_SOURCES` → launcher installs wrapper → per turn `generate_reference_text` → `last user:` query → `collect_lines` (1.0 s budget) → prepend to `process_reference_text` output → upstream LLM reference prompt → encoder (operator).

**Chain (coding, unchanged behavior, shared builder):** `_launch` → `collect_lines` → `_prompt_text` → ACP `session/prompt`.

**Caps (code + spec):** same as coding — 3/source, 8 total, 4000 chars; Moshi **wall budget 1.0 s** per reference step (upstream `rag_timeout` 1.5 s).

### Session 16b + 16 scaffold (still uncommitted)

Same file set as [session 16c handoff](./cursor-handoff-2026-11-16-session16c-r40-post-coding-inject.md) (`voice_retrieval.py`, launcher, CLI, `test_voice_retrieval.py`, `test_voice_retrieval_coding.py`, etc.).

### What R40 does today

- **Coding:** fixture-proven ACP prompt injection.
- **Moshi:** fixture-proven reference-prompt prefix via wrapped `LLMReferenceGenerator` in q8 child when `HIVE_RETRIEVAL_SOURCES` is set.
- **Not wired:** launcher **Check retrieval** button; config hot-reload without new runner/child; **no live G7/q8 retrieval row** in evidence register.

### Validation (session 16c)

- `py -3.11 -m pytest tests/test_voice_retrieval_moshi.py tests/test_voice_retrieval_coding.py tests/test_voice_retrieval.py tests/test_voice_bot_prompt_mode.py tests/test_voice_moshi.py tests/test_voice_moshi_server.py -q` → **105 passed**
- `py -3.11 -m py_compile scripts/moshi_q8_server.py src/hive_planner/voice_moshi_retrieval.py src/hive_planner/voice_retrieval.py` → OK
- Full `-k "voice or retrieval"` (~985 tests, ~7 min) **not re-run** this session after Moshi inject.

### Wiring audit (post-16c)

| Class | Finding |
|-------|---------|
| Navigation | Spec Moshi bullet before implementation |
| Scaffold vs implementation | Coding + Moshi inject **wired**; launcher check button **not** |
| Layer break | Config → `moshi_child_env` → spawn `env=` → q8 `install_from_env` → reference prompt ✓ |
| False success | Empty sources: env var dropped, wrapper not installed; timeout line visible |
| Dead config | Edit needs new runner + **new q8 child** (env at spawn only) |
| Test theater | Moshi tests use fake `LLMReferenceGenerator` stand-in, not imported `moshi` |

### Operator context (from follow-up in 16c)

- Hive **autostarts q8 Moshi websocket** when configured; **does not** autostart reference encoder (`server_conditioner`), RAG LLM, or voice bridge — operator or spike stubs (`moshi-q8-spike/llm_stub.py`).
- R40 Hive sources run **in the q8 child** (no separate retrieval daemon). Live proof still needs encoder + LLM answering preflight and a recorded duplex run.

---

## Review mandate (bugs + logic) — primary task for next chat

Read **every file in the change set below** and produce a short review: defects, race/logic issues, spec mismatches, and test gaps. Fix clear bugs in-repo; file findings before large redesigns.

### Change set to review (R40 Moshi + shared refactor only)

```text
docs/specs/Voice_Bot/spec.md                          # R40 Moshi-turn bullet
src/hive_planner/voice_retrieval.py                 # collect_lines, sources_env_value
src/hive_planner/voice_moshi_retrieval.py           # NEW
src/hive_planner/voice_moshi_server.py              # moshi_child_env + HIVE_RETRIEVAL_SOURCES
scripts/moshi_q8_server.py                          # install_from_env hook
src/hive_planner/voice_task.py                      # delegates to collect_lines
tests/test_voice_retrieval_moshi.py                 # NEW
tests/test_voice_retrieval_coding.py                # patch site move
# Plus R40 scaffold if committing together:
src/hive_planner/voice_bot.py, launcher/*, cli.py
tests/test_voice_retrieval.py, tests/test_voice_retrieval_coding.py
```

**Do not** treat unrelated dirty tree files (bug-hunt, lavd, `.hive/`, etc.) as in scope unless the user asks.

### Review checklist (logic / “buggy” hotspots)

1. **Upstream call graph:** `generate_reference_text` calls `process_reference_text` internally. Wrapper stores `_hive_retrieved` on the instance during `orig_generate`. Confirm no code path calls `process_reference_text` **without** going through the wrapped `generate_reference_text` (would skip snippets).
2. **Double `process_reference_text`:** Tests’ `FakeGenerator` calls `process_reference_text` from inside `generate_reference_text` (matches upstream). Assert real upstream `LLMReferenceGenerator` matches; grep moshi-rag if needed.
3. **1.0 s vs 5.0 s:** `collect_lines` may call sources with 5 s each; Moshi budget abandons the worker at 1.0 s. Is partial multi-source behavior acceptable? Does it blow `rag_timeout` when combined with LLM?
4. **Daemon thread abandon:** On timeout, worker may still hit network/sqlite. Thread leak / duplicate work on rapid turns? Slot limit 1 mitigates concurrency — document or tighten.
5. **`finally` clears `_hive_retrieved`:** Empty list is falsy; snippet block skipped correctly. Failure lines only (`- [name] retrieval failed`) must still prepend — `if lines:` is truthy for failure-only lists ✓ verify edge case **timeout-only** line.
6. **`install()` idempotence:** Second install would nest wrappers. Launcher calls once — add guard or document.
7. **`moshi_q8_server.py` path hack:** `sys.path.insert(0, …/src)` when env set. Conflict with operator `PYTHONPATH`? Child already needs moshi-rag on path.
8. **Invalid JSON in env:** `install_from_env` validates then raises — child exits before server (good). Match spec wording on fail-fast vs silent skip.
9. **`last_user_query`:** Mirrors upstream `user:` prefix parsing only; whitespace-only user lines skipped. Multiline user text not aggregated — compare to STT transcript shape on live path.
10. **Security:** Retrieved text labeled as data in prompt; confirm no path treats it as approval (R6/R38).
11. **Regression:** `test_voice_retrieval_coding.py` cap tests still use `vt.RETRIEVAL_*` re-exported from `voice_task` — confirm imports still valid.
12. **Launcher install untested:** No test imports real `LLMReferenceGenerator` (needs moshi-rag on path). Consider thin import test behind optional marker or document manual q8 start with `HIVE_RETRIEVAL_SOURCES` set.

After review: run `py -3.11 -m pytest tests/test_voice_retrieval_moshi.py tests/test_voice_retrieval_coding.py tests/test_voice_retrieval.py -q` and, if clean, full `-k "voice or retrieval" -q`.

### Secondary micro-tasks (after review)

1. `tasks.md` R40 row + impact packet under `docs/change-impact/impact-packets/`.
2. Explicit-path `git add` / commit **R40 files only** (long dirty tree).
3. Launcher **Check retrieval** → `retrieval_check_rows()` or CLI subprocess.
4. Optional live smoke: q8 + encoder + LLM + `retrieval_sources` docs fixture; log proof only, no G7 pass without evidence register.

---

## Paste into next chat

```text
Voice_Bot session 16d — R40 review + packaging (follow docs/specs/Voice_Bot/cursor-handoff-2026-11-16-session16d-r40-moshi-inject-review.md).

Read that handoff fully (Review mandate + change set + checklist). Session 16c implemented R40 Moshi-turn injection (child_wrap); coding path shares `collect_lines`. HEAD 193cb78; all R40 still uncommitted.

Primary task: Review the listed files for bugs and logic issues (checklist in handoff). Fix clear defects; summarize findings. Re-run targeted pytest, then optional full `-k "voice or retrieval"`.

Secondary (if review clean): tasks.md, impact packet, explicit-path git add/commit for R40 only (do not stage unrelated dirty tree).

Rules: integration wiring audit before done; PowerShell use `;` not `&&`; lay footnote; no live G7/Moshi retrieval pass without artifacts.
```