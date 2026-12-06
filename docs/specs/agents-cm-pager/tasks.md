# Tasks: hive-pager (DRAFT)



**Hook:** `spec.flow`, `integration.wiring_audit`  

**Spec:** [spec.md](./spec.md) · **Plan:** [plan.md](./plan.md)



<!-- ROSETTA-NAV -->



Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before checking off any task.



Ordered. Nothing is started. Maps to `spec.md` (R#, A#, SC#, user stories US1–US5) and `plan.md`.



Story tags: US1 active page and wake (P1), US2 ordered queue (P1), US3 operator queue control (P2), US4 loop bounds (P2), US5 scripting, archive, import (P3). Foundations serve all stories.



## After each implementation task — Integration wiring audit (required)



Before checking off any task below, confirm:



**T0 waiver (operator-approved, decision-only task, no code):** the four items below are ticked for T0 only, because T0 has no code path to trace. This does not carry to later tasks. Each implementation task from T1 on must re-verify these items with real evidence before it is ticked.



**T1 waiver (operator-approved "yes", T1 only):** items 1 and 2 are N/A for T1, because T1 has no paging or wake path yet (only config loading and slot resolution in `hive_planner/pager.py`). Item 3 is evidenced by scratch runs of the loader: alias resolution, unknown-slot refusal, reserved operator slot, alias collision, invalid timing value, and invalid slot name. Each task from T2 on must re-verify all four items with real evidence.



- [x] Traced caller → handler → core (page/wait → lock → mailbox → notify flag → adapter → turn → read → ack); no layer skipped. *(T0: N/A, no code; waived by operator)*

- [x] No false success when a wake, hook, or adapter step fails or is skipped; a failed wake is reported, not counted as delivered. *(T0: N/A, no code; waived by operator)*

- [x] Integration-level validation evidence attached (test output or timed run). *(T0: N/A, no code; waived by operator)*

- [x] See `.cursor/rules/integration-wiring-audit.mdc`



## Phase 0: decisions



- [x] T0 Decisions D1–D10 recorded, lane listed in AGENTS.md, and the T0 wiring waiver applied (decision-only, no code). Maps: T0.1, T0.2.



- [x] T0.1 Decisions D1–D10 recorded in `spec.md` (made by the author on the operator's instruction "you decide"). Operator may reverse any of them.

- [x] T0.2 Listed `agents-cm-pager` in `AGENTS.md` as a lane on the operator's instruction "ok codespec". Listing alone does not start CodeSpec; the loop was started separately.



## Phase 1: core program



- [x] T1 Create `hive_planner/pager.py` (single file) with the store layout from `plan.md` section 1 and the `hive-pager.toml` loader. Maps: R1, R10, R11.

- [x] T2 Locked, fsynced append with per-slot seq assignment; torn-line detection on read. Maps: R2, R3.

- [x] T3 `page`, `wait`, `read`, `ack`, `status`, `slots` commands. `wait` reads from the read cursor with no tail cap and advances it; `read` does not. Maps: R4, R5, R6, R8, R52, R53.

- [x] T4 Tests: A1 (ten concurrent senders, distinct seq), A2 (restart resume), A3 (identical bodies get distinct ids), A5 (unknown slot refused, alias resolves).



## Phase 2: paging



- [x] T5 Ack deadline on each page; `status` lists overdue pages.

- [x] T6 `serve` daemon: re-page on `repage_every_s`, escalate after `escalate_after`; write `repage` and `escalation` records to `pager.log`.

- [x] T7 `kind=ping` path: no body, ack-only, used for liveness checks.

- [x] T8 Test: an unacked page re-pages then escalates on schedule (use a short test clock).

- [x] T9 Latency test A4 (p95 under 1 s for wait to return a new page).

- [x] T9a Queue states `queued|pending|delivered|acked|overdue|escalated|blocked|cancelled` in the store; promotion on ack inside the locked write. Maps: R23, R24.

- [x] T9b `page --after <id>` and `page --reply-to <id>`; thread id carried through replies. Maps: R24, R25.

- [x] T9c `wait --for-reply <id>` with timeout; returns the reply or a timeout result. Maps: R25.

- [x] T9d Depth limit per slot (config, default 50); refusal writes nothing. Maps: R26. Test A12.

- [x] T9e Escalation marks dependents `blocked`; `release`, `cancel`, `retarget` operator commands. Maps: R27, R28. Test A11.

- [x] T9f Tests A9 (three successive pages delivered in order) and A10 (reply releases the held page and the sender's `wait --for-reply` returns).



## Phase 3: trust, archive, import



- [x] T10 Trust tiers `human|agent|system`; `trust=human` requires `--operator-confirm`; bodies marked untrusted on output. Test A6. Maps: R12-R15.

- [x] T11 `archive` command: regenerate `archive/AGENTS_CM.md` from `pager.log` and the slot mailboxes. Test A7.

- [x] T12 `import` command: one-time import of `AGENTS_CM.md` into an `archive` slot; unparsed lines kept as `kind=legacy`.



## Phase 3b: active delivery spike (before Phase 4)



- [ ] S1 Spike: confirm a watcher output line starts a turn (W1) and a stop-hook result continues a turn (W2) in Claude Code and Cursor on this machine; measure lag. Owner: build.

- [ ] S2 Spike: removed from v1 (D10). Run only when a cold-start spec is written.

- [ ] S3 Spike: confirm the watcher survives the runtime's process timeout, or design a re-arm.

- [x] T19 `hive-pager watch <slot>`: long-running, prints one `PAGE` line per new page, minimal payload (R40). Maps: R37, R38.

- [x] T20 Notify flag written on every page; watcher and stop hook read it. Maps: R37.

- [x] T21 Stop-hook adapter (W2) as a small runtime-specific file outside `pager.py`. Maps: R42. (W3 removed, D10.)

- [x] T21a Reserved `operator` slot; escalations and blocked-thread reports are written there and listed by `status`. Maps: R46, US3.

- [x] T21b Sender identity: `--from` must be a registered slot; refuse otherwise. Test. Maps: R45.

- [x] T21c `read` (no cursor change) versus `wait` (advances read cursor) versus `ack` (marks handled; refused for `queued`, `pending`, `blocked`). Maps: R52, R53. Test all three.

- [x] T21k `HIVE_PAGER_SLOT` binding: `read`, `wait`, `ack` default to it; refuse when unset; refuse acks on another slot; operator slot open to the human CLI only. Maps: R56. Test SC-013.

- [x] T21u `wait --for-reply` returns only the matching reply and leaves the read cursor unchanged; timeout exits 3. Maps: R25, R4. Test A10 and SC-004.

- [x] T21v `ack_by` set on promotion to `pending`, not on accept; held pages not penalized. Maps: R43. Test.

- [x] T21w `offline` status when no live watcher; pages follow the normal escalation schedule. Maps: R64.

- [x] T21l Crash-restart test: page read by `wait`, process killed before ack, daemon re-offers after re-page interval. Maps: R8, R43. Test SC-014.

- [x] T21m Watcher supervision: daemon restarts a dead watcher and logs it. Maps: R55.

- [x] T21n `retarget` and `release` commands with `retarget`/release log records; trust tier preserved. Maps: R57.

- [x] T21o `operator` slot never wakes or re-pages; status lists unread operator pages. Maps: R58.

- [x] T21p Depth limit counts non-terminal states; hop limit counts all thread pages including replies. Maps: R59, R60. Test SC-008, SC-007.

- [x] T21q Store integrity: torn tail tolerated; corrupt middle line refuses writes to that slot only; invalid config keeps last good config. Maps: R61, R63. Test SC-015.

- [x] T21r Disk-full write refusal releases the lock and leaves no partial record. Maps: edge case, R3.

- [x] T21s `.gitignore` entry for `.hive/pager/`; archive is the only committed output. Maps: R62.

- [x] T21t MCP tools for the full command set: `pager_page`, `pager_wait`, `pager_read`, `pager_ack`, `pager_status`, `pager_cancel`, `pager_close`. Maps: R19, R35.

- [x] T21d `close <thread>`; refuse pages on a closed thread; new page without `--reply-to` starts a thread. Maps: R48.

- [x] T21e Cancel of a page with dependents marks them `blocked`. Test. Maps: R47.

- [x] T21f Rate-limit deferral: over-limit wakes are deferred and one wake fires when the window reopens; nothing dropped. Maps: R49.

- [x] T21g `daemon.lock` single-instance guard and heartbeat shown by `status`. Maps: R50.

- [ ] T21h Body cap and daily wake budget at `page` time, using the spec's Defaults table (`body_cap_bytes`, `daily_wake_budget`), with defer and escalate. Maps: R51, D8.

- [x] T21i Config reload: removed slot's pending pages become `blocked`. Maps: R54.

- [ ] T21j Daemon/watcher write rules from `plan.md` ordering section: one writer per slot, re-check state under lock before re-page. Test with a forced ack-during-repage race.

- [x] T22 Hop limit per thread and rate limit per slot; over-limit pauses and escalates. Maps: R39. Test A18.

- [x] T23 Duplicate-wake dedupe by page id. Test A19.

- [ ] T24 Latency tests A16 and A17.



## Phase 4: surfaces and shadow



- [x] T13 Hive MCP tools `pager_page`, `pager_wait`, `pager_ack`, `pager_status` on the existing `hive-planner mcp-serve`. Maps: R19.

- [ ] T14 Wire the W1 watcher and W2 stop-hook adapters into the runtimes; confirm each path in the shadow run (`plan.md` section 5; R37, R42).

- [x] T15 Port the roundtrip scenario from `agents-cm-pager-roundtrip.ps1` to pytest and run it against `hive-pager`. Test A8.

- [ ] T16 Shadow run: agents page through old scripts and `hive-pager` for one session; compare.



## Phase 5: cutover



- [ ] T17 Switch agents to `hive-pager` and its MCP tools. `AGENTS_CM.md` becomes an archive export.

- [ ] T18 Remove `scripts/agents-cm-*.ps1`, `agents-cm-pager.ps1.bak`, `agents-cm.lock`, and `agents-cm-inbox/` in StableProjectorz. Requires explicit operator go-ahead after T15 and T17 pass.



## Cross-cutting



- [ ] TX1 Agent runtime doc: how a woken turn runs `read`, handles the page, replies with `page --reply-to`, and `ack`s; how the watcher and stop hook are armed. Put it in the agent rules file, not in chat.

- [ ] TX2 Record the accepted design in Delta micro for this feature.

- [ ] TX3 Run the unit tests for `hive_planner/pager.py` on each phase exit with `py -3.11`.

- [ ] TX8 Requirement coverage for requirements not yet in any task: R7 (wait latency, measured under A4); R9 (one watcher per slot, enforced in the watch command); R14 (mark bodies untrusted on every output path); R16 (`archive` export, covered by T11); R17 (`import`, covered by T12); R18 (script removal gate, covered by T18); R20 (CLI command set, covered by T3 and T21t); R22 (non-blocking `page`, covered by T3); R34 (one record shape and one config, covered by T2 and T1); R36 (single-file readability, checked in review under TX5); R41 (woken agent scope, documented in TX1 runtime doc); R44 (`ping` kind, covered by T7).

- [x] TX4 Enforce the size budget in `ci-check`: `pager.py` ≤ 600 lines, `test_pager.py` ≤ 400 lines. Maps: R31. Test A13.

- [ ] TX5 Keep to one source file and one test file; reject new modules for this feature in review. Maps: R29.

- [x] TX6 Confirm stdlib-only imports in `pager.py` with a grep check in `ci-check`. Maps: R30.

- [x] TX7 Every command has a Python function and a `--json` form; add a test that compares CLI and Python results (A14, A15). Maps: R32, R33, R35.

