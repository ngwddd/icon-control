"""Cross-process window/resource locking for concurrent background agents.

Inspired by agent-control-fabric (MIT): atomic O_CREAT|O_EXCL lock files with
TTL expiration, live-PID checks, TOCTOU stale-file handling, and JSONL audit.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import socket
import time
from typing import Any
import uuid

from computer_mcp import security


def lock_dir() -> Path:
    override = os.environ.get("ICON_CONTROL_LOCK_DIR")
    base = Path(override) if override else (security.data_home() / "state" / "locks")
    base.mkdir(parents=True, exist_ok=True)
    return base


def _safe_name(key: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", str(key))


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return False
            try:
                exit_code = ctypes.c_ulong(0)
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return exit_code.value == 259  # STILL_ACTIVE
                return True
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, PermissionError):
        return False


@dataclass
class LockRecord:
    key: str
    agent: str
    pid: int
    host: str
    token: str
    acquired_at: float
    ttl: float
    note: str = ""

    def expired(self, now: float | None = None) -> bool:
        ts = time.time() if now is None else now
        return (ts - self.acquired_at) > self.ttl or not _pid_alive(self.pid)


class WindowLockError(RuntimeError):
    code = "window_locked"


class ResourceLock:
    """Atomic cross-process lock keyed by resource name (e.g. ``hwnd:12345``)."""

    def __init__(
        self,
        key: str,
        *,
        agent: str = "icon-control",
        ttl: float = 60.0,
        poll: float = 0.03,
        note: str = "",
    ):
        self.key = str(key)
        self.agent = str(agent)
        self.ttl = max(1.0, float(ttl))
        self.poll = max(0.005, float(poll))
        self.note = str(note)
        self._path = lock_dir() / f"{_safe_name(self.key)}.lock"
        self.record: LockRecord | None = None
        self._held = False

    @property
    def path(self) -> Path:
        return self._path

    def _read(self) -> LockRecord | None:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return LockRecord(**data)
        except (OSError, json.JSONDecodeError, TypeError):
            return None

    def _write_new(self, record: LockRecord) -> bool:
        try:
            fd = os.open(str(self._path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except (FileExistsError, PermissionError):
            return False
        payload = json.dumps(asdict(record), ensure_ascii=False).encode("utf-8")
        try:
            os.write(fd, payload)
        finally:
            os.close(fd)
        return True

    def _audit(self, event: str, record: LockRecord | None) -> None:
        line = {
            "ts": time.time(),
            "event": event,
            "key": self.key,
            "agent": self.agent,
            "owner": asdict(record) if record else None,
        }
        try:
            events = lock_dir() / "events.jsonl"
            with events.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def acquire(self, timeout: float = 5.0) -> "ResourceLock":
        rec = LockRecord(
            key=self.key,
            agent=self.agent,
            pid=os.getpid(),
            host=socket.gethostname(),
            token=uuid.uuid4().hex,
            acquired_at=time.time(),
            ttl=self.ttl,
            note=self.note,
        )
        deadline = time.time() + max(0.0, float(timeout))
        while True:
            if self._write_new(rec):
                self.record = rec
                self._held = True
                self._audit("acquired", rec)
                return self

            current = self._read()
            if current is None:
                try:
                    age = time.time() - self._path.stat().st_mtime
                    if age > 1.0:
                        self._path.unlink(missing_ok=True)
                        continue
                except OSError:
                    continue
                if time.time() >= deadline:
                    raise WindowLockError(f"Timed out waiting for lock {self.key!r}")
                time.sleep(self.poll)
                continue

            if current.expired():
                try:
                    self._path.unlink(missing_ok=True)
                    self._audit("reclaimed", current)
                except OSError:
                    pass
                continue

            if time.time() >= deadline:
                raise WindowLockError(
                    f"Resource {self.key!r} is locked by agent={current.agent!r} pid={current.pid}"
                )
            time.sleep(self.poll)

    def release(self) -> None:
        if not self._held or self.record is None:
            return
        current = self._read()
        if current and current.token == self.record.token:
            try:
                self._path.unlink(missing_ok=True)
            except OSError:
                pass
            self._audit("released", self.record)
        self._held = False
        self.record = None

    def __enter__(self) -> "ResourceLock":
        return self.acquire()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()


def list_active_locks() -> list[dict[str, Any]]:
    active: list[dict[str, Any]] = []
    for path in sorted(lock_dir().glob("*.lock")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            rec = LockRecord(**data)
            if not rec.expired():
                active.append(asdict(rec))
        except Exception:
            continue
    return active


@contextmanager
def window_lock(hwnd: int, *, agent: str = "icon-control", timeout: float = 5.0, note: str = ""):
    lock = ResourceLock(f"hwnd:{int(hwnd)}", agent=agent, note=note)
    lock.acquire(timeout=timeout)
    try:
        yield lock
    finally:
        lock.release()
