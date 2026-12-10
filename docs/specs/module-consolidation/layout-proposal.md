# Layout proposal: module-consolidation (MC-T14)

**Hook:** `spec.flow`, `change.validation`  
**Spec:** [spec.md](./spec.md) (R7)  
**Status:** proposal. This feature moves no file.

<!-- ROSETTA-NAV -->

Load [`docs/planning-rosetta-stone.md`](../../planning-rosetta-stone.md) (`planning.rosetta`) before acting on this proposal.

## Summary

Two parts of the package are hard to find your way in: 22 `voice_*` modules that sit flat at the top of the package, and `launcher/app.py`, which is one class of 326 methods. This document proposes a layout for each, says what a move would touch, and names the gate each move waits for. Recommendation: move the voice family first, by alias, after the three voice lanes commit. Split the launcher class second, one group of methods at a time, starting with the two load flows.

All numbers below were measured on the working tree on 2026-12-07.

## Part A — the voice family

### What is there

| Module | Lines | Imported by | Test files | Lanes whose plan names it |
|--------|------:|------------:|-----------:|---------------------------|
| `voice_bot` | 2,551 | 14 | 57 | Voice_Bot, PersonaPlex_migrate |
| `voice_task` | 2,459 | 3 | 38 | Voice_Bot, module-consolidation |
| `voice_moshi` | 1,827 | 7 | 14 | PersonaPlex_migrate |
| `voice_bridge` | 987 | 2 | 11 | Voice_Bot, module-consolidation |
| `voice_moshi_server` | 834 | 7 | 10 | PersonaPlex_migrate |
| `voice_moshi_generation` | 517 | 2 | 6 | |
| `voice_moshi_stt_worker` | 408 | 0 | 3 | |
| `voice_retrieval` | 359 | 7 | 4 | |
| `voice_audio_inspect` | 335 | 4 | 3 | |
| `voice_acp` | 312 | 2 | 11 | Voice_Bot |
| `voice_moshi_lane` | 279 | 2 | 5 | Moshi_Tool_Lane |
| `voice_mcp_client` | 238 | 1 | 1 | |
| `voice_tts` | 222 | 2 | 3 | |
| `voice_stt` | 164 | 2 | 10 | |
| `voice_moshi_retrieval` | 147 | 0 | 2 | |
| `voice_mcp_gate` | 142 | 4 | 3 | |
| `voice_gpu` | 128 | 3 | 1 | |
| `voice_lock` | 116 | 2 | 1 | |
| `voice_intent` | 106 | 1 | 1 | |
| `voice_connect_progress` | 93 | 2 | 1 | |
| `voice_personaplex_prefill_abort` | 63 | 1 | 1 | |
| `voice_personaplex_cutover` | 53 | 0 | 1 | |
| **22 modules** | **12,340** | | | |

- Inside the family there are 41 import edges. `voice_bot` is the hub: 10 of the other 21 import it.
- Seven modules outside the family import it: `cli`, `mcp_server`, `gpu_router/voice`, `launcher/app`, `launcher/agent_control`, `launcher/voice_panel`, `launcher/voice_panel_controller`.
- Counted once per module and test file, tests name a voice module 187 times. Tests hold 24 patch strings such as `"hive_planner.voice_bot.<name>"`, and 38 patches that take the module object: `monkeypatch.setattr(voice_task, ...)`.
- No module is started by name with `python -m`, and the portable build spec names none of them.
- 19 of the 22 files hold uncommitted work today.

### Proposed layout

```text
hive_planner/voice/
    bot.py                  voice_bot
    task.py                 voice_task
    bridge.py               voice_bridge
    intent.py               voice_intent
    lock.py                 voice_lock
    acp.py                  voice_acp
    stt.py                  voice_stt
    tts.py                  voice_tts
    retrieval.py            voice_retrieval
    audio_inspect.py        voice_audio_inspect
    gpu.py                  voice_gpu
    connect_progress.py     voice_connect_progress
    mcp/client.py           voice_mcp_client
    mcp/gate.py             voice_mcp_gate
    moshi/core.py           voice_moshi
    moshi/server.py         voice_moshi_server
    moshi/generation.py     voice_moshi_generation
    moshi/lane.py           voice_moshi_lane
    moshi/retrieval.py      voice_moshi_retrieval
    moshi/stt_worker.py     voice_moshi_stt_worker
    personaplex/cutover.py          voice_personaplex_cutover
    personaplex/prefill_abort.py    voice_personaplex_prefill_abort
```

The groups follow the names and the lanes. Three of the six Moshi modules import each other, and all six belong to the Moshi lanes. One MCP module imports the other. The two PersonaPlex modules belong to one lane.

### How to move without breaking a lane

A plain rename breaks every importer and every patch in one step, across four lanes. The move is done in two steps instead.

1. **Move with an alias left behind.** Each old file becomes three lines that put the new module under the old name:

   ```python
   import sys
   from hive_planner.voice import bot as _moved
   sys.modules[__name__] = _moved
   ```

   The old name and the new name are then the same module object. An import of either one works. A patch through either one changes the same globals. A re-export (`from hive_planner.voice.bot import *`) is not enough: a test that patches the old module would patch a copy, and the test would pass without testing anything.
2. **Retire the aliases lane by lane.** A guard test counts imports of the old names and fails when the count goes up. Each lane moves its own imports when it next touches them. The alias files are deleted when the count is zero.

### What step 1 touches

| Item | Count |
|------|------:|
| Files moved | 22 |
| Alias files added | 22 |
| Imports that must change in step 1 | 0 |
| Plans whose File targets table names a voice path | 4 (Voice_Bot, PersonaPlex_migrate, Moshi_Tool_Lane, module-consolidation) |
| Portable build spec entries | 0 |

### Gate

The three voice lanes commit or stash their work in these files first. A move of a file with uncommitted work turns that work into "file deleted, file added", and the lane loses its diff.

## Part B — `launcher/app.py`

### What is there

- 9,083 lines. One class, `HivePlannerApp`, is 8,894 of them: 326 methods and 151 instance attributes.
- 222 of the 326 methods call another method of the class.
- 11 methods are 100 lines or longer and hold 2,899 lines between them. The two longest, `_on_load_cartridge` (664 lines) and `_on_load_sources` (420 lines), hold 15 nested functions.
- Four methods are named `_build_<name>_tab`: home, controls, projects, settings.
- Tests patch 15 different names on the module. `messagebox` is patched 21 times as `"hive_planner.launcher.app.messagebox"`.
- Five plans name the file in File targets: `agnostic-loop`, `browser-extension`, `controls-execute`, `implementation-loop`, `lavd-resize-scheduler`. `controls-execute` has open tasks in it.
- The portable build spec names `hive_planner.launcher.app`.

Methods by the subject word in their name (first cut; 84 methods, 1,564 lines, match no subject):

| Subject | Methods | Lines |
|---------|--------:|------:|
| controls | 43 | 874 |
| cartridge | 5 | 826 |
| home | 26 | 475 |
| project | 17 | 472 |
| sources | 2 | 463 |
| settings | 4 | 407 |
| memory | 12 | 329 |
| agent | 13 | 324 |
| implementation, agnostic, bug hunt | 26 | 446 |
| rosetta, spec, feature | 22 | 619 |
| voice | 20 | 174 |

### Proposed layout

```text
hive_planner/launcher/
    app.py                  HivePlannerApp: window, tab registry, background runner, shared widgets
    dialogs.py              the one place that calls messagebox and filedialog
    tabs/home.py            HomeTab methods
    tabs/controls.py        ControlsTab methods
    tabs/projects.py        ProjectsTab methods
    tabs/settings.py        SettingsTab methods
    flows/cartridge_load.py _on_load_cartridge and its 8 nested functions
    flows/sources_load.py   _on_load_sources and its 7 nested functions
    flows/loops.py          implementation loop, agnostic loop, bug hunt handlers
    flows/memory.py         memory views
    flows/agent.py          agent tab and prompt handlers
```

Each `tabs/` and `flows/` module holds a mixin class. `HivePlannerApp` inherits from all of them. A method keeps `self` and every attribute it reads, so its body moves as it is, and the move can be proved the way MC-T13 was: each moved method is the same syntax tree as before.

The package already keeps the voice panel out of `app.py`, as separate classes (`voice_panel.py`, `voice_panel_controller.py`). Mixins are proposed here because 222 methods call each other through `self`. Separate classes would need each of those calls rewritten, and a rewritten call cannot be proved equal by comparing syntax trees.

### The hazard, and the step that removes it

A method looks up `messagebox` in the globals of the module it lives in. Once a method lives in `tabs/settings.py`, a test that patches `hive_planner.launcher.app.messagebox` no longer reaches it. The test would then open a real dialog and wait.

So the first change is `dialogs.py`: every method calls dialogs through it, and the 21 patches move to it. That change moves no method. After it, a method can change module without changing what a test intercepts. The other 14 patched names get the same treatment, or their patches move with the method in the same change.

### Order

1. `dialogs.py`, and the patches that go with it. No method moves.
2. `flows/cartridge_load.py` and `flows/sources_load.py`. Two methods, 1,084 lines: the largest single gain.
3. One tab at a time. `tabs/controls.py` waits for `controls-execute` to finish T004–T009.
4. Group the 84 methods that match no subject by which methods call them, not by name, before placing them.

### Gate

`launcher/app.py` holds uncommitted work today. Each step waits until the lanes that name the file have committed, and updates their File targets tables in the same change.

## What each move must prove

The same checks as MC-T13, then the standard three loops in [plan.md](./plan.md):

- Each moved function or method is the same syntax tree as before.
- No comment and no string literal is lost.
- Every test patch target that named the old place is updated in the same change, and a search finds none left.
- Each plan that names a moved path is updated in the same change.
- The portable build still starts the launcher.

## Not proposed

- Splitting `voice_bot.py` (2,551 lines) or `voice_task.py` (2,459 lines) inside. They belong to active lanes.
- `bug_hunt.py` (3,765 lines), `launcher/service.py` (3,282 lines), `implementation_loop.py` (2,932 lines). Each is large and each is one subject. A split there needs its own survey.
