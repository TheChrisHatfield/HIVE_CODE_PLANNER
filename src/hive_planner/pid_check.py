"""One process-liveness check for every module (replaces four copies).

Windows must not use os.kill(pid, 0): on win32 it terminates the process (the signal value becomes
the exit code), and CPython can raise SystemError from it. The Windows branch asks the kernel instead
and checks the exit code, because OpenProcess can still succeed for a process that has already exited.
"""

from __future__ import annotations

import os

_STILL_ACTIVE = 259
_ACCESS_DENIED = 5
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def pid_alive(pid: int) -> bool:
    """True when *pid* names a process that is still running."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        try:
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            handle = kernel.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if handle:
                try:
                    code = ctypes.c_ulong()
                    if kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
                        return int(code.value) == _STILL_ACTIVE
                    return True
                finally:
                    kernel.CloseHandle(handle)
            return ctypes.get_last_error() == _ACCESS_DENIED
        except Exception:  # noqa: BLE001 - a failed probe means "not provably alive"
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    except Exception:  # noqa: BLE001 - CPython can raise SystemError from os.kill; never abort the caller
        return False
    return True
