<!--
meta:title: Planning Rosetta Stone
meta:hook_id: planning.rosetta
meta:search: Planning Rosetta Stone
meta:purpose: Legend and navigation key for the full planning thread
meta:audience: Agentic coding agents, Cursor, human maintainers
meta:usage: Search for "Planning Rosetta Stone" or hook planning.rosetta before planning or coding
meta:format: semantic-markdown-with-hook-tags
meta:status: active
meta:scope: repo-wide
meta:priority: critical
meta:anchor_version: v1
-->
# Planning Rosetta Stone

This file is the legend and navigation key for the entire planning thread. It is designed so a coding agent can search for "Planning Rosetta Stone," find this document, and use the hooks, live links, and coverage map here to decompress the thread into the right conceptual layers instead of treating the thread as one flat block of text. Markdown headings and concise declarative structure are recommended for persistent AI memory and context files, while Cursor supports file-based context loading and outline-based reading strategies for long documents.[^16_1][^16_2][^16_3]

## Purpose

Use this file as the top-level legend for:

- what concepts exist in the thread,
- where those concepts live in the generated documents,
- how they relate to each other,
- and which hook to use when retrieving deep context for planning, coding, bug fixing, or change review.[^16_4][^16_5]


## How to use

1. Search for the concept or use the Hook Index below.
2. Open the linked document(s) in the same context window.
3. Follow the hook's "unlocks" guidance to load deeper context only when needed.
4. Prefer linked repo documents over raw thread recall whenever a concept has already been distilled.

## Legend conventions

- **HOOK_ID** = stable concept anchor.
- **UNLOCKS** = deeper concepts or files to load next.
- **PRIMARY FILES** = first destination files for that concept.
- **THREAD COVERAGE** = what portion of the thread this hook summarizes.
- **LIVE LINKS** = repo-relative markdown links so the agent can open the actual file directly.

***

## [HOOK:planning.rosetta]

**HOOK_ID:** `planning.rosetta`

**Meaning:** Top-level legend for the full thread.

**PRIMARY FILES:**

- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)
- [START_HERE.md](../START_HERE.md)
- [AGENTS.md](../AGENTS.md)

**UNLOCKS:**

- `context.delta`
- `workflow.tools`
- `context.cartridge`
- `change.impact`
- `context.document_sourcing`
- `memory.shared_graph`
- `representation.graph_native`

**THREAD COVERAGE:** Full-thread navigation and decompression layer.

***

## [HOOK:context.delta]

**HOOK_ID:** `context.delta`

**Meaning:** The three-level Delta model used to organize planning and coding context.

**PRIMARY FILES:**

- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)
- [agentic-coding-blueprint.md](./agentic-coding-blueprint.md)
- [START_HERE.md](../START_HERE.md)

**UNLOCKS:**

- Holistic docs
- Macro docs
- Micro feature briefs
- spec/task alignment

**THREAD COVERAGE:** Core conceptual model for the whole system.

***

## [HOOK:workflow.tools]

**HOOK_ID:** `workflow.tools`

**Meaning:** Division of labor between Perplexity, Spec Kit, Cursor, and continual learning.

**PRIMARY FILES:**

- [agentic-coding-blueprint.md](./agentic-coding-blueprint.md)
- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)

**UNLOCKS:**

- `workflow.blueprint_first`
- `spec.flow`
- `memory.agents_md`
- `runtime.inspect`

**THREAD COVERAGE:** Tool-role strategy and planning stack design.

***

## [HOOK:workflow.blueprint_first]

**HOOK_ID:** `workflow.blueprint_first`

**Meaning:** Planning and conceptual grounding happen before coding.

**PRIMARY FILES:**

- [agentic-coding-blueprint.md](./agentic-coding-blueprint.md)
- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)

**UNLOCKS:**

- `workflow.git_handoff`
- `spec.flow`
- `context.cartridge`

**THREAD COVERAGE:** Blueprint-first reasoning and context narrowing.

***

## [HOOK:workflow.git_handoff]

**HOOK_ID:** `workflow.git_handoff`

**Meaning:** Git carries durable planning context into coding sessions.

**PRIMARY FILES:**

- [context-handoff-and-automation.md](./context-handoff-and-automation.md)
- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)

**UNLOCKS:**

- branch structure
- commit ordering
- context persistence
- CI review flow

**THREAD COVERAGE:** Git-based context transport and continuity.

***

## [HOOK:memory.agents_md]

**HOOK_ID:** `memory.agents_md`

**Meaning:** Durable workspace truth stored in `AGENTS.md`.

**PRIMARY FILES:**

- [AGENTS.md](../AGENTS.md)
- [context-handoff-and-automation.md](./context-handoff-and-automation.md)
- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)

**UNLOCKS:**

- memory promotion policy
- CI governance
- continual learning integration

**THREAD COVERAGE:** Durable memory, promotion rules, and repo truth.

***

## [HOOK:cursor.rules]

**HOOK_ID:** `cursor.rules`

**Meaning:** Scoped Cursor behavior constraints.

**PRIMARY FILES:**

- [START_HERE.md](../START_HERE.md)
- [AGENTS.md](../AGENTS.md)
- [starter-kit/README.md](../starter-kit/README.md)

**UNLOCKS:**

- startup loading
- execution guardrails
- change-impact rule layer

**THREAD COVERAGE:** Rule usage, startup loading, and scoped behavior.

***

## [HOOK:spec.flow]

**HOOK_ID:** `spec.flow`

**Meaning:** Spec Kit clarification -> spec -> plan -> tasks workflow.

**PRIMARY FILES:**

- [agentic-coding-blueprint.md](./agentic-coding-blueprint.md)
- [starter-kit/spec-kit-agent-integration.md](../starter-kit/spec-kit-agent-integration.md)
- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)

**UNLOCKS:**

- feature lifecycle
- planning refinement
- task generation

**THREAD COVERAGE:** Spec-driven development flow and integration.

***

## [HOOK:context.cartridge]

**HOOK_ID:** `context.cartridge`

**Meaning:** Portable context package between planning and coding.

**PRIMARY FILES:**

- [cartridge-schema-v1.md](./cartridge-schema-v1.md)
- [cartridge-schema-v1-updated.md](./cartridge-schema-v1-updated.md)
- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)

**UNLOCKS:**

- schema details
- translation rules
- compiler pipeline
- source retrieval layer

**THREAD COVERAGE:** Cartridge concept and transport role.

***

## [HOOK:context.cartridge_schema]

**HOOK_ID:** `context.cartridge_schema`

**Meaning:** File and field structure for the cartridge.

**PRIMARY FILES:**

- [cartridge-schema-v1.md](./cartridge-schema-v1.md)
- [cartridge-schema-v1-updated.md](./cartridge-schema-v1-updated.md)

**UNLOCKS:**

- manifest schema
- classification rules
- compilation targets
- promotion rules

**THREAD COVERAGE:** Schema details and translation mechanics.

***

## [HOOK:context.document_sourcing]

**HOOK_ID:** `context.document_sourcing`

**Meaning:** Tertiary context from multi-format source documents.

**PRIMARY FILES:**

- [cartridge-document-sourcing-extension.md](./cartridge-document-sourcing-extension.md)
- [context-library-structure-guide.md](./context-library-structure-guide.md)
- [document-context-metadata-standard.md](./document-context-metadata-standard.md)

**UNLOCKS:**

- source library layout
- metadata rules
- retriever behavior
- tertiary context policy

**THREAD COVERAGE:** Shift from PDF-only to generalized source ingestion.

***

## [HOOK:context.tri_level]

**HOOK_ID:** `context.tri_level`

**Meaning:** Primary / Secondary / Tertiary context hierarchy.

**PRIMARY FILES:**

- [START_HERE.md](../START_HERE.md)
- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)
- [cartridge-document-sourcing-extension.md](./cartridge-document-sourcing-extension.md)

**UNLOCKS:**

- context budgeting
- retrieval limits
- file loading order

**THREAD COVERAGE:** Context prioritization model.

***

## [HOOK:context.library]

**HOOK_ID:** `context.library`

**Meaning:** Centralized document/source library structure.

**PRIMARY FILES:**

- [context-library-structure-guide.md](./context-library-structure-guide.md)
- [cartridge-document-sourcing-extension.md](./cartridge-document-sourcing-extension.md)

**UNLOCKS:**

- normalization
- source categories
- chunk storage
- indexes

**THREAD COVERAGE:** `/context-library/` design for retrieval and maintenance.

***

## [HOOK:context.metadata]

**HOOK_ID:** `context.metadata`

**Meaning:** Metadata standard for source-derived fragments.

**PRIMARY FILES:**

- [document-context-metadata-standard.md](./document-context-metadata-standard.md)
- [context-library-structure-guide.md](./context-library-structure-guide.md)

**UNLOCKS:**

- document schema
- chunk schema
- provenance rules
- promotion metadata

**THREAD COVERAGE:** Metadata and traceability standards.

***

## [HOOK:compiler.pipeline]

**HOOK_ID:** `compiler.pipeline`

**Meaning:** Cartridge Compiler architecture and ingestion flow.

**PRIMARY FILES:**

- [cartridge-compiler-implementation.md](./cartridge-compiler-implementation.md)
- [cartridge-schema-v1-updated.md](./cartridge-schema-v1-updated.md)

**UNLOCKS:**

- scanning
- normalization
- chunking
- indexing
- emission

**THREAD COVERAGE:** Multi-format compiler implementation direction.

***

## [HOOK:change.impact]

**HOOK_ID:** `change.impact`

**Meaning:** Change-impact lift for coding, bug fixing, and patch validation.

**PRIMARY FILES:**

- [change-impact-lift.md](./change-impact-lift.md)
- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)
- [AGENTS.md](../AGENTS.md)

**UNLOCKS:**

- `change.levels`
- `change.bugfix_mode`
- `change.validation`

**THREAD COVERAGE:** Causal effect awareness before editing.

***

## [HOOK:change.levels]

**HOOK_ID:** `change.levels`

**Meaning:** Primary / Secondary / Tertiary change model.

**PRIMARY FILES:**

- [change-impact-lift.md](./change-impact-lift.md)
- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)

**UNLOCKS:**

- patch risk classification
- dependency awareness
- scope management

**THREAD COVERAGE:** Layered change classification.

***

## [HOOK:change.bugfix_mode]

**HOOK_ID:** `change.bugfix_mode`

**Meaning:** Special bug-fix behavior with causal chain awareness.

**PRIMARY FILES:**

- [change-impact-lift.md](./change-impact-lift.md)

**UNLOCKS:**

- failing symptom analysis
- test targeting
- anti-overfit patching

**THREAD COVERAGE:** Bug-fix-specific risk handling.

***

## [HOOK:change.validation]

**HOOK_ID:** `change.validation`

**Meaning:** Validation policy by impact level.

**PRIMARY FILES:**

- [change-impact-lift.md](./change-impact-lift.md)
- [starter-kit/.cursor/rules/validation.mdc](../starter-kit/.cursor/rules/validation.mdc)

**UNLOCKS:**

- test strategy
- doc refresh checks
- task completion gates

**THREAD COVERAGE:** Multi-level validation expectations.

***

## [HOOK:automation.ci_memory]

**HOOK_ID:** `automation.ci_memory`

**Meaning:** CI/CD governance for memory updates.

**PRIMARY FILES:**

- [context-handoff-and-automation.md](./context-handoff-and-automation.md)
- [AGENTS.md](../AGENTS.md)

**UNLOCKS:**

- proposal workflow
- dedupe policy
- review gates

**THREAD COVERAGE:** Automated memory promotion governance.

***

## [HOOK:integration.cl_spec]

**HOOK_ID:** `integration.cl_spec`

**Meaning:** Continual Learning and Spec Kit integration — behavioral truth in specs, operational truth in AGENTS.md.

**PRIMARY FILES:**

- [cl-spec-integration.md](./cl-spec-integration.md)
- [context-handoff-and-automation.md](./context-handoff-and-automation.md)
- [../starter-kit/spec-kit-agent-integration.md](../starter-kit/spec-kit-agent-integration.md)
- [../.cursor/rules/cl-spec-integration.mdc](../.cursor/rules/cl-spec-integration.mdc)

**UNLOCKS:**

- `spec.flow`
- `memory.agents_md`
- `automation.ci_memory`
- `change.validation`

**THREAD COVERAGE:** Memory/spec drift governance and CL candidate rejection policy.

***

## [HOOK:workflow.project_bootstrap]

**HOOK_ID:** `workflow.project_bootstrap`

**Meaning:** Bootstrap a new Hive agent profile directory from starter templates via `hive_planner init`.

**PRIMARY FILES:**

- [project-bootstrap-guide.md](./project-bootstrap-guide.md)
- [specs/project-bootstrap-v1/spec.md](./specs/project-bootstrap-v1/spec.md)
- [specs/starter-kit-v2/spec.md](./specs/starter-kit-v2/spec.md)
- [../src/hive_planner/bootstrap.py](../src/hive_planner/bootstrap.py)

**UNLOCKS:**

- one-folder-one-profile workflow
- starter-kit / bootstrap_templates copy
- detectable repo root via `is_repo_root()`
- `--profile full` starter-kit v2 (pyproject, CI stub, src/tests)
- optional `--git-init`

**THREAD COVERAGE:** New project scaffolding without mutating Hive source tree.

***

## [HOOK:repo.starter_files]

**HOOK_ID:** `repo.starter_files`

**Meaning:** Inventory of the generated repo artifacts from this thread.

**PRIMARY FILES:**

- [starter-kit/README.md](../starter-kit/README.md)
- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)

**UNLOCKS:**

- bootstrap checklist
- repo assembly
- required file verification

**THREAD COVERAGE:** Starter-kit generation and file coverage.

***

## [HOOK:memory.shared_graph]

**HOOK_ID:** `memory.shared_graph`

**Meaning:** Temporary and permanent shared knowledge stores for Hive — repos offload graph reflections; a promote gate curates into permanent memory.

**PRIMARY FILES:**

- [delta/20_micro/shared-graph-memory-v1.md](./delta/20_micro/shared-graph-memory-v1.md)
- [specs/shared-graph-memory-v1/spec.md](./specs/shared-graph-memory-v1/spec.md)
- [../src/hive_planner/graph_store.py](../src/hive_planner/graph_store.py)

**UNLOCKS:**

- `representation.graph_native`
- staging vs permanent tiers
- CLI `graph offload` / `graph promote`

**THREAD COVERAGE:** HIVE_CODE_DEV_1 shared-memory architecture (temp/permanent, hub curation).

***

## [HOOK:representation.graph_native]

**HOOK_ID:** `representation.graph_native`

**Meaning:** Knowledge as typed graph nodes and labeled edges (not flat documents); text is interchange, graph is the compute representation.

**PRIMARY FILES:**

- [specs/shared-graph-memory-v1/spec.md](./specs/shared-graph-memory-v1/spec.md)
- [delta/20_micro/shared-graph-memory-v1.md](./delta/20_micro/shared-graph-memory-v1.md)
- [delta/10_macro.md](./delta/10_macro.md)

**UNLOCKS:**

- node/edge schema
- relationship types (`supports`, `depends_on`, …)
- promote rules for dangling endpoints

**THREAD COVERAGE:** Graph-node design discussion from HIVE_CODE_DEV_1.

***

## [HOOK:meta.anchor_policy]

**HOOK_ID:** `meta.anchor_policy`

**Meaning:** Rules for adding and reusing hooks.

**PRIMARY FILES:**

- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)
- [planning-rosetta-stone-generation-template.md](./planning-rosetta-stone-generation-template.md)
- [planning-rosetta-stone.md](./planning-rosetta-stone.md)

**UNLOCKS:**

- new hook creation
- duplicate prevention
- anchor governance
- Rosetta generation for other agentic systems

**THREAD COVERAGE:** Meta-tag governance and long-term reuse.

***

## [HOOK:runtime.inspect]

**HOOK_ID:** `runtime.inspect`

**Meaning:** Boundary traces and MCP inspect tools for a running Hive Planner GUI. mcp-serve stays a separate process. Opt-in DAP listen is on mcp-serve (`hive_inspect_dap` / `HIVE_INSPECTOR=1`). Agent-driven break/step/locals are HD-I006 MCP tools on mcp-serve, not on the GUI. No OpenTelemetry in the tkinter GUI (desktop R5).

**PRIMARY FILES:**

- [hive-desktop-v1 spec](./specs/hive-desktop-v1/spec.md) (R6c)
- [hive-desktop-v1 plan](./specs/hive-desktop-v1/plan.md)
- [hive-desktop-v1 tasks](./specs/hive-desktop-v1/tasks.md)
- [Voice_Bot spec](./specs/Voice_Bot/spec.md) (R39 live launcher + T058)

**UNLOCKS:**

- `workflow.tools`
- `change.validation`
- `voice.experience`

**THREAD COVERAGE:** Agent-accessible execution inspect for MCP/UI control; talk-path proof stays Voice_Bot.

***

## [HOOK:next.files]

**HOOK_ID:** `next.files`

**Meaning:** Remaining artifacts implied by the thread but not yet fully generated.

**PRIMARY FILES:**

- [thread-outline-with-metatags.md](./thread-outline-with-metatags.md)
- [change-impact-lift.md](./change-impact-lift.md)

**UNLOCKS:**

- impact packet schema
- project-map template
- test-map template
- change-impact rule file

**THREAD COVERAGE:** Future implementation backlog from the thread.

***

## Voice_Bot hook block (extracted from tertiary Mushi source)

**Source:** `context-library/sources/imported/Mushi AI_Cursor a.md` (`[HOOK:*]` blocks, lines ~1816–2450). These anchors are extracted here so a repo-only agent can decompress `docs/specs/Voice_Bot/spec.md`. **PRIMARY FILES in the Mushi blocks are research placeholders, not repo paths.** Treat them as proposals until copied into a spec or plan. Anchors are condensed; the Mushi block is the full text.

***

### [HOOK:voice.experience]

**HOOK_ID:** `voice.experience` · **Meaning:** Grok-like conversational coding. Continuous voice; delegate without ending the session; discuss while work runs; grounded progress; follow-ups, interruption, explicit cancel. Dictation plus read-aloud alone does not satisfy it.
**UNLOCKS:** `agent.handoff`, `voice.interruption`, `voice.results`, `change.validation`

***

### [HOOK:integration.strategy]

**HOOK_ID:** `integration.strategy` · **Meaning:** Native-first investigation with a separate, labeled ACP fallback. Never describe a separate CLI session as the existing native chat.
**UNLOCKS:** `cursor.native_chat`, `cursor.mcp`, `cursor.acp`, `cursor.extension`

***

### [HOOK:cursor.native_chat]

**HOOK_ID:** `cursor.native_chat` · **Meaning:** Four separate questions about the active native conversation: submit an external turn; target the active conversation; read native progress or context; replace the native voice provider. No undocumented commands or UI automation as core architecture.
**UNLOCKS:** `research.capabilities`, `cursor.extension`, `cursor.mcp`, `integration.strategy`

***

### [HOOK:cursor.mcp]

**HOOK_ID:** `cursor.mcp` · **Meaning:** Cursor calling a local voice tool is not an external service pushing a turn into chat. Test whether a listening tool blocks concurrent work. MCP is optional for a Pipecat-to-ACP bridge.
**UNLOCKS:** `cursor.native_chat`, `voice.pipeline`, `cursor.rules`

***

### [HOOK:cursor.acp]

**HOOK_ID:** `cursor.acp` · **Meaning:** Persistent bidirectional JSON-RPC client for `agent acp`: initialize, authenticate, sessions, prompts, updates, permissions, cancellation. Revalidate executable, framing, methods, and schemas on the selected release. Session ownership is separate from native IDE chat.
**UNLOCKS:** `agent.sessions`, `agent.events`, `agent.permissions`, `research.capabilities`

***

### [HOOK:cursor.print_mode]

**HOOK_ID:** `cursor.print_mode` · **Meaning:** Noninteractive CLI output. Keep as a smoke test or constrained automation route only. Not a substitute for session, permission, or cancellation semantics.
**UNLOCKS:** `cursor.acp`, `integration.strategy`

***

### [HOOK:cursor.extension]

**HOOK_ID:** `cursor.extension` · **Meaning:** In-editor layer: capture editor context; start, stop, mute, transcript, task status, and approval controls; open files and show changes; manage the voice service lifecycle. Revalidate Cursor extension APIs before use. Configuration APIs do not give native-chat control.
**UNLOCKS:** `editor.context`, `cursor.mcp`, `agent.permissions`, `cursor.native_chat`

***

### [HOOK:editor.context]

**HOOK_ID:** `editor.context` · **Meaning:** Versioned snapshot tying spoken references to editor state: workspace, path, selection, document version, dirty state, diagnostics. Detect changes after capture. Ask before saving. Reconcile stale edits rather than overwrite (spec: block and tell the user; no automatic reconcile).
**UNLOCKS:** `agent.handoff`, `change.impact`, `change.validation`

***

### [HOOK:voice.pipeline]

**HOOK_ID:** `voice.pipeline` · **Meaning:** Audio transport and session lifecycle; route tool requests to editor or coding adapters; feed results back. Verify callbacks, timeouts, and concurrency by test, not by inferring from a cancellation setting.
**UNLOCKS:** `voice.moshi`, `agent.handoff`, `voice.results`, `voice.interruption`

***

### [HOOK:voice.moshi]

**HOOK_ID:** `voice.moshi` · **Meaning:** Full-duplex audio is not reliable transcription. Do not assume stock Moshi emits structured tool calls or faithfully narrates external results. Test transcription, tool selection, and result narration as independent checks.
**UNLOCKS:** `voice.pipeline`, `voice.results`, `resource.constraints`, `research.capabilities`, `voice.llamacpp_rag`

***

### [HOOK:voice.grok_reference]

**HOOK_ID:** `voice.grok_reference` · **Meaning:** Grok is a behavioral reference only. Proposed tool names are not recovered Cursor schemas. An optional Grok-backed prototype is not a required dependency.
**UNLOCKS:** `agent.handoff`, `voice.experience`, `research.capabilities`

***

### [HOOK:agent.handoff]

**HOOK_ID:** `agent.handoff` · **Meaning:** Narrow delegation. Coding tools: submit, status, queue follow-up, diff, cancel. Editor tools: context, navigate, show diff. No unrestricted shell from the voice controller. Validate arguments; bind each request to a workspace and task.
**UNLOCKS:** `agent.sessions`, `editor.context`, `agent.permissions`, `security.boundaries`

***

### [HOOK:agent.sessions]

**HOOK_ID:** `agent.sessions` · **Meaning:** Track voice sessions, coding sessions, tasks, tool calls, protocol requests, and snapshots separately with explicit ID mappings. Serialize coding turns per session; queue follow-ups; dedupe retries; define disconnect, reconnect, timeout, and shutdown. Never map "latest CLI session" to "current native chat."
**UNLOCKS:** `agent.events`, `voice.interruption`, `cursor.acp`, `change.validation`

***

### [HOOK:agent.events]

**HOOK_ID:** `agent.events` · **Meaning:** Normalized event names: `transcript.final`, `context.snapshot`, `task.started`, `task.progress`, `task.awaiting_approval`, `task.completed`, `task.failed`, `speech.interrupted`. Keep provider messages behind adapters. Preserve raw events for diagnosis.
**UNLOCKS:** `agent.sessions`, `voice.results`, `agent.permissions`

***

### [HOOK:agent.permissions]

**HOOK_ID:** `agent.permissions` · **Meaning:** Bind each approval to the exact request, action, arguments, workspace, and task. Never auto-approve writes or commands. Keep protocol reading active while waiting. Handle denial, timeout, disconnect, and shutdown. Start with visible UI approval; ambient speech is not authorization.
**UNLOCKS:** `security.boundaries`, `change.validation`, `cursor.extension`

***

### [HOOK:voice.interruption]

**HOOK_ID:** `voice.interruption` · **Meaning:** Stop talking stops playback. Cancel the task requests coding cancellation. Ending audio does not terminate unrelated work. Cancellation does not revert edits. Record requested and acknowledged as distinct states.
**UNLOCKS:** `agent.sessions`, `voice.pipeline`, `change.validation`

***

### [HOOK:voice.results]

**HOOK_ID:** `voice.results` · **Meaning:** Short spoken summaries separate from full written results. Speak meaningful milestones, not tokens. Use actual task evidence. A completed turn is not proof of success. Tests not run must not be reported as passed. No "I fixed it" before a supported outcome.
**UNLOCKS:** `agent.events`, `voice.moshi`, `change.validation`

***

### [HOOK:security.boundaries]

**HOOK_ID:** `security.boundaries` · **Meaning:** Privacy and execution limits for the local integration: limit captured content and exclude secrets; authenticate local service connections; validate paths and restrict workspace access; validate tool arguments; never turn model output into executable commands; separate conversation from execution authorization.
**UNLOCKS:** `agent.permissions`, `editor.context`, `resource.constraints`

***

### [HOOK:resource.constraints]

**HOOK_ID:** `resource.constraints` · **Meaning:** Pin model checkpoint and backend; recheck hardware and OS claims on the selected configuration; measure audio latency and resource use; record licensing; separate optional cloud references from the runtime. Do not promote old hardware estimates to fixed requirements.
**UNLOCKS:** `voice.moshi`, `voice.pipeline`, `research.capabilities`, `voice.llamacpp_rag`

***

### [HOOK:research.capabilities]

**HOOK_ID:** `research.capabilities` · **Meaning:** Evidence register for consequential claims: component, version, claim, test, result, evidence. Covers native chat submit and targeting, ACP schemas, extension registration, Pipecat concurrency, and Moshi transcription, tools, and grounding. Record unsupported and unresolved capabilities explicitly.
**UNLOCKS:** `cursor.native_chat`, `cursor.acp`, `voice.pipeline`, `voice.moshi`, `voice.llamacpp_rag`

***

### [HOOK:voice.llamacpp_rag]

**HOOK_ID:** `voice.llamacpp_rag` · **Meaning:** Operator llama.cpp Moshi-RAG chat (Profile A). Research (v1.0, `--n-cpu-moe`, TurboQuant, MoE-APEX, expert LRU) is tertiary. Spec R41 is execution truth. Load the feature Rosetta, not raw papers, unless a hook PRIMARY FILE is missing.

**PRIMARY FILES:**

- [Voice_Bot llama.cpp research Rosetta Stone](./specs/Voice_Bot/llamacpp-research-rosetta-stone.md)
- [Profile A applicability cartridge](./specs/Voice_Bot/research/profile-a-applicability-cartridge.md)
- [Concept graph (principle transfer)](./specs/Voice_Bot/research/concept-graph-emergent.md)
- [Voice_Bot spec.md](./specs/Voice_Bot/spec.md) (R41)

**UNLOCKS:** `research.llamacpp_v1`, `research.n_cpu_moe`, `research.turboquant`, `research.moe_apex`, `research.moe_expert_cache`, `resource.constraints`

***

## Coverage check

The hooks above cover the major complexity strands developed across the thread:

- high-level planning strategy
- Perplexity / Spec Kit / Cursor role split
- Delta context model
- Git handoff and persistence
- durable `AGENTS.md` memory
- scoped Cursor rules
- spec-driven flow
- cartridge transport model
- cartridge schema and translator logic
- generalized document sourcing
- tertiary context policy
- context-library design
- metadata standards
- compiler implementation plan
- change-impact lift
- primary / secondary / tertiary change awareness
- bug-fix mode
- validation policy
- CI memory governance
- startup loading and repo anchors
- shared graph memory (staging/permanent)
- graph-native representation
- Voice_Bot llama.cpp RAG research (`voice.llamacpp_rag` → feature Rosetta + cartridges)

This coverage is sufficient to recover the major concepts and their relationships without rereading the entire thread linearly.[^16_1][^16_4][^16_5]
