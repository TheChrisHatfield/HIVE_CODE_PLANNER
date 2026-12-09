"""Moshi websocket keepalive: a stalled q8 event loop must not close a live call with 1011."""

from __future__ import annotations

import pytest

from hive_planner import voice_moshi as vm


def test_open_session_allows_a_long_ping_timeout(monkeypatch):
    seen: dict = {}

    def fake_connect(url, **kwargs):
        seen.update(kwargs)
        raise OSError("stop after recording the connect arguments")

    import websockets.sync.client as client

    monkeypatch.setattr(vm, "moshi_installed", lambda: True)
    monkeypatch.setattr(client, "connect", fake_connect)

    with pytest.raises(Exception):
        vm.open_session("ws://127.0.0.1:1/api/chat", timeout=1.0)

    assert seen["ping_interval"] == 20
    assert seen["ping_timeout"] == vm.MOSHI_PING_TIMEOUT_S
    assert seen["ping_timeout"] >= 60
