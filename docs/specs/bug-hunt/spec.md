# Spec: bug-hunt

**Hook:** `change.bugfix_mode`, `integration.wiring_audit`  
**Status:** active  
**Delta:** [bug-hunt.md](../../delta/20_micro/bug-hunt.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Before implementing, load the hook map — do not jump straight into requirements.

1. [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) — hook `planning.rosetta`
2. Follow **UNLOCKS**: `change.bugfix_mode`, `integration.wiring_audit`
3. This feature — hook `spec.flow`:
   - Delta micro: [`bug-hunt.md`](../../delta/20_micro/bug-hunt.md)
   - Plan: [`plan.md`](./plan.md)
   - Tasks: [`tasks.md`](./tasks.md)

## What

A core Hive Planner feature that installs the continuous bug-hunt agent script into a project and starts that loop from any Cursor chat when the user asks to hunt bugs.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A hunt request starts one pass (Priority: P1)

The user asks to hunt bugs in a Cursor chat. The always-on rule reads the installed script and starts that loop in the same turn. One inference pass runs, then the turn ends.

**Why this priority**: A request that only explains the command does not hunt. R4 is the start signal. R2 and R3 put the script and the stop hook on disk.

**Independent Test**: With the command, rule, packet, and stop hook installed, send a start phrase such as `bug hunt` or `hunt for bugs`. The agent reads `.cursor/commands/bug-hunt.md` and runs one pass. A question about where the file is, or `do not run the bug hunt`, does not start a pass.

**Acceptance Scenarios**:

1. **Given** the bug-hunt artifacts are installed, **When** the user says `run a bug hunt`, **Then** the agent starts the script in that turn and does not answer with install instructions.
2. **Given** the same install, **When** the user asks whether the command works or where the file is, **Then** that message is not a start signal.
3. **Given** a hunt in progress, **When** the user says `stop the bug hunt`, **Then** the loop does not restart.
4. **Given** Controls **Bug hunt → Enable → Run** on the active linked project, **When** Pause seconds is blank, **Then** the installed script waits 10 seconds between passes. `0` installs a script that does not wait.

---

### User Story 2 - One pass opens one location and records one outcome (Priority: P2)

Each pass ranks locations, opens the highest qualifying file this hunt has not opened, and classifies the scenario before any edit. Only **fix** is edited. The pass writes one rank row, writes `continue.json`, and ends the turn.

**Why this priority**: The ceiling is 50 committed fixes, not 50 passes. An empty search, a skip, and a failed review are different outcomes. R1 defines that order.

**Independent Test**: Run one pass against a repo that has at least one qualifying unopened file. The pass opens one file, appends one row to `.hive/bug-hunt/rank-rows.jsonl`, and does not push.

**Acceptance Scenarios**:

1. **Given** a confirmed bug, **When** the pass classifies it, **Then** the class is **fix**, including when the harness is missing.
2. **Given** a potential bug that needs a product decision, touches a secret, or has no harness, **When** the pass classifies it, **Then** the class is **record-and-skip**, no edit is committed, and the outcome is `skipped`.
3. **Given** a patch whose review fails and that is not a secret or a product decision, **When** the pass finishes, **Then** that iteration's uncommitted edits are restored and the outcome is `review-failed`.
4. **Given** two consecutive empty outcomes, **When** the second is written, **Then** the hook enters R11 recovery if a qualifying unopened production location remains; otherwise `continue.json` is active false and the hook does not start another pass.
5. **Given** a passing review and none of the skip exceptions, **When** the local commit succeeds, **Then** the outcome is `committed`. The pass does not push.

---

### User Story 3 - The ranker rebuilds, decays, and draws (Priority: P3)

Before the edit, the pass rebuilds the six score weights from this repo's rank rows, decays older voted rows, and draws one Thompson sample of those six slopes. R9 adds a trust draw and one place draw per candidate folder. It opens the highest total score among unopened files. Finding count, then line count, break remaining ties. Draws are discarded as learning inputs; an optional audit copy may remain in the pass state and selected row. The next pass rebuilds again.

**Why this priority**: R5 and R6 replace a permanent fixed sum and the instruction to fit a logistic regression after 30 completed rows. The seed stays the start of the rebuild.

**Independent Test**: With rank rows on disk, score the same six signals twice, once before a new voted row and once after the next rebuild. The second mean has moved. The drawn vector from the first pass is not the stored mean.

**Acceptance Scenarios**:

1. **Given** `.hive/bug-hunt/rank-rows.jsonl` has voted rows, **When** a pass starts, **Then** `bug_hunt.py` rebuilds the six weights from those rows. The slopes do not stay fixed at the seed.
2. **Given** a `committed` or `review-failed` row, **When** the mean is rebuilt, **Then** the weights move toward that file's signals. An `empty` row pulls them away. A `skipped` row casts no vote.
3. **Given** the rebuilt mean, **When** the pass scores unopened files, **Then** it uses one Thompson sample around that mean as the six-signal part of the score, opens the highest total score, and any stored draw is audit-only and cannot affect a later rebuild.
4. **Given** the hunt script, **When** a pass ranks locations, **Then** it does not switch to a logistic regression after 30 completed rows.

---

### User Story 4 - Attention explores with the same memory-plus-sample loop (Priority: P3)

Exploration is a sibling of the six weights, not a timer. Each pass rebuilds two extra posteriors from the same rank rows: detector trust, and place attention over folders. It draws once for the six-vector, once for trust, and once per candidate folder, adds those draws to the score, and discards the draws. The next pass rebuilds again. There is no every-Nth file, no epsilon-greedy coin flip, and no reserved quota of ignored files.

**Why this priority**: A fixed findings bonus and a three-commit folder block make the hunt narrow. Those hammers are replaced by sampled parts that drift with outcomes the same way the six slopes do.

**Independent Test**: After `empty` rows on finding files while the repo's other rows find bugs, rebuilt trust mean is below 0 (R15). With trust below 0, a no-finding file outranks a finding file when the six-draw and place draws are equal. After several `empty` rows in one folder while other folders find bugs, that folder's mean is below 0 (R14). A folder whose rows found bugs more often than the repo's rows as a whole is above 0, so a later draw can score that other folder higher without a hardcoded rotation threshold.

**Acceptance Scenarios**:

1. **Given** voted rank rows, **When** a pass starts, **Then** `bug_hunt.py` rebuilds detector trust and place attention from those rows as well as the six weights.
2. **Given** a `committed` or `review-failed` row on a file with a detector finding, **When** trust is rebuilt, **Then** the mean rises by `1 − b`, where `b` is the repo's own bug rate. An `empty` row on a finding file pulls the mean down by `b` times its confidence, and can take it below 0 (R15). A `skipped` row casts no vote on trust. A findings-zero row does not. A voted row that omits the `findings` key does not either: it carries no detector result.
3. **Given** a voted row in a folder, **When** place attention is rebuilt, **Then** that folder's mass moves with the outcome the same way: pull toward on `committed` or `review-failed`, pull away on `empty`.
4. **Given** the rebuilt posteriors, **When** the pass scores unopened files, **Then** the R9 exploit score is one linear mix of three discarded draws (six-signal, trust × finding bit, folder attention), and R10 adds only its bounded uncertainty/coverage bonus after that score. It does not add a fixed findings-present bonus, does not force findings-first order, and does not rotate on a count of three commits.
5. **Given** recent voted outcomes that disagree with the previous pass's ranking, **When** the next draws are taken, **Then** the six-weight and trust bells are wider than when they did not. The width comes from the excess of recent empties over this repo's own empty share (R15), not from a pass index.

### Edge Cases

- A blank pause is 10 seconds. `0` does not wait. The wait is not skippable. The normal two-empty threshold is an R11 recovery trigger when a qualifying unopened production location remains; it is a final stop only when recovery cannot start.
- Active false at the start of a pass means the previous continue token was used. It does not mean the hunt is over.
- Unopened files are not empty searches. Record-and-skip and `review-failed` do not count as empty searches.
- The script does not push and does not fill the ceiling with invented bugs.
- Each repo learns only from its own rank rows. Repos do not share a posterior.
- Folder identity for place attention is the file's own folder: the repo-relative posix path without the file name (backslashes become slashes, `./` prefixes stripped). Root files use `.`. `.cursor/hooks/x.py` is folder `.cursor/hooks` (R14). R11 recovery keeps the first path part for its folder preference. Folder compare is case-insensitive on Windows the same way opened-file keys are.
- An explicit findings count of 0, a non-finite findings value, or a missing `findings` key is not a trust vote (R15). A row's stored `score` does not enter the surprise scale (R15). A corrupt jsonl line is skipped and does not vote.
- An empty jsonl file keeps every posterior at its seed. Unused folders keep seed 0 and full imaginary-vote evidence even when other folders have many votes.
- If every remaining candidate shares one folder, that folder is drawn once and added to every score, so six-signal and trust still decide the order.
- If no remaining candidate has a finding, the trust draw is multiplied by 0 for every file. Trust still rebuilds for later passes.
- Imaginary votes shrink toward 0 as that posterior's vote count grows. Evidence is imaginary votes plus decayed real votes. With no voted rows, evidence is the full twenty. With many voted rows, decayed real votes cap near thirty-three at decay 0.97 (R15), so width stays finite. If `evidence` is not positive, the base width is 1.
- The agent does not have to write `findings` or `score` on `continue.json`. The stop hook copies those fields from that file's `rank-pass.json` row when it appends `rank-rows.jsonl`.
- For an R11 empty outcome, the stop hook also copies a finite `empty_confidence` and the bounded recovery lens from the selected `rank-pass.json` row before rewriting the queue. Missing confidence defaults to `1.0`; malformed recovery metadata is omitted without dropping the outcome row.
- The complete rank-row schema is `file`, `signals`, `scenario`, `outcome`, `findings`, and `score`, with optional R10 `attribution`, optional R11 `empty_confidence` and `recovery_lens`, optional R13 `fingerprint`, and optional R14 `change`; legacy rows may omit all optional fields and remain readable.
- Stored `findings` is a count. A bool, a list of hits, a non-integer string, or overflow that is not a finite integer is 0. Six-signal `signals` may be a dict of the six keys or a 6-list; both vote on the six posterior. Trust and place still vote when that vector is missing.
- If the opened file is missing from `rank-pass.json`, the row is still appended with `findings` 0 and `score` 0. That `score` is not a ranking disagreement.
- `m` is the empty share of the last ten voted rows minus the empty share of every open voted row, floored at 0 (R15). With fewer than ten voted rows it uses those it has. With no voted rows it is 0. A hunt that is doing as well as its own record draws at the base width.
- An empty relative path is not opened. A blank `file` on `continue.json` does not open the queue head. A stop with no valid outcome still appends one `stopped` row, and that outcome casts no vote. When `file` is blank, that row's file is empty and the queue head stays unopened. A file with no slash is folder `.`.

## Requirements

### R1 — Script text

- `render_agent_prompt(iterations, pause_seconds=None)` describes one inference pass per iteration: rank a location, deep-dive, apply a fix, internal self-review, local commit, write the outcome row, write `.hive/bug-hunt/continue.json`, then end that turn.
- A blank pause is 10 seconds. The stop hook waits that many seconds, and the wait is not skippable. `0` makes the hook start the next pass without waiting. Any positive whole number is the wait in seconds, including a value written as `10.0` or `0.0`. The hook's time limit is raised when that wait is longer than a day, so the wait is not cut off. The hook consumes `continue.json` after the wait and submits the next inference pass, so ending the turn does not stop the hunt. Active false at the start of a pass means that token was used, not that the hunt is over. The agent must not ask whether to continue. When a stop condition is met, the continue file is written with active false and the hook does not start another pass. A committed, skipped, or review-failed outcome resets the empty-search count.
- The default iteration count is 50. That count is a ceiling on committed fixes, not a quota. Controls Fix ceiling starts at 50, and Enable writes that field into the script.
- The empty-search counter and the R11 recovery state are distinct: a committed, skipped, or review-failed outcome resets both; an empty outcome increments the applicable counter and does not reset recovery state.
- Before editing, the script ranks locations from rolling neural weights, not from a permanent fixed sum. The bootstrap seed is 0.7118, 3.3024, 1.0245, -0.1424, 0.0, and 0.0 (log1p of fix-commit churn, a thin or failing test counted once, an unwired hop, an unread flag, a reverted commit, two stores for one fact). Those six numbers are the seed-zero slopes from the Wednesday 4 November 2026, 3:25 AM optimality check. 0.884 is that check's fitted median AUC, not a second weight vector. A file-order AUC of 0.946 was inflated by blank rows. 0.884 is the real ceiling, and that check did not move toward 0.946. The old hand weights 3, 5, 5, 4, 4, and 4 are not the seed. They are not a permanent fixed set. The old rule that a logistic regression replaces those weights after 30 completed rows is superseded by R6. The six-signal score is one linear layer on those six signals. R9 then mixes detector trust and place attention into the same pass total. During every bug hunt run, continual backpropagation updates the rolling weights from voted outcomes, so the ranker changes as rows accumulate. Those rolling weights feed the prior used for Thompson sampling. Each pass draws one six-weight vector from a bell curve around the current mean, mixes the R9 draws (one trust draw and one place draw per candidate folder), and opens the highest total among unopened files. A per-file Beta was considered on November 2 and was not adopted. After the linear mix, finding count then line count break remaining ties. A mitigating system for a bad result stays active: the seed is an offset and is not averaged away. Twenty imaginary votes set the draw width only. One voted row moves a slope by about a third of its credit, and a non-negative seed is not taken below 0. Older rows decay. A skipped row casts no vote. Self-review still gates a commit. The pass draws around the rebuilt mean. A zero file signal adds no credit, does not change vote weights, and a stored draw does not move it. The draw does not replace the mean. A test file is not a hunt location. R9 mixes discarded trust and per-folder place draws into that pass's score. Unopened locations are not empty searches. The scenario classifier later in this section is unchanged.
- Before the edit, the script classifies the named scenario as fix, record-and-skip, or empty. A confirmed bug stays fix, including when the harness is missing. A potential bug that needs a product decision, touches a secret, or has no harness is record-and-skip before any edit. A classifier may use 0.65 and 0.35 on P(real bug) only after 30 rows in `.hive/bug-hunt/rank-rows.jsonl`, and must not override those two rules. Only fix proceeds to the edit. Self-review runs only when a patch exists. A failed review is not an empty search. It is `skipped` only when the outcome order already chose `skipped` (record-and-skip, product decision, or secret). Every other failed review restores that iteration's uncommitted edits and is `review-failed`.
- Each opened location appends one row (file, signals, scenario, outcome, findings, score, and optional R10 attribution) to `.hive/bug-hunt/rank-rows.jsonl` once, after the outcome is known. `findings` is the detector hit count used on that pass (0 if none). `score` is that pass's exploit-plus-exploration score for the opened file. Outcome is `committed`, `skipped`, `empty`, or `review-failed`. A failed review is `skipped` only when the outcome order already chose `skipped`. Every other failed review is `review-failed`. The location model treats `committed` and `review-failed` as pulls toward that file's signals. An `empty` row pulls them away. A `skipped` row casts no vote. The classifier treats `committed` and `review-failed` as a real bug. R9 rebuilds trust from `findings` on voted rows; a row that omits `findings` or stores 0 does not vote on trust (R15). The stop hook copies `findings`, `score`, and valid attribution from `rank-pass.json`; `continue.json` still only needs `file`, `scenario`, and `outcome` unless it carries a validated direct-inspection override. Legacy rows without attribution remain valid and are ignored by learning. The next hunt reads that file and may append a new row for a location this run already recorded. The queue opens the highest qualifying score only. Finding count, then line count, break remaining ties. A detector finding still qualifies a file even when the trust draw is negative.
- After the patch, the script ranks tests from past diffs on the same files and runs the top of that list. The ranker orders the harness. The self-review gate still decides the commit.
- R10 prompt and hook wiring carries optional `requested_file` and `requested_line` direct-inspection metadata, validates them before inspection, and labels the resulting attribution `override`. The line is review guidance only; it is never a separate location or vote. R10 attribution is optional for legacy state, is bounded to 4 KiB per persisted row, and malformed attribution fails closed as absent.
- The loop stops at the ceiling, after R11 recovery is exhausted, or when no unopened location still qualifies. Before R11, two consecutive empty searches stop only when recovery cannot start. An empty search is an opened location classified empty, or an opened location with neither a confirmed bug nor a potential bug. Record-and-skip and `review-failed` are not empty searches. An empty outcome restores that iteration's uncommitted edits and does not commit.
- A product decision or a secret is recorded as `skipped` and is not committed, including when the review fails or the patch cannot be covered. An uncoverable or failed patch that is not a secret or a product decision is `review-failed` and is not committed. A passing review commits only when none of those exceptions apply. If that local commit fails, the outcome is `review-failed` and that iteration's uncommitted edits are restored.
- The script forbids push and forbids filling the budget with invented bugs.

### R2 — Install

- `hive_planner bug-hunt` writes `.cursor/commands/bug-hunt.md`, `.cursor/rules/bug-hunt.mdc`, `.hive/bug-hunt/AGENT_PROMPT.md`, `scripts/bug-hunt.md`, and `.cursor/hooks/bug_hunt_continue.py` under `--root`. It adds that hook to `.cursor/hooks.json` on `stop` without removing other hook events.
- The rule is `alwaysApply` and treats a chat request to perform a bug hunt as the start signal for the script.
- `--iterations` accepts 1 through 200.
- `--pause-seconds` accepts 0 or any positive whole number the stop hook can wait (not larger than the platform sleep limit). The default is 10. `0` skips the wait.
- `--print` writes nothing and prints the script.

### R3 — Wiring

- The pre-R11 counter behavior described below applies only to installed artifacts that have not yet been upgraded. Once R11 is implemented and its generated artifacts are emitted together, the two-empty counter enters recovery whenever a qualifying unopened production location remains.

- The CLI command calls `install_bug_hunt`. A successful run leaves the command, the always-on rule, the packet, and the stop hook on disk. The command and packet contain the requested iteration count and the pause seconds for that run. The hook reads `.hive/bug-hunt/continue.json` from the working directory or a parent directory, waits `pause_seconds` when that file is active (`true`, `1`, or the word true; `0` does not wait; a missing pause is taken from the installed script before the 10-second default), clears active after the wait, and returns `followup_message` so the next turn is the next iteration. Each pass writes `ceiling`, `committed`, and `consecutive_empty` beside `active` and `pause_seconds`. The hook honors those counters even when `active` was left true by a crash: at the ceiling or at two consecutive empty outcomes it clears the token and does not start another pass. A broken `.cursor/hooks.json` fails a direct install before the script files are replaced. Init and handoff deploy replace that broken file when force is set, then install the stop hook onto the replacement.
- `init_project` and `deploy_agent_handoff_scaffold` install the same artifacts so new and upgraded Hive projects can start hunts from chat. Those installs use the default pause of 10 seconds.
- Home **Loop controls** opens the Controls tab. Controls **Bug hunt → Enable → Run** calls `run_project_bug_hunt_install` on the active linked project. Fix ceiling and Pause seconds are fields on that block. A blank Pause seconds field installs 10. `0` installs a script that does not wait. `hive_bug_hunt_enable` accepts `pause_seconds`. When that argument is omitted, the enable keeps the pause already written in the installed script, and uses 10 only when no script pause is found.

### R4 — Chat start signal

- `is_bug_hunt_request(text)` is true for explicit phrases and derivatives whose meaning is to run a hunt: "bug hunt", typos ("bug hun", "bung hunt"), hyphenation, `/bug-hunt`, "hunt for bugs", "start hunting bugs", "run a bug hunt", "run another loop to fix bugs", "loop to fix bugs".
- A question about the command itself (whether it works, where the file is, how to install it) is not a start signal. A review, summary, audit, or explanation request for the script is not a start signal unless that same message then starts a hunt ("read the bug hunt command and start a bug hunt"). A negation or stop request ("do not run the bug hunt", "stop the bug hunt", "skip the bug hunt", "never bug hunt", "do not loop to fix bugs") is not a start signal and must not restart the loop. "end to end bug hunt" and a start after another clause ("stop explaining and run a bug hunt") are start signals.
- A message about the hunt's own parts is not a start signal. That is a message where every mention of the hunt names one of its parts ("the bug hunt feature", "the bug hunting script", "the bug hunt spec", "the bug hunt results", "the bug hunt changes") and no start verb governs a hunt. "Why did the bug hunt stop after one file?" and "the bug hunt found 3 issues yesterday, summarize them" are not start signals either. "Review the bug hunt results and then run a bug hunt" still starts one.
- A hunt request does not reset a hunt that is waiting its pause. While the stop hook is in that wait, a request leaves `continue.json`, `recovery.json`, and the queue as they are. Before this, any message the matcher took for a request during the wait dropped the wait's token and ended the running hunt.
- The always-on rule tells the agent to read `.cursor/commands/bug-hunt.md` (fallback `scripts/bug-hunt.md`) and start the loop in the same turn — not to explain how to invoke it.

### R5 — Continual weight update

These rules are the update mechanics for the ranking in R1. The permanent fixed sum and the 30-row logistic gate are superseded, as R1 states. R5 itself stays.

R11 supersedes any earlier two-empty final-stop wording: two consecutive empty outcomes trigger bounded recovery when a qualifying unopened production location remains; they stop the hunt only when recovery cannot start.

- One weight vector is shared across files. It has six signals in this order: recent fix commits, a thin or failing test, an unwired hop, an unread setting, a reverted commit, and two stores for one fact. A file's own later row is not the only way other files move. Outcomes update the shared vector, and the next pass scores files that have not been opened yet.
- The seed is 0.7118, 3.3024, 1.0245, -0.1424, 0.0, and 0.0, the same six slopes named in R1. 0.884 names their fitted median AUC, not a replacement tuple. The first weight multiplies log1p of the fix-commit count. The other five multiply the raw signals. A thin or failing test is counted once: a production file that already has a wiring hop, unread flag, revert, or split store does not also take the thin-test bit from a missing test file. One committed thin row still moves that slope by about a third of its credit. Twenty imaginary votes set the draw width and halve for every forty voted rows. They are not in the residual divisor. A skipped row is not a voted row. Trust and place use their own vote counts, as R9 states. Each repo starts from that seed and updates only from its own file. Repos do not share a posterior.
- Decay of real rows follows row order, because a row has no timestamp. The newest voted row counts as 1. Each step older multiplies by 0.97 (R15; 0.9 before it). The seed stays an offset. It is not averaged with the file signals, so a seed of 3.3 is not diluted down toward a 0/1 bit. Real votes add a residual: `seed + Σ(sign × decay × credit) / (2 + Σ decay)`. The twenty imaginary votes set the draw width only. They are not in that divisor. One real vote therefore moves a slope by about a third of its credit. A slope whose seed is non-negative is not taken below 0. A negative seed is not taken lower than that seed. Credit is the file signal. A signal of 0 adds no credit. A voted row whose six features are all zero is not a six-slope vote: it does not move the mean and it does not change vote weights. A stored draw does not move that slope, and it does not pull a slope through the floor. Continual backpropagation is that rebuild. It is not a second step that replaces the mean with the drawn vector. The drawn weights score that pass. The next rebuild does not read them as credit.
- A `committed` or `review-failed` row pulls the weights toward the signals present on that file. An `empty` row pulls them away. A `skipped` row is logged and casts no vote.
- One new voted row moves its slope by about one third of that row's credit, because the residual divisor starts at 2, not at twenty. Row decay still caps the remembered real votes near ten, so the residual tracks recent outcomes rather than every row ever logged. There is no row count that freezes the update. About 400 rows from a stable process is when a six-weight recovery is trustworthy. That number is not a switch, not a hunt stop, and not a count the decayed mean treats as equal votes.
- Each pass draws one weight per signal from the rebuilt prior, scores every **qualifying** production file this hunt has not opened (any of the six signals or a detector finding), and opens the first file in that pass's queue. A test file is not a hunt location. After a patch, tests are ranked and run. The Python and C# detector paths both emit wiring, unread-setting, and split-store signals where their syntax supports them. A wiring hop on production code still qualifies. Detector findings are not a seventh rolling weight on the six-signal vector. A detector finding still qualifies a file. How much a finding moves the queue is R9 (sampled detector trust), not a fixed bonus and not a findings-first sort. Decay, seed votes, and the discarded six-draw stay on the six weights. The hunt's own stops still apply: the committed-fix ceiling, two empty searches, or no qualifying file.
- `bug_hunt.py` rebuilds these six weights from `.hive/bug-hunt/rank-rows.jsonl` at the start of each pass, using the decay above. The seed stays the start of that rebuild. The slopes do not stay fixed at the seed once rank rows exist.
- If a supplied learned seed is present but a malformed or extreme row makes the residual update non-finite, the rebuild preserves that supplied seed rather than reverting to the original bootstrap seed.

### R6 — Rolling weights

These rules are the rolling-weight half of the same design as R1 and R5. R5 states the update mechanics. R1 states how a pass uses them.

- The six weights are rolling weights. The score is one linear layer on the six signals, the same mathematics as a pared-down network with no hidden layer. Each voted outcome updates those weights by continual backpropagation. The update is not a one-time refit and not a swap to a new static vector.
- A sandbox on this repo's rank rows found the original hand weights stale. Their score ranked real bugs at AUC 0.387, and the top fifth of that score held about 15 percent of the bugs. The canonical start remains the R1 seed. A file-order AUC of 0.946 was inflated by blank rows. The 3:25 AM optimality check on 4 November 2026 measured a fitted median AUC of 0.884 and did not move toward 0.946. 0.884 is that ceiling. It is not a sixth set of slopes.
- About 400 rows is when a recovery of the six weights is trustworthy if those rows come from one stable process. Reaching 400 does not install a new fixed set. Logging to `.hive/bug-hunt/rank-rows.jsonl` continues, and the rolling update continues. A fitted vector may be compared with the hand numbers. That comparison does not by itself replace the rolling weights.
- Each repo's rolling dial is the adaptation layer on top of the shared seed. The seed remains the offset, as R5 states. It is not averaged away as voted rows accumulate. The dial is that repo's own running update from its own rows.
- A pass draws weights from a bell curve around the current mean. The queue file may store one audit copy of that six-vector draw so the selected row can be explained, but the draw is not learning state and queue rows do not each store a draw. A per-file Beta was considered on November 2 and was not adopted. The next pass rebuilds the mean from the seed offset plus the voted residuals. The shared prior absorbs a voted row's credit for every file scored on the next pass. A stored draw is not credit. A zero file signal stays zero. The draw does not replace the mean.
- That draw is one Thompson sample of the six slopes. It replaces the fixed slopes in `bug_hunt.py` and the hunt script's instruction to fit a logistic regression after 30 completed rows. The script scores with the drawn six weights plus the R9 attention draws. The 30-row logistic instruction is superseded, as R1 and R5 state.

### R9 — Attention (exploration)

Exploration is a memory-plus-sampler part in the same loop as R5 and R6. It is not a hardcoded schedule. There is no epsilon-greedy coin, no every-Nth open, no reserved slice of ignored files, and no fixed findings-present bonus.

The queue score for an unopened file is one linear mix of three Thompson draws, rebuilt from the same `.hive/bug-hunt/rank-rows.jsonl`. The draws are ephemeral for learning; an audit copy may be retained in `rank-pass.json` and the selected rank row, but no rebuild reads that copy as evidence:

1. Six-signal draw (R5/R6).
2. Detector trust draw times a 0/1 finding bit (1 when **this pass's detector scan** for that file has a findings count greater than 0). Findings stay off the six-vector. Trust is one shared posterior, not a per-file Beta (a per-file Beta was considered on November 2 and was not adopted). Rebuilds of that posterior use each **row's stored `findings`**, which may differ from a later scan of the same path.
3. Place-attention draw for that file's folder, times the R14 place step. The folder is the one the file sits in, or `.` when the file sits at the repo root (R14).

Each of those posteriors uses the same residual as R5. Twenty imaginary votes halve every forty **votes of that posterior** and set that posterior's draw width. They are not in the divisor. Real rows decay by 0.97 (R15). `committed` and `review-failed` have sign +1. `empty` has sign −1. `skipped` casts no vote. A findings-zero row is not a trust vote, and neither is a row that omits the key (R15). A row in `src` is not a vote on `tests`. Trust and place attention measure their votes against the repo's own bug rate (R14, R15).

Trust is one scalar in the range −1 through 1, seed mean 0.25 (R15): a mild prior, worth two votes, that a detector finding is worth a look. It gives a cold-start finding the same +1 score unit it had under R9, and six finding rows at the repo's own rate wash it out. A voted row votes on trust only when its stored `findings` count is greater than 0. The vote, the decay, the prior, and the range are the R14 place rules: a bug row votes `1 − b`, an empty row votes `−b` times its confidence, votes decay by 0.97, the seed is a prior worth two votes, and the mean is not floored at 0. Finding files that find bugs more often than this repo's rows as a whole push trust above 0; finding files that come back empty push it below. A row with `findings` 0 or no `findings` key does not move trust. Trust votes do not require a parseable six-signal vector. Place votes do not either.

Place attention is one scalar per folder, seed mean 0.0, rebuilt on its own votes. A voted row votes only on its own folder. R14 sets the vote size, the decay, and the range: the mean runs from −1 to 1, so a folder that keeps coming back empty goes below 0. Folders that have never been voted keep the seed and the full imaginary-vote evidence, so their draw stays wide until they collect rows.

Each pass draws `gauss(mean, width)` once per six slope, once for trust, and once per folder that appears in this pass's unopened candidates. Each posterior keeps its own evidence (imaginary votes plus decayed real votes of **that** posterior). The six-slope width is `(1 / sqrt(evidence)) × (1 + m)`. The trust width is `sqrt(b × (1 − b)) / sqrt(evidence) × (1 + m)` and the place width is `sqrt(b × (1 − b)) / sqrt(evidence)`, the standard error of a rate at this repo's bug rate `b` (R15). `m` is shared: the empty share of the last ten voted rows (fewer if fewer exist) minus the empty share of every voted row outside closed windows, floored at 0 (R15). Voted here means `committed`, `review-failed`, or `empty`. A row's stored `score` does not enter `m`. `rank-pass.json` is overwritten each pass, so it is not the history for `m`. The scale is not a pass index. The same `1+m` multiplies every six-slope and trust draw on that pass. A place draw is not widened by it (R14). The six-signal term is added in native units. The trust draw is held to −1 through 1 and multiplied by the R15 trust step of 4 on finding files. The place draw is held to the range −1 to 1 and multiplied by the R14 place step. Slope, trust, and place draws may be negative. They are discarded as learning inputs. The next rebuild reads rows only. A negative trust draw does not drop a finding file from the qualified pool.

The old findings-first wall and the three-commit same-folder rotation are superseded. Finding count, then line count, break remaining ties after the linear mix. Qualifying is any of the six signals, a detector finding, or an R13 recent change.

The queue score is that mix plus a fixed bug-likelihood term. Likelihood is not a seventh learned slope and does not enter the rebuild. Lines, branch lines (`if`, `elif`, `else`, `for`, `while`, `except`, `finally`, `with`, `case`, `catch`, `switch`), and half of log1p of call sites share one surface that tanh squashes into the open range (−4, 4). A float that saturates to an endpoint is stepped to the next value inside that range. Detector findings add nothing to likelihood (R13): a finding moves a file only through the trust draw above. Add 1 when the file is production code whose thin-test signal is on after that once-only rule. Add up to 10 for a recent change (R13). The queue row stores likelihood. A later place rescore rebuilds it from the file when the key is missing or the stored value is above what the current terms can add. That read stays inside the repo. A path part containing `..` or `:` is not read. The read uses the same byte cap as the candidate walk. An empty file does not keep a stale line count. A test file does not take that last step. When likelihood is applied, the activity mix (six slopes and trust) is squashed with tanh into the open range (−4, 4) before the add. A saturated endpoint is stepped inside, same as the surface. The place term is added outside that squash, beside likelihood (R14). Omitting likelihood, which the six-weight checks do, leaves the raw mix plus the place term. A three-line file with a long fix history stays behind a much larger file that also qualifies.

Pass order: append this pass's outcome row from the current `rank-pass.json` entry (copy `findings`, `score`, and the audit attribution there), then rebuild, draw, score every qualifying unopened file, persist the top 50 as the new `rank-pass.json`, and discard the draws as learning inputs. Copying after the rewrite would drop the opened file from the queue and store 0. Place draws cover folders in the scored set, not only the truncated 50.

`bug_hunt.py` rebuilds trust and place attention with the six weights at the start of each pass. The hunt script describes this the same way it describes the six-draw: rebuild, sample, score, discard.

### R10 — Uncertainty-aware exploration and attribution

R9 provides sampled exploration, but a candidate can still be excluded before sampling when it has no qualifying signal or detector finding. R10 adds a bounded exploration layer for uncertainty and coverage without replacing the R5/R6 learned score or turning the hunt into a random walk.

- The exploit score remains the existing R9 `rank_queue_score` result: the six-signal, detector-trust, and place-attention mix plus the existing bug-likelihood term, with R9's existing squashing and endpoint handling. The exploration term is added to that final exploit score after R9 scoring and before sorting. It is added only after candidate qualification and does not change the six-signal mean, trust mean, place mean, or their vote counts.
- Let `E_s`, `E_t`, and `E_p` be the current evidence values for the six-signal, trust, and candidate-folder posteriors. Let `V_f` be the number of prior voted rows for the candidate file and `V_p` the number for its folder. Define `u(E) = min(1, sqrt(20 / max(E, 20)))`, `posterior_uncertainty = (u(E_s) + u(E_t) + u(E_p)) / 3`, `coverage_novelty = (1 / (1 + V_f) + 1 / (1 + V_p)) / 2`, and `exploration_bonus = 0.25 × posterior_uncertainty × coverage_novelty`. The `0.25` value is in native queue-score units and is the maximum exploration bonus for one candidate.
- Exploration is based on uncertainty and coverage, not on a fixed pass number. Repeated evidence reduces the bonus, and an unobserved folder starts with the largest folder novelty. It must not use an epsilon coin, an every-Nth rule, a fixed random quota, or a hard folder rotation.
- Exploration may reorder qualifying production files already in the candidate set. It does not make test files, unreadable files, files over the byte cap, or files with no signal, no detector finding, and no R13 recent change into hunt locations. A user-named file is a direct-inspection override: after validating that its resolved path stays inside the repository and is a supported source file, the pass inspects it even if normal ranking would exclude it, and records its normal signals and outcome.
- Each scored candidate exposes this attribution record:
  `attribution = {attribution_version: 1, mode, six_signal: {recent_fix_commits, thin_test, wiring_hop, dead_setting, reverted, split_stores, total}, detector_trust, place, likelihood, exploration, raw_activity_total, raw_surface_total, exploit_score, final_score, top}`.
  The six per-signal values are the sampled slope multiplied by that signal (with the first signal using its existing `log1p` transform). `place` is the place term in score units: the place draw held to −1 through 1, times the R14 place step. It may be negative. `raw_activity_total` is the sum of the six-signal, detector-trust, and place components before R9's activity squashing. `raw_surface_total` is that sum plus the likelihood component. `exploit_score` is the result of `rank_queue_score`; `final_score` equals `exploit_score + exploration`; and `top` lists the named components in descending absolute contribution with a stable name tie-break. Attribution explains the score produced by the model; it is not a causal claim.
- The selected file's rank row persists the attribution needed to audit the decision, alongside `findings` and the pass `score`. Attribution is optional when reading legacy rows; a missing or malformed attribution is treated as absent and never as a vote. An audit copy of a draw may be persisted for reproducibility, but neither the draw nor attribution is a vote. Only the existing outcome and signal rules update learning. New attribution fields must be bounded to the current queue-row size budget and must not make old rank-row readers fail.
- Outcome review compares the selected file's attribution with the observed result and reports calibration errors. R10 does not silently rewrite signal meanings or assign component credit. Any future calibration update requires a separate spec rule and test.
- Attribution uses `attribution_version: 1`; rows without that field are legacy version 0 and remain readable but are ignored for attribution analytics. A malformed or oversized attribution is dropped without dropping the outcome row. The audit writes one bounded JSONL record per selected pass to `.hive/bug-hunt/calibration.jsonl` with file, attribution version, exploit score, exploration, final score, outcome, findings, and a mismatch flag. This audit file does not participate in ranking or learning.
- Exploration is per-repo. It must not borrow candidate coverage, uncertainty, attribution, or posterior evidence from another repository. Donor archives remain limited to the existing slope and trust rules in R9.
- Cold start uses the twenty imaginary votes as the evidence floor, giving every qualifying folder the same maximum initial posterior uncertainty; if only one qualifying candidate exists, it is selected without a bonus decision. If no candidate qualifies, the queue is empty and no exploration row is invented. Ties after the complete score use normalized path order. A seeded run is reproducible: the same repository snapshot, rank rows, and random seed produce the same candidate order and attribution, while a different seed may produce a different order without changing stored means.
- A direct-inspection override carries `requested_file` and an optional `requested_line` outside the learned ranking state. The path is resolved under the repository root, rejects traversal, symlinks that resolve outside the root, missing files, directories, and unsupported file types, and is inspected even when normal qualification would exclude it. A non-positive or out-of-range line is rejected with a structured error before the pass opens. The line is guidance for the review and does not become a separate rank location, signal, vote, or candidate. A direct override still records the file's detector result, normal signals, attribution as `override`, and outcome.

Acceptance requires a fixture containing at least 12 qualifying candidates across at least 3 folders, including separate Python and C# candidate fixtures when both detector paths are available, plus a `ground-truth.json` manifest mapping each candidate path to `bug: true|false`. Across 20 fixed seeds, the hybrid ranker must select an uncertain candidate ahead of a candidate whose exploit-only score is at most 0.25 higher in at least one seed, while a folder with repeated observations loses that exploration advantage. Attribution must reproduce `raw_activity_total`, `raw_surface_total`, and `final_score` within `1e-6`, and `final_score` must equal `exploit_score + exploration` within `1e-6`. Replaying a row with attribution removed or malformed must produce the same next mean. No unqualified file may enter the normal queue, no direct override may escape the repository root, invalid line requests must fail before inspection, and a zero-candidate repository must produce an empty queue without a synthetic row. Compared with exploit-only ranking over the same 20 seeds and manifest labels, hybrid top-10 bug recall (true bug paths selected in the top 10 divided by all true bug paths) may not fall by more than 5 percentage points, and median folder coverage must improve by at least one folder or remain equal without reducing recall. The fixture must verify the Python and C# paths separately when both are available.

### R11 — Empty-result recovery

An `empty` result is evidence about one inspected location, not proof that the repository has no remaining bugs. R11 adds a bounded recovery controller around the existing learned ranker. It may use the R5/R6/R9/R10 posterior state, but it is not a CTM clone or a second neural network; its purpose is to change search direction without creating an unbounded loop.

- When the normal empty threshold is reached and at least one qualifying unopened production location remains, the stop hook enters `recovery` instead of terminating. The existing two-empty threshold remains the trigger; it is no longer sufficient by itself to stop.
- Recovery state is persisted in `.hive/bug-hunt/recovery.json` with `phase`, `attempts`, `empty_streak`, `excluded_locations`, `excluded_folders`, `lenses_used`, `coverage_by_folder`, and `last_empty_confidence`. Missing or malformed recovery state fails closed to a new recovery state and never changes legacy rank rows.
- The recovery-state schema is:
  `{"phase":"idle"|"recovery","attempts":integer 0..3,"empty_streak":integer 0..3,"excluded_locations":[string, max 128],"excluded_folders":[string, max 64],"lenses_used":[allowed lens, max 6],"coverage_by_folder":{normalized folder:string -> integer 0..1, max 64},"last_empty_confidence":finite number 0..1}`.
  Unknown fields are ignored; unknown phase or lens values, non-relative paths, duplicate entries, oversized collections, and non-finite numbers make the state malformed.
- A recovery pass still opens exactly one qualifying location and writes exactly one normal rank row. It excludes the just-inspected empty location and temporarily down-ranks its folder while another qualifying folder remains. It must not manufacture a candidate or reopen the same location solely to satisfy the recovery budget.
- Each recovery pass chooses a review lens not used by the preceding empty passes, in this stable order: `ui-event`, `configuration`, `wiring`, `persistence`, `error-reporting`, `test-contract`. The lens is review guidance and attribution metadata; it is not a seventh learned signal and does not override a direct user request.
- Empty outcomes carry `empty_confidence` in `[0, 1]`. A high-confidence empty search completed the selected lens and its available checks; a low-confidence empty search was blocked by missing context, an unavailable harness, or an incomplete inspection. Empty-row negative learning is multiplied by this confidence. Legacy rows without the field retain confidence `1.0`.
- A committed, skipped, or review-failed outcome exits recovery, clears temporary exclusions, and resets the empty streak. A recovery empty increments `attempts`. The default recovery limit is three consecutive recovery-empty passes; reaching it stops the hunt with `active: false`.
- Recovery also stops immediately when no qualifying unopened production location remains, when the committed-fix ceiling is reached, or when recovery state cannot be written safely. It never pushes, invents bugs, or commits a recovery marker as product code.
- Recovery exploration is bounded and cannot override R10's maximum bonus. Its only additional preference is coverage of qualifying folders and unused lenses; repeated empty evidence reduces the chance of returning to the same branch. If all lenses have been used, selection cycles from the beginning only when a qualifying folder remains that has not been covered in the current recovery phase; otherwise recovery stops.
- `empty_confidence` is a finite number clamped to `[0, 1]`, defaults to `1.0` for legacy rows, and is written on every `empty` rank row. A missing, malformed, or non-finite value fails closed to `1.0` for compatibility. The confidence multiplier applies only to the negative location, trust, and place updates for that empty row; it does not change the stop counters.
- The recovery controller increments `empty_streak` and `attempts` only after the normal rank row is durably appended. A committed, skipped, or review-failed row clears `recovery.json`; a crash before the row is appended leaves the prior state unchanged. A new hunt with no active recovery starts with an empty exclusion set and does not inherit temporary exclusions from an earlier hunt.
- Metadata handoff is ordered: the pass writes its selected file, scenario, outcome, confidence, and lens into `rank-pass.json`; the stop hook appends the normal rank row from that entry; only after the append succeeds does it atomically update `recovery.json` and write the next `continue.json`. Queue rewriting happens after the rank-row append and never discards the selected metadata.
- `recovery.json` is the sole source of truth for recovery phase and attempts. `continue.json` retains its existing control fields (`active`, `pause_seconds`, `ceiling`, `committed`, and `consecutive_empty`) and may expose a bounded `recovery_phase` diagnostic, but the hook never resumes or stops recovery from that diagnostic alone.
- Temporary location exclusions last only for the current recovery phase, are keyed by normalized repository-relative path, and are removed when recovery resets or stops. Folder exclusions are preferences, not hard filters: a qualifying file may be selected from an excluded folder only after no unexcluded qualifying folder remains.
- The hook validates `recovery.json` atomically before writing `continue.json`. If the state cannot be parsed, validated, or replaced, it records a structured recovery-state error, writes `active: false`, and does not claim that another pass was scheduled.
- A saved recovery branch is audit state, not learning state. The next posterior rebuild reads only the normal outcome, signals, findings, score, and confidence-weighted empty vote. It never learns from the lens, exclusion, coverage, or exploration draw. Lens metadata is bounded to the six allowed names and is ignored if malformed.

R11 is a finite-state recovery controller around the existing posterior learner. The current Thompson sampler and a deterministic state machine are sufficient; a separate neural model is not required for correctness and would make empty-result attribution harder to audit.

### R12 — Cross-layer contract adaptation

R12 addresses a class of defects that file-local ranking can miss: one layer
accepts an input contract while a downstream layer applies a different
contract. Examples include a UI/config validator accepting feature-name
characters that the implementation loop later rejects.

- The R12 detector supports Python and C# source files when the corresponding
  static adapter is available. Unsupported languages, generated files, test
  files, unreadable files, and dynamic or unresolved edges are ignored.
- A reachable edge is a statically resolved import or call edge between two
  existing production source files. The detector does not infer reachability
  from a filename, text-only mention, unresolved import, reflection, or an
  arbitrary dependency. R12 examines the direct edge and one downstream hop.
- A contract key is the normalized identifier exchanged across the edge:
  surrounding whitespace is removed and comparison is case-insensitive. A rule
  is normalized by trimming and collapsing internal whitespace while preserving
  its operator and allowed-character semantics.
- Rule comparison uses `contract_rule_version: 1`: the supported grammar is
  literal sets, character classes, ASCII/Unicode category classes, bounded
  length ranges, and conjunctions of those constraints. A detector emits a
  finite witness value only when both adapters can evaluate that grammar. An
  unsupported rule is unresolved and produces no finding. Contract-key
  normalization is adapter-defined; a case-sensitive adapter must preserve
  case and may not emit a case-folded collision.
- The built-in Python and C# adapters may emit verified edges from explicit
  `hive-contract` source annotations or the optional
  `.hive/bug-hunt/contracts.json` adapter manifest. An annotation pair must
  share an edge name and contract key; incomplete or conflicting pairs fail
  closed. The adapter API is `discover_edges(root, languages)` followed by
  `evaluate_contract(edge, contract_rule_version=1)`. The annotation scan
  reads the ranker's candidate files when the ranker calls it. Called alone it
  walks the tree once and does not enter version-control, cache, virtual
  environment, or package folders. It used to read every file under the root,
  and `src` twice, on every pass.
- A mismatch exists only when the upstream rule accepts at least one
  user-reachable value that the downstream rule rejects, with no explicit
  normalization or documented policy boundary between them. A policy boundary
  is a versioned `hive-contract-policy` declaration in the source repository
  that names the edge id and transformation/strictness rule. Intentional
  downstream strictness with a valid declaration is not a finding.
- Each finding has `coverage_version: 1`, an `edge_id`, both relative source
  paths, the shared contract key, the upstream and downstream rules, the edge
  type, and detector evidence identifying the relevant symbols or spans.
  Findings with the same normalized edge, key, and rules are one finding.
- A confirmed mismatch qualifies both endpoints. A related endpoint may enter
  the queue with zero local six-signal values only when that finding is
  concrete and verified; this is a qualified structural candidate, not a
  general exception to normal qualification.
- A newly detected, concrete mismatch is immediately eligible for the current
  queue. It receives no coverage bonus until a valid prior `committed` or
  `review-failed` row promotes its edge. Eligibility and promotion are
  separate states.
- Expansion is one hop from the selected or detector-identified anchor. It is
  limited to eight related files per anchor and sixteen unique related files
  per pass. Candidates are deduplicated by normalized repository-relative path
  and retained in ascending `(edge_id, path)` order before R5/R9/R10 scoring.
- A related candidate receives `coverage_bonus = 0.5` only when a valid
  contract finding from a prior `committed` or `review-failed` row verifies the
  edge; otherwise the bonus is `0`. The final bonus is capped at `0.5`,
  added after R10 exploration, and never changes any posterior mean or vote
  count. This is the complete coverage scoring rule.
- Selected rows may persist bounded `coverage` metadata containing
  `coverage_version`, `mode`, `edge_id`, `anchor_path`, `related_path`,
  `contract_key`, `upstream_rule`, `downstream_rule`, `edge_type`, and
  `detector_evidence`. The serialized metadata is capped at 4 KiB. Malformed,
  oversized, or unknown-version metadata is ignored without dropping the
  outcome row. Coverage metadata never becomes a vote.
- The next pass reads only valid coverage from a `committed` or
  `review-failed` rank row. Empty, skipped, stopped, or malformed rows do not
  create or promote a relationship. Rediscovery of the same edge is allowed,
  but it does not expand beyond the one-hop and per-pass bounds.
- R11 temporary exclusions apply to normalized related paths exactly as they
  apply to ordinary candidates. A direct-inspection override is inspected as
  requested and does not seed neighborhood expansion unless its detector
  result independently verifies a contract edge.
- The existing R5/R9/R10 draws, R11 recovery limits, one-location-per-pass
  rule, stop counters, and no-push rule remain unchanged.

**Independent Test:** Use a fixture in which the UI/config validator accepts a
feature ID containing safe punctuation while a downstream implementation-loop
validator rejects it. The detector identifies one normalized mismatch with
both files, the shared key, both rules, an edge id, and evidence; places the
downstream file in the bounded neighborhood queue; and preserves the six
means, trust mean, place means, R10 exploration inputs, and R11 recovery state
after the coverage term is applied.

**Acceptance Scenarios:**

1. **Given** two reachable validators with different accepted grammars,
   **When** the detector scans the production graph, **Then** it emits one
   contract-mismatch finding with both paths, the shared key, both rules, a
   stable edge id, and symbol/span evidence.
2. **Given** a verified mismatch edge, **When** the queue is built, **Then**
   the related production file may qualify despite zero local signals, within
   the per-anchor and per-pass bounds, and receives exactly the specified
   coverage bonus only when a prior qualifying outcome verified that edge.
3. **Given** unrelated files or an unresolved import, **When** the detector
   scans, **Then** no finding or neighborhood candidate is invented. The same
   applies to unsupported languages, missing endpoints, dynamic calls, and
   intentionally stricter validators with a documented policy boundary.
4. **Given** a contract finding that is committed or review-failed, **When**
   the next pass is built, **Then** its verified neighborhood receives the
   bounded coverage preference; an empty, skipped, stopped, or malformed
   result does not create or promote it.
5. **Given** legacy rank rows or malformed coverage metadata, **When** the
   next pass rebuilds, **Then** rows remain readable and the six means, trust,
   place, R10 exploration inputs, and R11 state are unchanged.
6. **Given** a queue with more than sixteen related candidates, **When** a
   pass scores it, **Then** the bound is enforced deterministically and the
   duplicate paths collapse and the one-location-per-pass rule remains true.
7. **Given** a direct-inspection override, **When** the pass inspects it,
   **Then** it does not seed neighborhood expansion unless the normal detector
   independently verifies a concrete contract edge.
8. **Given** two equivalent scans of the same snapshot and seed, **When** the
   detector and queue run, **Then** edge ids, candidate ordering, coverage
   metadata, and posterior state are identical.
9. **Given** a rule outside `contract_rule_version: 1`, a missing adapter, or
   a case-sensitive key collision, **When** the detector evaluates the edge,
   **Then** it records a structured closed-world skip and emits no finding or
   candidate.
10. **Given** a source snapshot whose contract rule or policy declaration
    changes after a coverage row was written, **When** the next pass rebuilds,
    **Then** the old edge is revalidated and its promotion/bonus is discarded
    when the edge id or rule evidence no longer matches.
11. **Given** a detector or metadata persistence failure, **When** the queue
    pass completes, **Then** it reports a structured partial failure, does not
    claim a complete queue, preserves the normal outcome row if durable, and
    never writes malformed coverage.
12. **Given** coverage metadata serialized as canonical JSON, **When** its
    UTF-8 byte length exceeds 4096, **Then** the metadata is dropped while the
    outcome row remains readable and the next posterior state is unchanged.

### R13 — Ranking accuracy

Measured on this repo's 604 outcome rows before R13: of 21 files the detector
flagged, 1 had a bug on its first open; of 81 files it did not flag, 63 did.
The fixed likelihood step still put every flagged file first, each hunt
reopened the same flagged files, and two empties plus recovery ended the hunt
before it reached recently written code. R13 corrects where the queue points.
It does not change the rebuild, the draws, the stop thresholds, or the R11
recovery limits. It does stop a new hunt from inheriting an earlier hunt's
counts.

- **No fixed finding step.** Bug likelihood has no findings term. A finding
  still qualifies a file, and it moves the file only through the sampled
  trust draw in the activity mix (R9). Finding count, then line count, still
  break ties. A queue row saved while the step existed holds a likelihood
  above `SURFACE_CAP + UNTESTED_STEP + CHANGE_STEP` times that row's own
  `change` weight; that value is rebuilt from the file. The bound uses the
  row's weight, not the whole step: with a step of 10 the whole-step bound
  would accept an old row that still carries the finding step.
- **Recent change.** Likelihood adds `CHANGE_STEP` (10.0) times a change weight
  in `[0, 1]`. The step is larger than the spread of the rest of the score, so
  a file changed in the newest few commits opens before an older file with
  stronger signals. A replay of 162 real fix commits across seven repositories
  set it: with a step of 3 the file about to be fixed was in the first five
  places 60% of the time, with 10 it was 73%, and above 10 the gain was flat.
  A tracked file that differs from HEAD has weight 1. A file last
  touched `i` commits back has weight `0.5 ** (i / 8)`, for the newest 25
  commits. An untracked `.py`, `.pyi`, or `.cs` file has no commit, so `i` is
  the number of those commits made after its modified time; at 25 or more its
  weight is 0. Outside a git repository every weight is 0. The commit count
  starts at the commit that was HEAD when the hunt began. `rank-pass.json`
  keeps that commit as `base`, and every later pass of the hunt counts back
  from it. The hunt's own fix commits therefore do not push the code written
  before the hunt out of the 25-commit window. A file that differs from
  `base`, in a later commit or in the working tree, has weight 1. When `base`
  is missing or no longer names a commit, the count starts at HEAD. A production file
  with a weight above 0 qualifies on that alone. The queue row stores the
  weight as `change`. The stop hook counts a row with `change` above 0 as a
  remaining candidate. The term is fixed, not a learned slope, and is part of
  the attribution `likelihood` component.
- **Settled files sort last.** Each outcome row stores `fingerprint`, the
  first 16 hex digits of the SHA-256 of the file's bytes when the row is
  appended. A file whose newest outcome rows are `empty` with
  `empty_confidence` of at least 0.5 on its current fingerprint is settled,
  and `settled` on its queue row is the length of that empty run. The queue
  sorts by `settled` ascending and then by the ranked order, so a settled
  file is opened only after every other qualifying file. It still qualifies
  and still counts for the stop rule. Any byte change clears it. So does a
  later `committed`, `skipped`, or `review-failed` row. A `stopped` row does
  not. A row with no fingerprint settles nothing. A `requested_file` override
  is never settled.
- **Hit lines.** A queue row with findings stores `hits`: at most 5 entries of
  `{line, text}` (text at most 120 characters), in line order. The next-pass
  message names them as hints, not confirmed bugs, and tells the pass to read
  the changed lines first when `change` is above 0.
- **Tested means named for the module.** The thin-test signal is off when a
  test file's stem equals the module stem or contains it as a whole run of
  `_`-separated parts (`test_launcher_pager_panel` covers `pager_panel`).
- **Candidate set.** The byte cap is 2,000,000, so the largest source file
  stays in the queue. A `build` folder holding a `lib*` or `bdist*` child is
  setuptools output and is not walked.
- **Fix commits.** A subject counts as a fix on `fix`, `fixes`, `fixed`,
  `fixing`, `bug`, `bugs`, `bugfix`, `bugfixes`, `hotfix`, or `hotfixes` as a
  whole word, or when it starts with `revert`.
- **Review depth.** The script tells the pass to read the whole file before an
  `empty` outcome, to start from changed lines and hit lines, to follow a call
  into another file when the result depends on it, and to write an
  `empty_confidence` under 0.5 when the file was not fully read. An R11 lens
  is where the review starts. It is not a filter: a bug that meets the step 1
  bar counts under any lens.

- **More than one fix per pass.** In this repo's rows and the H-drive copy of
  them, the next open of a file after a `committed` row was another
  `committed` or `review-failed` row 443 times in 520. One fix per pass left
  those bugs for a later hunt. After a commit the pass stays in the file it
  opened, and fixes, self-reviews, and commits each further bug as its own
  commit, up to 3 commits in one pass. The pass still opens one location and
  writes one row. The outcome is `committed` when the pass made at least one
  commit, `scenario` names every commit, and `committed` counts every commit.
- **A new hunt starts clean.** A hunt that is cancelled, or whose next pass
  never starts, leaves `recovery.json` in its recovery phase and leaves its
  counts in `continue.json`. On a hunt request the hook resets `committed`
  and `consecutive_empty` to 0 in an existing `continue.json`, keeps
  `pause_seconds` and `ceiling`, drops the old file, scenario, and outcome,
  and removes `recovery.json` before it ranks. The first queue has no
  exclusions and no lens. The script tells the pass that a new hunt starts
  both counts at 0.
- **Print.** `bug-hunt --print` writes the script as UTF-8 bytes when stdout
  has a byte buffer, so a cp1252 console or pipe does not fail on it.
- **Script order.** The script opens with the job: review one file the way a
  code review would, and fix what is wrong. Then come the pause section, where
  to look, the iteration steps, and the stop rules. The text that explains how
  the hook builds the queue (weights, draws, R10, R12, rows) is the last
  section, under a heading that says it holds no step for the pass. The script
  used to open with the stop rules and put about 900 words of ranker detail
  ahead of the review steps.
- **List candidates first.** Step 1 tells the pass to note every place in the
  file where the result is wrong before it picks one, and not to stop reading
  at the first. After a commit the pass takes the next candidate from that
  list. A candidate the pass did not get to is named in `scenario`.
- **Who decides a stop.** The hook checks the ceiling, the empty count,
  recovery, and the queue, and ends the hunt when one is met. The script tells
  the pass to write `active` true unless the user asked to stop, the ceiling
  is reached, or the queue file has no file left to open. When a pass does
  write `active` false with a valid outcome, the hook appends that pass's row
  even when its own stop test is not met. That row used to be dropped.
- **A second fix in one file.** The isolate commit merges the pass's edit onto
  HEAD from a snapshot taken before the edit. After the first commit of a pass
  that snapshot no longer matches the file. The script tells the pass to take
  a new snapshot before each further edit. When an old snapshot is used anyway
  and HEAD already holds the same edit on the same lines, the merge takes that
  edit once and does not report a conflict.
- **Hunt start cost.** The R12 annotation scan reads the ranker's candidate
  list. On this repo one scan fell from 84 seconds to under 0.1 second, on
  every pass and on the hunt request itself.

#### R13 acceptance scenarios

1. **Given** a finding file and a clean file with equal six signals, **When**
   the trust draw is negative, **Then** the clean file ranks first; when it is
   positive, the finding file ranks first.
2. **Given** two tested files with no signal and no finding, **When** one has a
   change weight above 0, **Then** only that file is in the queue and its row
   stores `change`.
3. **Given** a file whose last row is a confident `empty` on its current
   fingerprint, **When** the next hunt ranks, **Then** it sorts after an
   unreviewed file with a lower score, and it returns to ranked order after
   one byte of it changes.
4. **Given** a 500 KB source file, **When** the queue is scored, **Then** the
   file is a candidate.
5. **Given** an untracked source file older than the 25 newest commits,
   **When** change weights are read, **Then** it has none.
6. **Given** `recovery.json` in the recovery phase with two attempts and a
   `continue.json` holding two consecutive empties, **When** a hunt request
   arrives, **Then** `recovery.json` is gone, both counts are 0, and the
   queue head is the highest ranked file with no lens on it.

### R14 — Place attention that ranks

The learned parts were checked against this repo's own 583 voted rows. The check freezes the learner at the start of each block of 25 rows and compares files only inside a block, so a run of good or bad passes cannot help a score. 0.5 is a coin flip.

| Score | Result |
| --- | --- |
| Six seed weights | 0.50 |
| Six learned weights | 0.51 |
| Place by first path part, never below 0 (the R9 rule) | 0.54 |
| Place by the file's own folder, signed | 0.63 |
| Whole queue score without place | 0.53 |
| Whole queue score with the R14 place term, on the mean | 0.63 |
| Whole queue score with the R14 place term, on the draw | 0.60 |

The whole-score rows leave out the recent-change term, because rows did not store it. Bug rates by folder ran from 0% to 92%. The first path part hid that: all of `src` reads as 77%.

- **Folder.** Place attention is keyed by the folder the file sits in: the repo-relative posix path without the file name, compared without case. A root file is `.`. R11 recovery keeps the first path part for its folder preference.
- **Vote.** A place vote is measured against the repo's own bug rate `b`. `b` is (rows that found a bug + 1) / (voted rows + 2), counted over voted rows outside closed windows. With no rows `b` is 0.5. A `committed` or `review-failed` row votes `1 − b`. An `empty` row votes `−b` times its `empty_confidence`. A folder that finds bugs at the repo's rate stays at 0. A folder never opened is at 0, which is the average, not behind every opened folder.
- **Mean.** `mean = (seed × 2 + Σ vote × 0.97^age) / (2 + Σ 0.97^age)`. Age counts that folder's later voted rows, newest 0. The mean is held to −1 through 1 and is not floored at 0. The seed is a prior worth two votes, not an offset, so a saved value does not stack window after window. With seed 0 the first vote still moves the mean by one third of the vote.
- **Evidence and width.** Evidence is unchanged from R9: imaginary votes for that folder's vote count plus its decayed vote weight. Width is `sqrt(b × (1 − b)) / sqrt(evidence)` (R15; `1 / sqrt(evidence)` before it). It is not multiplied by `1 + m`: an empty row already moves its own folder, and the wider bell ranked worse in all twelve comparisons run (0.58 against 0.60 at the step of 8).
- **Score.** The place draw is held to −1 through 1, multiplied by a place step of 8, and added outside the activity squash, beside likelihood. Six-signal and trust stay inside the squash. Steps of 4, 6, 8, and 10 measured 0.56, 0.61, 0.63, and 0.63. Inside the squash at step 1 the term could not move a file past the likelihood terms.
- **Bonus.** The R10 coverage count for a folder uses the same folder.
- **Place file.** `place-local.json` and its pending copy carry `place_version` 2. A file without it is from the first-folder grain and is read as empty. Saved values are held to −1 through 1.
- **Change on the row.** An outcome row stores the opened file's `change` weight when it is above 0. It is not a vote. It is there so the recent-change step can be checked against outcomes.
- **Tested and not adopted**, on the same rows: a centred update of the six weights at three decays and three step sizes (0.48 to 0.54, no better than the seed); backing off to a parent folder when a folder has few votes (0.59 to 0.62 against 0.63); adding the file's own outcome history (0.63 to 0.66, inside the noise of this check); a draw width taken from the folder's own vote count (0.60 against 0.60).

### R15 — Reliability of the learned parts

The same frozen-block check as R14, on the same 583 voted rows, with the whole queue score and every part on its mean (0.63). The parts were then removed or drawn one at a time.

| Finding | Measure |
| --- | --- |
| Six-signal term removed | 0.63, unchanged |
| Trust term removed | 0.63, unchanged |
| Place term removed | 0.53 |
| Six mean, block-to-block movement of the active slopes | sd 0.4 to 0.6, with a draw width of 0.3 |
| Six mean at decay 0.97 | sd 0.19, whole score 0.63 |
| Surprise scale `1 + m` | mean 1.76; 557 of 583 rows store a positive score, so `m` was the recent empty share |
| Draws with `1 + m` against without, six and trust | 0.622 against 0.626; the top file differs from the mean's pick 10% against 5% |
| Place drawn at `1 / sqrt(evidence)` | 0.597; top file differs from the mean's pick 45% |
| Place drawn at the standard error of a rate | 0.618; top file differs 20% |
| Detector-finding rows: bug rate | 28%, against 63% for rows without a finding |
| Trust mean at that time | +1.33, learned mostly from 373 rows with no `findings` key |

- **Trust votes.** Only a row whose stored `findings` count is above 0 votes on trust. A row without the key has no detector result and says nothing about the detector. The vote, decay, prior, and range are the R14 place rules, so trust is the finding files' bug rate above or below the repo's own. The seed is 0.25, a prior worth two votes. The trust draw is held to −1 through 1 and multiplied by a step of 4 on finding files, inside the activity squash. On these rows trust rebuilt this way is −0.08 on average and reaches −0.47; the whole score moved from 0.628 to 0.631, and a fixed −4 would reach 0.652, so the sign the data gives is the right one.
- **Rate widths.** The trust and place draws are rates, so their bell is the standard error of a rate: `sqrt(b × (1 − b)) / sqrt(evidence)`. At this repo's bug rate that is about half the R9 width. The six slopes keep `1 / sqrt(evidence)`.
- **Surprise.** `m` is the empty share of the last ten voted rows minus the empty share of every open voted row, floored at 0. A hunt doing as well as its own record draws at the base width; a hunt in a cold streak widens the six and trust bells by the excess. On these rows the scale averaged 1.09 and was 1.0 in 17 of 22 blocks.
- **Memory.** Voted rows decay by 0.97 for the six slopes and trust, as for place. The mean then moves by less than its draw width between blocks, and the evidence of a long log is about 33 votes instead of 10.
- **Archive.** A closed record carries `trust_version` 2. A record without it, or whose trust is outside −1 through 1, was written under the R9 rule, whose values from 0 to 1 overlap the new range. Its slopes still blend; its trust reads as the seed.
- **Tested and not adopted**, on the same rows: a fixed trust (no learning), a place width of a quarter of the R9 width (0.626 but exploration of 7%), and widening the place draw by `1 + m`.

## Memory and recall

This repo's prediction memory is `docs/specs/bug-hunt/TEMP-prediction-memory.md`. It is not applied to `AGENTS.md`. The writer and the recall script run for any composer tab in this repo, including a tab with no stored name and a subagent. They are not limited to the tab named `PREDICTION_BUG_HUNT`. A composer in another workspace is not written. The writer reinserts that any-tab scope line into the memory file. This section is the requirement.

### R7 — Recall

`.cursor/hooks.json` runs `.cursor/hooks/prediction_memory_recall.py` first on `sessionStart`, then the Hive session-start hook. `beforeSubmitPrompt` runs only the recall script. Both pass `--memory docs/specs/bug-hunt/TEMP-prediction-memory.md`.

`sessionStart`, and any submitted prompt that does not open with a recall phrase, return the memory file and do not read a chat transcript. A blank or missing file adds no context.

A recall phrase must start the line. The phrases are: hey, refresh your memory; hey refresh your memory; refresh your memory; hey do you recall; do you remember; can you recall; please recall; refresh memory; total recall; do you recall; full recall; and recall. A spoken quote starts a subject search only when it follows "the user said" or "the user asked" and that quote itself starts with a phrase. A later bare mention does not start a search. A bare phrase returns the file. A phrase with a subject searches that subject: 24 simulations, depth 2, 4 branches, then 16 Thompson draws. The draw uses each branch's own match, not the tree's backed-up reward. The chat transcript is read only when those passages do not cover the subject. Memory wins on a conflict.

The recall cap is 32,000 characters. Cursor may inline the first 10,000 and put the rest in a side file.

### Memory file lookup

When the hook does not pass `--memory`, an existing `PREDICTION_MEMORY` file is used. A `~` path is expanded. A missing value is ignored. Otherwise the script walks upward for `prediction-memory.md` and stops at a `.git` directory. Its own directory counts only when that directory sits inside the working directory's project. The live hooks pass `--memory`, so that walk is not the live path.

A blank or missing file, a file larger than 2,000,000 bytes, or a file that is not UTF-8 adds no context.

### R8 — Hang-up capture

`.cursor/hooks/prediction_bug_hunt_call_end.py` runs on `sessionEnd` and is the first `stop` hook. `sessionEnd` writes for any status. A `stop` writes when status is completed, aborted, error, cancelled, or canceled. A `stop` with no status does not write. A completed `stop` is what a hang-up delivers, and it is also what an ordinary finished agent turn delivers.

The write covers any composer tab in this repo, including a tab with no stored name and a subagent. It reads user turns from `glass.realtimeVoice.callTurns` in Cursor's `state.vscdb` for that composer. It does not read `agent-transcripts`. Assistant turns are dropped. The last 20 unique user lines are kept, each cut at 240 characters. They replace the block between `<!-- call-end-capture:start -->` and `<!-- call-end-capture:end -->`. They are not appended. Text outside that block is kept.

The capture temp file is created beside the memory file, then moved onto it, so the replace stays on the same drive. The lock file stays in the system temp directory.

## Out of scope

Running the hunt inside Hive planner, auto-commit of product code, and remote upload.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: One start phrase runs exactly 1 inference pass in that turn. The pass opens 1 location and appends 1 row to `.hive/bug-hunt/rank-rows.jsonl`.
- **SC-002**: The hunt stops at 50 committed fixes by default, after R11 recovery is exhausted, or when no unopened location still qualifies. Two consecutive empty outcomes enter recovery when a qualifying unopened production location remains. A `committed`, `skipped`, or `review-failed` outcome resets the empty-search count and recovery state.
- **SC-003**: A blank pause waits 10 seconds. A pause of 0 does not wait. `--iterations` outside 1 through 200 is refused.
- **SC-004**: Each pass rebuilds the 6 weights from that repo's rank rows, draws 1 Thompson sample of those weights, mixes it with the R9 attention draws, adds the bounded R10 exploration bonus, opens the highest unopened score, and discards every draw as a learning input. An optional audit copy does not affect the next rebuild. The next pass rebuilds again. The hunt script does not fit a logistic regression after 30 rows.
- **SC-005**: One new vote on a posterior moves that posterior by about one third of the vote's credit. The six seed stays the offset; the trust and place seeds are priors (R14, R15). A `skipped` row moves every posterior by 0. A findings-zero row moves trust by 0. A vote in one folder moves other folders by 0. A non-negative slope seed is not taken below 0. Trust and place attention are not floored (R14, R15).
- **SC-006**: A passing review commits locally and does not push. A failed review that is not a secret or a product decision restores that iteration's uncommitted edits and records `review-failed`.
- **SC-007**: Detector trust and place attention rebuild from the same voted rows as the six weights. Empty rows on finding files lower later trust, below 0 when the repo's other rows find bugs. Empty rows in one folder take that folder's attention below 0 when the repo's other rows find bugs. A folder that finds bugs more often than the repo's rows as a whole rises above 0. Rank rows persist `findings` and that pass's mix `score`. No pass index or epsilon coin decides the next file.
- **SC-008**: R10 adds at most `0.25` native score units after the R9 exploit score. Its attribution components reproduce `raw_activity_total`, `raw_surface_total`, and `final_score` within `1e-6`, and malformed or absent attribution cannot change the next posterior mean. A direct override validates repository containment, supported source type, and optional line guidance before inspection.
- **SC-009**: After two consecutive empty outcomes with qualifying unopened locations remaining, recovery opens a different location. It prefers a different qualifying folder when one exists and uses a lens not used by the preceding empty passes; if only the same folder remains, a different file there is valid. Recovery stops after three consecutive recovery-empty passes, the ceiling, no qualifying location, or a validated state-write failure. A committed, skipped, or review-failed outcome resets recovery. Empty learning is scaled by persisted confidence, and legacy rows remain readable.
- **SC-010**: R12 detects the validator mismatch fixture with both source paths and conflicting rules, expands only verified one-hop production neighborhoods within eight files per anchor and sixteen files per pass, caps structural coverage at `0.5` score units, and leaves all posterior means and legacy-row behavior unchanged.
- **SC-011**: R13 keeps a detector finding from outranking a clean file when the trust draw is at or below 0, puts a production file changed in the working tree or in the newest 25 commits in the queue with a likelihood step of at most 10, sorts a file whose current bytes already came back empty after every file that has not, and keeps a source file of up to 2,000,000 bytes as a candidate.
- **SC-013**: R15 learns trust only from rows that had a detector finding, holds it to −1 through 1, takes it below 0 when finding files come back empty while the rest find bugs, draws trust and place at the standard error of a rate, keeps the surprise scale at 1 while the hunt is doing as well as its own record, and fades a vote by 0.97 per later vote.
- **SC-012**: R14 keys place attention by the file's own folder, holds its mean and its draw to −1 through 1, moves a never-voted folder by 0, takes a folder below 0 when it comes back empty while other folders find bugs, adds at most 8 score units either way outside the activity squash, and does not stack a saved place value from one window onto the next.

## Assumptions

- The hunt runs in Cursor chat on one repo. It does not run inside the Hive Planner process, and it does not push or upload.
- Each repo learns only from its own `.hive/bug-hunt/rank-rows.jsonl`. Repos do not share a posterior. A row has no timestamp, so decay follows row order.
- Ranking mixes six-signal, detector-trust, and place-attention draws, then adds the bounded R10 exploration bonus after the R9 exploit score. Draws are discarded as learning inputs, although an audit copy may be persisted. Jsonl persists `findings`, `score`, and optional bounded attribution. There is no findings-present bonus and no three-commit folder rotation.
- The seed 0.7118, 3.3024, 1.0245, -0.1424, 0.0, and 0.0 is the start of each rebuild. 0.884 is the fitted median AUC of the 3:25 AM check, and 0.946 is the inflated file-order figure, not a seed. The first weight multiplies log1p of the fix-commit count. The other five multiply the raw signals. Those slopes do not stay fixed once rank rows exist.
- A skipped row is logged and casts no vote. `committed` and `review-failed` pull toward that file's signals. `empty` pulls away. The same vote sign updates detector trust when the file had a finding, and updates place attention for that file's folder.
- Exploration includes R9 posterior sampling and the R10 bounded uncertainty/coverage bonus. It is not an epsilon, an every-Nth step, or a fixed findings bonus. Findings are not a seventh six-signal weight.
- Empty-result recovery is a bounded controller around the existing learner, not a CTM clone or a second neural network. Recovery state and lenses are audit metadata; only confidence-scaled normal outcomes update learning.
- R12 contract adaptation is a bounded detector and dependency-neighborhood mechanism. It supports the available Python and C# adapters, uses normalized verified one-hop contract edges, and does not add a learned weight or replace the R5/R9/R10 score. Coverage is a deterministic capped bonus derived only from valid prior committed or review-failed findings and is audit-only.
- The scenario classifier may use 0.65 and 0.35 on P(real bug) only after 30 completed rows, and it must not override a confirmed bug or a record-and-skip secret, product decision, or missing harness. That classifier is not the ranker. The ranker does not switch to a logistic regression after 30 rows.
- A blank pause is 10 seconds. The default ceiling is 50 committed fixes. `--iterations` accepts 1 through 200. `0` pause does not wait.
- The stop hook is `py -3.11 .cursor/hooks/bug_hunt_continue.py`. Active false at the start of a pass means the previous continue token was used.

## Continual learning beyond the residual (outline, not the live rebuild)

The live rebuild stays the seed offset plus a decayed residual. This section is the production shape on top of that, and the hook runs it.

Three memories, not one average:

- **Fast window.** The counter is per repo and survives hunts. A hunt's fix ceiling of 50 is not the window. A voted cycle is one appended row whose outcome is `committed`, `review-failed`, or `empty`. `skipped`, `stopped`, and any other outcome do not count. The hook stamps `window` with the open id on that row as it appends. The open id and the count live in `slope-windows.json` under `open`. The count is the number of voted rows in `rank-rows.jsonl` that carry that id. After a crash the hook recounts those rows. It does not trust a stale number in `open` over the log.
- **Window close.** When a recount reaches 200 and `closed` has no record for that id, append one record: the id, cycle count 200, the six slopes, trust, and `trust_version` 2 (R15). The record stores the fast mean from before the shrink. It has no place map. Then write `.hive/bug-hunt/place-local.json` with the current place map, reset slopes to the seed and trust to its seed of 0.25 (R15), and reload place from that file. The reset does not clear `continue.json`, the opened set, the empty-search count, or the commit ceiling. The next open id starts at count 0. Rows stamped with a closed id are not votes.
- **Slow archive.** `slope-windows.json` is append-only for `closed` and is the long-term memory. A window that already has a closed record opens on the last-five blend, and residual votes add on top of that blend. The blend is the last five closed windows, weights 1, 1/2, 1/4, 1/8, 1/16, divided by the sum of the weights that exist. One window blends as itself. There is no pull back toward the original seed. The place file is the map for the window id it stores. A place file with no matching id is rebuilt, so an earlier folder at 0 does not freeze the next close. The file carries `place_version` 2. A file without that mark was written at the old first-folder grain and is read as empty (R14).

**Donor precedence.** Donors apply only when this repo has no closed window. The list is `.hive/bug-hunt/donors.json`, a JSON object whose `donors` array is ordered. Each entry is a repo root or a direct path to `slope-windows.json`. Relative entries resolve from this repo root and may point outside it. The first entry that resolves to an archive with at least one valid closed window is the donor. Later entries are fallbacks, not a blend. A path that resolves to this repo's own archive is skipped. A record that is non-finite, below the slope floor, or whose cycle count is not 200 is skipped. A record without `trust_version` 2, or whose trust is outside −1 through 1, was written under the R9 trust rule, whose values overlap the new range; its slopes are used and its trust reads as the seed (R15). The chosen donor then uses its own last-five blend, with no pull back to the original seed, on slopes and trust only. No donor list means no borrowing. The hook does not invent sibling repos.

**What is committed.** The hook is the only committer of the archive. When a window closes it makes one local commit whose only file is `slope-windows.json`. It does not push, and it does not stage the fix, `place-local.json`, or `donors.json`. The app's isolated fix commit does not stage the archive. If that archive commit fails, the file stays on disk and a later close retries. A donor reads a committed archive, not a dirty working tree. A repo with no git keeps the file and skips the commit. `place-local.json` and `donors.json` are gitignored. Install adds those two ignore lines and does not delete `slope-windows.json`. The app writes `donors.json` if it wants a donor. The app still opens `rank-pass.json` and does not read the archive to choose a file. The prompt says rows in the open window are votes, and rows stamped with a closed window id are not. The scenario classifier still counts every completed row in the log.

A `skipped` or `stopped` row is not stamped and is not counted. A stamped row whose outcome is not a vote is not counted. The first window, with no closed record, opens on the original seed. The hook writes `slope-windows.json` and `place-local.json`, and it commits the archive when a window reaches 200.
