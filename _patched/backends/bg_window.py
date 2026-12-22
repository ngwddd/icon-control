"""L1 Focus-Safe Background Window Backend (Windows Home & Pro).

Strictly obeys the zero-focus-hijack contract:
  - NEVER moves the physical cursor or injects hardware events.
  - Captures occluded/minimized windows offscreen via PrintWindow(PW_RENDERFULLCONTENT).
  - Routes actions via:
      Tier 1: UI Automation focus-safe patterns (Invoke/Value/Toggle/SelectionItem/Scroll)
      Tier 2: RichEdit Text Object Model (TOM) range write with readback verification
      Tier 3: Direct Win32 client-coordinate window messages (BM_CLICK/EM_REPLACESEL/PostMessageW)
  - Wraps mutations in cross-process window locks + No-Raise focus restoration.
  - Honestly refuses unsupported custom-rendered/game targets with code='background_unavailable'.
"""
from __future__ import annotations

import base64
import ctypes
from io import BytesIO
import secrets
import sys
import time
from typing import Any

from PIL import Image

from computer_mcp import locks
from computer_mcp.backends import focus_guard

IS_WINDOWS = sys.platform == "win32"

PW_RENDERFULLCONTENT = 0x00000002
BI_RGB = 0
DIB_RGB_COLORS = 0

WM_NULL = 0x0000
WM_GETOBJECT = 0x003D
OBJID_NATIVEOM = -16
WM_COMMAND = 0x0111
BN_CLICKED = 0
SMTO_ABORTIFHUNG = 0x0002
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_MOUSEHWHEEL = 0x020E
BM_CLICK = 0x00F5
EM_REPLACESEL = 0x00C2
EM_SETSEL = 0x00B1
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
WM_COPY = 0x0301
WM_PASTE = 0x0302
WM_UNDO = 0x0304
RDW_INVALIDATE = 0x0001
RDW_UPDATENOW = 0x0100
RDW_ALLCHILDREN = 0x0080

MK_LBUTTON = 0x0001
MK_RBUTTON = 0x0002
MK_MBUTTON = 0x0010
WHEEL_DELTA = 120
CWP_SKIPINVISIBLE = 0x0001
CWP_SKIPDISABLED = 0x0002

# Window classes known to ignore raw Win32 WM_CHAR/WM_LBUTTONDOWN without CDP/VM.
_UNSUPPORTED_RAW_CLASSES = frozenset({
    "chrome_renderwidgethosthwnd",
    "intermediate d3d window",
    "unrealwindow",
    "unitywndclass",
    "sdl_app",
    "glfw30",
    "valve001",
})

_VK_MAP = {
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
    "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
}

if IS_WINDOWS:
    import ctypes.wintypes as wt

    user32: Any = ctypes.WinDLL("user32", use_last_error=True)
    gdi32: Any = ctypes.WinDLL("gdi32", use_last_error=True)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wt.DWORD),
            ("biWidth", wt.LONG),
            ("biHeight", wt.LONG),
            ("biPlanes", wt.WORD),
            ("biBitCount", wt.WORD),
            ("biCompression", wt.DWORD),
            ("biSizeImage", wt.DWORD),
            ("biXPelsPerMeter", wt.LONG),
            ("biYPelsPerMeter", wt.LONG),
            ("biClrUsed", wt.DWORD),
            ("biClrImportant", wt.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [
            ("bmiHeader", BITMAPINFOHEADER),
            ("bmiColors", wt.DWORD * 3),
        ]

    user32.IsWindow.argtypes = (wt.HWND,)
    user32.IsWindow.restype = wt.BOOL
    user32.IsIconic.argtypes = (wt.HWND,)
    user32.IsIconic.restype = wt.BOOL
    user32.IsHungAppWindow.argtypes = (wt.HWND,)
    user32.IsHungAppWindow.restype = wt.BOOL
    user32.ShowWindow.argtypes = (wt.HWND, ctypes.c_int)
    user32.ShowWindow.restype = wt.BOOL
    user32.GetWindowRect.argtypes = (wt.HWND, ctypes.POINTER(wt.RECT))
    user32.GetWindowRect.restype = wt.BOOL
    user32.GetClientRect.argtypes = (wt.HWND, ctypes.POINTER(wt.RECT))
    user32.GetClientRect.restype = wt.BOOL
    user32.ClientToScreen.argtypes = (wt.HWND, ctypes.POINTER(wt.POINT))
    user32.ClientToScreen.restype = wt.BOOL
    user32.ScreenToClient.argtypes = (wt.HWND, ctypes.POINTER(wt.POINT))
    user32.ScreenToClient.restype = wt.BOOL
    user32.ChildWindowFromPointEx.argtypes = (wt.HWND, wt.POINT, wt.UINT)
    user32.ChildWindowFromPointEx.restype = wt.HWND
    user32.GetClassNameW.argtypes = (wt.HWND, wt.LPWSTR, ctypes.c_int)
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = (wt.HWND, wt.LPWSTR, ctypes.c_int)
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowTextLengthW.argtypes = (wt.HWND,)
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowDC.argtypes = (wt.HWND,)
    user32.GetWindowDC.restype = wt.HDC
    user32.ReleaseDC.argtypes = (wt.HWND, wt.HDC)
    user32.ReleaseDC.restype = ctypes.c_int
    user32.PrintWindow.argtypes = (wt.HWND, wt.HDC, wt.UINT)
    user32.PrintWindow.restype = wt.BOOL
    user32.PostMessageW.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    user32.PostMessageW.restype = wt.BOOL
    user32.SendMessageW.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    user32.SendMessageW.restype = wt.LPARAM
    user32.SendMessageTimeoutW.argtypes = (
        wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)
    )
    user32.SendMessageTimeoutW.restype = wt.LPARAM
    user32.GetDlgCtrlID.argtypes = (wt.HWND,)
    user32.GetDlgCtrlID.restype = ctypes.c_int
    user32.GetParent.argtypes = (wt.HWND,)
    user32.GetParent.restype = wt.HWND
    user32.EnumChildWindows.argtypes = (wt.HWND, ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM), wt.LPARAM)
    user32.EnumChildWindows.restype = wt.BOOL
    user32.RedrawWindow.argtypes = (wt.HWND, ctypes.c_void_p, wt.HANDLE, wt.UINT)
    user32.RedrawWindow.restype = wt.BOOL
    try:
        user32.GetDpiForWindow.argtypes = (wt.HWND,)
        user32.GetDpiForWindow.restype = wt.UINT
    except AttributeError:
        pass
    try:
        user32.GetDpiForSystem.argtypes = ()
        user32.GetDpiForSystem.restype = wt.UINT
    except AttributeError:
        pass

    gdi32.CreateCompatibleDC.argtypes = (wt.HDC,)
    gdi32.CreateCompatibleDC.restype = wt.HDC
    gdi32.CreateCompatibleBitmap.argtypes = (wt.HDC, ctypes.c_int, ctypes.c_int)
    gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
    gdi32.SelectObject.argtypes = (wt.HDC, wt.HGDIOBJ)
    gdi32.SelectObject.restype = wt.HGDIOBJ
    gdi32.DeleteObject.argtypes = (wt.HGDIOBJ,)
    gdi32.DeleteObject.restype = wt.BOOL
    gdi32.DeleteDC.argtypes = (wt.HDC,)
    gdi32.DeleteDC.restype = wt.BOOL
    gdi32.GetDIBits.argtypes = (
        wt.HDC,
        wt.HBITMAP,
        wt.UINT,
        wt.UINT,
        ctypes.c_void_p,
        ctypes.POINTER(BITMAPINFO),
        wt.UINT,
    )
    gdi32.GetDIBits.restype = ctypes.c_int
else:
    wt = None
    user32 = None
    gdi32 = None

_LAST_SMALL: dict[int, bytes] = {}
_FRAMES: dict[str, dict[str, Any]] = {}
_PARKED_WINDOWS: dict[int, dict[str, int]] = {}


def get_window_dpi_scale(hwnd: int) -> dict[str, Any]:
    """Read Per-Monitor DPI for `hwnd` (Windows 10/11) so multi-monitor scaling stays exact."""
    if not IS_WINDOWS or user32 is None or not hwnd:
        return {"dpi": 96, "scale": 1.0, "system_dpi": 96}
    try:
        win_dpi = int(user32.GetDpiForWindow(int(hwnd)) or 96) if hasattr(user32, "GetDpiForWindow") else 96
    except Exception:
        win_dpi = 96
    try:
        sys_dpi = int(user32.GetDpiForSystem() or 96) if hasattr(user32, "GetDpiForSystem") else 96
    except Exception:
        sys_dpi = 96
    return {
        "dpi": win_dpi,
        "scale": round(win_dpi / 96.0, 3),
        "system_dpi": sys_dpi,
        "relative_scale": round(win_dpi / max(1, sys_dpi), 3),
    }


def _wgc_module_available() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("winrt.windows.graphics.capture") is not None
    except Exception:
        return False


def _park_window(hwnd: int) -> dict[str, Any]:
    """Move `hwnd` off-screen without activation so GPU/DWM rendering stays alive without clutter."""
    if not IS_WINDOWS or user32 is None:
        return {"ok": False, "code": "background_unavailable", "error": "park requires Windows"}
    hwnd_i = int(hwnd or 0)
    if hwnd_i <= 0 or not user32.IsWindow(hwnd_i):
        return {"ok": False, "code": "no_target", "error": f"Invalid window handle: {hwnd_i}"}
    was_iconic = bool(user32.IsIconic(hwnd_i))
    if was_iconic:
        user32.ShowWindow(hwnd_i, focus_guard.SW_SHOWNOACTIVATE)
    rc = wt.RECT()
    if not user32.GetWindowRect(hwnd_i, ctypes.byref(rc)):
        return {"ok": False, "code": "background_unavailable", "error": "GetWindowRect failed"}
    if hwnd_i not in _PARKED_WINDOWS:
        _PARKED_WINDOWS[hwnd_i] = {
            "x": int(rc.left),
            "y": int(rc.top),
            "w": max(1, int(rc.right - rc.left)),
            "h": max(1, int(rc.bottom - rc.top)),
            "was_iconic": int(was_iconic),
        }
    # Place past the right virtual desktop edge (keeps compositor active, invisible on monitors)
    virt_left = int(user32.GetSystemMetrics(76))   # SM_XVIRTUALSCREEN
    virt_w = int(user32.GetSystemMetrics(78))      # SM_CXVIRTUALSCREEN
    park_x = virt_left + max(virt_w, 1920) + 120
    park_y = max(0, int(rc.top))
    ok = bool(
        user32.SetWindowPos(
            hwnd_i,
            focus_guard.HWND_BOTTOM,
            park_x,
            park_y,
            0,
            0,
            focus_guard.SWP_NOSIZE | focus_guard.SWP_NOACTIVATE | focus_guard.SWP_SHOWWINDOW,
        )
    )
    return {
        "ok": ok,
        "success": ok,
        "channel": "win32_park",
        "parked_pos": [park_x, park_y],
        "saved_rect": _PARKED_WINDOWS[hwnd_i],
    }


def _unpark_window(hwnd: int) -> dict[str, Any]:
    """Restore a previously parked window back to its original position without stealing focus."""
    if not IS_WINDOWS or user32 is None:
        return {"ok": False, "code": "background_unavailable", "error": "unpark requires Windows"}
    hwnd_i = int(hwnd or 0)
    saved = _PARKED_WINDOWS.pop(hwnd_i, None)
    if saved is None:
        return {"ok": True, "success": True, "channel": "win32_unpark", "was_parked": False}
    ok = bool(
        user32.SetWindowPos(
            hwnd_i,
            focus_guard.HWND_BOTTOM,
            int(saved["x"]),
            int(saved["y"]),
            int(saved["w"]),
            int(saved["h"]),
            focus_guard.SWP_NOACTIVATE | focus_guard.SWP_SHOWWINDOW,
        )
    )
    if saved.get("was_iconic"):
        user32.ShowWindow(hwnd_i, focus_guard.SW_SHOWMINNOACTIVE)
    return {"ok": ok, "success": ok, "channel": "win32_unpark", "was_parked": True, "restored_rect": saved}


def _read_window_text_fast(hwnd: int) -> dict[str, Any]:
    """Read full text from a background window in ~1ms (RichEdit TOM -> UIA -> WM_GETTEXT)."""
    if not IS_WINDOWS or user32 is None:
        return {"ok": False, "code": "background_unavailable", "error": "read_text requires Windows"}
    # 1. Try RichEdit TOM first (best for Win11 Notepad / RichEdit)
    try:
        import pythoncom
        import pywintypes
        import win32com.client

        inited = False
        try:
            pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
            inited = True
        except pywintypes.com_error as exc:
            if exc.hresult != -2147417850:
                inited = False
        try:
            for cand in [hwnd] + [c for c in _enum_children(hwnd) if "richedit" in _class_name(c).lower()]:
                token = user32.SendMessageW(int(cand), WM_GETOBJECT, 0, OBJID_NATIVEOM)
                if not token:
                    continue
                try:
                    doc = win32com.client.Dispatch(
                        pythoncom.ObjectFromLresult(int(token), pythoncom.IID_IDispatch, 0)
                    )
                    full = str(doc.Range(0, 0x7FFFFFFF).Text or "").rstrip("\r")
                    return {
                        "ok": True,
                        "success": True,
                        "channel": "richedit_tom",
                        "target_hwnd": int(cand),
                        "length": len(full),
                        "text": full,
                    }
                except Exception:
                    continue
        finally:
            if inited:
                try:
                    pythoncom.CoUninitialize()
                except Exception:
                    pass
    except Exception:
        pass

    # 2. Try Win32 WM_GETTEXT on Edit / Scintilla children
    edit_children = [
        c for c in _enum_children(hwnd)
        if any(k in _class_name(c).lower() for k in ("edit", "scintilla"))
    ]
    targets = edit_children if edit_children else [hwnd]
    best_text = ""
    best_hwnd = targets[0]
    for cand in targets:
        length = int(user32.SendMessageW(int(cand), WM_GETTEXTLENGTH, 0, 0) or 0)
        if length <= 0:
            continue
        buf = ctypes.create_unicode_buffer(min(length, 200_000) + 2)
        user32.SendMessageW(int(cand), WM_GETTEXT, len(buf) - 1, ctypes.addressof(buf))
        if len(buf.value) > len(best_text):
            best_text = buf.value
            best_hwnd = int(cand)
    if best_text or edit_children:
        return {
            "ok": True,
            "success": True,
            "channel": "win32_wm_gettext",
            "target_hwnd": best_hwnd,
            "length": len(best_text),
            "text": best_text,
        }

    # 3. Fallback to UIA ValuePattern / TextPattern
    try:
        import uiautomation as auto

        root = auto.ControlFromHandle(int(hwnd))
        if root:
            vp = root.GetValuePattern()
            if vp is not None:
                val = str(vp.Value or "")
                return {"ok": True, "success": True, "channel": "uia_value", "length": len(val), "text": val}
            tp = root.GetTextPattern()
            if tp is not None:
                val = str(tp.DocumentRange.GetText(-1) or "")
                return {"ok": True, "success": True, "channel": "uia_text", "length": len(val), "text": val}
    except Exception:
        pass

    return {
        "ok": False,
        "code": "background_unavailable",
        "error": "No readable text control found via TOM, WM_GETTEXT, or UIA; try bg_look(mode='ocr')",
    }


def _lparam(x: int, y: int) -> int:
    return ((int(y) & 0xFFFF) << 16) | (int(x) & 0xFFFF)


def _class_name(hwnd: int) -> str:
    if not IS_WINDOWS or user32 is None or not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    n = user32.GetClassNameW(int(hwnd), buf, 256)
    return buf.value[:n] if n else ""


def _window_title(hwnd: int) -> str:
    if not IS_WINDOWS or user32 is None or not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(int(hwnd))
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(int(hwnd), buf, length + 1)
    return buf.value


def _enum_children(hwnd: int) -> list[int]:
    if not IS_WINDOWS or user32 is None:
        return []
    found: list[int] = []
    cb_type = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    @cb_type
    def _cb(child, _lp):
        found.append(int(child))
        return True

    user32.EnumChildWindows(int(hwnd), _cb, 0)
    return found


def _vk_from_name(key: str) -> int | None:
    k = str(key or "").strip().lower()
    if k in _VK_MAP:
        return _VK_MAP[k]
    if len(k) == 1:
        return ord(k.upper())
    return None


def _compute_diff(hwnd: int, image: Image.Image) -> float | None:
    thumb = image.convert("L").resize((96, 54))
    raw = thumb.tobytes()
    prev = _LAST_SMALL.get(hwnd)
    _LAST_SMALL[hwnd] = raw
    if prev is None or len(prev) != len(raw):
        return None
    diff_sum = sum(abs(a - b) for a, b in zip(prev, raw))
    return round((diff_sum / (len(raw) * 255.0)) * 100.0, 3)


def capture_window_offscreen(
    hwnd: int,
    *,
    scale: float = 0.75,
    fmt: str = "jpeg",
    quality: int = 80,
    include_image: bool = True,
    publish_preview: bool = True,
) -> dict[str, Any]:
    """Capture a window offscreen using PrintWindow(PW_RENDERFULLCONTENT)."""
    if not IS_WINDOWS or user32 is None or gdi32 is None:
        return {"ok": False, "code": "background_unavailable", "error": "Offscreen capture requires Windows"}
    hwnd_i = int(hwnd or 0)
    if hwnd_i <= 0 or not user32.IsWindow(hwnd_i):
        return {"ok": False, "code": "no_target", "error": f"Invalid window handle: {hwnd_i}"}

    was_iconic = bool(user32.IsIconic(hwnd_i))
    if was_iconic:
        user32.ShowWindow(hwnd_i, focus_guard.SW_SHOWNOACTIVATE)
        time.sleep(0.03)

    hdc_win = None
    hdc_mem = None
    hbmp = None
    old_obj = None
    try:
        rc = wt.RECT()
        if not user32.GetWindowRect(hwnd_i, ctypes.byref(rc)):
            return {"ok": False, "code": "background_unavailable", "error": "GetWindowRect failed"}
        width = int(rc.right - rc.left)
        height = int(rc.bottom - rc.top)
        if width <= 0 or height <= 0:
            return {"ok": False, "code": "background_unavailable", "error": "Window has empty bounds"}

        hdc_win = user32.GetWindowDC(hwnd_i)
        if not hdc_win:
            return {"ok": False, "code": "background_unavailable", "error": "GetWindowDC failed"}
        hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
        hbmp = gdi32.CreateCompatibleBitmap(hdc_win, width, height)
        old_obj = gdi32.SelectObject(hdc_mem, hbmp)

        capture_method = "printwindow_full"
        printed = bool(user32.PrintWindow(hwnd_i, hdc_mem, PW_RENDERFULLCONTENT))
        if not printed:
            capture_method = "printwindow_legacy"
            printed = bool(user32.PrintWindow(hwnd_i, hdc_mem, 0))

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB

        buf = ctypes.create_string_buffer(width * height * 4)
        lines = gdi32.GetDIBits(hdc_mem, hbmp, 0, height, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
        if lines != height:
            return {"ok": False, "code": "background_unavailable", "error": f"GetDIBits returned {lines}/{height}"}

        raw = buf.raw
        step = 256
        samples = max(1, len(raw) // step)
        non_black = sum(1 for i in range(0, len(raw) - 3, step) if raw[i] or raw[i + 1] or raw[i + 2])
        non_black_ratio = round(non_black / samples, 4)

        # Black-frame recovery (v1.5.3): trigger a non-activating repaint + fallback PrintWindow(0)
        if non_black_ratio < 0.01:
            try:
                user32.RedrawWindow(hwnd_i, None, None, RDW_INVALIDATE | RDW_UPDATENOW | RDW_ALLCHILDREN)
                time.sleep(0.02)
                if user32.PrintWindow(hwnd_i, hdc_mem, 0):
                    lines2 = gdi32.GetDIBits(hdc_mem, hbmp, 0, height, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
                    if lines2 == height:
                        raw2 = buf.raw
                        nb2 = sum(1 for i in range(0, len(raw2) - 3, step) if raw2[i] or raw2[i + 1] or raw2[i + 2])
                        r2 = round(nb2 / samples, 4)
                        if r2 > non_black_ratio:
                            raw = raw2
                            non_black_ratio = r2
                            capture_method = "printwindow_redraw_recovery"
            except Exception:
                pass
        black_frame = non_black_ratio < 0.01
        dpi_info = get_window_dpi_scale(hwnd_i)

        image = Image.frombuffer("RGBA", (width, height), raw, "raw", "BGRA", 0, 1).convert("RGB")
        diff_pct = _compute_diff(hwnd_i, image)
        clamped_scale = max(0.2, min(1.0, float(scale)))
        out_img = image if clamped_scale >= 0.99 else image.resize(
            (max(1, int(width * clamped_scale)), max(1, int(height * clamped_scale))),
            Image.Resampling.LANCZOS,
        )

        out_fmt = "png" if str(fmt).lower() == "png" else "jpeg"
        bio = BytesIO()
        if out_fmt == "png":
            out_img.save(bio, format="PNG")
            mime = "image/png"
        else:
            out_img.save(bio, format="JPEG", quality=max(30, min(95, int(quality))))
            mime = "image/jpeg"
        img_bytes = bio.getvalue()

        frame_id = f"bg-{secrets.token_hex(6)}"
        _FRAMES[frame_id] = {
            "hwnd": hwnd_i,
            "window_rect": [int(rc.left), int(rc.top), width, height],
            "image_size": [out_img.width, out_img.height],
            "scale": clamped_scale,
            "ts": time.time(),
        }
        if len(_FRAMES) > 64:
            oldest = next(iter(_FRAMES))
            _FRAMES.pop(oldest, None)

        title = _window_title(hwnd_i)
        if publish_preview:
            try:
                from computer_mcp import live_preview

                live_preview.publish_frame(
                    img_bytes,
                    mime=mime,
                    backend="bg_window",
                    title=title,
                    hwnd=hwnd_i,
                    width=out_img.width,
                    height=out_img.height,
                )
            except Exception:
                pass

        result: dict[str, Any] = {
            "ok": True,
            "success": True,
            "backend": "bg_window",
            "action": "bg_capture",
            "hwnd": hwnd_i,
            "title": title,
            "class_name": _class_name(hwnd_i),
            "frame_id": frame_id,
            "printed": printed,
            "capture_method": capture_method,
            "black_frame_detected": black_frame,
            "wgc_available": _wgc_module_available(),
            "dpi": dpi_info,
            "was_iconic": was_iconic,
            "parked": hwnd_i in _PARKED_WINDOWS,
            "window_rect": {"x": int(rc.left), "y": int(rc.top), "w": width, "h": height},
            "image_size": {"w": out_img.width, "h": out_img.height},
            "non_black_ratio": non_black_ratio,
            "diff_pct": diff_pct,
            "changed": None if diff_pct is None else (diff_pct >= 0.4),
            "format": out_fmt,
            "size_bytes": len(img_bytes),
        }
        if include_image:
            result["image_base64"] = base64.b64encode(img_bytes).decode("ascii")
            result["mime_type"] = mime
        return result
    finally:
        if was_iconic:
            try:
                if not user32.IsIconic(hwnd_i):
                    user32.ShowWindow(hwnd_i, focus_guard.SW_MINIMIZE)
            except Exception:
                pass
        if old_obj and hdc_mem:
            gdi32.SelectObject(hdc_mem, old_obj)
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if hdc_mem:
            gdi32.DeleteDC(hdc_mem)
        if hdc_win:
            user32.ReleaseDC(hwnd_i, hdc_win)


def _try_richedit_tom_type(hwnd: int, text: str, *, replace: bool = False) -> dict[str, Any] | None:
    """Attempt focus-safe RichEdit Text Object Model range write (Win11 Notepad / RichEdit)."""
    if not IS_WINDOWS:
        return None
    try:
        import pythoncom
        import pywintypes
        import win32com.client
    except Exception:
        return None

    candidates = [hwnd] + [
        c for c in _enum_children(hwnd)
        if "richedit" in _class_name(c).lower() or "edit" in _class_name(c).lower()
    ]
    initialized = False
    try:
        try:
            pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
            initialized = True
        except pywintypes.com_error as exc:
            if exc.hresult != -2147417850:  # RPC_E_CHANGED_MODE
                return None

        for target in candidates:
            token = user32.SendMessageW(int(target), WM_GETOBJECT, 0, OBJID_NATIVEOM)
            if not token:
                continue
            try:
                doc = win32com.client.Dispatch(
                    pythoncom.ObjectFromLresult(int(token), pythoncom.IID_IDispatch, 0)
                )
                end = 0x7FFFFFFF
                span = doc.Range(0 if replace else end, end)
            except Exception:
                continue

            value = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r")
            try:
                span.Text = value
            except Exception as exc:
                return {
                    "ok": False,
                    "channel": "richedit_tom",
                    "target_hwnd": int(target),
                    "error": f"RichEdit TOM write failed: {exc}",
                }
            verified = False
            try:
                verified = (span.Text == value)
            except Exception:
                verified = False
            return {
                "ok": True,
                "success": True,
                "channel": "richedit_tom",
                "target_hwnd": int(target),
                "verified": verified,
                "verification": "verified_success" if verified else "executed_unverified",
            }
        return None
    finally:
        if initialized:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def _try_uia_action(
    hwnd: int,
    action: str,
    *,
    name: str | None = None,
    value: str | None = None,
    exact: bool = False,
    index: int = 0,
) -> dict[str, Any] | None:
    """Focus-safe UIA pattern dispatch (Invoke / Value / Toggle / SelectionItem)."""
    if not IS_WINDOWS or not name:
        return None
    try:
        import uiautomation as auto
    except Exception:
        return None

    try:
        root = auto.ControlFromHandle(int(hwnd))
        if not root:
            return None
        needle = str(name).strip().lower()
        matches = []

        def _walk(ctrl, depth: int = 0):
            if depth > 8 or len(matches) > index + 4:
                return
            try:
                cname = (ctrl.Name or "").strip()
            except Exception:
                cname = ""
            low = cname.lower()
            if (exact and low == needle) or (not exact and needle and needle in low):
                matches.append(ctrl)
            try:
                child = ctrl.GetFirstChildControl()
                while child is not None and len(matches) <= index + 4:
                    _walk(child, depth + 1)
                    child = child.GetNextSiblingControl()
            except Exception:
                return

        _walk(root)
        if index >= len(matches):
            return {"ok": False, "code": "no_target", "error": f"UIA control {name!r} not found in hwnd={hwnd}"}
        ctrl = matches[index]

        if action in ("invoke", "click"):
            pat = ctrl.GetInvokePattern()
            if pat is not None:
                pat.Invoke()
                return {"ok": True, "success": True, "channel": "uia_invoke", "control": ctrl.Name}
            if action == "invoke":
                return {
                    "ok": False,
                    "code": "background_unavailable",
                    "error": f"Control {ctrl.Name!r} has no InvokePattern",
                }
        if action in ("set_value", "type"):
            pat = ctrl.GetValuePattern()
            if pat is not None:
                text_val = "" if value is None else str(value)
                pat.SetValue(text_val)
                readback = None
                try:
                    readback = pat.Value
                except Exception:
                    pass
                verified = (readback == text_val)
                return {
                    "ok": True,
                    "success": True,
                    "channel": "uia_value",
                    "control": ctrl.Name,
                    "verified": verified,
                    "verification": "verified_success" if verified else "executed_unverified",
                }
            if action == "set_value":
                return {
                    "ok": False,
                    "code": "background_unavailable",
                    "error": f"Control {ctrl.Name!r} has no ValuePattern",
                }
        if action == "toggle":
            pat = ctrl.GetTogglePattern()
            if pat is not None:
                before = pat.ToggleState
                pat.Toggle()
                after = pat.ToggleState
                return {
                    "ok": True,
                    "success": True,
                    "channel": "uia_toggle",
                    "control": ctrl.Name,
                    "verified": before != after,
                    "verification": "verified_success" if before != after else "executed_unverified",
                }
            return {"ok": False, "code": "background_unavailable", "error": f"Control {ctrl.Name!r} has no TogglePattern"}
        if action == "select":
            pat = ctrl.GetSelectionItemPattern()
            if pat is not None:
                pat.Select()
                return {"ok": True, "success": True, "channel": "uia_select", "control": ctrl.Name}
            return {"ok": False, "code": "background_unavailable", "error": f"Control {ctrl.Name!r} has no SelectionItemPattern"}
    except Exception as exc:
        return {"ok": False, "channel": "uia", "error": f"UIA background error: {type(exc).__name__}: {exc}"}
    return None


def _resolve_child_at(hwnd: int, client_x: int, client_y: int) -> tuple[int, int, int]:
    """Walk down child windows at (client_x, client_y) and return (target_hwnd, local_x, local_y)."""
    cur = int(hwnd)
    lx, ly = int(client_x), int(client_y)
    for _ in range(12):
        pt = wt.POINT(lx, ly)
        child = int(user32.ChildWindowFromPointEx(cur, pt, CWP_SKIPINVISIBLE | CWP_SKIPDISABLED) or 0)
        if not child or child == cur:
            break
        screen_pt = wt.POINT(lx, ly)
        user32.ClientToScreen(cur, ctypes.byref(screen_pt))
        user32.ScreenToClient(child, ctypes.byref(screen_pt))
        cur, lx, ly = child, int(screen_pt.x), int(screen_pt.y)
    return cur, lx, ly


def _resolve_client_coords(
    hwnd: int,
    x: float | None,
    y: float | None,
    frame_id: str | None = None,
) -> tuple[int, int]:
    """Convert image/frame coordinates or window-relative coordinates into client pixels."""
    if x is None or y is None:
        rc = wt.RECT()
        user32.GetClientRect(int(hwnd), ctypes.byref(rc))
        return max(0, int((rc.right - rc.left) // 2)), max(0, int((rc.bottom - rc.top) // 2))

    wx, wy = float(x), float(y)
    if frame_id and frame_id in _FRAMES:
        meta = _FRAMES[frame_id]
        scale = float(meta.get("scale") or 1.0)
        wx = wx / scale
        wy = wy / scale
        wrect = meta["window_rect"]
        screen_pt = wt.POINT(int(round(wrect[0] + wx)), int(round(wrect[1] + wy)))
        user32.ScreenToClient(int(hwnd), ctypes.byref(screen_pt))
        return int(screen_pt.x), int(screen_pt.y)

    return int(round(wx)), int(round(wy))


def _is_unsupported_raw_target(hwnd: int) -> str | None:
    cls = _class_name(hwnd).lower()
    if cls in _UNSUPPORTED_RAW_CLASSES:
        return cls
    return None


def execute_action(
    *,
    action: str,
    hwnd: int | None = None,
    x: float | None = None,
    y: float | None = None,
    frame_id: str | None = None,
    mark_id: int | None = None,
    visual_query: str | None = None,
    grounder_provider: str | None = None,
    name: str | None = None,
    text: str | None = None,
    key: str | None = None,
    dy: int = 0,
    dx: int = 0,
    replace: bool = False,
    exact: bool = False,
    index: int = 0,
    command: str | list[str] | None = None,
    cwd: str | None = None,
    minimized: bool = True,
    office_app: str = "excel",
    sheet: str | None = None,
    cell_range: str = "A1:J20",
    values: Any = None,
    paragraph_index: int | None = None,
    file_path: str | None = None,
    save: bool = False,
    intent: str = "",
    capture_after: bool = False,
    verify_change: bool = False,
    lock_timeout: float = 5.0,
) -> dict[str, Any]:
    """Execute a focus-safe background action on a window without stealing mouse or focus."""
    started = time.perf_counter()
    try:
        from computer_mcp import live_preview

        if live_preview.is_paused():
            return {
                "ok": False,
                "cancelled": True,
                "paused": True,
                "code": "execution_cancelled",
                "error": "Background execution is paused from Live Preview console",
            }
    except Exception:
        pass

    act = str(action or "").strip().lower()
    if act == "launch":
        if not command:
            return {"ok": False, "code": "invalid_argument", "error": "launch requires command"}
        return focus_guard.launch_background(command, cwd=cwd, minimized=minimized)
    if act in ("office_read", "office_write"):
        from computer_mcp.backends import app_channels

        res = app_channels.execute_office(
            "read" if act == "office_read" else "write",
            app=office_app,
            sheet=sheet,
            cell_range=cell_range,
            values=values,
            text=text,
            paragraph_index=paragraph_index,
            replace=replace,
            file_path=file_path,
            save=save,
        )
        res.setdefault("action", f"bg_{act}")
        res.setdefault("intent", intent)
        return res

    if not IS_WINDOWS or user32 is None:
        return {"ok": False, "code": "background_unavailable", "error": "bg_window requires Windows"}
    hwnd_i = int(hwnd or 0)
    if hwnd_i <= 0 or not user32.IsWindow(hwnd_i):
        return {"ok": False, "code": "no_target", "error": f"Invalid window handle: {hwnd_i}"}
    if user32.IsHungAppWindow(hwnd_i):
        return {
            "ok": False,
            "code": "background_unavailable",
            "error": f"Target window {hwnd_i} is unresponsive (hung)",
        }

    try:
        lock_ctx = locks.window_lock(hwnd_i, note=intent or act, timeout=lock_timeout)
    except Exception as exc:
        return {"ok": False, "code": "window_locked", "error": str(exc)}

    try:
        with lock_ctx, focus_guard.NativeCbtGuard(hwnd_i) as cbt_guard:
            snap = focus_guard.snapshot(hwnd_i)
            pid = focus_guard.window_pid(hwnd_i)
            title = _window_title(hwnd_i)
            was_iconic = snap.iconic
            if was_iconic and act not in ("park", "unpark"):
                user32.ShowWindow(hwnd_i, focus_guard.SW_SHOWNOACTIVATE)
                time.sleep(0.02)

            if verify_change and act not in ("read_text", "park", "unpark"):
                # Prime the per-window thumbnail baseline so after-action diff is exact.
                capture_window_offscreen(hwnd_i, include_image=False, publish_preview=False)

            outcome: dict[str, Any] | None = None
            cursor_hint: dict[str, Any] | None = None
            grounding_meta: dict[str, Any] | None = None

            if act == "park":
                outcome = _park_window(hwnd_i)
            elif act == "unpark":
                outcome = _unpark_window(hwnd_i)
            elif act == "read_text":
                outcome = _read_window_text_fast(hwnd_i)
            elif act in ("select_all", "undo", "clear", "copy", "paste"):
                edit_children = [
                    c for c in _enum_children(hwnd_i)
                    if any(k in _class_name(c).lower() for k in ("edit", "richedit", "scintilla"))
                ]
                target = edit_children[0] if edit_children else hwnd_i
                if act == "select_all":
                    user32.SendMessageW(target, EM_SETSEL, 0, -1)
                    outcome = {"ok": True, "success": True, "channel": "win32_em_setsel", "target_hwnd": target}
                elif act == "undo":
                    user32.SendMessageW(target, WM_UNDO, 0, 0)
                    outcome = {"ok": True, "success": True, "channel": "win32_wm_undo", "target_hwnd": target}
                elif act == "clear":
                    user32.SendMessageW(target, EM_SETSEL, 0, -1)
                    empty = ctypes.create_unicode_buffer("")
                    user32.SendMessageW(target, EM_REPLACESEL, 1, ctypes.addressof(empty))
                    outcome = {"ok": True, "success": True, "channel": "win32_clear", "target_hwnd": target}
                elif act == "copy":
                    user32.SendMessageW(target, WM_COPY, 0, 0)
                    outcome = {"ok": True, "success": True, "channel": "win32_wm_copy", "target_hwnd": target}
                elif act == "paste":
                    user32.SendMessageW(target, WM_PASTE, 0, 0)
                    outcome = {"ok": True, "success": True, "channel": "win32_wm_paste", "target_hwnd": target}

            # v1.5.2: Resolve Set-of-Mark `mark_id` or external `visual_query` to client coordinates
            if mark_id is not None:
                from computer_mcp import grounding

                mark = grounding.resolve_mark(frame_id, int(mark_id))
                if not mark:
                    outcome = {
                        "ok": False,
                        "code": "stale_element",
                        "error": f"SoM mark_id={mark_id} not found for frame_id={frame_id!r}; call bg_look(mode='som') again",
                    }
                else:
                    x, y = float(mark["client_center"][0]), float(mark["client_center"][1])
                    frame_id = None
                    grounding_meta = {"method": "som_mark", "mark_id": int(mark_id), "label": mark.get("label", "")}
            elif visual_query and x is None and y is None:
                from computer_mcp import grounding

                shot = capture_window_offscreen(hwnd_i, scale=1.0, fmt="jpeg", include_image=True, publish_preview=False)
                if not shot.get("ok"):
                    outcome = shot
                else:
                    raw_img = base64.b64decode(shot["image_base64"])
                    sz = shot["image_size"]
                    located = grounding.locate_visual(
                        raw_img,
                        str(visual_query),
                        width=int(sz["w"]),
                        height=int(sz["h"]),
                        mime=shot.get("mime_type", "image/jpeg"),
                        provider=grounder_provider,
                    )
                    if not located.get("ok"):
                        outcome = located
                    else:
                        wrect = shot["window_rect"]
                        spt = wt.POINT(int(wrect["x"]) + int(located["x"]), int(wrect["y"]) + int(located["y"]))
                        user32.ScreenToClient(hwnd_i, ctypes.byref(spt))
                        x, y = float(spt.x), float(spt.y)
                        frame_id = None
                        grounding_meta = {
                            "method": "visual_grounder",
                            "provider": located.get("provider"),
                            "confidence": located.get("confidence"),
                            "query": str(visual_query),
                        }

            # Tier 1: UIA focus-safe semantic patterns when control name is given
            if outcome is None and name and act in ("invoke", "set_value", "toggle", "select", "click", "type"):
                outcome = _try_uia_action(
                    hwnd_i,
                    act,
                    name=name,
                    value=text,
                    exact=exact,
                    index=index,
                )
                if outcome is not None and (outcome.get("ok") or act in ("invoke", "set_value", "toggle", "select")):
                    pass
                else:
                    outcome = None

            # Tier 2: RichEdit TOM direct write for type
            if outcome is None and act == "type":
                if text is None:
                    return {"ok": False, "code": "invalid_argument", "error": "type requires text"}
                tom_res = _try_richedit_tom_type(hwnd_i, str(text), replace=replace)
                if tom_res is not None:
                    outcome = tom_res

            # Tier 3: Direct Win32 window messages
            if outcome is None:
                if act in ("click", "double_click", "right_click"):
                    cx, cy = _resolve_client_coords(hwnd_i, x, y, frame_id=frame_id)
                    target, lx, ly = _resolve_child_at(hwnd_i, cx, cy)
                    bad_cls = _is_unsupported_raw_target(target)
                    if bad_cls:
                        outcome = {
                            "ok": False,
                            "code": "background_unavailable",
                            "error": f"Window class {bad_cls!r} does not accept raw background mouse messages",
                            "hint": "Use cdp_browser for Chromium/Electron apps or remote_seat for games/custom surfaces",
                        }
                    else:
                        cls = _class_name(target).lower()
                        lp = _lparam(lx, ly)
                        if act == "click" and cls == "button":
                            # Prefer WM_COMMAND(BN_CLICKED) on parent: fires button handler without
                            # Win32 Button's internal SetFocus activation on non-minimized windows.
                            ctrl_id = int(user32.GetDlgCtrlID(target) or 0)
                            parent = int(user32.GetParent(target) or 0)
                            if ctrl_id > 0 and parent > 0:
                                user32.PostMessageW(parent, WM_COMMAND, (BN_CLICKED << 16) | (ctrl_id & 0xFFFF), target)
                                channel = "win32_bn_clicked"
                            else:
                                user32.PostMessageW(target, BM_CLICK, 0, 0)
                                channel = "win32_bm_click"
                        elif act == "right_click":
                            user32.PostMessageW(target, WM_MOUSEMOVE, 0, lp)
                            user32.PostMessageW(target, WM_RBUTTONDOWN, MK_RBUTTON, lp)
                            user32.PostMessageW(target, WM_RBUTTONUP, 0, lp)
                            channel = "win32_postmessage"
                        elif act == "double_click":
                            user32.PostMessageW(target, WM_MOUSEMOVE, 0, lp)
                            user32.PostMessageW(target, WM_LBUTTONDOWN, MK_LBUTTON, lp)
                            user32.PostMessageW(target, WM_LBUTTONUP, 0, lp)
                            user32.PostMessageW(target, WM_LBUTTONDBLCLK, MK_LBUTTON, lp)
                            user32.PostMessageW(target, WM_LBUTTONUP, 0, lp)
                            channel = "win32_postmessage"
                        else:
                            user32.PostMessageW(target, WM_MOUSEMOVE, 0, lp)
                            user32.PostMessageW(target, WM_LBUTTONDOWN, MK_LBUTTON, lp)
                            user32.PostMessageW(target, WM_LBUTTONUP, 0, lp)
                            channel = "win32_postmessage"
                        cursor_hint = {"x": cx, "y": cy, "kind": "click"}
                        outcome = {
                            "ok": True,
                            "success": True,
                            "channel": channel,
                            "target_hwnd": target,
                            "client_pos": [cx, cy],
                            "local_pos": [lx, ly],
                        }
                elif act == "type":
                    text_str = str(text or "")
                    edit_children = [
                        c for c in _enum_children(hwnd_i)
                        if any(k in _class_name(c).lower() for k in ("edit", "scintilla"))
                    ]
                    target = edit_children[0] if edit_children else hwnd_i
                    bad_cls = _is_unsupported_raw_target(target)
                    if bad_cls:
                        outcome = {
                            "ok": False,
                            "code": "background_unavailable",
                            "error": f"Window class {bad_cls!r} ignores background WM_CHAR typing",
                            "hint": "Use cdp_browser for Chromium/Electron apps or remote_seat for isolated execution",
                        }
                    else:
                        cls = _class_name(target).lower()
                        if "edit" in cls:
                            if replace:
                                user32.SendMessageW(target, EM_SETSEL, 0, -1)
                            buf = ctypes.create_unicode_buffer(text_str)
                            user32.SendMessageW(target, EM_REPLACESEL, 1, ctypes.addressof(buf))
                            channel = "win32_em_replacesel"
                        else:
                            for ch in text_str:
                                user32.PostMessageW(target, WM_CHAR, ord(ch), 0)
                            channel = "win32_wm_char"
                        cursor_hint = {"kind": "type", "text_len": len(text_str)}
                        outcome = {
                            "ok": True,
                            "success": True,
                            "channel": channel,
                            "target_hwnd": target,
                            "chars": len(text_str),
                        }
                elif act == "key_press":
                    vk = _vk_from_name(key or "")
                    if vk is None:
                        outcome = {"ok": False, "code": "invalid_argument", "error": f"Unsupported key: {key!r}"}
                    else:
                        bad_cls = _is_unsupported_raw_target(hwnd_i)
                        if bad_cls:
                            outcome = {
                                "ok": False,
                                "code": "background_unavailable",
                                "error": f"Window class {bad_cls!r} ignores background WM_KEYDOWN",
                            }
                        else:
                            user32.PostMessageW(hwnd_i, WM_KEYDOWN, vk, 0)
                            user32.PostMessageW(hwnd_i, WM_KEYUP, vk, 0)
                            outcome = {"ok": True, "success": True, "channel": "win32_wm_key", "vk": vk, "key": key}
                elif act == "scroll":
                    cx, cy = _resolve_client_coords(hwnd_i, x, y, frame_id=frame_id)
                    target, _lx, _ly = _resolve_child_at(hwnd_i, cx, cy)
                    spt = wt.POINT(cx, cy)
                    user32.ClientToScreen(hwnd_i, ctypes.byref(spt))
                    lp = _lparam(spt.x, spt.y)
                    if dy:
                        delta = int(max(-100, min(100, int(dy))) * WHEEL_DELTA)
                        user32.PostMessageW(target, WM_MOUSEWHEEL, (delta & 0xFFFF) << 16, lp)
                    if dx:
                        delta_x = int(max(-100, min(100, int(dx))) * WHEEL_DELTA)
                        user32.PostMessageW(target, WM_MOUSEHWHEEL, (delta_x & 0xFFFF) << 16, lp)
                    cursor_hint = {"x": cx, "y": cy, "kind": "scroll"}
                    outcome = {"ok": True, "success": True, "channel": "win32_wheel", "target_hwnd": target, "dx": dx, "dy": dy}
                else:
                    outcome = {"ok": False, "code": "invalid_argument", "error": f"Unsupported bg_act action: {act!r}"}

            if act in ("park", "unpark"):
                no_raise = {"enabled": True, "skipped": True, "reason": f"intentional_{act}"}
            else:
                # Synchronize with target message queue via WM_NULL barrier so any
                # self-activation triggered by PostMessage is caught by focus_guard.enforce().
                try:
                    res_out = ctypes.c_size_t(0)
                    user32.SendMessageTimeoutW(hwnd_i, WM_NULL, 0, 0, SMTO_ABORTIFHUNG, 60, ctypes.byref(res_out))
                except Exception:
                    pass
                no_raise = focus_guard.enforce(hwnd_i, snap, pid=pid)
            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
            result: dict[str, Any] = dict(outcome or {"ok": False, "error": "No action executed"})
            result.update(
                backend="bg_window",
                action=f"bg_{act}",
                hwnd=hwnd_i,
                title=title,
                intent=intent,
                no_raise=no_raise,
                native_guard=cbt_guard.to_dict(),
                dpi=get_window_dpi_scale(hwnd_i),
                elapsed_ms=elapsed_ms,
            )
            if grounding_meta:
                result["grounding"] = grounding_meta

            if (capture_after or verify_change) and result.get("ok") and act not in ("read_text", "park", "unpark"):
                time.sleep(0.03)
                shot = capture_window_offscreen(hwnd_i, include_image=False, publish_preview=True)
                result["capture"] = {
                    k: shot.get(k)
                    for k in ("ok", "frame_id", "diff_pct", "changed", "non_black_ratio", "black_frame_detected")
                }
                if verify_change:
                    from computer_mcp.backends import causality

                    sig = f"bg:{hwnd_i}:{act}:{name or mark_id or f'{x},{y}'}"
                    loop_info = causality.tracker().record(sig, changed=shot.get("changed"))
                    result["visual_changed"] = shot.get("changed")
                    result.update(loop_info)
                    if shot.get("changed") is True:
                        result["verified"] = True
                        result["verification"] = "verified_success"

            try:
                from computer_mcp import live_preview

                live_preview.record_event(
                    backend="bg_window",
                    action=act,
                    hwnd=hwnd_i,
                    title=title,
                    intent=intent,
                    cursor=cursor_hint,
                    outcome="ok" if result.get("ok") else str(result.get("code") or "failed"),
                    elapsed_ms=elapsed_ms,
                )
            except Exception:
                pass

            return result
    except locks.WindowLockError as exc:
        return {"ok": False, "code": "window_locked", "error": str(exc)}


def look_window(
    hwnd: int,
    *,
    mode: str = "auto",
    max_nodes: int = 60,
    include_image: bool = False,
) -> dict[str, Any]:
    """Low-cost focus-safe background window observation (UIA text -> OCR -> offscreen image)."""
    if not IS_WINDOWS or user32 is None:
        return {"ok": False, "code": "background_unavailable", "error": "bg_look requires Windows"}
    hwnd_i = int(hwnd or 0)
    if hwnd_i <= 0 or not user32.IsWindow(hwnd_i):
        return {"ok": False, "code": "no_target", "error": f"Invalid window handle: {hwnd_i}"}

    started = time.perf_counter()
    chosen_mode = str(mode or "auto").strip().lower()
    title = _window_title(hwnd_i)
    cls = _class_name(hwnd_i)
    controls: list[dict[str, Any]] = []
    was_iconic = bool(user32.IsIconic(hwnd_i))
    if was_iconic:
        user32.ShowWindow(hwnd_i, focus_guard.SW_SHOWNOACTIVATE)
        time.sleep(0.03)

    try:
        return _look_window_body(
            hwnd_i,
            chosen_mode=chosen_mode,
            title=title,
            cls=cls,
            max_nodes=max_nodes,
            include_image=include_image,
            started=started,
        )
    finally:
        if was_iconic:
            try:
                if not user32.IsIconic(hwnd_i):
                    user32.ShowWindow(hwnd_i, focus_guard.SW_MINIMIZE)
            except Exception:
                pass


def _look_window_body(
    hwnd_i: int,
    *,
    chosen_mode: str,
    title: str,
    cls: str,
    max_nodes: int,
    include_image: bool,
    started: float,
) -> dict[str, Any]:
    controls: list[dict[str, Any]] = []

    if chosen_mode in ("auto", "uia", "som"):
        try:
            import uiautomation as auto

            root = auto.ControlFromHandle(hwnd_i)
            if root is not None:
                budget = max(5, min(200, int(max_nodes)))

                def _collect(ctrl, depth: int = 0) -> None:
                    if depth > 6 or len(controls) >= budget:
                        return
                    try:
                        cname = (ctrl.Name or "").strip()
                        ctype = str(getattr(ctrl, "ControlTypeName", "") or "")
                    except Exception:
                        cname, ctype = "", ""
                    if cname or ctype in ("EditControl", "ButtonControl", "DocumentControl", "ListItemControl"):
                        val = None
                        try:
                            vp = ctrl.GetValuePattern()
                            if vp is not None:
                                v = vp.Value
                                if isinstance(v, str):
                                    val = v[:200]
                        except Exception:
                            pass
                        rect = None
                        try:
                            r = ctrl.BoundingRectangle
                            rect = [int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top)]
                        except Exception:
                            pass
                        controls.append({
                            "index": len(controls),
                            "name": cname[:120],
                            "type": ctype,
                            "value": val,
                            "rect": rect,
                        })
                    try:
                        child = ctrl.GetFirstChildControl()
                        while child is not None and len(controls) < budget:
                            _collect(child, depth + 1)
                            child = child.GetNextSiblingControl()
                    except Exception:
                        return

                _collect(root)
        except Exception:
            pass

    if chosen_mode == "uia" or (chosen_mode == "auto" and len(controls) >= 3 and not include_image):
        return {
            "ok": True,
            "success": True,
            "backend": "bg_window",
            "action": "bg_look",
            "strategy": "uia_tree",
            "hwnd": hwnd_i,
            "title": title,
            "class_name": cls,
            "control_count": len(controls),
            "controls": controls,
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
        }

    ocr_lines: list[dict[str, Any]] = []
    if chosen_mode in ("auto", "ocr", "som"):
        try:
            from computer_mcp import ocr_ext

            ocr_res = ocr_ext.ocr_read(hwnd=hwnd_i, max_lines=60)
            if isinstance(ocr_res, dict) and ocr_res.get("ok"):
                ocr_lines = list(ocr_res.get("lines") or [])
        except Exception:
            ocr_lines = []

    if chosen_mode == "ocr" or (chosen_mode == "auto" and len(ocr_lines) >= 2 and not include_image):
        return {
            "ok": True,
            "success": True,
            "backend": "bg_window",
            "action": "bg_look",
            "strategy": "uia+ocr" if controls else "ocr",
            "hwnd": hwnd_i,
            "title": title,
            "class_name": cls,
            "control_count": len(controls),
            "controls": controls[:20],
            "ocr_count": len(ocr_lines),
            "ocr_lines": ocr_lines[:40],
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
        }

    if chosen_mode == "som":
        from computer_mcp import grounding

        raw_shot = capture_window_offscreen(hwnd_i, scale=1.0, fmt="png", include_image=True, publish_preview=False)
        if not raw_shot.get("ok"):
            return raw_shot
        raw_img = Image.open(BytesIO(base64.b64decode(raw_shot["image_base64"])))
        wrect = raw_shot["window_rect"]
        origin_pt = wt.POINT(0, 0)
        user32.ClientToScreen(hwnd_i, ctypes.byref(origin_pt))
        som = grounding.build_som(
            raw_img,
            frame_id=raw_shot["frame_id"],
            window_rect=(wrect["x"], wrect["y"], wrect["w"], wrect["h"]),
            client_origin=(int(origin_pt.x), int(origin_pt.y)),
            uia_controls=controls,
            ocr_lines=ocr_lines,
            max_marks=min(64, max(8, int(max_nodes))),
            scale=0.75,
        )
        try:
            from computer_mcp import live_preview

            live_preview.publish_frame(
                som["image_bytes"],
                mime=som["mime_type"],
                backend="bg_window",
                title=f"{title} [SoM {som['mark_count']}]",
                hwnd=hwnd_i,
                width=som["image_size"]["w"],
                height=som["image_size"]["h"],
            )
        except Exception:
            pass
        return {
            "ok": True,
            "success": True,
            "backend": "bg_window",
            "action": "bg_look",
            "strategy": "som",
            "hwnd": hwnd_i,
            "title": title,
            "class_name": cls,
            "frame_id": som["frame_id"],
            "mark_count": som["mark_count"],
            "marks": som["marks"],
            "image_base64": som["image_base64"],
            "mime_type": som["mime_type"],
            "format": som["format"],
            "image_size": som["image_size"],
            "size_bytes": som["size_bytes"],
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
        }

    shot = capture_window_offscreen(hwnd_i, scale=0.6, include_image=True, publish_preview=True)
    if not shot.get("ok"):
        return shot
    shot.update(
        action="bg_look",
        strategy="offscreen_image",
        control_count=len(controls),
        controls=controls[:20],
        ocr_count=len(ocr_lines),
        ocr_lines=ocr_lines[:20],
        elapsed_ms=round((time.perf_counter() - started) * 1000.0, 2),
    )
    return shot
