"""Match the saved microphone name to the devices present now (Voice_Bot R53b).

Windows puts a number in the name of a USB audio device, `Microphone (9- C-Media USB Head`,
and changes it when the device moves to another port. The saved name then matches nothing
and the microphone does not open. No audio library is imported here.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

_USB_NUMBER = re.compile(r"\(\s*\d+\s*-\s*")


def device_key(name: str) -> str:
    """The name without the USB number, in lower case, with single spaces."""
    return " ".join(_USB_NUMBER.sub("(", str(name)).lower().split())


def input_device_names(sounddevice: Any) -> list[str]:
    """Names of the devices that can record, in PortAudio order. [] when they cannot be listed."""
    query = getattr(sounddevice, "query_devices", None)
    if not callable(query):
        return []
    try:
        devices = list(query())
    except Exception:  # noqa: BLE001 - PortAudioError and its kin; the caller opens the saved name as before
        return []
    names: list[str] = []
    for dev in devices:
        try:
            if int(dev["max_input_channels"]) <= 0:
                continue
            name = str(dev["name"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        if name and name not in names:
            names.append(name)
    return names


def resolve_input_device(saved: str | None, names: Sequence[str]) -> tuple[str | None, str | None]:
    """`(device to open, notice)` for the saved name. None opens the system default.

    A name that is present, or part of a present name, is opened as it is. A name that differs
    only by the USB number opens that device, with no notice: it is the same microphone. A name
    with no match opens the system default, and the notice says so. An empty `names` (the
    devices could not be listed) leaves the saved name alone.
    """
    wanted = str(saved or "").strip()
    if not wanted:
        return None, None
    if not names:
        return wanted, None
    lowered = wanted.lower()
    if any(lowered in str(name).lower() for name in names):
        return wanted, None
    key = device_key(wanted)
    same = [str(name) for name in names if device_key(name) == key]
    if not same:
        same = [str(name) for name in names if key and key in device_key(name)]
    if same:
        return same[0], None
    return None, f"The saved microphone '{wanted}' was not found. The system default microphone is used."
