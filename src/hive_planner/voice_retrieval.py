"""R40: read-only retrieval sources for Moshi-RAG and coding (web, SQLite, Postgres, docs, custom HTTP).

Config entries come from `.hive/voice-bot/config.json` key `retrieval_sources`. This module
validates them, checks wiring and connectivity, and retrieves snippets. It never writes to a source.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hive_planner.local_http import open_url

KINDS: tuple[str, ...] = ("web", "custom_http", "sqlite", "postgres", "docs")
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
DOC_SUFFIXES = (".txt", ".md")
DOC_MAX_BYTES = 256 * 1024
DEFAULT_TIMEOUT_S = 5.0
CHECK_QUERY = "ping"
_KEYS = ("name", "kind", "target", "enabled", "sql", "api_key_env")


class RetrievalError(ValueError):
    """Invalid retrieval source entry or refused retrieval."""


@dataclass(frozen=True)
class RetrievalSource:
    name: str
    kind: str
    target: str
    enabled: bool = True
    sql: str | None = None
    api_key_env: str | None = None

    @classmethod
    def from_dict(cls, data: Any) -> RetrievalSource:
        if not isinstance(data, dict):
            raise RetrievalError("each retrieval_sources entry must be an object")
        unknown = sorted(set(data) - set(_KEYS))
        if unknown:
            raise RetrievalError(f"unknown retrieval source keys: {', '.join(unknown)}")
        name = str(data.get("name", ""))
        if not NAME_RE.match(name):
            raise RetrievalError("retrieval source name must match [A-Za-z0-9_-]{1,40}")
        kind = str(data.get("kind", ""))
        if kind not in KINDS:
            raise RetrievalError(f"retrieval source '{name}' kind must be one of: {', '.join(KINDS)}")
        target = str(data.get("target", "")).strip()
        if not target:
            raise RetrievalError(f"retrieval source '{name}' needs a target")
        enabled = data.get("enabled", True)
        if not isinstance(enabled, bool):
            raise RetrievalError(f"retrieval source '{name}' enabled must be true or false")
        sql = data.get("sql")
        api_key_env = data.get("api_key_env")
        if kind in ("web", "custom_http"):
            if "{query}" not in target:
                raise RetrievalError(f"retrieval source '{name}' target must contain {{query}}")
            if not target.lower().startswith(("http://", "https://")):
                raise RetrievalError(f"retrieval source '{name}' target must be an http(s) URL")
        if kind in ("sqlite", "postgres"):
            sql = _check_sql(name, sql)
        else:
            sql = None
        if api_key_env is not None and kind not in ("web", "custom_http"):
            raise RetrievalError(f"retrieval source '{name}' api_key_env applies to web and custom_http only")
        if api_key_env is not None and not str(api_key_env).strip():
            api_key_env = None
        return cls(
            name=name,
            kind=kind,
            target=target,
            enabled=enabled,
            sql=sql,
            api_key_env=str(api_key_env).strip() if api_key_env else None,
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name, "kind": self.kind, "target": self.target, "enabled": self.enabled}
        if self.sql is not None:
            out["sql"] = self.sql
        if self.api_key_env is not None:
            out["api_key_env"] = self.api_key_env
        return out


def _check_sql(name: str, sql: Any) -> str:
    if not isinstance(sql, str) or not sql.strip():
        raise RetrievalError(f"retrieval source '{name}' needs a sql SELECT with :query")
    text = sql.strip().rstrip(";").strip()
    if ";" in text:
        raise RetrievalError(f"retrieval source '{name}' sql must be a single statement")
    if not re.match(r"(?is)^select\b", text):
        raise RetrievalError(f"retrieval source '{name}' sql must start with SELECT")
    if ":query" not in text:
        raise RetrievalError(f"retrieval source '{name}' sql must use the named parameter :query")
    return text


def validate_sources(raw: Any) -> list[RetrievalSource]:
    """Validate the `retrieval_sources` config value. Refuses the whole list on any bad entry."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise RetrievalError("retrieval_sources must be a list")
    sources = [RetrievalSource.from_dict(item) for item in raw]
    names = [s.name for s in sources]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise RetrievalError(f"retrieval source names must be unique: {', '.join(dupes)}")
    return sources


def _headers(source: RetrievalSource, environ: Any) -> dict[str, str]:
    headers = {"Accept": "application/json", "User-Agent": "hive-voice-retrieval/1"}
    if source.api_key_env:
        key = str(environ.get(source.api_key_env, "")).strip()
        if key:
            headers["Authorization"] = f"Bearer {key}"
    return headers


def _http_get(url: str, headers: dict[str, str], timeout: float) -> tuple[bool, int | None, bytes | None]:
    """Return (answered, status, body). Any HTTP status means the endpoint answered; connection errors do not."""
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with open_url(req, timeout) as resp:
            return True, int(resp.status), resp.read(DOC_MAX_BYTES)
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(DOC_MAX_BYTES)
        except OSError:
            body = None
        return True, int(exc.code), body
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        return False, None, None


def _snippets_from_json(source: str, payload: Any, limit: int) -> list[dict[str, str]]:
    items: Any = payload
    if isinstance(payload, dict):
        items = payload.get("results", [])
    if not isinstance(items, list):
        return []
    out: list[dict[str, str]] = []
    for item in items[:limit]:
        if isinstance(item, str):
            text = item
        elif isinstance(item, dict):
            parts = [str(item.get(k, "")).strip() for k in ("title", "snippet", "text", "content")]
            text = " — ".join(p for p in parts if p)
        else:
            continue
        if text:
            out.append({"source": source, "text": text[:2000]})
    return out


def _doc_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in DOC_SUFFIXES)


def _doc_hits(source: RetrievalSource, query: str, limit: int) -> list[dict[str, str]]:
    root = Path(source.target)
    terms = [t.lower() for t in re.findall(r"[A-Za-z0-9_]{3,}", query)]
    hits: list[dict[str, str]] = []
    for path in _doc_files(root):
        try:
            text = path.read_bytes()[:DOC_MAX_BYTES].decode("utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            low = line.lower()
            if terms and any(term in low for term in terms):
                hits.append({"source": source.name, "text": f"{path.name}: {line.strip()[:500]}"})
                if len(hits) >= limit:
                    return hits
    return hits


def _sqlite_rows(source: RetrievalSource, query: str, limit: int) -> list[dict[str, str]]:
    path = Path(source.target)
    uri = f"file:{path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=DEFAULT_TIMEOUT_S)
    try:
        cur = conn.execute(source.sql or "", {"query": query})
        cols = [c[0] for c in cur.description or []]
        rows = cur.fetchmany(limit)
    finally:
        conn.close()
    return [{"source": source.name, "text": " | ".join(f"{c}={v}" for c, v in zip(cols, row))} for row in rows]


def _postgres_rows(source: RetrievalSource, query: str, limit: int, environ: Any) -> list[dict[str, str]]:
    import importlib.util

    if importlib.util.find_spec("psycopg") is None:
        raise RetrievalError("driver_missing")
    dsn = str(environ.get(source.target, "")).strip()
    if not dsn:
        raise RetrievalError("dsn_env_missing")
    import psycopg  # type: ignore[import-not-found]

    sql = re.sub(r":query\b", "%(query)s", source.sql or "")
    with psycopg.connect(dsn, connect_timeout=int(DEFAULT_TIMEOUT_S)) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, {"query": query})
            cols = [c.name for c in cur.description or []]
            rows = cur.fetchmany(limit)
    return [{"source": source.name, "text": " | ".join(f"{c}={v}" for c, v in zip(cols, row))} for row in rows]


def check_source(source: RetrievalSource, *, environ: Any | None = None, timeout: float = DEFAULT_TIMEOUT_S) -> dict[str, str]:
    """Wiring and connectivity check. Returns {name, kind, status, detail}. Never raises."""
    env = os.environ if environ is None else environ
    row = {"name": source.name, "kind": source.kind}
    if not source.enabled:
        return {**row, "status": "disabled", "detail": "enabled is false"}
    try:
        if source.kind in ("web", "custom_http"):
            url = source.target.replace("{query}", urllib.parse.quote(CHECK_QUERY))
            answered, status, _body = _http_get(url, _headers(source, env), timeout)
            if answered:
                return {**row, "status": "ok", "detail": f"endpoint answered HTTP {status}"}
            return {**row, "status": "unreachable", "detail": "no HTTP answer"}
        if source.kind == "docs":
            root = Path(source.target)
            if not root.is_dir():
                return {**row, "status": "not_found", "detail": "folder does not exist"}
            count = len(_doc_files(root))
            return {**row, "status": "ok", "detail": f"{count} .txt/.md file(s)"}
        if source.kind == "sqlite":
            path = Path(source.target)
            if not path.is_file():
                return {**row, "status": "not_found", "detail": "database file does not exist"}
            _sqlite_rows(source, CHECK_QUERY, 1)
            return {**row, "status": "ok", "detail": "query ran read-only"}
        if source.kind == "postgres":
            _postgres_rows(source, CHECK_QUERY, 1, env)
            return {**row, "status": "ok", "detail": "query ran read-only"}
    except RetrievalError as exc:
        status = str(exc) if str(exc) in ("driver_missing", "dsn_env_missing") else "error"
        return {**row, "status": status, "detail": str(exc)}
    except sqlite3.OperationalError as exc:
        return {**row, "status": "bad_sql" if "no such" in str(exc).lower() or "syntax" in str(exc).lower() else "error", "detail": str(exc)}
    except Exception as exc:  # noqa: BLE001 - a check reports, it does not crash the panel
        return {**row, "status": "error", "detail": type(exc).__name__}
    return {**row, "status": "error", "detail": "unknown kind"}


def retrieve(
    source: RetrievalSource,
    query: str,
    *,
    limit: int = 5,
    environ: Any | None = None,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> list[dict[str, str]]:
    """Return up to `limit` snippets `{source, text}`. Raises RetrievalError when the source is off or broken."""
    if not source.enabled:
        raise RetrievalError(f"retrieval source '{source.name}' is disabled")
    env = os.environ if environ is None else environ
    query = (query or "").strip()
    if not query:
        return []
    if limit < 1:
        raise RetrievalError("limit must be at least 1")
    if source.kind in ("web", "custom_http"):
        url = source.target.replace("{query}", urllib.parse.quote(query))
        answered, status, body = _http_get(url, _headers(source, env), timeout)
        if not answered:
            raise RetrievalError(f"retrieval source '{source.name}' unreachable")
        if status is None or status >= 400:
            raise RetrievalError(f"retrieval source '{source.name}' returned an HTTP error")
        if body is None:
            raise RetrievalError(f"retrieval source '{source.name}' returned no body")
        try:
            payload = json.loads(body.decode("utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            raise RetrievalError(f"retrieval source '{source.name}' returned non-JSON") from exc
        return _snippets_from_json(source.name, payload, limit)
    if source.kind == "docs":
        if not Path(source.target).is_dir():
            raise RetrievalError(f"retrieval source '{source.name}' folder does not exist")
        return _doc_hits(source, query, limit)
    if source.kind == "sqlite":
        return _sqlite_rows(source, query, limit)
    if source.kind == "postgres":
        return _postgres_rows(source, query, limit, env)
    raise RetrievalError(f"unknown retrieval kind '{source.kind}'")


def check_all(sources: list[RetrievalSource], *, environ: Any | None = None) -> list[dict[str, str]]:
    return [check_source(s, environ=environ) for s in sources]


RETRIEVAL_PER_SOURCE = 3
RETRIEVAL_TOTAL = 8
RETRIEVAL_CHARS = 4000
SOURCES_ENV = "HIVE_RETRIEVAL_SOURCES"


def collect_lines(raw_sources: Any, query: str) -> list[str]:
    """R40 snippet lines for one query (coding turn or Moshi turn). Never raises.

    Caps: 3 per source, 8 total, 4000 chars. Oversize and blank snippets are skipped.
    A failed source adds `- [name] retrieval failed: <reason>`.
    """
    if not raw_sources:
        return []
    try:
        sources = validate_sources(raw_sources)
    except RetrievalError as exc:
        return [f"- retrieval config refused: {exc}"]
    lines: list[str] = []
    snippets = 0
    chars = 0
    for src in sources:
        if not src.enabled:
            continue
        room = RETRIEVAL_TOTAL - snippets
        if room <= 0:
            break
        try:
            hits = retrieve(src, query, limit=min(RETRIEVAL_PER_SOURCE, room))
        except Exception as exc:  # noqa: BLE001 - a bad source reports, it does not fail the turn
            reason = str(exc) if isinstance(exc, RetrievalError) else type(exc).__name__
            lines.append(f"- [{src.name}] retrieval failed: {reason}")
            continue
        for hit in hits:
            text = str(hit.get("text", "")).strip()
            if not text:
                continue
            if snippets >= RETRIEVAL_TOTAL:
                return lines
            if chars + len(text) > RETRIEVAL_CHARS:
                continue
            lines.append(f"- [{src.name}] {text}")
            snippets += 1
            chars += len(text)
    return lines


def sources_env_value(raw_sources: Any) -> str | None:
    """JSON for the q8 child env (`HIVE_RETRIEVAL_SOURCES`), or None when no sources are configured.

    Only validated entries are written. Entries carry env var names, never secret values.
    """
    if not raw_sources:
        return None
    sources = validate_sources(raw_sources)
    return json.dumps([s.to_dict() for s in sources], separators=(",", ":"))
