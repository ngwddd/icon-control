"""L2 CDP Background Backend (Chrome / Edge / Electron).

Zero-dependency pure-Python Chrome DevTools Protocol (CDP) client over loopback
HTTP + RFC6455 WebSocket. Operates Chromium browsers and Electron applications
(VS Code, Lark/Feishu, Discord, Notion, etc.) completely in the background:
  - Never activates the browser window or steals OS focus.
  - Never moves the physical mouse cursor.
  - Supports persistent-profile background browser launch (`launch`) & port discovery (`discover`).
  - Supports `targets`, `version`, `navigate`, `query`, `eval`, `click`, `type`,
    `key_press`, `scroll`, `wait_for`, `new_tab`, `close_tab`, and `capture`.
  - Streams background Page.captureScreenshot frames and timeline events into Live Preview.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import time
from typing import Any
from urllib import parse as urlparse, request as urlrequest

from computer_mcp import security

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_LAUNCHED_PROFILES: dict[str, dict[str, Any]] = {}
_CDP_SNAPSHOTS: dict[str, dict[str, Any]] = {}
_DEFAULT_DISCOVER_PORTS = tuple(range(9222, 9233))

# Deep DOM traversal helper: recursively pierces open Shadow DOM & same-origin iframes
# while accumulating viewport coordinate offsets so click coordinates are always exact.
_DEEP_DOM_JS = r"""
function __icCollectDeep(sel, limit) {
  const out = [];
  function walk(root, ox, oy) {
    if (!root || out.length >= limit) return;
    let nodes = [];
    try { nodes = Array.from(root.querySelectorAll(sel)); } catch (_) {}
    for (const el of nodes) {
      if (out.length >= limit) break;
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) continue;
      out.push({
        el,
        tag: (el.tagName || '').toLowerCase(),
        role: el.getAttribute('role') || '',
        text: (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim().slice(0, 120),
        value: typeof el.value === 'string' ? el.value.slice(0, 120) : null,
        x: Math.round(ox + r.left + r.width / 2),
        y: Math.round(oy + r.top + r.height / 2),
        w: Math.round(r.width),
        h: Math.round(r.height),
        in_shadow: Boolean(root && root.nodeType === 11),
        in_iframe: ox !== 0 || oy !== 0,
      });
    }
    let all = [];
    try { all = Array.from(root.querySelectorAll('*')); } catch (_) {}
    for (const el of all) {
      if (out.length >= limit) break;
      if (el.shadowRoot) walk(el.shadowRoot, ox, oy);
      if (el.tagName === 'IFRAME') {
        try {
          if (el.contentDocument) {
            const ir = el.getBoundingClientRect();
            walk(el.contentDocument, ox + ir.left, oy + ir.top);
          }
        } catch (_) {}
      }
    }
  }
  walk(document, 0, 0);
  return out;
}
function __icFindDeep(sel) {
  const hits = __icCollectDeep(sel, 1);
  return hits.length ? hits[0] : null;
}
function __icTextDeep(needle) {
  function walk(root) {
    if (!root) return false;
    const txt = (root.body ? root.body.innerText : root.textContent) || '';
    if (txt.includes(needle)) return true;
    let all = [];
    try { all = Array.from(root.querySelectorAll('*')); } catch (_) {}
    for (const el of all) {
      if (el.shadowRoot && walk(el.shadowRoot)) return true;
      if (el.tagName === 'IFRAME') {
        try { if (el.contentDocument && walk(el.contentDocument)) return true; } catch (_) {}
      }
    }
    return false;
  }
  return walk(document);
}
"""


def _ensure_loopback(host: str) -> str:
    clean = str(host or "127.0.0.1").strip().lower()
    if clean not in _LOOPBACK_HOSTS:
        raise ValueError(f"CDP backend only allows loopback hosts ({sorted(_LOOPBACK_HOSTS)}), got {host!r}")
    return clean


def _http_json(host: str, port: int, path: str, *, method: str = "GET", timeout: float = 3.0) -> Any:
    safe_host = _ensure_loopback(host)
    url = f"http://{safe_host}:{int(port)}{path}"
    req = urlrequest.Request(url, method=method, headers={"Accept": "application/json"})
    with urlrequest.urlopen(req, timeout=float(timeout)) as resp:
        raw = resp.read().decode("utf-8", errors="replace").strip()
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"raw": raw}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def find_browser_executable(browser: str = "auto") -> tuple[str | None, str | None]:
    """Locate a local Chromium-based browser executable (Edge or Chrome)."""
    choice = str(browser or "auto").strip().lower()
    candidates: list[tuple[str, str]] = []
    if sys.platform == "win32":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        edge_paths = [
            os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(local, "Microsoft", "Edge", "Application", "msedge.exe"),
        ]
        chrome_paths = [
            os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"),
        ]
        if choice == "chrome":
            ordered = [("chrome", p) for p in chrome_paths]
        elif choice == "edge":
            ordered = [("edge", p) for p in edge_paths]
        else:
            ordered = [("chrome", p) for p in chrome_paths] + [("edge", p) for p in edge_paths]
        candidates.extend(ordered)
    else:
        names = (
            [("chrome", "google-chrome"), ("chrome", "chromium"), ("chrome", "chromium-browser")]
            if choice != "edge"
            else [("edge", "microsoft-edge")]
        )
        for label, exe in names:
            found = shutil.which(exe)
            if found:
                candidates.append((label, found))

    for label, path in candidates:
        if path and os.path.isfile(path):
            return label, path
    return None, None


def launch_browser_cdp(
    *,
    browser: str = "auto",
    profile: str = "default",
    port: int | None = None,
    headless: bool = False,
    url: str | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Launch a persistent-profile Chrome/Edge in the background with CDP enabled."""
    label, exe = find_browser_executable(browser)
    if not exe:
        return {
            "ok": False,
            "code": "background_unavailable",
            "error": f"No local Chrome/Edge executable found for browser={browser!r}",
        }

    safe_profile = re.sub(r"[^a-zA-Z0-9._-]", "_", str(profile or "default").strip()) or "default"
    profile_dir = security.data_home() / "cdp-profiles" / safe_profile
    profile_dir.mkdir(parents=True, exist_ok=True)
    chosen_port = int(port) if port and int(port) > 0 else _find_free_port()

    cmd = [
        exe,
        f"--remote-debugging-port={chosen_port}",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-timer-throttling",
        "--disable-renderer-backgrounding",
    ]
    if headless:
        cmd.append("--headless=new")
    cmd.append(str(url or "about:blank"))

    popen_kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 7  # SW_SHOWMINNOACTIVE
        popen_kwargs["startupinfo"] = si
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **popen_kwargs)
    except OSError as exc:
        return {"ok": False, "code": "background_unavailable", "error": f"Failed to launch {exe}: {exc}"}

    deadline = time.perf_counter() + max(1.0, float(timeout))
    ver_info = None
    while time.perf_counter() < deadline:
        try:
            ver_info = _http_json("127.0.0.1", chosen_port, "/json/version", timeout=0.6)
            if isinstance(ver_info, dict) and ver_info.get("webSocketDebuggerUrl"):
                break
        except Exception:
            time.sleep(0.15)

    if not ver_info:
        return {
            "ok": False,
            "code": "background_unavailable",
            "error": f"Browser launched (pid={proc.pid}) but CDP on 127.0.0.1:{chosen_port} did not answer in {timeout}s",
            "pid": int(proc.pid),
            "port": chosen_port,
        }

    meta = {
        "browser": label,
        "executable": exe,
        "pid": int(proc.pid),
        "port": chosen_port,
        "profile": safe_profile,
        "profile_dir": str(profile_dir),
        "headless": bool(headless),
        "launched_at": time.time(),
    }
    _LAUNCHED_PROFILES[safe_profile] = meta
    return {
        "ok": True,
        "success": True,
        "backend": "cdp_browser",
        "action": "cdp_launch",
        **meta,
        "version": ver_info,
    }


def discover_endpoints(
    *,
    host: str = "127.0.0.1",
    ports: list[int] | None = None,
    timeout: float = 0.35,
) -> dict[str, Any]:
    """Scan local loopback debugging ports to auto-discover Chrome/Edge/Electron CDP endpoints."""
    try:
        safe_host = _ensure_loopback(host)
    except ValueError as exc:
        return {"ok": False, "code": "background_unavailable", "error": str(exc)}

    scan_ports: list[int] = []
    if ports:
        scan_ports = [int(p) for p in ports if 1 <= int(p) <= 65535]
    else:
        seen = set()
        for p in list(_DEFAULT_DISCOVER_PORTS) + [m["port"] for m in _LAUNCHED_PROFILES.values()]:
            if p not in seen:
                seen.add(p)
                scan_ports.append(int(p))

    endpoints: list[dict[str, Any]] = []
    for p in scan_ports:
        try:
            ver = _http_json(safe_host, p, "/json/version", timeout=timeout)
            targets = _http_json(safe_host, p, "/json/list", timeout=timeout)
            pages = [t for t in (targets if isinstance(targets, list) else []) if t.get("type") in ("page", "webview")]
            endpoints.append({
                "host": safe_host,
                "port": p,
                "browser": ver.get("Browser") if isinstance(ver, dict) else None,
                "page_count": len(pages),
                "pages": [
                    {"id": t.get("id"), "title": t.get("title"), "url": t.get("url")}
                    for t in pages[:10]
                ],
            })
        except Exception:
            continue

    return {
        "ok": True,
        "success": True,
        "backend": "cdp_browser",
        "action": "cdp_discover",
        "scanned_ports": scan_ports,
        "found": len(endpoints),
        "endpoints": endpoints,
        "launched_profiles": dict(_LAUNCHED_PROFILES),
    }


def list_targets(host: str = "127.0.0.1", port: int = 9222, timeout: float = 2.0) -> dict[str, Any]:
    """List attachable CDP page/webview targets on a local debugging port."""
    try:
        raw = _http_json(host, port, "/json/list", timeout=timeout)
        targets = []
        for item in raw if isinstance(raw, list) else []:
            targets.append({
                "id": item.get("id"),
                "type": item.get("type"),
                "title": item.get("title"),
                "url": item.get("url"),
                "ws_url": item.get("webSocketDebuggerUrl"),
            })
        return {"ok": True, "success": True, "host": host, "port": int(port), "count": len(targets), "targets": targets}
    except Exception as exc:
        return {
            "ok": False,
            "code": "background_unavailable",
            "error": f"CDP endpoint http://{host}:{int(port)} unreachable: {type(exc).__name__}: {exc}",
            "hint": "Call cdp_act(action='launch') or launch Chrome/Edge/Electron with --remote-debugging-port=9222",
        }


def version_info(host: str = "127.0.0.1", port: int = 9222, timeout: float = 2.0) -> dict[str, Any]:
    try:
        info = _http_json(host, port, "/json/version", timeout=timeout)
        return {"ok": True, "success": True, "version": info}
    except Exception as exc:
        return {"ok": False, "code": "background_unavailable", "error": f"CDP version probe failed: {exc}"}


class _MiniWebSocket:
    """Minimal RFC6455 client for local loopback CDP JSON-RPC."""

    def __init__(self, ws_url: str, timeout: float = 10.0) -> None:
        parsed = urlparse.urlparse(ws_url)
        if parsed.scheme != "ws":
            raise ValueError(f"Only ws:// loopback URLs are supported, got {ws_url!r}")
        host = _ensure_loopback(parsed.hostname or "")
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        self._sock = socket.create_connection((host, port), timeout=float(timeout))
        self._sock.settimeout(float(timeout))
        self._buf = bytearray()

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        self._sock.sendall(req)

        header_raw = self._read_until(b"\r\n\r\n")
        header_text = header_raw.decode("iso-8859-1", errors="replace")
        first_line = header_text.split("\r\n", 1)[0]
        if " 101 " not in first_line:
            self.close()
            raise RuntimeError(f"WebSocket handshake failed: {first_line}")
        expected = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
        if expected not in header_text:
            self.close()
            raise RuntimeError("WebSocket Sec-WebSocket-Accept mismatch")

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self._sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise EOFError("WebSocket connection closed unexpectedly")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _read_until(self, marker: bytes) -> bytes:
        while True:
            idx = self._buf.find(marker)
            if idx >= 0:
                end = idx + len(marker)
                out = bytes(self._buf[:end])
                del self._buf[:end]
                return out
            chunk = self._sock.recv(4096)
            if not chunk:
                raise EOFError("WebSocket closed before handshake completed")
            self._buf.extend(chunk)

    def send_text(self, text: str) -> None:
        payload = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def recv_text(self) -> str:
        fragments: list[bytes] = []
        while True:
            b1, b2 = self._read_exact(2)
            fin = bool(b1 & 0x80)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else b""
            data = self._read_exact(length)
            if masked:
                data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
            if opcode == 0x8:
                raise EOFError("WebSocket closed by remote")
            if opcode == 0x9:
                self._send_pong(data)
                continue
            if opcode in (0x1, 0x0):
                fragments.append(data)
                if fin:
                    return b"".join(fragments).decode("utf-8", errors="replace")

    def _send_pong(self, payload: bytes) -> None:
        mask = os.urandom(4)
        header = bytearray([0x8A, 0x80 | min(125, len(payload))])
        header.extend(mask)
        body = payload[:125]
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(body))
        self._sock.sendall(bytes(header) + masked)

    def close(self) -> None:
        try:
            self._sock.close()
        except Exception:
            pass

    def __enter__(self) -> "_MiniWebSocket":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


class CDPClient:
    """Short-lived CDP JSON-RPC command runner over a target WebSocket."""

    def __init__(self, ws_url: str, timeout: float = 10.0) -> None:
        self.ws_url = ws_url
        self.timeout = float(timeout)
        self._seq = 0
        self._ws = _MiniWebSocket(ws_url, timeout=self.timeout)

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._seq += 1
        req_id = self._seq
        self._ws.send_text(json.dumps({"id": req_id, "method": method, "params": params or {}}, ensure_ascii=False))
        deadline = time.perf_counter() + self.timeout
        while time.perf_counter() < deadline:
            msg = json.loads(self._ws.recv_text())
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} failed: {msg['error']}")
                return msg.get("result") or {}
        raise TimeoutError(f"CDP {method} timed out after {self.timeout}s")

    def close(self) -> None:
        self._ws.close()

    def __enter__(self) -> "CDPClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def _resolve_target_ws(
    *,
    host: str = "127.0.0.1",
    port: int = 9222,
    ws_url: str | None = None,
    target_id: str | None = None,
    url_contains: str | None = None,
    title_contains: str | None = None,
    timeout: float = 3.0,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if ws_url:
        return {"ws_url": ws_url, "title": "", "url": ""}, None
    listed = list_targets(host=host, port=port, timeout=timeout)
    if not listed.get("ok"):
        return None, listed
    pages = [t for t in listed["targets"] if t.get("ws_url") and t.get("type") in ("page", "webview", None)]
    if target_id:
        for t in pages:
            if t.get("id") == target_id:
                return t, None
        return None, {"ok": False, "code": "no_target", "error": f"CDP target_id {target_id!r} not found"}
    if url_contains:
        needle = url_contains.lower()
        pages = [t for t in pages if needle in str(t.get("url") or "").lower()]
    if title_contains:
        needle = title_contains.lower()
        pages = [t for t in pages if needle in str(t.get("title") or "").lower()]
    if not pages:
        return None, {"ok": False, "code": "no_target", "error": "No matching CDP page target found"}
    return pages[0], None


def execute(
    *,
    action: str,
    host: str = "127.0.0.1",
    port: int = 9222,
    ws_url: str | None = None,
    target_id: str | None = None,
    url_contains: str | None = None,
    title_contains: str | None = None,
    url: str | None = None,
    selector: str | None = None,
    ref: str | None = None,
    expression: str | None = None,
    x: float | None = None,
    y: float | None = None,
    dx: float = 0.0,
    dy: float = 0.0,
    text: str | None = None,
    text_contains: str | None = None,
    key: str | None = None,
    files: list[str] | None = None,
    download_dir: str | None = None,
    verify_change: bool = False,
    reason: str | None = None,
    browser: str = "auto",
    profile: str = "default",
    headless: bool = False,
    ports: list[int] | None = None,
    fmt: str = "jpeg",
    quality: int = 80,
    include_image: bool = True,
    intent: str = "",
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Execute a focus-safe background CDP action against Chrome/Edge/Electron."""
    started = time.perf_counter()
    act = str(action or "").strip().lower()
    if act not in ("targets", "version", "discover", "query", "snapshot", "capture", "handoff", "downloads"):
        try:
            from computer_mcp import live_preview

            if live_preview.is_paused():
                return {
                    "ok": False,
                    "cancelled": True,
                    "paused": True,
                    "code": "execution_cancelled",
                    "error": "Background execution is paused from Live Preview console",
                }
        except Exception:
            pass

    if act == "targets":
        return list_targets(host=host, port=port, timeout=min(timeout, 5.0))
    if act == "version":
        return version_info(host=host, port=port, timeout=min(timeout, 5.0))
    if act == "discover":
        return discover_endpoints(host=host, ports=ports, timeout=min(timeout, 1.0))
    if act == "launch":
        return launch_browser_cdp(
            browser=browser,
            profile=profile,
            port=port if port != 9222 else None,
            headless=headless,
            url=url,
            timeout=timeout,
        )
    if act == "new_tab":
        try:
            q = f"?{urlparse.quote(str(url), safe=':/?&=%')}" if url else ""
            try:
                tab = _http_json(host, port, f"/json/new{q}", method="PUT", timeout=min(timeout, 5.0))
            except Exception:
                tab = _http_json(host, port, f"/json/new{q}", method="GET", timeout=min(timeout, 5.0))
            return {"ok": True, "success": True, "backend": "cdp_browser", "action": "cdp_new_tab", "tab": tab}
        except Exception as exc:
            return {"ok": False, "code": "background_unavailable", "error": f"CDP new_tab failed: {exc}"}
    if act == "close_tab":
        if not target_id:
            return {"ok": False, "code": "invalid_argument", "error": "close_tab requires target_id"}
        try:
            resp = _http_json(host, port, f"/json/close/{target_id}", method="GET", timeout=min(timeout, 5.0))
            return {"ok": True, "success": True, "backend": "cdp_browser", "action": "cdp_close_tab", "target_id": target_id, "response": resp}
        except Exception as exc:
            return {"ok": False, "code": "background_unavailable", "error": f"CDP close_tab failed: {exc}"}

    if act == "handoff":
        handoff_reason = str(reason or intent or "Human action required (login / CAPTCHA)")
        try:
            from computer_mcp import live_preview

            info = live_preview.request_handoff(
                reason=handoff_reason,
                backend="cdp_browser",
                url=url or "",
            )
            return {
                "ok": True,
                "success": True,
                "backend": "cdp_browser",
                "action": "cdp_handoff",
                "paused": True,
                "handoff": info,
                "hint": "User can complete login/CAPTCHA in the persistent profile browser, then click Resume in Live Preview console.",
            }
        except Exception as exc:
            return {"ok": False, "error": f"Handoff failed: {exc}"}

    target, err = _resolve_target_ws(
        host=host,
        port=port,
        ws_url=ws_url,
        target_id=target_id,
        url_contains=url_contains,
        title_contains=title_contains,
        timeout=min(timeout, 5.0),
    )
    if err is not None or target is None:
        return err or {"ok": False, "code": "no_target", "error": "No CDP target"}

    try:
        with CDPClient(str(target["ws_url"]), timeout=timeout) as client:
            cursor_hint: dict[str, Any] | None = None
            dom_before: str | None = None
            if verify_change and act in ("click", "type", "key_press", "scroll", "upload_file"):
                try:
                    sig_js = (
                        "(() => JSON.stringify([document.title, location.href, "
                        "(document.body && document.body.innerText || '').length, "
                        "(document.activeElement && document.activeElement.tagName) || '']))()"
                    )
                    dom_before = str(
                        (client.call("Runtime.evaluate", {"expression": sig_js, "returnByValue": True}).get("result") or {}).get("value") or ""
                    )
                except Exception:
                    dom_before = None
            result: dict[str, Any]
            if act == "navigate":
                if not url:
                    return {"ok": False, "code": "invalid_argument", "error": "navigate requires url"}
                res = client.call("Page.navigate", {"url": str(url)})
                result = {"ok": True, "success": True, "frame_id": res.get("frameId"), "url": str(url)}
            elif act == "eval":
                if not expression:
                    return {"ok": False, "code": "invalid_argument", "error": "eval requires expression"}
                res = client.call(
                    "Runtime.evaluate",
                    {"expression": str(expression), "returnByValue": True, "awaitPromise": True},
                )
                if "exceptionDetails" in res:
                    return {"ok": False, "error": f"JS exception: {res['exceptionDetails']}"}
                val = (res.get("result") or {}).get("value")
                result = {"ok": True, "success": True, "value": val}
            elif act == "query":
                sel = str(selector or "button, a, input, textarea, select, [role='button']")
                js = (
                    f"(() => {{ {_DEEP_DOM_JS} "
                    f"return __icCollectDeep({json.dumps(sel)}, 50).map((it, i) => ({{index: i, tag: it.tag, role: it.role, "
                    "text: it.text, value: it.value, x: it.x, y: it.y, w: it.w, h: it.h, in_shadow: it.in_shadow, in_iframe: it.in_iframe})); })()"
                )
                res = client.call("Runtime.evaluate", {"expression": js, "returnByValue": True})
                items = (res.get("result") or {}).get("value") or []
                result = {"ok": True, "success": True, "selector": sel, "count": len(items), "elements": items}
            elif act == "snapshot":
                sel = str(selector or "a, button, input, textarea, select, [role='button'], [role='link'], [role='textbox'], [contenteditable='true']")
                js = (
                    f"(() => {{ {_DEEP_DOM_JS} "
                    f"return __icCollectDeep({json.dumps(sel)}, 80).map((it, i) => ({{ref: 'e' + (i + 1), tag: it.tag, role: it.role, "
                    "name: it.text, value: it.value, x: it.x, y: it.y, w: it.w, h: it.h, in_shadow: it.in_shadow, in_iframe: it.in_iframe})); })()"
                )
                res = client.call("Runtime.evaluate", {"expression": js, "returnByValue": True})
                items = (res.get("result") or {}).get("value") or []
                snap_key = str(target.get("ws_url") or "")
                _CDP_SNAPSHOTS[snap_key] = {
                    "ts": time.time(),
                    "refs": {it["ref"]: it for it in items if isinstance(it, dict) and "ref" in it},
                }
                result = {"ok": True, "success": True, "count": len(items), "elements": items}
            elif act == "click":
                cx, cy = x, y
                used_ref = None
                if ref:
                    snap = _CDP_SNAPSHOTS.get(str(target.get("ws_url") or ""))
                    hit = (snap or {}).get("refs", {}).get(str(ref))
                    if not hit:
                        return {"ok": False, "code": "stale_element", "error": f"CDP ref {ref!r} not found; call cdp_act(action='snapshot')"}
                    cx, cy = float(hit["x"]), float(hit["y"])
                    used_ref = str(ref)
                elif selector:
                    js = (
                        f"(() => {{ {_DEEP_DOM_JS} const hit = __icFindDeep({json.dumps(str(selector))}); "
                        "if (!hit) return null; try { hit.el.scrollIntoView({block:'center', inline:'center'}); } catch(_) {} "
                        "const fresh = __icFindDeep(" + json.dumps(str(selector)) + ") || hit; "
                        "return {x: fresh.x, y: fresh.y, in_shadow: fresh.in_shadow, in_iframe: fresh.in_iframe}; })()"
                    )
                    pos = (client.call("Runtime.evaluate", {"expression": js, "returnByValue": True}).get("result") or {}).get("value")
                    if not pos:
                        return {"ok": False, "code": "no_target", "error": f"Selector {selector!r} not found (including Shadow DOM & iframes)"}
                    cx, cy = float(pos["x"]), float(pos["y"])
                if cx is None or cy is None:
                    return {"ok": False, "code": "invalid_argument", "error": "click requires ref, selector, or x/y"}
                client.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": float(cx), "y": float(cy)})
                client.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": float(cx), "y": float(cy), "button": "left", "clickCount": 1})
                client.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": float(cx), "y": float(cy), "button": "left", "clickCount": 1})
                cursor_hint = {"x": int(round(cx)), "y": int(round(cy)), "kind": "click"}
                result = {"ok": True, "success": True, "pos": [float(cx), float(cy)], "selector": selector, "ref": used_ref}
            elif act == "type":
                if text is None:
                    return {"ok": False, "code": "invalid_argument", "error": "type requires text"}
                used_ref = None
                if ref:
                    snap = _CDP_SNAPSHOTS.get(str(target.get("ws_url") or ""))
                    hit = (snap or {}).get("refs", {}).get(str(ref))
                    if not hit:
                        return {"ok": False, "code": "stale_element", "error": f"CDP ref {ref!r} not found; call cdp_act(action='snapshot')"}
                    fx, fy = float(hit["x"]), float(hit["y"])
                    client.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": fx, "y": fy})
                    client.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": fx, "y": fy, "button": "left", "clickCount": 1})
                    client.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": fx, "y": fy, "button": "left", "clickCount": 1})
                    used_ref = str(ref)
                elif selector:
                    js = (
                        f"(() => {{ {_DEEP_DOM_JS} const hit = __icFindDeep({json.dumps(str(selector))}); "
                        "if (!hit) return false; try { hit.el.focus(); } catch(_) {} return true; })()"
                    )
                    focused = (client.call("Runtime.evaluate", {"expression": js, "returnByValue": True}).get("result") or {}).get("value")
                    if not focused:
                        return {"ok": False, "code": "no_target", "error": f"Selector {selector!r} not found (including Shadow DOM & iframes)"}
                client.call("Input.insertText", {"text": str(text)})
                cursor_hint = {"kind": "type", "text_len": len(str(text))}
                result = {"ok": True, "success": True, "chars": len(str(text)), "selector": selector, "ref": used_ref}
            elif act == "key_press":
                if not key:
                    return {"ok": False, "code": "invalid_argument", "error": "key_press requires key"}
                k = str(key)
                client.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": k})
                client.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": k})
                result = {"ok": True, "success": True, "key": k}
            elif act == "scroll":
                cx = float(x if x is not None else 400.0)
                cy = float(y if y is not None else 300.0)
                delta_x = float(dx)
                delta_y = float(dy if dy else 360.0)
                client.call(
                    "Input.dispatchMouseEvent",
                    {"type": "mouseWheel", "x": cx, "y": cy, "deltaX": delta_x, "deltaY": delta_y},
                )
                cursor_hint = {"x": int(round(cx)), "y": int(round(cy)), "kind": "scroll"}
                result = {"ok": True, "success": True, "pos": [cx, cy], "delta_x": delta_x, "delta_y": delta_y}
            elif act == "wait_for":
                if not selector and not text_contains:
                    return {"ok": False, "code": "invalid_argument", "error": "wait_for requires selector or text_contains"}
                deadline = time.perf_counter() + max(0.2, float(timeout))
                matched = False
                while time.perf_counter() < deadline:
                    if selector:
                        js = f"(() => {{ {_DEEP_DOM_JS} return Boolean(__icFindDeep({json.dumps(str(selector))})); }})()"
                    else:
                        js = f"(() => {{ {_DEEP_DOM_JS} return __icTextDeep({json.dumps(str(text_contains))}); }})()"
                    val = (client.call("Runtime.evaluate", {"expression": js, "returnByValue": True}).get("result") or {}).get("value")
                    if val:
                        matched = True
                        break
                    time.sleep(0.12)
                if matched:
                    result = {
                        "ok": True,
                        "success": True,
                        "matched": True,
                        "verified": True,
                        "selector": selector,
                        "text_contains": text_contains,
                    }
                else:
                    result = {
                        "ok": False,
                        "matched": False,
                        "code": "timeout",
                        "error": f"CDP wait_for timed out after {timeout}s",
                        "selector": selector,
                        "text_contains": text_contains,
                    }
            elif act == "upload_file":
                file_list = [os.path.abspath(str(p)) for p in (files or []) if str(p).strip()]
                if not file_list:
                    return {"ok": False, "code": "invalid_argument", "error": "upload_file requires non-empty files list"}
                missing = [p for p in file_list if not os.path.isfile(p)]
                if missing:
                    return {"ok": False, "code": "no_target", "error": f"Upload file(s) not found: {missing}"}
                sel = str(selector or "input[type='file']")
                # Resolve the <input type="file"> element across light DOM, Shadow DOM, and same-origin iframes
                # as a CDP RemoteObject, then convert to backendNodeId and call DOM.setFileInputFiles
                # so NO OS file picker dialog ever opens or steals focus!
                find_js = (
                    f"(() => {{ {_DEEP_DOM_JS} const hit = __icFindDeep({json.dumps(sel)}); "
                    "return hit ? hit.el : null; })()"
                )
                eval_res = client.call("Runtime.evaluate", {"expression": find_js, "returnByValue": False})
                obj_id = (eval_res.get("result") or {}).get("objectId")
                if not obj_id:
                    return {"ok": False, "code": "no_target", "error": f"File input selector {sel!r} not found"}
                client.call("DOM.enable", {})
                described = client.call("DOM.describeNode", {"objectId": obj_id})
                backend_node_id = (described.get("node") or {}).get("backendNodeId")
                if not backend_node_id:
                    return {"ok": False, "code": "background_unavailable", "error": "Could not resolve backendNodeId for file input"}
                client.call("DOM.setFileInputFiles", {"files": file_list, "backendNodeId": int(backend_node_id)})
                # Read back input.files.length to verify files attached silently
                count_js = (
                    f"(() => {{ {_DEEP_DOM_JS} const hit = __icFindDeep({json.dumps(sel)}); "
                    "return hit && hit.el && hit.el.files ? Array.from(hit.el.files).map(f => f.name) : []; })()"
                )
                attached = (client.call("Runtime.evaluate", {"expression": count_js, "returnByValue": True}).get("result") or {}).get("value") or []
                result = {
                    "ok": len(attached) == len(file_list),
                    "success": len(attached) == len(file_list),
                    "verified": len(attached) == len(file_list),
                    "verification": "verified_success" if len(attached) == len(file_list) else "executed_unverified",
                    "selector": sel,
                    "files": file_list,
                    "attached_names": attached,
                }
            elif act == "downloads":
                dl_path = Path(download_dir) if download_dir else (security.data_home() / "downloads")
                dl_path.mkdir(parents=True, exist_ok=True)
                configured = False
                try:
                    client.call(
                        "Browser.setDownloadBehavior",
                        {"behavior": "allow", "downloadPath": str(dl_path.resolve()), "eventsEnabled": True},
                    )
                    configured = True
                except Exception:
                    try:
                        client.call(
                            "Page.setDownloadBehavior",
                            {"behavior": "allow", "downloadPath": str(dl_path.resolve())},
                        )
                        configured = True
                    except Exception:
                        configured = False
                items = []
                for p in sorted(dl_path.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
                    if p.is_file():
                        st = p.stat()
                        items.append({"name": p.name, "path": str(p.resolve()), "size_bytes": st.st_size, "mtime": round(st.st_mtime, 2)})
                result = {
                    "ok": True,
                    "success": True,
                    "download_dir": str(dl_path.resolve()),
                    "behavior_configured": configured,
                    "count": len(items),
                    "files": items[:50],
                }
            elif act == "capture":
                out_fmt = "png" if str(fmt).lower() == "png" else "jpeg"
                params: dict[str, Any] = {"format": out_fmt}
                if out_fmt == "jpeg":
                    params["quality"] = max(30, min(95, int(quality)))
                shot = client.call("Page.captureScreenshot", params)
                b64 = shot.get("data") or ""
                raw_bytes = base64.b64decode(b64) if b64 else b""
                mime = "image/png" if out_fmt == "png" else "image/jpeg"
                frame_id = f"cdp-{secrets.token_hex(6)}"
                try:
                    from computer_mcp import live_preview

                    if raw_bytes:
                        live_preview.publish_frame(
                            raw_bytes,
                            mime=mime,
                            backend="cdp_browser",
                            title=str(target.get("title") or target.get("url") or "CDP Page"),
                        )
                except Exception:
                    pass
                result = {
                    "ok": bool(raw_bytes),
                    "success": bool(raw_bytes),
                    "frame_id": frame_id,
                    "format": out_fmt,
                    "size_bytes": len(raw_bytes),
                }
                if include_image and b64:
                    result["image_base64"] = b64
                    result["mime_type"] = mime
            else:
                return {"ok": False, "code": "invalid_argument", "error": f"Unsupported cdp_act action: {act!r}"}

            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
            result.update(
                backend="cdp_browser",
                action=f"cdp_{act}",
                target={"id": target.get("id"), "title": target.get("title"), "url": target.get("url")},
                intent=intent,
                elapsed_ms=elapsed_ms,
            )
            if verify_change and dom_before is not None and result.get("ok"):
                try:
                    time.sleep(0.05)
                    sig_js = (
                        "(() => JSON.stringify([document.title, location.href, "
                        "(document.body && document.body.innerText || '').length, "
                        "(document.activeElement && document.activeElement.tagName) || '']))()"
                    )
                    dom_after = str(
                        (client.call("Runtime.evaluate", {"expression": sig_js, "returnByValue": True}).get("result") or {}).get("value") or ""
                    )
                    dom_changed = dom_after != dom_before
                    from computer_mcp.backends import causality

                    sig_key = f"cdp:{target.get('id')}:{act}:{ref or selector or f'{x},{y}'}"
                    loop_info = causality.tracker().record(sig_key, changed=dom_changed)
                    result["dom_changed"] = dom_changed
                    result.update(loop_info)
                    if dom_changed:
                        result["verified"] = True
                        result["verification"] = "verified_success"
                except Exception:
                    pass
            try:
                from computer_mcp import live_preview

                live_preview.record_event(
                    backend="cdp_browser",
                    action=act,
                    title=str(target.get("title") or "CDP Page"),
                    intent=intent,
                    cursor=cursor_hint,
                    outcome="ok" if result.get("ok") else str(result.get("code") or "failed"),
                    elapsed_ms=elapsed_ms,
                )
            except Exception:
                pass
            return result
    except Exception as exc:
        return {
            "ok": False,
            "code": "background_unavailable",
            "error": f"CDP action {act!r} failed: {type(exc).__name__}: {exc}",
        }
