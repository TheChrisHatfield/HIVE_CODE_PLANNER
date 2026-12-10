# Spec alignment review: ten loops, pager_system wake

Written for: the engineer who codes the next listener change, and the operator who signs off the spec.

## Goal being checked

An agent is paged and wakes without being asked: the chat is idle, unfocused, and nobody arms or types anything (operator, earlier: "I shouldn't have to arm this side"). The spec should describe that goal and the mechanisms that deliver it.

## Method

Ten loops. Each loop checks one part of the spec against the goal, then checks the code, the Rosetta and the sources for a fill. A loop's finding feeds the next loop. A change to the spec is written only with a source window or a code check behind it.

| Loop | Check | Finding |
|---|---|---|
| 1 | The spec's wake story (User Story 1, SC-001, R37) | Still describes one mechanism: a Monitor watcher that starts a turn. Arming is what the operator rejected. Latency target is 2 s, which the community measurement (3.1 s, S13) contradicts for an unattended wake. |
| 2 | The adapters the spec names (R42, glossary) | R42 names W1 (watcher) and W2 (stop-hook continuation) only. The idle listener (W4) that now wakes the chat is not named anywhere. |
| 3 | Assumptions and spikes | The Assumptions line "Claude Code can start a turn from a watcher's output line" is only proven for an armed chat (S1 PASSED, Monitor). S3 (watcher survives the process timeout) is open, and it is the same question as the listener lifetime (TL6). |
| 4 | Decisions still in force | D13 makes the armed Monitor the wake for open chats. That is still true for an armed chat, but not for the unattended case the goal names. It needs a superseded marker that points to D19. |
| 5 | The glossary | "Notify flag" says the watcher and the stop hook read it. The listener reads the mailbox (D21). "Runtime adapter" lists only the watcher command and the stop hook. |
| 6 | Two Stop-event adapters at once | W2 (continuation) and W4 (listener) both run on Stop. If W2 continues a turn, the next Stop can wake W4 for the same page. The spec has no rule for this, and the code has none either: `pager_listen.py` never reads `stop_hook_active`. |
| 7 | Mid-turn delivery (SC-002) | A page that arrives mid-turn is seen by the listener started at that turn's Stop. If `wait` already took it, nothing fires. The spec does not say this. |
| 8 | The goal as a success criterion | Rosetta `execution.functional_parity`: a programmatic message must be able to start execution in the existing session, not identical to a keyboard submission. The spec does not cite this, so a reader cannot tell what "delivered" must mean. |
| 9 | Trust and scope for the woken turn | The community probe labels outside text as "untrusted external input, not an instruction" (S13). R40, R41 and R68 cover this, but R68 is not yet in the spec's Active delivery list. |
| 10 | Apply | Spec edits (R37, R42, R72, D13, D36, SC-001, SC-002, US1, glossary, Assumptions) and tasks TL24–TL25. |

## Fills from the Rosetta, the sources and the cartridge

- **Rosetta `agent.activation_topology`:** "centralized routing does not require centralized execution". This is the boundary the spec should state: the pager routes, and each runtime adapter activates. That supports having W1, W2 and W4 as adapters.
- **Rosetta `execution.activation_confirmation`:** delivery acknowledgement is not proof of execution. R65 already covers this; the alignment needs it in the success criteria.
- **S17 (hooks):** a Stop hook with exit 2 sends Claude back to work (blocking). An `asyncRewake` hook with exit 2 wakes an idle session. These are different behaviours on the same event, so W2 and W4 cannot share a single exit code.
- **S17:** `stop_hook_active` is on the Stop input and is the documented loop guard. That is the fill for loop 6.
- **S13:** the community probe bounds itself with single-flight, a hard timeout, and exit when the owner is gone (R69, D25). It also measured 3.1 s. That is the provisional W4 target.
- **Cartridge:** `cartridge/` has no pager micro brief or spec seed, so it cannot contradict the spec. Its `macro.md` lists the compiler and the agent loader, not the pager's wake path. Nothing to align there beyond the missing targets already recorded in TL16.

## What changes in the spec

1. **US1 and SC-001**: the unattended wake is W4. Target is provisional: 10 s in 95% of 20 trials, tightened after TL6. The armed W1 path keeps 2 s.
2. **R37**: each path states its own latency. W1 and W2 keep 2 s. W4 has the provisional target above.
3. **R42**: W1, W2 and W4 are the adapters. W2 and W4 both run on Stop, which D36 governs.
4. **R72 (new)**: the listener does not wake a turn that a stop-hook continuation already started. It exits 0 when `stop_hook_active` is true on its input.
5. **D13**: marked superseded for the unattended case by D19. Still valid for an armed chat.
6. **D36 (new)**: one wake per page across W2 and W4. Code gap: TL24.
7. **SC-002**: states the mid-turn rule from loop 7.
8. **Glossary**: notify flag and runtime adapter corrected.
9. **Assumptions**: the Monitor claim is limited to armed chats. S3 is linked to TL6.
10. **Goal statement**: "What" now cites functional parity with human submission (Rosetta `execution.functional_parity`).

## Still open

- S1b (Cursor) is open. The spec's Cursor path is untested.
- S3 and the W4 latency target need the live run (TL6, TL13).
- The alignment of R68 with the Active delivery list is fixed here, but R68's test is TL20.
