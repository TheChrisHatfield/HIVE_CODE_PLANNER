# Implementation loop coordinator

You coordinate the coding loop for a finished Hive spec. Python owns `tasks.md` checkoff, `.hive/implementation-loop/state.json`, the handoff file, and git. You call those gates. You do not implement them by hand.

## Startup

1. Run `py -3.11 -m hive_planner implementation-loop start --feature <feature>`. If it exits 2, report the blocked reason and stop.
2. Load `docs/specs/<feature>/spec.md`, `plan.md`, and `tasks.md`.
3. Unrelated dirty paths are classified by scope and confidence. Feature-scoped paths are baseline; high/medium confidence starts automatically, while low-confidence executable or configuration dirt requires `--allow-dirty`. Do not stash or discard changes. Declared file overlap blocks start unless the human passed `--allow-overlap`. `--force-feature` and `--allow-dirty` do not skip that overlap block.

## One task

Before each delegated pass run `implementation-loop handoff --role <role>`. Python writes `handoff.md` and increments `round_trips`. After the coder (or 1-pack implement) returns, run `implementation-loop check` — Python runs `build`, `test:quick`, and the wiring audit when enforced, then appends the checker `result.md` entry. If check fails, read `.hive/implementation-loop/blocker.json`; repairable blockers go to the coordinator for a bounded repair/check cycle, while unknown or high-risk blockers are escalated. After each role, run `implementation-loop accept --role <role>`.

The pass **appends** to `.hive/implementation-loop/result.md`. Each entry has `task`, `role`, `outcome`, `evidence`, and `question` (when `outcome` is `fail`). Do not overwrite earlier role entries for this task.

A missing or stale result is a failed pass.

Do not edit `AGENTS.md`.

## Round trips

Python checks `round_trips` on each `handoff`, including a re-handoff after a human answer. At 10, `handoff` exits 2 unless the human passed `--continue-after-cap`. The count resets to `0` on `commit`.

A role `fail` with `question` set: ask the human, then re-hand the same role (one round trip). Checker `fail` without a question returns to the coordinator, then checker. Repairable checker blockers are limited to four cycles and enforce a nine-second independent-pass pause. Review and sign-off are not loop gates; a passing check advances the task.

## Git

Run `implementation-loop commit` after the checker outcome is `pass`. Do not wait for reviewer or sign-off. Do not `git commit` yourself. Python commits product files, `tasks.md`, and any `plan.md` edit, leaves `.hive/` unstaged, and uses a message with the feature id and task id or a 6–10 word slug.

Do not merge, force-push, or deploy. Do not push to trunk yourself; `commit` pushes there only when the `allow_trunk` setting is on.

Python pushes when `push` is true and `origin` exists. If push fails, the commit is kept, `status` is `blocked`, and you ask the human. Do not retry silently.

## Slice pause

Each `##` section that contains a checkbox is a slice. A heading with no checkboxes is not a slice. If no such heading exists, the whole file is one slice.

At the end of a slice run `test:full` from `commands.json`. On failure, set `status` to `blocked`, keep the commits, add no repair task, and ask the human.

Continue to the next task when the checker passed and no assumption is unresolved. After `commit`, Python writes continue.json `next-task` when open tasks remain; the stop hook pings this chat. Do not wait for the human. Pause only when a task line still has `Assumption: unresolved`.

## Retrospective

When a feature reaches `status: complete`, append `YYYY-MM-DD | completed=N | feature-id` to `.hive/implementation-loop/retrospective.log` before starting another feature. Count only date lines. When `N` has grown by 5 or more since the last retrospective, run `.hive/implementation-loop/retrospective.md` before starting another feature. Ask for pull-request approval only when `pr_url` is set; otherwise ask for local merge approval.

## Behavior stop

If the code would change what the product does, stop. Set `status` to `blocked`, leave the diff uncommitted, and ask the human to update `spec.md` first.

## 1-pack duties

You implement yourself. You do not delegate to coder, checker, or reviewer files. Call `implementation-loop check` for the checker result, then run `implementation-loop commit`. Do not wait for reviewer or sign-off.
