# Feature Micro Brief: pager_system

**Hook:** `spec.flow`, `change.validation`, `integration.wiring_audit`  
**Status:** listed lane in AGENTS.md (ready; CodeSpec not started)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before coding from this brief.

- **Hooks:** `spec.flow`, `change.validation`, `integration.wiring_audit`
- **Spec Kit:** [`spec.md`](../../specs/pager_system/spec.md), [`plan.md`](../../specs/pager_system/plan.md), [`tasks.md`](../../specs/pager_system/tasks.md)

## Feature Name

hive-pager: one program that pages agents directly, wakes the target, and queues successive messages in order.

## Scope

| In scope | Out of scope |
|----------|--------------|
| Per-slot append-only mailboxes with seq, cursor, and ack | Instant interruption of a mid-generation model |
| Active wake: idle listener (W4, unattended), watcher (W1, armed chats), turn-boundary continuation (W2) | Cold start (W3, D10); cross-machine transport |
| Ordered queue with `--after` holds and `--reply-to` threads | Signed records |
| Ack deadline, re-page, escalation, operator release/cancel | A GUI |
| Hop and rate limits to stop loops | Automatic git push/merge/deploy from messages |
| Python functions plus CLI with `--json`; MCP tools on the same functions | |
| Import and regenerate `AGENTS_CM.md` as an archive | |

**Files:** `src/hive_planner/pager.py` (core), `src/hive_planner/pager_listen.py` (W4 listener), `src/hive_planner/mcp_server.py`, `scripts/pager_listen_hook.py` and `scripts/pager_stop_hook.py` (hook adapters), `tests/test_pager.py` and `tests/test_pager_listen.py`, `hive-pager.toml`.

## Acceptance Criteria

- [ ] Armed chat (W1): page produces a wake within 2 s (SC-001, A16)
- [ ] Unattended idle chat (W4): page produces a wake within 10 s, provisional, 95% of 20 trials (SC-001)
- [ ] Mid-turn page delivered at turn end within 2 s for W1 and W2; W4 follows its own target (SC-002, A17)
- [ ] Successive pages delivered in order; `--after` holds release on ack (A9, A10)
- [ ] Escalated page blocks its dependents until the operator acts (A11)
- [ ] Ping-pong stops at the hop limit (A18)
- [ ] Duplicate wake causes one read and one ack (A19)
- [ ] Depth-limit refusal writes nothing (A12)
- [ ] Python and CLI `--json` results match; `pager.py` and tests stay in budget (A13–A15)

## Validation

Planned, not yet run. See `tasks.md` Phase 3b (spikes S1–S3) and the test list in `spec.md`.

## Integration points (wiring audit)

- Caller path: agent → `page` or `wait` → slot lock → mailbox append → notify flag → watcher or stop hook → runtime turn → `read` → `ack`.
- Each hop must fail loudly. A failed wake must not be reported as delivered.

## Accepted design (T1-T21)

- One program: `hive_planner/pager.py` (commands, store, daemon). MCP tools in `mcp_server.py` share its functions (R35).
- Store: `.hive/pager/` (gitignored). Per-slot append-only mailboxes; a page's state is its latest record; cursors move only on `wait`.
- Wake: the notify flag is written on every pending page; `watch` prints `PAGE` lines; `scripts/pager_stop_hook.py` is the stop-hook adapter (outside the package).
- Limits: queue on dependency or wake-rate; depth, hop, and daily budget refuse or defer; operator slot never wakes.
- Open: S1 and S3 (live runtime checks), T14 (install hooks), T16 shadow run, T17/T18 cutover (need operator go-ahead), daily-budget escalation (T21h), race re-check in repage (T21j).
