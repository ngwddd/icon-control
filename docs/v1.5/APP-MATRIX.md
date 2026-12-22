# Icon Control v1.5.1 — 后台无焦点应用兼容矩阵实测报告

> 测试环境：Windows 11 Home China（`CoreCountrySpecific`, Build 26300, 2560×1440 @ 1.5x DPI）  
> 测试脚本：`python tools/bg_matrix_probe.py` & `python tools/verify.py --pattern "test_v15_background.py"`

## 一、真机实测结果矩阵

| 场景 / 目标应用 | 走哪级后端 | 观测策略 / 输入通道 | 前台焦点变化 | 物理鼠标漂移 | 实测耗时 | 结论 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| **原生 Win32 窗体（最小化 Edit + Button）** | L1 `bg_window` | `bg_look -> uia_tree` / `win32_em_replacesel` + `win32_bm_click` + `re_minimized` | **0 次** | **0 px** | 621.1 ms | ✅ PASS |
| **真机 Chrome（独立持久 Profile 无头模式）** | L2 `cdp_browser` | `launch` → `discover` → `wait_for` → `type` → `click` → `eval` → `capture`（4822 B） | **0 次** | **0 px** | 2104.8 ms | ✅ PASS |
| **现代 RichEdit / Win11 记事本** | L1 `bg_window` | RichEdit TOM Range 写入 + 回读校验（不破用户选区） | **0 次** | **0 px** | — | ✅ 支持 |
| **持久化 `bg_worker` + Live Preview v2 控制台** | L2 `bg_worker` + `live_preview` | 跨调用 `state` 持久 + `POST /pause` 实时拦截 + 时间线（7 事件） | **0 次** | **0 px** | 8.5 ms | ✅ PASS |
| **既有老工具（`ui_click` / `ui_invoke` / `ui_set_text` / `type_verified`）** | 透明路由 → L1 `bg_window` | 本地模式下带 `hwnd` 自动优先无焦点执行 | **0 次** | **0 px** | — | ✅ PASS |
| **Chromium 画布（无 CDP） / DirectX 游戏表面** | L1 `bg_window` | 静态识别受限窗口类，拒绝投递，绝不静默抢前台 | **0 次** | **0 px** | — | ✅ 诚实返回 `background_unavailable` |
| **隔离沙箱 / Windows VM / Pro Child Session** | L3 `remote_seat` | `seat_call` + `icon-control seat-agent` 透传全部 105 工具 | **0 次** | **0 px** | — | ✅ 支持（Pro 子会话按系统版本自动探测） |

## 二、安全与零打扰门禁

- **AST 静态门禁**（`tests/test_v15_background.py`）：强断言 `_patched/backends/bg_window.py`、`_patched/backends/focus_guard.py`、`_patched/backends/cdp_backend.py` 零引用 `SetCursorPos`、`SendInput`、`keybd_event`、`mouse_event`、`SetForegroundWindow`。
- **工具契约一致性**：105 个桌面与后台工具与 `_patched/tool_manifest.json` 及 `docs/tools-snapshot.json` 完全一致，`doctor.py` 体检零致命项。
- **可选事前防闪烁**：若编译 `native/focus_guard.c` 为 `focus_guard_x64.dll`，`NativeCbtGuard` 自动挂载线程级 `WH_CBT` 拦截；未编译或遇受保护进程时静默回退纯 Python No-Raise 契约。
