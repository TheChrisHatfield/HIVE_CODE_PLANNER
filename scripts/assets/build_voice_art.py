"""Export the HIVE Voice bot panel art as high-resolution PNG files.

Usage (from the repo root):
    py -3.11 scripts/assets/build_voice_art.py [--out DIR] [--scale 4]

Writes mic_idle, mic_listening, hangup, side, orb_idle, and orb_listening PNGs.
The art is drawn at --scale times the on-screen size (default 4x). The panel
draws the same code at 1x with antialiasing, so these files show the source art
at full quality.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from hive_planner.launcher import voice_art  # noqa: E402
from hive_planner.launcher.voice_panel import ORB_SIZE  # noqa: E402


def export(out_dir: Path, scale: int) -> list[Path]:
    if not voice_art.AVAILABLE:
        raise SystemExit("Pillow is required: py -3.11 -m pip install pillow")
    out_dir.mkdir(parents=True, exist_ok=True)
    items = {
        "mic_idle.png": voice_art.mic_image(False, out_scale=scale),
        "mic_listening.png": voice_art.mic_image(True, out_scale=scale),
        "hangup.png": voice_art.hangup_image(out_scale=scale),
        "side.png": voice_art.side_image(out_scale=scale),
        "orb_idle.png": voice_art.orb_image(False, 0.0, ORB_SIZE, out_scale=scale),
        "orb_listening.png": voice_art.orb_image(True, 0.0, ORB_SIZE, out_scale=scale),
    }
    written = []
    for name, img in items.items():
        path = out_dir / name
        img.save(path, format="PNG")
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "scripts" / "assets" / "voice")
    parser.add_argument("--scale", type=int, default=4)
    args = parser.parse_args(argv)
    for path in export(args.out, args.scale):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
