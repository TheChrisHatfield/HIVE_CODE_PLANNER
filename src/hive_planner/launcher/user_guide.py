from __future__ import annotations

from pathlib import Path

from hive_planner.launcher.config import LauncherConfig, default_hive_root
from hive_planner.text_files import read_text_strict as _read_guide_text

_FALLBACK_GUIDE = """# Hive Planner — quick help

## Overview

Hive Planner prepares your project for an AI coding agent. It runs on your PC.

## First time?

1. In **Settings → General**, click **Scan…** to find Python, then **Install / update Hive**.
2. To let an agent run Hive, go to **Settings → Agent access** and click **Enable**.

To run setup again, click **Settings → General → Reset onboarding**.

## Daily use

1. On **Projects**, click **Add link…** or **Create project**, then **Set as active**.
   To change the editor that opens, go to **Settings → General → Your IDE**.
2. Click **Home → Open in IDE**.
3. Before sharing the project, click **Home → Run health check**.

## Loops

- **Home → Loop controls:** opens the **Controls** tab. Select a loop and a command, then click **Run**.
- **Home → CodeSpec:** builds code from a finished spec.
- Chat commands: **code spec**, **implementation loop**, **agnostic loop**.

## Other buttons

- **Home → Deploy agent handoff:** adds the planning and memory tools to a project.
- **Home → Verify vendor pins:** checks those tools. Terminal: `unified-verify`.
- **Home → Agent prompt templates:** prompts to copy into your chat.
- **Home → Rosetta cartridge eject:** exports a planning pack for Gemini, Perplexity or ChatGPT.

Full guide: `scripts/README.md` in the Hive Planner folder.
"""


def unified_vendor_help_text() -> str:
    """Help appended when scripts/README.md has no Unified vendor path section."""
    return """## Unified vendor path (Spec Kit + Continual Learning)

Hive **unified handoff** ships vendored, Hive-patched copies of GitHub Spec Kit and the
IDE Continual Learning plugin — no separate marketplace install.

### What gets deployed

| Path | Purpose |
|------|---------|
| `.hive/upstream-pins.json` | Snapshot of pinned upstream refs and Hive patch revs |
| `.hive/spec-kit/` | Spec Kit templates (wiring audit, Rosetta nav, workflow gates) |
| `.cursor/plugins/hive-continual-learning/` | Continual Learning plugin (wiring audit gate, Durable Workspace Facts) |

The desktop app **Deploy agent handoff** button (Home tab) runs the same deploy as
`init --agent-handoff unified` / `deploy_agent_handoff_scaffold`.

### When to use what

| Situation | Action |
|-----------|--------|
| New project with unified handoff | **Projects → Create project** with handoff **unified**, or **Home → Deploy agent handoff** on an existing Hive project |
| After upgrading Hive Planner | **Home → Update** compares the linked project to this Hive Planner, recopies Hive-owned files that differ, and leaves matching files in place. Customized seeds that stay are the example spec, example plan, example tasks, example micro file, and the candidates template. **Deploy agent handoff** still refreshes overlays only when the patch rev changes |
| Check pins and overlays in a project | **Home → Verify vendor pins**, or `py -3.11 -m hive_planner unified-verify` |
| Detect old marketplace / starter-kit layout | **Home → Scan legacy deployment** |
| Migrate marketplace CL → Hive vendored CL | **Home → Migrate marketplace CL…**, or `py -3.11 -m hive_planner cl-migrate` |
| Health check includes vendor step | **Home → Run health check** — fails `unified-vendor` when pins or overlays drift |

### Wiring audit and memory promotion (unified handoff)

Before promoting Continual Learning candidates into `AGENTS.md`:

1. Complete the **Integration wiring audit** checklist in `tasks.md`
2. **Home → Record wiring audit…** — enter your validation command (e.g. `pytest -q`)
3. **Home → Check wiring audit** — confirm attestation is current (also in **Run health check**)
4. **Home → Promote memory…** — run autonomous `agents-propose --apply` (auto-split / route) on staged candidates
5. **Home → Apply memory…** — re-run apply on a candidates file if needed

CLI equivalents:

```powershell
py -3.11 -m hive_planner wiring-audit record --evidence "pytest -q"
py -3.11 -m hive_planner wiring-audit check
py -3.11 -m hive_planner agents-propose --candidates docs/proposals/candidates-….md
py -3.11 -m hive_planner agents-apply --candidates docs/proposals/candidates-….md
```

### Command line (project folder)

```powershell
py -3.11 -m hive_planner unified-verify
```

Read the JSON output for missing files or stale overlay revs. Re-run **Deploy agent handoff**
or bootstrap with `--agent-handoff unified` to repair.

### Hive source repo maintainers

Run these from the **Hive Planner repo root** (where `vendor/manifest.json` lives):

```powershell
py -3.11 -m hive_planner vendor-sync --check
py -3.11 -m hive_planner vendor-sync --apply
py -3.11 -m hive_planner unified-verify
```

- `--check` — validate manifest schema and pin status (default)
- `--apply` — import pinned upstream trees via git sparse checkout

Operator guide: `docs/unified-handoff-upstream-forks.md`
"""

UNIFIED_VENDOR_SECTION_MARKER = "## Unified vendor path"
IMPLEMENTATION_LOOP_SECTION_MARKER = "## Implementation loop"
AGNOSTIC_LOOP_SECTION_MARKER = "## Agnostic loop"
AGENT_MCP_SECTION_MARKER = "Agent MCP"


def implementation_loop_help_text() -> str:
    """Help appended when scripts/README.md has no Implementation loop section."""
    return """## Implementation loop

Controls calls this loop **CodeSpec**. Use it after a feature already has `spec.md`, `plan.md`, and `tasks.md`. It codes that task list; it does not write a new spec.

1. **Home → CodeSpec** opens Controls on a CodeSpec block. **Home → Loop controls** opens the same tab. **+** adds another loop block; **−** removes one, and the last block stays. **Install CodeSpec** targets the IDE window in front, folds settings, then Enable. Compact only hides settings.
2. On that block, pick a command (**Enable**, **Check pack**, **Status**, **Start**, **Handoff**, **Check**, **Accept**, **Commit**), then **Run**. The block lists the pack's steps and marks the one that is running or stopped. There is no role picker. Type **code spec** in the Loop box or in the IDE chat.

CLI: `py -3.11 -m hive_planner implementation-loop` with `status`, `start`, `handoff`, `check`, `accept`, or `commit`. Init installs the loop only with `--implementation-loop-pack`.

Do not merge, force-push, or deploy from this loop.
"""


def agnostic_loop_help_text() -> str:
    """Help appended when scripts/README.md has no Agnostic loop section."""
    return """## Agnostic loop

Pause-cycle work chooser (hive-loop-kit). It picks the next slice of work; it is not a bug hunt and not the implementation loop.

1. **Home → Loop controls**, then on a Controls block pick **Agnostic loop** and **Run** (**Enable**, **Arm**, **Begin**, **Review**, …). **+** adds another block.
2. CLI or `scripts/agnostic_loop.py`: `arm` / `begin` / `review` / `observe` / `choose` / `status`.
3. Replace `.hive/agnostic-loop/catalog.json` to change reward names and hooks.

CLI: `py -3.11 -m hive_planner agnostic-loop`. Init installs it only with `--agnostic-loop`. Say **agnostic loop** or **hive loop kit** in the IDE chat.
"""


def agent_mcp_help_text() -> str:
    """Launcher help for Settings Agent MCP (appended if scripts/README.md is stale)."""
    return """## Agent MCP

Settings **Agent MCP → Enable** lets any MCP agent call this Hive Planner. It writes `hive-planner` into that repo's IDE MCP settings. The card lists every server in that file (on/off and command or URL). Copy launch command for any other agent. Reload MCP in that agent after you add it. Voice Bot **mcp_allowlist** and **mcp_timeout_s** control which of those tools Hive may call and how long each call may take.

After Enable, reload MCP. Tools include loops, diagnostics (wiring audit, spec-drift, roadmap, bug-hunt counts), Voice Bot status/retrieval/allow-list, and memory lint/propose/apply. No push.

CLI: `py -3.11 -m hive_planner mcp-serve` (portable: `HivePlanner.exe --hive-cli mcp-serve`).
"""


def user_guide_path(config: LauncherConfig | None = None) -> Path:
    from hive_planner.runtime_paths import bundled_resource, is_portable_runtime

    if is_portable_runtime():
        bundled = bundled_resource("scripts", "README.md")
        if bundled is not None:
            return bundled
    root = config.normalized_hive_root() if config else default_hive_root()
    return root.resolve() / "scripts" / "README.md"


def _marker_outside_fences(text: str, marker: str) -> bool:
    """True when the marker appears in guide text a reader can see.

    A fenced example of the heading is not the section itself. An indented
    fence line inside that example does not close it.
    """
    from hive_planner.chunker import _closes_fence, _open_fence

    fence_marker = ""
    for line in text.splitlines():
        if fence_marker:
            if _closes_fence(line, fence_marker):
                fence_marker = ""
            continue
        opened = _open_fence(line)
        if opened:
            fence_marker = opened
            continue
        if marker in line:
            return True
    return False


def load_user_guide(config: LauncherConfig | None = None) -> str:
    path = user_guide_path(config)
    readme_on_disk = path.is_file()
    text: str | None = None
    if readme_on_disk:
        try:
            text = _read_guide_text(path).replace("\r\n", "\n").replace("\r", "\n")
        except (OSError, UnicodeError):
            text = None
    if text is None:
        text = _FALLBACK_GUIDE
        readme_on_disk = False
    if readme_on_disk and not _marker_outside_fences(text, UNIFIED_VENDOR_SECTION_MARKER):
        text = text.rstrip() + "\n\n" + unified_vendor_help_text().strip() + "\n"
    if readme_on_disk and not _marker_outside_fences(text, IMPLEMENTATION_LOOP_SECTION_MARKER):
        text = text.rstrip() + "\n\n" + implementation_loop_help_text().strip() + "\n"
    if readme_on_disk and not _marker_outside_fences(text, AGNOSTIC_LOOP_SECTION_MARKER):
        text = text.rstrip() + "\n\n" + agnostic_loop_help_text().strip() + "\n"
    if readme_on_disk and not _marker_outside_fences(text, AGENT_MCP_SECTION_MARKER):
        text = text.rstrip() + "\n\n" + agent_mcp_help_text().strip() + "\n"
    return text
