# Rosetta cascade: ten mining nodes, pager_system

Written for: the engineer who codes the next listener change, and the operator who signs off the spec.

## Method

- Ten nodes, 2 seconds apart. Each node takes the open gaps and the closed memory from the node before it. Node 1 seeds 12 questions from the spec gaps (G1–G10 in `rosetta-delta.md`).
- Each node searches the downloaded sources (S01–S26 text) for every question. A question closes only when a primary source (S07, S10, S11, S13, S16, S17, S20, S22, S23, S83301) has a window containing all its seed terms.
- Each node also takes the Rosetta's own "not yet / unverified / pending" sentences as new gaps. Each statement is queued once across the whole run.
- Each node expands the search terms with the strongest co-occurring word from the previous node's evidence. Expansion widens recall only. It never changes what counts as a closure.

## What the cascade did

| Node | Closed now | Open now | Memory | New Rosetta gaps |
|---|---|---|---|---|
| 1 | 9 | 3 | 9 | 12 |
| 2 | 1 | 14 | 10 | 12 |
| 3 | 4 | 22 | 14 | 4 |
| 4–10 | 0 | 26 | 14 | 0 |

The network converged at node 3. Nodes 4 to 10 found nothing new, because the same primary sources kept returning the same windows. That is a real result: the sources cannot answer the remaining questions.

## Audit: the automated closures were not all valid

A keyword search closes a gap on any window that contains the words, so each closure had to be read. Results:

| Gap | Automated result | Audit |
|---|---|---|
| G-timeout-max | Closed | **Invalid.** The window is the Bash tool's timeout, not a hook timeout. Reopened. |
| G-asyncrewake-idle | Closed | **Valid.** S13 comment by druide67, citing the hooks reference: asyncRewake with exit 2 wakes an idle session. |
| G-async-timeout-enforced | Closed | **Valid, partly.** S13 probe config uses `asyncRewake` with `timeout: 200`. Whether the timeout is enforced is not stated; S17 says it is enforced for asyncRewake. |
| G-stop-turn-end | Closed | **Valid.** The probe is armed by the `Stop` at the end of a turn (S13). |
| G-session-id-stdin | Closed | **Valid.** The probe keys single-flight on `session_id` from stdin JSON (S13), and S17 lists `session_id` as a common field. |
| G-rewake-cap | Closed | **Valid.** S16: wakes stop after 8 in a row. |
| G-channel-idle | Closed | **Weak.** The window is the issue title, which says the bug is open. Enough to record "still open". |
| G-channel-start-time | Closed | **Invalid as a match.** The window is site navigation text. Reopened, and the claim is taken from S83301 and S11 by hand. |
| G-status-layers | Closed | **Valid as a lead, not a signal.** S16 adds a `session.state` event (busy, waiting, idle) for mods. It is not a hook and not confirmed for the VS Code extension. |
| R1-2, R2-2, R2-4, R2-7, R3-* | Closed | **Noise.** Each window is a status line, table markup or footer text that matched a word. Dropped. |
| G-vscode-submit, G-session-pipe, G-idle-hours | Open | Correctly open. |

Lesson for the next run: keyword closure is only a lead generator. Closures need a reading pass.

## New facts the cascade surfaced (verified by reading the source window)

1. **Community probe design (S13, druide67).** A Stop hook with `asyncRewake` and `timeout: 200` woke an idle session on Claude Code 2.1.211 in 3.1 s, with nothing written to stdin. Single run, one platform. Our version is 2.1.339, so this needs our own measurement (TL6).
2. **First-party use.** The official `security-guidance` plugin (2.0.6) declares `asyncRewake` with `rewakeMessage`. Reported in S13, not checked against the plugin source. So the field is in use in a first-party plugin, which is evidence that it is supported, but not a guarantee.
3. **Single-flight and self-looping.** Each turn arms one listener, and concurrent instances of the same hook are not deduplicated. The probe must bound itself: single-flight keyed on `session_id`, a hard TTL, exit when the owning session is gone, and each item announced once. Without these it can loop.
4. **The woken turn fires `UserPromptSubmit`** (reported, not in the docs). If a `UserPromptSubmit` hook delivers pages, the payload is processed twice. The waker must never deliver. In this project no `UserPromptSubmit` hook exists today.
5. **Wake text is untrusted.** The reminder is framed as stop-hook feedback, not a user message. Third-party text must be wrapped and labeled as untrusted data.
6. **`rewakeMessage` and `rewakeSummary`** are used by the plugin but not documented. Treat as unspecified.

## Bridges to the spec

- **R68**: The wake reminder carries only the slot, the page sequence numbers, the sender and the take command. Page bodies are never placed in the reminder. A reader takes bodies with `wait`, where they are labeled as untrusted data.
- **R69**: The listener keyed on `session_id` must exit when the owning session is no longer live (`session_live` in the sessions registry). Its heartbeat is per session, not per slot alone.
- **D25**: Adopt the probe's bounding rules (single-flight on session ID, hard TTL, exit when the owner is gone, each item once). Keep the 43200 s TTL, because each turn re-arms the listener anyway.
- **D26**: The listener never delivers. `wait` is the only consumption path. Test that a `UserPromptSubmit` hook, if one is ever added, cannot consume pages (TL12).

## Still open after ten nodes

- The maximum hook timeout Claude Code accepts (TL6).
- Whether the listener survives hours of idle (TL6, R66).
- Whether `session.state` reaches the VS Code extension (TL7, R67).
- Whether the registry's messaging pipe is stable (TL8, D22).
- The S24–S26 plugin search pages still return a sign-in page (TL9).
