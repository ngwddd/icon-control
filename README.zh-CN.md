<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="Icon Control — Windows 后台无焦点电脑操控 MCP" src="docs/assets/hero-dark.svg" width="100%">
</picture>

<br/>

<p>
  <a href="README.md"><strong>English / 双语主页</strong></a> ·
  <strong>简体中文</strong> ·
  <a href="https://github.com/ngwddd/icon-control/releases/latest">下载 v1.5.3 正式版</a> ·
  <a href="CHANGELOG.md">更新日志</a> ·
  <a href="docs/v1.5/APP-MATRIX.md">应用兼容矩阵</a>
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

## 为什么选择 Icon Control？

绝大多数桌面 Computer-Use 工具一启动就强行接管你的物理鼠标和窗口焦点——AI 在干活，你只能干瞪眼等它点完。

**Icon Control 是面向 Windows 10/11（家庭版与专业版均开箱即用）的后台优先 Computer Use MCP 服务端。** 它通过 **Win32 / UIA / RichEdit TOM**、**CDP v2（Shadow DOM + iframe + 静默文件上传）**、**Office COM** 与 **隔离席位（Seat）** 四级路由，让 AI 在后台完成阅读、点击、输入、上传文件与多步闭环——**零抢焦点、零鼠标漂移，你的前台工作区 100% 不被打扰。**

### 核心能力对比

| 核心维度 | **Icon Control v1.5.3** | 传统前台桌控 MCP | 云端沙箱 Computer Use |
|---|:---:|:---:|:---:|
| **零抢焦点 & 零鼠标漂移** | ✅ 原生 L1–L3 真后台引擎 | ❌ 强占前台鼠键 | ✅ 远程虚拟机 |
| **直连本机已登录软件与本地文件** | ✅ 原生客户端、Chrome、Excel/Word | ✅ 本地 | ❌ 需重新登录与上传 |
| **零云端费用与 100% 本地隐私** | ✅ 纯本地执行 | ✅ 纯本地 | ❌ 按时长付费 |
| **网页静默文件上传（不弹系统文件框）** | ✅ `DOM.setFileInputFiles` | ❌ 弹出阻塞式系统弹窗 | ⚠️ 仅限容器内 |
| **穿透 Shadow DOM 与同源 `iframe`** | ✅ 递归深度快照 + 紧凑 `ref` | ❌ 盲点 / 仅像素 | ⚠️ 仅像素 |
| **离线 SoM 标号 + 可插拔视觉大脑** | ✅ UIA + OCR + OpenCV + Gemini / OpenAI-VL | ❌ 极少具备 | ✅ 绑定官方模型 |
| **动作因果检测与 3 次死循环刹车** | ✅ `verify_change` + `stuck_loop_warning` | ❌ 原地空点死循环 | ⚠️ 依赖 Prompt |
| **按需裁剪工具档位（省 Token）** | ✅ `minimal`（12 工具）最高省 ~85% Token | ❌ 全量灌入上下文 | — |
| **内置实时控制台与人工接管（Handoff）** | ✅ 本地可视化控制台 + 暂停 / 急停 / 交接 | ❌ 仅终端日志 | ⚠️ 厂商网页端 |

---

## 实时控制中心 Live Control Center v3

仅监听 `127.0.0.1`（Bearer Token 鉴权），实时展示任意后台窗口画面与虚拟 AI 光标，支持一键 **暂停/恢复**、**紧急急停**、**人工接管确认**、**EN / 中文切换**、**亮暗主题切换**、客户端 MCP 配置生成与 30 步动作时间线。

<div align="center">
  <img src="docs/assets/dashboard-preview.png" alt="Icon Control v1.5.3 实时后台控制中心" width="96%">
</div>

---

## 四级后台优先路由架构

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.svg">
  <img alt="Icon Control 四级后台优先架构图" src="docs/assets/architecture-dark.svg" width="100%">
</picture>
</div>

---

## 30 秒极速上手

> **环境要求：** Windows 10 / 11 x64 · Python 3.12+

```powershell
# 1. 安装 v1.5.3 正式版
pip install --upgrade https://github.com/ngwddd/icon-control/releases/download/v1.5.3/icon_control-1.5.3-py3-none-any.whl

# 2. 一键写入 MCP 客户端配置并注入精简后台 SKILL.md（支持 --undo 回滚）
# 可选客户端：claude-desktop | claude-code | cursor | antigravity | codex
icon-control setup --client claude-code --profile background --with-skill

# 3. 启动实时控制台 / 体检修复 / 检查更新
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

---

## 相关文档

- [v1.5.3 发布说明](docs/v1.5/RELEASE-v1.5.3.md) · [更新日志](CHANGELOG.md) · [应用兼容矩阵](docs/v1.5/APP-MATRIX.md)
- [无授权模式说明](docs/v1.4/HEADLESS.md) · [人工授权与接管说明](docs/v1.3/CONSENT-USAGE.md)
- [内置桌面操作技能](skill/desktop-operator/SKILL.md) · [完整工具清单](_patched/tool_manifest.json)
- [第三方声明](THIRD_PARTY_NOTICES.md) · [MIT 许可证](LICENSE)

---

<div align="center">

**如果 Icon Control 帮你实现了“AI 在后台干活、前台鼠标完全归你”，欢迎点一颗 ⭐ Star 支持！**

</div>
