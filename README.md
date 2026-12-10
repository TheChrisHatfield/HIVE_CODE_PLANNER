# HIVE — ( Hierarchical, Inference, Versatile Engine ) Code Planner

Prompting alone does not give an agentic coding agent enough context for successful deployment in the software development process. Spec-Driven Development closes the gap by providing a reviewable baseline before an agent begins to code. HIVE Code Planner ( Hierarchical, Inference, Versatile, Engine )
provides the next steps by giving users the ability to effectively ideate and cross correlate source documents in software development process. 

Specification still depends on the context the agent has when it writes. Hive Code Planner supplies the context with three input feeds.

- **Project memory.** Continual memory records how this project specifies and builds software. The agent reads that record when it writes the next specification.
- **Source documents.** You can add text files and PDFs. Hive Code Planner indexes the text, runs optical character recognition (OCR) on scanned pages, and uses embedding search to return the passages that match the current question.
- **Long ideation.** You can develop an idea in another system. That text is often too long for an agent to load in one pass. The Rosetta Stone indexes the text by concept. The agent opens the section that matches the question. A search system does this job with embeddings. The Rosetta Stone does it with a structured index.

The system passes the context to Spec Kit. Spec Kit writes the specification, the plan, and the tasks. The coding agent implements the tasks.

## Getting started

Hive Planner needs Python 3.10 or newer (3.11 recommended). From the repo root:

```powershell
py -3.11 -m pip install -e .
py -3.11 -m hive_planner init --target C:\path\to\new-app --profile full
```

The new project folder must be outside this repo. Optional extras add more abilities: `formats` (PDF, Word, HTML, PowerPoint sources), `embeddings` (semantic search) and `voice` (Voice Bot), for example `pip install -e ".[formats,embeddings]"`.

## Features

Each feature works on its own. Most are available both as a button in the desktop app and as a `py -3.11 -m hive_planner <command>` command; add `--help` to any command for its options.

| Feature | What it is for | Command |
|---------|----------------|---------|
| [Source documents](#source-documents) | Let the agent search your reference files | `source4s`, `ingest` |
| [Planning Rosetta Stone](#planning-rosetta-stone) | Navigate long planning text by concept | `rosetta-eject` |
| [Cartridges](#cartridges) | Turn research notes into specs and agent context | `translate`, `emit` |
| [Project memory](#project-memory) | Carry lessons from one session to the next | `agents-propose`, `agents-apply` |
| [CodeSpec](#codespec-implementation-loop) | Code a finished spec one task at a time | `implementation-loop` |
| [Bug hunt](#bug-hunt) | Find and fix bugs in repeated passes | `bug-hunt` |
| [Agnostic loop](#agnostic-loop) | Choose the next small slice of work | `agnostic-loop` |
| [hive-pager](#hive-pager) | Let coding agents message and wake each other | `py -3.11 -m hive_planner.pager` |
| [Change impact](#change-impact-and-health-checks) | See what an edit touches before making it | `impact`, `ci-check` |
| [MCP server](#mcp-server) | Let an agent call Hive Planner as a tool | `mcp-serve` |
| [Voice Bot](#voice-bot-experimental) | Talk to your coding agent (experimental) | `voice-bot` |
| [Shared graph memory](#shared-graph-memory) | Share linked notes between projects | `graph` |
| [Browser extension](#browser-extension) | Save a shared ChatGPT conversation as Markdown | `browser-ext` |

### Source documents

Add `.txt` and `.pdf` files with **Home → Load Sources…** or `source4s`. Hive indexes the text so the agent can pull the passages that match the current question. Scanned PDFs are read with OCR when Tesseract is installed (`ocr-status` checks for it).

```powershell
py -3.11 -m hive_planner source4s --files notes.pdf --feature my-feature
```

### Planning Rosetta Stone

A long ideation thread is usually too big for an agent to load at once. The Rosetta Stone is an index of that thread by concept: each concept has a hook ID that points to the files and sections that cover it, so the agent opens only what it needs. `rosetta-eject` exports a planning pack you can upload to Gemini, Perplexity or ChatGPT. See [`docs/planning-rosetta-stone.md`](docs/planning-rosetta-stone.md).

### Cartridges

A cartridge is a packaged bundle of context for one feature: goals, architecture, the current task, memory and source excerpts. `translate` drafts one from a research note, and `emit` writes it out for the agent to load. The context is layered as **holistic** (mission and constraints), **macro** (architecture and interfaces) and **micro** (the feature and its tasks).

### Project memory

Hive records durable facts about how your project is built in `AGENTS.md`, which agents read at the start of a session. New facts are proposed first (`agents-propose`) and applied only after you have recorded that the project's checks ran (`wiring-audit record`).

### CodeSpec (implementation loop)

Once a feature has `spec.md`, `plan.md` and `tasks.md`, CodeSpec works through the tasks one at a time. Each task passes a check (build, quick tests, wiring audit) before it is accepted and committed. Choose a **1-pack** (one agent pass) or a **4-pack** (separate coder, checker and reviewer passes). It does not write the spec.

By default CodeSpec refuses to run on `main`, so you can work on a feature branch and merge it later. If you prefer a single branch, turn this on once per project and CodeSpec will commit and push straight to `main`:

```powershell
py -3.11 -m hive_planner implementation-loop settings --allow-trunk on
```

```powershell
py -3.11 -m hive_planner implementation-loop install --pack 4-pack
```

In Cursor chat, say **code spec**.

### Bug hunt

A continuous loop that looks for one bug per pass, fixes it, commits locally and starts the next pass until it reaches the fix limit you set (default 50).

```powershell
py -3.11 -m hive_planner bug-hunt --iterations 20
```

In Cursor chat, say **bug hunt** to start and **stop the bug hunt** to stop.

### Agnostic loop

For work that has no task list yet. It picks one kind of work (such as inspect, fill or extend), does one slice, pauses for your review, and uses your hit or miss feedback to choose the next one. You can replace the kinds of work by editing `.hive/agnostic-loop/catalog.json`.

### hive-pager

A pager for coding agents. One agent sends a page to another, and the page wakes the idle chat so it reads and replies without you typing anything. It supports:

- **Clusters:** groups of agents paged by one name.
- **Sealed clusters:** members cannot start a message to outsiders unless you approve it.
- **Nests:** each repo has its own pager, and two repos can be linked so their agents can reach each other.
- **Messages:** a window in the desktop app where you can read the traffic and write to agents yourself.

```powershell
py -3.11 -m hive_planner.pager install-hooks   # once per project
py -3.11 -m hive_planner.pager join reviewer   # run by the agent that wants to be reachable
py -3.11 -m hive_planner.pager roster          # who is reachable
```

Details: [`docs/specs/pager_system/spec.md`](docs/specs/pager_system/spec.md).

### Change impact and health checks

`impact` lists the files and tests connected to the files you are about to edit. `ci-check` (**Home → Run health check**) checks planning files, specs, tests and maps before you hand a project to an agent.

```powershell
py -3.11 -m hive_planner impact --feature my-feature --files src/app.py
py -3.11 -m hive_planner ci-check
```

### MCP server

Any agent that speaks MCP can call Hive Planner directly: run health checks, drive CodeSpec and the agnostic loop, and manage memory. Enable it with **Settings → Agent MCP → Enable**, or run `py -3.11 -m hive_planner mcp-serve`.

### Voice Bot (experimental)

A spoken interface to your coding agent. You ask about the code in view or hand off a task, and it speaks results based on what the agent actually did. It uses a Moshi speech server that you run yourself, and needs the `voice` extra. Some live-hardware checks are still open: see [`docs/specs/Voice_Bot/spec.md`](docs/specs/Voice_Bot/spec.md).

### Shared graph memory

Stores notes as linked items (concepts, specs, heuristics) instead of flat text. Projects add them to a staging area with `graph offload`, and `graph promote` moves the valid ones into permanent storage.

### Browser extension

A bundled Chromium extension that saves a shared ChatGPT conversation as Markdown, ready to load as a source document. Run `py -3.11 -m hive_planner browser-ext --help`, or use **Install browser extension…** in the desktop app.

## Using the desktop app

The app is a Windows control panel for the features above: create or link projects, run health checks, start loops and message agents. Full walkthrough: **[`scripts/README.md`](scripts/README.md)** (the same guide appears on the **Home** tab inside the app).

To launch it, run `hive-planner-ui` after installing, or double-click `scripts\HivePlanner.bat`.

## Agent startup

1. Read [`START_HERE.md`](START_HERE.md)
2. Load [`docs/planning-rosetta-stone.md`](docs/planning-rosetta-stone.md) — search **Planning Rosetta Stone** or hook `planning.rosetta`
3. Read [`AGENTS.md`](AGENTS.md)

## Changelog

Release history and in-progress work: [`CHANGELOG.md`](CHANGELOG.md). Published builds: [GitHub Releases](https://github.com/TheChrisHatfield/HIVE_CODE_PLANNER/releases) (current package version **1.3.0** in `pyproject.toml`).

## Layout

| Path | Purpose |
|------|---------|
| `CHANGELOG.md` | Version and release notes |
| `START_HERE.md` | Agent context loader and read order |
| `AGENTS.md` | Durable agent operating guidance |
| `docs/planning-rosetta-stone.md` | Planning Rosetta Stone — hook legend |
| `docs/thread-outline-with-metatags.md` | Meta-tag anchor map |
| `docs/HIVE_PLANNING_DEV.md` | Full planning thread archive |
| `docs/` | Architecture, decisions, and reference notes |
| `plans/` | Planning artifacts, specs, and task breakdowns |
| `src/` | Source code and scripts |
| `CHAT_HISTORY/` | Development-only chat export. Not source. Do not compile it or treat it as build input. |
| `.cursor/` | Cursor IDE rules and project guidance |


