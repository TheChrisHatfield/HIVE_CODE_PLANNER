# Tasks: bug-hunt

















<!-- ROSETTA-NAV -->

















## Agent navigation (Rosetta Stone)

















Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before executing tasks.

















- **Spec:** [`spec.md`](./spec.md)








- **Plan:** [`plan.md`](./plan.md)








- **Delta micro:** [`bug-hunt.md`](../../delta/20_micro/bug-hunt.md)

















- [x] Spec and micro brief








- [x] `bug_hunt.py` script render and install








- [x] CLI `bug-hunt`








- [x] `tests/test_bug_hunt.py`








- [x] R4 chat-trigger matcher for derivative hunt phrases








- [x] R3 bootstrap + handoff deploy install








- [x] R3 Home **Loop controls** → Bug hunt Enable → `run_project_bug_hunt_install`








- [x] Ranking robustness: NaN-on-read, integer digit strings (`2.0`), skip junk opened entries, case-insensitive cache skip, Signals as a type not a factory, MemoryError on ranking paths, finally-block temp cleanup, persist findings and score on jsonl








- [x] R5 and R6 rolling ranker: rebuild the six score weights from `.hive/bug-hunt/rank-rows.jsonl`, decay them by row order, and draw one Thompson sample per pass. Replace the fixed slopes in `bug_hunt.py` and the logistic-regression-after-30-rows instruction in the hunt script








- [x] R9 attention (US4): spec written; implement sibling posteriors in `src/hive_planner/bug_hunt.py` — detector trust and place attention, draws mixed into `rank_queue_score` / `score_unopened` / `advance_rank_pass` and discarded as learning inputs. An audit copy may remain in pass state. No epsilon, no every-Nth, no `FINDINGS_PRESENT_BONUS`, no three-commit rotation. Persist `findings` and final `score` on each jsonl row. Hook copies those from `rank-pass.json`; do not require them on `continue.json`.








- [x] R9 tests: `tests/test_bug_hunt.py` — empty-on-finding lowers trust vs seed; empty-in-folder lowers that folder vs seed; equal six-score does not force findings-first; residual mismatch widens the next draw; skipped rows do not vote on attention; missing `score`/`findings` keys; root-folder `.`; single-folder queue; append copies queue fields before rewrite; list-shaped findings count as 0; all-missing scores leave `m` at 0.








- [x] R9 prompt: `render_agent_prompt` and installed hunt script describe rebuild / sample / discard for trust and place attention. Drop the 30-row logistic instruction when R9/R6 land.








- [x] R10 exploration: add the bounded uncertainty/coverage bonus after the R9 exploit score without changing posterior updates, qualification, or stop rules.








- [x] R10 attribution: persist versioned attribution on queue rows and selected rank rows, preserve legacy-row compatibility, enforce the 4 KiB row bound, and write non-learning calibration records to `.hive/bug-hunt/calibration.jsonl`.







- [x] R10 direct override: validate repository containment, symlink resolution, supported source type, file existence, and line range for `requested_file` / `requested_line`; record the override without creating a line-level location or vote.







- [x] R10 fixtures: add Python and C# candidate fixtures with `ground-truth.json`, 20 fixed seeds, exploit-only comparison, top-10 recall, folder coverage, attribution arithmetic, malformed legacy data, empty queues, and override failures.







- [x] R10 prompt and hook wiring: carry override metadata, copy valid findings/score/attribution before queue rewrite, and keep audit artifacts outside the learning inputs.







- [x] R11 recovery state: persist bounded empty-result recovery state, confidence, temporary exclusions, folder coverage, and unused review lenses; validate and replace the state atomically.







- [x] R11 recovery controller: after the normal empty threshold, choose a different qualifying branch, scale empty learning by confidence, and stop after three recovery-empty passes, queue exhaustion, ceiling, or a state-write error.







- [x] R11 prompt and hook wiring: carry recovery metadata, copy confidence/lens fields before queue rewrite, reset state on real outcomes, and keep lenses, exclusions, coverage, and exploration draws out of learning inputs.







- [x] R11 generated artifacts: update `render_agent_prompt`, `.cursor/commands/bug-hunt.md`, `scripts/bug-hunt.md`, and `.hive/bug-hunt/AGENT_PROMPT.md` in the same change as the controller and stop-hook implementation; do not update prompt text independently.







- [x] R11 fixtures: cover legacy rows, malformed recovery state, schema bounds and duplicate/path rejection, confidence-weighted empty updates, lens rotation and exhaustion, folder diversion and fallback, reset on real outcomes, crash ordering, atomic-write failure, and recovery stop conditions.
















## R12 implementation tasks

- [x] R12-01 [P] Implement `contract_rule_version: 1`, finite witness evaluation, adapter-specific key normalization, and versioned `hive-contract-policy` declarations; reject unresolved, unsupported, generated, test, and undocumented-strictness cases.
- [x] R12-02 Extend bounded production call/dependency graph discovery with the `discover_edges` / `evaluate_contract` adapter boundary and deterministic one-hop reachability.
- [x] R12-03 Implement R12 mismatch detection and deterministic duplicate/path-bound handling (8 related files per anchor, 16 related files per pass).
- [x] R12-04 Integrate immediately eligible zero-signal candidates and distinguish eligibility from prior-outcome promotion; apply the capped `0.5` bonus without changing posterior means, R10 exploration, or stop rules.
- [x] R12-05 Wire `ContractFinding` and validated coverage metadata through rank-pass → continue hook → rank row → next queue, including R11 exclusions, direct overrides, and 4 KiB UTF-8 row-bound failure-closed handling.
- [x] R12-06 Add Python/C# fixtures, ground truth, intentional-strictness and unresolved-edge negatives, deterministic replay, malformed metadata, bound, and posterior/recovery invariance tests.
- [x] R12-07 Add detector → candidate → queue → outcome → next-pass integration coverage and verify no false success on partial detector or persistence failure.
- [x] R12-08 Regenerate prompt/artifacts with R12 instructions only alongside runtime wiring, run the full bug-hunt test suite and spec-drift validation, and complete the integration wiring audit.
- [x] R12-09 Test stale-edge invalidation, adapter/rule-version disagreement, cross-platform edge-ID replay, multiple-anchor rejection, and malformed detector output without false success.

## R13 implementation tasks

- [x] R13-01 Remove the fixed finding step from `bug_likelihood`; rebuild a stored likelihood that is above the current terms; update the tests that locked the step.
- [x] R13-02 Add `_recent_changes` (HEAD diff, newest 25 commits, untracked modified time on the commit timeline), the `CHANGE_STEP` likelihood term, the `change` queue field, and qualification on a change alone.
- [x] R13-03 Store `fingerprint` on outcome rows; sort settled files after unreviewed ones with `coverage_sort_key`; keep overrides out of it.
- [x] R13-04 Store detector `hits` on queue rows and pass hits, change, and settled notes through the next-pass message.
- [x] R13-05 Match a test file to its module by whole `_` parts; raise the byte cap to 2,000,000; skip setuptools `build` output; count plural and past-tense fix subjects.
- [x] R13-06 Count a `change` row as a candidate in the stop hook; regenerate the command, packet, script copy, and hook copy.
- [x] R13-07 Script text: review depth, lens is a start not a filter, new qualifying and likelihood wording.
- [x] R13-08 Start a new hunt clean: clear a stale `recovery.json`, reset the counts in `continue.json`, and say so in the script. Write `--print` output as UTF-8.
- [x] R13-10 Script text: after a commit the pass stays in its file and commits each further bug on its own, up to 3 commits.
- [x] R13-11 Replay test against the H-drive repo copies: rewind to the parent of real fix commits and compare where the old and new rankers place the fixed file. Result over 162 fix commits in seven repos: old ranker first five places 31%, median place 11; R13 with a change step of 3, 60% and 4; change step raised to 10 from the sweep, 73% and 3.
- [x] R13-12 Hand the ranker's candidate list to the R12 annotation scan, and make the scan's own walk skip version-control, cache, and package folders. One scan on this repo fell from 84 seconds to under 0.1 second.
- [x] R13-13 Keep the commit a hunt started from as `base` in `rank-pass.json` and count recent changes back from it, so the hunt's own commits do not age the code written before it. A 40-pass replay hunt opened all 23 recently changed files with the base and 18 without it.
- [x] R13-14 Script order: the job first, the review steps before the ranker detail, the ranker detail last under its own heading. Step 1 lists every candidate before one is picked.
- [x] R13-15 Stops: the script tells the pass to write `active` true unless the user asked to stop, the ceiling is reached, or the queue is empty. The hook keeps the row of a pass that wrote `active` false when its own stop test is not met, and a count that is not a number no longer ends the chain.
- [x] R13-16 Tested and not adopted, from the same replay data: a discount for commits that touch many files (no change), and a bonus for a file changed more than once in the window (first place 26% to 31%, first five places unchanged).
- [x] R13-17 Bound a stored likelihood by its own row's `change` weight, so a row saved with the old finding step is rebuilt now that the change step is 10.
- [x] R13-18 Start signal: a message about the hunt's own feature, script, spec, results, or changes is not a request, and neither is a "why", "when", or "did" question about a hunt. A request does not reset a hunt that is waiting its pause.
- [x] R13-19 Isolate commit: an edit HEAD already holds on the same lines is taken once, so a second fix in one pass commits from the first snapshot. The script tells the pass to take a new snapshot before each further edit.
- [x] R13-20 Tested and not adopted, on the 162 replay cases: keeping the untested bit when another signal is on, using it for the likelihood step alone, and a cross-file wiring signal. None raised the full score (first five places 73% now, 70% to 73% for the variants).
- [ ] R13-09 Run one live hunt and compare its outcome mix with the pre-R13 rows (operator-run).

## R14 implementation tasks

- [x] R14-01 Measure the learned parts on this repo's 583 voted rows with the learner frozen per block of 25 rows. Six learned weights 0.51, first-folder place 0.54, own-folder signed place 0.63 (0.5 is a coin flip).
- [x] R14-02 Key place attention by the file's own folder (`_place_folder`). Recovery keeps the first path part.
- [x] R14-03 Measure place votes against the repo's bug rate, decay them by 0.97, hold the mean to −1 through 1 with no floor at 0, and treat a saved value as a prior worth two votes (`_place_base`, `rebuild_place`).
- [x] R14-04 Add the place draw outside the activity squash at a step of 8 (`_place_term`, `rank_queue_score`), and record it signed in attribution.
- [x] R14-05 Mark `place-local.json` and its pending copy with `place_version` 2, and read an unmarked file as empty.
- [x] R14-06 Store the opened file's `change` weight on its outcome row.
- [x] R14-10 Draw the place sample at width `1 / sqrt(evidence)`, without the `1 + m` factor.
- [x] R14-07 Script text for the new place rule; regenerate the command, packet, and script copy.
- [x] R14-08 Tested and not adopted: a centred update of the six weights, back-off to a parent folder, a per-file history term, and a draw width from the folder's own vote count.
- [ ] R14-09 After the next 100 voted rows, repeat the frozen-block check with the stored `change` weight in the score (operator-run hunts supply the rows).

## R15 implementation tasks

- [x] R15-01 Measure each learned part and each draw on the 583 voted rows: parts removed one at a time, draws against means, mean movement against draw width, the surprise scale's actual value, and the bug rate of finding rows against the rest.
- [x] R15-02 Trust votes only on rows with a finding, measured against the repo's bug rate, signed, range −1 through 1, seed 0.25 as a prior; one `_rebuild_rate` for trust and place; `TRUST_STEP` 4 in `_trust_term`.
- [x] R15-03 Draw trust and place at the standard error of a rate (`_rate_spread`).
- [x] R15-04 Surprise `m` is the excess of recent empties over the log's own empty share; stored scores no longer enter it.
- [x] R15-05 `ROW_DECAY` 0.97 for the six slopes and trust.
- [x] R15-06 Archive: a closed record's trust outside −1 through 1 is from the R9 rule and reads as the seed; slopes still blend.
- [x] R15-07 Script text for the new rules; regenerate the command, packet, and script copy.
- [x] R15-08 Separate review pass over the R14 and R15 diff for defects.

## Active task

















**R12 cross-layer contract adaptation** — complete. The normalized detector,
bounded neighborhood queue, coverage metadata handoff, fixtures, generated
prompt wiring, and end-to-end validation are complete. R5/R6/R9/R10/R11
behavior remains the compatibility baseline.

















R12 remains documentation-only until the task slice is selected by CodeSpec.

**R13 ranking accuracy** — R13-01 through R13-08 and R13-10 through R13-20 complete. The fixed finding step is gone, recent change and settled order are in the queue, the recent-change count is held at the hunt's first commit, the annotation scan no longer walks the tree on every pass, the script leads with the review, and the generated artifacts carry the new text. R13-09, a live hunt compared against the earlier rows, is open.

**R14 place attention that ranks** — R14-01 through R14-08 and R14-10 complete. Place attention is keyed by the file's own folder, can go below 0, remembers longer, and is added outside the activity squash. R14-09, a repeat of the check once rows carry the change weight, is open.

**R15 reliability of the learned parts** — R15-01 through R15-08 complete. Trust learns only from finding rows and is measured against the repo's bug rate, rate draws use the standard error of a rate, the surprise scale measures a cold streak instead of the empty share, and votes fade by 0.97.

















## Validation log

















```text








2026-10-20








- tests/test_bug_hunt.py + bootstrap init + launcher bug_hunt/agent templates: 34 passed








- hive_planner spec-drift-check --feature bug-hunt: ok








- Installed command, always-on rule, packet, and scripts/bug-hunt.md into this repo








2026-11-06








- `py -3.11 -m pytest tests/test_bug_hunt.py -q`: 241 passed








- `py -3.11 -m hive_planner spec-drift-check --feature bug-hunt`: ok








- R5/R6/R9 task state reconciled; R10 remains open pending implementation
2026-11-09
- `py -3.11 -m pytest tests/test_contract_adaptation.py tests/test_bug_hunt.py -q`: 259 passed
- `py -3.11 -m hive_planner spec-drift-check --feature bug-hunt`: ok
- R12 detector, bounded queue, coverage handoff, Python/C# fixtures, and generated prompt wiring completed








```

















## After each implementation task — Integration wiring audit (required)

















- [x] Traced caller → handler → core (no layer break)








- [x] No false success when a sub-step failed or was skipped








- [x] Integration-level validation evidence attached








- [x] See `.cursor/rules/integration-wiring-audit.mdc`

















Before Continual Learning promotion, run `py -3.11 -m hive_planner spec-drift-check` (see `.hive/spec-kit/WORKFLOW.md`).



