"""Idempotent MCP client auto-configuration with timestamped backups & undo (v1.5.2).

Supports Windows & cross-platform standard paths:
  - claude-desktop : %APPDATA%\\Claude\\claude_desktop_config.json (JSON mcpServers)
  - claude-code    : %USERPROFILE%\\.claude.json (JSON mcpServers)
  - cursor         : %USERPROFILE%\\.cursor\\mcp.json (JSON mcpServers)
  - antigravity    : %USERPROFILE%\\.gemini\\antigravity\\mcp_config.json (JSON mcpServers)
  - codex          : %USERPROFILE%\\.codex\\config.toml (TOML [mcp_servers.icon-control])
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
from typing import Any

from computer_mcp import policy, security

SUPPORTED_CLIENTS = ("claude-desktop", "claude-code", "cursor", "antigravity", "codex")
SUPPORTED_PROFILES = ("full", "background", "minimal", "browser")
_CODEX_BEGIN = "# >>> icon-control managed >>>"
_CODEX_END = "# <<< icon-control managed <<<"

AGENT_SKILL_MD = """---
name: icon-control-background
description: Operate Windows desktop apps and Chromium/Electron pages in the background without stealing the user's mouse or foreground focus via Icon Control MCP.
---

# Icon Control Background Automation Playbook

1. **Always prefer background-first tools** so the user keeps their mouse and active window:
   - Inspect windows cheaply with `bg_look(hwnd, mode="auto")` (compact UIA tree -> OCR -> image) or `bg_look(hwnd, mode="som")` for numbered Set-of-Mark badges `[1..N]`.
   - Act via `bg_act` (`click`/`type`/`read_text`/`select_all`/`undo`/`clear`/`park`/`unpark`/`office_read`/`office_write`) using `name`, `mark_id`, or `visual_query`. Pass `verify_change=true` when confirming state transitions.
2. **For Chrome, Edge, and Electron apps**, prefer `cdp_act`:
   - Use `cdp_act(action="discover")` or `cdp_act(action="launch", profile="default")` for a persistent background browser.
   - Use `cdp_act(action="snapshot")` to obtain compact `ref` IDs (`e1`, `e2`...), piercing open Shadow DOM and same-origin iframes automatically.
   - Use `cdp_act(action="upload_file", files=[...])` instead of clicking file pickers; use `cdp_act(action="handoff", reason="...")` if login or CAPTCHA requires the human.
3. **Collapse multi-step loops** with `bg_worker` instead of making 15 separate MCP round trips.
4. **Never fight a refusal**: if `bg_act` returns `code="background_unavailable"` or `stuck_loop_warning=true`, switch strategy (`som` -> `cdp_act` -> `seat_call` isolated VM/container) rather than blindly retrying.
"""


def client_skill_path(client: str, *, home_override: Path | None = None) -> Path | None:
    """Return the standard Agent Skill file path for clients that load SKILL.md."""
    c = str(client or "").strip().lower()
    home = home_override or Path.home()
    if c == "claude-code":
        return home / ".claude" / "skills" / "icon-control-background" / "SKILL.md"
    if c == "codex":
        return home / ".codex" / "skills" / "icon-control-background" / "SKILL.md"
    if c == "cursor":
        return home / ".cursor" / "skills" / "icon-control-background" / "SKILL.md"
    if c == "antigravity":
        return home / ".gemini" / "antigravity" / "skills" / "icon-control-background" / "SKILL.md"
    return None


def client_config_path(client: str, *, home_override: Path | None = None, appdata_override: Path | None = None) -> Path:
    c = str(client or "").strip().lower()
    home = home_override or Path.home()
    appdata = appdata_override or Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
    if c == "claude-desktop":
        return appdata / "Claude" / "claude_desktop_config.json"
    if c == "claude-code":
        cfg_dir = os.environ.get("CLAUDE_CONFIG_DIR")
        return (Path(cfg_dir) / ".claude.json") if (cfg_dir and home_override is None) else (home / ".claude.json")
    if c == "cursor":
        return home / ".cursor" / "mcp.json"
    if c == "antigravity":
        return home / ".gemini" / "antigravity" / "mcp_config.json"
    if c == "codex":
        return home / ".codex" / "config.toml"
    raise ValueError(f"Unsupported client {client!r}; expected one of {SUPPORTED_CLIENTS}")


def build_server_entry(
    *,
    backend: str = "auto",
    profile: str = "full",
    policy_mode: str | None = None,
    python_exe: str | None = None,
) -> dict[str, Any]:
    exe = str(Path(python_exe or sys.executable).absolute())
    env = {
        "ICON_CONTROL_HOME": str(security.data_home()),
        "ICON_CONTROL_POLICY": str(policy_mode or policy.mode()),
        "ICON_CONTROL_BACKEND": str(backend or "auto"),
    }
    clean_profile = str(profile or "full").strip().lower()
    if clean_profile in SUPPORTED_PROFILES and clean_profile != "full":
        env["ICON_CONTROL_PROFILE"] = clean_profile
    return {
        "command": exe,
        "args": ["-m", "computer_mcp.launcher", "stdio"],
        "env": env,
    }


def render_client_snippet(
    client: str,
    *,
    backend: str = "auto",
    profile: str = "full",
    policy_mode: str | None = None,
) -> str:
    entry = build_server_entry(backend=backend, profile=profile, policy_mode=policy_mode)
    if str(client).strip().lower() == "codex":
        args_toml = ", ".join(json.dumps(a) for a in entry["args"])
        env_lines = "\n".join(f"{k} = {json.dumps(v)}" for k, v in entry["env"].items())
        return (
            f"{_CODEX_BEGIN}\n"
            "[mcp_servers.icon-control]\n"
            f"command = {json.dumps(entry['command'])}\n"
            f"args = [{args_toml}]\n\n"
            "[mcp_servers.icon-control.env]\n"
            f"{env_lines}\n"
            f"{_CODEX_END}\n"
        )
    return json.dumps({"mcpServers": {"icon-control": entry}}, ensure_ascii=False, indent=2) + "\n"


def _backup_file(path: Path) -> Path | None:
    if not path.is_file():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bak = path.with_name(f"{path.name}.icon-control-{stamp}.bak")
    shutil.copy2(path, bak)
    return bak


def _latest_backup(path: Path) -> Path | None:
    if not path.parent.is_dir():
        return None
    matches = sorted(path.parent.glob(f"{path.name}.icon-control-*.bak"))
    return matches[-1] if matches else None


def setup_client(
    client: str,
    *,
    backend: str = "auto",
    profile: str = "full",
    policy_mode: str | None = None,
    with_skill: bool = False,
    dry_run: bool = False,
    undo: bool = False,
    config_path: Path | None = None,
    skill_path_override: Path | None = None,
) -> dict[str, Any]:
    """Install, preview (`dry_run`), or restore (`undo`) Icon Control in an MCP client config."""
    c = str(client or "").strip().lower()
    if c not in SUPPORTED_CLIENTS:
        return {"ok": False, "code": "invalid_argument", "error": f"Unsupported client {client!r}; expected {SUPPORTED_CLIENTS}"}
    clean_profile = str(profile or "full").strip().lower()
    if clean_profile not in SUPPORTED_PROFILES:
        return {"ok": False, "code": "invalid_argument", "error": f"Unsupported profile {profile!r}; expected {SUPPORTED_PROFILES}"}

    target = config_path or client_config_path(c)
    skill_target = skill_path_override if skill_path_override is not None else client_skill_path(c)

    if undo:
        bak = _latest_backup(target)
        if bak is None:
            return {"ok": False, "code": "no_target", "error": f"No Icon Control backup found for {target}"}
        if dry_run:
            return {"ok": True, "dry_run": True, "client": c, "action": "undo", "path": str(target), "restore_from": str(bak)}
        shutil.copy2(bak, target)
        skill_removed = False
        if skill_target and skill_target.is_file():
            try:
                skill_target.unlink()
                skill_removed = True
            except OSError:
                pass
        return {
            "ok": True,
            "success": True,
            "client": c,
            "action": "undo",
            "path": str(target),
            "restored_from": str(bak),
            "skill_removed": skill_removed,
        }

    entry = build_server_entry(backend=backend, profile=clean_profile, policy_mode=policy_mode)

    def _maybe_write_skill() -> str | None:
        if not with_skill or skill_target is None or dry_run:
            return None
        skill_target.parent.mkdir(parents=True, exist_ok=True)
        skill_target.write_text(AGENT_SKILL_MD, encoding="utf-8")
        return str(skill_target)

    if c == "codex":
        block = render_client_snippet("codex", backend=backend, profile=clean_profile, policy_mode=policy_mode)
        existing = target.read_text(encoding="utf-8") if target.is_file() else ""
        pattern = re.compile(rf"{re.escape(_CODEX_BEGIN)}[\s\S]*?{re.escape(_CODEX_END)}\n?", re.MULTILINE)
        if pattern.search(existing):
            updated = pattern.sub(block, existing, count=1)
        else:
            sep = "" if (not existing or existing.endswith("\n")) else "\n"
            updated = f"{existing}{sep}\n{block}" if existing.strip() else block
        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "client": c,
                "profile": clean_profile,
                "path": str(target),
                "skill_path": str(skill_target) if (with_skill and skill_target) else None,
                "preview": block,
            }
        target.parent.mkdir(parents=True, exist_ok=True)
        bak = _backup_file(target)
        target.write_text(updated, encoding="utf-8")
        return {
            "ok": True,
            "success": True,
            "client": c,
            "profile": clean_profile,
            "path": str(target),
            "backup": str(bak) if bak else None,
            "skill_installed": _maybe_write_skill(),
            "format": "toml",
        }

    # JSON mcpServers clients
    data: dict[str, Any] = {}
    if target.is_file():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except json.JSONDecodeError as exc:
            return {"ok": False, "error": f"Existing JSON config at {target} is invalid: {exc}"}
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        servers = {}
        data["mcpServers"] = servers
    servers["icon-control"] = entry
    rendered = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "client": c,
            "profile": clean_profile,
            "path": str(target),
            "skill_path": str(skill_target) if (with_skill and skill_target) else None,
            "entry": entry,
        }
    target.parent.mkdir(parents=True, exist_ok=True)
    bak = _backup_file(target)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(rendered, encoding="utf-8")
    os.replace(tmp, target)
    return {
        "ok": True,
        "success": True,
        "client": c,
        "profile": clean_profile,
        "path": str(target),
        "backup": str(bak) if bak else None,
        "skill_installed": _maybe_write_skill(),
        "format": "json",
    }
