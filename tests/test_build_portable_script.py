from __future__ import annotations

from pathlib import Path


def test_build_portable_clears_cwd_lockers_before_pip() -> None:
    text = Path("scripts/build_portable.ps1").read_text(encoding="utf-8")
    assert "function Stop-PortableDistLockers" in text
    assert "HivePortableCwdFinder" in text
    assert "moshi.server_conditioner" in text
    assert "[switch]$ClearOnly" in text
    assert text.index("Clear-PortableDist") < text.index("Installing build dependencies")
    assert "$pid =" not in text.lower().replace("$procid", "")
