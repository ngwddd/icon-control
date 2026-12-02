"""Exercise opted-in loopback browsing through the installed MCP launcher."""
from contextlib import asynccontextmanager, contextmanager
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import sys
import unittest

from mcp.client.stdio import stdio_client
from mcp.shared.message import SessionMessage
from mcp.types import JSONRPCMessage

from test_browser_session import browser_client, call, server_parameters

PREFIX = "/icon-control-test/"
HTTP_PAGE = """<!doctype html>
<meta charset="utf-8">
<title>Local HTTP test site</title>
<style>html { scroll-behavior: auto } body { min-height: 3000px }</style>
<button id="click">Click</button>
<output id="count">COUNT</output>
<label>Text <textarea id="text"></textarea></label>
<script>
document.getElementById('click').onclick = () => {
    const count = document.getElementById('count');
    count.textContent = String(Number(count.textContent) + 1);
    CLICK_ACTION
};
</script>"""


@contextmanager
def local_test_site(*, target_origin=None):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append((self.path, self.headers.get("Cookie")))
            path = self.path.removeprefix(PREFIX)
            if path == "slow":
                started.set()
                release.wait(8)
            redirects = {
                "redirect": (302, "redirect-again"),
                "redirect-again": (307, PREFIX + "finish"),
                "cross": (302, (target_origin or "") + PREFIX + "sink"),
            }
            if path in redirects:
                status, location = redirects[path]
                self.send_response(status)
                self.send_header("Location", location)
                self.send_header("Set-Cookie", "test_cookie=do_not_forward; Path=/")
                self.send_header("X-Icon-Control-Test-Site", "1")
                self.end_headers()
                return
            actions = {
                "popup": "window.open('/icon-control-test/sink', '_blank');",
                "unbound-navigation": "location.assign('/icon-control-test/sink');",
            }
            html = HTTP_PAGE.replace("COUNT", "4" if path == "finish" else "0")
            html = html.replace("CLICK_ACTION", actions.get(path, ""))
            if path == "ambiguous":
                html += '<button id="click">Duplicate</button>'
            html = html.encode()
            self.send_response(200)
            if path != "unmarked":
                self.send_header("X-Icon-Control-Test-Site", "1")
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            try:
                self.wfile.write(html)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                pass

        def log_message(self, *_):
            pass

    requests = []
    started, release = threading.Event(), threading.Event()
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02},
                                  daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests, started
        finally:
            release.set()
            server.shutdown()
            thread.join()


async def stopped(client):
    async with asyncio.timeout(2):
        while True:
            result = await call(client, "browser_status")
            if not result["success"]:
                return result
            await asyncio.sleep(0.025)


@asynccontextmanager
async def wire_client(home, url):
    async with stdio_client(server_parameters(home, url=url)) as (read, write):
        async def send(method, params, request_id=None):
            payload = {"jsonrpc": "2.0", "method": method, "params": params}
            if request_id is not None:
                payload["id"] = request_id
            await write.send(SessionMessage(JSONRPCMessage.model_validate(payload)))

        async def receive(request_id):
            async with asyncio.timeout(8):
                while True:
                    message = await read.receive()
                    if isinstance(message, Exception):
                        raise message
                    response = message.message.model_dump()
                    if response.get("id") == request_id:
                        return response

        await send("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                  "clientInfo": {"name": "http-wire-test", "version": "1"}}, 1)
        identity = await receive(1)
        assert identity["result"]["serverInfo"]["name"] == "icon-control-browser"
        await send("notifications/initialized", {})
        yield send, receive


def wire_result(response):
    return json.loads(response["result"]["content"][0]["text"])


@unittest.skipUnless(importlib.util.find_spec("playwright"), "browser extra not installed")
class BrowserHttpTests(unittest.IsolatedAsyncioTestCase):
    async def test_live_http_actions_and_redirect_chain_rebind(self):
        with TemporaryDirectory() as home, local_test_site() as (origin, requests, _):
            async with browser_client(home, url=origin + PREFIX + "start") as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                self.assertEqual(set(tools), {"browser_status", "browser_click", "browser_type",
                                             "browser_scroll", "browser_navigate", "browser_stop"})
                self.assertIn("path", tools["browser_navigate"].inputSchema["properties"])
                first = await call(client, "browser_status")
                self.assertEqual(first["url"], origin + PREFIX + "start")
                binding = first["binding"]
                self.assertEqual((await call(client, "browser_click", binding=binding))["count"], 1)
                value = "HTTP input: 中文 🔎"
                self.assertEqual((await call(client, "browser_type", binding=binding,
                                              value=value))["text"], value)
                self.assertEqual((await call(client, "browser_scroll", binding=binding,
                                              value=350))["scroll_y"], 350)
                current = await call(client, "browser_navigate", binding=binding,
                                     path=PREFIX + "redirect")
                self.assertEqual((current["url"], current["count"], current["text"], current["scroll_y"]),
                                 (origin + PREFIX + "finish", 4, "", 0))
                self.assertNotEqual(binding, current["binding"])
                self.assertEqual((await call(client, "browser_click", binding=current["binding"]))["count"], 5)
                self.assertEqual((await call(client, "browser_click", binding=binding))["code"],
                                 "stale_binding")
                self.assertEqual(requests, [(PREFIX + name, None) for name in
                                           ("start", "redirect", "redirect-again", "finish")])

    async def test_cross_origin_redirect_never_contacts_sink(self):
        with TemporaryDirectory() as home, local_test_site() as (sink_origin, sink, _):
            with local_test_site(target_origin=sink_origin) as (origin, requests, _):
                async with browser_client(home, url=origin + PREFIX + "start") as client:
                    current = await call(client, "browser_status")
                    rejected = await call(client, "browser_navigate", binding=current["binding"],
                                          path=PREFIX + "cross")
                    self.assertEqual((rejected["code"], rejected["action_executed"]),
                                     ("redirect_rejected", False))
                    self.assertEqual((await call(client, "browser_status"))["code"], "redirect_rejected")
                    self.assertEqual(requests, [(PREFIX + "start", None), (PREFIX + "cross", None)])
                    self.assertEqual(sink, [])

    async def test_owned_tab_popup_stops_and_second_session_stays_isolated(self):
        with TemporaryDirectory() as home, local_test_site() as (origin, requests, _):
            async with (browser_client(home, url=origin + PREFIX + "popup") as first,
                        browser_client(home, url=origin + PREFIX + "other") as second):
                a = await call(first, "browser_status")
                b = await call(second, "browser_status")
                self.assertNotEqual(a["binding"], b["binding"])
                await call(first, "browser_click", binding=a["binding"])
                result = await stopped(first)
                self.assertIn(result["code"], {"unexpected_page", "unauthorized_navigation"})
                self.assertEqual((await call(second, "browser_status"))["count"], 0)
                self.assertEqual((await call(second, "browser_click", binding=b["binding"]))["count"], 1)
                self.assertEqual(requests, [(PREFIX + "popup", None), (PREFIX + "other", None)])

    async def test_unsolicited_navigation_and_unmarked_site_fail_closed(self):
        with TemporaryDirectory() as home, local_test_site() as (origin, requests, _):
            async with browser_client(home, url=origin + PREFIX + "unbound-navigation") as client:
                current = await call(client, "browser_status")
                await call(client, "browser_click", binding=current["binding"])
                result = await stopped(client)
                self.assertIn(result["code"], {"unauthorized_navigation", "document_changed"})
            async with browser_client(home, url=origin + PREFIX + "unmarked") as client:
                self.assertEqual((await call(client, "browser_status"))["code"], "test_site_not_opted_in")
            self.assertEqual(requests, [(PREFIX + "unbound-navigation", None),
                                        (PREFIX + "unmarked", None)])

    async def test_ambiguous_controls_stop_without_followup_navigation(self):
        with TemporaryDirectory() as home, local_test_site() as (origin, requests, _):
            async with browser_client(home, url=origin + PREFIX + "start") as client:
                current = await call(client, "browser_status")
                rejected = await call(client, "browser_navigate", binding=current["binding"],
                                      path=PREFIX + "ambiguous")
                self.assertEqual(rejected["code"], "browser_action_failed")
                retry = await call(client, "browser_navigate", binding=current["binding"],
                                   path=PREFIX + "finish")
                self.assertEqual(retry["code"], "browser_action_failed")
                self.assertEqual(requests, [(PREFIX + "start", None), (PREFIX + "ambiguous", None)])

    async def test_real_stdio_cancellation_during_http_navigation(self):
        with TemporaryDirectory() as home, local_test_site() as (origin, requests, started):
            async with wire_client(home, origin + PREFIX + "start") as (send, receive):
                await send("tools/call", {"name": "browser_status"}, 2)
                binding = wire_result(await receive(2))["binding"]
                await send("tools/call", {"name": "browser_navigate", "arguments": {
                    "binding": binding, "path": PREFIX + "slow"}}, 3)
                self.assertTrue(await asyncio.to_thread(started.wait, 2), requests)
                await send("notifications/cancelled", {"requestId": 3})
                await send("tools/call", {"name": "browser_status"}, 4)
                async with asyncio.timeout(2):
                    last = wire_result(await receive(4))
                    self.assertEqual(last["code"], "request_cancelled")
                await send("tools/call", {"name": "browser_click", "arguments": {"binding": binding}}, 5)
                self.assertEqual(wire_result(await receive(5))["code"], "request_cancelled")

    async def test_emergency_stop_interrupts_active_http_fetch(self):
        with TemporaryDirectory() as home, local_test_site() as (origin, requests, started):
            async with browser_client(home, url=origin + PREFIX + "start") as client:
                current = await call(client, "browser_status")
                active = asyncio.create_task(call(client, "browser_navigate", binding=current["binding"],
                                                  path=PREFIX + "slow"))
                self.assertTrue(await asyncio.to_thread(started.wait, 2), requests)
                latch = Path(home) / "state" / "emergency-stop.json"
                latch.parent.mkdir()
                latch.write_text("{}", encoding="utf-8")
                result = await asyncio.wait_for(active, 2)
                self.assertEqual((result["code"], result["action_executed"]), ("emergency_stop", False))
                latch.unlink()
                self.assertEqual((await call(client, "browser_status"))["code"], "emergency_stop")


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        try:
            with local_test_site() as (origin, _, _started):
                print(origin + PREFIX + "start", flush=True)
                threading.Event().wait()
        except KeyboardInterrupt:
            pass
    else:
        unittest.main()
