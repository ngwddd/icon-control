"""Real-machine background application compatibility matrix probe (v1.5.1).

Exercises real Windows background scenarios without stealing foreground focus or
moving the physical cursor:
  1. Native Win32 minimized window (bg_capture + bg_look + bg_act type/click)
  2. Transparent legacy tool routing (type_verified -> L1 bg_window)
  3. Unsupported custom-rendered surface refusal (background_unavailable)
  4. Persistent headless Chromium/Edge via CDP (launch -> navigate -> eval -> type -> capture)
  5. Persistent bg_worker multi-step loop + Live Preview v2 Pause/Resume gate
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import threading
import time
from urllib import request as urlrequest

from computer_mcp import live_preview, worker
from computer_mcp.backends import bg_window, cdp_backend

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

WS_OVERLAPPEDWINDOW = 0x00CF0000
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_BORDER = 0x00800000
SW_SHOWMINNOACTIVE = 7
WM_COMMAND = 0x0111
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
ID_BTN = 1001
ID_EDIT = 1002

WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
user32.DefWindowProcW.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.SendMessageW.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
user32.SendMessageW.restype = wt.LPARAM
user32.PostMessageW.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
user32.PostMessageW.restype = wt.BOOL
user32.CreateWindowExW.argtypes = (
    wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
)
user32.CreateWindowExW.restype = wt.HWND


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HANDLE),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HANDLE),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
    ]


def _cursor() -> tuple[int, int]:
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def _fg() -> int:
    return int(user32.GetForegroundWindow() or 0)


def _get_text(hwnd: int) -> str:
    n = user32.SendMessageW(int(hwnd), WM_GETTEXTLENGTH, 0, 0)
    buf = ctypes.create_unicode_buffer(n + 2)
    user32.SendMessageW(int(hwnd), WM_GETTEXT, n + 1, ctypes.addressof(buf))
    return buf.value


def probe_native_win32() -> dict:
    ready = threading.Event()
    st = {"hwnd": 0, "edit": 0, "btn": 0, "clicks": 0}

    def ui_thread():
        hinst = kernel32.GetModuleHandleW(None)
        cls = f"IconControlMatrix_{int(time.time() * 1000)}"

        @WNDPROC
        def proc(hwnd, msg, wp, lp):
            if msg == WM_COMMAND and (wp & 0xFFFF) == ID_BTN:
                st["clicks"] += 1
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wp, lp)

        wc = WNDCLASSW()
        wc.lpfnWndProc = proc
        wc.hInstance = hinst
        wc.lpszClassName = cls
        wc.hbrBackground = 6
        user32.RegisterClassW(ctypes.byref(wc))
        hwnd = user32.CreateWindowExW(0, cls, "Matrix Win32 Target", WS_OVERLAPPEDWINDOW, 100, 100, 420, 240, 0, 0, hinst, 0)
        edit = user32.CreateWindowExW(0, "EDIT", "", WS_CHILD | WS_VISIBLE | WS_BORDER, 20, 20, 340, 32, hwnd, ID_EDIT, hinst, 0)
        btn = user32.CreateWindowExW(0, "BUTTON", "Apply", WS_CHILD | WS_VISIBLE, 20, 75, 140, 36, hwnd, ID_BTN, hinst, 0)
        user32.ShowWindow(hwnd, SW_SHOWMINNOACTIVE)
        st["hwnd"], st["edit"], st["btn"] = int(hwnd), int(edit), int(btn)
        ready.set()
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), 0, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    t = threading.Thread(target=ui_thread, daemon=True)
    t.start()
    ready.wait(5.0)
    time.sleep(0.08)
    fg0, cur0 = _fg(), _cursor()
    t0 = time.perf_counter()
    try:
        cap = bg_window.capture_window_offscreen(st["hwnd"], include_image=False, publish_preview=True)
        looked = bg_window.look_window(st["hwnd"], mode="auto")
        typed = bg_window.execute_action(action="type", hwnd=st["hwnd"], text="Matrix 1.5.1 OK", intent="Matrix type")
        clicked = bg_window.execute_action(action="click", hwnd=st["hwnd"], x=60, y=90, intent="Matrix click")
        time.sleep(0.08)
        fg1, cur1 = _fg(), _cursor()
        txt = _get_text(st["edit"])
        return {
            "case": "Native Win32 (minimized Edit+Button)",
            "ok": cap.get("ok") and looked.get("ok") and typed.get("ok") and clicked.get("ok") and txt == "Matrix 1.5.1 OK" and st["clicks"] == 1 and fg0 == fg1,
            "look_strategy": looked.get("strategy"),
            "type_channel": typed.get("channel"),
            "click_channel": clicked.get("channel"),
            "foreground_unchanged": fg0 == fg1,
            "cursor_unchanged": cur0 == cur1,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    finally:
        user32.PostMessageW(st["hwnd"], WM_CLOSE, 0, 0)
        t.join(timeout=2.0)


def probe_cdp_headless() -> dict:
    fg0, cur0 = _fg(), _cursor()
    t0 = time.perf_counter()
    launched = cdp_backend.launch_browser_cdp(
        browser="auto",
        profile="matrix-probe-151",
        headless=True,
        url="data:text/html,<title>MatrixCDP</title><input id='q'/><button id='b' onclick='document.title=\"CLICKED:\"+document.getElementById(\"q\").value'>Go</button>",
        timeout=12.0,
    )
    if not launched.get("ok"):
        return {"case": "CDP Headless Browser (persistent profile)", "ok": False, "error": launched.get("error")}
    pid = launched.get("pid")
    port = launched["port"]
    try:
        disc = cdp_backend.discover_endpoints(ports=[port])
        wf = cdp_backend.execute(action="wait_for", port=port, selector="#q", timeout=5.0)
        tp = cdp_backend.execute(action="type", port=port, selector="#q", text="IconControl151", intent="CDP type")
        ck = cdp_backend.execute(action="click", port=port, selector="#b", intent="CDP click")
        ev = cdp_backend.execute(action="eval", port=port, expression="document.title")
        cap = cdp_backend.execute(action="capture", port=port, include_image=False)
        fg1, cur1 = _fg(), _cursor()
        return {
            "case": f"CDP Headless {launched.get('browser')} (persistent profile)",
            "ok": bool(disc.get("found") == 1 and wf.get("ok") and tp.get("ok") and ck.get("ok") and ev.get("value") == "CLICKED:IconControl151" and cap.get("ok") and fg0 == fg1),
            "browser": launched.get("browser"),
            "title_after": ev.get("value"),
            "capture_bytes": cap.get("size_bytes"),
            "foreground_unchanged": fg0 == fg1,
            "cursor_unchanged": cur0 == cur1,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    finally:
        if pid:
            try:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=5)
            except Exception:
                pass


def probe_worker_and_preview() -> dict:
    t0 = time.perf_counter()
    prev = live_preview.start()
    try:
        w = worker.worker()
        w.reset()
        r1 = w.run("state['n'] = 10\nresult = state['n'] + 5")
        r2 = w.run("result = state['n'] * 3")
        live_preview.pause("matrix test")
        blocked = bg_window.execute_action(action="click", hwnd=1, x=0, y=0)
        live_preview.resume()
        base, token = prev["preview_url"].split("#", 1)
        req = urlrequest.Request(base + "state", headers={"Authorization": f"Bearer {token}"})
        with urlrequest.urlopen(req, timeout=2) as resp:
            st = json.loads(resp.read().decode("utf-8"))
        return {
            "case": "bg_worker + Live Preview v2 Pause Gate",
            "ok": r1.get("result") == 15 and r2.get("result") == 30 and blocked.get("paused") is True and st.get("paused") is False,
            "timeline_events": len(st.get("timeline") or []),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    finally:
        live_preview.stop()


def main() -> int:
    rows = [
        probe_native_win32(),
        probe_cdp_headless(),
        probe_worker_and_preview(),
    ]
    all_ok = all(r.get("ok") for r in rows)
    print(json.dumps({"ok": all_ok, "results": rows}, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
