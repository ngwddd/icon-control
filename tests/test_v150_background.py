"""v1.50 Round-1 tests: background-first engine, static focus-safety gate,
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
from computer_mcp import backends, live_preview, locks, result_outcome, tool_manifest, tool_registry
from computer_mcp.backends import bg_window, focus_guard, remote_seat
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


def _run(name: str, **arguments):
    return dispatch(
        name,
        arguments,
        computer_state=ComputerState(),
        mouse_controller=MouseController(),
        keyboard_controller=KeyboardController(),
    )


class StaticFocusSafetyGateTests(unittest.TestCase):
    """Hard AST gate: background modules must never call foreground-hijacking APIs."""

    def test_background_modules_never_reference_foreground_hijack_apis(self):
        for rel in ("_patched/backends/bg_window.py", "_patched/backends/focus_guard.py"):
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
        for name in ("bg_status", "bg_preview", "bg_capture", "bg_act", "seat_call"):
            self.assertIsNotNone(tool_registry.get(name), f"Missing tool: {name}")
        self.assertEqual(len(tool_registry.all_tools()), 102)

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


if __name__ == "__main__":
    unittest.main()
