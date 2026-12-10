# New sites from the cartridge pass: pager_system

Written for: the engineer who runs the live listener tests, and the operator who signs off the spec.

## Method

1. Extracted every URL cited in the imported cartridge (30 unique). Checked each against the raw files already saved in `context-library/sources/external/pager-wake-rosetta/`. 26 are already saved (S01–S23 and S83301 cover them). Four are not.
2. Searched for the two cartridge gaps: the official channel plugins (Telegram, Discord), and `asyncRewake` behaviour on SessionStart and Stop.

The search results below are snippets. None of the new pages has been fetched or saved yet. Treat them as leads, not evidence, until they are fetched.

## Cartridge URLs not saved

| URL | Status | Why it matters |
|---|---|---|
| `https://github.com/anthropics/claude-agent-sdk-python/tree/main/src/claude_agent_sdk` | Sub-path of S07's repo. Not fetched. | Only if the SDK's hook or session code is needed. Low priority. |
| `https://github.com/anthropics/claude-plugins-official/search?q=telegram|discord|notifications/claude/channel` | Code-search pages; S24–S26 returned a sign-in wall. | Replace with the repo's own pages (below). |
| `https://chatgpt.com/c/REMOVED` | The planning thread that the cartridge quotes. Not a source. | None for the wake path. |

## New sites from search (not saved)

| Site | Snippet says | Why it matters |
|---|---|---|
| claudeissues.com #89960 (asyncRewake blocks session startup, v2.1.246) | `asyncRewake: true` blocks like a sync hook, while `async: true` returns at once. Open, no maintainer reply. | **Direct risk to our listener.** The Stop listener uses `asyncRewake`. If it blocks, a turn could hang at the end. Added as TL33. |
| claudeissues.com #44872 and #44881 (asyncRewake output shown as a raw `<system-reminder>` in the terminal) | Rendering bug. Marked resolved (the snippet says so). | Bears on what the user sees when the listener fires. Check on the installed build (TL33). |
| jsDelivr `@junghanacs/pi-shell-acp` `scripts/raw-async-delivery/README.md` | Wake body must go to **stderr**; stdout is dropped and the model sees "No stderr output". Recommends checking `stop_hook_active`. Names `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` as a re-wake cap. Describes a `FileChanged` + `asyncRewake` "doorbell". | Confirms our stderr choice (R68). The re-wake cap is a new fact to check (TL34). The doorbell pattern is third-party, not official. |
| `tangled.org/oppi.li/claude-code` `utils/hooks/AsyncHookRegistry.ts` | A source dump of the Claude Code code. Unofficial. | Shows how async hooks are registered. Use only to form a question, not as proof of behaviour. |
| claudeissues.com #36802, #36836, #36844 (Telegram plugin: `notifications/claude/channel` not delivered or not shown as `<channel>`) | Closed; the snippets give no fix. | Support for D23: channels are not a v1 wake path. No change needed. |
| Official Telegram plugin setup (channels docs, `--channels plugin:telegram@claude-plugins-official`) | Plugin needs `--channels` at launch on every start. | Same as S11 and D23: start-time only. No change. |

## What changes

- **TL33 (new, priority)**: on the installed build, check that an `asyncRewake` Stop hook does not block turn end or startup. Run it in a scratch chat with the listener and a short timeout. Record the build version (R71).
- **TL34 (new)**: check `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` on the installed build and against the docs, and record its value. It bounds re-wakes, so it matters to R72 and the loop guard.
- **TL32** (SessionStart listener) now also depends on TL33, because #89960 names startup as the risk.
- Fetch #89960, #44872 and #44881 with the web-fetch agent before relying on them. Save the fetched text under `context-library/sources/external/pager-wake-rosetta/` as S27–S29 with the manifest updated, so the spec can cite them.

## What did not change

- No spec requirement changed. The new risks are listed as tasks because each needs a live check.
- D23 (no channels in v1) holds: the Telegram reports are consistent with it.
