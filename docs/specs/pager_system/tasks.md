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















## CodeSpec order (offline code first)

The implementation loop takes the first open checkbox in this file, so the offline code tasks sit here, in the order to build them. Each one has an offline test and needs no live chat. The tasks were moved here from their phase sections unchanged, with their notes.
After this list the next open checkbox is a live spike or an operator check (S1b and later). The coordinator stops there and asks the operator; it does not code around a live gate. TL33 (`asyncRewake` startup block) runs live before any idle-wake code is trusted in a real chat.
Order: config first (TL83, TL57), then one wake per page (TL81, TL82, TL24, TL75, TL80), then the trace (TL72–TL74), then session lookup (TL78, TL85), then the remaining fixes (TL64, TL58, TL60, TL66, TL69, TL61).

- [x] TL83 Slot key validation (R99): refuse unknown slot keys; accept `wake_path` = `listen` or `mod`. Check the repo's `hive-pager.toml` still parses. Offline tests.
- [x] TL57 Timing keys and heartbeat windows (spec defaults table, R64, R69, R80): `wait_timeout_s`, `watch_timeout_s`, `serve_interval_s` and `lock_wait_s` are in the defaults table but `DEFAULTS` in `pager.py` does not have them, so `parse_config` rejects them as unknown keys. Add them to `DEFAULTS` and read them where used (`wait` CLI timeout, `watch` lifetime, `serve --interval` default, `LOCK_WAIT_S`). Test that a config setting each key is accepted and that each value takes effect. Also check the two heartbeat stale windows (listener 15 s, watch 60 s) against R69. Maps: R64, R69, R80, R3.
- [x] TL81 Wake claim (R97, SC-016): `wakes/<id>.<repage_count>` exclusive create behind a `claim-wake <slot> <id> --path <W>` subcommand; listener, watch-driven paths and W5 call it; `wake_skipped` logged. Offline race test with two processes.
- [x] TL82 Listener and a live reader (R98, D45): the listener keeps listening while a watch heartbeat is fresh, logs `listen_note` `reader_live` once, and the wake claim (R97) gives one wake; both heartbeat windows stay named in R69. Offline tests: a fresh watch beat does not stop the listener, and a page with a live watch gives one wake.
- [x] TL24 Listener guard (R72, D36): `pager_listen.py` exits 0 when the Stop input has `stop_hook_active` true; a test with that input. Maps: R72, D36.
  Note (D46, operator choice): R72 is revised. The listener does not read `stop_hook_active`; W2 takes the wake claim (path W2) for the unread pages and blocks only if it won one. Tests: W2 then W4 and W4 then W2 each give one wake; the listener keeps running on a Stop with `stop_hook_active` true.
- [x] TL75 Agent and turn correlation (R93): listener and stop hook exit 0 when stdin has `agent_id`; `turn_start` and `listen_start` record `prompt_id`. Offline tests with a subagent-shaped and a main-agent-shaped input.
  Note (TL75 done scope): `agent_id` guard on W4 and W2; `listen_start` added (TL72's event, needed here to carry `prompt_id`); `prompt_id` on W4 and W2 `wake` lines. `turn_start` needs the UserPromptSubmit hook and stays in TL72.
- [x] TL80 Path choice and cross-path single flight (R96): a `wake_path` key (`listen` or `mod`) per slot; every path takes the TL81 wake claim before firing (R97). Offline tests for W2 then W4 on one page.
- [x] TL72 Trace events (R87, R89, R65, R70): write `listen_start` (slot, session, pid, hook input key names), `wake` (slot, session, page ids and seqs), `listen_end` (reason: unbound, other listener, deadline, session gone, stop_hook_active), and `take` from `wait` (slot, page ids, cursor before and after, session from `HIVE_PAGER_SESSION` when set). The SessionStart hook that sets `HIVE_PAGER_SLOT` also exports `HIVE_PAGER_SESSION`. Tests: each listener exit path writes one `listen_end` with its reason; `wait` writes one `take` per call that returns pages. Maps: R87, R89, R65, R70, R56.
  Note (agnostic loop): the `wake` event names its path (W1, W2, W4, W5, W6) and `turn_start` records `prompt_id` (R87, R93, R96).
- [x] TL73 Page trace query (R88): `diag --page <id>` returns the page's events in order (`page`, `wake`, `turn_start`, `take`, `ack`, plus `repage` and `escalation`) and names the first missing stage. Test: a page with `page` and `wake` but no `turn_start` reports `turn_start` as missing. Maps: R88, R87.
- [x] TL74 Routing chain test (R86): one offline test follows a page from sender `a` to slot `b` by alias: `resolve_slot` gives `b`, the mailbox gets the next seq, a listener started with `b`'s bound session id exits 2 with that page id, a listener started with another session id exits 0, and the reply from `b` lands in `a`'s mailbox with `reply_to` set. Maps: R86, R76, R77, R25.
- [x] TL78 Session list reader (R92, D41): read `claude agents --json` (keys only, no transcript), match the binding's `sessionId`, show `status` in `status`. Fall back to the registry when the command is missing. Offline test with a fixture array.
- [x] TL85 W6 send helper (R95): `page --json` returns `notify_name` from `claude agents --json` when the target is bound and listed; never stored. Offline test with a fixture array.
- [x] TL86 Pager-style single page (R100): listener announces one page and counts the rest; one page per `wait` by default (`--all` opt-in) and its card; `more` in JSON and MCP; stat-gated polls and a 5 s heartbeat. Tests in `tests/test_pager_listen.py` and `tests/test_pager.py`; TL69 test updated to the one-line wake.
- [x] TL87 Onboarding (R101): `install-hooks`, `join`, `leave` in `src/hive_planner/pager_onboard.py`; tests in `tests/test_pager_onboard.py`.
- [x] TL88 Agent ids (R102): `agent_id`, ids as slot names in `parse_config`, `join` with no name, `whoami`, `roster`.
- [x] TL89 Self-onboarding (R103): `[onboard] self_join`, auto join in the SessionStart hook, project skill `hive-pager`, MCP join/leave/whoami/roster/prune tools.
- [x] TL90 Pruning (R104): `src/hive_planner/pager_prune.py`, `prune` and `prune --apply`; tests in `tests/test_pager_identity.py`.
- [x] TL91 Bounded growth (R105): `[prune]` settings, `auto` from the SessionStart hook and the daemon, mailbox compaction to history/, history expiry, `--scope`; tests in `tests/test_pager_identity.py`.
- [x] TL92 Clusters (R106): `src/hive_planner/pager_clusters.py`, config parse, group send (all, any), one hop per send, CLI `cluster`, MCP `pager_cluster`, prune of dangling members; tests in `tests/test_pager_clusters.py`.
- [x] TL93 Silos and cluster-to-cluster (R107): nesting with cycle refusal, `silo_check` in `page`, gateways, `--as` with `from_cluster` and the cluster reply line, `cluster set`, prune of lost gateways and member clusters; tests in `tests/test_pager_clusters.py`.
- [x] TL94 Nests (R108): `[nest]` and `[nests.*]` parsing, `pager_nests.py` (link both ways, name and folder check, `peer:cluster` and gateway routing, sealed single agents, outbox for answers, `from_nest` card line), CLI `nest` and `page peer:target`, MCP `pager_nest`, outbox prune; tests in `tests/test_pager_nests.py`.
- [x] TL95 Nest communication switch (R109): `[nest] enabled`, refusals on either side, `handshake` in `nest show`, `nest set --on/--off`, MCP `enabled`; tests in `tests/test_pager_nests.py`.
- [x] TL96 Pager in the launcher (R110): `launcher/pager_panel.py` (snapshot, logo-ring geometry, cluster and Nest drawing, Controls card, Settings card), Home action `pager`, Controls/Settings wiring; tests in `tests/test_launcher_pager_panel.py`.
- [x] TL97 Messages window (R111): `pager_chat.py` (conversations from mailboxes: cluster group chats, direct, Nest, alerts; receipts; send as operator), `launcher/messages_window.py` (bubble chat popup in the launcher's theme), Controls pager card button `Messages…`; tests in `tests/test_pager_chat.py`.
- [x] TL98 Touch mode for the pager screens (R112): `theme.touch_dragging`, release-time picks, `bind_mousewheel` on the Messages canvases, touch sizes; tests in `tests/test_pager_chat.py` and `tests/test_launcher_pager_panel.py`.
- [x] TL99 One member of a cluster in Messages (R113): `pager_chat.dm_key` and `only_member`, member chips, avatar tap, private chip; tests in `tests/test_pager_chat.py`.
- [x] TL100 Known limits fixed: two-way Nest chats in Messages (R114: `pager_chat.all_messages`, `_send_to_nest`, answer to a person across Nests in `pager_nests._target`); `read_slot` serves an unchanged settled mailbox from one stat and reads a changed one in one open (page writes no longer open every mailbox); the Settings pager card has its own refresh timer; second review round: answers across stay in their thread's chat, spent threads across start a new text, one message read per window reload, unreachable and unlinked Nests said plainly, Nest chat sender names, Nest map tap opens the chat; tests in `tests/test_pager_nests.py`, `tests/test_pager_chat.py`, `tests/test_pager.py`, `tests/test_launcher_pager_panel.py`.
- [x] TL101 Review round three: a group send on a thread's last allowed hop reaches every member and a refused one escalates once (`pager._thread_gate`, one check per send in `page_cluster`, R106 one hop per send); config values written as TOML strings (`pager_onboard.toml_str`: a folder with an emoji links); `set_session_text` refuses a session id that could add config lines; `nest link` refuses a blank folder and reads a relative one from the repo; `[nests.<peer>] root` must be a full path; a config that would not parse says how to write the section; a config or hooks-settings write waits out a reader holding the file (Windows refuses the replace) and otherwise refuses cleanly (`pager_onboard._replace_whole`); outbox prune leaves a held outbox for the next run; tests in `tests/test_pager_clusters.py`, `tests/test_pager_onboard.py`, `tests/test_pager_nests.py`.
- [x] TL102 Review round four (UI and pager core): a long chat draws its newest page (`CHAT_PAGE`) under `Show earlier messages` (a draw of 400 messages took about 220 ms on every tap and resize, now about 70 ms); a big cluster's header names eight members and its chips scroll past three rows; Save in Settings waits while a switched project still loads (`snapshot` carries its root); a member slot named `private` stays a member chip; an agent that left is not opened as a broken new chat; `retarget` does not cross a silo wall and a chat cannot self-join a sealed cluster (R107); a page moved to another slot gets one wake there (claim falls back to `<id>.<repage>.<slot>`); the chat counts a retargeted page once; the daemon ends a driven process whose slot lost its wake; MCP pager tools answer a bad number as ok=false; `serve --interval` must be more than 0; a torn log or outbox line that parses as a number is skipped; cluster batch ids are 12 hex; tests in `tests/test_pager_chat.py`, `tests/test_launcher_pager_panel.py`, `tests/test_pager.py`, `tests/test_pager_claims.py`, `tests/test_pager_clusters.py`, `tests/test_pager_nests.py`, `tests/test_pager_onboard.py`.
- [x] TL103 Seal changes need the user's permission (R115): one check on every cluster change (`pager_clusters._guard_seals`), `--operator-confirm` / `operator_confirm`, launcher buttons pass it, skill text tells agents to ask first.
- [x] TL104 The store ignores itself in git (R116): `pager.keep_out_of_git`, called from `ensure_store` and the listener.
- [x] TL105 Cluster and Nest review: two ways around a seal closed (R115), a same-named Nest link no longer replaces another, a delivered cross-Nest page is not reported as failed, nesting depth limit.
- [x] TL106 Seals closed outward with approved gates (R117): `cluster open|close`, MCP `pager_cluster` open/close, skill text.
- [x] TL107 Nest conversation review: hop limit and close apply across repos, wake lines name the sending Nest, a page from another Nest opens no local gate, a peer's settings error says whose file it is.
- [x] TL108 Messenger review: chats with a gateway-less Nest no longer stick after one follow-up (R119), the hop count for a reply across includes both repos, pings are not blank bubbles.
- [x] TL64 Monitor deadline (W1, S23): the Monitor call has its own `timeout_ms` (default 300000 ms, S23) that the `brief` text does not set, so a watch started from the brief ends after five minutes unless the agent sets it; the effective deadline is at most 1800000 ms, but `watch` defaults to `--timeout 3600` and the `brief` text tells agents to use 3600. Set the default to 1800 s or lower and check the `brief` text, or record that the watch ends early at 30 min and that W4 covers it. Test: the `brief` text matches the default. The value is pinned in `pager.py` (line 1251, 1318) and in `tests/test_pager.py` (line 962), so all three change together. Maps: R42, R37, D10.
- [x] TL58 Wait under lock contention (R80, R33, R3): `wait` polls the slot lock inside its own deadline loop, so a held lock is retried until the deadline. Test: a lock held for less than the deadline returns the pages (exit 0); a lock held past it exits 3, never 1. The MCP `pager_wait` returns `ok: false` with `error` for a lock refusal, and `ok: false` with `timeout: true` for a timeout; the test covers both shapes. Maps: R80, R33, R3, R74.
- [x] TL60 MCP wait default (R74, R19): set the `pager_wait` default timeout to `wait_timeout_s` (60 s) so the MCP and CLI defaults match; test the default. Maps: R74, R19, R33.
- [x] TL66 Wake limits for W4 slots (R78, R49, R51, D18): `_wakes` returns true only for a slot with a `wake` command, so a W4 slot bound by `session` has no rate limit and no daily budget. Make `_wakes` true for a slot with a `session` binding, and apply the rate check to re-page wakes (`serve_once` calls `_notify` directly). Tests: a session-bound slot is limited; a re-page over the limit is deferred. Maps: R78, R49, R51, R39, D18.
- [x] TL69 Wake text under the output cap (R79, R68, S17): the listener writes the take command first, then at most 20 `PAGE` lines, then `and N more`. Test: with 200 unread pages the wake text is under 2,000 characters and its first line is the take command. Maps: R79, R68, R84.
- [x] TL61 Re-offer keeps the page id (R78, A2A 3.3.1): test that a re-paged page comes back from `wait` with its original id after a first handling without an ack, and that acking it closes it so a second handling is not needed. Maps: R78, R43, R8.

## Phase 0: decisions















- [x] T0 Decisions D1–D10 recorded, lane listed in AGENTS.md, and the T0 wiring waiver applied (decision-only, no code). Maps: T0.1, T0.2.















- [x] T0.1 Decisions D1–D10 recorded in `spec.md` (made by the author on the operator's instruction "you decide"). Operator may reverse any of them.







- [x] T0.2 Listed `pager_system` in `AGENTS.md` as a lane on the operator's instruction "ok codespec". Listing alone does not start CodeSpec; the loop was started separately.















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







- [x] T11 `archive` command: regenerate `archive/AGENTS_CM.md` from `pager.log` and the slot mailboxes. Test A7. (Code and tests done. No archive file has been generated in this repo yet; the live run is pending, loop 16 note.)







- [x] T12 `import` command: one-time import of `AGENTS_CM.md` into an `archive` slot; unparsed lines kept as `kind=legacy`. (Code and tests done. The source `AGENTS_CM.md` is not in this repo, so the live import of the real file is still pending and needs the operator's path.)















## Phase 3b: active delivery spike (before Phase 4)















- [x] S1 Spike: confirm a watcher output line starts a turn (W1) and a stop-hook result continues a turn (W2) in Claude Code and Cursor on this machine; measure lag. Owner: build.



  Note (S1, Claude Code): PASSED. The watcher via Monitor woke the chat, and the Stop hook blocked and continued the turn. Cursor is still open, see S1b.



- [ ] S1b Spike: the same two checks (watcher wake and stop-hook continuation) in Cursor on this machine. Open; Cursor reply shape is implemented but not run live.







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



- [x] TL1 Idle-chat listener (D19): pager_listen.py core plus scripts/pager_listen_hook.py, registered as a Stop hook with asyncRewake in .claude/settings.local.json. Tests in tests/test_pager_listen.py (9 tests). Maps: R42, R49, D19.



- [x] TL1a Bind agent06 session in hive-pager.toml to its session id after the restart; confirm a page wakes the idle window with no typing. Operator step, then live test. Maps: D19.
  Evidence (live, 2026-12-09, Claude Code 2.1.339 in Cursor): agent06 bound to the INTANCE_06_TEST chat; page aa0f0bf1e02f woke the idle, untouched chat through W4 (page 21:09:09.300 UTC, wake +0.3 s, take +2.9 s, ack +6.5 s). Earlier the same day page a857ba0ffa34 woke this repo's main chat the same way. Each trace shows page, wake (W4), take, ack; `turn_start` missing only because the turn hook was not registered.

- [x] TL2 `pager_listen_hook.py --status <slot>` reports whether the wake chain is live (heartbeat fresh); 2 tests. Maps: D20.

- [ ] TL3 Live idle-survival test: bind agent06, leave it idle past the listener's hook timeout, then check `--status` and send a page. Records the real maximum timeout. Also record UI parity (cartridge `execution.functional_parity`, open question R08): whether the woken turn appears in the VS Code panel like a typed prompt, what label it carries ("Stop hook feedback" or other), and whether the panel shows the chat as busy while the turn runs. No source documents this for VS Code. Operator step. Maps: D20.

- [ ] TL4 Live multi-session test: two sessions in HIVE_CODE_PLANNER, one bound; a page to the bound slot must not wake the other session. Operator step. Maps: D20.

- [ ] TL5 Activation confirmation (R65): `listen_wake` event in `pager.log`; `woken_untaken` status after `ack_within_s`; tests. Maps: R65, G1.

- [ ] TL6 Idle matrix (R66): run TL3 at 10 min, 1 h, 2 h, 3 h, 24 h; record pass or fail and the accepted hook timeout for each. Operator live run. Maps: R66, G2.

- [ ] TL7 Status layers (R67): `status` prints listener and message layers per slot; tests. Maps: R67, G3.

- [ ] TL8 Read-only look at the session registry (`messagingSocketPath`, `notify_idle`). No probing or input injection without operator approval. Maps: D22, G5.

- [ ] TL9 Retrieve S24-S26 (channel plugin code search) with an authenticated `gh search code`, or drop them from the registry. Maps: G10.

- [ ] TL10 Listener bounding (R69, D25): key the heartbeat on `session_id`; exit when `session_live` is false; tests for both. Maps: R69, D25.

- [ ] TL11 Untrusted wake text (R68): the reminder carries no page bodies; a test asserts the reminder text has no body. Maps: R68.

- [ ] TL12 Delivery check (D26): with a `UserPromptSubmit` hook present in a test project, a woken turn must not consume a page; the page is consumed only by `wait`. Operator live run. S17 documents that `UserPromptSubmit` fires on turns Claude Code starts on its own, so the test is whether a woken turn does, and whether its hook sees the page text. If it fires, keep a log-only `UserPromptSubmit` hook that writes `turn_start` (R65 turn-start evidence). Maps: D26. Also maps: R79, R69.

- [ ] TL13 Hook start check (R70, D27): add `listen_start` to `pager.log`; a live run confirms the Stop hook starts on this machine (the log line appears after one turn ends). Operator live run. Second evidence (S17, v2.1.296+): the debug log writes a `Hooks:` line with the event, command, outcome and duration for each Stop hook run; record that line next to `listen_start`. Maps: R70, D27.

- [ ] TL14 Version and shell record (R71): each live-test note records the Claude Code version and hook shell. Maps: R71.

- [ ] TL15 Cartridge retrieval fix (`pager_system`): retitle the imported pager Rosetta (its exported H1 is the ACP chat, which made retrieval match the wrong title); exclude MoshiRAG, latent-space and ACP-chat documents from `pager_system` retrieval. Recorded in `rosetta-repo-map.md`; not changed in this pass. Maps: D29.

- [ ] TL16 Cartridge source map: create or remove the three missing `pager_system` targets (micro brief, spec seed, rule seed) in `cartridge/mappings/source-map.json`. Review before promoting any draft. Maps: D29.

- [ ] TL17 Exec-form live check: after agent06 restarts, confirm the Stop hook starts in exec form (R70 `listen_start`) and that its exit-2 wake still works. Operator live run. Also: under `asyncRewake`, does a missing-script exit 2 wake the chat (D31)? S17 documents the non-blocking rule for command Stop hooks only; record the result. Maps: D30, D31.

- [ ] TL18 Test R9: one watcher serves exactly one slot (watch on slot A never prints slot B pages). Maps: R9, G4.

- [ ] TL19 Test R7: `wait` returns an already-present page within 1 second on local disk (timed). Maps: R7, G4.

- [ ] TL20 Test R14 and R40: `_wake_prompt` contains no page body and states that bodies are untrusted. Maps: R14, R40, G5.

- [ ] TL21 Add the scope rule (R41) to `brief` and the wake prompt, with a test that both carry it. Maps: R41, G3.

- [ ] TL22 Split `tests/test_pager.py` (1,330 lines) into files under 700 lines each, grouped by area. Maps: R31, D35, G6.

- [ ] TL23 Revisit `pager.log` at 50 MB (D35). No rotation code until then. Maps: D35, G7.

- [ ] TL25 Link S3 to TL6: the watcher-survival question (S3) and the listener lifetime are the same test; record the result in both. Maps: R66, S3.

- [ ] TL26 Verify the MCP error convention (R74): fetch the MCP tools section (the downloaded S21 text lacks it), then decide whether refusals also set `isError`. Maps: R74.

- [ ] TL27 Map SC-009 (A14, A15) and SC-012 (A1–A8) to named tests in the tasks list. Maps: SC-009, SC-012, R73.
- [ ] TL28 MCP slot path (R56, R74): decide how the `pager_*` MCP tools learn the slot (server env in the MCP config, or a slot argument). Test that an MCP call from an unbound chat refuses. CLAUDE_ENV_FILE (S17) reaches Bash only. Maps: R56, R74.
- TL29 (superseded by TL52, D39; not a task any more) Binding (R75, D37, D19a): operator picks option (a) `bind` or (b) SessionStart binding. Implement it; test that an unbound chat stays silent and a bound chat wakes. Maps: R75, D37, D19.
- [ ] TL30 Reply wakes idle sender (US1 scenario 4): two live chats; B replies to A while A is idle; confirm A's listener wakes A with no action from B. Maps: US1 AS4, R42.
- [ ] TL31 Listener lifetime (D20, R66): run a listener with a short timeout in a scratch run and confirm Claude Code ends it at the timeout (S17 says it enforces the timeout on asyncRewake). Confirm a page after that does not wake until the next turn ends. Links to TL6 and TL25. Maps: R66, D20, S17.
- [ ] TL32 SessionStart listener (D19 limit, S17): start the listener from a SessionStart hook, not Stop, in a scratch chat. Check (a) exit 2 wakes an idle chat, (b) the page text reaches the model, since S17's stderr table says SessionStart stderr is shown to the user only and the asyncRewake field says it goes to Claude. If both pass, the one-turn limit in D19 can be removed. Maps: D19, D20, S17, execution.message_consumption. Also maps: R81, D40. Also check `source` (S17): on a `resume` start the hook should see `source: resume`.
- [x] TL33 Startup and turn-end block check (claudeissues #89960; asyncRewake): on the installed build, with the listener installed, confirm a turn ends and a chat starts without hanging, and record the build version (R71). If the hook blocks, the Stop listener is unsafe on this build; stop and report before TL32. Maps: R71, D19, D33.
  Evidence (live, 2026-12-09): build 2.1.339 (Cursor extension). With the asyncRewake listener installed, dozens of turns in two chats ended and new chats started without hanging; `listen_start` logs every hook input key (background_tasks, cwd, effort, hook_event_name, last_assistant_message, permission_mode, prompt_id, scratchpad_dir, session_crons, session_id, stop_hook_active, transcript_path).
- [ ] TL34 Re-wake cap (jsDelivr raw-async-delivery README): check `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` in the docs and on the installed build; record its value and how it counts. Maps: R72, D36. Update (loop, source review): S17 documents `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` and says the count resets on each tool call (R78). The remaining question is the value and behaviour on this build.
- [x] TL36 Map R13 and R21 to tests (spec loop 5 gap): R13 (trust=human needs operator confirm) is covered by `test_trust_human_needs_operator_confirm_and_ping_has_no_body` in tests/test_pager.py. R21 (Windows, pathlib, `py -3.11`) is checked by running the pager tests under `py -3.11` on this machine (126 passed on 2026-12-09). Maps: R13, R21, A6.
- [ ] TL37 Map the unmapped success criteria (loop 2 gap): SC-001 and SC-002 (wake latency, mid-turn) to the live tasks TL3, TL6, TL13 and TL30, with the unit test `test_a_waiting_page_wakes_the_chat_with_exit_two_and_names_the_take_command`; SC-003 (order) to `test_wait_returns_pages_in_order_and_advances_cursor` and `test_a_three_step_dependency_chain_completes_in_order`; SC-005 (one effect per wake) to `test_the_same_page_does_not_wake_the_chat_twice` and `test_ack_refused_until_read_then_accepted_and_idempotent`; SC-006 (escalation blocks dependents) to `test_cancel_blocks_dependents_and_release_unblocks_after_ack` and `test_a_page_created_after_its_dependency_escalated_starts_blocked`; SC-010 (import then archive) to `test_archive_import_is_one_time` and `test_archive_and_import_round_trip`; SC-011 (size budget) to TL22. Maps: SC-001, SC-002, SC-003, SC-005, SC-006, SC-010, SC-011.
- [ ] TL38 Decide the `pager.py` size (loop 19 gap; D16 revisit trigger fired at 1,414 lines against R31's 1,350). Choose one: (a) move the wake and daemon code (`_wake_prompt`, `_spawn_wake`, `serve`, watch) to a named runtime module under D34, or (b) record a new decision that raises the limit. Either way, `ci-check` reads the new limit. Maps: R31, D16, D34.
- [ ] TL39 Daily wake budget is per slot (R51, D18). `pager.py` `_wake_allowed` sums pending pages across every mailbox (`_all_records`), so one busy slot uses up the others' budget. Change it to count the slot only, with a test that two slots each get the full budget. Maps: R39, R51, D18. Conflict: the comment at the wake-lock write in `pager.py` says the budget is store-wide ("holds across slots"). Decide per slot (R51) or store-wide, then align code and spec. A test pins the store-wide behaviour: `test_daily_budget_holds_across_slots_under_concurrent_senders` (tests/test_pager.py). Changing to per slot means changing that test too.
- [ ] TL40 (also: show the registry `status`, `idle` or `busy`, for the bound session, read-only, D22) `status` (R26, R67, US3): (a) list each slot's queue in order with state, task and depth, not counts only; (b) report the listener layer from the listener heartbeat (`listen-<slot>.beat`, via `listener_live`) separately from the watch layer, and compute `offline` from both. Test: a slot with a live listener and no watch is not `offline`. Maps: R26, R67, US3.
  Note (review loop, 2026-12-09): part (b) is built: `status` rows carry `listener` from `listener_live`, `offline` is false when the listener is live, and the diagnosis names W4. Parts (a) and the registry status note stay open.
  Note (agnostic loop): read `status` from `claude agents --json` first (TL78, D41); the registry is the fallback.
- [ ] TL41 Archive location (R16, R62, T11): pick one. (a) move the export to `archive/AGENTS_CM.md` at the repo root and leave it un-ignored, so R62's commit rule holds; or (b) keep it under `.hive/pager/` and change R62 to say the export is not committed. Then align the code path (`paths["archive"]`) and T11. Maps: R16, R62, T11.
- [ ] TL42 Owned-wake restart (R55, D14): the daemon restarts an owned wake process that exited, within one re-page interval, and logs `restart`. The code has no restart logic; add it with a test. Watch (Monitor) restart is out of the daemon's reach by design. Maps: R55, D14.
- [ ] TL43 Unknown-slot message lists valid slots (R11, A5): `resolve_slot` in `pager.py` raises without the list. Add the sorted slot names to the message and test it. Maps: R11, A5.
- [ ] TL44 Unbound slot access (R56, SC-013, edge case): decide how an agent with no `HIVE_PAGER_SLOT` is refused. Options: (a) refuse any explicit slot when unset, and give the human CLI a separate `--human` flag for `operator`; (b) keep as is and accept the runtime rule. Then align the code and the edge case. Maps: R56, SC-013, R41.
- [ ] TL45 MCP coverage (R19, R25, US2): decide whether the MCP server gets `wait-reply` (reply-wait for senders) and `release`, `retarget` and `watch`, or whether v1 documents them as CLI-only. If added, test each through MCP and check the R74 `ok` field. Maps: R19, R25, R74.
- [ ] TL46 Schema version check (R2, R61): `read_slot` refuses a record whose `v` is not 1 as a corrupt line, with a test that a `v: 2` line refuses writes to that slot only. Maps: R2, R61.
- [ ] TL47 Archive slot is read-only (archive slot entity, R17): refuse `page --to archive` and `ack archive`, except the one-time import. Test both refusals. Maps: R17, R56.
- [ ] TL48 Deferred-page report (D38, R49, R51): report budget- or rate-deferred pages to the operator once per slot per cycle, with reason `deferred`, and test that a deferred page is reported and promoted when the window reopens. Maps: D38, R49, R51.
- [ ] TL49 Latency harness for SC-001 and SC-002: a script that sends a page, times the `PAGE` or wake event, and records one latency per trial. Runs W1 100 times (95% within 2 s) and W4 20 times (95% within 10 s, provisional). Output goes to a file in `.hive/pager/` so the numbers are kept. Maps: SC-001, SC-002, R37.
- [ ] TL50 `brief` help and brief text (R20, D19): the `brief` help text says "how to arm the reader". Change it to say arming is optional and the listener covers idle chats (matches the brief body fixed in loop 18). Maps: R20, D19, R37.
- [x] TL51 Keep the last valid config (R63, edge case): the daemon caches the last valid config and uses it when the file is invalid, logs the error, and keeps re-paging and escalating. Test with a file edited into an invalid state mid-run. Maps: R63, R54.
  Note (review loop, 2026-12-09): built outside the loop order; test `test_invalid_config_mid_run_keeps_the_last_valid_one`.
- [ ] TL52 Binding (R76, R75, D39; `--last-stop` prints the chosen session id and working directory for the operator to confirm, per the repo Rosetta `agent.sessions` rule): implement `bind <slot> --session <id>`, `bind <slot> --last-stop` (refuses when several sessions stopped in the last 5 min) and `bind <slot> --clear`; validate uniqueness of the session id across slots; log each bind. Tests for each refusal (unknown slot, `operator`, `archive`, bad UUID, session already bound elsewhere) and for the write, and a test that `--clear` stops a running listener within one poll. Maps: R75, R76, D39.
- [ ] TL53 Listener lifecycle (R77; the Stop input's `background_tasks` count, S17, may be recorded as a diagnostic; per the repo Rosetta `agent.events` rule, `listen_start` also logs the hook's input key names, not values, to `pager.log`): the listener writes `.hive/pager/last-stop.json` before its bound check; tests for each exit path (page 2; unbound, other listener, deadline, `stop_hook_active`, session not live: 0; launch error: 1). Maps: R77, R72, R69, TL24, TL10. Add: exit when the parent Claude process is gone (orphan case, S13); test that two listeners for one Stop event leave one live.
- [ ] TL54 Recovery and no double wake (R78, R80): test that a woken turn which does not take the page is woken again once when its re-page is due, and that a page taken with `wait` never wakes again. Maps: R78, R80, R43.
- [ ] TL55 Session id across resume (R77, R76, edge case): S23 says a plain resume continues the original session id and a fork gets a new one. Run a chat, end a turn, `--resume` it, end another turn; record whether the session id is unchanged. Then fork it (`--fork-session`) and record the new id. If it changes, the binding goes stale: decide between auto-rebind on resume and a status warning. Maps: R76, R77, D39. S17 gives `source: resume` on SessionStart, so the binding check can run there.
- [ ] TL56 Non-interactive detection (R82, S13): run `claude -p` in a scratch project with a Stop hook that logs its stdin and environment; find a signal that marks `-p` runs. Then make the listener exit 0 at once on that signal, with a test. Maps: R82, R77.
- [ ] TL59 Foreground shell limit (R80): measure the agent's foreground shell timeout on this build (a timed `sleep` in the agent's shell tool, run until it stops) and record it with the build version (R71). Confirm the default `wait_timeout_s` (60 s) is below it. The installed build is 2.1.339 (session registry `version`, read in this run), so the version-gated behaviour above (TaskOutput removed in 2.1.277, Monitor hooks from 2.1.314) applies. Maps: R80, R71. S23 documents the 600000 ms foreground cap, so only the default is measured.
- [ ] TL62 StopFailure restart (R83, S17): in a scratch chat, force an API-error turn and check whether a `StopFailure` hook running `scripts/pager_listen_hook.py` writes `listen_start` to `pager.log` (restart) and whether its exit 2 wakes an idle chat. Record both; the wake result decides whether an API-error turn needs a separate recovery path. Record the debug log's `Hooks:` line for each run (S17). Maps: R83, R77, R70, R85.
- [ ] TL63 Background wait (R80, S16, S23): test whether a `run_in_background` Bash running `hive-pager wait --timeout N` ends with a completion notification that starts a turn in an idle terminal chat. S16 documents Monitor watch-end wakes; a background Bash completion is not documented. S23 lists background Bash and Monitor watches under the same task type (`local_bash`), so the result may carry over; test it, do not assume it. Record the result. The output route: `TaskOutput` is removed (v2.1.277, S23), so a background `wait` writes its pages to a file the agent reads with `Read`. Maps: R80, R42, R85.
- [ ] TL65 Scheduled-turn fallback (R78, S17): evaluate `ScheduleWakeup` or `CronCreate` as a fallback for a chat with no live listener: a scheduled turn runs `wait`. Measure the token cost per interval and whether the scheduled turn starts in an idle chat. Decide after TL3 and TL6 results. Maps: R78, R64, R66.
- [ ] TL67 Host suspension (R84): (a) code: the listener reads the mailbox once more before it returns 0 at its deadline; test with a fake clock that jumps past the deadline while a page waits (expect exit 2). (b) live: bind a chat, sleep the machine for 10 min and for 60 min, page during the sleep, wake it; record whether the listener still runs (`--status`), whether the chat wakes, and the `pager.log` re-page lines. Maps: R84, R77, R43.
- [ ] TL68 Pid reuse in `session_live` (R77, R69, D22): compare the registry `procStart` with the process creation time (Windows FILETIME, UTC) and treat a mismatch as not live; fall back to the pid check when `procStart` is absent. Tests: a registry entry whose pid is alive but whose `procStart` differs is not live; one without `procStart` uses the pid. Maps: R77, R69, D22.
- [ ] TL70 Turn-end window (SC-002, R77, cartridge `session.ingress` open question R12): live, 10 trials each: (a) a page already waiting when a turn ends, so the listener exits 2 about one second after Stop; (b) a page sent one to two seconds after a turn ends. Record whether the chat wakes every time. S13 reports that channel messages at this cadence can land as unsent ghost text; `asyncRewake` is a different path and no source covers it. Maps: SC-002, R77, R79.
- [ ] TL71 Cartridge refresh from the spec (TL15, D29): its `execution.async_rewake` hook still calls the idle wake a community report needing verification; S17 now documents it (R77). Carry back the answers to its `research.open_questions`: R02 asyncRewake semantics (S17, R77, R83); R03 timeouts (hook default 600 s, Monitor `timeout_ms` 300000 ms with a 30 min cap, Bash 10 min foreground; R66, R80, TL64); R05 first listener (Stop, SessionStart `source`; R81, TL32); R06 session isolation (session id binding, `procStart`; R76, R77, TL68); R07 start observed (`UserPromptSubmit` turn start, debug `Hooks:` line; R65, TL13); R13 duplicates (`woke_seq`, one live listener; R77); R14 host suspension (R84). Add the native terms it lacks: `StopFailure`, `background_tasks`, `UserPromptSubmit`, the hook output cap. Add the sources its registry lacks: S18b, S22, S23 (Agent SDK reference: Bash and Monitor limits, task notifications, resume and fork), S24, S25, S26, S83301. Review before promoting. Maps: D29, R77, R84.
- [ ] TL76 W5 mod spike (R94, D42): a mod in the session's dev-mods folder polls agent06's mailbox and calls `$.prompt.submit` with no `consent` on a new page id. Live check: an idle, unfocused VS Code chat starts a framed turn and runs `wait`. Record latency, framing text, and the `prompt.submit` origin. The operator enables mods once.
- [x] TL77 W6 peer message live check (R95, D42): with operator approval, one Claude session pages agent06 and sends the one-line notice to its `ListAgents` name. Record delivered, held, or expired notices and whether an idle receiver starts a turn.
  Evidence (live, 2026-12-09): the main session paged agent06 (eae3d63942ac), took the W6 claim, and sent the one-line notice with SendMessage to INTANCE_06_TEST (idle, same permission mode). Delivered, not held; the idle receiver started a turn and took the page 19 s after the page (21:08:33 to 21:08:52 UTC), acked it, and its turn end armed W4. Then a two-way run: main and agent06 woke each other through W4 for page eaa6375ec3a9, reply 13765ccc79cf and reply 4c3e85602f33 on one thread, one `wake` per page (SC-016).
- [ ] TL79 Runtime matrix in the cartridge (R90, R91): add the adapter table to the TL71 refresh, one row per runtime with its address, boundary, starter and provenance.
- [ ] TL84 W5 mod shape (R94, D44): binding guard with `$.fs.ancestors` and `$.session.id()`, re-check on `session.load`, `watch` through `$.process.open`, claim through the CLI, one pending submit per slot, build floor from `$.session.version()`. `claude plugin validate` and `claude plugin test` pass before TL76 runs live.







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







- [x] T15 Port the legacy external roundtrip scenario to pytest and run it against `hive-pager`. Test A8.







- [ ] T16 Shadow run: agents page through old scripts and `hive-pager` for one session; compare.















## Phase 5: cutover















- [ ] T17 Switch agents to `hive-pager` and its MCP tools. `AGENTS_CM.md` becomes an archive export.







- [ ] T18 Remove the legacy external pager scripts, backup, lock file, and inbox folder in StableProjectorz. Requires explicit operator go-ahead after T15 and T17 pass.















## Cross-cutting















- [ ] TX1 Agent runtime doc: how a woken turn runs `read`, handles the page, replies with `page --reply-to`, and `ack`s; how the watcher and stop hook are armed. Put it in the agent rules file, not in chat.







- [ ] TX2 Record the accepted design in Delta micro for this feature.







- [ ] TX3 Run the unit tests for `hive_planner/pager.py` on each phase exit with `py -3.11`.







- [ ] TX8 Requirement coverage for requirements not yet in any task: R7 (wait latency, measured under A4); R9 (one watcher per slot, enforced in the watch command); R14 (mark bodies untrusted on every output path); R16 (`archive` export, covered by T11); R17 (`import`, covered by T12); R18 (script removal gate, covered by T18); R20 (CLI command set, covered by T3 and T21t); R22 (non-blocking `page`, covered by T3); R34 (one record shape and one config, covered by T2 and T1); R36 (single-file readability, checked in review under TX5); R41 (woken agent scope, documented in TX1 runtime doc); R44 (`ping` kind, covered by T7).







- [x] TX4 Enforce the size budget in `ci-check`: `pager.py` ≤ 600 lines, `test_pager.py` ≤ 400 lines. Maps: R31. Test A13.







- TX5 (superseded by D34 and D16; not a task any more) Keep to one source file and one test file; reject new modules for this feature in review. Maps: R29.







- [x] TX6 Confirm stdlib-only imports in `pager.py` with a grep check in `ci-check`. Maps: R30.







- [x] TX7 Every command has a Python function and a `--json` form; add a test that compares CLI and Python results (A14, A15). Maps: R32, R33, R35.







