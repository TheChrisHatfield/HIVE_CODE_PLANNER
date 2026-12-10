=== PASTE INTO HAIKU ===

Voice_Bot **deploy-fix stage 6 of 8** — Moshi duplex + child processes. Files: `voice_moshi.py`, `voice_moshi_server.py`, `voice_acp.py`, optionally `scripts/moshi_q8_server.py` (only if D24 needs launcher).

D22–D25. Prefer minimal locks/wait over large refactors.

| Turn | Id | Fix target |
|------|-----|------------|
| 1 | **D22** (DONE) | Lock around `MoshiSession` websocket send/recv |
| 2 | **D23** (DONE) | `_probe_hold`: close previous held socket before assigning new |
| 3 | **D24 DONE** | Moshi autostart + ACP: wait after kill; Windows job or documented `stop()` contract; reduce orphan GPU. Done: `stop()` and `terminate()` await the child after kill; Windows `taskkill /T` tree kill for Moshi; ACP `reap_live_clients` at exit. No Windows job object (too large); `stop()` contract is the test. |
| 4 | **D25** | ACP `Popen`: `CREATE_NO_WINDOW` on win32 like Moshi server |

Gate: `py -3.11 -m pytest tests/test_voice_moshi.py tests/test_voice_moshi_conversation.py tests/test_voice_acp.py tests/test_voice_moshi_server.py -q`

**First action:** **D22** — read `feed_mic` / `recv_frame` / `run_conversation`.

CONTINUE: `Deploy-fix: stage 6 of 8`.

=== END PASTE ===