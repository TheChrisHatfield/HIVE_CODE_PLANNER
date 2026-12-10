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
| `hive-pager archive` | Regenerate `archive/AGENTS_CM.md` from the store. Read-only backup. Path is an open decision (TL41): the code writes under `.hive/pager/`, which is gitignored. |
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
| W1 armed watch (armed chats only) | Page written to slot | `hive-pager watch <slot>` prints `PAGE ...`; the runtime's Monitor turns each line into a notification that starts a turn | < 2 s |
| W4 idle listener (unattended) | Page written to slot | Stop hook `asyncRewake` runs `scripts/pager_listen_hook.py`; it exits 2 when an unread page arrives, which wakes the idle chat (spec D19) | 10 s provisional (SC-001) |
| W2 turn-boundary | Target's turn ends with pages pending | Stop hook returns pending pages as the reason to continue | < 2 s after turn end |
| W3 cold start | — | Out of v1 (spec D10). Pages wait until the agent's next session reads them. | — |

Write path for any page:

1. `page` appends the record under the slot lock, then sets the slot's notify flag (a small file the W1 watcher and the W2 hook read). The W4 listener does not read the flag; it reads the mailbox (D21).
2. The W1 watcher sees the flag, emits one `PAGE` line, and clears nothing; the page stays in the queue until acked. The W4 listener exits 2 with the same `PAGE` lines (section 5b).
3. The agent's turn reads with `read`, works, replies with `page --reply-to`, and `ack`s.
4. If the turn ends first, W2 delivers pages that arrived mid-turn.

Before the design is final, these must be proven (spec spikes S1, S1b, S2, S3; and the live tasks TL3, TL6, TL13, TL30–TL33 in tasks.md): the Monitor-to-notification path, and the stop-hook continuation. Both are assumptions about how the runtimes behave and need a spike. The repo already has Cursor hook plumbing (`.cursor/hooks`), but Claude Code's stop-hook and Monitor behavior need to be checked on this machine.

Loop control is part of delivery, not an afterthought: the hop limit and the per-slot wake rate limit (R39) stop two agents from waking each other without end and burning tokens.

## 5b. Idle wake path (W4): binding, listener, recovery

Covers R75–R81 and D39–D40 in `spec.md`. The design rests on three things the cartridge documents:

- **Existing-session targeting** (`agent.existing_session_targeting`): activate the chat that already exists, do not start a replacement. So the W4 path never creates a session. A closed chat is handled only by D14, which is a separate path.
- **Session routing** (`agent.session_routing`): the pager's logical slot is translated to a platform session id. That translation lives in one place, the slot's `session` in `hive-pager.toml`.
- **Requirements:** R42, R55, R64, R66 to R82 govern this section (W4 path).
- **Activation contract and insertion point** (`agent.platform_agnostic_activation`, `execution.insertion_point`). The contract maps to this design as: target session = the slot's binding (D39); message = the page record; activation request = the listener's exit 2. In an idle interactive chat the only boundary this design uses is the Stop event. The cartridge leaves the other boundaries open, so no others are assumed.
- **Re-arming by Stop** (`execution.listener_rearming`): the Stop event launches the listener, exit 2 wakes the idle chat, and the next Stop re-arms it. The cartridge names the open problem: if the listener times out while the chat is idle, nothing re-arms it until a turn ends. A turn that ends with an API error fires `StopFailure` instead of `Stop`, so no listener restarts on that turn (R83, TL62).

**Binding (R76, D39).** Operator command only. `bind <slot> --session <id>`, or `--last-stop`, which takes the id from `.hive/pager/last-stop.json`. That file is written by every listener run before its bound check (R77), and keeps the 10 most recent distinct sessions. `--clear` removes the binding. A running listener re-reads the binding on each poll, so a clear takes effect within a second.

**Listener contract (R77).** One Stop-hook run of `scripts/pager_listen_hook.py <slot>`:

| Step | Result |
|---|---|
| Write session id and time to `last-stop.json` | always, before any other check |
| Not bound to this session, another live listener, or `stop_hook_active` | exit 0, silent |
| Session not live (TL10) | exit 0 |
| Unread page newer than the last woken seq | print `PAGE` lines and the take command to stderr; exit 2 |
| Deadline (43000 s, under the 43200 s hook timeout) | exit 0 |
| Launch error | exit 1 (the absolute script path, D31, prevents a missing-script exit 2) |

**Recovery (R78).** A woken turn that does not take the page leaves it unread. The re-page is a new record with a higher seq, so the listener wakes again once when it is due. If no listener is live then, the page escalates on the R43 schedule and `status` shows the chat offline.

**Woken turn (R79, R80).** The woken turn runs `wait <slot>`, handles its pages, replies, and acks. `wait` is the only consumer. Once `wait` moves the cursor, the listener does not wake for those pages.

**Chat not yet started (R81).** No listener exists until the chat's first Stop. The SessionStart alternative (D40) is open until TL32.

Live checks that gate this section (none can be run from code): TL33 (startup block on the installed build), TL3 and TL6 (idle survival), TL13 and TL17 (Stop hook start, exec form), TL30 (reply wakes an idle sender), TL31 (listener lifetime), TL55 (session id across resume).

## 5c. Wake trace and routing (R85–R89)

The backend sends no prompt text into the chat. It writes a page; the Stop hook's `asyncRewake` exit 2 starts a turn in the open chat; the turn takes the body with `wait`. One page id links every step.

```text
sender page ──> mailbox (seq, id) ──> listener poll (slot) ──> binding: slot -> session id
     │                                                          │
   `page`                                                Stop hook stdin session_id matches;
                                                          pid + procStart live (TL68)
                                                                │
                                   exit 2, stderr = take command + PAGE lines   `wake`
                                                                │
                                   system reminder in the same chat (S17)
                                                                │
                                   turn starts even when idle   `turn_start` (UserPromptSubmit)
                                                                │
                                   wait -> handle -> ack        `take`, `ack`
```

- Code work: trace events and `listen_end` reasons (TL72), `diag --page` (TL73), `HIVE_PAGER_SESSION` from the SessionStart hook (TL72, R56).
- Live evidence: the Claude debug log `Hooks:` line for each Stop run (TL13, TL62), recorded by the operator.
- Not used: SDK messages (own subprocess only), channels (idle discarded), the registry named pipe (undocumented, D22).

## 5d. IDE-agnostic adapter contract (R90–R96)

- Rule: the owner of a session starts its turns. IDE-owned chat: page plus an in-engine wake (hook W2/W4, mod W5). Backend-owned session: owner API (`ClaudeSDKClient.query`, Codex `turn/start`). No live session: the page waits.
- Addresses: `session_id` (hook), `$.session.id()` (mod), `claude agents --json` (CLI, D41); registry only as fallback.
- Correlation: `prompt_id` joins wake to turn; `agent_id` filters subagent and teammate hooks (TL75).
- Candidates: W5 mod `$.prompt.submit` with no consent (TL76); W6 cross-session notice from a Claude sender (TL77). Both gated by D42.
- One wake per page across paths (TL80). Other runtimes keep W2 or wait for the next turn (R91).
- Gap fill (R97–R99, D44): a shared wake claim per page id and re-page count (TL81); the listener defers to a live watch (TL82); slot keys validated (TL83); the W5 mod drives `watch` and only submits (TL84); `notify_name` for W6 (TL85).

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

- **Listener timeout while idle.** The cycle breaks until the chat's next turn (cartridge, `execution.listener_rearming`). Mitigation: the 43200 s lifetime, escalation to the operator (R78), and `status` showing the listener layer (TL40). Nothing in v1 can wake an idle chat whose listener has gone without a turn. Accepted limit, to be measured in TL31 and TL6.
- **Stale binding after resume** (TL55). Mitigation: `status` shows the last Stop time; the operator rebinds with `--last-stop`. `SessionStart` `source: resume` is the trigger to check the binding (R81, TL55).
- **`asyncRewake` startup block** (claudeissues #89960, reported on v2.1.246). Gate: TL33 on the installed build before the listener ships.
- **Monitor deadline.** The Monitor call has its own `timeout_ms` (default 5 minutes, maximum effective 30 minutes; S23), separate from `watch --timeout`. TL64 set the `watch_timeout_s` default to 1800 s and the brief now prints the matching `timeout_ms` (capped at 1800000), so the armed path (W1) no longer ends after five minutes. W4 covers the chat after the watch ends.
- **Hook failure semantics.** A crashing or misrouted listener does not block turn end, because the default on failure is to carry out the action (S17). The listener leaves `onFailure` unset. Whether a missing-script exit 2 wakes the chat under `asyncRewake` is open (TL17).
- **Non-interactive runs (R82).** Under `claude -p`, the listener would block the run until its deadline, because `asyncRewake` acts as a synchronous Stop hook there (S13). No detection signal is documented. Mitigation: the listener is installed only in `.claude/settings.local.json` on this machine, and no repo script runs `claude -p` while it is installed. The signal is TL56.
- **Single-session assumption.** The listener is bound to one session per slot. Two chats sharing one slot would need a second slot (R75).
- **Mods switched off.** An organization policy or a switch that stops plugins removes W5 without notice to the pager. Mitigation: W4 stays configured as the fallback path; `status` shows whether the watch heartbeat is fresh.
- **Mod in every session.** An enabled mod loads in all sessions where it is enabled. Mitigation: the binding guard (R94) and the wake claim (R97).
- **Peer notice held or expired.** A receiver in another permission mode holds W6 notices for approval. Mitigation: W6 is only an extra nudge; the page stays in the mailbox and the daemon still re-pages.
- **`claude agents --json` shape.** The command is documented for scripts, but its fields are observed, not specified one by one. Mitigation: the reader tolerates missing keys and falls back to the registry (D41).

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
- **Phase 4b, idle wake (W4).** Binding (TL52), listener lifecycle and `last-stop.json` (TL53), recovery and no double wake (TL54), `StopFailure` restart (TL62). Gated by TL33 before the listener is installed. Exit: TL3, TL6, TL13, TL17, TL30, TL31 recorded; US1 scenarios 1, 4 and 5 pass.
- **Phase 5, cutover.** Remove the old scripts with operator approval.

## 10. Code discipline (applies to every phase)

The aim is the fewest moving parts that still meet the spec. Rules the implementation must follow:

- **One source file, one test file** (R29). Do not split `pager.py` into modules unless the spec's size budget is exceeded and the spec is changed first.
- **Stdlib only** (R30). `tomllib` reads the config; JSONL is the store; `msvcrt` on Windows and `fcntl` elsewhere for the lock, behind one small function.
- **Functions, not classes.** The state machine is one dict of allowed transitions plus one `_transition()` function that every command goes through. No inheritance, no plugin hooks.
- **One write path.** Every state change is an append of a full record through `_append()`. Reads derive current state by replaying records per page id. That keeps the store and the code paths to one each.
- **One CLI parser, one dispatch table.** Each command is a function; argparse maps names to functions. The MCP tools use the same table.
- **Budget check.** `ci-check` must read the R31 limits: `pager.py` ≤ 1350 lines and `test_pager.py` ≤ 700 (D16, D35). Today `pager.py` is 1,414 lines and `test_pager.py` is 1,330, so the check would fail; see TL22 and TL38. The 600/400 limits this line used to give are superseded.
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
