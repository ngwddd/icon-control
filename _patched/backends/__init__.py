"""Unified execution backend router for Icon Control v1.5.0+.

Four-tier background-first execution architecture:
  L1: bg_window   - Focus-safe window routing (PrintWindow + UIA/TOM/Win32 + No-Raise)
  L2: cdp_browser - Isolated Playwright / CDP browser & Electron backend (v1.4.6+)
  L3: remote_seat - Isolated container / VM / Pro Child Session seat-agent proxy
  L4: foreground  - Legacy physical cursor/keyboard backend (explicit opt-in)

Default policy is background-first (`auto`): never silently steal focus when a
background backend cannot handle a target; return `background_unavailable`.
"""
from __future__ import annotations

import os
import sys
from typing import Any

BACKEND_ENV = "ICON_CONTROL_BACKEND"
VALID_BACKENDS = frozenset({"auto", "bg_window", "cdp_browser", "remote_seat", "bg_desktop", "foreground"})


def windows_edition_info() -> dict[str, Any]:
    """Detect Windows edition and whether RDP Child Sessions are natively supported."""
    if sys.platform != "win32":
        return {
            "platform": sys.platform,
            "edition_id": None,
            "product_name": None,
            "build": None,
            "child_session_supported": False,
        }
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
        ) as key:
            def _val(name: str, default: Any = None) -> Any:
                try:
                    return winreg.QueryValueEx(key, name)[0]
                except OSError:
                    return default

            edition = str(_val("EditionID", "") or "")
            product = str(_val("ProductName", "") or "")
            build = str(_val("CurrentBuild", "") or "")
            display_ver = str(_val("DisplayVersion", "") or "")
    except Exception:
        edition, product, build, display_ver = "", "", "", ""

    pro_tokens = ("Professional", "Enterprise", "Education", "Server", "IoTEnterprise")
    supported = any(tok.lower() in edition.lower() for tok in pro_tokens)
    return {
        "platform": "win32",
        "edition_id": edition or None,
        "product_name": product or None,
        "display_version": display_ver or None,
        "build": build or None,
        "child_session_supported": supported,
    }


def configured_backend() -> str:
    raw = (os.environ.get(BACKEND_ENV) or "auto").strip().lower()
    return raw if raw in VALID_BACKENDS else "auto"


def transparent_background_active() -> bool:
    """Whether legacy tools (ui_click/ui_invoke/ui_set_text/type_verified) should
    transparently route through the focus-safe L1 bg_window engine when a target
    hwnd is provided.

    Defaults to True under local headless policy with auto/bg_window backend,
    and False under explicit foreground mode or legacy human-approval test runs
    unless overridden by ICON_CONTROL_TRANSPARENT_BG.
    """
    override = os.environ.get("ICON_CONTROL_TRANSPARENT_BG")
    if override is not None:
        return override.strip().lower() not in {"0", "false", "no", "off"}
    backend = configured_backend()
    if backend == "bg_window":
        return True
    if backend == "foreground":
        return False
    try:
        from computer_mcp import policy

        return bool(policy.is_local())
    except Exception:
        return False


def resolve_backend(requested: str | None = None, *, has_seat: bool = False) -> str:
    """Resolve effective backend without ever silently degrading to foreground."""
    choice = (requested or configured_backend()).strip().lower()
    if choice not in VALID_BACKENDS:
        raise ValueError(f"Unsupported backend {choice!r}; expected one of {sorted(VALID_BACKENDS)}")
    if choice != "auto":
        return choice
    if has_seat:
        return "remote_seat"
    return "bg_window"


def capabilities_matrix() -> dict[str, Any]:
    """Return machine-readable status of all four execution tiers."""
    from computer_mcp.backends import remote_seat, seat_orchestrator, virtual_desktop_bg
    from computer_mcp import grounding, live_preview, locks, tool_registry

    edition = windows_edition_info()
    is_win = sys.platform == "win32"
    seat_st = remote_seat.manager().status()
    preview_st = live_preview.status()
    return {
        "configured_backend": configured_backend(),
        "transparent_background": transparent_background_active(),
        "tool_profile": tool_registry.active_profile(),
        "enabled_tools": len(tool_registry.all_tools()),
        "os": edition,
        "grounding": grounding.grounder_status(),
        "seat_drivers": seat_orchestrator.drivers_status(),
        "backends": {
            "bg_window": {
                "tier": "L1",
                "available": is_win,
                "focus_safe": True,
                "description": "Focus-safe Win32/UIA/TOM/PrintWindow background backend (Home & Pro)",
            },
            "cdp_browser": {
                "tier": "L2",
                "available": True,
                "focus_safe": True,
                "description": "Isolated Playwright browser MCP (v1.4.6+) and CDP attach",
            },
            "remote_seat": {
                "tier": "L3",
                "available": True,
                "connected": bool(seat_st.get("connected")),
                "focus_safe": True,
                "seat": seat_st,
                "description": "Isolated container / VM / remote seat-agent proxy",
            },
            "bg_desktop": {
                "tier": "L3-lite",
                "available": is_win,
                "focus_safe": True,
                "active_desktops": virtual_desktop_bg.list_desktops(),
                "description": "Hidden Win32 CreateDesktopW host (message-routed apps only; no SendInput)",
            },
            "child_session": {
                "tier": "L3-pro",
                "available": bool(edition.get("child_session_supported")),
                "focus_safe": True,
                "reason": (
                    "Supported on this Windows edition (Pro/Enterprise/Education adapter slot)"
                    if edition.get("child_session_supported")
                    else "Unavailable on Windows Home edition; use bg_window or remote_seat (Docker/VM)"
                ),
            },
            "foreground": {
                "tier": "L4",
                "available": is_win,
                "focus_safe": False,
                "description": "Legacy physical mouse/keyboard backend (explicit opt-in)",
            },
        },
        "live_preview": preview_st,
        "active_locks": locks.list_active_locks(),
    }
