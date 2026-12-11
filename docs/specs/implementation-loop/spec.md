# Spec: implementation-loop

**Hook:** `spec.flow`, `workflow.tools`, `integration.cl_spec`, `integration.wiring_audit`  
**Status:** implemented  
**Created:** 2026-10-25  
**Delta:** [implementation-loop.md](../../delta/20_micro/implementation-loop.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Before implementing, load the hook map — do not jump straight into requirements.

1. [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) — hook `planning.rosetta`
2. Follow **UNLOCKS**: `spec.flow`, `workflow.tools`, `integration.cl_spec`, `change.validation`
3. This feature — hook `spec.flow`:
   - **Feature id:** `implementation-loop`
   - Delta micro: [`implementation-loop.md`](../../delta/20_micro/implementation-loop.md)
   - Plan: [`plan.md`](./plan.md)
   - Tasks: [`tasks.md`](./tasks.md)

## What

Hive Planner already produces the specification: `spec.md`, `plan.md`, and `tasks.md`. This feature installs a Cursor coding loop that starts only after those files exist and implements that task list one task at a time.

The loop is adapted from [microsoft/agentic-loops](https://github.com/microsoft/agentic-loops) (MIT, copyright Mr. Das, 2026). Hive keeps Spec Kit as the specification stage. The loop is the execution stage. Each role is a separate agent pass. Git state, the task file, and a handoff file carry the work between passes.

The Python CLI installs the loop, reports whether a feature is ready, and enforces coordinator gates (`start`, `handoff`, `check`, `accept`, `commit`). It does not implement the feature and does not write reviewer judgments. `check` runs the checker infrastructure (R10).

## Layers

| Layer | This feature |
|-------|----------------|
| Holistic | Coding agents implement finished specs with less drift. Spec Kit stays the behavioral contract. |
| Macro | Agent loader gains an opt-in execution loop after Spec Kit. Unified handoff and bug hunt stay in place. |
| Micro | Install role prompts, a chat start rule, a readiness gate, and a retrospective that proposes memory updates. |

## User Scenarios & Testing

### US1 — Install and readiness (P1)

A person enables the loop on a Hive project, picks a pack, and can see whether a named feature is ready to code.

**Independent test:** install into a temp project and run status. Ready means R1: project profile, spec, plan, tasks, micro brief, one open task, pack, non-trunk branch, and non-empty `build`, `test:quick`, and `test:full`. A feature missing `tasks.md` is blocked. All boxes checked with the other inputs present is `status: complete` and exit 0.

### US2 — One task, several passes (P1)

After the start phrase, the coordinator gives one open task to the coder, then the checker. Each returns before the next starts. The coordinator commits after the checker passes. Review is outside the loop.

**Independent test:** installed 4-pack command and role files describe that order, the handoff file, the 10-pass cap, and commit ownership. `check` writes a checker `result.md` entry from `build` / `test:quick`. Status tracks round trips in `state.json`.

### US3 — Solo pack (P2)

A 1-pack uses one coordinator pass that designs nothing new, implements the task, runs the gates, and commits. Lane separation is waived only in that pack.

**Independent test:** a 1-pack install names only the coordinator as the executing role and still forbids merge and deploy.

### US4 — Learning between features (P2)

Every five completed features, the loop proposes durable lessons. The human approves them before they are written. Operational notes go through Continual Learning. Behavioral notes go to the spec.

**Independent test:** retrospective text states the count of five, the proposal file, and the ban on editing `AGENTS.md` inside a coding task.

### US5 — Start from chat or Home (P2)

Saying the start phrase in a project chat starts the loop in that turn. Home **Loop controls** opens the Controls tab. After install, Controls **Run** (Status / Start / Handoff / Check / Accept / Commit) calls the same Python coordinator gates as the CLI, so the user can click or type. Project init does not install it unless a pack is passed.

**Independent test:** trigger matcher, Home install call, Home gate wrappers call the same coordinator functions as the CLI, and init without a pack leaves the loop files absent.

### US6 — Python strict coordinator (P1)

The agent must not commit, increment round trips, or write the handoff by hand. Python owns those gates and the checker command (`check`). Cursor still implements. Review is outside the loop.

**Independent test:** `start` blocks unrelated dirty paths; `handoff` stops at 10 round trips; `commit` refuses without checker `pass` (4-pack: that pass must follow the last coder); a valid commit checks the task box and leaves `.hive/implementation-loop/` unstaged.

## Requirements

### R1 — Ready to code

`assess_implementation_readiness(root, feature)` blocks when any of these is missing or false:

- `.hive/project.json` exists (Hive project profile).
- `docs/specs/<feature>/spec.md`, `plan.md`, and `tasks.md` exist.
- `docs/delta/20_micro/<feature>.md` exists.
- `tasks.md` contains at least one unchecked task (`- [ ]`).
- `.hive/implementation-loop/commands.json` has non-empty `build`, `test:quick`, and `test:full`.
- The current Git branch is not trunk, unless `allow_trunk` is on (R5).
- Pack is `1-pack` or `4-pack`.
- The feature id is one of the `**feature-id**` names under `## Active feature` in `AGENTS.md`. More than one name may be listed. A listed name is active. A name that is not listed blocks readiness. Same-file plan targets still block `start` unless `--allow-overlap` is set. `--force-feature` does not set it.

Trunk is `git symbolic-ref --short refs/remotes/origin/HEAD` when that ref exists. Strip a leading `origin/` so `origin/main` matches branch `main`. Otherwise trunk is `main` if that branch exists, else `master`.

Status exit code is `0` when ready **or** when the feature is `complete` (every box checked and the other R1 files exist). Exit `2` when blocked. The blocked message names each missing piece. The command does not create spec, plan, or tasks. Status JSON includes `round_trips`, `current_task`, `pack`, `pr_url`, and `state_status` from `state.json` when that file exists.

Install is allowed on trunk. Readiness still blocks on trunk unless `allow_trunk` is on.

A Hive project whose `pyproject` or `ci-check` entry point is present may record `py -3.11 -m pytest` as `test:quick` and `py -3.11 -m hive_planner ci-check` as `test:full` during install. Any required command that cannot be read from CI, `pyproject`, Make, Task, or package scripts stays empty. Empty required commands block readiness. The installer does not invent a command.

### R2 — Install

`hive_planner implementation-loop install --pack {1-pack|4-pack}` writes, under `--root`:

| Path | Role |
|------|------|
| `.cursor/commands/implementation-loop.md` | Loop script the chat runs |
| `.cursor/rules/implementation-loop.mdc` | Always-on start rule |
| `.hive/implementation-loop/roles/coordinator.md` | Coordinator pass |
| `.hive/implementation-loop/roles/coder.md` | Coder pass (4-pack) |
| `.hive/implementation-loop/roles/checker.md` | Checker pass (4-pack) |
| `.hive/implementation-loop/roles/reviewer.md` | Reviewer pass (4-pack) |
| `.hive/implementation-loop/retrospective.md` | Learning pass |
| `.hive/implementation-loop/NOTICE` | MIT notice for the adapted source |
| `.hive/implementation-loop/commands.json` | Gate commands, created only if absent |
| `.hive/implementation-loop/state.json` | Loop state, created only if absent |
| `.hive/implementation-loop/retrospective.log` | Learning log, created only if absent |

`--print` prints the coordinator script and writes nothing.

`--pack` is required. There is no default pack.

Install does not edit `AGENTS.md`, `docs/specs/`, Delta docs, or `.github/copilot-instructions.md`.

Reinstall of the same pack refreshes prompts (including `retrospective.md` and role files), the command, and the rule. It keeps `state.json`, `retrospective.log`, and an existing handoff or result file. It fills only **empty** `commands.json` strings from discovery. It never clears a human-set command value.

Reinstall with a different pack exits with an error unless `--force-pack` is set.

`init_project` installs these files only when `--implementation-loop-pack` is `1-pack` or `4-pack`. Omitted means the loop is not installed.

The NOTICE names the MIT license, copyright Mr. Das 2026, and `https://github.com/microsoft/agentic-loops`.

### R3 — Roles and passes

A 4-pack has coder, check, and commit. A 1-pack has one pass, the coordinator, which implements, checks, and commits. Review is outside the loop.

| Pass | May edit product code | May commit | Must do |
|------|----------------------|------------|---------|
| Coordinator | Only in 1-pack | Yes, after gates pass | Own `tasks.md` checkoff, `state.json`, handoff, and git |
| Coder | Yes | No | Implement the single task named in the handoff |
| Checker | No | No | Run `test:quick` and the wiring audit. On failure, report it |
| Reviewer | No | No | Compare the diff to `spec.md` and `plan.md` |

Delegated passes return to the coordinator. They do not start other passes.

The coordinator writes `.hive/implementation-loop/handoff.md` before each delegated pass. Fields: feature, task (id if present, else the checkbox line text plus its `##` heading), role, repo root, and the spec/plan/tasks paths.

`result.md` is a list of role outcomes for the **current** task. Each entry has `task`, `role`, `outcome`, `evidence`, and `question` when `outcome` is `fail`. A later pass **appends**. It does not overwrite. The coordinator replaces `result.md` when the next task's handoff is written, and when a new feature's first handoff is written. The coordinator accepts a pass only when an entry for that task and role exists with `pass`, `fail`, or `needs-sign-off`. A missing result is a failed pass.

Python `implementation-loop check` is the checker infrastructure: it runs `build` and `test:quick` from `commands.json`, then the wiring audit when that project enforces it, and **appends** a checker `result.md` entry. Cursor still implements. Bug hunt stays a separate loop. The 1-pack coordinator does not write `coder.md`, `checker.md`, or `reviewer.md`; it calls `check` for the checker result, then `commit`. It does not write a reviewer entry as a loop gate.

A role with a blocking question returns `fail` with `question` set. The coordinator asks the human, then re-hands the same role. That re-handoff counts as one round trip. The 10-pass cap is checked **before every** delegation, including a re-handoff. Checker `fail` without `question` returns to the coder, then checker. Review and `needs-sign-off` are not loop gates. A passing check is what advances the task.

Order for each open task in a 4-pack:

1. Coder implements and leaves the work uncommitted.
2. Checker runs via `implementation-loop check` (Home **Loop check**). On fail, the coder runs again. Repeat until the checker passes.
3. Coordinator updates the task, resets the round-trip count, commits, and pushes only as R5 allows. Review is outside this loop.

One round trip is one delegation plus its return, including a clarification handoff. `state.json` field `round_trips` increments on each one. At 10, the coordinator stops and asks the human before another pass. A new chat reads `state.json` and continues the count. The count resets to `0` only when the task is committed and the next task begins.

The coder records assumptions on that task in `tasks.md`. The coordinator is the only pass that checks the task box, and only after the checker result is `pass`.

### R4 — What may change during a task

| Kind of change | Where it goes |
|----------------|---------------|
| What the product must do | Stop. The human updates `spec.md` before coding continues. |
| Build approach only | `plan.md`, in the reviewer or coordinator pass, after the reviewer names the change. |
| Task order only | `tasks.md` |
| How to run or check the project | Retrospective candidates, not during the task |
| Lesson for one role | That role file, only after retrospective approval |

The loop does not run Spec Kit `/specify`, `/plan`, or `/tasks`. If those files are missing, status blocks and the script tells the human to finish specification first.

### R5 — Git

The coordinator commits on the current branch after a task passes. That branch must not be trunk unless `allow_trunk` is on. The message is `implementation-loop <feature> <task-id-or-slug>`.

Commit the task's product files, `tasks.md`, and any approved `plan.md` edit. Leave `.hive/implementation-loop/` runtime files unstaged.

At loop **start**, paths declared in the feature plan's `## File targets` table are treated as feature-scoped baseline work and do not block. The coordinator computes a deterministic dirty-scope confidence: `1.0/high` when no outside paths are dirty, `0.85/medium` when outside paths are documentation-only, and `0.25/low` when outside paths include executable source, tests, configuration, hooks, or package files. High and medium confidence start automatically; low confidence waits for the human's `--allow-dirty` choice. A persistent dirty-override preference lives in `.hive/implementation-loop/settings.json` as `{"dirty_override": "block" | "allow"}`. `block` is the default. `allow` makes low-confidence starts proceed without the per-run flag, as if `--allow-dirty` was passed. The preference is set with `implementation-loop settings --dirty-override block|allow` and read with `implementation-loop settings`. A missing or unreadable file means `block`. The override never stashes or discards changes and never skips the declared-file overlap gate. The result reports the score, tier, reasons, and both dirty groups. Paths under `.hive/implementation-loop/` are expected runtime dirt. The loop does not stash or discard any changes. Pre-existing product dirt is excluded from the task commit; the active feature's `plan.md` and `tasks.md` remain intentional commit inputs.

When `origin` exists and `commands.json` has `"push": true` (the install default when `origin` exists), the coordinator pushes that branch. The first pushed task opens one pull request for the feature when `gh` can see a GitHub remote. Later task commits update that same pull request. The PR URL is stored in `state.json`.

When `origin` is missing, or `"push": false`, the coordinator commits locally and reports that no pull request was opened.

A push failure keeps the commit, sets `status` to `blocked`, and asks the human. It does not retry silently.

**Trunk opt-in (decision 2026-12-10).** `.hive/implementation-loop/settings.json` may hold `"allow_trunk": true`, set with `implementation-loop settings --allow-trunk on|off`. The default is off, and a missing, unreadable or non-boolean value means off. When on, readiness and `commit` accept trunk, `commit` pushes trunk when push is enabled, and no pull request is opened. Saving one setting keeps the others.

The loop does not merge, does not force-push, and does not deploy. It pushes to trunk only when `allow_trunk` is on.

### R6 — Slice pause

Each `##` section that contains a checkbox is a slice. A heading with no checkboxes is not a slice. If no such heading exists, the whole file is one slice.

At the end of a slice run `test:full`. On failure, set `status` to `blocked`, keep the commits, add no repair task, and ask the human.

The coordinator continues to the next task when the checker passed and no assumption is unresolved. It pauses when a task line still has `Assumption: unresolved`. Assumptions are marked `Assumption:` on the task line. Review and sign-off run outside this loop.

When no unchecked tasks remain, the coordinator sets `status` to `complete`, appends `YYYY-MM-DD | completed=N | feature-id` to `retrospective.log` (header comment does not count; only date lines count), and asks for pull-request approval only when `pr_url` is set. Otherwise it asks for local merge approval. It does not add new tasks.

### R7 — Learning

After a feature reaches `status: complete`, the coordinator counts completed features in `retrospective.log`. Lines use `YYYY-MM-DD | completed=N | summary`. The template line does not count.

When completed-feature count `N` is at least 5 more than `last_retrospective_n`, the next session runs `.hive/implementation-loop/retrospective.md` before starting another feature. It reviews task notes, results, and commits since the last log line. It keeps lessons that recur. It drops notes that apply to one task only.

Proposals are written to `docs/proposals/implementation-loop-candidates.md` with `# operational` and `# behavioral` sections. The human approves each item.

- Operational items are applied only through the existing `agents-propose` / `agents-apply` path.
- Behavioral items are applied by editing the owning `spec.md`. They are not written into `AGENTS.md`.
- Approved role notes are edited into `.hive/implementation-loop/roles/`.

The coding passes do not modify `AGENTS.md`. The retrospective does not run between tasks of an open feature.

### R8 — Chat start

`is_implementation_loop_request(text)` is true for a request to run this loop, including "implementation loop", "implement the spec", "run the implementation loop", "start the implementation loop", `/implementation-loop`, "code spec", "CodeSpec", and "code-spec".

A question about the loop (what it is, where it is installed, whether it is enabled) is not a start signal, including when that question is not at the start of the message. Bug-hunt phrases are not a start signal.

The always-on rule tells the agent to read `.cursor/commands/implementation-loop.md` and start in that turn. If several features have open tasks and the message names none, the agent asks which feature. If exactly one feature has open tasks, that feature is the target. If none are ready, the agent reports status and stops.

### R9 — Home

Home **Loop controls** opens the Controls tab. Controls **Implementation loop → Enable → Run** asks for `1-pack` or `4-pack` (pack field on the tab), then calls the same install function as the CLI on the active linked project. Same pack refreshes prompts. A different pack asks before `--force-pack`. Cancel leaves the project unchanged. Controls **Run** also runs coordinator gates (`status` / `start` / `handoff` / `check` / `accept` / `commit`) against the active repo.

Typing **code spec** (any case) in the Controls Loop box selects CodeSpec, swaps the command list, and shows the pack field. Controls **Install CodeSpec** finds the front-most Cursor window (or Cursor's most recent workspace), links that folder, selects CodeSpec, keeps the pack already on the block, folds settings (Compact does not write or start coding), then runs Enable. There is no Close button.

Feature id defaults from AGENTS.md Active feature when the field is left blank. Start uses Allow dirty start, Force feature, and Allow overlap on the tab. Allow overlap is its own checkbox. Force feature does not check it. Handoff uses Continue after cap. The CodeSpec block does not ask for a role. It lists the pack's steps and marks the step that is running or stopped. Handoff and Accept take the role for that step. Chat remains valid: the Agent prompt template **Start the implementation loop** and the always-on phrase still start the loop without using Home.

### R10 — Python coordinator gates

Python enforces coordinator rules. It does not edit product code and does not write reviewer judgments. It **does** run the checker infrastructure (`implementation-loop check`): `build`, `test:quick`, and the wiring audit when enforced, then appends the checker `result.md` entry from those exits.

| Command | Does |
|---------|------|
| `implementation-loop start --feature <id>` | Readiness must be ready. Dirty paths declared in the feature plan's `## File targets` table, plus that feature's spec/plan/tasks files, are accepted as baseline. The JSON result identifies `feature_scope`, `related_dirty`, `unrelated_dirty`, `dirty_confidence`, `dirty_confidence_tier`, `dirty_confidence_reasons`, and `dirty_auto_start`. High/medium confidence starts automatically; low confidence blocks until `--allow-dirty` is chosen. Paths under `.hive/` are expected dirt. Declared file overlap with the feature already in the loop blocks (`--allow-overlap` after the human agrees). `--force-feature` and `--allow-dirty` do not skip that overlap block. Sets `status` to `running`, `feature`, `branch`, and `current_task` to the first open checkbox. A different running feature blocks unless `--force-feature`. `status` `blocked` (push or slice `test:full` failure) blocks start unless `--force-feature` after the human agrees. When every box is already checked, sets `complete`, appends the retrospective line if missing, and does not start work. |
| `implementation-loop handoff --role <role>` | Writes `handoff.md` for the **current** task (not merely the first open checkbox). Replaces `result.md` on the first coder/coordinator handoff of a task. Increments `round_trips`. At 10, blocks unless `--continue-after-cap`. The role name is not rejected for belonging to the other pack (role names are case-insensitive). Checker requires last coder `pass`. Reviewer requires last checker `pass` **after** the last coder (a recode invalidates the previous checker). Checker `fail` without `question` requires the next handoff to be `coder`; after that coder result, checker is allowed again. A `fail` with `question` re-hands the same role. Reviewer `needs-sign-off` does not forbid coder handoff or commit. Current branch must match `state.branch`. Detached `HEAD` is not a branch. Feature comes from `state.json`. Controls passes the role for the step on the CodeSpec block. |
| `implementation-loop check` | Runs the checker infrastructure for the current task. 4-pack: last coder outcome must be `pass`; checker `fail` without `question` still returns to the coder first. 1-pack: loop must be running. Runs `build`, then `test:quick`, then `wiring-audit check` when that project enforces the audit. Appends a checker `result.md` entry (`pass` or `fail`) with command evidence. `ok` is false and the CLI exits 2 when the checker outcome is `fail` (the entry is still written). Does not increment `round_trips`, does not edit product code, and does not write a reviewer entry. Then `accept --role checker` as today. |
| `implementation-loop accept --role <role>` | Passes only when `result.md` has an entry for this task and role with `outcome` `pass`, `fail`, or `needs-sign-off`. Missing is a failed pass (exit 2). A role is not rejected for belonging to the other pack. `needs-sign-off` sets `slice_signoff`. Checker or reviewer `fail` without `question` sets `next_role` to `coder`. A `fail` with `question` sets `next_role` to the same role. Controls accepts the latest result for the current task. |
| `implementation-loop commit` | Refuses when the current branch is trunk (unless `allow_trunk` is on) or is not `state.branch`. Requires last checker `pass` for the current task. In 4-pack, that checker `pass` must be after the last coder. Does not require reviewer `pass` or wait on `needs-sign-off`. Blocks on `Assumption: unresolved`. Root `AGENTS.md` dirt does not block commit (decision 2026-11-09). Checks off the **current** task, commits new product files plus `tasks.md` and changed `plan.md`, leaves `.hive/` unstaged, skips paths dirty at `start` and tool caches, resets `round_trips` to 0. If `git add` or `git commit` fails, restore the previous `tasks.md` checkbox and do not keep a partial checkoff. Message is `implementation-loop <feature> <task-id-or-slug>`. Does not merge or force-push. Pushes to trunk only when `allow_trunk` is on, and opens no pull request there. When `push` is true and `origin` exists, pushes the current branch; on failure keeps the commit, sets `blocked`, does not advance `current_task`, and does not retry. After the first successful push, if `pr_url` is empty, run `gh pr create` when `gh` is available; store the URL in `state.json`. If `gh` is missing, leave `pr_url` empty and do not raise. Slice-end `test:full` failure (including a missing executable or a malformed command string) keeps the commit, sets `blocked`, and does not advance `current_task` or append a retrospective line. `handoff` and `accept` treat role names as case-insensitive. Advance to the next task (or `complete`) only after push and slice `test:full` succeed. When completed-feature count is at least 5 more than `last_retrospective_n`, write `docs/proposals/implementation-loop-candidates.md` if missing (`# operational` and `# behavioral`), set `last_retrospective_n`, and set `next_role` to `retrospective`. |

### R11 — File overlap before start or switch

Before `start` changes the loop feature, including a start that passes `--force-feature`, compare declared file targets of the incoming feature with declared file targets of `state.feature` when that id is different.

Targets are the path column of the `## File targets` table in `docs/specs/<feature>/plan.md`. A missing table or an empty path cell is an empty set, not an overlap. Paths are repo-relative. Comparison is case-insensitive on Windows. A row whose path ends in `/` overlaps that directory and everything under it. `.hive/` paths are ignored. The same path, or a file under a declared directory, is an overlap.

When the intersection is not empty, `start` exits 2. `blocked_reason` names the overlap and lists the shared paths. The loop feature, status, and task do not change. `--allow-overlap` is the only flag that continues. `--force-feature` still only answers a running or blocked loop. `--allow-dirty` still only answers a dirty tree.

This gate does not replace those two gates. A blocked loop with no shared declared paths still needs `--force-feature`. A dirty tree still needs `--allow-dirty`.

Controls **Allow overlap** on the CodeSpec block passes `--allow-overlap` to Start. The checkbox starts unchecked. Its hover text says it starts even when this feature and the feature already in the loop declare the same files.

Exit `0` on success. Exit `2` on a gate block. JSON stdout includes `ok`, `action`, `feature`, `task`, `role`, `round_trips`, `blocked_reason`. When the block is overlap, `dirty` is absent and `overlap` is the shared path list.

Installed coordinator and command text tell the agent to call these commands. The agent still runs the coder pass. Python runs the checker command gates and appends the checker `result.md` entry. Review is not a loop gate.

### R12 — Bounded blocker diagnosis and repair handoff

When `implementation-loop check` fails, the coordinator diagnoses the checker
evidence before returning control to the user. Diagnosis is deterministic and
bounded; it does not bypass a gate or edit product code.

- Repairable classes include incompatible local signatures, missing test/module
  fixtures, and stale generated artifacts. The report includes class,
  confidence, evidence, and the smallest next action.
- A repairable blocker writes runtime-only
  `.hive/implementation-loop/blocker.json`; the next coder handoff carries
  that diagnosis. In 1-pack the coordinator performs that repair pass; in
  4-pack the coder does. The coordinator enforces the nine-second pause before
  the repair handoff, then the checker runs again.
- Authentication, secrets, destructive operations, unrelated product changes,
  ambiguous behavior, and unrecognized failures remain human-escalated.
- A task allows at most four repair/check cycles. Each cycle is independent
  and waits nine seconds before the repair handoff. A pass never auto-commits.
- Checker **fail** or **stall** auto-pings the same chat: `check` writes
  `.hive/implementation-loop/continue.json` (`active` true on fail, false on
  pass) and a `check.pid` while pytest is running. The stop hook
  `.cursor/hooks/implementation_loop_continue.py` emits `followup_message`
  when the loop is `running` and the checker failed or the pid is still live
  (stall). It does not ping after four exhausted repair cycles. It does not
  skip overlap. Dirty override stays `settings.json` `allow`/`block`.
- After a **passing `commit`**, if open tasks remain, `commit` writes
  `continue.json` (`active` true, `reason` `next-task`, `pause_seconds` 0).
  The same stop hook pings this chat to implement `state.json` `current_task`.
  Do not wait for the human to type continue. A completed feature writes
  `active` false (`reason` `complete`) and does not ping.
- A blocker is resolved only when the normal checker and wiring audit pass.
  The record is cleared only after that pass. A record whose feature or task
  does not match the current loop is ignored and cleared on the next task.

### R13 — Evidence-based dirty-scope preflight

The dirty-tree gate must distinguish a declared file conflict from unrelated
work that can be validated safely. Direct overlap with a feature target remains
a hard block handled by R11. For unrelated paths, `start` runs a bounded preflight cascade (the `build` command, or `test:quick` when no `build` is configured; see the cascade rule below).

- A passing preflight may raise the dirty-scope result to `medium` and allow
  automatic start when no hard-risk path is present.
- Hard-risk classification runs before the documentation-only shortcut. A
  secret-named document (for example `secrets.md`, `tokens.txt`, `.env.local`,
  or `secrets.json`) is start-blocking, not documentation-only.
- The preflight is a cascade of four loops, each acting as one neuron. Each
  loop runs one bounded check: the `build` command, or `test:quick` when no
  `build` command is configured. A loop fires the next loop only on pass.
  Nine seconds pause between consecutive loops. A failed loop stops the
  cascade fail-closed and is not retried. An unresolved command (no `build`
  and no `test:quick`) stops at loop 1 without a pause. Each loop's reason is
  recorded in the result. A failed or timed-out preflight stays `low` and
  needs explicit `--allow-dirty`.
- Workspace infrastructure paths such as `.cursor/**`, `.github/**`,
  `pyproject.toml`, and package manifests are reviewable risk, not automatic
  hard blocks. When they are unrelated to the feature, a passing bounded
  `test:quick` preflight and baseline isolation may raise the result to
  `medium` and allow start. The result names those paths separately so the
  coordinator and later commit cannot mistake them for feature changes.
- A failed, missing, malformed, or timed-out preflight remains `low` and
  requires explicit `--allow-dirty`.
- Authentication or secret material, destructive-operation configuration, and
  unresolved command errors remain hard-risk paths and are never auto-approved
  by the preflight.
- Root `AGENTS.md` is documentation-class (decision 2026-11-09). Its dirt is
  not start-blocking and does not need the preflight: it yields `medium` and
  auto-starts. `commit` does not refuse on it, and it is never staged by the
  task commit (it was dirty at start, so it is baseline).
- The result records the dirty-path categories, preflight command and outcome,
  and the reason for the decision. It does not stage, discard, or rewrite
  unrelated files.
- Each decision and its eventual checker outcome may be retained as runtime
  evidence for future calibration, but no learned result may override R11 or
  the hard-risk list.

## State

`.hive/implementation-loop/state.json`:

| Field | Meaning |
|-------|---------|
| `feature` | Active feature id, or empty when idle |
| `pack` | `1-pack` or `4-pack` |
| `branch` | Branch the loop is committing to |
| `current_task` | Task id from `tasks.md`, or empty |
| `round_trips` | Delegations on the current task |
| `status` | `idle`, `running`, `blocked`, or `complete` |
| `pr_url` | Open pull request, or empty |
| `slice_signoff` | `continue` or `needs-sign-off` |
| `baseline_dirty` | Paths that were dirty at the task's first `start` (not under `.hive/`). `commit` does not stage these except `tasks.md` / `plan.md`. A second `start` of the same feature and task keeps this list and names the later changes in `detail`, so the task's own work is still committed. `commit` takes only the paths it chose: files already staged by someone else stay staged and uncommitted |
| `last_retrospective_n` | Completed-feature count at the last retrospective stub |
| `blocker` | Latest bounded checker diagnosis, or empty when none is pending |

`.hive/implementation-loop/commands.json`:

| Field | Meaning |
|-------|---------|
| `build` | Required command |
| `test:quick` | Required fast gate (tests). The wiring audit is a separate checker checklist, not this command |
| `test:full` | Required full gate, run at slice end |
| `push` | `true` or `false` |

## Out of scope

- Running **coder** or **reviewer** duties inside the Python process (implementing product code or judging the spec). Checker infrastructure in R10 (`check`) is in scope. Coordinator gates in R10 are in scope.
- Generating or replacing Spec Kit specification, plan, or tasks.
- Copilot paths, Copilot model pins, Jarvis or Friday personas, and the `bro` / `yagni` user skills.
- A 5-pack CI tracker, worktree-per-item workflow, and `vibe/` or `wi/` branch names.
- Merge to trunk, deploy, and app restart after commit.
- Installing the loop on every `init_project` without an explicit pack.
- Replacing bug hunt or unified agent handoff.

## Success criteria

- A project with a finished spec, plan, and task list can be installed and reported ready.
- A project missing any R1 input is reported blocked, with the missing input named.
- The installed 4-pack script gives each task a coder pass, a Python checker (`build` / `test:quick` / wiring audit), then one commit after checker pass.
- The installed script forbids merge and deploy in every pack.
- Five completed features produce a proposal file the human must approve before memory or role files change.
- `tests/test_implementation_loop.py` covers install, readiness, the trigger phrase, pack handling, and the prohibitions in the installed text.
- Coordinator gate tests cover dirty-tree start, the 10-pass cap, refused commit, and a successful commit that checks the task box.

## Assumptions

- The target is a Hive project profile with Spec Kit layout.
- The human has finished specification before saying the start phrase.
- Cursor starts each role as its own agent pass. The handoff and result files are the contract between passes.
- "Checker passed" includes the integration wiring audit for that task.
- v1 targets Cursor. A Copilot renderer can be a later feature.

## Source adaptation

Role boundaries, one-task-at-a-time handoffs, the 10-pass cap, human merge and deploy, and the five-feature retrospective are adapted from agentic-loops. Hive replaces that repo's design session, `docs/features/` records, Copilot agent files, and direct guardrail edits with Spec Kit, `tasks.md`, Cursor role files, and Continual Learning.
