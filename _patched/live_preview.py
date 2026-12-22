"""Unified read-only loopback Live Preview for all background backends.

Generalized from browser_preview.py (v1.4.6):
  - Binds strictly to 127.0.0.1 on an ephemeral port (0).
  - Authenticates every frame/state request with a session Bearer token
    passed via URL fragment (#<token>) and immediately stripped from location.
  - Displays the latest frame from bg_window, cdp_browser, or remote_seat,
    plus an animated virtual AI cursor marker and live intent status bar.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import secrets
import threading
import time
from typing import Any

_HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Icon Control v1.5.0 · Background Live Preview</title>
<style>
  html { color-scheme: dark; background: #0f172a; color: #f1f5f9; font-family: system-ui, sans-serif; }
  body { margin: 0; }
  header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
           padding: 12px 18px; background: #1e293b; border-bottom: 1px solid #334155; }
  .badge { padding: 2px 8px; border-radius: 999px; font-size: 12px; background: #0284c7; color: #fff; }
  #meta { font-size: 13px; color: #cbd5e1; }
  main { display: flex; justify-content: center; padding: 14px; }
  .stage { position: relative; display: inline-block; max-width: 100%; }
  #frame { max-width: 100%; max-height: calc(100vh - 86px); border-radius: 8px; border: 1px solid #334155; display: block; }
  #cursor { position: absolute; width: 22px; height: 22px; border-radius: 50%; pointer-events: none;
            transform: translate(-50%, -50%); border: 3px solid #38bdf8; box-shadow: 0 0 12px #38bdf8;
            display: none; transition: left 120ms ease, top 120ms ease; }
  #cursor.type { border-color: #fb923c; box-shadow: 0 0 12px #fb923c; }
</style>
<header>
  <div><strong>Icon Control · Background Preview</strong> <span id="backend" class="badge">idle</span></div>
  <div id="meta">Connecting...</div>
</header>
<main>
  <div class="stage">
    <img id="frame" alt="Background frame" hidden draggable="false">
    <div id="cursor"></div>
  </div>
</main>
<script src="/viewer.js"></script></html>"""

_SCRIPT = """const token = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
const frame = document.querySelector("#frame");
const meta = document.querySelector("#meta");
const badge = document.querySelector("#backend");
const cursor = document.querySelector("#cursor");
let imageUrl = null;

async function tick() {
  if (document.hidden) { setTimeout(tick, 400); return; }
  const headers = { Authorization: "Bearer " + token };
  try {
    const stResp = await fetch("/state", { headers, cache: "no-store" });
    if (stResp.status === 401 || stResp.status === 410) {
      meta.textContent = "Preview stopped or unauthorized";
      frame.hidden = true;
      return;
    }
    if (stResp.ok) {
      const st = await stResp.json();
      badge.textContent = st.backend || "idle";
      const parts = [st.title || "No window yet"];
      if (st.intent) parts.push("Intent: " + st.intent);
      if (st.last_action) parts.push("Action: " + st.last_action);
      meta.textContent = parts.join(" · ");
      if (st.cursor && st.width && st.height && typeof st.cursor.x === "number") {
        cursor.style.left = (st.cursor.x / st.width * 100) + "%";
        cursor.style.top = (st.cursor.y / st.height * 100) + "%";
        cursor.className = st.cursor.kind === "type" ? "type" : "";
        cursor.style.display = "block";
      } else {
        cursor.style.display = "none";
      }
    }
    const imgResp = await fetch("/frame", { headers, cache: "no-store" });
    if (imgResp.ok) {
      const next = URL.createObjectURL(await imgResp.blob());
      frame.src = next;
      if (imageUrl) URL.revokeObjectURL(imageUrl);
      imageUrl = next;
      frame.hidden = false;
    }
  } catch (_) {}
  setTimeout(tick, 300);
}
tick();"""


class _PreviewState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.token: str = ""
        self.url: str | None = None
        self.frame_bytes: bytes | None = None
        self.mime: str = "image/jpeg"
        self.meta: dict[str, Any] = {
            "backend": "idle",
            "title": "",
            "hwnd": None,
            "intent": "",
            "last_action": "",
            "cursor": None,
            "width": 0,
            "height": 0,
            "updated_at": 0.0,
        }


_STATE = _PreviewState()


def _authorized(headers) -> bool:
    auth = headers.get("Authorization") or ""
    if not auth.startswith("Bearer "):
        return False
    return hmac.compare_digest(auth[7:].strip(), _STATE.token)


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/":
            self._send(200, _HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if self.path == "/viewer.js":
            self._send(200, _SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8")
            return
        if self.path == "/state":
            if not _authorized(self.headers):
                self._send(401, b'{"error":"unauthorized"}', "application/json")
                return
            with _STATE.lock:
                payload = json.dumps(_STATE.meta, ensure_ascii=False).encode("utf-8")
            self._send(200, payload, "application/json")
            return
        if self.path == "/frame":
            if not _authorized(self.headers):
                self._send(401, b"", "text/plain")
                return
            with _STATE.lock:
                data = _STATE.frame_bytes
                mime = _STATE.mime
            if not data:
                self._send(204, b"", "text/plain")
                return
            self._send(200, data, mime)
            return
        self._send(404, b"not found", "text/plain")


def start() -> dict[str, Any]:
    with _STATE.lock:
        if _STATE.server is not None:
            return {"ok": True, "success": True, "running": True, "preview_url": _STATE.url}
        _STATE.token = secrets.token_urlsafe(24)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        port = srv.server_address[1]
        _STATE.server = srv
        _STATE.url = f"http://127.0.0.1:{port}/#{_STATE.token}"
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        t.start()
        _STATE.thread = t
        return {"ok": True, "success": True, "running": True, "preview_url": _STATE.url}


def stop() -> dict[str, Any]:
    with _STATE.lock:
        srv = _STATE.server
        _STATE.server = None
        _STATE.thread = None
        _STATE.url = None
        _STATE.token = ""
    if srv is not None:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
    return {"ok": True, "success": True, "running": False, "preview_url": None}


def status() -> dict[str, Any]:
    with _STATE.lock:
        return {
            "ok": True,
            "running": _STATE.server is not None,
            "preview_url": _STATE.url,
            "has_frame": _STATE.frame_bytes is not None,
            "meta": dict(_STATE.meta),
        }


def publish_frame(
    data: bytes,
    *,
    mime: str = "image/jpeg",
    backend: str = "bg_window",
    title: str = "",
    hwnd: int | None = None,
    width: int = 0,
    height: int = 0,
) -> None:
    with _STATE.lock:
        _STATE.frame_bytes = bytes(data)
        _STATE.mime = mime
        _STATE.meta.update(
            backend=backend,
            title=title,
            hwnd=hwnd,
            width=int(width),
            height=int(height),
            updated_at=time.time(),
        )


def record_event(
    *,
    backend: str,
    action: str,
    hwnd: int | None = None,
    title: str = "",
    intent: str = "",
    cursor: dict[str, Any] | None = None,
) -> None:
    with _STATE.lock:
        _STATE.meta.update(
            backend=backend,
            last_action=action,
            hwnd=hwnd,
            title=title or _STATE.meta.get("title", ""),
            intent=intent or _STATE.meta.get("intent", ""),
            cursor=cursor,
            updated_at=time.time(),
        )
