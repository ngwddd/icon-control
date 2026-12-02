"""Passively sample Windows desktop state during one installed browser smoke test."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
TEST = "BrowserHttpTests.test_live_http_actions_and_redirect_chain_rebind"
SAMPLE_INTERVAL = 0.01
MAX_SAMPLE_GAP = 0.10
TEST_TIMEOUT = 45


class LastInputInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def windows_sampler():
    user = ctypes.WinDLL("user32", use_last_error=True)
    cursor = user.GetCursorPos
    cursor.argtypes, cursor.restype = [ctypes.POINTER(wintypes.POINT)], wintypes.BOOL
    foreground = user.GetForegroundWindow
    foreground.argtypes, foreground.restype = [], wintypes.HWND
    last_input = user.GetLastInputInfo
    last_input.argtypes, last_input.restype = [ctypes.POINTER(LastInputInfo)], wintypes.BOOL

    def sample():
        point = wintypes.POINT()
        info = LastInputInfo(ctypes.sizeof(LastInputInfo), 0)
        if not cursor(ctypes.byref(point)) or not last_input(ctypes.byref(info)):
            raise OSError("Cannot sample the interactive Windows desktop")
        return (point.x, point.y), foreground(), info.dwTime

    return sample


def observe(sample):
    changes = dict(cursor=0, foreground=0, last_input_tick=0)
    previous = sample()
    if not previous[1]:
        raise RuntimeError("Choose a stable foreground window in the isolated guest")
    samples = 1
    start = last = time.monotonic()
    max_gap = 0.0
    timed_out = False
    with tempfile.TemporaryFile() as log:
        child = subprocess.Popen(
            [sys.executable, str(ROOT / "tests" / "test_browser_http.py"), TEST, "-v"],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            while True:
                current = sample()
                for index, name in enumerate(changes):
                    changes[name] += current[index] != previous[index]
                previous = current
                samples += 1
                now = time.monotonic()
                max_gap = max(max_gap, now - last)
                last = now
                if child.poll() is not None:
                    break
                if now - start > TEST_TIMEOUT:
                    timed_out = True
                    break
                time.sleep(SAMPLE_INTERVAL)
        finally:
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=5)
        log.seek(0)
        summary = log.read().decode("utf-8", errors="replace")
    ran = bool(re.search(r"Ran 1 test in .+\r?\n\r?\nOK(?:\r?\n|$)", summary))
    passed = (ran and child.returncode == 0 and not any(changes.values()) and not timed_out
              and max_gap <= MAX_SAMPLE_GAP)
    return {
        "passed": passed,
        "browser_smoke": ran and child.returncode == 0,
        "timed_out": timed_out,
        "samples": samples,
        "max_sample_gap_ms": round(1000 * max_gap, 2),
        "observed_changes": changes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-isolated-windows-guest", action="store_true",
                        help="Confirm this is an exclusive Windows test guest with no user activity.")
    args = parser.parse_args()
    if not args.confirm_isolated_windows_guest:
        parser.error("Requires an exclusive Windows test guest")
    if sys.platform != "win32" or not importlib.util.find_spec("playwright"):
        parser.error("Requires the Windows candidate wheel with the browser extra")
    report = observe(windows_sampler())
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
