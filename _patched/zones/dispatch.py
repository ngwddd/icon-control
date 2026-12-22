"""zones/dispatch.py — 工具分发表（R4 从 mcp.py 搬出）

一行不改地把原来的 if/elif 链搬进来，只做成一个函数：
    dispatch(name, arguments, *, computer_state, mouse_controller, keyboard_controller)
        → {"result": dict | None, "screenshot_data": dict | None}

为什么不做成「每区一个 dict[name] = callable」：那需要拆开 80 个分支、逐个改造
闭包与默认参数，风险高收益低。先保证**行为零变化**，命名与分区细化放 R8。

依赖（全部来自 computer_mcp 内部与标准库）：
    actions.*  core.*  ui_ext  macro_ext  ocr_ext  anchor_mem  live/verify_flow/vision_state（分支内懒导入）
"""

from __future__ import annotations

import json
from typing import Any

from computer_mcp.actions import (
    keyboard as keyboard_actions,
    mouse as mouse_actions,
    screenshot as screenshot_actions,
    window as window_actions,
    focused_app as focused_app_actions,
    accessibility_tree as accessibility_tree_actions,
    config as config_actions,
)
from computer_mcp.core import screenshot as capture_core
from computer_mcp.core.state import ComputerState
from computer_mcp import ui_ext
from computer_mcp import macro_ext
from computer_mcp import ocr_ext
from computer_mcp import anchor_mem


VALUE_PREVIEW = 200

# A held key is capped so a caller typo cannot pin the keyboard down.
MAX_HOLD_MS = 10_000.0


def _trim_state(state: dict, full: bool) -> dict:
    """Keep a document's text out of the transcript unless it was asked for."""
    value = state.get("value")
    if full or value is None or not isinstance(value, str) or len(value) <= VALUE_PREVIEW:
        return state
    trimmed = dict(state)
    trimmed["value_length"] = len(value)
    trimmed["value_preview"] = value[:VALUE_PREVIEW] + "…"
    trimmed["value"] = None
    trimmed["value_truncated"] = True
    return trimmed


def _resolve_element(arguments: dict, key: str = "name"):
    """Resolve a target once, consistently, for every element-aware tool.

    Returns ``(target, hwnd, failure)``. A failure is a ready-to-return payload:
    ambiguity is an error, not a reason to pick the first candidate, and a
    reference that no longer resolves is reported as stale rather than guessed.
    """
    import win32gui as _gui

    from computer_mcp import snapshots as _snap
    from computer_mcp import ui_ext as _ui

    if arguments.get("ref"):
        try:
            position = _snap.resolve(str(arguments["ref"]), arguments.get("hwnd"))
        except _snap.StaleReference as exc:
            return {}, None, dict(ok=False, code="stale_element", error=str(exc))
        except Exception as exc:                        # noqa: BLE001
            return {}, None, dict(ok=False, error=f"{type(exc).__name__}: {exc}")
        target = dict(position)
        hwnd = target.get("hwnd") or arguments.get("hwnd") or _gui.GetForegroundWindow()
        return target, hwnd, None

    wanted = arguments.get(key) or arguments.get("name") or arguments.get("query")
    if not wanted:
        return {}, None, None                            # free input / caller decides
    window = arguments.get("hwnd") or _gui.GetForegroundWindow()
    try:
        found = _ui.ui_find(name=str(wanted), hwnd=window,
                            exact=bool(arguments.get("exact", False)), index=0)
    except Exception as exc:                            # noqa: BLE001
        return {}, None, dict(ok=False, error=f"{type(exc).__name__}: {exc}")
    candidates = found.get("candidates") or []
    exact_hits = [item for item in candidates if str(item.get("name", "")) == str(wanted)]
    if len(candidates) > 1 and len(exact_hits) != 1:
        return {}, None, dict(ok=False, code="ambiguous",
                              error="多个同名控件；请给出 element ref 或 index",
                              candidates=candidates[:5])
    target = dict(exact_hits[0] if len(exact_hits) == 1 else (found.get("target") or {}))
    target.setdefault("hwnd", int(window))
    return target, int(window), None


def _ensure_focus(hwnd, path, mouse) -> dict | None:
    """Put the keyboard focus on the target; refuse rather than type elsewhere."""
    from computer_mcp import element_ops as _eo

    try:
        outcome = _eo.perform(int(hwnd), str(path), "focus", None, mouse)
    except Exception as exc:                            # noqa: BLE001
        outcome = dict(ok=False, error=f"{type(exc).__name__}: {exc}")
    if outcome.get("ok"):
        return None
    try:
        state = _eo.read_state(int(hwnd), str(path))
    except Exception:                                   # noqa: BLE001
        state = {}
    if state.get("focused"):
        return None                                     # already where we want to type
    return dict(ok=False, code="focus_failed", action_executed=False,
                error="无法把焦点放到目标控件；未发送任何按键",
                focus_error=outcome.get("error"))


def _presence_from_scan(found: dict) -> bool | None:
    """Does a ui_find result prove the target is there — or prove it is not?

    ``ui_find`` has a visit budget now: ``found=0, truncated=true`` means "not among
    the controls I read", not "not on screen". Only a complete, error-free scan may
    answer False; anything less is unknown, and callers must not turn unknown into
    verified_absent.
    """
    if not isinstance(found, dict) or not found.get("ok"):
        return None
    if int(found.get("found") or 0) > 0:
        return True
    complete = found.get("scan_complete")
    if complete is None:
        # Older result shape: fall back to the truncation / error flags.
        complete = (not found.get("truncated")
                    and not int(found.get("scan_errors") or 0))
    # No hits and the scan finished: that is proof of absence, not presence.
    return False if complete else None


def dispatch(name: str, arguments: dict, *, computer_state, mouse_controller,
             keyboard_controller) -> dict:
    from computer_mcp.execution import operation
    from computer_mcp.input_guard import MouseController, KeyboardController
    with operation(name, arguments):
        return _dispatch_impl(name, arguments, computer_state=computer_state,
            mouse_controller=mouse_controller if isinstance(mouse_controller, MouseController) else MouseController(mouse_controller),
            keyboard_controller=keyboard_controller if isinstance(keyboard_controller, KeyboardController) else KeyboardController(keyboard_controller))

def _dispatch_impl(name: str, arguments: dict, *, computer_state, mouse_controller,
             keyboard_controller) -> dict:
    """执行非闸门部分的分发；返回 {result, screenshot_data}。"""
    from computer_mcp.zones import aliases as _aliases
    name = _aliases.resolve(name)      # 新名→旧名（实现仍是旧名）
    from computer_mcp import control as _ctl
    from computer_mcp.permission import INPUT_TOOLS as _INPUTS
    _is_input = name in _INPUTS
    if _is_input:
        _ctl.quiet()          # 注入前开静默窗：自己的事件不算用户接管
    result: dict[str, Any] | None = None
    screenshot_data: dict[str, Any] | None = None

    # Mouse actions
    if name == "click":
        result = mouse_actions.click(
            button=arguments.get("button", "left"),
            controller=mouse_controller,
            x=arguments.get("x"), y=arguments.get("y"),
            frame_id=arguments.get("frame_id")
        )
    elif name == "double_click":
        result = mouse_actions.double_click(
            button=arguments.get("button", "left"),
            controller=mouse_controller,
            x=arguments.get("x"), y=arguments.get("y"),
            frame_id=arguments.get("frame_id")
        )
    elif name == "triple_click":
        result = mouse_actions.triple_click(
            button=arguments.get("button", "left"),
            controller=mouse_controller
        )
    elif name == "button_down":
        result = mouse_actions.button_down(
            button=arguments.get("button", "left"),
            controller=mouse_controller
        )
    elif name == "button_up":
        result = mouse_actions.button_up(
            button=arguments.get("button", "left"),
            controller=mouse_controller
        )
    elif name == "drag":
        result = mouse_actions.drag(
            start=arguments["start"],
            end=arguments["end"],
            button=arguments.get("button", "left"),
            controller=mouse_controller,
            frame_id=arguments.get("frame_id")
        )
    elif name == "scroll":
        result = mouse_actions.scroll(dy=arguments['dy'], dx=arguments.get('dx', 0),
                                      x=arguments.get('x'), y=arguments.get('y'), controller=mouse_controller)
    elif name == "mouse_move":
        result = mouse_actions.move_mouse(
            x=arguments["x"],
            y=arguments["y"],
            controller=mouse_controller
        )
    
    # Keyboard actions
    elif name == "type":
        result = keyboard_actions.type_text(
            text=arguments["text"],
            controller=keyboard_controller
        )
    elif name == "key_down":
        result = keyboard_actions.key_down(
            key=arguments["key"],
            controller=keyboard_controller
        )
    elif name == "key_up":
        result = keyboard_actions.key_up(
            key=arguments["key"],
            controller=keyboard_controller
        )
    elif name == "key_press":
        hold_ms = arguments.get("hold_ms")
        if hold_ms:
            # A tap can be shorter than the target's sampling period; holding
            # the key is the primitive that makes "press W to walk" work.
            from computer_mcp import execution as _execution
            from computer_mcp.core.utils import split_chord

            requested = max(0.0, float(hold_ms))
            held = min(requested, MAX_HOLD_MS)
            modifiers, base = split_chord(str(arguments["key"]))
            pressed = []
            release_failed = []
            try:
                for modifier in modifiers:
                    keyboard_actions.key_down(key=modifier, controller=keyboard_controller)
                    pressed.append(modifier)
                keyboard_actions.key_down(key=base, controller=keyboard_controller)
                pressed.append(base)
                # Cooperative: a stop or takeover interrupts the hold instead of
                # leaving the key down for its full duration.
                _execution.sleep(held / 1000.0)
            finally:
                for key in reversed(pressed):
                    try:
                        keyboard_actions.key_up(key=key, controller=keyboard_controller)
                    except Exception as exc:            # noqa: BLE001
                        release_failed.append({"key": key,
                                               "error": f"{type(exc).__name__}: {exc}"})
                        # One retry: a stuck modifier is worse than a slow call.
                        try:
                            keyboard_actions.key_up(key=key, controller=keyboard_controller)
                            release_failed.pop()
                        except Exception:               # noqa: BLE001
                            pass
            released = not release_failed
            result = dict(success=released, action="key_press",
                          key=str(arguments["key"]), held_ms=held,
                          requested_ms=requested, capped=held < requested,
                          chord=bool(modifiers), released=released,
                          release_failed=release_failed)
        else:
            result = keyboard_actions.key_press(
                key=arguments["key"],
                controller=keyboard_controller
            )
    
    # Screenshot actions
    elif name == "screenshot":
        from computer_mcp.core.screenshot import capture_screenshot as _capture

        raw_regions = arguments.get("regions")
        single = arguments.get("region")
        if single and not raw_regions:
            raw_regions = [single]
        crops = []
        if raw_regions:
            for item in raw_regions:
                if isinstance(item, dict):
                    region = dict(x=int(item.get("x", 0)), y=int(item.get("y", 0)),
                                  w=int(item.get("w", 0)), h=int(item.get("h", 0)))
                elif isinstance(item, (list, tuple)) and len(item) == 4:
                    region = dict(x=int(item[0]), y=int(item[1]), w=int(item[2]), h=int(item[3]))
                else:
                    crops.append({"error": "region must be {x,y,w,h} or [x,y,w,h]"})
                    continue
                shot = _capture(region=region)
                shot["region"] = region
                crops.append(shot)
        if crops:
            valid = [shot for shot in crops if "error" not in shot]
            screenshot_data = valid[0] if valid else {"error": "no region could be captured"}
            result = {"success": bool(valid), "action": "screenshot",
                      "frame_id": (valid[0].get("frame_id") if valid else None),
                      "regions": [
                {"index": index,
                 "region": shot.get("region"),
                 "frame_id": shot.get("frame_id"),
                 "width": shot.get("width"),
                 "height": shot.get("height"),
                 "source_rect": shot.get("source_rect"),
                 "image_size": shot.get("image_size"),
                 "error": shot.get("error")} for index, shot in enumerate(crops)]}
            if len(valid) > 1:
                # format_response turns these into extra ImageContent blocks.
                result["_images"] = valid
        else:
            screenshot_result = screenshot_actions.get_screenshot()
            if "error" not in screenshot_result:
                screenshot_data = screenshot_result
                result = {"success": True, "action": "screenshot",
                          "frame_id": screenshot_result.get("frame_id")}
            else:
                result = screenshot_result
    
    # Config actions
    elif name == "set_config":
        # Update state config first
        for key in ["observe_screen", "observe_mouse_position", "observe_mouse_button_states", 
                   "observe_keyboard_key_states", "observe_focused_app", "observe_accessibility_tree", 
                   "disallowed_hotkeys", "constrain_mouse_to_window", "observe_system_metrics"]:
            if key in arguments:
                computer_state.config[key] = arguments[key]
        result = {"success": True, "action": "set_config", "config": computer_state.config.copy()}
    
    # Window actions
    elif name == "list_windows":
        result = window_actions.list_windows()
    elif name == "focus_window":
        result = window_actions.focus_window(
            hwnd=int(arguments["hwnd"]),
            restore=bool(arguments.get("restore", True)),
        )
    elif name == "switch_to_window":
        result = window_actions.switch_to_window(
            hwnd=arguments.get("hwnd"),
            title=arguments.get("title")
        )
    elif name == "move_window":
        result = window_actions.move_window(
            hwnd=arguments["hwnd"],
            x=arguments["x"],
            y=arguments["y"],
            width=arguments.get("width"),
            height=arguments.get("height")
        )
    elif name == "resize_window":
        result = window_actions.resize_window(
            hwnd=arguments["hwnd"],
            width=arguments["width"],
            height=arguments["height"]
        )
    elif name == "minimize_window":
        result = window_actions.minimize_window(hwnd=arguments["hwnd"])
    elif name == "maximize_window":
        result = window_actions.maximize_window(hwnd=arguments["hwnd"])
    elif name == "restore_window":
        result = window_actions.restore_window(hwnd=arguments["hwnd"])
    elif name == "set_window_topmost":
        result = window_actions.set_window_topmost(
            hwnd=arguments["hwnd"],
            topmost=arguments.get("topmost", True)
        )
    elif name == "get_window_info":
        result = window_actions.get_window_info(hwnd=arguments["hwnd"])
    elif name == "close_window":
        result = window_actions.close_window(hwnd=arguments["hwnd"])
    elif name == "snap_window_left":
        result = window_actions.snap_window_left(hwnd=arguments["hwnd"])
    elif name == "snap_window_right":
        result = window_actions.snap_window_right(hwnd=arguments["hwnd"])
    elif name == "snap_window_top":
        result = window_actions.snap_window_top(hwnd=arguments["hwnd"])
    elif name == "snap_window_bottom":
        result = window_actions.snap_window_bottom(hwnd=arguments["hwnd"])
    elif name == "screenshot_window":
        screenshot_result = window_actions.screenshot_window(hwnd=arguments["hwnd"])
        if "error" not in screenshot_result:
            try:
                import base64 as _b64
                from computer_mcp import live_preview as _lp

                raw_b64 = screenshot_result.get("data")
                if raw_b64:
                    _lp.publish_frame(
                        _b64.b64decode(raw_b64),
                        mime="image/png",
                        backend="bg_window",
                        hwnd=int(arguments["hwnd"]),
                        width=int(screenshot_result.get("width") or 0),
                        height=int(screenshot_result.get("height") or 0),
                    )
            except Exception:
                pass
            screenshot_data = {
                "format": screenshot_result.get("format", "base64_png"),
                "data": screenshot_result.get("data"),
                "width": screenshot_result.get("width"),
                "height": screenshot_result.get("height"),
                "frame_id": screenshot_result.get("frame_id"),
            }
            result = {"success": screenshot_result.get("success"), "action": "screenshot_window",
                      "hwnd": arguments["hwnd"],
                      "frame_id": screenshot_result.get("frame_id"),
                      "bounds": screenshot_result.get("bounds"),
                      "clipped_by_screen": screenshot_result.get("clipped_by_screen"),
                      "visible_rect": screenshot_result.get("visible_rect"),
                      "offscreen_px": screenshot_result.get("offscreen_px")}
        else:
            result = screenshot_result
    
    # Virtual desktop actions
    elif name == "list_virtual_desktops":
        result = window_actions.list_virtual_desktops()
    elif name == "switch_virtual_desktop":
        result = window_actions.switch_virtual_desktop(
            desktop_id=arguments.get("desktop_id"),
            name=arguments.get("name")
        )
    elif name == "move_window_to_virtual_desktop":
        result = window_actions.move_window_to_virtual_desktop(
            hwnd=arguments["hwnd"],
            desktop_id=arguments["desktop_id"]
        )

    # ---- DSH patch: cheap screen awareness (never attaches a screenshot) ----
    elif name == "screen_state":
        region = None
        if all(k in arguments for k in ("x", "y", "w", "h")):
            region = {k: arguments[k] for k in ("x", "y", "w", "h")}
        result = capture_core.screen_state(region=region)
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "wait_for_change":
        result = capture_core.wait_for_change(
            timeout_ms=int(arguments.get("timeout_ms", 5000)),
            poll_ms=int(arguments.get("poll_ms", 120)),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "capture_config":
        updates = {k: arguments[k] for k in ("scale", "quality", "format", "diff_threshold", "mask_bottom")
                   if k in arguments}
        if updates:
            cfg = capture_core.set_capture_config(**updates)
            result = {"success": True, "action": "capture_config", "config": cfg, "updated": list(updates)}
        else:
            result = {"success": True, "action": "capture_config", "config": capture_core.get_capture_config()}
        result["backend"] = capture_core.backend()          # P1-6：报告实际截图后端
        screenshot_data = {"error": "intentionally skipped"}

    # ---- v0.4: live perception / closed loop ----
    elif name == "capture_daemon":
        from computer_mcp import live as _live
        result = _live.tool_capture(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "sense":
        from computer_mcp import live as _live
        result = _live.tool_sense(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "watch":
        from computer_mcp import live as _live
        result = _live.tool_watch(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "probe":
        from computer_mcp import live as _live
        result = _live.tool_probe(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "snapshot":
        from computer_mcp import live as _live
        result = _live.tool_snapshot(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "run_script":
        from computer_mcp import live as _live
        result = _live.tool_run_script(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "act_until":
        from computer_mcp import live as _live
        result = _live.tool_act_until(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "frame_mark":
        from computer_mcp import live as _live
        result = _live.tool_frame_mark(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "frame_diff":
        from computer_mcp import live as _live
        result = _live.tool_frame_diff(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "trace":
        from computer_mcp import live as _live
        result = _live.tool_trace(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "glyph":
        from computer_mcp import live as _live
        result = _live.tool_glyph(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "read_digits":
        from computer_mcp import live as _live
        result = _live.tool_read_digits(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "hud":
        from computer_mcp import live as _live
        result = _live.tool_hud(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "track":
        from computer_mcp import live as _live
        result = _live.tool_track(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "layout_mem":
        from computer_mcp import live as _live
        result = _live.tool_layout_mem(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "screen_layout":
        from computer_mcp import live as _live
        result = _live.tool_screen_layout(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "world_state":
        from computer_mcp import live as _live
        result = _live.tool_world_state(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "servo":
        from computer_mcp import live as _live
        result = _live.tool_servo(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "navigate":
        from computer_mcp import live as _live
        result = _live.tool_navigate(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "housekeeping":
        from computer_mcp import live as _live
        result = _live.tool_housekeeping(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "record":
        from computer_mcp import live as _live
        result = _live.tool_record(arguments or {})
        result.setdefault("success", result.get("ok") is True and not result.get("error"))
        screenshot_data = {"error": "intentionally skipped"}
    # ---- DSH patch v0.2: staged verification ----
    elif name == "verify_flow":
        from computer_mcp import verify_flow as _vf
        result = _vf.run(
            stages=arguments.get("stages") or [],
            stop_on_fail=bool(arguments.get("stop_on_fail", True)),
            report_path=arguments.get("report_path"),
        )
        result["success"] = bool(result.get("ok"))
        screenshot_data = {"error": "intentionally skipped"}
    # ---- DSH patch: vision state (template self-learning / baseline diff / stable sampling) ----
    elif name == "capture_template":
        from computer_mcp import vision_state as _vs
        result = _vs.capture_template(
            name=str(arguments["name"]),
            region={k: arguments[k] for k in ("x", "y", "w", "h")},
            hwnd=arguments.get("hwnd"),
            overwrite=bool(arguments.get("overwrite", True)),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "match_template":
        from computer_mcp import vision_state as _vs
        reg = {k: arguments[k] for k in ("x", "y", "w", "h")} if all(
            k in arguments for k in ("x", "y", "w", "h")) else None
        result = _vs.match_template(
            name=str(arguments["name"]), region=reg, hwnd=arguments.get("hwnd"),
            confidence=float(arguments.get("confidence", 0.8)),
            previous=arguments.get("previous"),
            radius=int(arguments.get("radius", 160)),
            search_region=arguments.get("search_region"),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "wait_template":
        from computer_mcp import vision_state as _vs
        result = _vs.wait_template(
            name=str(arguments["name"]),
            timeout_ms=int(arguments.get("timeout_ms", 5000)),
            poll_ms=int(arguments.get("poll_ms", 120)),
            appear=bool(arguments.get("appear", True)),
            confidence=float(arguments.get("confidence", 0.8)),
            hwnd=arguments.get("hwnd"),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "click_template":
        from computer_mcp import vision_state as _vs
        keys = ("x", "y", "w", "h")
        present = [key for key in keys if key in arguments]
        if present and len(present) != len(keys):
            from computer_mcp.core.argument_error import ArgumentError
            raise ArgumentError('Template region requires all of x/y/w/h or none',
                                code='invalid_argument')
        result = _vs.click_template(
            name=str(arguments["name"]), mouse=mouse_controller,
            button=str(arguments.get("button", "left")),
            confidence=float(arguments.get("confidence", 0.8)),
            region={k: arguments[k] for k in ("x", "y", "w", "h")}
            if all(k in arguments for k in ("x", "y", "w", "h")) else None,
            hwnd=arguments.get("hwnd"),
            settle_ms=int(arguments.get("settle_ms", 150)),
            offset=arguments.get("offset"),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "set_baseline":
        from computer_mcp import vision_state as _vs
        result = _vs.set_baseline(
            name=str(arguments["name"]),
            region={k: arguments[k] for k in ("x", "y", "w", "h")},
            hwnd=arguments.get("hwnd"),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "diff_baseline":
        from computer_mcp import vision_state as _vs
        reg = {k: arguments[k] for k in ("x", "y", "w", "h")} if all(
            k in arguments for k in ("x", "y", "w", "h")) else None
        result = _vs.diff_baseline(
            name=str(arguments["name"]), region=reg, hwnd=arguments.get("hwnd"),
            threshold=float(arguments.get("threshold", 8.0)),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "wait_baseline_change":
        from computer_mcp import vision_state as _vs
        result = _vs.wait_baseline_change(
            name=str(arguments["name"]),
            threshold=float(arguments.get("threshold", 8.0)),
            timeout_ms=int(arguments.get("timeout_ms", 5000)),
            poll_ms=int(arguments.get("poll_ms", 120)),
            hwnd=arguments.get("hwnd"),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "sample_stable":
        from computer_mcp import vision_state as _vs
        reg = {k: arguments[k] for k in ("x", "y", "w", "h")} if all(
            k in arguments for k in ("x", "y", "w", "h")) else None
        result = _vs.sample_stable(
            region=reg, hwnd=arguments.get("hwnd"),
            times=int(arguments.get("times", 2)), gap_ms=int(arguments.get("gap_ms", 200)),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "hover_probe":
        from computer_mcp import vision_state as _vs
        away = None
        if "away_x" in arguments and "away_y" in arguments:
            away = (int(arguments["away_x"]), int(arguments["away_y"]))
        result = _vs.hover_probe(
            x=int(arguments["x"]), y=int(arguments["y"]),
            region={k: arguments[k] for k in ("rx", "ry", "rw", "rh")},
            hwnd=arguments.get("hwnd"),
            dwell_ms=int(arguments.get("dwell_ms", 400)),
            threshold=float(arguments.get("threshold", 3.0)),
            away=away, mouse=mouse_controller,
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "vision_list":
        from computer_mcp import vision_state as _vs
        out = _vs.list_templates()
        if arguments.get("delete"):
            out["deleted"] = _vs.delete_template(str(arguments["delete"]))
        out["stats"] = _vs.stats(reset=bool(arguments.get("reset_stats", False)))
        result = out
        screenshot_data = {"error": "intentionally skipped"}

    # ---- DSH patch: batch gestures + UI Automation (no screenshots attached) ----
    elif name == "batch":
        result = ui_ext.run_batch(
            steps=arguments.get("steps") or [],
            mouse=mouse_controller,
            keyboard=keyboard_controller,
            stop_on_error=bool(arguments.get("stop_on_error", True)),
            default_sleep_ms=int(arguments.get("default_sleep_ms", 120)),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "ui_tree":
        result = ui_ext.ui_tree(
            hwnd=arguments.get("hwnd"),
            depth=int(arguments.get("depth", 3)),
            max_nodes=int(arguments.get("max_nodes", 60)),
            only_named=bool(arguments.get("only_named", True)),
            with_ids=bool(arguments.get("with_ids", True)),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "ui_find":
        result = ui_ext.ui_find(
            name=str(arguments["name"]),
            hwnd=arguments.get("hwnd"),
            depth=int(arguments.get("depth", 8)),
            max_nodes=int(arguments.get("max_nodes", 400)),
            exact=bool(arguments.get("exact", False)),
            index=int(arguments.get("index", 0)),
            control_type=arguments.get("control_type"),
            automation_id=arguments.get("automation_id"),
            enabled=arguments.get("enabled"),
            max_hits=int(arguments.get("max_hits", 10)),
        )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "ui_click":
        from computer_mcp import backends as _backends
        _bg_handled = None
        if (
            _backends.transparent_background_active()
            and arguments.get("hwnd")
            and arguments.get("name")
            and not arguments.get("ref")
            and str(arguments.get("button", "left")).strip().lower() == "left"
        ):
            from computer_mcp.backends import bg_window as _bgw
            _try = _bgw.execute_action(
                action="invoke",
                hwnd=int(arguments["hwnd"]),
                name=str(arguments["name"]),
                exact=bool(arguments.get("exact", False)),
                index=int(arguments.get("index", 0)),
                intent=f"transparent ui_click({arguments['name']})",
            )
            if _try.get("ok"):
                _try["transparent_background"] = True
                _bg_handled = _try
        if _bg_handled is not None:
            result = _bg_handled
        else:
            result = ui_ext.ui_click(
                ref=arguments.get('ref'),
                name=str(arguments.get("name", "")),
                element_id=arguments.get("element_id"),
                hwnd=arguments.get("hwnd"),
                exact=bool(arguments.get("exact", False)),
                index=int(arguments.get("index", 0)),
                button=str(arguments.get("button", "left")),
                mouse=mouse_controller,
                settle_ms=int(arguments.get("settle_ms", 250)),
            )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "ui_invoke":
        from computer_mcp import backends as _backends
        if _backends.transparent_background_active() and arguments.get("hwnd"):
            from computer_mcp.backends import bg_window as _bgw
            result = _bgw.execute_action(
                action="invoke",
                hwnd=int(arguments["hwnd"]),
                name=str(arguments["name"]),
                exact=bool(arguments.get("exact", False)),
                index=int(arguments.get("index", 0)),
                intent=f"transparent ui_invoke({arguments['name']})",
            )
            result["transparent_background"] = True
        else:
            result = ui_ext.ui_invoke(
                name=str(arguments["name"]),
                hwnd=arguments.get("hwnd"),
                exact=bool(arguments.get("exact", False)),
                index=int(arguments.get("index", 0)),
            )
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "ui_set_text":
        from computer_mcp import backends as _backends
        if _backends.transparent_background_active() and arguments.get("hwnd"):
            from computer_mcp.backends import bg_window as _bgw
            result = _bgw.execute_action(
                action="set_value",
                hwnd=int(arguments["hwnd"]),
                name=str(arguments["name"]),
                text=str(arguments["text"]),
                exact=bool(arguments.get("exact", False)),
                index=int(arguments.get("index", 0)),
                intent=f"transparent ui_set_text({arguments['name']})",
            )
            result["transparent_background"] = True
        else:
            result = ui_ext.ui_set_text(
                name=str(arguments["name"]),
                text=str(arguments["text"]),
                hwnd=arguments.get("hwnd"),
                exact=bool(arguments.get("exact", False)),
                index=int(arguments.get("index", 0)),
            )
        screenshot_data = {"error": "intentionally skipped"}

    # ---- DSH patch: named macros ----
    elif name == "macro_list":
        result = macro_ext.macro_list()
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "macro_save":
        result = macro_ext.macro_save(spec=arguments.get("spec") or {})
        screenshot_data = {"error": "intentionally skipped"}
    elif name == "macro_run":
        result = macro_ext.run_macro(
            name=str(arguments["name"]),
            params=arguments.get("params") or {},
            mouse=mouse_controller,
            keyboard=keyboard_controller,
            dry_run=bool(arguments.get("dry_run", False)),
            default_gap_ms=int(arguments.get("default_gap_ms", 140)),
        )
        screenshot_data = {"error": "intentionally skipped"}

    # ---- DSH patch: 记忆库 ----
    elif name == "anchor_mem":
        act = str(arguments.get("action", "list"))
        app_id = str(arguments.get("app", ""))
        key_id = str(arguments.get("key", ""))
        if act == "list":
            result = anchor_mem.list_all()
        elif act == "stats":
            result = anchor_mem.stats(app_id or None)
        elif act == "forget":
            result = anchor_mem.forget(app_id, key_id or None)
        elif act == "verify":
            hwnd_arg = arguments.get("hwnd") or 0
            result = anchor_mem.verify(app_id, key_id, hwnd_arg)
        elif act == "learn":
            result = anchor_mem.learn(app_id, key_id,
                                      int(arguments.get("hwnd") or 0),
                                      int(arguments.get("x") or 0),
                                      int(arguments.get("y") or 0),
                                      note=str(arguments.get("note", "")))
        else:
            result = {"error": f"unknown action {act!r}"}
        screenshot_data = {"error": "intentionally skipped"}

    # ---- DSH patch: OCR ----
    elif name in ("ocr_read", "find_text", "click_text"):
        region = None
        if all(k in arguments for k in ("x", "y", "w", "h")):
            region = {k: arguments[k] for k in ("x", "y", "w", "h")}
        if name == "ocr_read":
            regions = arguments.get("regions")
            if regions:
                blocks = []
                for item in regions:
                    if isinstance(item, dict):
                        box = dict(x=int(item.get("x", 0)), y=int(item.get("y", 0)),
                                   w=int(item.get("w", 0)), h=int(item.get("h", 0)))
                    elif isinstance(item, (list, tuple)) and len(item) == 4:
                        box = dict(x=int(item[0]), y=int(item[1]), w=int(item[2]), h=int(item[3]))
                    else:
                        blocks.append({"region": None, "error": "region must be {x,y,w,h} or [x,y,w,h]"})
                        continue
                    try:
                        block = ocr_ext.ocr_read(region=box,
                                                 max_lines=int(arguments.get("max_lines", 80)),
                                                 hwnd=arguments.get("hwnd"))
                    except Exception as exc:            # noqa: BLE001
                        block = {"error": f"{type(exc).__name__}: {exc}"}
                    blocks.append({"region": box,
                                   "lines": block.get("lines") or [],
                                   "error": block.get("error")})
                result = {"success": all(not block.get("error") for block in blocks),
                          "regions": blocks, "count": len(blocks)}
            else:
                result = ocr_ext.ocr_read(region=region,
                                          max_lines=int(arguments.get("max_lines", 80)),
                                          hwnd=arguments.get("hwnd"))
        elif name == "find_text":
            result = ocr_ext.find_text(
                query=str(arguments["query"]),
                region=region,
                min_ratio=float(arguments.get("min_ratio", 0.72)),
                min_lcs_share=float(arguments.get("min_lcs_share", 0.6)),
                max_lines=int(arguments.get("max_lines", 120)),
                hwnd=arguments.get("hwnd"),
            )
        else:
            partial = [k for k in ("x", "y", "w", "h") if k in arguments]
            if partial and len(partial) < 4:
                from computer_mcp.core.argument_error import ArgumentError
                raise ArgumentError(
                    f"region needs all of x/y/w/h (got {', '.join(partial)})",
                    code="invalid_argument",
                    hint="区域要么四个都给，要么都不给；缺参数会静默扩大搜索范围")
            result = ocr_ext.click_text(
                    query=str(arguments["query"]),
                    region=region,
                    # None means "pick the best one"; passing 0 would force the first
                    # match and make the ambiguity refusal unreachable from the tool.
                    index=arguments.get("index"),
                    mouse=mouse_controller,
                    settle_ms=int(arguments.get("settle_ms", 250)),
                    hwnd=arguments.get("hwnd"),
                )
        screenshot_data = {"error": "intentionally skipped"}

    else:
        result = {"error": f"Unknown tool: {name}"}
    

    if name == "dataset_explore":
        from computer_mcp.dataset import explore as _de
        result = _de.run(int(arguments.get("steps", 12)),
                         int(arguments.get("interval_ms", 400)),
                         arguments.get("seed"))

    if name == "find_element":
        from computer_mcp.zones import sense_fallback as _sf
        srcs = arguments.get("sources") or ("uia", "ocr", "template")
        result = _sf.find_element(str(arguments.get("query", "")),
                                  hwnd=arguments.get("hwnd"),
                                  limit=int(arguments.get("limit", 5)),
                                  sources=tuple(srcs))

    if name == "find_elements_ranked":
        from computer_mcp import element_ops as _eo
        from computer_mcp.zones import sense_fallback as _sf
        srcs = arguments.get("sources") or ("uia", "ocr", "template")
        payload = _sf.find_element(str(arguments.get("query", "")),
                                   hwnd=arguments.get("hwnd"),
                                   limit=int(arguments.get("limit", 5)),
                                   sources=tuple(srcs),
                                   min_confidence=float(arguments.get("min_confidence", 0.0)))
        if arguments.get("include_state") and payload.get("ok"):
            target_hwnd = payload.get("hwnd") or arguments.get("hwnd")
            for candidate in payload.get("candidates", []):
                if not candidate.get("path") or not target_hwnd:
                    continue
                try:
                    candidate["state"] = _eo.read_state(int(target_hwnd), candidate["path"])
                except Exception as exc:                # noqa: BLE001
                    candidate["state_error"] = f"{type(exc).__name__}: {exc}"
        result = payload

    if name in ("element_state", "element_action"):
        from computer_mcp import element_ops as _eo

        target, hwnd, failure = _resolve_element(arguments)
        path = target.get("path")
        if failure is not None:
            result = failure
        elif not path or not hwnd:
            result = dict(ok=False, code="no_path",
                          error="该元素没有可复用的 UIA 路径（OCR/模板命中），请用坐标操作")
        elif name == "element_state":
            try:
                state = _eo.read_state(int(hwnd), str(path))
                result = dict(ok=True, hwnd=int(hwnd), path=path,
                              state=_trim_state(state, bool(arguments.get("full"))))
            except Exception as exc:                    # noqa: BLE001
                result = dict(ok=False, hwnd=int(hwnd), path=path,
                              error=f"{type(exc).__name__}: {exc}")
        else:
            action = str(arguments.get("action", "auto"))
            try:
                before = _eo.read_state(int(hwnd), str(path))
            except Exception:                           # noqa: BLE001
                before = {}
            try:
                outcome = _eo.perform(int(hwnd), str(path), action,
                                      arguments.get("value"), mouse_controller)
            except Exception as exc:                    # noqa: BLE001
                outcome = dict(ok=False, error=f"{type(exc).__name__}: {exc}")
            outcome.update(hwnd=int(hwnd), path=path, action_requested=action,
                           before=_trim_state(before, False) if before else {})
            if outcome.get("ok") and arguments.get("verify", True):
                import time as _time

                def judge(after_state):
                    if action == "set_value" or outcome.get("action") == "set_value":
                        expected = arguments.get("value")
                        if after_state.get("value") is None or expected is None:
                            return "executed_unverified"
                        return ("verified_success" if str(after_state["value"]) == str(expected)
                                else "no_effect")
                    if "toggle" in (action, outcome.get("action")):
                        if before.get("toggle") is None or after_state.get("toggle") is None:
                            return "executed_unverified"
                        return ("verified_success"
                                if before["toggle"] != after_state["toggle"] else "no_effect")
                    if "select" in (action, outcome.get("action")):
                        if after_state.get("selected") is None:
                            return "executed_unverified"
                        return "verified_success" if after_state["selected"] else "no_effect"
                    return "executed_unverified"

                after = {}
                verdict = "no_effect"
                for _ in range(8):
                    try:
                        after = _eo.read_state(int(hwnd), str(path))
                    except Exception:                   # noqa: BLE001
                        after = {}
                    verdict = judge(after)
                    if verdict != "no_effect":
                        break
                    _time.sleep(0.15)
                outcome["after"] = _trim_state(after, False)
                outcome["verification"] = verdict
            result = outcome

    if name == "type_verified":
        import time as _time
        from computer_mcp import backends as _backends
        from computer_mcp import element_ops as _eo

        text = str(arguments.get("text", ""))
        _bg_typed = None
        if (
            _backends.transparent_background_active()
            and arguments.get("hwnd")
            and not arguments.get("ref")
        ):
            from computer_mcp.backends import bg_window as _bgw
            _try = _bgw.execute_action(
                action="type",
                hwnd=int(arguments["hwnd"]),
                name=arguments.get("name"),
                text=text,
                replace=bool(arguments.get("clear_first", False)),
                exact=bool(arguments.get("exact", False)),
                intent="transparent type_verified",
            )
            if _try.get("ok"):
                if arguments.get("submit"):
                    _bgw.execute_action(action="key_press", hwnd=int(arguments["hwnd"]), key="enter", intent="transparent submit")
                    _try["submitted"] = True
                _try.setdefault("verification", "verified_success" if _try.get("verified") else "executed_unverified")
                _try["transparent_background"] = True
                _try["action_executed"] = True
                _bg_typed = _try

        wants_target = bool(arguments.get("ref") or arguments.get("name"))
        if _bg_typed is not None:
            result = _bg_typed
        else:
            target, hwnd, failure = _resolve_element(arguments)
            path = target.get("path")
            if failure is not None:
                # A named target that cannot be resolved must not receive keystrokes.
                result = dict(failure, action_executed=False)
            elif wants_target and (not path or not hwnd):
                result = dict(ok=False, code="no_target", action_executed=False,
                              error="指定了目标但没有定位到可输入的控件；未发送任何按键")
            else:
                focus_failure = _ensure_focus(hwnd, path, mouse_controller) if (path and hwnd) else None
                if focus_failure is not None:
                    result = focus_failure
                else:
                    before_value = None
                    if path and hwnd:
                        try:
                            before_value = _eo.read_state(int(hwnd), str(path)).get("value")
                        except Exception:                   # noqa: BLE001
                            before_value = None
                    if arguments.get("clear_first"):
                        # Replace, don't append: select everything and delete it
                        # *before* typing, otherwise the field receives two inputs.
                        keyboard_actions.key_down("ctrl", controller=keyboard_controller)
                        keyboard_actions.key_press("a", controller=keyboard_controller)
                        keyboard_actions.key_up("ctrl", controller=keyboard_controller)
                        keyboard_actions.key_press("delete", controller=keyboard_controller)
                    typed = keyboard_actions.type_text(text=text, controller=keyboard_controller)
                    after = None
                    if path and hwnd:
                        for _ in range(3):
                            _time.sleep(0.12)
                            try:
                                after = _eo.read_state(int(hwnd), str(path))
                            except Exception:               # noqa: BLE001
                                after = None
                            if after and after.get("value") is not None:
                                break
                    value = None if after is None else after.get("value")
                    if value is None:
                        verdict, reason = "executed_unverified", "no_readable_target"
                    else:
                        expected = text.rstrip("\n")
                        got = str(value)
                        before_text = "" if before_value is None else str(before_value)
                        grew = len(got) - len(before_text)
                        if before_value is not None and got == before_text:
                            verdict, reason = "no_effect", "no_change"
                        elif got == expected or got.endswith(expected):
                            verdict, reason = "verified_success", ""
                        elif expected and expected in got and grew >= len(expected):
                            # Typed into the middle of an existing document, or the
                            # same text twice: the field still grew by that much.
                            verdict, reason = "verified_success", "inserted"
                        else:
                            verdict, reason = "no_effect", "value_mismatch"
                    result = dict(ok=True, action="type_verified", text=text, typed=typed,
                                  action_executed=True,
                                  value=(value if not isinstance(value, str)
                                         or len(value) <= VALUE_PREVIEW
                                         else value[:VALUE_PREVIEW] + "…"),
                                  value_length=(len(value) if isinstance(value, str) else None),
                                  value_before=(before_value if not isinstance(before_value, str)
                                                or len(before_value) <= VALUE_PREVIEW
                                                else before_value[:VALUE_PREVIEW] + "…"),
                                  verification=verdict, reason=reason,
                                  hwnd=int(hwnd) if hwnd else None, path=path)
                    if arguments.get("submit") and result.get("verification") == "verified_success":
                        keyboard_actions.key_press("enter", controller=keyboard_controller)
                        result["submitted"] = True

    if name == "execute_verified":
        import time as _time
        from computer_mcp import element_ops as _eo
        from computer_mcp import snapshots as _snap
        from computer_mcp import ui_ext as _ui
        from computer_mcp.zones import wait_for as _wf

        started = _time.perf_counter()
        action = str(arguments.get("action", "click"))
        value = arguments.get("value")
        timeout_ms = int(arguments.get("timeout_ms", 3000))
        settle = max(0.0, int(arguments.get("settle_ms", 120)) / 1000.0)
        expectation = arguments.get("expect") or {}
        kind = str(expectation.get("kind") or "")
        wants_target = bool(arguments.get("ref") or arguments.get("query"))

        def lookup_present() -> bool | None:
            """True/False only from a complete scan; None when nothing is proven."""
            name = arguments.get("query")
            if not name:
                return None
            try:
                found = _ui.ui_find(name=str(name), hwnd=hwnd, index=0,
                                    max_nodes=int(arguments.get("scan_max_nodes", 400)))
            except Exception:                           # noqa: BLE001
                return None
            return _presence_from_scan(found)

        target, hwnd, failure = _resolve_element(arguments, key="query")
        path = target.get("path")
        # "Is this gone?" is answerable even when the reference died: skip the
        # action and check the window instead of returning early.
        # Nothing to act on (stale reference, or a name lookup that found nothing):
        # an absence check can still answer the question without clicking.
        observe_only = (kind == "absent" and
                        ((failure is not None and failure.get("code") == "stale_element")
                         or (failure is None and not path)))
        if observe_only:
            failure = None
            target = {}
            path = None
            hwnd = arguments.get("hwnd")
        if failure is not None:
            result = dict(failure, ok=False, status="target_changed", action_executed=False,
                          elapsed_ms=round((_time.perf_counter() - started) * 1000, 1))
        elif wants_target and not path and not observe_only:
            result = dict(ok=False, status="target_changed", action_executed=False,
                          error="指定了目标但没有解析到可执行控件；未执行任何动作",
                          elapsed_ms=round((_time.perf_counter() - started) * 1000, 1))
        elif not path and action == "type" and not observe_only:
            result = dict(ok=False, error="type 需要明确的目标控件", action_executed=False,
                          elapsed_ms=round((_time.perf_counter() - started) * 1000, 1))
        else:
            before = {}
            if path and hwnd:
                try:
                    before = _eo.read_state(int(hwnd), str(path))
                except Exception:                       # noqa: BLE001
                    before = {}
            if observe_only:
                outcome = dict(ok=True, action="observe", method="none",
                               note="reference was stale; verified absence only")
            elif action == "type":
                focus_failure = _ensure_focus(hwnd, path, mouse_controller)
                if focus_failure is not None:
                    outcome = focus_failure
                else:
                    keyboard_actions.type_text(text=str(value or ""),
                                               controller=keyboard_controller)
                    outcome = dict(ok=True, action="type", method="keyboard")
            elif path and hwnd:
                try:
                    outcome = _eo.perform(int(hwnd), str(path), action, value, mouse_controller)
                except Exception as exc:                # noqa: BLE001
                    outcome = dict(ok=False, error=f"{type(exc).__name__}: {exc}")
            else:
                outcome = dict(ok=False, error="没有可复用的 UIA 路径，请改用 click/type 按坐标操作")
            _time.sleep(settle)
            observed = None
            met = False
            if kind and outcome.get("ok"):
                deadline = _time.perf_counter() + max(0.1, timeout_ms / 1000.0)
                while True:
                    text = expectation.get("text")
                    if kind in ("value", "contains") and path and hwnd:
                        try:
                            observed = _eo.read_state(int(hwnd), str(path)).get("value")
                        except Exception:               # noqa: BLE001
                            observed = None
                        if kind == "value":
                            met = observed is not None and str(observed) == str(text)
                        else:
                            met = observed is not None and str(text) in str(observed)
                    elif kind == "text":
                        probe = _wf.probe(dict(kind="text", query=text))
                        met = bool(probe.get("ok"))
                        observed = probe.get("detail")
                    elif kind == "absent":
                        ref = arguments.get("ref")
                        present = lookup_present()
                        if ref:
                            try:
                                _snap.resolve(str(ref), hwnd)
                                met = False
                                observed = "still present"
                            except _snap.StaleReference:
                                if present is None:
                                    met = None
                                    observed = "reference expired; absence unproven"
                                elif present:
                                    met = False
                                    observed = "still present (reference stale)"
                                else:
                                    met = True
                                    observed = "element gone (re-checked)"
                            except Exception:           # noqa: BLE001
                                met = None
                                observed = "cannot verify"
                        elif arguments.get("query"):
                            if present is None:
                                met = None
                                observed = "lookup failed; absence unproven"
                            else:
                                met = not present
                                observed = "element gone" if met else "still present"
                        else:
                            met = None
                            observed = "no reference supplied"
                    else:
                        met = False
                    if met or met is None or _time.perf_counter() >= deadline:
                        break
                    _time.sleep(0.15)
            if not kind:
                status = "executed_unverified" if outcome.get("ok") else "no_effect"
            elif met is None:
                status = "executed_unverified"
            elif met and observe_only:
                # The observation is right, but nothing was clicked.
                status = "verified_absent"
            elif met:
                status = "verified_success"
            else:
                status = "target_changed" if not path else "no_effect"
            result = dict(ok=bool(outcome.get("ok")), status=status, action=action,
                          action_executed=bool(outcome.get("ok")) and not observe_only,
                          observation_only=observe_only,
                          executed=outcome, observed=observed,
                          before=_trim_state(before, False) if before else {},
                          elapsed_ms=round((_time.perf_counter() - started) * 1000, 1),
                          next_recommended_action=(
                              None if status in ("verified_success", "verified_absent") else
                              "re-observe the window and confirm the state before retrying"))
            if not outcome.get("ok"):
                result["error"] = outcome.get("error")
                if outcome.get("code"):
                    result["code"] = outcome["code"]

    if name == "scroll_into_view":
        import time as _time
        import win32gui
        from computer_mcp import element_ops as _eo
        from computer_mcp import ui_ext as _ui
        query = str(arguments.get("query", "")).casefold()
        hwnd = arguments.get("hwnd") or win32gui.GetForegroundWindow()
        max_scrolls = max(1, int(arguments.get("max_scrolls", 10)))
        step = int(arguments.get("step", 3)) or 3
        settle = max(0.0, int(arguments.get("settle_ms", 120)) / 1000.0)
        left, top, right, bottom = win32gui.GetWindowRect(int(hwnd))
        center = ((left + right) // 2, (top + bottom) // 2)
        attempts = []
        wheel_scrolls = 0
        uia_scrolls = 0
        found = None
        for attempt in range(max_scrolls + 1):
            tree = _ui.ui_tree(hwnd=int(hwnd), depth=8, max_nodes=800, only_named=True)
            hits = [node for node in (tree.get("nodes") or [])
                    if query and query in str(node.get("name", "")).casefold()]
            visible = None
            for node in hits:
                inside = (node["x"] >= left and node["y"] >= top
                          and node["x"] + node["w"] <= right
                          and node["y"] + node["h"] <= bottom)
                if inside:
                    visible = node
                    break
            attempts.append(dict(attempt=attempt, matches=len(hits), visible=bool(visible)))
            if visible:
                found = visible
                break
            pattern_scrolled = False
            if hits:
                # The control exists but is outside the viewport: ask it to
                # scroll itself first (ScrollItem), then verify on the next pass.
                try:
                    pattern_scrolled = bool(_eo.perform(
                        int(hwnd), str(hits[0].get("path")), "scroll_into_view").get("ok"))
                except Exception:                       # noqa: BLE001
                    pattern_scrolled = False
                if pattern_scrolled:
                    uia_scrolls += 1
                    _time.sleep(settle)                 # let the layout settle
            if attempt < max_scrolls and not pattern_scrolled and mouse_controller is not None:
                try:
                    mouse_controller.position = center
                    mouse_controller.scroll(0, -step)
                    wheel_scrolls += 1
                except Exception:                       # noqa: BLE001
                    pass
                _time.sleep(settle)
        result = dict(ok=bool(found), found=bool(found), query=arguments.get("query"),
                      hwnd=int(hwnd), scrolls=wheel_scrolls,
                      wheel_scrolls=wheel_scrolls, uia_scrolls=uia_scrolls,
                      attempts=attempts,
                      bounds=({k: found[k] for k in ("x", "y", "w", "h")} if found else None),
                      path=(found or {}).get("path"),
                      note=("" if found else
                            "目标在 max_scrolls 次滚动内没有出现；它可能在另一个列表、需要先展开，或者根本不存在"))

    if name == "wait_for":
        from computer_mcp.zones import wait_for as _wf
        result = _wf.run(kind=str(arguments.get("kind", "change")),
                         query=arguments.get("query"),
                         element_id=arguments.get("element_id"),
                         timeout_ms=int(arguments.get("timeout_ms", 5000)),
                         interval_ms=int(arguments.get("interval_ms", 150)),
                         any=arguments.get("any"))

    if name == "control_status":
        from computer_mcp import control as _ctl
        result = _ctl.status(include_focus=True)
        from computer_mcp.runtime_contract import describe
        result['runtime_contract'] = describe()
        # v1.4.0: report which execution policy is in force and what it thinks
        # the runtime state is (ready / user_takeover / stopped / error), so a
        # caller no longer has to interpret "granted / lease / scope".
        from computer_mcp import policy as _policy
        result['policy'] = dict(mode=_policy.mode(), runtime=_policy.runtime_state())
        from computer_mcp import backends as _backends
        result['backend'] = dict(configured=_backends.configured_backend())
        if _policy.is_local():
            # Headless has no consent service; querying it only produces a
            # misleading "caller_granted: false" next to an executable tool.
            result["authorization_diagnostic"] = dict(
                agent_session=_policy.agent_session.current(),
                caller_granted=result['policy']['runtime'] == 'ready',
                source='local-policy')
        else:
            from computer_mcp.permission import caller_diagnostic
            result["authorization_diagnostic"] = caller_diagnostic(
                arguments.get("requested_scopes"), arguments.get("hwnd"))

    elif name == "control_claim":
        from computer_mcp import control as _ctl
        act = str(arguments.get("action", "claim"))
        result = (_ctl.release(str(arguments.get("reason", "agent release")))
                  if act == "release"
                  else _ctl.claim(str(arguments.get("reason", "agent"))))

    if name == "dataset_status":
        from computer_mcp import dataset as _ds
        result = _ds.status()
    if name == "dataset_query":
        from computer_mcp.dataset import query as _dq
        kw = {"tool": arguments.get("tool"), "zone": arguments.get("zone"),
              "verdict": arguments.get("verdict"), "days": arguments.get("days"),
              "limit": arguments.get("limit", 20)}
        rows = _dq.search(**kw)
        payload = {"success": True, "count": len(rows), "items": rows}
        if arguments.get("group_by"):
            payload["grouped"] = _dq.group_by(arguments["group_by"], arguments.get("days"))
        result = payload

    elif name == "dataset_promote":
        from computer_mcp.dataset import promote as _dp
        result = _dp.promote(arguments.get("episode_id", ""), arguments.get("note", ""))

    elif name == "dataset_export":
        from computer_mcp.dataset import export as _de
        result = {"success": True, **_de.export(arguments.get("days", 7), arguments.get("tag"))}
    elif name == "dataset_triage":
        from computer_mcp.dataset import triage as _dt
        result = _dt.run(arguments.get("days", 1), arguments.get("min_count", 3),
                         bool(arguments.get("dry_run", False)))

    # ---- v1.5.0: background-first execution & isolated seat proxy ----
    if name == "bg_status":
        from computer_mcp import backends as _backends
        result = {"ok": True, "success": True, **_backends.capabilities_matrix()}
        screenshot_data = {"error": "intentionally skipped"}

    elif name == "bg_preview":
        from computer_mcp import live_preview as _lp
        act = str(arguments.get("action", "status")).strip().lower()
        if act == "start":
            result = _lp.start()
        elif act == "stop":
            result = _lp.stop()
        elif act == "pause":
            result = _lp.pause(str(arguments.get("reason", "Paused via MCP")))
        elif act == "resume":
            result = _lp.resume()
        else:
            result = _lp.status()
        screenshot_data = {"error": "intentionally skipped"}

    elif name == "bg_look":
        from computer_mcp.backends import bg_window as _bgw
        looked = _bgw.look_window(
            hwnd=int(arguments["hwnd"]),
            mode=str(arguments.get("mode", "auto")),
            max_nodes=int(arguments.get("max_nodes", 60)),
            include_image=bool(arguments.get("include_image", False)),
        )
        if looked.get("ok") and looked.get("image_base64"):
            b64 = looked.pop("image_base64")
            mime = looked.pop("mime_type", "image/jpeg")
            screenshot_data = {
                "data": b64,
                "mime_type": mime,
                "format": looked.get("format", "jpeg"),
                "width": (looked.get("image_size") or {}).get("w"),
                "height": (looked.get("image_size") or {}).get("h"),
            }
        else:
            screenshot_data = {"error": "intentionally skipped"}
        result = looked

    elif name == "bg_capture":
        from computer_mcp.backends import bg_window as _bgw
        include_img = bool(arguments.get("include_image", True))
        shot = _bgw.capture_window_offscreen(
            hwnd=int(arguments["hwnd"]),
            scale=float(arguments.get("scale", 0.75)),
            fmt=str(arguments.get("format", "jpeg")),
            quality=int(arguments.get("quality", 80)),
            include_image=include_img,
            publish_preview=True,
        )
        if shot.get("ok") and include_img and shot.get("image_base64"):
            b64 = shot.pop("image_base64")
            mime = shot.pop("mime_type", "image/jpeg")
            screenshot_data = {
                "data": b64,
                "mime_type": mime,
                "format": shot.get("format", "jpeg"),
                "width": (shot.get("image_size") or {}).get("w"),
                "height": (shot.get("image_size") or {}).get("h"),
            }
        else:
            screenshot_data = {"error": "intentionally skipped"}
        result = shot

    elif name == "bg_act":
        from computer_mcp.backends import bg_window as _bgw
        result = _bgw.execute_action(
            action=str(arguments["action"]),
            hwnd=arguments.get("hwnd"),
            x=arguments.get("x"),
            y=arguments.get("y"),
            frame_id=arguments.get("frame_id"),
            mark_id=arguments.get("mark_id"),
            visual_query=arguments.get("visual_query"),
            grounder_provider=arguments.get("grounder_provider"),
            name=arguments.get("name"),
            text=arguments.get("text"),
            key=arguments.get("key"),
            dy=int(arguments.get("dy", 0)),
            dx=int(arguments.get("dx", 0)),
            replace=bool(arguments.get("replace", False)),
            exact=bool(arguments.get("exact", False)),
            index=int(arguments.get("index", 0)),
            command=arguments.get("command"),
            cwd=arguments.get("cwd"),
            minimized=bool(arguments.get("minimized", True)),
            office_app=str(arguments.get("office_app", "excel")),
            sheet=arguments.get("sheet"),
            cell_range=str(arguments.get("cell_range", "A1:J20")),
            values=arguments.get("values"),
            paragraph_index=arguments.get("paragraph_index"),
            file_path=arguments.get("file_path"),
            save=bool(arguments.get("save", False)),
            intent=str(arguments.get("intent", "")),
            capture_after=bool(arguments.get("capture_after", False)),
            verify_change=bool(arguments.get("verify_change", False)),
        )
        screenshot_data = {"error": "intentionally skipped"}

    elif name == "seat_call":
        from computer_mcp.backends import remote_seat as _rs, seat_orchestrator as _so
        act = str(arguments.get("action", "status")).strip().lower()
        mgr = _rs.manager()
        if act == "connect":
            result = mgr.connect(
                url=str(arguments.get("url", "")),
                token=str(arguments.get("token", "")),
                kind=str(arguments.get("kind", "vm")),
                label=str(arguments.get("label", "default")),
                verify=bool(arguments.get("verify", True)),
                save=bool(arguments.get("save", False)),
                timeout=float(arguments.get("timeout", 5.0)),
            )
        elif act == "disconnect":
            result = mgr.disconnect()
        elif act == "save":
            result = _so.save_seat(
                label=str(arguments.get("label", "")),
                url=str(arguments.get("url", "")),
                token=str(arguments.get("token", "")),
                kind=str(arguments.get("kind", "vm")),
            )
        elif act == "list":
            result = {"ok": True, "success": True, "seats": _so.list_saved_seats()}
        elif act == "remove":
            result = _so.remove_saved_seat(str(arguments.get("label", "")))
        elif act == "drivers":
            result = {"ok": True, "success": True, **_so.drivers_status()}
        elif act == "auto_up":
            result = _so.seat_up(
                driver=str(arguments.get("driver", "auto")),
                port=arguments.get("port"),
                distro=arguments.get("distro"),
                image=str(arguments.get("image") or "icon-control-seat:1.5.2"),
            )
        elif act == "auto_down":
            result = _so.seat_down()
        elif act == "call":
            tool_name = str(arguments.get("tool", "")).strip()
            if not tool_name:
                result = {"ok": False, "code": "invalid_argument", "error": "seat_call(action='call') requires tool"}
            else:
                result = mgr.call_tool(
                    tool=tool_name,
                    arguments=arguments.get("arguments") or {},
                    timeout=float(arguments.get("timeout", 30.0)),
                )
        else:
            result = {"ok": True, "success": True, "seat": mgr.status(), "drivers": _so.drivers_status()}
        screenshot_data = {"error": "intentionally skipped"}

    elif name == "cdp_act":
        from computer_mcp.backends import cdp_backend as _cdp
        include_img = bool(arguments.get("include_image", True))
        res = _cdp.execute(
            action=str(arguments.get("action", "targets")),
            host=str(arguments.get("host", "127.0.0.1")),
            port=int(arguments.get("port", 9222)),
            ports=arguments.get("ports"),
            browser=str(arguments.get("browser", "auto")),
            profile=str(arguments.get("profile", "default")),
            headless=bool(arguments.get("headless", False)),
            ws_url=arguments.get("ws_url"),
            target_id=arguments.get("target_id"),
            url_contains=arguments.get("url_contains"),
            title_contains=arguments.get("title_contains"),
            url=arguments.get("url"),
            selector=arguments.get("selector"),
            ref=arguments.get("ref"),
            expression=arguments.get("expression"),
            x=arguments.get("x"),
            y=arguments.get("y"),
            dx=float(arguments.get("dx", 0)),
            dy=float(arguments.get("dy", 0)),
            text=arguments.get("text"),
            text_contains=arguments.get("text_contains"),
            key=arguments.get("key"),
            files=arguments.get("files"),
            download_dir=arguments.get("download_dir"),
            verify_change=bool(arguments.get("verify_change", False)),
            reason=arguments.get("reason"),
            fmt=str(arguments.get("format", "jpeg")),
            quality=int(arguments.get("quality", 80)),
            include_image=include_img,
            intent=str(arguments.get("intent", "")),
            timeout=float(arguments.get("timeout", 10.0)),
        )
        if res.get("ok") and include_img and res.get("image_base64"):
            b64 = res.pop("image_base64")
            mime = res.pop("mime_type", "image/jpeg")
            screenshot_data = {
                "data": b64,
                "mime_type": mime,
                "format": res.get("format", "jpeg"),
            }
        else:
            screenshot_data = {"error": "intentionally skipped"}
        result = res

    elif name == "bg_worker":
        from computer_mcp import worker as _worker
        act = str(arguments.get("action", "run")).strip().lower()
        w = _worker.worker()
        if act == "status":
            result = w.status()
        elif act == "reset":
            result = w.reset()
        else:
            result = w.run(
                code=str(arguments.get("code", "")),
                timeout_s=float(arguments.get("timeout_s", 15.0)),
                intent=str(arguments.get("intent", "")),
            )
        screenshot_data = {"error": "intentionally skipped"}


    if _is_input:
        _ctl.quiet()
    from computer_mcp.result_outcome import normalize
    result = normalize(result, name, arguments)
    return {"result": result, "screenshot_data": screenshot_data}

