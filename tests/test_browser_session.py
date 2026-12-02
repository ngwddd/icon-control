"""MCP SDK integration tests against the installed, headless browser entry point."""
from contextlib import asynccontextmanager
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from computer_mcp.browser_session import make_server, TOOLS

LAUNCHER = ["-m", "computer_mcp.launcher"]


def server_parameters(home, fixture="controls", *, url=None):
    environment = {"ICON_CONTROL_HOME": str(home)}
    if "PLAYWRIGHT_BROWSERS_PATH" in os.environ:
        environment["PLAYWRIGHT_BROWSERS_PATH"] = os.environ["PLAYWRIGHT_BROWSERS_PATH"]
    target = ["--browser-fixture", fixture] if url is None else ["--browser-url", url]
    return StdioServerParameters(command=sys.executable,
                                 args=[*LAUNCHER, "browser-stdio", *target], env=environment)


@asynccontextmanager
async def browser_client(home, fixture="controls", *, url=None):
    async with stdio_client(server_parameters(home, fixture, url=url)) as (read, write):
        async with ClientSession(read, write) as session:
            identity = await session.initialize()
            assert identity.serverInfo.name == "icon-control-browser"
            yield session


async def call(session, name, **arguments):
    result = await session.call_tool(name, arguments)
    payload = json.loads(result.content[0].text)
    assert result.isError == (not payload["success"]), payload
    return payload


class BrowserCliTests(unittest.TestCase):
    def test_requires_explicit_selection(self):
        process = subprocess.run([sys.executable, *LAUNCHER, "browser-stdio"],
                                 capture_output=True, text=True, timeout=15)
        self.assertEqual(process.returncode, 2)
        self.assertIn("requires --browser-fixture", process.stderr)

    def test_disallows_browser_argument_on_desktop_stdio(self):
        process = subprocess.run(
            [sys.executable, *LAUNCHER, "stdio", "--browser-fixture", "controls"],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(process.returncode, 2)
        self.assertIn("only supported by browser-stdio", process.stderr)


    def test_refuses_public_target_and_conflicting_selection(self):
        for flags in (
            ["--browser-url", "http://example.invalid:8080/icon-control-test/start"],
            ["--browser-url", "http://127.0.0.1:8080/icon-control-test/start",
             "--browser-fixture", "controls"],
        ):
            with self.subTest(flags=flags):
                process = subprocess.run([sys.executable, *LAUNCHER, "browser-stdio", *flags],
                                         capture_output=True, text=True, timeout=15)
                self.assertEqual(process.returncode, 2)
                self.assertEqual(process.stdout, "")


@unittest.skipUnless(importlib.util.find_spec("playwright"), "browser extra not installed")
class BrowserStdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_verified_actions_and_navigation(self):
        with TemporaryDirectory() as directory, self.subTest("one selected page"):
            async with browser_client(directory) as client:
                tools = await client.list_tools()
                self.assertEqual({tool.name for tool in tools.tools}, set(TOOLS))
                first = await call(client, "browser_status")
                self.assertEqual((first["fixture"], first["count"]), ("controls", 0))
                binding = first["binding"]
                clicked = await call(client, "browser_click", binding=binding)
                self.assertEqual((clicked["outcome"], clicked["count"]), ("verified", 1))
                value = '候选 🔎 "test"\r\nsecond line'
                typed = await call(client, "browser_type", binding=binding, value=value)
                self.assertEqual(typed["text"], value.replace("\r\n", "\n"))
                scrolled = await call(client, "browser_scroll", binding=binding, value=550)
                self.assertEqual(scrolled["scroll_y"], 550)
                self.assertEqual(scrolled["count"], 1)
                next_page = await call(client, "browser_navigate", binding=binding,
                                       fixture="secondary")
                self.assertEqual((next_page["fixture"], next_page["count"],
                                  next_page["text"], next_page["scroll_y"]),
                                 ("secondary", 0, "", 0))
                self.assertNotEqual(next_page["binding"], binding)
                checked = await call(client, "browser_click", binding=next_page["binding"])
                self.assertEqual(checked["count"], 1)
                stale = await call(client, "browser_click", binding=binding)
                self.assertEqual((stale["code"], stale["action_executed"]), ("stale_binding", False))
                self.assertEqual((await call(client, "browser_status"))["code"], "stale_binding")

    async def test_foreign_binding_does_not_touch_either_page(self):
        with TemporaryDirectory() as directory:
            async with browser_client(directory) as first, browser_client(directory, "secondary") as second:
                a = await call(first, "browser_status")
                b = await call(second, "browser_status")
                self.assertNotEqual(a["binding"], b["binding"])
                self.assertEqual(b["fixture"], "secondary")
                rejected = await call(second, "browser_click", binding=a["binding"])
                self.assertEqual((rejected["code"], rejected["action_executed"]), ("stale_binding", False))
                self.assertEqual((await call(first, "browser_status"))["count"], 0)
                self.assertTrue((await call(first, "browser_stop"))["success"])
                self.assertEqual((await call(first, "browser_click", binding=a["binding"]))["code"],
                                 "user_stop")

    async def test_emergency_stop_is_latched_even_after_signal_disappears(self):
        with TemporaryDirectory() as directory:
            async with browser_client(directory) as client:
                state = await call(client, "browser_status")
                stop_file = Path(directory) / "state" / "emergency-stop.json"
                stop_file.parent.mkdir()
                stop_file.write_text("{}", encoding="utf-8")
                # Leave the client idle and inspect whether the watcher caught the signal.
                await asyncio.sleep(0.25)
                stop_file.unlink()
                stopped = await call(client, "browser_click", binding=state["binding"])
                self.assertEqual((stopped["code"], stopped["action_executed"]), ("emergency_stop", False))

    async def test_bad_arguments_stop_without_running_any_desktop_tool(self):
        with TemporaryDirectory() as directory:
            async with browser_client(directory) as client:
                state = await call(client, "browser_status")
                invalid = await call(client, "browser_navigate", binding=state["binding"],
                                     fixture="https://example.invalid/")
                self.assertEqual(invalid["code"], "invalid_browser_call")
                self.assertEqual((await call(client, "browser_click", binding=state["binding"]))["code"],
                                 "invalid_browser_call")


class BrowserCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_mcp_handler_invalidates_session(self):
        from unittest.mock import AsyncMock, Mock

        session = Mock()
        entered = asyncio.Event()

        async def blocked(*_):
            entered.set()
            await asyncio.Event().wait()

        session.execute = AsyncMock(side_effect=blocked)
        server = make_server(session)
        from mcp.types import CallToolRequest, CallToolRequestParams

        pending = asyncio.create_task(server.request_handlers[CallToolRequest](
            CallToolRequest(params=CallToolRequestParams(name="browser_status", arguments={}))
        ))
        await asyncio.wait_for(entered.wait(), 2)
        pending.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await pending
        session.stop.assert_called_once_with("request_cancelled")


if __name__ == "__main__":
    unittest.main()
