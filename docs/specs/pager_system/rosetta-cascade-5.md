# Rosetta cascade, five loops: pager_system (hook mechanics)

Written for: the engineer who codes the next listener change, and the operator who reviews the spec.

## Method

- Each loop ran a fixed query file against the Rosetta, the 29 downloaded sources, and the repo spec and legend. A query closes only when all its terms appear in one 340-character window.
- Each loop's queries came from the previous loop's findings, not from keyword expansion. That is what made this a cascade rather than a repeat.
- Two-second pause between loops. Every hit was read before it counted.

## Cascade

| Loop | Focus | Queries | Answered | What it changed |
|---|---|---|---|---|
| 1 | Hook behaviour the spec depends on | 7 | 7 | Found the settings-file rules, the duplicate-handler rule, and that async hooks are killed at teardown in `-p` mode. Pointed at Stop exit code 2 and VS Code. |
| 2 | Follow-ups from loop 1 | 5 | 3 | Found that the gitignore rule applies only to files Claude Code itself saves. The Stop-row lookup missed; loop 3 answered it. |
| 3 | Narrower terms | 5 | 5 | Stop exit code 2 blocks: "sends Claude back to keep working". VS Code support is documented only for the injected-command feature. `${CLAUDE_PROJECT_DIR}` is a documented path variable. |
| 4 | Teardown and environment | 4 | 4 | Interactive teardown is not documented (only `-p` mode is). Hooks inherit Claude Code's environment. |
| 5 | Exec form and env persistence | 4 | 4 | Exec form spawns the program with an argument list and no shell. `CLAUDE_ENV_FILE` reaches Claude's shell commands, not hook processes, so it is not a binding route. Timeouts are in seconds. |

## Verified on this machine

- Exec form spawn without a shell: `subprocess.run(["py", "-3.11", <script>, "agent06"])` with a JSON payload on stdin exits 0 with no output for an unbound session.
- The settings file is now in exec form with the absolute script path.
- `.claude/settings.local.json` is now listed in `.gitignore` (line 75). `git check-ignore` confirms it.

## Decisions (new, to be written into the spec)

- **D30**: the listener hook runs in exec form (`command: py`, `args: [-3.11, <script>, agent06]`). Reason: exec form involves no shell, which removes the Windows quoting and PowerShell failure mode noted in R70 and D27. D27's "keep shell form" is superseded for this hook.
- **D31**: the hook path is absolute, not `${CLAUDE_PROJECT_DIR}`. Reason: Python exits with code 2 for a missing script, and under `asyncRewake` exit 2 wakes the chat. An unexpanded variable would therefore wake an idle chat with an error on every turn.
- **D32**: `.claude/settings.local.json` is in `.gitignore`. Reason: Claude Code auto-ignores only files it saves itself, and ours is hand-written.
- **D33**: the listener is never registered as a synchronous Stop hook. Exit 2 from a synchronous Stop hook sends Claude back to work, which would block the turn from ending. The `asyncRewake` flag must always be set with the listener.

## Still open (no source answers these)

- Whether hook configuration applies to the VS Code extension in general (only one feature is documented for it). TL13 covers this on the live run.
- Whether an `asyncRewake` listener is killed when an interactive session closes. The docs cover only `-p` teardown. R69 is the safeguard, and TL6 tests it.
- The hook timeout maximum (TL6).
