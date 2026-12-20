"""Coordinate independent MCP processes in one Windows desktop session."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
from contextlib import contextmanager

NAME = r"Local\DJIStudio360MCP.Editor"
WAIT_ABANDONED = 0x80
WAIT_TIMEOUT = 0x102
WAIT_FAILED = 0xFFFFFFFF

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.CreateMutexW.argtypes = [w.LPVOID, w.BOOL, w.LPCWSTR]
kernel.CreateMutexW.restype = w.HANDLE
kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
kernel.WaitForSingleObject.restype = w.DWORD
kernel.ReleaseMutex.argtypes = [w.HANDLE]
kernel.ReleaseMutex.restype = w.BOOL
kernel.CloseHandle.argtypes = [w.HANDLE]
kernel.CloseHandle.restype = w.BOOL


@contextmanager
def editor_access():
    """Never queue stale clicks behind another server's change."""
    handle = kernel.CreateMutexW(None, False, NAME)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        result = kernel.WaitForSingleObject(handle, 0)
        if result == WAIT_TIMEOUT:
            raise RuntimeError("Another MCP process is controlling DJI Studio. Inspect the editor again before retrying.")
        if result == WAIT_FAILED:
            raise ctypes.WinError(ctypes.get_last_error())
        if result not in (0, WAIT_ABANDONED):
            raise RuntimeError("Cannot verify exclusive access to DJI Studio")
        try:
            if result == WAIT_ABANDONED:
                raise RuntimeError("Previous Studio operation was interrupted. Inspect the project before retrying.")
            yield
        finally:
            kernel.ReleaseMutex(handle)
    finally:
        kernel.CloseHandle(handle)
