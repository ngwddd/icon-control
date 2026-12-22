"""Persistent background code execution worker (inspired by OpenAI CUA).

Allows an agent to collapse a multi-step observe -> act -> verify loop into ONE
MCP round trip while preserving helper state across calls, under strict AST
guards, cooperative timeouts, and focus-safe background APIs only.
"""
from __future__ import annotations

import ast
import collections
import itertools
import json
import math
import re
import statistics
import threading
import time
from typing import Any

from computer_mcp.backends import bg_window, cdp_backend, remote_seat

ALLOWED_IMPORTS = frozenset({"json", "math", "re", "time", "statistics", "collections", "itertools"})
FORBIDDEN_ATTRS = frozenset({
    "__subclasses__",
    "__globals__",
    "__builtins__",
    "__code__",
    "__closure__",
    "__loader__",
    "__spec__",
    "__import__",
    "__mro__",
    "__bases__",
    "SetCursorPos",
    "SendInput",
    "keybd_event",
    "mouse_event",
    "SetForegroundWindow",
})
FORBIDDEN_CALLS = frozenset({"eval", "exec", "compile", "open", "__import__", "input", "breakpoint", "globals", "locals", "vars", "getattr", "setattr", "delattr"})

_SAFE_BUILTINS: dict[str, Any] = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "dict": dict,
    "enumerate": enumerate,
    "filter": filter,
    "float": float,
    "int": int,
    "isinstance": isinstance,
    "len": len,
    "list": list,
    "map": map,
    "max": max,
    "min": min,
    "range": range,
    "reversed": reversed,
    "round": round,
    "set": set,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
    "Exception": Exception,
    "ValueError": ValueError,
    "RuntimeError": RuntimeError,
    "TimeoutError": TimeoutError,
}

_ALLOWED_MODULE_MAP = {
    "json": json,
    "math": math,
    "re": re,
    "time": time,
    "statistics": statistics,
    "collections": collections,
    "itertools": itertools,
}


def validate_code(code: str) -> str | None:
    """AST security gate for worker snippets. Returns an error string or None if valid."""
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        return f"SyntaxError: {exc}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top not in ALLOWED_IMPORTS:
                    return f"Disallowed import: {alias.name!r}"
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".", 1)[0]
            if top not in ALLOWED_IMPORTS:
                return f"Disallowed import from: {node.module!r}"
        elif isinstance(node, ast.Attribute):
            if node.attr in FORBIDDEN_ATTRS or node.attr.startswith("__"):
                return f"Disallowed attribute access: {node.attr!r}"
        elif isinstance(node, ast.Name):
            if node.id in FORBIDDEN_CALLS or node.id in FORBIDDEN_ATTRS:
                return f"Disallowed identifier: {node.id!r}"
    return None


class _BgFacade:
    """Focus-safe L1 background window helper exposed inside the worker."""

    def capture(self, hwnd: int, **kwargs: Any) -> dict[str, Any]:
        kwargs.setdefault("include_image", False)
        return bg_window.capture_window_offscreen(int(hwnd), **kwargs)

    def look(self, hwnd: int, **kwargs: Any) -> dict[str, Any]:
        return bg_window.look_window(int(hwnd), **kwargs)

    def act(self, action: str, **kwargs: Any) -> dict[str, Any]:
        return bg_window.execute_action(action=action, **kwargs)

    def status(self) -> dict[str, Any]:
        from computer_mcp import backends
        return backends.capabilities_matrix()


class _CdpFacade:
    """Focus-safe L2 CDP helper exposed inside the worker."""

    def targets(self, host: str = "127.0.0.1", port: int = 9222) -> dict[str, Any]:
        return cdp_backend.list_targets(host=host, port=port)

    def execute(self, action: str, **kwargs: Any) -> dict[str, Any]:
        return cdp_backend.execute(action=action, **kwargs)


class _SeatFacade:
    """L3 remote seat proxy helper exposed inside the worker."""

    def status(self) -> dict[str, Any]:
        return remote_seat.manager().status()

    def call(self, tool: str, arguments: dict[str, Any] | None = None, timeout: float = 30.0) -> dict[str, Any]:
        return remote_seat.manager().call_tool(tool, arguments or {}, timeout=timeout)


def _safe_import(name: str, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002
    top = str(name).split(".", 1)[0]
    if top not in ALLOWED_IMPORTS:
        raise ImportError(f"Import of {name!r} is not allowed in bg_worker")
    return _ALLOWED_MODULE_MAP[top]


class PersistentWorker:
    """Holds persistent `state` across calls and executes bounded background loops."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.state: dict[str, Any] = {}
        self.runs: int = 0
        self.last_run_at: float = 0.0
        self._bg = _BgFacade()
        self._cdp = _CdpFacade()
        self._seat = _SeatFacade()

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "ok": True,
                "success": True,
                "runs": self.runs,
                "last_run_at": self.last_run_at,
                "state_keys": sorted(self.state.keys()),
                "allowed_imports": sorted(ALLOWED_IMPORTS),
            }

    def reset(self) -> dict[str, Any]:
        with self._lock:
            cleared = len(self.state)
            self.state.clear()
            return {"ok": True, "success": True, "cleared_keys": cleared}

    def run(self, code: str, *, timeout_s: float = 15.0, intent: str = "") -> dict[str, Any]:
        if not isinstance(code, str) or not code.strip():
            return {"ok": False, "code": "invalid_argument", "error": "bg_worker requires non-empty code"}
        err = validate_code(code)
        if err is not None:
            return {"ok": False, "code": "invalid_argument", "error": f"Worker policy rejected code: {err}"}

        max_timeout = max(0.5, min(60.0, float(timeout_s)))
        with self._lock:
            started = time.perf_counter()
            deadline = started + max_timeout
            logs: list[str] = []

            def _check_deadline() -> None:
                try:
                    from computer_mcp import live_preview

                    if live_preview.is_paused():
                        raise RuntimeError("bg_worker cancelled: Live Preview paused")
                except RuntimeError:
                    raise
                except Exception:
                    pass
                if time.perf_counter() > deadline:
                    raise TimeoutError(f"bg_worker exceeded timeout ({max_timeout}s)")

            def _coop_sleep(seconds: float) -> None:
                target = time.perf_counter() + max(0.0, float(seconds))
                while time.perf_counter() < target:
                    _check_deadline()
                    time.sleep(min(0.05, max(0.0, target - time.perf_counter())))

            def _wait_until(predicate, wait_timeout: float = 5.0, interval: float = 0.1) -> bool:
                end = min(deadline, time.perf_counter() + max(0.0, float(wait_timeout)))
                while time.perf_counter() < end:
                    _check_deadline()
                    if predicate():
                        return True
                    _coop_sleep(interval)
                return bool(predicate())

            def _log(*args: Any, **_kwargs: Any) -> None:
                if len(logs) < 200:
                    logs.append(" ".join(str(a) for a in args)[:1000])

            builtins_env = dict(_SAFE_BUILTINS)
            builtins_env["__import__"] = _safe_import
            builtins_env["print"] = _log

            env: dict[str, Any] = {
                "__builtins__": builtins_env,
                "state": self.state,
                "bg": self._bg,
                "cdp": self._cdp,
                "seat": self._seat,
                "sleep": _coop_sleep,
                "wait_until": _wait_until,
                "check_deadline": _check_deadline,
                "json": json,
                "math": math,
                "re": re,
                "result": None,
            }
            try:
                compiled = compile(code, "<bg_worker>", "exec")
                exec(compiled, env, env)  # noqa: S102
                self.runs += 1
                self.last_run_at = time.time()
                out_val = env.get("result")
                # Ensure JSON-serializable output
                try:
                    json.dumps(out_val, ensure_ascii=False)
                except TypeError:
                    out_val = repr(out_val)
                return {
                    "ok": True,
                    "success": True,
                    "backend": "bg_worker",
                    "intent": intent,
                    "result": out_val,
                    "logs": logs,
                    "state_keys": sorted(self.state.keys()),
                    "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
                }
            except TimeoutError as exc:
                return {
                    "ok": False,
                    "code": "timeout",
                    "error": str(exc),
                    "logs": logs,
                    "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
                }
            except Exception as exc:  # noqa: BLE001
                return {
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "logs": logs,
                    "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 2),
                }


_WORKER = PersistentWorker()


def worker() -> PersistentWorker:
    return _WORKER
