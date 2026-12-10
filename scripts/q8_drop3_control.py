"""R51 second pass: stronger positive control (drop every 3rd 1920-sample frame).

Reuses q8_transport_test.main() with three overrides, so the probe, blinding, timeout,
and ASR judge are the same as the pre-registered run:
  - DROP_EVERY = 3   (was 10; removes about a third of the audio instead of about 10%)
  - MODES = ["drop"] (only the control; orig and opus are already in the first pass)
  - OUT = q8-transport-drop3/ (separate folder; the first-pass results are not touched)

This is a second pass and is labeled as such in the spec. It is not the pre-registered verdict.
Usage: py -3.11 scripts/q8_drop3_control.py --device cuda:0
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import q8_transport_test as t  # noqa: E402

t.DROP_EVERY = 3
t.MODES = ["drop"]
t.OUT = t.ROOT / ".hive" / "voice-bot" / "q8-transport-drop3"

if __name__ == "__main__":
    t.main()
