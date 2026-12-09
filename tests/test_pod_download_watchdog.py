import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import pod_download_watchdog as w  # noqa: E402


def _make_tree(root: Path) -> list[dict]:
    (root / "m").mkdir(parents=True)
    data = b"weights-bytes" * 100
    (root / "m" / "model.bin").write_bytes(data)
    return [
        {
            "path": "m/model.bin",
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    ]


def _write_manifest(path: Path, files: list[dict]) -> Path:
    path.write_text(json.dumps({"files": files}), encoding="utf-8")
    return path


def test_mark_writes_marker_only_when_all_files_match(tmp_path):
    files = _make_tree(tmp_path)
    manifest = _write_manifest(tmp_path / "manifest.json", files)

    assert w.main(["mark", "--root", str(tmp_path), "--manifest", str(manifest), "--pod-id", "p1"]) == 0

    marker = json.loads((tmp_path / w.MARKER_NAME).read_text(encoding="utf-8"))
    assert marker["status"] == "complete"
    assert marker["pod_id"] == "p1"
    assert marker["file_count"] == 1


def test_mark_refuses_on_corrupt_file_and_writes_no_marker(tmp_path):
    files = _make_tree(tmp_path)
    (tmp_path / "m" / "model.bin").write_bytes(b"truncated")
    manifest = _write_manifest(tmp_path / "manifest.json", files)

    assert w.main(["mark", "--root", str(tmp_path), "--manifest", str(manifest)]) == w.EXIT_ERROR
    assert not (tmp_path / w.MARKER_NAME).exists()


def test_mark_refuses_when_file_missing(tmp_path):
    files = _make_tree(tmp_path)
    (tmp_path / "m" / "model.bin").unlink()
    manifest = _write_manifest(tmp_path / "manifest.json", files)

    problems = w.verify_manifest(tmp_path, files)
    assert problems == ["missing: m/model.bin"]
    assert w.main(["mark", "--root", str(tmp_path), "--manifest", str(manifest)]) == w.EXIT_ERROR


def test_verify_rejects_path_escape(tmp_path):
    files = [{"path": "../outside.bin", "size": 1, "sha256": "00"}]
    assert w.verify_manifest(tmp_path, files) == ["path escapes root: ../outside.bin"]


def test_manifest_requires_files(tmp_path):
    bad = _write_manifest(tmp_path / "bad.json", [])
    with pytest.raises(ValueError):
        w.load_manifest(bad)


def test_parse_marker_states():
    assert w.parse_marker("", None)[0] == w.EXIT_PENDING
    assert w.parse_marker("not json", None)[0] == w.EXIT_ERROR
    assert w.parse_marker(json.dumps({"status": "running"}), None)[0] == w.EXIT_ERROR
    ok = json.dumps({"status": "complete", "file_count": 2, "manifest_sha256": "abc"})
    assert w.parse_marker(ok, None)[0] == w.EXIT_DONE
    assert w.parse_marker(ok, "zzz")[0] == w.EXIT_ERROR  # wrong manifest pinned


def test_check_once_treats_missing_marker_as_pending():
    def run(_cmd):
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    assert w.check_once(run, "/runpod-volume/x", None)[0] == w.EXIT_PENDING


def test_check_once_reports_ssh_failure_as_error():
    def run(_cmd):
        return subprocess.CompletedProcess(args=[], returncode=255, stdout="", stderr="denied")

    code, message = w.check_once(run, "/runpod-volume/x", None)
    assert code == w.EXIT_ERROR
    assert "denied" in message


def test_check_poll_waits_until_marker_appears():
    replies = iter(["", "", json.dumps({"status": "complete", "file_count": 1})])
    sleeps = []

    def run(_cmd):
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=next(replies), stderr="")

    code, _ = w.check_poll(run, "/m", None, timeout_s=600, interval_s=5, sleep=sleeps.append)
    assert code == w.EXIT_DONE
    assert sleeps == [5, 5]


def test_check_poll_times_out_as_pending():
    def run(_cmd):
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    code, message = w.check_poll(run, "/m", None, timeout_s=0, interval_s=1, sleep=lambda _s: None)
    assert code == w.EXIT_PENDING
    assert "timed out" in message


def test_watchdog_has_no_pod_api_calls():
    # Guard: the script must not call any Runpod API or pod-action endpoint.
    source = (ROOT / "scripts" / "pod_download_watchdog.py").read_text(encoding="utf-8")
    for forbidden in ("api.runpod", "pod-action", "rest.runpod", "DELETE", "requests.", "urllib"):
        assert forbidden not in source


def test_write_manifest_and_verify_local_roundtrip(tmp_path):
    data = b"q8-bytes" * 50
    (tmp_path / "model.q8.safetensors").write_bytes(data)
    (tmp_path / "config.json").write_text('{"quantize": true}', encoding="utf-8")
    assert w.main(["write-manifest", "--root", str(tmp_path)]) == 0
    manifest = tmp_path / w.MANIFEST_NAME
    assert manifest.is_file()
    assert w.main(["verify-local", "--root", str(tmp_path), "--manifest", str(manifest)]) == w.EXIT_DONE


def test_personaplex_q8_manifest_mark(tmp_path):
    (tmp_path / "model.q8.safetensors").write_bytes(b"a" * 1_000_001)
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    files = w.build_manifest_from_root(tmp_path, w.PERSONAPLEX_Q8_ARTIFACTS)
    manifest = tmp_path / w.MANIFEST_NAME
    w.write_manifest(manifest, files)
    assert w.main(["mark", "--root", str(tmp_path), "--manifest", str(manifest), "--pod-id", "p-q8"]) == 0
