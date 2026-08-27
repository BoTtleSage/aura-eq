"""Single-instance lock and cross-process "show the window" signal.

Both are built on Windows kernel objects rather than a local socket. A
named pipe left behind by a killed process still accepts connections and
then says nothing, which made the app either refuse to start or ignore
the request. A mutex and an event are both released by the OS when their
owner dies, so neither can go stale.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QThread, Signal

MUTEX_NAME = r"Local\AuraEQ.SingleInstance.Mutex"
EVENT_NAME = r"Local\AuraEQ.ShowWindow.Event"

ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0x0

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CreateEventW.argtypes = [
    wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR
]
_kernel32.CreateEventW.restype = wintypes.HANDLE
_kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.OpenEventW.restype = wintypes.HANDLE
_kernel32.SetEvent.argtypes = [wintypes.HANDLE]
_kernel32.SetEvent.restype = wintypes.BOOL
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL

# Held for the lifetime of the process; releasing it frees the lock.
_mutex_handle: int | None = None


def claim() -> bool:
    """True when this process is the first instance."""
    global _mutex_handle
    try:
        handle = _kernel32.CreateMutexW(None, False, MUTEX_NAME)
        last_error = ctypes.get_last_error()
        if not handle:
            return True                     # cannot tell; let the app start
        _mutex_handle = handle
        return last_error != ERROR_ALREADY_EXISTS
    except Exception:
        return True


def signal_show() -> bool:
    """Ask the instance that holds the lock to surface its window."""
    try:
        handle = _kernel32.OpenEventW(EVENT_MODIFY_STATE, False, EVENT_NAME)
        if not handle:
            return False
        try:
            return bool(_kernel32.SetEvent(handle))
        finally:
            _kernel32.CloseHandle(handle)
    except Exception:
        return False


class ShowRequestWatcher(QThread):
    """Waits on the named event and reports show requests to the GUI thread."""

    requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._stopping = False
        # Auto-reset, initially unsignalled.
        self._handle = _kernel32.CreateEventW(None, False, False, EVENT_NAME)

    @property
    def ok(self) -> bool:
        return bool(self._handle)

    def run(self) -> None:
        if not self._handle:
            return
        while not self._stopping:
            # A timeout rather than an infinite wait, so stop() is prompt.
            if _kernel32.WaitForSingleObject(self._handle, 400) == WAIT_OBJECT_0:
                if self._stopping:
                    break
                self.requested.emit()

    def stop(self) -> None:
        self._stopping = True
        if self._handle:
            _kernel32.SetEvent(self._handle)      # wake the wait immediately
        self.wait(2000)
        if self._handle:
            _kernel32.CloseHandle(self._handle)
            self._handle = None
