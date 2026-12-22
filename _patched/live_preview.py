"""Unified loopback Live Preview v2 Console for all background backends.

Features (v1.5.1):
  - Binds strictly to 127.0.0.1 on an ephemeral port (0).
  - Authenticates every frame/state/control request with a session Bearer token
    passed via URL fragment (#<token>) and immediately stripped from location.
  - Displays live frames from bg_window, cdp_browser, or remote_seat,
    animated virtual AI cursor (cyan click / orange typing), live intent bar,
    one-click Pause / Resume execution gate, and a 30-entry action timeline.
"""
from __future__ import annotations

from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import secrets
import threading
import time
from typing import Any

_HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Icon Control v1.5.1 · Background Console</title>
<style>
  html { color-scheme: dark; background: #0f172a; color: #f1f5f9; font-family: system-ui, sans-serif; }
  body { margin: 0; }
  header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
           padding: 12px 18px; background: #1e293b; border-bottom: 1px solid #334155; }
  .left { display: flex; align-items: center; gap: 10px; }
  .badge { padding: 2px 8px; border-radius: 999px; font-size: 12px; background: #0284c7; color: #fff; }
  .badge.paused { background: #dc2626; }
  .controls { display: flex; align-items: center; gap: 10px; }
  button { border: 1px solid #475569; background: #334155; color: #f8fafc; padding: 6px 12px;
           border-radius: 6px; cursor: pointer; font-size: 13px; }
  button:hover { background: #475569; }
  button.pause { border-color: #f59e0b; }
  button.resume { border-color: #22c55e; background: #166534; }
  #meta { font-size: 13px; color: #cbd5e1; }
  main { display: grid; grid-template-columns: 1fr 320px; gap: 14px; padding: 14px; align-items: start; }
  @media (max-width: 960px) { main { grid-template-columns: 1fr; } }
  .stage-wrap { display: flex; justify-content: center; }
  .stage { position: relative; display: inline-block; max-width: 100%; }
  #frame { max-width: 100%; max-height: calc(100vh - 96px); border-radius: 8px; border: 1px solid #334155; display: block; }
  #cursor { position: absolute; width: 22px; height: 22px; border-radius: 50%; pointer-events: none;
            transform: translate(-50%, -50%); border: 3px solid #38bdf8; box-shadow: 0 0 12px #38bdf8;
            display: none; transition: left 120ms ease, top 120ms ease; }
  #cursor.type { border-color: #fb923c; box-shadow: 0 0 12px #fb923c; }
  aside { background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 12px;
          max-height: calc(100vh - 96px); overflow-y: auto; }
  aside h2 { margin: 0 0 10px; font-size: 14px; color: #94a3b8; text-transform: uppercase; letter-spacing: .04em; }
  .evt { padding: 7px 8px; border-radius: 6px; background: #0f172a; margin-bottom: 6px; font-size: 12px;
         border-left: 3px solid #38bdf8; }
  .evt.fail { border-left-color: #ef4444; }
  .evt .top { display: flex; justify-content: space-between; color: #e2e8f0; font-weight: 600; }
  .evt .sub { color: #94a3b8; margin-top: 2px; word-break: break-word; }
</style>
<header>
  <div class="left">
    <strong>Icon Control · Background Console</strong>
    <span id="backend" class="badge">idle</span>
    <span id="pauseBadge" class="badge paused" hidden>PAUSED</span>
  </div>
  <div id="meta">Connecting...</div>
  <div class="controls">
    <button id="togglePause" class="pause" type="button">Pause AI</button>
  </div>
</header>
<main>
  <div class="stage-wrap">
    <div class="stage">
      <img id="frame" alt="Background frame" hidden draggable="false">
      <div id="cursor"></div>
    </div>
  </div>
  <aside>
    <h2>Action Timeline</h2>
    <div id="timeline">No actions yet</div>
  </aside>
</main>
<script src="/viewer.js"></script></html>"""

_SCRIPT = """const token = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
const frame = document.querySelector("#frame");
const meta = document.querySelector("#meta");
const badge = document.querySelector("#backend");
const pauseBadge = document.querySelector("#pauseBadge");
const toggleBtn = document.querySelector("#togglePause");
const timeline = document.querySelector("#timeline");
const cursor = document.querySelector("#cursor");
let imageUrl = null;
let pausedState = false;

toggleBtn.addEventListener("click", async () => {
  const endpoint = pausedState ? "/resume" : "/pause";
  await fetch(endpoint, { method: "POST", headers: { Authorization: "Bearer " + token } });
});

function renderTimeline(items) {
  if (!items || !items.length) { timeline.textContent = "No actions yet"; return; }
  timeline.innerHTML = "";
  for (const item of items.slice().reverse()) {
    const div = document.createElement("div");
    const bad = item.outcome && item.outcome !== "ok" && item.outcome !== "verified_success";
    div.className = "evt" + (bad ? " fail" : "");
    const top = document.createElement("div");
    top.className = "top";
    top.textContent = `[${item.backend || "?"}] ${item.action || ""}` + (item.elapsed_ms ? ` (${item.elapsed_ms}ms)` : "");
    const sub = document.createElement("div");
    sub.className = "sub";
    sub.textContent = [item.title, item.intent, item.outcome].filter(Boolean).join(" · ");
    div.appendChild(top);
    div.appendChild(sub);
    timeline.appendChild(div);
  }
}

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
      pausedState = Boolean(st.paused);
      pauseBadge.hidden = !pausedState;
      toggleBtn.textContent = pausedState ? "Resume AI" : "Pause AI";
      toggleBtn.className = pausedState ? "resume" : "pause";
      badge.textContent = st.backend || "idle";
      const parts = [st.title || "No window yet"];
      if (st.intent) parts.push("Intent: " + st.intent);
      if (st.last_action) parts.push("Action: " + st.last_action);
      meta.textContent = parts.join(" · ");
      renderTimeline(st.timeline || []);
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
        self.paused: bool = False
        self.pause_reason: str = ""
        self.timeline: deque[dict[str, Any]] = deque(maxlen=30)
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


def is_paused() -> bool:
    with _STATE.lock:
        return bool(_STATE.paused)


def pause(reason: str = "Paused by user") -> dict[str, Any]:
    with _STATE.lock:
        _STATE.paused = True
        _STATE.pause_reason = str(reason or "Paused by user")
        return {"ok": True, "success": True, "paused": True, "reason": _STATE.pause_reason}


def resume() -> dict[str, Any]:
    with _STATE.lock:
        _STATE.paused = False
        _STATE.pause_reason = ""
        return {"ok": True, "success": True, "paused": False}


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

    def do_POST(self) -> None:  # noqa: N802
        if not _authorized(self.headers):
            self._send(401, b'{"error":"unauthorized"}', "application/json")
            return
        if self.path == "/pause":
            out = pause("Paused via Live Preview console")
            self._send(200, json.dumps(out).encode("utf-8"), "application/json")
            return
        if self.path == "/resume":
            out = resume()
            self._send(200, json.dumps(out).encode("utf-8"), "application/json")
            return
        self._send(404, b'{"error":"not found"}', "application/json")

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
                snapshot = dict(_STATE.meta)
                snapshot["paused"] = _STATE.paused
                snapshot["pause_reason"] = _STATE.pause_reason
                snapshot["timeline"] = list(_STATE.timeline)
                payload = json.dumps(snapshot, ensure_ascii=False).encode("utf-8")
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
            return {"ok": True, "success": True, "running": True, "paused": _STATE.paused, "preview_url": _STATE.url}
        _STATE.token = secrets.token_urlsafe(24)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        port = srv.server_address[1]
        _STATE.server = srv
        _STATE.url = f"http://127.0.0.1:{port}/#{_STATE.token}"
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        t.start()
        _STATE.thread = t
        return {"ok": True, "success": True, "running": True, "paused": _STATE.paused, "preview_url": _STATE.url}


def stop() -> dict[str, Any]:
    with _STATE.lock:
        srv = _STATE.server
        _STATE.server = None
        _STATE.thread = None
        _STATE.url = None
        _STATE.token = ""
        _STATE.paused = False
        _STATE.pause_reason = ""
    if srv is not None:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
    return {"ok": True, "success": True, "running": False, "paused": False, "preview_url": None}


def status() -> dict[str, Any]:
    with _STATE.lock:
        return {
            "ok": True,
            "running": _STATE.server is not None,
            "paused": _STATE.paused,
            "pause_reason": _STATE.pause_reason,
            "preview_url": _STATE.url,
            "has_frame": _STATE.frame_bytes is not None,
            "timeline_count": len(_STATE.timeline),
            "timeline": list(_STATE.timeline)[-10:],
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
    outcome: str = "ok",
    elapsed_ms: float | None = None,
) -> None:
    now = time.time()
    with _STATE.lock:
        resolved_title = title or _STATE.meta.get("title", "")
        _STATE.meta.update(
            backend=backend,
            last_action=action,
            hwnd=hwnd,
            title=resolved_title,
            intent=intent or _STATE.meta.get("intent", ""),
            cursor=cursor,
            updated_at=now,
        )
        _STATE.timeline.append({
            "ts": round(now, 3),
            "backend": backend,
            "action": action,
            "hwnd": hwnd,
            "title": resolved_title,
            "intent": intent,
            "outcome": outcome,
            "elapsed_ms": elapsed_ms,
        })
