# Icon Control v1.5.1 — 无缝后台体验与实战穿透版

Icon Control `v1.5.1` 在 `v1.5.0` 四级后台自主运行架构之上，全面打通老工具透明后台路由、一键持久化 CDP 后台浏览器、低成本 `bg_look` 观测、事前原生焦点卫士加载器以及 Live Preview v2 后台控制台。

## 核心更新

### 1. 老工具透明后台路由（无需更换习惯工具名）
- 在默认本地策略（`ICON_CONTROL_POLICY=local` + `ICON_CONTROL_BACKEND=auto|bg_window`）下，调用带目标 `hwnd` 的 `ui_click`、`ui_invoke`、`ui_set_text`、`type_verified` 会自动优先走 L1 无焦点后台路径（UIA Pattern / RichEdit TOM / Win32 消息 + 窗口锁 + No-Raise），零鼠标漂移、零焦点抢占；`screenshot_window` 同步向实时旁观控制台推送画面。
- 支持通过 `ICON_CONTROL_TRANSPARENT_BG=0` 或 `ICON_CONTROL_BACKEND=foreground` 随时关闭透明后台路由，保持 100% 向后兼容。

### 2. CDP 一键持久后台浏览器与网页原语补齐
- **`cdp_act(action="launch")`** 自动定位本机 Chrome/Edge，使用独立持久化用户目录（`%LOCALAPPDATA%\IconControl\cdp-profiles\<profile>`）在后台启动（登录态长期复用，不干扰日常浏览器）。
- **`cdp_act(action="discover")`** 自动扫描本地调试端口，免配置发现 Chrome / Edge / Electron（如 VS Code）。
- 补齐 **`scroll`**、**`wait_for`**（支持 CSS `selector` 与 `text_contains` 后台轮询）、**`new_tab`** 与 **`close_tab`**。

### 3. 低成本后台观测（`bg_look`）与原生 `WH_CBT` 焦点卫士加载器
- 新增只读工具 **`bg_look`**（工具总数 **105**）：按 `精简 UIA 树 → WinRT OCR → 离屏 PrintWindow 截图` 自动选择最省 Token 的观测形态。
- 新增 **`NativeCbtGuard`**：自动探测并加载可选 `native/focus_guard_x64.dll` 进行线程级 `WH_CBT` 事前防闪烁拦截；未编译 DLL 或目标进程受保护时自动无缝回退纯 Python No-Raise 契约。

### 4. Live Preview v2 后台控制台
- `bg_preview` 新增 `pause` / `resume` 动作，预览网页顶部提供一键 **Pause / Resume** 按钮（`POST /pause`、`/resume`，严格 Bearer Token 鉴权），暂停后实时中断 `bg_act`、`cdp_act` 与 `bg_worker` 循环；右侧实时展示最近 30 条动作时间线（含 `backend`、`intent`、`outcome` 与毫秒耗时）。

### 5. 环境体检修复与真机应用矩阵
- 修复 `doctor.py` 中旧版正则扫描 `mcp.py` 造成的工具注册误报，改为实时校验 `tool_registry` 与 `tool_manifest.json`。
- 新增 `tools/bg_matrix_probe.py` 自动化真机后台矩阵探针及 `docs/v1.5/APP-MATRIX.md` 实测数据。

## 安装与验证

```powershell
python -m pip install icon_control-1.5.1-py3-none-any.whl
icon-control config --backend auto
python doctor.py
```
