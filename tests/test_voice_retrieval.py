"""R40: retrieval sources for Moshi-RAG and coding. Validation, live checks, retrieval, config and settings path."""

from __future__ import annotations

import json
import socket
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from hive_planner.config import RepoPaths
from hive_planner.launcher.voice_panel_controller import VoicePanelController
from hive_planner.voice_bot import VoiceBotConfig, VoiceBotError, load_voice_bot_config, save_voice_bot_config
from hive_planner.voice_retrieval import (
    RETRIEVAL_CHARS,
    RetrievalError,
    RetrievalSource,
    check_source,
    collect_lines,
    retrieve,
    validate_sources,
)


def _src(**kw) -> RetrievalSource:
    return RetrievalSource.from_dict(kw)


@pytest.fixture
def notes_db(tmp_path: Path) -> Path:
    db = tmp_path / "kb.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE facts (id INTEGER, topic TEXT, body TEXT)")
    conn.executemany(
        "INSERT INTO facts VALUES (?, ?, ?)",
        [(1, "moshi", "Moshi-RAG injects retrieved text"), (2, "bug", "unrelated row")],
    )
    conn.commit()
    conn.close()
    return db


# --- validation -----------------------------------------------------------------------------


def test_valid_list_round_trips() -> None:
    sources = validate_sources(
        [
            {"name": "kb", "kind": "sqlite", "target": "x.db", "sql": "SELECT body FROM facts WHERE topic = :query"},
            {"name": "web1", "kind": "web", "target": "https://search.example/?q={query}", "api_key_env": "WEB_KEY"},
        ]
    )
    assert [s.name for s in sources] == ["kb", "web1"]
    assert sources[1].to_dict()["api_key_env"] == "WEB_KEY"


@pytest.mark.parametrize(
    "entry, message",
    [
        ({"name": "a", "kind": "ftp", "target": "x"}, "kind must be one of"),
        ({"name": "bad name!", "kind": "docs", "target": "x"}, "name must match"),
        ({"name": "a", "kind": "docs", "target": "x", "rogue": 1}, "unknown retrieval source keys"),
        ({"name": "a", "kind": "web", "target": "https://x.example/"}, "must contain {query}"),
        ({"name": "a", "kind": "web", "target": "ftp://x/{query}"}, "target must be an http"),
        ({"name": "a", "kind": "sqlite", "target": "x.db", "sql": "DELETE FROM t WHERE topic = :query"}, "must start with SELECT"),
        ({"name": "a", "kind": "sqlite", "target": "x.db", "sql": "SELECT 1 FROM t WHERE x = :query; DROP TABLE t"}, "single statement"),
        ({"name": "a", "kind": "sqlite", "target": "x.db", "sql": "SELECT 1 FROM t"}, "named parameter :query"),
        ({"name": "a", "kind": "docs", "target": "x", "api_key_env": "K"}, "web and custom_http only"),
        ({"name": "a", "kind": "docs", "target": "x", "enabled": "yes"}, "enabled must be true or false"),
    ],
)
def test_invalid_entries_are_refused(entry: dict, message: str) -> None:
    with pytest.raises(RetrievalError, match=message):
        validate_sources([entry])


def test_duplicate_names_refused() -> None:
    with pytest.raises(RetrievalError, match="unique"):
        validate_sources([{"name": "a", "kind": "docs", "target": "x"}, {"name": "a", "kind": "docs", "target": "y"}])


def test_voice_bot_config_refuses_bad_sources(tmp_path: Path) -> None:
    with pytest.raises(VoiceBotError, match="retrieval_sources"):
        VoiceBotConfig(retrieval_sources=[{"name": "a", "kind": "nope", "target": "x"}])


def test_config_round_trips_through_disk(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path.resolve())
    entry = {"name": "docs1", "kind": "docs", "target": str(tmp_path)}
    save_voice_bot_config(paths, VoiceBotConfig(retrieval_sources=[entry]))
    assert load_voice_bot_config(paths).retrieval_sources == [entry]


# --- checks and retrieval (real sources) ----------------------------------------------------


def test_sqlite_retrieve_and_check(notes_db: Path) -> None:
    src = _src(name="kb", kind="sqlite", target=str(notes_db), sql="SELECT body FROM facts WHERE topic = :query")
    assert retrieve(src, "moshi") == [{"source": "kb", "text": "body=Moshi-RAG injects retrieved text"}]
    assert check_source(src)["status"] == "ok"


def test_sqlite_is_read_only(notes_db: Path) -> None:
    src = _src(name="kb", kind="sqlite", target=str(notes_db), sql="SELECT body FROM facts WHERE topic = :query")
    conn = sqlite3.connect(f"file:{notes_db.as_posix()}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM facts")
    conn.close()
    assert retrieve(src, "bug") == [{"source": "kb", "text": "body=unrelated row"}]


def test_sqlite_missing_file_and_bad_sql(tmp_path: Path, notes_db: Path) -> None:
    missing = _src(name="kb", kind="sqlite", target=str(tmp_path / "nope.db"), sql="SELECT 1 FROM facts WHERE a = :query")
    assert check_source(missing)["status"] == "not_found"
    bad_table = _src(name="kb", kind="sqlite", target=str(notes_db), sql="SELECT x FROM no_such_table WHERE a = :query")
    assert check_source(bad_table)["status"] == "bad_sql"


def test_docs_retrieve_and_check(tmp_path: Path) -> None:
    (tmp_path / "notes.md").write_text("alpha line\nMoshi retrieval wiring note\n", encoding="utf-8")
    (tmp_path / "skip.bin").write_text("Moshi binary should be ignored", encoding="utf-8")
    src = _src(name="docs1", kind="docs", target=str(tmp_path))
    hits = retrieve(src, "moshi")
    assert hits == [{"source": "docs1", "text": "notes.md: Moshi retrieval wiring note"}]
    assert check_source(src) == {"name": "docs1", "kind": "docs", "status": "ok", "detail": "1 .txt/.md file(s)"}


def test_collect_lines_skips_an_oversize_hit_and_keeps_later_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_retrieve(source, query, *, limit=5, **_kw):
        return [
            {"source": source.name, "text": "x" * (RETRIEVAL_CHARS + 10)},
            {"source": source.name, "text": "thin fact that still fits"},
        ][:limit]

    monkeypatch.setattr("hive_planner.voice_retrieval.retrieve", fake_retrieve)
    lines = collect_lines([{"name": "kb", "kind": "docs", "target": str(tmp_path)}], "moshi")
    blob = "\n".join(lines)
    assert "thin fact that still fits" in blob
    assert ("x" * 80) not in blob


def test_collect_lines_skips_a_blank_hit_and_keeps_later_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_retrieve(source, query, *, limit=5, **_kw):
        return [
            {"source": source.name, "text": "   "},
            {"source": source.name, "text": "thin fact after a blank"},
        ][:limit]

    monkeypatch.setattr("hive_planner.voice_retrieval.retrieve", fake_retrieve)
    lines = collect_lines([{"name": "kb", "kind": "docs", "target": str(tmp_path)}], "moshi")
    blob = "\n".join(lines)
    assert "thin fact after a blank" in blob
    assert blob.count("[kb]") == 1


def test_docs_missing_folder(tmp_path: Path) -> None:
    src = _src(name="docs1", kind="docs", target=str(tmp_path / "absent"))
    assert check_source(src)["status"] == "not_found"
    with pytest.raises(RetrievalError, match="folder does not exist"):
        retrieve(src, "moshi")


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - stdlib name
        if "q=" in self.path and "boom" in self.path:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"{}")
            return
        body = json.dumps({"results": [{"title": "Moshi", "snippet": "found via http"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # silence test output
        return


@pytest.fixture
def http_base() -> str:
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_custom_http_retrieve_and_check(http_base: str) -> None:
    src = _src(name="api", kind="custom_http", target=f"{http_base}/search?q={{query}}")
    assert check_source(src)["status"] == "ok"
    assert retrieve(src, "moshi") == [{"source": "api", "text": "Moshi — found via http"}]


def test_http_error_status_is_still_reachable_but_retrieve_refuses(http_base: str) -> None:
    boom = _src(name="api", kind="custom_http", target=f"{http_base}/boom?q={{query}}")
    assert check_source(boom)["status"] == "ok"  # a status code means something answered
    with pytest.raises(RetrievalError, match="HTTP error"):
        retrieve(boom, "x")


def test_unreachable_endpoint_reports_unreachable() -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    src = _src(name="api", kind="custom_http", target=f"http://127.0.0.1:{port}/?q={{query}}")
    assert check_source(src, timeout=1)["status"] == "unreachable"
    with pytest.raises(RetrievalError, match="unreachable"):
        retrieve(src, "x", timeout=1)


def test_postgres_without_dsn_or_driver_reports_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    src = _src(name="pg", kind="postgres", target="HIVE_PG_DSN", sql="SELECT body FROM facts WHERE topic = :query")
    result = check_source(src, environ={})
    assert result["status"] in ("driver_missing", "dsn_env_missing")


def test_disabled_source_is_skipped_everywhere(notes_db: Path) -> None:
    src = _src(name="kb", kind="sqlite", target=str(notes_db), enabled=False, sql="SELECT body FROM facts WHERE topic = :query")
    assert check_source(src)["status"] == "disabled"
    with pytest.raises(RetrievalError, match="disabled"):
        retrieve(src, "moshi")


# --- settings path (controller save -> config -> status -> live check) ---------------------


def test_settings_save_then_status_and_live_check(tmp_path: Path, notes_db: Path) -> None:
    ctrl = VoicePanelController(lambda: tmp_path)
    payload = json.dumps(
        [{"name": "kb", "kind": "sqlite", "target": str(notes_db), "sql": "SELECT body FROM facts WHERE topic = :query"}]
    )
    ok, message = ctrl.set_voice_setting_json("retrieval_sources", payload)
    assert ok is True, message
    assert "target" not in message  # values are never echoed
    rows = ctrl.status()["retrieval_sources"]
    assert rows == [{"name": "kb", "kind": "sqlite", "enabled": "on", "status": "not checked"}]
    live = ctrl.retrieval_check_rows()
    assert live[0]["status"] == "ok"


def test_settings_refuses_bad_list_and_writes_nothing(tmp_path: Path) -> None:
    ctrl = VoicePanelController(lambda: tmp_path)
    ok, message = ctrl.set_voice_setting_json("retrieval_sources", '{"name": "a"}')
    assert ok is False and "JSON list" in message
    ok, message = ctrl.set_voice_setting_json("retrieval_sources", '[{"name": "a", "kind": "ftp", "target": "x"}]')
    assert ok is False and "kind must be one of" in message
    assert not (tmp_path / ".hive" / "voice-bot" / "config.json").exists() or load_voice_bot_config(
        RepoPaths(root=tmp_path.resolve())
    ).retrieval_sources == []


def test_settings_blank_clears_sources(tmp_path: Path, notes_db: Path) -> None:
    ctrl = VoicePanelController(lambda: tmp_path)
    ctrl.set_voice_setting_json(
        "retrieval_sources",
        json.dumps([{"name": "kb", "kind": "sqlite", "target": str(notes_db), "sql": "SELECT body FROM facts WHERE topic = :query"}]),
    )
    ok, _ = ctrl.set_voice_setting_json("retrieval_sources", "")
    assert ok is True
    assert ctrl.status()["retrieval_sources"] == []
