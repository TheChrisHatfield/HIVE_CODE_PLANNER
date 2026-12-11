"""Give other coding agents the project's rules and commands, in the places each one reads.

Hive writes them for Cursor (`.cursor/rules`, `.cursor/commands`). This copies them elsewhere. Sources for the
paths and headers, checked 2026-12-11: docs/specs/controls-execute/ide-support.md ("Rules, commands and MCP").

A copy carries a marker line. Only a file with that line is ever replaced or removed.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

from hive_planner.launcher.ide_projects import editor_for
from hive_planner.text_files import read_text

AGENT_NAMES = {
    "cursor": "Cursor",
    "vscode": "VS Code",
    "visualstudio": "Visual Studio",
    "claude": "Claude Code",
    "windsurf": "Windsurf / Devin",
    "junie": "JetBrains Junie",
    "zed": "Zed",
}
STATE_REL = Path(".hive") / "ide-targets.json"
RULES_SOURCE = Path(".cursor") / "rules"
COMMANDS_SOURCE = Path(".cursor") / "commands"
_MARKER = "<!-- Written by Hive Planner from "
_MARKER_LINE = re.compile(re.escape(_MARKER) + r"(.+?)\. Edit that file; this copy is replaced\. -->")
_POINTER_NAME = "hive-agents"


def agent_for_ide(ide_key: str) -> str:
    """The agent that goes with an IDE. An IDE without one of its own gets Cursor's files."""
    if ide_key in AGENT_NAMES:
        return ide_key
    if ide_key == "vscode-insiders":
        return "vscode"
    editor = editor_for(ide_key)
    if editor and editor.family == "jetbrains":
        return "junie"
    return "cursor"


@dataclass(frozen=True)
class Rule:
    name: str
    description: str
    always: bool
    globs: tuple[str, ...]
    body: str


def _split_header(text: str) -> tuple[dict[str, str], str]:
    """The `key: value` lines between the two `---` lines, and what follows them."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, text.replace("\r\n", "\n")
    header: dict[str, str] = {}
    last = ""
    for index in range(1, len(lines)):
        line = lines[index]
        if line.strip() == "---":
            return header, "\n".join(lines[index + 1 :]).lstrip("\n")
        item = line.strip()
        if item.startswith("- ") and last:  # a list written one entry per line
            header[last] = ",".join(filter(None, [header[last], item[2:].strip()]))
        elif ":" in line:
            key, value = line.split(":", 1)
            last = key.strip()
            header[last] = value.strip()
    return {}, text.replace("\r\n", "\n")


def _unquote(value: str) -> str:
    """The text without the pair of quotes around it, if it has one."""
    value = value.strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _split_globs(value: str) -> tuple[str, ...]:
    """`a, b`, `"a, b"` or `["a", "b"]`. The comma in `*.{ts,tsx}` is part of one pattern."""
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    parts = [""]
    depth = 0
    for char in value:
        depth += {"{": 1, "}": -1}.get(char, 0)
        if char == "," and depth <= 0:
            parts.append("")
        else:
            parts[-1] += char
    return tuple(filter(None, (part.strip().strip("\"'").strip() for part in parts)))


def _read_rule(path: Path) -> Rule:
    header, body = _split_header(read_text(path))
    globs = _split_globs(header.get("globs", ""))
    return Rule(
        name=path.stem,
        description=_unquote(header.get("description", "")),
        always=header.get("alwaysApply", "").strip().lower() == "true",
        globs=globs,
        body=body.rstrip() + "\n",
    )


def _page(header: list[str], source: str, body: str) -> str:
    top = ["---", *header, "---"] if header else []
    return "\n".join([*top, f"{_MARKER}{source}. Edit that file; this copy is replaced. -->", "", body.rstrip(), ""])


def _quoted(text: str) -> str:
    quoted = json.dumps(text, ensure_ascii=False)  # a JSON string is also a YAML string
    # except for these, which YAML reads as line breaks or refuses
    return re.sub("[\x7f-\x9f\u2028\u2029\ufeff\ufffe\uffff]", lambda m: f"\\u{ord(m[0]):04x}", quoted)


def _rule_file(agent: str, rule: Rule) -> tuple[Path, str] | None:
    """Where this agent reads the rule, and the text. None: the agent cannot express when it applies."""
    source = f"{RULES_SOURCE.as_posix()}/{rule.name}.mdc"
    if agent in ("vscode", "visualstudio"):
        header = [f"description: {_quoted(rule.description)}"] if rule.description else []
        if rule.always:
            header.append('applyTo: "**"')
        elif rule.globs:
            header.append(f"applyTo: {_quoted(','.join(rule.globs))}")
        return Path(".github") / "instructions" / f"{rule.name}.instructions.md", _page(header, source, rule.body)
    if agent == "windsurf":
        if rule.always:
            header = ["trigger: always_on"]
        elif rule.globs:
            header = ["trigger: glob", f"globs: {_quoted(','.join(rule.globs))}"]
        else:
            header = ["trigger: model_decision", f"description: {_quoted(rule.description or rule.name)}"]
        return Path(".devin") / "rules" / f"{rule.name}.md", _page(header, source, rule.body)
    if agent == "claude":
        if rule.always:
            header = []
        elif rule.globs:
            header = ["paths:", *(f"  - {_quoted(glob)}" for glob in rule.globs)]
        else:
            return None
        return Path(".claude") / "rules" / f"{rule.name}.md", _page(header, source, rule.body)
    if agent == "junie" and rule.always:
        return Path(".junie") / "rules" / f"{rule.name}.md", _page([], source, rule.body)
    return None


def _command_file(agent: str, command: Path) -> tuple[Path, str] | None:
    """A short command that sends the agent to the Cursor command file, so there is one copy of the steps."""
    name = command.stem
    source = f"{COMMANDS_SOURCE.as_posix()}/{command.name}"
    description = f"description: {_quoted('Hive: ' + name.replace('-', ' '))}"
    body = f"Read `{source}` and follow it.\n"
    if agent in ("vscode", "visualstudio"):
        return Path(".github") / "prompts" / f"{name}.prompt.md", _page([description], source, body)
    if agent == "claude":
        return Path(".claude") / "commands" / f"{name}.md", _page([description], source, body)
    if agent == "junie":
        return Path(".junie") / "commands" / f"{name}.md", _page([description], source, body)
    if agent == "windsurf":
        header = [f"name: {name}", description]
        return Path(".devin") / "skills" / name / "SKILL.md", _page(header, source, body)
    return None


def _agents_pointer(agent: str, root: Path) -> tuple[Path, str] | None:
    """For an agent that may not read AGENTS.md by itself, a rule that tells it to."""
    body = "Read `AGENTS.md` at the repository root before you start work, and follow it.\n"
    if not (root / "AGENTS.md").is_file():
        return None
    if agent == "visualstudio":
        path = Path(".github") / "instructions" / f"{_POINTER_NAME}.instructions.md"
        return path, _page(['applyTo: "**"'], "AGENTS.md", body)
    # Claude Code reads AGENTS.md only when the project has no CLAUDE.md of its own
    if agent == "claude" and any((root / name).is_file() for name in ("CLAUDE.md", ".claude/CLAUDE.md")):
        return Path(".claude") / "rules" / f"{_POINTER_NAME}.md", _page([], "AGENTS.md", body)
    return None


_OUTPUT_PATTERNS = {
    "vscode": (".github/instructions/*.instructions.md", ".github/prompts/*.prompt.md"),
    "visualstudio": (".github/instructions/*.instructions.md", ".github/prompts/*.prompt.md"),
    "claude": (".claude/rules/*.md", ".claude/commands/*.md"),
    "junie": (".junie/rules/*.md", ".junie/commands/*.md"),
    "windsurf": (".devin/rules/*.md", ".devin/skills/*/SKILL.md"),
}


def _own_text(path: Path) -> str | None:
    """The file's text, or None when it cannot be read."""
    try:
        return read_text(path)
    except (OSError, UnicodeError):
        return None


def _inside(root: Path, path: Path) -> bool:
    """False when a link in the project would carry the write somewhere else."""
    try:
        path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def _write(path: Path, text: str) -> bool:
    """False when it cannot be written. Another run (the app and a connected agent at once) can hold the
    file for a moment, so it tries a few times."""
    for attempt in range(5):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            return True
        except OSError:
            time.sleep(0.02 * (attempt + 1))
    return (_own_text(path) or "").replace("\r\n", "\n") == text


def _delete(path: Path) -> bool:
    """False when the file is still there afterwards."""
    for attempt in range(5):
        try:
            path.unlink(missing_ok=True)
            return True
        except OSError:
            time.sleep(0.02 * (attempt + 1))
    return not path.exists()


def write_agent_files(root: Path, agent: str) -> dict:
    """Copy the project's rules and commands for one agent. Safe to run again."""
    name = AGENT_NAMES.get(agent)
    if name is None:
        return {"ok": False, "error": f"Unknown agent: {agent}"}
    if agent == "cursor":
        return {"ok": True, "written": [], "kept": [], "removed": [], "note": "Cursor reads the project's files as they are."}
    if agent == "zed":
        return {
            "ok": True,
            "written": [],
            "kept": [],
            "removed": [],
            "note": "Zed reads AGENTS.md by itself. It has no project commands.",
        }
    rules = sorted((root / RULES_SOURCE).glob("*.mdc"))
    commands = sorted((root / COMMANDS_SOURCE).glob("*.md"))
    if not rules and not commands:
        return {"ok": False, "error": "This project has no Hive rules yet. Run Deploy agent handoff on Home first."}

    wanted: dict[Path, str] = {}
    skipped: list[str] = []
    for path in rules:
        try:
            made = _rule_file(agent, _read_rule(path))
        except (OSError, UnicodeError):
            skipped.append(path.name)
            continue
        if made:
            wanted[made[0]] = made[1]
    for path in commands:
        try:
            made = _command_file(agent, path)
        except (OSError, UnicodeError):
            skipped.append(path.name)
            continue
        if made:
            wanted[made[0]] = made[1]
    pointer = _agents_pointer(agent, root)
    if pointer:
        wanted.setdefault(*pointer)

    written: list[str] = []
    kept: list[str] = []
    failed: list[str] = []  # read-only, locked or blocked; the other files are still done
    for relative, text in wanted.items():
        path = root / relative
        if not _inside(root, path):
            kept.append(relative.as_posix())
            continue
        if path.exists():
            current = _own_text(path)
            if current is None or _MARKER not in current:
                kept.append(relative.as_posix())  # the person's own file
                continue
            if current.replace("\r\n", "\n") == text:
                continue
        if _write(path, text):
            written.append(relative.as_posix())
        else:
            failed.append(relative.as_posix())

    removed: list[str] = []
    for pattern in _OUTPUT_PATTERNS[agent]:
        for path in root.glob(pattern):
            if path.relative_to(root) in wanted or not _inside(root, path):
                continue
            found = _MARKER_LINE.search(_own_text(path) or "")
            if not found:
                continue
            source = found.group(1)
            # A copy goes when its original is gone, or is a rule this agent can no longer express. The
            # AGENTS.md pointer stays: VS Code and Visual Studio share these folders and only one writes it.
            outdated = source.startswith(".cursor/") and Path(source).name not in skipped
            if outdated or not (root / source).is_file():
                if _delete(path):
                    removed.append(path.relative_to(root).as_posix())
                else:
                    failed.append(path.relative_to(root).as_posix())

    _record(root, agent)
    return {
        "ok": True,
        "written": written,
        "kept": kept,
        "removed": removed,
        "skipped": skipped,
        "failed": failed,
        "total": len(wanted),
    }


def recorded_agents(root: Path) -> list[str]:
    """The agents this project has copies for."""
    try:
        data = json.loads(read_text(root / STATE_REL))
        agents = data["agents"]
    except (OSError, UnicodeError, ValueError, KeyError, TypeError):
        return []
    if not isinstance(agents, list):
        return []
    return [agent for agent in agents if isinstance(agent, str) and agent in AGENT_NAMES]


def _record(root: Path, agent: str) -> None:
    agents = recorded_agents(root)
    if agent in agents:
        return
    path = root / STATE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"agents": [*agents, agent]}, indent=2) + "\n", encoding="utf-8", newline="\n")


def refresh_agent_files(root: Path) -> list[str]:
    """After Hive changes the rules or commands, bring the copies up to date. Returns what could not be."""
    failed: list[str] = []
    for agent in recorded_agents(root):
        failed.extend(write_agent_files(root, agent).get("failed", []))
    return list(dict.fromkeys(failed))
