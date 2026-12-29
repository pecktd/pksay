"""Puts text on the Windows clipboard."""

import ctypes
import time
from ctypes import wintypes

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
HWND_MESSAGE = -3
OPEN_TRIES = 20  # another program can hold the clipboard for a moment: try for about 0.5 s
OPEN_WAIT = 0.025

# Own DLL handles, so these signatures don't change ctypes.windll for the other modules.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def _declare(function, restype, *argtypes):
    function.restype = restype
    function.argtypes = argtypes


_declare(
    _user32.CreateWindowExW,
    wintypes.HWND,
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    wintypes.LPVOID,
)
_declare(_user32.DestroyWindow, wintypes.BOOL, wintypes.HWND)
_declare(_user32.OpenClipboard, wintypes.BOOL, wintypes.HWND)
_declare(_user32.EmptyClipboard, wintypes.BOOL)
_declare(_user32.SetClipboardData, wintypes.HANDLE, wintypes.UINT, wintypes.HANDLE)
_declare(_user32.CloseClipboard, wintypes.BOOL)
_declare(_kernel32.GlobalAlloc, wintypes.HGLOBAL, wintypes.UINT, ctypes.c_size_t)
_declare(_kernel32.GlobalLock, wintypes.LPVOID, wintypes.HGLOBAL)
_declare(_kernel32.GlobalUnlock, wintypes.BOOL, wintypes.HGLOBAL)
_declare(_kernel32.GlobalFree, wintypes.HGLOBAL, wintypes.HGLOBAL)


def copy_text(text):
    """Replace the clipboard with text. Raises OSError if it can't."""
    # The clipboard needs an owner window; a message-only one is never shown or focused.
    hwnd = _user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None)
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        _copy(hwnd, text)
    finally:
        _user32.DestroyWindow(hwnd)


def _copy(hwnd, text):
    data = text.encode("utf-16-le") + b"\0\0"
    # Fill the memory first, so a failure here leaves the old clipboard alone.
    handle = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        pointer = _kernel32.GlobalLock(handle)
        if not pointer:
            raise ctypes.WinError(ctypes.get_last_error())
        ctypes.memmove(pointer, data, len(data))
        _kernel32.GlobalUnlock(handle)

        for attempt in range(OPEN_TRIES):
            if _user32.OpenClipboard(hwnd):
                break
            error = ctypes.get_last_error()
            time.sleep(OPEN_WAIT)
        else:
            raise ctypes.WinError(error)
        try:
            if not _user32.EmptyClipboard():
                raise ctypes.WinError(ctypes.get_last_error())
            if not _user32.SetClipboardData(CF_UNICODETEXT, handle):
                raise ctypes.WinError(ctypes.get_last_error())
            handle = None  # Windows owns the memory now
        finally:
            _user32.CloseClipboard()
    finally:
        if handle:
            _kernel32.GlobalFree(handle)
