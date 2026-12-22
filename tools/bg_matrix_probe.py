"""Real-machine background application compatibility matrix probe (v1.5.2).

Exercises real Windows background scenarios without stealing foreground focus or
moving the physical cursor:
  1. Native Win32 minimized window (bg_capture + bg_look[uia & som] + bg_act mark_id/type/click)
  2. Real headless Chromium/Edge via CDP v2:
       - Persistent profile launch + discover
       - Open Shadow DOM + same-origin iframe piercing
       - Compact `snapshot` refs (`e1`...) + ref click/type + eval + capture
  3. Persistent bg_worker multi-step loop + Live Preview v3 Handoff & Control Center API
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import subprocess
import threading
import time
from urllib import parse as urlparse, request as urlrequest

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


def probe_native_win32_and_som() -> dict:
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
        som = bg_window.look_window(st["hwnd"], mode="som")
        apply_mark = next((m for m in (som.get("marks") or []) if "Apply" in str(m.get("label") or "")), None)
        parked = bg_window.execute_action(action="park", hwnd=st["hwnd"], intent="Park offscreen")
        typed = bg_window.execute_action(action="type", hwnd=st["hwnd"], text="Matrix 1.5.3 OK", intent="Matrix type")
        read_res = bg_window.execute_action(action="read_text", hwnd=st["hwnd"], intent="Fast read_text")
        if apply_mark:
            clicked = bg_window.execute_action(
                action="click",
                hwnd=st["hwnd"],
                frame_id=som.get("frame_id"),
                mark_id=apply_mark["id"],
                intent="Matrix SoM click",
            )
        else:
            clicked = bg_window.execute_action(action="click", hwnd=st["hwnd"], x=60, y=90, intent="Matrix click")
        unparked = bg_window.execute_action(action="unpark", hwnd=st["hwnd"], intent="Restore parked window")
        time.sleep(0.08)
        fg1, cur1 = _fg(), _cursor()
        txt = _get_text(st["edit"])
        return {
            "case": "Native Win32 + Offline SoM + Park + read_text",
            "ok": bool(
                som.get("ok") and som.get("mark_count", 0) >= 2
                and parked.get("ok") and unparked.get("ok")
                and typed.get("ok") and clicked.get("ok")
                and read_res.get("ok") and read_res.get("text") == "Matrix 1.5.3 OK"
                and txt == "Matrix 1.5.3 OK" and st["clicks"] == 1 and fg0 == fg1
            ),
            "som_marks": som.get("mark_count"),
            "used_som_mark": bool(apply_mark),
            "read_text_channel": read_res.get("channel"),
            "dpi": typed.get("dpi"),
            "type_channel": typed.get("channel"),
            "click_channel": clicked.get("channel"),
            "foreground_unchanged": fg0 == fg1,
            "cursor_unchanged": cur0 == cur1,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    finally:
        user32.PostMessageW(st["hwnd"], WM_CLOSE, 0, 0)
        t.join(timeout=2.0)


def probe_cdp_shadow_and_iframe() -> dict:
    fg0, cur0 = _fg(), _cursor()
    t0 = time.perf_counter()
    import tempfile
    from pathlib import Path

    html = (
        '<!doctype html><title>ShadowIframe</title>'
        '<div id="host"></div>'
        '<input id="up" type="file">'
        '<iframe id="fr" style="border:0;width:260px;height:80px" '
        'srcdoc="<button id=ib onclick=this.textContent=12345>IframeBtn</button>"></iframe>'
        '<script>'
        'const sh = document.getElementById("host").attachShadow({mode:"open"});'
        'sh.innerHTML = "<input id=sq><button id=sb>ShadowGo</button>";'
        'sh.getElementById("sb").onclick = () => { document.title = "SHADOW:" + sh.getElementById("sq").value; };'
        '</script>'
    )
    launched = cdp_backend.launch_browser_cdp(
        browser="auto",
        profile="matrix-probe-153",
        headless=True,
        url="data:text/html;charset=utf-8," + urlparse.quote(html),
        timeout=12.0,
    )
    if not launched.get("ok"):
        return {"case": "CDP v2 Shadow DOM + iframe + silent upload", "ok": False, "error": launched.get("error")}
    pid = launched.get("pid")
    port = launched["port"]
    try:
        with tempfile.TemporaryDirectory() as td:
            up_file = Path(td) / "silent_upload.txt"
            up_file.write_text("Icon Control 1.5.3 silent upload", encoding="utf-8")

            wf = cdp_backend.execute(action="wait_for", port=port, selector="#ib", timeout=5.0)
            snap = cdp_backend.execute(action="snapshot", port=port)
            elems = snap.get("elements") or []
            shadow_input = next((e for e in elems if e.get("tag") == "input" and e.get("in_shadow")), None)
            shadow_btn = next((e for e in elems if "ShadowGo" in str(e.get("name") or "") and e.get("in_shadow")), None)
            iframe_btn = next((e for e in elems if "IframeBtn" in str(e.get("name") or "") and e.get("in_iframe")), None)

            tp = cdp_backend.execute(action="type", port=port, ref=shadow_input["ref"], text="IC153") if shadow_input else {"ok": False}
            ck1 = cdp_backend.execute(action="click", port=port, ref=shadow_btn["ref"], verify_change=True) if shadow_btn else {"ok": False}
            ck2 = cdp_backend.execute(action="click", port=port, ref=iframe_btn["ref"]) if iframe_btn else {"ok": False}
            up = cdp_backend.execute(action="upload_file", port=port, selector="#up", files=[str(up_file)])
            dl = cdp_backend.execute(action="downloads", port=port, download_dir=td)
            ev = cdp_backend.execute(action="eval", port=port, expression="document.title")
            iframe_readback = cdp_backend.execute(action="query", port=port, selector="#ib")
            ib_text = ((iframe_readback.get("elements") or [{}])[0]).get("text")
            cap = cdp_backend.execute(action="capture", port=port, include_image=False)
            fg1, cur1 = _fg(), _cursor()
            return {
                "case": f"CDP {launched.get('browser')} (Shadow DOM + iframe + silent upload + causality)",
                "ok": bool(
                    wf.get("ok") and snap.get("ok") and tp.get("ok")
                    and ck1.get("ok") and ck1.get("dom_changed") is True
                    and ck2.get("ok") and up.get("ok") and up.get("attached_names") == ["silent_upload.txt"]
                    and dl.get("ok") and ev.get("value") == "SHADOW:IC153" and ib_text == "12345"
                    and cap.get("ok") and fg0 == fg1
                ),
                "snapshot_count": snap.get("count"),
                "title_after": ev.get("value"),
                "iframe_button_after": ib_text,
                "uploaded_files": up.get("attached_names"),
                "dom_changed": ck1.get("dom_changed"),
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


def probe_worker_and_dashboard_v3() -> dict:
    t0 = time.perf_counter()
    prev = live_preview.start()
    try:
        w = worker.worker()
        w.reset()
        r1 = w.run("state['n'] = 10\nresult = state['n'] + 5")
        r2 = w.run("result = state['n'] * 3")
        live_preview.request_handoff(reason="Matrix handoff", backend="cdp_browser")
        blocked = bg_window.execute_action(action="click", hwnd=1, x=0, y=0)
        base, token = prev["preview_url"].split("#", 1)
        headers = {"Authorization": f"Bearer {token}"}
        req_done = urlrequest.Request(base + "handoff-complete", data=b"", method="POST", headers=headers)
        with urlrequest.urlopen(req_done, timeout=2) as resp:
            resumed = json.loads(resp.read().decode("utf-8"))
        req_cfg = urlrequest.Request(base + "config-snippet?client=codex", headers=headers)
        with urlrequest.urlopen(req_cfg, timeout=2) as resp:
            cfg = json.loads(resp.read().decode("utf-8"))
        return {
            "case": "bg_worker + Live Preview v3 Handoff & Config API",
            "ok": bool(r1.get("result") == 15 and r2.get("result") == 30 and blocked.get("paused") is True and resumed.get("paused") is False and cfg.get("ok")),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    finally:
        live_preview.stop()


def main() -> int:
    rows = [
        probe_native_win32_and_som(),
        probe_cdp_shadow_and_iframe(),
        probe_worker_and_dashboard_v3(),
    ]
    all_ok = all(r.get("ok") for r in rows)
    print(json.dumps({"ok": all_ok, "results": rows}, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
