# Rosetta lenses: ten vantage points, pager_system

Written for: the engineer who codes the next listener change, and the operator who signs off the spec.

## Why lenses

The previous cascade (`rosetta-cascade.md`) searched the same questions from the same angle, and converged at node 3. This run keeps the question set fixed but changes the vantage point on each node. Each node asks one question from a different angle, and novelty is checked against every earlier node.

| Node | Lens | Question asked |
|---|---|---|
| 1 | failure | What breaks, hangs, loops or dies? |
| 2 | trust | What can an outside source inject or spoof? |
| 3 | operator | What must a human do, approve or restart? |
| 4 | version | Which behaviour is tied to a release? |
| 5 | concurrency | What happens when two listeners or sessions overlap? |
| 6 | time | What are the durations, deadlines and latencies? |
| 7 | state | What state does the session keep, and where is it read? |
| 8 | platform | Does the behaviour depend on OS, shell or terminal? |
| 9 | contradiction | Do two sources disagree about the same mechanism? |
| 10 | absence | Which spec requirement has no source at all? |

Ten nodes, 2 seconds apart. Each node runs a fixed set of queries from its lens over the 29 downloaded sources and the Rosetta.

## Audit

Every hit was read before it counted. Results per lens:

- **Failure (1):** no new facts. Known items confirmed (endless asyncRewake loop fixed in a release, notifications dropped, probe hangs). The query "listener + expire" found nothing.
- **Trust (2):** channel plugins use a sender allowlist and gate inbound messages (S10, S11). No source mentions wrapping a wake reminder as untrusted data. **R68 is our design, not a source requirement.**
- **Operator (3):** channels are blocked by the organisation policy and need a development flag to run a custom channel (S10, S11). This strengthens D23.
- **Version (4):** several behaviours depend on release numbers: hook shell rules changed at v2.1.309 and v2.1.328, channel notifications were fixed at v2.1.105, and our installed version is 2.1.339. **Every live result must record its version.**
- **Concurrency (5):** the community probe and the docs agree that the same hook can run concurrently when its event fires repeatedly (S13). No source covers two sessions with channels (absent).
- **Time (6):** the 3.1 s wake latency is from one community run (S13). The "one, two, three hour idle" claim is only in the Rosetta (not a source).
- **State (7):** `session.state` (busy, waiting, idle) is a mod event, not a hook event (S16). Still a lead for R67.
- **Platform (8):** **new and important.** On Windows without Git Bash, a shell-form hook runs in PowerShell and can fail. The docs name `powershell` as the one explicit shell value, and Git Bash is the default when it is installed (S17). Our Stop hook is shell-form. A Stop hook failure does not block anything, so a broken hook would look exactly like a listener that never received a page.
- **Contradiction (9):** the async timeout rule is not a conflict. S17 says `async` hooks are not timeout-enforced and `asyncRewake` hooks are. Our 43200 s timeout will be enforced. **A real conflict:** issue #63452 says idle channel notifications are buffered, while a later comment says they are silently discarded (S13). Unresolved, and it does not affect v1 because v1 uses no channels.
- **Absence (10):** no source covers the registry's messaging pipe, `notify_idle`, a wake-text length limit, or the maximum hook timeout. These stay open. The "pid + session" hit was a Telegram plugin report and is dropped.

## Bridges to the spec

- **R70**: The listener writes `listen_start` to `pager.log` when it starts, before any page. A live run can then tell a hook that never started (no `listen_start`) from a listener that timed out (`listen_start` with no wake). Needed because a Stop-hook failure is silent.
- **R71**: Every live test records the Claude Code version (from the sessions registry, `version` field) and the shell that ran the hook. Behaviour is version-gated, as the lens results show.
- **D27**: Keep the hook in shell form with the default shell (Git Bash). Do not switch to exec form until TL13 shows the hook is failing. Record which shell ran it.
- **D28**: The channel buffering conflict (#63452 against the later comment) is recorded as open. D23 holds regardless, because v1 uses no channels.

## Still open

- The maximum hook timeout Claude Code accepts (TL6, R66).
- Whether the listener survives 1 to 24 hours idle (TL6).
- Whether `session.state` reaches the VS Code extension (TL7, R67).
- The registry pipe and `notify_idle` (TL8, D22).
- Whether the hook starts at all on this machine (TL13, R70).
