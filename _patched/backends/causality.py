"""Action causality & stuck-loop detector for background backends (v1.5.3).

Tracks consecutive no-effect actions against the same target signature and
emits a structured `stuck_loop_warning` once the threshold is reached so the
calling LLM switches strategy (e.g., from coordinates to SoM / CDP / remote_seat)
instead of repeating futile clicks.
"""
from __future__ import annotations

import threading
import time
from typing import Any


class StuckLoopTracker:
    """Thread-safe streak counter for repeated no-effect actions."""

    def __init__(self, threshold: int = 3, window_s: float = 60.0) -> None:
        self._lock = threading.Lock()
        self.threshold = max(2, int(threshold))
        self.window_s = max(5.0, float(window_s))
        self._streaks: dict[str, tuple[int, float]] = {}

    def record(self, key: str, *, changed: bool | None) -> dict[str, Any]:
        """Record an action outcome for `key` and return loop diagnostics."""
        now = time.time()
        with self._lock:
            if changed is True:
                self._streaks.pop(key, None)
                return {"no_effect_streak": 0, "stuck_loop_warning": False}
            if changed is None:
                return {"no_effect_streak": 0, "stuck_loop_warning": False}

            prev_count, prev_ts = self._streaks.get(key, (0, 0.0))
            count = (prev_count + 1) if (now - prev_ts) <= self.window_s else 1
            self._streaks[key] = (count, now)
            if len(self._streaks) > 128:
                oldest = min(self._streaks.items(), key=lambda kv: kv[1][1])[0]
                self._streaks.pop(oldest, None)
            stuck = count >= self.threshold
            out: dict[str, Any] = {
                "no_effect_streak": count,
                "stuck_loop_warning": stuck,
            }
            if stuck:
                out["stuck_hint"] = (
                    f"{count} consecutive actions on {key} produced no observable change; "
                    "try bg_look(mode='som'), cdp_act(action='snapshot'), or remote_seat."
                )
            return out

    def reset(self) -> None:
        with self._lock:
            self._streaks.clear()


_TRACKER = StuckLoopTracker()


def tracker() -> StuckLoopTracker:
    return _TRACKER
