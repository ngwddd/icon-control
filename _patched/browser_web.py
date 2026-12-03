"""Screenshot and virtual input for an isolated, opted-in Chromium page."""
from __future__ import annotations

import asyncio
import base64
from contextlib import AsyncExitStack, suppress
import io
import json
import secrets
from dataclasses import dataclass

from jsonschema import Draft202012Validator
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, ImageContent, TextContent, Tool
from PIL import Image, ImageChops, ImageDraw

from computer_mcp import __version__
from computer_mcp.browser_engine import launch_browser
from computer_mcp.browser_network import BrowserProxy, web_origin
from computer_mcp.browser_preview import BrowserPreview
from computer_mcp.browser_semantics import REF_PATTERN, act_on_control, controls_from_snapshot, wait_for_text
from computer_mcp.browser_session import BINDING, BrowserRefused, BrowserSession, refused, schema


WIDTH, HEIGHT = 1280, 800
VIEWPORT = {"width": WIDTH, "height": HEIGHT}
X = {"type": "integer", "minimum": 0, "maximum": WIDTH - 1}
Y = {"type": "integer", "minimum": 0, "maximum": HEIGHT - 1}
DELTA = {"type": "integer", "minimum": -2000, "maximum": 2000}
CONTROL_REF = {"type": "string", "pattern": "^" + REF_PATTERN + "$", "maxLength": 32}
INPUT_TEXT = {"type": "string", "minLength": 1, "maxLength": 4096}
SEARCH_TEXT = {"type": "string", "minLength": 1, "maxLength": 200}
REGION = schema(x=X, y=Y, width={"type": "integer", "minimum": 1, "maximum": WIDTH},
                height={"type": "integer", "minimum": 1, "maximum": HEIGHT})
KEYS = ["Enter", "Tab", "Shift+Tab", "Escape", "Backspace", "Delete", "ArrowUp", "ArrowDown",
        "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown", "Space", "Control+a"]

TOOLS = {
    "browser_status": ("Read the isolated web page URL and viewport.", schema()),
    "browser_snapshot": ("List accessible web controls and obtain a binding for click_ref or fill_ref. "
                         "Use a screenshot when the required control is absent.",
                         {**schema(query=SEARCH_TEXT), "required": []}),
    "browser_screenshot": ("Observe the viewport or a smaller region. For a region, add the reported origin "
                           "to image pixel coordinates before using a coordinate tool.",
                           {**schema(region=REGION), "required": []}),
    "browser_navigate": ("Open an HTTPS or loopback URL from the preapproved origins.",
                         schema(url={"type": "string", "minLength": 1, "maxLength": 4096})),
    "browser_move": ("Move the virtual pointer within the browser screenshot.",
                     schema(binding=BINDING, x=X, y=Y)),
    "browser_click": ("Click at screenshot coordinates with the browser's virtual pointer.",
                      schema(binding=BINDING, x=X, y=Y, button={"enum": ["left", "middle", "right"]})),
    "browser_type": ("Insert text at the current editable focus in the isolated tab.",
                     schema(binding=BINDING, text=INPUT_TEXT)),
    "browser_click_ref": ("Click a control from the current accessibility snapshot.",
                          schema(binding=BINDING, ref=CONTROL_REF)),
    "browser_fill_ref": ("Replace the text in an editable control from the current accessibility snapshot.",
                         schema(binding=BINDING, ref=CONTROL_REF, text=INPUT_TEXT)),
    "browser_wait_text": ("Observe whether exact visible main-page text appears or disappears.",
                          schema(text=SEARCH_TEXT, state={"enum": ["visible", "hidden"]},
                                 timeout_ms={"type": "integer", "minimum": 0, "maximum": 5000})),
    "browser_press": ("Press a supported key in the isolated tab.", schema(binding=BINDING, key={"enum": KEYS})),
    "browser_scroll": ("Scroll at screenshot coordinates using the browser's virtual pointer.",
                       schema(binding=BINDING, x=X, y=Y, delta_x=DELTA, delta_y=DELTA)),
    "browser_stop": ("Close the isolated browser and disable further actions.", schema()),
}
VALIDATORS = {name: Draft202012Validator(fields) for name, (_, fields) in TOOLS.items()}
REF_ACTIONS = {"browser_click_ref", "browser_fill_ref"}


@dataclass
class ActionReceipt:
    # False before dispatch, None while awaiting the browser, true when acknowledged.
    executed: bool | None = False

    async def dispatch(self, operation, /, *args, **kwargs):
        self.executed = None
        result = await operation(*args, **kwargs)
        self.executed = True
        return result

    def failure(self, code):
        if self.executed:
            return {**refused(code), "outcome": "executed_unverified", "action_executed": True}
        return refused(code, uncertain=self.executed is None)


def same_target_pixels(before, after, point, observed_region):
    x, y = point
    left, top, right, bottom = observed_region or (0, 0, WIDTH, HEIGHT)
    box = (max(left, x - 24), max(top, y - 24), min(right, x + 25), min(bottom, y + 25))
    with Image.open(io.BytesIO(before)) as original, Image.open(io.BytesIO(after)) as current:
        with original.crop(box).convert("RGB") as a, current.crop(box).convert("RGB") as b:
            return ImageChops.difference(a, b).getbbox() is None


def render_screenshot(png, pointer, region):
    if pointer is None and region is None:
        return png
    with Image.open(io.BytesIO(png)) as screenshot:
        if pointer is not None:
            x, y = pointer
            draw = ImageDraw.Draw(screenshot)
            draw.ellipse((x - 7, y - 7, x + 7, y + 7), outline="white", width=4)
            draw.ellipse((x - 7, y - 7, x + 7, y + 7), outline="#df3036", width=2)
        output = io.BytesIO()
        if region is None:
            screenshot.save(output, format="PNG")
        else:
            with screenshot.crop(region) as cropped:
                cropped.save(output, format="PNG")
        return output.getvalue()


class WebSession(BrowserSession):
    def __init__(self, browser, context, page, origins, engine, fetch=None):
        super().__init__(browser, context, page)
        self.origins = origins
        self.engine = engine
        self.fetch = fetch
        self.revision = 0
        self.pointer = None
        self.preview_url = None
        self.observed_png = None
        self.controls = None
        self.observed_region = None
        self.blocked_navigation = False
        page.on("download", lambda download: self.stop("download_blocked"))

    def allowed(self, url):
        try:
            return web_origin(url) in self.origins
        except ValueError:
            return False

    async def route(self, route):
        if self.reason is None and self.allowed(route.request.url):
            if self.fetch is None:
                await route.continue_()
            elif not await self.serve_webkit(route):
                await self.block_request(route)
            return
        await self.block_request(route)

    async def block_request(self, route):
        request = route.request
        if request.is_navigation_request():
            with suppress(Exception):
                if request.frame == self.page.main_frame:
                    self.blocked_navigation = True
                    self.binding = None
        await route.abort()

    async def serve_webkit(self, route):
        # WebKit on macOS can contact a loopback redirect target despite a
        # proxy. Keep the browser offline, and fetch each approved URL ourselves.
        import httpx

        request = route.request
        excluded = {"connection", "host", "proxy-authorization", "proxy-connection",
                    "transfer-encoding", "content-length", "expect"}
        headers = {key: value for key, value in (await request.all_headers()).items()
                   if key.casefold() not in excluded}
        try:
            async with self.fetch.stream(request.method, request.url, headers=headers,
                                         content=request.post_data_buffer) as response:
                if response.is_redirect:
                    return False
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 16 * 1024 * 1024:
                        return False
                if self.reason is not None:
                    return False
                excluded |= {"content-encoding", "set-cookie"}
                response_headers = {key: response.headers[key] for key in response.headers
                                    if key.casefold() not in excluded}
                if cookies := response.headers.get_list("set-cookie"):
                    response_headers["set-cookie"] = "\n".join(cookies)
                await route.fulfill(status=response.status_code, body=bytes(body),
                                    headers=response_headers)
                return True
        except httpx.HTTPError:
            return False
    def on_navigation(self, frame):
        self.binding = None
        self.revision += 1
        if frame == self.page.main_frame and not self.allowed(frame.url):
            self.stop("navigation_blocked")

    async def navigate_web(self, url, receipt=None):
        from playwright.async_api import Error, TimeoutError

        if not self.allowed(url):
            raise BrowserRefused("origin_not_approved")
        self.binding = None
        self.blocked_navigation = False
        try:
            if receipt is None:
                response = await self.page.goto(url, wait_until="domcontentloaded", timeout=10000)
            else:
                response = await receipt.dispatch(self.page.goto, url, wait_until="domcontentloaded", timeout=10000)
        except Error as exc:
            if self.blocked_navigation:
                raise BrowserRefused("navigation_blocked") from None
            self.checkpoint()
            message = str(exc).casefold()
            if "certificate" in message or "err_cert_" in message:
                raise BrowserRefused("navigation_certificate_error") from None
            if isinstance(exc, TimeoutError):
                raise BrowserRefused("navigation_timeout") from None
            raise BrowserRefused("navigation_failed") from None
        self.checkpoint()
        if response is not None and response.status >= 400:
            raise BrowserRefused("navigation_http_error")

    def status(self, outcome="observed", *, include_preview=False):
        result = {"success": True, "outcome": outcome, "url": self.page.url, "viewport": VIEWPORT,
                "browser_engine": self.engine, "browser_version": self.browser.version,
                "pointer": dict(zip(("x", "y"), self.pointer)) if self.pointer is not None else None}
        if include_preview and self.preview_url is not None:
            result["preview_url"] = self.preview_url
        return result

    async def preview_frame(self):
        from playwright.async_api import Error

        if self.lock.locked():
            return None
        async with self.lock:
            if self.reason is not None or not self.allowed(self.page.url):
                return None
            revision = self.revision
            try:
                png = await self.page.screenshot(scale="css", timeout=1000)
            except Error:
                return None
            if self.reason is None and self.revision == revision and self.allowed(self.page.url):
                return render_screenshot(png, self.pointer, None)
            return None

    async def observe_viewport(self, region):
        box = None
        if region is not None:
            x, y, width, height = (region[key] for key in ("x", "y", "width", "height"))
            if x + width > WIDTH or y + height > HEIGHT:
                raise BrowserRefused("region_outside_viewport")
            box = x, y, x + width, y + height
        self.binding = None
        self.controls = None
        for _ in range(2):
            revision = self.revision
            png = await self.page.screenshot(scale="css", timeout=5000)
            self.checkpoint()
            if self.revision == revision and self.allowed(self.page.url):
                self.observed_region = box
                self.observed_png = png
                self.binding = secrets.token_hex(24)
                result = {**self.status(), "binding": self.binding}
                if region is not None:
                    result["region"] = region
                return result, render_screenshot(png, self.pointer, box)
        raise BrowserRefused("page_changed")

    async def observe_controls(self, query):
        from playwright.async_api import Error

        self.binding = None
        self.controls = None
        revision = self.revision
        try:
            snapshot = await self.page.aria_snapshot(mode="ai", depth=32, timeout=3000)
        except Error as exc:
            raise BrowserRefused(self.reason or "snapshot_unavailable") from exc
        self.checkpoint()
        if revision != self.revision or not self.allowed(self.page.url):
            raise BrowserRefused("page_changed")
        self.controls, truncated = controls_from_snapshot(snapshot, query.casefold().strip())
        self.binding = secrets.token_hex(24)
        return {**self.status(), "binding": self.binding, "controls": list(self.controls.values()),
                "truncated": truncated}, None

    async def run_tool(self, name, args, receipt):
        async with self.lock:
            self.checkpoint()
            if name == "browser_status":
                return self.status(include_preview=True), None
            if name == "browser_snapshot":
                return await self.observe_controls(args.get("query", ""))
            if name == "browser_screenshot":
                return await self.observe_viewport(args.get("region"))
            if name == "browser_wait_text":
                return await wait_for_text(self, args), None
            if name == "browser_navigate":
                await self.navigate_web(args["url"], receipt)
                return self.status("observed"), None
            if self.binding is None or args["binding"] != self.binding:
                raise BrowserRefused("stale_binding")
            controls = self.controls
            if (name in REF_ACTIONS) != (controls is not None):
                raise BrowserRefused("wrong_observation_type")
            self.binding = None
            self.controls = None
            if not self.allowed(self.page.url):
                raise BrowserRefused("navigation_blocked")
            if name in REF_ACTIONS:
                return await act_on_control(self, name, args, controls, receipt), None

            if "x" in args:
                if self.observed_region is not None:
                    x1, y1, x2, y2 = self.observed_region
                    if not (x1 <= args["x"] < x2 and y1 <= args["y"] < y2):
                        raise BrowserRefused("point_outside_observed_region")
                point = (args["x"], args["y"])
                revision = self.revision
                if name in {"browser_click", "browser_scroll"}:
                    fresh = await self.page.screenshot(scale="css", timeout=3000)
                    self.checkpoint()
                    if self.revision != revision or not same_target_pixels(
                        self.observed_png, fresh, point, self.observed_region
                    ):
                        raise BrowserRefused("target_pixels_changed")
                    hit = await self.page.evaluate_handle("([x,y]) => document.elementFromPoint(x,y)", point)
                    try:
                        await self.page.mouse.move(*point)
                        self.pointer = point
                        self.checkpoint()
                        if self.revision != revision or not await hit.evaluate(
                            "(el, [x,y]) => el && el.isConnected && document.elementFromPoint(x,y) === el", point
                        ):
                            raise BrowserRefused("target_changed")
                        self.checkpoint()
                    finally:
                        with suppress(Exception):
                            await hit.dispose()
                else:
                    await receipt.dispatch(self.page.mouse.move, *point)
                    self.pointer = point
                self.checkpoint()
                if self.revision != revision:
                    raise BrowserRefused("page_changed")
                if name == "browser_click":
                    await receipt.dispatch(self.page.mouse.click, *point, button=args["button"])
                elif name == "browser_scroll":
                    await receipt.dispatch(self.page.mouse.wheel, args["delta_x"], args["delta_y"])
            elif name == "browser_type":
                revision = self.revision
                editable = self.page.locator(":focus").first
                if not await editable.count() or not await editable.is_editable():
                    raise BrowserRefused("no_editable_focus")
                self.checkpoint()
                if self.revision != revision:
                    raise BrowserRefused("page_changed")
                await receipt.dispatch(self.page.keyboard.insert_text, args["text"])
            elif name == "browser_press":
                await receipt.dispatch(self.page.keyboard.press, args["key"])
            self.checkpoint()
            return {**self.status("executed_unverified"), "action_executed": receipt.executed}, None


def make_web_server(session):
    server = Server("icon-control-web", version=__version__)

    @server.list_tools()
    async def list_tools():
        return [Tool(name=name, description=description, inputSchema=fields)
                for name, (description, fields) in TOOLS.items()]

    @server.call_tool(validate_input=False)
    async def call_tool(name, args):
        png = None
        receipt = ActionReceipt()
        try:
            validator = VALIDATORS.get(name)
            if validator is None or not validator.is_valid(args):
                result = refused("invalid_browser_call")
            elif name == "browser_stop":
                session.stop("user_stop")
                await asyncio.shield(session.close_task)
                result = {"success": True, "outcome": "stopped", "code": session.reason}
            else:
                async with asyncio.timeout(12):
                    result, png = await session.run_tool(name, args, receipt)
        except BrowserRefused as exc:
            result = receipt.failure(str(exc))
        except asyncio.CancelledError:
            session.stop("request_cancelled")
            raise
        except Exception:
            session.stop("browser_action_failed")
            result = receipt.failure(session.reason)
        content = [TextContent(type="text", text=json.dumps(result, ensure_ascii=True))]
        if png is not None:
            content.append(ImageContent(type="image", data=base64.b64encode(png).decode("ascii"), mimeType="image/png"))
        return CallToolResult(isError=not result["success"], content=content)

    return server


async def run_web_stdio(url, origins, engine, preview=False):
    import httpx
    from playwright.async_api import async_playwright

    proxy = BrowserProxy(origins)
    async with (
        stdio_server() as (read, write),
        async_playwright() as playwright,
        proxy.serve() as settings,
        AsyncExitStack() as resources,
    ):
        offline = engine == "webkit"
        fetch = None
        if offline:
            proxy_config = httpx.Proxy(settings["server"], auth=(settings["username"], settings["password"]))
            fetch = await resources.enter_async_context(httpx.AsyncClient(
                proxy=proxy_config, trust_env=False, follow_redirects=False, timeout=8,
            ))
        browser = await launch_browser(playwright, engine, settings)
        context = await browser.new_context(viewport=VIEWPORT, device_scale_factor=1,
                                            service_workers="block", accept_downloads=False, offline=offline)
        page = await context.new_page()
        session = WebSession(browser, context, page, origins, engine, fetch)
        if preview:
            session.preview_url = await resources.enter_async_context(BrowserPreview(session).serve())
        watcher = asyncio.create_task(session.watch_stop())
        try:
            await context.route("**/*", session.route)
            await context.route_web_socket("**/*", lambda socket: socket.close())
            try:
                session.checkpoint()
                await session.navigate_web(url)
            except BrowserRefused as exc:
                session.stop(str(exc))
            except Exception:
                session.stop("browser_start_failed")
            server = make_web_server(session)
            await server.run(read, write, server.create_initialization_options())
        finally:
            watcher.cancel()
            with suppress(asyncio.CancelledError):
                await watcher
            session.stop("transport_closed")
            await session.close_task
