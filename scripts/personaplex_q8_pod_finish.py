"""Pod-side completion for PersonaPlex q8 export (PP-T10b).

Run on the RunPod **after** `personaplex_q8_local.py` succeeds:
  1. Writes ``manifest.json`` (size + sha256) for q8 artifacts under ``--root``.
  2. Verifies every manifest entry on disk.
  3. Writes ``.download_complete.json`` only when verification passes.

Example (export wrote to /workspace/q8-out):
  py -3.11 scripts/personaplex_q8_pod_finish.py --root /workspace/q8-out --pod-id <id>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import pod_download_watchdog as w  # noqa: E402

MIN_Q8_BYTES = 1_000_000_000


def _require_q8_size(root: Path) -> None:
    q8 = root / "model.q8.safetensors"
    if not q8.is_file():
        raise SystemExit(f"missing {q8}")
    size = q8.stat().st_size
    if size < MIN_Q8_BYTES:
        raise SystemExit(f"model.q8.safetensors too small ({size} bytes); export likely failed.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="export --out directory on the pod")
    parser.add_argument("--pod-id", default=None, help="optional pod id stored in the marker")
    args = parser.parse_args()
    root = args.root.resolve()
    _require_q8_size(root)
    files = w.build_manifest_from_root(root, w.PERSONAPLEX_Q8_ARTIFACTS)
    manifest = root / w.MANIFEST_NAME
    w.write_manifest(manifest, files)
    return w.mark(root, manifest, args.pod_id)


if __name__ == "__main__":
    sys.exit(main())