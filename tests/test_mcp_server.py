from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path

import pytest

from hive_planner.cli import main
from hive_planner.launcher.config import LauncherConfig
from hive_planner.launcher.mcp_servers import (
    HIVE_PLANNER_MCP_NAME,
    hive_planner_mcp_enabled,
    hive_planner_stdio_launch,
    load_mcp_document,
)
from hive_planner.launcher.service import peek_hive_planner_mcp, run_set_hive_planner_mcp
from hive_planner.mcp_server import (
    SERVER_NAME,
    _HANDLERS,
    _http_probe_url,
    call_tool,
    handle_rpc,
    list_tool_names,
    read_message,
    write_message,
)


@pytest.fixture(autouse=True)
def _isolate_default_hive_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "_isolated_hive_root"
    empty.mkdir(exist_ok=True)
    monkeypatch.setattr("hive_planner.runtime_paths.default_hive_root", lambda: empty)


def test_hive_planner_stdio_launch_ends_with_mcp_serve() -> None:
    command, args = hive_planner_stdio_launch(LauncherConfig(python_executable="py -3.11"))
    assert command
    assert args[-1] == "mcp-serve"
    assert "-m" in args or "--hive-cli" in [command, *args]


def test_initialize_and_tools_list() -> None:
    init = handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init is not None
    assert init["result"]["serverInfo"]["name"] == SERVER_NAME
    listed = handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    names = [item["name"] for item in listed["result"]["tools"]]
    assert "hive_ping" in names
    assert "hive_implementation_loop_status" in names
    assert "hive_voice_status" in names
    assert "hive_agent_invoke" in names
    assert "hive_agent_live" in names
    assert "hive_agent_catalog" in names
    assert "hive_inspect_runtime" in names
    assert "hive_inspect_audio" in names
    assert "hive_inspect_trace" in names
    assert "hive_inspect_source" in names
    assert "hive_inspect_compare" in names
    assert "hive_inspect_dap" in names
    assert "hive_inspect_break" in names
    assert "hive_inspect_debug_run" in names
    assert "hive_inspect_debug" in names
    assert "hive_inspect_locals" in names
    assert "hive_agents_propose" in names
    assert "hive_bug_hunt_diagnose" in names
    assert names == list_tool_names()


def test_ping_tool_reports_root(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    reply = handle_rpc(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "hive_ping", "arguments": {}},
        }
    )
    assert reply is not None
    assert reply["result"]["isError"] is False
    payload = json.loads(reply["result"]["content"][0]["text"])
    assert payload["ok"] is True
    assert payload["server"] == SERVER_NAME
    assert Path(payload["root"]) == tmp_path.resolve()


def test_bug_hunt_enable_keeps_a_zero_pause_when_omitted(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".cursor" / "commands").mkdir(parents=True)
    (tmp_path / ".cursor" / "commands" / "bug-hunt.md").write_text(
        "This run's pause is 0 seconds, so do not wait between passes.\n",
        encoding="utf-8",
    )
    reply = handle_rpc(
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {"name": "hive_bug_hunt_enable", "arguments": {"root": str(tmp_path)}},
        }
    )
    assert reply is not None
    payload = json.loads(reply["result"]["content"][0]["text"])
    assert payload["ok"] is True
    assert payload["pause_seconds"] == 0
    text = (tmp_path / ".cursor" / "commands" / "bug-hunt.md").read_text(encoding="utf-8")
    assert "pause is 0 seconds" in text
    assert "do not wait between passes" in text


def test_bug_hunt_enable_accepts_a_whole_decimal_ceiling(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    reply = handle_rpc(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "hive_bug_hunt_enable",
                "arguments": {"root": str(tmp_path), "iterations": 50.0},
            },
        }
    )
    payload = json.loads(reply["result"]["content"][0]["text"])
    assert payload["ok"] is True
    assert payload["iterations"] == 50


def test_unknown_tool_is_error() -> None:
    reply = handle_rpc(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "not_a_tool", "arguments": {}},
        }
    )
    assert reply["result"]["isError"] is True
    payload = json.loads(reply["result"]["content"][0]["text"])
    assert payload["ok"] is False


def test_blocked_hive_tool_is_not_mcp_is_error(tmp_path: Path) -> None:
    reply = handle_rpc(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "hive_implementation_loop_status",
                "arguments": {"root": str(tmp_path)},
            },
        }
    )
    assert reply["result"]["isError"] is False
    payload = json.loads(reply["result"]["content"][0]["text"])
    assert payload["ok"] is False


def test_unknown_method() -> None:
    reply = handle_rpc({"jsonrpc": "2.0", "id": 5, "method": "nope", "params": {}})
    assert reply["error"]["code"] == -32601


def test_notification_returns_none() -> None:
    assert handle_rpc({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_missing_content_length_is_not_eof() -> None:
    with pytest.raises(ValueError, match="Content-Length"):
        read_message(BytesIO(b"X-Foo: 1\r\n\r\n"))


def test_serve_keeps_running_after_a_bad_frame() -> None:
    from hive_planner.mcp_server import serve

    ping_buf = BytesIO()
    write_message(ping_buf, {"jsonrpc": "2.0", "id": 9, "method": "ping", "params": {}})
    stdin = BytesIO(b"X-Foo: 1\r\n\r\n" + ping_buf.getvalue())
    stdout = BytesIO()
    assert serve(stdin, stdout) == 0
    stdout.seek(0)
    first = read_message(stdout)
    second = read_message(stdout)
    assert first["error"]["code"] == -32700
    assert second["id"] == 9
    assert second["result"] == {}


def test_serve_keeps_running_after_a_non_utf8_body() -> None:
    from hive_planner.mcp_server import serve

    body = b'{"jsonrpc":"2.0","id":1}\xff'
    bad = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body
    ping_buf = BytesIO()
    write_message(ping_buf, {"jsonrpc": "2.0", "id": 9, "method": "ping", "params": {}})
    stdin = BytesIO(bad + ping_buf.getvalue())
    stdout = BytesIO()
    assert serve(stdin, stdout) == 0
    stdout.seek(0)
    first = read_message(stdout)
    second = read_message(stdout)
    assert first["error"]["code"] == -32700
    assert "UTF-8" in first["error"]["message"]
    assert second["id"] == 9
    assert second["result"] == {}


def test_content_length_roundtrip() -> None:
    buf = BytesIO()
    write_message(buf, {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {}})
    buf.seek(0)
    message = read_message(buf)
    assert message["method"] == "ping"
    reply = handle_rpc(message)
    assert reply["result"] == {}


def test_serve_bad_newline_json_replies_in_kind() -> None:
    from hive_planner.mcp_server import serve

    stdin = BytesIO(b"{not-json\n" + b'{"jsonrpc":"2.0","id":9,"method":"ping","params":{}}\n')
    stdout = BytesIO()
    assert serve(stdin, stdout) == 0
    lines = stdout.getvalue().decode("utf-8").splitlines()
    assert len(lines) == 2
    assert not lines[0].startswith("Content-Length")
    first, second = json.loads(lines[0]), json.loads(lines[1])
    assert first["error"]["code"] == -32700
    assert second["id"] == 9 and second["result"] == {}


def test_serve_answers_newline_delimited_json_in_kind() -> None:
    """voice_mcp_client (MCP stdio spec) sends one JSON object per line; the reply must be a line too."""
    from hive_planner.mcp_server import serve

    stdin = BytesIO(
        b'{"jsonrpc":"2.0","id":3,"method":"ping","params":{}}\n'
        b'{"jsonrpc":"2.0","id":4,"method":"tools/list","params":{}}\n'
    )
    stdout = BytesIO()
    assert serve(stdin, stdout) == 0
    lines = stdout.getvalue().decode("utf-8").splitlines()
    assert len(lines) == 2
    assert not lines[0].startswith("Content-Length")
    first, second = json.loads(lines[0]), json.loads(lines[1])
    assert first["id"] == 3 and first["result"] == {}
    assert second["id"] == 4 and second["result"]["tools"]


def test_read_frame_reports_framing() -> None:
    from hive_planner.mcp_server import read_frame

    newline_msg, newline = read_frame(BytesIO(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n'))
    assert newline is True and newline_msg["method"] == "ping"
    body = b'{"jsonrpc":"2.0","id":2,"method":"ping"}'
    framed_msg, framed = read_frame(BytesIO(f"Content-Length: {len(body)}\r\n\r\n".encode() + body))
    assert framed is False and framed_msg["id"] == 2
    assert read_frame(BytesIO(b"")) == (None, False)


def test_enable_writes_hive_planner_and_keeps_other_servers(tmp_path: Path) -> None:
    cursor = tmp_path / ".cursor"
    cursor.mkdir()
    (cursor / "mcp.json").write_text(
        json.dumps({"mcpServers": {"other": {"command": "npx", "args": ["demo"]}}}, indent=2),
        encoding="utf-8",
    )
    config = LauncherConfig(python_executable="py -3.11")
    result = run_set_hive_planner_mcp(tmp_path, config, enabled=True)
    assert result["ok"] is True
    assert result["enabled"] is True
    assert result["name"] == HIVE_PLANNER_MCP_NAME
    doc = load_mcp_document(tmp_path)
    assert doc["mcpServers"]["other"]["command"] == "npx"
    entry = doc["mcpServers"][HIVE_PLANNER_MCP_NAME]
    assert entry["command"]
    assert "mcp-serve" in entry["args"]
    assert hive_planner_mcp_enabled(doc) is True
    disabled = run_set_hive_planner_mcp(tmp_path, config, enabled=False)
    assert disabled["ok"] is True
    assert disabled["enabled"] is False
    again = load_mcp_document(tmp_path)
    assert again["mcpServers"][HIVE_PLANNER_MCP_NAME].get("disabled") is True
    assert hive_planner_mcp_enabled(again) is False


def test_disable_keeps_an_existing_url_server(tmp_path: Path) -> None:
    cursor = tmp_path / ".cursor"
    cursor.mkdir()
    (cursor / "mcp.json").write_text(
        json.dumps(
            {"mcpServers": {HIVE_PLANNER_MCP_NAME: {"url": "https://example.test/mcp"}}},
            indent=2,
        ),
        encoding="utf-8",
    )

    result = run_set_hive_planner_mcp(tmp_path, LauncherConfig(python_executable="py -3.11"), enabled=False)

    assert result["ok"] is True
    assert result["enabled"] is False
    entry = load_mcp_document(tmp_path)["mcpServers"][HIVE_PLANNER_MCP_NAME]
    assert entry["url"] == "https://example.test/mcp"
    assert "command" not in entry
    assert entry["disabled"] is True


def test_disable_keeps_custom_args(tmp_path: Path) -> None:
    cursor = tmp_path / ".cursor"
    cursor.mkdir()
    (cursor / "mcp.json").write_text(
        json.dumps(
            {"mcpServers": {HIVE_PLANNER_MCP_NAME: {"command": "python", "args": ["keep-me"]}}},
            indent=2,
        ),
        encoding="utf-8",
    )

    result = run_set_hive_planner_mcp(tmp_path, LauncherConfig(python_executable="py -3.11"), enabled=False)

    assert result["ok"] is True
    entry = load_mcp_document(tmp_path)["mcpServers"][HIVE_PLANNER_MCP_NAME]
    assert entry["command"] == "python"
    assert entry["args"] == ["keep-me"]
    assert entry["disabled"] is True


def test_peek_without_config_is_disabled(tmp_path: Path) -> None:
    result = peek_hive_planner_mcp(tmp_path, LauncherConfig(python_executable="py -3.11"))
    assert result["ok"] is True
    assert result["enabled"] is False


def test_cli_mcp_serve_dispatches(monkeypatch) -> None:
    called = {"n": 0}

    def fake_serve() -> int:
        called["n"] += 1
        return 0

    monkeypatch.setattr("hive_planner.mcp_server.serve", fake_serve)
    assert main(["mcp-serve"]) == 0
    assert called["n"] == 1


def test_call_tool_ping_explicit_root(tmp_path: Path) -> None:
    payload = call_tool("hive_ping", {"root": str(tmp_path)})
    assert payload["ok"] is True
    assert Path(payload["root"]) == tmp_path.resolve()


def test_call_tool_ping_rejects_missing_root(tmp_path: Path) -> None:
    missing = tmp_path / "missing"
    payload = call_tool("hive_ping", {"root": str(missing)})
    assert payload["ok"] is False
    assert "does not exist" in str(payload.get("error") or "").lower()


def test_call_tool_health_check_rejects_missing_root(tmp_path: Path) -> None:
    missing = tmp_path / "missing"
    payload = call_tool("hive_health_check", {"root": str(missing)})
    assert payload["ok"] is False
    assert "does not exist" in str(payload.get("error") or "").lower()


def test_call_tool_ping_resolves_code_workspace_file(tmp_path: Path) -> None:
    folder = tmp_path / "project"
    folder.mkdir()
    workspace = tmp_path / "hive.code-workspace"
    workspace.write_text(
        json.dumps({"folders": [{"path": str(folder)}]}),
        encoding="utf-8",
    )
    payload = call_tool("hive_ping", {"root": str(workspace)})
    assert payload["ok"] is True
    assert Path(payload["root"]) == folder.resolve()


def test_agnostic_observe_rejects_an_unknown_hit_and_keeps_a_real_one(tmp_path: Path) -> None:
    enabled = call_tool("hive_agnostic_loop_enable", {"root": str(tmp_path)})
    assert enabled["ok"] is True
    rejected = call_tool(
        "hive_agnostic_loop_observe",
        {"root": str(tmp_path), "reward": "inspect", "hit": "maybe"},
    )
    assert rejected["ok"] is False
    assert "hit" in rejected["error"]
    policy = tmp_path / ".hive" / "agnostic-loop" / "policy.json"
    assert not policy.is_file()

    miss = call_tool(
        "hive_agnostic_loop_observe",
        {"root": str(tmp_path), "reward": "inspect", "hit": False},
    )
    assert miss["ok"] is True
    assert miss["hit"] is False
    saved = json.loads(policy.read_text(encoding="utf-8"))
    assert saved["arms"]["inspect"]["beta"] == 2.0
    assert saved["observations"] == 1

    hit = call_tool(
        "hive_agnostic_loop_observe",
        {"root": str(tmp_path), "reward": "inspect", "hit": "true"},
    )
    assert hit["ok"] is True
    assert hit["hit"] is True
    saved = json.loads(policy.read_text(encoding="utf-8"))
    assert saved["arms"]["inspect"]["alpha"] == 2.0
    assert saved["observations"] == 2


def test_agnostic_arm_rejects_boolean_cycles(tmp_path: Path) -> None:
    payload = call_tool(
        "hive_agnostic_loop_arm",
        {"root": str(tmp_path), "reward": "focus", "cycles": True},
    )
    assert payload["ok"] is False
    assert payload["error"] == "cycles must be an integer"


def test_agnostic_choose_keeps_a_whole_cycle_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, int] = {}

    def fake_choose(root: Path, open_text, *, do_arm: bool, cycles: int) -> dict:
        del root, open_text, do_arm
        seen["cycles"] = cycles
        return {"ok": True}

    monkeypatch.setattr(
        "hive_planner.launcher.service.run_project_agnostic_loop_choose",
        fake_choose,
    )
    payload = call_tool("hive_agnostic_loop_choose", {"root": str(tmp_path), "cycles": 4.0})
    assert payload["ok"] is True
    assert seen["cycles"] == 4


def test_handlers_cover_every_listed_tool() -> None:
    assert set(list_tool_names()) == set(_HANDLERS)


def test_bug_hunt_diagnose_is_read_only(tmp_path: Path) -> None:
    hunt = tmp_path / ".hive" / "bug-hunt"
    hunt.mkdir(parents=True)
    (hunt / "continue.json").write_text(
        json.dumps(
            {
                "active": True,
                "file": "src/example.py",
                "outcome": "committed",
                "committed": 1,
                "consecutive_empty": 0,
                "ceiling": 50,
                "pause": 0,
            }
        ),
        encoding="utf-8",
    )
    (hunt / "rank-rows.jsonl").write_text(
        json.dumps({"file": "a.py", "outcome": "committed"}) + "\n"
        + json.dumps({"file": "b.py", "outcome": "empty"}) + "\n",
        encoding="utf-8",
    )
    payload = call_tool("hive_bug_hunt_diagnose", {"root": str(tmp_path)})
    assert payload["ok"] is True
    assert payload["continue"]["file"] == "src/example.py"
    assert payload["rank_rows"]["total"] == 2
    assert payload["rank_rows"]["by_outcome"]["committed"] == 1
    assert payload["rank_rows"]["by_outcome"]["empty"] == 1
    assert (hunt / "rank-rows.jsonl").read_text(encoding="utf-8").count("\n") == 2


def test_agents_propose_without_candidates_is_refused(tmp_path: Path) -> None:
    payload = call_tool("hive_agents_propose", {"root": str(tmp_path)})
    assert payload["ok"] is False
    assert "candidates" in payload["error"].lower()


def test_voice_status_and_inspect_runtime_name_speech_child(tmp_path: Path) -> None:
    from hive_planner.voice_bot import VoiceBotConfig, save_voice_bot_config
    from hive_planner.config import RepoPaths

    paths = RepoPaths(root=tmp_path)
    save_voice_bot_config(
        paths,
        VoiceBotConfig(
            speech_child="personaplex",
            personaplex_src=str(tmp_path / "src"),
            personaplex_weights=str(tmp_path / "w.safetensors"),
            personaplex_mimi=str(tmp_path / "m.safetensors"),
            personaplex_tokenizer=str(tmp_path / "t.model"),
        ),
    )
    status = call_tool("hive_voice_status", {"root": str(tmp_path)})
    assert status["ok"] is True
    assert status["panel"]["speech_child"] == "personaplex"
    assert status["panel"]["speech_label"] == "PersonaPlex"
    assert status["reachability"]["speech_label"] == "PersonaPlex"
    assert status["reachability"]["speech_http"] is status["reachability"]["moshi_http"]
    runtime = call_tool("hive_inspect_runtime", {"root": str(tmp_path)})
    assert runtime["stack"]["speech_child"] == "personaplex"
    assert runtime["stack"]["speech_label"] == "PersonaPlex"
    assert "encoder" in runtime["stack"]
    assert "llm" in runtime["stack"]


def test_voice_status_falls_back_to_hive_personaplex_when_project_has_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hive = tmp_path / "HIVE"
    hive.mkdir()
    cfg_dir = hive / ".hive" / "voice-bot"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "config.json").write_text(
        json.dumps(
            {
                "speech_child": "personaplex",
                "personaplex_src": "C:/src",
                "personaplex_weights": "C:/w.safetensors",
                "personaplex_mimi": "C:/m.safetensors",
                "personaplex_tokenizer": "C:/t.model",
                "voice_layer": "moshi",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("hive_planner.runtime_paths.default_hive_root", lambda: hive)
    monkeypatch.setattr("hive_planner.mcp_server._http_listening", lambda url, timeout=3.0: False)
    project = tmp_path / "proj"
    project.mkdir()
    (project / "START_HERE.md").write_text("# proj\n", encoding="utf-8")
    status = call_tool("hive_voice_status", {"root": str(project)})
    assert status["ok"] is True
    assert status["panel"]["speech_child"] == "personaplex"
    assert status["reachability"]["speech_child"] == "personaplex"
    runtime = call_tool("hive_inspect_runtime", {"root": str(project)})
    assert runtime["stack"]["speech_child"] == "personaplex"


def test_voice_timeout_and_status_round_trip(tmp_path: Path) -> None:
    saved = call_tool("hive_voice_set_mcp_timeout_s", {"root": str(tmp_path), "seconds": 12})
    assert saved["ok"] is True, saved
    status = call_tool("hive_voice_status", {"root": str(tmp_path)})
    assert status["ok"] is True
    assert status["panel"]["mcp_timeout_s"] == 12.0
    assert "reachability" in status
    assert "stack_reachable" in status
    allow = call_tool(
        "hive_voice_set_mcp_allowlist",
        {"root": str(tmp_path), "allowlist": '{"hive-planner": ["hive_ping"]}'},
    )
    assert allow["ok"] is True, allow
    status = call_tool("hive_voice_status", {"root": str(tmp_path)})
    assert status["panel"]["mcp_allowlist"] == {"hive-planner": ["hive_ping"]}


def test_agent_live_without_gui_reports_launcher_not_running(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("HIVE_AGENT_CONTROL_FILE", str(tmp_path / "no-control.json"))
    payload = call_tool("hive_agent_live", {"root": str(tmp_path)})
    assert payload["ok"] is False
    assert payload["error"] == "launcher_not_running"
    missing = call_tool("hive_agent_invoke", {"root": str(tmp_path)})
    assert missing["ok"] is False
    assert "action" in missing["error"]


def test_voice_retrieval_check_empty_sources(tmp_path: Path) -> None:
    payload = call_tool("hive_voice_retrieval_check", {"root": str(tmp_path)})
    assert payload["ok"] is True
    assert payload["rows"] == []


def test_agents_lint_reports_missing_agents_md(tmp_path: Path) -> None:
    payload = call_tool("hive_agents_lint", {"root": str(tmp_path)})
    assert payload["ok"] is False
    assert "error" in payload or payload.get("issues")


def test_http_probe_url_maps_moshi_websocket_to_http() -> None:
    assert _http_probe_url("ws://127.0.0.1:8998/api/chat") == "http://127.0.0.1:8998/api/chat"
    assert _http_probe_url("WS://127.0.0.1:8998/api/chat") == "http://127.0.0.1:8998/api/chat"
    assert _http_probe_url("wss://host/api/chat") == "https://host/api/chat"
    assert _http_probe_url("http://127.0.0.1:8011") == "http://127.0.0.1:8011"


def test_allowlist_schema_is_an_object_not_a_string() -> None:
    from hive_planner.mcp_server import TOOLS

    tool = next(item for item in TOOLS if item["name"] == "hive_voice_set_mcp_allowlist")
    assert tool["inputSchema"]["properties"]["allowlist"]["type"] == "object"


def test_dry_run_garbage_is_refused_not_a_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[bool] = []

    monkeypatch.setattr(
        "hive_planner.launcher.service.run_project_map_sync",
        lambda root, dry_run=False: called.append(dry_run) or {"ok": True},
    )
    payload = call_tool("hive_sync_impact_maps", {"root": str(tmp_path), "dry_run": "maybe"})
    assert payload["ok"] is False
    assert "dry_run" in payload["error"]
    assert called == []


def test_omit_allowlist_does_not_clear(tmp_path: Path) -> None:
    call_tool(
        "hive_voice_set_mcp_allowlist",
        {"root": str(tmp_path), "allowlist": {"hive-planner": ["hive_ping"]}},
    )
    refused = call_tool("hive_voice_set_mcp_allowlist", {"root": str(tmp_path)})
    assert refused["ok"] is False
    status = call_tool("hive_voice_status", {"root": str(tmp_path)})
    assert status["panel"]["mcp_allowlist"] == {"hive-planner": ["hive_ping"]}


def test_stack_reachable_does_not_require_unset_rag_urls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REFERENCE_ENCODER_URL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.setattr("hive_planner.mcp_server._http_listening", lambda url, timeout=3.0: True)
    monkeypatch.setattr("hive_planner.voice_moshi_server.moshi_http_up", lambda url, timeout=1.5: True)
    monkeypatch.setattr(
        "hive_planner.voice_moshi_server.reference_encoder_reachable",
        lambda env, timeout=3.0: False,
    )
    monkeypatch.setattr(
        "hive_planner.voice_moshi_server.rag_llm_reachable",
        lambda env, timeout=3.0: False,
    )
    status = call_tool("hive_voice_status", {"root": str(tmp_path)})
    assert status["ok"] is True
    assert not status["reachability"]["encoder_url"]
    assert not status["reachability"]["llm_base_url"]
    assert status["stack_reachable"] is True
    assert status["rag_stack_reachable"] is True


def test_allowlist_accepts_a_json_object_not_only_a_string(tmp_path: Path) -> None:
    payload = call_tool(
        "hive_voice_set_mcp_allowlist",
        {"root": str(tmp_path), "allowlist": {"hive-planner": ["hive_ping"]}},
    )
    assert payload["ok"] is True, payload
    status = call_tool("hive_voice_status", {"root": str(tmp_path)})
    assert status["panel"]["mcp_allowlist"] == {"hive-planner": ["hive_ping"]}


def test_bug_hunt_diagnose_marks_unreadable_continue(tmp_path: Path) -> None:
    hunt = tmp_path / ".hive" / "bug-hunt"
    hunt.mkdir(parents=True)
    (hunt / "continue.json").write_text("{not-json", encoding="utf-8")
    payload = call_tool("hive_bug_hunt_diagnose", {"root": str(tmp_path)})
    assert payload["continue"] is None
    assert payload["continue_unreadable"] is True


def test_wiring_audit_record_forwards_feature(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, str | None] = {}

    monkeypatch.setattr(
        "hive_planner.launcher.service.summarize_project",
        lambda _root: type("S", (), {"ok": True, "detail": ""})(),
    )
    monkeypatch.setattr("hive_planner.wiring_audit.wiring_audit_enforced", lambda _paths: True)

    def fake_record(paths, *, evidence, feature=None, **_k):
        del paths
        seen["evidence"] = evidence
        seen["feature"] = feature
        return tmp_path / "docs" / "specs" / "Voice_Bot" / "wiring-audit.md"

    monkeypatch.setattr("hive_planner.wiring_audit.record_wiring_audit", fake_record)
    monkeypatch.setattr(
        "hive_planner.wiring_audit.check_wiring_audit",
        lambda _paths, feature=None: type("R", (), {"ok": True, "detail": "", "to_dict": lambda self: {"ok": True}})(),
    )
    payload = call_tool(
        "hive_wiring_audit_record",
        {"root": str(tmp_path), "evidence": "pytest tests -q", "feature": "Voice_Bot"},
    )
    assert payload["ok"] is True, payload
    assert seen["feature"] == "Voice_Bot"
    assert seen["evidence"] == "pytest tests -q"


def test_allowlist_schema_requires_the_field() -> None:
    from hive_planner.mcp_server import TOOLS

    tool = next(item for item in TOOLS if item["name"] == "hive_voice_set_mcp_allowlist")
    assert "allowlist" in tool["inputSchema"]["required"]
    assert "Blank clears" not in tool["description"]


def test_wiring_audit_record_skipped_is_not_ok(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "hive_planner.launcher.service.summarize_project",
        lambda _root: type("S", (), {"ok": True, "detail": ""})(),
    )
    monkeypatch.setattr("hive_planner.wiring_audit.wiring_audit_enforced", lambda _paths: False)
    payload = call_tool(
        "hive_wiring_audit_record",
        {"root": str(tmp_path), "evidence": "pytest tests -q"},
    )
    assert payload["ok"] is False
    assert payload["skipped"] is True
    assert "nothing was recorded" in payload["error"]


def test_accept_invalid_role_is_refused_before_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []
    monkeypatch.setattr(
        "hive_planner.launcher.service.run_project_implementation_loop_accept",
        lambda root, role: called.append(role) or {"ok": True},
    )
    payload = call_tool(
        "hive_implementation_loop_accept",
        {"root": str(tmp_path), "role": "auditor"},
    )
    assert payload["ok"] is False
    assert "role must be" in payload["error"]
    assert called == []


def test_bug_hunt_enable_refuses_boolean_iterations(tmp_path: Path) -> None:
    payload = call_tool(
        "hive_bug_hunt_enable",
        {"root": str(tmp_path), "iterations": True},
    )
    assert payload["ok"] is False
    assert "iterations" in payload["error"]


def test_known_tool_crash_is_payload_not_jsonrpc_internal(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_arguments):
        raise RuntimeError("probe crash")

    monkeypatch.setitem(_HANDLERS, "hive_ping", boom)
    reply = handle_rpc(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "hive_ping", "arguments": {}},
        }
    )
    assert reply is not None
    assert "error" not in reply
    assert reply["result"]["isError"] is False
    payload = json.loads(reply["result"]["content"][0]["text"])
    assert payload["ok"] is False
    assert "probe crash" in payload["error"]
