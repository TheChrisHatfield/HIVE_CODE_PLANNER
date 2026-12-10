# Cartridge memory candidates — pager_system

Review before `agents-propose`. Behavioral lines belong in spec.md, not AGENTS.md.

# operational

- Use Python 3.11 for local development (`py -3.11`).
- Stage 4C adds proposal-only AGENTS.md memory lint/propose; guarded `agents-apply` enabled in v2.
- Stage 5A syncs Delta holistic/macro/micro into cartridge on emit; skips draft/manual files unless `--force-delta`.
- Stage 5B adds `impact-sync-maps` to merge src/test discovery into change-impact maps without overwriting curated rows.
- Stage 5C adds `ci-check` for handoff validation (pytest, agents-lint, spec artifacts, map drift, spec-drift).
- Stage 6A adds full cartridge pack emit (research-summary, memory, specseed, source-map).
- v1.0.0 — Stages 1–6 compiler roadmap complete; use `roadmap-status` to verify.
- v1.1.0 — Stage 7 complete (CL/spec integration, memory v2, rule seeds, impact v3, project bootstrap); `roadmap-status` validates 18/18 features.
- v1.2.0 — Stage 8 complete (starter-kit v2 full profile, path/feature validation hardening); `roadmap-status` validates 20/20 features.
- v1.3.0 — Stage 9 complete (unified Spec Kit + CL vendored deploy); `roadmap-status` validates 22/22 features; use `unified-verify` on bootstrapped projects.
- `hive_planner init` must target a directory outside the Hive source tree (never a subdirectory of this repo). # operational
- Bootstrapped projects use plain `None` for active feature until the first real feature id is set.
- Starter-kit v2 (`--profile full`) adds pyproject, src/tests layout, `.gitignore`, and GitHub CI stub; `--git-init` is optional.
- Cursor 3.x project/plugin hooks must emit JSON on stdout (`additional_context` / `followup_message` / `{}`); plain text causes parse errors. # operational
- Hive Continual Learning stop hook runs via `py -3.11` (not Bun); `afterFileEdit` matchers use tool types (`Write|TabWrite`), not file paths. # operational
- Cursor 3.x loads project plugins via `workspaceOpen` `pluginPaths` (see `.cursor/hooks/hive_workspace_open.py`); `.cursor/plugins/` alone is not auto-discovered. # operational
- Bug hunts: `py -3.11 -m hive_planner bug-hunt` writes the command, rule, packet, and stop hook. The hook waits that run's pause and starts the next pass. # operational
- Implementation loop: `py -3.11 -m hive_planner implementation-loop install --pack {1-pack|4-pack}` then status, start, handoff, check, accept, and commit. Chat `code spec` starts it. # operational
- Agnostic loop: `py -3.11 -m hive_planner agnostic-loop install`, then rewards, arm, begin, review, observe, choose, and status. `init` adds it only with `--agnostic-loop`. # operational
- Hive Planner MCP: `py -3.11 -m hive_planner mcp-serve`. Settings → Agent MCP → Enable writes `hive-planner` into the project's `.cursor/mcp.json`. # operational
- Every agent reply in this repo ends with one short lay footnote after the technical body: plain language, one concise paragraph, restates what was done or decided; see `.cursor/rules/lay-footnote.mdc`. # operational
- After CodeSpec, treat the spec as a referential point for intent, not the absolute authority when reviewing live compiled/tested code for issues; that running system takes its own shape. # operational

# behavioral

