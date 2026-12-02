"""Opt-in MCP server for one owned headless test document."""
from __future__ import annotations

import asyncio
from contextlib import suppress
import json
import secrets

from jsonschema import Draft202012Validator
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, TextContent, Tool

from computer_mcp import __version__, security
from computer_mcp.browser_test_site import BrowserRefused, MAX_PATH_LENGTH, TEST_PATH

FIXTURES = ("controls", "secondary")
ORIGIN = "http://icon-control-fixture.invalid"
ACTION_TIMEOUT = 4
STOP_INTERVAL = 0.05

FIXTURE_HTML = """<!doctype html>
<meta charset="utf-8">
<title>Icon Control fixture</title>
<style>html { scroll-behavior: auto } body { min-height: 3000px }</style>
<button id="click">Increment</button>
<output id="count">0</output>
<label>Text <textarea id="text"></textarea></label>
<script>
const count = document.querySelector('#count');
document.querySelector('#click').addEventListener('click', () => {
    count.textContent = String(Number(count.textContent) + 1);
});
</script>"""

# The handle belongs to the original document's execution context. The check and
# DOM action run in the same synchronous browser task, with no selector from MCP.
DOCUMENT_ACTION = r"""expectedUrl => ({name, value}) => {
    if (location.href !== expectedUrl) throw new Error('Document changed');
    const unique = (selector, type) => {
        const matches = document.querySelectorAll(selector);
        if (matches.length !== 1 || !(matches[0] instanceof type))
            throw new Error('Invalid test control');
        return matches[0];
    };
    const button = unique('#click', HTMLButtonElement);
    const count = unique('#count', HTMLOutputElement);
    const text = unique('#text', HTMLTextAreaElement);

    const initialCount = Number(count.textContent);
    if (!Number.isSafeInteger(initialCount)) throw new Error('Invalid counter');
    const before = {count: initialCount, text: text.value, scroll_y: scrollY};
    if (name === 'browser_click') {
        if (button.matches(':disabled') || !Number.isSafeInteger(before.count + 1))
            throw new Error('Click unavailable');
        button.click();
        if (Number(count.textContent) !== before.count + 1) throw new Error('Click failed');
    } else if (name === 'browser_type') {
        if (text.matches(':disabled') || text.readOnly) throw new Error('Input unavailable');
        const normalized = value.replace(/\r\n?/g, '\n');
        text.value = normalized;
        text.dispatchEvent(new InputEvent('input', {bubbles: true, data: normalized}));
        if (text.value !== normalized) throw new Error('Input failed');
    } else if (name === 'browser_scroll') {
        const max = document.documentElement.scrollHeight - innerHeight;
        const expected = Math.max(0, Math.min(max, before.scroll_y + value));
        scrollBy({top: value, behavior: 'instant'});
        if (scrollY !== expected) throw new Error('Scroll failed');
    }
    return {count: Number(count.textContent), text: text.value, scroll_y: scrollY};
}"""


def schema(**fields):
    return {
        "type": "object", "additionalProperties": False,
        "properties": fields, "required": list(fields),
    }


BINDING = {"type": "string", "pattern": "^[0-9a-f]{48}$"}
TOOLS = {
    "browser_status": ("Read the selected fixture and its current document binding.", schema()),
    "browser_click": ("Increment the selected fixture counter.", schema(binding=BINDING)),
    "browser_type": ("Set the selected fixture text.", schema(
        binding=BINDING, value={"type": "string", "maxLength": 4096}
    )),
    "browser_scroll": ("Scroll the selected fixture by CSS pixels.", schema(
        binding=BINDING, value={"type": "integer", "minimum": -1500, "maximum": 1500}
    )),
    "browser_navigate": ("Navigate the same page to a named offline fixture and renew its binding.",
                         schema(binding=BINDING, fixture={"enum": list(FIXTURES)})),
    "browser_stop": ("Permanently stop and close the owned browser session.", schema()),
}


LOCAL_NAVIGATION = ("Navigate the selected tab within the authorized test site and renew its binding.",
                    schema(binding=BINDING, path={"type": "string", "maxLength": MAX_PATH_LENGTH,
                                                  "pattern": "^" + TEST_PATH + "$"}))
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class BrowserSession:
    def __init__(self, browser, context, page, local_site=None):
        self.browser = browser
        self.local_site = local_site
        self.page = page
        self.fixture = None
        self.binding = None
        self.document = None
        self.reason = None
        self.close_task = None
        self.navigation_url = None
        self.navigation_body = None
        self.fetch_task = None
        self.url = None
        self.lock = asyncio.Lock()
        self.stop_file = security.data_home() / "state" / "emergency-stop.json"

        context.on("page", lambda _: self.stop("unexpected_page"))
        browser.on("disconnected", lambda _: self.stop("browser_disconnected"))
        page.on("close", lambda _: self.stop("page_closed"))
        page.on("crash", lambda _: self.stop("page_crashed"))
        page.on("framenavigated", self.on_navigation)

    async def route(self, route):
        request = route.request
        navigation = request.is_navigation_request()
        if (self.reason is None and self.navigation_body is not None
                and request.url == self.navigation_url and request.method == "GET"
                and navigation and request.frame == self.page.main_frame):
            body, self.navigation_body = self.navigation_body, None
            await route.fulfill(content_type="text/html; charset=utf-8", body=body,
                                headers={"Content-Security-Policy": CSP})
            return
        if navigation:
            self.stop("unauthorized_navigation")
        await route.abort()

    def on_navigation(self, frame):
        if frame != self.page.main_frame or frame.url != self.navigation_url:
            self.stop("document_changed")

    def stop(self, reason):
        if self.reason is None:
            self.reason = reason
            self.binding = None
            if self.fetch_task is not None and self.fetch_task is not asyncio.current_task():
                self.fetch_task.cancel()
            self.close_task = asyncio.create_task(self.close())

    async def close(self):
        # A disconnected browser is already unusable. Playwright's outer
        # context manager also stops the driver if a close fails or times out.
        with suppress(Exception):
            await asyncio.wait_for(self.browser.close(), ACTION_TIMEOUT)

    def check_stop(self):
        try:
            self.stop_file.stat()
        except FileNotFoundError:
            return
        except OSError:
            self.stop("stop_state_unavailable")
        else:
            self.stop("emergency_stop")

    async def watch_stop(self):
        while self.reason is None:
            self.check_stop()
            await asyncio.sleep(STOP_INTERVAL)

    def checkpoint(self):
        self.check_stop()
        if self.reason is not None:
            raise BrowserRefused(self.reason)

    async def read_document(self, target):
        self.fetch_task = asyncio.create_task(self.local_site.read(target, self.checkpoint))
        try:
            return await self.fetch_task
        except asyncio.CancelledError:
            if self.reason is not None and not asyncio.current_task().cancelling():
                raise BrowserRefused(self.reason) from None
            raise
        finally:
            self.fetch_task = None

    async def navigate(self, target):
        self.binding = None
        self.document = None
        if self.local_site is None:
            url, body = f"{ORIGIN}/{target}", FIXTURE_HTML
        else:
            url, body = await self.read_document(target)
        self.checkpoint()
        self.navigation_url = url
        self.navigation_body = body
        try:
            response = await self.page.goto(url, wait_until="load")
            if response is None or not response.ok or self.page.url != url:
                raise RuntimeError("Test document navigation failed")
            self.document = await self.page.evaluate_handle(DOCUMENT_ACTION, url)
            self.check_stop()
            if self.reason is not None:
                raise RuntimeError("Stopped during document binding")
            self.fixture = target if self.local_site is None else None
            self.url = url
            self.binding = secrets.token_hex(24)
        finally:
            self.navigation_url = None
            self.navigation_body = None

    async def execute(self, name, arguments):
        async with self.lock:
            self.check_stop()
            if self.reason is not None:
                return refused(self.reason)
            if name != "browser_status" and arguments["binding"] != self.binding:
                self.stop("stale_binding")
                return refused(self.reason)
            if name == "browser_navigate":
                await self.navigate(arguments["fixture" if self.local_site is None else "path"])
            else:
                self.checkpoint()
            state = await self.document.evaluate("(act, args) => act(args)", {
                "name": name, "value": arguments.get("value"),
            })
            self.check_stop()
            if self.reason is not None:
                self.binding = None
                return refused(self.reason, uncertain=name != "browser_status")
            return {
                "success": True, "outcome": "observed" if name == "browser_status" else "verified",
                "action_executed": name != "browser_status",
                "binding": self.binding, **state,
                **({"fixture": self.fixture} if self.local_site is None else {"url": self.url}),
            }


def refused(code, *, uncertain=False):
    return {"success": False, "code": code, "outcome": "failed" if uncertain else "refused",
            "action_executed": None if uncertain else False}


def make_server(session, *, local=False):
    specs = TOOLS
    if local:
        specs = {**TOOLS, "browser_navigate": LOCAL_NAVIGATION,
                 "browser_status": ("Read the selected test document and its binding.", schema())}
    server = Server("icon-control-browser", version=__version__)

    @server.list_tools()
    async def list_tools():
        return [Tool(name=name, description=description, inputSchema=input_schema)
                for name, (description, input_schema) in specs.items()]

    @server.call_tool(validate_input=False)
    async def call_tool(name, arguments):
        spec = specs.get(name)
        try:
            if spec is None or not Draft202012Validator(spec[1]).is_valid(arguments):
                session.stop("invalid_browser_call")
                result = refused("invalid_browser_call")
            elif name == "browser_stop":
                session.stop("user_stop")
                result = {"success": True, "outcome": "stopped", "code": session.reason}
            else:
                async with asyncio.timeout(ACTION_TIMEOUT):
                    result = await session.execute(name, arguments)
        except asyncio.CancelledError:
            session.stop("request_cancelled")
            raise
        except BrowserRefused as exc:
            session.stop(str(exc))
            result = refused(session.reason)
        except Exception:
            session.stop("browser_action_failed")
            result = refused(session.reason, uncertain=name != "browser_status")
        return CallToolResult(isError=not result["success"], content=[
            TextContent(type="text", text=json.dumps(result, ensure_ascii=True))
        ])

    return server


async def run_stdio(fixture, local_site=None):
    from playwright.async_api import async_playwright

    # No desktop MCP, connectors, permission UI, persistent profile or remote
    # debugging endpoint is used by this transport.
    async with stdio_server() as (read_stream, write_stream), async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True, chromium_sandbox=True)
        context = await browser.new_context(offline=True, service_workers="block",
                                            accept_downloads=False)
        page = await context.new_page()
        session = BrowserSession(browser, context, page, local_site)
        watcher = asyncio.create_task(session.watch_stop())
        try:
            session.check_stop()
            if session.reason is None:
                await context.route("**/*", session.route)
                try:
                    async with asyncio.timeout(ACTION_TIMEOUT):
                        await session.navigate(fixture if local_site is None else local_site.path)
                except BrowserRefused as exc:
                    session.stop(str(exc))
                except Exception:
                    session.stop("browser_start_failed")
            server = make_server(session, local=local_site is not None)
            await server.run(read_stream, write_stream, server.create_initialization_options())
        finally:
            watcher.cancel()
            with suppress(asyncio.CancelledError):
                await watcher
            session.stop("transport_closed")
            await session.close_task
