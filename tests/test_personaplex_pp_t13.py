"""PP-T13: query seed, skip HF when local argv is complete, empty voice_prompt skip."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

from hive_planner.voice_bot import VoiceBotConfig
from hive_planner.voice_moshi_server import personaplex_handshake_url

_SERVER = (
    Path(__file__).resolve().parents[1]
    / "code-improvements"
    / "personaplex-migrate"
    / "moshi"
    / "moshi"
    / "server.py"
)


def test_pp_t13_seed_comes_from_query_not_mapping():
    src = _SERVER.read_text(encoding="utf-8")
    assert 'request["seed"]' not in src
    assert "request.query.get(\"seed\")" in src


def test_pp_t13_local_complete_skips_hf_config_voices_and_dist():
    src = _SERVER.read_text(encoding="utf-8")
    assert "local_complete = bool(args.moshi_weight and args.mimi_weight and args.tokenizer)" in src
    assert 'if local_complete and args.static is None:' in src
    assert 'args.static = "none"' in src
    assert "if not local_complete:" in src
    cfg_block = src.split("if not local_complete:", 1)[1].split("logger.info(\"loading mimi\")", 1)[0]
    assert "config.json" in cfg_block
    assert "hf_hub_download" in cfg_block
    assert 'if local_complete and not args.voice_prompt_dir:' in src
    assert "args.voice_prompt_dir = None" in src


def test_pp_t13_import_does_not_run_main():
    src = _SERVER.read_text(encoding="utf-8")
    assert 'if __name__ == "__main__":' in src
    tail = src.rsplit("web.run_app", 1)[-1]
    assert "if __name__" in tail
    assert "\nwith torch.no_grad():\n    main()\n" not in src


def test_pp_t13_empty_voice_prompt_skips_load():
    src = _SERVER.read_text(encoding="utf-8")
    voice_get = src.split("voice_prompt_filename =", 1)[1].split("requested_voice_prompt_path", 1)[0]
    assert 'request.query.get("voice_prompt")' in voice_get
    assert ".strip()" in voice_get
    assert "if voice_prompt_filename:" in src
    assert 'request.query["voice_prompt"]' not in src
    assert "clear_voice_prompt()" in src
    assert "DEFAULT_ASSISTANT_TEXT_PROMPT" in src
    load = src.split("if voice_prompt_path is None:", 1)[1]
    assert "clear_voice_prompt()" in load.split("text_prompt_tokens", 1)[0]
    handle = src.split("async def handle_chat", 1)[1]
    assert handle.find("async with self.lock:") < handle.find("clear_voice_prompt()")
    assert '.strip()' in src.split("text_prompt =", 1)[1].split("seed_raw", 1)[0]
    missing = src.split("if voice_prompt_filename and (", 1)[1].split("elif requested_voice_prompt_path", 1)[0]
    assert "await ws.close()" in missing
    assert "FileNotFoundError" in missing
    opus = src.split("async def opus_loop", 1)[1].split("async def send_loop", 1)[0]
    assert "if pcm is None:" in opus
    send = src.split("async def send_loop", 1)[1].split("clog.log", 1)[0]
    assert "if not msg:" in send


def test_pp_t13_hive_handshake_always_has_prompt_keys():
    cfg = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src="C:/src",
        personaplex_weights="C:/w.safetensors",
        personaplex_mimi="C:/m.safetensors",
        personaplex_tokenizer="C:/t.model",
        moshi_url="ws://127.0.0.1:8998/api/chat",
    )
    url = personaplex_handshake_url(cfg.moshi_url, cfg)
    assert "text_prompt=" in url
    assert "voice_prompt=" in url
    spaced = VoiceBotConfig(
        speech_child="personaplex",
        personaplex_src="C:/src",
        personaplex_weights="C:/w.safetensors",
        personaplex_mimi="C:/m.safetensors",
        personaplex_tokenizer="C:/t.model",
        moshi_url="ws://127.0.0.1:8998/api/chat",
        personaplex_text_prompt="   ",
    )
    query = parse_qs(
        urlparse(personaplex_handshake_url(spaced.moshi_url, spaced)).query,
        keep_blank_values=True,
    )
    assert query.get("text_prompt") == [""]


def test_pp_t13_does_not_add_vite_idle_timeout():
    src = _SERVER.read_text(encoding="utf-8")
    assert "idle" not in src.lower()
    assert "10 second" not in src.lower()
    assert "idle_timeout" not in src
