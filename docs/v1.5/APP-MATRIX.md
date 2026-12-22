# Icon Control v1.5.2 — 后台无焦点应用兼容矩阵实测报告

> 测试环境：Windows 11 Home China（`CoreCountrySpecific`, Build 26300, 2560×1440 @ 1.5x DPI）  
> 测试脚本：`python tools/bg_matrix_probe.py` & `python tools/verify.py --pattern "test_v15*.py"`

## 一、真机实测结果矩阵

| 场景 / 目标应用 | 走哪级后端 | 观测策略 / 输入通道 | 前台焦点变化 | 实测耗时 | 结论 |
| :--- | :--- | :--- | :---: | :---: | :---: |
| **原生 Win32 窗体 + 离线 SoM（最小化 Edit + Button）** | L1 `bg_window` + `grounding` | `bg_look(mode="som")`（11 标号）→ `mark_id` 点击（`win32_bm_click`）+ `win32_em_replacesel` + `re_minimized` | **0 次** | 586.2 ms | ✅ PASS |
| **真机 Chrome（持久 Profile · Shadow DOM + 同源 iframe）** | L2 `cdp_browser` v2 | `launch` → `wait_for(#ib)` → `snapshot`（3 ref）→ Shadow DOM `type`/`click`（`SHADOW:IC152`）+ iframe `click`（`12345`）+ `capture`（5936 B） | **0 次** | 1155.5 ms | ✅ PASS |
| **持久化 `bg_worker` + Live Preview v3 控制台** | L2 `bg_worker` + `live_preview` | 跨调用 `state` 持久 + `request_handoff` 实时拦截 + `POST /handoff-complete` + `GET /config-snippet?client=codex` | **0 次** | 10.8 ms | ✅ PASS |
| **现代 RichEdit / Win11 记事本** | L1 `bg_window` | RichEdit TOM Range 写入 + 回读校验（不破用户选区） | **0 次** | — | ✅ 支持 |
| **Excel / Word 办公文档** | L1 `app_channels` | Windows COM `office_read` / `office_write`（零鼠标、零焦点） | **0 次** | — | ✅ 支持 |
| **既有老工具（`ui_click` / `ui_invoke` / `ui_set_text` / `type_verified`）** | 透明路由 → L1 `bg_window` | 本地模式下带 `hwnd` 自动优先无焦点执行 | **0 次** | — | ✅ PASS |
| **Chromium 画布（无 CDP） / DirectX 游戏表面** | L1 `bg_window` | 静态识别受限窗口类，诚实拒绝，绝不静默抢前台 | **0 次** | — | ✅ 返回 `background_unavailable` |
| **隔离沙箱 / WSL2 / Docker / Windows VM / Pro 子会话** | L3 `remote_seat` + `seat_orchestrator` | 命名席位库（`seats.json`）、UTF-16LE WSL 探测、Docker 编排、`seat_call` 透传全部 105 工具 | **0 次** | — | ✅ 支持 |

## 二、安全与零打扰门禁

- **AST 静态门禁**（`tests/test_v15_background.py` & `tests/test_v152_upgrade.py`）：强断言 `_patched/backends/bg_window.py`、`focus_guard.py`、`cdp_backend.py`、`app_channels.py`、`seat_orchestrator.py`、`_patched/grounding.py`、`_patched/setup_clients.py` **零引用** `SetCursorPos`、`SendInput`、`keybd_event`、`mouse_event`、`SetForegroundWindow`。
- **工具契约一致性**：保持 **105 个**桌面/后台工具零膨胀，与 `_patched/tool_manifest.json` 及 `docs/tools-snapshot.json` 100% 匹配，`doctor.py` 体检零致命项。
