# Spec review, second strategy: ten loops, pager_system

Written for: the engineer who codes the next pager change, and the operator who signs off the spec.

## Method

Ten loops, two seconds apart. Each loop uses a different check (queue behaviour, test mapping, wording, defaults, states, exit codes, MCP, glossary) and feeds its result to the next. Findings are recorded only with the spec line, the code line or the source window behind them.

## Loops

| Loop | Check | Result |
|---|---|---|
| 1 | US2 (ordered queue) against the operator's request that an agent can queue its next message while it waits | Aligned. R22 (`page` returns at once, repeat allowed) and R26 (depth limit) cover it. No change. |
| 2 | Success criteria to test aliases | Ten of fifteen map cleanly. SC-009 (A14, A15) and SC-012 (A1–A8) map to aliases that appear in tasks only loosely. |
| 3 | Vague wording in requirements | None found. |
| 4 | Defaults table against code `DEFAULTS` | Identical. But the live `hive-pager.toml` sets `ack_within_s = 300` and `repage_every_s = 120`, and the spec does not say the config file overrides the defaults. |
| 5 | Core terms in Key Entities | Slot, page, thread, wake, cursor and runtime adapter are defined. `hop` is used in R39 and never defined. |
| 6 | State names, spec against code | All eight present in both. No gap. |
| 7 | Exit codes | Code: 0 OK, 1 refused, 3 timeout (`EXIT_OK`, `EXIT_REFUSED`, `EXIT_TIMEOUT`). Hook exit 2 is the listener wake (D19). None of this is written in the spec. |
| 8 | MCP error reporting | `call_tool` returns refusals as `{"ok": false, "error": ...}` inside a successful protocol response. `isError` is set only for an unknown tool name. Whether MCP requires `isError` for refusals cannot be checked: the downloaded S21 text has no tools section (the source is incomplete). |
| 9 | Tool names | The seven R19 names match the code. No gap. |
| 10 | Apply | Spec edits and tasks TL26–TL27. |

## Fills

- **Exit contract:** the codes are in `src/hive_planner/pager.py` (lines 67, 1346–1410). The spec should own them, because the wake prompt and the hooks rely on the difference between 1 and 3, and on exit 2 meaning wake.
- **Config precedence:** the live store file, not the defaults table, decides the running values. Record both so a reviewer can see the difference.
- **MCP error convention:** not decidable from our sources. Left as TL26: fetch the MCP tools section, then decide.

## Changes

1. New R73: exit contract for the CLI, the MCP tools and the hooks.
2. New R74: MCP tool results carry the `ok` field; the `isError` rule is open until TL26.
3. Defaults: note that `hive-pager.toml` overrides them, with the live values recorded.
4. Key Entities: `hop` defined.
5. TL26: verify the MCP error convention against the MCP tools spec, which is not in the downloaded S21 text. TL27: map SC-009 and SC-012 to named tests.
