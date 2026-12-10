# Rosetta delta: pager_system (wake of an idle chat)

Written for: the engineer who will code the next pager change, and the operator who signs off the spec.

## Method

- Source of truth: `planning.rosetta` in `context-library/sources/imported/PAGER_WAKE_CARTRIDGE-2.md` (63 hook IDs).
- Sources: 29 converted text files in `context-library/sources/external/pager-wake-rosetta/` (S01–S26, plus S18b and S83301 as extras).
- Three mining passes, 2 seconds apart, each rerunning the delta and the spec-coverage check. Output was identical across all three passes, so the delta is stable.
- Coverage check is a keyword match on the hook ID or its last word. It can over-count (for example `context.delta`, `spec.flow`), so treat "covered" as "mentioned", not "specified".

## Coverage

| Measure | Result |
|---|---|
| Hook IDs in the Rosetta | 63 |
| Hook sections found in the Rosetta | 63 |
| Hooks with a source hit | 63 |
| Hooks mentioned in spec or tasks | 9 |
| Hooks mentioned in pager code | 6 |
| Hooks the Rosetta itself marks unverified | 9 |
| Uncovered hooks relevant to waking an idle chat | 36 |
| Uncovered hooks outside the pager's scope | 18 |

Unverified hooks (per the Rosetta): `communication.transport`, `communication.endpoint_addressability`, `anthropic.channel_ingress`, `anthropic.channel_notification`, `anthropic.channel_design`, `execution.async_rewake`, `execution.listener_rearming`, `execution.insertion_point`, `execution.extended_idle`.

Out of scope for the pager (protocol, discovery, planning, research, workflow): `protocol.a2a`, `research.source_registry`, `planning.open_exploration`, `discovery.embedded`, `discovery.manifest`, `discovery.scale_to_zero`, `discovery.interface_declaration`, `interface.decoupling`, `interface.prompt_pipeline`, `interface.event_source_decoupling`, `research.open_questions`, `meta.anchor_policy`, `planning.coverage_check`, `planning.problem_discovery`, `context.restoration`, `workflow.blueprint_first`, `agent.state_layers`, `anthropic.channel_common_core` (its channel content is covered by D23).

## Gaps found and where they go

| # | Rosetta hook | What the sources say | Gap in the spec | Where it lands |
|---|---|---|---|---|
| G1 | `execution.activation_confirmation` | Delivery acknowledgement is not proof of execution. Proposed states: ACCEPTED, ROUTED, MESSAGE_SUBMITTED, ACTIVATION_REQUESTED, EXECUTION_STARTED, MESSAGE_CONSUMED. | The pager stops at "pending" and "read". Nothing records that a wake fired, so a wake that never led to a `wait` is invisible. | R65, TL5 |
| G2 | `execution.extended_idle` | Idle duration and listener lifetime are different things. Validation is pending at 10 min, 1 h, 2 h, 3 h and 24 h. | TL3 tests only one idle case. The maximum hook timeout is not stated in S17. | R66, TL6 |
| G3 | `agent.lifecycle`, `agent.state_detection` | Five layers: app process, session, listener, inference, message. An idle model does not mean a dead listener. | `status` reports the listener and the message only. The session's busy or idle state is not exposed. | R67, TL7 |
| G4 | `session.addressability` | Four identities: process ID, endpoint, session ID, client ID, each with its own lifetime. | The binding (D21) uses the session ID. The spec did not say that the PID must never be used for binding. | D21 |
| G5 | `communication.endpoint_addressability` | Endpoint ownership varies. A Windows session registry entry exposes `messagingSocketPath` (a named pipe) and `peerFeatures` containing `notify_idle`. Neither is documented in S10, S11, S16 or S17. | Unknown whether these are usable or stable. Using them to inject input would be undocumented. | D22, TL8 |
| G6 | `execution.input_traceability`, `anthropic.sdk_input_pathway` | Programmatic input is verified only for processes the caller launches (`--input-format stream-json`). | An open VS Code window is not launched by the pager, so the owned-process path (D14) cannot wake it. | D24 |
| G7 | `anthropic.channel_*` | Channels are start-time only (issue #83301, closed). Queued events are delivered on the next turn (S11). The idle-wake bug #44380 is open. | Channels were never ruled out explicitly in the spec. | D23 |
| G8 | `execution.persistent_listener` | Transport independence: stdin, socket, queue, or file. | The listener polls a file. The choice was implicit. | D21 |
| G9 | `interface.programmatic_submission` | S22 (VS Code chat participants) has no programmatic send. The command route in S20 is generic and does not list Claude Code's panel commands. | No verified command route for an open window. | D24 |
| G10 | Source coverage | S24–S26 (channel-plugin code searches) return a GitHub sign-in page. No contents were retrieved. | Three sources are empty. | TL9 |

## Changes to the spec

- **R65**: Activation confirmation. When the listener exits 2 it records the page ID in `pager.log`. A page that was woken and is not taken by `wait` within `ack_within_s` is shown as `woken_untaken` in `status`. A transport acknowledgement is never counted as execution.
- **R66**: Idle validation. The wake chain is tested at each idle duration (immediate, 10 min, 1 h, 2 h, 3 h, 24 h). The hook timeout actually accepted by Claude Code is recorded from the run, not assumed.
- **R67**: `status` reports the listener layer and the message layer for each slot separately. Process and inference states stay out of v1 unless a documented signal exists.
- **D21**: Binding is by session ID only. The PID is used for liveness only. The endpoint address is not used. The listener polls a file, so it does not depend on stdin or a socket.
- **D22**: The named pipe and `notify_idle` in the session registry are undocumented. They are not used to inject input in v1. Read-only investigation only, with operator approval (TL8).
- **D23**: Channels are not a v1 wake path. Revisit when #44380 closes.
- **D24**: The VS Code command route is rejected for v1 because no verified command exists. The owned-process wake (D14) stays for closed sessions only, because an open window is not ours to resume.

## What this does not settle

- Whether an `asyncRewake` listener survives a 1-hour, 2-hour, 3-hour or 24-hour idle. Only a live run can answer that (TL6).
- Whether the session registry's pipe is stable across restarts. Only TL8 can answer that, and only with approval.
- Whether Claude Code's panel exposes a command to submit a prompt. S22 and S20 do not say.
