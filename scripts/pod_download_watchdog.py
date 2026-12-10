"""Download watchdog for Runpod bot pods.

Commands:

* ``mark``  — run ON the pod. Verifies every file in a manifest (size + sha256)
  under ``--root`` and writes ``<root>/.download_complete.json`` only when all
  files match. Writes nothing on failure.
* ``write-manifest`` — build ``manifest.json`` from files under ``--root``.
* ``check`` — run on the operator machine. Reads that marker over SSH and
  reports ``done`` (exit 0), ``pending`` (exit 2), or ``error`` (exit 3).
  It never terminates anything.
* ``fetch`` — scp ``manifest.json`` and listed files from pod to ``--local-dir``.
* ``verify-local`` — verify a local download against ``manifest.json``.

PersonaPlex q8 orchestration: ``personaplex_q8_pod_finish.py`` + ``personaplex_q8_watchdog.ps1``.
Termination after verify is only in the PowerShell watchdog (``runpodctl remove pod``).

Manifest format (JSON)::

    {"files": [{"path": "moshika-rag/model.safetensors", "size": 123, "sha256": "..."}]}
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

MARKER_NAME = ".download_complete.json"
MANIFEST_NAME = "manifest.json"
PERSONAPLEX_Q8_ARTIFACTS = ("model.q8.safetensors", "config.json")
EXIT_DONE = 0
EXIT_PENDING = 2
EXIT_ERROR = 3


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def load_manifest(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    files = data.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError("manifest must contain a non-empty 'files' list")
    for entry in files:
        for key in ("path", "size", "sha256"):
            if key not in entry:
                raise ValueError(f"manifest entry missing '{key}': {entry}")
    return files


def verify_manifest(root: Path, files: list[dict]) -> list[str]:
    """Return a list of problems. Empty list means every file matches."""
    problems: list[str] = []
    for entry in files:
        rel = entry["path"]
        target = (root / rel).resolve()
        if root.resolve() not in target.parents:
            problems.append(f"path escapes root: {rel}")
            continue
        if not target.is_file():
            problems.append(f"missing: {rel}")
            continue
        size = target.stat().st_size
        if size != int(entry["size"]):
            problems.append(f"size mismatch: {rel} (got {size}, want {entry['size']})")
            continue
        if sha256_file(target) != entry["sha256"].lower():
            problems.append(f"sha256 mismatch: {rel}")
    return problems


def manifest_digest(files: list[dict]) -> str:
    canonical = json.dumps(files, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_manifest_from_root(root: Path, rel_paths: list[str] | tuple[str, ...]) -> list[dict]:
    """Build manifest entries with size + sha256 for each relative path under root."""
    files: list[dict] = []
    for rel in rel_paths:
        path = (root / rel).resolve()
        if root.resolve() not in path.parents:
            raise ValueError(f"path escapes root: {rel}")
        if not path.is_file():
            raise FileNotFoundError(rel)
        files.append(
            {
                "path": rel.replace("\\", "/"),
                "size": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    return files


def write_manifest(path: Path, files: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"files": files}, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_marker_atomic(root: Path, payload: dict) -> Path:
    marker = root / MARKER_NAME
    fd, tmp = tempfile.mkstemp(dir=str(root), prefix=".marker-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, marker)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return marker


def mark(root: Path, manifest_path: Path, pod_id: str | None) -> int:
    files = load_manifest(manifest_path)
    problems = verify_manifest(root, files)
    if problems:
        for line in problems:
            print(f"FAIL {line}", file=sys.stderr)
        print(f"not marked: {len(problems)} problem(s)", file=sys.stderr)
        return EXIT_ERROR
    payload = {
        "status": "complete",
        "pod_id": pod_id,
        "file_count": len(files),
        "manifest_sha256": manifest_digest(files),
        "completed_at_unix": int(time.time()),
    }
    marker = write_marker_atomic(root, payload)
    print(f"marked complete: {marker} ({len(files)} files verified)")
    return 0


def parse_marker(text: str, expected_manifest_sha: str | None) -> tuple[int, str]:
    """Interpret marker JSON text. Returns (exit_code, message)."""
    text = text.strip()
    if not text:
        return EXIT_PENDING, "marker not present yet"
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return EXIT_ERROR, f"marker is not valid JSON: {exc}"
    if payload.get("status") != "complete":
        return EXIT_ERROR, f"marker status is {payload.get('status')!r}"
    if expected_manifest_sha and payload.get("manifest_sha256") != expected_manifest_sha:
        return EXIT_ERROR, "marker manifest does not match expected manifest"
    return EXIT_DONE, f"complete: {payload.get('file_count')} files verified"


SshRunner = Callable[[str], subprocess.CompletedProcess]


def make_ssh_runner(ssh_target: str, ssh_command: str = "ssh") -> SshRunner:
    def run(remote_cmd: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [ssh_command, "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", ssh_target, remote_cmd],
            capture_output=True,
            text=True,
            timeout=60,
        )

    return run


def check_once(run: SshRunner, marker_path: str, expected_manifest_sha: str | None) -> tuple[int, str]:
    # `cat` on a missing file fails, which we treat as "pending" rather than error.
    result = run(f"test -f {marker_path} && cat {marker_path} || true")
    if result.returncode != 0:
        return EXIT_ERROR, f"ssh failed: {result.stderr.strip() or result.returncode}"
    return parse_marker(result.stdout, expected_manifest_sha)


def scp_remote_file(
    ssh_target: str,
    remote_path: str,
    local_path: Path,
    *,
    scp_command: str = "scp",
    connect_timeout_s: int = 15,
) -> None:
    local_path.parent.mkdir(parents=True, exist_ok=True)
    remote = f"{ssh_target}:{remote_path}"
    result = subprocess.run(
        [
            scp_command,
            "-o",
            "BatchMode=yes",
            "-o",
            f"ConnectTimeout={connect_timeout_s}",
            remote,
            str(local_path),
        ],
        capture_output=True,
        text=True,
        timeout=3600,
    )
    if result.returncode != 0:
        msg = (result.stderr or result.stdout or str(result.returncode)).strip()
        raise RuntimeError(f"scp failed for {remote_path}: {msg}")


def fetch_manifest_and_files(
    ssh_target: str,
    remote_root: str,
    manifest_rel: str,
    local_dir: Path,
    *,
    scp_command: str = "scp",
) -> Path:
    """Download manifest.json then every file listed in it."""
    remote_root = remote_root.rstrip("/")
    local_manifest = local_dir / MANIFEST_NAME
    scp_remote_file(
        ssh_target,
        f"{remote_root}/{manifest_rel}",
        local_manifest,
        scp_command=scp_command,
    )
    files = load_manifest(local_manifest)
    for entry in files:
        rel = entry["path"]
        local_path = local_dir / rel
        scp_remote_file(
            ssh_target,
            f"{remote_root}/{rel}",
            local_path,
            scp_command=scp_command,
        )
    return local_manifest


def verify_local_root(root: Path, manifest_path: Path) -> int:
    files = load_manifest(manifest_path)
    problems = verify_manifest(root, files)
    if problems:
        for line in problems:
            print(f"FAIL {line}", file=sys.stderr)
        return EXIT_ERROR
    print(f"verified {len(files)} file(s) under {root}")
    return EXIT_DONE


def check_poll(
    run: SshRunner,
    marker_path: str,
    expected_manifest_sha: str | None,
    timeout_s: int,
    interval_s: int,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[int, str]:
    deadline = time.monotonic() + timeout_s
    while True:
        code, message = check_once(run, marker_path, expected_manifest_sha)
        if code != EXIT_PENDING:
            return code, message
        if time.monotonic() >= deadline:
            return EXIT_PENDING, f"timed out after {timeout_s}s: {message}"
        sleep(interval_s)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("mark", help="verify manifest on the pod and write the completion marker")
    m.add_argument("--root", required=True, type=Path)
    m.add_argument("--manifest", required=True, type=Path)
    m.add_argument("--pod-id", default=None)

    c = sub.add_parser("check", help="poll the marker on a pod over SSH (never terminates)")
    c.add_argument("--ssh-target", required=True, help="e.g. <podid>-<hash>@ssh.runpod.io")
    c.add_argument("--marker", default="/runpod-volume/" + MARKER_NAME)
    c.add_argument("--manifest", type=Path, default=None, help="expected manifest, to pin the sha")
    c.add_argument("--timeout", type=int, default=0, help="seconds to poll; 0 = single check")
    c.add_argument("--interval", type=int, default=60)
    c.add_argument("--ssh-command", default="ssh")

    w = sub.add_parser(
        "write-manifest",
        help="write manifest.json with size/sha256 for paths under --root (run on pod after export)",
    )
    w.add_argument("--root", required=True, type=Path)
    w.add_argument(
        "--paths",
        nargs="+",
        default=list(PERSONAPLEX_Q8_ARTIFACTS),
        help="relative paths to include (default: PersonaPlex q8 artifacts)",
    )

    f = sub.add_parser("fetch", help="scp manifest + listed files from pod to --local-dir")
    f.add_argument("--ssh-target", required=True)
    f.add_argument("--remote-root", required=True, help="directory on pod containing manifest + artifacts")
    f.add_argument("--local-dir", required=True, type=Path)
    f.add_argument("--manifest", default=MANIFEST_NAME, help="manifest path relative to remote-root")
    f.add_argument("--scp-command", default="scp")

    v = sub.add_parser("verify-local", help="verify downloaded files against a local manifest")
    v.add_argument("--root", required=True, type=Path, help="local directory containing downloaded files")
    v.add_argument("--manifest", required=True, type=Path)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "mark":
        return mark(args.root, args.manifest, args.pod_id)

    if args.cmd == "write-manifest":
        files = build_manifest_from_root(args.root, args.paths)
        manifest_path = args.root / MANIFEST_NAME
        write_manifest(manifest_path, files)
        print(f"wrote {manifest_path} ({len(files)} files)")
        return 0

    if args.cmd == "fetch":
        try:
            local_manifest = fetch_manifest_and_files(
                args.ssh_target,
                args.remote_root,
                args.manifest,
                args.local_dir,
                scp_command=args.scp_command,
            )
        except (RuntimeError, ValueError, FileNotFoundError) as exc:
            print(f"FAIL {exc}", file=sys.stderr)
            return EXIT_ERROR
        print(f"fetched to {args.local_dir} (manifest {local_manifest})")
        return 0

    if args.cmd == "verify-local":
        return verify_local_root(args.root, args.manifest)

    expected = None
    if args.manifest:
        expected = manifest_digest(load_manifest(args.manifest))
    run = make_ssh_runner(args.ssh_target, args.ssh_command)
    if args.timeout > 0:
        code, message = check_poll(run, args.marker, expected, args.timeout, args.interval)
    else:
        code, message = check_once(run, args.marker, expected)
    print(message)
    if code == EXIT_DONE:
        print("READY: download confirmed. Terminate the pod as a separate, explicit step.")
    return code


if __name__ == "__main__":
    sys.exit(main())
