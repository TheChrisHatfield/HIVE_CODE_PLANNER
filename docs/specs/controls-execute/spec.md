# Feature Specification: Controls Execute

**Feature Branch**: `controls-execute`

**Created**: 2026-10-28

**Status**: Delivery redesigned 2026-12-10

**Input**: User description: "Controls Execute fires a script that sends a loop start phrase into the named chat."

**Hook:** `workflow.tools`, `spec.flow`  
**Delta:** [controls-execute.md](../../delta/20_micro/controls-execute.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Before implementing, load the hook map — do not jump straight into requirements.

1. [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) — hook `planning.rosetta`
2. Follow **UNLOCKS**: `context.delta` → [`00_holistic.md`](../../delta/00_holistic.md), [`10_macro.md`](../../delta/10_macro.md)
3. This feature — hook `spec.flow`:
   - **Feature id:** `controls-execute`
   - Delta micro: [`docs/delta/20_micro/controls-execute.md`](../../delta/20_micro/controls-execute.md)
   - Plan: [`plan.md`](./plan.md)
   - Tasks: [`tasks.md`](./tasks.md)
4. Host UI: [`docs/specs/hive-desktop-v1/spec.md`](../hive-desktop-v1/spec.md) Controls blocks. This spec adds Execute. It does not change what Run does.

## What

Each Controls block has a Chat list and an Execute button beside Run. The Chat list shows the Claude Code chats open in the active linked project, by the title on each chat's tab. Execute sends that loop's start phrase to the picked chat through hive-pager, as a page from the operator. The user does not type a title or the phrase.

Changed 2026-12-10 (operator): the first design typed a Cursor chat title and wrote a request file for an in-Cursor submitter. That submitter was never built, so Execute could not succeed, and the user's chats are Claude Code chats, which Cursor's chat database does not hold.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Execute starts the loop in the picked chat (Priority: P1)

**Acceptance Scenarios**:

1. **Given** chats open in the active project, **When** the user opens the Chat list, **Then** each is listed by its tab title.
2. **Given** a picked chat that is listening, **When** the user selects Bug hunt and presses Execute, **Then** the chat is woken with `bug hunt` and the block reports sent. CodeSpec sends `code spec`; Agnostic loop sends `agnostic loop`.
3. **Given** a picked chat that is not on the pager, **When** Execute runs, **Then** it is joined first.
4. **Given** a project without the pager's chat hooks, **When** Execute runs, **Then** the user is asked before they are installed. A refusal sends nothing.
5. **Given** a block, **When** the user presses Run, **Then** Run executes the selected local gate and sends nothing to a chat.

### User Story 2 - A miss is visible (Priority: P2)

**Acceptance Scenarios**:

1. No chat picked, or the picked chat has closed: not found.
2. The loop's command file is missing: refused.
3. The loop is marked as running: already generating, then the user may send anyway (a chat closed mid-run leaves that mark behind).
4. The page is stored but the chat is not listening, is busy, or is at its wake limit: waiting in that chat, with what to do. It does not read as sent.
5. The same command is already unread in that chat: waiting in that chat; no second copy is stored.
6. The send raises: failed, and the phrase is copied to the clipboard.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Each Controls block MUST show a Chat list under Loop and Command.
- **FR-002**: Each Controls block MUST show an Execute button beside Run. Folding the block MUST leave Loop, Command, the Chat list, Run, and Execute visible.
- **FR-003**: Execute MUST send one start phrase for the selected loop: `bug hunt`, `code spec`, or `agnostic loop`. The page body is the phrase, then one line naming that loop's command file by its full path. The Command label does not change it.
- **FR-004**: Execute MUST call a Python adapter through `execute_controls` (`launcher/claude_chat_delivery.py`). It MUST NOT call Run's install or gate functions.
- **FR-005**: The Chat list MUST come from Claude Code's live-session registry, limited to running chats whose folder is in the active linked project (`pager_onboard.open_chats`). A linked workspace file means its folder.
- **FR-006**: A chat's label MUST be its tab title: the title the user typed, else the one Claude Code made, else the session name. Repeated labels add the agent id.
- **FR-007**: The block holds the picked chat's session id, so a renamed tab stays picked. Switching project clears the pick.
- **FR-008**: Delivery MUST be a hive-pager page from `operator` with `trust=human`. The chat's own listener wakes it.
- **FR-009**: sent is reported only when a listener for that chat was live as the page was stored. Otherwise the outcome is waiting.
- **FR-010**: Already generating: Bug hunt `.hive/bug-hunt/continue.json` has `active` true, CodeSpec `.hive/implementation-loop/state.json` has `status` `running` or `blocked`, Agnostic loop `.hive/agnostic-loop/state.json` has `status` `running`. Nothing is sent unless the user then confirms.
- **FR-011**: Refused when the loop's command file under `.cursor/commands/` is missing, or the user declines the hooks.
- **FR-012**: The block MUST show sent, waiting in that chat, opened a new chat, copied, not found, refused, already generating, or failed.
- **FR-013**: Run MUST keep its current behavior.
- **FR-014**: The launcher MUST NOT inherit `HIVE_PAGER_SLOT` from the shell that started it, or the pager refuses its operator pages.
- **FR-015**: After the open chats, the Chat list MUST offer: agents on the project's pager that are not Claude Code chats; a new chat in each installed editor that has a way to open one (VS Code, Cursor, Zed); and copying the command. See [ide-support.md](./ide-support.md).
- **FR-016**: A new editor chat reports opened a new chat, and copy reports copied. Neither reads as sent. Both leave the command on the clipboard, and so does a failure, which says so. An outcome that sent nothing for another reason leaves the clipboard alone. Where the editor only fills the text in, the message says to press Enter.
- **FR-017**: The text given to an editor is one line of plain ASCII with no shell characters, and the project path is never put on a command line. The editor is started without the private variables of an editor HIVE Planner was launched from. A project on a network share cannot be opened in VS Code this way and reports failed.

## Success Criteria *(mandatory)*

- **SC-001**: Every running chat in the active project is listed, and no chat from another project.
- **SC-002**: With a live listener, Execute makes it exit 2 (the wake) and the page it reads starts with the loop's phrase.
- **SC-003**: No non-delivered case reads as sent.
- **SC-004**: Pressing Execute twice before the chat reads leaves one page.

## Assumptions

- Only Claude Code chats are listed by title and woken. Editors' own chats cannot be written into from outside; FR-015 is their fallback.
- A chat opened before the hooks were installed must be reopened once.

## Overlap with another feature

Start and feature switch go through the implementation loop's file-overlap gate ([implementation-loop R11](../implementation-loop/spec.md)). The paths this feature declares are the File targets table in [plan.md](./plan.md). A shared path with the feature already in the loop blocks start until Controls **Allow overlap** is checked. Force feature and Allow dirty start do not clear that block.

Those declared paths share `src/hive_planner/launcher/app.py` with lavd-resize-scheduler. A switch between these two features stops on that file until overlap is allowed. The blocked status and the dirty tree remain separate gates.

