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
