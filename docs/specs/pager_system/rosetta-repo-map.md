# Rosetta to repo map: pager_system

Written for: the engineer who codes the next pager change, and the operator who reviews the spec.

## Why this exists

The Rosetta copy imported for the pager (`context-library/sources/imported/PAGER_WAKE_CARTRIDGE-2.md`) gives 35 pager-relevant hooks no resolvable PRIMARY FILES. Some point at "inline discussion", some have no primary entry at all, and one says "repository paths not supplied". This map fills those in from the repo and the downloaded sources.

The bounce that found this was three checks:

1. **Rosetta edges:** 0 UNLOCKS point at a missing hook. 31 PRIMARY FILES entries do not resolve. Of those, 3 are web links for hooks whose sources (S13, S16, S17) are already downloaded, and 3 are A2A links (S01–S03).
2. **Cartridge to Rosetta:** 102 hook-like citations in the cartridge do not exist in the imported copy. The cartridge's `planning.rosetta`, `compiler.pipeline`, `context.document_sourcing` and `memory.shared_graph` do exist in the repo legend `docs/planning-rosetta-stone.md`. So the imported copy is a separate, incomplete Rosetta, and the cartridge depends on the repo one. Most of the other citations are code names from the Voice_Bot work.
3. **Hook to source:** the mapping below.

## Map

| Hook | Repo file(s) | Sources | Status |
|---|---|---|---|
| `execution.async_rewake` | `scripts/pager_listen_hook.py`, `src/hive_planner/pager_listen.py` | S17 (asyncRewake, timeout), S13 (probe), S16 (8-wake cap) | Built, tested offline (9 + 2 tests). Live unproven. |
| `execution.listener_rearming` | `pager_listen.py` (`listen`), `.claude/settings.local.json` (Stop hook) | S17 (Stop event), S13 | Built. Rearm happens at turn end only. Lifetime test is TL6. |
| `execution.persistent_listener` | `pager_listen.py` (file polling, 1 s) | S13 | Built. Polls the mailbox, so it does not depend on stdin or a socket (D21). |
| `execution.activation_gap` | `pager_listen.py` (`listen_start`, planned R70) | S13, S16 | Planned (TL13). Delivery is not execution. |
| `execution.activation_confirmation` | `pager.py` (`wait`, planned R65 `woken_untaken`) | S06, S13, S17 | Planned (TL5). |
| `execution.extended_idle` / `_activation` | TL3 and TL6 live runs | S13, S17 | Open. Durations 10 min to 24 h not yet run. |
| `execution.input_traceability` | `pager.py` (`_spawn_wake`, owned-process wake) | S07, S23 (stream-json input) | Owned processes only (D24). |
| `execution.input_pathway` / `common_patterns` | `pager.py` (`_send_wake` over stdin) | S07, S23 | Only for processes the pager launched. |
| `pager.deterministic_routing` | `pager.py` (`page`, `wait`, `ack`, `serve_once`) | none external (repo spec R1–R64) | Built. Routing needs no LLM. |
| `pager.activation_boundary` | `pager.py` (routing) and `pager_listen.py` (activation), split in D21 | S13 | Built as two layers. |
| `session.addressability` | `hive-pager.toml` (`session`), `pager.py` (`session_live`) | S17 (session_id on stdin), S13 (four identities) | Binding by session ID (D21). PID is liveness only. |
| `agent.session_routing` | `hive-pager.toml` (`session` per slot) | S17 | Built for agent06 once bound (TL1a). |
| `agent.existing_session_targeting` | `pager_listen.py` (session check) | S17 | Built, bound by session ID. |
| `agent.state_layers` / `agent.lifecycle` | `pager.py` (`status`, planned R67 listener layer) | S16 (`session.state` for mods), S13 | Planned (TL7). Session busy or idle is not exposed to hooks. |
| `agent.availability` / `agent.state_detection` | `pager.py` `session_live`, `pager_listen.listener_live` | S13, S16 | Partly built. |
| `agent.event_activation` | `pager_listen.py` | S17, S13 | Built through the Stop hook. |
| `anthropic.channel_*` (7 hooks) | none (D23) | S10, S11, S13, S83301 | Rejected for v1: start-time flag, queued delivery, org policy. |
| `interface.programmatic_submission` / `interface.insertion_point` | none (D24) | S20, S22 | Rejected for v1: no verified command for the open window. |
| `interface.execution_path_equivalence` | none | Rosetta prose only | Not applicable to v1. |
| `agent.platform_agnostic_activation` | `scripts/pager_stop_hook.py` (in-turn continuation, R42), `scripts/pager_listen_hook.py` (idle wake) | S17 | Two adapters, one per case. The continuation adapter is not installed. |
| `execution.functional_parity` | `pager_listen.py` plus TL12 | Rosetta (SRC-004 to SRC-009) | Open until TL12 runs. |

## Corrections to the earlier counts

- Measured: the imported copy has 159 headings (135 `[HOOK:]`, 24 `[CTX:]`) covering 78 unique IDs. Of those, 63 unique IDs carry a `**HOOK_ID:**` line. The "63 hooks" in `rosetta-delta.md` is the 63 with a HOOK_ID line. The other 15 IDs exist only as headings, so the delta's 63 figure is correct for hooks but is not the full set of IDs.
- Of the 9 hooks the earlier delta marked "unverified", the sources add evidence for `execution.async_rewake` (a community live report in S13, and first-party use in the `security-guidance` plugin, also in S13). The other eight have no new source evidence.

## What the cartridge needs (recorded, not changed here)

- `cartridge/source-context.md` retrieved MoshiRAG, a latent-space paper and an ACP chat export for the `pager_system` feature. The imported pager copy is titled "ACP protocol update" because its exported H1 was the ACP chat, so retrieval matched on the wrong title. Fix the title, and exclude unrelated documents for `pager_system`.
- `cartridge/mappings/source-map.json` names three targets that do not exist: `micro/pager_system.md`, `specs/pager_system.specseed.md`, `rules/pager_system.mdc.seed`.
- The cartridge has no pager micro brief. The pager's only context is the imported Rosetta and this repo's spec.
