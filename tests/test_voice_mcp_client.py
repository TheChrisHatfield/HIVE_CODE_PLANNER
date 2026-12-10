"""R39 / M4b: stdio MCP client, pre-approval preflight, R6 approval, and tools/call.

Every test uses a fake stdio MCP server written to tmp_path. It logs each JSON-RPC method it receives,
so a test can prove that `tools/call` ran (or did not run). Fixture-only: this never writes G8 pass.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from hive_planner.voice_bot import VoiceBotConfig, VoiceBotError, voice_bot_config_path
from hive_planner.voice_mcp_client import McpCallError, call_mcp_tool, preflight_mcp_call
from hive_planner.voice_mcp_gate import (
    FAILED_SPAWN,
    FAILED_TIMEOUT,
    REFUSAL_DISABLED,
    REFUSAL_NOT_ALLOWED,
    REFUSAL_SCHEMA,
    REFUSAL_TOOL_UNKNOWN,
    REFUSAL_TRANSPORT,
    mcp_binding_hash,
)
from hive_planner.voice_moshi_lane import MoshiToolBroker
from voice_turn_support import make_repo, make_runner, wait_task_terminal

FAKE_SERVER = r'''
import json, os, sys, time

LOG = os.environ.get("FAKE_MCP_LOG")
TOOLS = [
    {"name": "echo", "inputSchema": {
        "type": "object",
        "required": ["text"],
        "properties": {"text": {"type": "string"}},
        "additionalProperties": False}},
    {"name": "hang", "inputSchema": {"type": "object"}},
]

def log(method):
    if LOG:
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(method + "\n")

def send(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()

for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    method = msg.get("method")
    log(method)
    if "id" not in msg:
        continue
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": msg["id"], "result": {"protocolVersion": "2024-11-05", "capabilities": {}, "serverInfo": {"name": "fake", "version": "1"}}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": TOOLS}})
    elif method == "tools/call":
        name = msg["params"]["name"]
        if name == "hang":
            time.sleep(60)
        args = msg["params"].get("arguments", {})
        send({"jsonrpc": "2.0", "id": msg["id"], "result": {"content": [{"type": "text", "text": "echo:" + str(args.get("text"))}], "isError": False}})
    else:
        send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "no such method"}})
'''


@pytest.fixture
def fake(tmp_path: Path) -> dict:
    """Write the fake server and a project .cursor/mcp.json that lists it as `fake`."""
    script = tmp_path / "fake_mcp_server.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    log = tmp_path / "fake_mcp.log"
    _write_mcp(tmp_path, {"fake": {"command": sys.executable, "args": [str(script)], "env": {"FAKE_MCP_LOG": str(log)}}})
    return {"root": tmp_path, "log": log}


def _write_mcp(root: Path, servers: dict) -> None:
    (root / ".cursor").mkdir(parents=True, exist_ok=True)
    (root / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")


def _methods(log: Path) -> list[str]:
    return log.read_text(encoding="utf-8").split() if log.exists() else []


def _cfg(**kw) -> VoiceBotConfig:
    base = {"mcp_allowlist": {"fake": ["echo", "hang"]}, "mcp_timeout_s": 3.0}
    base.update(kw)
    return VoiceBotConfig(**base)


ARGS = {"text": "hi"}


# -- config (dead-config: field loads and validates) -----------------------------------


def test_mcp_timeout_defaults_and_validates() -> None:
    assert VoiceBotConfig().mcp_timeout_s == 30.0
    for bad in (0, -1, 601, True, "5"):
        with pytest.raises(VoiceBotError):
            VoiceBotConfig(mcp_timeout_s=bad)  # type: ignore[arg-type]


# -- preflight (gate + tools/list schema, no tools/call) ---------------------------------


def test_preflight_returns_binding_and_never_calls_tools(fake) -> None:
    h = preflight_mcp_call(_cfg(), fake["root"], "fake", "echo", ARGS)
    assert h == mcp_binding_hash("fake", "echo", ARGS)
    assert "tools/list" in _methods(fake["log"])
    assert "tools/call" not in _methods(fake["log"])


def test_schema_mismatch_refuses_before_any_tools_call(fake) -> None:
    with pytest.raises(McpCallError) as err:
        preflight_mcp_call(_cfg(), fake["root"], "fake", "echo", {"text": 5})
    assert err.value.code == REFUSAL_SCHEMA
    assert "tools/call" not in _methods(fake["log"])


def test_extra_argument_is_schema_invalid(fake) -> None:
    with pytest.raises(McpCallError) as err:
        preflight_mcp_call(_cfg(), fake["root"], "fake", "echo", {"text": "a", "extra": 1})
    assert err.value.code == REFUSAL_SCHEMA


def test_tool_missing_from_server_list_is_unknown(fake) -> None:
    cfg = _cfg(mcp_allowlist={"fake": ["ghost"]})
    with pytest.raises(McpCallError) as err:
        preflight_mcp_call(cfg, fake["root"], "fake", "ghost", {})
    assert err.value.code == REFUSAL_TOOL_UNKNOWN


def test_tool_not_on_allow_list_is_refused_before_spawn(fake) -> None:
    with pytest.raises(McpCallError) as err:
        preflight_mcp_call(_cfg(), fake["root"], "fake", "delete_all", ARGS)
    assert err.value.code == REFUSAL_NOT_ALLOWED
    assert not fake["log"].exists(), "a refused call must not start the server"


def test_disabled_server_is_refused(fake) -> None:
    _write_mcp(fake["root"], {"fake": {"command": sys.executable, "disabled": True}})
    with pytest.raises(McpCallError) as err:
        preflight_mcp_call(_cfg(), fake["root"], "fake", "echo", ARGS)
    assert err.value.code == REFUSAL_DISABLED


def test_url_only_server_is_refused(fake) -> None:
    _write_mcp(fake["root"], {"fake": {"url": "https://example.invalid/mcp"}})
    with pytest.raises(McpCallError) as err:
        preflight_mcp_call(_cfg(), fake["root"], "fake", "echo", ARGS)
    assert err.value.code == REFUSAL_TRANSPORT


def test_missing_binary_is_a_spawn_failure(fake) -> None:
    _write_mcp(fake["root"], {"fake": {"command": "no-such-binary-hive-m4b-xyz"}})
    with pytest.raises(McpCallError) as err:
        preflight_mcp_call(_cfg(), fake["root"], "fake", "echo", ARGS)
    assert err.value.code == FAILED_SPAWN


# -- call (after approval): tools/call runs and returns the server output ----------------


def test_call_runs_tools_call_once_and_returns_content(fake) -> None:
    out = call_mcp_tool(_cfg(), fake["root"], "fake", "echo", ARGS)
    assert out["is_error"] is False
    assert out["content"] == [{"type": "text", "text": "echo:hi"}]
    assert out["binding_hash"] == mcp_binding_hash("fake", "echo", ARGS)
    assert _methods(fake["log"]).count("tools/call") == 1


def test_hung_server_times_out_as_runtime_failure(fake) -> None:
    with pytest.raises(McpCallError) as err:
        call_mcp_tool(_cfg(mcp_timeout_s=0.5), fake["root"], "fake", "hang", {})
    assert err.value.code == FAILED_TIMEOUT


# -- broker + runner: R6 approval wraps the MCP call -------------------------------------


@pytest.fixture
def runner_fake(tmp_path: Path, fake):
    """A real VoiceTaskRunner whose .hive config allow-lists the fake server."""
    paths = make_repo(tmp_path)
    cfg_path = voice_bot_config_path(paths)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps({"mcp_allowlist": {"fake": ["echo", "hang"]}, "mcp_timeout_s": 3.0}), encoding="utf-8"
    )
    r = make_runner(paths)
    yield r, fake
    r.close()


def _seed_snapshot(runner) -> str:
    out = runner.invoke_controller_tool(
        "submit_coding_task",
        instruction="seed",
        mode="ask",
        client_request_id="seed-mcp",
        workspace=str(runner.paths.root),
    )
    wait_task_terminal(runner, out["task_id"])
    return runner.state.coding_tasks[out["task_id"]].context_snapshot_id


def _call_line(server: str, tool: str, arguments: dict) -> str:
    return "TOOL: call_mcp_tool " + json.dumps({"server": server, "tool": tool, "arguments": arguments})


def test_proposal_opens_approval_without_running_the_tool(runner_fake) -> None:
    runner, fake = runner_fake
    broker = MoshiToolBroker(runner, workspace=str(runner.paths.root))
    try:
        broker.set_snapshot(_seed_snapshot(runner))
        row = broker.offer(_call_line("fake", "echo", ARGS))
        assert row["status"] == "pending_approval"
        assert row["action"] == "call fake echo"
        assert "tools/call" not in _methods(fake["log"])
    finally:
        broker.close()


def test_schema_invalid_proposal_opens_no_approval(runner_fake) -> None:
    runner, _fake = runner_fake
    broker = MoshiToolBroker(runner, workspace=str(runner.paths.root))
    try:
        broker.set_snapshot(_seed_snapshot(runner))
        row = broker.offer(_call_line("fake", "echo", {"text": 7}))
        assert row == {"status": "refused", "reason": REFUSAL_SCHEMA}
        assert broker.pending is None
    finally:
        broker.close()


def test_non_allowlisted_server_is_refused_and_never_started(runner_fake) -> None:
    runner, fake = runner_fake
    broker = MoshiToolBroker(runner, workspace=str(runner.paths.root))
    try:
        broker.set_snapshot(_seed_snapshot(runner))
        row = broker.offer(_call_line("other", "echo", ARGS))
        assert row == {"status": "refused", "reason": REFUSAL_NOT_ALLOWED}
        assert broker.pending is None
        assert not fake["log"].exists()
    finally:
        broker.close()


def test_approve_runs_tools_call_exactly_once(runner_fake) -> None:
    runner, fake = runner_fake
    broker = MoshiToolBroker(runner, workspace=str(runner.paths.root))
    try:
        broker.set_snapshot(_seed_snapshot(runner))
        broker.offer(_call_line("fake", "echo", ARGS))
        done = broker.decide("approve", label="call fake echo")
        assert done["status"] == "approved"
        execution = done["execution"]
        assert execution["status"] == "executed"
        assert execution["result"]["status"] == "ok"
        assert execution["result"]["content"] == [{"type": "text", "text": "echo:hi"}]
        assert _methods(fake["log"]).count("tools/call") == 1
        assert broker.pending is None
    finally:
        broker.close()


def test_deny_runs_nothing(runner_fake) -> None:
    runner, fake = runner_fake
    broker = MoshiToolBroker(runner, workspace=str(runner.paths.root))
    try:
        broker.set_snapshot(_seed_snapshot(runner))
        broker.offer(_call_line("fake", "echo", ARGS))
        assert broker.decide("deny", label="call fake echo")["status"] == "denied"
        assert "tools/call" not in _methods(fake["log"])
    finally:
        broker.close()


def test_changed_arguments_after_proposal_are_refused_at_approval(runner_fake) -> None:
    """R6 exact-args binding: arguments edited between proposal and approval never run."""
    runner, fake = runner_fake
    broker = MoshiToolBroker(runner, workspace=str(runner.paths.root))
    try:
        broker.set_snapshot(_seed_snapshot(runner))
        broker.offer(_call_line("fake", "echo", ARGS))
        broker._pending["args"]["arguments"]["text"] = "tampered"  # simulate a mutated proposal
        done = broker.decide("approve", label="call fake echo")
        assert done["status"] == "refused"
        assert done["reason"] == "binding_mismatch"
        assert "tools/call" not in _methods(fake["log"])
        assert broker.pending is None
    finally:
        broker.close()


def test_runner_reports_runtime_timeout_as_failed_not_refused(runner_fake) -> None:
    runner, _fake = runner_fake
    runner.config = _cfg(mcp_timeout_s=0.5)
    out = runner.invoke_controller_tool(
        "call_mcp_tool",
        server="fake",
        tool="hang",
        arguments={},
        workspace=str(runner.paths.root),
        context_snapshot_id=_seed_snapshot(runner),
    )
    assert out["status"] == "failed"
    assert out["reason"] == FAILED_TIMEOUT
