"""Unified loopback Live Preview v3 Control Dashboard for all background backends.

Features (v1.5.2):
  - Binds strictly to 127.0.0.1 on an ephemeral port (0).
  - Authenticates every frame/state/control request with a session Bearer token
    passed via URL fragment (#<token>) and immediately stripped from location.
  - Displays live frames from bg_window, cdp_browser, or remote_seat,
    animated virtual AI cursor (cyan click / orange typing), live intent bar,
    Human Handoff banner (for login/CAPTCHA), one-click Pause/Resume & Emergency Stop,
    one-click persistent CDP browser launch, client MCP config generator, and
    a 30-entry action timeline.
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
<title>Icon Control v1.5.2 · Background Control Center</title>
<style>
  html { color-scheme: dark; background: #0f172a; color: #f1f5f9; font-family: system-ui, sans-serif; }
  body { margin: 0; }
  header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
           padding: 12px 18px; background: #1e293b; border-bottom: 1px solid #334155; }
  .left, .controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .badge { padding: 2px 8px; border-radius: 999px; font-size: 12px; background: #0284c7; color: #fff; }
  .badge.paused { background: #d97706; }
  .badge.stopped { background: #dc2626; }
  button, select { border: 1px solid #475569; background: #334155; color: #f8fafc; padding: 6px 11px;
                   border-radius: 6px; cursor: pointer; font-size: 12px; }
  button:hover { background: #475569; }
  button.warn { border-color: #f59e0b; }
  button.ok { border-color: #22c55e; background: #166534; }
  button.danger { border-color: #ef4444; background: #991b1b; }
  #handoff { display: none; background: #7c2d12; border-bottom: 1px solid #f97316; padding: 10px 18px;
             align-items: center; justify-content: space-between; gap: 12px; font-size: 13px; }
  #handoff.active { display: flex; }
  #meta { font-size: 13px; color: #cbd5e1; }
  main { display: grid; grid-template-columns: 1fr 340px; gap: 14px; padding: 14px; align-items: start; }
  @media (max-width: 980px) { main { grid-template-columns: 1fr; } }
  .stage-wrap { display: flex; flex-direction: column; align-items: center; gap: 12px; }
  .stage { position: relative; display: inline-block; max-width: 100%; }
  #frame { max-width: 100%; max-height: calc(100vh - 150px); border-radius: 8px; border: 1px solid #334155; display: block; }
  #cursor { position: absolute; width: 22px; height: 22px; border-radius: 50%; pointer-events: none;
            transform: translate(-50%, -50%); border: 3px solid #38bdf8; box-shadow: 0 0 12px #38bdf8;
            display: none; transition: left 120ms ease, top 120ms ease; }
  #cursor.type { border-color: #fb923c; box-shadow: 0 0 12px #fb923c; }
  .card { background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 12px; margin-bottom: 12px; }
  .card h2 { margin: 0 0 8px; font-size: 13px; color: #94a3b8; text-transform: uppercase; letter-spacing: .04em; }
  .evt { padding: 7px 8px; border-radius: 6px; background: #0f172a; margin-bottom: 6px; font-size: 12px; border-left: 3px solid #38bdf8; }
  .evt.fail { border-left-color: #ef4444; }
  .evt .top { display: flex; justify-content: space-between; color: #e2e8f0; font-weight: 600; }
  .evt .sub { color: #94a3b8; margin-top: 2px; word-break: break-word; }
  pre { background: #0f172a; padding: 8px; border-radius: 6px; font-size: 11px; overflow-x: auto; max-height: 150px; margin: 8px 0 0; }
</style>
<header>
  <div class="left">
    <strong>Icon Control v1.5.2</strong>
    <span id="backend" class="badge">idle</span>
    <span id="pauseBadge" class="badge paused" hidden>PAUSED</span>
    <span id="stopBadge" class="badge stopped" hidden>E-STOP</span>
  </div>
  <div id="meta">Connecting...</div>
  <div class="controls">
    <button id="togglePause" class="warn" type="button">Pause AI</button>
    <button id="toggleStop" class="danger" type="button">Emergency Stop</button>
    <button id="launchCdp" type="button">Launch BG Browser</button>
  </div>
</header>
<div id="handoff">
  <span id="handoffText">Human action required</span>
  <button id="completeHandoff" class="ok" type="button">Done, Resume AI</button>
</div>
<main>
  <div class="stage-wrap">
    <div class="stage">
      <img id="frame" alt="Background frame" hidden draggable="false">
      <div id="cursor"></div>
    </div>
  </div>
  <aside>
    <div class="card">
      <h2>MCP Quick Config</h2>
      <div class="controls">
        <select id="clientSel">
          <option value="claude-desktop">Claude Desktop</option>
          <option value="claude-code">Claude Code</option>
          <option value="cursor">Cursor</option>
          <option value="antigravity">Antigravity</option>
          <option value="codex">OpenAI Codex (TOML)</option>
        </select>
        <button id="copyCfg" type="button">Copy</button>
      </div>
      <pre id="cfgSnippet">Loading...</pre>
    </div>
    <div class="card">
      <h2>Action Timeline</h2>
      <div id="timeline">No actions yet</div>
    </div>
  </aside>
</main>
<script src="/viewer.js"></script></html>"""

_SCRIPT = """const token = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
const headers = () => ({ Authorization: "Bearer " + token });
const frame = document.querySelector("#frame");
const meta = document.querySelector("#meta");
const badge = document.querySelector("#backend");
const pauseBadge = document.querySelector("#pauseBadge");
const stopBadge = document.querySelector("#stopBadge");
const toggleBtn = document.querySelector("#togglePause");
const stopBtn = document.querySelector("#toggleStop");
const launchCdpBtn = document.querySelector("#launchCdp");
const handoffBar = document.querySelector("#handoff");
const handoffText = document.querySelector("#handoffText");
const completeHandoffBtn = document.querySelector("#completeHandoff");
const clientSel = document.querySelector("#clientSel");
const copyCfgBtn = document.querySelector("#copyCfg");
const cfgSnippet = document.querySelector("#cfgSnippet");
const timeline = document.querySelector("#timeline");
const cursor = document.querySelector("#cursor");
let imageUrl = null, pausedState = false, stoppedState = false;

toggleBtn.addEventListener("click", async () => {
  await fetch(pausedState ? "/resume" : "/pause", { method: "POST", headers: headers() });
});
stopBtn.addEventListener("click", async () => {
  await fetch(stoppedState ? "/emergency-resume" : "/emergency-stop", { method: "POST", headers: headers() });
});
completeHandoffBtn.addEventListener("click", async () => {
  await fetch("/handoff-complete", { method: "POST", headers: headers() });
});
launchCdpBtn.addEventListener("click", async () => {
  launchCdpBtn.textContent = "Launching...";
  const r = await fetch("/launch-cdp", { method: "POST", headers: headers() });
  const d = await r.json();
  launchCdpBtn.textContent = d.ok ? `Browser :${d.port}` : "Launch Failed";
});
async function loadSnippet() {
  try {
    const r = await fetch("/config-snippet?client=" + encodeURIComponent(clientSel.value), { headers: headers() });
    if (r.ok) { const d = await r.json(); cfgSnippet.textContent = d.snippet || ""; }
  } catch (_) {}
}
clientSel.addEventListener("change", loadSnippet);
copyCfgBtn.addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(cfgSnippet.textContent); copyCfgBtn.textContent = "Copied!"; setTimeout(() => copyCfgBtn.textContent = "Copy", 1200); } catch (_) {}
});
loadSnippet();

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
  try {
    const stResp = await fetch("/state", { headers: headers(), cache: "no-store" });
    if (stResp.status === 401 || stResp.status === 410) {
      meta.textContent = "Control center stopped or unauthorized";
      frame.hidden = true;
      return;
    }
    if (stResp.ok) {
      const st = await stResp.json();
      pausedState = Boolean(st.paused);
      stoppedState = Boolean(st.emergency_stopped);
      pauseBadge.hidden = !pausedState;
      stopBadge.hidden = !stoppedState;
      toggleBtn.textContent = pausedState ? "Resume AI" : "Pause AI";
      toggleBtn.className = pausedState ? "ok" : "warn";
      stopBtn.textContent = stoppedState ? "Clear E-Stop" : "Emergency Stop";
      stopBtn.className = stoppedState ? "ok" : "danger";
      if (st.handoff && st.handoff.active) {
        handoffBar.className = "active";
        handoffText.textContent = "Human Handoff: " + (st.handoff.reason || "Complete action then resume");
      } else {
        handoffBar.className = "";
      }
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
    const imgResp = await fetch("/frame", { headers: headers(), cache: "no-store" });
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
        self.handoff: dict[str, Any] = {"active": False, "reason": "", "backend": "", "url": "", "requested_at": 0.0}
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
        _STATE.handoff["active"] = False
        return {"ok": True, "success": True, "paused": False}


def request_handoff(*, reason: str, backend: str = "cdp_browser", url: str = "") -> dict[str, Any]:
    """Pause background execution and raise a prominent human-handoff banner."""
    now = time.time()
    with _STATE.lock:
        _STATE.paused = True
        _STATE.pause_reason = f"Handoff: {reason}"
        _STATE.handoff = {
            "active": True,
            "reason": str(reason),
            "backend": str(backend),
            "url": str(url),
            "requested_at": now,
        }
        return dict(_STATE.handoff)


def complete_handoff() -> dict[str, Any]:
    return resume()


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
            self._send(200, json.dumps(pause("Paused via Control Center")).encode("utf-8"), "application/json")
            return
        if self.path == "/resume":
            self._send(200, json.dumps(resume()).encode("utf-8"), "application/json")
            return
        if self.path == "/handoff-complete":
            self._send(200, json.dumps(complete_handoff()).encode("utf-8"), "application/json")
            return
        if self.path == "/emergency-stop":
            try:
                from computer_mcp import security

                security.latch_stop()
                out = {"ok": True, "emergency_stopped": True}
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            self._send(200, json.dumps(out).encode("utf-8"), "application/json")
            return
        if self.path == "/emergency-resume":
            try:
                from computer_mcp import policy

                policy.resume()
                out = {"ok": True, "emergency_stopped": False}
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            self._send(200, json.dumps(out).encode("utf-8"), "application/json")
            return
        if self.path == "/launch-cdp":
            try:
                from computer_mcp.backends import cdp_backend

                out = cdp_backend.launch_browser_cdp(browser="auto", profile="dashboard", headless=False)
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            self._send(200, json.dumps(out, ensure_ascii=False).encode("utf-8"), "application/json")
            return
        self._send(404, b'{"error":"not found"}', "application/json")

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/":
            self._send(200, _HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if self.path == "/viewer.js":
            self._send(200, _SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8")
            return
        if self.path.startswith("/config-snippet"):
            if not _authorized(self.headers):
                self._send(401, b'{"error":"unauthorized"}', "application/json")
                return
            from urllib import parse as urlparse
            from computer_mcp import setup_clients

            qs = urlparse.parse_qs(urlparse.urlparse(self.path).query)
            client = (qs.get("client") or ["claude-desktop"])[0]
            try:
                snippet = setup_clients.render_client_snippet(client)
                body = json.dumps({"ok": True, "client": client, "snippet": snippet}, ensure_ascii=False).encode("utf-8")
            except Exception as exc:
                body = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
            self._send(200, body, "application/json")
            return
        if self.path == "/state":
            if not _authorized(self.headers):
                self._send(401, b'{"error":"unauthorized"}', "application/json")
                return
            estop = False
            try:
                from computer_mcp import policy

                estop = policy.runtime_state() == "stopped"
            except Exception:
                pass
            with _STATE.lock:
                snapshot = dict(_STATE.meta)
                snapshot["paused"] = _STATE.paused
                snapshot["pause_reason"] = _STATE.pause_reason
                snapshot["emergency_stopped"] = estop
                snapshot["handoff"] = dict(_STATE.handoff)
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
        _STATE.handoff["active"] = False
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
            "handoff": dict(_STATE.handoff),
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
