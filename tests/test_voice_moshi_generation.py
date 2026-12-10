"""R41 generation caps: temperature wrap on the LLM client and the q8 server argv (no moshi import)."""

from __future__ import annotations

from pathlib import Path

import pytest

import asyncio

from hive_planner.voice_moshi_generation import (
    GREETING_SEED,
    REFERENCE_MAX_TOKENS,
    argv_has_reference_cap,
    install_empty_turn_seed,
    install_llm_temperature,
    install_reference_max_tokens,
    moshi_server_argv,
)


def make_fake_llm_class():
    """Stand-in for upstream LLMClient: __init__ sets temperature 1.0 on the instance, like upstream."""

    class FakeLLM:
        def __init__(self, system_prompt, prompt, kwargs=None, *, base_url=None, model_name=None, api_key=None):
            self.temperature = 1.0
            self.prompt = prompt

    return FakeLLM


def test_rag_manager_wrap_forces_96_and_skips_warmup_path():
    class FakeRAG:
        def __init__(self, gen, rag_timeout=1.5, max_tokens=512, gt_reference_text=None):
            self.max_tokens = max_tokens
            self.timeout = rag_timeout
            self.gt = gt_reference_text

    install_reference_max_tokens(FakeRAG)
    assert FakeRAG("g").max_tokens == 96
    assert FakeRAG("g", 2.0, 512).max_tokens == 96
    assert FakeRAG("g", rag_timeout=1.5, max_tokens=512).max_tokens == 96
    with pytest.raises(RuntimeError, match="already installed"):
        install_reference_max_tokens(FakeRAG)


def test_clients_built_after_install_have_temperature_zero():
    cls = make_fake_llm_class()
    install_llm_temperature(cls)
    assert cls(system_prompt="", prompt="p").temperature == 0.0


def test_class_attribute_alone_would_be_shadowed_by_init():
    # Documents why the wrap targets __init__: a class attribute is overwritten per instance.
    cls = make_fake_llm_class()
    cls.temperature = 0.0
    assert cls(system_prompt="", prompt="p").temperature == 1.0


def test_empty_turn_seed_fills_skipped_llm():
    class FakeGen:
        async def generate_reference_text(self, context, history, **kwargs):  # noqa: ARG002
            return context, "", 0, ""

    install_empty_turn_seed(FakeGen)
    ctx, ref, n, label = asyncio.run(FakeGen().generate_reference_text("ctx", []))
    assert n == 0
    assert ref == GREETING_SEED
    assert label == "hive_greeting_seed"
    assert ctx == "ctx"


def test_empty_turn_seed_leaves_real_reference():
    class FakeGen:
        async def generate_reference_text(self, context, history, **kwargs):  # noqa: ARG002
            return context, "User asked about GPU 1.", 1, "qwen"

    install_empty_turn_seed(FakeGen)
    _ctx, ref, n, label = asyncio.run(FakeGen().generate_reference_text("ctx", []))
    assert n == 1
    assert ref == "User asked about GPU 1."
    assert label == "qwen"


def test_empty_turn_seed_wraps_sync_upstream():
    class FakeGen:
        def generate_reference_text(self, context, history, **kwargs):  # noqa: ARG002
            return context, "", 0, ""

    install_empty_turn_seed(FakeGen)
    _ctx, ref, n, label = asyncio.run(FakeGen().generate_reference_text("ctx", []))
    assert n == 0
    assert ref == GREETING_SEED
    assert label == "hive_greeting_seed"


def test_empty_turn_seed_passes_through_odd_results():
    class FakeGen:
        async def generate_reference_text(self, context, history, **kwargs):  # noqa: ARG002
            return ("only", "two")

    install_empty_turn_seed(FakeGen)
    assert asyncio.run(FakeGen().generate_reference_text("ctx", [])) == ("only", "two")


def test_empty_turn_seed_cannot_install_twice():
    class FakeGen:
        async def generate_reference_text(self, context, history, **kwargs):  # noqa: ARG002
            return context, "", 0, ""

    install_empty_turn_seed(FakeGen)
    with pytest.raises(RuntimeError, match="already installed"):
        install_empty_turn_seed(FakeGen)


def test_wrap_cannot_be_installed_twice():
    cls = make_fake_llm_class()
    install_llm_temperature(cls)
    with pytest.raises(RuntimeError, match="already installed"):
        install_llm_temperature(cls)


def test_wrap_passes_arguments_through_to_upstream_init():
    cls = make_fake_llm_class()
    install_llm_temperature(cls)
    client = cls("sys", "the prompt", model_name="m")
    assert client.prompt == "the prompt"


def test_server_argv_always_carries_the_reference_cap():
    argv = moshi_server_argv(
        host="127.0.0.1", port=8998, device="cuda:0", config="c.json",
        q8="q.safetensors", mimi="m.safetensors", tokenizer="t.model",
    )
    assert argv_has_reference_cap(argv)
    i = argv.index("--max-reference-tokens")
    assert argv[i + 1] == str(REFERENCE_MAX_TOKENS) == "96"


def test_server_argv_refuses_a_cap_above_96():
    with pytest.raises(ValueError, match="1..96"):
        moshi_server_argv(
            host="h", port=1, device="d", config="c", q8="q", mimi="m", tokenizer="t",
            max_reference_tokens=512,
        )


def test_reference_cap_check_rejects_missing_or_duplicate_flag():
    assert not argv_has_reference_cap(["moshi.server", "--host", "x"])
    assert not argv_has_reference_cap(["--max-reference-tokens", "96", "--max-reference-tokens", "96"])
    assert not argv_has_reference_cap(["--max-reference-tokens", "512"])


def test_q8_launcher_installs_empty_turn_seed() -> None:
    text = Path("scripts/moshi_q8_server.py").read_text(encoding="utf-8")
    temp = text.find("install_llm_temperature(LLMClient)")
    r40 = text.find("install_from_env(LLMReferenceGenerator")
    seed = text.find("install_empty_turn_seed(LLMReferenceGenerator)")
    assert 0 <= temp < r40 < seed


def test_personaplex_launcher_installs_reference_cap_wrap() -> None:
    text = Path("scripts/personaplex_server.py").read_text(encoding="utf-8")
    temp = text.find("install_llm_temperature(LLMClient)")
    cap = text.find("install_reference_max_tokens(RAGManager)")
    r40 = text.find("install_from_env(LLMReferenceGenerator")
    seed = text.find("install_empty_turn_seed(LLMReferenceGenerator)")
    assert 0 <= temp < cap < r40 < seed
    assert 'add_argument("--max-reference-tokens"' not in text
    assert "moshi_server_argv" not in text
    assert "prepend_hive_planner_import_path" in text
    assert "sys.path.insert(0, str(Path(__file__).resolve().parents[1] / \"src\"))" not in text


def test_prepend_hive_planner_import_path_walks_to_checkout_src(tmp_path: Path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "personaplex_server_path",
        Path("scripts/personaplex_server.py"),
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    checkout = tmp_path / "HIVE_CODE_PLANNER"
    internal = checkout / "dist" / "HivePlannerPortable" / "_internal"
    (internal / "scripts").mkdir(parents=True)
    gen = checkout / "src" / "hive_planner" / "voice_moshi_generation.py"
    gen.parent.mkdir(parents=True)
    gen.write_text("# marker\n", encoding="utf-8")
    # Partial leftover must not win over checkout src.
    stale = internal / "hive_planner" / "voice_moshi_generation.py"
    stale.parent.mkdir(parents=True)
    stale.write_text("# stale partial\n", encoding="utf-8")
    fake = internal / "scripts" / "personaplex_server.py"
    fake.write_text("# leftover copy\n", encoding="utf-8")
    found = mod.prepend_hive_planner_import_path(str(fake))
    assert found == str((checkout / "src").resolve())


def test_q8_launcher_prepends_hive_planner_import_path() -> None:
    text = Path("scripts/moshi_q8_server.py").read_text(encoding="utf-8")
    assert "prepend_hive_planner_import_path" in text
    assert "sys.path.insert(0, str(Path(__file__).resolve().parents[1] / \"src\"))" not in text


def test_start_script_clears_existing_redirect_logs_before_spawn() -> None:
    text = Path("scripts/start_moshi_rag_llm.ps1").read_text(encoding="utf-8")
    rm = text.find("if (Test-Path $f) { Remove-Item")
    spawn = text.find("Start-Process -FilePath $Server")
    assert 0 <= rm < spawn
    assert "RedirectStandardOutput $Log" in text


def test_operator_encoder_script_uses_personaplex_src_when_configured() -> None:
    text = Path("scripts/start_moshi_reference_encoder.ps1").read_text(encoding="utf-8")
    assert "personaplex_src" in text
    assert 'speech_child -eq "personaplex"' in text
    assert "moshi-rag-src" in text
    assert "$Stubs;$src" in text


def test_operator_start_scripts_wait_for_http_before_started() -> None:
    llm = Path("scripts/start_moshi_rag_llm.ps1").read_text(encoding="utf-8")
    enc = Path("scripts/start_moshi_reference_encoder.ps1").read_text(encoding="utf-8")
    for text, probe in (
        (llm, "http://127.0.0.1:8002/v1/models"),
        (enc, "http://127.0.0.1:8011/"),
    ):
        assert "function Wait-ChildHttp" in text
        spawn = text.find("Start-Process -FilePath")
        wait = text.find("Wait-ChildHttp $p")
        assert 0 <= spawn < wait
        assert probe in text
        assert "Start-Sleep -Milliseconds 400" not in text


def test_llm_start_script_probes_http_before_nettcp() -> None:
    text = Path("scripts/start_moshi_rag_llm.ps1").read_text(encoding="utf-8")
    http = text.find("if (Test-LoopbackHttp $ModelsUri)")
    nettcp = text.find("Get-NetTCPConnection -LocalPort 8002")
    assert 0 <= http < nettcp


def test_llm_start_script_ignores_blank_remote_file() -> None:
    text = Path("scripts/start_moshi_rag_llm.ps1").read_text(encoding="utf-8")
    remote = text.find("if (Test-Path $RemoteFile)")
    guard = text.find("if ($url)")
    assert 0 <= remote < guard
    assert "Get-PositiveInt" in text
    cuda = text.find('SetEnvironmentVariable("CUDA_VISIBLE_DEVICES", $null')
    spawn = text.find("Start-Process -FilePath $Server")
    restore = text.find('SetEnvironmentVariable("CUDA_VISIBLE_DEVICES", $cudaSaved')
    assert 0 <= cuda < spawn < restore
    assert "Min($cores - 2, 32)" in text or "[Math]::Min($cores - 2, 32)" in text
    assert 'SetEnvironmentVariable("CUDA_VISIBLE_DEVICES", "1"' in text
    assert 'SetEnvironmentVariable("CUDA_VISIBLE_DEVICES", "0"' not in text
    assert '"-ngl", "$Ngl"' in text
    assert "Get-LoopbackHttpCode" in text
    assert '$code -eq 503' in text or "$code -eq 503" in text
    assert "finished loading on 8002" in text
    assert '$loading = ((Get-LoopbackHttpCode $ModelsUri) -eq 503)' in text
    abort = text.find("Encoder $EncoderUri dropped after GPU llama.cpp")
    spawn = text.find("Start-Process -FilePath $Server")
    pidwrite = text.find('$p.Id | Set-Content $PidFile')
    assert 0 <= spawn < abort < pidwrite

# A/B switch: retrieval_enabled false blocks the LLM, the reference text, and the greeting seed.

def test_retrieval_off_blocks_llm_and_greeting_seed():
    from hive_planner.voice_moshi_generation import install_retrieval_off

    calls = []

    class FakeGen:
        async def generate_reference_text(self, context, history, **kwargs):  # noqa: ARG002
            calls.append("llm")
            return context, "real reference", 2, "lm"

    install_empty_turn_seed(FakeGen)
    install_retrieval_off(FakeGen)
    ctx, ref, n, label = asyncio.run(FakeGen().generate_reference_text("ctx", []))
    assert calls == []
    assert (ctx, ref, n, label) == ("ctx", "", 0, "")


def test_duplex_text_speaker_wrap_ignores_forced_model_label():
    from hive_planner.voice_moshi_generation import install_duplex_text_speaker

    class FakeTM:
        def __init__(self) -> None:
            self.calls: list[tuple[int, str, str | None]] = []

        def feed_token(self, token_id: int, piece: str, speaker: str | None = None) -> bool:
            self.calls.append((token_id, piece, speaker))
            return speaker == "model" and piece.startswith("moshi:")

    def from_piece(piece: str) -> str | None:
        if piece.startswith("user:"):
            return "user"
        if piece.startswith("moshi:"):
            return "model"
        return None

    install_duplex_text_speaker(FakeTM, from_piece)
    tm = FakeTM()
    tm.feed_token(1, "user:", speaker="model")
    tm.feed_token(2, " hi", speaker="model")
    tm.feed_token(3, "moshi:", speaker="model")
    assert tm.calls == [(1, "user:", "user"), (2, " hi", None), (3, "moshi:", "model")]
    with pytest.raises(RuntimeError):
        install_duplex_text_speaker(FakeTM, from_piece)


def test_retrieval_off_wrap_is_idempotent():
    from hive_planner.voice_moshi_generation import install_retrieval_off

    class FakeGen:
        async def generate_reference_text(self, context, history, **kwargs):  # noqa: ARG002
            return context, "", 0, ""

    install_retrieval_off(FakeGen)
    with pytest.raises(RuntimeError):
        install_retrieval_off(FakeGen)


def test_retrieval_enabled_defaults_true_and_is_bool_validated():
    from hive_planner.voice_bot import VoiceBotConfig, VoiceBotError

    assert VoiceBotConfig().retrieval_enabled is True
    with pytest.raises(VoiceBotError):
        VoiceBotConfig(retrieval_enabled="no")


def test_child_env_carries_retrieval_switch_from_config():
    from hive_planner.voice_bot import VoiceBotConfig
    from hive_planner.voice_moshi_generation import RETRIEVAL_ENV
    from hive_planner.voice_moshi_server import moshi_child_env

    assert moshi_child_env({}, VoiceBotConfig())[RETRIEVAL_ENV] == "1"
    assert moshi_child_env({}, VoiceBotConfig(retrieval_enabled=False))[RETRIEVAL_ENV] == "0"
