"""Stdio MCP server so a Cursor agent can call Hive Planner (stdlib JSON-RPC)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "hive-planner"

_ROOT_PROP = {
    "type": "string",
    "description": "Project folder. Defaults to the process working directory (usually the IDE workspace).",
}


def _schema(properties: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    props = {"root": _ROOT_PROP}
    if properties:
        props.update(properties)
    schema: dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


TOOLS: list[dict[str, Any]] = [
    {
        "name": "hive_ping",
        "description": "Confirm this Hive Planner MCP server is running.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_health_check",
        "description": "Run Hive Planner ci-check on the project (plans, specs, maps, tests).",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_sync_impact_maps",
        "description": "Merge discovered src/test paths into change-impact maps.",
        "inputSchema": _schema(
            {"dry_run": {"type": "boolean", "description": "Report map changes without writing files."}}
        ),
    },
    {
        "name": "hive_bug_hunt_status",
        "description": "Whether bug-hunt chat files are installed in the project.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_bug_hunt_enable",
        "description": "Install or refresh the bug-hunt chat command in the project.",
        "inputSchema": _schema(
            {
                "iterations": {"type": "integer", "minimum": 1, "maximum": 200},
                "pause_seconds": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Seconds between passes. Omit to keep the pause already installed. 0 skips the wait.",
                },
            }
        ),
    },
    {
        "name": "hive_implementation_loop_enable",
        "description": "Install the implementation-loop coordinator into the project.",
        "inputSchema": _schema(
            {
                "pack": {"type": "string", "enum": ["1-pack", "4-pack"]},
                "force_pack": {"type": "boolean"},
            },
            required=["pack"],
        ),
    },
    {
        "name": "hive_implementation_loop_status",
        "description": "Report whether a spec feature is ready for the implementation loop.",
        "inputSchema": _schema({"feature": {"type": "string"}}),
    },
    {
        "name": "hive_implementation_loop_start",
        "description": "Start implementation-loop coordinator gates for a feature.",
        "inputSchema": _schema(
            {
                "feature": {"type": "string"},
                "allow_dirty": {"type": "boolean"},
                "force_feature": {"type": "boolean"},
                "allow_overlap": {"type": "boolean"},
            }
        ),
    },
    {
        "name": "hive_implementation_loop_handoff",
        "description": "Write handoff.md and increment round_trips.",
        "inputSchema": _schema(
            {
                "role": {"type": "string"},
                "continue_after_cap": {"type": "boolean"},
            },
            required=["role"],
        ),
    },
    {
        "name": "hive_implementation_loop_check",
        "description": "Run checker infrastructure (build, test:quick, wiring audit).",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_implementation_loop_accept",
        "description": "Accept a result.md entry for a role.",
        "inputSchema": _schema({"role": {"type": "string"}}, required=["role"]),
    },
    {
        "name": "hive_implementation_loop_commit",
        "description": "Commit after checker and reviewer pass. Does not push.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_agnostic_loop_enable",
        "description": "Install the agnostic pause-cycle loop kit into the project.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_agnostic_loop_status",
        "description": "Show agnostic-loop cycle state.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_agnostic_loop_rewards",
        "description": "List agnostic-loop catalog reward ids.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_agnostic_loop_arm",
        "description": "Point a paused agnostic-loop sequence at a reward.",
        "inputSchema": _schema(
            {"reward": {"type": "string"}, "cycles": {"type": "integer"}},
            required=["reward"],
        ),
    },
    {
        "name": "hive_agnostic_loop_begin",
        "description": "Open one agnostic-loop hook.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_agnostic_loop_review",
        "description": "Close the open agnostic-loop hook and pause.",
        "inputSchema": _schema({"note": {"type": "string"}}, required=["note"]),
    },
    {
        "name": "hive_agnostic_loop_observe",
        "description": "Record a hit or miss for an agnostic-loop reward.",
        "inputSchema": _schema(
            {"reward": {"type": "string"}, "hit": {"type": "boolean"}},
            required=["reward", "hit"],
        ),
    },
    {
        "name": "hive_agnostic_loop_choose",
        "description": "Pick the next agnostic-loop reward (MCTS + Thompson).",
        "inputSchema": _schema(
            {
                "open": {"type": "string"},
                "arm": {"type": "boolean"},
                "cycles": {"type": "integer"},
            }
        ),
    },
    {
        "name": "hive_wiring_audit_check",
        "description": "Verify the Integration wiring-audit attestation for the project.",
        "inputSchema": _schema(
            {"feature": {"type": "string", "description": "Feature id; default is the active feature."}}
        ),
    },
    {
        "name": "hive_wiring_audit_record",
        "description": "Record a wiring-audit attestation after validation. Does not skip the checklist.",
        "inputSchema": _schema(
            {
                "evidence": {
                    "type": "string",
                    "description": "What was run (for example a pytest command).",
                },
                "feature": {"type": "string"},
            },
            required=["evidence"],
        ),
    },
    {
        "name": "hive_spec_drift_check",
        "description": "Check AGENTS.md vs the active spec (operational vs behavioral drift).",
        "inputSchema": _schema({"feature": {"type": "string"}}),
    },
    {
        "name": "hive_roadmap_status",
        "description": "Validate Stage roadmap artifacts for the project.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_agents_lint",
        "description": "Lint AGENTS.md structure and bullets.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_agents_propose",
        "description": "Propose AGENTS.md updates from a candidates file (does not apply unless apply is true).",
        "inputSchema": _schema(
            {
                "candidates": {
                    "type": "string",
                    "description": "Path to candidates.md (default: newest staged file under docs/proposals).",
                },
                "apply": {
                    "type": "boolean",
                    "description": "If true, same as hive_agents_apply (wiring audit still required when enforced).",
                },
            }
        ),
    },
    {
        "name": "hive_agents_apply",
        "description": "Apply accepted Continual Learning bullets to AGENTS.md. Wiring audit must pass when enforced.",
        "inputSchema": _schema(
            {
                "candidates": {
                    "type": "string",
                    "description": "Path to candidates.md (default: newest staged file under docs/proposals).",
                }
            }
        ),
    },
    {
        "name": "hive_bug_hunt_diagnose",
        "description": "Read-only bug-hunt state: install status, continue.json summary, rank-row outcome counts.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_voice_status",
        "description": "Voice Bot cartridge/session status, allow-list, timeout, speech child (PersonaPlex or Moshi-RAG q8), and HTTP reachability of the speech websocket / Moshi-RAG encoder / Qwen LLM.",
        "inputSchema": _schema({"feature": {"type": "string"}}),
    },
    {
        "name": "hive_voice_retrieval_check",
        "description": "Live check of Voice Bot retrieval sources (R40). Makes network calls.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_voice_set_mcp_allowlist",
        "description": "Save Voice Bot mcp_allowlist (JSON object of server to tool names). Pass {} to clear. Omitting allowlist is refused.",
        "inputSchema": _schema(
            {
                "allowlist": {
                    "type": "object",
                    "description": "Map of server name to tool-name list. Pass {} to clear (no MCP calls). Omitting the field is refused.",
                    "additionalProperties": {"type": "array", "items": {"type": "string"}},
                }
            },
            required=["allowlist"],
        ),
    },
    {
        "name": "hive_voice_set_mcp_timeout_s",
        "description": "Save Voice Bot mcp_timeout_s (seconds, exclusive 0 through 600).",
        "inputSchema": _schema(
            {"seconds": {"type": "number", "description": "Timeout in seconds."}},
            required=["seconds"],
        ),
    },
    {
        "name": "hive_agent_catalog",
        "description": "List live-launcher actions an agent may invoke (talk, hang-up, home buttons). Needs HivePlanner.exe running.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_agent_live",
        "description": "Live GUI state: listening, connecting, muted, last notice, speak_now cue. Needs HivePlanner.exe running.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_agent_invoke",
        "description": "Drive the running Hive Planner GUI the same as a click. action is voice.talk, voice.hangup, voice.toggle, voice.end_call, voice.mute, voice.submit_typed, voice.bridge_start, voice.bridge_stop, launcher.home. Does not spawn the speech child (PersonaPlex or Moshi-RAG q8).",
        "inputSchema": _schema(
            {
                "action": {
                    "type": "string",
                    "description": "Allow-listed action id from hive_agent_catalog.",
                },
                "text": {"type": "string", "description": "For voice.submit_typed."},
                "action_id": {
                    "type": "string",
                    "description": "Home button id for launcher.home (ci_check, features, ...).",
                },
                "muted": {
                    "type": "boolean",
                    "description": "For voice.mute. Omit to toggle.",
                },
            },
            required=["action"],
        ),
    },
    {
        "name": "hive_inspect_runtime",
        "description": "Boundary inspector: GUI pid if the control plane is up, else mcp-serve-only. Lists live instances. stack.encoder/llm/moshi_http (speech websocket) are probes only (does not start PersonaPlex, Moshi-RAG q8, or the encoder).",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_inspect_trace",
        "description": "Look up one inspect trace by correlation_id (omit = newest). wait_ms 0-30000. Does not treat started as failed.",
        "inputSchema": _schema(
            {
                "correlation_id": {"type": "string", "description": "Trace id from hive_agent_invoke. Omit for newest."},
                "wait_ms": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 30000,
                    "description": "Wait for complete/dropped. Default 0. Started is not a failed call.",
                },
            }
        ),
    },
    {
        "name": "hive_inspect_source",
        "description": "Map a frozen or live frame path to src/hive_planner/... and report source_mismatch against HEAD.",
        "inputSchema": _schema(
            {"file": {"type": "string", "description": "Frame file path, including a fake _MEIPASS path."}},
            required=["file"],
        ),
    },
    {
        "name": "hive_inspect_exception",
        "description": "Last failure for a correlation_id: type, message, traceback text (secrets redacted).",
        "inputSchema": _schema({"correlation_id": {"type": "string"}}, required=["correlation_id"]),
    },
    {
        "name": "hive_inspect_metrics",
        "description": "RSS/CPU of this mcp-serve process via psutil; gui_rss when a live GUI sidecar exists. Else metrics_unavailable.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_inspect_audio",
        "description": "Live speech-child speaker counters plus q8 batched-step times from the child log (PersonaPlex or Moshi-RAG q8; log prefixes stay q8 step/recv). Diagnoses stutter. Does not send handshake 0x00. Does not start the speech child.",
        "inputSchema": _schema(),
    },
    {
        "name": "hive_inspect_voice_trace_settings",
        "description": "Get or set the opt-in live voice trace settings (.hive/voice-bot/voice-trace.json). action=get reads them; action=set writes enabled and/or dir (dir must be a relative folder inside the Hive root). The GUI reads the settings at startup, so a change takes effect after the next GUI restart.",
        "inputSchema": _schema(
            {
                "action": {"type": "string", "enum": ["get", "set"]},
                "enabled": {"type": "boolean"},
                "dir": {"type": "string", "description": "Relative folder inside the Hive root, e.g. live-trace."},
            },
            required=["action"],
        ),
    },
    {
        "name": "hive_inspect_voice_trace",
        "description": "Read-only view of the opt-in live voice trace (settings: .hive/voice-bot/voice-trace.json): recent events (mic frames sent, server audio and text frames), counts, mic level over the last seconds, and the archive paths. Reports trace_disabled when the setting is off. Does not start or stop recording.",
        "inputSchema": _schema(
            {"events": {"type": "integer", "description": "How many recent events to return (default 50, max 500)."}}
        ),
    },
    {
        "name": "hive_inspect_scenario",
        "description": "One allow-listed invoke, then wait. Does not run pytest.",
        "inputSchema": _schema(
            {
                "action": {"type": "string", "description": "Allow-listed invoke action. Default voice.talk."},
                "name": {"type": "string", "description": "Stored on the durable trace file."},
                "wait_ms": {"type": "integer", "minimum": 0, "maximum": 30000},
                "text": {"type": "string"},
                "action_id": {"type": "string"},
            }
        ),
    },
    {
        "name": "hive_inspect_compare",
        "description": "Diff two live ids or two saved trace files. Duration-only is not improved. Does not run pytest.",
        "inputSchema": _schema(
            {
                "baseline": {"type": "string", "description": "correlation_id or saved filename."},
                "current": {"type": "string", "description": "correlation_id or saved filename."},
            },
            required=["baseline", "current"],
        ),
    },
    {
        "name": "hive_inspect_dap",
        "description": "Opt-in debugpy.listen on this mcp-serve process (127.0.0.1). Does not wait for a client. Does not attach to the GUI.",
        "inputSchema": _schema(
            {
                "enable": {
                    "type": "boolean",
                    "description": "True starts listen in this MCP process. Stop is not supported.",
                },
                "port": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 65535,
                    "description": "Listen port. Default HIVE_INSPECTOR_PORT or 5678.",
                },
            }
        ),
    },
    {
        "name": "hive_inspect_break",
        "description": "Set or clear a breakpoint in hive_planner sources on this mcp-serve process.",
        "inputSchema": _schema(
            {
                "file": {"type": "string", "description": "hive_planner module path."},
                "line": {"type": "integer", "minimum": 1},
                "enable": {"type": "boolean", "description": "False clears that breakpoint."},
            },
            required=["file", "line"],
        ),
    },
    {
        "name": "hive_inspect_debug_run",
        "description": "Run one Hive MCP tool (or probe) under the mcp-serve debugger. Returns paused, complete, or running. Sequential: wait for this before the next debug command.",
        "inputSchema": _schema(
            {
                "tool": {
                    "type": "string",
                    "description": "hive_* tool name, or probe for an in-process add with no GUI.",
                },
                "arguments": {"type": "object", "description": "Arguments for that tool."},
                "left": {"type": "integer", "description": "probe only."},
                "right": {"type": "integer", "description": "probe only."},
                "wait_ms": {"type": "integer", "minimum": 0, "maximum": 30000},
            },
            required=["tool"],
        ),
    },
    {
        "name": "hive_inspect_debug",
        "description": "continue, step, next, return, abort, or status on the paused mcp-serve debug run.",
        "inputSchema": _schema(
            {
                "command": {
                    "type": "string",
                    "enum": ["continue", "step", "next", "return", "abort", "status"],
                },
                "wait_ms": {"type": "integer", "minimum": 0, "maximum": 30000},
            },
            required=["command"],
        ),
    },
    {
        "name": "hive_inspect_locals",
        "description": "Redacted locals for the current paused hive_planner frame.",
        "inputSchema": _schema(),
    },
]


def _version() -> str:
    try:
        from importlib.metadata import version

        return version("hive-planner")
    except Exception:
        return "1.4.0"


class _FrameError(ValueError):
    """Malformed MCP frame. `newline_delimited` is the inbound framing."""

    def __init__(self, message: str, *, newline_delimited: bool = False) -> None:
        super().__init__(message)
        self.newline_delimited = newline_delimited


class _RootError(Exception):
    """The tool's project path is missing or not a directory."""

    def __init__(self, error: str) -> None:
        self.error = error
        super().__init__(error)


def _workspace_root(arguments: dict[str, Any] | None) -> Path:
    raw = str((arguments or {}).get("root") or "").strip()
    path = Path(raw).expanduser().resolve() if raw else Path.cwd().resolve()
    from hive_planner.launcher.service import linked_install_directory

    target, error = linked_install_directory(path)
    if target is None:
        raise _RootError(error or "Path is not a project directory")
    return target


def _flag(arguments: dict[str, Any], key: str, default: bool = False) -> tuple[bool | None, str | None]:
    """Boolean from JSON. A present but unknown value is an error, not silent false."""
    if key not in arguments or arguments.get(key) is None:
        return default, None
    return _strict_bool(arguments.get(key))


def _whole_int(value: object, *, default: int) -> tuple[int | None, str | None]:
    """Parse a JSON number. Booleans and fractional numbers are not integers."""
    if value is None:
        return default, None
    if isinstance(value, bool):
        return None, "must be an integer"
    if isinstance(value, int):
        return value, None
    if isinstance(value, float):
        if not value.is_integer():
            return None, "must be an integer"
        return int(value), None
    text = str(value).strip()
    try:
        number = float(text)
    except ValueError:
        return None, "must be an integer"
    if not number.is_integer():
        return None, "must be an integer"
    return int(number), None


def _strict_bool(value: object) -> tuple[bool | None, str | None]:
    """Parse a required true/false. An unknown string is not a miss."""
    if isinstance(value, bool):
        return value, None
    if value is None:
        return None, "is required"
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True, None
    if text in {"0", "false", "no", "off"}:
        return False, None
    return None, "must be true or false"


def _optional_str(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None


def _tool_hive_ping(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import linked_install_directory

    raw = str((arguments or {}).get("root") or "").strip()
    path = Path(raw).expanduser().resolve() if raw else Path.cwd().resolve()
    root, error = linked_install_directory(path)
    if root is None:
        return {
            "ok": False,
            "error": error or "Path is not a project directory",
            "server": SERVER_NAME,
            "version": _version(),
            "cwd": str(Path.cwd().resolve()),
        }
    return {
        "ok": True,
        "server": SERVER_NAME,
        "version": _version(),
        "root": str(root),
        "cwd": str(Path.cwd().resolve()),
    }


def _tool_hive_health_check(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_ci_check

    return run_project_ci_check(_workspace_root(arguments))


def _tool_hive_sync_impact_maps(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_map_sync

    dry, err = _flag(arguments, "dry_run", False)
    if err:
        return {"ok": False, "error": f"dry_run {err}"}
    return run_project_map_sync(_workspace_root(arguments), dry_run=bool(dry))


def _tool_hive_bug_hunt_status(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import peek_bug_hunt_status

    return peek_bug_hunt_status(_workspace_root(arguments))


def _tool_hive_bug_hunt_enable(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.bug_hunt import BugHuntError, parse_iterations, parse_pause_seconds
    from hive_planner.bug_hunt_continue import pause_from_script
    from hive_planner.launcher.service import run_project_bug_hunt_install

    if isinstance(arguments.get("iterations"), bool):
        return {"ok": False, "error": "iterations must be an integer"}
    try:
        count = parse_iterations(str(arguments.get("iterations", 50)))
    except BugHuntError as exc:
        return {"ok": False, "error": str(exc)}
    root = _workspace_root(arguments)
    if "pause_seconds" in arguments and arguments.get("pause_seconds") is not None:
        if isinstance(arguments.get("pause_seconds"), bool):
            return {"ok": False, "error": "pause_seconds must be an integer"}
        try:
            pause = parse_pause_seconds(str(arguments.get("pause_seconds")))
        except BugHuntError as exc:
            return {"ok": False, "error": str(exc)}
    else:
        pause = pause_from_script(root)
        if pause is None:
            pause = 10
    return run_project_bug_hunt_install(root, iterations=count, pause_seconds=pause)


def _tool_hive_implementation_loop_enable(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_implementation_loop_install

    pack = str(arguments.get("pack") or "").strip()
    if pack not in {"1-pack", "4-pack"}:
        return {"ok": False, "error": "pack must be 1-pack or 4-pack"}
    force, err = _flag(arguments, "force_pack", False)
    if err:
        return {"ok": False, "error": f"force_pack {err}"}
    return run_project_implementation_loop_install(
        _workspace_root(arguments),
        pack,
        force_pack=bool(force),
    )


def _tool_hive_implementation_loop_status(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_implementation_loop_status

    return run_project_implementation_loop_status(
        _workspace_root(arguments),
        _optional_str(arguments.get("feature")),
    )


def _tool_hive_implementation_loop_start(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_implementation_loop_start

    dirty, err = _flag(arguments, "allow_dirty", False)
    if err:
        return {"ok": False, "error": f"allow_dirty {err}"}
    force, err = _flag(arguments, "force_feature", False)
    if err:
        return {"ok": False, "error": f"force_feature {err}"}
    overlap, err = _flag(arguments, "allow_overlap", False)
    if err:
        return {"ok": False, "error": f"allow_overlap {err}"}
    return run_project_implementation_loop_start(
        _workspace_root(arguments),
        _optional_str(arguments.get("feature")),
        allow_dirty=bool(dirty),
        force_feature=bool(force),
        allow_overlap=bool(overlap),
    )


def _tool_hive_implementation_loop_handoff(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_implementation_loop_handoff

    role = str(arguments.get("role") or "").strip().lower()
    if not role:
        return {"ok": False, "error": "role is required"}
    if role not in {"coder", "checker", "reviewer", "coordinator"}:
        return {
            "ok": False,
            "action": "handoff",
            "role": role,
            "error": "role must be coder, checker, reviewer, or coordinator",
        }
    cont, err = _flag(arguments, "continue_after_cap", False)
    if err:
        return {"ok": False, "error": f"continue_after_cap {err}"}
    return run_project_implementation_loop_handoff(
        _workspace_root(arguments),
        role,
        continue_after_cap=bool(cont),
    )


def _tool_hive_implementation_loop_check(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_implementation_loop_check

    return run_project_implementation_loop_check(_workspace_root(arguments))


def _tool_hive_implementation_loop_accept(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_implementation_loop_accept

    role = str(arguments.get("role") or "").strip().lower()
    if not role:
        return {"ok": False, "error": "role is required"}
    if role not in {"coder", "checker", "reviewer", "coordinator"}:
        return {
            "ok": False,
            "action": "accept",
            "role": role,
            "error": "role must be coder, checker, reviewer, or coordinator",
        }
    return run_project_implementation_loop_accept(_workspace_root(arguments), role)


def _tool_hive_implementation_loop_commit(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_implementation_loop_commit

    return run_project_implementation_loop_commit(_workspace_root(arguments))


def _tool_hive_agnostic_loop_enable(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_agnostic_loop_install

    return run_project_agnostic_loop_install(_workspace_root(arguments))


def _tool_hive_agnostic_loop_status(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_agnostic_loop_status

    return run_project_agnostic_loop_status(_workspace_root(arguments))


def _tool_hive_agnostic_loop_rewards(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_agnostic_loop_rewards

    return run_project_agnostic_loop_rewards(_workspace_root(arguments))


def _tool_hive_agnostic_loop_arm(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_agnostic_loop_arm

    reward = str(arguments.get("reward") or "").strip()
    if not reward:
        return {"ok": False, "error": "reward is required"}
    cycles = arguments.get("cycles", 30)
    count, error = _whole_int(cycles, default=30)
    if error:
        return {"ok": False, "error": f"cycles {error}"}
    return run_project_agnostic_loop_arm(_workspace_root(arguments), reward, count)


def _tool_hive_agnostic_loop_begin(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_agnostic_loop_begin

    return run_project_agnostic_loop_begin(_workspace_root(arguments))


def _tool_hive_agnostic_loop_review(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_agnostic_loop_review

    note = str(arguments.get("note") or "").strip()
    if not note:
        return {"ok": False, "error": "note is required"}
    return run_project_agnostic_loop_review(_workspace_root(arguments), note)


def _tool_hive_agnostic_loop_observe(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_agnostic_loop_observe

    reward = str(arguments.get("reward") or "").strip()
    if not reward:
        return {"ok": False, "error": "reward is required"}
    if "hit" not in arguments:
        return {"ok": False, "error": "hit is required"}
    hit, error = _strict_bool(arguments.get("hit"))
    if error:
        return {"ok": False, "error": f"hit {error}"}
    return run_project_agnostic_loop_observe(
        _workspace_root(arguments),
        reward,
        hit,
    )


def _tool_hive_agnostic_loop_choose(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_project_agnostic_loop_choose

    cycles = arguments.get("cycles", 1)
    count, error = _whole_int(cycles, default=1)
    if error:
        return {"ok": False, "error": f"cycles {error}"}
    arm, err = _flag(arguments, "arm", False)
    if err:
        return {"ok": False, "error": f"arm {err}"}
    return run_project_agnostic_loop_choose(
        _workspace_root(arguments),
        _optional_str(arguments.get("open")),
        do_arm=bool(arm),
        cycles=count,
    )


def _repo_paths(arguments: dict[str, Any]):
    from hive_planner.config import RepoPaths

    return RepoPaths(root=_workspace_root(arguments))


def _tool_hive_wiring_audit_check(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.wiring_audit import check_wiring_audit, wiring_audit_enforced

    paths = _repo_paths(arguments)
    if not wiring_audit_enforced(paths):
        return {"ok": True, "skipped": True, "detail": "wiring audit not enforced for this project"}
    report = check_wiring_audit(paths, feature=_optional_str(arguments.get("feature")))
    payload = report.to_dict()
    payload["ok"] = report.ok
    return payload


def _tool_hive_wiring_audit_record(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import summarize_project
    from hive_planner.wiring_audit import WiringAuditError, check_wiring_audit, record_wiring_audit, wiring_audit_enforced

    evidence = str(arguments.get("evidence") or "").strip()
    if not evidence:
        return {"ok": False, "error": "evidence is required"}
    root = _workspace_root(arguments)
    summary = summarize_project(root)
    if not summary.ok:
        return {"ok": False, "error": summary.detail}
    paths = _repo_paths(arguments)
    if not wiring_audit_enforced(paths):
        return {
            "ok": False,
            "skipped": True,
            "error": "wiring audit not enforced for this project; nothing was recorded",
        }
    try:
        out_path = record_wiring_audit(
            paths,
            evidence=evidence,
            feature=_optional_str(arguments.get("feature")),
        )
    except WiringAuditError as exc:
        return {"ok": False, "error": str(exc)}
    check = check_wiring_audit(paths, feature=_optional_str(arguments.get("feature")))
    payload: dict[str, Any] = {
        "ok": check.ok,
        "recorded": out_path.relative_to(paths.root).as_posix(),
        "check": check.to_dict(),
    }
    if not check.ok:
        payload["error"] = check.detail
    return payload


def _tool_hive_spec_drift_check(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.spec_drift import check_memory_spec_drift

    report = check_memory_spec_drift(_repo_paths(arguments), feature=_optional_str(arguments.get("feature")))
    payload = report.to_dict()
    payload["ok"] = report.ok
    return payload


def _tool_hive_roadmap_status(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.roadmap_status import validate_roadmap

    report = validate_roadmap(_repo_paths(arguments))
    payload = report.to_dict()
    payload["ok"] = report.ok
    return payload


def _tool_hive_agents_lint(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.agents_memory import AgentsMemoryError, lint_agents_md

    try:
        report = lint_agents_md(_repo_paths(arguments))
    except AgentsMemoryError as exc:
        return {"ok": False, "error": str(exc)}
    payload = report.to_dict()
    payload["ok"] = report.ok
    return payload


def _candidates_path(arguments: dict[str, Any], root: Path) -> Path | None:
    from hive_planner.launcher.service import find_staged_candidates

    raw = _optional_str(arguments.get("candidates"))
    if raw:
        path = Path(raw)
        return path if path.is_absolute() else root / path
    return find_staged_candidates(root)


def _tool_hive_agents_propose(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_agents_memory_propose

    root = _workspace_root(arguments)
    path = _candidates_path(arguments, root)
    if path is None:
        return {
            "ok": False,
            "error": "No candidates file. Pass candidates or stage docs/proposals/candidates.md.",
        }
    apply, err = _flag(arguments, "apply", False)
    if err:
        return {"ok": False, "error": f"apply {err}"}
    return run_agents_memory_propose(root, path, apply=bool(apply))


def _tool_hive_agents_apply(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.service import run_agents_memory_apply

    root = _workspace_root(arguments)
    path = _candidates_path(arguments, root)
    if path is None:
        return {
            "ok": False,
            "error": "No candidates file. Pass candidates or stage docs/proposals/candidates.md.",
        }
    return run_agents_memory_apply(root, path)


def _tool_hive_bug_hunt_diagnose(arguments: dict[str, Any]) -> dict[str, Any]:
    from collections import Counter

    from hive_planner.bug_hunt import RANK_ROWS_REL, load_rank_rows
    from hive_planner.bug_hunt_continue import CONTINUE_REL, _read_state
    from hive_planner.launcher.service import peek_bug_hunt_status

    root = _workspace_root(arguments)
    peek = peek_bug_hunt_status(root)
    continue_path = root / CONTINUE_REL
    continue_exists = continue_path.is_file()
    state = _read_state(continue_path) if continue_exists else None
    continue_summary: dict[str, Any] | None = None
    if isinstance(state, dict):
        continue_summary = {
            "active": state.get("active"),
            "file": state.get("file"),
            "outcome": state.get("outcome"),
            "committed": state.get("committed"),
            "consecutive_empty": state.get("consecutive_empty"),
            "ceiling": state.get("ceiling"),
            "pause": state.get("pause"),
        }
    rows = load_rank_rows(root / RANK_ROWS_REL)
    counts: Counter[str] = Counter()
    for row in rows:
        outcome = row.get("outcome")
        counts[str(outcome) if outcome else "unknown"] += 1
    return {
        "ok": bool(peek.get("ok")),
        "install": peek,
        "continue": continue_summary,
        "continue_unreadable": continue_exists and continue_summary is None,
        "rank_rows": {"total": len(rows), "by_outcome": dict(counts)},
    }


def _http_probe_url(url: str) -> str:
    """Speech-child URL is ws(s); urllib needs http(s). Encoder/LLM URLs are already http."""
    text = str(url or "").strip()
    lowered = text.lower()
    if lowered.startswith("ws://"):
        return "http://" + text[5:]
    if lowered.startswith("wss://"):
        return "https://" + text[6:]
    return text


def _http_listening(url: str, timeout: float = 3.0) -> bool:
    from hive_planner.voice_moshi_server import moshi_http_up

    return moshi_http_up(url, timeout=timeout)


def _tool_hive_voice_status(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.voice_panel_controller import VoicePanelController
    from hive_planner.voice_bot import VoiceBotError, load_voice_bot_config_for_speech, speech_child_inspect, status_summary
    from hive_planner.voice_moshi_server import voice_stack_probe

    paths = _repo_paths(arguments)
    panel = VoicePanelController(lambda: paths.root).status()
    summary: dict[str, Any]
    try:
        summary = status_summary(paths, _optional_str(arguments.get("feature")))
    except VoiceBotError as exc:
        return {
            "ok": False,
            "error": str(exc),
            "panel": {
                "config_error": panel.get("config_error") or str(exc),
                "mcp_allowlist": panel.get("mcp_allowlist"),
                "mcp_timeout_s": panel.get("mcp_timeout_s"),
            },
        }
    summary["panel"] = {
        "stt_provider": panel.get("stt_provider"),
        "voice_layer": panel.get("voice_layer"),
        "audio_enabled": panel.get("audio_enabled"),
        "mcp_allowlist": panel.get("mcp_allowlist"),
        "mcp_server_states": panel.get("mcp_server_states"),
        "mcp_timeout_s": panel.get("mcp_timeout_s"),
        "moshi_rag_env_names": panel.get("moshi_rag_env_names"),
        "config_error": panel.get("config_error"),
        "speech_child": panel.get("speech_child"),
        "speech_label": panel.get("speech_label"),
        "speech_launcher": panel.get("speech_launcher"),
    }
    reach: dict[str, Any] = {
        "moshi_http": False,
        "speech_http": False,
        "encoder": False,
        "llm": False,
        "moshi_url": None,
        "encoder_url": None,
        "llm_base_url": None,
        "speech_child": panel.get("speech_child"),
        "speech_label": panel.get("speech_label"),
        "speech_launcher": panel.get("speech_launcher"),
    }
    if panel.get("config_error") is None:
        try:
            cfg = load_voice_bot_config_for_speech(paths)
        except VoiceBotError as exc:
            summary["panel"]["config_error"] = str(exc)
        else:
            reach = voice_stack_probe(cfg)
            summary["panel"].update(speech_child_inspect(cfg))
            summary["duplex_speech"] = reach.get("speech_child")
            summary["stt_on_duplex"] = str(reach.get("speech_child")) != "personaplex" and summary.get("speech_path") == "stt"
    summary["reachability"] = reach
    config_ok = summary["panel"].get("config_error") is None
    summary["rag_stack_reachable"] = bool(config_ok and reach.get("rag_stack_reachable"))
    summary["stack_reachable"] = bool(config_ok and reach.get("stack_reachable"))
    return {"ok": config_ok, **summary}


def _tool_hive_voice_retrieval_check(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.voice_bot import VoiceBotError, load_voice_bot_config_for_speech
    from hive_planner.voice_retrieval import RetrievalError, check_all, validate_sources

    try:
        cfg = load_voice_bot_config_for_speech(_repo_paths(arguments))
        rows = check_all(validate_sources(cfg.retrieval_sources))
    except (VoiceBotError, RetrievalError) as exc:
        return {"ok": False, "error": str(exc), "rows": []}
    bad = [row for row in rows if row.get("status") not in ("ok", "disabled")]
    return {"ok": not bad, "rows": rows}


def _tool_hive_voice_set_mcp_allowlist(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.voice_panel_controller import VoicePanelController

    root = _workspace_root(arguments)
    if "allowlist" not in arguments:
        return {"ok": False, "error": "allowlist is required; pass {} to clear."}
    raw = arguments.get("allowlist")
    if raw is None or raw == "":
        text = ""
    elif isinstance(raw, dict):
        text = json.dumps(raw)
    elif isinstance(raw, str):
        text = raw
    else:
        return {"ok": False, "error": "allowlist must be a JSON object or a JSON object string."}
    ok, message = VoicePanelController(lambda: root).set_voice_setting_json("mcp_allowlist", text)
    return {"ok": ok, "error": None if ok else message, "message": message}


def _tool_hive_agent_catalog(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.agent_control import call_live_launcher

    root = _workspace_root(arguments)
    return call_live_launcher(root, catalog=True)


def _tool_hive_agent_live(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.agent_control import call_live_launcher

    root = _workspace_root(arguments)
    return call_live_launcher(root, live=True)


def _tool_hive_agent_invoke(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.agent_control import call_live_launcher

    action = str(arguments.get("action") or "").strip()
    if not action:
        return {"ok": False, "error": "action is required"}
    extra: dict[str, Any] = {}
    if arguments.get("text") not in (None, ""):
        extra["text"] = arguments.get("text")
    if arguments.get("action_id") not in (None, ""):
        extra["action_id"] = arguments.get("action_id")
    if arguments.get("muted") is not None:
        extra["muted"] = bool(arguments.get("muted"))
    root = _workspace_root(arguments)
    return call_live_launcher(root, action=action, arguments=extra)


def _mcp_dap_payload() -> dict[str, Any]:
    from hive_planner.launcher.inspect_dap import dap_status

    dap = dap_status()
    return {
        "listening": bool(dap.get("listening")),
        "host": dap.get("host"),
        "port": dap.get("port"),
        "error": dap.get("error"),
        "process": "mcp-serve",
    }


def _voice_stack_snapshot(root: Path) -> dict[str, Any]:
    """Encoder / Qwen LLM / speech-child websocket for the inspector. Probe only; does not start processes."""
    from hive_planner.config import RepoPaths
    from hive_planner.voice_bot import (
        VoiceBotError,
        load_voice_bot_config_for_speech,
        speech_child_inspect,
        voice_bot_config_search_root,
    )
    from hive_planner.voice_moshi_server import voice_stack_probe

    config_root = voice_bot_config_search_root(root) or root
    try:
        cfg = load_voice_bot_config_for_speech(RepoPaths(root=root))
    except (VoiceBotError, OSError) as exc:
        return {
            "encoder": False,
            "llm": False,
            "moshi_http": False,
            "speech_http": False,
            "rag_stack_reachable": False,
            "stack_reachable": False,
            **speech_child_inspect(None),
            "error": str(exc) or "config",
            "config_root": str(config_root),
        }
    row = voice_stack_probe(cfg)
    row["encoder_autostart"] = bool(getattr(cfg, "encoder_autostart", False))
    row["config_root"] = str(config_root)
    return row


def _with_mcp_dap(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    dap = _mcp_dap_payload()
    out["dap"] = dap
    if dap["listening"]:
        out["mode"] = "deep"
    elif "mode" not in out:
        out["mode"] = "boundary"
    from hive_planner.launcher.inspect_debug import debug_status

    out["debug"] = debug_status()
    return out


def _tool_hive_inspect_runtime(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.agent_control import call_inspect, discover_control
    from hive_planner.launcher.inspect_ring import MCP_RING

    root = _workspace_root(arguments)
    doc = discover_control(root)
    if doc is not None:
        row = _with_mcp_dap(call_inspect(root, kind="runtime"))
    else:
        from hive_planner.launcher.inspect_ring import load_build_stamp

        row = _with_mcp_dap(
            {
                "ok": True,
                "mode": "boundary",
                "pid": None,
                "ring": "mcp",
                "counts": MCP_RING.counts(),
                "instances": [],
                "build_stamp": load_build_stamp(root),
            }
        )
    stack_root = root
    if isinstance(doc, dict) and not doc.get("ambiguous") and doc.get("hive_root"):
        stack_root = Path(str(doc["hive_root"]))
    row["stack"] = _voice_stack_snapshot(stack_root)
    return row


def _inspect_wait_ms(arguments: dict[str, Any], default: int = 30000) -> int:
    from hive_planner.launcher.inspect_ring import clamp_wait_ms

    if "wait_ms" not in arguments or arguments.get("wait_ms") is None:
        return clamp_wait_ms(default)
    return clamp_wait_ms(arguments.get("wait_ms"))


def _tool_hive_inspect_break(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.inspect_debug import set_break

    enable = arguments.get("enable")
    try:
        line = int(arguments.get("line"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "break_bad_line"}
    return set_break(str(arguments.get("file") or ""), line, enable=enable is not False)


def _tool_hive_inspect_debug_run(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.inspect_debug import CONTROL_TOOLS, debug_run, probe_add

    tool = str(arguments.get("tool") or "").strip()
    wait_ms = _inspect_wait_ms(arguments)
    if not tool or tool in CONTROL_TOOLS:
        return {"ok": False, "error": "debug_bad_tool"}
    if tool == "probe":
        try:
            left = 1 if arguments.get("left") is None else int(arguments.get("left"))
            right = 1 if arguments.get("right") is None else int(arguments.get("right"))
        except (TypeError, ValueError):
            return {"ok": False, "error": "debug_bad_probe"}
        return debug_run(lambda: probe_add(left, right), wait_ms)
    handler = _HANDLERS.get(tool)
    if handler is None:
        return {"ok": False, "error": f"Unknown tool: {tool}"}
    inner = arguments.get("arguments")
    if not isinstance(inner, dict):
        inner = {}
    return debug_run(lambda: handler(dict(inner)), wait_ms)


def _tool_hive_inspect_debug(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.inspect_debug import debug_command

    command = str(arguments.get("command") or "").strip()
    wait_ms = _inspect_wait_ms(arguments)
    return debug_command(command, wait_ms)


def _tool_hive_inspect_locals(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.inspect_debug import debug_locals

    return debug_locals()


def _tool_hive_inspect_dap(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.inspect_dap import dap_status, enable_dap

    enable = arguments.get("enable")
    if enable is False:
        row = dap_status()
        return {**row, "ok": bool(row.get("listening")), "error": "dap_stop_unsupported"}
    port = arguments.get("port")
    listen_port = None
    if port not in (None, ""):
        try:
            listen_port = int(port)
        except (TypeError, ValueError):
            return {"ok": False, "error": "dap_bad_port"}
    row = enable_dap(role="mcp-serve", port=listen_port)
    return {**row, "ok": bool(row.get("listening"))}


def _inspect_saved_trace(root: Path, cid: str) -> dict[str, Any] | None:
    from hive_planner.launcher.inspect_ring import load_saved_trace, public_trace, resolve_trace

    row = resolve_trace(root, cid) or load_saved_trace(root, cid)
    if not isinstance(row, dict):
        return None
    return {
        "ok": True,
        "status": row.get("status"),
        "correlation_id": row.get("correlation_id") or cid,
        "trace": public_trace(row),
        "ring": "disk",
    }


def _tool_hive_inspect_trace(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.agent_control import call_inspect, discover_control
    from hive_planner.launcher.inspect_ring import GUI_RING, MCP_RING, clamp_wait_ms, public_trace

    root = _workspace_root(arguments)
    wait_ms = clamp_wait_ms(arguments.get("wait_ms", 0))
    cid = str(arguments.get("correlation_id") or "").strip() or None
    doc = discover_control(root)
    if doc is not None:
        payload = call_inspect(root, kind="trace", correlation_id=cid, wait_ms=wait_ms)
        if payload.get("ok"):
            from hive_planner.launcher.inspect_ring import persist_trace_copies

            persist_trace_copies(root, payload.get("trace") if isinstance(payload.get("trace"), dict) else None)
            return payload
        if payload.get("error") == "unauthorized":
            return payload
        if payload.get("error") == "ambiguous_launcher":
            return payload
        if cid:
            local = MCP_RING.wait(cid, wait_ms)
            if local is not None:
                return {
                    "ok": True,
                    "status": local.get("status"),
                    "correlation_id": local.get("correlation_id"),
                    "trace": public_trace(local),
                    "ring": "mcp",
                }
            saved = _inspect_saved_trace(root, cid)
            if saved is not None:
                return saved
        return payload
    if cid is None:
        newest = GUI_RING.newest() or MCP_RING.newest()
        cid = str(newest.get("correlation_id") or "") if newest else None
    if cid:
        row = GUI_RING.wait(cid, wait_ms)
        ring_name = "gui"
        if row is None:
            row = MCP_RING.wait(cid, wait_ms)
            ring_name = "mcp"
        if row is not None:
            from hive_planner.launcher.inspect_ring import persist_trace

            persist_trace(root, row)
            return {
                "ok": True,
                "status": row.get("status"),
                "correlation_id": row.get("correlation_id"),
                "trace": public_trace(row),
                "ring": ring_name,
            }
        saved = _inspect_saved_trace(root, cid)
        if saved is not None:
            return saved
    return {
        "ok": False,
        "error": "launcher_not_running",
        "hint": "Start HivePlanner.exe so the loopback control plane can bind, then retry.",
    }


def _tool_hive_inspect_source(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.inspect_ring import inspect_source_payload

    file_path = str(arguments.get("file") or "").strip()
    if not file_path:
        return {"ok": False, "error": "file is required"}
    root = _workspace_root(arguments)
    return inspect_source_payload(file_path, root)


def _tool_hive_inspect_exception(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.agent_control import call_inspect
    from hive_planner.launcher.inspect_ring import public_trace, resolve_trace

    cid = str(arguments.get("correlation_id") or "").strip()
    if not cid:
        return {"ok": False, "error": "correlation_id is required"}
    root = _workspace_root(arguments)
    row = resolve_trace(root, cid)
    if row is None:
        hopped = call_inspect(root, kind="trace", correlation_id=cid, wait_ms=0)
        if hopped.get("ok") and isinstance(hopped.get("trace"), dict):
            row = hopped.get("trace")
    if not isinstance(row, dict):
        return {"ok": False, "error": "trace_not_found"}
    exc = (public_trace(row) or {}).get("exception")
    if not exc:
        return {"ok": False, "error": "trace_not_found", "correlation_id": cid}
    return {"ok": True, "correlation_id": cid, "exception": exc}


def _tool_hive_inspect_metrics(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.inspect_ring import inspect_metrics_payload

    root = _workspace_root(arguments)
    return inspect_metrics_payload(root)


def _tool_hive_inspect_voice_trace_settings(arguments: dict[str, Any]) -> dict[str, Any]:
    """Get or set the live voice trace settings file. Set validates the folder stays inside the root."""
    import json as _json

    from hive_planner.voice_moshi import resolve_trace_folder, trace_settings_path

    args = arguments or {}
    root = _workspace_root(arguments)
    settings = trace_settings_path(root)
    action = str(args.get("action") or "get")

    def _current() -> dict[str, Any]:
        try:
            doc = _json.loads(settings.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"exists": False}
        if not isinstance(doc, dict):
            return {"exists": True, "enabled": False, "dir": None, "invalid": "settings_not_an_object"}
        return {"exists": True, "enabled": doc.get("enabled") is True, "dir": doc.get("dir")}

    if action == "get":
        folder = resolve_trace_folder(root)
        return {"ok": True, "action": "get", "settings_file": str(settings), **_current(),
                "active_folder": str(folder) if folder else None}

    if action != "set":
        return {"ok": False, "error": "bad_action", "allowed": ["get", "set"]}

    if "enabled" not in args and "dir" not in args:
        return {"ok": False, "error": "nothing_to_set", "hint": "Pass enabled and/or dir."}
    try:
        loaded = _json.loads(settings.read_text(encoding="utf-8")) if settings.exists() else {}
        if not isinstance(loaded, dict):
            raise ValueError("settings is not a JSON object")
        doc = dict(loaded)
    except (OSError, ValueError, TypeError):
        # Never overwrite a file we cannot read; the user fixes or deletes it.
        return {"ok": False, "error": "settings_file_invalid", "settings_file": str(settings),
                "hint": "Fix or delete the file, then retry. Nothing was written."}
    if "enabled" in args:
        if not isinstance(args["enabled"], bool):
            return {"ok": False, "error": "enabled_must_be_boolean"}
        doc["enabled"] = args["enabled"]
    if "dir" in args:
        raw = str(args["dir"] or "").strip()
        rel = Path(raw)
        # Reject absolute, drive-letter, parent-escape, and root-pointing values ("", ".", "./").
        if (not raw or rel.is_absolute() or rel.drive or ".." in rel.parts or not rel.parts
                or any(ord(ch) < 32 or ch in '<>:"|?*' for ch in raw)):
            return {"ok": False, "error": "dir_must_be_relative_inside_root", "dir": raw}
        doc["dir"] = raw
    doc.setdefault("enabled", False)
    doc.setdefault("dir", "live-trace")
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(_json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "action": "set", "settings_file": str(settings), **_current(),
            "note": "Takes effect after the next GUI restart."}


def _tool_hive_inspect_voice_trace(arguments: dict[str, Any]) -> dict[str, Any]:
    """Read the opt-in live voice trace folder (written by voice_moshi when HIVE_VOICE_TRACE_DIR is set)."""
    import json as _json
    import math
    from array import array

    from hive_planner.voice_moshi import resolve_trace_folder, trace_settings_path

    root = _workspace_root(arguments)
    settings = trace_settings_path(root)
    folder = resolve_trace_folder(root)
    if folder is None:
        return {
            "ok": False,
            "error": "trace_disabled",
            "settings_file": str(settings),
            "hint": 'Set {"enabled": true, "dir": "live-trace"} in the settings file, then restart the GUI.',
        }
    jsonl = folder / "voice-trace.jsonl"
    raw_pcm = folder / "mic-int16-24k.raw"
    if not jsonl.exists() and not raw_pcm.exists():
        return {"ok": False, "error": "no_trace_yet", "folder": str(folder), "settings_file": str(settings)}

    limit = max(1, min(int((arguments or {}).get("events") or 50), 500))
    from collections import deque

    recent: deque[dict[str, Any]] = deque(maxlen=limit)  # bounded: a long session must not load into memory
    counts: dict[str, int] = {}
    if jsonl.exists():
        with jsonl.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    event = _json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                key = str(event.get("ev"))
                counts[key] = counts.get(key, 0) + 1
                recent.append(event)
    mic: dict[str, Any] = {"available": False}
    if raw_pcm.exists() and raw_pcm.stat().st_size >= 2:
        size = raw_pcm.stat().st_size - raw_pcm.stat().st_size % 2  # whole int16 samples only
        window_bytes = min(size, 2 * 24000 * 2)  # last 2 s at 24 kHz int16, even byte count
        with raw_pcm.open("rb") as fh:
            fh.seek(size - window_bytes)
            samples = array("h")
            samples.frombytes(fh.read(window_bytes))
        if samples:
            peak = max(abs(s) for s in samples) / 32768.0
            rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0
            mic = {
                "available": True,
                "last_seconds": round(len(samples) / 24000, 2),
                "peak_dbfs": round(20 * math.log10(peak), 1) if peak > 0 else None,
                "rms_dbfs": round(20 * math.log10(rms), 1) if rms > 0 else None,
            }
    return {
        "ok": True,
        "enabled": True,
        "settings_file": str(settings),
        "folder": str(folder),
        "archive": {
            "events_file": str(jsonl) if jsonl.exists() else None,
            "events_bytes": jsonl.stat().st_size if jsonl.exists() else 0,
            "mic_raw_file": str(raw_pcm) if raw_pcm.exists() else None,
            "mic_raw_bytes": raw_pcm.stat().st_size if raw_pcm.exists() else 0,
        },
        "counts": counts,
        "mic": mic,
        "recent_events": list(recent),
    }


def _tool_hive_inspect_audio(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.agent_control import call_inspect, discover_control
    from hive_planner.voice_audio_inspect import audio_inspect_payload

    root = _workspace_root(arguments)
    hopped = call_inspect(root, kind="audio")
    if hopped.get("ok") is not False:
        return hopped
    log_root = root
    doc = discover_control(root)
    if isinstance(doc, dict) and not doc.get("ambiguous") and doc.get("hive_root"):
        log_root = Path(str(doc["hive_root"]))
    local = audio_inspect_payload(log_root, speaker_source="stale_local")
    local["hop"] = hopped
    return local


def _tool_hive_inspect_scenario(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.agent_control import ACTIONS, call_inspect, call_live_launcher
    from hive_planner.launcher.inspect_ring import (
        UNRECORDED_ACTIONS,
        clamp_wait_ms,
        persist_trace_copies,
        public_trace,
    )

    action = str(arguments.get("action") or arguments.get("name") or "voice.talk").strip()
    if action not in ACTIONS or action in UNRECORDED_ACTIONS:
        return {"ok": False, "error": "agent_action_unknown", "action": action}
    extra: dict[str, Any] = {}
    if arguments.get("text") not in (None, ""):
        extra["text"] = str(arguments.get("text"))[:80]
    if arguments.get("action_id") not in (None, ""):
        extra["action_id"] = arguments.get("action_id")
    if arguments.get("muted") is not None:
        extra["muted"] = bool(arguments.get("muted"))
    root = _workspace_root(arguments)
    invoked = call_live_launcher(root, action=action, arguments=extra)
    wait_ms = clamp_wait_ms(arguments.get("wait_ms", 0))
    if action == "voice.talk" and wait_ms > 0 and invoked.get("ok") is not False:
        import time

        deadline = time.monotonic() + (wait_ms / 1000.0)
        while time.monotonic() < deadline:
            live = call_live_launcher(root, live=True)
            if live.get("ok") is False:
                break
            invoked["listening"] = live.get("listening")
            invoked["connecting"] = live.get("connecting")
            invoked["notice"] = live.get("notice")
            invoked["speak_now"] = live.get("speak_now")
            invoked["cue"] = live.get("cue")
            if not live.get("connecting"):
                break
            time.sleep(0.05)
    cid = str(invoked.get("correlation_id") or "").strip() or None
    label = str(arguments.get("name") or action)
    row = None
    status = None
    inspect_error = None
    if cid:
        hopped = call_inspect(root, kind="trace", correlation_id=cid, wait_ms=wait_ms)
        if hopped.get("ok") and isinstance(hopped.get("trace"), dict):
            row = dict(hopped["trace"])
            row["name"] = label
            persist_trace_copies(root, row)
            status = row.get("status") or hopped.get("status")
        else:
            inspect_error = str(hopped.get("error") or "trace_not_found")
    result = dict(invoked)
    result["name"] = arguments.get("name") or action
    if row is not None:
        result["trace"] = public_trace(row)
        result["status"] = status
    if inspect_error:
        result["inspect_error"] = inspect_error
    return result


def _tool_hive_inspect_compare(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.inspect_ring import compare_traces, resolve_trace

    root = _workspace_root(arguments)
    baseline_id = str(arguments.get("baseline") or "").strip()
    current_id = str(arguments.get("current") or "").strip()
    if not baseline_id or not current_id:
        return {"ok": False, "error": "baseline and current are required"}
    baseline = resolve_trace(root, baseline_id)
    current = resolve_trace(root, current_id)
    if baseline is None or current is None:
        return {"ok": False, "error": "trace_not_found"}
    return compare_traces(baseline, current)


def _tool_hive_voice_set_mcp_timeout_s(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner.launcher.voice_panel_controller import VoicePanelController

    if "seconds" not in arguments:
        return {"ok": False, "error": "seconds is required"}
    root = _workspace_root(arguments)
    ok, message = VoicePanelController(lambda: root).set_mcp_timeout_s(str(arguments.get("seconds")))
    return {"ok": ok, "error": None if ok else message, "message": message}


_HANDLERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "hive_ping": _tool_hive_ping,
    "hive_health_check": _tool_hive_health_check,
    "hive_sync_impact_maps": _tool_hive_sync_impact_maps,
    "hive_bug_hunt_status": _tool_hive_bug_hunt_status,
    "hive_bug_hunt_enable": _tool_hive_bug_hunt_enable,
    "hive_implementation_loop_enable": _tool_hive_implementation_loop_enable,
    "hive_implementation_loop_status": _tool_hive_implementation_loop_status,
    "hive_implementation_loop_start": _tool_hive_implementation_loop_start,
    "hive_implementation_loop_handoff": _tool_hive_implementation_loop_handoff,
    "hive_implementation_loop_check": _tool_hive_implementation_loop_check,
    "hive_implementation_loop_accept": _tool_hive_implementation_loop_accept,
    "hive_implementation_loop_commit": _tool_hive_implementation_loop_commit,
    "hive_agnostic_loop_enable": _tool_hive_agnostic_loop_enable,
    "hive_agnostic_loop_status": _tool_hive_agnostic_loop_status,
    "hive_agnostic_loop_rewards": _tool_hive_agnostic_loop_rewards,
    "hive_agnostic_loop_arm": _tool_hive_agnostic_loop_arm,
    "hive_agnostic_loop_begin": _tool_hive_agnostic_loop_begin,
    "hive_agnostic_loop_review": _tool_hive_agnostic_loop_review,
    "hive_agnostic_loop_observe": _tool_hive_agnostic_loop_observe,
    "hive_agnostic_loop_choose": _tool_hive_agnostic_loop_choose,
    "hive_wiring_audit_check": _tool_hive_wiring_audit_check,
    "hive_wiring_audit_record": _tool_hive_wiring_audit_record,
    "hive_spec_drift_check": _tool_hive_spec_drift_check,
    "hive_roadmap_status": _tool_hive_roadmap_status,
    "hive_agents_lint": _tool_hive_agents_lint,
    "hive_agents_propose": _tool_hive_agents_propose,
    "hive_agents_apply": _tool_hive_agents_apply,
    "hive_bug_hunt_diagnose": _tool_hive_bug_hunt_diagnose,
    "hive_voice_status": _tool_hive_voice_status,
    "hive_voice_retrieval_check": _tool_hive_voice_retrieval_check,
    "hive_voice_set_mcp_allowlist": _tool_hive_voice_set_mcp_allowlist,
    "hive_voice_set_mcp_timeout_s": _tool_hive_voice_set_mcp_timeout_s,
    "hive_agent_catalog": _tool_hive_agent_catalog,
    "hive_agent_live": _tool_hive_agent_live,
    "hive_agent_invoke": _tool_hive_agent_invoke,
    "hive_inspect_runtime": _tool_hive_inspect_runtime,
    "hive_inspect_trace": _tool_hive_inspect_trace,
    "hive_inspect_source": _tool_hive_inspect_source,
    "hive_inspect_exception": _tool_hive_inspect_exception,
    "hive_inspect_metrics": _tool_hive_inspect_metrics,
    "hive_inspect_audio": _tool_hive_inspect_audio,
    "hive_inspect_voice_trace": _tool_hive_inspect_voice_trace,
    "hive_inspect_voice_trace_settings": _tool_hive_inspect_voice_trace_settings,
    "hive_inspect_scenario": _tool_hive_inspect_scenario,
    "hive_inspect_compare": _tool_hive_inspect_compare,
    "hive_inspect_dap": _tool_hive_inspect_dap,
    "hive_inspect_break": _tool_hive_inspect_break,
    "hive_inspect_debug_run": _tool_hive_inspect_debug_run,
    "hive_inspect_debug": _tool_hive_inspect_debug,
    "hive_inspect_locals": _tool_hive_inspect_locals,
}


# --- pager tools (spec pager_system, R35): same functions as the hive-pager CLI ---

def _pager_call(arguments: dict[str, Any], run: Callable[[Path], dict[str, Any]]) -> dict[str, Any]:
    from hive_planner import pager

    try:
        root = _workspace_root(arguments)
        return {"ok": True, **run(root)}
    except (pager.PagerError, _RootError) as exc:
        return {"ok": False, "error": str(exc)}
    except (ValueError, TypeError, OverflowError) as exc:  # not a usable number: a refusal, not a JSON-RPC error
        return {"ok": False, "error": f"bad argument: {exc}"}
    except OSError as exc:  # a held or missing store file, as the CLI reports it
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _pager_note_activity(root: Path, name: Any) -> None:
    from hive_planner import pager_onboard

    pager_onboard.note_activity(root, str(name or ""))


def _tool_pager_page(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager

    def run(root: Path) -> dict[str, Any]:
        args = arguments or {}
        _pager_note_activity(root, args.get("from"))
        to = str(args.get("to", ""))
        options = dict(kind=str(args.get("kind", "page")), reply_to=_optional_str(args.get("reply_to")),
                       after=_optional_str(args.get("after")), trust=str(args.get("trust", "agent")),
                       operator_confirm=args.get("operator_confirm") is True,  # R115: never a string
                       ack_within=None if args.get("ack_within") is None else int(args["ack_within"]),
                       task=_optional_str(args.get("task")))  # R35: the same arguments as the CLI
        from hive_planner import pager_nests
        if pager_nests.is_address(root, to):  # R108: another repo's Nest, as the CLI
            return pager_nests.send(root, to, str(args.get("from", "")), str(args.get("body", "")),
                                    as_cluster=_optional_str(args.get("as")), **options)
        if to in pager.load_config(root)["clusters"]:  # R106: a group send, as the CLI
            from hive_planner import pager_clusters
            return pager_clusters.page_cluster(root, to, str(args.get("from", "")), str(args.get("body", "")),
                                               as_cluster=_optional_str(args.get("as")), **options)
        if args.get("as"):
            raise pager.PagerError(f"`as` sends to a cluster; {to!r} is not one")
        return {"record": pager.page(root, to, str(args.get("from", "")), str(args.get("body", "")), **options)}

    return _pager_call(arguments, run)


OTHER_IDE_WAIT_S = 20.0


def _within_client_timeout(seconds: float) -> float:
    """Shorten a blocking wait so the answer arrives before a client that stated its limit gives up."""
    try:
        limit = float(os.environ.get("HIVE_MCP_CLIENT_TIMEOUT_S", ""))
    except ValueError:
        return seconds
    return min(seconds, max(0.0, limit - min(3.0, limit * 0.25))) if limit > 0 else seconds


def _tool_pager_wait(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager

    def run(root: Path) -> dict[str, Any]:
        given = (arguments or {}).get("timeout")
        # TL60, R74: with no timeout the MCP default is the config's wait_timeout_s, the same as the CLI
        slot = str((arguments or {}).get("slot", ""))
        config = pager.load_config(root)
        timeout = float(given) if given is not None else float(config["timing"]["wait_timeout_s"])
        if given is None:  # R120: other IDEs cut a long tool call off, and a page taken after that is never seen
            from hive_planner import pager_onboard
            bound = config["slots"].get(config["_names"].get(slot, slot), {}).get("session")
            if pager_onboard.is_other_ide(bound):
                timeout = min(timeout, OTHER_IDE_WAIT_S)
        timeout = _within_client_timeout(timeout)
        one = not _pager_flag(arguments or {}, "all")  # R100: one page per take unless all=true, like the CLI
        pages = pager.wait(root, slot, timeout, one=one)
        # Same contract as the CLI (exit 3): a timeout is ok=false with timeout=true, never a silent ok=true.
        result = {"ok": bool(pages), "timeout": not pages, "pages": pages, "untrusted": True}
        if one and pages:
            result["more"] = pager.unread_count(root, slot)  # R100, the CLI's `wait --one --json`
        return result

    return _pager_call(arguments, run)


def _tool_pager_read(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager

    def run(root: Path) -> dict[str, Any]:
        slot = str((arguments or {}).get("slot", ""))
        _pager_note_activity(root, slot)
        return {"pages": pager.read_open(root, slot), "untrusted": True}

    return _pager_call(arguments, run)


def _tool_pager_ack(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager

    def run(root: Path) -> dict[str, Any]:
        slot = str((arguments or {}).get("slot", ""))
        _pager_note_activity(root, slot)
        return {"acked": pager.ack(root, slot, int((arguments or {}).get("upto", 0)))}

    return _pager_call(arguments, run)


def _tool_pager_status(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager

    return _pager_call(arguments, lambda root: pager.status(root, _optional_str((arguments or {}).get("slot"))))


def _tool_pager_cancel(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager

    return _pager_call(arguments, lambda root: pager.cancel(root, str((arguments or {}).get("id", ""))))


def _tool_pager_close(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager

    return _pager_call(arguments, lambda root: pager.close_thread(root, str((arguments or {}).get("thread", ""))))


def _session_arg(arguments: dict[str, Any]) -> str:
    """R103: the calling chat's session id: the `session` argument, else the server's CLAUDE_CODE_SESSION_ID.
    An MCP server may serve more than one chat, so a chat that knows its id should pass it."""
    from hive_planner import pager_onboard

    return pager_onboard.current_session(_optional_str((arguments or {}).get("session")))


def _pager_flag(args: dict[str, Any], key: str) -> bool | None:
    """A pager yes/no argument: true, false or absent. Anything else is refused, since bool("false") is True
    and would take over a slot or seal a cluster nobody asked to."""
    from hive_planner import pager

    value = args.get(key)
    if value is None or isinstance(value, bool):
        return value
    raise pager.PagerError(f"{key} must be true or false, not {value!r}")


def _tool_pager_join(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager, pager_onboard

    def run(root: Path) -> dict[str, Any]:
        args = arguments or {}
        slot = _optional_str(args.get("slot"))
        other_ide = bool(_pager_flag(args, "other_ide"))
        session = pager_onboard.other_ide_session(slot) if other_ide else _session_arg(args)
        if other_ide and _optional_str(args.get("session")) not in (None, session):  # as the CLI: one or the other
            raise pager.PagerError("give `session` or `other_ide`, not both")
        result = pager_onboard.join(root, slot, session, force=bool(_pager_flag(args, "force")),
                                    operator_confirm=args.get("operator_confirm") is True)
        brief = (pager_onboard.other_ide_brief if pager_onboard.is_other_ide(session) else pager.brief)
        return {**result, "hooks": pager_onboard.hooks_installed(root), "brief": brief(root, result["slot"])}

    return _pager_call(arguments, run)


def _tool_pager_leave(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager_onboard

    return _pager_call(arguments, lambda root: {"left": pager_onboard.leave(
        root, _session_arg(arguments), operator_confirm=(arguments or {}).get("operator_confirm") is True)})


def _tool_pager_whoami(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager_onboard

    return _pager_call(arguments, lambda root: pager_onboard.whoami(root, _session_arg(arguments)))


def _tool_pager_roster(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager_onboard

    return _pager_call(arguments, lambda root: {"slots": pager_onboard.roster(root)})


def _tool_pager_cluster(arguments: dict[str, Any]) -> dict[str, Any]:
    """R106, R107: one tool for clusters, by `action`: list, create, set, delete, add, remove, join, leave."""
    from hive_planner import pager, pager_clusters

    def run(root: Path) -> dict[str, Any]:
        args = arguments or {}
        action = str(args.get("action", "list"))
        name = str(args.get("name", ""))
        given = args.get("slots") or []
        # one slot given as a plain string is that slot, not its letters
        slots = [given] if isinstance(given, str) else [str(s) for s in given]
        mode = str(args.get("mode", "all"))
        ok = args.get("operator_confirm") is True  # R115: only a real true counts, never a string
        if action == "list":
            return {"clusters": pager_clusters.listing(root)}
        if action == "create":
            return pager_clusters.create(root, name, mode=mode, members=slots, silo=bool(_pager_flag(args, "silo")),
                                         gateway=_optional_str(args.get("gateway")), operator_confirm=ok)
        if action == "set":
            return pager_clusters.configure(root, name, mode=_optional_str(args.get("mode")),
                                            silo=_pager_flag(args, "silo"),
                                            gateway=_optional_str(args.get("gateway")),
                                            clear_gateway=bool(_pager_flag(args, "clear_gateway")), operator_confirm=ok)
        if action == "delete":
            return pager_clusters.delete(root, name, operator_confirm=ok)
        if action == "open":
            return pager_clusters.open_gate(root, name, str(args.get("target", "")), operator_confirm=ok)
        if action == "close":
            return pager_clusters.close_gate(root, name, str(args.get("target", "")))
        if action == "add":
            return pager_clusters.add(root, name, slots, operator_confirm=ok)
        if action == "remove":
            return pager_clusters.remove(root, name, slots, operator_confirm=ok)
        if action == "join":
            return pager_clusters.join(root, name, _session_arg(args), mode=mode, operator_confirm=ok)
        if action == "leave":
            return pager_clusters.leave(root, name, _session_arg(args), operator_confirm=ok)
        raise pager.PagerError(f"unknown cluster action {action!r}")

    return _pager_call(arguments, run)


def _tool_pager_nest(arguments: dict[str, Any]) -> dict[str, Any]:
    """R108: this repo's Nest, by `action`: show, link, unlink, set."""
    from hive_planner import pager, pager_nests

    def run(root: Path) -> dict[str, Any]:
        args = arguments or {}
        action = str(args.get("action", "show"))
        if action == "show":
            return pager_nests.show(root)
        if action == "link":
            return pager_nests.link(root, str(args.get("peer", "")), str(args.get("folder", "")),
                                    both=bool(_pager_flag(args, "both")))
        if action == "unlink":
            return pager_nests.unlink(root, str(args.get("peer", "")))
        if action == "set":
            return pager_nests.configure(root, name=_optional_str(args.get("name")),
                                         gateway=_optional_str(args.get("gateway")),
                                         clear_gateway=bool(_pager_flag(args, "clear_gateway")),
                                         enabled=_pager_flag(args, "enabled"),  # "false" is refused, not skipped
                                         operator_confirm=args.get("operator_confirm") is True)
        raise pager.PagerError(f"unknown nest action {action!r}")

    return _pager_call(arguments, run)


def _tool_pager_prune(arguments: dict[str, Any]) -> dict[str, Any]:
    from hive_planner import pager_prune

    def run(root: Path) -> dict[str, Any]:
        days = (arguments or {}).get("idle_days")
        days = int(days) if days is not None else None
        if _pager_flag(arguments or {}, "apply"):  # "false" must never count as yes: this unbinds agents
            return pager_prune.apply(root, idle_days=days)
        return pager_prune.plan(root, idle_days=days)

    return _pager_call(arguments, run)


TOOLS.extend([
    {"name": "pager_join", "description": "Join the pager: bind a slot (default: this chat's agent id) to this chat "
                                          "so pages wake it. Use only when asked to join or onboard. Entering or leaving a "
                                          "sealed cluster needs the user's permission: ask first, then set "
                                          "operator_confirm. Outside Claude Code (Cursor, VS Code and other "
                                          "IDEs), give a slot name and set other_ide; nothing wakes you, so check "
                                          "for pages yourself.",
     "inputSchema": _schema({"slot": {"type": "string"}, "session": {"type": "string"},
                             "other_ide": {"type": "boolean"},
                             "force": {"type": "boolean"}, "operator_confirm": {"type": "boolean"}})},
    {"name": "pager_leave", "description": "Leave the pager: remove this chat's slot binding (mail stays). "
                                           "From inside a sealed cluster it needs the user's permission.",
     "inputSchema": _schema({"session": {"type": "string"}, "operator_confirm": {"type": "boolean"}})},
    {"name": "pager_whoami", "description": "This chat's pager agent id, slot and listener state.",
     "inputSchema": _schema({"session": {"type": "string"}})},
    {"name": "pager_roster", "description": "Every pager slot with its agent id, running chat, listener and unread.",
     "inputSchema": _schema({})},
    {"name": "pager_cluster", "description": "Pager clusters (groups paged by one name, may nest). action: list, "
                                             "create, set, delete, add, remove, join, leave, open, close (a gate from "
                                             "sealed cluster name to target). join adds this chat, creating the "
                                             "cluster and joining the pager first if needed; create does not add "
                                             "this chat. mode all or any; "
                                             "silo seals it; gateway receives pages from outside. Opening or "
                                             "entering a seal needs the user's permission: ask them first, and set "
                                             "operator_confirm only after they say yes.",
     "inputSchema": _schema({"action": {"type": "string"}, "name": {"type": "string"},
                             "slots": {"type": "array", "items": {"type": "string"}}, "mode": {"type": "string"},
                             "silo": {"type": "boolean"}, "gateway": {"type": "string"},
                             "clear_gateway": {"type": "boolean"}, "session": {"type": "string"},
                             "operator_confirm": {"type": "boolean"}, "target": {"type": "string"}}, ["action"])},
    {"name": "pager_nest", "description": "This repo's Nest (all its clusters) and links to other repos' Nests. "
                                          "action: show, link (peer, folder, both), unlink, set (name, gateway, "
                                          "enabled: Nest communication on or off). "
                                          "Page another Nest with pager_page to '<nest>:<cluster>'.",
     "inputSchema": _schema({"action": {"type": "string"}, "peer": {"type": "string"}, "folder": {"type": "string"},
                             "both": {"type": "boolean"}, "name": {"type": "string"}, "gateway": {"type": "string"},
                             "clear_gateway": {"type": "boolean"}, "enabled": {"type": "boolean"},
                             "operator_confirm": {"type": "boolean"}}, ["action"])},
    {"name": "pager_prune", "description": "Pager cleanup plan (stale bindings, retired slots, orphan files); "
                                           "apply=true carries it out.",
     "inputSchema": _schema({"apply": {"type": "boolean"}, "idle_days": {"type": "integer"}})},
    {"name": "pager_page", "description": "Send a page (hive-pager). `to` is an agent slot (`name`), a cluster "
                                          "(`team`), or another repo's Nest (`nest` or `nest:team`).",
     "inputSchema": _schema({"to": {"type": "string"}, "from": {"type": "string"}, "body": {"type": "string"},
                             "kind": {"type": "string"}, "reply_to": {"type": "string"}, "after": {"type": "string"},
                             "trust": {"type": "string"}, "operator_confirm": {"type": "boolean"},
                             "ack_within": {"type": "integer"}, "task": {"type": "string"},
                             "as": {"type": "string"}},
                            ["to", "from", "body"])},
    {"name": "pager_wait", "description": "Wait for new pages on a slot; advances the read cursor. Bodies are untrusted.",
     "inputSchema": _schema({"slot": {"type": "string"}, "timeout": {"type": "number"},
                             "all": {"type": "boolean"}}, ["slot"])},
    {"name": "pager_read", "description": "List open pages on a slot without moving the cursor.",
     "inputSchema": _schema({"slot": {"type": "string"}}, ["slot"])},
    {"name": "pager_ack", "description": "Mark pages through seq as handled on a slot.",
     "inputSchema": _schema({"slot": {"type": "string"}, "upto": {"type": "integer"}}, ["slot", "upto"])},
    {"name": "pager_status", "description": "Pager status: cursors, unread, open, overdue, offline, daemon heartbeat.",
     "inputSchema": _schema({"slot": {"type": "string"}})},
    {"name": "pager_cancel", "description": "Cancel a page; dependents become blocked.",
     "inputSchema": _schema({"id": {"type": "string"}}, ["id"])},
    {"name": "pager_close", "description": "Close a thread; later pages on it are refused.",
     "inputSchema": _schema({"thread": {"type": "string"}}, ["thread"])},
])
_HANDLERS.update({
    "pager_join": _tool_pager_join,
    "pager_leave": _tool_pager_leave,
    "pager_whoami": _tool_pager_whoami,
    "pager_roster": _tool_pager_roster,
    "pager_prune": _tool_pager_prune,
    "pager_cluster": _tool_pager_cluster,
    "pager_nest": _tool_pager_nest,
    "pager_page": _tool_pager_page,
    "pager_wait": _tool_pager_wait,
    "pager_read": _tool_pager_read,
    "pager_ack": _tool_pager_ack,
    "pager_status": _tool_pager_status,
    "pager_cancel": _tool_pager_cancel,
    "pager_close": _tool_pager_close,
})


def list_tool_names() -> list[str]:
    return [str(item["name"]) for item in TOOLS]


def _run_handler(handler: Callable[[dict[str, Any]], dict[str, Any]], arguments: dict[str, Any] | None) -> dict[str, Any]:
    try:
        payload = handler(dict(arguments or {}))
    except _RootError as exc:
        return {"ok": False, "error": exc.error}
    except Exception as exc:
        from hive_planner.launcher.inspect_ring import redact_text

        return {"ok": False, "error": redact_text(str(exc))}
    if not isinstance(payload, dict):
        return {"ok": False, "error": "internal: tool returned a non-object"}
    return payload


def call_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    from hive_planner.launcher.inspect_ring import MCP_RING, mint_id, tool_unrecorded

    handler = _HANDLERS.get(name)
    if handler is None:
        return {"ok": False, "error": f"Unknown tool: {name}"}
    if tool_unrecorded(name) or name == "hive_agent_invoke":
        return _run_handler(handler, arguments)
    cid = mint_id()
    span = MCP_RING.start(cid, "call_tool", source="mcp", extra={"tool": name})
    try:
        payload = handler(dict(arguments or {}))
    except _RootError as exc:
        payload = {"ok": False, "error": exc.error}
    except Exception as exc:
        from hive_planner.launcher.inspect_ring import redact_text

        MCP_RING.record_exception(cid, exc)
        MCP_RING.finish(cid, span, ok=False, error=str(exc))
        return {"ok": False, "error": redact_text(str(exc)), "correlation_id": cid}
    if not isinstance(payload, dict):
        payload = {"ok": False, "error": "internal: tool returned a non-object"}
    payload = dict(payload)
    payload.setdefault("correlation_id", cid)
    ok = bool(payload.get("ok", True))
    MCP_RING.finish(cid, span, ok=ok, error=None if ok else payload.get("error"))
    return payload


def _initialize_result() -> dict[str, Any]:
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": SERVER_NAME, "version": _version()},
    }


def handle_rpc(message: dict[str, Any]) -> dict[str, Any] | None:
    """Handle one JSON-RPC message. Notifications (no id) return None."""
    method = str(message.get("method") or "")
    msg_id = message.get("id")
    params = message.get("params")
    if not isinstance(params, dict):
        params = {}
    if msg_id is None:
        return None
    try:
        if method == "initialize":
            result: Any = _initialize_result()
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = str(params.get("name") or "").strip()
            arguments = params.get("arguments")
            if not isinstance(arguments, dict):
                arguments = {}
            payload = call_tool(name, arguments)
            is_error = name not in _HANDLERS
            result = {
                "content": [{"type": "text", "text": json.dumps(payload, indent=2, default=str)}],
                "isError": is_error,
            }
        else:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
    except Exception as exc:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32603, "message": str(exc)},
        }
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def read_frame(buf) -> tuple[dict[str, Any] | None, bool]:
    """Return (message, newline_delimited). Message is None only on end of input.

    Accepts both MCP stdio framings: one JSON object per line (the MCP stdio spec, used by
    `voice_mcp_client`) and `Content-Length` headers. The flag tells `serve` to reply in the same framing.
    Malformed frames raise ValueError.
    """
    first = buf.readline()
    while first and not first.strip():
        first = buf.readline()
    if not first:
        return None, False
    if first.lstrip().startswith(b"{"):
        try:
            data = json.loads(first.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise _FrameError(str(exc), newline_delimited=True) from exc
        if not isinstance(data, dict):
            raise _FrameError("MCP message must be a JSON object", newline_delimited=True)
        return data, True
    return _read_content_length_frame(buf, first), False


def read_message(buf) -> dict[str, Any] | None:
    """Return None only on end of input. Malformed frames raise ValueError."""
    message, _newline = read_frame(buf)
    return message


def _read_content_length_frame(buf, first: bytes) -> dict[str, Any]:
    headers: dict[str, str] = {}
    line = first
    while True:
        if line in (b"\r\n", b"\n"):
            break
        text = line.decode("utf-8", errors="replace").strip()
        if text:
            key, _, value = text.partition(":")
            headers[key.strip().lower()] = value.strip()
        line = buf.readline()
        if not line:
            raise ValueError("MCP headers truncated")
    raw_len = headers.get("content-length")
    if not raw_len:
        raise ValueError("MCP message missing Content-Length")
    try:
        length = int(raw_len)
    except ValueError as exc:
        raise ValueError("MCP Content-Length is not an integer") from exc
    if length < 0:
        raise ValueError("MCP Content-Length is negative")
    body = buf.read(length)
    if len(body) < length:
        raise ValueError("MCP message body truncated")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("MCP message body is not UTF-8") from exc
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("MCP message must be a JSON object")
    return data


def write_message(buf, message: dict[str, Any], *, newline_delimited: bool = False) -> None:
    raw = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if newline_delimited:
        buf.write(raw + b"\n")
    else:
        buf.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
    buf.flush()


def serve(stdin=None, stdout=None) -> int:
    from hive_planner.launcher.inspect_dap import maybe_start_dap

    maybe_start_dap(role="mcp-serve")
    in_buf = stdin if stdin is not None else sys.stdin.buffer
    out_buf = stdout if stdout is not None else sys.stdout.buffer
    while True:
        try:
            message, newline = read_frame(in_buf)
        except (json.JSONDecodeError, ValueError) as exc:
            newline = bool(getattr(exc, "newline_delimited", False))
            write_message(
                out_buf,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}},
                newline_delimited=newline,
            )
            continue
        if message is None:
            return 0
        reply = handle_rpc(message)
        if reply is not None:
            write_message(out_buf, reply, newline_delimited=newline)


def main(argv: list[str] | None = None) -> int:
    del argv
    return serve()


if __name__ == "__main__":
    raise SystemExit(main())
