# Cursor handoff — Voice_Bot session 15n (2026-11-15)

Background: `cursor-handoff-2026-11-15-session15l-voice-review.md` (uncommitted 15l fixes; operator picked up in 15n).

## Status

- **Branch:** `lavd-resize-scheduler` (Voice_Bot commits live here; `main` does not contain `fbcde6a` / 15i–15n chain unless merged).
- **HEAD:** `30a0258` — Voice_Bot session 15m (spoken-tasks-off notice when `stt_provider` is null).
- **Parent:** `a039d15` — Voice_Bot session 15l (panel call fixes: stop during gate, dropped-call state, approval poll memo).
- **Earlier anchor:** `fbcde6a` — 15k task watch on spoken submit.

### Committed in 15n (Voice_Bot only; explicit paths)

| Commit | Scope |
|--------|--------|
| `a039d15` | `voice_panel_controller.py`, `test_voice_panel_controller.py`, impact packet `2026-11-15-voice-panel-moshi-call-fixes.md`, `tasks.md` validation row (15l). |
| `30a0258` | Same paths + follow-up: `_start_moshi_call` notice for null `stt_provider`; tests `test_moshi_call_without_stt_says_spoken_tasks_are_off_at_start`, `test_moshi_call_with_stt_pinned_has_no_spoken_tasks_off_notice`; gate-refusal test matches refusal by content. |

### Validation (this thread)

- `py -3.11 -m pytest tests/test_voice_panel_controller.py -q` → **61 passed**.
- `py -3.11 -m pytest tests -k "voice or acp or launcher" -q` → **1139 passed**, 2 warnings (~6:04) after 15m (+2 notice tests over 15l’s 1137).
- Targeted six-file panel set (controller + task_watch + panel + mic_recorder + moshi_conversation + moshi): **163 passed** on a good run (161 at 15l + 2 notice tests). One combined run hit a **pre-existing flaky** native `websockets` fault (Windows fatal `0x80000003` during GC); same flake observed once on committed HEAD without 15m changes; re-runs green.

### Not done

- `spec-drift-check` / `emit --feature Voice_Bot --force-delta` not run this thread.
- Live mic, live Moshi server, G7 transcript, T042 live checkbox — no artifacts.
- **R37 q8 autostart:** PASS (15e). Do not rerun `autostart_gate_check.py` unless `scripts/moshi_q8_server.py` or `voice_moshi*` gate code changes.

### Untracked handoffs (optional to commit)

- `docs/specs/Voice_Bot/cursor-handoff-2026-11-15-session15j.md`
- `docs/specs/Voice_Bot/cursor-handoff-2026-11-15-session15k.md`
- `docs/specs/Voice_Bot/cursor-handoff-2026-11-15-session15l-voice-review.md`
- This file (`session15n.md`)

## Review findings

| Item | Status |
|------|--------|
| Default `stt_provider: null` + spoken task | **Partial:** user sees start-of-call notice; bridge still refuses utterances with `stt_not_configured`. Full fix = operator `stt_provider` pin (T033/S1) or product default change — not done. |
| `ECHO_MUTE_S = 0.6` (`voice_moshi.py`) | Open: echo guard, limits barge-in; tune only with live audio. |
| Bridge `moshi_live_call` | OK (R37 15i): runner skips listen gate on live utterances. |
| `websockets` combined-test flake | Documented in `tasks.md` 15m row; not fixed. |

## Wiring audit (15n)

- **Chain (unchanged):** `on_mic` → `_start_moshi_call` → gate / `talk` → Moshi text → `_cached_pending_approval` → `/v1/reply`; utterances → `_submit_recording(moshi_live_call=True)` → `/v1/submit/spoken`.
- **15l fixes:** stop after gate before `talk()`; worker `finally` clears `mic_active` + error notice; 0.5 s approval poll memo.
- **15m:** `cfg.stt_provider` read at call start → `_add_notice` when unset (config read site present; no silent false success).
- **Gaps open:** live duplex + STT pin for real speech-to-task; integration wiring audit live step; T042 deployment gaps.

## Rules

- Large dirty tree (bug-hunt, cartridge, implementation-loop, etc.) — **stage explicit Voice_Bot paths only**. PowerShell: `;` not `&&`.
- Map edits to T042 / T056 / R37. Behavior changes need tests. Lay footnote on replies.
- Do not claim live G7 or mic proof without artifacts.

## Paste into next chat

```
Voice_Bot session 15o (follow 15n). Read `docs/specs/Voice_Bot/cursor-handoff-2026-11-15-session15n.md` fully, then R36–R37 in `docs/specs/Voice_Bot/spec.md`.

State: HEAD `30a0258` on branch `lavd-resize-scheduler`. Committed 15l (`a039d15`) panel call fixes + 15m (`30a0258`) start-of-call notice when stt_provider is null (spoken tasks still need STT pin for real submit). Validation: controller 61 passed; full `voice or acp or launcher` **1139 passed** (15n run). R37 q8 autostart PASS (15e) — do not rerun autostart_gate_check unless q8 server/gate code changes.

Operator pick (one or more):
1. Commit untracked session handoffs (15j–15n) if desired — explicit paths only.
2. spec-drift-check + emit for Voice_Bot when spec/cartridge touched.
3. Voice_Bot wiring audit live step / T042 / live mic when app + Moshi server ready (no proof without artifacts).
4. Bridge/extension hunt: stt pin policy, ECHO_MUTE_S tuning, websockets test flake.
5. Merge Voice_Bot commit chain to main — only if operator wants that branch move.

Rules: explicit-path commits; T042/T056/R37; tests on behavior changes; lay footnote.
```