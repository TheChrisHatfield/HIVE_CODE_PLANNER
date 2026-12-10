"""T017 (path part, R23): workspace path validation through the real submit path.

Every refusal is asserted through `VoiceTaskRunner.submit` (the tool dispatch path) and, for the
main escape cases, through the bridge's `POST /v1/submit`. The provider factory raises if it is
ever called, so a refused path is proven to stop before any agent process starts.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from hive_planner.config import RepoPaths
from hive_planner.voice_bot import (
    ContextSnapshot,
    VoiceBotConfig,
    VoiceBotError,
    _read_workspace_text,
    apply_snapshot_exclusions,
    create_context_snapshot,
    validate_context_snapshot,
)
from hive_planner.voice_bridge import VoiceBridge
from hive_planner.voice_task import DelegationError, VoiceTaskRunner


def _no_provider(handler: Any) -> Any:
    raise AssertionError("a refused request must not start a provider session")


@pytest.fixture
def repo(tmp_path: Path) -> RepoPaths:
    (tmp_path / "AGENTS.md").write_text(
        "## Active feature\n\n- **Voice_Bot** — listed lane.\n", encoding="utf-8"
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    return RepoPaths(root=tmp_path)


@pytest.fixture
def outside_file(repo: RepoPaths) -> Path:
    """A real file next to the workspace, so the refusal is about location, not existence."""
    target = repo.root.parent / "outside_secret.txt"
    target.write_text("do not read", encoding="utf-8")
    yield target
    target.unlink(missing_ok=True)


@pytest.fixture
def runner(repo: RepoPaths):
    r = VoiceTaskRunner(repo, "Voice_Bot", client_factory=_no_provider, request_timeout=5)
    yield r
    r.close()


def _refused_code(runner: VoiceTaskRunner, file_path: str) -> str:
    with pytest.raises(DelegationError) as exc:
        runner.submit("explain add", client_request_id=f"sec-{abs(hash(file_path))}", file_path=file_path)
    return exc.value.code


def test_relative_parent_escape_is_refused_before_any_task_exists(runner):
    assert _refused_code(runner, "../outside_secret.txt") == "path_outside_workspace"
    assert runner.state.coding_tasks == {}
    assert runner.state.queue == []


def test_absolute_path_outside_the_workspace_is_refused_even_when_the_file_exists(runner, outside_file):
    assert _refused_code(runner, str(outside_file)) == "path_outside_workspace"
    assert runner.state.coding_tasks == {}


def test_nested_escape_that_resolves_outside_is_refused(runner):
    assert _refused_code(runner, "src/../../outside_secret.txt") == "path_outside_workspace"


@pytest.mark.skipif(os.name != "nt", reason="backslash separators are only path separators on Windows")
def test_backslash_parent_escape_is_refused_on_windows(runner):
    assert _refused_code(runner, "..\\outside_secret.txt") == "path_outside_workspace"


def test_hive_internal_file_is_refused_before_any_task_exists(repo, runner):
    hive = repo.root / ".hive" / "voice-bot"
    hive.mkdir(parents=True, exist_ok=True)
    (hive / "bridge-token").write_text("secret-token", encoding="utf-8")
    assert _refused_code(runner, ".hive/voice-bot/bridge-token") == "path_protected"
    assert runner.state.coding_tasks == {}
    assert runner.state.queue == []


def test_nested_path_that_resolves_into_hive_is_refused(repo, runner):
    hive = repo.root / ".hive" / "voice-bot"
    hive.mkdir(parents=True, exist_ok=True)
    (hive / "bridge-token").write_text("secret-token", encoding="utf-8")
    assert _refused_code(runner, "src/../.hive/voice-bot/bridge-token") == "path_protected"
    assert runner.state.coding_tasks == {}


def test_snapshot_refill_skips_hive_internal_files(repo, runner):
    hive = repo.root / ".hive" / "voice-bot"
    hive.mkdir(parents=True, exist_ok=True)
    (hive / "bridge-token").write_text("secret-token", encoding="utf-8")
    snap = create_context_snapshot(
        repo,
        runner.state,
        ContextSnapshot(
            workspace_root=str(repo.root),
            file_path=".hive/voice-bot/bridge-token",
            selection_text="",
            document_version=0,
            dirty=False,
            instruction="explain",
        ),
    )
    assert snap.file_content == ""


def _refill_snap(repo, runner, rel: str) -> Any:
    return create_context_snapshot(
        repo,
        runner.state,
        ContextSnapshot(
            workspace_root=str(repo.root),
            file_path=rel,
            selection_text="",
            document_version=0,
            dirty=False,
            instruction="explain",
        ),
    )


def test_snapshot_refill_never_reads_whole_file(repo, runner, monkeypatch):
    """D6: a large file is streamed, not loaded with read_bytes() before the cap."""
    big = repo.root / "src" / "big.txt"
    big.parent.mkdir(parents=True, exist_ok=True)
    big.write_text("a" * (300 * 1024), encoding="utf-8")

    def _forbidden(self, *args, **kwargs):
        raise AssertionError("read_bytes() must not load the whole file")

    monkeypatch.setattr(Path, "read_bytes", _forbidden)
    snap = _refill_snap(repo, runner, "src/big.txt")
    assert snap.truncated is True
    assert len(snap.file_content.encode("utf-8")) == 64 * 1024


def test_snapshot_refill_refuses_symlink_to_secret_target(repo, runner):
    """D7: the requested name is innocent, but the resolved target is `.env`. Must be excluded."""
    secret = repo.root / ".env"
    secret.write_text("PLAIN_VALUE=hello\n", encoding="utf-8")
    link = repo.root / "src" / "notes.txt"
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(secret)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation not permitted here: {exc}")
    snap = _refill_snap(repo, runner, "src/notes.txt")
    assert snap.excluded == "secret"
    assert snap.file_content == ""


def test_acp_fs_read_refuses_secret_filename_without_returning_content(repo):
    """D8: ACP fs/read on `.env` inside the workspace must refuse and return no content."""
    (repo.root / ".env").write_text("PLAIN_VALUE=hello\n", encoding="utf-8")
    with pytest.raises(VoiceBotError) as exc:
        _read_workspace_text(repo.root, {"path": ".env"}, 64 * 1024)
    assert str(exc.value) == "fs_read_protected"
    assert "PLAIN_VALUE" not in str(exc.value)


def test_acp_fs_read_refuses_symlink_to_secret_target(repo):
    """D8: a harmless link name that resolves to `.env` must refuse like the secret itself."""
    (repo.root / ".env").write_text("PLAIN_VALUE=hello\n", encoding="utf-8")
    link = repo.root / "src" / "notes.txt"
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(repo.root / ".env")
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation not permitted here: {exc}")
    with pytest.raises(VoiceBotError) as exc:
        _read_workspace_text(repo.root, {"path": "src/notes.txt"}, 64 * 1024)
    assert str(exc.value) == "fs_read_protected"


@pytest.mark.parametrize(
    "file_path",
    [
        "src/app.py\x00.txt",          # D9: NUL truncates on Windows
        "\\\\server\\share\\secret.txt",  # D9: UNC
        "//server/share/secret.txt",   # D9: UNC, forward slashes
        "/etc/passwd",                 # D9: root-anchored
        "C:\\Windows\\win.ini",        # D9: drive letter
        "C:secret.txt",                # D9: drive-relative
    ],
)
def test_validate_snapshot_refuses_nul_unc_and_absolute_paths(repo, file_path):
    snap = ContextSnapshot(
        workspace_root=str(repo.root),
        file_path=file_path,
        selection_text="",
        document_version=0,
        dirty=False,
        instruction="explain",
    )
    with pytest.raises(VoiceBotError, match="must stay inside the workspace"):
        validate_context_snapshot(snap, VoiceBotConfig())


def test_validate_snapshot_still_accepts_workspace_relative_path(repo):
    snap = ContextSnapshot(
        workspace_root=str(repo.root),
        file_path="src/app.py",
        selection_text="",
        document_version=0,
        dirty=False,
        instruction="explain",
    )
    validate_context_snapshot(snap, VoiceBotConfig())  # must not raise


def test_nested_hive_directory_payload_is_excluded(repo):
    """D10: `.hive` below the first segment is still HIVE internal for snapshot payloads."""
    snap = ContextSnapshot(
        workspace_root=str(repo.root),
        file_path="src/.hive/bridge-token",
        selection_text="",
        document_version=0,
        dirty=False,
        instruction="explain",
        file_content="secret-token",
    )
    out = apply_snapshot_exclusions(snap, content="secret-token")
    assert out.excluded == "secret"
    assert out.file_content == ""


def test_snapshot_refill_excludes_binary_even_past_the_cap(repo, runner):
    """D6 keeps the binary exclusion: a NUL byte beyond the cap still excludes the file."""
    big = repo.root / "src" / "late_nul.bin"
    big.parent.mkdir(parents=True, exist_ok=True)
    big.write_bytes(b"a" * (200 * 1024) + b"\x00" + b"b" * 10)
    snap = _refill_snap(repo, runner, "src/late_nul.bin")
    assert snap.file_content == ""
    assert snap.excluded == "binary"
    assert "secret-token" not in json.dumps(snap.to_dict())


def test_missing_file_inside_the_workspace_is_refused_as_not_found(runner):
    assert _refused_code(runner, "src/missing.py") == "file_not_found"
    assert runner.state.coding_tasks == {}


def test_a_file_inside_the_workspace_passes_path_validation(repo, monkeypatch):
    """Positive control: the same code path accepts an in-workspace file (the refusals above are not blanket)."""
    started: list[str] = []

    def fake_launch(self, task_id):
        started.append(task_id)

    monkeypatch.setattr(VoiceTaskRunner, "_launch", fake_launch)
    r = VoiceTaskRunner(repo, "Voice_Bot", client_factory=_no_provider, request_timeout=5)
    try:
        out = r.submit("explain add", client_request_id="sec-ok", file_path="src/app.py")
        assert out["task_id"] in r.state.coding_tasks
        assert r.state.coding_tasks[out["task_id"]].file_path == "src/app.py"
        assert started == [out["task_id"]]
    finally:
        r.close()


def test_bridge_submit_refuses_escape_with_400_and_creates_no_task(repo, outside_file):
    r = VoiceTaskRunner(repo, "Voice_Bot", client_factory=_no_provider, request_timeout=5)
    bridge = VoiceBridge(r)
    bridge.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{bridge.port}/v1/submit",
            data=json.dumps({
                "workspace": str(repo.root), "instruction": "read it", "client_request_id": "sec-b1",
                "file_path": str(outside_file),
            }).encode("utf-8"),
            method="POST",
        )
        req.add_header("Authorization", f"Bearer {bridge.token}")
        req.add_header("Content-Type", "application/json")
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req, timeout=10)
        assert exc.value.code == 400
        assert json.loads(exc.value.read().decode("utf-8"))["error"] == "path_outside_workspace"
        assert r.state.coding_tasks == {}
    finally:
        bridge.close()
        r.close()
