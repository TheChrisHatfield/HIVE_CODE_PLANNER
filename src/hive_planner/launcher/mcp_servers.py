"""Read and write a project's MCP config, in the file each coding agent reads (Cursor's by default).

In memory the servers are always under ``mcpServers``; each agent's own key is used on disk.
"""

from __future__ import annotations

import json
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MCP_REL = Path(".cursor") / "mcp.json"
HIVE_PLANNER_MCP_NAME = "hive-planner"
_SERVER_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


@dataclass(frozen=True)
class McpTarget:
    path: Path  # inside the project
    key: str = "mcpServers"  # the object that holds the servers
    stdio_type: bool = False  # the entry must say "type": "stdio"
    flag_off: bool = False  # the agent honours "disabled"; the others only stop when the entry is removed


_VSCODE_MCP = McpTarget(Path(".vscode") / "mcp.json", key="servers", stdio_type=True)
# docs/specs/controls-execute/ide-support.md, "Rules, commands and MCP"
MCP_TARGETS = {
    "cursor": McpTarget(MCP_REL, flag_off=True),
    "vscode": _VSCODE_MCP,
    "visualstudio": _VSCODE_MCP,  # Visual Studio reads VS Code's file
    "claude": McpTarget(Path(".mcp.json")),
    "windsurf": McpTarget(Path(".devin") / "mcp_config.json"),
    "junie": McpTarget(Path(".junie") / "mcp" / "mcp.json"),
    "zed": McpTarget(Path(".zed") / "settings.json", key="context_servers"),
}
_HAS_COMMENTS = "__has_comments__"
_OTHER_SERVERS = "__other_mcpServers__"


class McpConfigError(ValueError):
    """User-facing MCP config problem."""


def mcp_config_path(root: Path, agent: str = "cursor") -> Path:
    return Path(root).resolve() / MCP_TARGETS[agent].path


def validate_mcp_name(name: str) -> str:
    value = str(name or "").strip()
    if not _SERVER_NAME.fullmatch(value):
        raise McpConfigError(
            "Server name must start with a letter or digit and use only letters, digits, dot, underscore, or hyphen."
        )
    return value


def parse_mcp_args(raw: str) -> list[str]:
    text = str(raw or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise McpConfigError("Args JSON is not valid.") from exc
        if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
            raise McpConfigError("Args JSON must be an array of strings.")
        return [str(item) for item in data]
    try:
        return shlex.split(text, posix=False)
    except ValueError as exc:
        raise McpConfigError(str(exc) or "Could not parse args.") from exc


def _quote_cmd_part(part: str) -> str:
    """Quote one cmd token. A trailing backslash must not escape the closing quote."""
    slashes = 0
    while part.endswith("\\"):
        slashes += 1
        part = part[:-1]
    quoted = '"' + part.replace('"', '\\"') + '"'
    if slashes:
        quoted += "\\" * slashes
    return quoted


def format_mcp_token(text: str) -> str:
    """Quote a token that the shell would split or treat as an operator.

    cmd.exe expands ``%VAR%`` even inside double quotes, so each percent sign
    is caret-escaped outside the quotes.
    """
    text = str(text or "")
    needs_wrap = (
        not text
        or any(ch.isspace() for ch in text)
        or any(ch in text for ch in "\"'&|<>^;()")
    )
    if "%" not in text:
        if needs_wrap:
            return _quote_cmd_part(text)
        return text
    if not needs_wrap:
        return text.replace("%", "^%")
    parts = text.split("%")
    chunks: list[str] = []
    for index, part in enumerate(parts):
        if part:
            chunks.append(_quote_cmd_part(part))
        if index != len(parts) - 1:
            chunks.append("^%")
    return "".join(chunks)


def format_mcp_args(args: list[str]) -> str:
    return " ".join(format_mcp_token(str(item)) for item in args)


def format_mcp_invocation(command: str, args: list[str] | None = None) -> str:
    """One shell line. A path with spaces stays a single token."""
    parts: list[str] = []
    command = str(command or "").strip()
    if command:
        parts.append(format_mcp_token(command))
    if args:
        formatted = format_mcp_args([str(item) for item in args])
        if formatted:
            parts.append(formatted)
    return " ".join(parts)


def _is_utf16_le_json(raw: bytes) -> bool:
    """True when the file is UTF-16 LE JSON with no byte-order mark.

    Those bytes are valid UTF-8 because the extra bytes are NULs, so the
    JSON parse used to report the file as invalid JSON.
    """
    if b"\x00" not in raw:
        return False
    try:
        json.loads(raw.decode("utf-16-le"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    return True


def load_mcp_document(root: Path, agent: str = "cursor") -> dict[str, Any]:
    target = MCP_TARGETS[agent]
    label = target.path.as_posix()
    path = mcp_config_path(root, agent)
    if not path.is_file():
        return {"mcpServers": {}}
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise McpConfigError(str(exc)) from exc
    bom = raw.startswith(b"\xef\xbb\xbf")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or _is_utf16_le_json(raw):
        raise McpConfigError(f"{label} is not UTF-8 (save it without UTF-16 encoding)")
    comments = False
    try:
        text = raw.decode("utf-8-sig")
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        data = None if agent == "cursor" else _loads_with_comments(text)
        if data is None:
            raise McpConfigError(f"{label} is not valid JSON") from exc
        comments = True
    except UnicodeDecodeError as exc:
        raise McpConfigError(f"{label} is not UTF-8 (save it without UTF-16 encoding)") from exc
    except (ValueError, RecursionError) as exc:  # a number or a nesting too big to read
        raise McpConfigError(f"{label} is not valid JSON") from exc
    if not isinstance(data, dict):
        raise McpConfigError(f"{label} must be a JSON object")
    if target.key != "mcpServers":
        if "mcpServers" in data:
            data[_OTHER_SERVERS] = data.pop("mcpServers")
        if target.key in data:
            data["mcpServers"] = data.pop(target.key)
    servers = data.get("mcpServers")
    if servers is None:
        data["mcpServers"] = {}
    elif not isinstance(servers, dict):
        raise McpConfigError(f"{target.key} must be an object")
    if comments:
        data[_HAS_COMMENTS] = True
    # Cursor does not accept the byte-order mark. Other agents' files are left as they are until a save.
    if bom and agent == "cursor":
        tmp = path.with_name(path.name + ".tmp")
        try:
            tmp.write_text(text, encoding="utf-8", newline="\n")
            tmp.replace(path)
        except OSError as exc:
            raise McpConfigError(
                f"Could not remove the UTF-8 BOM from {label}: {exc}"
            ) from exc
    return data


def _loads_with_comments(text: str):
    """VS Code and Zed allow comments and trailing commas in these files."""
    from hive_planner.launcher.service import _loads_workspace_json

    return _loads_workspace_json(text)


def save_mcp_document(root: Path, data: dict[str, Any], agent: str = "cursor") -> Path:
    target = MCP_TARGETS[agent]
    path = mcp_config_path(root, agent)
    if data.get(_HAS_COMMENTS):
        raise McpConfigError(
            f"{target.path.as_posix()} has comments, which saving would delete. "
            "Add Hive Planner there by hand: use Copy launch command."
        )
    out = dict(data)
    if target.key != "mcpServers":
        out[target.key] = out.pop("mcpServers", {})
        if _OTHER_SERVERS in out:
            out["mcpServers"] = out.pop(_OTHER_SERVERS)
    if target.stdio_type:
        entry = out[target.key].get(HIVE_PLANNER_MCP_NAME)
        if isinstance(entry, dict) and entry.get("command"):
            out[target.key] = {**out[target.key], HIVE_PLANNER_MCP_NAME: {"type": "stdio", **entry}}
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
    try:
        raw = text.encode("utf-8")
    except UnicodeEncodeError:  # half of a surrogate pair can only be written as an escape
        raw = (json.dumps(out, indent=2) + "\n").encode("utf-8")
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(raw)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)  # already gone when the replace worked
    return path


def list_mcp_servers(doc: dict[str, Any]) -> list[dict[str, Any]]:
    servers = doc.get("mcpServers") if isinstance(doc, dict) else None
    if not isinstance(servers, dict):
        return []
    rows: list[dict[str, Any]] = []
    for name, raw in servers.items():
        if not isinstance(name, str) or not isinstance(raw, dict):
            continue
        disabled = bool(raw.get("disabled"))
        if raw.get("enabled") is False:
            disabled = True
        args_raw = raw.get("args") or []
        args = [str(item) for item in args_raw] if isinstance(args_raw, list) else []
        rows.append(
            {
                "name": name,
                "command": str(raw.get("command") or ""),
                "args": args,
                "url": str(raw.get("url") or ""),
                "enabled": not disabled,
            }
        )
    rows.sort(key=lambda row: row["name"].lower())
    return rows


def format_mcp_server_summary(rows: list[dict[str, Any]]) -> str:
    """One status line: name, on/off, command or URL. Env values are never included."""
    if not rows:
        return "Servers: none"
    parts: list[str] = []
    for row in rows:
        state = "on" if row.get("enabled") else "off"
        target = str(row.get("url") or row.get("command") or "").strip() or "(no command)"
        parts.append(f"{row.get('name')} ({state}) {target}")
    return "Servers: " + "; ".join(parts)


def upsert_mcp_server(
    doc: dict[str, Any],
    name: str,
    *,
    command: str = "",
    args: list[str] | None = None,
    url: str = "",
    enabled: bool = True,
) -> dict[str, Any]:
    key = validate_mcp_name(name)
    command = str(command or "").strip()
    url = str(url or "").strip()
    if bool(command) == bool(url):
        raise McpConfigError("Enter a command or a URL, not both.")
    servers = doc.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        servers = {}
        doc["mcpServers"] = servers
    existing = servers.get(key)
    entry = dict(existing) if isinstance(existing, dict) else {}
    if url:
        entry["url"] = url
        entry.pop("command", None)
        entry.pop("args", None)
    else:
        entry["command"] = command
        if args:
            entry["args"] = list(args)
        else:
            entry.pop("args", None)
        entry.pop("url", None)
    if enabled:
        entry.pop("disabled", None)
        if "enabled" in entry:
            entry.pop("enabled", None)
    else:
        entry["disabled"] = True
        entry["enabled"] = False
    servers[key] = entry
    return doc


def hive_planner_stdio_launch(config: Any) -> tuple[str, list[str]]:
    """Command + args Cursor uses to start this Hive Planner as an MCP server."""
    from hive_planner.runtime_paths import hive_cli_argv

    argv = hive_cli_argv(config, "mcp-serve")
    if not argv:
        raise McpConfigError("Could not build the Hive Planner MCP launch command.")
    return str(argv[0]), [str(part) for part in argv[1:]]


def hive_planner_mcp_enabled(doc: dict[str, Any]) -> bool:
    servers = doc.get("mcpServers") if isinstance(doc, dict) else None
    if not isinstance(servers, dict):
        return False
    entry = servers.get(HIVE_PLANNER_MCP_NAME)
    if not isinstance(entry, dict):
        return False
    if entry.get("disabled") or entry.get("enabled") is False:
        return False
    return bool(str(entry.get("command") or "").strip() or str(entry.get("url") or "").strip())


def set_hive_planner_mcp(
    doc: dict[str, Any],
    *,
    enabled: bool,
    command: str,
    args: list[str] | None = None,
) -> dict[str, Any]:
    if not enabled:
        servers = doc.setdefault("mcpServers", {})
        if not isinstance(servers, dict):
            servers = {}
            doc["mcpServers"] = servers
        existing = servers.get(HIVE_PLANNER_MCP_NAME)
        if isinstance(existing, dict) and (
            str(existing.get("command") or "").strip() or str(existing.get("url") or "").strip()
        ):
            existing["disabled"] = True
            existing["enabled"] = False
            return doc
        # Nothing to turn off: do not invent a new hive-planner entry.
        return doc
    return upsert_mcp_server(
        doc,
        HIVE_PLANNER_MCP_NAME,
        command=command,
        args=list(args or []),
        enabled=enabled,
    )


def remove_mcp_server(doc: dict[str, Any], name: str) -> dict[str, Any]:
    key = str(name or "").strip()
    servers = doc.get("mcpServers")
    if not isinstance(servers, dict) or key not in servers:
        raise McpConfigError(f"No MCP server named {key or '(blank)'}.")
    del servers[key]
    return doc
