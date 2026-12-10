"""Tie a child process, and everything it starts, to this process's life (Windows job object).

A model server holds gigabytes of GPU memory. Cleanup code does not run when the app crashes or is ended from
Task Manager, and `terminate()` on Windows reaches only the one process, so servers and their workers were left
running with the GPU. A job object with kill-on-close fixes both: Windows ends every process in the job when
the last handle to it closes, which happens however this process ends.

On other systems, or when Windows refuses, `contain` returns None and the caller's normal stop still applies.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Any

_KILL_ON_JOB_CLOSE = 0x2000
_EXTENDED_LIMIT_CLASS = 9


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("Basic", _BasicLimits), ("IoCounters", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _kernel32() -> Any:
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    return k32


class ChildJob:
    """The job holding one child and its descendants."""

    def __init__(self, k32: Any, handle: int) -> None:
        self._k32 = k32
        self._handle: int | None = handle

    def end(self) -> None:
        """Kill every process still in the job. Safe to call twice."""
        handle, self._handle = self._handle, None
        if handle is not None:
            self._k32.TerminateJobObject(handle, 1)
            self._k32.CloseHandle(handle)


def contain(proc: Any) -> ChildJob | None:
    """Put a just-started `subprocess.Popen` child in its own kill-on-close job."""
    child = getattr(proc, "_handle", None)
    if sys.platform != "win32" or not isinstance(child, int):
        return None
    try:
        k32 = _kernel32()
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return None
        limits = _ExtendedLimits()
        limits.Basic.LimitFlags = _KILL_ON_JOB_CLOSE
        if (k32.SetInformationJobObject(job, _EXTENDED_LIMIT_CLASS, ctypes.byref(limits), ctypes.sizeof(limits))
                and k32.AssignProcessToJobObject(job, int(child))):
            return ChildJob(k32, job)
        k32.CloseHandle(job)
    except (OSError, AttributeError, ValueError, ctypes.ArgumentError):
        pass
    return None
