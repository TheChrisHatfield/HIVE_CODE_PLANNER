# Micro: controls-execute

**Hook:** `workflow.tools`, `spec.flow`  
**Status:** draft  
**Spec:** [controls-execute](../../specs/controls-execute/spec.md)

<!-- ROSETTA-NAV -->

## Agent navigation (Rosetta Stone)

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before coding from this brief.

- **Hooks:** `context.delta`, `spec.flow`
- **Spec Kit:** [`spec.md`](../../specs/controls-execute/spec.md), [`plan.md`](../../specs/controls-execute/plan.md), [`tasks.md`](../../specs/controls-execute/tasks.md)

## What

Execute on a Controls block sends that loop's start phrase to the entry picked in the block's Chat list. It does not call Run's install functions. Redesigned 2026-12-10: the first design (typed Cursor chat title, request file for an in-Cursor submitter) never had a receiver.

## UI

- Each block has a Chat list under Loop and Command, and an Execute button beside Run
- Folding still leaves Loop, Command, the Chat list, Run, and Execute visible
- Run is unchanged

## Delivery, best first

1. An open Claude Code chat, listed by tab title: operator page through hive-pager; its Stop hook wakes it (`launcher/claude_chat_delivery.py`)
2. Another agent on the project's pager: the same page, read when it checks
3. A new chat in VS Code, Cursor, or Zed, or copy to clipboard (`launcher/ide_targets.py`; research in [ide-support.md](../../specs/controls-execute/ide-support.md))

Phrases: Bug hunt `bug hunt`, CodeSpec `code spec`, Agnostic loop `agnostic loop`.

Already generating: the loop's state file says it is running; the user may send anyway. Refused: the loop is not installed, or the user declines the pager hooks.

`launcher/cursor_chat_delivery.py` is the retired first adapter. Only its loop-state helpers are still used.
