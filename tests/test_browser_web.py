"""Installed visual browser regression tests through the actual MCP stdio entry."""
from contextlib import asynccontextmanager, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import asyncio
import base64
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.parse import parse_qs
from urllib.parse import urlsplit

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image
import httpx
from computer_mcp.browser_web import ActionReceipt


PAGE = b"""<!doctype html><meta charset=utf-8><title>Independent browser</title>
<style>body{height:2100px} form {position:absolute;left:50px;top:45px}
aside{position:absolute;left:0;right:0;top:400px;height:100px;background:rgb(201,74,18)}
input{display:block;width:220px;height:26px;margin-bottom:14px}
button{width:100px;height:35px}</style>
<form method=post action=/submitted>
<input name=value><button type=submit>Submit</button></form>
<aside></aside><script src=/site.js></script>"""

SEMANTIC_PAGE = b"""<!doctype html><meta charset=utf-8>
<form method=post action=/submitted>
<label>Name <input name=value value="unreported value"></label>
<label>Password <input type=password value="unreported password"></label>
<button type=submit>Submit</button></form>
<button id=first>Duplicate</button><button id=second>Duplicate</button>
<button disabled>Disabled</button><button id=swap>Replace an element</button>
<output id=message></output>
<script>
const message = document.querySelector('#message');
document.querySelector('#first').onclick = () => message.textContent = 'First clicked';
document.querySelector('#second').onclick = () => message.textContent = 'Second clicked';
document.querySelector('#swap').onclick = () => setTimeout(() => {
  const old = document.querySelector('#first');
  const replacement = old.cloneNode(true);
  replacement.onclick = () => message.textContent = 'Replacement clicked';
  old.replaceWith(replacement);
  message.textContent = 'Element replaced';
}, 1500);
</script>"""


@contextmanager
def test_site(redirect=None, page=PAGE):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(("GET", self.path))
            if self.path == "/redirect" and redirect:
                self.send_response(302)
                self.send_header("Location", redirect)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.path == "/site.js":
                self.reply(b"document.body.style.backgroundColor='rgb(28,52,76)'", "text/javascript")
                return
            self.reply(page, "text/html", cookie="test_session=independent; Path=/")

        def do_POST(self):
            value = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode("ascii"))["value"][0]
            requests.append(("POST", self.path, value, self.headers.get("Cookie")))
            self.reply(b"Submitted", "text/html")

        def reply(self, data, kind, cookie=None):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            if cookie:
                self.send_header("Set-Cookie", cookie)
                self.send_header("Set-Cookie", "second_session=also-present; Path=/")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    requests = []
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests
        finally:
            server.shutdown()
            worker.join()


@asynccontextmanager
async def web_client(home, url, *, preview=False):
    env = {"ICON_CONTROL_HOME": str(home)}
    if "PLAYWRIGHT_BROWSERS_PATH" in os.environ:
        env["PLAYWRIGHT_BROWSERS_PATH"] = os.environ["PLAYWRIGHT_BROWSERS_PATH"]
    args = ["-m", "computer_mcp.launcher", "browser-stdio", "--browser-web", url]
    if preview:
        args.append("--browser-preview")
    if engine := os.environ.get("ICON_CONTROL_TEST_BROWSER"):
        args.extend(["--browser-engine", engine])
    async with stdio_client(StdioServerParameters(command=sys.executable, args=args, env=env)) as (read, write):
        async with ClientSession(read, write) as client:
            info = await client.initialize()
            assert info.serverInfo.name == "icon-control-web"
            status, _ = await call(client, "status")
            assert status["success"], status
            assert status["browser_engine"] == (os.environ.get("ICON_CONTROL_TEST_BROWSER") or "chromium"), status
            assert status["browser_version"], status
            yield client


async def call(client, name, **args):
    response = await client.call_tool(f"browser_{name}", args)
    payload = json.loads(response.content[0].text)
    assert response.isError == (not payload["success"]), payload
    return payload, response.content[1:]


async def screenshot(client):
    payload, content = await call(client, "screenshot")
    assert payload["success"], payload
    assert content[0].mimeType == "image/png"
    png = base64.b64decode(content[0].data)
    with Image.open(io.BytesIO(png)) as image:
        assert image.size == (1280, 800), image.size
        corner = image.getpixel((1200, 40))[:3]
    return payload["binding"], corner


async def wait_for_color(client, target):
    async with asyncio.timeout(4):
        while True:
            binding, color = await screenshot(client)
            if color == target:
                return binding
            await asyncio.sleep(0.05)


class BrowserReceiptTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_receipt_distinguishes_before_during_and_after_dispatch(self):
        async def interrupted():
            raise RuntimeError("Transport lost after dispatch")

        async def completed():
            return "acknowledged"

        receipt = ActionReceipt()
        self.assertIs(receipt.failure("emergency_stop")["action_executed"], False)
        with self.assertRaises(RuntimeError):
            await receipt.dispatch(interrupted)
        self.assertIsNone(receipt.failure("emergency_stop")["action_executed"])
        await receipt.dispatch(completed)
        after = receipt.failure("emergency_stop")
        self.assertIs(after["action_executed"], True)
        self.assertEqual(after["outcome"], "executed_unverified")


@unittest.skipUnless(importlib.util.find_spec("playwright"), "browser extra not installed")
class VisualBrowserTests(unittest.IsolatedAsyncioTestCase):
    def assert_form_received(self, requests, value):
        post = next(request for request in requests if request[0] == "POST")
        self.assertEqual(post[:3], ("POST", "/submitted", value))
        self.assertEqual(set(post[3].split("; ")), {"test_session=independent", "second_session=also-present"})

    async def test_preview_is_read_only_and_shows_the_virtual_pointer(self):
        with TemporaryDirectory() as home, test_site() as (url, _):
            async with web_client(home, url, preview=True) as client, httpx.AsyncClient(trust_env=False) as viewer:
                status, _ = await call(client, "status")
                preview = urlsplit(status["preview_url"])
                self.assertEqual(preview.hostname, "127.0.0.1")
                viewer_url = f"http://{preview.netloc}"
                authorization = {"Authorization": f"Bearer {preview.fragment}"}
                response = await viewer.get(viewer_url + "/")
                self.assertIn("Live browser", response.text)
                self.assertNotIn(preview.fragment, response.text)
                self.assertEqual((await viewer.get(viewer_url + "/frame")).status_code, 401)
                self.assertEqual((await viewer.post(viewer_url + "/frame", headers=authorization)).status_code, 403)
                binding, _ = await screenshot(client)
                moved, _ = await call(client, "move", binding=binding, x=400, y=300)
                self.assertTrue(moved["success"], moved)
                frame = await viewer.get(viewer_url + "/frame", headers=authorization)
                self.assertEqual(frame.status_code, 200)
                with Image.open(io.BytesIO(frame.content)) as image:
                    self.assertEqual(image.getpixel((400, 293))[:3], (223, 48, 54))
                await call(client, "stop")
                self.assertEqual((await viewer.get(viewer_url + "/frame", headers=authorization)).status_code, 410)

    async def test_coordinate_click_refuses_layout_change_without_navigation(self):
        page = b"""<!doctype html><style>button{position:absolute;left:60px;top:60px}</style>
<button id=swap>Move</button><output></output>
<script>const button = document.querySelector('#swap');
button.onclick = () => setTimeout(() => {
  button.style.left = '300px';
  const replacement = document.createElement('button');
  replacement.style.background = 'red';
  replacement.textContent = 'Wrong target';
  replacement.onclick = () => document.querySelector('output').textContent = 'Wrong clicked';
  document.body.append(replacement);
  document.querySelector('output').textContent = 'Layout changed';
}, 1400);</script>"""
        with TemporaryDirectory() as home, test_site(page=page) as (url, _):
            async with web_client(home, url) as client:
                snap, _ = await call(client, "snapshot", query="move")
                clicked, _ = await call(client, "click_ref", binding=snap["binding"], ref=snap["controls"][0]["ref"])
                self.assertTrue(clicked["success"], clicked)
                binding, _ = await screenshot(client)
                changed, _ = await call(client, "wait_text", text="Layout changed", state="visible", timeout_ms=3500)
                self.assertTrue(changed["matched"], changed)
                refused, _ = await call(client, "click", binding=binding, x=77, y=70, button="left")
                self.assertEqual(refused["code"], "target_pixels_changed")
                self.assertIs(refused["action_executed"], False)

    async def test_refs_form_and_effect_verification_without_screenshots(self):
        with TemporaryDirectory() as home, test_site(page=SEMANTIC_PAGE) as (url, requests):
            async with web_client(home, url) as client:
                snapshot, images = await call(client, "snapshot")
                self.assertEqual(images, [])
                self.assertTrue(snapshot["success"], snapshot)
                self.assertNotIn("unreported", json.dumps(snapshot))
                controls = snapshot["controls"]
                duplicates = [item["ref"] for item in controls if item["name"] == "Duplicate"]
                self.assertEqual(len(set(duplicates)), 2)
                clicked, _ = await call(client, "click_ref", binding=snapshot["binding"], ref=duplicates[1])
                self.assertEqual(clicked["outcome"], "executed_unverified")
                visible, _ = await call(client, "wait_text", text="Second clicked", state="visible", timeout_ms=1000)
                self.assertTrue(visible["matched"], visible)
                absent, _ = await call(client, "wait_text", text="First clicked", state="hidden", timeout_ms=500)
                self.assertTrue(absent["matched"], absent)
                missing, _ = await call(client, "wait_text", text="Never", state="visible", timeout_ms=30)
                self.assertEqual((missing["outcome"], missing["matched"]), ("inconclusive", False))
                field, _ = await call(client, "snapshot", query="textbox name")
                self.assertEqual([item["name"] for item in field["controls"]], ["Name"])
                filled, _ = await call(client, "fill_ref", binding=field["binding"],
                                       ref=field["controls"][0]["ref"], text="鼠标助手 RC3")
                self.assertEqual(filled["outcome"], "verified")
                button, _ = await call(client, "snapshot", query="submit")
                submitted, _ = await call(client, "click_ref", binding=button["binding"],
                                          ref=button["controls"][0]["ref"])
                self.assertTrue(submitted["success"], submitted)
                verified, _ = await call(client, "wait_text", text="Submitted", state="visible", timeout_ms=2000)
                self.assertTrue(verified["matched"], verified)
                self.assert_form_received(requests, "鼠标助手 RC3")

    async def test_replaced_dom_node_does_not_retarget_its_duplicate(self):
        with TemporaryDirectory() as home, test_site(page=SEMANTIC_PAGE) as (url, _):
            async with web_client(home, url) as client:
                swap, _ = await call(client, "snapshot", query="replace an element")
                await call(client, "click_ref", binding=swap["binding"], ref=swap["controls"][0]["ref"])
                original, _ = await call(client, "snapshot", query="duplicate")
                arrived, _ = await call(client, "wait_text", text="Element replaced", state="visible", timeout_ms=3500)
                self.assertTrue(arrived["matched"], arrived)
                replaced, _ = await call(client, "click_ref", binding=original["binding"],
                                         ref=original["controls"][0]["ref"])
                self.assertFalse(replaced["success"], replaced)
                self.assertIn(replaced["code"], {"stale_ref", "control_action_unconfirmed"})
                hidden, _ = await call(client, "wait_text", text="Replacement clicked", state="hidden", timeout_ms=500)
                self.assertTrue(hidden["matched"], hidden)

    async def test_crop_keeps_viewport_coordinates_and_rejects_unseen_point(self):
        with TemporaryDirectory() as home, test_site() as (url, _):
            async with web_client(home, url) as client:
                region = {"x": 50, "y": 45, "width": 240, "height": 100}
                crop, images = await call(client, "screenshot", region=region)
                self.assertEqual(crop["region"], region)
                with Image.open(io.BytesIO(base64.b64decode(images[0].data))) as image:
                    self.assertEqual(image.size, (240, 100))
                denied, _ = await call(client, "move", binding=crop["binding"], x=25, y=20)
                self.assertEqual(denied["code"], "point_outside_observed_region")
                crop, _ = await call(client, "screenshot", region=region)
                moved, _ = await call(client, "move", binding=crop["binding"], x=100, y=60)
                self.assertEqual(moved["pointer"], {"x": 100, "y": 60})

    async def test_normal_web_form_with_virtual_mouse_and_unicode(self):
        with TemporaryDirectory() as home, test_site() as (url, requests):
            async with web_client(home, url) as client:
                binding, color = await screenshot(client)
                self.assertEqual(color, (28, 52, 76))
                moved, _ = await call(client, "move", binding=binding, x=100, y=60)
                self.assertEqual(moved["pointer"], {"x": 100, "y": 60})
                stale, _ = await call(client, "click", binding=binding, x=100, y=60, button="left")
                self.assertEqual(stale["code"], "stale_binding")
                binding, _ = await screenshot(client)
                scrolled, _ = await call(client, "scroll", binding=binding, x=700, y=350, delta_x=0, delta_y=400)
                self.assertTrue(scrolled["success"], scrolled)
                binding = await wait_for_color(client, (201, 74, 18))
                scrolled, _ = await call(client, "scroll", binding=binding, x=700, y=350, delta_x=0, delta_y=-400)
                self.assertTrue(scrolled["success"], scrolled)
                await wait_for_color(client, (28, 52, 76))
                # The return frame can still be in a compositor's scroll
                # animation. Exercise the click on a freshly loaded viewport.
                navigated, _ = await call(client, "navigate", url=url)
                self.assertTrue(navigated["success"], navigated)
                binding, _ = await screenshot(client)
                clicked, _ = await call(client, "click", binding=binding, x=100, y=60, button="left")
                self.assertEqual(clicked["outcome"], "executed_unverified", clicked)
                binding, _ = await screenshot(client)
                typed, _ = await call(client, "type", binding=binding, text="鼠标助手 RC2")
                self.assertTrue(typed["success"], typed)
                binding, _ = await screenshot(client)
                pressed, _ = await call(client, "press", binding=binding, key="Enter")
                self.assertTrue(pressed["success"], pressed)
                async with asyncio.timeout(4):
                    while True:
                        status, _ = await call(client, "status")
                        if status.get("url") == f"{url}/submitted":
                            break
                        await asyncio.sleep(0.05)
                self.assert_form_received(requests, "鼠标助手 RC2")
                self.assertIn(("GET", "/site.js"), requests)
                stopped, _ = await call(client, "stop")
                self.assertEqual(stopped["outcome"], "stopped")
                refused, _ = await call(client, "status")
                self.assertEqual(refused["code"], "user_stop")

    async def test_unapproved_redirect_never_contacts_the_other_origin(self):
        with TemporaryDirectory() as home, test_site() as (other, received):
            with test_site(redirect=f"{other}/unexpected") as (url, _):
                async with web_client(home, url) as client:
                    result, _ = await call(client, "navigate", url=f"{url}/redirect")
                    self.assertFalse(result["success"], result)
                    self.assertIn(result["code"], {"navigation_blocked", "navigation_failed",
                                                   "navigation_http_error"})
                    self.assertEqual(received, [])

    async def test_emergency_stop_closes_visual_browser(self):
        with TemporaryDirectory() as home, test_site() as (url, _):
            async with web_client(home, url) as client:
                binding, _ = await screenshot(client)
                state = Path(home) / "state"
                state.mkdir()
                (state / "emergency-stop.json").write_text("{}", encoding="utf-8")
                stopped, _ = await call(client, "click", binding=binding, x=100, y=60, button="left")
                self.assertEqual(stopped["code"], "emergency_stop")


if __name__ == "__main__":
    unittest.main()
