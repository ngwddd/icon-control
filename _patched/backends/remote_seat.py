"""L3 Remote Seat Proxy Backend (Docker / WSL2 / Windows VM / Pro Child Session).

Fuses Plan B (container/VM sandbox) and Plan C (multi-backend seat abstraction):
  - Connects over HTTP + Bearer token to an `icon-control seat-agent` running inside
    a Docker/WSL2 container, a headless Windows VM, or a Windows Pro Child Session.
  - Forwards any of the 97 existing desktop MCP tools to the isolated seat while
    keeping the host user's foreground desktop completely untouched.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
import time
from typing import Any
from urllib import error as urlerror, request as urlrequest


@dataclass
class SeatConfig:
    url: str
    token: str
    kind: str = "vm"  # docker | wsl2 | vm | child_session | remote
    label: str = "default"
    connected_at: float = 0.0


class SeatManager:
    """Manages an active isolated seat connection and JSON-RPC tool forwarding."""

    def __init__(self) -> None:
        self._seat: SeatConfig | None = None
        self._last_error: str | None = None
        self._req_id = 0
        self._autoload_env()

    def _autoload_env(self) -> None:
        url = (os.environ.get("ICON_CONTROL_SEAT_URL") or "").strip()
        token = (os.environ.get("ICON_CONTROL_SEAT_TOKEN") or "").strip()
        if url and token:
            kind = (os.environ.get("ICON_CONTROL_SEAT_KIND") or "remote").strip()
            self._seat = SeatConfig(url=url.rstrip("/"), token=token, kind=kind, connected_at=time.time())

    def status(self) -> dict[str, Any]:
        if self._seat is None:
            return {
                "connected": False,
                "kind": None,
                "url": None,
                "last_error": self._last_error,
            }
        return {
            "connected": True,
            "kind": self._seat.kind,
            "label": self._seat.label,
            "url": self._seat.url,
            "connected_at": self._seat.connected_at,
            "last_error": self._last_error,
        }

    def connect(
        self,
        url: str = "",
        token: str = "",
        *,
        kind: str = "vm",
        label: str = "default",
        verify: bool = True,
        save: bool = False,
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        clean_url = str(url or "").strip().rstrip("/")
        clean_token = str(token or "").strip()
        if (not clean_url or not clean_token) and label:
            from computer_mcp.backends import seat_orchestrator

            saved = seat_orchestrator.load_saved_seats().get(str(label).strip())
            if saved:
                clean_url = clean_url or str(saved.get("url") or "").strip().rstrip("/")
                clean_token = clean_token or str(saved.get("token") or "").strip()
                kind = str(saved.get("kind") or kind)
        if not clean_url.startswith(("http://", "https://")):
            return {"ok": False, "code": "invalid_argument", "error": "Seat URL must start with http:// or https://"}
        if not clean_token:
            return {"ok": False, "code": "invalid_argument", "error": "Seat token is required"}
        candidate = SeatConfig(
            url=clean_url,
            token=clean_token,
            kind=str(kind or "vm"),
            label=str(label or "default"),
            connected_at=time.time(),
        )
        if verify:
            probe = self._rpc(candidate, "tools/list", {}, timeout=timeout)
            if not probe.get("ok"):
                self._last_error = str(probe.get("error") or "probe failed")
                return {
                    "ok": False,
                    "code": "seat_unavailable",
                    "error": f"Failed to reach seat-agent at {clean_url}: {self._last_error}",
                }
        self._seat = candidate
        self._last_error = None
        if save and label:
            from computer_mcp.backends import seat_orchestrator

            seat_orchestrator.save_seat(label, url=clean_url, token=clean_token, kind=kind)
        return {"ok": True, "success": True, "seat": self.status()}

    def disconnect(self) -> dict[str, Any]:
        was = self._seat is not None
        self._seat = None
        self._last_error = None
        return {"ok": True, "success": True, "disconnected": was}

    def _rpc(
        self,
        seat: SeatConfig,
        method: str,
        params: dict[str, Any],
        *,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        self._req_id += 1
        endpoint = seat.url if seat.url.endswith("/mcp") else f"{seat.url}/mcp"
        body = json.dumps(
            {"jsonrpc": "2.0", "id": self._req_id, "method": method, "params": params},
            ensure_ascii=False,
        ).encode("utf-8")
        req = urlrequest.Request(
            endpoint,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {seat.token}",
            },
        )
        try:
            with urlrequest.urlopen(req, timeout=float(timeout)) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw.strip() else {}
                if "error" in data:
                    return {"ok": False, "code": "seat_unavailable", "error": data["error"]}
                return {"ok": True, "result": data.get("result", data)}
        except urlerror.HTTPError as exc:
            return {"ok": False, "code": "seat_unavailable", "error": f"HTTP {exc.code}: {exc.reason}"}
        except Exception as exc:
            return {"ok": False, "code": "seat_unavailable", "error": f"{type(exc).__name__}: {exc}"}

    def call_tool(
        self,
        tool: str,
        arguments: dict[str, Any] | None = None,
        *,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        if self._seat is None:
            return {
                "ok": False,
                "code": "seat_unavailable",
                "error": "No isolated seat connected",
                "hint": "Call seat_call(action='connect', url=..., token=...) or set ICON_CONTROL_SEAT_URL/TOKEN",
            }
        resp = self._rpc(
            self._seat,
            "tools/call",
            {"name": str(tool), "arguments": dict(arguments or {})},
            timeout=timeout,
        )
        if not resp.get("ok"):
            self._last_error = str(resp.get("error"))
            return resp
        return {
            "ok": True,
            "success": True,
            "backend": "remote_seat",
            "seat_kind": self._seat.kind,
            "tool": str(tool),
            "remote_result": resp.get("result"),
        }


_MANAGER = SeatManager()


def manager() -> SeatManager:
    return _MANAGER
