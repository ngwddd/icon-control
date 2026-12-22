# Icon Control v1.50.0 — 后台自主运行正式版

Icon Control `v1.50.0` 将 Windows 桌面控制 MCP 升级为**后台优先（Background-First）四级执行架构**，让 AI 在后台静默操控桌面应用、浏览器/Electron 与隔离沙箱，**绝不抢占前台用户的鼠标指针与窗口焦点**，同时 100% 兼容原有 97 个桌面工具与独立浏览器模式。

## 核心更新

### 1. L1 无焦点窗口引擎（Windows 家庭版 / 专业版开箱即用）
- **`bg_capture`**：基于 `PrintWindow(PW_RENDERFULLCONTENT)` 离屏抓取窗口，目标被其他窗口遮挡或处于最小化状态也能无打扰抓图，返回帧差量 `diff_pct` 与 `frame_id` 并同步推送至实时旁观器。
- **`bg_act`**：按 **UIA 无焦点 Pattern → RichEdit TOM Range 写入 → Win32 客户区消息（`BM_CLICK`/`EM_REPLACESEL`/`PostMessageW`）** 分级执行，支持后台静默启动（`action="launch"`）与 **No-Raise 契约**（动作后自动复原最小化或无激活置底归还前台）。
- **诚实边界**：对拒收后台消息的自绘/游戏表面，严格返回 `outcome="refused", code="background_unavailable"`，绝不静默抢前台。
- **跨进程窗口锁（`locks.py`）**：多 Agent 可并发操控不同后台窗口，互不碰撞。
- **可选原生焦点卫士**：随仓提供线程级 `WH_CBT` 焦点卫士 C 源码（`native/focus_guard.c`）。

### 2. L2 零依赖 CDP 后台直连 + 持久化 Code Worker
- **`cdp_act`**：纯 Python 回环 HTTP + RFC6455 WebSocket 直连本机 `--remote-debugging-port` 的 Chrome / Edge / Electron（VS Code、飞书、Discord、Notion 等），支持 `targets`、`navigate`、`query`、`eval`、`click`、`type`、`key_press`、`capture`，全程不激活系统窗口、不碰物理鼠标。
- **`bg_worker`**：借鉴 OpenAI CUA 持久化执行循环范式，在 AST 安全沙箱内维护跨调用 `state`，暴露 `bg`、`cdp`、`seat`、`sleep`、`wait_until` 辅助接口，将多轮“观测→动作→校验”压缩为单次工具调用。

### 3. L3 隔离席位代理（融合容器 / VM 与 Pro 子会话）
- **`seat_call` & `icon-control seat-agent`**：通过 Bearer Token 鉴权桥接 Docker/WSL2 沙箱、无头 Windows VM 或 Windows Pro+ 独立子会话，透传全部 104 个工具而宿主机前台零打扰。
- 提供 `tools/sandbox/Dockerfile.seat` 与 `tools/sandbox/README.md` 快速部署模板，并内置 `CreateDesktopW` 轻量隐藏桌面模块与 `doctor.py` 本机 L1–L4 能力自动体检。

### 4. 通用只读实时旁观器
- **`bg_preview`**：仅监听 `127.0.0.1` + Bearer Token，实时展示后台窗口/CDP 页面画面、青/橙色 AI 虚拟光标与当前 `intent`。

## 安装与验证

```powershell
python -m pip install icon_control-1.50.0-py3-none-any.whl
icon-control config --backend auto
python doctor.py
```

## 验证与门禁摘要
- **工具契约**：104 个桌面与后台工具 + 13 个独立浏览器工具，与 `tool_manifest.json` 及 `docs/tools-snapshot.json` 严格一致。
- **AST 静态安全门禁**：校验 `bg_window.py`、`focus_guard.py`、`cdp_backend.py` 零引用 `SetCursorPos`/`SendInput`/`keybd_event`/`mouse_event`/`SetForegroundWindow`。
- **真机实测**：Windows 11 家庭版后台最小化窗体与现代编辑器无焦点操作实测 0 次焦点抢占、0 px 物理鼠标漂移。
- **自动化回归与协议烟测**：全量回归套件 + 官方 MCP SDK（stdio & HTTP）协议互操作测试 + `release_gate.py --stable` 全部通过。
