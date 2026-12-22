"""L3-lite Hidden Win32 Desktop Host (CreateDesktopW).

Inspired by agent-control-fabric (MIT): spawns message-routed Win32 processes
on an invisible Win32 desktop object inside the current user session so windows
never clutter the human's Default desktop or taskbar.

Honest limits:
  - Same interactive session: hardware SendInput still targets the active input desktop.
  - Some modern UWP/Store apps fail to render on non-Default desktops.
  - Best paired with bg_window message/UIA automation or isolated VM/Child Session.
"""
from __future__ import annotations

import ctypes
import sys
from typing import Any

IS_WINDOWS = sys.platform == "win32"
DESKTOP_ALL_ACCESS = 0x000F01FF
_ACTIVE_DESKTOPS: dict[str, int] = {}

if IS_WINDOWS:
    import ctypes.wintypes as wt

    user32: Any = ctypes.WinDLL("user32", use_last_error=True)
    kernel32: Any = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.CreateDesktopW.argtypes = (
        wt.LPCWSTR,
        wt.LPCWSTR,
        ctypes.c_void_p,
        wt.DWORD,
        wt.DWORD,
        ctypes.c_void_p,
    )
    user32.CreateDesktopW.restype = wt.HANDLE
    user32.CloseDesktop.argtypes = (wt.HANDLE,)
    user32.CloseDesktop.restype = wt.BOOL
else:
    wt = None
    user32 = None
    kernel32 = None


def list_desktops() -> list[str]:
    return sorted(_ACTIVE_DESKTOPS.keys())


def create_desktop(name: str = "IconControlHidden") -> dict[str, Any]:
    if not IS_WINDOWS or user32 is None:
        return {"ok": False, "code": "background_unavailable", "error": "CreateDesktopW requires Windows"}
    clean = str(name or "").strip()
    if not clean:
        return {"ok": False, "code": "invalid_argument", "error": "Desktop name is required"}
    if clean in _ACTIVE_DESKTOPS:
        return {"ok": True, "name": clean, "created": False, "already_active": True}
    handle = user32.CreateDesktopW(clean, None, None, 0, DESKTOP_ALL_ACCESS, None)
    if not handle:
        err = ctypes.get_last_error()
        return {"ok": False, "code": "background_unavailable", "error": f"CreateDesktopW failed (winerr={err})"}
    _ACTIVE_DESKTOPS[clean] = int(handle)
    return {"ok": True, "name": clean, "created": True}


def close_desktop(name: str) -> dict[str, Any]:
    handle = _ACTIVE_DESKTOPS.pop(str(name), None)
    if handle is None:
        return {"ok": True, "name": str(name), "closed": False}
    if IS_WINDOWS and user32 is not None:
        closed = bool(user32.CloseDesktop(wt.HANDLE(handle)))
        return {"ok": closed, "name": str(name), "closed": closed}
    return {"ok": True, "name": str(name), "closed": True}
