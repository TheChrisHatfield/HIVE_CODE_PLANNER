# Spec gap review: ten loops, pager_system

Written for: the engineer who codes the next pager change, and the operator who signs off the spec.

## Method

Ten loops, each taking the previous loop's gaps, checking them against the spec, the code and tests, and then the Rosetta and the sources. Two-second pause between loops. A gap is recorded only with the spec line that shows it, and a fill only with a source window or a code check.

| Loop | Check | Finding |
|---|---|---|
| 1 | Mechanical: requirement and task coverage, numbering | 15 requirements have no task mapped to them. The duplicate "T0" was a regex artifact (T0.1 and T0.2 matched), not a real duplicate. |
| 2 | Read the 15 unmapped requirements | Most are covered by TX8 (prose only, no test IDs). R13, R21 and R40 are not in TX8. |
| 3 | CLI against R20 | Every R20 command exists. R20 omits four that exist: `resolve`, `wait-reply`, `diag`, `brief`. |
| 4 | Source fills for trust, scope, latency, logs | Trust: the community probe wraps outside text as untrusted, and S11 gates channel senders. Scope: S07 says tool access is a permission allowlist, so scope comes from the runtime, not the pager. Latency: only the 3.1 s community figure, which is activation, not `wait`. Logs: no source. |
| 5 | Are the gaps tested? | R9 (one watcher per slot) has no test. R7 (`wait` latency) has no timing test. The untrusted wording is tested in `brief`, not in the wake prompt, so R14 and R40 have no test on the prompt itself. R41 says the brief documents scope, but the brief has no scope text. |
| 6 | Decisions against requirements | TX5 says one source file and one test file. Actual: `pager.py` 1,414 lines (R31 limit 1,350), `pager_diag.py` 252, `pager_listen.py` 97, `mcp_server.py` 1,965, `test_pager.py` 1,330 (R31 limit 700), `test_pager_listen.py` 121. R31 itself says "not yet enforced". This is the largest gap. |
| 7 | Operations: log growth | `pager.log` is 151 bytes a line, so it reaches 50 MB at about 348,000 lines. D4's 50 MB revisit rule covers the archive only. The log has no rule. |
| 8 | Platform and decision status | D27 still says keep shell form, and nothing marks it superseded. D30 supersedes it for the listener hook. |
| 9 | Consolidate | Gaps G1–G8 below. |
| 10 | Apply | Spec edits, decisions D34–D35, tasks TL18–TL23. |

## Gaps and fills

| # | Gap | Fill and evidence | Where it lands |
|---|---|---|---|
| G1 | R7 mixes two latencies: `wait` on local disk and the idle-chat wake | The wake figure (3.1 s) is community activation latency (S13), not `wait`. Split the requirement. | R7 edited; R66 holds the activation measurement |
| G2 | R20 omits four commands | Code check (`pager --help`). | R20 edited |
| G3 | R41 (scope) is not the pager's to enforce, and the brief has no scope text | S07: tool access is an allowlist set by the runtime. The wake prompt already says pages never widen the task. | R41 edited; TL21 adds the sentence to the brief |
| G4 | R9 and R7 have no tests | Code check: no test for one watcher per slot, no timing test for `wait`. | TL18, TL19 |
| G5 | R14 and R40 have no test on the wake prompt | `_wake_prompt` carries no body and says bodies are untrusted; the probe wording (S13) supports the wrap. No test pins it. | TL20 |
| G6 | TX5 and R31 contradict the code | Measured sizes above. | D34 (module boundary), D35 (test split), TL22 |
| G7 | `pager.log` has no size rule | Measured growth rate. D4 covers the archive only. | D35 (same 50 MB revisit), TL23 |
| G8 | D27 and D30 disagree on the hook shell | D30 supersedes D27 for the listener. | D27 marked superseded |

## Not gaps (checked and closed)

- **R13 (trust=human needs operator confirm):** tested (`test_trust_human_needs_operator_confirm...`).
- **R17 (`import`):** tested (three calls in `test_pager.py`). The earlier "no test" was a grep on the wrong file.
- **T0 duplicate:** a regex artifact.
- **R21 (Windows, pathlib):** the code uses `pathlib` and the `py -3.11` launcher; no contrary evidence.

## Still open

- TX8 is prose. It should be replaced by the test IDs listed in TL18–TL21 once those tests exist.
- The idle-chat latency and the hook timeout maximum (R66, TL6) need a live run.
