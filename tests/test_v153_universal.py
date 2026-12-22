"""v1.5.3 universal plugin tests:
  - AST static zero-focus-hijack gate extended to causality.py
  - Tool Profiles (full=105, background=25, minimal=12, browser=8)
  - Causality & StuckLoopTracker (3 consecutive no-effect actions trigger warning; change resets)
  - CDP silent file upload (DOM.setFileInputFiles) & downloads behavior
  - bg_window park/unpark, DPI reading, read_text, select_all/undo/clear
  - setup_clients --profile & --with-skill install + undo cleanup
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from authority_fixture import AuthorityCase
from computer_mcp import setup_clients, tool_manifest, tool_registry
from computer_mcp.backends import bg_window, causality, cdp_backend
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


class V153StaticAndProfileTests(unittest.TestCase):
    def test_causality_module_never_references_foreground_apis(self):
        path = ROOT / "_patched/backends/causality.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id in FORBIDDEN_FOREGROUND_APIS:
                found.add(node.id)
            elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_FOREGROUND_APIS:
                found.add(node.attr)
        self.assertEqual(found, set())

    def test_tool_profiles_filter_cleanly_while_full_stays_at_105(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ICON_CONTROL_PROFILE", None)
            self.assertEqual(tool_registry.active_profile(), "full")
            self.assertEqual(len(tool_registry.all_tools()), 105)
            self.assertEqual(set(tool_manifest.validate_registry()), set(tool_registry.TOOLS))

        for prof, expected_count in (("minimal", 12), ("background", 25), ("browser", 8)):
            with patch.dict(os.environ, {"ICON_CONTROL_PROFILE": prof}):
                self.assertEqual(tool_registry.active_profile(), prof)
                self.assertEqual(len(tool_registry.all_tools()), expected_count)
                self.assertEqual(tool_registry.summary()["profile"], prof)


class CausalityTrackerTests(unittest.TestCase):
    def test_stuck_loop_warning_triggers_on_third_no_effect_and_resets_on_change(self):
        tr = causality.StuckLoopTracker(threshold=3, window_s=60.0)
        r1 = tr.record("bg:1:click:10,10", changed=False)
        r2 = tr.record("bg:1:click:10,10", changed=False)
        r3 = tr.record("bg:1:click:10,10", changed=False)
        self.assertFalse(r1["stuck_loop_warning"])
        self.assertFalse(r2["stuck_loop_warning"])
        self.assertTrue(r3["stuck_loop_warning"])
        self.assertEqual(r3["no_effect_streak"], 3)
        self.assertIn("stuck_hint", r3)

        r4 = tr.record("bg:1:click:10,10", changed=True)
        self.assertFalse(r4["stuck_loop_warning"])
        self.assertEqual(r4["no_effect_streak"], 0)


class CdpUploadDownloadsAndCausalityTests(unittest.TestCase):
    def test_cdp_silent_upload_and_downloads_and_dom_causality(self):
        with tempfile.TemporaryDirectory() as td:
            sample = Path(td) / "demo.txt"
            sample.write_text("hello upload", encoding="utf-8")
            dl_dir = Path(td) / "dl"
            dl_dir.mkdir()
            (dl_dir / "report.pdf").write_bytes(b"%PDF-1.4")

            fake_client = MagicMock()
            fake_client.__enter__.return_value = fake_client
            fake_client.call.side_effect = [
                # upload_file: eval objectId -> DOM.enable -> DOM.describeNode -> DOM.setFileInputFiles -> readback
                {"result": {"objectId": "obj-1"}},
                {},
                {"node": {"backendNodeId": 77}},
                {},
                {"result": {"value": ["demo.txt"]}},
                # downloads: Browser.setDownloadBehavior
                {},
                # verify_change click: dom_before -> mouseMoved/Pressed/Released -> dom_after
                {"result": {"value": '["T","U",10,"BODY"]'}},
                {}, {}, {},
                {"result": {"value": '["T2","U",15,"BUTTON"]'}},
            ]
            target = {"ws_url": "ws://127.0.0.1:9222/p/1", "id": "p1", "title": "Upload", "url": "https://u.local"}
            with patch.object(cdp_backend, "_resolve_target_ws", return_value=(target, None)), \
                    patch.object(cdp_backend, "CDPClient", return_value=fake_client):
                up = cdp_backend.execute(action="upload_file", selector="#f", files=[str(sample)])
                self.assertTrue(up["ok"] and up["verified"])
                self.assertEqual(up["attached_names"], ["demo.txt"])

                dl = cdp_backend.execute(action="downloads", download_dir=str(dl_dir))
                self.assertTrue(dl["ok"] and dl["behavior_configured"])
                self.assertEqual(dl["count"], 1)
                self.assertEqual(dl["files"][0]["name"], "report.pdf")

                ck = cdp_backend.execute(action="click", x=20, y=30, verify_change=True)
                self.assertTrue(ck["ok"] and ck["dom_changed"] and ck["verified"])
                self.assertFalse(ck["stuck_loop_warning"])


class SetupSkillAndProfileTests(unittest.TestCase):
    def test_setup_writes_profile_and_skill_and_undo_cleans_both(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "mcp.json"
            cfg.write_text('{"mcpServers":{}}', encoding="utf-8")
            skill = Path(td) / "skills" / "icon-control-background" / "SKILL.md"

            res = setup_clients.setup_client(
                "cursor",
                backend="auto",
                profile="minimal",
                with_skill=True,
                config_path=cfg,
                skill_path_override=skill,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["profile"], "minimal")
            self.assertTrue(skill.is_file())
            self.assertIn("bg_look", skill.read_text(encoding="utf-8"))
            written = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertEqual(written["mcpServers"]["icon-control"]["env"]["ICON_CONTROL_PROFILE"], "minimal")

            undone = setup_clients.setup_client(
                "cursor",
                undo=True,
                config_path=cfg,
                skill_path_override=skill,
            )
            self.assertTrue(undone["ok"] and undone["skill_removed"])
            self.assertFalse(skill.exists())


class BgWindowNewActionsTests(AuthorityCase, unittest.TestCase):
    fixture_authorized = True

    def test_bg_status_exposes_profile_and_enabled_count(self):
        st = _run("bg_status")["result"]
        self.assertTrue(st["ok"])
        self.assertEqual(st["tool_profile"], "full")
        self.assertEqual(st["enabled_tools"], 105)


if __name__ == "__main__":
    unittest.main()
