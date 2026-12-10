=== PASTE INTO HAIKU ===

Voice_Bot **deploy-fix stage 7 of 8** — VS Code extension. Path: `extensions/hive-voice-bot/src/core.js`, `extension.js`.

D26–D30. Node: run tests from extension dir (`npm test` or paths in `package.json`).

| Turn | Id | Fix target |
|------|-----|------------|
| 1 | **D26** | `fetch` with `AbortSignal.timeout` on bridge client |
| 2 | **D27** | Start approval/editor pollers when `connectionClient()` succeeds even if spawn failed |
| 3 | **D28** | `buildContextSnapshot`: `excluded` for dirty selection; client-side secret filename deny (defense in depth) |
| 4 | **D29** | On approval timeout: dismiss modal / clear `shownRequestId` so no duplicate Approve |
| 5 | **D30** | `followTask` re-read `bridge.json` each poll or on 401 |

**First action:** **D26** — wrap `createBridgeClient` request helper.

CONTINUE: `Deploy-fix: stage 7 of 8`; `Open next` D27…D30 or `stage 8`.

=== END PASTE ===