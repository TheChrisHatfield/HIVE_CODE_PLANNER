# Spec review 11: goal fit and second inference pass, pager_system

Written for: the operator who signs off the spec, and the engineer who builds the wake path next.

## Goal being checked

A page wakes an idle, unfocused chat with no arming and no typing. A sender can queue ordered messages. The operator can see and stop a stalled chain.

## What was checked

1. The spec read end to end against that goal (US1–US5, R1–R75, SC-001–SC-015, D1–D37).
2. Code checks: `pager.py` has no `bind` command; slot comes only from `HIVE_PAGER_SLOT`.
3. Source checks in S17 (Claude Code hooks):
   - `asyncRewake` exit 2 wakes an idle session (already in spec).
   - Claude Code still enforces the timeout on `asyncRewake` hooks (no timeout on plain async hooks).
   - Hook events fire in IDE extensions as well as the terminal.
   - `CLAUDE_ENV_FILE` is set by SessionStart (and Setup) hooks and reaches Bash commands. It is not documented as reaching hook processes or MCP tools.
   - A hook's stderr is shown to the model as a system reminder when `asyncRewake` exits 2.

This is one structured pass with source checks. It is not a full ten-loop cascade.

## Findings and what changed

| # | Finding | Where | Change |
|---|---|---|---|
| 1 | R51 said a wake carries an 8 KB body. R40 and R68 say wakes carry no body. | R51 | Now: each page body is at most 8 KB. |
| 2 | SC-002 gave a 2-second target for mid-turn delivery, which contradicts the W4 target of 10 s. | SC-002 | Split: 2 s for W1 and W2; W4 follows SC-001. |
| 3 | `woken_untaken` (R65) was not in the R2 status set, so it looked like an undefined state. | R65 | Marked as derived for display, not a record status. |
| 4 | R56 said the runtime sets `HIVE_PAGER_SLOT` but gave no mechanism. S17 documents `CLAUDE_ENV_FILE` for Bash only. | R56 | Mechanism stated; MCP path left open as TL28. |
| 5 | R68 did not say that the listener's stderr is what the model sees. S17 confirms it. | R68 | Stated. |
| 6 | Goal gap: no requirement or decision says how a chat is bound to a slot. Binding is a hand edit; `pager.py` has no `bind`. | R75 (new), D37 (open) | Requirement added. The choice between a `bind` command and a SessionStart binding is the operator's, so it is recorded as open (TL29). |
| 7 | Goal gap: the primary target (VS Code, agent06) is not in Assumptions. S17 says hook events fire in IDE extensions, but the `asyncRewake` wake there is not documented. | Assumptions | Added, as a live check (TL3, TL13). |
| 8 | Goal gap: the listener lifetime. S17 says the timeout is enforced; the maximum is undocumented. A chat idle past the lifetime loses the wake until its next turn. | Assumptions, D20 | Stated; confirmed by TL31. |
| 9 | Goal gap: no acceptance scenario for a reply waking an idle sender, which is the two-way case the operator wants. | US1 scenario 4 | Added; live test TL30. |

## Still open

- D37: bind command or SessionStart binding (operator choice; TL29).
- TL28: how the MCP tools get the slot.
- TL3, TL6, TL13, TL30, TL31: live runs. Nothing here is proven on this machine yet.
- S1b (Cursor) is still open.

## Checked and not changed

- R2 status set and the `ping` kind (R44) are consistent.
- R33 uses exit code 2 for a CLI usage error. R73 reserves exit 2 for the listener's page. The scopes do not overlap because the listener is a separate script.
- The live config values (300 s, 120 s) still override the Defaults table, as the spec says.
