# Icon Control v1.50.0rc1 — 后台自主运行架构（第一轮）

> 分支：`feat/v1.50-background-r1`  
> 版本：`1.50.0rc1`（第二轮正式版为 `1.50.0`，将合并至 `main` 并发布 Release）

## 一、本轮交付核心能力

1. **四级统一执行后端路由（`_patched/backends/`）**
   - **L1 · `bg_window`（默认主力，Windows Home/Pro 均可用）**：
     - 离屏抓图：`bg_capture(hwnd)` 基于 `PrintWindow(PW_RENDERFULLCONTENT)`，窗口被完全遮挡或最小化时也能无焦点抓取，并计算帧差量 `diff_pct` 与非黑像素比 `non_black_ratio`。
     - 三层无焦点动作路由：`bg_act` 按 **UIA Pattern（`invoke`/`set_value`/`toggle`/`select`）→ RichEdit TOM Range 写入 → Win32 客户区消息（`BM_CLICK`/`EM_REPLACESEL`/`PostMessageW`）** 分级投递，绝不调用 `SetCursorPos`/`SendInput`/`SetForegroundWindow`。
     - **No-Raise 契约与无焦点启动**：支持 `bg_act(action="launch", command=...)` 后台静默启动应用；所有动作前后保存并复原窗口状态（最小化自动还原、意外抢前台自动通过最小化+无激活置底交还）。
     - **诚实边界**：对不支持后台消息的 Chromium 画布/游戏表面，明确返回 `outcome="refused", code="background_unavailable"`，绝不静默抢前台。
   - **L2 · `cdp_browser`**：保留 v1.4.6 独立 Playwright 浏览器与隔离机制（第二轮将继续扩展 CDP 接管外部 Chrome/Edge/Electron 与持久化 Code Worker）。
   - **L3 · `remote_seat` + `bg_desktop`（融合方案 B & C）**：
     - 新增 `seat_call` 工具与 `icon-control seat-agent` 子命令，可连接运行在 Docker/WSL2、无头 Windows VM 或 Pro 版 Child Session 中的 `seat-agent`，透传全部桌面工具而宿主机前台纹丝不动；
     - 新增 `tools/sandbox/Dockerfile.seat` 与 `tools/sandbox/README.md` 隔离环境配置模板；
     - 新增 `_patched/backends/virtual_desktop_bg.py`（`CreateDesktopW` 隐藏桌面对象基础模块）与 Windows 版本/Child Session 能力自动探测。
   - **L4 · `foreground`**：100% 保留原有 97 个工具与前台保护机制（双按 ESC 急停 + 10 秒人机接管）。

2. **多 Agent 跨进程窗口锁（`_patched/locks.py`）**
   - 原子锁文件 + TTL + Windows 存活 PID 检测，并发操作不同窗口互不冲突，同一窗口自动排队或返回 `window_locked`。

3. **通用只读实时旁观器（`_patched/live_preview.py`）**
   - 通过 `bg_preview(action="start")` 启动仅监听 `127.0.0.1` 的回环预览服务（Bearer Token 鉴权），可实时查看 `bg_capture` 画面、AI 虚拟光标与当前 `intent`。

4. **环境体检与静态安全门禁**
   - `doctor.py` 新增第 7 项：自动识别 Windows 家庭版/专业版，输出 L1–L4 后台能力矩阵；
   - `tests/test_v150_background.py` 内置 AST 静态门禁，强断言 `bg_window.py` 与 `focus_guard.py` 严禁引用 `SetCursorPos`/`SendInput`/`keybd_event`/`mouse_event`/`SetForegroundWindow`。

## 二、第二轮（1.50.0 正式版）待补齐项

1. **L2 强化**：CDP 直连外部 Chrome / Edge / Electron（VS Code、飞书等）+ OpenAI CUA 风格持久化 `worker_exec`（单轮多步闭环提速）。
2. **L1 强化**：可选原生线程级 `WH_CBT` 焦点卫士（`native/focus_guard.c`）与 Windows Graphics Capture (WGC) 硬件加速离屏抓图通道。
3. **真机应用验收矩阵与正式发版**：跑完多应用矩阵实测 + `release_gate.py` 全量门禁，版本号升至 `1.50.0`，合并 `main` 并发布 `v1.50.0` Release。
