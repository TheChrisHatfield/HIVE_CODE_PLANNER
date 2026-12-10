"""VoiceBot's connections: local HTTP probes, and MCP calls into hive-planner."""

from __future__ import annotations

import http.server
import socket
import threading
import urllib.request

import pytest

from hive_planner import mcp_server, voice_moshi_server
from hive_planner.voice_mcp_client import reports_failure
from hive_planner.voice_mcp_gate import REFUSAL_SCHEMA, validate_mcp_arguments


class _Ok(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


def test_local_server_is_found_even_with_a_system_proxy(monkeypatch):
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Ok)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setattr(urllib.request, "_opener", None)
    try:
        assert voice_moshi_server.moshi_http_up(f"ws://127.0.0.1:{web.server_port}/api/chat")
    finally:
        web.shutdown()
        web.server_close()


def test_a_non_http_program_on_the_port_reads_as_down():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def answer():
        conn, _ = listener.accept()
        conn.recv(1000)
        conn.sendall(b"SSH-2.0-not-a-web-server\r\n")
        conn.close()

    thread = threading.Thread(target=answer, daemon=True)
    thread.start()
    try:
        assert voice_moshi_server.moshi_http_up(f"ws://127.0.0.1:{listener.getsockname()[1]}/") is False
    finally:
        thread.join(timeout=5)
        listener.close()


@pytest.mark.parametrize(
    "text, failed",
    [
        ('{"ok": false, "error": "refused"}', True),
        ('{"ok": true}', False),
        ('{"ok": false, "timeout": true}', False),  # a wait with nothing new
        ("plain text", False),
        ("[1, 2]", False),
    ],
)
def test_a_refusal_inside_a_successful_mcp_reply_is_a_failure(text, failed):
    assert reports_failure([{"type": "text", "text": text}]) is failed


@pytest.mark.parametrize("value, refusal", [("x", None), (None, None), (3, REFUSAL_SCHEMA)])
def test_a_list_of_types_in_a_tool_schema(value, refusal):
    schema = {"type": "object", "properties": {"a": {"type": ["string", "null"]}}}
    assert validate_mcp_arguments(schema, {"a": value}) == refusal


@pytest.mark.parametrize("limit, asked, expected", [("30", 60, 27), ("30", 5, 5), ("", 60, 60), ("junk", 60, 60), ("4", 60, 3)])
def test_a_blocking_wait_ends_before_the_client_gives_up(monkeypatch, limit, asked, expected):
    monkeypatch.setenv("HIVE_MCP_CLIENT_TIMEOUT_S", limit)
    assert mcp_server._within_client_timeout(asked) == expected


@pytest.mark.parametrize("value", ["false", "true", 1])
def test_only_a_real_true_marks_a_page_as_human(tmp_path, monkeypatch, value):
    monkeypatch.delenv("HIVE_PAGER_SLOT", raising=False)
    (tmp_path / "hive-pager.toml").write_text("[slots.a1]\n[slots.a2]\n", encoding="utf-8")
    out = mcp_server.call_tool("pager_page", {"root": str(tmp_path), "from": "a1", "to": "a2", "body": "x",
                                              "trust": "human", "operator_confirm": value})
    assert out["ok"] is False
