---
description: Run the hive-loop-kit agnostic loop (pause-cycle work chooser)
---

# Agnostic loop

Read `scripts/trajectory-loop.md` and follow it.

Call the kit script or the Python coordinator. Do not edit `.hive/agnostic-loop/state.json` by hand.

```text
py -3.11 scripts/agnostic_loop.py rewards
py -3.11 scripts/agnostic_loop.py choose --open inspect=1,fill=1 --arm --cycles 1
py -3.11 scripts/agnostic_loop.py begin
py -3.11 scripts/agnostic_loop.py review --note "what this tick did"
py -3.11 scripts/agnostic_loop.py observe --reward fill --hit
py -3.11 scripts/agnostic_loop.py status
```

Same gates: `py -3.11 -m hive_planner agnostic-loop ...`

One tick opens one hook, then pauses (~10 seconds). Exit 2 means the cycle cap is reached.

Replace `.hive/agnostic-loop/catalog.json` to change rewards and hooks. This is not the implementation loop and not a bug hunt. Do not merge, push to trunk, force-push, or deploy.
