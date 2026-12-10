=== PASTE INTO HAIKU ===

Voice_Bot **deploy-fix stage 3 of 8** — bridge trust (`voice_bridge.py`). Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

D11–D14 in deploy-review handoff. One D-id per turn.

| Turn | Id | Fix target |
|------|-----|------------|
| 1 | **D11** | `bridge_is_live`: pin loopback host + minimal HTTP/auth probe; clear stale `bridge.json`/token when dead |
| 2 | **D12** | Map `queue_full` → HTTP **429** in `_runner_refusal` |
| 3 | **D13** | `VoiceBridge.start()` align with `start_bridge` live gate or document single entry |
| 4 | **D14** | Cap unauthenticated body drain (optional if time: reject early without 1MiB read) |

Gate: `py -3.11 -m pytest tests/test_voice_bot_bridge.py tests/test_voice_bot_bridge_cli.py -q`

**First action:** **D11** — read `bridge_is_live`, `run_turn_via_bridge`, `start_bridge`.

CONTINUE: `Deploy-fix: stage 3 of 8`; `Open next` D12…D14 or `stage 4`.

=== END PASTE ===