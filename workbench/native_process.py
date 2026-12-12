"""Observe only the registered Windows process identity (ADR-0011, ADR-0031)."""

import ctypes
from ctypes import wintypes

from ._private_state import _function


def process_identity(pid):
    """Return creation time and liveness for the one queried PID, or signal an unknown state."""
    open_process = _function("kernel32", "OpenProcess", wintypes.HANDLE,
                             wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    close = _function("kernel32", "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    wait = _function("kernel32", "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
    filetime = ctypes.POINTER(wintypes.FILETIME)
    get_times = _function("kernel32", "GetProcessTimes", wintypes.BOOL, wintypes.HANDLE, *([filetime] * 4))
    handle = open_process(0x101000, False, pid)
    if not handle:
        if ctypes.get_last_error() == 87:
            return None, False
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        if not get_times(handle, *(ctypes.byref(value) for value in times)):
            raise ctypes.WinError(ctypes.get_last_error())
        observation = wait(handle, 0)
        if observation not in (0, 258):
            raise ctypes.WinError(ctypes.get_last_error())
        created = times[0]
        return created.dwHighDateTime << 32 | created.dwLowDateTime, observation == 258
    finally:
        close(handle)


def process_state(pid, created):
    try:
        actual, active = process_identity(pid)
    except OSError:
        return "unknown"
    return "active" if actual == created and active else "ended"
