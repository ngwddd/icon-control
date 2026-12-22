"""v1.5.0 Round-1 tests: background-first engine, static focus-safety gate,
window locks, No-Raise guard, live preview, and remote seat proxy."""
from __future__ import annotations

import ast
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch
from urllib import error as urlerror, request as urlrequest

from authority_fixture import AuthorityCase
from computer_mcp import backends, live_preview, locks, result_outcome, tool_manifest, tool_registry, worker
from computer_mcp.backends import bg_window, cdp_backend, focus_guard, remote_seat
from computer_mcp.input_guard import KeyboardController, MouseController
from computer_mcp.zones.dispatch import ComputerState, dispatch


ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_FOREGROUND_APIS = frozenset({
    "SetCursorPos",
    "SendInput",
    "keybd_event",
    "mouse_event",
    "SetForegroundWindow",
})


def _run(_tool: str, **arguments):
    return dispatch(
        _tool,
        arguments,
        computer_state=ComputerState(),
        mouse_controller=MouseController(),
        keyboard_controller=KeyboardController(),
    )


class StaticFocusSafetyGateTests(unittest.TestCase):
    """Hard AST gate: background modules must never call foreground-hijacking APIs."""

    def test_background_modules_never_reference_foreground_hijack_apis(self):
        for rel in (
            "_patched/backends/bg_window.py",
            "_patched/backends/focus_guard.py",
            "_patched/backends/cdp_backend.py",
        ):
            path = ROOT / rel
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            found = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id in FORBIDDEN_FOREGROUND_APIS:
                    found.add(node.id)
                elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_FOREGROUND_APIS:
                    found.add(node.attr)
            self.assertEqual(found, set(), f"{rel} referenced forbidden APIs: {found}")


class ManifestAndContractTests(unittest.TestCase):
    def test_v150_tools_are_registered_and_match_manifest(self):
        self.assertEqual(set(tool_manifest.validate_registry()), set(tool_registry.TOOLS))
        for name in ("bg_status", "bg_preview", "bg_capture", "bg_look", "bg_act", "seat_call", "cdp_act", "bg_worker"):
            self.assertIsNotNone(tool_registry.get(name), f"Missing tool: {name}")
        self.assertEqual(len(tool_registry.all_tools()), 105)

    def test_new_refusal_codes_normalize_to_refused(self):
        for code in ("background_unavailable", "focus_guard_refused", "seat_unavailable", "window_locked"):
            out = result_outcome.normalize({"ok": False, "code": code, "error": "blocked"}, "bg_act", {"action": "click"})
            self.assertEqual(out["outcome"], "refused")

    def test_backend_router_defaults_to_background_first(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ICON_CONTROL_BACKEND", None)
            self.assertEqual(backends.resolve_backend(), "bg_window")
            self.assertEqual(backends.resolve_backend(has_seat=True), "remote_seat")
            self.assertEqual(backends.resolve_backend("foreground"), "foreground")
        with self.assertRaises(ValueError):
            backends.resolve_backend("invalid_tier")


class WindowLockTests(unittest.TestCase):
    def test_mutual_exclusion_and_reclaim_expired_lock(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"ICON_CONTROL_LOCK_DIR": td}):
            with locks.window_lock(9999, agent="agent-a", timeout=0.5) as held:
                self.assertTrue(held.path.exists())
                with self.assertRaises(locks.WindowLockError):
                    with locks.window_lock(9999, agent="agent-b", timeout=0.15):
                        pass
            self.assertFalse(held.path.exists())

            # Simulate a dead PID lock file and verify automatic reclaim
            stale = Path(td) / "hwnd_7777.lock"
            stale.write_text(json.dumps({
                "key": "hwnd:7777",
                "agent": "dead-agent",
                "pid": 99999999,
                "host": "localhost",
                "token": "dead",
                "acquired_at": 1.0,
                "ttl": 5.0,
                "note": "",
            }), encoding="utf-8")
            with locks.window_lock(7777, agent="agent-c", timeout=0.5):
                active = locks.list_active_locks()
                self.assertTrue(any(item["key"] == "hwnd:7777" and item["agent"] == "agent-c" for item in active))


class NoRaiseGuardTests(unittest.TestCase):
    def test_enforce_re_minimizes_iconic_window(self):
        fake_u32 = MagicMock()
        fake_u32.IsWindow.return_value = True
        fake_u32.GetForegroundWindow.return_value = 100
        fake_u32.IsIconic.side_effect = [False, True]
        snap = focus_guard.FocusSnapshot(hwnd=200, foreground_hwnd=100, iconic=True, visible=True)
        with patch.object(focus_guard, "IS_WINDOWS", True), patch.object(focus_guard, "user32", fake_u32):
            audit = focus_guard.enforce(200, snap, timeout_s=0.05)
        self.assertTrue(audit["enabled"])
        self.assertIn("re_minimized", audit["actions"])
        fake_u32.ShowWindow.assert_called_with(200, focus_guard.SW_MINIMIZE)

    def test_enforce_hands_back_foreground_when_target_stole_it(self):
        fake_u32 = MagicMock()
        fake_u32.IsWindow.return_value = True
        fake_u32.GetForegroundWindow.side_effect = [200, 100]
        fake_u32.IsIconic.return_value = True
        fake_u32.GetWindowRect.return_value = True
        fake_u32.SetWindowPos.return_value = True
        snap = focus_guard.FocusSnapshot(hwnd=200, foreground_hwnd=100, iconic=False, visible=True)
        with patch.object(focus_guard, "IS_WINDOWS", True), patch.object(focus_guard, "user32", fake_u32):
            audit = focus_guard.enforce(200, snap, timeout_s=0.05)
        self.assertTrue(audit["stole_foreground"])
        self.assertIn("handed_back_foreground", audit["actions"])
        self.assertTrue(audit["foreground_preserved"])


class LivePreviewTests(unittest.TestCase):
    def tearDown(self):
        live_preview.stop()

    def test_preview_enforces_bearer_token_and_serves_frames(self):
        started = live_preview.start()
        self.assertTrue(started["running"])
        url = started["preview_url"]
        base, token = url.split("#", 1)

        live_preview.publish_frame(b"JPEGDATA", mime="image/jpeg", backend="bg_window", title="Notepad", hwnd=123, width=640, height=480)
        live_preview.record_event(backend="bg_window", action="click", hwnd=123, title="Notepad", intent="Test click", cursor={"x": 100, "y": 200, "kind": "click"})

        with self.assertRaises(urlerror.HTTPError) as ctx:
            urlrequest.urlopen(base + "state", timeout=2)
        self.assertEqual(ctx.exception.code, 401)

        req_state = urlrequest.Request(base + "state", headers={"Authorization": f"Bearer {token}"})
        with urlrequest.urlopen(req_state, timeout=2) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(meta["backend"], "bg_window")
        self.assertEqual(meta["intent"], "Test click")
        self.assertEqual(meta["cursor"]["x"], 100)

        req_frame = urlrequest.Request(base + "frame", headers={"Authorization": f"Bearer {token}"})
        with urlrequest.urlopen(req_frame, timeout=2) as resp:
            self.assertEqual(resp.read(), b"JPEGDATA")


class RemoteSeatProxyTests(unittest.TestCase):
    def setUp(self):
        self.token = "seat-secret-token"
        expected_token = self.token

        class _SeatHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                return

            def do_POST(self):  # noqa: N802
                if self.headers.get("Authorization") != f"Bearer {expected_token}":
                    self.send_response(401)
                    self.end_headers()
                    return
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                method = body.get("method")
                if method == "tools/list":
                    out = {"jsonrpc": "2.0", "id": body["id"], "result": {"tools": [{"name": "list_windows"}]}}
                elif method == "tools/call":
                    out = {
                        "jsonrpc": "2.0",
                        "id": body["id"],
                        "result": {"ok": True, "echo_tool": body["params"]["name"], "args": body["params"]["arguments"]},
                    }
                else:
                    out = {"jsonrpc": "2.0", "id": body["id"], "error": {"code": -32601, "message": "unknown"}}
                raw = json.dumps(out).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _SeatHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        self.thread.start()

    def tearDown(self):
        remote_seat.manager().disconnect()
        self.server.shutdown()
        self.server.server_close()

    def test_seat_connect_call_and_disconnect(self):
        mgr = remote_seat.manager()
        bad = mgr.connect(f"http://127.0.0.1:{self.port}", "wrong-token", kind="docker")
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["code"], "seat_unavailable")

        ok = mgr.connect(f"http://127.0.0.1:{self.port}", self.token, kind="vm", label="win11-vm")
        self.assertTrue(ok["ok"])
        self.assertTrue(mgr.status()["connected"])

        called = mgr.call_tool("list_windows", {"filter": "notepad"})
        self.assertTrue(called["ok"])
        self.assertEqual(called["remote_result"]["echo_tool"], "list_windows")

        disc = mgr.disconnect()
        self.assertTrue(disc["disconnected"])
        self.assertFalse(mgr.status()["connected"])


class DispatchIntegrationTests(AuthorityCase, unittest.TestCase):
    fixture_authorized = True

    def test_bg_status_and_bg_act_refusal_flow(self):
        st = _run("bg_status")["result"]
        self.assertTrue(st["ok"])
        self.assertIn("bg_window", st["backends"])
        self.assertIn("remote_seat", st["backends"])
        self.assertIn("child_session", st["backends"])

        # Simulate unsupported raw surface (e.g. Chromium RenderWidgetHost / game)
        with patch.object(bg_window, "IS_WINDOWS", True), \
                patch.object(bg_window, "user32") as fake_u32, \
                patch.object(bg_window, "_resolve_child_at", return_value=(555, 10, 10)), \
                patch.object(bg_window, "_class_name", return_value="Chrome_RenderWidgetHostHWND"), \
                patch.object(bg_window, "_window_title", return_value="Chrome"), \
                patch.object(focus_guard, "snapshot", return_value=focus_guard.FocusSnapshot(555, 111, False, True)), \
                patch.object(focus_guard, "enforce", return_value={"enabled": True, "foreground_preserved": True}):
            fake_u32.IsWindow.return_value = True
            fake_u32.IsHungAppWindow.return_value = False
            res = _run("bg_act", action="click", hwnd=555, x=10, y=10, intent="Click web canvas")["result"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "background_unavailable")
        self.assertEqual(res["outcome"], "refused")

    def test_bg_preview_dispatch_lifecycle(self):
        try:
            started = _run("bg_preview", action="start")["result"]
            self.assertTrue(started["running"])
            self.assertIn("http://127.0.0.1:", started["preview_url"])
        finally:
            stopped = _run("bg_preview", action="stop")["result"]
            self.assertFalse(stopped["running"])


class CdpBackendTests(unittest.TestCase):
    """End-to-end loopback RFC6455 WebSocket + HTTP CDP protocol tests."""

    def setUp(self):
        import base64
        import hashlib
        import socket
        import struct

        self.received_methods: list[str] = []
        self._stop = threading.Event()
        self.ws_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.ws_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ws_sock.bind(("127.0.0.1", 0))
        self.ws_sock.listen(5)
        self.ws_sock.settimeout(0.2)
        self.ws_port = self.ws_sock.getsockname()[1]

        def _send_ws(conn, text: str):
            data = text.encode("utf-8")
            hdr = bytearray([0x81])
            if len(data) < 126:
                hdr.append(len(data))
            else:
                hdr.append(126)
                hdr.extend(struct.pack("!H", len(data)))
            conn.sendall(bytes(hdr) + data)

        def _recv_exact(conn, n: int) -> bytes:
            buf = bytearray()
            while len(buf) < n:
                chunk = conn.recv(n - len(buf))
                if not chunk:
                    raise EOFError()
                buf.extend(chunk)
            return bytes(buf)

        def _ws_loop():
            while not self._stop.is_set():
                try:
                    conn, _ = self.ws_sock.accept()
                except TimeoutError:
                    continue
                except OSError:
                    break
                with conn:
                    raw = b""
                    while b"\r\n\r\n" not in raw:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        raw += chunk
                    key = ""
                    for line in raw.decode("iso-8859-1").split("\r\n"):
                        if line.lower().startswith("sec-websocket-key:"):
                            key = line.split(":", 1)[1].strip()
                    accept = base64.b64encode(
                        hashlib.sha1((key + cdp_backend._WS_GUID).encode("ascii")).digest()
                    ).decode("ascii")
                    conn.sendall(
                        f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode("ascii")
                    )
                    try:
                        while True:
                            b1, b2 = _recv_exact(conn, 2)
                            ln = b2 & 0x7F
                            if ln == 126:
                                ln = struct.unpack("!H", _recv_exact(conn, 2))[0]
                            mask = _recv_exact(conn, 4)
                            payload = bytes(b ^ mask[i & 3] for i, b in enumerate(_recv_exact(conn, ln)))
                            msg = json.loads(payload.decode("utf-8"))
                            method = msg["method"]
                            self.received_methods.append(method)
                            if method == "Runtime.evaluate":
                                res = {"result": {"value": {"x": 50, "y": 60}}}
                            elif method == "Page.captureScreenshot":
                                res = {"data": base64.b64encode(b"FAKEJPEG").decode("ascii")}
                            else:
                                res = {"frameId": "F1"}
                            _send_ws(conn, json.dumps({"id": msg["id"], "result": res}))
                    except Exception:
                        pass

        self.ws_thread = threading.Thread(target=_ws_loop, daemon=True)
        self.ws_thread.start()

        ws_port = self.ws_port

        class _JsonHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                return

            def do_GET(self):  # noqa: N802
                if self.path == "/json/list":
                    body = json.dumps([{
                        "id": "tab-1",
                        "type": "page",
                        "title": "Demo App",
                        "url": "https://example.local/app",
                        "webSocketDebuggerUrl": f"ws://127.0.0.1:{ws_port}/devtools/page/tab-1",
                    }]).encode("utf-8")
                else:
                    body = json.dumps({"Browser": "MockChrome/132"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.http_srv = ThreadingHTTPServer(("127.0.0.1", 0), _JsonHandler)
        self.http_port = self.http_srv.server_address[1]
        self.http_thread = threading.Thread(target=self.http_srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        self.http_thread.start()

    def tearDown(self):
        self._stop.set()
        self.ws_sock.close()
        self.http_srv.shutdown()
        self.http_srv.server_close()

    def test_cdp_rejects_non_loopback_host(self):
        res = cdp_backend.list_targets(host="192.168.1.99", port=9222)
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "background_unavailable")

    def test_cdp_targets_click_type_and_capture(self):
        targets = cdp_backend.execute(action="targets", port=self.http_port)
        self.assertTrue(targets["ok"])
        self.assertEqual(targets["count"], 1)

        clicked = cdp_backend.execute(action="click", port=self.http_port, selector="#go", intent="CDP bg click")
        self.assertTrue(clicked["ok"])
        self.assertIn("Input.dispatchMouseEvent", self.received_methods)

        typed = cdp_backend.execute(action="type", port=self.http_port, selector="#box", text="你好 CDP")
        self.assertTrue(typed["ok"])
        self.assertIn("Input.insertText", self.received_methods)

        cap = cdp_backend.execute(action="capture", port=self.http_port, include_image=True)
        self.assertTrue(cap["ok"])
        self.assertGreater(cap["size_bytes"], 0)


class PersistentWorkerTests(AuthorityCase, unittest.TestCase):
    fixture_authorized = True

    def setUp(self):
        super().setUp()
        worker.worker().reset()

    def test_worker_persists_state_and_rejects_unsafe_code(self):
        r1 = _run("bg_worker", action="run", code="state['count'] = 41\nprint('step1')\nresult = state['count'] + 1")["result"]
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["result"], 42)
        self.assertEqual(r1["logs"], ["step1"])

        r2 = _run("bg_worker", action="run", code="result = state['count'] * 2")["result"]
        self.assertTrue(r2["ok"])
        self.assertEqual(r2["result"], 82)

        for bad_code in (
            "import ctypes\nresult = 1",
            "import subprocess\nresult = 1",
            "x = ().__class__.__subclasses__()",
            "open('secret.txt')",
        ):
            bad = _run("bg_worker", action="run", code=bad_code)["result"]
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["code"], "invalid_argument")
            self.assertEqual(bad["outcome"], "refused")

    def test_worker_enforces_cooperative_timeout(self):
        res = _run("bg_worker", action="run", code="sleep(5)", timeout_s=0.5)["result"]
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "timeout")


class V151PolishTests(AuthorityCase, unittest.TestCase):
    fixture_authorized = True

    def tearDown(self):
        live_preview.stop()
        super().tearDown()

    def test_live_preview_v2_pause_gate_and_timeline(self):
        started = live_preview.start()
        base, token = started["preview_url"].split("#", 1)
        headers = {"Authorization": f"Bearer {token}"}

        # Pause via HTTP POST /pause
        req_pause = urlrequest.Request(base + "pause", data=b"", method="POST", headers=headers)
        with urlrequest.urlopen(req_pause, timeout=2) as resp:
            self.assertTrue(json.loads(resp.read().decode("utf-8"))["paused"])

        blocked_bg = bg_window.execute_action(action="click", hwnd=1234, x=1, y=1)
        self.assertFalse(blocked_bg["ok"])
        self.assertTrue(blocked_bg["paused"])
        self.assertEqual(blocked_bg["code"], "execution_cancelled")

        blocked_cdp = cdp_backend.execute(action="click", port=9222, x=1, y=1)
        self.assertFalse(blocked_cdp["ok"])
        self.assertTrue(blocked_cdp["paused"])

        # Resume via HTTP POST /resume
        req_resume = urlrequest.Request(base + "resume", data=b"", method="POST", headers=headers)
        with urlrequest.urlopen(req_resume, timeout=2) as resp:
            self.assertFalse(json.loads(resp.read().decode("utf-8"))["paused"])

        live_preview.record_event(backend="bg_window", action="click", hwnd=12, title="Demo", intent="hi", outcome="ok", elapsed_ms=3.5)
        req_state = urlrequest.Request(base + "state", headers=headers)
        with urlrequest.urlopen(req_state, timeout=2) as resp:
            st = json.loads(resp.read().decode("utf-8"))
        self.assertFalse(st["paused"])
        self.assertGreaterEqual(len(st["timeline"]), 1)
        self.assertEqual(st["timeline"][-1]["elapsed_ms"], 3.5)

    def test_native_cbt_guard_falls_back_gracefully_without_dll(self):
        with patch.object(focus_guard, "_find_native_guard_dll", return_value=None):
            with focus_guard.NativeCbtGuard(12345) as guard:
                self.assertFalse(guard.installed)
            self.assertEqual(guard.to_dict()["reason"], "dll_not_built_using_no_raise")

    def test_transparent_background_routing_for_legacy_tools(self):
        with patch.dict(os.environ, {"ICON_CONTROL_TRANSPARENT_BG": "1"}), \
                patch.object(bg_window, "execute_action", return_value={"ok": True, "success": True, "channel": "uia_invoke"}) as mock_bg:
            res = _run("ui_click", name="Save", hwnd=4242)["result"]
        mock_bg.assert_called_once()
        self.assertTrue(res["ok"])
        self.assertTrue(res["transparent_background"])

        with patch.dict(os.environ, {"ICON_CONTROL_TRANSPARENT_BG": "1"}), \
                patch.object(bg_window, "execute_action", return_value={"ok": True, "success": True, "verified": True, "channel": "richedit_tom"}) as mock_type:
            res2 = _run("type_verified", text="hello", hwnd=4242)["result"]
        mock_type.assert_called_once()
        self.assertTrue(res2["transparent_background"])
        self.assertEqual(res2["verification"], "verified_success")

    def test_cdp_discover_and_scroll_wait_for(self):
        # Reuse CdpBackendTests loopback server style via mock _http_json & CDPClient
        with patch.object(cdp_backend, "_http_json", side_effect=[
            {"Browser": "Edge/132"},
            [{"id": "t1", "type": "page", "title": "Home", "url": "https://example.local"}],
        ]):
            disc = cdp_backend.discover_endpoints(ports=[9222])
        self.assertTrue(disc["ok"])
        self.assertEqual(disc["found"], 1)
        self.assertEqual(disc["endpoints"][0]["port"], 9222)

        fake_client = MagicMock()
        fake_client.__enter__.return_value = fake_client
        fake_client.call.side_effect = [
            {},  # scroll mouseWheel
            {"result": {"value": True}},  # wait_for matched
        ]
        with patch.object(cdp_backend, "_resolve_target_ws", return_value=({"ws_url": "ws://127.0.0.1:9222/x", "title": "T", "url": "U"}, None)), \
                patch.object(cdp_backend, "CDPClient", return_value=fake_client):
            sc = cdp_backend.execute(action="scroll", dy=240, x=100, y=150)
            wf = cdp_backend.execute(action="wait_for", selector="#ready", timeout=1.0)
        self.assertTrue(sc["ok"])
        self.assertTrue(wf["ok"])
        self.assertTrue(wf["matched"])

    def test_bg_look_returns_compact_uia_without_image_when_sufficient(self):
        with patch.object(bg_window, "look_window", return_value={
            "ok": True, "success": True, "backend": "bg_window", "action": "bg_look",
            "strategy": "uia_tree", "hwnd": 77, "control_count": 5, "controls": [],
        }):
            res = _run("bg_look", hwnd=77)["result"]
        self.assertTrue(res["ok"])
        self.assertEqual(res["strategy"], "uia_tree")


if __name__ == "__main__":
    unittest.main()
