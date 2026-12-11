"""Implementation loop — code a finished Hive spec in separate Cursor passes.

Adapted from microsoft/agentic-loops (MIT, copyright Mr. Das, 2026).
"""

from __future__ import annotations
from hive_planner.pid_check import pid_alive as _pid_is_running

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from hive_planner import child_job
from hive_planner.chunker import _closes_fence, _open_fence
from hive_planner.config import FEATURE_ID_RE
from hive_planner.text_files import read_json_object as _read_json
from hive_planner.text_files import read_text as _read_text

PACK_1 = "1-pack"
PACK_4 = "4-pack"
VALID_PACKS = frozenset({PACK_1, PACK_4})

LOOP_DIR = Path(".hive") / "implementation-loop"
ROLE_DIR = LOOP_DIR / "roles"
COMMAND_PATH = Path(".cursor") / "commands" / "implementation-loop.md"
RULE_PATH = Path(".cursor") / "rules" / "implementation-loop.mdc"

NOTICE_TEXT = """MIT License

Copyright (c) 2026 Mr. Das

Adapted from https://github.com/microsoft/agentic-loops

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

RETROSPECTIVE_HEADER = "# implementation-loop retrospective log — count only date lines\n"
ROUND_TRIP_CAP = 10
DIRTY_AUTO_START_THRESHOLD = 0.8
DIRTY_PREFLIGHT_TIMEOUT_SECONDS = 300
# Dirty-scope preflight is a cascade of four loops (neurons). Each loop runs the
# bounded check and fires the next loop only on pass. Nine seconds separate loops.
DIRTY_PREFLIGHT_LOOP_COUNT = 4
DIRTY_PREFLIGHT_PAUSE_SECONDS = 9
COMMIT_ROLES = ("checker",)
BLOCKER_REPAIR_CYCLE_LIMIT = 4
BLOCKER_PAUSE_SECONDS = 9
MAX_BLOCKER_PAUSE_SECONDS = 300
BLOCKER_PATH = LOOP_DIR / "blocker.json"
GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "Hive implementation-loop",
    "GIT_AUTHOR_EMAIL": "implementation-loop@hive.local",
    "GIT_COMMITTER_NAME": "Hive implementation-loop",
    "GIT_COMMITTER_EMAIL": "implementation-loop@hive.local",
}
_SKIP_DIRTY_NAMES = frozenset(
    {
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        "node_modules",
        ".eggs",
    }
)


def validate_pack(pack: str) -> str:
    if pack not in VALID_PACKS:
        raise ValueError(f"Invalid pack '{pack}' — use one of: {', '.join(sorted(VALID_PACKS))}")
    return pack


def is_implementation_loop_request(text: str) -> bool:
    lowered = text.strip().lower()
    if not lowered:
        return False
    run_phrases = (
        "run the implementation loop",
        "start the implementation loop",
        "implement the spec",
        "/implementation-loop",
    )
    has_codespec = bool(
        re.search(r"\bcodespec\b", lowered) or re.search(r"\bcode[\s_-]+spec\b", lowered)
    )
    about_loop = re.search(
        r"\b(what is|what's|what are|where is|how do|how does|is it|does it|can i)\b",
        lowered,
    ) or (
        ("implementation loop" in lowered or has_codespec)
        and re.search(r"\b(what|where|how|whether)\b", lowered)
    ) or (
        ("implementation loop" in lowered or has_codespec)
        and re.search(r"\b(is|whether)\b.{0,80}\b(enabled|installed)\b", lowered)
    )
    if about_loop and not any(p in lowered for p in run_phrases):
        return False
    phrases = [
        "implementation loop",
        "implement the spec",
        "run the implementation loop",
        "start the implementation loop",
        "/implementation-loop",
        "code spec",
        "code-spec",
        "codespec",
    ]
    if any(p in lowered for p in phrases):
        return True
    if has_codespec:
        return True
    if re.search(r"\bimplement\b", lowered) and re.search(r"\bspec\b", lowered):
        return True
    return False


@dataclass
class LoopState:
    feature: str = ""
    pack: str = ""
    branch: str = ""
    current_task: str = ""
    round_trips: int = 0
    status: str = "idle"
    pr_url: str = ""
    slice_signoff: str = "continue"
    baseline_dirty: list[str] = field(default_factory=list)
    last_retrospective_n: int = 0
    # Why `status` is "blocked", in words a person can act on. Empty otherwise.
    blocked_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "feature": self.feature,
            "pack": self.pack,
            "branch": self.branch,
            "current_task": self.current_task,
            "round_trips": self.round_trips,
            "status": self.status,
            "pr_url": self.pr_url,
            "slice_signoff": self.slice_signoff,
            "baseline_dirty": list(self.baseline_dirty),
            "last_retrospective_n": self.last_retrospective_n,
            "blocked_reason": self.blocked_reason,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> LoopState:
        baseline = raw.get("baseline_dirty") or []
        if not isinstance(baseline, list):
            baseline = []
        return cls(
            feature=str(raw.get("feature") or ""),
            pack=str(raw.get("pack") or ""),
            branch=str(raw.get("branch") or ""),
            current_task=str(raw.get("current_task") or ""),
            round_trips=_coerce_round_trips(raw.get("round_trips", 0)),
            status=str(raw.get("status") or "idle"),
            pr_url=str(raw.get("pr_url") or ""),
            slice_signoff=str(raw.get("slice_signoff") or "continue"),
            baseline_dirty=[str(p).replace("\\", "/") for p in baseline],
            last_retrospective_n=_coerce_round_trips(raw.get("last_retrospective_n", 0)),
            blocked_reason=str(raw.get("blocked_reason") or ""),
        )


def _coerce_round_trips(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _validate_feature_id(feature: str, action: str = "start") -> str:
    name = (feature or "").strip()
    if not FEATURE_ID_RE.fullmatch(name):
        raise CoordinatorError("invalid feature id", action=action, feature=name)
    return name


@dataclass
class ReadinessReport:
    ready: bool
    feature: str
    missing: list[str] = field(default_factory=list)
    blocked_reason: str = ""
    round_trips: int = 0
    current_task: str = ""
    pack: str = ""
    pr_url: str = ""
    state_status: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ready": self.ready,
            "feature": self.feature,
            "missing": self.missing,
            "blocked_reason": self.blocked_reason,
            "round_trips": self.round_trips,
            "current_task": self.current_task,
            "pack": self.pack,
            "pr_url": self.pr_url,
            "state_status": self.state_status,
        }


def _read_existing_json_object(path: Path, label: str) -> dict[str, Any] | None:
    """Return the object if the file exists. Raise when the file is present but invalid."""
    if not path.is_file():
        return None
    try:
        data = json.loads(_read_text(path))
    except Exception as exc:
        raise ValueError(f"{label} is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{label} must be a JSON object")
    return data


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _write_json(path: Path, data: dict[str, Any]) -> None:
    _write_text_atomic(path, json.dumps(data, indent=2) + "\n")


def _posix_rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _write_if_changed(path: Path, text: str, root: Path, written: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = None
    if path.is_file():
        try:
            previous = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            previous = None
    if previous == text:
        return
    _write_text_atomic(path, text)
    written.append(_posix_rel(root, path))


def _normalize_git_branch(ref: str) -> str:
    name = ref.strip()
    if name.startswith("origin/"):
        return name.split("/", 1)[1]
    return name


def _resolve_trunk(root: Path) -> str:
    try:
        out = subprocess.run(
            ["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
            capture_output=True,
            text=True,
            cwd=root,
        )
        if out.returncode == 0 and out.stdout.strip():
            return _normalize_git_branch(out.stdout)
    except Exception:
        pass
    for candidate in ("main", "master"):
        try:
            out = subprocess.run(
                ["git", "show-ref", "--verify", f"refs/heads/{candidate}"],
                capture_output=True,
                cwd=root,
            )
            if out.returncode == 0:
                return candidate
        except Exception:
            pass
    return "main"


def _require_non_trunk(root: Path, action: str) -> str:
    branch = _current_branch(root)
    trunk = _resolve_trunk(root)
    if not branch or branch == "HEAD":
        raise CoordinatorError("no current git branch", action=action)
    if branch == trunk and not read_allow_trunk(root):
        raise CoordinatorError(
            f"current branch '{branch}' is trunk '{trunk}'",
            action=action,
        )
    return branch


def _require_loop_branch(root: Path, state: LoopState, action: str) -> str:
    branch = _current_branch(root)
    if not branch or branch == "HEAD":
        raise CoordinatorError("no current git branch", action=action)
    if state.branch and branch != state.branch:
        raise CoordinatorError(
            f"current branch '{branch}' is not loop branch '{state.branch}'",
            action=action,
            feature=state.feature,
        )
    return branch


def _current_branch(root: Path) -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            cwd=root,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return ""


def _checkbox_body(stripped: str) -> str | None:
    match = re.match(r"^[ \t]{0,3}- \[ \] (.+)$", stripped)
    if not match:
        return None
    return match.group(1).strip()


def _opens_comment(line: str) -> bool:
    """A line that starts an HTML comment and does not close it."""
    return line.lstrip().startswith("<!--") and "-->" not in line


def _is_wiring_checklist_line(stripped: str) -> bool:
    body = _checkbox_body(stripped)
    if body is None:
        return False
    return not _leading_task_id(body)


def _without_wiring_audit_section(text: str) -> str:
    """Drop checklist boxes. Keep task-id boxes under that heading.

    A heading or checkbox inside a code fence is an example, not a task; inside an HTML
    comment it is switched off.
    """
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    in_audit = False
    in_comment = False
    fence_marker = ""
    for line in lines:
        stripped = line.lstrip("\ufeff").rstrip("\r\n")
        if in_comment:
            in_comment = "-->" not in stripped
            continue
        if not fence_marker and _opens_comment(stripped):
            in_comment = True
            continue
        if fence_marker:
            if _closes_fence(stripped, fence_marker):
                fence_marker = ""
            continue
        opened = _open_fence(stripped)
        if opened:
            fence_marker = opened
            continue
        if re.match(r"^## .*Integration wiring audit.*$", stripped):
            in_audit = True
        elif in_audit and stripped.startswith("## "):
            in_audit = False
        if in_audit and _is_wiring_checklist_line(stripped):
            continue
        out.append(line)
    return "".join(out)


def _has_open_task(tasks_path: Path) -> bool:
    if not tasks_path.is_file():
        return False
    try:
        text = _read_text(tasks_path)
    except (OSError, UnicodeError):
        return True
    return _has_open_task_text(text)


def _read_command_source(path: Path) -> str:
    """Read a build file saved as UTF-8 (with or without BOM) or UTF-16."""
    try:
        return _read_text(path)
    except (OSError, UnicodeError):
        return ""


def _discover_commands(root: Path) -> dict[str, str]:
    commands: dict[str, str] = {}
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        text = _read_command_source(pyproject)
        if "pytest" in text and "[tool.pytest" in text:
            commands["test:quick"] = "py -3.11 -m pytest"
        if "ci-check" in text or "hive_planner" in text or "hive-planner" in text:
            commands["test:full"] = "py -3.11 -m hive_planner ci-check"
        if (root / "src").is_dir() and "setuptools" in text:
            commands["build"] = "py -3.11 -m compileall -q src"
    for name in ("Makefile", "makefile", "GNUmakefile"):
        p = root / name
        if p.is_file():
            text = _read_command_source(p)
            if "build" not in commands and re.search(r"^build:", text, re.MULTILINE):
                commands["build"] = "make build"
            if "test:quick" not in commands and re.search(r"^test:", text, re.MULTILINE):
                commands["test:quick"] = "make test"
            break
    for name in ("Justfile", "justfile"):
        p = root / name
        if p.is_file():
            text = _read_command_source(p)
            if "build" not in commands and re.search(r"^build[\s:]", text, re.MULTILINE):
                commands["build"] = "just build"
            if "test:quick" not in commands and re.search(r"^test[\s:]", text, re.MULTILINE):
                commands["test:quick"] = "just test"
            break
    for name in ("Taskfile.yml", "Taskfile.yaml", "taskfile.yml"):
        p = root / name
        if p.is_file():
            text = _read_command_source(p)
            if "build" not in commands and re.search(r"^ {2,4}build:", text, re.MULTILINE):
                commands["build"] = "task build"
            if "test:quick" not in commands and re.search(r"^ {2,4}test:", text, re.MULTILINE):
                commands["test:quick"] = "task test"
            break
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(_read_command_source(pkg))
        except json.JSONDecodeError:
            data = None
        scripts = data.get("scripts", {}) if isinstance(data, dict) else {}
        if isinstance(scripts, dict):
            if "build" not in commands and "build" in scripts:
                commands["build"] = "npm run build"
            if "test:quick" not in commands and "test" in scripts:
                commands["test:quick"] = "npm test"
    workflows = root / ".github" / "workflows"
    if workflows.is_dir():
        for wf in [*workflows.glob("*.yml"), *workflows.glob("*.yaml")]:
            text = _read_command_source(wf)
            if "pytest" in text and "test:quick" not in commands:
                commands["test:quick"] = "py -3.11 -m pytest"
            if "hive_planner ci-check" in text and "test:full" not in commands:
                commands["test:full"] = "py -3.11 -m hive_planner ci-check"
    return commands


def _detect_push_default(root: Path) -> bool:
    try:
        out = subprocess.run(
            ["git", "remote"],
            capture_output=True,
            text=True,
            cwd=root,
        )
        return "origin" in out.stdout.splitlines()
    except Exception:
        return False


def render_cursor_rule() -> str:
    phrases = [
        "implementation loop",
        "implement the spec",
        "run the implementation loop",
        "start the implementation loop",
        "/implementation-loop",
        "code spec",
        "CodeSpec",
        "code-spec",
    ]
    listed = ", ".join(f'"{p}"' for p in phrases)
    return f"""---
description: Start the implementation loop when the user asks to implement a finished Hive spec
alwaysApply: true
---

# Implementation loop trigger

When the user asks to run the implementation loop in any chat on this repo — the message is or clearly requests it, including {listed} — read `.cursor/commands/implementation-loop.md` and execute that script in this turn. If that file is missing, report that the loop is not installed and stop.

Match intent, not only an exact string. A question about the loop itself (what it is, where it is installed, whether it is enabled) is not a start signal. A bug-hunt phrase is not a start signal.

If several features have open tasks and the message names none, ask which feature. If exactly one feature has open tasks, that feature is the target. If none are ready, report `implementation-loop status` and stop.
"""


def render_cursor_command(pack: str) -> str:
    validate_pack(pack)
    roles = ["coordinator"] if pack == PACK_1 else ["coordinator", "coder", "checker", "reviewer"]
    role_list = ", ".join(roles)
    return f"""---
description: Run the implementation loop for a finished Hive spec
---

# Implementation loop ({pack})

Roles: {role_list}

Read `.hive/implementation-loop/roles/coordinator.md` and follow it.

Call the Python coordinator gates. Do not `git commit`, edit `state.json` round trips, or write `handoff.md` by hand.

```text
py -3.11 -m hive_planner implementation-loop start --feature <id>
py -3.11 -m hive_planner implementation-loop handoff --role {'coordinator' if pack == PACK_1 else 'coder'}
py -3.11 -m hive_planner implementation-loop check
py -3.11 -m hive_planner implementation-loop accept --role <role>
py -3.11 -m hive_planner implementation-loop commit
```

If this is a {pack}, the coordinator {'performs implement, then Python check, then commit' if pack == PACK_1 else 'delegates the coder; Python runs check (build / test:quick / wiring audit); commit after a passing check'}. Review and sign-off are not loop gates.

If a bug hunt is already in progress, finish or pause it before starting this loop.

On checker fail or stall the stop hook pings this chat. Continue the current task. After a passing commit, if open tasks remain, the stop hook pings for the next task. Do not wait for the human to say continue.

Do not merge, force-push, or deploy. Do not push to trunk yourself; `commit` pushes there only when the `allow_trunk` setting is on.
"""


def render_role_coordinator(pack: str) -> str:
    validate_pack(pack)
    solo = pack == PACK_1
    repair_role = "coordinator" if solo else "coder"
    lines = [
        "# Implementation loop coordinator",
        "",
        "You coordinate the coding loop for a finished Hive spec. Python owns `tasks.md` checkoff, `.hive/implementation-loop/state.json`, the handoff file, and git. You call those gates. You do not implement them by hand.",
        "",
        "## Startup",
        "",
        "1. Run `py -3.11 -m hive_planner implementation-loop start --feature <feature>`. If it exits 2, report the blocked reason and stop. `start` re-tests a block left by a failed push or end-of-section check, so once that cause is fixed, run `start` again; it needs no `--force-feature`. Any other block is the human's decision.",
        "2. Load `docs/specs/<feature>/spec.md`, `plan.md`, and `tasks.md`.",
        "3. Unrelated dirty paths are classified by scope and confidence. Feature-scoped paths are baseline; high/medium confidence starts automatically, while low-confidence executable or configuration dirt requires `--allow-dirty`. Do not stash or discard changes. Declared file overlap blocks start unless the human passed `--allow-overlap`. `--force-feature` and `--allow-dirty` do not skip that overlap block.",
        "",
        "## One task",
        "",
        f"Before each delegated pass run `implementation-loop handoff --role <role>`. Python writes `handoff.md` and increments `round_trips`. After the coder (or 1-pack implement) returns, run `implementation-loop check` — Python runs `build`, `test:quick`, and the wiring audit when enforced, then appends the checker `result.md` entry. If check fails, read `.hive/implementation-loop/blocker.json`; repairable blockers go to the {repair_role} for a bounded repair/check cycle, while unknown or high-risk blockers are escalated. After each role, run `implementation-loop accept --role <role>`.",
        "",
        "The pass **appends** to `.hive/implementation-loop/result.md`. Each entry has `task`, `role`, `outcome`, `evidence`, and `question` (when `outcome` is `fail`). Do not overwrite earlier role entries for this task.",
        "",
        "A missing or stale result is a failed pass.",
        "",
        "Do not edit `AGENTS.md`.",
        "",
        "## Round trips",
        "",
        "Python checks `round_trips` on each `handoff`, including a re-handoff after a human answer. At 10, `handoff` exits 2 unless the human passed `--continue-after-cap`. The count resets to `0` on `commit`.",
        "",
        f"A role `fail` with `question` set: ask the human, then re-hand the same role (one round trip). Checker `fail` without a question returns to the {repair_role}, then checker. Repairable checker blockers are limited to four cycles and enforce a nine-second independent-pass pause. Review and sign-off are not loop gates; a passing check advances the task.",
        "",
        "## Git",
        "",
        "Run `implementation-loop commit` after the checker outcome is `pass`. Do not wait for reviewer or sign-off. Do not `git commit` yourself. Python commits product files, `tasks.md`, and any `plan.md` edit, leaves `.hive/` unstaged, and uses a message with the feature id and task id or a 6–10 word slug.",
        "",
        "Do not merge, force-push, or deploy. Do not push to trunk yourself; `commit` pushes there only when the `allow_trunk` setting is on.",
        "",
        "Python pushes when `push` is true and `origin` exists. If push fails, the commit is kept, `status` is `blocked`, and you ask the human. Do not retry silently.",
        "",
        "## Slice pause",
        "",
        "Each `##` section that contains a checkbox is a slice. A heading with no checkboxes is not a slice. If no such heading exists, the whole file is one slice.",
        "",
        "At the end of a slice run `test:full` from `commands.json`. On failure, set `status` to `blocked`, keep the commits, add no repair task, and ask the human.",
        "",
        "Continue to the next task when the checker passed and no assumption is unresolved. After `commit`, Python writes continue.json `next-task` when open tasks remain; the stop hook pings this chat. Do not wait for the human. Pause only when a task line still has `Assumption: unresolved`.",
        "",
        "## Retrospective",
        "",
        "When a feature reaches `status: complete`, append `YYYY-MM-DD | completed=N | feature-id` to `.hive/implementation-loop/retrospective.log` before starting another feature. Count only date lines. When `N` has grown by 5 or more since the last retrospective, run `.hive/implementation-loop/retrospective.md` before starting another feature. Ask for pull-request approval only when `pr_url` is set; otherwise ask for local merge approval.",
        "",
        "## Behavior stop",
        "",
        "If the code would change what the product does, stop. Set `status` to `blocked`, leave the diff uncommitted, and ask the human to update `spec.md` first.",
    ]
    if solo:
        lines.extend([
            "",
            "## 1-pack duties",
            "",
            "You implement yourself. You do not delegate to coder, checker, or reviewer files. Call `implementation-loop check` for the checker result, then run `implementation-loop commit`. Do not wait for reviewer or sign-off.",
        ])
    else:
        lines.extend([
            "",
            "## 4-pack duties",
            "",
            "Delegate to `coder.md`. Do not implement yourself. After the coder, run `implementation-loop check` (Python checker infrastructure). Call `handoff`, then `accept --role checker`, then `commit`. Review is outside the loop.",
        ])
    return "\n".join(lines) + "\n"


def render_role_coder() -> str:
    return """# Implementation loop coder

You implement the single task named in `.hive/implementation-loop/handoff.md`. You may edit product code. You do not commit, push, or deploy.

## Rules

- Read `docs/specs/<feature>/spec.md` and `plan.md` before editing.
- Change only what the task asks for.
- Record assumptions on the task in `tasks.md` as a marked line: `Assumption: ...` or `Assumption: unresolved ...`.
- Leave the work uncommitted when you return.
- If you hit a blocking question, append a `result.md` entry with `outcome: fail` and the `question` field. Do not guess.
- Do not edit `AGENTS.md`. Do not commit.
"""


def render_role_checker() -> str:
    return """# Implementation loop checker

Python owns this pass. Run `py -3.11 -m hive_planner implementation-loop check` (or Home **Loop check**). Do not re-run the gates by hand unless `check` is missing.

`check` runs `build` and `test:quick` from `.hive/implementation-loop/commands.json`, then the wiring audit when the project enforces it, and appends the checker `result.md` entry. You do not edit product code. You do not commit.

Do not edit `AGENTS.md`. Do not commit.
"""


def render_role_reviewer() -> str:
    return """# Implementation loop reviewer

You compare the diff to `docs/specs/<feature>/spec.md` and `plan.md`. You do not edit product code. You do not commit.

## Steps

1. Read `.hive/implementation-loop/handoff.md` and the coder's diff.
2. Check that the change matches the task and does not change what the product must do.
3. If the build approach changed, note the `plan.md` edit that is needed.
4. Append a `result.md` entry with `outcome: pass`, `outcome: fail`, `outcome: fail` plus `question` when you need human input, or `outcome: needs-sign-off`. Do not overwrite other roles.

Do not edit `AGENTS.md`. Do not commit.
"""


def render_retrospective() -> str:
    return """# Implementation loop retrospective

Run this when the coordinator counts five or more completed features since the last retrospective line.

## Steps

1. Read `.hive/implementation-loop/retrospective.log`. Count only lines that match `YYYY-MM-DD | completed=N | ...`.
2. Review task notes, result files, and commits since the last line.
3. Keep lessons that recur. Drop notes that apply to one task only.
4. Write proposals to `docs/proposals/implementation-loop-candidates.md` with `# operational` and `# behavioral` sections.
5. Do not edit `AGENTS.md` directly. The human approves each item.
   - Operational items go through `agents-propose` / `agents-apply`.
   - Behavioral items are applied by editing the owning `spec.md`.
   - Role notes are edited into `.hive/implementation-loop/roles/` after approval.
"""


def install_implementation_loop(root: Path, pack: str, *, force_pack: bool = False) -> list[str]:
    root = root.resolve()
    validate_pack(pack)
    loop_dir = root / LOOP_DIR
    role_dir = root / ROLE_DIR
    command_path = root / COMMAND_PATH
    rule_path = root / RULE_PATH

    written: list[str] = []

    state_path = loop_dir / "state.json"
    existing_state = _read_existing_json_object(state_path, "state.json")
    if existing_state is not None:
        existing_pack = str(existing_state.get("pack", ""))
        if existing_pack and existing_pack != pack and not force_pack:
            raise ValueError(f"Existing pack '{existing_pack}' — use --force-pack to change")
        if existing_pack != pack:
            existing_state["pack"] = pack
            _write_json(state_path, existing_state)
            written.append(_posix_rel(root, state_path))
    else:
        state = LoopState(pack=pack, branch=_current_branch(root))
        _write_json(state_path, state.to_dict())
        written.append(_posix_rel(root, state_path))

    commands_path = loop_dir / "commands.json"
    existing_commands = _read_existing_json_object(commands_path, "commands.json")
    discovered = _discover_commands(root)
    if existing_commands is None:
        commands = {
            "build": discovered.get("build", ""),
            "test:quick": discovered.get("test:quick", ""),
            "test:full": discovered.get("test:full", ""),
            "push": _detect_push_default(root),
        }
        _write_json(commands_path, commands)
        written.append(_posix_rel(root, commands_path))
    else:
        changed = False
        for key in ("build", "test:quick", "test:full"):
            if not str(existing_commands.get(key, "")).strip() and discovered.get(key):
                existing_commands[key] = discovered[key]
                changed = True
        if "push" not in existing_commands:
            existing_commands["push"] = _detect_push_default(root)
            changed = True
        if changed:
            _write_json(commands_path, existing_commands)
            written.append(_posix_rel(root, commands_path))

    log_path = loop_dir / "retrospective.log"
    if not log_path.is_file():
        log_path.write_text(RETROSPECTIVE_HEADER, encoding="utf-8")
        written.append(_posix_rel(root, log_path))

    notice_path = loop_dir / "NOTICE"
    if not notice_path.is_file():
        notice_path.write_text(NOTICE_TEXT, encoding="utf-8")
        written.append(_posix_rel(root, notice_path))

    _write_if_changed(loop_dir / "retrospective.md", render_retrospective(), root, written)
    _write_if_changed(role_dir / "coordinator.md", render_role_coordinator(pack), root, written)

    if pack == PACK_4:
        for name, renderer in (("coder", render_role_coder), ("checker", render_role_checker), ("reviewer", render_role_reviewer)):
            _write_if_changed(role_dir / f"{name}.md", renderer(), root, written)
    else:
        for name in ("coder", "checker", "reviewer"):
            p = role_dir / f"{name}.md"
            if p.is_file():
                p.unlink()
                written.append(_posix_rel(root, p) + " (removed)")

    _write_if_changed(command_path, render_cursor_command(pack), root, written)
    _write_if_changed(rule_path, render_cursor_rule(), root, written)

    return written


def _state_report_fields(state: dict[str, Any] | None, feature: str) -> dict[str, Any]:
    if not state:
        return {}
    if str(state.get("feature") or "") not in ("", feature):
        # The loop holds another feature: its task, round trips and PR are not this one's.
        return {"pack": str(state.get("pack", "")), "state_status": str(state.get("status", ""))}
    try:
        trips = int(state.get("round_trips", 0) or 0)
    except (TypeError, ValueError):
        trips = 0
    return {
        "round_trips": trips,
        "current_task": str(state.get("current_task", "")),
        "pack": str(state.get("pack", "")),
        "pr_url": str(state.get("pr_url", "")),
        "state_status": str(state.get("status", "")),
    }


UNKNOWN_BLOCK_REASON = (
    "blocked, but the reason was not saved. Run the test:full command from "
    ".hive/implementation-loop/commands.json to see what fails."
)


def _saved_block_reason(state: dict[str, Any] | None) -> str:
    if not state or str(state.get("status", "")) != "blocked":
        return ""
    return str(state.get("blocked_reason") or "") or UNKNOWN_BLOCK_REASON


def assess_implementation_readiness(root: Path, feature: str) -> ReadinessReport:
    root = root.resolve()
    feature = (feature or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", feature):
        return ReadinessReport(
            ready=False,
            feature=feature,
            missing=["invalid feature id"],
            blocked_reason="invalid feature id",
        )
    missing: list[str] = []

    project_json = root / ".hive" / "project.json"
    if not project_json.is_file():
        missing.append(".hive/project.json")

    for rel in (
        f"docs/specs/{feature}/spec.md",
        f"docs/specs/{feature}/plan.md",
        f"docs/specs/{feature}/tasks.md",
        f"docs/delta/20_micro/{feature}.md",
    ):
        if not (root / rel).is_file():
            missing.append(rel)

    tasks_path = root / f"docs/specs/{feature}/tasks.md"
    all_checked = tasks_path.is_file() and not _has_open_task(tasks_path)
    if tasks_path.is_file():
        try:
            _read_text(tasks_path)
        except (OSError, UnicodeError):
            missing.append(f"cannot read docs/specs/{feature}/tasks.md")

    from hive_planner.spec_drift import spec_creation_gaps
    from hive_planner.config import RepoPaths

    if (root / f"docs/specs/{feature}/spec.md").is_file() or tasks_path.is_file():
        missing.extend(spec_creation_gaps(RepoPaths(root=root), feature, include_active=True))

    commands_path = root / LOOP_DIR / "commands.json"
    try:
        commands = _read_existing_json_object(commands_path, "commands.json")
    except ValueError:
        commands = None
        missing.append("commands.json is not valid JSON")
    if commands is None and "commands.json is not valid JSON" not in missing:
        missing.append(".hive/implementation-loop/commands.json")
    elif commands is not None:
        for key in ("build", "test:quick", "test:full"):
            if not str(commands.get(key, "")).strip():
                missing.append(f"commands.json missing {key}")

    state_path = root / LOOP_DIR / "state.json"
    try:
        state = _read_existing_json_object(state_path, "state.json")
    except ValueError:
        state = None
        missing.append("state.json is not valid JSON")
    if state is None and "state.json is not valid JSON" not in missing:
        missing.append(".hive/implementation-loop/state.json")
    elif state is not None:
        pack = str(state.get("pack", ""))
        if pack not in VALID_PACKS:
            missing.append(f"invalid pack '{pack}'")

    if all_checked and not missing:
        return ReadinessReport(
            ready=True,
            feature=feature,
            missing=[],
            blocked_reason="complete",
            **_state_report_fields(state, feature),
        )

    if tasks_path.is_file() and not _has_open_task(tasks_path):
        missing.append(f"docs/specs/{feature}/tasks.md has no open task")

    trunk = _resolve_trunk(root)
    branch = _current_branch(root)
    if not branch or branch == "HEAD":
        missing.append("no current git branch")
    elif branch == trunk and not read_allow_trunk(root):
        missing.append(f"current branch '{branch}' is trunk '{trunk}'")

    ready = not missing
    return ReadinessReport(
        ready=ready,
        feature=feature,
        missing=missing,
        blocked_reason="; ".join(missing) if missing else _saved_block_reason(state),
        **_state_report_fields(state, feature),
    )


def preview_agent_prompt(pack: str) -> str:
    validate_pack(pack)
    return render_role_coordinator(pack)


def read_installed_pack(root: Path) -> str | None:
    state = _read_json(root.resolve() / LOOP_DIR / "state.json")
    if not state:
        return None
    pack = str(state.get("pack", ""))
    return pack if pack in VALID_PACKS else None


class CoordinatorError(Exception):
    def __init__(self, message: str, **fields: Any) -> None:
        super().__init__(message)
        self.fields = fields


@dataclass
class CoordinatorReport:
    ok: bool
    action: str
    feature: str
    task: str = ""
    role: str = ""
    round_trips: int = 0
    blocked_reason: str = ""
    dirty: list[str] = field(default_factory=list)
    feature_scope: list[str] = field(default_factory=list)
    related_dirty: list[str] = field(default_factory=list)
    unrelated_dirty: list[str] = field(default_factory=list)
    dirty_confidence: float = 1.0
    dirty_confidence_tier: str = "high"
    dirty_confidence_reasons: list[str] = field(default_factory=list)
    dirty_auto_start: bool = True
    commit: str = ""
    next_role: str = ""
    pr_url: str = ""
    blocker: dict[str, Any] = field(default_factory=dict)
    # What went wrong, when `blocked_reason` is only a code such as "fail".
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "action": self.action,
            "feature": self.feature,
            "task": self.task,
            "role": self.role,
            "round_trips": self.round_trips,
            "blocked_reason": self.blocked_reason,
            "dirty": self.dirty,
            "feature_scope": self.feature_scope,
            "related_dirty": self.related_dirty,
            "unrelated_dirty": self.unrelated_dirty,
            "dirty_confidence": self.dirty_confidence,
            "dirty_confidence_tier": self.dirty_confidence_tier,
            "dirty_confidence_reasons": self.dirty_confidence_reasons,
            "dirty_auto_start": self.dirty_auto_start,
            "commit": self.commit,
            "next_role": self.next_role,
            "pr_url": self.pr_url,
            "blocker": self.blocker,
            "detail": self.detail,
        }


def _loop_dir(root: Path) -> Path:
    return root / LOOP_DIR


DIRTY_OVERRIDE_MODES = ("block", "allow")


def _settings_path(root: Path) -> Path:
    return _loop_dir(root) / "settings.json"


def read_dirty_override(root: Path) -> str:
    """Return the persistent dirty override: 'block' (default) or 'allow'.

    Missing or unreadable settings fail closed to 'block'.
    """
    mode = str(_read_settings(root).get("dirty_override", "block")).strip().lower()
    return mode if mode in DIRTY_OVERRIDE_MODES else "block"


def _read_settings(root: Path) -> dict[str, Any]:
    """The settings object, or empty when the file is missing or unreadable."""
    try:
        raw = json.loads(_settings_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _write_setting(root: Path, key: str, value: Any) -> None:
    """Store one setting and keep the others."""
    settings = _read_settings(root)
    settings[key] = value
    path = _settings_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def read_allow_trunk(root: Path) -> bool:
    """True only when settings.json holds a literal true. Anything else keeps trunk closed."""
    return _read_settings(root).get("allow_trunk") is True


def set_allow_trunk(root: Path, allow: bool) -> bool:
    """Persist whether the loop may run, commit and push on trunk."""
    _write_setting(root, "allow_trunk", bool(allow))
    return bool(allow)


CONTINUE_REL = LOOP_DIR / "continue.json"
CHECK_PID_REL = LOOP_DIR / "check.pid"
CODESPEC_FOLLOWUP = (
    "CodeSpec is still running. The checker failed or stalled. "
    "Read .cursor/commands/implementation-loop.md and continue the current task. "
    "Repair the blocker if repairable, then run implementation-loop check. "
    "Do not ask whether to continue. Do not start a different feature."
)

CODESPEC_NEXT_TASK_FOLLOWUP = (
    "CodeSpec is still running. Read .cursor/commands/implementation-loop.md and "
    "implement current_task from .hive/implementation-loop/state.json. "
    "Handoff, implement, check, accept checker, commit. Do not ask whether to continue. "
    "Do not start a different feature."
)


def _continue_path(root: Path) -> Path:
    return root / CONTINUE_REL


def _check_pid_path(root: Path) -> Path:
    return root / CHECK_PID_REL


def write_codespec_continue(
    root: Path,
    *,
    active: bool,
    reason: str,
    pause_seconds: int | None = None,
) -> None:
    """Runtime ping file for the stop hook. Not a product commit."""
    path = _continue_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    pause = BLOCKER_PAUSE_SECONDS if pause_seconds is None else int(pause_seconds)
    payload = {
        "active": bool(active),
        "reason": str(reason),
        "pause_seconds": pause,
        "pid": os.getpid(),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def codespec_followup_message(root: Path) -> str:
    """Stop-hook text: next-task after commit, else checker fail/stall."""
    cont_path = _continue_path(root)
    if cont_path.is_file():
        try:
            raw = json.loads(cont_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        if isinstance(raw, dict) and str(raw.get("reason") or "") == "next-task":
            return CODESPEC_NEXT_TASK_FOLLOWUP
    return CODESPEC_FOLLOWUP


def _mark_check_started(root: Path) -> None:
    path = _check_pid_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(os.getpid()), encoding="utf-8")


def _mark_check_finished(root: Path) -> None:
    path = _check_pid_path(root)
    try:
        path.unlink()
    except FileNotFoundError:
        return


def codespec_should_followup(root: Path) -> bool:
    """True when the stop hook should ping the agent (checker fail or stall)."""
    try:
        state = _load_state(root)
    except Exception:
        return False
    if state.status != "running" or not state.feature:
        return False
    pid_path = _check_pid_path(root)
    if pid_path.is_file():
        try:
            pid = int(pid_path.read_text(encoding="utf-8").strip() or "0")
        except ValueError:
            pid = 0
        if _pid_is_running(pid) or pid == 0:
            return True
        return True
    cont_path = _continue_path(root)
    if not cont_path.is_file():
        return False
    try:
        raw = json.loads(cont_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(raw, dict) or not raw.get("active"):
        return False
    blocker = _load_blocker(root, feature=state.feature, task=state.current_task)
    if blocker:
        try:
            if int(blocker.get("attempt", 0)) >= int(blocker.get("max_attempts", BLOCKER_REPAIR_CYCLE_LIMIT)):
                return False
        except (TypeError, ValueError):
            return False
    return True


def set_dirty_override(root: Path, mode: str) -> str:
    """Persist the dirty override preference and return the stored mode."""
    mode = (mode or "").strip().lower()
    if mode not in DIRTY_OVERRIDE_MODES:
        raise CoordinatorError(
            "dirty_override must be block or allow",
            action="settings",
        )
    _write_setting(root, "dirty_override", mode)
    return mode


def _read_feature_tasks(root: Path, feature: str, action: str) -> str:
    path = root / f"docs/specs/{feature}/tasks.md"
    if not path.is_file():
        raise CoordinatorError(
            f"docs/specs/{feature}/tasks.md is missing",
            action=action,
            feature=feature,
        )
    try:
        return _read_text(path)
    except (OSError, UnicodeError) as exc:
        raise CoordinatorError(
            f"cannot read tasks.md: {exc}",
            action=action,
            feature=feature,
        ) from exc


def _not_running(state: LoopState) -> str:
    if state.status == "blocked":
        reason = _saved_block_reason(state.to_dict())
        return f"loop is blocked: {reason} Fix that, then start with --force-feature."
    return "loop is not running — start first"


def _load_state(root: Path) -> LoopState:
    path = _loop_dir(root) / "state.json"
    try:
        data = _read_existing_json_object(path, "state.json")
    except ValueError as exc:
        raise CoordinatorError(str(exc), action="load") from exc
    if data is None:
        raise CoordinatorError("state.json is missing — install the loop first", action="load")
    return LoopState.from_dict(data)


def _save_state(root: Path, state: LoopState) -> None:
    if state.status != "blocked":
        state.blocked_reason = ""
    try:
        _write_json(_loop_dir(root) / "state.json", state.to_dict())
    except OSError as exc:
        raise CoordinatorError(f"cannot write state.json: {exc}", action="save") from exc


# The loop runs unattended: a password prompt would sit there with nobody to answer it.
NO_PROMPT_ENV = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GH_PROMPT_DISABLED": "1"}
NETWORK_TIMEOUT_S = 300
# Far longer than any build or test run here; it only stops a hung one from holding the loop forever.
COMMAND_TIMEOUT_S = 7200


def _git(root: Path, *args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **NO_PROMPT_ENV}
    if extra_env:
        env.update(extra_env)
    limit = NETWORK_TIMEOUT_S if args[:1] == ("push",) else None
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            stdin=subprocess.DEVNULL,
            timeout=limit,
        )
    except FileNotFoundError:
        return subprocess.CompletedProcess(["git", *args], 127, stdout="", stderr="git not found")
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            ["git", *args], 124, stdout="", stderr=f"error: git {args[0]} gave no answer in {limit} seconds"
        )


def _dirty_paths(root: Path) -> list[str]:
    # -z: paths come as written. The default form escapes any non-ASCII name ("caf\303\251.py").
    proc = _git(root, "status", "--porcelain", "-z", "-uall")
    if proc.returncode != 0:
        raise CoordinatorError(proc.stderr.strip() or "git status failed", action="git")
    paths: list[str] = []
    records = iter(proc.stdout.split("\0"))
    for record in records:
        if len(record) < 4:
            continue
        paths.append(record[3:].replace("\\", "/"))
        if "R" in record[:2] or "C" in record[:2]:
            next(records, None)  # the old name of a rename or copy follows as its own record
    return paths


def _is_repo_root_agents_md(path: str) -> bool:
    """True only for the checkout's durable-memory AGENTS.md, not plugin copies."""
    posix = str(path).replace("\\", "/").strip().strip('"')
    while posix.startswith("./"):
        posix = posix[2:]
    return posix == "AGENTS.md"


def _paths_for_commit(root: Path, feature: str, baseline: list[str]) -> list[str]:
    now = _unrelated_dirty(_dirty_paths(root))
    baseline_set = set(baseline)
    keep = {
        f"docs/specs/{feature}/tasks.md",
        f"docs/specs/{feature}/plan.md",
    }
    return [
        path for path in now
        if (path in keep or path not in baseline_set) and not _looks_secret(path)
    ]


def _looks_secret(path: str) -> bool:
    """Files that hold keys. The loop commits and pushes unattended, so it never adds one."""
    name = path.rsplit("/", 1)[-1].lower()
    if name.endswith((".example", ".sample", ".template")):
        return False
    return (
        name == ".env"
        or name.startswith(".env.")
        or name in {"credentials.json", "id_rsa", "id_ed25519"}
        or name.endswith((".pfx", ".p12"))
    )


def _unrelated_dirty(paths: list[str]) -> list[str]:
    unrelated: list[str] = []
    for posix in paths:
        if posix.startswith(".hive/") or posix == ".hive":
            continue
        parts = posix.split("/")
        if posix.endswith((".pyc", ".pyo")) or any(part in _SKIP_DIRTY_NAMES for part in parts):
            continue
        unrelated.append(posix)
    return unrelated


def _feature_scope(root: Path, feature: str) -> list[str]:
    """Return the feature-owned docs and declared implementation targets."""
    feature_docs = [
        f"docs/specs/{feature}/spec.md",
        f"docs/specs/{feature}/plan.md",
        f"docs/specs/{feature}/tasks.md",
    ]
    scope = feature_docs + _plan_file_targets(root, feature)
    return list(dict.fromkeys(scope))


def _feature_related_dirty(root: Path, feature: str, paths: list[str]) -> tuple[list[str], list[str]]:
    """Split non-runtime dirty paths by the feature's declared plan targets."""
    targets = _feature_scope(root, feature)
    related: list[str] = []
    unrelated: list[str] = []
    for path in paths:
        if any(_targets_overlap(path, target) for target in targets):
            related.append(path)
        else:
            unrelated.append(path)
    return related, unrelated


def _is_documentation_dirty(path: str) -> bool:
    """Return whether a dirty path is safe to auto-start around."""
    normalized = path.replace("\\", "/").casefold()
    if normalized == "start_here.md":
        return False
    suffix = Path(normalized).suffix
    return suffix in {".md", ".mdx", ".mdc", ".rst", ".txt", ".adoc", ".log"}


_REVIEWABLE_MANIFEST_NAMES = frozenset(
    {
        "pyproject.toml",
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "uv.lock",
        "poetry.lock",
        "pdm.lock",
        "cargo.toml",
        "cargo.lock",
        "go.mod",
        "go.sum",
    }
)


def _is_reviewable_infrastructure_dirty(path: str) -> bool:
    """Workspace tooling paths that may auto-start after a passing preflight."""
    normalized = path.replace("\\", "/").casefold()
    if normalized.startswith((".cursor/", ".github/")):
        return True
    name = Path(normalized).name
    return name in _REVIEWABLE_MANIFEST_NAMES


_SECRET_NAME_TOKENS = frozenset(
    {
        "env",
        "secret",
        "secrets",
        "credential",
        "credentials",
        "token",
        "tokens",
        "private",
        "auth",
        "oauth",
        "password",
        "passwd",
        "passphrase",
        "apikey",
    }
)
_SSH_KEY_PREFIXES = ("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa")


def _is_start_blocking_dirty(path: str) -> bool:
    """Return whether unrelated dirt must block start without human `--allow-dirty`.

    Root AGENTS.md is documentation-class (decision 2026-11-09), so it is not
    start-blocking. Secrets and destructive config remain fail-closed.
    """
    normalized = path.replace("\\", "/").casefold()
    name_parts = set(normalized.split("/"))
    hard_names = {
        ".env",
        ".gitconfig",
        "credentials",
        "credential",
        "secrets",
        "secret",
        "tokens",
        "token",
        "private",
    }
    if bool(name_parts & hard_names) or normalized.endswith((".pem", ".key", ".p12", ".pfx")):
        return True
    basename = Path(normalized).name
    basename_tokens = set(re.split(r"[-_.]+", basename))
    if basename_tokens & _SECRET_NAME_TOKENS:
        return True
    if basename_tokens & {"apikey", "apikeys"}:
        return True
    if (
        basename_tokens & {"api", "access", "private", "secret"}
        and basename_tokens & {"key", "keys"}
    ) or basename.startswith(_SSH_KEY_PREFIXES):
        return True
    config_suffixes = (".cfg", ".conf", ".ini", ".json", ".tf", ".tfvars", ".toml", ".yml", ".yaml")
    destructive_names = {"deploy", "deployment", "prod", "production", "terraform"}
    stem_parts = set(re.split(r"[-_.]", Path(normalized).stem.casefold()))
    return Path(normalized).suffix in config_suffixes and bool(
        (name_parts | stem_parts) & destructive_names
    )


def _preflight_loop_once(root: Path) -> tuple[bool, list[str], bool]:
    """One neuron: a single bounded check of `build`, else `test:quick`.

    Returns (passed, reasons, unresolved). `unresolved` is True when no check
    command is configured, which is a config error and never retried.
    """
    build = _run_named_command(
        root,
        "build",
        timeout_seconds=DIRTY_PREFLIGHT_TIMEOUT_SECONDS,
    )
    if build.returncode == 0:
        return True, ["build preflight passed"], False
    missing_build = build.returncode == 127 and (
        "missing build" in (build.stderr or "") or "commands.json missing build" in (build.stderr or "")
    )
    if not missing_build:
        reasons = ["build preflight failed"]
        if (build.stderr or "").strip():
            reasons.append((build.stderr or "").strip().splitlines()[-1][:240])
        return False, reasons, False
    quick = _run_named_command(
        root,
        "test:quick",
        timeout_seconds=DIRTY_PREFLIGHT_TIMEOUT_SECONDS,
    )
    if quick.returncode == 0:
        return True, ["test:quick preflight passed"], False
    missing_quick = quick.returncode == 127 and (
        "missing test:quick" in (quick.stderr or "") or "commands.json missing test:quick" in (quick.stderr or "")
    )
    reasons = ["test:quick preflight failed or was unavailable"]
    if (quick.stderr or "").strip():
        reasons.append((quick.stderr or "").strip().splitlines()[-1][:240])
    return False, reasons, missing_quick


def _dirty_scope_preflight(root: Path) -> tuple[bool, list[str]]:
    """Cascade of four preflight loops for unrelated dirt.

    Each loop is a neuron: it runs the bounded check (`build`, or `test:quick`
    when no build command is configured) and fires the next loop only on pass.
    Nine seconds pause between consecutive loops. Any failure stops the cascade
    (fail-closed); an unresolved command stops it without pausing. A failure
    stays low-confidence and needs explicit `--allow-dirty`.
    """
    reasons: list[str] = []
    for index in range(1, DIRTY_PREFLIGHT_LOOP_COUNT + 1):
        if index > 1:
            time.sleep(DIRTY_PREFLIGHT_PAUSE_SECONDS)
        passed, loop_reasons, unresolved = _preflight_loop_once(root)
        label = f"loop {index}/{DIRTY_PREFLIGHT_LOOP_COUNT}"
        if not passed:
            reasons.append(f"{label} failed")
            reasons.extend(loop_reasons)
            if unresolved:
                reasons.append("unresolved preflight command; no cascade retry")
            return False, reasons
        reasons.append(f"{label} " + loop_reasons[0])
    return True, reasons


def _assess_dirty_scope(
    root: Path, feature: str
) -> tuple[list[str], list[str], float, str, list[str], bool]:
    """Classify dirty paths using hard-risk and quick-check evidence."""
    dirty = _unrelated_dirty(_dirty_paths(root))
    related, unrelated = _feature_related_dirty(root, feature, dirty)
    if not unrelated:
        confidence = 1.0
        return (
            related,
            unrelated,
            confidence,
            "high",
            ["all dirty paths are feature-scoped or runtime"],
            confidence >= DIRTY_AUTO_START_THRESHOLD,
        )
    # Hard-risk check runs before the documentation shortcut so secret-named
    # docs (for example `secrets.md`) cannot bypass the fail-closed gate.
    start_blocking = [path for path in unrelated if _is_start_blocking_dirty(path)]
    # Workspace infrastructure (.cursor/**, .github/**, manifests) is reviewable
    # risk even when its extension looks like documentation (for example .md).
    risky = [
        path
        for path in unrelated
        if not _is_documentation_dirty(path) or _is_reviewable_infrastructure_dirty(path)
    ]
    if not risky and not start_blocking:
        confidence = 0.85
        return (
            related,
            unrelated,
            confidence,
            "medium",
            ["outside dirty paths are documentation-only", "commit isolation excludes baseline paths"],
            confidence >= DIRTY_AUTO_START_THRESHOLD,
        )
    if start_blocking:
        return (
            related,
            unrelated,
            0.25,
            "low",
            [
                "start-blocking dirty paths require human approval",
                "start-blocking paths: "
                + ", ".join(sorted(start_blocking)[:8])
                + (" …" if len(start_blocking) > 8 else ""),
            ],
            False,
        )
    preflight_ok, preflight_reasons = _dirty_scope_preflight(root)
    reviewable = [path for path in risky if _is_reviewable_infrastructure_dirty(path)]
    if preflight_ok:
        reasons = [
            "unrelated paths are baseline-isolated from this feature",
            *preflight_reasons,
            "commit isolation excludes baseline paths",
        ]
        if reviewable:
            reasons.append(
                "reviewable workspace infrastructure: " + ", ".join(sorted(reviewable)[:8])
                + (" …" if len(reviewable) > 8 else "")
            )
        return (
            related,
            unrelated,
            0.85,
            "medium",
            reasons,
            True,
        )
    confidence = 0.25
    return (
        related,
        unrelated,
        confidence,
        "low",
        [
            *preflight_reasons,
            "human approval is required",
        ],
        confidence >= DIRTY_AUTO_START_THRESHOLD,
    )


# T001, PP-T10a, TL83, TX2. Without an id a task is known only by its full text, and rewording loses it.
_LEADING_TASK_ID_RE = re.compile(r"^\**\s*((?:[A-Za-z][A-Za-z0-9]*-)?T[LX]?\d+[a-z]?)\b\**", re.IGNORECASE)


def _leading_task_id(text: str) -> str:
    """Task id at the start of a task line or entry: T001, or bold PP-T12 / PP-T10a."""
    match = _LEADING_TASK_ID_RE.match((text or "").strip())
    return match.group(1) if match else ""


def _checkbox_indent(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _is_container_task_line(lines: list[str], index: int) -> bool:
    """A parent open box whose indented open sub-boxes follow is a container, not a task."""
    parent_indent = _checkbox_indent(lines[index])
    for line in lines[index + 1 :]:
        if not line.strip():
            continue
        if _checkbox_indent(line) <= parent_indent:
            return False
        if re.match(r"^[ \t]*- \[ \] ", line):
            return True
    return False


def _parse_open_task_line(line: str, heading: str) -> tuple[str, str, str] | None:
    match = re.match(r"^[ \t]{0,3}- \[ \] (.+)$", line)
    if not match:
        return None
    body = match.group(1).strip()
    task_id = _leading_task_id(body)
    return task_id, heading, body


def _first_open_task(text: str) -> tuple[str, str, str]:
    heading = ""
    lines = _without_wiring_audit_section(text).splitlines()
    for index, line in enumerate(lines):
        if line.startswith("## "):
            heading = line[3:].strip()
        parsed = _parse_open_task_line(line, heading)
        if parsed and not _is_container_task_line(lines, index):
            return parsed
    return "", "", ""


def _open_task_for_current(text: str, current: str, *, action: str) -> tuple[str, str, str]:
    heading = ""
    if current:
        lines = _without_wiring_audit_section(text).splitlines()
        for index, line in enumerate(lines):
            if line.startswith("## "):
                heading = line[3:].strip()
            parsed = _parse_open_task_line(line, heading)
            if (
                parsed
                and _task_token_matches(parsed[2], current, current)
                and not _is_container_task_line(lines, index)
            ):
                return parsed
        raise CoordinatorError(
            "current task is not an open checkbox",
            action=action,
            task=current,
        )
    return _first_open_task(text)


def _task_slug(body: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", body)
    if words and re.match(r"^T\d+$", words[0], re.IGNORECASE):
        words = words[1:]
    chosen = words[:10]
    return "-".join(w.lower() for w in chosen) if chosen else "task"


def _task_token_matches(rest: str, task_id: str, body: str) -> bool:
    rest = rest.strip()
    if body and rest == body:
        return True
    if not task_id:
        return False
    token = _leading_task_id(rest) or (rest.split()[0] if rest else "")
    return token == (_leading_task_id(task_id) or task_id)


def _check_off_task(text: str, task_id: str, body: str) -> str:
    lines = text.splitlines(keepends=True)
    done = False
    in_audit = False
    in_comment = False
    fence_marker = ""
    out: list[str] = []
    for line in lines:
        stripped = line.lstrip("\ufeff").rstrip("\r\n")
        if in_comment or (not fence_marker and _opens_comment(stripped)):
            in_comment = "-->" not in stripped
            out.append(line)
            continue
        if fence_marker:
            if _closes_fence(stripped, fence_marker):
                fence_marker = ""
            out.append(line)
            continue
        opened = _open_fence(stripped)
        if opened:
            fence_marker = opened
            out.append(line)
            continue
        if re.match(r"^## .*Integration wiring audit.*$", stripped):
            in_audit = True
        elif in_audit and stripped.startswith("## "):
            in_audit = False
        if not done and not (in_audit and _is_wiring_checklist_line(stripped)):
            match = re.match(r"^([ \t]{0,3}- \[ \] )(.+?)(\r?\n)?$", line)
            if match:
                rest = match.group(2).strip()
                if _task_token_matches(rest, task_id, body):
                    nl = match.group(3) or ""
                    indent = match.group(1)[: len(match.group(1)) - len("- [ ] ")]
                    line = f"{indent}- [x] {rest}{nl}"
                    done = True
        out.append(line)
    if not done:
        raise CoordinatorError("could not check off the current task", action="commit")
    return "".join(out)


def _task_line_unresolved(text: str, task_id: str, body: str) -> bool:
    """The open-task reader ignores fenced examples. This check must use that same text."""
    for line in _without_wiring_audit_section(text).splitlines():
        match = re.match(r"^[ \t]{0,3}- \[ \] (.+)$", line)
        if not match:
            continue
        rest = match.group(1).strip()
        if _task_token_matches(rest, task_id, body):
            return "assumption: unresolved" in line.lower()
    return False


def _slice_has_open_after(text: str, heading: str) -> bool:
    text = _without_wiring_audit_section(text)
    if not heading:
        return _has_open_task_text(text)
    in_slice = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_slice = line[3:].strip() == heading
            continue
        if in_slice and re.match(r"^[ \t]{0,3}- \[ \]", line):
            return True
    return False


def _has_open_task_text(text: str) -> bool:
    return re.search(r"^[ \t]{0,3}- \[ \]", _without_wiring_audit_section(text), re.MULTILINE) is not None


def parse_result_entries(text: str) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("- "):
            if current:
                entries.append(current)
            current = {}
            rest = line[2:]
            if ":" in rest:
                key, value = rest.split(":", 1)
                _set_result_field(current, key, value)
            continue
        if current is not None and ":" in line:
            key, value = line.split(":", 1)
            _set_result_field(current, key, value)
    if current:
        entries.append(current)
    return entries


def _set_result_field(entry: dict[str, str], key: str, value: str) -> None:
    name = key.strip().lower()
    text = value.strip()
    if name in {"role", "outcome"}:
        # Agents write these as **pass**, `pass` or "pass." too; the word is what counts.
        text = text.lower().strip(" *`_\"'.")
    entry[name] = text


def _entry_task_matches(entry: dict[str, str], task: str) -> bool:
    if not task:
        return True
    return _task_token_matches(str(entry.get("task", "")).strip(), task, task)


def _last_entry(entries: list[dict[str, str]], task: str, role: str) -> dict[str, str] | None:
    found: dict[str, str] | None = None
    for entry in entries:
        if entry.get("role") != role:
            continue
        if not _entry_task_matches(entry, task):
            continue
        found = entry
    return found


def _last_outcome(entries: list[dict[str, str]], task: str, role: str) -> str | None:
    entry = _last_entry(entries, task, role)
    if entry is None:
        return None
    return entry.get("outcome", "")


def _next_role_after_accept(role: str, outcome: str, question: str) -> str:
    if outcome == "fail":
        if question.strip():
            return role
        if role in {"checker", "reviewer"}:
            return "coder"
    return role


def _role_pass_after(entries: list[dict[str, str]], task: str, later_role: str, earlier_role: str) -> bool:
    later_idx = _last_role_index(entries, task, later_role)
    if later_idx is None or entries[later_idx].get("outcome") != "pass":
        return False
    earlier_idx = _last_role_index(entries, task, earlier_role)
    if earlier_idx is None:
        return False
    return later_idx > earlier_idx


def _checker_pass_after_coder(entries: list[dict[str, str]], task: str) -> bool:
    return _role_pass_after(entries, task, "checker", "coder")


def _last_role_index(entries: list[dict[str, str]], task: str, role: str) -> int | None:
    found: int | None = None
    for index, entry in enumerate(entries):
        if entry.get("role") != role:
            continue
        if not _entry_task_matches(entry, task):
            continue
        found = index
    return found


def _force_coder_after_fail(entries: list[dict[str, str]], task: str, failed_role: str) -> bool:
    """True when the last outcome for failed_role is fail without question and no later coder."""
    index = _last_role_index(entries, task, failed_role)
    if index is None:
        return False
    entry = entries[index]
    if entry.get("outcome") != "fail":
        return False
    if str(entry.get("question", "")).strip():
        return False
    for later in entries[index + 1 :]:
        if later.get("role") == "coder" and _entry_task_matches(later, task):
            return False
    return True


def _result_path(root: Path) -> Path:
    return _loop_dir(root) / "result.md"


def _read_result_text(root: Path, action: str) -> str:
    path = _result_path(root)
    if not path.is_file():
        return ""
    try:
        return _read_text(path)
    except (OSError, UnicodeError) as exc:
        raise CoordinatorError(f"cannot read result.md: {exc}", action=action) from exc


def _reset_result(root: Path, task: str) -> None:
    try:
        _result_path(root).write_text(f"# result — {task or 'current task'}\n", encoding="utf-8")
    except OSError as exc:
        raise CoordinatorError(f"cannot write result.md: {exc}", action="handoff") from exc


def _evidence_line(label: str, proc: subprocess.CompletedProcess[str]) -> str:
    blob = (proc.stderr or proc.stdout or "").strip().replace("\n", " ")
    if len(blob) > 400:
        blob = blob[:400] + "…"
    extra = f": {blob}" if blob else ""
    return f"{label} exit {proc.returncode}{extra}"


def _append_result_entry(
    root: Path,
    task: str,
    role: str,
    outcome: str,
    evidence: str,
    *,
    action: str,
) -> None:
    path = _result_path(root)
    existing = _read_result_text(root, action)
    if not existing.strip():
        existing = f"# result — {task or 'current task'}\n"
    safe = evidence.replace("\n", " ").strip() or "(no evidence)"
    block = (
        f"\n- task: {task}\n"
        f"  role: {role}\n"
        f"  outcome: {outcome}\n"
        f"  evidence: {safe}\n"
    )
    try:
        path.write_text(existing + block, encoding="utf-8")
    except OSError as exc:
        raise CoordinatorError(f"cannot write result.md: {exc}", action=action) from exc


def _checker_wiring_audit_step(root: Path, feature: str) -> tuple[str, bool] | None:
    from hive_planner.config import RepoPaths
    from hive_planner.wiring_audit import check_wiring_audit, wiring_audit_enforced

    paths = RepoPaths(root=root)
    if not wiring_audit_enforced(paths):
        return None
    report = check_wiring_audit(paths, feature=feature)
    detail = (report.detail or "").replace("\n", " ").strip()
    if len(detail) > 400:
        detail = detail[:400] + "…"
    extra = f": {detail}" if detail else ""
    return (f"wiring-audit {'pass' if report.ok else 'fail'}{extra}", report.ok)


def _completed_feature_count(text: str) -> int:
    return len(re.findall(r"^\d{4}-\d{2}-\d{2} \| completed=", text, re.MULTILINE))


def _retrospective_due(completed: int, last: int = 0) -> bool:
    return completed > 0 and completed >= last + 5


def _ensure_proposal_stub(root: Path) -> None:
    path = root / "docs" / "proposals" / "implementation-loop-candidates.md"
    if path.is_file() and path.read_text(encoding="utf-8").strip():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# operational\n\n# behavioral\n", encoding="utf-8")


def _append_retrospective(root: Path, feature: str) -> int:
    log_path = _loop_dir(root) / "retrospective.log"
    existing = log_path.read_text(encoding="utf-8") if log_path.is_file() else RETROSPECTIVE_HEADER
    if re.search(rf"\| {re.escape(feature)}\s*$", existing, re.MULTILINE):
        return _completed_feature_count(existing)
    n = _completed_feature_count(existing) + 1
    line = f"{date.today().isoformat()} | completed={n} | {feature}\n"
    if not existing.endswith("\n"):
        existing += "\n"
    log_path.write_text(existing + line, encoding="utf-8")
    return n


def _gh(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["gh", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, **NO_PROMPT_ENV},
            stdin=subprocess.DEVNULL,
            timeout=NETWORK_TIMEOUT_S,
        )
    except FileNotFoundError:
        return subprocess.CompletedProcess(["gh", *args], 127, stdout="", stderr="gh not found")
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(["gh", *args], 124, stdout="", stderr="gh gave no answer in time")


def _open_or_reuse_pull_request(root: Path, state: LoopState, feature: str) -> str:
    if state.branch and state.branch == _resolve_trunk(root):
        return ""
    existing = state.pr_url.strip()
    if existing:
        return existing
    created = _gh(
        root,
        "pr",
        "create",
        "--title",
        f"implementation-loop {feature}",
        "--body",
        f"Implementation-loop commits for `{feature}`.",
    )
    if created.returncode != 0:
        return ""
    blob = "\n".join((created.stdout or "", created.stderr or ""))
    lines = [line.strip() for line in blob.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("http://") or line.startswith("https://"):
            return line
    return ""


def diagnose_checker_blocker(evidence: str) -> dict[str, Any]:
    """Classify common checker failures without changing product code."""
    text = str(evidence or "")
    lowered = text.casefold()
    if "unexpected keyword argument" in lowered or "takes" in lowered and "argument" in lowered:
        return {
            "class": "interface-mismatch",
            "confidence": 0.98,
            "repairable": True,
            "next_action": "coder: inspect the caller and callee signatures, then add the smallest compatible fix",
        }
    if "modulenotfounderror" in lowered or "no module named" in lowered:
        return {
            "class": "missing-test-fixture",
            "confidence": 0.94,
            "repairable": True,
            "next_action": "coder: verify the dependency is declared or restore the scoped test fixture",
        }
    if "wiring audit attestation" in lowered or "attestation stale" in lowered:
        return {
            "class": "wiring-audit-needed",
            "confidence": 0.97,
            "repairable": True,
            "next_action": (
                "coder: verify each wiring checklist line in tasks.md, tick it, then run "
                "`hive_planner wiring-audit record --evidence \"<command you ran>\"`"
            ),
        }
    if "generated" in lowered and (
        "stale" in lowered or "out of date" in lowered or "out-of-date" in lowered
    ):
        return {
            "class": "stale-generated-artifact",
            "confidence": 0.9,
            "repairable": True,
            "next_action": "coder: regenerate only the declared artifact and rerun the checker",
        }
    return {
        "class": "unrecognized-checker-failure",
        "confidence": 0.0,
        "repairable": False,
        "next_action": "human: inspect the failure before any repair",
    }


def _redact_blocker_evidence(evidence: str) -> str:
    text = str(evidence or "").replace("\n", " ").replace("\r", " ").strip()
    # name=value or "name": "value", with the secret word anywhere in the name (GITHUB_TOKEN,
    # AWS_SECRET_ACCESS_KEY): `\b` alone sees no word boundary at an underscore.
    text = re.sub(
        r"(?i)([A-Za-z0-9_-]*(?:password|passwd|secret|token|api[_-]?key|authorization)[A-Za-z0-9_-]*)"
        r"[\"']?\s*[:=]\s*(?:bearer\s+)?(?:\"[^\"]*\"|'[^']*'|\S+)",
        r"\1=<redacted>",
        text,
    )
    text = re.sub(r"(\w+://[^/\s:@]*):[^/\s@]+@", r"\1:<redacted>@", text)  # password in a URL
    text = re.sub(
        r"(?i)\b(password|passwd|secret|token|api[_-]?key|authorization)\b"
        r"(\s*[:=]\s*|\s+)(bearer\s+)?\S+",
        r"\1=<redacted>",
        text,
    )
    return text[:400]


def _load_blocker(
    root: Path,
    *,
    feature: str = "",
    task: str = "",
) -> dict[str, Any]:
    path = root / BLOCKER_PATH
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, MemoryError):
        return {}
    if not isinstance(payload, dict):
        return {}
    if feature and payload.get("feature") != feature:
        return {}
    if task and payload.get("task") != task:
        return {}
    return payload


def _save_blocker(root: Path, state: LoopState, diagnosis: dict[str, Any], evidence: str) -> dict[str, Any]:
    prior = _load_blocker(root, feature=state.feature, task=state.current_task)
    try:
        attempt = int(prior.get("attempt", 0)) + 1
    except (TypeError, ValueError, OverflowError):
        attempt = 1
    bounded_evidence = _redact_blocker_evidence(evidence)
    blocker = {
        "feature": state.feature,
        "task": state.current_task,
        "attempt": attempt,
        "max_attempts": BLOCKER_REPAIR_CYCLE_LIMIT,
        "pause_seconds": BLOCKER_PAUSE_SECONDS,
        "class": diagnosis.get("class", "unrecognized-checker-failure"),
        "confidence": diagnosis.get("confidence", 0.0),
        "repairable": bool(diagnosis.get("repairable")),
        "next_action": diagnosis.get("next_action", "human: inspect the failure before any repair"),
        "evidence": bounded_evidence,
    }
    if attempt >= BLOCKER_REPAIR_CYCLE_LIMIT:
        blocker["repairable"] = False
        blocker["next_action"] = "human: repair cycle limit reached; inspect the remaining failure"
    try:
        _write_json(root / BLOCKER_PATH, blocker)
    except OSError as exc:
        raise CoordinatorError(
            f"cannot write {BLOCKER_PATH.as_posix()}: {exc}",
            action="check",
            feature=state.feature,
            task=state.current_task,
        ) from exc
    return blocker


def _clear_blocker(root: Path) -> None:
    try:
        (root / BLOCKER_PATH).unlink(missing_ok=True)
    except OSError as exc:
        raise CoordinatorError(
            f"cannot clear {BLOCKER_PATH.as_posix()}: {exc}",
            action="check",
        ) from exc


def _write_handoff(root: Path, state: LoopState, role: str, heading: str, body: str) -> None:
    feature = state.feature
    task = state.current_task
    text = "\n".join(
        [
            f"feature: {feature}",
            f"task: {task}",
            f"task_text: {body}",
            f"heading: {heading}",
            f"role: {role}",
            f"repo_root: {root.as_posix()}",
            f"spec: docs/specs/{feature}/spec.md",
            f"plan: docs/specs/{feature}/plan.md",
            f"tasks: docs/specs/{feature}/tasks.md",
            f"round_trips: {state.round_trips}",
            "",
        ]
    )
    blocker = _load_blocker(root, feature=feature, task=task)
    if role in {"coder", "coordinator"} and blocker:
        text = text.rstrip() + "\n" + "\n".join(
            [
                "blocker_class: " + str(blocker.get("class") or "unknown"),
                "blocker_confidence: " + str(blocker.get("confidence", 0.0)),
                "blocker_attempt: "
                + f"{blocker.get('attempt', 0)}/{blocker.get('max_attempts', BLOCKER_REPAIR_CYCLE_LIMIT)}",
                "blocker_pause_seconds: " + str(blocker.get("pause_seconds", BLOCKER_PAUSE_SECONDS)),
                "blocker_next_action: " + str(blocker.get("next_action") or ""),
                "blocker_evidence: " + str(blocker.get("evidence") or ""),
                "",
            ]
        )
    try:
        (_loop_dir(root) / "handoff.md").write_text(text, encoding="utf-8")
    except OSError as exc:
        raise CoordinatorError(
            f"cannot write handoff.md: {exc}",
            action="handoff",
            feature=feature,
        ) from exc


# Desktop CodeSpec block. The pack fixes the order. The block shows these steps.
CODESPEC_SEQUENCE = {
    PACK_1: (
        ("implement", "Coordinator implements"),
        ("check", "Check runs tests"),
        ("commit", "Commit"),
    ),
    PACK_4: (
        ("coder", "Coder"),
        ("check", "Check"),
        ("commit", "Coordinator commits"),
    ),
}


def codespec_sequence(pack: str) -> tuple[tuple[str, str], ...]:
    """Step id and label for this pack, in run order."""
    if pack == PACK_1:
        return CODESPEC_SEQUENCE[PACK_1]
    return CODESPEC_SEQUENCE[PACK_4]


def codespec_active_pack(root: Path | None, pack_hint: str) -> str:
    """Installed pack when the loop is on disk, otherwise the pack chosen on the block."""
    hint = pack_hint if pack_hint in VALID_PACKS else PACK_4
    if root is None:
        return hint
    installed = read_installed_pack(root)
    return installed if installed in VALID_PACKS else hint


def _codespec_snapshot(
    root: Path | None,
    pack_hint: str,
) -> tuple[str, str, str, int, list[dict[str, str]]]:
    pack = codespec_active_pack(root, pack_hint)
    if root is None:
        return pack, "idle", "", 0, []
    try:
        state = _load_state(root)
    except CoordinatorError:
        return pack, "idle", "", 0, []
    if state.pack in VALID_PACKS:
        pack = state.pack
    try:
        text = _read_result_text(root, "status")
    except CoordinatorError:
        text = ""
    return pack, state.status or "idle", state.current_task, int(state.round_trips or 0), parse_result_entries(text)


def _codespec_cursor(
    pack: str,
    *,
    status: str,
    task: str,
    round_trips: int,
    entries: list[dict[str, str]],
) -> tuple[str | None, str | None, set[str]]:
    """Return the current step, the stopped step, and steps already finished."""
    if status == "complete":
        return None, None, {step_id for step_id, _label in codespec_sequence(pack)}
    if pack == PACK_1:
        return _codespec_cursor_one_pack(status, task, round_trips, entries)
    return _codespec_cursor_four_pack(status, task, entries)


def _codespec_cursor_one_pack(
    status: str,
    task: str,
    round_trips: int,
    entries: list[dict[str, str]],
) -> tuple[str | None, str | None, set[str]]:
    checker_entry = _last_entry(entries, task, "checker")
    checker = checker_entry.get("outcome") if checker_entry else None
    checker_q = str(checker_entry.get("question") or "").strip() if checker_entry else ""
    started = status in {"running", "blocked"} or round_trips > 0 or checker is not None
    if not started:
        return None, None, set()
    done: set[str] = set()
    current: str | None = "implement"
    stopped: str | None = None
    if checker == "pass":
        done.update({"implement", "check"})
        current = "commit"
        stopped = None
    elif checker == "fail":
        done.add("implement")
        stopped = "check"
        current = None if checker_q else "implement"
    if status == "blocked" and current == "commit":
        stopped = "commit"
        current = None
    return current, stopped, done


def _codespec_cursor_four_pack(
    status: str,
    task: str,
    entries: list[dict[str, str]],
) -> tuple[str | None, str | None, set[str]]:
    coder_entry = _last_entry(entries, task, "coder")
    checker_entry = _last_entry(entries, task, "checker")
    coder = coder_entry.get("outcome") if coder_entry else None
    checker = checker_entry.get("outcome") if checker_entry else None
    checker_q = str(checker_entry.get("question") or "").strip() if checker_entry else ""
    started = status in {"running", "blocked"} or coder is not None or checker is not None
    if not started:
        return None, None, set()
    back_checker = _force_coder_after_fail(entries, task, "checker")
    coder_pass = coder == "pass" and not back_checker
    checker_pass = _checker_pass_after_coder(entries, task) and not back_checker
    done: set[str] = set()
    current: str | None = "coder"
    stopped: str | None = None
    if checker_pass:
        done.update({"coder", "check"})
        current = "commit"
    elif coder_pass:
        done.add("coder")
        current = "check"
        if checker == "fail" and checker_q:
            stopped = "check"
            current = None
    elif back_checker:
        stopped = "check"
        current = "coder"
    elif coder == "fail":
        stopped = "coder"
        current = None
    if status == "blocked" and current == "commit":
        stopped = "commit"
        current = None
    return current, stopped, done


def codespec_step_states(
    pack: str,
    *,
    status: str = "idle",
    task: str = "",
    round_trips: int = 0,
    entries: list[dict[str, str]] | None = None,
    failed_step: str | None = None,
) -> list[dict[str, str]]:
    """One row per step: id, label, and state (waiting, now, done, or stopped)."""
    sequence = codespec_sequence(pack)
    current, stopped, done = _codespec_cursor(
        pack,
        status=status,
        task=task,
        round_trips=round_trips,
        entries=list(entries or []),
    )
    rows: list[dict[str, str]] = []
    for step_id, label in sequence:
        if step_id in done:
            state = "done"
        elif step_id == stopped:
            state = "stopped"
        elif step_id == current:
            state = "now"
        else:
            state = "waiting"
        rows.append({"id": step_id, "label": label, "state": state})
    if failed_step:
        for row in rows:
            if row["id"] == failed_step and row["state"] != "done":
                row["state"] = "stopped"
    return rows


def format_codespec_steps(pack: str, steps: list[dict[str, str]]) -> str:
    title = "One-pack steps" if pack == PACK_1 else "Four-pack steps"
    lines = [title]
    for index, step in enumerate(steps, start=1):
        lines.append(f"{index}. {step['label']} — {step['state']}")
    return "\n".join(lines)


def codespec_progress_text(
    root: Path | None,
    pack_hint: str,
    *,
    failed_step: str | None = None,
) -> str:
    """Plain step list for the CodeSpec block."""
    pack, status, task, round_trips, entries = _codespec_snapshot(root, pack_hint)
    steps = codespec_step_states(
        pack,
        status=status,
        task=task,
        round_trips=round_trips,
        entries=entries,
        failed_step=failed_step,
    )
    return format_codespec_steps(pack, steps)


def codespec_gate_step(pack: str, action: str, role: str = "") -> str | None:
    """Step a Handoff, Check, Accept, Start, or Commit command belongs to."""
    action_name = (action or "").strip().lower()
    role_name = (role or "").strip().lower()
    if action_name == "check":
        return "check"
    if action_name == "commit":
        return "commit"
    if action_name == "start":
        return codespec_sequence(pack)[0][0]
    if action_name not in {"handoff", "accept"}:
        return None
    if pack == PACK_1:
        if role_name == "reviewer":
            return "review"
        if role_name == "checker":
            return "check"
        return "implement"
    if role_name == "reviewer":
        return "reviewer"
    if role_name == "checker":
        return "check"
    if role_name == "coordinator":
        return "commit"
    return "coder"


def codespec_role_for(root: Path | None, pack_hint: str, action: str) -> str:
    """Role Handoff or Accept uses when the block has no role picker."""
    pack, status, task, round_trips, entries = _codespec_snapshot(root, pack_hint)
    action_name = (action or "").strip().lower()
    if action_name == "accept":
        last: dict[str, str] | None = None
        for entry in entries:
            if _entry_task_matches(entry, task):
                last = entry
        if last and str(last.get("role") or "").strip():
            return str(last["role"]).strip().lower()
        return "checker" if pack == PACK_1 else "coder"
    current, stopped, _done = _codespec_cursor(
        pack,
        status=status,
        task=task,
        round_trips=round_trips,
        entries=entries,
    )
    if pack == PACK_1:
        return "coordinator"
    if current == "coder":
        return "coder"
    if current == "reviewer" or stopped == "reviewer":
        return "reviewer"
    # A checker fail with a question waits on that step. Handoff re-asks the
    # checker. A fail without a question already set current back to coder.
    if stopped == "check":
        return "checker"
    return "coder"


def _plan_file_targets(root: Path, feature: str) -> list[str]:
    """Path column of `## File targets` in the feature plan. Missing table is empty."""
    if not feature:
        return []
    path = root / "docs" / "specs" / feature / "plan.md"
    if not path.is_file():
        return []
    try:
        lines = _read_text(path).splitlines()
    except (OSError, UnicodeError):
        return []
    in_section = False
    found: list[str] = []
    for line in lines:
        if line.startswith("## "):
            if in_section:
                break
            heading = line[3:].strip()
            in_section = heading == "File targets" or heading.startswith("File targets ")
            continue
        if not in_section or not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not cells:
            continue
        raw = cells[0].strip()
        if not raw:
            continue
        targets = re.findall(r"`([^`]+)`", raw)
        if not targets:
            targets = [raw.strip("`").strip()]
        for target in targets:
            normalized = target.replace("\\", "/").strip()
            if not normalized or normalized.casefold() == "file" or set(normalized) <= set("-: "):
                continue
            found.append(normalized)
    return found


def _target_compare_key(path: str) -> str:
    key = path.strip().replace("\\", "/")
    while key.startswith("./"):
        key = key[2:]
    if sys.platform == "win32":
        key = key.casefold()
    return key


def _target_ignored(key: str) -> bool:
    return key == ".hive" or key.startswith(".hive/")


def _targets_overlap(left: str, right: str) -> bool:
    a = _target_compare_key(left)
    b = _target_compare_key(right)
    if not a or not b or _target_ignored(a) or _target_ignored(b):
        return False
    if a == b:
        return True
    if a.endswith("/") and (b.startswith(a) or b + "/" == a):
        return True
    if b.endswith("/") and (a.startswith(b) or a + "/" == b):
        return True
    return False


def file_target_overlap(root: Path, incoming: str, current: str) -> list[str]:
    """Shared plan file targets. Directory rows cover that directory and everything under it."""
    shared: list[str] = []
    seen: set[str] = set()
    for item in _plan_file_targets(root, incoming):
        for other in _plan_file_targets(root, current):
            if not _targets_overlap(item, other):
                continue
            witness = item
            if item.endswith("/") and not other.endswith("/"):
                witness = other
            elif item.endswith("/") and other.endswith("/") and len(_target_compare_key(other)) > len(
                _target_compare_key(item)
            ):
                witness = other
            key = _target_compare_key(witness).rstrip("/")
            if key not in seen:
                seen.add(key)
                shared.append(witness.strip().strip("`"))
    return shared


def coordinator_start(
    root: Path,
    feature: str,
    *,
    allow_dirty: bool = False,
    force_feature: bool = False,
    allow_overlap: bool = False,
) -> CoordinatorReport:
    root = root.resolve()
    feature = _validate_feature_id(feature, "start")
    report_ready = assess_implementation_readiness(root, feature)
    state = _load_state(root)

    recovered = ""
    if state.status == "blocked" and not force_feature:
        # A block raised after a commit can be re-tested. Any other block is the human's decision.
        still = _retest_block(root, state) if state.feature == feature else None
        if still is None:
            raise CoordinatorError(
                "loop is blocked — pass --force-feature after the human agrees. Why: "
                + _saved_block_reason(state.to_dict()),
                action="start",
                feature=feature,
            )
        if still:
            state.blocked_reason = still
            _save_state(root, state)
            raise CoordinatorError(
                "loop is blocked. I re-ran what failed and it still fails: " + still,
                action="start",
                feature=feature,
            )
        recovered = "Was blocked; re-ran what failed, it passes now, so the loop continued."
        state.status = "idle"
        report_ready = assess_implementation_readiness(root, feature)

    if state.feature and state.feature != feature and not allow_overlap:
        shared = file_target_overlap(root, feature, state.feature)
        if shared:
            raise CoordinatorError(
                "declared file overlap blocks start: " + ", ".join(shared),
                action="start",
                feature=feature,
                overlap=shared,
            )

    if state.status == "running" and state.feature and state.feature != feature and not force_feature:
        raise CoordinatorError(
            f"loop is running for '{state.feature}' — pass --force-feature to switch",
            action="start",
            feature=feature,
        )

    if report_ready.blocked_reason == "complete" and report_ready.ready:
        state.status = "complete"
        state.feature = feature
        state.current_task = ""
        state.round_trips = 0
        completed = _append_retrospective(root, feature)
        next_role = ""
        if _retrospective_due(completed, state.last_retrospective_n):
            _ensure_proposal_stub(root)
            state.last_retrospective_n = completed
            next_role = "retrospective"
        _save_state(root, state)
        return CoordinatorReport(
            ok=True,
            action="start",
            feature=feature,
            round_trips=0,
            blocked_reason="complete",
            next_role=next_role,
            pr_url=state.pr_url,
            detail=recovered,
        )

    if not report_ready.ready:
        raise CoordinatorError(
            report_ready.blocked_reason or "not ready",
            action="start",
            feature=feature,
        )

    scope = _feature_scope(root, feature)
    related, unrelated, confidence, confidence_tier, confidence_reasons, auto_start = _assess_dirty_scope(
        root, feature
    )
    dirty = related + [path for path in unrelated if path not in related]
    if not auto_start and not allow_dirty and read_dirty_override(root) == "allow":
        # Persistent preference (settings.json) stands in for the per-run flag.
        allow_dirty = True
    if not auto_start and not allow_dirty:
        raise CoordinatorError(
            "low-confidence dirty paths block start",
            action="start",
            feature=feature,
            dirty=unrelated,
            feature_scope=scope,
            related_dirty=related,
            unrelated_dirty=unrelated,
            dirty_confidence=confidence,
            dirty_confidence_tier=confidence_tier,
            dirty_confidence_reasons=confidence_reasons,
            dirty_auto_start=auto_start,
        )

    tasks_text = _read_feature_tasks(root, feature, "start")
    task_id, _heading, body = _first_open_task(tasks_text)
    current = task_id or body
    previous_task = state.current_task
    previous_feature = state.feature
    # A second start of the task in progress: what was dirty before its first start is still the
    # baseline. Reading it again would count the task's own work as pre-existing and never commit it.
    resumed = (
        previous_feature == feature
        and previous_task == current
        and state.status in {"running", "blocked", "idle"}
    )
    baseline = [path for path in dirty if not resumed or path in state.baseline_dirty]
    kept = [path for path in _unrelated_dirty(dirty) if path not in baseline]
    if kept:
        note = "Resumed this task; these changed since it started and go in its commit: " + ", ".join(kept[:8])
        recovered = f"{recovered} {note}{' …' if len(kept) > 8 else ''}".strip()
    state.feature = feature
    state.branch = _current_branch(root)
    state.status = "running"
    state.current_task = current
    state.slice_signoff = "continue"
    # Product paths are pre-existing work and are excluded from this loop's
    # commit; the active feature's plan/tasks remain intentional commit inputs
    # because the coordinator checks them off and carries the spec handoff.
    state.baseline_dirty = baseline
    if previous_task != current or previous_feature != feature:
        state.round_trips = 0
        _reset_result(root, current)
        _clear_blocker(root)
    _save_state(root, state)
    return CoordinatorReport(
        ok=True,
        action="start",
        feature=feature,
        task=current,
        round_trips=state.round_trips,
        dirty=unrelated if allow_dirty else [],
        feature_scope=scope,
        related_dirty=related,
        unrelated_dirty=unrelated,
        dirty_confidence=confidence,
        dirty_confidence_tier=confidence_tier,
        dirty_confidence_reasons=confidence_reasons,
        dirty_auto_start=auto_start,
        next_role="coordinator" if state.pack == PACK_1 else "coder",
        detail=recovered,
    )


def coordinator_handoff(
    root: Path,
    role: str,
    *,
    continue_after_cap: bool = False,
) -> CoordinatorReport:
    root = root.resolve()
    state = _load_state(root)
    role = (role or "").strip().lower()
    if state.status != "running" or not state.feature:
        raise CoordinatorError(_not_running(state), action="handoff", role=role)
    if role not in {"coder", "checker", "reviewer", "coordinator"}:
        # A typo would write a handoff nobody can answer and use up one of the round trips.
        raise CoordinatorError(
            "role must be coder, checker, reviewer, or coordinator", action="handoff", role=role
        )
    _require_loop_branch(root, state, "handoff")
    pack = state.pack if state.pack in VALID_PACKS else PACK_4
    if state.round_trips >= ROUND_TRIP_CAP and not continue_after_cap:
        raise CoordinatorError(
            f"round_trips is {state.round_trips} — pass --continue-after-cap after the human agrees",
            action="handoff",
            feature=state.feature,
            task=state.current_task,
            role=role,
            round_trips=state.round_trips,
        )

    entries = parse_result_entries(_read_result_text(root, "handoff"))
    task = state.current_task
    blocker = _load_blocker(root, feature=state.feature, task=task)
    repair_role = "coordinator" if pack == PACK_1 else "coder"
    if role == repair_role and blocker:
        try:
            exhausted = int(blocker.get("attempt", 0)) >= int(
                blocker.get("max_attempts", BLOCKER_REPAIR_CYCLE_LIMIT)
            )
        except (TypeError, ValueError, OverflowError):
            exhausted = True
        if not blocker.get("repairable") or exhausted:
            raise CoordinatorError(
                "checker blocker requires human review before another repair pass",
                action="handoff",
                feature=state.feature,
                task=task,
                role=role,
                blocker=blocker,
            )
        try:
            pause_seconds = int(blocker.get("pause_seconds", BLOCKER_PAUSE_SECONDS))
        except (TypeError, ValueError, OverflowError):
            pause_seconds = BLOCKER_PAUSE_SECONDS
        if pause_seconds < 0 or pause_seconds > MAX_BLOCKER_PAUSE_SECONDS:
            pause_seconds = BLOCKER_PAUSE_SECONDS
        if pause_seconds > 0:
            time.sleep(pause_seconds)
    if pack == PACK_4:
        if _force_coder_after_fail(entries, task, "checker") and role != "coder":
            raise CoordinatorError(
                "checker fail returns to coder",
                action="handoff",
                feature=state.feature,
                task=task,
                role=role,
            )
        if role == "checker" and _last_outcome(entries, task, "coder") != "pass":
            raise CoordinatorError(
                "checker handoff requires last coder outcome pass",
                action="handoff",
                feature=state.feature,
                task=task,
                role=role,
            )
        if role == "reviewer" and not _checker_pass_after_coder(entries, task):
            raise CoordinatorError(
                "reviewer handoff requires checker pass after the last coder",
                action="handoff",
                feature=state.feature,
                task=task,
                role=role,
            )

    tasks_text = _read_feature_tasks(root, state.feature, "handoff")
    task_id, heading, body = _open_task_for_current(tasks_text, state.current_task, action="handoff")
    if not state.current_task:
        state.current_task = task_id or body
        task = state.current_task
        _reset_result(root, state.current_task)
        entries = []
    has_current = any(
        _task_token_matches(str(entry.get("task", "")), task, task) for entry in entries
    )
    if not has_current and role in {"coder", "coordinator"}:
        _reset_result(root, state.current_task)
    state.round_trips += 1
    _write_handoff(root, state, role, heading, body)
    _save_state(root, state)
    return CoordinatorReport(
        ok=True,
        action="handoff",
        feature=state.feature,
        task=state.current_task,
        role=role,
        round_trips=state.round_trips,
        next_role=role,
    )


def coordinator_check(root: Path) -> CoordinatorReport:
    root = root.resolve()
    state = _load_state(root)
    if state.status != "running" or not state.feature:
        raise CoordinatorError(_not_running(state), action="check")
    _require_loop_branch(root, state, "check")
    pack = state.pack if state.pack in VALID_PACKS else PACK_4
    entries = parse_result_entries(_read_result_text(root, "check"))
    task = state.current_task
    if pack == PACK_4:
        if _force_coder_after_fail(entries, task, "checker"):
            raise CoordinatorError(
                "checker fail returns to coder",
                action="check",
                feature=state.feature,
                task=task,
                role="checker",
            )
        if _last_outcome(entries, task, "coder") != "pass":
            raise CoordinatorError(
                "check requires last coder outcome pass",
                action="check",
                feature=state.feature,
                task=task,
                role="checker",
            )

    steps: list[str] = []
    outcome = "pass"
    blocker: dict[str, Any] = {}
    detail = ""
    _mark_check_started(root)
    try:
        for key in ("build", "test:quick"):
            proc = _run_named_command(root, key)
            steps.append(_evidence_line(key, proc))
            if proc.returncode != 0:
                outcome = "fail"
                detail = f"{key} failed (exit {proc.returncode}). {_failure_summary(proc, 300)}".strip()
                raw_evidence = "\n".join((proc.stdout or "", proc.stderr or ""))
                diagnosis = diagnose_checker_blocker(raw_evidence)
                blocker = _save_blocker(root, state, diagnosis, raw_evidence)
                steps.append(
                    "blocker="
                    + f"{blocker['class']} confidence={blocker['confidence']} "
                    + f"repairable={str(blocker['repairable']).lower()} "
                    + f"attempt={blocker['attempt']}/{blocker['max_attempts']}"
                )
                break
        if outcome == "pass":
            wiring = _checker_wiring_audit_step(root, state.feature)
            if wiring is not None:
                line, ok = wiring
                steps.append(line)
                if not ok:
                    outcome = "fail"
                    detail = line
                    diagnosis = diagnose_checker_blocker(line)
                    blocker = _save_blocker(root, state, diagnosis, line)
        if outcome == "pass":
            _clear_blocker(root)
            write_codespec_continue(root, active=False, reason="checker-pass")
        else:
            write_codespec_continue(root, active=True, reason="checker-fail")
    finally:
        _mark_check_finished(root)

    _append_result_entry(root, task, "checker", outcome, "; ".join(steps), action="check")
    failed = outcome == "fail"
    return CoordinatorReport(
        ok=not failed,
        action="check",
        feature=state.feature,
        task=task,
        role="checker",
        round_trips=state.round_trips,
        blocked_reason="fail" if failed else "",
        detail=detail,
        next_role=(
            ("coordinator" if pack == PACK_1 else "coder")
            if failed
            else "coordinator"
        ),
        blocker=blocker,
    )


def coordinator_accept(root: Path, role: str) -> CoordinatorReport:
    root = root.resolve()
    state = _load_state(root)
    role = (role or "").strip().lower()
    if state.status != "running" or not state.feature:
        raise CoordinatorError(_not_running(state), action="accept", role=role)
    text = _read_result_text(root, "accept")
    if not text.strip():
        raise CoordinatorError("result.md is missing", action="accept", feature=state.feature, role=role)
    entries = parse_result_entries(text)
    entry = _last_entry(entries, state.current_task, role)
    outcome = entry.get("outcome", "") if entry else None
    if outcome not in {"pass", "fail", "needs-sign-off"}:
        raise CoordinatorError(
            f"missing result for task '{state.current_task}' role '{role}'",
            action="accept",
            feature=state.feature,
            task=state.current_task,
            role=role,
            round_trips=state.round_trips,
        )
    if outcome == "needs-sign-off":
        state.slice_signoff = "needs-sign-off"
        _save_state(root, state)
    elif state.slice_signoff == "needs-sign-off" and outcome == "pass" and role == "reviewer":
        state.slice_signoff = "continue"
        _save_state(root, state)
    blocked = ""
    if outcome == "fail":
        blocked = "fail"
    elif outcome == "needs-sign-off":
        blocked = "needs-sign-off"
    return CoordinatorReport(
        ok=True,
        action="accept",
        feature=state.feature,
        task=state.current_task,
        role=role,
        round_trips=state.round_trips,
        blocked_reason=blocked,
        next_role=_next_role_after_accept(role, outcome, str(entry.get("question", "") if entry else "")),
    )


def _push_enabled(commands: dict[str, Any] | None) -> bool:
    if not commands:
        return False
    value = commands.get("push")
    if value is True or value == 1:
        return True
    if isinstance(value, str) and value.strip().lower() in {"true", "1", "yes"}:
        return True
    return False


def _split_command(raw: str) -> list[str]:
    """argv for a commands.json line, quoted the way this system's own shell reads it.

    `shlex.split(posix=False)` keeps the quotes, so `py -c "raise SystemExit(1)"` handed Python a
    string literal: it did nothing and exited 0, and a failing check passed.
    """
    if sys.platform != "win32":
        return shlex.split(raw)
    shlex.split(raw, posix=False)  # refuses an unclosed quote without treating \ as an escape
    import ctypes
    from ctypes import wintypes

    parse = ctypes.windll.shell32.CommandLineToArgvW
    parse.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    parse.restype = ctypes.POINTER(wintypes.LPWSTR)
    count = ctypes.c_int()
    argv = parse(raw, ctypes.byref(count))
    if not argv:
        raise ValueError(f"cannot read command: {raw}")
    try:
        return [argv[i] for i in range(count.value)]
    finally:
        ctypes.windll.kernel32.LocalFree(argv)


def _run_to_end(args: list[str], cwd: Path, limit: float) -> subprocess.CompletedProcess[str]:
    """`subprocess.run` with a time limit that holds.

    Its own timeout kills only the first process, then waits as long as anything that process
    started (npm's node, a dev server) keeps the output open. Here the whole tree ends.
    """
    proc = subprocess.Popen(
        args,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        start_new_session=sys.platform != "win32",
    )
    job = child_job.contain(proc)

    def end_tree() -> None:
        if job is not None:
            job.end()
        elif sys.platform != "win32":
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
        if proc.poll() is None:
            proc.kill()

    try:
        try:
            out, err = proc.communicate(timeout=limit)
        except subprocess.TimeoutExpired:
            end_tree()
            out, err = proc.communicate(timeout=10)
            raise subprocess.TimeoutExpired(args, limit, output=out, stderr=err) from None
        return subprocess.CompletedProcess(args, proc.returncode, out, err)
    finally:
        end_tree()


def _run_named_command(
    root: Path,
    key: str,
    *,
    timeout_seconds: int | None = None,
) -> subprocess.CompletedProcess[str]:
    try:
        commands = _read_existing_json_object(_loop_dir(root) / "commands.json", "commands.json") or {}
    except ValueError as exc:
        return subprocess.CompletedProcess(
            [key],
            127,
            stdout="",
            stderr=str(exc),
        )
    raw = str(commands.get(key, "")).strip()
    if not raw:
        return subprocess.CompletedProcess(
            [key],
            127,
            stdout="",
            stderr=f"commands.json missing {key}",
        )
    try:
        args = _split_command(raw)
    except ValueError as exc:
        return subprocess.CompletedProcess([raw], 127, stdout="", stderr=str(exc))
    # Find the program as a terminal would: on Windows `npm` is npm.cmd, which a bare
    # process launch does not find. A path relative to the project is left as written.
    if args and not any(sep in args[0] for sep in ("/", "\\")):
        args = [shutil.which(args[0]) or args[0], *args[1:]]
    try:
        return _run_to_end(args, root, timeout_seconds or COMMAND_TIMEOUT_S)
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess(
            args,
            124,
            stdout=str(exc.stdout or ""),
            stderr=f"error: {key} timed out after {timeout_seconds or COMMAND_TIMEOUT_S} seconds",
        )
    except OSError as exc:
        name = args[0] if args else raw
        detail = str(exc).strip() or "not found"
        return subprocess.CompletedProcess(
            args or [raw],
            127,
            stdout="",
            stderr=f"{name} not found: {detail}",
        )


def _failure_summary(result: subprocess.CompletedProcess[str], limit: int = 600) -> str:
    """The lines of a failed command that name the failure, short enough to show in a panel."""
    lines = [line.strip() for line in f"{result.stdout or ''}\n{result.stderr or ''}".splitlines() if line.strip()]
    named = [line for line in lines if line.startswith(("FAIL", "ERROR", "error:", "fatal:", "! "))]
    text = " | ".join(named[:6] or lines[-4:])
    return text[:limit]


def _refresh_generated_files(root: Path, feature: str) -> None:
    """Redo the generated parts that `ci-check` (the usual test:full) insists on.

    A source file missing from the change-impact maps, or a spec file without its navigation
    block, has one mechanical fix and nothing for the human to decide. AGENTS.md is not touched.
    """
    from hive_planner.config import RepoPaths
    from hive_planner.map_sync import sync_impact_maps
    from hive_planner.rosetta_nav import DEPLOY_HANDOFF_NAV_LAYERS, ensure_handoff_rosetta_navigation
    from hive_planner.spec_drift import handoff_artifacts_present

    paths = RepoPaths(root=root)
    try:
        if (root / "docs" / "change-impact" / "project-map.md").is_file():
            sync_impact_maps(paths)
        if handoff_artifacts_present(paths, feature):
            ensure_handoff_rosetta_navigation(paths, feature, promoted_layers=set(DEPLOY_HANDOFF_NAV_LAYERS))
    except (OSError, UnicodeError, ValueError):
        pass  # test:full still runs and names whatever is left


def _done_task_heading(tasks_text: str, current: str) -> str | None:
    """The section of `current` if its box is ticked (so it was committed), else None.

    Examples and commented-out boxes do not count, and any open box with the same id means the
    task is not done: a wrong "done" would clear a block that is the human's to decide.
    """
    wanted = _leading_task_id(current) or current.strip()
    if not wanted:
        return None
    heading = ""
    found = None
    for line in _without_wiring_audit_section(tasks_text).splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
            continue
        match = re.match(r"^[ \t]{0,3}- \[([ xX])\][ \t]+(.*)", line)
        if not match:
            continue
        body = match.group(2).strip()
        if (_leading_task_id(body) or body) != wanted:
            continue
        if match.group(1) == " ":
            return None
        found = heading
    return found


def _retest_block(root: Path, state: LoopState) -> str | None:
    """Try to clear a block that was raised after a commit (push or test:full failed).

    Returns "" when the cause is gone, the fresh reason when it is not, and None when this block
    is not that kind: the task was never committed, so someone stopped the loop on purpose.
    """
    try:
        tasks_text = _read_feature_tasks(root, state.feature, "start")
        heading = _done_task_heading(tasks_text, state.current_task)
        if heading is None:
            return None
        commands = _read_existing_json_object(_loop_dir(root) / "commands.json", "commands.json") or {}
    except (CoordinatorError, ValueError):
        return None
    if _current_branch(root) != state.branch:
        return f"switch back to branch '{state.branch}' so the block can be re-tested."
    if _push_enabled(commands) and _detect_push_default(root):
        pushed = _git(root, "push", "-u", "origin", state.branch)
        if pushed.returncode != 0:
            return ("git push still fails. " + _failure_summary(pushed)).strip()
        state.pr_url = _open_or_reuse_pull_request(root, state, state.feature) or state.pr_url
    if not _slice_has_open_after(tasks_text, heading):
        try:
            before = set(_dirty_paths(root))
            _refresh_generated_files(root, state.feature)
            regenerated = [p for p in _unrelated_dirty(_dirty_paths(root)) if p not in before]
        except CoordinatorError as exc:
            return str(exc)
        full = _run_named_command(root, "test:full")
        if full.returncode != 0:
            return ("The end-of-section check (test:full) fails. " + _failure_summary(full)).strip()
        _commit_regenerated(root, state.feature, regenerated)
    return ""


def _commit_regenerated(root: Path, feature: str, paths: list[str]) -> None:
    """Commit what the repair rewrote, and only that: files already edited stay uncommitted.

    Left uncommitted, the next start would count them as someone else's work and never commit them.
    """
    if not paths or _git(root, "add", "--", *paths).returncode != 0:
        return
    done = _git(
        root, "commit", "-m", f"implementation-loop {feature} refresh generated files", "--", *paths,
        extra_env=GIT_IDENTITY,
    )
    if done.returncode != 0:
        _git(root, "reset", "-q", "HEAD", "--", *paths)


def _renamed_from(root: Path) -> dict[str, str]:
    """New name -> old name for every staged rename. `_dirty_paths` lists only the new one."""
    records = iter(_git(root, "status", "--porcelain", "-z", "-uall").stdout.split("\0"))
    renames: dict[str, str] = {}
    for record in records:
        if len(record) < 4 or not ("R" in record[:2] or "C" in record[:2]):
            continue
        old = next(records, "")
        if "R" in record[:2] and old:
            renames[record[3:]] = old
    return renames


def _in_index(root: Path, rel: str) -> bool:
    return _git(root, "ls-files", "--error-unmatch", "--", f":(literal){rel}").returncode == 0


def _commit_only(root: Path, message: str, paths: list[str]) -> subprocess.CompletedProcess[str]:
    """Commit these paths and nothing else.

    A bare `git commit` also takes whatever was already staged: the human's own files from before
    start, or a key file someone ran `git add` on. Those stay staged and uncommitted.
    """
    if _git(root, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0:
        return subprocess.CompletedProcess(
            ["git", "commit"], 1, stdout="",
            stderr="a merge is in progress: finish it with `git commit` (or `git merge --abort`), then run commit again",
        )
    diff = _git(root, "diff", "--cached", "--name-only", "--no-renames", "-z")
    if diff.returncode != 0:
        return diff
    changed = set(diff.stdout.split("\0"))
    chosen = [path for path in paths if path in changed]  # git refuses a path with nothing staged
    if not chosen:
        return subprocess.CompletedProcess(["git", "commit"], 1, stdout="", stderr="nothing to commit")
    listing = _loop_dir(root) / "commit-paths"  # a file: hundreds of paths overflow a Windows command line
    listing.write_bytes("".join(f":(literal){path}\0" for path in chosen).encode("utf-8"))
    try:
        return _git(
            root, "commit", "-m", message,
            f"--pathspec-from-file={listing}", "--pathspec-file-nul",
            extra_env=GIT_IDENTITY,
        )
    finally:
        listing.unlink(missing_ok=True)


def _restore_tasks_after_git_failure(
    root: Path,
    tasks_path: Path,
    original: str,
    staged: list[str],
) -> None:
    tasks_path.write_text(original, encoding="utf-8", newline="")  # newlines as read: no CR added on Windows
    if staged:
        _git(root, "reset", "HEAD", "--", *[f":(literal){path}" for path in staged])


def coordinator_commit(root: Path) -> CoordinatorReport:
    root = root.resolve()
    state = _load_state(root)
    if state.status != "running" or not state.feature:
        raise CoordinatorError(_not_running(state), action="commit")
    _require_non_trunk(root, "commit")
    _require_loop_branch(root, state, "commit")
    feature = state.feature
    tasks_path = root / f"docs/specs/{feature}/tasks.md"
    tasks_text = _read_feature_tasks(root, feature, "commit")
    task_id, heading, body = _open_task_for_current(tasks_text, state.current_task, action="commit")
    current = state.current_task or task_id or body
    if _task_line_unresolved(tasks_text, task_id, body):
        raise CoordinatorError(
            "unresolved assumption blocks commit",
            action="commit",
            feature=feature,
            task=current,
        )

    entries = parse_result_entries(_read_result_text(root, "commit"))
    for role in COMMIT_ROLES:
        if _last_outcome(entries, current, role) != "pass":
            raise CoordinatorError(
                f"commit requires {role} outcome pass",
                action="commit",
                feature=feature,
                task=current,
            )
    if (state.pack if state.pack in VALID_PACKS else PACK_4) == PACK_4:
        if not _checker_pass_after_coder(entries, current):
            raise CoordinatorError(
                "commit requires checker pass after the last coder",
                action="commit",
                feature=feature,
                task=current,
            )

    # Validate commands.json before checking off the task or committing: a parse
    # failure after the git commit would report a false failure and leave the
    # state pointing at an already-checked task.
    try:
        commands = _read_existing_json_object(_loop_dir(root) / "commands.json", "commands.json") or {}
    except ValueError as exc:
        raise CoordinatorError(str(exc), action="commit", feature=feature, task=current) from exc

    checked = _check_off_task(tasks_text, task_id, body)
    # newline="" keeps the line endings as read (_read_text returns them as saved); text mode on
    # Windows would turn every saved \r\n into \r\r\n, one more \r on each commit.
    tasks_path.write_text(checked, encoding="utf-8", newline="")
    try:
        if not _slice_has_open_after(checked, heading):
            # test:full runs after this commit. Repair what is mechanical first, so it rides along.
            _refresh_generated_files(root, feature)
            checked = _read_feature_tasks(root, feature, "commit")
        to_add = _paths_for_commit(root, feature, state.baseline_dirty)
        if not to_add:
            raise CoordinatorError("nothing to commit", action="commit", feature=feature, task=current)
    except (CoordinatorError, OSError):
        _restore_tasks_after_git_failure(root, tasks_path, tasks_text, [])
        raise  # a ticked box with no commit would read as done
    staged: list[str] = []
    try:
        renames = _renamed_from(root)
        for rel in to_add:
            if not os.path.lexists(root / rel) and not _in_index(root, rel):
                continue  # `git rm` already staged it, and `git add` refuses a path that is gone
            add = _git(root, "add", "--", f":(literal){rel}")
            if add.returncode != 0:
                raise CoordinatorError(
                    add.stderr.strip() or f"git add failed for {rel}",
                    action="commit",
                    feature=feature,
                    task=current,
                )
            staged.append(rel)

        label = task_id or _task_slug(body)
        message = f"implementation-loop {feature} {label}"
        committed = _commit_only(root, message, to_add + [renames[p] for p in to_add if p in renames])
        if committed.returncode != 0:
            raise CoordinatorError(
                committed.stderr.strip() or committed.stdout.strip() or "git commit failed",
                action="commit",
                feature=feature,
                task=current,
            )
    except CoordinatorError:
        _restore_tasks_after_git_failure(root, tasks_path, tasks_text, staged)
        raise
    except OSError as exc:
        _restore_tasks_after_git_failure(root, tasks_path, tasks_text, staged)
        raise CoordinatorError(str(exc), action="commit", feature=feature, task=current) from exc
    sha = _git(root, "rev-parse", "HEAD").stdout.strip()

    still_dirty = _dirty_paths(root)
    leaked = [p for p in still_dirty if p.startswith(".hive/implementation-loop/")]
    # Runtime files may remain dirty; that is required. Product commit must not include them.

    state.round_trips = 0
    more = _has_open_task_text(checked)
    slice_open = _slice_has_open_after(checked, heading)

    if _push_enabled(commands) and _detect_push_default(root):
        pushed = _git(root, "push", "-u", "origin", state.branch or "HEAD")
        if pushed.returncode != 0:
            state.status = "blocked"
            state.blocked_reason = (
                "The task was committed, but git push failed. " + _failure_summary(pushed)
            ).strip()
            _save_state(root, state)
            return CoordinatorReport(
                ok=False,
                action="commit",
                feature=feature,
                task=current,
                round_trips=0,
                blocked_reason=state.blocked_reason,
                commit=sha,
                pr_url=state.pr_url,
            )
        url = _open_or_reuse_pull_request(root, state, feature)
        if url:
            state.pr_url = url

    if not slice_open:
        full = _run_named_command(root, "test:full")
        if full.returncode != 0:
            state.status = "blocked"
            state.blocked_reason = (
                "The task was committed, but the end-of-section check (test:full) failed. "
                + _failure_summary(full)
            ).strip()
            _save_state(root, state)
            return CoordinatorReport(
                ok=False,
                action="commit",
                feature=feature,
                task=current,
                round_trips=0,
                blocked_reason=state.blocked_reason,
                commit=sha,
                pr_url=state.pr_url,
            )

    blocked_reason = ""
    completed = 0
    next_role = ""
    if not more:
        state.status = "complete"
        state.current_task = ""
        completed = _append_retrospective(root, feature)
        blocked_reason = "complete"
        write_codespec_continue(root, active=False, reason="complete", pause_seconds=0)
        if _retrospective_due(completed, state.last_retrospective_n):
            _ensure_proposal_stub(root)
            state.last_retrospective_n = completed
            next_role = "retrospective"
    else:
        next_id, _, next_body = _first_open_task(checked)
        state.status = "running"
        state.current_task = next_id or next_body
        _reset_result(root, state.current_task)
        next_role = "coordinator" if state.pack == PACK_1 else "coder"
        write_codespec_continue(root, active=True, reason="next-task", pause_seconds=0)

    _save_state(root, state)
    return CoordinatorReport(
        ok=True,
        action="commit",
        feature=feature,
        task=current,
        round_trips=0,
        blocked_reason=blocked_reason,
        commit=sha,
        dirty=leaked,
        next_role=next_role,
        pr_url=state.pr_url,
    )
