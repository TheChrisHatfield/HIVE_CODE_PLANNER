# Spec loops: 100 inference passes, pager_system

Written for: the operator who signs off the spec, and the engineer who builds the next pager change.

## Method

One loop = one check on one part of the spec, one fix where the check found a gap, then a two-second pause. Each loop could change direction: a finding in one loop sent later loops to related places (for example, the status words in loop 4 led to the brief in loop 18, and the read/wait confusion in loop 14 was checked across the whole spec in loop 15). The only goal was gaps in the spec or improvements to it.

Checks ran against the spec, tasks, plan, delta brief, rule file, code, tests, the live config, the scheduled task, and the S-sources.

## What the loops found

| Area | Finding | Fix |
|---|---|---|
| IDs | Page id format undefined | R2 states the format (12 hex chars from a random UUID) |
| IDs | Spike ids (`S1`, `S3`) collide with source ids (`S01`) | Assumptions defines both sets |
| Config | Slot-name grammar and alias rules missing; A5 example used an alias the code rejects | R10 states the grammar (`_SLOT_RE`) and alias uniqueness; A5 corrected |
| Config | `wake` and `session` rules missing | R10 states them |
| Defaults | `wait`, `watch`, `serve` and lock-wait values missing from the table | Four rows added; R3 quotes the lock wait |
| Budgets | "per day" and "per window" undefined; code counts every slot for the daily budget | R39 and R51 state the semantics; TL39 (code) |
| Status | `offline` and `woken_untaken` used as if they were record statuses | Marked as derived display states |
| Status | `status` gives counts, not the page list (R26); `offline` ignores the listener (R67) | Noted; TL40 |
| Depth | R59 counted six states; code counts four (escalated and blocked excluded after a soak test) | R59 rewritten to match the code |
| Overdue | Transitions to `overdue`/`escalated` undefined | R43 states the sequence (matches `serve_once`) |
| Deferred pages | A page deferred by the budget has no ack deadline, so escalation cannot reach it | D38 (report deferred pages); TL48 |
| Reserved slots | `archive` reserved in code, not in spec | Key Entities defines it; TL47 for read-only enforcement |
| Archive | Code writes under `.hive/pager/` (gitignored), contrary to R62 | Conflict recorded in R16 and R62; TL41 decides |
| Slot access | Unset `HIVE_PAGER_SLOT` still accepts an explicit slot, so SC-013 overstated | R56, SC-013 and the edge case rewritten; TL44 |
| Reader | US1 said `read` takes a page; only `wait` does | US1 scenarios and independent test corrected |
| Re-arm | `brief` text and `WATCH-END` line told agents to re-arm (rejected) | Code text changed (tests pass); TL50 for the brief help |
| Rule file | `.cursor/rules/hive-pager.mdc` said arming was required | Rewritten to the listener design |
| Daemon | Watcher restart (R55) cannot apply to a chat-hosted Monitor | R55 narrowed to owned wakes; TL42 |
| Daemon | Config reload: R63 claimed "last valid config" kept; code skips the cycle | R63 states the actual behaviour; TL51 |
| Daemon | Launcher and log file in D15 were wrong | D15 corrected to `run_pager_daemon.pyw`; errors in `pager.log` |
| SC-002 | Mid-turn W4 page described as seen by the Stop listener | Corrected: the previous Stop's listener is still running; delivery is at the turn boundary |
| Latency | A4 described a 100-trial p95; the test is one trial | A4 corrected; the harness is TL49 |
| Latency | SC-001 trial counts had no task | TL49 |
| Latency | The 3.1 s figure lacked its context (macOS, one probe run) | R37 caveat added |
| Sources | D19's 8-wake cap is in S16 and S17; the env var is in S16 | D19 cites both |
| MCP | R19 said "same command set"; the MCP surface is 7 of 18 commands | R19 states the subset; TL45 |
| MCP | `wait-reply` (R25) is CLI-only | Noted in R19 |
| Commands | R20 did not say what four commands do | Described in R20 |
| Ordering | R24 said promotion is inside the ack's lock; it runs as a separate step | R24 corrected; recovery stated |
| Schema | No rule for a record whose `v` is not 1 | R2 rule; TL46 |
| Kinds | `legacy` kind used in US5 and SC-010 but missing from R2 | Added to R2 |
| Trust | The operator-confirm flag was not named | R13 names `--operator-confirm` |
| Logs | `pager.log` format not stated | Key Entities states it (JSON lines) |
| Roster | Starting roster was an older plan, not the live config | Corrected to `agent06` and `main` |
| Decisions | D11 superseded for the `pager.py` limit by D16 but not marked; D16's revisit trigger fired (1,414 lines) | D11 marked; TL38 |
| Plan | Budget check still used 600/400; W4 missing from the wake table; stale spike references | Corrected |
| Tasks | T11 and T12 marked done while the live archive and import are pending | Status notes added |
| Status | Spec said "not an active lane"; AGENTS lists it as ready | Corrected in spec and AGENTS |
| Listener | R69 (per-session heartbeat, `session_live` exit) not implemented | Tagged; TL10 |
| W2 | Script says "verified"; not run live | R42 states the format is source-checked only |

## Checked and clean

- Every requirement has a task or criterion (R1–R75).
- Every decision cited in code or tests exists in the spec (D1–D38).
- Every requirement cited in code exists.
- Every task cited in the spec or the rule file exists.
- File paths named in the spec exist.
- Defaults in the code match the Defaults table.
- CLI commands in R20 and MCP tools in R19 exist.
- Trust tiers and record kinds match the code (after the `legacy` fix).
- The installed Stop hook matches D30, D31 and D33 (exec form, absolute path, `asyncRewake`, no synchronous Stop hook).
- The scheduled task `HivePagerDaemon` exists and is Running.
- Body output is marked untrusted on every output path.
- The standard library is the only import (R30).
- Line endings are CRLF in every edited file.
- Pager tests: 126 passed after the code change.

## Still open (new tasks from this run)

TL37–TL51 are new. The most important for the wake path are TL44 (unset-slot access), TL49 (latency harness), TL40 (status layers), and TL51 (last valid config). The most important for the archive are TL41 and TL47. The budget conflict is TL39 and D38 covers deferred pages. Live runs (TL3, TL6, TL13, TL30–TL33) are unchanged.
