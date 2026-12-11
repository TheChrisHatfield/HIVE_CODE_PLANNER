# Editor and agent support for Controls Execute

Checked 2026-12-10 against official docs and, where noted, source code. These products change quickly: recheck before relying on a row. "Unconfirmed" means no official source was found.

## What Execute does today

| Target | Listed in the Chat list | How the command arrives | Tested |
| --- | --- | --- | --- |
| Claude Code chat (VS Code, Cursor, terminal) | By tab title | Operator page; the Stop hook wakes the chat | Automated, with a real listener |
| Claude Code inside Zed (ACP) | Unconfirmed | Same, if the session is registered | No |
| Any agent that joined the pager | By slot | Page in its inbox; read when it checks | Automated |
| VS Code chat | "New VS Code chat" | `code chat --reuse-window --mode agent "<text>"` | Command built and checked with a stand-in; not run against VS Code |
| Cursor chat | "New Cursor chat" | `cursor://anysphere.cursor-deeplink/prompt?text=` (fills in; the user presses Enter) | Stand-in only |
| Zed agent | "New Zed chat" | `zed://agent?prompt=` (fills in; the user presses Enter) | Stand-in only |
| Anything else | "Copy the command" | Clipboard | Automated |

Code: `launcher/claude_chat_delivery.py` (pager routes), `launcher/ide_targets.py` (editor fallbacks; one `IDES` entry per editor).

## Findings by product

None of these documents a way for an outside program to write into a chat panel that is already open, except where stated.

| Product | List chats | Send | End-of-reply hook that can add a follow-up | Project MCP file |
| --- | --- | --- | --- | --- |
| VS Code / Copilot | No public API | `code chat "<prompt>"` opens a chat; whether it submits is unconfirmed. `vscode://agents/new?prompt=` only fills in | `.github/hooks/*.json`, `agentStop` (preview); also reads `.claude/settings.json` | `.mcp.json` (`mcpServers`); older `.vscode/mcp.json` (`servers`) |
| Cursor | No API for IDE chats | Deep link, fills in only | `.cursor/hooks.json`, `stop` returns `followup_message` | `.cursor/mcp.json` |
| Zed | No CLI or API found | `zed://agent?prompt=`, fills in only | Claude Agent over ACP loads `.claude/settings.local.json` hooks (from source) | `context_servers` in Zed settings |
| JetBrains AI Assistant | No API found | None found | Unconfirmed | Set in the UI |
| Junie CLI | Own sessions | `junie --prompt "<text>"` starts a new session and submits | Stop hook (not in ACP mode) | `.junie/mcp/mcp.json` |
| Codex CLI | `codex app-server`, `thread/list` by `cwd` | `codex queue --thread <id> --message "<text>"` into an existing session (daemon is experimental) | `.codex/hooks.json`, `Stop` returns `decision: block` | `.codex/config.toml` |
| Devin Desktop (was Windsurf) | `devin list --format json` | No way into the open window found | `.devin/hooks.v1.json`, `Stop` | `.devin/mcp_config.json` |
| Gemini CLI | `gemini --list-sessions` | `--resume` runs separately | `.gemini/settings.json`, `AfterAgent` | `.gemini/settings.json` |
| GitHub Copilot CLI | `~/.copilot/session-state/` | `--resume=<id> -p` runs separately | `agentStop` | Unconfirmed |
| opencode | HTTP `GET /api/session?directory=` | HTTP `POST /api/session/{id}/prompt` | Not checked | Not checked |

## Workspaces and projects (Add link, Open in IDE)

Checked 2026-12-11. Code: `src/hive_planner/launcher/ide_projects.py`.

| IDE | A project is | Recent list on Windows | Opened with | Basis |
|-----|--------------|------------------------|-------------|-------|
| Cursor | folder or `.code-workspace` | `%APPDATA%\Cursor\User\globalStorage\state.vscdb`, key `history.recentlyOpenedPathsList` | `Cursor.exe cli.js --classic <path>` | seen on a real install |
| VS Code | folder or `.code-workspace` | `%USERPROFILE%\.vscode-shared\sharedStorage\state.vscdb`, same key (older: under `%APPDATA%\Code`) | `Code.exe <path>` | seen on a real install; command from VS Code docs |
| Windsurf, VSCodium, VS Code Insiders | same | `%APPDATA%\<name>\User\globalStorage\state.vscdb` | `<program> <path>` | assumed from the shared VS Code base; not seen |
| Zed | one or more folders | `%LOCALAPPDATA%\Zed\db\0-stable\db.sqlite`, table `workspaces`, column `paths` (one per line) | `zed <folder>...` | seen on a real install; command from Zed docs |
| Visual Studio | `.sln`, `.slnx`, or folder | `%LOCALAPPDATA%\Microsoft\VisualStudio\<instance>\ApplicationPrivateSettings.xml`, collection `CodeContainers.Offline` (JSON) | `devenv.exe <path>`, program found with `vswhere` | format from the PowerToys Run plugin source; opening a folder not in the devenv docs |
| JetBrains | folder (`.idea` inside); Rider also solutions | `%APPDATA%\JetBrains\<product><version>\options\recentProjects.xml` (Rider `recentSolutions.xml`), `additionalInfo` map keys | `<product>64.exe <path>` | map from IntelliJ source; XML nesting and Rider file name not confirmed on a real install |
| Sublime Text | folder or `.sublime-project` | not read | `subl --project <file>` or `subl <folder>` | command from Sublime docs |

Not yet tried on a real install: opening a project in any IDE from Hive other than through the tests, and reading the Visual Studio, JetBrains, Windsurf and VSCodium lists.

Not covered: Eclipse (a workspace holds many projects), Xcode (macOS only), terminal editors.

Sources: <https://code.visualstudio.com/docs/configure/command-line>, <https://zed.dev/docs/reference/cli>, <https://zed.dev/docs/workspace-persistence>, <https://learn.microsoft.com/en-us/visualstudio/ide/reference/devenv-command-line-switches>, <https://github.com/davidegiacometti/PowerToys-Run-VisualStudio>, <https://www.jetbrains.com/help/idea/opening-files-from-command-line.html>, <https://github.com/JetBrains/intellij-community>, <https://www.sublimetext.com/docs/command_line.html>.

## Rules, commands and MCP (Settings → Agent access)

Checked 2026-12-11. Code: `launcher/ide_agent_files.py`, `launcher/mcp_servers.py`.

| Agent | MCP file and key | Rules | Commands |
|-------|------------------|-------|----------|
| VS Code | `.vscode/mcp.json`, `servers`, `"type": "stdio"` | `.github/instructions/*.instructions.md` (`applyTo`) | `.github/prompts/*.prompt.md` |
| Visual Studio | same file (one of the places it looks) | same; plus a rule naming `AGENTS.md` | same |
| Claude Code | `.mcp.json`, `mcpServers` | `.claude/rules/*.md` (`paths`) | `.claude/commands/*.md` |
| Windsurf / Devin | `.devin/mcp_config.json`, `mcpServers` | `.devin/rules/*.md` (`trigger`) | `.devin/skills/<name>/SKILL.md` |
| Junie | `.junie/mcp/mcp.json`, `mcpServers` | `.junie/rules/*.md` (always-on rules only) | `.junie/commands/*.md` |
| Zed | `.zed/settings.json`, `context_servers` | reads `AGENTS.md` | none |

- Zed uses the first instruction file it finds, and `.github/copilot-instructions.md` comes before `AGENTS.md`. Hive never creates it.
- VS Code documents `.vscode/mcp.json` and prompt files under its older "Local" harness, which it says will be removed in February 2027. The replacements are `.mcp.json` and agent skills. Revisit before then.
- Zed's project path `.zed/settings.json` rests on its settings struct and common use; the MCP page names only the user settings file.
- Not tried: no agent above has loaded these files from a Hive project yet. The tests check the files, not the agent.

Not done: automatic hooks (memory saving, bug-hunt continue) stay Cursor-only; JetBrains AI Assistant has no project file.

Sources: <https://code.visualstudio.com/docs/agent-customization/mcp-servers>, <https://code.visualstudio.com/docs/agent-customization/custom-instructions>, <https://code.visualstudio.com/docs/agent-customization/prompt-files>, <https://learn.microsoft.com/en-us/visualstudio/ide/mcp-servers>, <https://learn.microsoft.com/en-us/visualstudio/ide/copilot-chat-context>, <https://code.claude.com/docs/en/mcp>, <https://code.claude.com/docs/en/memory>, <https://zed.dev/docs/ai/mcp>, <https://zed.dev/docs/ai/instructions>, <https://junie.jetbrains.com/docs/junie-cli-mcp-configuration.html>, <https://junie.jetbrains.com/docs/guidelines-and-memory.html>, <https://docs.devin.ai/desktop/cascade/mcp>, <https://docs.devin.ai/desktop/cascade/agents-md>.

## Next candidates

1. **Codex**: `codex queue` is the only documented send into an existing session. Needs Codex installed to build and test.
2. **Stop hooks for Cursor, VS Code, Codex**: each can pick up a waiting page when a reply ends, so those chats could be listed and fed like Claude Code chats. None of them can wake a chat that is already idle.
3. **Claude Code inside Zed**: try one Execute from a Zed Claude thread.

## Sources

- VS Code: https://code.visualstudio.com/docs/configure/command-line , https://docs.github.com/en/copilot/reference/hooks-reference
- Cursor: https://cursor.com/docs (deeplinks, hooks, MCP pages)
- Zed: https://zed.dev/docs/reference/cli , https://zed.dev/docs/ai/external-agents , https://github.com/zed-industries/zed (`open_listener.rs`, `thread_view.rs`)
- JetBrains: https://www.jetbrains.com/help/ai-assistant/acp.html , https://junie.jetbrains.com/docs/parameters.html
- Codex: https://learn.chatgpt.com/docs/developer-commands?surface=cli , https://learn.chatgpt.com/docs/hooks
- Devin: https://docs.devin.ai/cli/reference/commands
- Gemini: https://geminicli.com/docs/hooks/reference/
- opencode: https://opencode.ai/docs/build/api
