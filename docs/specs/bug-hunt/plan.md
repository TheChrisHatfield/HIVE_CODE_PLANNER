# Plan: bug-hunt

**Hook:** `change.bugfix_mode`, `integration.wiring_audit`  
**Spec:** [spec.md](./spec.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before editing this plan.

- **Spec:** [`spec.md`](./spec.md)
- **Delta micro:** [`bug-hunt.md`](../../delta/20_micro/bug-hunt.md)
- **Hooks:** `change.bugfix_mode`, `integration.wiring_audit`, `spec.flow`

## Approach

Keep the script text and chat-trigger matcher in `bug_hunt.py`. The CLI, project bootstrap, handoff deploy, and Controls **Bug hunt → Enable** all call `install_bug_hunt` so the Cursor command + always-on rule land in the project. The rule matches derivative "perform a bug hunt" phrasing; `is_bug_hunt_request` is the testable contract.

R9 attention lives in the same module as the six-weight rebuild. `advance_rank_pass` rebuilds six-signal mean, detector trust, and per-folder place means from `rank-rows.jsonl` (including `findings`). It draws once per six slope, once for trust, and once per candidate folder, scores the R9 mix, then adds the bounded R10 uncertainty/coverage bonus after `rank_queue_score`. Draws are discarded as learning inputs; an audit copy may remain in pass state and the selected row. Append `findings`, the final `score`, and valid attribution on each rank row, copied from `rank-pass.json` **before** the queue rewrite. Surprise reads those stored scores. Rebuilds use stored row `findings`; this pass's finding bit uses this pass's detector scan. Score all qualifying unopened files, then persist the top 50. Trust seed 1.0; place seed 0.0; same twenty imaginary votes and 0.9 decay as R5. Surprise scale `1+m` on the last ten voted rows vs stored queue scores. Do not add epsilon, every-Nth, or a fixed findings bonus. Ranking robustness (NaN on read, integer digit strings, junk opened entries, case-insensitive cache skip, Signals as a type, MemoryError, finally temp cleanup, jsonl findings/score) is a separate task and does not change the sampled mix. Tests in `tests/test_bug_hunt.py` cover trust falling after empty-on-finding rows, folder mass moving after empty rows, and equal six-draws where a finding file does not always win. Prompt text from `render_agent_prompt` describes the extra draws and R10 attribution the same way it describes the six-draw. Logic rotation and `FINDINGS_PRESENT_BONUS` go away when this lands.

R10 implementation follows R9 in the same module and hook path. Add the evidence-based exploration bonus, the versioned attribution schema, the bounded `.hive/bug-hunt/calibration.jsonl` audit record, and validated `requested_file` / `requested_line` direct overrides. Legacy rows remain readable and do not vote through attribution. Add fixture tests before enabling the new score in installed prompt copies.

R11 adds a bounded recovery controller after the existing empty threshold. Keep the current posterior learner and stop-hook ownership, but persist recovery state, rotate through unused review lenses, exclude recently empty locations/folders while alternatives remain, and scale empty-row negative learning by `empty_confidence`. Recovery has a three-pass cap and exits on a real outcome, the fix ceiling, an exhausted qualifying queue, or an atomic recovery-state write failure; it must not become a second neural model or an unbounded loop. The normal two-empty rule is therefore a recovery trigger when alternatives exist, not an unconditional stop.

Until the R11 implementation tasks are complete, the installed command, generated prompt, and stop hook intentionally retain the pre-R11 two-empty stop behavior. They must be updated together in one implementation task; updating prompt text alone would create a false-success wiring gap.

R12 adds a structural contract detector beside the existing ranker. It compares
reachable validators and consumers, emits an evidence-backed mismatch finding,
and expands only the verified one-hop production neighborhood. The expansion
is bounded, uses the existing R5/R9/R10 score for ordering, persists
audit-only coverage metadata, and never updates posterior weights directly.
The detector owns normalized contract-key/rule comparison, stable edge ids,
closed-world handling for unresolved or unsupported edges, and deterministic
deduplication. `call_graph.py` owns statically resolved Python edges; an
adapter registry exposes `discover_edges(root, languages)` and
`evaluate_contract(edge, contract_rule_version=1)` for Python and optional C#
adapters. The detector returns a versioned `ContractFinding` or a structured
closed-world skip. `bug_hunt.py` owns candidate qualification, the bounded
coverage bonus, and rank-pass persistence. `bug_hunt_continue.py` copies
validated coverage before queue rewrite and applies R11 exclusions.
Implementation must prove the
UI/configuration-to-downstream-validator case without turning all imports or
dependency edges into hunt locations.

R13 corrects where the queue points, in the same module and hook path. `bug_likelihood` loses its fixed finding step and gains a bounded recent-change term read from git by `_recent_changes`. Outcome rows gain a content `fingerprint`, and `coverage_sort_key` places a file whose current bytes already came back empty after every unreviewed file. Queue rows gain `change`, `settled`, and detector `hits`, and the hook passes them into the next-pass message. The rebuild, the draws, the stop rule, and R11 recovery are unchanged. `rank-pass.json` keeps the hunt's first commit as `base`, and `_recent_changes` counts back from it. `advance_rank_pass` hands its candidate list to `detect_contract_findings`, so the annotation scan reads those files and does not walk the tree. `render_agent_prompt` builds the script from named parts and puts the ranker detail last. The hook saves the row of a pass that wrote `active` false before the hook's own stop test is met.

R14 changes how place attention learns and how much it counts, in the same rebuild, draw, and discard loop. `rebuild_place` keys a vote by the folder the file sits in, measures it against the repo's own bug rate, decays it by 0.97, and holds the mean to −1 through 1 with no floor at 0. A saved place value is a prior, not an offset. `rank_queue_score` adds the place draw times 8 outside the activity squash. The six weights and trust are unchanged: a frozen-block check on this repo's rows found no update rule that made the six weights rank better than their seed. `place-local.json` carries a version mark so first-folder values are not read at the new grain. Outcome rows store `change`.

R15 makes the rest of the chain behave the same way. Trust is the second rate posterior through the same `_rebuild_rate`: it votes only on rows that carried a finding, is measured against the repo's bug rate, is signed, and starts at a mild prior of 0.25. The trust and place bells are the standard error of a rate (`_rate_spread`), the surprise scale is the excess of recent empties over the log's own share, and `ROW_DECAY` is 0.97 so the six mean moves less between passes than its own draw width. A closed-window record whose trust was written under the R9 rule keeps its slopes and reads its trust as the seed.

## File targets

| File | Change |
|------|--------|
| `src/hive_planner/bug_hunt.py` | R10 scoring plus R12 detection integration, candidate qualification, coverage bonus, and persistence; R13 likelihood terms, change weights, fingerprints, settled order, and hit lines; R14 place folder, place vote and mean, place step, place file mark, and `change` on outcome rows; R15 trust as a rate posterior, rate draw widths, excess-empty surprise, decay 0.97 |
| `src/hive_planner/bug_hunt_continue.py` | direct override, recovery state, and validated R12 coverage handoff; R13 change candidates and focus note |
| `src/hive_planner/sandbox_rank_detect.py`, `scripts/sandbox_rank_detect.py` | R13 fix-commit subject match |
| `src/hive_planner/contract_adaptation.py` | R13 annotation scan over a given file list, and a pruned walk when called alone |
| `src/hive_planner/call_graph.py` | Bounded statically resolved Python edges and the R12 adapter boundary |
| `.cursor/commands/bug-hunt.md`, `scripts/bug-hunt.md`, and `.hive/bug-hunt/AGENT_PROMPT.md` | Generated R11/R12 instructions, updated only with runtime wiring |
| `tests/test_bug_hunt.py` | R10/R11/R12 unit and integration coverage |
| `tests/fixtures/bug_hunt/` | Python/C# mismatch fixtures, ground truth, policy declarations, and negative cases |
| `docs/specs/bug-hunt/spec.md` | R10/R11/R12 behavioral contract |
| `docs/specs/bug-hunt/tasks.md` | R10/R11/R12 task state |

## Validation

R10 and R11 remain documentation-only until their implementation tasks are
completed. R12 is documentation-only until its task slice is selected. When
implementation begins, validate score, attribution, calibration, direct-
override, recovery-state, lens-rotation, confidence-weighted updates,
malformed-state handling, reset semantics, and stop-hook wiring together; do
not treat fixture-only arithmetic as sufficient integration evidence. R12
must additionally validate the detector → related candidate → queue → outcome
chain, deterministic bounds/order, negative cases, metadata limits, and prove
that all posterior and recovery state is unchanged by coverage metadata.

```powershell
py -3.11 -m pytest tests/test_bug_hunt.py -v
py -3.11 -m hive_planner spec-drift-check --feature bug-hunt
```
