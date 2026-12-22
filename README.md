<div align="center">

<a id="readme-top"></a>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="Icon Control — Zero-Focus Background Computer Use for Windows" src="docs/assets/hero-dark.svg" width="100%">
</picture>

<br/>

<h1>Icon Control</h1>

<p>
  <strong>Your AI works in the background. Your mouse stays yours.</strong><br/>
  Zero-focus Computer Use MCP for Windows 10/11 — click, type, upload files, and inspect apps behind the scenes with <code>0 px</code> cursor drift.
</p>

<p>
  <a href="https://github.com/ngwddd/icon-control/releases/latest"><img src="https://img.shields.io/badge/release-v1.5.3-0ea5e9?style=flat-square&logo=github" alt="Release v1.5.3"></a>
  <a href="https://github.com/ngwddd/icon-control/actions"><img src="https://img.shields.io/badge/CI%20gate-16%20passing-10b981?style=flat-square&logo=githubactions&logoColor=white" alt="CI Gate 16 Passing"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%2F%2011%20(Home%20%26%20Pro)-0284c7?style=flat-square&logo=windows11&logoColor=white" alt="Windows 10/11">
  <img src="https://img.shields.io/badge/python-3.12%2B-4f46e5?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-334155?style=flat-square" alt="MIT License"></a>
</p>

<p>
  <sub>
    <strong>English</strong> ·
    <a href="#简体中文">简体中文</a> ·
    <a href="README.zh-CN.md">中文独立页</a> ·
    <a href="docs/v1.5/RELEASE-v1.5.3.md">Release Notes</a> ·
    <a href="docs/v1.5/APP-MATRIX.md">App Matrix</a> ·
    <a href="CHANGELOG.md">Changelog</a>
  </sub>
</p>

<p>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Get%20Started%20(30s)-0ea5e9?style=for-the-badge" height="36" alt="Get Started"></a>&nbsp;
  <a href="https://github.com/ngwddd/icon-control/releases/latest"><img src="https://img.shields.io/badge/Download%20v1.5.3-4f46e5?style=for-the-badge&logo=github&logoColor=white" height="36" alt="Download v1.5.3"></a>&nbsp;
  <a href="#live-control-center"><img src="https://img.shields.io/badge/Control%20Center-0f172a?style=for-the-badge" height="36" alt="Live Control Center"></a>
</p>

</div>

---

<a id="english"></a>

Most computer-use agents hijack your cursor, steal window focus, and force you to sit still while they click around. **Icon Control flips the model.** It routes actions across **Win32 / UIA / RichEdit TOM**, **CDP v2 (Shadow DOM + `iframe` + silent upload)**, **Office COM**, and **isolated seats** — so AI gets real desktop and browser work done quietly behind the scenes while you keep coding, writing, or presenting.

**Yours, with no catch.** 100% local on Windows 10/11 Home & Pro. Zero cloud sandbox fees, zero telemetry, zero model lock-in. Static AST tests enforce **zero calls** to `SetCursorPos`, `SendInput`, or `SetForegroundWindow` inside the background engine — and when an app surface genuinely cannot run in the background, Icon Control refuses honestly instead of stealing your mouse.

<a id="quick-start"></a>

## Quick Start

Install the stable wheel and configure your MCP client in two commands (Windows 10/11 x64 · Python 3.12+):

```powershell
# 1. Install Icon Control v1.5.3
pip install --upgrade https://github.com/ngwddd/icon-control/releases/download/v1.5.3/icon_control-1.5.3-py3-none-any.whl

# 2. Auto-configure MCP + inject compact SKILL.md (supports --undo)
# Clients: claude-desktop | claude-code | cursor | antigravity | codex
icon-control setup --client claude-code --profile background --with-skill
```

Open the real-time Control Center or verify your machine's L1–L4 capabilities:

```powershell
icon-control dashboard      # Watch live background execution on 127.0.0.1
python doctor.py --fix      # Audit L1–L4 readiness & clear stale locks
icon-control upgrade        # Check latest GitHub release & SHA256SUMS
```

> [!TIP]
> **Pick the exact tool surface your model needs** with `ICON_CONTROL_PROFILE` — fewer schemas mean faster tool selection and up to **85% fewer prompt tokens**.

<table dir="ltr">
<tr>
  <td width="33%" align="center" valign="top">
    <strong>Background Default</strong><br/>
    <code>background</code> · <strong>25 tools</strong>
    <p>Win32/UIA/SoM, CDP v2, Office COM, <code>bg_worker</code>, Control Center &amp; Seats.</p>
    <code>--profile background</code>
  </td>
  <td width="33%" align="center" valign="top">
    <strong>Ultra-Light Agent</strong><br/>
    <code>minimal</code> · <strong>12 tools</strong>
    <p>Lowest context footprint — saves <strong>~85%</strong> schema tokens for fast daily tasks.</p>
    <code>--profile minimal</code>
  </td>
  <td width="33%" align="center" valign="top">
    <strong>Web &amp; Silent Upload</strong><br/>
    <code>browser</code> · <strong>8 tools</strong>
    <p>Persistent Chromium, Shadow DOM, <code>iframe</code>, silent file upload &amp; downloads.</p>
    <code>--profile browser</code>
  </td>
</tr>
</table>

<sub>Need foreground guarded controls, macros, templates, layout memory, or datasets? Set <code>--profile full</code> for all <strong>105 tools</strong> (locked at zero bloat).</sub>

<p>
  <em>Keep your cursor free while AI does the work — join our stargazers:</em>&nbsp;
  <a href="https://github.com/ngwddd/icon-control/stargazers"><img src="https://img.shields.io/github/stars/ngwddd/icon-control?style=social" alt="Star Icon Control on GitHub"></a>
</p>

---

## What It Does in Real Workflows

<a id="live-control-center"></a>

<div align="center">
  <img src="docs/assets/dashboard-preview.png" alt="Icon Control v1.5.3 Live Control Center watching a background browser session with Offline SoM marks, silent file upload, virtual AI cursor, and action timeline" width="96%">
  <br/>
  <sub>Live Control Center v3 (<code>127.0.0.1</code> · Bearer token): real-time background frames, animated virtual AI cursor, <strong>Pause / E-Stop</strong>, <strong>Human Handoff</strong>, <strong>EN / 中文</strong> &amp; Light/Dark toggle, and a 30-step timeline.</sub>
</div>

<br/>

<table>
<tr><td width="28%"><b>Silent Web File Upload</b></td><td>Penetrates open <strong>Shadow DOM</strong> &amp; same-origin <code>iframe</code> and injects files via <code>DOM.setFileInputFiles</code> — <strong>never pops a Windows File Dialog</strong>. Controlled <code>downloads</code> routing keeps files organized in the background.</td></tr>
<tr><td><b>Zero-Focus Desktop Control</b></td><td><code>park</code> / <code>unpark</code> docks windows off-screen without activation (<code>SW_SHOWMINNOACTIVE</code>) so GPU rendering stays alive. Buttons trigger via <code>WM_COMMAND(BN_CLICKED)</code> + <code>WM_NULL</code> sync barrier; <code>read_text</code> extracts full text in <strong>~1 ms</strong>.</td></tr>
<tr><td><b>Offline SoM + Pluggable VLM</b></td><td><code>bg_look(mode="som")</code> fuses <strong>UIA + WinRT OCR + OpenCV contours</strong> locally at zero API cost. Click by <code>mark_id</code>, or pass <code>visual_query</code> to plug in <strong>UI-TARS / Qwen-VL / Ollama</strong> or <strong>Google Gemini</strong>.</td></tr>
<tr><td><b>Causality &amp; Loop Brake</b></td><td><code>verify_change=true</code> diffs before/after frames or DOM signatures. After <strong>3 consecutive no-op actions</strong>, <code>stuck_loop_warning</code> breaks the loop automatically so your agent pivots instead of clicking in place.</td></tr>
<tr><td><b>Native Office COM &amp; Workers</b></td><td>Zero-focus <code>office_read</code> / <code>office_write</code> updates <strong>Excel</strong> ranges and <strong>Word</strong> paragraphs directly via COM. <code>bg_worker</code> runs multi-step loops inside an AST-guarded Python sandbox to slash LLM round-trips.</td></tr>
<tr><td><b>Human Handoff &amp; Seats</b></td><td>Hit a login or CAPTCHA? <code>action="handoff"</code> pauses cleanly and surfaces a one-click resume banner. Need full isolation? <code>seat_call</code> orchestrates Docker, WSL2, headless VMs, or <code>CreateDesktopW</code> hidden desktops.</td></tr>
</table>

---

## Why Teams & Developers Switch

| Capability | **Icon Control v1.5.3** | Foreground GUI MCPs | Cloud Sandbox Computer Use |
|---|:---:|:---:|:---:|
| **Zero Focus Steal &amp; <code>0 px</code> Cursor Drift** | ✅ Native L1–L3 background | ❌ Hijacks mouse &amp; focus | ✅ Remote VM |
| **Works on Local Logged-in Apps &amp; Files** | ✅ Native Win32, Chrome, Excel/Word | ✅ Local | ❌ Re-login &amp; upload required |
| **Zero Cloud Cost &amp; Full Local Privacy** | ✅ 100% local | ✅ Local | ❌ Paid cloud sessions |
| **Silent Web Upload (No OS File Box)** | ✅ <code>DOM.setFileInputFiles</code> | ❌ Blocking OS dialog | ⚠️ Container-only |
| **Shadow DOM &amp; Same-Origin <code>iframe</code>** | ✅ Deep recursive refs | ❌ Blind / pixel-only | ⚠️ Pixel-only |
| **Offline SoM + Pluggable Vision Brain** | ✅ UIA + OCR + OpenCV + VLM | ❌ Rarely included | ✅ Cloud model locked |
| **Causality Check &amp; 3x Stuck-Loop Brake** | ✅ Built-in verification | ❌ Blind retries | ⚠️ Prompt-dependent |
| **Token-Saving Tool Profiles** | ✅ 8 / 12 / 25 / 105 tools | ❌ Full schema dump | — |
| **Live Control Center &amp; Human Handoff** | ✅ Loopback UI + Pause / E-Stop | ❌ Terminal only | ⚠️ Provider web UI |

---

## How It Fits Together

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.svg">
  <img alt="Icon Control Four-Tier Background-First Architecture" src="docs/assets/architecture-dark.svg" width="100%">
</picture>
<br/>
<sub>Four-tier background-first routing: L1 Win32/UIA/TOM → L2 CDP v2 &amp; Office COM → L3 Isolated Seats → L4 Guarded Foreground (explicit opt-in only).</sub>
</div>

---

## Verified Real-Machine Telemetry

Measured on **Windows 11 Home (Build 26300, 2560×1440 @ 1.5x DPI)** via `tools/bg_matrix_probe.py`:

| Scenario | Verified Evidence | Foreground Unchanged | Cursor Drift | Latency |
|---|---|:---:|:---:|---:|
| **Win32 + Offline SoM + Park + `read_text`** | 13 SoM marks · `win32_wm_gettext` · `win32_bn_clicked` · DPI 144 (1.5x) | ✅ `true` | ✅ `0 px` | `360.8 ms` |
| **CDP Chrome (Shadow DOM + `iframe` + Upload)** | Penetrated Shadow/iframe · `DOM.setFileInputFiles` verified · `ΔDOM=true` | ✅ `true` | ✅ `0 px` | `1257.6 ms` |
| **`bg_worker` + Live Control Center v3 API** | AST sandbox multi-step loop · Handoff &amp; Config API | ✅ `true` | ✅ `0 px` | `9.2 ms` |

Every release passes a **16-step GitHub Actions gate** on `windows-latest`: byte-for-byte wheel checks, 105-tool snapshot validation, AST zero-hijack enforcement, full regression, official MCP SDK interop, and upgrade/rollback verification.

---

<details>
<summary><strong>Supported Clients, Manual Config, HTTP Mode, Safety Policy &amp; Source Build</strong></summary>

### One-Command Setup by Client

| Client | Command | Rollback |
|---|---|---|
| **Claude Desktop** | `icon-control setup --client claude-desktop --profile background` | `--undo` |
| **Claude Code** | `icon-control setup --client claude-code --profile background --with-skill` | `--undo` |
| **Cursor** | `icon-control setup --client cursor --profile background --with-skill` | `--undo` |
| **Antigravity** | `icon-control setup --client antigravity --profile background --with-skill` | `--undo` |
| **OpenAI Codex** | `icon-control setup --client codex --profile background --with-skill` | `--undo` |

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

### Safety &amp; Human Takeover

- **`local` policy (default):** background-first execution without blocking consent popups ([Headless Guide](docs/v1.4/HEADLESS.md)).
- **`human` policy:** scoped consent window (**Ctrl+Alt+Shift+F9**), session-bound grants, **1-second physical mouse takeover**, and **Double-ESC instant E-Stop** ([Consent Guide](docs/v1.3/CONSENT-USAGE.md)).

### Source Build, Isolated Installer &amp; Rollback

```powershell
git clone --branch v1.5.3 --depth 1 https://github.com/ngwddd/icon-control.git
cd icon-control
py -3.12 -m pip install build
py -3.12 -m build
$python312 = py -3.12 -c "import sys; print(sys.executable)"
powershell -File tools\install.ps1 -Python $python312 -Wheel .\dist\icon_control-1.5.3-py3-none-any.whl -RegisterUi

# Roll back anytime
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

<a id="简体中文"></a>

# 简体中文

<p>
  <sub>
    <a href="#readme-top">↑ Back to Top / 返回英文主篇</a> ·
    <a href="README.zh-CN.md">纯中文独立页</a> ·
    <a href="https://github.com/ngwddd/icon-control/releases/latest">下载 v1.5.3 正式版</a> ·
    <a href="docs/v1.5/RELEASE-v1.5.3.md">v1.5.3 发布说明</a> ·
    <a href="docs/v1.5/APP-MATRIX.md">应用兼容矩阵</a>
  </sub>
</p>

> **AI 在后台干活，鼠标始终归你。**  
> 绝大多数桌面 Computer-Use 工具一启动就强占你的物理鼠标和窗口焦点——AI 点一下，你就只能干等。**Icon Control 专为 Windows 10/11（家庭版与专业版均开箱即用）设计后台优先架构**，通过 **Win32 / UIA / RichEdit TOM**、**CDP v2（Shadow DOM + `iframe` + 静默上传）**、**Office COM** 与 **隔离席位（Seat）** 四级路由，实现 **零抢焦点、`0 px` 鼠标漂移** 的后台自主操作。

**纯本地、零套路。** 零云端沙箱费用、零遥测上报、零模型绑定。静态 AST 门禁强校验后台引擎**零调用** `SetCursorPos` / `SendInput` / `SetForegroundWindow`；遇到确实不支持后台的界面时诚实返回拒绝，绝不偷抢前台焦点。

## 30 秒快速上手

Windows 10 / 11 x64 · Python 3.12+，两行命令装好并自动接通你的 AI 客户端：

```powershell
# 1. 安装 Icon Control v1.5.3 正式版
pip install --upgrade https://github.com/ngwddd/icon-control/releases/download/v1.5.3/icon_control-1.5.3-py3-none-any.whl

# 2. 一键写入 MCP 配置 + 注入精简后台 SKILL.md（随时支持 --undo 回滚）
# 可选客户端：claude-desktop | claude-code | cursor | antigravity | codex
icon-control setup --client claude-code --profile background --with-skill
```

启动可视化后台控制台，或运行本机 L1–L4 能力体检与更新检查：

```powershell
icon-control dashboard      # 打开本地实时控制中心（127.0.0.1）
python doctor.py --fix      # 诊断 L1–L4 能力矩阵并清理僵尸锁/急停
icon-control upgrade        # 对比 GitHub 最新正式版与 SHA256SUMS
```

<table dir="ltr">
<tr>
  <td width="33%" align="center" valign="top">
    <strong>推荐全能后台档</strong><br/>
    <code>background</code> · <strong>25 工具</strong>
    <p>覆盖 Win32/UIA/SoM、CDP v2、Office COM、<code>bg_worker</code>、控制台与席位。</p>
    <code>--profile background</code>
  </td>
  <td width="33%" align="center" valign="top">
    <strong>极致轻量化档</strong><br/>
    <code>minimal</code> · <strong>12 工具</strong>
    <p>上下文负担最低 —— 最高节省 <strong>~85%</strong> 工具 Schema Token。</p>
    <code>--profile minimal</code>
  </td>
  <td width="33%" align="center" valign="top">
    <strong>纯网页后台档</strong><br/>
    <code>browser</code> · <strong>8 工具</strong>
    <p>持久登录 Chromium、Shadow DOM、<code>iframe</code>、静默上传与下载目录管理。</p>
    <code>--profile browser</code>
  </td>
</tr>
</table>

<sub>需要受约束前台控制、页面条件宏、模板匹配、布局记忆或数据采集？使用 <code>--profile full</code> 解锁全部 <strong>105 工具</strong>（严格零膨胀）。</sub>

## 真实工作流能帮你做什么？

<table>
<tr><td width="28%"><b>网页静默文件上传</b></td><td>递归穿透开放 <strong>Shadow DOM</strong> 与同源 <code>iframe</code>，直走 <code>DOM.setFileInputFiles</code> 注入文件 —— <strong>绝不弹出 Windows 文件选择框</strong>；支持受控 <code>downloads</code> 后台下载目录管理。</td></tr>
<tr><td><b>零焦点原生桌面操控</b></td><td><code>park</code> / <code>unpark</code> 将窗口无激活停靠离屏区（<code>SW_SHOWMINNOACTIVE</code>）保持 GPU 正常渲染；按钮走 <code>WM_COMMAND(BN_CLICKED)</code> + <code>WM_NULL</code> 同步屏障；<code>read_text</code> <strong>1 ms 级</strong>直读全文。</td></tr>
<tr><td><b>离线 SoM + 可插拔视觉大脑</b></td><td><code>bg_look(mode="som")</code> 本地融合 <strong>UIA + WinRT OCR + OpenCV 轮廓</strong>自动标号，零 API 成本；支持按 <code>mark_id</code> 精准点击，或经 <code>visual_query</code> 接入 <strong>UI-TARS / Qwen-VL / Ollama / Gemini</strong>。</td></tr>
<tr><td><b>因果变化检测与死循环刹车</b></td><td><code>verify_change=true</code> 自动比对操作前后画面或 DOM 签名；<strong>连续 3 次零变化</strong>自动触发 <code>stuck_loop_warning</code>，阻止模型原地空点死循环。</td></tr>
<tr><td><b>Office COM 直达与持久化 Worker</b></td><td>零焦点 <code>office_read</code> / <code>office_write</code> 直接读写 <strong>Excel</strong> 区域与 <strong>Word</strong> 段落；<code>bg_worker</code> 在 AST 安全沙箱内单轮执行多步闭环，大幅减少模型往返。</td></tr>
<tr><td><b>人工接管（Handoff）与隔离席位</b></td><td>遇到登录或验证码时，<code>action="handoff"</code> 自动暂停并在 Live Control Center v3 弹出醒目条，人工完成后一键恢复；<code>seat_call</code> 一键编排 Docker / WSL2 / 无头 VM / <code>CreateDesktopW</code> 隐藏桌面。</td></tr>
</table>

## 一眼看懂核心差异

| 核心维度 | **Icon Control v1.5.3** | 传统前台桌控 MCP | 云端沙箱 Computer Use |
|---|:---:|:---:|:---:|
| **零抢焦点 &amp; <code>0 px</code> 鼠标漂移** | ✅ 原生 L1–L3 后台引擎 | ❌ 强占鼠键与焦点 | ✅ 远程虚拟机 |
| **直连本机已登录软件与本地文件** | ✅ 原生 Win32 / Chrome / Office | ✅ 本地 | ❌ 需重新登录与上传 |
| **零云端费用 &amp; 100% 本地隐私** | ✅ 纯本地执行 | ✅ 纯本地 | ❌ 按时长付费 |
| **网页静默上传（不弹系统文件框）** | ✅ <code>DOM.setFileInputFiles</code> | ❌ 弹出阻塞式对话框 | ⚠️ 仅限容器内 |
| **穿透 Shadow DOM 与同源 <code>iframe</code>** | ✅ 递归深度快照与紧凑 <code>ref</code> | ❌ 盲点 / 仅像素 | ⚠️ 仅像素 |
| **离线 SoM + 可插拔视觉定位大脑** | ✅ UIA + OCR + OpenCV + VLM | ❌ 极少具备 | ✅ 绑定云端模型 |
| **因果变化检测 &amp; 3 次死循环刹车** | ✅ 内置校验与自动刹车 | ❌ 原地死循环重试 | ⚠️ 依赖 Prompt |
| **按需精简工具档位（省 Token）** | ✅ 8 / 12 / 25 / 105 四档 | ❌ 全量灌入上下文 | — |
| **实时控制中心 &amp; 人工接管（Handoff）** | ✅ 本地可视化 UI + 暂停/急停 | ❌ 仅终端日志 | ⚠️ 厂商网页端 |

## 真机实测数据

在 **Windows 11 家庭版（Build 26300，2560×1440 @ 1.5x DPI）** 通过 `tools/bg_matrix_probe.py` 实测：

| 实测场景 | 核心验证证据 | 前台焦点不变 | 物理光标漂移 | 总耗时 |
|---|---|:---:|:---:|---:|
| **Win32 + 离线 SoM + 停靠 + `read_text`** | 13 枚 SoM 标号 · `win32_wm_gettext` · `win32_bn_clicked` · DPI 144 (1.5x) | ✅ `true` | ✅ `0 px` | `360.8 ms` |
| **CDP Chrome（Shadow DOM + `iframe` + 上传）** | 穿透 Shadow/iframe · `DOM.setFileInputFiles` 回读通过 · `ΔDOM=true` | ✅ `true` | ✅ `0 px` | `1257.6 ms` |
| **`bg_worker` + Live Control Center v3 API** | AST 安全沙箱多步闭环 · Handoff 与配置生成接口 | ✅ `true` | ✅ `0 px` | `9.2 ms` |

<details>
<summary><strong>更多文档、安全说明与升级排查</strong></summary>

- **发布与矩阵：** [v1.5.3 发布说明](docs/v1.5/RELEASE-v1.5.3.md) · [更新日志](CHANGELOG.md) · [应用兼容矩阵](docs/v1.5/APP-MATRIX.md)
- **安全与权限：** [无授权模式（`local`）](docs/v1.4/HEADLESS.md) · [人工授权与接管（`human`）](docs/v1.3/CONSENT-USAGE.md)
- **技能与清单：** [内置桌面操作技能](skill/desktop-operator/SKILL.md) · [完整 105 工具清单](_patched/tool_manifest.json) · [第三方声明](THIRD_PARTY_NOTICES.md)
- **升级后仍看到旧工具？** 重启正在运行的 MCP 工作进程并刷新客户端 `tools/list`，读取 `control_status.runtime_contract` 核对 `server_version`、`tool_count` 与 `tools_sha256`。

</details>

---

## Contributing &amp; License

Issues, real-world app compatibility reports, and PRs are welcome! See [APP-MATRIX.md](docs/v1.5/APP-MATRIX.md) to share how Icon Control behaves with your favorite Windows apps.

Released under the [MIT License](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for upstream attributions.

<div align="center">

<br/>

**If Icon Control keeps your mouse free while AI handles the busywork, please give it a ⭐ Star!**  
**如果 Icon Control 帮你实现了“AI 在后台干活、前台鼠标完全归你”，欢迎点一颗 ⭐ Star 支持！**

<p>
  <a href="https://github.com/ngwddd/icon-control/stargazers"><img src="https://img.shields.io/github/stars/ngwddd/icon-control?style=social" alt="Star on GitHub"></a>
</p>

<sub><a href="#readme-top">↑ Back to top</a></sub>

</div>
