"""PersonaPlex child wiring: run the real launcher and install chain (not text matches).

Each case runs in a subprocess so the working-copy `moshi` package never leaks into other tests.
`moshi.server.main` is stubbed, so no GPU, weights, or LLM are needed. Skips when the
working copy or its runtime deps (torch, sphn, safetensors) are unavailable.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKING_COPY = ROOT / "code-improvements" / "personaplex-migrate" / "moshi"
LAUNCHER = ROOT / "scripts" / "personaplex_server.py"

DRIVER = textwrap.dedent(
    """
    import json, sys
    from pathlib import Path

    sys.path.insert(0, {scripts!r})
    sys.path.insert(0, {wc!r})
    import personaplex_server as ps
    import moshi.server as srv

    captured = {{}}
    srv.main = lambda: captured.update(argv=list(sys.argv))

    argv = {argv!r}
    ps.main(argv)

    from moshi.llm.client import LLMClient
    from moshi.inference_utils.rag_manager import RAGManager
    from moshi.reference.llm_reference_generator import LLMReferenceGenerator
    from moshi.inference_utils.turn_manager import TurnManager
    from moshi.inference_utils.utils import get_conditioning_remote_async  # noqa: F401
    from moshi.models.lm import LMGen  # noqa: F401

    gen = LLMReferenceGenerator.__new__(LLMReferenceGenerator)
    rag = RAGManager(gen, rag_timeout=1.5)
    tm = TurnManager()
    # A forced speaker="model" must not relabel an unprefixed `user:` piece (PP8 / Rule B).
    tm.feed_token(5, "user: hi", speaker="model")
    tm.feed_token(2, "")  # EOS closes the line
    out = {{
        "argv": captured.get("argv"),
        "rag_max_tokens": rag.max_tokens,
        "rag_wrapped": bool(getattr(RAGManager, "_hive_max_tokens_wrapped", False)),
        "llm_temp_wrapped": bool(getattr(LLMClient, "_hive_temperature_wrapped", False)),
        "retrieval_wrapped": bool(getattr(LLMReferenceGenerator, "_hive_retrieval_wrapped", False)),
        "seed_wrapped": bool(getattr(LLMReferenceGenerator, "_hive_seed_wrapped", False)),
        "duplex_wrapped": bool(getattr(TurnManager, "_hive_duplex_speaker_wrapped", False)),
        "last_user_line": tm.last_user_line(),
    }}
    print("RESULT=" + json.dumps(out))
    """
)


def _runtime_ready() -> bool:
    if not (WORKING_COPY / "moshi" / "__init__.py").is_file() or not LAUNCHER.is_file():
        return False
    probe = subprocess.run(
        [sys.executable, "-c", "import torch, sphn, safetensors, sentencepiece, aiohttp"],
        capture_output=True,
        text=True,
        check=False,
    )
    return probe.returncode == 0


def _run_driver(tmp_path: Path, argv: list[str], extra_env: dict[str, str]) -> dict:
    driver = tmp_path / "driver.py"
    driver.write_text(
        DRIVER.format(scripts=str(LAUNCHER.parent), wc=str(WORKING_COPY), argv=argv),
        encoding="utf-8",
    )
    env = dict(os.environ)
    env.update(
        {
            "LLM_BASE_URL": "http://127.0.0.1:9/v1",
            "LLM_API_KEY": "test",
            "LLM_MODEL_NAME": "test",
            "REFERENCE_ENCODER_URL": "http://127.0.0.1:9",
        }
    )
    env.update(extra_env)
    proc = subprocess.run(
        [sys.executable, str(driver)],
        capture_output=True,
        text=True,
        env=env,
        timeout=180,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    line = next(ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT="))
    return json.loads(line[len("RESULT="):])


@pytest.fixture()
def weights(tmp_path: Path) -> dict[str, str]:
    paths = {}
    for name in ("lm.safetensors", "mimi.safetensors", "tok.model"):
        p = tmp_path / name
        p.write_bytes(b"x")
        paths[name] = str(p)
    return paths


def _argv(weights: dict[str, str], voice_dir: str | None = None) -> list[str]:
    argv = [
        "--host", "127.0.0.1", "--port", "8998", "--device", "cuda",
        "--moshi-weight", weights["lm.safetensors"],
        "--mimi-weight", weights["mimi.safetensors"],
        "--tokenizer", weights["tok.model"],
        "--static", "none",
    ]
    if voice_dir:
        argv += ["--voice-prompt-dir", voice_dir]
    return argv


@pytest.mark.skipif(not _runtime_ready(), reason="working copy or torch/sphn runtime unavailable")
def test_child_argv_is_nvidia_only_and_wraps_install(tmp_path: Path, weights: dict[str, str]) -> None:
    result = _run_driver(
        tmp_path,
        _argv(weights, voice_dir=str(tmp_path)),
        {"HIVE_RETRIEVAL_SOURCES": '[{"name":"docs","kind":"docs","target":".hive/voice-bot/retrieval-docs"}]'},
    )
    argv = result["argv"]
    assert argv[0] == "moshi.server"
    # NVIDIA argparse would exit on these; Hive must not pass them to server.main.
    for flag in ("--q8", "--config", "--max-reference-tokens", "--batch-size"):
        assert flag not in argv
    assert argv[argv.index("--voice-prompt-dir") + 1] == str(tmp_path)
    assert result["rag_wrapped"] and result["rag_max_tokens"] == 96
    assert result["llm_temp_wrapped"]
    assert result["retrieval_wrapped"]
    assert result["seed_wrapped"]
    assert result["duplex_wrapped"]


@pytest.mark.skipif(not _runtime_ready(), reason="working copy or torch/sphn runtime unavailable")
def test_child_forced_model_speaker_does_not_relabel_user_piece(tmp_path: Path, weights: dict[str, str]) -> None:
    result = _run_driver(tmp_path, _argv(weights), {})
    assert result["duplex_wrapped"]
    # Argv without a voice dir: the flag must be absent, not passed as an empty path.
    assert "--voice-prompt-dir" not in result["argv"]
    # Without the duplex wrap the forced "model" label would hide this user line from RAG Rule B.
    assert result["last_user_line"] == "hi"
