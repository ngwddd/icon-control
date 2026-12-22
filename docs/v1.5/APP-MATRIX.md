# Icon Control v1.5.3 — 后台无焦点应用兼容矩阵实测报告

> 测试环境：Windows 11 Home China（`CoreCountrySpecific`, Build 26300, 2560×1440 @ 1.5x DPI）  
> 测试脚本：`python tools/bg_matrix_probe.py` & `python tools/verify.py --pattern "test_v15*.py"`

## 一、真机实测结果矩阵

| 场景 / 目标应用 | 走哪级后端 | 观测策略 / 输入通道 | 前台焦点变化 | 物理鼠标漂移 | 实测耗时 | 结论 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| **原生 Win32 + 离线 SoM + 离屏停靠 + 读全文** | L1 `bg_window` + `grounding` | `bg_look(som)`（13 标号）→ `park` → `win32_em_replacesel` → `read_text`（`win32_wm_gettext`）→ `mark_id` 点击（`win32_bn_clicked`）→ `unpark`（DPI 144 / 1.5x） | **0 次** | **0 px** | 360.8 ms | ✅ PASS |
| **真机 Chrome（Shadow DOM + iframe + 静默上传 + 因果检测）** | L2 `cdp_browser` | `launch` → `snapshot`（4 ref）→ Shadow DOM `type`/`click`（`dom_changed=true`, `SHADOW:IC153`）+ iframe 点击（`12345`）+ `upload_file`（`silent_upload.txt`，无系统文件框）+ `downloads` + `capture`（8313 B） | **0 次** | **0 px** | 1257.6 ms | ✅ PASS |
| **持久化 `bg_worker` + Live Preview v3 控制台** | L2 `bg_worker` + `live_preview` | 跨调用 `state` 持久 + `request_handoff` 实时拦截 + `POST /handoff-complete` + `GET /config-snippet?client=codex` | **0 次** | **0 px** | 9.2 ms | ✅ PASS |
| **现代 RichEdit / Win11 记事本** | L1 `bg_window` | RichEdit TOM Range 写入 + `read_text` 全文读取 + 回读校验 | **0 次** | **0 px** | — | ✅ 支持 |
| **Excel / Word 办公文档** | L1 `app_channels` | Windows COM `office_read` / `office_write`（零鼠标、零焦点） | **0 次** | **0 px** | — | ✅ 支持 |
| **Tool Profiles 精简档位** | `tool_registry` | `full=105` / `background=25` / `minimal=12` / `browser=8` + 一键 `setup --with-skill` | — | — | — | ✅ PASS |
| **受限表面（无 CDP 画布 / DirectX 游戏）** | L1 `bg_window` | 静态识别受限窗口类 + `stuck_loop_warning` 死循环刹车，绝不静默抢前台 | **0 次** | **0 px** | — | ✅ 返回 `background_unavailable` |
| **隔离沙箱 / WSL2 / Docker / Windows VM / Pro 子会话** | L3 `remote_seat` + `seat_orchestrator` | 命名席位库（`seats.json`）、UTF-16LE WSL 探测、Docker 编排、`seat_call` 透传 | **0 次** | **0 px** | — | ✅ 支持 |

## 二、安全与零打扰门禁

- **AST 静态门禁**（`tests/test_v15_background.py`、`test_v152_upgrade.py`、`test_v153_universal.py`）：强断言全部后台核心模块（`bg_window.py`、`focus_guard.py`、`cdp_backend.py`、`causality.py`、`app_channels.py`、`seat_orchestrator.py`、`grounding.py`、`setup_clients.py`）**零引用** `SetCursorPos`、`SendInput`、`keybd_event`、`mouse_event`、`SetForegroundWindow`。
- **同步队列屏障**：L1 投递窗口消息后通过 `SendMessageTimeoutW(WM_NULL, SMTO_ABORTIFHUNG)` 与目标消息队列同步，确保任何窗口自激活都被 `focus_guard.enforce()` 即时捕获归还。
- **工具契约一致性**：`full` 档位保持 **105 个**工具零膨胀，与 `_patched/tool_manifest.json` 及 `docs/tools-snapshot.json` 100% 匹配，`doctor.py --fix` 一键自愈无致命项。
