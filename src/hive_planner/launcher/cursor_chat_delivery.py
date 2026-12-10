"""Resolve a Cursor composer header and ask the in-workbench submitter to send a phrase.

This module reads ``composerHeaders`` read-only. It writes
``.hive/controls-execute/request.json`` and waits for ``result.json``. It does
not call ``submitChatMaybeAbortCurrent`` and it does not open the desktop bridge.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from urllib.parse import unquote, urlparse

from hive_planner.launcher.cursor_submitter import REQUEST_REL, RESULT_REL
from hive_planner.launcher.service import file_uri_to_path, resolve_linked_project_root
from hive_planner.text_files import decode_text_strict as _decode_saved_text
from hive_planner.text_files import read_json_object as _read_json_object

PHRASE_COMMANDS = {
    "bug hunt": ".cursor/commands/bug-hunt.md",
    "code spec": ".cursor/commands/implementation-loop.md",
    "agnostic loop": ".cursor/commands/agnostic-loop.md",
}

_WAIT_SECONDS = 10.0
_POLL_SECONDS = 0.1


def _same_path(left: Path, right: Path) -> bool:
    a = os.path.normcase(str(left))
    b = os.path.normcase(str(right))
    return a == b


def _uri_to_path(uri: str) -> Path | None:
    text = (uri or "").strip()
    if not text:
        return None
    if text.startswith("file://"):
        converted = file_uri_to_path(text)
        return Path(converted) if converted else None
    if text.startswith("file:"):
        parsed = urlparse(text)
        raw = unquote(parsed.path or "")
        if os.name == "nt" and raw.startswith("/") and len(raw) > 2 and raw[2] == ":":
            raw = raw[1:]
        if not raw:
            return None
        return Path(raw)
    return Path(text)


def _workspace_folder(workspace_json: Path) -> Path | None:
    data = _read_json_object(workspace_json)
    if data is None:
        return None
    folder_uri = data.get("folder")
    if isinstance(folder_uri, str) and folder_uri.strip():
        folder = _uri_to_path(folder_uri)
        if folder is None:
            return None
        if folder.suffix.lower() == ".code-workspace":
            return resolve_linked_project_root(folder)
        return folder
    workspace_uri = data.get("workspace")
    if isinstance(workspace_uri, str) and workspace_uri.strip():
        workspace = _uri_to_path(workspace_uri)
        if workspace is None:
            return None
        return resolve_linked_project_root(workspace)
    return None


def workspace_ids_for_repo(repo: Path, storage_root: Path) -> list[str]:
    """Return every workspaceStorage id whose folder is the active repo.

    Cursor keeps more than one slot for the same folder. Chat headers are
    stored per slot, so a caller that keeps only the first directory entry
    misses the composer in a later slot.
    """
    if not storage_root.is_dir():
        return []
    target = repo.resolve()
    found: list[str] = []
    for child in storage_root.iterdir():
        if not child.is_dir():
            continue
        meta = child / "workspace.json"
        if not meta.is_file():
            continue
        folder = _workspace_folder(meta)
        if folder is None:
            continue
        try:
            resolved = folder.resolve()
        except OSError:
            resolved = folder
        if _same_path(resolved, target):
            found.append(child.name)
    return found


def workspace_id_for_repo(repo: Path, storage_root: Path) -> str | None:
    """Return one workspaceStorage id whose folder is the active repo."""
    matches = workspace_ids_for_repo(repo, storage_root)
    if not matches:
        return None
    return matches[0]


def _cursor_user_dir() -> Path | None:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Cursor" / "User"


def _open_ro(db_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)


def _truthy(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().casefold() in {"1", "true", "yes"}
    return bool(value)


def _header_name(value: object) -> tuple[str, bool]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return "", False
    if not isinstance(value, dict):
        return "", False
    name = value.get("name")
    title = name.strip() if isinstance(name, str) else ""
    return title, _truthy(value.get("isDraft"))


def _titles_match(typed: str, title: str) -> bool:
    left = typed.strip()
    right = title.strip()
    if not left or not right:
        return False
    return left.casefold() == right.casefold()


def _loop_in_progress(repo: Path, phrase: str) -> bool:
    if phrase == "bug hunt":
        path = repo / ".hive" / "bug-hunt" / "continue.json"
        key = "active"
        want = True
    elif phrase == "code spec":
        path = repo / ".hive" / "implementation-loop" / "state.json"
        key = "status"
        want = ("running", "blocked")
    elif phrase == "agnostic loop":
        path = repo / ".hive" / "agnostic-loop" / "state.json"
        key = "status"
        want = "running"
    else:
        return False
    if not path.is_file():
        return False
    data = _read_json_object(path)
    if data is None:
        return False
    actual = data.get(key)
    if isinstance(want, tuple):
        return actual in want
    return actual == want


def _busy_reason(repo: Path, phrase: str) -> str:
    """Why this loop counts as already in progress. A blocked CodeSpec loop is not generating."""
    if phrase == "code spec":
        state = _read_json_object(repo / ".hive" / "implementation-loop" / "state.json") or {}
        if state.get("status") == "blocked":
            words = str(state.get("current_task") or "").split()
            task = f" on task {words[0]}" if words else ""
            why = str(state.get("blocked_reason") or "").strip()
            return f"CodeSpec is blocked{task}. {why[:300] or 'Pick Status and press Run for details.'}"
    return f"The {phrase} loop is already running on this project."


def _command_missing(repo: Path, phrase: str) -> bool:
    rel = PHRASE_COMMANDS.get(phrase)
    if rel is None:
        return True
    return not (repo / rel).is_file()


def _composer_status(db_path: Path, composer_id: str) -> str:
    conn = _open_ro(db_path)
    try:
        row = conn.execute(
            "SELECT value FROM cursorDiskKV WHERE key = ?",
            (f"composerData:{composer_id}",),
        ).fetchone()
    except sqlite3.Error:
        return ""
    finally:
        conn.close()
    if row is None or row[0] is None:
        return ""
    raw = row[0]
    if isinstance(raw, bytes):
        try:
            raw = _decode_saved_text(raw)
        except UnicodeError:
            return ""
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return ""
    if not isinstance(data, dict):
        return ""
    status = data.get("status")
    return status.strip() if isinstance(status, str) else ""


def _stamp(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def _select_header(rows: list[tuple[str, object, bool]]) -> tuple[str, str]:
    """Return (composer_id, outcome-or-empty). Empty outcome means a single winner."""
    if not rows:
        return "", "not_found"
    latest = max(_stamp(item[1]) for item in rows)
    winners = [item for item in rows if _stamp(item[1]) == latest]
    if len(winners) != 1:
        return "", "failed"
    composer_id, _updated, draft = winners[0]
    if draft:
        return composer_id, "refused"
    return composer_id, ""


class CursorChatTarget:
    """Cursor adapter. Tests pass a database, storage root, and request hook."""

    def __init__(
        self,
        *,
        db_path: Path | None = None,
        storage_root: Path | None = None,
        on_request=None,
        timeout: float = _WAIT_SECONDS,
    ) -> None:
        user = _cursor_user_dir()
        if db_path is None and user is not None:
            db_path = user / "globalStorage" / "state.vscdb"
        if storage_root is None and user is not None:
            storage_root = user / "workspaceStorage"
        self.db_path = db_path
        self.storage_root = storage_root
        self.on_request = on_request
        self.timeout = timeout
        # Plain words for the last outcome that was not "sent"; the button shows them.
        self.reason = ""

    def _stop(self, outcome: str, reason: str) -> str:
        self.reason = reason
        return outcome

    def deliver(self, name: str, repo: Path, phrase: str) -> str:
        self.reason = ""
        try:
            return self._deliver(name, repo, phrase)
        except (OSError, sqlite3.Error, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            return self._stop("failed", f"Could not read Cursor's chat list ({type(exc).__name__}).")

    def _deliver(self, name: str, repo: Path, phrase: str) -> str:
        if phrase not in PHRASE_COMMANDS:
            return "failed"
        if self.db_path is None or self.storage_root is None or not self.db_path.is_file():
            return self._stop("failed", "Cursor's chat list was not found on this computer.")
        workspace_ids = workspace_ids_for_repo(repo, self.storage_root)
        if not workspace_ids:
            return self._stop("not_found", "This project has not been opened in Cursor.")
        conn = _open_ro(self.db_path)
        try:
            placeholders = ", ".join("?" for _ in workspace_ids)
            queried = conn.execute(
                f"""
                SELECT composerId, lastUpdatedAt, isArchived, isSubagent, value
                FROM composerHeaders
                WHERE workspaceId IN ({placeholders})
                """,
                tuple(workspace_ids),
            ).fetchall()
        finally:
            conn.close()
        matches: list[tuple[str, object, bool]] = []
        for composer_id, stamp, archived, subagent, value in queried:
            if _truthy(archived) or _truthy(subagent):
                continue
            title, draft = _header_name(value)
            if not _titles_match(name, title):
                continue
            matches.append((str(composer_id), stamp, draft))
        composer_id, early = _select_header(matches)
        if early == "not_found":
            if not name.strip():
                return self._stop(early, "Type the chat's title in the Tab box first.")
            return self._stop(early, f"No open chat in this project is titled \"{name.strip()}\".")
        if early == "refused":
            return self._stop(early, "That chat is an unsent draft. Send one message in it first.")
        if early:
            return self._stop(early, "Two chats share that title. Rename one.")
        if _command_missing(repo, phrase):
            return self._stop("refused", "This loop is not enabled here. Pick Enable and press Run.")
        if _loop_in_progress(repo, phrase):
            return self._stop("already_generating", _busy_reason(repo, phrase))
        if _composer_status(self.db_path, composer_id) == "generating":
            return self._stop("already_generating", "That chat is still replying. Try again when it finishes.")
        nonce = uuid.uuid4().hex
        request = {"nonce": nonce, "composerId": composer_id, "phrase": phrase}
        request_path = repo / REQUEST_REL
        result_path = repo / RESULT_REL
        request_path.parent.mkdir(parents=True, exist_ok=True)
        if result_path.is_file():
            result_path.unlink()
        request_path.write_text(json.dumps(request), encoding="utf-8")
        if self.on_request is not None:
            self.on_request(request_path)
        outcome = self._wait_result(result_path, nonce)
        if outcome != "sent":
            return self._stop("failed", "Nothing in Cursor picked up the request.")
        if _composer_status(self.db_path, composer_id) != "generating":
            return self._stop("failed", "The phrase was handed over, but the chat did not start.")
        return "sent"

    def _wait_result(self, result_path: Path, nonce: str) -> str:
        deadline = time.monotonic() + self.timeout
        while True:
            if result_path.is_file():
                try:
                    payload = json.loads(result_path.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError):
                    payload = None
                if isinstance(payload, dict) and payload.get("nonce") == nonce:
                    outcome = payload.get("outcome")
                    if outcome in {"sent", "failed"}:
                        return str(outcome)
                    return "failed"
            if time.monotonic() >= deadline:
                return "failed"
            time.sleep(min(_POLL_SECONDS, max(0.0, deadline - time.monotonic())))
