"""PP-T8: speech_child discriminator, PERSONAPLEX keys, NVIDIA argv, query URL."""

from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest

from hive_planner.voice_bot import PERSONAPLEX_KEYS, VoiceBotConfig, VoiceBotError
from hive_planner.voice_bot import speech_adapter
from hive_planner.voice_moshi import (
    CONNECT_TIMEOUT_S,
    PERSONAPLEX_CONNECT_TIMEOUT_S,
    handshake_timeout_s,
    moshi_listen_gate,
)
from hive_planner.voice_moshi_server import (
    child_launch_kind,
    encoder_child_env,
    ensure_loopback_encoder,
    hive_owned_env_stale,
    moshi_child_env,
    moshi_session_url,
    personaplex_handshake_url,
    personaplex_server_command,
    q8_server_command,
    speech_cli_url,
    voice_stack_probe,
)


def test_pp_t8_default_speech_child_is_moshi_q8():
    assert VoiceBotConfig().speech_child == "moshi_q8"


def test_pp_t8_unknown_speech_child_refused():
    with pytest.raises(VoiceBotError, match="speech_child"):
        VoiceBotConfig(speech_child="moshika")


def test_pp_t8_personaplex_keys_all_or_nothing():
    with pytest.raises(VoiceBotError, match="personaplex_weights"):
        VoiceBotConfig(personaplex_weights="C:/w.safetensors")


def test_pp_t8_personaplex_requires_src_and_keys():
    with pytest.raises(VoiceBotError, match="personaplex_src"):
        VoiceBotConfig(
            speech_child="personaplex",
            personaplex_weights="C:/w.safetensors",
            personaplex_mimi="C:/m.safetensors",
            personaplex_tokenizer="C:/t.model",
        )


def test_pp_t8_query_url_has_prompt_keys():
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src="C:/src",
        personaplex_weights="C:/w.safetensors",
        personaplex_mimi="C:/m.safetensors",
        personaplex_tokenizer="C:/t.model",
        personaplex_text_prompt="hello",
        personaplex_voice_prompt="D:/voices/a.wav",
    )
    url = personaplex_handshake_url("ws://127.0.0.1:8998/api/chat", cfg)
    assert "text_prompt=hello" in url
    assert "voice_prompt=a.wav" in url
    assert "D:" not in url.split("?")[-1]


def test_pp_t8_argv_is_nvidia_not_q8(tmp_path: Path):
    src = tmp_path / "moshi"
    src.mkdir()
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src=str(src),
        personaplex_weights=str(tmp_path / "w.safetensors"),
        personaplex_mimi=str(tmp_path / "m.safetensors"),
        personaplex_tokenizer=str(tmp_path / "t.model"),
        personaplex_voice_prompt=str(tmp_path / "voices" / "n.wav"),
    )
    cmd = personaplex_server_command("ws://127.0.0.1:8998/api/chat", cfg)
    joined = " ".join(cmd)
    assert "personaplex_server.py" in joined
    assert "--moshi-weight" in cmd
    assert "--q8" not in cmd
    assert "--config" not in cmd
    assert "--max-reference-tokens" not in cmd
    assert "--voice-prompt-dir" in cmd
    assert str(tmp_path / "voices") in cmd


def test_pp_t8_q8_command_unchanged_when_q8_keys_set(tmp_path: Path):
    cfg = VoiceBotConfig(
        speech_child="moshi_q8",
        moshi_q8_weights="C:/q8/model.q8.safetensors",
        moshi_mimi_weights="C:/bf16/tokenizer.safetensors",
        moshi_tokenizer="C:/bf16/tokenizer.model",
        moshi_model_config="C:/q8/config.local.json",
    )
    cmd = q8_server_command("ws://127.0.0.1:8998/api/chat", cfg)
    assert "moshi_q8_server.py" in " ".join(cmd)
    assert "personaplex_server.py" not in " ".join(cmd)


def test_pp_t8_pythonpath_overlay(tmp_path: Path):
    src = tmp_path / "personaplex-migrate" / "moshi"
    src.mkdir(parents=True)
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src=str(src),
        personaplex_weights=str(tmp_path / "w.safetensors"),
        personaplex_mimi=str(tmp_path / "m.safetensors"),
        personaplex_tokenizer=str(tmp_path / "t.model"),
        moshi_rag_env={
            "PYTHONPATH": str(tmp_path / "moshi-rag-src"),
            "HIVE_STT_WORKER": "1",
            "HIVE_STT_INT8": "1",
            "HIVE_STT_DEVICE": "cuda:1",
            "HIVE_STT_NO_GRAPH": "1",
        },
    )
    env = moshi_child_env({}, cfg)
    assert env["PYTHONPATH"] == str(src)
    assert env.get("HIVE_STT_WORKER") == "0"
    assert "HIVE_STT_INT8" not in env
    assert "HIVE_STT_DEVICE" not in env
    assert "HIVE_STT_NO_GRAPH" not in env
    enc = encoder_child_env(env, cfg)
    assert enc["PYTHONPATH"] == str(src)
    assert "CUDA_VISIBLE_DEVICES" not in enc


def test_pp_t8_pythonpath_keeps_xformers_stubs_drops_moshi_rag(tmp_path: Path):
    src = tmp_path / "personaplex-migrate" / "moshi"
    src.mkdir(parents=True)
    stubs = tmp_path / "moshi-q8-spike" / "stubs"
    stubs.mkdir(parents=True)
    rag = tmp_path / "moshi-rag-src" / "moshi"
    rag.mkdir(parents=True)
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src=str(src),
        personaplex_weights=str(tmp_path / "w.safetensors"),
        personaplex_mimi=str(tmp_path / "m.safetensors"),
        personaplex_tokenizer=str(tmp_path / "t.model"),
        moshi_rag_env={"PYTHONPATH": os.pathsep.join((str(stubs), str(rag)))},
    )
    env = moshi_child_env({}, cfg)
    assert env["PYTHONPATH"] == os.pathsep.join((str(stubs), str(src)))
    assert "moshi-rag-src" not in env["PYTHONPATH"]
    enc = encoder_child_env(env, cfg)
    assert enc["PYTHONPATH"] == env["PYTHONPATH"]
    assert "CUDA_VISIBLE_DEVICES" not in enc


def test_child_launch_kind_names_personaplex_and_q8() -> None:
    assert child_launch_kind(["py", "scripts/personaplex_server.py", "--port", "8998"]) == "personaplex"
    assert child_launch_kind(["py", "scripts/moshi_q8_server.py", "--q8", "w"]) == "moshi_q8"
    assert child_launch_kind(["py", "-m", "moshi.server"]) == "bare"


def test_pp_t8_encoder_recycles_stale_pythonpath(monkeypatch, tmp_path: Path) -> None:
    from hive_planner import voice_moshi_server as vms

    src = tmp_path / "personaplex-migrate" / "moshi"
    src.mkdir(parents=True)
    cfg_path = tmp_path / "enc-config.json"
    weights = tmp_path / "enc.safetensors"
    cfg_path.write_text("{}", encoding="utf-8")
    weights.write_bytes(b"x")
    reachable = {"v": True}
    ensured: list[str | None] = []

    class FakeEnc:
        running = True
        _child_pythonpath = str(tmp_path / "moshi-rag-src")
        _log_path = tmp_path / "encoder.log"

        def stop(self) -> None:
            self.running = False
            self._child_pythonpath = None
            reachable["v"] = False

        def ensure(self, url, is_ready, launch=None, env=None, cwd=None, abort=None):
            ensured.append(None if env is None else env.get("PYTHONPATH"))
            return "moshi_server_exited"

    monkeypatch.setattr(vms, "ENCODER", FakeEnc())
    monkeypatch.setattr(vms, "reference_encoder_reachable", lambda env: reachable["v"])
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src=str(src),
        personaplex_weights=str(tmp_path / "w.safetensors"),
        personaplex_mimi=str(tmp_path / "m.safetensors"),
        personaplex_tokenizer=str(tmp_path / "t.model"),
        encoder_autostart=True,
        encoder_config=str(cfg_path),
        encoder_weights=str(weights),
        moshi_rag_env={"PYTHONPATH": str(tmp_path / "moshi-rag-src"), "REFERENCE_ENCODER_URL": "http://127.0.0.1:8011"},
    )
    env = moshi_child_env({}, cfg)
    assert ensure_loopback_encoder(cfg, env) == "encoder_server_exited"
    assert ensured == [str(src)]


def test_pp_t8_listen_gate_stops_hive_q8_when_switching_to_personaplex(monkeypatch, tmp_path: Path) -> None:
    from hive_planner import voice_moshi as vm

    src = tmp_path / "personaplex-migrate" / "moshi"
    src.mkdir(parents=True)
    for name in ("w.safetensors", "m.safetensors", "t.model"):
        (tmp_path / name).write_bytes(b"x")
    probe = {"code": None}
    stopped = {"n": 0}

    class FakeServer:
        running = True
        _launch_kind = "moshi_q8"

        def stop(self) -> None:
            self.running = False
            self._launch_kind = None
            stopped["n"] += 1
            probe["code"] = "moshi_unreachable"

        def ensure(self, *args, **kwargs):
            return "moshi_server_exited"

    monkeypatch.setattr(vm, "SERVER", FakeServer())
    monkeypatch.setattr(vm, "_probe_code", lambda url: probe["code"])
    monkeypatch.setattr(vm, "moshi_http_up", lambda url: False)
    monkeypatch.setattr(vm, "reference_encoder_reachable", lambda env: True)
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: True)
    monkeypatch.setattr(vm, "q8_missing_env", lambda env: [])
    monkeypatch.setattr(vm, "moshi_pythonpath_missing", lambda env: [])
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url="ws://127.0.0.1:8998/api/chat",
        moshi_autostart=True,
        speech_child="personaplex",
        personaplex_src=str(src),
        personaplex_weights=str(tmp_path / "w.safetensors"),
        personaplex_mimi=str(tmp_path / "m.safetensors"),
        personaplex_tokenizer=str(tmp_path / "t.model"),
        moshi_rag_env={
            "REFERENCE_ENCODER_URL": "http://127.0.0.1:8011",
            "LLM_BASE_URL": "http://127.0.0.1:8002/v1",
            "LLM_API_KEY": "dummy",
            "LLM_MODEL_NAME": "stub",
            "PYTHONPATH": str(tmp_path / "moshi-rag-src"),
        },
    )
    assert vm._listen_gate(cfg, hold=False) == "moshi_server_exited"
    assert stopped["n"] == 1


def test_hive_owned_env_stale_kind_and_pythonpath() -> None:
    class Proc:
        running = True
        _launch_kind = "personaplex"
        _child_pythonpath = "/old/moshi"

    assert hive_owned_env_stale(Proc(), want_kind="moshi_q8") is True
    assert hive_owned_env_stale(Proc(), want_kind="personaplex", want_pythonpath="/old/moshi") is False
    assert hive_owned_env_stale(Proc(), want_kind="personaplex", want_pythonpath="/new/moshi") is True
    Proc.running = False
    assert hive_owned_env_stale(Proc(), want_kind="moshi_q8", want_pythonpath="/new/moshi") is False


def test_pp_t8_preflight_ensures_encoder_when_http_up_but_pythonpath_stale(monkeypatch, tmp_path: Path) -> None:
    from hive_planner import voice_moshi as vm
    from hive_planner import voice_moshi_server as vms

    src = tmp_path / "personaplex-migrate" / "moshi"
    src.mkdir(parents=True)
    calls = {"n": 0}

    class FakeEnc:
        running = True
        _child_pythonpath = str(tmp_path / "moshi-rag-src")

    monkeypatch.setattr(vms, "ENCODER", FakeEnc())
    monkeypatch.setattr(vm, "ENCODER", vms.ENCODER)
    monkeypatch.setattr(vm, "reference_encoder_reachable", lambda env: True)
    def _ensure(cfg, env):
        calls["n"] += 1
        return "encoder_server_exited"

    monkeypatch.setattr(vm, "ensure_loopback_encoder", _ensure)
    monkeypatch.setattr(vm, "q8_missing_env", lambda env: [])
    monkeypatch.setattr(vm, "moshi_pythonpath_missing", lambda env: [])
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: True)
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src=str(src),
        personaplex_weights=str(tmp_path / "w.safetensors"),
        personaplex_mimi=str(tmp_path / "m.safetensors"),
        personaplex_tokenizer=str(tmp_path / "t.model"),
        moshi_rag_env={"PYTHONPATH": str(tmp_path / "moshi-rag-src"), "REFERENCE_ENCODER_URL": "http://127.0.0.1:8011"},
    )
    for name in ("w.safetensors", "m.safetensors", "t.model"):
        (tmp_path / name).write_bytes(b"x")
    refused, _env = vm._personaplex_preflight(cfg)
    assert refused == "encoder_server_exited"
    assert calls["n"] == 1


def test_pp_t8_listen_gate_stops_hive_personaplex_wrong_pythonpath(monkeypatch, tmp_path: Path) -> None:
    from hive_planner import voice_moshi as vm

    src = tmp_path / "personaplex-migrate" / "moshi"
    src.mkdir(parents=True)
    for name in ("w.safetensors", "m.safetensors", "t.model"):
        (tmp_path / name).write_bytes(b"x")
    probe = {"code": None}
    stopped = {"n": 0}

    class FakeServer:
        running = True
        _launch_kind = "personaplex"
        _child_pythonpath = str(tmp_path / "moshi-rag-src")

        def stop(self) -> None:
            self.running = False
            self._launch_kind = None
            self._child_pythonpath = None
            stopped["n"] += 1
            probe["code"] = "moshi_unreachable"

        def ensure(self, *args, **kwargs):
            return "moshi_server_exited"

    monkeypatch.setattr(vm, "SERVER", FakeServer())
    monkeypatch.setattr(vm, "_probe_code", lambda url: probe["code"])
    monkeypatch.setattr(vm, "moshi_http_up", lambda url: False)
    monkeypatch.setattr(vm, "reference_encoder_reachable", lambda env: True)
    monkeypatch.setattr(vm, "rag_llm_reachable", lambda env: True)
    monkeypatch.setattr(vm, "q8_missing_env", lambda env: [])
    monkeypatch.setattr(vm, "moshi_pythonpath_missing", lambda env: [])
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        moshi_url="ws://127.0.0.1:8998/api/chat",
        moshi_autostart=True,
        speech_child="personaplex",
        personaplex_src=str(src),
        personaplex_weights=str(tmp_path / "w.safetensors"),
        personaplex_mimi=str(tmp_path / "m.safetensors"),
        personaplex_tokenizer=str(tmp_path / "t.model"),
        moshi_rag_env={
            "REFERENCE_ENCODER_URL": "http://127.0.0.1:8011",
            "LLM_BASE_URL": "http://127.0.0.1:8002/v1",
            "LLM_API_KEY": "dummy",
            "LLM_MODEL_NAME": "stub",
            "PYTHONPATH": str(tmp_path / "moshi-rag-src"),
        },
    )
    assert vm._listen_gate(cfg, hold=False) == "moshi_server_exited"
    assert stopped["n"] == 1


def test_pp_t8_q8_encoder_recycles_personaplex_pythonpath(monkeypatch, tmp_path: Path) -> None:
    from hive_planner import voice_moshi_server as vms

    rag = tmp_path / "moshi-rag-src" / "moshi"
    rag.mkdir(parents=True)
    cfg_path = tmp_path / "enc-config.json"
    weights = tmp_path / "enc.safetensors"
    cfg_path.write_text("{}", encoding="utf-8")
    weights.write_bytes(b"x")
    reachable = {"v": True}
    ensured: list[str | None] = []

    class FakeEnc:
        running = True
        _child_pythonpath = str(tmp_path / "personaplex-migrate" / "moshi")
        _log_path = tmp_path / "encoder.log"

        def stop(self) -> None:
            self.running = False
            self._child_pythonpath = None
            reachable["v"] = False

        def ensure(self, url, is_ready, launch=None, env=None, cwd=None, abort=None):
            ensured.append(None if env is None else env.get("PYTHONPATH"))
            return "moshi_server_exited"

    monkeypatch.setattr(vms, "ENCODER", FakeEnc())
    monkeypatch.setattr(vms, "reference_encoder_reachable", lambda env: reachable["v"])
    cfg = VoiceBotConfig(
        speech_child="moshi_q8",
        encoder_autostart=True,
        encoder_config=str(cfg_path),
        encoder_weights=str(weights),
        moshi_rag_env={"PYTHONPATH": str(rag), "REFERENCE_ENCODER_URL": "http://127.0.0.1:8011"},
    )
    env = moshi_child_env({}, cfg)
    assert ensure_loopback_encoder(cfg, env) == "encoder_server_exited"
    assert ensured == [str(rag)]


def test_pp_t8_rag_off_sets_ref_disable(tmp_path: Path):
    src = tmp_path / "moshi"
    src.mkdir()
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src=str(src),
        personaplex_weights=str(tmp_path / "w.safetensors"),
        personaplex_mimi=str(tmp_path / "m.safetensors"),
        personaplex_tokenizer=str(tmp_path / "t.model"),
        retrieval_enabled=False,
    )
    env = moshi_child_env({}, cfg)
    assert env.get("HIVE_REF_DISABLE") == "1"
    assert env.get("HIVE_RETRIEVAL_ENABLED") == "0"


def test_pp_t8_launcher_source_has_no_stt_or_q8_argv():
    text = (Path(__file__).resolve().parents[1] / "scripts" / "personaplex_server.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(text)
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    assert "moshi.stt" not in names
    assert "moshi.stt.local_stt" not in names
    assert "install_loop_probe" not in text
    assert "moshi_server_argv" not in text
    assert "CheckpointInfo" not in text
    assert "q8 step" in text or "install_step_counter" in text
    assert "install_reference_max_tokens(RAGManager)" in text


def test_pp_t8_personaplex_keys_tuple():
    assert PERSONAPLEX_KEYS == ("personaplex_weights", "personaplex_mimi", "personaplex_tokenizer")


def test_pp_t8_session_url_on_open_and_adapter():
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src="C:/src",
        personaplex_weights="C:/w.safetensors",
        personaplex_mimi="C:/m.safetensors",
        personaplex_tokenizer="C:/t.model",
        personaplex_voice_prompt="D:/voices/n.wav",
        moshi_url="ws://127.0.0.1:8998/api/chat",
    )
    url = moshi_session_url(cfg.moshi_url, cfg)
    assert "voice_prompt=n.wav" in url
    adapter = speech_adapter(cfg)
    assert "voice_prompt=n.wav" in adapter.url
    q8 = VoiceBotConfig(moshi_url="ws://127.0.0.1:8998/api/chat")
    assert moshi_session_url(q8.moshi_url, q8) == q8.moshi_url
    assert CONNECT_TIMEOUT_S == 15.0
    assert PERSONAPLEX_CONNECT_TIMEOUT_S == 60.0
    assert handshake_timeout_s(url) == 60.0
    assert handshake_timeout_s(q8.moshi_url) == 15.0


def test_pp_t8_cli_url_adds_query_when_no_override():
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src="C:/src",
        personaplex_weights="C:/w.safetensors",
        personaplex_mimi="C:/m.safetensors",
        personaplex_tokenizer="C:/t.model",
        moshi_url="ws://127.0.0.1:8998/api/chat",
    )
    url = speech_cli_url(cfg, None)
    assert "text_prompt=" in url
    assert "voice_prompt=" in url
    assert speech_cli_url(cfg, "ws://127.0.0.1:9/api/chat") == "ws://127.0.0.1:9/api/chat"
    q8 = VoiceBotConfig(moshi_url="ws://127.0.0.1:8998/api/chat")
    assert speech_cli_url(q8, None) == q8.moshi_url


def test_pp_t8_portable_spec_packs_personaplex_launcher():
    text = (Path(__file__).resolve().parents[1] / "packaging" / "hive_planner_portable.spec").read_text(
        encoding="utf-8"
    )
    assert "scripts/moshi_q8_server.py" in text or "moshi_q8_server.py" in text
    assert "personaplex_server.py" in text


def test_pp_t8_personaplex_launcher_prefers_meipass(tmp_path, monkeypatch):
    from hive_planner import voice_moshi_server as vms

    packed = tmp_path / "scripts"
    packed.mkdir()
    script = packed / "personaplex_server.py"
    script.write_text("# packed\n", encoding="utf-8")
    monkeypatch.setattr(vms.sys, "_MEIPASS", str(tmp_path), raising=False)
    assert vms.personaplex_launcher_path() == script


def test_personaplex_listen_refuses_leftover_speech_port(monkeypatch, tmp_path: Path) -> None:
    from hive_planner import voice_moshi as vm

    src = tmp_path / "personaplex-migrate" / "moshi"
    src.mkdir(parents=True)
    weights = tmp_path / "w.safetensors"
    mimi = tmp_path / "m.safetensors"
    tok = tmp_path / "t.model"
    for path in (weights, mimi, tok):
        path.write_bytes(b"x")
    cfg = VoiceBotConfig(
        voice_layer="moshi",
        speech_child="personaplex",
        moshi_autostart=True,
        moshi_url="ws://127.0.0.1:8998/api/chat",
        personaplex_src=str(src),
        personaplex_weights=str(weights),
        personaplex_mimi=str(mimi),
        personaplex_tokenizer=str(tok),
        retrieval_enabled=False,
    )
    monkeypatch.setattr(vm, "_probe_code", lambda _url: None)
    monkeypatch.setattr(vm, "moshi_http_up", lambda _url: True)

    class FakeServer:
        running = False
        _launch_kind = None

    monkeypatch.setattr(vm, "SERVER", FakeServer())
    assert moshi_listen_gate(cfg) == "speech_port_busy"


def test_voice_stack_probe_rag_ok_when_speech_idle(monkeypatch, tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src=str(src),
        personaplex_weights=str(tmp_path / "w.safetensors"),
        personaplex_mimi=str(tmp_path / "m.safetensors"),
        personaplex_tokenizer=str(tmp_path / "t.model"),
        moshi_rag_env={
            "REFERENCE_ENCODER_URL": "http://127.0.0.1:8011",
            "LLM_BASE_URL": "http://127.0.0.1:8002/v1",
        },
    )
    monkeypatch.setattr("hive_planner.voice_moshi_server.moshi_http_up", lambda url, timeout=1.5: False)
    monkeypatch.setattr(
        "hive_planner.voice_moshi_server.reference_encoder_reachable",
        lambda env, timeout=3.0: True,
    )
    monkeypatch.setattr(
        "hive_planner.voice_moshi_server.rag_llm_reachable",
        lambda env, timeout=3.0: True,
    )
    row = voice_stack_probe(cfg)
    assert row["rag_stack_reachable"] is True
    assert row["stack_reachable"] is False
    assert row["speech_child"] == "personaplex"
    assert "personaplex-migrate" in row["want_pythonpath"] or str(src) in row["want_pythonpath"]
