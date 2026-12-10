# Trajectory loop contract

Shared procedure for every reward in `scripts/agnostic_loop.py`. `scripts/trajectory_remap.py` starts that same script. The reward-specific job is in the command that pointed here. Reward tables are `.hive/agnostic-loop/catalog.json`.

## Start

1. Read `.hive/agnostic-loop/state.json`.
2. If `status` is `running`, review that open hook under its current rule and stop the turn. Do not arm and do not begin a second cycle.
3. If `status` is `paused`, `reward` is already the requested reward, and `completed` is below `max_cycles`, do not arm. Begin the next hook.
4. Otherwise arm a new sequence, then begin its first hook in the same turn:

```
py -3.11 scripts/agnostic_loop.py arm --reward REWARD --cycles 30
py -3.11 scripts/agnostic_loop.py begin
```

`arm` refuses a running cycle. It sets the cap to the current completed count plus 30 and returns the cursor to the first hook of that reward.

## One tick

Do only the open hook's job. Then:

```
py -3.11 scripts/agnostic_loop.py review --note "..."
```

Exit 2 and sequence complete mean the cap is reached. That is success. `next_hook` is null. Do not arm another sequence and do not start a sleeper.

If several wake notifications arrive in one turn, run one cycle. Ignore a late tick from a sleeper that has already been replaced.

## Wake

After review, if the sleeper has exited and `completed` is below `max_cycles`, start the remaining waits. Do not start a second sleeper while one is running.

```
1..REMAINING | ForEach-Object { Start-Sleep -Seconds 10; Write-Output "AGENT_LOOP_TICK_REWARD $_" }
```

`REMAINING` is `max_cycles - completed`. Notify on `AGENT_LOOP_TICK_REWARD`, debounce 10000, and do not wait for the sleeper to finish.

## Bounds

Do not commit unless the same message asked for a commit. End the user-facing reply with a short plain-language footnote (`skills/lay-footnote/SKILL.md`). Do not write that footnote into AGENTS.md.
