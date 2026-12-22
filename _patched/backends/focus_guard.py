"""No-raise focus guard and background process launching.

Inspired by agent-control-fabric (MIT) and PC-Control (MIT):
  - Never calls SetForegroundWindow, SetCursorPos, SendInput, keybd_event, or mouse_event.
  - Restores minimized windows after offscreen capture/input.
  - If a target window unexpectedly raises itself to the foreground during a
    background action, returns foreground to the human's previous window by
    minimizing the offender and re-showing it without activation at HWND_BOTTOM.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
import os
import subprocess
import sys
import time
from typing import Any

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import ctypes.wintypes as wt

    user32: Any = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.argtypes = ()
    user32.GetForegroundWindow.restype = wt.HWND
    user32.IsIconic.argtypes = (wt.HWND,)
    user32.IsIconic.restype = wt.BOOL
    user32.IsWindowVisible.argtypes = (wt.HWND,)
    user32.IsWindowVisible.restype = wt.BOOL
    user32.IsWindow.argtypes = (wt.HWND,)
    user32.IsWindow.restype = wt.BOOL
    user32.ShowWindow.argtypes = (wt.HWND, ctypes.c_int)
    user32.ShowWindow.restype = wt.BOOL
    user32.GetWindowRect.argtypes = (wt.HWND, ctypes.POINTER(wt.RECT))
    user32.GetWindowRect.restype = wt.BOOL
    user32.SetWindowPos.argtypes = (
        wt.HWND,
        wt.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wt.UINT,
    )
    user32.SetWindowPos.restype = wt.BOOL
    user32.GetWindowThreadProcessId.argtypes = (wt.HWND, ctypes.POINTER(wt.DWORD))
    user32.GetWindowThreadProcessId.restype = wt.DWORD
else:
    wt = None
    user32 = None

SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
SW_MINIMIZE = 6
SW_SHOWMINNOACTIVE = 7
HWND_BOTTOM = 1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040

NO_RAISE_ENV = "ICON_CONTROL_NO_RAISE"
SETTLE_TIMEOUT_S = 0.2
_POLL_S = 0.01


def is_no_raise_enabled() -> bool:
    raw = os.environ.get(NO_RAISE_ENV)
    if raw is None:
        return True
    return raw.strip().lower() not in {"0", "false", "no", "off"}


@dataclass(frozen=True)
class FocusSnapshot:
    hwnd: int
    foreground_hwnd: int
    iconic: bool
    visible: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "hwnd": self.hwnd,
            "foreground_hwnd": self.foreground_hwnd,
            "iconic": self.iconic,
            "visible": self.visible,
        }


def window_pid(hwnd: int) -> int:
    if not IS_WINDOWS or user32 is None or not hwnd:
        return 0
    try:
        pid = wt.DWORD(0)
        user32.GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
        return int(pid.value or 0)
    except Exception:
        return 0


def snapshot(hwnd: int) -> FocusSnapshot:
    hwnd_i = int(hwnd or 0)
    if not IS_WINDOWS or user32 is None or hwnd_i <= 0:
        return FocusSnapshot(hwnd=hwnd_i, foreground_hwnd=0, iconic=False, visible=True)
    try:
        return FocusSnapshot(
            hwnd=hwnd_i,
            foreground_hwnd=int(user32.GetForegroundWindow() or 0),
            iconic=bool(user32.IsIconic(hwnd_i)),
            visible=bool(user32.IsWindowVisible(hwnd_i)),
        )
    except Exception:
        return FocusSnapshot(hwnd=hwnd_i, foreground_hwnd=0, iconic=False, visible=True)


def _wait_until(predicate, timeout_s: float = SETTLE_TIMEOUT_S) -> bool:
    deadline = time.perf_counter() + max(0.0, timeout_s)
    while time.perf_counter() < deadline:
        if predicate():
            return True
        time.sleep(_POLL_S)
    return bool(predicate())


def _hand_back_foreground(hwnd: int) -> bool:
    """Yield foreground back to the user without touching foreground-forcing APIs."""
    if not IS_WINDOWS or user32 is None or wt is None:
        return False
    rc = wt.RECT()
    if not user32.GetWindowRect(int(hwnd), ctypes.byref(rc)):
        return False
    w = max(1, int(rc.right - rc.left))
    h = max(1, int(rc.bottom - rc.top))
    user32.ShowWindow(int(hwnd), SW_MINIMIZE)
    _wait_until(lambda: bool(user32.IsIconic(int(hwnd))), 0.15)
    user32.ShowWindow(int(hwnd), SW_SHOWNOACTIVATE)
    return bool(
        user32.SetWindowPos(
            int(hwnd),
            HWND_BOTTOM,
            int(rc.left),
            int(rc.top),
            w,
            h,
            SWP_NOACTIVATE | SWP_SHOWWINDOW,
        )
    )


def enforce(
    hwnd: int,
    snap: FocusSnapshot | None = None,
    *,
    pid: int = 0,
    timeout_s: float = SETTLE_TIMEOUT_S,
) -> dict[str, Any]:
    """Restore visible/focus invariants after a background action."""
    hwnd_i = int(hwnd or 0)
    if not is_no_raise_enabled():
        return {"enabled": False, "restored": False}
    if not IS_WINDOWS or user32 is None or hwnd_i <= 0:
        return {"enabled": True, "skipped": True, "reason": "non_windows_or_empty_hwnd"}
    if not user32.IsWindow(hwnd_i):
        return {"enabled": True, "skipped": True, "reason": "window_closed"}

    before = snap or snapshot(hwnd_i)
    actions: list[str] = []
    current_fg = int(user32.GetForegroundWindow() or 0)
    was_foreground = before.foreground_hwnd == hwnd_i
    stole_foreground = (not was_foreground) and (current_fg == hwnd_i)

    try:
        if before.iconic:
            if not user32.IsIconic(hwnd_i):
                user32.ShowWindow(hwnd_i, SW_MINIMIZE)
                _wait_until(lambda: bool(user32.IsIconic(hwnd_i)), timeout_s)
                actions.append("re_minimized")
        elif stole_foreground:
            if _hand_back_foreground(hwnd_i):
                actions.append("handed_back_foreground")
            else:
                actions.append("hand_back_failed")

        after_fg = int(user32.GetForegroundWindow() or 0)
        sibling_fg = False
        if pid and after_fg and after_fg != before.foreground_hwnd and after_fg != hwnd_i:
            sibling_fg = window_pid(after_fg) == int(pid)

        return {
            "enabled": True,
            "hwnd": hwnd_i,
            "stole_foreground": stole_foreground,
            "foreground_preserved": (after_fg == before.foreground_hwnd) or was_foreground,
            "sibling_took_foreground": sibling_fg,
            "actions": actions,
            "before": before.to_dict(),
            "after_foreground_hwnd": after_fg,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "enabled": True,
            "hwnd": hwnd_i,
            "error": f"{type(exc).__name__}: {exc}",
            "actions": actions,
        }


def launch_background(
    command: str | list[str],
    *,
    cwd: str | None = None,
    minimized: bool = True,
) -> dict[str, Any]:
    """Start a Windows application in the background without stealing foreground focus."""
    if not IS_WINDOWS:
        return {"ok": False, "code": "background_unavailable", "error": "Background launch requires Windows"}
    if isinstance(command, str):
        args = [command]
    else:
        args = [str(part) for part in command if str(part)]
    if not args:
        return {"ok": False, "code": "invalid_argument", "error": "Empty command"}

    fg_before = int(user32.GetForegroundWindow() or 0) if user32 else 0
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = SW_SHOWMINNOACTIVE if minimized else SW_SHOWNOACTIVATE
    creation_flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        proc = subprocess.Popen(
            args,
            cwd=cwd or None,
            startupinfo=si,
            creationflags=creation_flags,
        )
    except OSError as exc:
        return {"ok": False, "error": f"Failed to launch {args[0]!r}: {exc}"}

    return {
        "ok": True,
        "action": "bg_launch",
        "pid": int(proc.pid),
        "command": args,
        "minimized": bool(minimized),
        "foreground_before": fg_before,
        "foreground_after": int(user32.GetForegroundWindow() or 0) if user32 else 0,
    }


def _find_native_guard_dll() -> str | None:
    """Locate optional compiled thread-specific WH_CBT guard DLL (never required)."""
    if not IS_WINDOWS:
        return None
    env_path = (os.environ.get("ICON_CONTROL_FOCUS_GUARD_DLL") or "").strip()
    if env_path and os.path.isfile(env_path):
        return env_path
    from pathlib import Path

    pkg_dir = Path(__file__).resolve().parents[1]
    candidates = [
        pkg_dir / "focus_guard_x64.dll",
        pkg_dir.parent / "native" / "focus_guard_x64.dll",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


class NativeCbtGuard:
    """Optional pre-emptive WH_CBT focus veto wrapper with silent fallback to No-Raise."""

    def __init__(self, hwnd: int) -> None:
        self.hwnd = int(hwnd or 0)
        self._dll: Any = None
        self.installed: bool = False
        self.veto_count: int = 0
        self.reason: str = "not_started"

    def __enter__(self) -> "NativeCbtGuard":
        if not IS_WINDOWS or self.hwnd <= 0:
            self.reason = "non_windows_or_empty_hwnd"
            return self
        dll_path = _find_native_guard_dll()
        if not dll_path:
            self.reason = "dll_not_built_using_no_raise"
            return self
        try:
            dll = ctypes.WinDLL(dll_path)
            dll.ic_guard_install.argtypes = (wt.HWND,)
            dll.ic_guard_install.restype = wt.BOOL
            dll.ic_guard_uninstall.argtypes = ()
            dll.ic_guard_uninstall.restype = ctypes.c_long
            ok = bool(dll.ic_guard_install(self.hwnd))
            if ok:
                self._dll = dll
                self.installed = True
                self.reason = "active"
            else:
                self.reason = "hook_refused_by_target"
        except Exception as exc:  # noqa: BLE001
            self.reason = f"load_error:{type(exc).__name__}"
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._dll is not None and self.installed:
            try:
                self.veto_count = int(self._dll.ic_guard_uninstall() or 0)
            except Exception:
                pass
            self.installed = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "installed": self.installed,
            "veto_count": self.veto_count,
            "reason": self.reason,
        }
