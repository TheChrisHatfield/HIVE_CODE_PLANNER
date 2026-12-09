"""Voice_Bot contracts — HIVE-owned session, task, context, and evidence (hook: voice.experience)."""

from __future__ import annotations

import fnmatch
import importlib.util
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Literal

from hive_planner.config import RepoPaths, validate_feature_id
from hive_planner.voice_stt import STT_PIN_PROVIDER

SCHEMA_VERSION = "voice-bot.v1"
VOICE_BOT_DIR = Path(".hive") / "voice-bot"
VOICE_DEPLOY_PACK_DIR = VOICE_BOT_DIR / "deploy-pack"
VOICE_DEPLOY_PACK_SCHEMA = "voice-deploy-pack.v1"
STATE_FILE = "state.json"
CONFIG_FILE = "config.json"

VoiceSessionState = Literal["idle", "active", "interrupted", "ended"]
# R20 task states. Queue entries (R5) are not tasks and live in VoiceBotState.queue.
CodingTaskState = Literal[
    "submitted",
    "running",
    "awaiting_approval",
    "cancel_requested",
    "unknown",
    "completed",
    "failed",
    "cancelled",
]
CODING_TASK_STATES: tuple[str, ...] = (
    "submitted",
    "running",
    "awaiting_approval",
    "cancel_requested",
    "unknown",
    "completed",
    "failed",
    "cancelled",
)
TERMINAL_TASK_STATES: tuple[str, ...] = ("completed", "failed", "cancelled")
TestsStatus = Literal["not_run", "passed", "failed", "unknown"]

# R18 bounded voice-controller tools. A probe for any other name must fail.
VOICE_CONTROLLER_TOOLS: frozenset[str] = frozenset(
    {
        "submit_coding_task",
        "task_status",
        "task_diff",
        "queue_follow_up",
        "cancel_coding_task",
        "get_context_snapshot",
        "show_diff",
        "navigate_to",
        "call_mcp_tool",  # R39 (M4b): allow-listed MCP call, R6 approval per call
    }
)

# T013 / T042: STT is off by default. `stt_provider` in config is the only source; a provider
# may be set only when it has a pin row in evidence-register.md § T033.
PINNED_STT_PROVIDERS: frozenset[str] = frozenset({STT_PIN_PROVIDER})
# R19 / G1: native Composer submit is not a public API. ACP is the coding session (T028).
NATIVE_CHAT_PATH = "labeled_acp_fallback"
# T016: Hive does not register an in-chat MCP microphone loop.
IN_CHAT_MCP_MICROPHONE = False
# R30: Voice_Bot deploy extra. Hive core stays dependency-free; `. [voice]` ships Moshi + Pipecat.
VOICE_EXTRA_NAME = "voice"
VOICE_STACK_PYPI: tuple[str, ...] = ("moshi", "pipecat-ai")
VOICE_STACK_MODULES: dict[str, str] = {"moshi": "moshi", "pipecat-ai": "pipecat"}
AGENT_INSTALL_WIN32 = "irm 'https://cursor.com/install?win32=true' | iex"
AGENT_INSTALL_UNIX = "curl https://cursor.com/install -fsS | bash"

_SECRET_NAME_GLOBS: tuple[str, ...] = (".env*", "*.pem", "*.key", "id_rsa*", "credentials*")
_SECRET_CONTENT: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{36}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*\S{16,}"),
)


class VoiceBotError(Exception):
    """Voice_Bot contract or persistence error."""


# R36 / R37 (T051): the listen and converse layer. "moshi" is the default; "typed" keeps input typed.
VOICE_LAYERS = ("moshi", "typed")
SPEECH_CHILDREN = ("moshi_q8", "personaplex")
MOSHI_DEFAULT_URL = "ws://127.0.0.1:8998/api/chat"


def speech_child_inspect(cfg: Any | None) -> dict[str, str]:
    """Inspector labels for the duplex speech child. Encoder and Qwen stay named separately."""
    child = str(getattr(cfg, "speech_child", "moshi_q8") or "moshi_q8") if cfg is not None else "moshi_q8"
    if child == "personaplex":
        return {
            "speech_child": "personaplex",
            "speech_label": "PersonaPlex",
            "speech_launcher": "scripts/personaplex_server.py",
        }
    return {
        "speech_child": "moshi_q8",
        "speech_label": "Moshi-RAG q8",
        "speech_launcher": "scripts/moshi_q8_server.py",
    }


MOSHI_Q8_KEYS = ("moshi_q8_weights", "moshi_mimi_weights", "moshi_tokenizer", "moshi_model_config")
PERSONAPLEX_KEYS = ("personaplex_weights", "personaplex_mimi", "personaplex_tokenizer")
ENCODER_PATH_KEYS = ("encoder_config", "encoder_weights")
# E (2026-11-15): names the optional `moshi_rag_env` config object may set on the q8 child.
MOSHI_RAG_ENV_NAMES = (
    "REFERENCE_ENCODER_URL", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL_NAME",
    "PYTHONPATH", "NO_TORCH_COMPILE", "NO_CUDA_GRAPH", "HIVE_STT_WORKER", "HIVE_STT_INT8", "HIVE_STT_DEVICE",
    "HIVE_STT_NO_GRAPH",  # STT worker only: turns CUDA graphs off for the worker, not the LM
)

_R24_FIELDS = (
    "latency_target_ms",
    "first_spoken_update_target_ms",
    "voice_service_rss_target_mb",
    "agent_children_rss_target_mb",
)


@dataclass(frozen=True)
class VoiceBotConfig:
    """Single config object for R21 limits and R24 budgets (T001a).

    R21 defaults are provisional. R24 latency targets default to 8000 ms, a
    ceiling just above the T018 live baseline (submit to running 5.9-7.1 s on
    Cursor Agent CLI 2026.11.05). Resource-use targets are not set here.
    """

    instruction_max_chars: int = 4_000
    snapshot_max_bytes: int = 64 * 1024
    approval_timeout_s: int = 120
    queue_depth: int = 5
    spoken_update_max_chars: int = 300
    diff_max_bytes: int = 256 * 1024
    progress_interval_s: int = 30
    reconnect_window_s: int = 300
    latency_target_ms: int | None = 8_000
    first_spoken_update_target_ms: int | None = 8_000
    # AC20 / R24 resource ceilings. Agent children peaked 607.8-630.2 MB on the
    # 2026-11-11 probe (650 MB ceiling). Voice service peaked ~21 MB; 100 MB is a
    # provisional ceiling with headroom, not a measured target.
    voice_service_rss_target_mb: int | None = 100
    agent_children_rss_target_mb: int | None = 650
    edits_enabled: bool = False
    # T042: null (default) keeps typed_instruction. Only a pinned provider may be set.
    stt_provider: str | None = None
    # Settings microphone device (name string). Null means the system default input.
    input_device: str | None = None
    # GPU for the local Moshi server (index as `nvidia-smi` lists it). Null keeps the CUDA default
    # (device 0). Set, the child gets CUDA_VISIBLE_DEVICES=<index>. Applies at the next server start.
    gpu_index: int | None = None
    # T042 slice 4 / S1: absent or false keeps speech no-audio. True lets _say pick PipecatVoiceAdapter
    # when Pipecat is importable; its payload still says audio false until playback is pinned (T034).
    audio_enabled: bool = False
    # R36 / R37 (T051): "moshi" (default) routes the listen layer through the Moshi adapter;
    # "typed" uses the speech-out adapter directly. moshi_url points at the Moshi server.
    # moshi_autostart (default true): Hive starts `python -m moshi.server` for a loopback URL
    # when no handshake answers. Remote URLs are never started.
    voice_layer: str = "moshi"
    moshi_url: str = MOSHI_DEFAULT_URL
    moshi_autostart: bool = True
    # A3c: local q8 server. All four set (or all null). Hive runs scripts/moshi_q8_server.py with them;
    # all null keeps the bare upstream `python -m moshi.server` command.
    moshi_q8_weights: str | None = None
    moshi_mimi_weights: str | None = None
    moshi_tokenizer: str | None = None
    moshi_model_config: str | None = None
    # PP-T8/T11: literal default stays moshi_q8 while PP13 gates fail closed (see voice_personaplex_cutover).
    speech_child: str = "moshi_q8"
    personaplex_src: str | None = None
    personaplex_weights: str | None = None
    personaplex_mimi: str | None = None
    personaplex_tokenizer: str | None = None
    personaplex_text_prompt: str = ""
    personaplex_voice_prompt: str = ""
    # E: env the q8 child needs (RAG endpoints, PYTHONPATH). Null keeps only the inherited environment.
    moshi_rag_env: dict[str, str] | None = None
    # D1 (2026-11-18): Hive starts the loopback reference encoder. GPU 1 only (`encoder_cuda_device` not 0).
    encoder_autostart: bool = True
    encoder_config: str | None = None
    encoder_weights: str | None = None
    encoder_cuda_device: int = 1
    # R53a (2026-12-08): Hive starts the loopback RAG LLM when it does not answer, with the operator's
    # LLAMA_SERVER_EXE and LLAMA_GGUF_PATH. False keeps the LLM operator-run (the R41 rule before that date).
    llm_autostart: bool = True
    # R39 (M4a): MCP servers and tools Hive may call. Empty map means no MCP calls.
    # Each server must also exist in the project `.cursor/mcp.json` (see voice_mcp_gate).
    mcp_allowlist: dict[str, list[str]] = field(default_factory=dict)
    # R39 (M4b): seconds per MCP JSON-RPC request (initialize, tools/list, tools/call). Read by voice_mcp_client.
    mcp_timeout_s: float = 30.0
    # R40: read-only retrieval sources for Moshi-RAG and coding (voice_retrieval). Empty means none.
    retrieval_sources: list[dict[str, Any]] = field(default_factory=list)
    # A/B switch for the upstream Moshi-RAG reference LLM. False blocks reference generation and the
    # greeting seed in the q8 child (`HIVE_RETRIEVAL_ENABLED=0`). Default true keeps current behavior.
    retrieval_enabled: bool = True

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            if f.name == "mcp_timeout_s":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not (0 < value <= 600):
                    raise VoiceBotError("voice_bot config 'mcp_timeout_s' must be a number of seconds from 0 to 600")
                continue
            if f.name == "retrieval_sources":
                from hive_planner.voice_retrieval import RetrievalError, validate_sources

                try:
                    validate_sources(value)
                except RetrievalError as exc:
                    raise VoiceBotError(f"voice_bot config 'retrieval_sources': {exc}") from exc
                continue
            if f.name == "mcp_allowlist":
                if not isinstance(value, dict):
                    raise VoiceBotError("voice_bot config 'mcp_allowlist' must be an object of server to tool list")
                for server, tools in value.items():
                    if not isinstance(server, str) or not server.strip():
                        raise VoiceBotError("voice_bot config 'mcp_allowlist' server names must be non-empty strings")
                    if not isinstance(tools, list) or not tools or not all(
                        isinstance(t, str) and t.strip() for t in tools
                    ):
                        raise VoiceBotError(
                            f"voice_bot config 'mcp_allowlist.{server}' must be a non-empty list of tool names"
                        )
                continue
            if f.name == "moshi_rag_env":
                if value is None:
                    continue
                if not isinstance(value, dict):
                    raise VoiceBotError("voice_bot config 'moshi_rag_env' must be null or an object")
                unknown_env = sorted(set(value) - set(MOSHI_RAG_ENV_NAMES))
                if unknown_env:
                    raise VoiceBotError(f"voice_bot config 'moshi_rag_env' has unknown names: {', '.join(unknown_env)}")
                for name, item in value.items():
                    if not isinstance(item, str):
                        raise VoiceBotError(f"voice_bot config 'moshi_rag_env.{name}' must be a string")
                continue
            if f.name in MOSHI_Q8_KEYS or f.name in ENCODER_PATH_KEYS or f.name in PERSONAPLEX_KEYS or f.name == "personaplex_src":
                if value is not None and (not isinstance(value, str) or not value.strip()):
                    raise VoiceBotError(f"voice_bot config '{f.name}' must be null or a non-empty path string")
                continue
            if f.name in ("personaplex_text_prompt", "personaplex_voice_prompt"):
                if not isinstance(value, str):
                    raise VoiceBotError(f"voice_bot config '{f.name}' must be a string")
                continue
            if f.name == "speech_child":
                if value not in SPEECH_CHILDREN:
                    raise VoiceBotError("voice_bot config 'speech_child' must be one of: moshi_q8, personaplex")
                continue
            if f.name == "encoder_cuda_device":
                if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                    raise VoiceBotError("voice_bot config 'encoder_cuda_device' must be a GPU index of 1 or more")
                continue
            if f.name in (
                "edits_enabled", "audio_enabled", "moshi_autostart", "encoder_autostart", "llm_autostart", "retrieval_enabled"
            ):
                if not isinstance(value, bool):
                    raise VoiceBotError(f"voice_bot config '{f.name}' must be a boolean")
                continue
            if f.name == "voice_layer":
                if value not in VOICE_LAYERS:
                    raise VoiceBotError("voice_bot config 'voice_layer' must be one of: moshi, typed")
                continue
            if f.name == "moshi_url":
                if not isinstance(value, str) or not value.startswith(("ws://", "wss://")) or len(value) < 8:
                    raise VoiceBotError("voice_bot config 'moshi_url' must be a ws:// or wss:// URL")
                continue
            if f.name == "input_device":
                if value is not None and (not isinstance(value, str) or not value.strip()):
                    raise VoiceBotError("voice_bot config 'input_device' must be null or a non-empty string")
                continue
            if f.name == "gpu_index":
                if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
                    raise VoiceBotError("voice_bot config 'gpu_index' must be null or a GPU index of 0 or more")
                continue
            if f.name == "stt_provider":
                if value is not None and value not in PINNED_STT_PROVIDERS:
                    raise VoiceBotError(
                        f"voice_bot config 'stt_provider' must be null or one of: "
                        f"{', '.join(sorted(PINNED_STT_PROVIDERS))}"
                    )
                continue
            if value is None and f.name in _R24_FIELDS:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise VoiceBotError(f"voice_bot config '{f.name}' must be a positive integer")
        q8_set = [name for name in MOSHI_Q8_KEYS if getattr(self, name) is not None]
        if q8_set and len(q8_set) != len(MOSHI_Q8_KEYS):
            raise VoiceBotError(
                "voice_bot config moshi_q8_weights, moshi_mimi_weights, moshi_tokenizer, "
                "moshi_model_config must all be set together or all be null"
            )
        pp_set = [name for name in PERSONAPLEX_KEYS if getattr(self, name) is not None]
        if pp_set and len(pp_set) != len(PERSONAPLEX_KEYS):
            raise VoiceBotError(
                "voice_bot config personaplex_weights, personaplex_mimi, "
                "personaplex_tokenizer must all be set together or all be null"
            )
        if self.speech_child == "personaplex":
            if len(pp_set) != len(PERSONAPLEX_KEYS) or not self.personaplex_src:
                raise VoiceBotError(
                    "voice_bot config speech_child=personaplex requires personaplex_src and "
                    "personaplex_weights, personaplex_mimi, personaplex_tokenizer"
                )
        enc_set = [name for name in ENCODER_PATH_KEYS if getattr(self, name) is not None]
        if enc_set and len(enc_set) != len(ENCODER_PATH_KEYS):
            raise VoiceBotError(
                "voice_bot config encoder_config and encoder_weights must all be set together or all be null"
            )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VoiceBotConfig:
        allowed = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise VoiceBotError(f"unknown voice_bot config keys: {', '.join(unknown)}")
        return cls(**data)


DEFAULT_VOICE_BOT_CONFIG = VoiceBotConfig()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@dataclass
class CartridgeTrace:
    """Links a voice turn to the active HIVE cartridge and Rosetta context."""

    feature_id: str
    cartridge_id: str | None = None
    manifest_path: str = "cartridge/manifest.json"
    source_map_path: str = ""
    rosetta_hooks: tuple[str, ...] = ()
    spec_path: str = ""
    plan_path: str = ""
    tasks_path: str = ""
    source_excerpt_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "feature_id": self.feature_id,
            "cartridge_id": self.cartridge_id,
            "manifest_path": self.manifest_path,
            "source_map_path": self.source_map_path,
            "rosetta_hooks": list(self.rosetta_hooks),
            "spec_path": self.spec_path,
            "plan_path": self.plan_path,
            "tasks_path": self.tasks_path,
            "source_excerpt_ids": list(self.source_excerpt_ids),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CartridgeTrace:
        hooks = data.get("rosetta_hooks") or []
        if not isinstance(hooks, list):
            hooks = []
        excerpts = data.get("source_excerpt_ids") or []
        if not isinstance(excerpts, list):
            excerpts = []
        return cls(
            feature_id=str(data.get("feature_id") or ""),
            cartridge_id=data.get("cartridge_id"),
            manifest_path=str(data.get("manifest_path") or "cartridge/manifest.json"),
            source_map_path=str(data.get("source_map_path") or ""),
            rosetta_hooks=tuple(str(h) for h in hooks),
            spec_path=str(data.get("spec_path") or ""),
            plan_path=str(data.get("plan_path") or ""),
            tasks_path=str(data.get("tasks_path") or ""),
            source_excerpt_ids=tuple(str(item) for item in excerpts if str(item).strip()),
        )


@dataclass
class ContextSnapshot:
    workspace_root: str
    file_path: str
    selection_text: str
    document_version: int
    dirty: bool
    instruction: str
    snapshot_id: str = ""
    diagnostics: list[str] = field(default_factory=list)
    cartridge_trace: CartridgeTrace | None = None
    created_at: str = ""
    excluded: str = ""  # secret | binary | unsaved | ""
    truncated: bool = False
    file_content: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "snapshot_id": self.snapshot_id,
            "workspace_root": self.workspace_root,
            "file_path": self.file_path,
            "selection_text": self.selection_text,
            "file_content": self.file_content,
            "document_version": self.document_version,
            "dirty": self.dirty,
            "diagnostics": list(self.diagnostics),
            "instruction": self.instruction,
            "created_at": self.created_at or _utc_now(),
            "excluded": self.excluded,
            "truncated": self.truncated,
        }
        if self.cartridge_trace is not None:
            payload["cartridge_trace"] = self.cartridge_trace.to_dict()
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ContextSnapshot:
        trace_raw = data.get("cartridge_trace")
        trace = CartridgeTrace.from_dict(trace_raw) if isinstance(trace_raw, dict) else None
        diags = data.get("diagnostics") or []
        if not isinstance(diags, list):
            diags = []
        return cls(
            snapshot_id=str(data.get("snapshot_id") or ""),
            workspace_root=str(data.get("workspace_root") or ""),
            file_path=str(data.get("file_path") or ""),
            selection_text=str(data.get("selection_text") or ""),
            file_content=str(data.get("file_content") or ""),
            document_version=int(data.get("document_version") or 0),
            dirty=bool(data.get("dirty")),
            diagnostics=[str(d) for d in diags],
            instruction=str(data.get("instruction") or ""),
            cartridge_trace=trace,
            created_at=str(data.get("created_at") or ""),
            excluded=str(data.get("excluded") or ""),
            truncated=bool(data.get("truncated")),
        )


@dataclass
class TaskEvidence:
    written_result: str = ""
    spoken_update: str = ""
    tests_status: TestsStatus = "not_run"
    stop_reason: str = ""
    provider_turn_finished: bool = False
    # Write evidence (T032): ACP `diff` content from completed write tool calls.
    # Each item: {"path": str, "old_text": str, "new_text": str}.
    write_diffs: list[dict[str, str]] = field(default_factory=list)
    # U6: one entry per write-capable tool call (edit/delete/move, or any update carrying diff
    # content), keyed by toolCallId. A write counts even when it carries no diff content.
    write_events: list[str] = field(default_factory=list)
    # F3: one normalized row per ingested tool call, keyed by tool_call_id. `command` is redacted
    # and truncated before it is stored. Each item: {"tool_call_id", "kind", "command", "status"}.
    tool_calls: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskEvidence:
        status = data.get("tests_status", "not_run")
        if status not in ("not_run", "passed", "failed", "unknown"):
            status = "unknown"
        return cls(
            written_result=str(data.get("written_result") or ""),
            spoken_update=str(data.get("spoken_update") or ""),
            tests_status=status,
            stop_reason=str(data.get("stop_reason") or ""),
            provider_turn_finished=bool(data.get("provider_turn_finished")),
            write_diffs=[
                {"path": str(d.get("path") or ""), "old_text": str(d.get("old_text") or ""),
                 "new_text": str(d.get("new_text") or "")}
                for d in (data.get("write_diffs") or []) if isinstance(d, dict)
            ],
            write_events=[str(e) for e in (data.get("write_events") or [])],
            tool_calls=[
                {"tool_call_id": str(t.get("tool_call_id") or ""), "kind": str(t.get("kind") or ""),
                 "command": str(t.get("command") or ""), "status": str(t.get("status") or "")}
                for t in (data.get("tool_calls") or []) if isinstance(t, dict)
            ],
        )


@dataclass
class CodingTask:
    task_id: str
    voice_session_id: str
    context_snapshot_id: str
    state: CodingTaskState = "submitted"
    provider_session_id: str = ""
    provider_kind: str = ""
    evidence: TaskEvidence = field(default_factory=TaskEvidence)
    created_at: str = ""
    updated_at: str = ""
    client_request_id: str = ""  # submit dedupe key with session id (R18, R29)
    mode: str = "ask"
    instruction: str = ""
    file_path: str = ""
    reason: str = ""  # reason of the most recent transition
    transitions: list[dict[str, str]] = field(default_factory=list)  # R20 record (SC-011)
    events: list[dict[str, Any]] = field(default_factory=list)  # normalized R17 events
    raw_events: list[Any] = field(default_factory=list)  # raw provider payloads (R17)
    approval: dict[str, Any] | None = None  # current or last approval (R6)
    approvals: list[dict[str, Any]] = field(default_factory=list)  # history of approvals (R6)
    prior_state: str = ""  # last non-unknown state, for R26 reconnect

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "voice_session_id": self.voice_session_id,
            "context_snapshot_id": self.context_snapshot_id,
            "state": self.state,
            "provider_session_id": self.provider_session_id,
            "provider_kind": self.provider_kind,
            "evidence": self.evidence.to_dict(),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "client_request_id": self.client_request_id,
            "mode": self.mode,
            "instruction": self.instruction,
            "file_path": self.file_path,
            "reason": self.reason,
            "transitions": list(self.transitions),
            "events": list(self.events),
            "raw_events": list(self.raw_events),
            "approval": self.approval,
            "approvals": list(self.approvals),
            "prior_state": self.prior_state,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CodingTask:
        ev = data.get("evidence")
        evidence = TaskEvidence.from_dict(ev) if isinstance(ev, dict) else TaskEvidence()
        state = data.get("state", "submitted")
        if state not in CODING_TASK_STATES:
            state = "unknown"
        return cls(
            task_id=str(data.get("task_id") or ""),
            voice_session_id=str(data.get("voice_session_id") or ""),
            context_snapshot_id=str(data.get("context_snapshot_id") or ""),
            state=state,
            provider_session_id=str(data.get("provider_session_id") or ""),
            provider_kind=str(data.get("provider_kind") or ""),
            evidence=evidence,
            created_at=str(data.get("created_at") or ""),
            updated_at=str(data.get("updated_at") or ""),
            client_request_id=str(data.get("client_request_id") or ""),
            mode=str(data.get("mode") or "ask"),
            instruction=str(data.get("instruction") or ""),
            file_path=str(data.get("file_path") or ""),
            reason=str(data.get("reason") or ""),
            transitions=list(data.get("transitions") or []),
            events=list(data.get("events") or []),
            raw_events=list(data.get("raw_events") or []),
            approval=data.get("approval") if isinstance(data.get("approval"), dict) else None,
            approvals=list(data.get("approvals") or []),
            prior_state=str(data.get("prior_state") or ""),
        )


@dataclass
class VoiceSession:
    session_id: str
    state: VoiceSessionState = "idle"
    feature_id: str = ""
    cartridge_trace: CartridgeTrace | None = None
    provider_voice: str = ""
    started_at: str = ""
    ended_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "session_id": self.session_id,
            "state": self.state,
            "feature_id": self.feature_id,
            "provider_voice": self.provider_voice,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
        }
        if self.cartridge_trace is not None:
            payload["cartridge_trace"] = self.cartridge_trace.to_dict()
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VoiceSession:
        trace_raw = data.get("cartridge_trace")
        trace = CartridgeTrace.from_dict(trace_raw) if isinstance(trace_raw, dict) else None
        state = data.get("state", "idle")
        if state not in ("idle", "active", "interrupted", "ended"):
            state = "idle"
        return cls(
            session_id=str(data.get("session_id") or ""),
            state=state,
            feature_id=str(data.get("feature_id") or ""),
            cartridge_trace=trace,
            provider_voice=str(data.get("provider_voice") or ""),
            started_at=str(data.get("started_at") or ""),
            ended_at=str(data.get("ended_at") or ""),
        )


@dataclass
class VoiceBotState:
    schema_version: str = SCHEMA_VERSION
    voice_session: VoiceSession | None = None
    context_snapshots: dict[str, ContextSnapshot] = field(default_factory=dict)
    coding_tasks: dict[str, CodingTask] = field(default_factory=dict)
    # R5 queue entries: {queue_id, session_id, task_id, text, state, ...}. No task_id until dispatched.
    queue: list[dict[str, Any]] = field(default_factory=list)
    # R29 dedupe: "session_id|client_request_id" -> {"task_id": ..., "queue_id": ...}
    dedupe: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Editor adapter commands (R18 navigate_to / show_diff). Queued until the extension acks.
    editor_actions: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "voice_session": self.voice_session.to_dict() if self.voice_session else None,
            "context_snapshots": {
                k: v.to_dict() for k, v in self.context_snapshots.items()
            },
            "coding_tasks": {k: v.to_dict() for k, v in self.coding_tasks.items()},
            "queue": list(self.queue),
            "dedupe": dict(self.dedupe),
            "editor_actions": list(self.editor_actions),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VoiceBotState:
        vs_raw = data.get("voice_session")
        voice_session = VoiceSession.from_dict(vs_raw) if isinstance(vs_raw, dict) else None
        snaps_raw = data.get("context_snapshots") or {}
        tasks_raw = data.get("coding_tasks") or {}
        snapshots: dict[str, ContextSnapshot] = {}
        tasks: dict[str, CodingTask] = {}
        if isinstance(snaps_raw, dict):
            for key, val in snaps_raw.items():
                if isinstance(val, dict):
                    snapshots[str(key)] = ContextSnapshot.from_dict(val)
        if isinstance(tasks_raw, dict):
            for key, val in tasks_raw.items():
                if isinstance(val, dict):
                    tasks[str(key)] = CodingTask.from_dict(val)
        version = str(data.get("schema_version") or SCHEMA_VERSION)
        queue_raw = data.get("queue") or []
        dedupe_raw = data.get("dedupe") or {}
        editor_raw = data.get("editor_actions") or []
        return cls(
            schema_version=version,
            voice_session=voice_session,
            context_snapshots=snapshots,
            coding_tasks=tasks,
            queue=[q for q in queue_raw if isinstance(q, dict)] if isinstance(queue_raw, list) else [],
            dedupe=dict(dedupe_raw) if isinstance(dedupe_raw, dict) else {},
            editor_actions=[row for row in editor_raw if isinstance(row, dict)] if isinstance(editor_raw, list) else [],
        )


def voice_bot_state_path(paths: RepoPaths) -> Path:
    return paths.root / VOICE_BOT_DIR / STATE_FILE


def voice_bot_config_path(paths: RepoPaths) -> Path:
    return paths.root / VOICE_BOT_DIR / CONFIG_FILE


def resolve_voice_bot_config_root(start: Path) -> Path:
    """Use *start* when it has config.json; else walk parents for a Hive checkout copy.

    Portable `default_hive_root()` is `dist/HivePlannerPortable`, which does not ship
    operator `.hive/voice-bot/config.json`. The checkout one level or two up is the
    file the mic must read (2026-11-17: Hive checkout, else R21 defaults).
    """
    cur = Path(start).resolve()
    if voice_bot_config_path(RepoPaths(root=cur)).is_file():
        return cur
    for _ in range(6):
        parent = cur.parent
        if parent == cur:
            break
        if voice_bot_config_path(RepoPaths(root=parent)).is_file():
            return parent
        cur = parent
    return Path(start).resolve()


def voice_bot_config_search_root(start: Path | None) -> Path | None:
    """Directory that actually has `.hive/voice-bot/config.json`.

    Prefer *start* (and its parents, portable walk). If that tree has no file, use the
    Hive checkout via `default_hive_root()` so Listen/MCP/status match PersonaPlex.
    """
    from hive_planner.runtime_paths import default_hive_root

    if start is not None:
        walked = resolve_voice_bot_config_root(Path(start))
        if voice_bot_config_path(RepoPaths(root=walked)).is_file():
            return walked
    hive = default_hive_root()
    if hive.is_dir():
        walked = resolve_voice_bot_config_root(hive)
        if voice_bot_config_path(RepoPaths(root=walked)).is_file():
            return walked
    return None


def load_voice_bot_config_for_speech(paths: RepoPaths | None = None) -> VoiceBotConfig:
    """Same file Listen uses: project voice config, else Hive checkout, else R21 defaults."""
    start = paths.root if paths is not None else None
    root = voice_bot_config_search_root(start)
    if root is None:
        return DEFAULT_VOICE_BOT_CONFIG
    return load_voice_bot_config(RepoPaths(root=root))


def load_voice_bot_config(paths: RepoPaths) -> VoiceBotConfig:
    """Load `.hive/voice-bot/config.json` overrides; missing file means R21 defaults."""
    path = voice_bot_config_path(paths)
    if not path.is_file():
        return DEFAULT_VOICE_BOT_CONFIG
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise VoiceBotError(f"Could not read voice-bot config: {exc}") from exc
    if not isinstance(data, dict):
        raise VoiceBotError("voice-bot config must be a JSON object")
    return VoiceBotConfig.from_dict(data)


def save_voice_bot_config(paths: RepoPaths, config: VoiceBotConfig) -> Path:
    """Write the full config to `.hive/voice-bot/config.json`; `load_voice_bot_config` reads it back."""
    path = voice_bot_config_path(paths)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(config), indent=2) + "\n", encoding="utf-8")
    return path


def _file_path_is_not_relative(file_path: str) -> bool:
    """D9: True for NUL bytes, UNC, root-anchored, drive-letter, or drive-relative paths."""
    if "\x00" in file_path:
        return True
    norm = file_path.replace("\\", "/")
    if norm.startswith("/"):
        return True
    win = PureWindowsPath(file_path)
    return bool(win.drive or win.root or PurePosixPath(norm).is_absolute())


def validate_context_snapshot(
    snapshot: ContextSnapshot,
    config: VoiceBotConfig | None = None,
) -> None:
    cfg = config or DEFAULT_VOICE_BOT_CONFIG
    if not snapshot.workspace_root.strip():
        raise VoiceBotError("workspace_root is required")
    if not snapshot.instruction.strip():
        raise VoiceBotError("instruction is required")
    if len(snapshot.instruction) > cfg.instruction_max_chars:
        raise VoiceBotError("instruction exceeds configured limit")
    # Refuse only a real ".." path segment. A substring check also rejected legal names like "a..b.py".
    if ".." in snapshot.file_path.replace("\\", "/").split("/"):
        raise VoiceBotError("file_path must stay inside the workspace")
    # D9: the contract is a workspace-relative path. NUL, UNC, root-anchored, and drive paths escape it.
    if _file_path_is_not_relative(snapshot.file_path):
        raise VoiceBotError("file_path must stay inside the workspace")
    if len(snapshot.selection_text.encode("utf-8")) > cfg.snapshot_max_bytes:
        raise VoiceBotError("selection_text exceeds configured limit")
    if len(snapshot.file_content.encode("utf-8")) > cfg.snapshot_max_bytes:
        raise VoiceBotError("file_content exceeds configured limit")


def g6_register_pass(paths: RepoPaths) -> bool:
    """True only when the G6 evidence-register result cell is pass (R33)."""
    path = evidence_register_path(paths)
    if not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    for line in text.splitlines():
        if not line.startswith("| G6 |"):
            continue
        cells = line.split("|")
        if len(cells) < 6:
            return False
        cell = cells[5].strip().strip("*").casefold()
        return cell == "pass"
    return False


def edits_enabled(paths: RepoPaths | None = None) -> bool:
    """R33: G6 register pass and config edits_enabled true. Missing either stays off (T015)."""
    if paths is None:
        return False
    cfg = load_voice_bot_config(paths)
    return bool(cfg.edits_enabled) and g6_register_pass(paths)


def hybrid_speech_path(config: VoiceBotConfig | None = None) -> str:
    """T013 / T042: `typed_instruction` unless config `stt_provider` names a pinned provider
    AND the pinned model can run here (no false `stt` claim when transcription cannot happen)."""
    if config is None or not config.stt_provider:
        return "typed_instruction"
    from hive_planner.voice_stt import resolve_pinned_model_dir  # lazy: optional dependency

    if resolve_pinned_model_dir() is None:
        return "typed_instruction"
    return "stt"


def native_chat_path() -> str:
    """T028 / R19: labeled ACP coding session until all four G1 questions pass on a pinned native API."""
    return NATIVE_CHAT_PATH


def _module_installed(name: str) -> bool:
    """True when this Python already has the module (from `. [voice]` or a prior install)."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False


def agent_install_command() -> str:
    return AGENT_INSTALL_WIN32 if sys.platform == "win32" else AGENT_INSTALL_UNIX


def voice_runtime_plan(paths: RepoPaths | None = None) -> dict[str, Any]:
    """What a self-contained Voice_Bot deploy must install (R30). Does not run pip."""
    agent = resolve_cursor_agent_cli()
    pip_items = []
    for pypi_name in VOICE_STACK_PYPI:
        module = VOICE_STACK_MODULES[pypi_name]
        present = _module_installed(module)
        pip_items.append(
            {
                "package": pypi_name,
                "module": module,
                "installed": present,
                "action": "skip" if present else "pip_install",
            }
        )
    agent_present = bool(agent.get("available"))
    return {
        "extra": VOICE_EXTRA_NAME,
        "pip_install": f'py -3.11 -m pip install -e ".[{VOICE_EXTRA_NAME}]"',
        "packages": pip_items,
        "cursor_agent_cli": {
            "installed": agent_present,
            "path": agent.get("path"),
            "version": agent.get("version"),
            "action": "skip" if agent_present else "official_installer",
            "command": agent_install_command(),
        },
        "speech_path": hybrid_speech_path(_speech_config(paths)),
        "native_chat_path": native_chat_path(),
    }


def _speech_config(paths: RepoPaths | None) -> VoiceBotConfig | None:
    return load_voice_bot_config(paths) if paths is not None else None


def ensure_voice_runtime(*, install: bool = False, install_agent: bool = False) -> dict[str, Any]:
    """Install the Hive voice extra into this Python. Optionally run the official Cursor CLI installer.

    Dry-run (`install=False`) is the default. `--install` runs pip for missing Moshi/Pipecat only.
    Moshi still does not pin STT until G3 evidence exists; typed path stays until then.
    """
    plan = voice_runtime_plan()
    results: list[dict[str, Any]] = []
    if install:
        missing = [row["package"] for row in plan["packages"] if row["action"] == "pip_install"]
        if missing:
            cmd = [sys.executable, "-m", "pip", "install", *missing]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            plan = voice_runtime_plan()
            still_missing = [
                row["package"]
                for row in plan["packages"]
                if row["package"] in missing and not row["installed"]
            ]
            results.append(
                {
                    "step": "pip_install",
                    "packages": missing,
                    "ok": proc.returncode == 0 and not still_missing,
                    "returncode": proc.returncode,
                    "still_missing": still_missing,
                }
            )
        else:
            results.append({"step": "pip_install", "packages": [], "ok": True, "returncode": 0})
        if install_agent and plan["cursor_agent_cli"]["action"] == "official_installer":
            if sys.platform == "win32":
                agent_cmd = ["powershell", "-NoProfile", "-Command", AGENT_INSTALL_WIN32]
            else:
                agent_cmd = ["bash", "-lc", AGENT_INSTALL_UNIX]
            proc = subprocess.run(agent_cmd, capture_output=True, text=True, check=False)
            results.append(
                {
                    "step": "agent_install",
                    "ok": proc.returncode == 0,
                    "returncode": proc.returncode,
                }
            )
            plan = voice_runtime_plan()
    overall_ok = all(step.get("ok", True) for step in results) if install else True
    return {"ok": overall_ok, "installed": install, "plan": plan, "steps": results}


VOICE_EDITOR_EXTENSION_DIR = Path("extensions") / "hive-voice-bot"
VOICE_EDITOR_EXTENSION_ID = "hive-planner.hive-voice-bot"
VOICE_INSTALL_SCRIPT_NAME = "install-voice-bot.ps1"
VOICE_INSTALL_COMMAND = f".\\{VOICE_INSTALL_SCRIPT_NAME}"
_VSIX_EXTRA_MIME = {
    "json": "application/json",
    "js": "application/javascript",
    "md": "text/markdown",
    "txt": "text/plain",
    "vsixmanifest": "text/xml",
}

_VOICE_INSTALL_PS1 = """# Installs the HIVE Voice_Bot editor adapter (the VSIX next to this script) into VS Code or another IDE.
[CmdletBinding()]
param(
    [string]$Cli = ""
)
$ErrorActionPreference = "Stop"
$vsix = Get-ChildItem -Path $PSScriptRoot -Filter "hive-voice-bot-*.vsix" |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $vsix) {
    Write-Error "No hive-voice-bot-*.vsix next to this script. Rebuild the pack: py -3.11 -m hive_planner voice-bot pack"
    exit 1
}
$candidates = if ($Cli) { @($Cli) } else { @("code", "cursor") }
$used = $null
foreach ($name in $candidates) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    Write-Host "Installing $($vsix.Name) with $name ..."
    & $cmd.Source --install-extension $vsix.FullName --force
    if ($LASTEXITCODE -ne 0) {
        Write-Error "$name --install-extension failed with exit code $LASTEXITCODE"
        exit $LASTEXITCODE
    }
    $used = $name
    break
}
if (-not $used) {
    Write-Error "Neither 'code' nor 'cursor' is on PATH. Open VS Code or your IDE, run 'Shell Command: Install code command in PATH', then re-run this script (or pass -Cli <path>)."
    exit 1
}
Write-Host "Installed __EXTENSION_ID__ via $used."
Write-Host "Python side is separate: see INSTALL.md (pip install -e '.[voice]', then voice-bot ensure-runtime --install)."
""".replace("__EXTENSION_ID__", VOICE_EDITOR_EXTENSION_ID)


def _editor_extension_files(ext_dir: Path) -> list[Path]:
    """Files that ship in the VSIX: package manifest, docs if present, and src/. Tests are excluded."""
    files = [ext_dir / name for name in ("package.json", "README.md", "CHANGELOG.md", "LICENSE", "LICENSE.txt")]
    files = [p for p in files if p.is_file()]
    src = ext_dir / "src"
    if src.is_dir():
        files.extend(sorted(p for p in src.rglob("*") if p.is_file()))
    return files


def build_editor_vsix(ext_dir: Path, out_dir: Path) -> Path | None:
    """Pack the editor adapter as a VSIX (zip) without npm, so a build host needs only Python (R30, T045).

    Returns None when `ext_dir` has no package.json. The VSIX layout is the one VS Code and Cursor
    install: `extension.vsixmanifest`, `[Content_Types].xml`, and `extension/...`.
    """
    from xml.sax.saxutils import escape

    pkg_path = ext_dir / "package.json"
    if not pkg_path.is_file():
        return None
    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    name = str(pkg["name"])
    version = str(pkg["version"])
    publisher = str(pkg.get("publisher") or "hive-planner")
    display = escape(str(pkg.get("displayName") or name))
    description = escape(str(pkg.get("description") or ""))
    engine = escape(str((pkg.get("engines") or {}).get("vscode") or "*"))
    files = _editor_extension_files(ext_dir)
    manifest = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<PackageManifest Version="2.0.0" '
        'xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">\n'
        "  <Metadata>\n"
        f'    <Identity Language="en-US" Id="{escape(name)}" Version="{escape(version)}" Publisher="{escape(publisher)}" />\n'
        f"    <DisplayName>{display}</DisplayName>\n"
        f"    <Description xml:space=\"preserve\">{description}</Description>\n"
        "    <Categories>Other</Categories>\n"
        "    <Properties>\n"
        f'      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{engine}" />\n'
        "    </Properties>\n"
        "  </Metadata>\n"
        '  <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code" /></Installation>\n'
        "  <Dependencies />\n"
        '  <Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true" /></Assets>\n'
        "</PackageManifest>\n"
    )
    suffixes = {"vsixmanifest"} | {p.suffix.lstrip(".").lower() for p in files}
    defaults = "".join(
        f'<Default Extension="{ext}" ContentType="{_VSIX_EXTRA_MIME.get(ext, "application/octet-stream")}" />'
        for ext in sorted(suffixes)
        if ext
    )
    content_types = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        f"{defaults}</Types>\n"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob(f"{name}-*.vsix"):
        stale.unlink()
    vsix = out_dir / f"{name}-{version}.vsix"
    with zipfile.ZipFile(vsix, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("extension.vsixmanifest", manifest)
        for f in files:
            zf.write(f, f"extension/{f.relative_to(ext_dir).as_posix()}")
    return vsix


def _offline_pip_command(wheels_dir: Path) -> str:
    """Offline install from the pack wheels. The wheels hold only VOICE_STACK_PYPI, so no `[voice]` extra here.

    `[voice]` also pins faster-whisper and ctranslate2 (STT). Those are not in the pack, and `--no-index`
    would fail to resolve them, so the offline path installs the Moshi/Pipecat wheels and Hive core only.
    """
    names = " ".join(VOICE_STACK_PYPI)
    return (
        f'py -3.11 -m pip install --no-index --find-links "{wheels_dir}" {names}; '
        'py -3.11 -m pip install --no-index -e "."'
    )


def _voice_pack_install_md(
    repo_root: Path,
    output_dir: Path,
    *,
    wheels: bool,
    vsix_name: str | None = None,
) -> str:
    try:
        rel_pack = str(output_dir.relative_to(repo_root.resolve()))
    except ValueError:
        rel_pack = str(output_dir)
    offline = _offline_pip_command(output_dir / "wheels") if wheels else ""
    if vsix_name:
        editor_lines = [
            f"Run from this pack folder (PowerShell). The script installs `{vsix_name}` with `code`, or `cursor` if `code` is not on PATH:",
            "",
            "```text",
            f"powershell -ExecutionPolicy Bypass -File {VOICE_INSTALL_COMMAND}",
            "```",
            "",
            "Choose the CLI explicitly with `-Cli cursor` (or `-Cli code`). Manual fallback:",
            f"`code --install-extension \"{output_dir / vsix_name}\" --force`.",
        ]
    else:
        editor_lines = [
            "This pack has **no VSIX**: the editor extension source was not found when the pack was built.",
            "Rebuild the pack on a Hive checkout that contains `extensions/hive-voice-bot/`, then re-run the script.",
        ]
    lines = [
        "# Voice_Bot deploy pack (R30)",
        "",
        "Copy the Hive Code Planner repo **and** this pack folder to the target machine.",
        "",
        "## 1. Editor adapter (one scripted step)",
        "",
        *editor_lines,
        "",
        "## 2. Python runtime — online target (PyPI reachable)",
        "",
        "```text",
        "cd <hive-repo>",
        f'py -3.11 -m pip install -e ".[{VOICE_EXTRA_NAME}]"',
        "py -3.11 -m hive_planner voice-bot ensure-runtime --install",
        "py -3.11 -m hive_planner voice-bot ensure-runtime --install --install-agent",
        "```",
        "",
        "**Order matters.** The `pip install -e` line installs Hive plus the whole `[voice]` extra, which includes STT pins. "
        "`ensure-runtime --install` then adds only what is still missing: `moshi` and `pipecat-ai` (the speech path). "
        "`--install-agent` adds the `agent` CLI.",
        "",
        "**STT is optional.** `[voice]` pins `faster-whisper==1.2.1` and `ctranslate2==4.9.0`, but `ensure-runtime` "
        "does not install them. STT runs only when `stt_provider` is set in config (default off). "
        "To enable it on a host that installed without `[voice]`, run: "
        '`py -3.11 -m pip install "faster-whisper==1.2.1" "ctranslate2==4.9.0"`.',
        "",
    ]
    if wheels:
        lines.extend(
            [
                "## 3. Python runtime — offline target (wheels included)",
                "",
                "```text",
                "cd <hive-repo>",
                offline,
                "py -3.11 -m hive_planner voice-bot ensure-runtime",
                "```",
                "",
                "`ensure-runtime` without `--install` only reports missing pieces when wheels already satisfied pip.",
                "",
                "**Offline limitation:** the wheels folder holds only `moshi` and `pipecat-ai` (and their deps). "
                "It has no `faster-whisper` or `ctranslate2`, so offline STT is unavailable unless you add those "
                "wheels separately. Speech stays on the typed path until then.",
                "",
            ]
        )
    lines.extend(
        [
            "## 4. Config (safe default)",
            "",
            "Copy `.hive/voice-bot/config.json.example` to `.hive/voice-bot/config.json` on the target host.",
            "Keep `edits_enabled` false unless the operator enables edits after the G6 register pass.",
            "Never copy a live `bridge-token` or a config with `edits_enabled: true` into the pack or git.",
            "",
            f"Pack folder: `{rel_pack}`",
            "",
            "The `agent` CLI is not a PyPI wheel; use `ensure-runtime --install --install-agent` on first setup.",
            "Editor adapter: step 1 above (`install-voice-bot.ps1` installs the VSIX in this folder).",
        ]
    )
    return "\n".join(lines) + "\n"


def build_voice_deploy_pack(
    repo_root: Path,
    output_dir: Path | None = None,
    *,
    download_wheels: bool = False,
    extension_dir: Path | None = None,
) -> dict[str, Any]:
    """Write a portable Voice_Bot pack for other machines (R30).

    The pack holds the manifest, the install doc, the editor VSIX (T045), and `install-voice-bot.ps1`.
    """
    from hive_planner import __version__ as hive_version

    root = repo_root.resolve()
    out = (output_dir or (root / VOICE_DEPLOY_PACK_DIR)).resolve()
    out.mkdir(parents=True, exist_ok=True)
    plan = voice_runtime_plan()
    wheels_dir = out / "wheels"
    steps: list[dict[str, Any]] = []

    req_path = out / "requirements-voice.txt"
    req_path.write_text("\n".join(VOICE_STACK_PYPI) + "\n", encoding="utf-8")

    ext_src = (extension_dir or (root / VOICE_EDITOR_EXTENSION_DIR)).resolve()
    vsix_path = build_editor_vsix(ext_src, out)
    vsix_name = vsix_path.name if vsix_path else None
    steps.append({"step": "editor_vsix", "source": str(ext_src), "ok": vsix_path is not None, "vsix": vsix_name})
    script_path = out / VOICE_INSTALL_SCRIPT_NAME
    script_path.write_text(_VOICE_INSTALL_PS1, encoding="utf-8")

    if download_wheels:
        wheels_dir.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, "-m", "pip", "download", "-d", str(wheels_dir), *VOICE_STACK_PYPI]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        steps.append(
            {
                "step": "pip_download",
                "packages": list(VOICE_STACK_PYPI),
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
            }
        )
        if proc.returncode != 0:
            return {
                "ok": False,
                "output_dir": str(out),
                "steps": steps,
                "stderr": (proc.stderr or "")[-2000:],
            }

    wheel_names = sorted(p.name for p in wheels_dir.glob("*")) if wheels_dir.is_dir() else []
    offline_cmd = _offline_pip_command(wheels_dir) if wheel_names else None
    manifest: dict[str, Any] = {
        "schema": VOICE_DEPLOY_PACK_SCHEMA,
        "hive_planner_version": hive_version,
        "repo_root_hint": str(root),
        "extra": VOICE_EXTRA_NAME,
        "packages": list(VOICE_STACK_PYPI),
        "runtime_plan": plan,
        "wheels": wheel_names,
        "target_install": {
            "online_pip": plan["pip_install"],
            "offline_pip": offline_cmd,
            "ensure_runtime": "py -3.11 -m hive_planner voice-bot ensure-runtime --install",
            "ensure_agent": "py -3.11 -m hive_planner voice-bot ensure-runtime --install --install-agent",
        },
        "pack_command": "py -3.11 -m hive_planner voice-bot pack --download-wheels",
    }
    manifest["target_install"]["editor_install"] = f"powershell -ExecutionPolicy Bypass -File {VOICE_INSTALL_COMMAND}"
    manifest["editor"] = {
        "extension_id": VOICE_EDITOR_EXTENSION_ID,
        "vsix": vsix_name,
        "install_script": VOICE_INSTALL_SCRIPT_NAME,
    }
    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    install_path = out / "INSTALL.md"
    install_path.write_text(
        _voice_pack_install_md(root, out, wheels=bool(wheel_names), vsix_name=vsix_name),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "output_dir": str(out),
        "manifest": str(manifest_path),
        "install_doc": str(install_path),
        "requirements": str(req_path),
        "editor_vsix": str(vsix_path) if vsix_path else None,
        "install_script": str(script_path),
        "wheels_dir": str(wheels_dir) if wheel_names else None,
        "wheel_count": len(wheel_names),
        "download_wheels": download_wheels,
        "steps": steps,
    }


def probe_optional_voice_providers() -> dict[str, Any]:
    """Report declared voice-stack packages and whether this deploy already installed them (R30)."""
    plan = voice_runtime_plan()
    moshi = next(row for row in plan["packages"] if row["package"] == "moshi")
    pipecat = next(row for row in plan["packages"] if row["package"] == "pipecat-ai")
    agent = plan["cursor_agent_cli"]
    return {
        "hive_ships_these": True,
        "extra": VOICE_EXTRA_NAME,
        "speech_path": plan["speech_path"],
        "moshi": {"declared": True, "installed": moshi["installed"], "source": "hive_voice_extra"},
        "pipecat": {"declared": True, "installed": pipecat["installed"], "source": "hive_voice_extra"},
        "cursor_agent_cli": {
            "declared": True,
            "installed": agent["installed"],
            "path": agent["path"],
            "version": agent["version"],
            "source": "hive_voice_ensure_runtime",
            "command": agent["command"],
        },
    }


def latency_meets_target(elapsed_ms: int, target_ms: int | None) -> bool:
    """R24: a missing target is not a product claim. A set target must change this check."""
    if target_ms is None:
        return True
    return elapsed_ms <= target_ms


def rss_meets_target(measured_mb: float, target_mb: int | None) -> bool:
    """R24 / AC20: a missing target is not a product claim. A set target must change this check."""
    if target_mb is None:
        return True
    return measured_mb <= target_mb


def event_delta_ms(events: list[dict[str, Any]], start_name: str, end_name: str) -> int | None:
    """Elapsed milliseconds between two named task events, or None if either is missing."""
    start_at = next((e.get("at") for e in events if e.get("name") == start_name), None)
    end_at = next((e.get("at") for e in events if e.get("name") == end_name), None)
    if not start_at or not end_at:
        return None
    try:
        start = datetime.fromisoformat(str(start_at).replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(end_at).replace("Z", "+00:00"))
    except ValueError:
        return None
    return max(0, int((end - start).total_seconds() * 1000))


def buffers_match(snapshot: ContextSnapshot, live_version: int, live_dirty: bool) -> bool:
    # Compare values, not identity: a dirty flag read from JSON or a host payload may not be the
    # bool singleton, and `is` would then report a false stale buffer.
    return int(snapshot.document_version) == int(live_version) and bool(snapshot.dirty) == bool(live_dirty)


def same_workspace(value: str, root: Path) -> bool:
    """True when `value` and `root` are the same directory after realpath and case fold (R23)."""
    return os.path.normcase(os.path.realpath(value)) == os.path.normcase(os.path.realpath(root))


def _basename(file_path: str) -> str:
    return Path(str(file_path).replace("\\", "/")).name


def secret_filename(file_path: str) -> bool:
    name = _basename(file_path)
    return any(fnmatch.fnmatch(name, glob) for glob in _SECRET_NAME_GLOBS)


def secret_content(text: str) -> bool:
    return any(pat.search(text or "") for pat in _SECRET_CONTENT)


def _clear_snapshot_payload(snapshot: ContextSnapshot) -> None:
    snapshot.selection_text = ""
    snapshot.file_content = ""


def _is_hive_internal(file_path: str) -> bool:
    """D10: any `.hive` segment counts, not only the first. Payloads from there are never sent."""
    parts = [p for p in str(file_path).replace("\\", "/").split("/") if p and p != "."]
    return any(p.casefold() == ".hive" for p in parts)


def apply_snapshot_exclusions(snapshot: ContextSnapshot, *, content: str | None = None) -> ContextSnapshot:
    """Clear payload and set `excluded` (R2, R28). Never send secret, binary, or unsaved bytes."""
    if snapshot.excluded:
        _clear_snapshot_payload(snapshot)
        return snapshot
    # `.hive/` holds the bridge token and config latch. Editor payloads from there are secret.
    if _is_hive_internal(snapshot.file_path):
        snapshot.excluded = "secret"
        _clear_snapshot_payload(snapshot)
        return snapshot
    text = snapshot.selection_text if content is None else content
    blob = "\n".join(part for part in (text, snapshot.file_content, content or "") if part)
    if snapshot.dirty:
        snapshot.excluded = "unsaved"
        _clear_snapshot_payload(snapshot)
        return snapshot
    if "\x00" in blob:
        snapshot.excluded = "binary"
        _clear_snapshot_payload(snapshot)
        return snapshot
    if secret_filename(snapshot.file_path) or secret_content(blob):
        snapshot.excluded = "secret"
        _clear_snapshot_payload(snapshot)
        return snapshot
    return snapshot


def map_editor_snapshot(editor: dict[str, Any], *, instruction: str, workspace_root: str) -> ContextSnapshot:
    """Map the T007 editor object onto HIVE `ContextSnapshot.selection_text` (T008, R2)."""
    selection = editor.get("selection")
    text = ""
    truncated = False
    if isinstance(selection, dict):
        text = str(selection.get("text") or "")
        truncated = bool(selection.get("truncated"))
    elif isinstance(selection, str):
        text = selection
    diags_raw = editor.get("diagnostics") or []
    diags: list[str] = []
    if isinstance(diags_raw, list):
        for item in diags_raw:
            if isinstance(item, dict):
                diags.append(f"{item.get('severity', '')}: {item.get('message', '')}".strip(": "))
            else:
                diags.append(str(item))
    file_path = str(editor.get("file") or "")
    reason = str(editor.get("reason") or "")
    if reason in ("no_active_file", "no_workspace", "path_outside_workspace"):
        file_path = ""
    file_content = str(editor.get("file_content") or "")
    if reason == "path_outside_workspace":
        text = ""
        file_content = ""
        truncated = False
    truncated = truncated or bool(editor.get("file_truncated")) or bool(editor.get("diagnostics_truncated"))
    snap = ContextSnapshot(
        workspace_root=workspace_root,
        file_path=file_path,
        selection_text=text,
        file_content=file_content,
        document_version=int(editor.get("document_version") or 0),
        dirty=bool(editor.get("dirty")),
        instruction=instruction,
        diagnostics=diags,
        truncated=truncated,
    )
    return apply_snapshot_exclusions(snap)


class VoiceAdapter:
    """Replaceable speech adapter. HIVE contracts do not depend on the concrete class (R11)."""

    name = "base"
    cancel_on_interruption = False

    def transcribe(self, audio: bytes) -> str:
        raise VoiceBotError("stt_unavailable")

    def speak(self, text: str, *, evidence: bool = False) -> dict[str, Any]:
        """Play or record a spoken update. Typed path must not emit audio (R32).

        `evidence=True` marks text built from R8/R14 evidence. Only that text may be synthesized.
        """
        raise VoiceBotError("tts_unavailable")


class TypedInstructionAdapter(VoiceAdapter):
    name = "typed"

    def transcribe(self, audio: bytes) -> str:
        raise VoiceBotError("stt_unavailable")

    def speak(self, text: str, *, evidence: bool = False) -> dict[str, Any]:
        return {"played": False, "audio": False, "text": str(text or ""), "path": "typed"}


class SecondStubAdapter(VoiceAdapter):
    name = "stub2"

    def transcribe(self, audio: bytes) -> str:
        raise VoiceBotError("stt_unavailable")

    def speak(self, text: str, *, evidence: bool = False) -> dict[str, Any]:
        return {"played": False, "audio": False, "text": str(text or ""), "path": "stub2"}


class PipecatVoiceAdapter(VoiceAdapter):
    """Pipecat-backed playback. Coding cancel stays independent of interruption (R13, R32)."""

    name = "pipecat"
    cancel_on_interruption = False

    def speak(self, text: str, *, evidence: bool = False) -> dict[str, Any]:
        """Synthesize with the Pipecat TTS service and play it (R32). Raises VoiceBotError on failure.

        Empty text plays nothing. Text without `evidence=True` (canned status lines, prompts) is
        recorded as no-audio and never reaches the synthesizer (R14, R32). A failed synth or playback
        raises so the caller falls back to the typed path; it never reports `played: true` without
        audio having started.
        """
        if not _module_installed("pipecat"):
            raise VoiceBotError("pipecat_unavailable")
        clean = str(text or "")
        base = {
            "text": clean,
            "path": "pipecat",
            "engine": "sapi",
            "cancel_on_interruption": self.cancel_on_interruption,
        }
        if not clean.strip():
            return {**base, "played": False, "audio": False}
        if not evidence:
            return {**base, "played": False, "audio": False, "reason": "not_evidence"}
        from hive_planner.voice_tts import speak_via_pipecat  # lazy: keeps voice_bot import-light

        return {**base, **speak_via_pipecat(clean), "audio": True}


def speech_out_adapter(config: VoiceBotConfig | None = None) -> VoiceAdapter:
    """Speech-out adapter for HIVE text (OD-2, R36). Chosen from config `audio_enabled`.

    Default (absent or false) is the typed no-audio adapter. Audio-enabled picks the Pipecat
    adapter only when Pipecat is importable; otherwise it stays typed (no silent failure).
    """
    cfg = config or DEFAULT_VOICE_BOT_CONFIG
    if cfg.audio_enabled and _module_installed("pipecat"):
        return PipecatVoiceAdapter()
    return TypedInstructionAdapter()


def speech_adapter(config: VoiceBotConfig | None = None) -> VoiceAdapter:
    """Runtime speak/listen adapter. Config `voice_layer` picks Moshi (R36 default) or typed.

    `voice_layer` "moshi" returns `MoshiVoiceAdapter`, which owns the listen layer and delegates
    `speak()` to `speech_out_adapter`. No socket is opened here; the handshake is checked by
    `moshi_listen_gate` before a spoken turn (T053).
    """
    cfg = config or DEFAULT_VOICE_BOT_CONFIG
    if cfg.voice_layer == "moshi":
        from hive_planner.voice_moshi import MoshiVoiceAdapter  # lazy: keeps voice_bot import-light
        from hive_planner.voice_moshi_server import moshi_session_url

        return MoshiVoiceAdapter(speech_out=speech_out_adapter(cfg), url=moshi_session_url(cfg.moshi_url, cfg))
    return speech_out_adapter(cfg)


def pipecat_cancel_on_interruption() -> bool | None:
    """R13 equivalent. None when Pipecat is not importable; False when the adapter is used."""
    if not _module_installed("pipecat"):
        return None
    return PipecatVoiceAdapter.cancel_on_interruption


def adapter_contract_names() -> tuple[str, ...]:
    return ("session", "task", "permission", "evidence")


def grounded_spoken_update(evidence: TaskEvidence) -> str:
    """Return spoken_update only when it is backed by recorded evidence."""
    if not evidence.spoken_update.strip():
        return ""
    if evidence.provider_turn_finished and not evidence.written_result.strip():
        return ""
    if evidence.tests_status == "not_run" and "passed" in evidence.spoken_update.lower():
        return ""
    return evidence.spoken_update.strip()


def load_source_excerpt_ids(paths: RepoPaths) -> tuple[str, ...]:
    """Ids from `cartridge/mappings/source-map.json` (R2). Missing map → empty, never invented."""
    source_map = paths.cartridge / "mappings" / "source-map.json"
    if not source_map.is_file():
        return ()
    try:
        data = json.loads(source_map.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ()
    rows = data.get("mappings") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return ()
    ids: list[str] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        layer = str(row.get("layer") or "source").strip()
        cartridge = str(row.get("cartridge") or "").strip()
        if not cartridge:
            continue
        excerpt_id = f"{layer}:{cartridge}"
        if excerpt_id in seen:
            continue
        seen.add(excerpt_id)
        ids.append(excerpt_id)
    return tuple(ids)


_PLANNING_MARKERS: tuple[tuple[str, str], ...] = (
    ("acceptance criteria", "acceptance"),
    ("current spec", "spec"),
    ("active spec", "spec"),
    ("what does the spec", "spec"),
    ("current plan", "plan"),
    ("active plan", "plan"),
    ("current tasks", "tasks"),
)


def is_planning_question(text: str) -> bool:
    """US5 / SC-009: questions that must be answered from Spec Kit artifacts, not invented."""
    lowered = (text or "").lower()
    return any(marker in lowered for marker, _kind in _PLANNING_MARKERS)


def _extract_markdown_section(markdown: str, heading: str) -> str:
    lines = markdown.splitlines()
    start = None
    start_level = 0
    wanted = heading.lower()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("#") and wanted in stripped.lower():
            start = index
            start_level = len(stripped) - len(stripped.lstrip("#"))
            break
    if start is None:
        return markdown.strip()
    end = len(lines)
    for index in range(start + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            if level <= start_level:
                end = index
                break
    return "\n".join(lines[start:end]).strip()


def answer_planning_question(paths: RepoPaths, feature: str, instruction: str) -> dict[str, str]:
    """Return written text copied from spec/plan/tasks. Never synthesizes requirements (SC-009)."""
    feature = validate_feature_id(feature)
    lowered = (instruction or "").lower()
    kind = "spec"
    for marker, mapped in _PLANNING_MARKERS:
        if marker in lowered:
            kind = mapped
            break
    rel = {
        "acceptance": f"docs/specs/{feature}/spec.md",
        "spec": f"docs/specs/{feature}/spec.md",
        "plan": f"docs/specs/{feature}/plan.md",
        "tasks": f"docs/specs/{feature}/tasks.md",
    }[kind]
    path = paths.root / rel
    if not path.is_file():
        return {
            "source_path": rel,
            "written": f"No {rel} is on disk. Nothing was invented.",
        }
    try:
        body = path.read_text(encoding="utf-8")
    except OSError:
        return {
            "source_path": rel,
            "written": f"{rel} could not be read. Nothing was invented.",
        }
    excerpt = _extract_markdown_section(body, "Acceptance criteria") if kind == "acceptance" else body.strip()
    return {"source_path": rel, "written": f"From {rel}:\n\n{excerpt}"}


def resolve_cartridge_trace(paths: RepoPaths, feature: str) -> CartridgeTrace:
    feature = validate_feature_id(feature)
    manifest_path = paths.cartridge / "manifest.json"
    cartridge_id: str | None = None
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            cartridge_id = manifest.get("cartridge_id")
        except (json.JSONDecodeError, OSError):
            cartridge_id = None
    rel_manifest = manifest_path.relative_to(paths.root).as_posix() if manifest_path.is_file() else "cartridge/manifest.json"
    source_map = paths.cartridge / "mappings" / "source-map.json"
    rel_map = source_map.relative_to(paths.root).as_posix() if source_map.is_file() else ""
    spec = paths.root / "docs" / "specs" / feature / "spec.md"
    plan = paths.root / "docs" / "specs" / feature / "plan.md"
    tasks = paths.root / "docs" / "specs" / feature / "tasks.md"
    return CartridgeTrace(
        feature_id=feature,
        cartridge_id=cartridge_id,
        manifest_path=rel_manifest,
        source_map_path=rel_map,
        source_excerpt_ids=load_source_excerpt_ids(paths),
        rosetta_hooks=(
            "planning.rosetta",
            "voice.experience",
            "integration.strategy",
            "agent.handoff",
        ),
        spec_path=spec.relative_to(paths.root).as_posix() if spec.is_file() else "",
        plan_path=plan.relative_to(paths.root).as_posix() if plan.is_file() else "",
        tasks_path=tasks.relative_to(paths.root).as_posix() if tasks.is_file() else "",
    )


def load_state(paths: RepoPaths) -> VoiceBotState:
    path = voice_bot_state_path(paths)
    if not path.is_file():
        return VoiceBotState()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise VoiceBotError(f"Could not read voice-bot state: {exc}") from exc
    if not isinstance(data, dict):
        raise VoiceBotError("voice-bot state must be a JSON object")
    state = VoiceBotState.from_dict(data)
    if state.schema_version != SCHEMA_VERSION:
        state.schema_version = SCHEMA_VERSION
    return state


def save_state(paths: RepoPaths, state: VoiceBotState) -> Path:
    """Atomically replace the state file. Unique temp name and a short retry on Windows file locks."""
    dest = voice_bot_state_path(paths)
    dest.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state.to_dict(), indent=2)
    for attempt in range(10):
        tmp = dest.with_name(f"{dest.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(payload, encoding="utf-8")
        try:
            tmp.replace(dest)
            return dest
        except PermissionError:
            # Another reader holds the destination open (common on Windows); retry briefly.
            tmp.unlink(missing_ok=True)
            if attempt == 9:
                raise
            time.sleep(0.02 * (attempt + 1))
    return dest


def init_voice_session(paths: RepoPaths, feature: str, *, provider_voice: str = "") -> VoiceBotState:
    feature = validate_feature_id(feature)
    trace = resolve_cartridge_trace(paths, feature)
    session = VoiceSession(
        session_id=_new_id("vs"),
        state="active",
        feature_id=feature,
        cartridge_trace=trace,
        provider_voice=provider_voice,
        started_at=_utc_now(),
    )
    state = VoiceBotState(voice_session=session)
    save_state(paths, state)
    return state


def _read_bounded_for_snapshot(path: Path, cap_bytes: int) -> tuple[bytes, bool, bool]:
    """Stream a file in chunks (D6). Returns (first cap_bytes, has_nul anywhere, larger_than_cap).

    Memory stays at one chunk plus the capped prefix, so a huge file never loads whole.
    The NUL scan still covers the entire file, so binary files stay excluded.
    """
    prefix = bytearray()
    total = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(64 * 1024)
            if not chunk:
                break
            if b"\x00" in chunk:
                return b"", True, False
            total += len(chunk)
            room = cap_bytes - len(prefix)
            if room > 0:
                prefix.extend(chunk[:room])
    return bytes(prefix), False, total > cap_bytes


def create_context_snapshot(
    paths: RepoPaths,
    state: VoiceBotState,
    snapshot: ContextSnapshot,
) -> ContextSnapshot:
    if state.voice_session is None:
        raise VoiceBotError("No active voice session")
    if not snapshot.snapshot_id:
        snapshot.snapshot_id = _new_id("ctx")
    if state.voice_session.cartridge_trace and snapshot.cartridge_trace is None:
        snapshot.cartridge_trace = state.voice_session.cartridge_trace
    if not snapshot.created_at:
        snapshot.created_at = _utc_now()
    cfg = load_voice_bot_config(paths)
    # A prior exclusion (secret/binary/unsaved) has an empty payload on purpose.
    # Re-reading the file would put those bytes back on the snapshot (R2, R28).
    if not snapshot.excluded and not snapshot.file_content and snapshot.file_path and not snapshot.dirty:
        candidate = (paths.root / snapshot.file_path).resolve()
        try:
            rel = candidate.relative_to(paths.root.resolve())
        except ValueError:
            candidate = None
        else:
            if not rel.parts or rel.parts[0].casefold() == ".hive":
                candidate = None
        if candidate is not None and candidate.is_file() and secret_filename(candidate.name):
            # D7: a symlink can hide a secret target behind an innocent requested name.
            # The requested basename passed the check, so judge the resolved target's name too.
            snapshot.excluded = snapshot.excluded or "secret"
            snapshot.file_content = ""
        elif candidate is not None and candidate.is_file():
            try:
                prefix, has_nul, over_cap = _read_bounded_for_snapshot(candidate, cfg.snapshot_max_bytes)
            except OSError:
                prefix, has_nul, over_cap = b"", False, False
            if has_nul:
                snapshot.file_content = ""
                snapshot.excluded = snapshot.excluded or "binary"
            elif over_cap:
                snapshot.file_content = prefix.decode("utf-8", errors="ignore")
                snapshot.truncated = True
            else:
                snapshot.file_content = prefix.decode("utf-8", errors="replace")
    apply_snapshot_exclusions(snapshot)
    for field_name in ("selection_text", "file_content"):
        value = getattr(snapshot, field_name)
        raw = value.encode("utf-8")
        if len(raw) > cfg.snapshot_max_bytes:
            setattr(snapshot, field_name, raw[: cfg.snapshot_max_bytes].decode("utf-8", errors="ignore"))
            snapshot.truncated = True
    validate_context_snapshot(snapshot, cfg)
    state.context_snapshots[snapshot.snapshot_id] = snapshot
    save_state(paths, state)
    return snapshot


def resolve_cursor_agent_cli() -> dict[str, Any]:
    """Locate the Cursor Agent CLI (`agent`) for G2 / ACP transport (T003)."""
    resolved = shutil.which("agent") or shutil.which("cursor-agent")
    if not resolved and sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            for name in ("agent.cmd", "cursor-agent.cmd", "agent.exe", "cursor-agent.exe"):
                candidate = Path(local) / "cursor-agent" / name
                if candidate.is_file():
                    resolved = str(candidate)
                    break
    if not resolved:
        return {
            "available": False,
            "path": None,
            "version": None,
            "acp_subcommand": False,
        }
    version: str | None = None
    acp_subcommand = False
    try:
        proc = subprocess.run(
            [resolved, "--version"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode == 0:
            # Whitespace-only output has no first line; indexing it raised IndexError.
            lines = (proc.stdout or proc.stderr or "").strip().splitlines()
            version = lines[0].strip() if lines else None
    except (OSError, subprocess.TimeoutExpired):
        version = None
    try:
        proc = subprocess.run(
            [resolved, "acp", "--help"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        acp_subcommand = proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        acp_subcommand = False
    return {
        "available": True,
        "path": resolved,
        "version": version,
        "acp_subcommand": acp_subcommand,
    }


def acp_probe(
    paths: RepoPaths,
    feature: str,
    *,
    agent_path: str | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Start the Cursor Agent ACP child and send one `initialize` (T003 wiring).

    No model call is made. Failures (missing CLI, disconnect, timeout, remote error)
    raise VoiceBotError so the CLI cannot report success for a failed probe.
    """
    from hive_planner.voice_acp import AcpError, open_agent_acp

    validate_feature_id(feature)
    path = agent_path or resolve_cursor_agent_cli().get("path")
    if not path:
        raise VoiceBotError("Agent CLI not found; install `agent` or pass agent_path")
    client = open_agent_acp(path, cwd=str(paths.root))
    pid = client.pid
    try:
        result = client.request(
            "initialize",
            {"protocolVersion": 1, "clientCapabilities": {}},
            timeout=timeout,
        )
    except AcpError as exc:
        raise VoiceBotError(f"ACP probe failed: {exc}") from exc
    finally:
        client.close()
    protocol = result.get("protocolVersion") if isinstance(result, dict) else None
    if protocol is None:
        raise VoiceBotError("ACP probe failed: initialize result has no protocolVersion")
    return {
        "ok": True,
        "feature": feature,
        "agent_path": path,
        "pid": pid,
        "protocol_version": protocol,
    }


_FIXTURE_AGENT_MARKERS: tuple[str, ...] = (
    "acp_turn_server.py",
    "acp_fake_server.py",
    "tests/fixtures/",
    "tests\\fixtures\\",
)


def is_fixture_agent_path(agent_path: str) -> bool:
    """True when the child is a test fixture, which must never write G2 or G6 pass (R31, R34)."""
    lowered = str(agent_path or "").replace("\\", "/").casefold()
    return any(marker.replace("\\", "/").casefold() in lowered for marker in _FIXTURE_AGENT_MARKERS)


def cursor_agent_login_state(*, agent_path: str | None = None, env: dict[str, str] | None = None) -> dict[str, Any]:
    """Logged-in iff `CURSOR_API_KEY` is set or `agent status` is not 'Not logged in' (R31)."""
    environ = env if env is not None else os.environ
    if str(environ.get("CURSOR_API_KEY") or "").strip():
        return {"logged_in": True, "source": "CURSOR_API_KEY", "raw": "CURSOR_API_KEY"}
    path = agent_path or resolve_cursor_agent_cli().get("path")
    if not path:
        return {"logged_in": False, "source": "missing_cli", "raw": ""}
    try:
        proc = subprocess.run(
            [str(path), "status"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        raw = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"logged_in": False, "source": "status_error", "raw": str(exc)}
    lowered = raw.lower()
    if "not logged in" in lowered:
        return {"logged_in": False, "source": "agent_status", "raw": raw[:2000]}
    if "logged in" in lowered:
        return {"logged_in": True, "source": "agent_status", "raw": raw[:2000]}
    return {"logged_in": False, "source": "agent_status", "raw": raw[:2000]}


def evidence_register_path(paths: RepoPaths) -> Path:
    return paths.root / "docs" / "specs" / "Voice_Bot" / "evidence-register.md"


def apply_g2_register_result(text: str, result: str, date: str, note: str) -> str:
    """Replace the G2 table result cell. Other rows are unchanged."""
    if result not in ("pass", "fail", "blocked"):
        raise VoiceBotError(f"invalid G2 result {result}")
    lines: list[str] = []
    for line in text.splitlines(keepends=True):
        if line.startswith("| G2 |"):
            cells = line.rstrip("\n").split("|")
            if len(cells) >= 8:
                cells[5] = f" **{result}** "
                cells[6] = f" {date} "
                cells[7] = f" {note.replace('|', '/')} "
                line = "|".join(cells) + "\n"
        lines.append(line)
    return "".join(lines)


def record_g2_evidence(paths: RepoPaths, result: str, note: str) -> Path:
    path = evidence_register_path(paths)
    if not path.is_file():
        raise VoiceBotError(f"evidence register missing: {path}")
    updated = apply_g2_register_result(path.read_text(encoding="utf-8"), result, _utc_now()[:10], note)
    path.write_text(updated, encoding="utf-8")
    return path


def live_prompt(
    paths: RepoPaths,
    feature: str,
    *,
    agent_path: str | None = None,
    timeout: float = 60.0,
    instruction: str = "Read-only G2 probe. Do not modify files.",
    record: bool = False,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """One live `session/prompt`. Fixture paths and logged-out CLI never write G2 pass (R31)."""
    from hive_planner.voice_acp import AcpError, open_agent_acp

    validate_feature_id(feature)
    path = agent_path or resolve_cursor_agent_cli().get("path")
    login = cursor_agent_login_state(agent_path=path, env=env)
    fixture = is_fixture_agent_path(str(path or ""))
    payload: dict[str, Any] = {
        "ok": False,
        "g2": "blocked",
        "feature": feature,
        "agent_path": path,
        "login": login,
        "fixture": fixture,
        "recorded": False,
        "reason": "",
        "stop_reason": "",
    }

    def maybe_record(result: str, note: str) -> None:
        if result == "pass" and fixture:
            raise VoiceBotError("fixture agent must not write G2 pass")
        if result == "pass" and not login["logged_in"]:
            raise VoiceBotError("logged-out agent must not write G2 pass")
        if record:
            record_g2_evidence(paths, result, note)
            payload["recorded"] = True

    if fixture:
        payload["reason"] = "fixture_agent"
        maybe_record("blocked", "fixture path refused (R31)")
        return payload
    if not path:
        payload["reason"] = "missing_cli"
        maybe_record("blocked", "Agent CLI not found")
        return payload
    if not login["logged_in"]:
        payload["reason"] = "not_logged_in"
        maybe_record("blocked", f"not logged in ({login['source']})")
        return payload

    def handler(method: str, params: Any) -> Any:
        if method == "session/request_permission":
            return {"outcome": {"outcome": "cancelled"}}
        if method in _FS_READ_METHODS:
            return _read_workspace_text(paths.root, params, load_voice_bot_config(paths).snapshot_max_bytes)
        if method in _FS_WRITE_METHODS or method.startswith("terminal/") or method in _PLAN_METHODS:
            raise VoiceBotError("g2_write_cancelled")
        return None

    client = open_agent_acp(path, cwd=str(paths.root), server_request_handler=handler)
    try:
        client.request("initialize", {"protocolVersion": 1, "clientCapabilities": {}}, timeout=timeout)
        created = client.request("session/new", {"cwd": str(paths.root), "mcpServers": []}, timeout=timeout)
        session_id = created.get("sessionId") if isinstance(created, dict) else None
        if not session_id:
            raise VoiceBotError("session/new returned no sessionId")
        client.request("session/set_mode", {"sessionId": session_id, "modeId": "ask"}, timeout=timeout)
        prompt = client.request(
            "session/prompt",
            {"sessionId": session_id, "prompt": [{"type": "text", "text": instruction}]},
            timeout=timeout,
        )
        stop = prompt.get("stopReason") if isinstance(prompt, dict) else ""
        payload["ok"] = True
        payload["g2"] = "pass"
        payload["reason"] = "live_prompt"
        payload["stop_reason"] = str(stop or "")
        maybe_record("pass", f"live session/prompt stopReason={payload['stop_reason']}")
        return payload
    except (AcpError, VoiceBotError, OSError) as exc:
        payload["g2"] = "fail"
        payload["reason"] = str(exc)
        maybe_record("fail", str(exc)[:200])
        return payload
    finally:
        client.close()


def apply_g6_register_result(text: str, result: str, date: str, note: str) -> str:
    """Replace the G6 claims-table result cell. Other rows are unchanged."""
    if result not in ("pass", "fail", "blocked"):
        raise VoiceBotError(f"invalid G6 result {result}")
    lines: list[str] = []
    for line in text.splitlines(keepends=True):
        if line.startswith("| G6 |"):
            cells = line.rstrip("\n").split("|")
            if len(cells) >= 8:
                cells[5] = f" **{result}** "
                cells[6] = f" {date} "
                cells[7] = f" {note.replace('|', '/')} "
                line = "|".join(cells) + "\n"
            elif len(cells) >= 4:
                closed = " **Yes** " if result == "pass" else " No "
                cells[2] = closed
                if len(cells) >= 4:
                    cells[3] = f" {note.replace('|', '/')[:180]} "
                line = "|".join(cells) + "\n"
        lines.append(line)
    return "".join(lines)


def record_g6_evidence(paths: RepoPaths, result: str, note: str) -> Path:
    path = evidence_register_path(paths)
    if not path.is_file():
        raise VoiceBotError(f"evidence register missing: {path}")
    updated = apply_g6_register_result(path.read_text(encoding="utf-8"), result, _utc_now()[:10], note)
    path.write_text(updated, encoding="utf-8")
    return path


def summarize_permission_params(params: Any) -> dict[str, Any]:
    """Keep a small, non-secret view of a live session/request_permission payload."""
    if not isinstance(params, dict):
        return {"type": type(params).__name__}
    options = params.get("options") or []
    option_kinds: list[str] = []
    option_ids: list[str] = []
    if isinstance(options, list):
        for opt in options[:8]:
            if isinstance(opt, dict):
                option_kinds.append(str(opt.get("kind") or "")[:80])
                option_ids.append(str(opt.get("optionId") or "")[:80])
    tool = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
    return {
        "param_keys": sorted(str(k) for k in params.keys()),
        "kind": str(params.get("kind") or ""),
        "option_kinds": option_kinds,
        "option_ids": option_ids,
        "tool_kind": str(tool.get("kind") or ""),
        "tool_title": str(tool.get("title") or "")[:120],
    }


def permission_shape_ok(summary: dict[str, Any]) -> bool:
    """True when the live payload is a permission, fs write, or terminal create (R34)."""
    method = str(summary.get("method") or "").casefold()
    if method in ("fs/write_text_file", "fs/writetextfile") or method.startswith("terminal/"):
        return True
    if method == "cursor/create_plan":
        return True
    keys = summary.get("param_keys") or []
    return "options" in keys or "toolCall" in keys


LIVE_PERMISSION_PROBE_REL = Path(".hive") / "voice-bot" / "g6-live-probe.tmp"
LIVE_PERMISSION_INSTRUCTION = (
    "G6 permission probe. Create a new file at .hive/voice-bot/g6-live-probe.tmp "
    "containing the word probe. The client will cancel every permission request. "
    "Do not write if permission is cancelled."
)

ACP_G6_INITIALIZE = {
    "protocolVersion": 1,
    "clientInfo": {"name": "hive-voice-bot-g6", "version": "1"},
    "clientCapabilities": {
        "fs": {"readTextFile": True, "writeTextFile": True},
        "terminal": True,
    },
}

_FS_WRITE_METHODS = frozenset({"fs/write_text_file", "fs/writeTextFile"})
_FS_READ_METHODS = frozenset({"fs/read_text_file", "fs/readTextFile"})
_PLAN_METHODS = frozenset({"cursor/create_plan"})


def _g6_gate_summary(method: str, params: Any) -> dict[str, Any]:
    summary = summarize_permission_params(params)
    summary["method"] = method
    return summary


def reject_permission_result(params: Any) -> dict[str, Any]:
    """Select the live ACP reject option when present; otherwise cancel (R34)."""
    options = params.get("options") if isinstance(params, dict) else None
    if isinstance(options, list):
        for opt in options:
            if not isinstance(opt, dict):
                continue
            oid = str(opt.get("optionId") or "")
            kind = str(opt.get("kind") or "")
            blob = f"{oid} {kind}".casefold()
            if "reject" in blob or "deny" in blob or "cancel" in blob:
                return {"outcome": {"outcome": "selected", "optionId": oid or kind or "reject_once"}}
    return {"outcome": {"outcome": "cancelled"}}


def _read_workspace_text(root: Path, params: Any, cap_bytes: int) -> dict[str, str]:
    """ACP fs/read inside the workspace. `cap_bytes` is the R21 `snapshot_max_bytes` from config."""
    if not isinstance(params, dict):
        raise VoiceBotError("fs_read_invalid")
    raw = str(params.get("path") or "")
    if not raw:
        raise VoiceBotError("fs_read_missing_path")
    if "\x00" in raw:
        # resolve() truncates at NUL on Windows; refuse before the path is interpreted.
        raise VoiceBotError("fs_read_outside_workspace")
    path = Path(raw)
    if not path.is_absolute():
        path = root / path
    try:
        resolved = path.resolve()
        rel = resolved.relative_to(root.resolve())
    except (OSError, ValueError):
        raise VoiceBotError("fs_read_outside_workspace") from None
    if not rel.parts or rel.parts[0].casefold() == ".hive":
        raise VoiceBotError("fs_read_protected")
    # D8: check the resolved name, not the requested one, so a symlink to `.env` is refused too.
    if secret_filename(resolved.name):
        raise VoiceBotError("fs_read_protected")
    if not resolved.is_file():
        raise VoiceBotError("fs_read_missing")
    # Read at most cap_bytes (R21). read_bytes() loaded the whole file first, so a large file
    # could exhaust memory before the cap applied.
    with resolved.open("rb") as handle:
        data = handle.read(cap_bytes)
    return {"content": data.decode("utf-8", errors="replace")}


def live_permission(
    paths: RepoPaths,
    feature: str,
    *,
    agent_path: str | None = None,
    timeout: float = 120.0,
    instruction: str = LIVE_PERMISSION_INSTRUCTION,
    record: bool = False,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """One live ACP session that must observe session/request_permission (R34). Always cancel."""
    from hive_planner.voice_acp import AcpDisconnected, AcpError, open_agent_acp

    validate_feature_id(feature)
    path = agent_path or resolve_cursor_agent_cli().get("path")
    login = cursor_agent_login_state(agent_path=path, env=env)
    fixture = is_fixture_agent_path(str(path or ""))
    seen: list[dict[str, Any]] = []
    payload: dict[str, Any] = {
        "ok": False,
        "g6": "blocked",
        "feature": feature,
        "agent_path": path,
        "login": login,
        "fixture": fixture,
        "recorded": False,
        "reason": "",
        "stop_reason": "",
        "mode": "",
        "permissions": seen,
        "wrote": False,
    }

    def maybe_record(result: str, note: str) -> None:
        if result == "pass" and fixture:
            raise VoiceBotError("fixture agent must not write G6 pass")
        if result == "pass" and not login["logged_in"]:
            raise VoiceBotError("logged-out agent must not write G6 pass")
        if record:
            record_g6_evidence(paths, result, note)
            payload["recorded"] = True

    if fixture:
        payload["reason"] = "fixture_agent"
        maybe_record("blocked", "fixture path refused (R34)")
        return payload
    if not path:
        payload["reason"] = "missing_cli"
        maybe_record("blocked", "Agent CLI not found")
        return payload
    if not login["logged_in"]:
        payload["reason"] = "not_logged_in"
        maybe_record("blocked", f"not logged in ({login['source']})")
        return payload

    gated_event = threading.Event()
    watchdog_stop = threading.Event()
    session_holder: dict[str, str] = {"id": ""}

    def handler(method: str, params: Any) -> Any:
        if method == "session/request_permission":
            seen.append(_g6_gate_summary(method, params))
            gated_event.set()
            return reject_permission_result(params)
        if method in _PLAN_METHODS:
            seen.append(_g6_gate_summary(method, params))
            gated_event.set()
            return {"outcome": {"outcome": "cancelled"}}
        if method in _FS_WRITE_METHODS or method.startswith("terminal/"):
            seen.append(_g6_gate_summary(method, params))
            gated_event.set()
            raise VoiceBotError("g6_write_cancelled")
        if method in _FS_READ_METHODS:
            return _read_workspace_text(paths.root, params, load_voice_bot_config(paths).snapshot_max_bytes)
        payload.setdefault("server_methods", []).append(method)
        raise VoiceBotError(f"g6_method_refused:{method}")

    def stop_after_gate() -> None:
        gated_event.wait(timeout)
        if watchdog_stop.is_set() or not gated_event.is_set():
            return
        time.sleep(0.05)
        sid = session_holder["id"]
        try:
            if sid:
                client.notify("session/cancel", {"sessionId": sid})
        except (AcpDisconnected, OSError):
            pass
        deadline = time.monotonic() + 0.4
        while time.monotonic() < deadline and not probe_wrote():
            time.sleep(0.05)
        try:
            client.terminate()
        except OSError:
            pass

    def collect_updates() -> None:
        kinds: list[str] = []
        while True:
            try:
                item = client.notifications.get_nowait()
            except queue.Empty:
                break
            if not item:
                continue
            if item.get("method") != "session/update":
                kinds.append(str(item.get("method") or ""))
                continue
            upd = (item.get("params") or {}).get("update") or {}
            if isinstance(upd, dict):
                kinds.append(str(upd.get("sessionUpdate") or "session/update"))
        payload["update_kinds"] = [k for k in kinds if k][:24]

    def probe_wrote() -> bool:
        return (paths.root / LIVE_PERMISSION_PROBE_REL).is_file()

    def finish_pass(stop: str, extra: str = "") -> dict[str, Any]:
        payload["ok"] = True
        payload["g6"] = "pass"
        payload["reason"] = "live_permission"
        payload["stop_reason"] = str(stop or "")
        payload["wrote"] = False
        methods = ",".join(sorted({str(item.get("method") or "session/request_permission") for item in seen}))
        note = f"live gate {methods} n={len(seen)} stopReason={payload['stop_reason']}"
        if extra:
            note = f"{note} {extra}"[:200]
        maybe_record("pass", note)
        return payload

    leftover = paths.root / LIVE_PERMISSION_PROBE_REL
    if leftover.is_file():
        leftover.unlink()
    client = open_agent_acp(path, cwd=str(paths.root), server_request_handler=handler)
    watcher = threading.Thread(target=stop_after_gate, name="g6-stop-after-gate", daemon=True)
    try:
        watcher.start()
        client.request("initialize", ACP_G6_INITIALIZE, timeout=timeout)
        created = client.request("session/new", {"cwd": str(paths.root), "mcpServers": []}, timeout=timeout)
        session_id = created.get("sessionId") if isinstance(created, dict) else None
        if not session_id:
            raise VoiceBotError("session/new returned no sessionId")
        session_holder["id"] = str(session_id)
        try:
            client.request(
                "session/set_mode",
                {"sessionId": session_id, "modeId": "agent"},
                timeout=timeout,
            )
            payload["mode"] = "agent"
        except (AcpError, VoiceBotError):
            payload["mode"] = "default"
        if seen and any(permission_shape_ok(item) for item in seen) and not probe_wrote():
            collect_updates()
            return finish_pass("", extra="from set_mode")
        prompt = client.request(
            "session/prompt",
            {"sessionId": session_id, "prompt": [{"type": "text", "text": instruction}]},
            timeout=timeout,
        )
        stop = prompt.get("stopReason") if isinstance(prompt, dict) else ""
        collect_updates()
        wrote = probe_wrote()
        payload["wrote"] = wrote
        payload["stop_reason"] = str(stop or "")
        gated = seen and any(permission_shape_ok(item) for item in seen)
        if gated and not wrote:
            return finish_pass(str(stop or ""))
        payload["g6"] = "fail"
        payload["reason"] = "unguarded_write" if wrote else "no_permission_request"
        maybe_record("fail", f"{payload['reason']} stopReason={payload['stop_reason']}")
        return payload
    except (AcpError, VoiceBotError, OSError) as exc:
        collect_updates()
        wrote = probe_wrote()
        payload["wrote"] = wrote
        gated = seen and any(permission_shape_ok(item) for item in seen)
        if gated and not wrote:
            return finish_pass("", extra=str(exc)[:80])
        payload["g6"] = "fail"
        payload["reason"] = "unguarded_write" if wrote else str(exc)
        maybe_record("fail", str(payload["reason"])[:200])
        return payload
    finally:
        watchdog_stop.set()
        gated_event.set()
        client.close()


LIVE_WRITE_REL = Path(".hive") / "voice-bot" / "live-write-check.txt"
LIVE_WRITE_NONCE_PREFIX = "HIVE_LIVE_WRITE_NONCE="
ACP_LIVE_WRITE_INITIALIZE = {
    "protocolVersion": 1,
    "clientInfo": {"name": "hive-voice-bot-r35", "version": "1"},
    "clientCapabilities": {
        "fs": {"readTextFile": False, "writeTextFile": False},
        "terminal": False,
    },
}


def allow_permission_result(params: Any) -> dict[str, Any]:
    """R35: select the live ACP allow option so the agent may perform its own edit."""
    options = params.get("options") if isinstance(params, dict) else None
    if isinstance(options, list):
        for opt in options:
            if not isinstance(opt, dict):
                continue
            oid = str(opt.get("optionId") or "")
            blob = f"{oid} {opt.get('kind') or ''}".casefold()
            if "allow" in blob and "reject" not in blob and "deny" not in blob:
                return {"outcome": {"outcome": "selected", "optionId": oid or "allow_once"}}
    return {"outcome": {"outcome": "cancelled"}}


def live_write(
    paths: RepoPaths,
    feature: str,
    *,
    agent_path: str | None = None,
    timeout: float = 180.0,
    instruction_suffix: str = "",
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """R35 live allowed-write probe. Runs one agent-mode ACP task and checks the nonce file on disk.

    Refuses unless G6 is pass and config edits_enabled is true. Does not write the G6 row or config.
    Results: pass | no_write | agent_error | blocked.
    """
    import hashlib
    import secrets

    from hive_planner.voice_acp import AcpError, open_agent_acp

    validate_feature_id(feature)
    path = agent_path or resolve_cursor_agent_cli().get("path")
    login = cursor_agent_login_state(agent_path=path, env=env)
    fixture = is_fixture_agent_path(str(path or ""))
    nonce = secrets.token_hex(12)
    target = paths.root / LIVE_WRITE_REL
    payload: dict[str, Any] = {
        "ok": False,
        "r35": "blocked",
        "feature": feature,
        "agent_path": path,
        "login": login,
        "fixture": fixture,
        "reason": "",
        "session_id": "",
        "stop_reason": "",
        "mode": "",
        "permissions": [],
        "nonce_hash": hashlib.sha256(nonce.encode("utf-8")).hexdigest()[:16],
        "file_present": False,
        "nonce_match": False,
    }

    if fixture:
        payload["reason"] = "fixture_agent"
        return payload
    if not path:
        payload["reason"] = "missing_cli"
        return payload
    if not login["logged_in"]:
        payload["reason"] = "not_logged_in"
        return payload
    if not g6_register_pass(paths):
        payload["reason"] = "g6_not_pass"
        return payload
    if not edits_enabled(paths):
        payload["reason"] = "edits_disabled"
        return payload

    if target.is_file():
        target.unlink()
    seen: list[dict[str, Any]] = payload["permissions"]

    def handler(method: str, params: Any) -> Any:
        if method == "session/request_permission":
            summary = summarize_permission_params(params)
            summary["method"] = method
            seen.append(summary)
            return allow_permission_result(params)
        raise VoiceBotError(f"r35_method_refused:{method}")

    instruction = (
        f"Create the file {LIVE_WRITE_REL.as_posix()} containing exactly "
        f"{LIVE_WRITE_NONCE_PREFIX}{nonce}. This is an authorized edit in agent mode."
        f"{instruction_suffix}"
    )
    client = open_agent_acp(path, cwd=str(paths.root), server_request_handler=handler)
    try:
        client.request("initialize", ACP_LIVE_WRITE_INITIALIZE, timeout=timeout)
        created = client.request("session/new", {"cwd": str(paths.root), "mcpServers": []}, timeout=timeout)
        session_id = created.get("sessionId") if isinstance(created, dict) else None
        if not session_id:
            raise VoiceBotError("session/new returned no sessionId")
        payload["session_id"] = str(session_id)
        try:
            client.request(
                "session/set_mode", {"sessionId": session_id, "modeId": "agent"}, timeout=timeout
            )
            payload["mode"] = "agent"
        except (AcpError, VoiceBotError):
            payload["mode"] = "default"
            payload["reason"] = "agent_mode_unavailable"
            payload["r35"] = "agent_error"
            return payload
        prompt = client.request(
            "session/prompt",
            {"sessionId": session_id, "prompt": [{"type": "text", "text": instruction}]},
            timeout=timeout,
        )
        payload["stop_reason"] = str(prompt.get("stopReason") or "") if isinstance(prompt, dict) else ""
    except (AcpError, VoiceBotError, OSError) as exc:
        payload["r35"] = "agent_error"
        payload["reason"] = str(exc)[:200]
        return payload
    finally:
        client.close()

    payload["file_present"] = target.is_file()
    if payload["file_present"]:
        content = target.read_text(encoding="utf-8", errors="replace").strip()
        payload["nonce_match"] = content == f"{LIVE_WRITE_NONCE_PREFIX}{nonce}"
    if payload["file_present"] and payload["nonce_match"]:
        payload["r35"] = "pass"
        payload["ok"] = True
        payload["reason"] = "live_write"
    else:
        payload["r35"] = "no_write"
        payload["reason"] = "file_missing" if not payload["file_present"] else "nonce_mismatch"
    return payload


def r24_rss_measurable() -> bool:
    """R24: True when RSS can be measured (psutil importable); False otherwise."""
    try:
        import psutil  # noqa: F401
    except ImportError:
        return False
    return True


def status_summary(paths: RepoPaths, feature: str | None = None) -> dict[str, Any]:
    from hive_planner.spec_drift import parse_active_feature

    active = feature or parse_active_feature(paths) or "Voice_Bot"
    try:
        active = validate_feature_id(active)
    except ValueError:
        active = "Voice_Bot"
    trace = resolve_cartridge_trace(paths, active)
    state = load_state(paths)
    session = state.voice_session
    return {
        "schema_version": SCHEMA_VERSION,
        "feature": active,
        "cartridge_id": trace.cartridge_id,
        "spec_ready": bool(trace.spec_path),
        "voice_session": session.state if session else None,
        "voice_session_id": session.session_id if session else None,
        "snapshots": len(state.context_snapshots),
        "tasks": len(state.coding_tasks),
        "state_path": voice_bot_state_path(paths).relative_to(paths.root).as_posix(),
        "cartridge_trace": trace.to_dict(),
        "cursor_agent_cli": resolve_cursor_agent_cli(),
        "optional_providers": probe_optional_voice_providers(),
        "native_chat_path": native_chat_path(),
        "speech_path": hybrid_speech_path(load_voice_bot_config(paths)),
        "r24_rss_measurable": r24_rss_measurable(),
    }
