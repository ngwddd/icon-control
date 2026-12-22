"""v1.5.2 upgrade tests:
  - AST static zero-focus-hijack gate extended to grounding, app_channels, seat_orchestrator
  - Offline Set-of-Mark (SoM) generation, caching, mark_id resolution
  - Pluggable Visual Grounder response parsing (OpenAI compat, Gemini box_2d, UI-TARS point)
  - CDP v2 Shadow DOM / iframe deep selector JS, snapshot ref click/type, human handoff
  - Office COM channel (Excel / Word mocked COM)
  - Client auto-setup (JSON & Codex TOML idempotent write, backup, undo)
  - Seat orchestrator (named seats.json persistence, UTF-16LE WSL detection)
  - Live Preview v3 dashboard endpoints (/config-snippet, /handoff-complete, /emergency-stop)
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib import request as urlrequest

from PIL import Image

from authority_fixture import AuthorityCase
from computer_mcp import grounding, live_preview, setup_clients, tool_manifest, tool_registry
from computer_mcp.backends import app_channels, bg_window, cdp_backend, remote_seat, seat_orchestrator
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


class V152StaticGateTests(unittest.TestCase):
    def test_all_new_v152_modules_never_reference_foreground_hijack_apis(self):
        for rel in (
            "_patched/grounding.py",
            "_patched/backends/app_channels.py",
            "_patched/backends/seat_orchestrator.py",
            "_patched/setup_clients.py",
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

    def test_tool_count_stays_compact_at_105_and_matches_manifest(self):
        self.assertEqual(set(tool_manifest.validate_registry()), set(tool_registry.TOOLS))
        self.assertEqual(len(tool_registry.all_tools()), 105)


class GroundingAndSomTests(unittest.TestCase):
    def test_offline_som_builds_annotated_image_and_resolves_mark(self):
        img = Image.new("RGB", (400, 300), (240, 240, 240))
        uia = [
            {"name": "Submit", "type": "ButtonControl", "rect": [120, 180, 100, 36]},
            {"name": "Email", "type": "EditControl", "rect": [120, 120, 220, 30]},
        ]
        som = grounding.build_som(
            img,
            frame_id="bg-test-som",
            window_rect=(100, 100, 400, 300),
            client_origin=(108, 130),
            uia_controls=uia,
            scale=1.0,
        )
        self.assertGreaterEqual(som["mark_count"], 2)
        self.assertGreater(som["size_bytes"], 500)
        mark1 = grounding.resolve_mark("bg-test-som", 1)
        self.assertIsNotNone(mark1)
        self.assertEqual(mark1["label"], "Submit")
        # window center = (20+50, 80+18) = (70, 98); screen = (170, 198); client = (62, 68)
        self.assertEqual(mark1["client_center"], [62, 68])

    def test_parse_grounding_formats(self):
        # Gemini box_2d [ymin, xmin, ymax, xmax] normalized 0..1000
        g = grounding.parse_grounding_response('{"box_2d": [200, 400, 400, 600], "confidence": 0.92}', 1000, 500, gemini_box_order=True)
        self.assertEqual((g["x"], g["y"]), (500, 150))
        self.assertAlmostEqual(g["confidence"], 0.92)

        # OpenAI / Qwen JSON point
        o = grounding.parse_grounding_response('```json\n{"x": 250, "y": 500, "coord_space": "1000"}\n```', 800, 600)
        self.assertEqual((o["x"], o["y"]), (200, 300))

        # UI-TARS <point> format
        u = grounding.parse_grounding_response("click <point>500 500</point>", 800, 400)
        self.assertEqual((u["x"], u["y"]), (400, 200))

    def test_locate_visual_reports_honest_refusal_when_unconfigured(self):
        with patch.dict(os.environ, {}, clear=False):
            for k in ("ICON_CONTROL_GROUNDER_PROVIDER", "ICON_CONTROL_GROUNDER_URL", "GEMINI_API_KEY"):
                os.environ.pop(k, None)
            res = grounding.locate_visual(b"JPG", "red button", width=400, height=300)
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "background_unavailable")


class CdpV2AndHandoffTests(AuthorityCase, unittest.TestCase):
    fixture_authorized = True

    def tearDown(self):
        live_preview.stop()
        super().tearDown()

    def test_cdp_snapshot_caches_ref_and_click_uses_it(self):
        fake_client = MagicMock()
        fake_client.__enter__.return_value = fake_client
        fake_client.call.side_effect = [
            {"result": {"value": [
                {"ref": "e1", "tag": "button", "role": "button", "name": "Pay", "x": 120, "y": 240, "w": 80, "h": 30, "in_shadow": True, "in_iframe": False}
            ]}},
            {},  # mouseMoved
            {},  # mousePressed
            {},  # mouseReleased
        ]
        target = {"ws_url": "ws://127.0.0.1:9222/page/1", "title": "Checkout", "url": "https://shop.local"}
        with patch.object(cdp_backend, "_resolve_target_ws", return_value=(target, None)), \
                patch.object(cdp_backend, "CDPClient", return_value=fake_client):
            snap = cdp_backend.execute(action="snapshot")
            self.assertTrue(snap["ok"])
            self.assertEqual(snap["count"], 1)
            self.assertTrue(snap["elements"][0]["in_shadow"])

            clicked = cdp_backend.execute(action="click", ref="e1", intent="Click Pay button")
            self.assertTrue(clicked["ok"])
            self.assertEqual(clicked["ref"], "e1")
            self.assertEqual(clicked["pos"], [120.0, 240.0])

    def test_cdp_handoff_pauses_and_control_center_resumes(self):
        started = live_preview.start()
        base, token = started["preview_url"].split("#", 1)
        headers = {"Authorization": f"Bearer {token}"}

        ho = _run("cdp_act", action="handoff", reason="Scan QR code to log in", url="https://example.local/login")["result"]
        self.assertTrue(ho["ok"])
        self.assertTrue(ho["paused"])
        self.assertTrue(live_preview.is_paused())

        req_st = urlrequest.Request(base + "state", headers=headers)
        with urlrequest.urlopen(req_st, timeout=2) as resp:
            st = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(st["handoff"]["active"])
        self.assertIn("QR", st["handoff"]["reason"])

        req_done = urlrequest.Request(base + "handoff-complete", data=b"", method="POST", headers=headers)
        with urlrequest.urlopen(req_done, timeout=2) as resp:
            self.assertFalse(json.loads(resp.read().decode("utf-8"))["paused"])
        self.assertFalse(live_preview.is_paused())

        # Config snippet endpoint works for both JSON and Codex TOML
        req_cfg = urlrequest.Request(base + "config-snippet?client=codex", headers=headers)
        with urlrequest.urlopen(req_cfg, timeout=2) as resp:
            cfg = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(cfg["ok"])
        self.assertIn("[mcp_servers.icon-control]", cfg["snippet"])


class SetupClientsTests(unittest.TestCase):
    def test_json_and_codex_toml_setup_idempotent_backup_and_undo(self):
        with tempfile.TemporaryDirectory() as td:
            # 1. JSON client (Cursor) preserving existing MCP servers
            cursor_cfg = Path(td) / "mcp.json"
            cursor_cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "node"}}}), encoding="utf-8")

            dry = setup_clients.setup_client("cursor", dry_run=True, config_path=cursor_cfg)
            self.assertTrue(dry["ok"] and dry["dry_run"])

            applied = setup_clients.setup_client("cursor", backend="bg_window", config_path=cursor_cfg)
            self.assertTrue(applied["ok"])
            self.assertIsNotNone(applied["backup"])
            data = json.loads(cursor_cfg.read_text(encoding="utf-8"))
            self.assertIn("other", data["mcpServers"])
            self.assertEqual(data["mcpServers"]["icon-control"]["env"]["ICON_CONTROL_BACKEND"], "bg_window")

            undone = setup_clients.setup_client("cursor", undo=True, config_path=cursor_cfg)
            self.assertTrue(undone["ok"])
            restored = json.loads(cursor_cfg.read_text(encoding="utf-8"))
            self.assertNotIn("icon-control", restored["mcpServers"])

            # 2. TOML client (Codex CLI) idempotent update
            codex_cfg = Path(td) / "config.toml"
            codex_cfg.write_text('model = "gpt-5"\n', encoding="utf-8")
            r1 = setup_clients.setup_client("codex", backend="auto", config_path=codex_cfg)
            self.assertTrue(r1["ok"] and r1["format"] == "toml")
            r2 = setup_clients.setup_client("codex", backend="bg_window", config_path=codex_cfg)
            self.assertTrue(r2["ok"])
            toml_text = codex_cfg.read_text(encoding="utf-8")
            self.assertEqual(toml_text.count("[mcp_servers.icon-control]"), 1)
            self.assertIn('ICON_CONTROL_BACKEND = "bg_window"', toml_text)


class SeatOrchestratorAndOfficeTests(AuthorityCase, unittest.TestCase):
    fixture_authorized = True

    def test_named_seats_persistence_and_wsl_utf16_stub_detection(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"ICON_CONTROL_SEATS_FILE": str(Path(td) / "seats.json")}):
            saved = seat_orchestrator.save_seat("win11-vm", url="http://127.0.0.1:8765", token="tok-123", kind="vm")
            self.assertTrue(saved["ok"])
            listed = seat_orchestrator.list_saved_seats()
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["label"], "win11-vm")
            self.assertNotIn("token", listed[0])  # never leak raw token

            # Simulate Windows UTF-16LE stub output when no distro is installed
            fake_proc = MagicMock(returncode=1, stdout="Run wsl.exe --install\r\n".encode("utf-16-le"))
            with patch("shutil.which", return_value=r"C:\Windows\System32\wsl.exe"), \
                    patch("subprocess.run", return_value=fake_proc):
                wsl = seat_orchestrator.probe_wsl_distros()
            self.assertFalse(wsl["available"])
            self.assertEqual(wsl["reason"], "no_wsl_distro_installed")

            rem = seat_orchestrator.remove_saved_seat("win11-vm")
            self.assertTrue(rem["removed"])

    def test_office_channel_dispatches_cleanly(self):
        with patch.object(app_channels, "execute_office", return_value={
            "ok": True, "success": True, "channel": "excel_com", "values": [["A", 1]],
        }) as mock_off:
            res = _run("bg_act", action="office_read", office_app="excel", cell_range="A1:B1")["result"]
        mock_off.assert_called_once()
        self.assertTrue(res["ok"])
        self.assertEqual(res["channel"], "excel_com")


if __name__ == "__main__":
    unittest.main()
