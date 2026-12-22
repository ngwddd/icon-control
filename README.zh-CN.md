<div align="center">

<a id="readme-top"></a>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="Icon Control — Windows 后台无焦点电脑操控 MCP" src="docs/assets/hero-dark.svg" width="100%">
</picture>

<br/>

<h1>Icon Control</h1>

<p>
  <strong>AI 在后台干活，鼠标始终归你。</strong><br/>
  面向 Windows 10/11 的后台无焦点 Computer Use MCP —— 零抢焦点、<code>0 px</code> 鼠标漂移，在后台静默点击、输入、上传文件与操控桌面。
</p>

<p>
  <a href="https://github.com/ngwddd/icon-control/releases/latest"><img src="https://img.shields.io/badge/release-v1.5.3-0ea5e9?style=flat-square&logo=github" alt="Release v1.5.3"></a>
  <a href="https://github.com/ngwddd/icon-control/actions"><img src="https://img.shields.io/badge/CI%20gate-16%20passing-10b981?style=flat-square&logo=githubactions&logoColor=white" alt="CI Gate 16 Passing"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%2F%2011%20(%E5%AE%B6%E5%BA%AD%E7%89%88%20%26%20%E4%B8%93%E4%B8%9A%E7%89%88)-0284c7?style=flat-square&logo=windows11&logoColor=white" alt="Windows 10/11">
  <img src="https://img.shields.io/badge/python-3.12%2B-4f46e5?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-334155?style=flat-square" alt="MIT License"></a>
</p>

<p>
  <sub>
    <a href="README.md">English / 中英双语主页</a> ·
    <strong>简体中文</strong> ·
    <a href="docs/v1.5/RELEASE-v1.5.3.md">v1.5.3 发布说明</a> ·
    <a href="docs/v1.5/APP-MATRIX.md">应用兼容矩阵</a> ·
    <a href="CHANGELOG.md">更新日志</a>
  </sub>
</p>

<p>
  <a href="#30-秒快速上手"><img src="https://img.shields.io/badge/30%E7%A7%92%E5%BF%AB%E9%80%9F%E4%B8%8A%E6%89%8B-0ea5e9?style=for-the-badge" height="36" alt="30秒快速上手"></a>&nbsp;
  <a href="https://github.com/ngwddd/icon-control/releases/latest"><img src="https://img.shields.io/badge/%E4%B8%8B%E8%BD%BD%20v1.5.3-4f46e5?style=for-the-badge&logo=github&logoColor=white" height="36" alt="下载 v1.5.3"></a>&nbsp;
  <a href="#实时后台控制中心"><img src="https://img.shields.io/badge/%E5%AE%9E%E6%97%B6%E6%8E%A7%E5%88%B6%E4%B8%AD%E5%BF%83-0f172a?style=for-the-badge" height="36" alt="实时控制中心"></a>
</p>

</div>

---

绝大多数桌面 Computer-Use 工具一启动就强占你的物理鼠标和窗口焦点——AI 点一下，你就只能干等。**Icon Control 彻底反转了这一体验**：通过 **Win32 / UIA / RichEdit TOM**、**CDP v2（Shadow DOM + `iframe` + 静默文件上传）**、**Office COM** 与 **隔离席位（Seat）** 四级路由，让 AI 在后台完成真实桌面与网页任务，你的前台写代码、开会、看文档 100% 不受干扰。

**纯本地、零套路。** Windows 10/11 家庭版与专业版均开箱即用；零云端沙箱费用、零遥测上报、零模型绑定。静态 AST 门禁强校验后台引擎**零调用** `SetCursorPos` / `SendInput` / `SetForegroundWindow`；遇到确实不支持后台的界面时诚实拒绝，绝不偷抢鼠标。

## 30 秒快速上手

Windows 10 / 11 x64 · Python 3.12+，两行命令装好并接通你的 AI 客户端：

```powershell
# 1. 安装 Icon Control v1.5.3 正式版
pip install --upgrade https://github.com/ngwddd/icon-control/releases/download/v1.5.3/icon_control-1.5.3-py3-none-any.whl

# 2. 一键写入 MCP 配置 + 注入精简后台 SKILL.md（随时支持 --undo 回滚）
# 可选客户端：claude-desktop | claude-code | cursor | antigravity | codex
icon-control setup --client claude-code --profile background --with-skill
```

启动可视化后台控制台，或执行本机 L1–L4 能力诊断与更新检查：

```powershell
icon-control dashboard      # 打开本地实时控制中心（127.0.0.1）
python doctor.py --fix      # 诊断 L1–L4 能力矩阵并清理僵尸锁/急停
icon-control upgrade        # 对比 GitHub 最新正式版与 SHA256SUMS
```

> [!TIP]
> **通过 `ICON_CONTROL_PROFILE` 按需裁剪工具面** —— 更少 Schema 意味着模型选工具更快、上下文 Token 最高节省 **85%**。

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

---

## 实时后台控制中心

<div align="center">
  <img src="docs/assets/dashboard-preview.png" alt="Icon Control v1.5.3 实时后台控制中心，展示离线 SoM 标号、静默文件上传、虚拟 AI 光标与动作时间线" width="96%">
  <br/>
  <sub>Live Control Center v3（<code>127.0.0.1</code> · Bearer Token 鉴权）：实时后台画面、动态虚拟 AI 光标、一键 <strong>暂停 / 急停</strong>、<strong>人工接管（Handoff）</strong>、<strong>EN / 中文</strong> 与暗亮主题切换、30 步时间线。</sub>
</div>

<br/>

<table>
<tr><td width="28%"><b>网页静默文件上传</b></td><td>递归穿透开放 <strong>Shadow DOM</strong> 与同源 <code>iframe</code>，直走 <code>DOM.setFileInputFiles</code> 注入文件 —— <strong>绝不弹出 Windows 文件选择框</strong>；支持受控 <code>downloads</code> 后台下载目录管理。</td></tr>
<tr><td><b>零焦点原生桌面操控</b></td><td><code>park</code> / <code>unpark</code> 将窗口无激活停靠离屏区（<code>SW_SHOWMINNOACTIVE</code>）保持 GPU 正常渲染；按钮走 <code>WM_COMMAND(BN_CLICKED)</code> + <code>WM_NULL</code> 同步屏障；<code>read_text</code> <strong>1 ms 级</strong>直读全文。</td></tr>
<tr><td><b>离线 SoM + 可插拔视觉大脑</b></td><td><code>bg_look(mode="som")</code> 本地融合 <strong>UIA + WinRT OCR + OpenCV 轮廓</strong>自动标号，零 API 成本；支持按 <code>mark_id</code> 精准点击，或经 <code>visual_query</code> 接入 <strong>UI-TARS / Qwen-VL / Ollama / Gemini</strong>。</td></tr>
<tr><td><b>因果变化检测与死循环刹车</b></td><td><code>verify_change=true</code> 自动比对操作前后画面或 DOM 签名；<strong>连续 3 次零变化</strong>自动触发 <code>stuck_loop_warning</code>，阻止模型原地空点死循环。</td></tr>
<tr><td><b>Office COM 直达与持久化 Worker</b></td><td>零焦点 <code>office_read</code> / <code>office_write</code> 直接读写 <strong>Excel</strong> 区域与 <strong>Word</strong> 段落；<code>bg_worker</code> 在 AST 安全沙箱内单轮执行多步闭环，大幅减少模型往返。</td></tr>
<tr><td><b>人工接管（Handoff）与隔离席位</b></td><td>遇到登录或验证码时，<code>action="handoff"</code> 自动暂停并在控制台弹出醒目条，人工完成后一键恢复；<code>seat_call</code> 一键编排 Docker / WSL2 / 无头 VM / <code>CreateDesktopW</code> 隐藏桌面。</td></tr>
</table>

---

## 核心能力对比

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

---

## 四级后台优先路由架构

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.svg">
  <img alt="Icon Control 四级后台优先架构图" src="docs/assets/architecture-dark.svg" width="100%">
</picture>
<br/>
<sub>四级后台优先路由：L1 Win32/UIA/TOM → L2 CDP v2 &amp; Office COM → L3 隔离席位 → L4 受约束前台（仅显式允许时回退）。</sub>
</div>

---

## 真机实测数据

在 **Windows 11 家庭版（Build 26300，2560×1440 @ 1.5x DPI）** 运行 `tools/bg_matrix_probe.py` 实测结果：

| 实测场景 | 核心验证证据 | 前台焦点不变 | 物理光标漂移 | 总耗时 |
|---|---|:---:|:---:|---:|
| **Win32 + 离线 SoM + 停靠 + `read_text`** | 13 枚 SoM 标号 · `win32_wm_gettext` · `win32_bn_clicked` · DPI 144 (1.5x) | ✅ `true` | ✅ `0 px` | `360.8 ms` |
| **CDP Chrome（Shadow DOM + `iframe` + 上传）** | 穿透 Shadow/iframe · `DOM.setFileInputFiles` 回读通过 · `ΔDOM=true` | ✅ `true` | ✅ `0 px` | `1257.6 ms` |
| **`bg_worker` + Live Control Center v3 API** | AST 安全沙箱多步闭环 · Handoff 与配置生成接口 | ✅ `true` | ✅ `0 px` | `9.2 ms` |

## 相关文档

- [v1.5.3 发布说明](docs/v1.5/RELEASE-v1.5.3.md) · [更新日志](CHANGELOG.md) · [应用兼容矩阵](docs/v1.5/APP-MATRIX.md)
- [无授权模式说明](docs/v1.4/HEADLESS.md) · [人工授权与接管说明](docs/v1.3/CONSENT-USAGE.md)
- [内置桌面操作技能](skill/desktop-operator/SKILL.md) · [完整 105 工具清单](_patched/tool_manifest.json)
- [第三方声明](THIRD_PARTY_NOTICES.md) · [MIT 许可证](LICENSE)

---

<div align="center">

**如果 Icon Control 帮你实现了“AI 在后台干活、前台鼠标完全归你”，欢迎点一颗 ⭐ Star 支持！**

<p>
  <a href="https://github.com/ngwddd/icon-control/stargazers"><img src="https://img.shields.io/github/stars/ngwddd/icon-control?style=social" alt="在 GitHub 上点 Star"></a>
</p>

<sub><a href="#readme-top">↑ 回到顶部</a></sub>

</div>
