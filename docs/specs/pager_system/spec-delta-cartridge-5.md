# Cartridge and sources delta, five inference steps: pager_system

Written for: the engineer who builds the wake path, and the operator who signs off the spec.

## Method

Five steps, run in one pass with no pause between steps. Each step has one job. Each finding names the cartridge hook or source and the spec line it touches.

| Step | Job | Output |
|---|---|---|
| 1 | Inventory: which cartridge hooks our docs never cite | Three hooks uncited: `execution.message_consumption`, `execution.common_patterns`, `execution.normal_input_flow`. Several others are cited once. |
| 2 | Read the uncited and once-cited hooks in the cartridge | The cartridge separates four operations that the spec treats as one (below). It also gives a nine-pattern table. |
| 3 | Check the sources for the claims that would change the design | S17 (hooks): `asyncRewake` is not limited to Stop in the docs; SessionStart runs at start and resume; the stderr table is in conflict for SessionStart. |
| 4 | Cross-check against the spec for contradictions and overloaded terms | "Delivered" means four things in the spec. D19's limit (one turn before a restarted chat can be woken) is open to an alternative. |
| 5 | Synthesize: new insights, actions, and what is not changed | Items 1–4 below, with the actions. |

## Step 2 detail: the four operations

The cartridge's `execution.message_consumption` says receipt and execution are separate operations. Its sources (Codex App Server, Anthropic SDK) show:

- **Receive**: the data reaches the system.
- **Insert**: the data is added to the context without starting a turn. Codex calls this thread insertion.
- **Schedule**: the data is queued behind the current work.
- **Initiate inference**: a turn starts.

Codex also has `turn/steer`, which adds input to an active turn. The cartridge's sources do not show a Claude Code equivalent. This supports SC-002: a page arriving mid-turn waits for the turn boundary, because no steer operation is documented.

The spec's word "delivered" is used for receive, insert and wake in different places. For example, US1 says a page is "delivered at the end of that turn" (insert), while R5 says `wait` returns it (insert, with cursor movement) and R65 says a wake fires (initiate).

The cartridge's `execution.common_patterns` table lists nine patterns. Eight map to spec lines already (persistent listener to W4, session addressability to R75 and D19, queue consumption to R5, adapter pattern to R42, and so on). The one with no spec line is **lifecycle management: preserve activation availability**. It maps to the listener's lifetime (D20, TL31) and is not yet a requirement.

## Step 3 detail: source checks

1. **asyncRewake is not limited to Stop.** The field table defines it for command hooks with no event restriction (S17). The "no effect on these hooks" lists in S17 belong to the field above them (the output-control fields), not to `asyncRewake`. I found no event restriction for `asyncRewake` in the docs.
2. **SessionStart fires at start and at resume.** S17 says SessionStart runs "at launch, including with `--continue` or `--resume`", before the MCP servers are available to hooks.
3. **The docs conflict on SessionStart stderr.** The per-event table says SessionStart "shows stderr to user only". The `asyncRewake` field definition says the hook's stderr "is shown to Claude as a system reminder". The two may apply to different cases, and the docs do not say which wins for an `asyncRewake` SessionStart hook.
4. **`onFailure`** (v2.1.295 and later) sets whether the triggering action goes ahead when a hook fails. It does not change exit 2, which is a wake, so it does not help the listener's launch-error case. D31 (absolute path) stays the fix.

## Step 4 detail: contradictions and overloaded terms

- **"Delivered"** has four meanings (see step 2). The spec needs one glossary entry for each.
- **D19's limit**: a freshly restarted chat needs one turn before W4 can wake it. Step 3 finds a possible way to remove it: a SessionStart hook that starts the listener at launch. Whether its exit-2 wake reaches the model depends on the stderr conflict, so this is unproven.
- **D20(2)** states the Stop hook is "the only documented idle wake". Step 3 shows the field is general. The claim should say "the only documented idle wake, for a Stop hook".

## Step 5 synthesis: insights and actions

| # | Insight | Action in this change |
|---|---|---|
| 1 | Receive, insert, schedule and initiate are four operations. The spec overloads "delivered". | Glossary entry added to Key Entities: each term defined. |
| 2 | A SessionStart listener could remove the one-turn limit. Its stderr behaviour is in conflict in the docs. | TL32 added: live test of a SessionStart `asyncRewake` listener, checking exit-2 wake and whether the page text reaches the model. D19's limit stays until TL32 passes. |
| 3 | The lifecycle-management pattern has no requirement. | Covered by TL31 (listener lifetime). No new requirement, to avoid duplicating R66. |
| 4 | No steer operation is documented for Claude Code. Mid-turn delivery is therefore turn-boundary only. | Unchanged. SC-002 already states this. |

## Not changed, and why

- No change to the wake path. Insight 2 needs the live test first.
- No change to D20's "only documented" claim. It is accurate enough for the Stop case and is noted here.
- The uncited hooks were checked and do not add a requirement beyond the ones above.

## Sources checked

- Cartridge: `context-library/sources/imported/PAGER_WAKE_CARTRIDGE-2.md`, the hook blocks `execution.message_consumption`, `execution.common_patterns`, `execution.insertion_point`.
- Sources: S17 (`context-library/sources/external/pager-wake-rosetta/S17-claude-code-hooks.txt`), the field table, the per-event stderr table, the async section.
