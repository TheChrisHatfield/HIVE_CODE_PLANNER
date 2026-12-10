"""Hive-owned Moshi server lifecycle (OD-1 revised 2026-11-14, operator choice: Hive starts it).

When `moshi_autostart` is true and `moshi_url` points at loopback, a listen-gate probe that finds
no handshake starts `python -m moshi.server --host H --port P` as a child process and waits for
the handshake. The child is stopped at interpreter exit. Non-loopback URLs are never started.

The model still runs in its own process: the upstream server owns the GPU and the weights. Hive
only starts, waits for, and stops that process. It never imports the model.
"""

from __future__ import annotations

import http.client
import atexit
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from hive_planner.local_http import open_url
from hive_planner.gpu_router.voice import (
    encoder_conflicts_with_speech,
    occupy_voice_gpus,
    resolved_encoder_device,
)
from hive_planner.child_job import ChildJob, contain
from hive_planner.voice_gpu import GPU_ORDER_ENV, apply_gpu_env, drop_cuda_env_keys
from hive_planner.voice_moshi_generation import RETRIEVAL_ENV
from hive_planner.voice_retrieval import SOURCES_ENV, sources_env_value

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def hive_owned_env_stale(
    proc: Any,
    *,
    want_kind: str | None = None,
    want_pythonpath: str | None = None,
) -> bool:
    """True when Hive started `proc` and kind or PYTHONPATH no longer matches this Listen."""
    if not bool(getattr(proc, "running", False)):
        return False
    if want_kind is not None and getattr(proc, "_launch_kind", None) != want_kind:
        return True
    want = str(want_pythonpath or "").strip() or None
    if want is not None and getattr(proc, "_child_pythonpath", None) != want:
        return True
    return False


def child_launch_kind(command: list[str]) -> str:
    """Which Hive speech launcher this argv is (`personaplex`, `moshi_q8`, or `bare`)."""
    text = " ".join(str(part) for part in command)
    if "personaplex_server.py" in text:
        return "personaplex"
    if "moshi_q8_server.py" in text:
        return "moshi_q8"
    return "bare"


def moshi_http_up(url: str, timeout: float = 1.5) -> bool:
    """True when the Moshi HTTP origin answers. Does not open /api/chat or send 0x00."""
    import urllib.error
    import urllib.request

    text = str(url or "").strip()
    lowered = text.lower()
    if lowered.startswith("ws://"):
        text = "http://" + text[5:]
    elif lowered.startswith("wss://"):
        text = "https://" + text[6:]
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    origin = f"{parsed.scheme}://{parsed.netloc}/"
    try:
        open_url(origin, timeout).close()
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        return False
    return True


DEFAULT_PORT = 8998
# First start loads the model. A cold PersonaPlex start measured 231 s on the host (2026-12-08),
# 193 s of it reading weights, so 240 s refused a healthy child. The wait still ends at once
# when the child exits or the call is stopped (R53c).
READY_TIMEOUT_S = 600.0
POLL_S = 1.0
STOP_TIMEOUT_S = 10.0


def _hidden_child_kwargs() -> dict[str, Any]:
    """Windows: no console. Do not set STARTF_USESHOWWINDOW — Win11 Terminal still opens."""
    if sys.platform != "win32":
        return {}
    return {
        "creationflags": subprocess.CREATE_NO_WINDOW,
        "stdin": subprocess.DEVNULL,
    }


_PY_EXE_CACHE: dict[tuple[str, str], str] = {}


def _prefer_windowless(exe: str) -> str:
    """pythonw.exe has no console; stdout still goes to the Moshi log file."""
    path = Path(exe)
    if path.name.lower() != "python.exe":
        return exe
    sibling = path.with_name("pythonw.exe")
    return str(sibling) if sibling.is_file() else exe


def _local_python311_windowless() -> str | None:
    """Usual Windows 3.11 install, so Listen never has to run py.exe."""
    roots: list[Path] = []
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        roots.append(Path(local) / "Programs" / "Python" / "Python311")
    for env_name in ("ProgramFiles", "ProgramFiles(x86)"):
        raw = os.environ.get(env_name, "")
        if raw:
            roots.append(Path(raw) / "Python311")
    for root in roots:
        for name in ("pythonw.exe", "python.exe"):
            cand = root / name
            try:
                if cand.is_file():
                    return _prefer_windowless(str(cand))
            except OSError:
                continue
    which_w = shutil.which("pythonw")
    if which_w:
        return which_w
    return None


def _python_exe_for_py(py: str, version: str) -> str | None:
    """Resolve `py -3.11` to python.exe so the py launcher does not open a console."""
    key = (py, version)
    cached = _PY_EXE_CACHE.get(key)
    if cached:
        if Path(cached).is_file():
            return cached
        _PY_EXE_CACHE.pop(key, None)
    try:
        result = subprocess.run(
            [py, version, "-c", "import sys; print(sys.executable)"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            check=False,
            **_hidden_child_kwargs(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if getattr(result, "returncode", 1) != 0:
        return None
    lines = (result.stdout or "").strip().splitlines()
    path = lines[-1].strip() if lines else ""
    if path and Path(path).is_file():
        _PY_EXE_CACHE[key] = path
        return path
    return None


def argv_for_hidden_child(command: list[str]) -> list[str]:
    """Replace a leading `py -3.11` with the real python.exe. Other argv is unchanged."""
    if not command:
        return command
    name = Path(command[0]).name.lower()
    if name not in {"py", "py.exe"}:
        if name == "python.exe":
            return [_prefer_windowless(command[0]), *command[1:]]
        return command
    rest = command[1:]
    version = "-3.11"
    if rest and rest[0].startswith("-") and len(rest[0]) > 1 and rest[0][1].isdigit():
        version = rest[0]
        rest = rest[1:]
    python = _local_python311_windowless()
    if not python:
        python = _python_exe_for_py(command[0], version)
    if not python:
        return command
    return [_prefer_windowless(python), *rest]


def child_python_cmd() -> list[str]:
    """Argv prefix for a Hive-started Moshi child (not HivePlanner.exe).

    A windowed parent (`pythonw.exe`) still starts `python.exe` when that sibling exists, so the
    child's stdout/stderr can go to `moshi-server.log`. Same directory, same version.
    A frozen portable parent cannot run q8 as `HivePlanner.exe script.py`. It uses
    pythonw.exe (no console). It must not run py.exe — Windows Terminal stays open
    after that helper exits 0.
    """
    if getattr(sys, "frozen", False):
        local = _local_python311_windowless()
        if local:
            return [local]
        python = shutil.which("pythonw") or shutil.which("python")
        if python:
            return [_prefer_windowless(python)]
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        console = exe.with_name("python.exe")
        if console.is_file():
            return [str(console)]
    return [str(exe)]


def child_python() -> str:
    """First token of `child_python_cmd` (tests and log lines)."""
    return child_python_cmd()[0]


def server_command(url: str) -> list[str]:
    """The exact command Hive runs for a loopback `moshi_url`."""
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or DEFAULT_PORT
    return [*child_python_cmd(), "-m", "moshi.server", "--host", host, "--port", str(port)]


def q8_launcher_path() -> Path:
    """`moshi_q8_server.py` beside the repo, or unpacked from a portable `_MEIPASS`."""
    names: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        names.append(Path(meipass) / "scripts" / "moshi_q8_server.py")
    names.append(Path(__file__).resolve().parents[2] / "scripts" / "moshi_q8_server.py")
    if getattr(sys, "frozen", False):
        names.append(Path(sys.executable).resolve().parent / "scripts" / "moshi_q8_server.py")
    for path in names:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return names[0]


Q8_LAUNCHER = Path(__file__).resolve().parents[2] / "scripts" / "moshi_q8_server.py"
Q8_DEVICE = "cuda:0"
PERSONAPLEX_LAUNCHER = Path(__file__).resolve().parents[2] / "scripts" / "personaplex_server.py"


def q8_server_command(url: str, cfg: Any) -> list[str]:
    """The command Hive runs for a loopback `moshi_url` when the four q8 config keys are set (A3c).

    Runs `scripts/moshi_q8_server.py` as a child; the model loads in that child, never in HIVE.
    """
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or DEFAULT_PORT
    return [
        *child_python_cmd(),
        str(q8_launcher_path()),
        "--host", host, "--port", str(port), "--device", Q8_DEVICE,
        "--q8", cfg.moshi_q8_weights,
        "--mimi", cfg.moshi_mimi_weights,
        "--tokenizer", cfg.moshi_tokenizer,
        "--config", cfg.moshi_model_config,
    ]


def personaplex_launcher_path() -> Path:
    """`personaplex_server.py` beside the repo, or unpacked from a portable `_MEIPASS`."""
    names: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        names.append(Path(meipass) / "scripts" / "personaplex_server.py")
    names.append(Path(__file__).resolve().parents[2] / "scripts" / "personaplex_server.py")
    if getattr(sys, "frozen", False):
        names.append(Path(sys.executable).resolve().parent / "scripts" / "personaplex_server.py")
    for path in names:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return names[0]


def personaplex_voice_prompt_dir(cfg: Any) -> str | None:
    raw = str(getattr(cfg, "personaplex_voice_prompt", "") or "").strip()
    if not raw:
        return None
    return str(Path(raw).expanduser().parent)


def personaplex_handshake_url(url: str, cfg: Any) -> str:
    """Every PersonaPlex probe/hold/open URL includes text_prompt and voice_prompt (G121)."""
    from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

    parsed = urlparse(str(url))
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query["text_prompt"] = str(getattr(cfg, "personaplex_text_prompt", "") or "").strip()
    voice = str(getattr(cfg, "personaplex_voice_prompt", "") or "").strip()
    query["voice_prompt"] = Path(voice).name if voice else ""
    return urlunparse(parsed._replace(query=urlencode(query)))


def moshi_session_url(url: str, cfg: Any) -> str:
    """Probe/hold/open URL: PersonaPlex always carries prompt query keys (G121)."""
    if str(getattr(cfg, "speech_child", "moshi_q8") or "moshi_q8") == "personaplex":
        return personaplex_handshake_url(url, cfg)
    return str(url)


def speech_cli_url(cfg: Any, override: str | None = None) -> str:
    """CLI `moshi-talk` / `moshi-probe` URL: explicit `--url` wins; else G121 session URL."""
    text = str(override or "").strip()
    if text:
        return text
    return moshi_session_url(str(getattr(cfg, "moshi_url", "") or ""), cfg)


def personaplex_server_command(url: str, cfg: Any) -> list[str]:
    """NVIDIA argv for `scripts/personaplex_server.py`. No --q8 / --config / --max-reference-tokens."""
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or DEFAULT_PORT
    cmd = [
        *child_python_cmd(),
        str(personaplex_launcher_path()),
        "--host", host, "--port", str(port), "--device", "cuda",
        "--moshi-weight", str(cfg.personaplex_weights),
        "--mimi-weight", str(cfg.personaplex_mimi),
        "--tokenizer", str(cfg.personaplex_tokenizer),
        "--static", "none",
    ]
    voice_dir = personaplex_voice_prompt_dir(cfg)
    if voice_dir:
        cmd.extend(["--voice-prompt-dir", voice_dir])
    return cmd


Q8_RAG_ENV = ("REFERENCE_ENCODER_URL", "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL_NAME")


def personaplex_pythonpath(prior: str, src: str) -> str:
    """Working-copy PYTHONPATH for PersonaPlex speech and encoder.

    Keep extra dirs from `moshi_rag_env` (xformers stubs). Drop `moshi-rag-src`.
    """
    src_path = Path(src)
    try:
        src_res = src_path.resolve()
    except OSError:
        src_res = src_path
    kept: list[str] = []
    seen: set[str] = set()
    for entry in str(prior or "").split(os.pathsep):
        text = entry.strip()
        if not text:
            continue
        path = Path(text)
        try:
            if not path.is_dir():
                continue
            resolved = path.resolve()
        except OSError:
            continue
        key = str(resolved).lower()
        if key in seen:
            continue
        posix = resolved.as_posix().lower()
        if "moshi-rag-src" in posix:
            continue
        if resolved == src_res:
            continue
        seen.add(key)
        kept.append(str(path))
    kept.append(str(src_path))
    return os.pathsep.join(kept)


def q8_missing_env(environ: Any) -> list[str]:
    """Names of the moshi-rag env vars the q8 launcher needs that are unset or blank (C, pre-spawn).

    The upstream child exits without them, which surfaces as a generic `moshi_server_exited`.
    Checking first lets the panel say which setting is missing.
    """
    return [name for name in Q8_RAG_ENV if not str(environ.get(name, "")).strip()]


def moshi_child_env(environ: Any, cfg: Any) -> dict[str, str]:
    """Environment for the q8 child (E): inherited env overlaid with non-blank `moshi_rag_env` values.

    Config wins over the inherited value. The result is used for every pre-spawn check and the spawn,
    so the checks see exactly what the child will get.
    """
    merged = {str(key): str(value) for key, value in dict(environ or {}).items() if str(key)}
    for name, value in (getattr(cfg, "moshi_rag_env", None) or {}).items():
        if str(value).strip():
            merged[name] = str(value)
    # R40 Moshi-turn injection: the child gets the validated retrieval sources, never an inherited stale list.
    sources_json = sources_env_value(getattr(cfg, "retrieval_sources", None))
    if sources_json is None:
        merged.pop(SOURCES_ENV, None)
    else:
        merged[SOURCES_ENV] = sources_json
    # A/B switch: config `retrieval_enabled` is the only source. The launcher reads HIVE_RETRIEVAL_ENABLED.
    merged[RETRIEVAL_ENV] = "1" if bool(getattr(cfg, "retrieval_enabled", True)) else "0"
    if str(getattr(cfg, "speech_child", "moshi_q8") or "moshi_q8") == "personaplex":
        src = str(getattr(cfg, "personaplex_src", "") or "").strip()
        if src and Path(src).is_dir():
            merged["PYTHONPATH"] = personaplex_pythonpath(merged.get("PYTHONPATH", ""), src)
        # PersonaPlex has no STT worker; do not inherit the q8 child's HIVE_STT_* flags.
        merged["HIVE_STT_WORKER"] = "0"
        for stt_name in ("HIVE_STT_INT8", "HIVE_STT_DEVICE", "HIVE_STT_NO_GRAPH"):
            merged.pop(stt_name, None)
        if not bool(getattr(cfg, "retrieval_enabled", True)):
            merged["HIVE_REF_DISABLE"] = "1"
    # GPU selection (Settings gpu_index): CUDA_VISIBLE_DEVICES pins the child to one card. Null is a no-op.
    return apply_gpu_env(merged, getattr(cfg, "gpu_index", None))


def encoder_child_env(environ: Any, cfg: Any = None) -> dict[str, str]:
    """Env for `moshi.server_conditioner`. Must see every nvidia-smi index.

    The q8 Moshi child is pinned with `CUDA_VISIBLE_DEVICES` (Settings `gpu_index`). That same
    mapping is reused for preflight, but the encoder process has to keep `--cuda-device 1` as
    physical GPU 1. Stripping the Moshi pin is the offload: Moshi stays on its card; encoder
    (and the operator LLM) stay off it.

    `PYTHONPATH` is whatever the speech-child env already has: Moshi-RAG source for
    `moshi_q8`, PersonaPlex working copy for `personaplex` (PP0.3 / PP19). Do not
    rewrite it back to `moshi-rag-src` when the speech child is PersonaPlex.
    """
    del cfg
    merged = drop_cuda_env_keys(dict(environ or {}))
    merged[GPU_ORDER_ENV] = "PCI_BUS_ID"
    if not str(merged.get("HF_HUB_ENABLE_HF_TRANSFER", "")).strip():
        merged["HF_HUB_ENABLE_HF_TRANSFER"] = "0"
    return merged


def moshi_pythonpath_missing(environ: Any) -> list[str]:
    """Problems with `PYTHONPATH` the q8 child needs (B, pre-spawn). Filesystem only; never imports moshi.

    A blank `PYTHONPATH` returns `["PYTHONPATH"]`. Otherwise returns each entry that is not an existing
    directory. The q8 child needs the moshi-rag source on this path, so a bad entry would fail at import.
    """
    raw = str(environ.get("PYTHONPATH", "")).strip()
    if not raw:
        return ["PYTHONPATH"]
    entries = [entry.strip() for entry in raw.split(os.pathsep) if entry.strip()]
    return [entry for entry in entries if not Path(entry).is_dir()]


RAG_LLM_PROBE_TIMEOUT_S = 3.0


def rag_llm_reachable(environ: Any, timeout: float = RAG_LLM_PROBE_TIMEOUT_S) -> bool:
    """True when `LLM_BASE_URL` can serve (not merely bound). Pre-spawn check for the q8 child.

    Moshi-RAG's upstream warmup POSTs to this OpenAI-compatible endpoint. A dead endpoint otherwise
    shows up later as a child that exits or never becomes ready. Connection failures are unreachable.
    401/4xx means something is listening (api-key). 503 Loading model is not ready.
    """
    import urllib.error
    import urllib.request

    base = str(environ.get("LLM_BASE_URL", "")).strip().rstrip("/")
    if not base:
        return False
    try:
        open_url(f"{base}/models", timeout).close()
    except urllib.error.HTTPError as exc:
        # 401/4xx: listening (api-key). 503 Loading model: not ready for q8 warmup.
        return exc.code != 503
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        return False
    return True


def _any_http_answer(base: str, timeout: float) -> bool:
    """True when `base` answers any HTTP request. Only connection-level failures count as down."""
    import urllib.error
    import urllib.request

    try:
        open_url(base, timeout).close()
    except urllib.error.HTTPError:
        return True  # a status code means something is listening (HTTPError subclasses URLError)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        return False
    return True


def reference_encoder_reachable(environ: Any, timeout: float = RAG_LLM_PROBE_TIMEOUT_S) -> bool:
    """True when `REFERENCE_ENCODER_URL` answers at all (any HTTP status). Pre-spawn check (D1).

    Moshi-RAG injects retrieved text through this conditioner service. Hive starts a loopback
    encoder when `encoder_autostart` is on; a dead encoder would otherwise leave the speech child
    running with retrieval silently unable to inject.
    """
    base = str(environ.get("REFERENCE_ENCODER_URL", "")).strip().rstrip("/")
    if not base:
        return False
    return _any_http_answer(base, timeout)


def voice_stack_probe(cfg: Any, environ: Any | None = None) -> dict[str, Any]:
    """HTTP reachability plus expected PYTHONPATH. Probe only; does not start children.

    `rag_stack_reachable` is encoder+LLM when retrieval is on (idle speech is allowed).
    `stack_reachable` still requires the speech websocket.
    """
    from hive_planner.voice_bot import speech_child_inspect

    env = moshi_child_env(environ if environ is not None else os.environ, cfg)
    retrieval_on = bool(getattr(cfg, "retrieval_enabled", True))
    listening = moshi_http_up(str(getattr(cfg, "moshi_url", "") or ""))
    encoder_http = reference_encoder_reachable(env)
    llm_http = rag_llm_reachable(env)
    child = speech_child_inspect(cfg)
    enc_url = str(env.get("REFERENCE_ENCODER_URL", "") or "").strip()
    llm_url = str(env.get("LLM_BASE_URL", "") or "").strip()
    encoder_needed = retrieval_on and bool(enc_url)
    llm_needed = retrieval_on and bool(llm_url)
    rag_ok = (not encoder_needed or encoder_http) and (not llm_needed or llm_http)
    return {
        **child,
        "moshi_http": listening,
        "speech_http": listening,
        "encoder": encoder_http,
        "llm": llm_http,
        "moshi_url": getattr(cfg, "moshi_url", None),
        "encoder_url": env.get("REFERENCE_ENCODER_URL"),
        "llm_base_url": env.get("LLM_BASE_URL"),
        "want_pythonpath": str(env.get("PYTHONPATH", "") or ""),
        "retrieval_enabled": retrieval_on,
        "rag_stack_reachable": bool(rag_ok),
        "stack_reachable": bool(listening and rag_ok),
        "encoder_probe": "http_any",
        "llm_probe": "v1_models",
    }


def is_loopback(url: str) -> bool:
    return (urlparse(url).hostname or "") in LOOPBACK_HOSTS


class MoshiServerProcess:
    """Owns at most one child Moshi server started by Hive."""

    def __init__(
        self,
        *,
        popen: Callable[..., subprocess.Popen] = subprocess.Popen,
        command: Callable[[str], list[str]] = server_command,
        ready_timeout_s: float = READY_TIMEOUT_S,
        poll_s: float = POLL_S,
        log_path: Path | None = None,
    ) -> None:
        self._popen = popen
        self._command = command
        self._ready_timeout_s = ready_timeout_s
        self._poll_s = poll_s
        # None sends child output to DEVNULL. Set, stdout and stderr append to this file (R37).
        self._log_path = log_path
        self._proc: subprocess.Popen | None = None
        self._job: ChildJob | None = None  # holds the child and its workers; they die with Hive, however it ends
        self._launch_kind: str | None = None
        self._child_pythonpath: str | None = None
        # Serializes starts: the launcher's startup prestart and a mic press must not spawn two children.
        self._start_lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def ensure(
        self,
        url: str,
        is_ready: Callable[[str], bool],
        launch: Callable[[str], list[str]] | None = None,
        env: dict[str, str] | None = None,
        cwd: str | Path | None = None,
        abort: Callable[[], bool] | None = None,
    ) -> str | None:
        """Same contract as `_ensure_unlocked`, one caller at a time (a second caller waits, then sees it ready)."""
        with self._start_lock:
            return self._ensure_unlocked(url, is_ready, launch, env, cwd, abort=abort)

    def _ensure_unlocked(
        self,
        url: str,
        is_ready: Callable[[str], bool],
        launch: Callable[[str], list[str]] | None = None,
        env: dict[str, str] | None = None,
        cwd: str | Path | None = None,
        abort: Callable[[], bool] | None = None,
    ) -> str | None:
        """Return None once `is_ready(url)` is true, starting the server if needed.

        `launch` overrides the default command for this start only (A3c: the q8 launcher).
        `env` (E) is the child environment for this start; None inherits the parent environment.
        Otherwise return a refusal code: `moshi_unreachable` (remote URL, never started),
        `moshi_server_exited` (child died during startup), or `moshi_server_timeout`.
        Hang-up sets `abort` so this wait does not keep opening chat sockets after the mic is off.
        """
        if abort is not None and abort():
            return "moshi_unreachable"
        if is_ready(url):
            if abort is not None and abort():
                return "moshi_unreachable"
            return None
        if abort is not None and abort():
            # Hang-up during the first probe must not spawn a child.
            return "moshi_unreachable"
        if not is_loopback(url):
            return "moshi_unreachable"
        if not self.running:
            log = None
            out: Any = subprocess.DEVNULL
            if self._log_path is not None:
                self._log_path.parent.mkdir(parents=True, exist_ok=True)
                log = open(self._log_path, "ab")  # noqa: SIM115 - child keeps its own handle
                out = log
            kwargs: dict = {"stdout": out, "stderr": out}
            if env is not None:
                kwargs["env"] = env
            if cwd is not None:
                kwargs["cwd"] = str(cwd)
            kwargs.update(_hidden_child_kwargs())
            if "stdin" not in kwargs:
                kwargs["stdin"] = subprocess.DEVNULL
            command = argv_for_hidden_child(launch(url) if launch is not None else self._command(url))
            try:
                try:
                    self._end_job()  # workers left by a server that died on its own
                    proc = self._popen(command, **kwargs)
                    # contained before it is published: a stop() that sees the child also sees its job
                    self._job = contain(proc)
                    self._proc = proc
                    self._launch_kind = child_launch_kind(command)
                    self._child_pythonpath = str((env or {}).get("PYTHONPATH", "") or "").strip() or None
                except OSError:
                    # Missing interpreter/script: a gate code, not an uncaught worker exception.
                    self._proc = None
                    self._launch_kind = None
                    self._child_pythonpath = None
                    return "moshi_server_exited"
            finally:
                if log is not None:
                    log.close()
        deadline = time.monotonic() + self._ready_timeout_s
        while time.monotonic() < deadline:
            if abort is not None and abort():
                return "moshi_unreachable"
            proc = self._proc  # read once: stop() on another thread (app close) can clear it at any moment
            if proc is None or proc.poll() is not None:
                self._proc = None
                self._end_job()
                return "moshi_server_exited"
            if is_ready(url):
                if abort is not None and abort():
                    return "moshi_unreachable"
                return None
            time.sleep(self._poll_s)
        return "moshi_server_timeout"

    def _end_job(self) -> None:
        job, self._job = self._job, None
        if job is not None:
            job.end()

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        # taken now, not after the wait below: a restart in the meantime has a job of its own, which must live
        job, self._job = self._job, None
        self._launch_kind = None
        self._child_pythonpath = None
        try:
            if proc is not None and proc.poll() is None:
                self._stop_child(proc)
        finally:
            if job is not None:
                job.end()  # anything the child started is still holding the GPU: end it too

    def _stop_child(self, proc: subprocess.Popen) -> None:
        proc.terminate()
        try:
            proc.wait(STOP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            kill_process_tree(proc)
            # D24: reap the killed child before returning so a restart cannot race its socket or GPU.
            try:
                proc.wait(STOP_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                pass


def kill_process_tree(
    proc: subprocess.Popen,
    *,
    platform: str = sys.platform,
    run: Callable[..., Any] = subprocess.run,
) -> None:
    """Kill the child and, on Windows, its descendants (D24).

    `Popen.terminate()` and `kill()` on Windows reach only the parent process, so a model worker
    spawned by the server could keep the GPU after Hive stops. `taskkill /T` walks the tree.
    """
    if platform == "win32":
        try:
            run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                timeout=STOP_TIMEOUT_S,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        proc.kill()
    except OSError:
        pass


def encoder_gpu_conflict(cfg: Any, environ: Any = None) -> str | None:
    """When a live encoder would share the speech card, stop a Hive-owned encoder and refuse.

    Does not treat an invalid Settings ``gpu_index`` as a reason to kill an encoder that is
    already up (speech never placed). Spawn of a *new* encoder still uses
    ``encoder_cuda_device_for_spawn``.
    """
    env = {str(k): str(v) for k, v in dict(environ or {}).items() if str(k)} if environ is not None else None
    plan = occupy_voice_gpus(cfg, environ=env)
    if not encoder_conflicts_with_speech(plan):
        return None
    if bool(getattr(ENCODER, "running", False)):
        ENCODER.stop()
    return "encoder_gpu_forbidden"


def encoder_cuda_device_for_spawn(cfg: Any, environ: Any = None) -> int | None:
    """Occupancy-aware encoder GPU. None when it would land on GPU 0 or on the speech card.

    ``environ`` must be the speech-side env (Settings pin or inherited CUDA_VISIBLE_DEVICES),
    not the encoder child env that strips that pin.
    """
    env = {str(k): str(v) for k, v in dict(environ or {}).items() if str(k)} if environ is not None else None
    return resolved_encoder_device(cfg, occupy_voice_gpus(cfg, environ=env))


def encoder_server_command(cfg: Any, environ: Any, *, speech_environ: Any = None) -> list[str]:
    """Hive-owned `moshi.server_conditioner` child. Other card than speech; never device 0."""
    raw = str(environ.get("REFERENCE_ENCODER_URL", "")).strip()
    parsed = urlparse(raw)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 8011
    device = encoder_cuda_device_for_spawn(cfg, speech_environ if speech_environ is not None else environ)
    if device is None or device < 1:
        raise ValueError("encoder GPU not available")
    return [
        *child_python_cmd(),
        "-m",
        "moshi.server_conditioner",
        "--config",
        str(cfg.encoder_config),
        "--moshi-weight",
        str(cfg.encoder_weights),
        "--conditioner",
        "reference_with_time",
        "--cuda-device",
        str(device),
        "--host",
        host,
        "--port",
        str(port),
        "--log-level",
        "INFO",
    ]


def _map_encoder_ensure_code(code: str | None) -> str | None:
    if code is None:
        return None
    if code == "moshi_server_exited":
        return "encoder_server_exited"
    if code == "moshi_server_timeout":
        return "encoder_server_timeout"
    if code == "moshi_unreachable":
        return "moshi_rag_encoder_unreachable"
    return code


def ensure_loopback_encoder(cfg: Any, environ: Any) -> str | None:
    """Start the loopback reference encoder when D1 autostart is on. None when HTTP answers.

    Does not start llama.cpp. Remote encoder URLs are never spawned.
    PersonaPlex: if Hive owns the encoder but its PYTHONPATH is not the working copy, stop it
    and start again. An encoder Hive did not start is left alone (port still answers).
    """
    if not bool(getattr(cfg, "encoder_autostart", True)):
        return "moshi_rag_encoder_unreachable"
    url = str(environ.get("REFERENCE_ENCODER_URL", "")).strip()
    if not url or not is_loopback(url):
        return "moshi_rag_encoder_unreachable"
    child_env = encoder_child_env(environ, cfg)
    want_pp = str(child_env.get("PYTHONPATH", "") or "").strip()
    if hive_owned_env_stale(ENCODER, want_pythonpath=want_pp):
        ENCODER.stop()
        deadline = time.monotonic() + STOP_TIMEOUT_S
        while time.monotonic() < deadline and reference_encoder_reachable(environ):
            time.sleep(0.05)
    if reference_encoder_reachable(environ):
        return encoder_gpu_conflict(cfg, environ)
    config_path = str(getattr(cfg, "encoder_config", None) or "").strip()
    weights_path = str(getattr(cfg, "encoder_weights", None) or "").strip()
    if not config_path or not weights_path:
        return "encoder_paths_missing"
    if not Path(config_path).is_file() or not Path(weights_path).is_file():
        return "encoder_paths_missing"
    device = encoder_cuda_device_for_spawn(cfg, environ)
    if device is None or device < 1:
        return "encoder_gpu_forbidden"
    log_dir = ENCODER._log_path.parent if ENCODER._log_path is not None else None
    code = ENCODER.ensure(
        url,
        lambda _u: reference_encoder_reachable(child_env),
        launch=lambda _u: encoder_server_command(cfg, child_env, speech_environ=environ),
        env=child_env,
        cwd=log_dir,
    )
    return _map_encoder_ensure_code(code)


LLM_SERVER_EXE_ENV = "LLAMA_SERVER_EXE"
LLM_GGUF_ENV = "LLAMA_GGUF_PATH"
LLM_DEFAULT_PORT = 8002
LLM_CTX_SIZE = 4096
LLM_MAX_THREADS = 32
LLM_READY_TIMEOUT_S = 180.0  # a CUDA llama-server answers 503 for about a minute while it loads


def _env_int(environ: Any, name: str, fallback: int, *, low: int) -> int:
    try:
        value = int(str(environ.get(name, "")).strip())
    except ValueError:
        return fallback
    return max(low, value)


def rag_llm_paths(environ: Any) -> tuple[str, str] | None:
    """`(llama-server, GGUF)` from the operator's env when both files exist. None leaves the LLM operator-run."""
    exe = str(environ.get(LLM_SERVER_EXE_ENV, "")).strip()
    gguf = str(environ.get(LLM_GGUF_ENV, "")).strip()
    if not exe or not gguf:
        return None
    try:
        if not Path(exe).is_file() or not Path(gguf).is_file():
            return None
    except OSError:
        return None
    return exe, gguf


def rag_llm_server_command(environ: Any, *, gpu: int | None) -> list[str] | None:
    """`llama-server` argv with the flags of `scripts/start_moshi_rag_llm.ps1` (R41, R53a).

    `gpu` is the card `-ngl` layers may use. None runs on CPU whatever `LLAMA_NGL` says.
    """
    paths = rag_llm_paths(environ)
    if paths is None:
        return None
    exe, gguf = paths
    parsed = urlparse(str(environ.get("LLM_BASE_URL", "")).strip())
    cores = max(1, (os.cpu_count() or 8) // 2)  # logical count halved: the script counts physical cores
    threads = _env_int(environ, "LLAMA_THREADS", max(1, min(cores - 2, LLM_MAX_THREADS)), low=1)
    batch = _env_int(environ, "LLAMA_THREADS_BATCH", max(1, min(cores, LLM_MAX_THREADS)), low=1)
    layers = _env_int(environ, "LLAMA_NGL", 0, low=0) if gpu is not None else 0
    return [
        exe,
        "-m", gguf,
        "--host", parsed.hostname or "127.0.0.1",
        "--port", str(parsed.port or LLM_DEFAULT_PORT),
        "--api-key", str(environ.get("LLM_API_KEY", "")).strip() or "dummy",
        "--alias", str(environ.get("LLM_MODEL_NAME", "")).strip() or "Qwen/Qwen2.5-1.5B-Instruct",
        "-ngl", str(layers),
        "--parallel", "1",
        "--cache-ram", "0",
        "--fit", "off",
        "--ctx-size", str(LLM_CTX_SIZE),
        "--threads", str(threads),
        "--threads-batch", str(batch),
    ]


def rag_llm_child_env(environ: Any, *, gpu: int | None) -> dict[str, str]:
    """Env for the `llama-server` child. The speech pin is dropped; a GPU start is pinned to `gpu`."""
    merged = drop_cuda_env_keys(dict(environ or {}))
    if gpu is not None and _env_int(environ, "LLAMA_NGL", 0, low=0) > 0:
        merged[GPU_ORDER_ENV] = "PCI_BUS_ID"
        merged["CUDA_VISIBLE_DEVICES"] = str(int(gpu))
    return merged


def _map_llm_ensure_code(code: str | None) -> str | None:
    if code == "moshi_server_exited":
        return "rag_llm_server_exited"
    if code == "moshi_server_timeout":
        return "rag_llm_server_timeout"
    if code == "moshi_unreachable":
        return "moshi_rag_llm_unreachable"
    return code


def ensure_loopback_llm(cfg: Any, environ: Any, abort: Callable[[], bool] | None = None) -> str | None:
    """Start the loopback RAG LLM when it does not answer (R53a). None once `/v1/models` is ready.

    Call it after `rag_llm_reachable` said no. Hive starts `llama-server` only when `llm_autostart`
    is on, the URL is loopback, and the operator's `LLAMA_SERVER_EXE` and `LLAMA_GGUF_PATH` name
    files. Otherwise the answer is `moshi_rag_llm_unreachable`, as it was before autostart.
    A port that already answers (503 while loading) is waited for; no second server is started.
    """
    if not bool(getattr(cfg, "llm_autostart", True)):
        return "moshi_rag_llm_unreachable"
    base = str(environ.get("LLM_BASE_URL", "")).strip().rstrip("/")
    if not base or not is_loopback(base) or rag_llm_paths(environ) is None:
        return "moshi_rag_llm_unreachable"
    if abort is not None and abort():
        return "moshi_rag_llm_unreachable"

    def _ready(_url: str) -> bool:
        return rag_llm_reachable(environ)

    if not LLM.running and _any_http_answer(f"{base}/models", RAG_LLM_PROBE_TIMEOUT_S):
        # Bound by a server Hive did not start, and still loading. Wait for it.
        deadline = time.monotonic() + LLM_READY_TIMEOUT_S
        while time.monotonic() < deadline:
            if abort is not None and abort():
                return "moshi_rag_llm_unreachable"
            if _ready(base):
                return None
            time.sleep(POLL_S)
        return "rag_llm_server_timeout"
    encoder_was_up = reference_encoder_reachable(environ)
    gpu = encoder_cuda_device_for_spawn(cfg, environ)
    command = rag_llm_server_command(environ, gpu=gpu)
    if command is None:
        return "moshi_rag_llm_unreachable"
    log_dir = LLM._log_path.parent if LLM._log_path is not None else None
    code = LLM.ensure(
        base,
        _ready,
        launch=lambda _u: command,
        env=rag_llm_child_env(environ, gpu=gpu),
        cwd=log_dir,
        abort=abort,
    )
    if code is not None:
        return _map_llm_ensure_code(code)
    if encoder_was_up and not reference_encoder_reachable(environ):
        # The LLM took the encoder's memory. Give the card back; the gate names the encoder.
        LLM.stop()
        return "moshi_rag_encoder_unreachable"
    return None


def voice_child_log_dir() -> Path:
    """Writable `.hive/voice-bot` for Moshi/encoder child logs (portable exe folder when frozen)."""
    from hive_planner.runtime_paths import default_hive_root, is_portable_runtime

    base = default_hive_root() if is_portable_runtime() else Path(__file__).resolve().parents[2]
    return base / ".hive" / "voice-bot"


REPO_ROOT = Path(__file__).resolve().parents[2]
ENCODER_READY_TIMEOUT_S = 180.0
SERVER_LOG = voice_child_log_dir() / "moshi-server.log"
ENCODER_LOG = voice_child_log_dir() / "reference_encoder_8011.log"
LLM_LOG = voice_child_log_dir() / "rag_llm_hive.log"  # not the operator script's rag_llm_8002.log
SERVER = MoshiServerProcess(log_path=SERVER_LOG)
ENCODER = MoshiServerProcess(log_path=ENCODER_LOG, ready_timeout_s=ENCODER_READY_TIMEOUT_S)
LLM = MoshiServerProcess(log_path=LLM_LOG, ready_timeout_s=LLM_READY_TIMEOUT_S)
atexit.register(lambda: SERVER.stop())
atexit.register(lambda: ENCODER.stop())
atexit.register(lambda: LLM.stop())
