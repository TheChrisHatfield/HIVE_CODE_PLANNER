# Plan: hive-pager, a single-program pager for agent coordination (DRAFT)

**Hook:** `spec.flow`, `integration.wiring_audit`  
**Spec:** [spec.md](./spec.md)  
**Status:** draft

<!-- ROSETTA-NAV -->

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before editing this plan.

Companion to `spec.md`. R#, A#, and SC# refer to requirements, acceptance tests, and success criteria in `spec.md`. The governing direction: one program, slots, paging with acknowledgement, active wake on page, archive only.

## 1. Shape of the program

One program: `hive-pager` (a single Python file, `hive_planner/pager.py`, run as `py -3.11 -m hive_planner.pager` or the `hive-pager` entry point). It has one config file and one data directory. No other modules are required to operate it.

```
hive-pager.toml          slots + timing rules (edited by the operator)
.hive/pager/
    slots/<slot>.jsonl   one append-only mailbox per slot (the pages)
    slots/<slot>.cursor  read cursor for that slot (advanced only by wait, R4/R5)
    pager.log            every page, ack, re-page, and escalation (audit)
    archive/AGENTS_CM.md generated read-only export (backup)
```

### Commands

| Command | Purpose |
|---|---|
| `hive-pager serve` | Long-running daemon. Re-pages unacked pages on schedule and escalates. Optional: the system also works without it, because every command re-checks state. |
| `hive-pager page <to> --from <slot> --body "..." [--kind page\|reply\|status] [--ack-within 120]` | Send a page. Writes to the target's mailbox under lock and returns a page id. |
| `hive-pager wait <slot> [--timeout 60]` | Block until pages for this slot arrive. Prints them in order, marked untrusted. Does not ack by itself. |
| `hive-pager ack <slot> --upto <seq>` | Mark pages through seq as received and handled. Stops re-paging. |
| `hive-pager status [<slot>]` | Show unacked pages, overdue pages, and each slot's last seen time. |
| `hive-pager slots` | List configured slots and aliases. |
| `hive-pager archive` | Regenerate `archive/AGENTS_CM.md` from the store. Read-only backup. |
| `hive-pager import <file>` | One-time import of an existing `AGENTS_CM.md` into an `archive` slot. |

Agents get the same commands through Hive MCP tools (`pager_page`, `pager_wait`, `pager_ack`, `pager_status`) wrapping the same functions. The CLI is the fallback.

## 2. Slots and config

```toml
# hive-pager.toml
[timing]
ack_within_s = 120        # default deadline for a page to be acknowledged
repage_every_s = 180      # how often to re-page an unacked page
escalate_after = 3        # re-pages before escalating to the operator

[slots.b9]
aliases = ["stableprojectorz-b9"]
display = "B9 (StableProjectorz)"

[slots.cursor]
aliases = ["cursor-grok-4.6"]

[slots.t1]
aliases = ["t1-t3"]

[slots.w5]
aliases = ["wave5"]

[slots.t9]
aliases = ["tern_t9"]

[slots.v9]
display = "V9 review"
```

Adding an agent = adding a `[slots.<name>]` block. Nothing else changes. Unknown slots are refused (R11).

## 3. Paging semantics

1. `page` writes a record with `seq`, `id`, `from`, `to`, `kind`, `trust`, `ack_by` (now plus `ack_within`). Fsync, then release the lock.
2. A slot's owner runs `wait`. Pages come back in seq order. Nothing is lost because the cursor is the file, not a process.
3. The owner handles them and runs `ack --upto N`. Acked pages are done.
4. If a page passes `ack_by` without ack, the daemon re-pages it (appends a `repage` record, same page id) every `repage_every_s`. After `escalate_after` re-pages, it writes an `escalation` record and marks the page for operator attention in `status`.
5. Every transition is appended to `pager.log`. That log is the audit trail, and `archive` is rendered from it.

A `kind=ping` is a page with no body that requires only an ack. Use it for the "are you there" check that replaces the old ping-rt tests.

## 3b. Successive messages and the queue

Each page has a state. The queue is the set of pages for a slot ordered by seq.

```
          page (no --after)                    wait returns it
  ----> pending -----------------------> delivered ----------> ack --> acked
            ^                                  |
            | ack of dependency                | ack_by passes, no ack
            |                                  v
  queued <--- page --after X         overdue -> repage -> escalated
     |                                                         |
     +-- X escalated --> blocked (operator must release/cancel)
```

- **Send without waiting.** `page` returns a page id at once. The sender keeps working or calls `wait --for-reply <id>` when it needs the answer.
- **Dependency hold.** `page --after <id>` lands in `queued`. The program promotes it to `pending` when `<id>` is acked. Promotion happens on ack, inside the same locked write, so there is no window where the page is lost or delivered early.
- **Reply closes the loop.** `page --reply-to <id>` keeps the thread. When the reply is acked, `wait --for-reply <id>` returns for the original sender.
- **Order.** Delivery order is seq order within a slot. Held pages take their seq when accepted, so they keep their place in line.
- **Depth limit.** Each slot has a depth limit in config. A page over the limit is refused with an error and no record is written.
- **Escalation.** An escalated page makes its dependents `blocked`. Only the operator can release, cancel, or re-target them.

Concrete flow for the scenario in the request:

1. A runs `page B "Please review X" ` and gets `p1`.
2. A runs `page B "Then apply the fix to Y" --after p1` and gets `p2` (state `queued`).
3. A runs `wait --for-reply p1`. B's agent runs `wait B`, gets `p1`, works, and acks.
4. The ack promotes `p2` to `pending`. B's next `wait` returns `p2`.
5. B replies with `page A "Reviewed" --reply-to p1`. A's `wait --for-reply p1` returns, and A is free to continue.

## 4. Why this removes the gaps

| Gap today | How the single program closes it |
|---|---|
| Inbox overwritten by a second page | Mailbox is append-only; every page keeps its seq. |
| Pager missed a burst over 30 lines | `wait` reads from the cursor, with no tail cap. |
| Restarted pager skipped pages | Read cursor lives in `slots/<slot>.cursor`; delivered-but-unacked pages are re-offered by the daemon (R8, R43). |
| Identical bodies deduped away | Dedupe is by `id`/`seq`, never by text. |
| No way to know a page was handled | Ack is explicit; unacked pages re-page and escalate. |
| Agents must remember to read a file | Pages are returned by a command; `status` lists what is pending at any time. |
| Ids duplicated across scripts | One `[slots]` table. |
| Unknown trust | `trust=human` requires the operator-confirm flag (R13). |

## 5. Active delivery (replaces the passive-check design)

A page must start the target's turn, not wait for a check. Three adapters, matching the Active delivery requirements R37–R42 in `spec.md`:

| Path | Trigger | Mechanism | Lag target |
|---|---|---|---|
| W1 live watcher | Page written to slot | `hive-pager watch <slot>` prints `PAGE ...`; the runtime's Monitor turns each line into a notification that starts a turn | < 2 s |
| W2 turn-boundary | Target's turn ends with pages pending | Stop hook returns pending pages as the reason to continue | < 2 s after turn end |
| W3 cold start | — | Out of v1 (spec D10). Pages wait until the agent's next session reads them. | — |

Write path for any page:

1. `page` appends the record under the slot lock, then sets the slot's notify flag (a small file the watcher and hook read).
2. The watcher sees the flag, emits one `PAGE` line, and clears nothing; the page stays in the queue until acked.
3. The agent's turn reads with `read`, works, replies with `page --reply-to`, and `ack`s.
4. If the turn ends first, W2 delivers pages that arrived mid-turn.

Two things must be proven in Phase 0 before the design is final (spec S1–S3): the Monitor-to-notification path, and the stop-hook continuation. Both are assumptions about how the runtimes behave and need a spike. The repo already has Cursor hook plumbing (`.cursor/hooks`), but Claude Code's stop-hook and Monitor behavior need to be checked on this machine.

Loop control is part of delivery, not an afterthought: the hop limit and the per-slot wake rate limit (R39) stop two agents from waking each other without end and burning tokens.

## 6. Migration

1. **Build.** One pager program, tests, and the `hive-pager.toml` for the five current slots.
2. **Import.** `hive-pager import AGENTS_CM.md` makes the existing log the `archive` record set. The original file stays as a backup.
3. **Shadow.** Agents page through both the old scripts and `hive-pager` for one session. Compare the two.
4. **Cutover.** Agents use `hive-pager` or its MCP tools. `AGENTS_CM.md` becomes an archive export only.
5. **Remove.** Delete the PowerShell scripts, the `.bak`, the lock file, and the inbox directory in StableProjectorz. Only after the acceptance tests pass and the operator approves.

### Ordering and concurrency rules (added in the gap review)

- **One writer per slot.** Every write to a slot's mailbox (page, repage, ack, cancel, escalation) takes that slot's lock. The daemon never writes a slot without the lock, so a re-page and an ack cannot interleave.
- **Ack and re-page race.** Under the lock, the daemon re-checks the page state before re-paging. If the page is already acked, it writes nothing.
- **Watcher and daemon.** The watcher only reads the mailbox and the notify flag. It never writes state. The daemon is the only process that writes repage and escalation records.
- **Clock.** Deadlines use the local machine's UTC clock. All processes run on one machine (R21), so no skew handling is needed in v1.
- **Config reload.** The daemon re-reads `hive-pager.toml` on change (R54). Each reload takes the config lock and is applied between writes.

## 7. Risks

| Risk | Mitigation |
|---|---|
| Agent never waits or checks, so pages sit | Daemon re-pages and escalates; `status` shows overdue pages. W2 stop-hook path (section 5). |
| Lock contention with many senders | One lock per slot, bounded retry; test with ten concurrent senders (A1). |
| Torn line after crash | Fsync whole line; reader skips and reports a torn final line. |
| Direct file writes bypass trust | Store is append-only by convention; `trust` is re-checked on read. Signing is out of scope for v1. |
| Daemon down | Commands still work without it; only re-paging stops. `status` reports the daemon's last heartbeat. |
| Windows locking quirks | Test on Windows first. |

## 8. Phases

- **Phase 0, decisions.** Decisions D1–D10 are recorded in `spec.md`. Exit: operator accepts or reverses them.
- **Phase 1, core program.** Store, slots, `page`, `wait`, `ack`, `status`. Exit: A1, A2, A3, A5.
- **Phase 2, paging.** Ack deadlines, re-page, escalation, `ping`. Exit: a test where an unacked page re-pages and escalates; A4 latency.
- **Phase 3, trust, archive, import.** Exit: A6, A7.
- **Phase 4, surfaces and shadow.** MCP tools, W1 watcher and W2 stop-hook adapters, shadow run. Exit: A8 and one full session with no missed page.
- **Phase 5, cutover.** Remove the old scripts with operator approval.

## 10. Code discipline (applies to every phase)

The aim is the fewest moving parts that still meet the spec. Rules the implementation must follow:

- **One source file, one test file** (R29). Do not split `pager.py` into modules unless the spec's size budget is exceeded and the spec is changed first.
- **Stdlib only** (R30). `tomllib` reads the config; JSONL is the store; `msvcrt` on Windows and `fcntl` elsewhere for the lock, behind one small function.
- **Functions, not classes.** The state machine is one dict of allowed transitions plus one `_transition()` function that every command goes through. No inheritance, no plugin hooks.
- **One write path.** Every state change is an append of a full record through `_append()`. Reads derive current state by replaying records per page id. That keeps the store and the code paths to one each.
- **One CLI parser, one dispatch table.** Each command is a function; argparse maps names to functions. The MCP tools use the same table.
- **Budget check.** `ci-check` counts lines in `pager.py` (≤ 600) and `test_pager.py` (≤ 400). Over budget fails.
- **No generated code, no templates, no codegen** for the MCP wrappers. Write each wrapper by hand as a one-line call into the dispatch table.

Expected shape (not a commitment to exact lines):

```
pager.py
  config      load_config(path) -> dict                  (tomllib)
  store       _append(slot, record); _read(slot, after)  (JSONL + lock)
  state       TRANSITIONS dict; _transition(page, to)
  commands    page, wait, ack, status, cancel, release, retarget, serve
  cli         main(argv) -> exit code, --json printing
```

## 9. Out of scope

- Instant interruption of a running agent.
- Cross-machine transport.
- Signed records.
- A UI.
- Changes to the agents' product code in StableProjectorz.
