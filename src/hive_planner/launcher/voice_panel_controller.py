"""Controller between the launcher Voice panel and the Voice_Bot runtime (T042 slice 5a).

The panel (`voice_panel.py`) only forwards clicks. This module holds the decisions:
which hop a control calls, and what message a refusal shows. The hops are the
local bridge (`voice-bot bridge`, bearer token + `bridge.json`) and the config
read (`.hive/voice-bot/config.json`).

Slice 5a scope:
- mic start is refused with a clear code (never a fake "listening" state);
  real record -> submit is slice 5d.
- end-call interrupts playback when `audio_enabled`, then calls the bridge
  `POST /v1/call/end` when a bridge is live.
- the menu reports bridge and speech config and starts or stops the bridge (slice 5c).
  The launcher owns only the bridge process it started; it never kills one it did not start.
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from hive_planner.config import RepoPaths
from hive_planner.launcher.__main__ import _console_python
from hive_planner.launcher.service import _hidden_subprocess_kwargs
from hive_planner.voice_bot import (
    DEFAULT_VOICE_BOT_CONFIG,
    TERMINAL_TASK_STATES,
    VoiceBotError,
    load_voice_bot_config,
    save_voice_bot_config,
    speech_child_inspect,
)
from hive_planner.voice_bridge import bridge_endpoint_path, bridge_is_live, bridge_token_path
from hive_planner.voice_gpu import GPU_REFUSAL_CODES
from hive_planner.voice_moshi import (
    MOSHI_SPOKEN,
    PREWARM_S,
    SoundDeviceIO,
    close_live_session,
    drop_held_session,
    moshi_call_gate,
    moshi_listen_gate,
    prewarm_moshi_session,
    talk,
)
from hive_planner.voice_moshi_server import ENCODER, LLM, SERVER, moshi_session_url
from hive_planner.voice_mcp_gate import mcp_stdio_spec

# Stable codes the panel and tests match on. Do not reword without updating tests.
CODE_NO_PROJECT = "no_project"
CODE_STT_NOT_CONFIGURED = "stt_not_configured"
CODE_MIC_CAPTURE_NOT_WIRED = "mic_capture_not_wired"
CODE_BRIDGE_NOT_RUNNING = "bridge_not_running"
CODE_CALL_ENDED = "call_ended"
CODE_CALL_STILL_SHUTTING_DOWN = "call_still_shutting_down"
CODE_BRIDGE_UNREACHABLE = "bridge_unreachable"
CODE_EMPTY_INSTRUCTION = "empty_instruction"
CODE_SUBMITTED = "submitted"
CODE_CONFIG_INVALID = "config_invalid"
CODE_INPUT_DEVICE_SAVED = "input_device_saved"
CODE_GPU_SAVED = "gpu_saved"
CODE_GPU_BRIDGE_STOP_FAILED = "gpu_bridge_stop_failed"
CODE_GPU_CALL_ACTIVE = "gpu_call_active"
CODE_BRIDGE_STARTED = "bridge_started"
CODE_BRIDGE_STOPPED = "bridge_stopped"
CODE_BRIDGE_ALREADY_RUNNING = "bridge_already_running"
CODE_BRIDGE_START_FAILED = "bridge_start_failed"
CODE_BRIDGE_NOT_OWNED = "bridge_not_owned"


def moshi_mic_gate_notice(code: str) -> str:
    """Panel line for a listen-gate refusal. Uses MOSHI_SPOKEN so codes are not all "not reachable"."""
    spoken = MOSHI_SPOKEN.get(code, "The speech child is not available. Type the instruction.")
    return f"Mic off: {spoken} ({code})"


PostFn = Callable[[str, dict[str, Any]], tuple[int, dict[str, Any]]]
SpawnFn = Callable[[list[str], str], Any]

REQUEST_TIMEOUT_S = 1.0
# Spoken routes run STT on the bridge; the first load of the pinned model takes a few seconds.
SPOKEN_REQUEST_TIMEOUT_S = 120.0
# Frozen HivePlanner.exe --hive-cli must finish portable bootstrap before it binds.
# A live probe on this machine answered at ~8 s; 10 s would flake.
BRIDGE_START_TIMEOUT_S = 30.0
BRIDGE_START_POLL_S = 0.1
BRIDGE_STOP_TIMEOUT_S = 5.0
# T042 slice 5e: the greeting follows the last typed task. Poll the bridge, then stop at a terminal state.
TASK_POLL_S = 2.0
TASK_WATCH_LIMIT_S = 600.0
TASK_LABEL_WORKING = "Working on it..."
TASK_LABEL_APPROVAL = "Waiting for your approval..."


def bridge_command(root: Path) -> list[str]:
    """Command line for the bridge CLI. It stays up until its stdin closes.

    A frozen HivePlanner.exe is a GUI parser: `-m hive_planner` is unrecognized and exits 2.
    Portable uses `--hive-cli` (same as mcp-serve). Dev uses `python -m hive_planner`.
    """
    from hive_planner.runtime_paths import frozen_cli_prefix, is_frozen

    tail = ["--root", str(root.resolve()), "voice-bot", "bridge"]
    if is_frozen():
        return [*frozen_cli_prefix(), *tail]
    return [_console_python(), "-m", "hive_planner", *tail]


def _spawn_bridge_process(argv: list[str], cwd: str) -> subprocess.Popen:
    """Start the bridge with stdin held open (the clean-stop signal). No console window."""
    err: Any = subprocess.DEVNULL
    try:
        log_path = Path(cwd) / ".hive" / "voice-bot" / "bridge-stderr.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        err = open(log_path, "ab")  # noqa: SIM115 - keep the file object on the Popen below
    except OSError:
        err = subprocess.DEVNULL
    try:
        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=err,
            shell=False,
            **_hidden_subprocess_kwargs(),
        )
    except Exception:
        if err is not subprocess.DEVNULL:
            err.close()
        raise
    if err is not subprocess.DEVNULL:
        proc._hive_stderr_log = err  # Windows: GC must not close this while the child runs
    return proc


@dataclass(frozen=True)
class BridgeResult:
    ok: bool
    code: str
    message: str


@dataclass(frozen=True)
class EndCallResult:
    ok: bool
    code: str
    message: str


@dataclass(frozen=True)
class InputDeviceResult:
    ok: bool
    code: str
    input_device: str | None
    message: str = ""


@dataclass(frozen=True)
class GpuResult:
    ok: bool
    code: str
    gpu_index: int | None
    message: str = ""


@dataclass(frozen=True)
class SubmitResult:
    ok: bool
    code: str
    message: str
    task_id: str | None = None


class _BridgeToolBroker:
    """ML-T4 panel side: forwards each Moshi `0x02` line to the bridge's `MoshiToolBroker`.

    The broker must run on the bridge process (it calls the runner that the bridge owns), so this
    object only carries text across HTTP. It offers proposals only: `0x02` text never approves or
    denies (R36, M3a). A `pending_approval` row shows an approval notice through `notify`; the
    decision comes later from the user's speech (R38, `/v1/submit/spoken`).
    """

    def __init__(
        self,
        post: PostFn,
        workspace_body: Callable[[], dict[str, Any]],
        snapshot: Callable[[], str],
        notify: Callable[[str], None] | None = None,
    ) -> None:
        self._post = post
        self._workspace_body = workspace_body
        self._snapshot = snapshot
        self._notify = notify or (lambda _note: None)
        self._pending: dict[str, Any] | None = None

    @property
    def pending(self) -> dict[str, Any] | None:
        return self._pending

    def offer(self, text: str) -> dict[str, Any]:
        """One complete Moshi line: a proposal, which may open an approval on the bridge."""
        body = {**self._workspace_body(), "text": text, "context_snapshot_id": self._snapshot()}
        _status, row = self._post("/v1/moshi/tool-line", body)
        if not isinstance(row, dict):
            row = {"status": "refused", "reason": "bridge_reply_invalid"}
        if row.get("status") == "pending_approval":
            self._pending = {"action": str(row.get("action") or "")}
            self._notify(str(row.get("spoken") or "Approval needed. Say approve or deny."))
        return row


class VoicePanelController:
    """Maps panel controls to runtime hops. `post` is injectable so tests need no socket."""

    def __init__(
        self,
        project_root_getter: Callable[[], Path | None],
        *,
        post: PostFn | None = None,
        spawn: SpawnFn | None = None,
        recorder: Any = None,
        talk_fn: Callable[..., dict[str, Any]] | None = None,
        io_factory: Callable[[str | None], Any] | None = None,
        listen_gate: Callable[[Any], str | None] | None = None,
        prewarm_fn: Callable[[str, float, threading.Event], Any] | None = None,
        autostart_bridge: bool = False,
    ) -> None:
        self._project_root_getter = project_root_getter
        self._post_fn = post or self._post_to_bridge
        self._spawn = spawn or _spawn_bridge_process
        # E3: start the bridge the launcher owns when a Moshi call starts and no bridge is live.
        # Off by default so tests never spawn a process; the launcher turns it on.
        self._autostart_bridge = autostart_bridge
        # Slice 5d: injected recorder with start() and stop() -> bytes. None means no real capture.
        self._recorder = recorder
        self._pending_audio: bytes | None = None
        # Moshi call (voice_layer "moshi"): the mic button runs one duplex call on a worker thread.
        # All three are injectable so tests need no socket and no audio device.
        self._talk_fn = talk_fn or talk
        self._io_factory = io_factory or (lambda device: SoundDeviceIO(device=device))
        # The call gate keeps its handshaken socket for the talk() that follows (R37 handover).
        self._listen_gate = listen_gate or moshi_call_gate
        # Launch-time pre-warm (throwaway session + silence). Its own thread and stop event, so a mic press
        # can abort it before the call gate runs.
        self._prewarm_fn = prewarm_fn or (
            lambda url, seconds, stop: prewarm_moshi_session(url, seconds=seconds, stop=stop)
        )
        self._prewarm_thread: threading.Thread | None = None
        self._prewarm_stop: threading.Event | None = None
        self._listen_config_error: str | None = None
        self._talk_thread: threading.Thread | None = None
        self._talk_stop: threading.Event | None = None
        self._talk_result: dict[str, Any] = {}
        self._talk_io: Any = None
        self._speaker_muted = False
        # UX-1: True while the listen gate is still probing Moshi (before the call is accepted).
        self._mic_connecting = False
        self._connect_started = 0.0
        self._connect_log_at = 0
        self._connect_cold = False
        # Notices from a Moshi call (refusals, utterance results), last five. Written by worker threads.
        self.call_notices: list[str] = []
        self._notice_seq = 0  # D17: counts every notice so the panel sees repeats too
        self._notice_lock = threading.Lock()
        # Only the bridge process this launcher started. Never a bridge started elsewhere.
        self._bridge_proc: Any = None
        self.mic_active = False
        # Last instruction the bridge accepted this session; the side dialog prefills it (in memory only).
        self.last_instruction: str | None = None
        # T042 slice 5e: the last typed task (task_id, context_snapshot_id) and the greeting label it drives.
        # The watcher thread writes the label; the panel reads it on the UI thread.
        self._task_ref: tuple[str, str] | None = None
        self._task_label: str | None = None
        self._task_stop: threading.Event | None = None

    # --- helpers --------------------------------------------------------

    def project_root(self) -> Path | None:
        root = self._project_root_getter()
        return Path(root) if root else None

    def _paths(self) -> RepoPaths | None:
        root = self.project_root()
        return RepoPaths(root=root.resolve()) if root else None

    def _voice_config_read_root(self) -> Path | None:
        """Project voice config if that file exists; else Hive checkout (portable walks up)."""
        from hive_planner.voice_bot import voice_bot_config_search_root

        return voice_bot_config_search_root(self.project_root())

    def _config_state(self) -> tuple[Any, str | None]:
        """Return (config, error). A broken config.json is reported, never silently defaulted.

        Settings still require a linked project. If that project has no voice file yet, seed
        from the Hive checkout so a GPU/mic save copies PersonaPlex instead of q8 defaults.
        """
        paths = self._paths()
        if paths is None:
            return None, None
        from hive_planner.voice_bot import voice_bot_config_path

        if voice_bot_config_path(paths).is_file():
            try:
                return load_voice_bot_config(paths), None
            except VoiceBotError as exc:
                return None, str(exc)
        root = self._voice_config_read_root()
        if root is None:
            return DEFAULT_VOICE_BOT_CONFIG, None
        try:
            return load_voice_bot_config(RepoPaths(root=root)), None
        except VoiceBotError as exc:
            return None, str(exc)

    def _config(self):
        return self._config_state()[0]

    def _listen_config_state(self) -> tuple[Any, str | None]:
        """Config for the mic/prestart: project file, else Hive checkout, else R21 defaults."""
        root = self._voice_config_read_root()
        if root is None:
            return DEFAULT_VOICE_BOT_CONFIG, None
        try:
            return load_voice_bot_config(RepoPaths(root=root)), None
        except VoiceBotError as exc:
            return None, str(exc)

    def _listen_config(self) -> Any:
        """Voice-layer config for talking. None when the chosen config file is invalid."""
        cfg, err = self._listen_config_state()
        self._listen_config_error = err
        return cfg

    def bridge_running(self) -> bool:
        paths = self._paths()
        return bool(paths is not None and bridge_is_live(paths))

    def _post_to_bridge(self, route: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        """Authenticated POST to the live bridge. Returns (0, error) instead of raising."""
        paths = self._paths()
        if paths is None:
            return 0, {"error": CODE_NO_PROJECT}
        try:
            endpoint = json.loads(bridge_endpoint_path(paths).read_text(encoding="utf-8"))
            token = bridge_token_path(paths).read_text(encoding="utf-8").strip()
            url = f"http://{endpoint['host']}:{int(endpoint['port'])}{route}"
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return 0, {"error": CODE_BRIDGE_UNREACHABLE, "message": str(exc)}
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        )
        # Spoken routes transcribe on the bridge (STT takes seconds, and the first model load longer),
        # so they get the spoken timeout. Other routes keep the short one.
        timeout = SPOKEN_REQUEST_TIMEOUT_S if route.endswith("/spoken") else REQUEST_TIMEOUT_S
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return int(resp.status), json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8") or "{}")
            except ValueError:
                payload = {}
            return int(exc.code), payload
        except (OSError, ValueError) as exc:
            return 0, {"error": CODE_BRIDGE_UNREACHABLE, "message": str(exc)}

    def _get_from_bridge(self, route: str, extra: dict[str, str] | None = None) -> tuple[int, dict[str, Any]]:
        """Authenticated GET to the live bridge. Returns (0, error) instead of raising."""
        paths = self._paths()
        if paths is None:
            return 0, {"error": CODE_NO_PROJECT}
        try:
            endpoint = json.loads(bridge_endpoint_path(paths).read_text(encoding="utf-8"))
            token = bridge_token_path(paths).read_text(encoding="utf-8").strip()
            query = urllib.parse.urlencode({"workspace": str(paths.root), **(extra or {})})
            url = f"http://{endpoint['host']}:{int(endpoint['port'])}{route}?{query}"
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return 0, {"error": CODE_BRIDGE_UNREACHABLE, "message": str(exc)}
        req = urllib.request.Request(url, method="GET", headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_S) as resp:
                return int(resp.status), json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8") or "{}")
            except ValueError:
                payload = {}
            return int(exc.code), payload
        except (OSError, ValueError) as exc:
            return 0, {"error": CODE_BRIDGE_UNREACHABLE, "message": str(exc)}

    def _pending_approval(self) -> dict[str, Any] | None:
        """The bridge's pending approval view, or None when none is pending or the bridge cannot say."""
        status, payload = self._get_from_bridge("/v1/approval")
        if status == 200 and payload.get("pending") is True:
            return payload
        return None

    def _workspace_body(self) -> dict[str, Any]:
        root = self.project_root()
        return {"workspace": str(root.resolve()) if root else ""}

    # --- panel controls -------------------------------------------------

    def status(self) -> dict[str, Any]:
        cfg, config_error = self._config_state()
        return {
            "project": str(self.project_root() or ""),
            "bridge_running": self.bridge_running(),
            "stt_provider": cfg.stt_provider if cfg else None,
            "voice_layer": cfg.voice_layer if cfg else "moshi",
            "audio_enabled": bool(cfg.audio_enabled) if cfg else False,
            "edits_enabled": bool(cfg.edits_enabled) if cfg else False,
            "input_device": cfg.input_device if cfg else None,
            "gpu_index": cfg.gpu_index if cfg else None,
            "config_error": config_error,
            "mcp_allowlist": dict(cfg.mcp_allowlist) if cfg else {},
            "mcp_server_states": self._mcp_server_states(cfg),
            "mcp_timeout_s": float(cfg.mcp_timeout_s) if cfg else 30.0,
            # Names only. Values (LLM_API_KEY) are secrets and are never shown or echoed.
            "moshi_rag_env_names": sorted(cfg.moshi_rag_env) if cfg and cfg.moshi_rag_env else [],
            # R40: name, kind, enabled, and check status only. Targets and API keys are not shown.
            "retrieval_sources": self._retrieval_source_rows(cfg),
            **self._speech_child_rows(cfg),
        }

    @staticmethod
    def _speech_child_rows(cfg: Any) -> dict[str, str]:
        return speech_child_inspect(cfg)

    def _retrieval_source_rows(self, cfg: Any) -> list[dict[str, str]]:
        """Per configured retrieval source: name, kind, enabled (R40). No network call; status is `not checked`."""
        if cfg is None or not cfg.retrieval_sources:
            return []
        from hive_planner.voice_retrieval import validate_sources

        return [
            {"name": s.name, "kind": s.kind, "enabled": "on" if s.enabled else "off", "status": "not checked"}
            for s in validate_sources(cfg.retrieval_sources)
        ]

    def retrieval_check_rows(self) -> list[dict[str, str]]:
        """Live wiring and connectivity check for every configured source (R40). Makes network calls; not for the card."""
        cfg, err = self._config_state()
        if err is not None or cfg is None:
            return [{"name": "-", "kind": "-", "status": "config_error", "detail": str(err)}]
        from hive_planner.voice_retrieval import check_all, validate_sources

        return check_all(validate_sources(cfg.retrieval_sources))

    def _mcp_server_states(self, cfg: Any) -> dict[str, str]:
        """Per allow-listed server: `ok` or the refusal code from `.cursor/mcp.json` (no call is made)."""
        root = self.project_root()
        if cfg is None or root is None:
            return {}
        return {
            server: (mcp_stdio_spec(root, server)[1] or "ok")
            for server in cfg.mcp_allowlist
        }

    def set_voice_setting_json(self, field_name: str, raw: str) -> tuple[bool, str]:
        """Save `mcp_allowlist` (JSON object) or `moshi_rag_env` (JSON object) to config.json.

        Blank saves the default (no MCP calls, or null RAG env). The config object's own validation
        decides what is accepted, so a bad name or value is refused and nothing is written.
        Values are never echoed back in the message.
        """
        if field_name not in ("mcp_allowlist", "moshi_rag_env", "retrieval_sources"):
            return False, "Unknown voice setting."
        paths = self._paths()
        if paths is None:
            return False, "Open a project before saving voice settings."
        cfg, err = self._config_state()
        if err is not None or cfg is None:
            return False, f"config.json is invalid; fix it before saving: {err}"
        text = (raw or "").strip()
        is_list = field_name == "retrieval_sources"
        default: Any = [] if is_list else ({} if field_name == "mcp_allowlist" else None)
        try:
            value = json.loads(text) if text else default
        except json.JSONDecodeError:
            shape = "a JSON list" if is_list else "a JSON object"
            return False, f"{field_name} must be {shape}."
        if is_list:
            if value is not None and not isinstance(value, list):
                return False, f"{field_name} must be a JSON list."
        elif value is not None and not isinstance(value, dict):
            return False, f"{field_name} must be a JSON object."
        if field_name == "moshi_rag_env" and value == {}:
            value = None
        try:
            updated = replace(cfg, **{field_name: value})  # __post_init__ validates the new value
            save_voice_bot_config(paths, updated)
            load_voice_bot_config(paths)
        except (VoiceBotError, TypeError) as exc:
            return False, str(exc)
        return True, f"Saved {field_name}. Values are not shown."

    def set_mcp_timeout_s(self, raw: str) -> tuple[bool, str]:
        """Save `mcp_timeout_s` (seconds, exclusive 0 through 600). Same validation as VoiceBotConfig."""
        paths = self._paths()
        if paths is None:
            return False, "Open a project before saving voice settings."
        cfg, err = self._config_state()
        if err is not None or cfg is None:
            return False, f"config.json is invalid; fix it before saving: {err}"
        text = (raw or "").strip()
        try:
            value = float(text)
        except ValueError:
            return False, "mcp_timeout_s must be a number of seconds from 0 to 600."
        try:
            updated = replace(cfg, mcp_timeout_s=value)
            save_voice_bot_config(paths, updated)
            load_voice_bot_config(paths)
        except (VoiceBotError, TypeError) as exc:
            return False, str(exc)
        return True, "Saved mcp_timeout_s."

    def prestart_moshi(self, gate: Callable[[Any], str | None] | None = None) -> threading.Thread | None:
        """Start the local Moshi server at launcher start, so the first mic press finds it ready.

        Runs the same **call** gate the mic uses (`moshi_call_gate`): preflight, start the child, and
        **keep** the `0x00` socket (R37 handover). The listen gate would handshake and close, so the
        first mic press paid the ~5 s handshake again. On a daemon thread so the panel stays
        responsive while the model loads. A held socket older than 30 s is still dropped. It does nothing unless the config is
        Moshi mode with `moshi_autostart`. A refusal becomes a notice; a mic press still runs the gate,
        so a failed prestart is retried there.
        """
        cfg = self._listen_config()
        if cfg is None or cfg.voice_layer != "moshi" or not cfg.moshi_autostart:
            return None
        run_gate = gate or moshi_call_gate

        def _run() -> None:
            code = run_gate(cfg)
            if code in GPU_REFUSAL_CODES:
                # Pressing the mic again cannot fix a missing or too-old card: say what is wrong, once.
                self._add_notice(f"Voice is off: {MOSHI_SPOKEN[code]} ({code})")
                return
            if code is not None:
                label = speech_child_inspect(cfg).get("speech_label") or "Speech child"
                self._add_notice(
                    f"{label} did not start at launch ({code}). The mic will try again when you press it."
                )
                return
            # PersonaPlex: 100 s of silence after handshake drives the unconditioned
            # demo CS voices (NAT/VAR). q8 still pre-warms.
            if str(getattr(cfg, "speech_child", "moshi_q8") or "moshi_q8") != "personaplex":
                self._start_prewarm(moshi_session_url(cfg.moshi_url, cfg))

        thread = threading.Thread(target=_run, name="moshi-prestart", daemon=True)
        thread.start()
        return thread

    def _start_prewarm(self, url: str) -> None:
        """After the gate passes: silence on a throwaway session, so the server's cold stall happens before the mic.

        A failure here is silent: the mic press still runs the gate and reports any real refusal.
        """
        stop = threading.Event()
        self._prewarm_stop = stop

        def _run() -> None:
            try:
                self._prewarm_fn(url, PREWARM_S, stop)
            except Exception:  # noqa: BLE001 - a pre-warm fault must not become a notice or kill the panel
                pass

        self._prewarm_thread = threading.Thread(target=_run, name="moshi-prewarm", daemon=True)
        self._prewarm_thread.start()

    def _stop_prewarm(self) -> None:
        """A mic press aborts a running pre-warm and waits for its socket to close, so the call gate
        does not handshake beside it."""
        stop, thread = self._prewarm_stop, self._prewarm_thread
        if stop is not None:
            stop.set()
        if thread is not None:
            thread.join(timeout=5.0)
        self._prewarm_thread = None
        self._prewarm_stop = None

    def on_mic(self, start: bool) -> str | None:
        """Mic toggle. Return None when accepted, or a refusal message the panel shows.

        Stop always succeeds. Start is refused until a real capture exists, so the
        panel never shows "listening" without a recording.
        """
        if not start:
            if self._talk_thread is not None:
                # Moshi call: the mic button ends the duplex call. No WAV is recorded or sent.
                note = self._stop_moshi_call()
                # A join timeout leaves the worker (and speaker) live. Keep mic_active and mute
                # until it actually ends, or the panel poll will unmute on a false mic_live drop.
                # Re-check is_alive: the worker can finish after join returns timeout.
                if self._moshi_worker_running():
                    return note
                self.mic_active = False
                self.on_mute(False)
                if note and "still shutting down" not in note:
                    self._add_notice(note)
                return None
            self.on_mute(False)
            if self._recorder is not None and self.mic_active:
                self._pending_audio = self._recorder.stop()
            self.mic_active = False
            audio, self._pending_audio = self._pending_audio, None
            if audio is None:
                return None
            # D18: the bridge submit (HTTP, up to 120 s) runs off the Tk main thread. A refusal arrives
            # as a notice, which the panel polls (D17), so the stop itself never waits on the bridge.
            self._start_typed_submit(audio)
            return None
        cfg = self._listen_config()
        if cfg is None:
            err = self._listen_config_error or "missing"
            return f"Mic off: voice config is invalid. {err}"
        if cfg.voice_layer == "moshi":
            return self._start_moshi_call(cfg)
        if not cfg.stt_provider:
            return (
                f"Mic off: speech input is not configured ({CODE_STT_NOT_CONFIGURED}). "
                "Set stt_provider in .hive/voice-bot/config.json, or type your instruction."
            )
        if self._recorder is None:
            return f"Mic capture is not wired yet ({CODE_MIC_CAPTURE_NOT_WIRED})."
        try:
            self._recorder.start()
        except OSError as exc:
            return f"Mic off: could not start recording ({exc})."
        self._note_device(self._recorder)
        self.mic_active = True
        return None

    def on_mute(self, muted: bool) -> bool:
        """Silence Moshi playback. The call stays up. Mic still flows. Hang-up and mic-off clear it."""
        self._speaker_muted = bool(muted)
        io = self._talk_io
        setter = getattr(io, "set_muted", None) if io is not None else None
        if callable(setter):
            setter(self._speaker_muted)
        return self._speaker_muted

    @property
    def speaker_muted(self) -> bool:
        return bool(self._speaker_muted)

    def _start_moshi_call(self, cfg: Any) -> str | None:
        """Start one duplex Moshi call on a worker thread (R36, R37). Refused when no handshake.

        The gate runs first, so a dead server is a refusal the panel shows, not a silent "listening".
        Live `0x02` text is only offered as tool proposals (R36, M3a); approvals come from speech (R38).
        """
        if self._moshi_worker_running():
            if self._talk_stop is not None and self._talk_stop.is_set():
                # D16: the prior worker was told to stop and has not exited yet. A second call must not
                # start beside it, and the panel must not show "listening" for it.
                return "The previous call is still shutting down. Try the mic again in a moment."
            self.mic_active = True
            return None
        # A launch pre-warm still holds the server's socket slot: abort it before the call gate runs.
        self._stop_prewarm()
        stop = threading.Event()
        io = self._io_factory(cfg.input_device)
        self._talk_io = io
        if self._speaker_muted:
            setter = getattr(io, "set_muted", None)
            if callable(setter):
                setter(True)
        self._talk_stop = stop
        self._talk_result = {}
        if self.project_root() is None:
            self._add_notice(
                f"No project is open ({CODE_NO_PROJECT}). You can talk; spoken tasks and approvals "
                "need an open project."
            )
        if not cfg.stt_provider:
            # Up front, not after the first sentence: utterances become tasks and approvals only with stt_provider.
            self._add_notice(
                f"Spoken tasks are off ({CODE_STT_NOT_CONFIGURED}): a sentence you say will not become a task "
                "or an approval. Type a task, or set stt_provider in .hive/voice-bot/config.json."
            )

        def _run() -> None:
            # The gate may start the Moshi server and wait for it (minutes on a cold start). It runs
            # here, not on the UI thread, so the panel stays responsive. A refusal is recorded as a
            # notice and the mic turns off; it is never shown as a live call.
            refused = False
            try:
                if self._autostart_bridge and self.project_root() is not None and not self.bridge_running():
                    # E3: spoken tasks and approvals need the bridge. A failed start is a notice, not a
                    # refused call: the audio call still runs and the spoken submit reports the gap.
                    started = self.start_bridge()
                    if not started.ok:
                        extra = f" {started.message}" if started.message else ""
                        self._add_notice(
                            f"Bridge did not start ({started.code}). Spoken tasks will not reach it. "
                            f"Start the bridge from the ⋯ menu.{extra}"
                        )
                def _gate() -> str | None:
                    fn = self._listen_gate
                    try:
                        return fn(cfg, abort=stop.is_set)
                    except TypeError:
                        return fn(cfg)

                # PersonaPlex 0x00 wait is the system-prompt prefill (G46), often tens of
                # seconds. Open the mic before that wait so speech during Connecting is
                # queued and sent when duplex starts. talk() must not reset an open queue.
                if io is not None:
                    try:
                        io.open()
                    except VoiceBotError as exc:
                        self._talk_result = {"error": str(exc)}
                        return
                    self._note_device(io)
                try:
                    code = _gate()
                finally:
                    # UX-1: the panel shows "Connecting..." until the gate answers, then "Listening...".
                    self._mic_connecting = False
                    self._connect_started = 0.0
                    self._connect_log_at = 0
                if stop.is_set():
                    # Stop was pressed while the gate was still waiting. Close the early
                    # mic and do not keep a timeout notice from that aborted wait.
                    drop_held_session()
                    if io is not None:
                        io.close()
                    self._talk_result = {}
                    return
                if code:
                    if io is not None:
                        io.close()
                    refused = True
                    self._talk_result = {"error": code}
                    self.mic_active = False  # state first, then the notice that reports it
                    self._add_notice(moshi_mic_gate_notice(code))
                    return
                self._talk_result = dict(
                    self._talk_fn(
                        moshi_session_url(cfg.moshi_url, cfg),
                        io,
                        stop=stop,
                        on_utterance=self._on_moshi_utterance,
                        tool_broker=_BridgeToolBroker(
                            self._post_fn,
                            self._workspace_body,
                            lambda: self._task_ref[1] if self._task_ref else "",
                            notify=self._add_notice,
                        ),
                    )
                )
            except VoiceBotError as exc:
                self._talk_result = {"error": str(exc)}
            except Exception as exc:  # noqa: BLE001 - a worker fault must reach the panel, not kill the app
                self._talk_result = {"error": f"moshi_call_failed: {exc}"}
            finally:
                # A call that ends on its own (socket drop, device fault) must not keep showing
                # "listening". Only the worker that is still the current call may clear the state.
                if self._talk_thread is threading.current_thread():
                    drop_held_session()
                    self.mic_active = False
                    self._talk_io = None
                    self.on_mute(False)
                    error = str(self._talk_result.get("error") or "")
                    if error and not refused and not stop.is_set():
                        self._add_notice(f"Call ended with an error ({error}). Start the mic to call again.")
                        self._talk_result = {}

        self.mic_active = True  # set before the worker starts, so a refusal can clear it
        from hive_planner.voice_moshi_server import SERVER_LOG

        try:
            self._connect_log_at = int(SERVER_LOG.stat().st_size)
        except OSError:
            self._connect_log_at = 0
        self._connect_started = time.monotonic()
        # R53e: no speech child of ours is up, so this connect loads the model. The percent uses the slow curve.
        self._connect_cold = bool(getattr(cfg, "moshi_autostart", False)) and not bool(getattr(SERVER, "running", False))
        self._mic_connecting = True  # UX-1: cleared by the worker once the gate returns
        self._talk_thread = threading.Thread(target=_run, name="moshi-call", daemon=True)
        self._talk_thread.start()
        return None

    def _note_device(self, source: Any) -> None:
        """R53b: say so when the saved microphone is missing and the system default was opened."""
        note = getattr(source, "device_notice", None)
        if isinstance(note, str) and note:
            self._add_notice(note)

    def _add_notice(self, note: str) -> None:
        """Keep the last five notices (refusals and results from worker threads)."""
        with self._notice_lock:
            self.call_notices.append(note)
            del self.call_notices[:-5]
            self._notice_seq += 1

    @property
    def mic_connecting(self) -> bool:
        """UX-1: True while the Moshi listen gate is still probing (the panel shows "Connecting...")."""
        return self._mic_connecting

    def connecting_percent(self) -> int | None:
        """0–99 while Connecting so the greeting is not a frozen label. None when not connecting."""
        if not self._mic_connecting:
            return None
        from hive_planner.voice_connect_progress import connecting_percent
        from hive_planner.voice_moshi_server import SERVER_LOG

        started = self._connect_started
        if started <= 0:
            return 0
        return connecting_percent(
            started,
            log_path=SERVER_LOG,
            after_size=self._connect_log_at,
            cold=bool(getattr(self, "_connect_cold", False)),
        )

    def notice_feed(self) -> tuple[int, str | None, bool]:
        """D17: (sequence, latest notice, mic live) for the panel's UI-thread poll."""
        with self._notice_lock:
            latest = self.call_notices[-1] if self.call_notices else None
            return self._notice_seq, latest, bool(self.mic_active)

    def activity_levels(self) -> tuple[float, float]:
        """(model, user) audio activity 0..1 for the orb, from the live call. (0.0, 0.0) when idle."""
        from hive_planner.voice_audio_inspect import audio_levels  # lazy: keeps the panel import light

        return audio_levels()

    def _on_moshi_utterance(self, pcm: Any, sample_rate: int) -> None:
        """T056 speech-to-task: one finished user utterance becomes a task or an approval reply.

        Runs on the mic thread, so the STT round trip happens on a worker thread. The utterance goes
        through `_submit_recording` (the same route as the WAV mic path): the bridge transcribes it
        with the pinned STT provider and creates a task. Moshi text is not used here (R36).
        """
        from hive_planner.voice_moshi import pcm_to_wav_bytes  # lazy: numpy only when a call runs

        try:
            wav = pcm_to_wav_bytes(pcm, sample_rate)
        except Exception as exc:  # noqa: BLE001 - a convert fault must not drop the live call
            self._add_notice(f"Utterance was not sent ({exc}).")
            return

        def _send() -> None:
            try:
                refusal = self._submit_recording(wav, moshi_live_call=True)
            except Exception as exc:  # noqa: BLE001 - a worker fault must reach the notice list
                refusal = f"Utterance was not sent ({exc})."
            self._add_notice(refusal or "Heard you. Sent to the bridge.")

        threading.Thread(target=_send, name="moshi-utterance", daemon=True).start()

    def _stop_moshi_call(self) -> str | None:
        """Stop the Moshi call and wait for its worker. Returns an error message if the call failed."""
        thread, stop = self._talk_thread, self._talk_stop
        self._mic_connecting = False
        self._connect_started = 0.0
        # Mute, then stop, then close the live socket. Closing first made recv report
        # moshi_unreachable on hang-up. drop_held_session only closes the spare handshake.
        self.on_mute(True)
        if stop is not None:
            stop.set()
        close_live_session()
        drop_held_session()
        if thread is not None:
            thread.join(timeout=5.0)
        if thread is not None and thread.is_alive():
            # D16: the worker outlived the join. Keep the reference so a new start is refused until it exits.
            return "The call is still shutting down. Try the mic again in a moment."
        self._talk_thread = None
        self._talk_stop = None
        self._talk_io = None
        error = str(self._talk_result.get("error") or "")
        self._talk_result = {}
        if error:
            return f"Call ended with an error ({error})."
        return None

    def _moshi_worker_running(self) -> bool:
        """True while the Moshi worker thread is still alive. Reaps a finished leftover thread."""
        thread = self._talk_thread
        if thread is not None and thread.is_alive():
            return True
        self._talk_thread = None
        self._talk_stop = None
        self._talk_io = None
        return False

    def _start_typed_submit(self, audio: bytes) -> None:
        """D18: send the typed-mic WAV on a worker thread. Only a refusal is recorded (as a notice)."""

        def _send() -> None:
            try:
                refusal = self._submit_recording(audio)
            except Exception as exc:  # noqa: BLE001 - a worker fault must reach the notice list
                refusal = f"Recording was not sent ({exc})."
            if refusal:
                self._add_notice(refusal)

        threading.Thread(target=_send, name="typed-mic-submit", daemon=True).start()

    def _submit_recording(self, audio: bytes, *, moshi_live_call: bool = False) -> str | None:
        """Slice 5d: write the WAV under the workspace, then POST its relative path to /v1/submit/spoken.

        Returns None when the bridge accepted it, else a refusal message the panel shows.
        """
        root = self.project_root()
        if root is None:
            return "Open a project first. The recording was not sent."
        if not self.bridge_running():
            return f"Bridge is not running ({CODE_BRIDGE_NOT_RUNNING}). The recording was not sent."
        request_id = str(uuid.uuid4())
        rel_dir = Path(".hive") / "voice-bot" / "recordings"
        wav_rel = rel_dir / f"{request_id}.wav"
        wav_abs = root.resolve() / wav_rel
        try:
            wav_abs.parent.mkdir(parents=True, exist_ok=True)
            wav_abs.write_bytes(audio)
        except OSError as exc:
            return f"Could not save the recording: {exc}"
        # A pending approval takes the recording as its reply (R6); otherwise it is a new instruction.
        pending = self._pending_approval()
        if pending is not None:
            body = {
                **self._workspace_body(),
                "task_id": str(pending.get("task_id") or ""),
                "request_id": str(pending.get("request_id") or ""),
                "wav_path": wav_rel.as_posix(),
                "moshi_live_call": moshi_live_call,
            }
            status, payload = self._post_fn("/v1/reply/spoken", body)
            # Accepted replies (approved, denied, answered) return None. A re-prompt or an
            # undelivered answer, and any bridge refusal, is shown so the user knows nothing ran.
            if status == 200 and payload.get("status") not in ("reprompt", "not_delivered"):
                return None
            code = payload.get("error", payload.get("status", status))
            return str(
                payload.get("message") or payload.get("spoken")
                or f"Approval reply was not accepted ({code})."
            )
        body = {
            **self._workspace_body(),
            "client_request_id": request_id,
            "wav_path": wav_rel.as_posix(),
            "mode": "ask",
            "moshi_live_call": moshi_live_call,
        }
        status, payload = self._post_fn("/v1/submit/spoken", body)
        if status == 200 and "intent" in payload:
            # R38 (M3): the bridge routed this speech to tool intent (approval, proposal, or re-prompt).
            # No task was created, so the panel shows what happened instead of "Heard you".
            return str(payload.get("spoken") or "Heard you. No task was created.")
        if status == 200:
            # Same greeting sync as typed submit (slice 5e): a spoken task is watched too.
            task_id = str(payload.get("task_id") or "")
            context_id = str(payload.get("context_snapshot_id") or "")
            if task_id and context_id:
                self._start_task_watch(task_id, context_id)
            return None
        code = str(payload.get("error", CODE_BRIDGE_UNREACHABLE))
        return str(payload.get("message") or payload.get("spoken") or f"Bridge did not accept the recording ({code}).")

    def on_end(self) -> EndCallResult:
        """Hang-up: mic off, interrupt playback when audio is on, then end the call on the bridge."""
        # D15: a WAV take still recording must be stopped here, or the capture stays open after hang-up.
        # The take is discarded: hang-up is not a submit.
        wav_recording = self.mic_active and self._talk_thread is None and self._recorder is not None
        had_moshi = self._talk_thread is not None
        if not had_moshi:
            self.mic_active = False
            if wav_recording:
                self._recorder.stop()
        self._pending_audio = None
        self._stop_task_watch()  # the greeting stops following the task when the call ends
        if had_moshi:
            self._stop_moshi_call()  # hang-up always stops the Moshi call, even without a bridge
        if self._moshi_worker_running():
            self.mic_active = True
            return EndCallResult(
                False,
                CODE_CALL_STILL_SHUTTING_DOWN,
                "The call is still shutting down. Try the hang-up again in a moment.",
            )
        self.mic_active = False
        self.on_mute(False)
        if self.project_root() is None:
            if had_moshi:
                return EndCallResult(True, CODE_CALL_ENDED, "Call ended.")
            return EndCallResult(False, CODE_NO_PROJECT, "No project open. Nothing to end.")
        if not self.bridge_running():
            return EndCallResult(False, CODE_BRIDGE_NOT_RUNNING, "Bridge is not running. Start the bridge first.")
        cfg = self._config()
        if cfg is not None and cfg.audio_enabled:
            self._post_fn("/v1/playback/interrupt", self._workspace_body())
        status, payload = self._post_fn("/v1/call/end", self._workspace_body())
        if status == 200:
            return EndCallResult(True, CODE_CALL_ENDED, "Call ended.")
        code = str(payload.get("error", CODE_BRIDGE_UNREACHABLE))
        return EndCallResult(False, code, str(payload.get("message", "Bridge did not end the call.")))

    def submit_typed(self, instruction: str) -> SubmitResult:
        """Side button (typed fallback, slice 5b): POST one instruction to the live bridge.

        Never reports success without a 200 from the bridge. A queued submit is still a success
        (the bridge accepted it); `task_id` is None in that case.
        """
        text = (instruction or "").strip()
        if self.project_root() is None:
            return SubmitResult(False, CODE_NO_PROJECT, "Open a project first. Nothing was sent.")
        if not text:
            return SubmitResult(False, CODE_EMPTY_INSTRUCTION, "Nothing to send. Type an instruction first.")
        if not self.bridge_running():
            return SubmitResult(
                False, CODE_BRIDGE_NOT_RUNNING, "Bridge is not running. Start the bridge first. Nothing was sent."
            )
        body = {
            **self._workspace_body(),
            "instruction": text,
            "client_request_id": str(uuid.uuid4()),
            "mode": "ask",
        }
        status, payload = self._post_fn("/v1/submit", body)
        if status == 200:
            self.last_instruction = text
            task_id = str(payload.get("task_id") or "") or None
            context_id = str(payload.get("context_snapshot_id") or "")
            if task_id and context_id:
                self._start_task_watch(task_id, context_id)
            if payload.get("status") == "queued":
                message = str(payload.get("spoken") or "Queued behind the active task.")
            elif task_id:
                message = f"Sent. Task {task_id} started."
            else:
                message = "Sent."
            return SubmitResult(True, CODE_SUBMITTED, message, task_id)
        code = str(payload.get("error", CODE_BRIDGE_UNREACHABLE))
        message = str(payload.get("message") or payload.get("spoken") or "Bridge did not accept the instruction.")
        return SubmitResult(False, code, message)

    # --- T042 slice 5e: greeting follows the last typed task -----------------

    def task_text(self) -> str | None:
        """Greeting label for the panel, or None for the normal greeting. Read on the UI thread."""
        return self._task_label

    def _start_task_watch(self, task_id: str, context_id: str) -> None:
        """Watch one task on a daemon thread. A new submit replaces the previous watch."""
        self._stop_task_watch()
        stop = threading.Event()
        self._task_stop = stop
        self._task_ref = (task_id, context_id)
        self._task_label = TASK_LABEL_WORKING
        threading.Thread(
            target=self._watch_task, args=(task_id, context_id, stop), name="task-watch", daemon=True
        ).start()

    def _stop_task_watch(self) -> None:
        stop, self._task_stop = self._task_stop, None
        if stop is not None:
            stop.set()
        self._task_label = None

    def _set_task_label(self, stop: threading.Event, label: str | None) -> None:
        """Write the label only while this watch is still the current one (a new submit wins)."""
        if self._task_stop is stop and not stop.is_set():
            self._task_label = label

    def _watch_task(self, task_id: str, context_id: str, stop: threading.Event) -> None:
        """Poll GET /v1/task until a terminal state, an error, a stop, or the watch limit."""
        deadline = time.monotonic() + TASK_WATCH_LIMIT_S
        while not stop.is_set() and time.monotonic() < deadline:
            status, view = self._get_from_bridge(
                "/v1/task", {"task_id": task_id, "context_snapshot_id": context_id}
            )
            state = str(view.get("state") or "")
            if status != 200 or state in TERMINAL_TASK_STATES:
                # Terminal, unknown task, or bridge gone: the greeting goes back to normal.
                self._set_task_label(stop, None)
                return
            self._set_task_label(stop, TASK_LABEL_APPROVAL if state == "awaiting_approval" else TASK_LABEL_WORKING)
            stop.wait(TASK_POLL_S)
        self._set_task_label(stop, None)

    def set_input_device(self, name: str | None) -> InputDeviceResult:
        """T042b: save `input_device` to config.json, then return the value reloaded from disk.

        Blank or whitespace saves null. A broken config.json is refused so it is never overwritten.
        """
        paths = self._paths()
        if paths is None:
            return InputDeviceResult(False, CODE_NO_PROJECT, None, "Open a project before choosing a microphone.")
        cfg, err = self._config_state()
        if err is not None or cfg is None:
            return InputDeviceResult(
                False,
                CODE_CONFIG_INVALID,
                None,
                f"config.json is invalid; fix it before saving the microphone: {err}",
            )
        value = (name or "").strip() or None
        try:
            save_voice_bot_config(paths, replace(cfg, input_device=value))
            reloaded = load_voice_bot_config(paths).input_device
        except VoiceBotError as exc:
            return InputDeviceResult(False, CODE_CONFIG_INVALID, None, str(exc))
        return InputDeviceResult(True, CODE_INPUT_DEVICE_SAVED, reloaded, "Microphone saved.")

    def set_gpu_index(self, index: int | None) -> GpuResult:
        """Save `gpu_index` (the GPU for the local Moshi server) to config.json, then reload it.

        Refused during a live Moshi call (the running server holds the current GPU). A running
        server is stopped so the next call starts it on the chosen GPU. Null means the CUDA default.
        """
        paths = self._paths()
        if paths is None:
            return GpuResult(False, CODE_NO_PROJECT, None, "Open a project before choosing a GPU.")
        cfg, err = self._config_state()
        if err is not None or cfg is None:
            return GpuResult(False, CODE_CONFIG_INVALID, None, f"config.json is invalid; fix it before saving the GPU: {err}")
        if self._talk_thread is not None and self._talk_thread.is_alive():
            label = speech_child_inspect(cfg).get("speech_label") or "speech child"
            return GpuResult(False, CODE_GPU_CALL_ACTIVE, cfg.gpu_index, f"End the {label} call before changing the GPU.")
        try:
            save_voice_bot_config(paths, replace(cfg, gpu_index=index))
            reloaded = load_voice_bot_config(paths).gpu_index
        except VoiceBotError as exc:
            return GpuResult(False, CODE_CONFIG_INVALID, None, str(exc))
        drop_held_session()  # a handshake held for the old server must not pass the next gate
        if SERVER.running:
            SERVER.stop()
        # GPU-X1: a live bridge owns its own Moshi child. Ask it to stop too, or the next call may pass on the old card.
        if self.bridge_running():
            status, payload = self._post_to_bridge("/v1/moshi/server/stop", {"workspace": str(paths.root)})
            if status != 200:
                return GpuResult(
                    False, CODE_GPU_BRIDGE_STOP_FAILED, reloaded,
                    f"GPU saved, but the voice bridge did not stop its {speech_child_inspect(cfg).get('speech_label') or 'speech child'}, "
                    "so it may still run on the old GPU. "
                    f"Restart the bridge. ({payload.get('error', 'bridge_error')})",
                )
        label = speech_child_inspect(cfg).get("speech_label") or "speech child"
        return GpuResult(True, CODE_GPU_SAVED, reloaded, f"GPU saved. It applies when {label} starts.")

    def start_bridge(self) -> BridgeResult:
        """Menu (slice 5c): start `voice-bot bridge` for the project and wait until it answers.

        Refuses when no project is open or a live bridge already exists. Reports failure if the
        process exits or does not answer within BRIDGE_START_TIMEOUT_S. Never reports success
        without a live endpoint.
        """
        root = self.project_root()
        if root is None:
            return BridgeResult(False, CODE_NO_PROJECT, "Open a project first. The bridge needs a project.")
        if self.bridge_running():
            return BridgeResult(False, CODE_BRIDGE_ALREADY_RUNNING, "A bridge is already running for this project.")
        try:
            proc = self._spawn(bridge_command(root), str(root.resolve()))
        except OSError as exc:
            return BridgeResult(False, CODE_BRIDGE_START_FAILED, f"Could not start the bridge: {exc}")
        self._bridge_proc = proc
        deadline = time.monotonic() + BRIDGE_START_TIMEOUT_S
        while True:
            exit_code = proc.poll()
            if exit_code is not None:
                self._stop_owned(kill=False)
                return BridgeResult(
                    False,
                    CODE_BRIDGE_START_FAILED,
                    f"The bridge exited during start (exit code {exit_code}). Check the project's voice-bot setup.",
                )
            if self.bridge_running():
                return BridgeResult(True, CODE_BRIDGE_STARTED, "Bridge started.")
            if time.monotonic() >= deadline:
                self._stop_owned(kill=True)
                return BridgeResult(False, CODE_BRIDGE_START_FAILED, "The bridge did not answer in time. Stopped it.")
            time.sleep(BRIDGE_START_POLL_S)

    def stop_bridge(self) -> BridgeResult:
        """Menu (slice 5c): clean stop of the bridge this launcher started (close stdin, then wait)."""
        if self._bridge_proc is not None:
            self._stop_owned(kill=False)
            return BridgeResult(True, CODE_BRIDGE_STOPPED, "Bridge stopped.")
        if self.bridge_running():
            return BridgeResult(
                False,
                CODE_BRIDGE_NOT_OWNED,
                "This bridge was not started from the launcher. Stop it from where it was started.",
            )
        return BridgeResult(False, CODE_BRIDGE_NOT_RUNNING, "Bridge is not running.")

    def _stop_owned(self, *, kill: bool) -> None:
        proc, self._bridge_proc = self._bridge_proc, None
        if proc is None:
            return
        try:
            if kill:
                proc.kill()
                proc.wait()
                return
            try:
                if proc.stdin is not None:
                    proc.stdin.close()
            except (OSError, ValueError, AttributeError):
                pass
            try:
                proc.wait(timeout=BRIDGE_STOP_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        finally:
            log = getattr(proc, "_hive_stderr_log", None)
            if log is not None:
                try:
                    log.close()
                except OSError:
                    pass

    def shutdown(self) -> None:
        """App close: end the call, stop the bridge this launcher started, and unload every speech model, so
        nothing keeps the GPU. One step failing does not skip the rest, and nothing is raised."""
        steps: list[Callable[[], object]] = [self._stop_moshi_call] if self._talk_thread is not None else []
        steps += [self._stop_prewarm, drop_held_session, lambda: self._stop_owned(kill=False),
                  SERVER.stop, LLM.stop, ENCODER.stop]
        for step in steps:
            try:
                step()
            except Exception:  # noqa: BLE001 - the app is closing; the rest must still be released
                pass

    def back_target(self) -> str:
        """Header back arrow: focus returns to the main shell. The panel stays visible."""
        return "main_shell"

    def menu_text(self) -> str:
        s = self.status()
        lines = [
            f"Project: {s['project'] or 'none'}",
            f"Bridge: {'running' if s['bridge_running'] else 'not running'}",
            f"Voice layer (voice_layer): {s['voice_layer']}",
            f"Speech child: {s.get('speech_label') or s.get('speech_child') or 'unknown'}",
            f"Speech input (stt_provider): {s['stt_provider'] or 'off (typed only)'}",
            f"Audio playback (audio_enabled): {'on' if s['audio_enabled'] else 'off'}",
        ]
        if s["config_error"]:
            lines.append(f"Config error (fix config.json; speech values above are not loaded): {s['config_error']}")
        return "\n".join(lines)

