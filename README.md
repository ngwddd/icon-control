# Icon Control

Windows 桌面控制 MCP：支持**后台无焦点自主运行**与受约束前台桌面控制，让 AI 通过离屏截图、UI Automation、RichEdit TOM、CDP、持久化代码 Worker、隔离席位代理及 OCR/宏操作桌面与网页。

**v1.5.3 Stable** · **105 个 Windows 桌面与后台工具（支持 minimal / background / browser 精简档位）** · **13 个独立浏览器工具** · **MIT**

> v1.5.3 聚焦通用 Computer Use 插件的实战极限打磨：**Tool Profiles 工具精简档位（最高省 85% 上下文 Token）**、**动作因果变化检测与死循环刹车**、**CDP 后台静默文件上传（不弹系统文件框）与下载管理**、**后台离屏停靠（`park`/`unpark`）+ 黑帧自救 + Per-Monitor DPI**、**1 ms 原生读全文与编辑消息**，以及 **`setup --with-skill` 一键技能注入、`doctor --fix` 与 `upgrade` 版本检查**。详情见 [v1.5.3 发布说明](docs/v1.5/RELEASE-v1.5.3.md)。

[下载正式版](https://github.com/ngwddd/icon-control/releases/latest) · [更新日志](CHANGELOG.md) · [v1.5.3 发布说明](docs/v1.5/RELEASE-v1.5.3.md) · [应用兼容矩阵](docs/v1.5/APP-MATRIX.md) · [无授权模式说明](docs/v1.4/HEADLESS.md)

## v1.5.3 更新（通用插件终极打磨版）

- **工具档位预设（`ICON_CONTROL_PROFILE`）**：新增 `minimal`（12 工具，省 ~85% schema Token）、`background`（25 工具）、`browser`（8 工具）和 `full`（105 工具），支持 `icon-control setup --profile minimal --with-skill`。
- **动作因果检测与死循环刹车**：`bg_act` 与 `cdp_act` 新增 `verify_change=true`，动作前后自动比对画面或 DOM 签名，连续 3 次零变化时主动输出 `stuck_loop_warning` 引导模型切换策略。
- **CDP 后台静默上传与下载管理**：`cdp_act` 新增 `upload_file`（走 `DOM.setFileInputFiles`，穿透 Shadow DOM/iframe 且完全不弹 Windows 文件对话框）与 `downloads`（受控下载目录配置与文件列举）。
- **离屏停靠、黑帧自救、Per-Monitor DPI 与 1 ms 读全文**：`bg_act` 新增 `park`/`unpark`（无激活停靠离屏区保持 GPU 正常渲染）、`read_text`（TOM / `WM_GETTEXT` / UIA 极速读全文）和 `select_all`/`undo`/`clear`/`copy`/`paste`；`bg_capture` 增强黑帧刷新重试与每窗口 DPI 报告。
- **即插即用生态体验**：`icon-control setup --with-skill` 自动为 Claude Code / Codex / Cursor / Antigravity 写入精简后台技能指南；新增 `doctor.py --fix` 一键修复僵尸锁与本地急停，以及 `icon-control upgrade` 版本与哈希检查。

## v1.5.2 更新（视觉定位大脑、现代 Web/办公穿透与零门槛控制中心）

- **离线 Set-of-Mark（SoM）+ 可插拔视觉定位大脑**：`bg_look(mode="som")` 自动融合 UIA + OCR + OpenCV 轮廓为后台窗口打数字标号，`bg_act` 新增 `mark_id` 与 `visual_query`（支持 OpenAI 兼容端点如 UI-TARS/Qwen-VL/Ollama 及 Google Gemini 原生视觉定位）。
- **CDP v2 深度穿透与人机协作交接**：`cdp_act` 支持递归穿透开放 **Shadow DOM 与同源 iframe**、新增紧凑无障碍引用快照 `action="snapshot"`（`ref="e1"` 直接点击/输入）及人工登录/验证码交接 `action="handoff"`。
- **Office 无焦点 COM 直达通道**：`bg_act(action="office_read"|"office_write")` 支持 Excel 工作表/单元格区域与 Word 文档段落零焦点、零鼠标读写。
- **一键控制中心 & 客户端自动配置**：新增 `icon-control dashboard`（Live Preview v3：含急停/暂停、人工交接确认、一键后台浏览器、全客户端配置复制）与 `icon-control setup --client claude-desktop|claude-code|cursor|antigravity|codex`（自动备份、幂等写入、`--undo` 回滚）。
- **一键隔离舱编排**：新增 `icon-control seat --seat-action up|down|status|list` 与 `seat_call(action="save"|"list"|"auto_up"|"auto_down"|"drivers")`，支持命名 VM 配置库（`seats.json`）、Docker 与 WSL2 自动探测编排。

## v1.5.1 更新（无缝体验与实战穿透版）

- **老工具透明后台路由**：本地模式（`ICON_CONTROL_POLICY=local` + `auto`/`bg_window`）下，`ui_click`、`ui_invoke`、`ui_set_text`、`type_verified` 和 `screenshot_window` 带目标 `hwnd` 调用时自动优先走 L1 无焦点后台通道，零鼠标移动、零焦点抢占。
- **CDP 一键后台持久浏览器与网页原语补齐**：`cdp_act` 新增 `launch`（独立持久化 Profile 后台拉起 Chrome/Edge，登录态可复用）、`discover`（自动扫描本地调试端口）、`scroll`、`wait_for`、`new_tab` / `close_tab`。
- **低成本后台观测（`bg_look`）与原生卫士加载器**：按 `精简 UIA 树 → WinRT OCR → 离屏截图` 自动挑最省 Token 的有效视图；自动检测并挂载可选 `native/focus_guard_x64.dll` 线程级 `WH_CBT` 卫士（未编译时优雅回退纯 Python No-Raise）。
- **Live Preview v2 后台控制台**：顶部新增一键 **Pause / Resume** 暂停门禁（带 Bearer Token 校验，实时拦截 `bg_act`/`cdp_act`/`bg_worker`）与最近 30 条动作时间线。
- **体检修复与应用矩阵实测**：修复 `doctor.py` 工具注册检查误报，并新增 `tools/bg_matrix_probe.py` 真机矩阵探针。

## v1.5.0 更新（后台自主运行正式版）

- **L1 无焦点窗口引擎（`bg_capture` / `bg_act`）**：基于 `PrintWindow(PW_RENDERFULLCONTENT)` 离屏抓图 + **UIA Pattern → RichEdit TOM → Win32 客户区消息** 分级直达 + No-Raise 焦点复原 + 跨进程窗口锁，Windows 家庭版/专业版均开箱即用，不支持的表面诚实返回 `background_unavailable`。
- **L2 零依赖 CDP 后台直连（`cdp_act`）+ 持久化执行 Worker（`bg_worker`）**：后台静默接管 Chrome/Edge/Electron 页面；支持 AST 安全沙箱内的单轮多步闭环执行，大幅减少模型往返。
- **L3 隔离席位代理（`seat_call` / `icon-control seat-agent`）**：一键桥接 Docker/WSL2、无头 Windows VM 或 Pro 版独立子会话，附带 `tools/sandbox/` 模板与 `CreateDesktopW` 隐藏桌面承载。
- **通用只读实时旁观器（`bg_preview`）**：仅监听 `127.0.0.1` + Bearer Token，实时展示任意后台画面、AI 虚拟光标与操作 `intent`。
- **静态安全门禁与环境体检**：AST 测试强校验后台引擎零调用 `SetCursorPos`/`SendInput`/`SetForegroundWindow`；`doctor.py` 自动诊断本机 Windows 版本与 L1–L4 能力矩阵。

独立浏览器继续支持控件引用、截图坐标和可选的实时旁观，见 [v1.4.6 发布说明](docs/v1.4/RELEASE-v1.4.6.md)。

## v1.4.5 更新

- 发布 Tag、源码版本、运行包版本和构建来源必须一致；正式标签禁止预发布包。
- 鼠标按钮使用严格枚举，非法值在发送输入前返回 invalid_argument。

- UIA/OCR/模板点击共用受约束执行路径，异常不重发无约束点击。
- 默认 UIA 窗口先绑定再查找；OCR index 省略和显式 0 保持不同语义。
- 模板消失等待超时返回 timeout/inconclusive，不报告 absent。
- 新增兼容字段 outcome，区分已执行未验证、拒绝、失败、取消和已验证结果。
- 提供本地客户端配置生成、可选安装哈希校验及同机任务基准框架。

本候选版只交付代码，未运行测试、构建或真机验收。下方正式版下载仍指向 Stable。
RC 从候选分支源码构建，包版本为 1.4.5rc1。验证步骤见
[验收交接](docs/v1.4/ACCEPTANCE-v1.4.5.md)，基准适配方式见
[任务框架](tools/bench/scenarios/README.md)。

已安装版本的解释器可运行下列命令，输出可复制到客户端的 stdio JSON；不写授权或急停状态：

```powershell
icon-control config
icon-control config --policy human
```

## v1.4.4 更新

- **坐标越界有话说**：`click`/`double_click`/`drag` 在屏幕外的点会报出具体坐标和屏幕范围，并提示改用 `frame_id`。
- **OCR 坐标带归属**：`find_text` 的每条命中带 `onscreen`，返回体带 `screen`（虚拟桌面矩形）；窗口挂到屏幕外时能立刻发现。
- **`click_text` 返回候选**：`candidates` + `chosen_index` + `ratio`；排序加入 `slack`，标题不再压过按钮；屏幕外目标直接拒绝（`offscreen_target`）。
- **新增 `focus_window`**：还原 → 置顶 → 抢前台 → **回读确认**，被前台锁挡住时告诉你下一步该做什么。
- **`screenshot_window` 标注裁剪**：`clipped_by_screen` / `visible_rect` / `offscreen_px`。
- **控制权拒绝保留原因**：`permission_denied` + 原始原因 + `hint`（先 `control_claim`）。

## v1.4.3 更新

- **查询更准更省**：`ui_find` 支持 `control_type` / `automation_id` / `enabled` 条件，边走边匹配，够数即停；返回 `visited` / `truncated` / `truncated_reason` 说明结果边界。
- **跳过身份读取**：`ui_tree(with_ids=false)` 省掉每个控件一次 `AutomationId` 跨进程调用。
- **局部模板重定位**：`match_template(previous=[x,y], radius=160)` 在上次位置附近找，返回 `moved_by`；分数不足或两处相似时**拒绝给坐标**。
- **三态验证**：`execute_verified(expect={"kind":"absent"})` 只在"跑完且无读取错误"时报 `verified_absent`，被预算或深度截断时报 `executed_unverified`。

## 主要能力

| 类别 | 入口示例 | 用途 |
|---|---|---|
| 屏幕观察 | `screenshot`、`screen_state`、`wait_for_change` | 截图、判断画面变化 |
| 鼠标键盘 | `click`、`mouse_move`、`scroll`、`type`、`key_press` | 定点操作、滚动、文字与快捷键 |
| 原生控件 | `ui_tree`、`ui_find`、`ui_click`、`ui_invoke`、`ui_set_text` | 读取和操作 UIA 可访问控件 |
| OCR 与视觉 | `ocr_read`、`find_text`、`click_text`、`match_template` | 自绘界面文字和模板定位 |
| 组合执行 | `batch`、`run_script`、`macro_run`、`track` | 批处理、脚本和可复用流程 |
| 验证 | `verify_flow`、`sample_stable`、`diff_baseline` | 文字、模板、文件及画面状态判断 |
| 授权与控制 | `control_status`、`control_claim` | 查看实际调用者、控制权和拒绝原因 |
| 记忆与数据 | `layout_mem`、`anchor_mem`、`dataset_status` | 保存定位资产和管理采集数据 |

完整工具名称见 [工具清单](_patched/tool_manifest.json)，参数以当前连接的 MCP `tools/list` 为准。`guarded_click` 是宏步骤，不是额外的 MCP 工具。

## 安装

面向 Windows 10/11 x64，推荐使用标准 CPython 3.12，包含 Tk 与 `pythonw.exe`。项目声明 Python 3.12+；其他解释器和系统组合需自行确认兼容性。

### 安装正式发布包

先取得与发布版本对应的安装脚本及依赖约束，再下载 wheel：

```powershell
git clone --branch v1.4.5 --depth 1 https://github.com/ngwddd/icon-control.git
cd icon-control

New-Item -ItemType Directory -Path dist -Force | Out-Null
Invoke-WebRequest -Uri "https://github.com/ngwddd/icon-control/releases/download/v1.4.5/icon_control-1.4.5-py3-none-any.whl" -OutFile ".\dist\icon_control-1.4.5-py3-none-any.whl"

# 需要已安装 Python 3.12 及 Windows Python Launcher。
$python312 = py -3.12 -c "import sys; print(sys.executable)"
powershell -File tools\install.ps1 -Python $python312 -Wheel .\dist\icon_control-1.4.5-py3-none-any.whl -RegisterUi
```

默认安装目录为 `%LOCALAPPDATA%\IconControl`。安装器使用独立环境，通过 `current` 目录联接切换版本；软件升级不会沿用旧授权。

### 从源码打包

在需要构建的源码版本中执行：

```powershell
py -3.12 -m pip install build
py -3.12 -m build
```

然后将生成的 wheel 传给 `tools\install.ps1 -Wheel`。构建包包含源码来源信息；未知来源会显示为不可用，不会假定它就是 GitHub 最新提交。

### 回滚

```powershell
powershell -File tools\install.ps1 -Rollback
```

回滚后重启 MCP、授权桥和原生授权宿主，再由用户重新批准会话。回滚恢复软件环境，不恢复旧授权。

## 连接 MCP 客户端

### stdio

在客户端的 MCP 配置中使用安装环境的 Python。下面的用户名占位符需要替换为真实路径；不要假定客户端会展开 `%LOCALAPPDATA%`：

```json
{
  "mcpServers": {
    "icon-control": {
      "command": "C:\\Users\\<Windows用户名>\\AppData\\Local\\IconControl\\current\\Scripts\\python.exe",
      "args": ["-m", "computer_mcp.launcher", "stdio"]
    }
  }
}
```

自定义安装目录时，修改 `command` 并设置 `ICON_CONTROL_HOME` 指向实际数据目录。

### HTTP

也支持带 Bearer 认证的官方 Streamable HTTP，默认仅监听本机，端点为 `/mcp`：

```powershell
& "$env:LOCALAPPDATA\IconControl\current\Scripts\python.exe" -m computer_mcp.launcher http --host 127.0.0.1 --port 8000
```

不同客户端应使用独立凭据，通过 `client-add --client-name <名称>` 创建。该命令返回本机凭据文件路径，不授予桌面权限。旧 `/sse` 接口不再提供。

## 授权与用户接管

以下授权窗口、托盘、热键和人工范围说明适用于 ICON_CONTROL_POLICY=human；默认 local 策略行为见 [Headless 说明](docs/v1.4/HEADLESS.md)。

热键 **Ctrl+Alt+Shift+F9** 或托盘图标打开原生授权窗口。DSH 胶囊保留为原生授权入口，不能替代用户在原生界面的批准。

- 常用范围为 `screen_read`、`input`、`text_entry`；剪贴板、文件操作、窗口关闭与进程启动等需要相应的独立能力。
- 许可绑定实际 Agent 会话和批准的应用进程身份；同一工作区的新会话也不会自动继承。
- `screen_read` 涉及屏幕读取；输入操作还会核对目标应用。窗口或进程身份变化时需要重新确认。
- **物理鼠标持续移动满 1 秒**触发接管；物理点击、滚轮或键盘输入立即触发接管。
- **双 ESC** 急停；撤销、接管和急停会阻断剩余动作，并清理本进程持有的输入。
- 通信失败显示状态未知，不能把本地按钮变绿当作后端已授权。

具体行为见 [授权使用说明](docs/v1.3/CONSENT-USAGE.md)。

## 常见调用

以下 JSON 是 MCP 工具的参数，需分别交给对应工具。

### 定点点击：`click`

```json
{"x": 320, "y": 450, "button": "left"}
```

`x`、`y` 必须同时提供，表示物理屏幕坐标。不提供时点击当前光标位置。定点点击会复核落点进程；页面是否切换仍需后置观察。

### 指定区域滚动：`scroll`

```json
{"x": 900, "y": 600, "dy": -3, "dx": 0}
```

`dy > 0` 向上，`dy < 0` 向下；`dx > 0` 向右。每轴为 `[-100, 100]` 内的整数滚轮步数，不能同时为零。省略成对的 `x/y` 时在当前指针处滚动。

### 文字输入：`type`

```json
{"text": "中文与直引号 \"example\"，以及表情 😀"}
```

结果中的 `injected_characters`、`text_integrity` 说明提交的事件及工具收到的文本；它们不能证明目标应用已逐字接收。`executed_unverified` 表示操作已执行但应用结果未核实，发送前应核对未发送草稿及标点。

### 页面条件宏：`macro_run`

```json
{
  "name": "wechat_moments_guarded",
  "params": {
    "target_hwnd": 123456,
    "main_query": "当前主界面可确认的文字",
    "moments_content_query": "当前朋友圈内容区可确认的文字"
  }
}
```

示例中的 HWND 和页面文字必须替换为当前观察到的值。宏要求前后均有正向文字或模板特征；历史坐标仅作候选。缺参、空值、遮挡或页面条件失败时停止，不自动重复点击。详见 [微信操作参考](skill/desktop-operator/references/wechat.md)。

## 升级后仍看到旧工具？

重启实际 MCP 工作进程并刷新客户端 `tools/list`。目录联接切换不会替换进程已经加载的 Python 模块。

读取 **当前 MCP 连接**返回的 `control_status.runtime_contract`：

| 字段 | 含义 |
|---|---|
| `server_version` | 实际服务端版本 |
| `tools_sha256` | 当前可见工具定义的指纹 |
| `tool_count` | 当前可见工具数，可能受允许/禁止名单影响 |
| `click_input_schema` | 当前服务端的坐标点击参数 |
| `source_commit` / `source_dirty` | 包内构建来源；没有元数据时为 `null` |

另一个终端运行的 `icon-control check` 只说明那个解释器的安装情况，不能证明 DSH 使用的是同一进程。服务端可以提供诊断，但不能强制所有客户端丢弃旧缓存。

## 开发与验证资料

- [更新日志](CHANGELOG.md)：版本修改记录。
- [桌面操作技能](skill/desktop-operator/SKILL.md)：观察、执行、页面确认与收尾约定。
- [v1.4.5 验收交接](docs/v1.4/ACCEPTANCE-v1.4.5.md)：候选版验证范围和待执行项目。
- [桌面反馈交接](docs/v1.3/DESKTOP-FEEDBACK-HANDOFF.md)：v1.3.8 修改范围及验证归属。
- [第三方声明](THIRD_PARTY_NOTICES.md) 与 [许可证](LICENSE)。

自动化回归、输入事件提交和真实桌面任务验收是不同层次。具体结论应对应源码提交及其证据，不以历史性能数字或工具返回的 `success` 替代应用状态核对。

## 仓库结构

```text
_patched/                 computer_mcp 包源码、执行权限和工具实现
  zones/                  七个工具分区及分发
  tool_manifest.json      安装与协议代码共用的工具名称清单
  runtime_contract.py     运行版本与工具定义诊断
plugin/                   DSH 授权入口
macros/                   可复用宏与页面条件点击示例
recipes/                  应用经验、历史坐标与页面约定
skill/desktop-operator/   桌面操作技能与应用参考
programs/                 指令流示例
tools/                    安装、回滚、构建及验证辅助脚本
tests/                    回归用例
docs/                     发布说明、设计和验收资料
```

Icon Control 使用 `computer-mcp` 的 MIT 源码，并以完整 Python 包交付；不再通过覆盖宿主 `site-packages` 安装。依赖及归属见第三方声明。

