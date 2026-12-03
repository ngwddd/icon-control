"""Read-only loopback viewer for an independent browser session."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
import hmac
import secrets


HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Icon Control · Live browser</title>
<style>
  html { color-scheme: dark; background: #111827; color: #f3f4f6; }
  body { margin: 0; font: 15px system-ui, sans-serif; }
  header { display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; padding:14px 20px; }
  #state { color:#b8c5d6; }
  main { display:grid; place-items:start center; padding:0 12px 12px; }
  img { max-width:100%; max-height:calc(100vh - 72px); object-fit:contain; border-radius:8px; }
</style>
<header><strong>Icon Control · Live browser</strong><span id="state" role="status">Connecting</span></header>
<main><img id="frame" alt="Live browser view with the AI pointer" hidden draggable="false"></main>
<script src="/viewer.js"></script></html>"""

SCRIPT = """const token = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
const frame = document.querySelector("#frame");
const state = document.querySelector("#state");
let imageUrl, failures = 0;
async function update() {
  if (document.hidden) {
    setTimeout(update, 400);
    return;
  }
  try {
    const response = await fetch("/frame", {headers: {Authorization: "Bearer " + token}, cache: "no-store"});
    if (response.status === 401 || response.status === 410) {
      state.textContent = response.status === 410 ? "Session stopped" : "Open the preview link from Icon Control";
      frame.hidden = true;
      return;
    }
    if (response.ok) {
      const next = URL.createObjectURL(await response.blob());
      frame.src = next;
      if (imageUrl) URL.revokeObjectURL(imageUrl);
      imageUrl = next;
      frame.hidden = false;
      state.textContent = "Live · Read-only";
    }
    failures = 0;
  } catch {
    state.textContent = "Connection lost";
    if (++failures >= 3) {
      frame.hidden = true;
      return;
    }
  }
  setTimeout(update, 320);
}
update();"""


class BrowserPreview:
    def __init__(self, session):
        self.session = session
        self.token = "Bearer " + secrets.token_urlsafe(32)
        self.clients = set()

    @asynccontextmanager
    async def serve(self):
        listener = await asyncio.start_server(self.handle, "127.0.0.1", limit=8192)
        port = listener.sockets[0].getsockname()[1]
        self.host = f"127.0.0.1:{port}"
        try:
            async with listener:
                yield f"http://{self.host}/#{self.token.removeprefix('Bearer ')}"
        finally:
            clients = tuple(self.clients)
            for client in clients:
                client.cancel()
            await asyncio.gather(*clients, return_exceptions=True)

    async def handle(self, reader, writer):
        task = asyncio.current_task()
        self.clients.add(task)
        try:
            async with asyncio.timeout(3):
                request, *lines = (await reader.readuntil(b"\r\n\r\n"))[:-4].decode("ascii").split("\r\n")
                headers = dict((key.lower(), val.strip()) for key, val in (line.split(":", 1) for line in lines))
                method, path, _ = request.split(" ")
                if method != "GET" or headers.get("host") != self.host:
                    result = "403 Forbidden", "text/plain", b"Forbidden"
                elif path == "/":
                    result = "200 OK", "text/html; charset=utf-8", HTML.encode()
                elif path == "/viewer.js":
                    result = "200 OK", "application/javascript; charset=utf-8", SCRIPT.encode()
                elif path != "/frame":
                    result = "404 Not Found", "text/plain", b"Not found"
                elif not hmac.compare_digest(headers.get("authorization", ""), self.token):
                    result = "401 Unauthorized", "text/plain", b"Unauthorized"
                elif self.session.reason is not None:
                    result = "410 Gone", "text/plain", b"Session stopped"
                else:
                    png = await self.session.preview_frame()
                    result = ("200 OK", "image/png", png) if png else ("204 No Content", "text/plain", b"")
                status, kind, body = result
                writer.write(f"HTTP/1.1 {status}\r\nContent-Type: {kind}\r\nContent-Length: {len(body)}\r\n"
                             "Connection: close\r\nCache-Control: no-store\r\nReferrer-Policy: no-referrer\r\n"
                             "X-Content-Type-Options: nosniff\r\n"
                             "Content-Security-Policy: default-src 'none'; script-src 'self'; "
                             "style-src 'unsafe-inline'; connect-src 'self'; img-src blob:; frame-ancestors 'none'\r\n\r\n"
                             .encode("ascii") + body)
                await writer.drain()
        except (ValueError, OSError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            self.clients.discard(task)
            writer.close()
