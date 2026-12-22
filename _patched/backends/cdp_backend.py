"""L2 CDP Background Backend (Chrome / Edge / Electron).

Zero-dependency pure-Python Chrome DevTools Protocol (CDP) client over loopback
HTTP + RFC6455 WebSocket. Operates Chromium browsers and Electron applications
(VS Code, Lark/Feishu, Discord, Notion, etc.) completely in the background:
  - Never activates the browser window or steals OS focus.
  - Never moves the physical mouse cursor.
  - Supports Unicode text insertion via Input.insertText (IME-independent).
  - Streams background Page.captureScreenshot frames into Unified Live Preview.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import socket
import struct
import time
from typing import Any
from urllib import parse as urlparse, request as urlrequest

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _ensure_loopback(host: str) -> str:
    clean = str(host or "127.0.0.1").strip().lower()
    if clean not in _LOOPBACK_HOSTS:
        raise ValueError(f"CDP backend only allows loopback hosts ({sorted(_LOOPBACK_HOSTS)}), got {host!r}")
    return clean


def _http_get_json(host: str, port: int, path: str, timeout: float = 3.0) -> Any:
    safe_host = _ensure_loopback(host)
    url = f"http://{safe_host}:{int(port)}{path}"
    req = urlrequest.Request(url, headers={"Accept": "application/json"})
    with urlrequest.urlopen(req, timeout=float(timeout)) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def list_targets(host: str = "127.0.0.1", port: int = 9222, timeout: float = 2.0) -> dict[str, Any]:
    """List attachable CDP page/webview targets on a local debugging port."""
    try:
        raw = _http_get_json(host, port, "/json/list", timeout=timeout)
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
            "hint": "Launch Chrome/Edge/Electron with --remote-debugging-port=9222",
        }


def version_info(host: str = "127.0.0.1", port: int = 9222, timeout: float = 2.0) -> dict[str, Any]:
    try:
        info = _http_get_json(host, port, "/json/version", timeout=timeout)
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
        header = bytearray([0x81])  # FIN + text frame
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
            if opcode == 0x8:  # close
                raise EOFError("WebSocket closed by remote")
            if opcode == 0x9:  # ping -> pong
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
    """Short-lived or pooled CDP JSON-RPC command runner over a target WebSocket."""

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
    expression: str | None = None,
    x: float | None = None,
    y: float | None = None,
    text: str | None = None,
    key: str | None = None,
    fmt: str = "jpeg",
    quality: int = 80,
    include_image: bool = True,
    intent: str = "",
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Execute a focus-safe background CDP action against Chrome/Edge/Electron."""
    act = str(action or "").strip().lower()
    if act == "targets":
        return list_targets(host=host, port=port, timeout=min(timeout, 5.0))
    if act == "version":
        return version_info(host=host, port=port, timeout=min(timeout, 5.0))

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
                sel = str(selector or "button, a, input, textarea, [role='button']")
                js = (
                    f"(() => Array.from(document.querySelectorAll({json.dumps(sel)})).slice(0, 40).map((el, i) => {{"
                    "const r = el.getBoundingClientRect();"
                    "return {index: i, tag: el.tagName.toLowerCase(), text: (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().slice(0, 120), "
                    "x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2), w: Math.round(r.width), h: Math.round(r.height)};"
                    "}))()"
                )
                res = client.call("Runtime.evaluate", {"expression": js, "returnByValue": True})
                items = (res.get("result") or {}).get("value") or []
                result = {"ok": True, "success": True, "selector": sel, "count": len(items), "elements": items}
            elif act == "click":
                cx, cy = x, y
                if selector:
                    js = (
                        f"(() => {{ const el = document.querySelector({json.dumps(str(selector))});"
                        "if (!el) return null; el.scrollIntoView({block:'center', inline:'center'});"
                        "const r = el.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()"
                    )
                    pos = (client.call("Runtime.evaluate", {"expression": js, "returnByValue": True}).get("result") or {}).get("value")
                    if not pos:
                        return {"ok": False, "code": "no_target", "error": f"Selector {selector!r} not found"}
                    cx, cy = float(pos["x"]), float(pos["y"])
                if cx is None or cy is None:
                    return {"ok": False, "code": "invalid_argument", "error": "click requires selector or x/y"}
                client.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": float(cx), "y": float(cy)})
                client.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": float(cx), "y": float(cy), "button": "left", "clickCount": 1})
                client.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": float(cx), "y": float(cy), "button": "left", "clickCount": 1})
                cursor_hint = {"x": int(round(cx)), "y": int(round(cy)), "kind": "click"}
                result = {"ok": True, "success": True, "pos": [float(cx), float(cy)], "selector": selector}
            elif act == "type":
                if text is None:
                    return {"ok": False, "code": "invalid_argument", "error": "type requires text"}
                if selector:
                    js = (
                        f"(() => {{ const el = document.querySelector({json.dumps(str(selector))});"
                        "if (!el) return false; el.focus(); return true; })()"
                    )
                    focused = (client.call("Runtime.evaluate", {"expression": js, "returnByValue": True}).get("result") or {}).get("value")
                    if not focused:
                        return {"ok": False, "code": "no_target", "error": f"Selector {selector!r} not found"}
                client.call("Input.insertText", {"text": str(text)})
                cursor_hint = {"kind": "type", "text_len": len(str(text))}
                result = {"ok": True, "success": True, "chars": len(str(text)), "selector": selector}
            elif act == "key_press":
                if not key:
                    return {"ok": False, "code": "invalid_argument", "error": "key_press requires key"}
                k = str(key)
                client.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": k})
                client.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": k})
                result = {"ok": True, "success": True, "key": k}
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

            result.update(
                backend="cdp_browser",
                action=f"cdp_{act}",
                target={"id": target.get("id"), "title": target.get("title"), "url": target.get("url")},
                intent=intent,
            )
            try:
                from computer_mcp import live_preview

                live_preview.record_event(
                    backend="cdp_browser",
                    action=act,
                    title=str(target.get("title") or "CDP Page"),
                    intent=intent,
                    cursor=cursor_hint,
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
