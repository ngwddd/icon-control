"""Zero-friction isolated seat orchestrator & named seat store (v1.5.2).

Manages:
  1. Named seat registry (`state/seats.json`) so users can reconnect to saved
     VM / Docker / WSL2 / Pro Child Session seats by label without re-typing URL/token.
  2. Automatic environment detection on Windows Home & Pro:
     - Properly decodes UTF-16LE `wsl --list --quiet` to distinguish installed WSL2
       distros from an uninitialized `wsl.exe` stub.
     - Detects Docker CLI availability.
     - Detects Windows Pro/Enterprise Child Session support.
  3. One-command `seat up / status / down` lifecycle with auto-generated Bearer token.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
from typing import Any

from computer_mcp import security

_MANAGED_SEAT: dict[str, Any] = {}


def _seats_file() -> Path:
    override = os.environ.get("ICON_CONTROL_SEATS_FILE")
    path = Path(override) if override else (security.data_home() / "state" / "seats.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def load_saved_seats() -> dict[str, dict[str, Any]]:
    path = _seats_file()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_seat(label: str, *, url: str, token: str, kind: str = "vm") -> dict[str, Any]:
    clean_label = str(label or "").strip()
    if not clean_label:
        return {"ok": False, "code": "invalid_argument", "error": "Seat label is required"}
    seats = load_saved_seats()
    seats[clean_label] = {
        "label": clean_label,
        "url": str(url).strip().rstrip("/"),
        "token": str(token).strip(),
        "kind": str(kind or "vm"),
        "saved_at": time.time(),
    }
    path = _seats_file()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(seats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return {"ok": True, "success": True, "label": clean_label, "kind": kind, "url": seats[clean_label]["url"]}


def remove_saved_seat(label: str) -> dict[str, Any]:
    seats = load_saved_seats()
    removed = seats.pop(str(label), None) is not None
    if removed:
        path = _seats_file()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(seats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    return {"ok": True, "success": True, "label": str(label), "removed": removed}


def list_saved_seats() -> list[dict[str, Any]]:
    """Return saved seat summaries without leaking raw Bearer tokens."""
    out = []
    for label, entry in sorted(load_saved_seats().items()):
        out.append({
            "label": label,
            "kind": entry.get("kind"),
            "url": entry.get("url"),
            "has_token": bool(entry.get("token")),
            "saved_at": entry.get("saved_at"),
        })
    return out


def probe_wsl_distros() -> dict[str, Any]:
    """Detect installed WSL2 distributions accurately (handles Windows UTF-16LE output)."""
    exe = shutil.which("wsl")
    if not exe:
        return {"available": False, "executable": None, "distros": [], "reason": "wsl_not_installed"}
    try:
        proc = subprocess.run([exe, "--list", "--quiet"], capture_output=True, timeout=4)
        raw = proc.stdout or b""
        text = raw.decode("utf-16-le", errors="ignore") if b"\x00" in raw else raw.decode("utf-8", errors="ignore")
        lines = [ln.strip().lstrip("\ufeff") for ln in text.splitlines() if ln.strip()]
        # Uninitialized Windows WSL stub exits non-zero or prints install help
        if proc.returncode != 0 or any("wsl.exe --install" in ln.lower() or "aka.ms/wsl" in ln.lower() for ln in lines):
            return {
                "available": False,
                "executable": exe,
                "distros": [],
                "reason": "no_wsl_distro_installed",
                "hint": "Run `wsl --install -d Ubuntu` once to enable WSL2 isolated seats",
            }
        return {"available": bool(lines), "executable": exe, "distros": lines, "reason": "ready" if lines else "no_wsl_distro_installed"}
    except Exception as exc:
        return {"available": False, "executable": exe, "distros": [], "reason": f"probe_error:{type(exc).__name__}"}


def probe_docker() -> dict[str, Any]:
    exe = shutil.which("docker")
    if not exe:
        return {"available": False, "executable": None, "reason": "docker_not_installed"}
    try:
        proc = subprocess.run([exe, "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=4)
        if proc.returncode == 0 and proc.stdout.strip():
            return {"available": True, "executable": exe, "version": proc.stdout.strip(), "reason": "ready"}
        return {"available": False, "executable": exe, "reason": "docker_daemon_not_running"}
    except Exception as exc:
        return {"available": False, "executable": exe, "reason": f"probe_error:{type(exc).__name__}"}


def drivers_status() -> dict[str, Any]:
    from computer_mcp.backends import windows_edition_info

    wsl = probe_wsl_distros()
    docker = probe_docker()
    ed = windows_edition_info()
    return {
        "wsl": wsl,
        "docker": docker,
        "child_session": {
            "available": bool(ed.get("child_session_supported")),
            "edition_id": ed.get("edition_id"),
        },
        "saved_seats": list_saved_seats(),
        "managed_seat": {
            k: v for k, v in _MANAGED_SEAT.items() if k != "token" and k != "proc"
        } if _MANAGED_SEAT else None,
    }


def seat_up(
    *,
    driver: str = "auto",
    port: int | None = None,
    distro: str | None = None,
    image: str = "icon-control-seat:1.5.2",
) -> dict[str, Any]:
    """Start an isolated seat container/WSL agent and auto-connect remote_seat."""
    from computer_mcp.backends import remote_seat

    choice = str(driver or "auto").strip().lower()
    st = drivers_status()
    if choice == "auto":
        if st["docker"]["available"]:
            choice = "docker"
        elif st["wsl"]["available"]:
            choice = "wsl"
        else:
            return {
                "ok": False,
                "code": "seat_unavailable",
                "error": "No automatic isolated seat runtime (Docker or installed WSL2 distro) is ready on this host",
                "drivers": st,
                "hint": "Install Ubuntu via `wsl --install -d Ubuntu`, install Docker Desktop, or connect a saved Windows VM via `seat_call(action='connect', label=...)`",
            }

    chosen_port = int(port) if port and int(port) > 0 else _free_port()
    token = secrets.token_urlsafe(24)

    if choice == "docker":
        if not st["docker"]["available"]:
            return {"ok": False, "code": "seat_unavailable", "error": f"Docker not ready: {st['docker'].get('reason')}"}
        cname = f"icon-control-seat-{chosen_port}"
        cmd = [
            st["docker"]["executable"],
            "run",
            "-d",
            "--rm",
            "--name",
            cname,
            "-p",
            f"127.0.0.1:{chosen_port}:8765",
            "-e",
            f"ICON_CONTROL_SEAT_TOKEN={token}",
            image,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            return {
                "ok": False,
                "code": "seat_unavailable",
                "error": f"Docker run failed: {(proc.stderr or proc.stdout).strip()[:300]}",
                "hint": f"Build the image first: docker build -f tools/sandbox/Dockerfile.seat -t {image} .",
            }
        url = f"http://127.0.0.1:{chosen_port}"
        _MANAGED_SEAT.clear()
        _MANAGED_SEAT.update(driver="docker", container=cname, port=chosen_port, url=url, token=token, started_at=time.time())
        conn = remote_seat.manager().connect(url, token, kind="docker", label=cname, verify=False)
        return {"ok": True, "success": True, "driver": "docker", "container": cname, "url": url, "connected": conn.get("ok")}

    if choice == "wsl":
        if not st["wsl"]["available"]:
            return {
                "ok": False,
                "code": "seat_unavailable",
                "error": f"WSL2 not ready: {st['wsl'].get('reason')}",
                "hint": st["wsl"].get("hint", "Install a WSL distro first"),
            }
        target_distro = distro or st["wsl"]["distros"][0]
        cmd = [
            st["wsl"]["executable"],
            "-d",
            target_distro,
            "--",
            "python3",
            "-m",
            "computer_mcp.launcher",
            "seat-agent",
            "--host",
            "127.0.0.1",
            "--port",
            str(chosen_port),
        ]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            return {"ok": False, "code": "seat_unavailable", "error": f"Failed to launch WSL seat: {exc}"}
        url = f"http://127.0.0.1:{chosen_port}"
        _MANAGED_SEAT.clear()
        _MANAGED_SEAT.update(driver="wsl", distro=target_distro, pid=int(proc.pid), proc=proc, port=chosen_port, url=url, token=token, started_at=time.time())
        conn = remote_seat.manager().connect(url, token, kind="wsl2", label=f"wsl-{target_distro}", verify=False)
        return {"ok": True, "success": True, "driver": "wsl", "distro": target_distro, "pid": int(proc.pid), "url": url, "connected": conn.get("ok")}

    return {"ok": False, "code": "invalid_argument", "error": f"Unsupported seat driver: {choice!r}; expected auto|docker|wsl"}


def seat_down() -> dict[str, Any]:
    from computer_mcp.backends import remote_seat

    if not _MANAGED_SEAT:
        remote_seat.manager().disconnect()
        return {"ok": True, "success": True, "stopped": False, "reason": "no_managed_seat"}
    info = dict(_MANAGED_SEAT)
    _MANAGED_SEAT.clear()
    remote_seat.manager().disconnect()
    if info.get("driver") == "docker" and info.get("container"):
        exe = shutil.which("docker")
        if exe:
            subprocess.run([exe, "rm", "-f", str(info["container"])], capture_output=True, timeout=10)
    elif info.get("proc") is not None:
        try:
            info["proc"].terminate()
        except Exception:
            pass
    return {"ok": True, "success": True, "stopped": True, "driver": info.get("driver")}
