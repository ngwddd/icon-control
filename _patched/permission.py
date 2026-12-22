"""Execution authority: fresh HMAC-signed bridge state, physical takeover and emergency stop.
OCR and legacy cache readers remain diagnostic helpers and never grant authority.
DSH_MOUSE_GATE cannot disable this boundary. Explicit user actions alone grant;
revocation, expired state, listener failures and unknown tools fail closed.
"""

from __future__ import annotations

import json
import os
import re
import time
from computer_mcp import security

STATE_DIR = str(security.data_home() / 'state')
STATE_PATH = os.environ.get("DSH_MOUSE_STATE") or os.path.join(STATE_DIR, "mouse-permission.json")
CACHE_TTL_S = float(os.environ.get("DSH_MOUSE_TTL", "45"))

# 桥接状态（客户端插件经本地 HTTP 直报）的有效期：心跳 5s，15s 不更新即过期，
# 过期后退回 OCR 读屏幕 —— 桥挂了也不会一直"以为已授权"。
BRIDGE_TTL_S = float(os.environ.get("DSH_MOUSE_BRIDGE_TTL", "15"))

# 负向结果（未授权 / 读不到）的缓存时间。
# 原来负向结果也走 CACHE_TTL_S（45s）：一次 OCR 失败（窗口被挡、GUI 被切走、
# 胶囊被 OCR 认错）就会让你在接下来 45 秒里**连桥都不再问**，表现就是
# 「GUI 上是绿的，后台一直判灰」。现在负向只缓存 3 秒。
NEG_TTL_S = float(os.environ.get("DSH_MOUSE_NEG_TTL", "3"))

# 会改变用户输入/焦点状态的工具 —— 这些必须先过闸门
INPUT_TOOLS = frozenset({
    "click", "double_click", "triple_click", "button_down", "button_up", "drag",
    "mouse_move", "scroll", "type", "key_press", "key_down", "key_up",
    "batch", "ui_click", "ui_invoke", "ui_set_text",
    "macro_run", "click_text", "click_template", "hover_probe",
    "bg_act", "seat_call", "cdp_act", "bg_worker",
})

# 判断胶囊所在位置（GUI 输入框工具栏；从宽到窄多次尝试）
# 只扫「输入框工具栏」这一条窄带。
# ⚠ 原来第三条是 (0,1000,2560,440) —— 窗口下三分之一全都算进来，
#   OCR 会读到聊天正文里的“鼠标·已授权”字样，再撞上一处绿色像素就误判成已授权
#   （假阳性，最危险的方向）。现在宁可读不到（→ unknown → 按未授权处理）。
SCAN_REGIONS = (
    {"x": 900, "y": 1170, "w": 1250, "h": 110},
    {"x": 780, "y": 1120, "w": 1500, "h": 200},
)


class PermissionDenied(RuntimeError):
    """未授权时抛出。"""


def _gate_disabled() -> bool:
    return os.environ.get("DSH_MOUSE_GATE", "on").strip().lower() in {"0", "off", "false", "no"}


def _read_state_file() -> dict | None:
    try:
        with open(STATE_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and "granted" in data:
            return data
    except Exception:
        pass
    return None


def _write_state_file(payload: dict) -> None:
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, STATE_PATH)
    except Exception:
        pass


def _green_capsule(region: dict) -> bool | None:
    """粗判：该区域内是否存在一个「绿色胶囊」形状的色块。

    绿色 = 用户在 GUI 上点了授权（GUI 用绿色表示已授权）。
    只读像素，不改任何状态。拿不准就返回 None（fail closed）。
    """
    try:
        import mss
        from PIL import Image
    except Exception:
        return None
    try:
        mon = {"left": int(region["x"]), "top": int(region["y"]),
               "width": int(region["w"]), "height": int(region["h"])}
        with mss.mss() as sct:
            shot = sct.grab(mon)
        im = Image.frombytes("RGB", shot.size, shot.rgb)
    except Exception:
        return None

    px = im.load()
    W, H = im.size
    xs, ys = [], []
    count = 0
    step = 1 if W * H <= 200_000 else 2
    for yy in range(0, H, step):
        for xx in range(0, W, step):
            r, g, b = px[xx, yy]
            if g > 110 and (g - r) > 45 and (g - b) > 35:
                count += 1
                xs.append(xx)
                ys.append(yy)
    if count < 25:
        return None
    bw = max(xs) - min(xs) + 1
    bh = max(ys) - min(ys) + 1
    # 胶囊形状：宽 50–420 px，高 8–70 px
    if 50 <= bw <= 420 and 8 <= bh <= 70:
        return True
    return None


def _read_pill() -> tuple[bool | None, str]:
    """读 GUI 上那个胶囊。返回 (granted|None, 屏幕文字片段)。

    v0.3：先读**颜色**（绿色=已授权），再用 OCR 文字交叉确认。
    原因：OCR 会把「已授权」认成「已授杈/已授捘」，只靠文字会误判为未知。
    """
    try:
        from computer_mcp import ocr_ext
    except Exception:
        ocr_ext = None

    for region in SCAN_REGIONS:
        # --- 1) 颜色判定（权威信号）---
        green = _green_capsule(region)

        # --- 2) 文字判定（交叉确认）---
        text = ""
        if ocr_ext is not None:
            try:
                res = ocr_ext.ocr_read(region=region, max_lines=20, upscale=1.8, boost=True)
                text = re.sub(r"\s+", "", " ".join(ln.get("text", "")
                                                   for ln in (res.get("lines") or [])))
            except Exception:
                text = ""

        if "鼠标" not in text and green is None:
            continue

        # ── 2026-11-02 修 bug：OCR 读不清时**不许判灰** ──────────────────
        # 旧逻辑：只要文字里出现「鼠标」，而绿色没测到（窗口被遮挡 / 移出固定
        # 扫描区 / DPI 变了），或文字被 OCR 认成「床授权」，就直接 return False。
        # 结果是「前端明明是绿的，后台被拦」，而且写进缓存后还会持续 45 秒。
        # 现在：只有明确读到「未授权」才判灰；其余含糊情况一律返回 None，
        # 交给 status() 再问一次桥（桥才是权威信号）。
        if text and ("未授权" in text or "未授" in text):
            return False, text[:80]
        # 正面：绿色像素是权威信号，文字只要带「授权」且没有「未授权」即可
        #（容忍 OCR 把「已」认成别的字，例如实测过的「床授权」）
        if green is True and "鼠标" in text and "授权" in text and "未授权" not in text:
            return True, text[:80]
        if text and "鼠标" in text:
            return None, text[:80]          # 含糊 → 不表态
    return None, ""


_bridge_started = False


def _bridge_port() -> int:
    return security.bridge_port()


def _port_open(port: int) -> bool:
    import socket
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            return True
    except OSError:
        return False


def _ensure_bridge() -> None:
    """桥没起来就顺手拉起来（自愈）。

    只在要走 OCR 之前调用一次；失败也无所谓 —— OCR 后备还在。
    DSH_MOUSE_BRIDGE=off 可关掉这个行为（纯离线/审计场景）。
    """
    global _bridge_started
    if _bridge_started:
        return
    _bridge_started = True
    if os.environ.get("DSH_MOUSE_BRIDGE", "on").strip().lower() in {"0", "off", "false", "no"}:
        return
    if _port_open(_bridge_port()):
        return
    try:
        import subprocess
        flags = 0
        if os.name == "nt":
            flags = 0x00000008 | 0x08000000      # DETACHED_PROCESS | CREATE_NO_WINDOW
        # 优先用包内模块启动（不依赖根目录脚本在不在）
        subprocess.Popen([os.sys.executable, "-m", "computer_mcp.permission_bridge"],
                         stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,
                         creationflags=flags, close_fds=True)
    except Exception:
        pass


def _ttl_for(cached: dict) -> float:
    """这条缓存能信多久。

    · 桥来的 → BRIDGE_TTL_S（15s，桥每 5s 心跳一次）
    · 屏幕来的正向 → CACHE_TTL_S（45s，绿色胶囊不会莫名其妙变灰）
    · 屏幕来的负向 / 读不到 → NEG_TTL_S（3s，给桥一个马上翻案的机会）
    """
    if cached.get("source") == "bridge":
        return BRIDGE_TTL_S
    if cached.get("granted"):
        return CACHE_TTL_S
    return NEG_TTL_S


# --------------------------------------------------------------------------- #
# Diagnostics: machine-readable reason codes
# --------------------------------------------------------------------------- #
ERROR_CODES = frozenset({
    'authority_unavailable',   # permission service / bridge / consent host unreachable
    'permission_revoked',      # user pressed stop, authority was withdrawn
    'permission_denied',       # approval exists but does not cover this call
    'target_changed',          # the app/window moved between observe and act
    'stale_frame',             # screenshot-backed coordinates are out of date
    'invalid_argument',        # the call itself is malformed
    'internal_error',
})

_REASON_CODES = (
    ('Lease expired', 'permission_denied'),
    ('another Agent session', 'permission_denied'),
    ('Approval record is invalid', 'permission_denied'),
    ('Live permission authority unavailable', 'authority_unavailable'),
    ('Missing, expired or unauthenticated', 'authority_unavailable'),
)

_AUTHORITY_CACHE = {'at': 0.0, 'value': None}


def code_for_reason(reason: str | None) -> str:
    text = str(reason or '')
    for needle, code in _REASON_CODES:
        if needle in text:
            return code
    return 'permission_denied'


def authority(probe: bool = False, ttl: float = 2.0) -> dict:
    """Read-only health block; never grants and never raises.

    ``probe=False`` (the default) must stay off the status() hot path: opening a
    socket on every tool call pushed short-lived fixtures past their lease and
    changed timing-sensitive tests. Callers that can afford a probe (doctor.py,
    a blocked call) pass ``probe=True``.
    """
    port = _bridge_port()
    checked = time.strftime('%Y-%m-%d %H:%M:%S')
    if not probe:
        return dict(ok=None, probed=False, bridge_up=None, port=port,
                    consent_host=None, checked_at=checked)
    now = time.time()
    cached = _AUTHORITY_CACHE['value']
    if cached is not None and now - _AUTHORITY_CACHE['at'] < ttl:
        return dict(cached, probed=True)
    try:
        up = bool(_port_open(port))
    except Exception:
        up = False
    host = None
    try:
        import win32gui
        host = bool(win32gui.FindWindow('IconControlConsentHost', None))
    except Exception:
        host = None
    value = dict(ok=up, probed=True, bridge_up=up, port=port,
                 consent_host=host, checked_at=checked)
    _AUTHORITY_CACHE.update(at=now, value=value)
    return dict(value)


def _decorate(payload: dict, code: str | None = None, source_state: dict | None = None) -> dict:
    """Attach the health block (and a reason code) to a status payload."""
    out = dict(payload)
    out['authority'] = authority()
    if source_state is not None:
        out['revocation'] = dict(
            generation=source_state.get('revocation_generation'),
            revoked_at=source_state.get('revoked_at'))
    if code:
        out['code'] = code
    return out


def _trust_authority() -> dict | None:
    """Fallback authority for a trusted installation (v1.3.9-beta).

    Only reached when no live bridge grant matched. The trust record is signed,
    subject-bound, expiry-checked and beaten by the emergency stop; the lease it
    mints is short and re-derived on every call.
    """
    try:
        from computer_mcp import trust
        authorization = trust.authorization()
    except Exception:
        return None
    if not authorization:
        return None
    return _decorate(dict(granted=True, source='trust', age_s=0.0, screen_text='',
                          checked_at=time.strftime('%Y-%m-%d %H:%M:%S'),
                          authorization=authorization,
                          agent_session=authorization.get('agent_session')))


def status(force: bool = False, agent_session_id=None) -> dict:
    """Only a fresh, signed bridge action is authority; OCR is diagnostic only.

    v1.4.0: when the local policy is active the MCP connection itself is the
    authority and none of the bridge/trust machinery below is consulted.
    """
    from computer_mcp import policy
    if policy.is_local():
        return policy.state()
    now = time.time()
    cached = _read_state_file()
    try:
        age = now - float(cached['checked_at_ts']) if cached else -1
        if (cached and type(cached.get('granted')) is bool and
                cached.get('source') == 'bridge' and security.authentic(cached) and
                0 <= age < BRIDGE_TTL_S and now < float(cached.get('expires_at',now+BRIDGE_TTL_S)) and
                not security.stopped(cached)):
            from computer_mcp import capabilities, agent_session
            auth = cached.get('authorization', {})
            if cached.get('granted') and not capabilities.validate(auth):
                return _decorate(dict(granted=False, source='bridge',
                                      reason='Approval record is invalid'), 'permission_denied', cached)
            if cached.get('granted') and auth.get('lease_expires_at') and \
                    now >= float(auth['lease_expires_at']):
                return _decorate(dict(granted=False, source='bridge',
                                      reason='Lease expired'), 'permission_denied', cached)
            if cached.get('granted') and auth['agent_session'] != (agent_session_id or agent_session.current()):
                return _decorate(dict(granted=False, source='bridge',
                                      reason='Approval belongs to another Agent session'),
                                 'permission_denied', cached)
            if cached.get('granted'):
                from computer_mcp.consent_ipc import live_valid
                if not live_valid(cached, agent_session_id or agent_session.current()):
                    return _decorate(dict(granted=False, source='unknown',
                                          reason='Live permission authority unavailable or revoked'),
                                     'authority_unavailable', cached)
                return _decorate(dict(cached, age_s=round(age, 3)), source_state=cached)
            # A revoke only beats a trust that predates it; a trust granted
            # afterwards must still work, so consult the trust record first.
            trusted = _trust_authority()
            if trusted is not None:
                return trusted
            if cached.get('revoked_at'):
                return _decorate(dict(granted=False, source='bridge',
                                      reason='Revoked by the user'), 'permission_revoked', cached)
            return _decorate(dict(cached, age_s=round(age, 3)), 'permission_denied', cached)
    except (ValueError, TypeError, KeyError):
        pass
    trusted = _trust_authority()
    if trusted is not None:
        return trusted
    return _decorate(dict(granted=False, source='unknown', age_s=0.0, screen_text='',
                          checked_at='',
                          reason='Missing, expired or unauthenticated bridge state'),
                     'authority_unavailable')


_last_consent_request = {}
CONSENT_POPUP_INTERVAL_S = 20.0


def _request_consent(arguments: dict | None = None, missing=None) -> str | None:
    """A blocked call should bring up the approval window, not just an error."""
    global _last_consent_request
    from computer_mcp import policy
    if policy.is_local():
        return None          # headless: there is no window to raise
    if os.environ.get('ICON_CONTROL_AUTO_CONSENT') == '0':
        return
    from computer_mcp import agent_session
    now = time.monotonic()
    prefer_app = None
    try:
        hwnd = (arguments or {}).get('hwnd')
        if not hwnd and 'x' in (arguments or {}) and 'y' in arguments:
            import win32gui
            hwnd = win32gui.WindowFromPoint((int(arguments['x']), int(arguments['y'])))
        if hwnd:
            import win32process
            from computer_mcp import capabilities
            _, pid = win32process.GetWindowThreadProcessId(int(hwnd))
            if pid:
                prefer_app = capabilities.process_record(pid)
    except Exception:
        prefer_app = None
    import json
    key = (agent_session.current(), tuple(sorted(missing or [])),
           json.dumps(prefer_app, sort_keys=True))
    previous = _last_consent_request.get(key)
    if previous and now - previous[0] < CONSENT_POPUP_INTERVAL_S:
        try:
            from computer_mcp import consent_ipc
            current = consent_ipc.request('request_status', timeout_ms=300,
                                         agent_session=agent_session.current(),
                                         request_id=previous[1])
            if (current.get('request_id') == previous[1] and
                    current.get('status') in ('pending', 'displayed')):
                return previous[1]
        except Exception:
            # Unknown, consumed, denied, expired or pruned IDs are not reusable.
            pass
        _last_consent_request.pop(key, None)
    try:
        from computer_mcp import agent_session, consent_ipc
        result = consent_ipc.request('open', timeout_ms=300,
                            prefer_session=agent_session.current(),
                            prefer_app=prefer_app,
                            prefer_scopes=sorted(missing) if missing else None)
        request_id = result.get('request_id')
        if request_id:
            if len(_last_consent_request) >= 128:
                _last_consent_request.pop(next(iter(_last_consent_request)))
            _last_consent_request[key] = (now, request_id)
        return request_id
    except Exception:
        pass


def request_target_consent(hwnd=None, point=None):
    """An actual execution target outside the approved list needs consent too."""
    try:
        if point is not None:
            import win32gui
            hwnd = win32gui.WindowFromPoint(tuple(map(int, point)))
        from computer_mcp import execution, capabilities, tool_registry
        task = execution._current.get()
        spec = tool_registry.get(task['tool']) if task else None
        scopes = capabilities.required(spec, task.get('arguments')) if spec else {'input'}
        return _request_consent({'hwnd': hwnd}, scopes)
    except Exception:
        return None


def caller_diagnostic(scopes=None, hwnd=None):
    """Read-only diagnostic from this real MCP transport context."""
    from computer_mcp import agent_session, consent_ipc, capabilities
    app = None
    try:
        if hwnd is not None:
            import win32process
            _, pid = win32process.GetWindowThreadProcessId(int(hwnd))
            app = capabilities.process_record(pid)
        return consent_ipc.request('diagnose', agent_session=agent_session.current(),
                                   scopes=list(scopes or []), application=app)
    except Exception as exc:
        return dict(agent_session=agent_session.current(), caller_granted=False,
                    reason='diagnostic_unavailable', error=type(exc).__name__)



def check_tool(name: str, arguments: dict | None = None) -> dict | None:
    """输入类工具的统一闸门。返回 None 表示放行，返回 dict 表示拒绝载荷。"""
    from computer_mcp import tool_registry, panic
    spec = tool_registry.get(name)
    if spec is None or not tool_registry.allowed(name):
        return dict(success=False, blocked=True, tool=name, code='invalid_argument',
                    error='Tool disabled or unknown')
    if not spec.needs_authority(arguments):
        return None
    st = status()
    if st["granted"]:
        from computer_mcp import capabilities
        why = capabilities.check_scope(st, spec, arguments)
        if why:
            granted_scopes = set((st.get('authorization') or {}).get('scopes') or [])
            try:
                missing = capabilities.required(spec, arguments) - granted_scopes
            except Exception:
                missing = set()
            request_id = _request_consent(arguments, capabilities.required(spec, arguments))
            return dict(success=False, blocked=True, tool=name, error=why,
                        code='permission_denied',
                        request_id=request_id, diagnostic=caller_diagnostic(capabilities.required(spec, arguments), (arguments or {}).get("hwnd")))
        if set(spec.effects_for(arguments)) <= {'screen_read','observe'}:
            return None
        emergency = panic.default()
        if (emergency.triggered and isinstance(emergency.triggered_at_wall,(int,float)) and
                (st.get('authorized_at',0) > emergency.triggered_at_wall or
                 (getattr(emergency,'durable_saved',False) is True and not security.stopped(st)))):
            emergency.reset()
        if emergency.triggered or not emergency.ready:
            return dict(success=False, blocked=True, tool=name, permission=st,
                        code='permission_revoked',
                        error='Emergency stop active or listener unavailable')
        # P0-1：授权之外还看「控制权是否在用户手上」（用户随时可以夺回）
        try:
            from computer_mcp import control as _ctl
            why = _ctl.blocking_reason()
            if why:
                return {
                    "success": False,
                    "blocked": True,
                    "code": "permission_denied",
                    "error": f"控制权在用户手上：{why}",
                    "tool": name,
                    "permission": st,
                    "control": _ctl.status(),
                    "hint": "真人鼠标持续移动满 1 秒才接管；键盘、点击和滚轮立即接管。闲置后可重新申请，原任务不会恢复。",
                }
        except Exception as exc:
            return dict(success=False, blocked=True, tool=name,
                        code='authority_unavailable',
                        error=f'Control guard unavailable: {exc}')
        return None
    try:
        from computer_mcp import capabilities as _caps
        needed = _caps.required(spec, arguments)
    except Exception:
        needed = None
    request_id = _request_consent(arguments, needed)
    from computer_mcp import policy as _policy
    if _policy.is_local():
        hint = ("桌面助手已急停：运行 python -m computer_mcp.policy resume 恢复，"
                "或由用户在物理输入停止 10 秒后重试。")
    else:
        hint = "桌面助手未授权：按 Ctrl+Alt+Shift+F9（或点托盘图标）打开授权窗口，点「一键授权」后重试。"
    return {
        "request_id": request_id,
        "diagnostic": caller_diagnostic(needed, (arguments or {}).get("hwnd")),
        "success": False,
        "blocked": True,
        "code": st.get('code') or code_for_reason(st.get('reason')),
        "error": hint,
        "tool": name,
        "permission": st,
        "authority": authority(probe=True),
        "hint": "授权只由人触发；授权绑定当前实际请求会话、目标应用和所选权限。",
    }


def require(tool: str = "unknown", arguments: dict | None = None) -> None:
    """非 MCP 路径（脚本、宏、测试）用这个：未授权就抛异常。"""
    denial = check_tool(tool, arguments)
    if denial is not None:
        raise PermissionDenied(denial['error'])


def enabled() -> bool:
    return True


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--force", action="store_true", help="跳过缓存，重新读屏幕")
    args = ap.parse_args()

    st = status(force=args.force)
    if args.json:
        print(json.dumps(st, ensure_ascii=False, indent=2))
    else:
        print("鼠标接管权限：" + ("已授权（绿色）" if st["granted"] else "未授权（灰色）"))
        print(f"  来源={st['source']}  缓存年龄={st['age_s']}s  检查于={st['checked_at']}")
        if st["screen_text"]:
            print(f"  屏幕文字：{st['screen_text']!r}")
        if not st["granted"]:
            print("  → 输入类工具会被硬闸门拦下。")
    return 0 if st["granted"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
