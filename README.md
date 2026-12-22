<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="Icon Control — Zero-Focus Background Computer Use for Windows" src="docs/assets/hero-dark.svg" width="100%">
</picture>

<br/>

<p>
  <strong>English</strong> ·
  <a href="#-简体中文"><strong>简体中文</strong></a> ·
  <a href="README.zh-CN.md">中文独立页</a> ·
  <a href="https://github.com/ngwddd/icon-control/releases/latest">Download v1.5.3</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="docs/v1.5/APP-MATRIX.md">App Matrix</a>
</p>

<p>
  <a href="https://github.com/ngwddd/icon-control/releases/latest"><img src="https://img.shields.io/badge/release-v1.5.3-0ea5e9?style=flat-square&logo=github" alt="Release v1.5.3"></a>
  <a href="https://github.com/ngwddd/icon-control/actions"><img src="https://img.shields.io/badge/CI%20Gate-16%20Checks%20Passing-10b981?style=flat-square&logo=githubactions&logoColor=white" alt="CI Gate"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-0284c7?style=flat-square&logo=windows11&logoColor=white" alt="Windows 10/11">
  <img src="https://img.shields.io/badge/python-3.12%2B-4f46e5?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/MCP%20Tools-105%20(Profiles%3A%208%2F12%2F25%2F105)-6366f1?style=flat-square" alt="105 Tools">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-334155?style=flat-square" alt="MIT License"></a>
  <a href="https://github.com/ngwddd/icon-control/stargazers"><img src="https://img.shields.io/github/stars/ngwddd/icon-control?style=flat-square&color=f59e0b" alt="GitHub Stars"></a>
</p>

</div>

---

<a id="english"></a>

## Why Icon Control?

Most desktop Computer-Use agents hijack your mouse, steal window focus, and force you to sit still while they click around.

**Icon Control is a background-first Computer Use MCP server for Windows 10/11 (Home & Pro).** It routes actions through **Win32 / UIA / RichEdit TOM**, **CDP v2 (Shadow DOM + iframe + silent file upload)**, **Office COM**, and **isolated seats** — so AI can read, click, type, upload files, and run multi-step workflows **behind the scenes with zero focus steal and 0px cursor drift**, while your foreground stays 100% yours.

### How It Compares

| Capability | **Icon Control v1.5.3** | Traditional Foreground MCPs | Cloud Sandbox Computer Use |
|---|:---:|:---:|:---:|
| **Zero Focus Steal & 0px Cursor Drift** | ✅ Native L1–L3 background | ❌ Hijacks mouse & keyboard | ✅ Remote VM |
| **Works Directly on Local Logged-in Apps & Files** | ✅ Native Windows apps, Chrome, Excel/Word | ✅ Local | ❌ Requires re-login & upload |
| **Zero Cloud Sandbox Cost & Full Local Privacy** | ✅ 100% local execution | ✅ Local | ❌ Paid cloud sessions |
| **Silent Web File Upload (No OS File Dialog)** | ✅ `DOM.setFileInputFiles` | ❌ Opens blocking OS dialog | ⚠️ Container-only |
| **Shadow DOM & Same-Origin `iframe` Penetration** | ✅ Recursive deep CDP snapshot & refs | ❌ Blind / pixel-only | ⚠️ Pixel-only |
| **Offline Set-of-Mark (SoM) + Pluggable VLM** | ✅ UIA + OCR + OpenCV + Gemini / OpenAI-VL | ❌ Rarely included | ✅ Cloud model locked |
| **Causality Check & 3x Stuck-Loop Brake** | ✅ `verify_change` + `stuck_loop_warning` | ❌ Blind retries | ⚠️ Prompt-dependent |
| **Token-Saving Tool Profiles** | ✅ `minimal` (12) saves ~85% schema tokens | ❌ Dumps all tools | — |
| **Built-in Live Control Center & Human Handoff** | ✅ Loopback UI + Pause / E-Stop / Handoff | ❌ Terminal only | ⚠️ Provider web UI |

---

## Key Capabilities

<table>
<tr>
<td width="50%" valign="top">

### 1. Zero-Focus Background Engine (`L1`)
- Off-screen capture via `PrintWindow(PW_RENDERFULLCONTENT)` with **black-frame redraw rescue** and **Per-Monitor DPI** (`GetDpiForWindow`).
- **`park` / `unpark`** docks windows off-screen without activation (`SW_SHOWMINNOACTIVE`), keeping GPU composition alive.
- Zero-focus button activation via **`WM_COMMAND(BN_CLICKED)`** + `SendMessageTimeoutW(WM_NULL)` queue sync barrier.
- **1 ms native `read_text`** (RichEdit TOM → `WM_GETTEXT` → UIA) plus `select_all`, `undo`, `clear`, `copy`, `paste`.

</td>
<td width="50%" valign="top">

### 2. CDP v2 Deep Web & Silent Upload (`L2`)
- One-click persistent Chrome/Edge launch (`action="launch"`) that preserves logins across runs.
- Recursive penetration of **open Shadow DOM & same-origin `iframe`** with compact accessibility refs (`snapshot` → `ref="e1"`).
- **Silent `upload_file`** via `DOM.setFileInputFiles` — **never opens a Windows File Dialog**.
- Controlled background **`downloads`** directory routing & listing, plus **`handoff`** for CAPTCHA / 2FA.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 3. Offline SoM + Pluggable Vision Brain
- `bg_look(mode="som")` fuses **UIA + WinRT OCR + OpenCV contours** locally to draw numbered marks on background windows — zero API cost.
- `bg_act(mark_id=7)` clicks exact marks directly, or pass `visual_query` to plug in **UI-TARS / Qwen-VL / Ollama (OpenAI-compatible)** or **Google Gemini** native grounding.

</td>
<td width="50%" valign="top">

### 4. Tool Profiles & Causality Loop Brake
- **105 tools locked at zero bloat**, trimmable via `ICON_CONTROL_PROFILE` (`minimal` 12 · `background` 25 · `browser` 8 · `full` 105) to cut schema token overhead by up to **85%**.
- `verify_change=true` hashes before/after pixels or DOM state; **3 consecutive no-op actions** automatically trigger `stuck_loop_warning` so agents switch strategies instead of looping.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 5. Native Office COM & Persistent Workers
- Zero-focus **`office_read` / `office_write`** talks straight to **Excel** ranges and **Word** paragraphs via COM without touching your mouse.
- **`bg_worker`** runs multi-step read→decide→act loops inside an AST-guarded Python sandbox to slash LLM round-trips.
- **`seat_call`** orchestrates Docker, WSL2, headless VMs, or hidden Windows desktops (`CreateDesktopW`) for multi-seat parallelism.

</td>
<td width="50%" valign="top">

### 6. Plug-and-Play Ecosystem & Diagnostics
- **`icon-control setup --profile background --with-skill`** configures Claude Desktop, Claude Code, Cursor, Antigravity, or OpenAI Codex in one command — with automatic backup, compact `SKILL.md` injection, and `--undo`.
- **`python doctor.py --fix`** audits your Windows L1–L4 capability matrix and clears stale locks/E-Stop.
- **`icon-control upgrade`** compares against GitHub Latest Release + `SHA256SUMS.txt`.

</td>
</tr>
</table>

---

## Live Control Center v3

Watch every background window in real time on `127.0.0.1` (Bearer-token authenticated) with an animated virtual AI cursor, **Pause / Resume**, **Emergency Stop**, **Human Handoff** approval banner, **EN / 中文** instant UI switcher, **Light / Dark** theme toggle, client MCP config generator, and a 30-step action timeline.

<div align="center">
  <img src="docs/assets/dashboard-preview.png" alt="Icon Control v1.5.3 Live Control Center" width="96%">
</div>

---

## Four-Tier Architecture

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.svg">
  <img alt="Icon Control Four-Tier Background-First Architecture" src="docs/assets/architecture-dark.svg" width="100%">
</picture>
</div>

---

## 30-Second Quick Start

> **Requirements:** Windows 10 / 11 x64 · Python 3.12+

### 1. Install the latest stable release

```powershell
pip install --upgrade https://github.com/ngwddd/icon-control/releases/download/v1.5.3/icon_control-1.5.3-py3-none-any.whl
```

### 2. Auto-configure your MCP client + inject the background `SKILL.md`

```powershell
# Pick your client: claude-desktop | claude-code | cursor | antigravity | codex
icon-control setup --client claude-code --profile background --with-skill

# Roll back anytime:
icon-control setup --client claude-code --undo
```

### 3. Launch the Control Center & run environment diagnostics

```powershell
icon-control dashboard      # Open Live Control Center v3 (127.0.0.1)
python doctor.py --fix      # Inspect L1–L4 capabilities & clear stale locks
icon-control upgrade        # Check latest GitHub release & SHA256
```

---

## Tool Profiles (`ICON_CONTROL_PROFILE`)

Choose the exact tool surface your model needs — fewer schemas mean faster tool selection and up to **85% fewer prompt tokens**:

| Profile | Tools | Ideal For |
|---|---:|---|
| `minimal` | **12** | Lightweight daily background control (lowest token footprint, ~85% schema reduction) |
| `background` | **25** | Recommended default — Win32/UIA/SoM, CDP v2, Office COM, `bg_worker`, Control Center & Seats |
| `browser` | **8** | Dedicated background Chromium / Shadow DOM / silent upload & download workflows |
| `full` | **105** | Complete suite including foreground guarded controls, macros, templates, layout memory & datasets |

---

## Verified Real-Machine Telemetry

Measured on **Windows 11 Home (Build 26300, 2560×1440 @ 1.5x DPI)** using `tools/bg_matrix_probe.py`:

| Scenario | Key Result | Foreground Unchanged | Cursor Drift | Latency |
|---|---|:---:|:---:|---:|
| **Win32 + Offline SoM + Park + `read_text`** | 13 SoM marks · `win32_wm_gettext` · `win32_bn_clicked` · DPI 144 (1.5x) | ✅ `true` | ✅ `0 px` | `360.8 ms` |
| **CDP Chrome (Shadow DOM + `iframe` + Silent Upload)** | Penetrated Shadow/iframe · `DOM.setFileInputFiles` verified · `ΔDOM=true` | ✅ `true` | ✅ `0 px` | `1257.6 ms` |
| **Persistent `bg_worker` + Control Center v3 API** | Multi-step AST sandbox + Handoff & Config API | ✅ `true` | ✅ `0 px` | `9.2 ms` |

> Static AST tests enforce **zero calls** to `SetCursorPos`, `SendInput`, or `SetForegroundWindow` inside the background engine. Every release passes a **16-step GitHub Actions gate** including byte-for-byte wheel verification, tool-snapshot validation, full regression, official MCP SDK interop, and upgrade/rollback checks.

---

<details>
<summary><strong>Manual MCP Config, Streamable HTTP, Safety Rules & Source Build</strong></summary>

### Manual `stdio` JSON

```json
{
  "mcpServers": {
    "icon-control": {
      "command": "C:\\Users\\<you>\\AppData\\Local\\IconControl\\current\\Scripts\\python.exe",
      "args": ["-m", "computer_mcp.launcher", "stdio"],
      "env": {
        "ICON_CONTROL_POLICY": "local",
        "ICON_CONTROL_BACKEND": "auto",
        "ICON_CONTROL_PROFILE": "background"
      }
    }
  }
}
```

### Streamable HTTP (Loopback + Bearer Auth)

```powershell
icon-control http --host 127.0.0.1 --port 8000
icon-control client-add --client-name my-agent
```

### Safety & Human Takeover

- **Default `local` policy** runs background-first without popups ([Headless Guide](docs/v1.4/HEADLESS.md)).
- **`human` policy** enables scoped consent dialogs (**Ctrl+Alt+Shift+F9**), session-bound grants, **1-second physical mouse movement takeover**, and **Double-ESC emergency stop** ([Consent Guide](docs/v1.3/CONSENT-USAGE.md)).

### Isolated Installer, Source Build & Rollback

```powershell
# Isolated install to %LOCALAPPDATA%\IconControl
git clone --branch v1.5.3 --depth 1 https://github.com/ngwddd/icon-control.git
cd icon-control
py -3.12 -m pip install build
py -3.12 -m build
$python312 = py -3.12 -c "import sys; print(sys.executable)"
powershell -File tools\install.ps1 -Python $python312 -Wheel .\dist\icon_control-1.5.3-py3-none-any.whl -RegisterUi

# Instant rollback to previous version
powershell -File tools\install.ps1 -Rollback
```

### Repository Structure

```text
_patched/                 computer_mcp package source, backends & MCP server
  backends/               L1 bg_window, L2 cdp_backend, causality, seats & focus guard
  zones/                  7 tool zones & unified dispatch (105 tools)
  live_preview.py         Live Control Center v3 (bilingual EN/中文, light/dark)
  setup_clients.py        One-command MCP + SKILL.md configurator
native/                   Optional WH_CBT thread-level focus guard C source
skill/desktop-operator/   Built-in agent operational skill & app references
tools/                    bg_matrix_probe.py, release_gate.py, snapshot_tools.py, install.ps1
tests/                    Unit, AST safety, MCP SDK interop & v1.5.x regression suites
docs/                     Release notes (v1.3–v1.5.3), APP-MATRIX & visual assets
```

</details>

---

<br/>

<a id="-简体中文"></a>

# 简体中文

<p>
  <a href="#english">↑ Back to English</a> ·
  <a href="README.zh-CN.md">纯中文独立页</a> ·
  <a href="https://github.com/ngwddd/icon-control/releases/latest">下载 v1.5.3 正式版</a> ·
  <a href="docs/v1.5/RELEASE-v1.5.3.md">v1.5.3 发布说明</a> ·
  <a href="docs/v1.5/APP-MATRIX.md">应用兼容矩阵</a>
</p>

## 为什么选择 Icon Control？

绝大多数桌面 Computer-Use 工具一启动就强行接管你的物理鼠标和窗口焦点——AI 在干活，你只能干瞪眼等它点完。

**Icon Control 是面向 Windows 10/11（家庭版与专业版均开箱即用）的后台优先 Computer Use MCP 服务端。** 它通过 **Win32 / UIA / RichEdit TOM**、**CDP v2（Shadow DOM + iframe + 静默文件上传）**、**Office COM** 与 **隔离席位（Seat）** 四级路由，让 AI 在后台完成阅读、点击、输入、上传文件与多步闭环——**零抢焦点、零鼠标漂移，你的前台工作区 100% 不被打扰。**

### 一眼看懂核心差异

| 核心维度 | **Icon Control v1.5.3** | 传统前台桌控 MCP | 云端沙箱 Computer Use |
|---|:---:|:---:|:---:|
| **零抢焦点 & 零鼠标漂移** | ✅ 原生 L1–L3 真后台引擎 | ❌ 强占前台鼠键 | ✅ 远程虚拟机 |
| **直连本机已登录软件与本地文件** | ✅ 原生客户端、Chrome、Excel/Word | ✅ 本地 | ❌ 需重新登录与上传 |
| **零云端算力费用与 100% 本地隐私** | ✅ 纯本地执行 | ✅ 纯本地 | ❌ 按时长付费 |
| **网页静默文件上传（不弹系统文件框）** | ✅ `DOM.setFileInputFiles` | ❌ 弹出阻塞式系统弹窗 | ⚠️ 仅限容器内 |
| **穿透 Shadow DOM 与同源 `iframe`** | ✅ 递归深度快照 + 紧凑 `ref` | ❌ 盲点 / 仅像素 | ⚠️ 仅像素 |
| **离线 SoM 视觉标号 + 可插拔视觉大脑** | ✅ UIA + OCR + OpenCV + Gemini / OpenAI-VL | ❌ 极少具备 | ✅ 绑定官方模型 |
| **动作因果检测与 3 次死循环刹车** | ✅ `verify_change` + `stuck_loop_warning` | ❌ 原地空点死循环 | ⚠️ 依赖 Prompt |
| **按需裁剪工具档位（省 Token）** | ✅ `minimal`（12 工具）最高省 ~85% Token | ❌ 全量灌入上下文 | — |
| **内置实时控制台与人工接管（Handoff）** | ✅ 本地可视化控制台 + 暂停 / 急停 / 交接 | ❌ 仅终端日志 | ⚠️ 厂商网页端 |

---

## 六大核心能力

- **L1 零焦点桌面后台引擎（`bg_capture` / `bg_act` / `bg_look`）**
  - `PrintWindow(PW_RENDERFULLCONTENT)` 离屏抓图 + **黑帧 `RedrawWindow` 自救** + **Per-Monitor DPI（`GetDpiForWindow`）**。
  - 新增 **`park` / `unpark`** 后台离屏停靠（最小化恢复采用 `SW_SHOWMINNOACTIVE`，全程零激活），让被停靠窗口保持 GPU 正常渲染。
  - 按钮触发走父窗口 **`WM_COMMAND(BN_CLICKED)`** + `SendMessageTimeoutW(WM_NULL)` 队列同步屏障，彻底消除延迟抢焦；支持 **1 ms 原生 `read_text`** 与 `select_all` / `undo` / `clear` / `copy` / `paste`。
- **L2 深度网页 CDP v2 与静默文件流（`cdp_act`）**
  - 一键拉起持久化独立 Profile 浏览器（`action="launch"`），复用登录态。
  - 递归穿透开放 **Shadow DOM 与同源 `iframe`**，输出极简无障碍引用快照（`snapshot` → `ref="e1"`）。
  - 后台静默 **`upload_file`**（`DOM.setFileInputFiles`），**绝不弹出 Windows 文件对话框**；支持受控 **`downloads`** 下载目录管理与验证码/登录 **`handoff`** 人工交接。
- **离线 Set-of-Mark（SoM）+ 可插拔视觉定位大脑**
  - `bg_look(mode="som")` 纯本地融合 **UIA + WinRT OCR + OpenCV 轮廓**为后台窗口打数字编号，`bg_act(mark_id=7)` 一击直达；亦可透传 `visual_query` 接入 **UI-TARS / Qwen-VL / Ollama** 或 **Google Gemini** 原生视觉定位。
- **工具档位精简（Tool Profiles）与死循环刹车**
  - 锁定 **105 工具零膨胀**，通过 `ICON_CONTROL_PROFILE` 按需切换 `minimal`（12）/ `background`（25）/ `browser`（8）/ `full`（105），最高节省 **85%** 工具 Schema Token。
  - `verify_change=true` 自动比对操作前后画面或 DOM 签名，连续 3 次零变化自动发出 `stuck_loop_warning`，阻止模型原地死循环。
- **原生 Office COM 直达、持久化 Worker 与隔离席位**
  - **`office_read` / `office_write`** 通过 COM 零焦点读写 Excel 区域与 Word 段落；**`bg_worker`** 在 AST 安全沙箱内单轮执行多步闭环；**`seat_call`** 编排 Docker / WSL2 / 无头 VM / `CreateDesktopW` 隐藏桌面。
- **Live Control Center v3 与一键生态集成**
  - 仅监听 `127.0.0.1` + Bearer Token，提供实时后台画面、虚拟 AI 光标、一键 **Pause / Emergency Stop**、人工接管确认条、**中英双语 & 暗亮主题切换**、客户端配置生成与 30 步动作时间线。
  - `icon-control setup --profile background --with-skill` 一键配置 Claude Desktop / Claude Code / Cursor / Antigravity / OpenAI Codex 并写入精简 `SKILL.md`；附带 `doctor.py --fix` 自检修复与 `icon-control upgrade` 版本校验。

---

## 30 秒极速上手

> **运行环境：** Windows 10 / 11 x64 · Python 3.12+

```powershell
# 1. 安装 v1.5.3 正式版
pip install --upgrade https://github.com/ngwddd/icon-control/releases/download/v1.5.3/icon_control-1.5.3-py3-none-any.whl

# 2. 一键写入 MCP 客户端配置 + 注入精简后台 SKILL.md（支持 --undo 回滚）
# 可选客户端：claude-desktop | claude-code | cursor | antigravity | codex
icon-control setup --client claude-code --profile background --with-skill

# 3. 启动可视化控制台 / 一键体检修复 / 检查更新
icon-control dashboard
python doctor.py --fix
icon-control upgrade
```

---

## 工具档位速查表（`ICON_CONTROL_PROFILE`）

| 档位 | 工具数 | 适用场景 |
|---|---:|---|
| `minimal` | **12** | 极致轻量化后台日常任务（最高省 ~85% Schema Token） |
| `background` | **25** | **推荐默认档** —— 覆盖 Win32/UIA/SoM、CDP v2、Office COM、`bg_worker`、控制台与席位 |
| `browser` | **8** | 纯网页后台自动化（Shadow DOM、静默上传、受控下载、人工交接） |
| `full` | **105** | 完整工具集（含受约束前台、页面条件宏、模板匹配、布局记忆与数据采集） |

---

## 真机全场景实测数据

在 **Windows 11 家庭版（Build 26300，2560×1440 @ 1.5x DPI）** 运行 `tools/bg_matrix_probe.py` 实测结果：

| 实测场景 | 核心验证项 | 前台焦点不变 | 物理光标零漂移 | 总耗时 |
|---|---|:---:|:---:|---:|
| **Win32 + 离线 SoM + 停靠 + `read_text`** | 13 枚 SoM 标号 · `win32_wm_gettext` · `win32_bn_clicked` · DPI 144 (1.5x) | ✅ `true` | ✅ `0 px` | `360.8 ms` |
| **CDP Chrome（Shadow DOM + `iframe` + 静默上传）** | 穿透 Shadow/iframe · `DOM.setFileInputFiles` 回读通过 · `ΔDOM=true` | ✅ `true` | ✅ `0 px` | `1257.6 ms` |
| **持久化 `bg_worker` + Control Center v3 API** | AST 安全沙箱多步闭环 + Handoff 与配置生成接口 | ✅ `true` | ✅ `0 px` | `9.2 ms` |

> 静态 AST 门禁强约束后台引擎**零调用** `SetCursorPos` / `SendInput` / `SetForegroundWindow`；每个正式版均通过 GitHub Actions **16 步自动化发布门禁**（源码与 Wheel 逐字节校验、105 工具快照校验、全量回归、官方 MCP SDK 互操作、安装升级回滚与 `SHA256SUMS.txt` 发布）。

---

<details>
<summary><strong>展开更多：手动配置、HTTP 模式、安全接管规则与资料索引</strong></summary>

### 常用资料与发布说明

- [v1.5.3 发布说明](docs/v1.5/RELEASE-v1.5.3.md) · [更新日志](CHANGELOG.md) · [应用兼容矩阵](docs/v1.5/APP-MATRIX.md)
- [无授权模式说明（`ICON_CONTROL_POLICY=local`）](docs/v1.4/HEADLESS.md) · [人工授权与接管说明（`human`）](docs/v1.3/CONSENT-USAGE.md)
- [桌面操作内置技能](skill/desktop-operator/SKILL.md) · [完整工具清单](_patched/tool_manifest.json)
- [第三方声明](THIRD_PARTY_NOTICES.md) · [MIT 许可证](LICENSE)

### 升级后仍看到旧工具？

重启正在运行的 MCP 工作进程并刷新客户端 `tools/list`，通过 `control_status.runtime_contract` 核对当前连接的 `server_version`、`tool_count` 与 `tools_sha256`。

</details>

---

<div align="center">

**If Icon Control keeps your cursor free while AI gets work done, consider giving it a ⭐ Star!**  
**如果 Icon Control 帮你实现了“AI 在后台干活、前台鼠标完全归你”，欢迎点一颗 ⭐ Star 支持！**

<sub>Built with ❤️ on Windows · MIT License · See <a href="THIRD_PARTY_NOTICES.md">THIRD_PARTY_NOTICES.md</a> for upstream attributions.</sub>

</div>
