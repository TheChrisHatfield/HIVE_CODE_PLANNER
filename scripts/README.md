# How to use Hive Planner

## Overview

Hive Planner prepares your project for an AI coding agent. It gives the agent:

- **Memory:** facts saved from earlier chats.
- **Sources:** reference files that you add.
- **Plans:** a spec (what to build), a plan (how to build it) and a task list.

Hive Planner runs on your PC. You write code in your IDE (code editor).

---

## Quick start

1. Open the **Projects** tab.
2. Click **Add link…** to use an existing folder, or **Create project** to start a new one.
3. Select the project, then click **Set as active**.
4. On **Home**, click **Open in IDE**.
5. In the IDE chat, describe what you want to build.

---

## Tabs

| Tab | Purpose |
|-----|---------|
| **Home** | Work on the active project. |
| **Controls** | Run agent loops and the pager. |
| **Projects** | Create, link and switch projects. |
| **Settings** | Configure Hive Planner. |

---

## Projects

### Link an existing project

1. Click **Add link…**.
2. Pick a recent project from the list. To find one that is not listed, click **Browse folder…** or **Browse file…**.
3. Check **Open with**, then click **Add link**.
4. Select the project, then click **Set as active**.
5. On **Home**, click **Deploy agent handoff** to add the Hive tools.

### Supported IDEs

| IDE | Recent projects listed | Project files |
|-----|------------------------|---------------|
| Cursor, VS Code, Windsurf, VSCodium | Yes | Folder, `.code-workspace` |
| Zed | Yes | Folder |
| Visual Studio | Yes | Folder, `.sln`, `.slnx` |
| IntelliJ IDEA, PyCharm, WebStorm, Rider and other JetBrains IDEs | Yes | Folder (Rider also `.sln`, `.slnx`) |
| Sublime Text | No. Use **Browse**. | Folder, `.sublime-project` |

**Open in IDE** uses the first of these that applies:

1. The **Open with** choice for that project.
2. **Settings → General → Your IDE**.
3. If **Your IDE** is **Automatic**: the **IDE program** in Settings, if you set one. Otherwise the IDE that reads the project file, then Cursor, then any installed IDE.

### Create a project

1. Under **New project**, enter a name and select an empty folder.
2. Set **Profile**: **full** (more starter files) or **minimal** (fewer).
3. Set **Agent handoff** to **unified** to include the planning and memory tools.
4. Click **Create project**.

### Remove a project

- **Remove link:** removes the project from the list. Your files do not change.
- **Delete profile…:** deletes the folder's Hive profile (`.hive/project.json`). Your code and documents are kept.

---

## Home

Buttons act on the active project. Results appear in the **Output** box.

### Project

| Button | Action |
|--------|--------|
| **Run health check** | Checks that plans, specs and code agree. |
| **Open in IDE** | Opens the project in your IDE. |
| **Sync impact maps** | Updates the list of which tests cover which code. |
| **Deploy agent handoff** | Adds the planning and memory tools to the project. |
| **Update** | Applies the latest Hive files. Backs up replaced files to `.hive/update-backups`. |
| **Load cartridge…** | Imports reference documents, or drafts a plan from research notes. |
| **Features…** | Selects or adds a feature. |
| **Install browser extension…** | Installs an extension that saves ChatGPT conversations as files. |
| **Open in Explorer** | Opens the project folder. |

### Loops and sources

| Button | Action |
|--------|--------|
| **Loop controls** | Opens the **Controls** tab. |
| **CodeSpec** | Opens **Controls** at the CodeSpec loop. |
| **Pager & clusters** | Opens **Controls** at the pager. |
| **Load Sources…** | Adds PDFs, text files or a public GitHub repository. |

### Memory

Memory is stored in `AGENTS.md`, which the agent reads in every session. Projects with the Hive tools save it automatically and show a pop-up. To save it manually, use these buttons.

| Button | Action |
|--------|--------|
| **Record wiring audit…** | Records that you tested the project. Do this before saving memory. |
| **Check wiring audit** | Shows whether that record is current. |
| **Promote memory…** | Saves pending notes to `AGENTS.md`. |
| **Apply memory…** | Saves notes from a file that you select. |

### Setup

| Button | Action |
|--------|--------|
| **Verify vendor pins** | Checks the versions of the installed Hive tools. |
| **Scan legacy deployment** | Finds outdated setups. |
| **Set CL runtime…** | Runs memory in the IDE or from the command line. |
| **Migrate marketplace CL…** | Moves memory from the marketplace plugin into the project. |

To rearrange Home:

1. Click **Arrange groups**.
2. Drag a button to any spot in any group. To move a whole group, drag its **≡** handle. To rename a group, click its title.
3. Click **Done arranging**.

To restore the defaults, click **Reset groups**.

---

## Controls

A loop is a task that the agent repeats until it is done.

| Loop | Use it to |
|------|-----------|
| **Bug hunt** | Find and fix bugs, one at a time. |
| **CodeSpec** | Build the tasks in a finished spec. |
| **Agnostic loop** | Let Hive choose the next small task. |

### Run a loop

1. Select the **Loop**.
2. Select the **Command**. The first time, select **Enable**.
3. Click **Run**.
4. To start work in the IDE, select your chat under **Chat**, then click **Execute**.

Click **+** to add a loop, or **−** to remove one.

---

## Implementation loop (CodeSpec)

Builds code from a finished spec. Requires a spec, a plan and a task list.

1. On **Home**, click **CodeSpec**.
2. Run **Enable** with **1-pack** (one agent) or **4-pack** (separate coding, testing and review).
3. Run **Start**.
4. When the code is written, run **Check** to build and test it.
5. If it passes, run **Accept**, then **Commit** to save the work to Git.

Chat command: **code spec** or **implementation loop**.

---

## Agnostic loop

Hive picks a small task, the agent does it, then waits for your review. This is not a bug hunt, and it does not build from a spec.

1. On **Controls**, select **Agnostic loop** and run **Enable**.
2. Run **Begin**.
3. Rate the result with **Observe hit** (useful) or **Observe miss** (not useful). Hive uses the rating to choose later tasks.

Chat command: **agnostic loop**.

---

## Pager

The pager lets agent chats send messages to each other. It is on the **Controls** tab.

1. Under **Open chat**, select a chat.
2. Enter a name (optional), then click **Join pager**.
3. Repeat for each chat.
4. Click **Messages…** to read or send messages.

### Agents in other IDEs

Cursor, VS Code, Windsurf, JetBrains, Zed and other agents can use the pager too:

1. In **Name it**, type a name, for example `cursor-builder`.
2. Click **Add other IDE agent**.
3. Paste the copied instructions into that agent's chat.

They send and receive messages, and join clusters and linked projects, like any member. One difference: a message wakes an idle Claude Code chat, but not these. They read messages when they check, so ask them to check if it is urgent.

To remove one, pick it under **Open chat**, then click **Leave pager**.

To message several chats at once, add them to a cluster. To connect another project, go to **Settings → Pager**.

---

## Settings

| Section | Contains |
|---------|----------|
| **General** | Your IDE, and paths to Hive Planner and Python. Installs updates. |
| **Projects** | Defaults for new projects. |
| **Display** | Touch screen options. |
| **Pager** | Pager members and linked projects. |
| **Agent access** | Agent control of Hive Planner (Agent MCP). |
| **Voice** | Microphone and voice assistant. |

### Agent MCP

Lets your AI agent run Hive actions, such as health checks and loops.

1. Go to **Settings → Agent access**.
2. Check **Agent**. It follows the IDE chosen for the project.
3. Click **Enable**.
4. Reload MCP in your agent. Approve the server if asked.

For an agent that is not listed, click **Copy launch command**. To turn access off, click **Disable**.

### Rules and commands for other agents

Hive writes its rules and commands for Cursor. To use them elsewhere:

1. Go to **Settings → Agent access**.
2. Select the **Agent**.
3. Click **Add rules and commands**.

| Agent | MCP settings | Rules and commands |
|-------|--------------|--------------------|
| **Cursor** | `.cursor/mcp.json` | Already there |
| **VS Code**, **Visual Studio** | `.vscode/mcp.json` | `.github/instructions`, `.github/prompts` |
| **Claude Code** | `.mcp.json` | `.claude/rules`, `.claude/commands` |
| **Windsurf / Devin** | `.devin/mcp_config.json` | `.devin/rules`, `.devin/skills` |
| **JetBrains Junie** | `.junie/mcp/mcp.json` | `.junie/rules`, `.junie/commands` |
| **Zed** | `.zed/settings.json` | Reads `AGENTS.md`. No commands. |

Hive keeps the copies up to date. Edit the files in `.cursor`, not the copies. Your own files are never replaced.

The bug hunt continues by itself only in Cursor. In other agents, repeat the command.

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| The app does not start | Install [Python](https://www.python.org/downloads/) 3.10 or newer. |
| “No project selected” | On **Projects**, select a project and click **Set as active**. |
| Health check fails | Fix the items listed in **Output**, then run it again. |
| Python or pip error | In **Settings → General**, click **Scan…**, select Python, click **Save changes**, then click **Install / update Hive**. |
| Tools are missing from a project | On **Home**, click **Update**. |
| You need to run setup again | Go to **Settings → General** and click **Reset onboarding**. |

---

## Glossary

| Term | Definition |
|------|------------|
| **Active project** | The project that Hive Planner is working on. |
| **Agent** | The AI that writes code in your IDE. |
| **CL** | Continual Learning: project memory. |
| **Commit** | A saved change in Git. |
| **IDE** | Your code editor. |
| **MCP** | Model Context Protocol: lets agents use other programs. |
| **Spec** | A description of what to build. |
| **Spec Kit** | The tool that creates specs, plans and task lists. |

---

## Opening the app

Double-click `scripts\HivePlanner.lnk`. To pin it, right-click the file.

On first launch, a setup wizard finds Python and installs missing parts.

---

## Unified vendor path (advanced)

**Deploy agent handoff** installs Spec Kit and Continual Learning in the project.

| Path | Contains |
|------|----------|
| `.hive/spec-kit/` | Spec Kit templates |
| `.cursor/plugins/hive-continual-learning/` | Memory plugin |
| `.hive/upstream-pins.json` | Expected versions |

To check them, click **Verify vendor pins** or run `py -3.11 -m hive_planner unified-verify`.

Hive Planner developers: run `py -3.11 -m hive_planner vendor-sync --check` to check versions, or `vendor-sync --apply` to download them.

---

## Command line (advanced)

```powershell
py -3.11 -m hive_planner init --target C:\path\to\new-app
py -3.11 -m hive_planner ci-check
py -3.11 -m hive_planner implementation-loop status
py -3.11 -m hive_planner agnostic-loop status
py -3.11 -m hive_planner mcp-serve
```
