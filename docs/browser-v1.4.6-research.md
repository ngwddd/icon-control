# v1.4.6 候选调研：授权浏览器会话

记录日期：2026-12-02。阶段一。候选名称不预留发布号。

## 版本基线

GitHub 正式发布为 [v1.4.5](https://github.com/ngwddd/icon-control/releases/tag/v1.4.5)。远端 `main`、`release/v1.4.5` 和轻量标签 `v1.4.5` 同指 `9ced480f6404dbd81b591cdc51e4506eaa4b1d4c`。`VERSION`、`pyproject.toml` 和 Python 包版本均为 1.4.5。`CHANGELOG.md` 顶部沿用了 `1.4.4` 的标题，紧接着有 `v1.4.5 — Stable` 以及 RC 内容。仓库中的 `v1.4.6` 仅出现在版本校验测试用例。远端未见 1.4.6 相关标签或分支，开放 PR、问题与里程碑均为空。当前 GitHub 凭据可见的发布中也未见相关版本或草稿。团队未共享的在途工作未知。阶段二保留包版本并使用候选分支。

## 可观察行为与资料

| 证据级别 | 结论 |
| --- | --- |
| 官方证实 | ChatGPT 桌面内置浏览器有独立浏览状态，用户可一起查看和接管。Chrome 扩展路径可使用现有标签与会话，并要求用户处理权限提示。这里的两个入口有不同的浏览器状态边界。[桌面内置浏览器](https://help.openai.com/en/articles/20001277-using-the-built-in-browser-in-the-chatgpt-desktop-app) · [Chrome 扩展](https://learn.chatgpt.com/docs/chrome-extension) |
| 官方证实 | ChatGPT 云浏览器使用远程会话并具有独立的网站访问权限。历史 ChatGPT agent 文档描述虚拟浏览器和接管，并标注旧 agent 入口已停用。[云浏览器](https://help.openai.com/en/articles/20001280-using-cloud-browser-in-chatgpt) · [旧 agent 帮助页](https://help.openai.com/en/articles/11752874-chatgpt-agent) |
| 公开观察 | TechRadar 实测扩展侧栏可归纳多标签内容，The Verge 报道 Work 可填表和整理浏览器标签。这些是可复查的业务行为线索，未涉及操作系统焦点或输入事件的测量。[TechRadar 实测](https://www.techradar.com/ai-platforms-assistants/i-gave-chatgpt-access-to-my-mess-of-open-chrome-tabs-and-it-turned-my-browser-clutter-into-something-genuinely-useful) · [The Verge 报道](https://www.theverge.com/ai-artificial-intelligence/1012510/openai-chatgpt-google-chrome-tabs) |
| 推断 | 浏览器范围的动作、独立状态和可观察的接管，可以由多个公开 API 组合实现。选定文档的授权绑定和错误处理需要由产品实现。 |
| 未知 | OpenAI 内部传输、输入实现、各浏览器的前台行为、撤销与已发动作间的竞态细节缺少公开证据。未访问闭源代码、私有接口或真实账户。 |

## 可移植实现与取舍

| 路径 | 隔离及权限 | 取消 | 部署及干扰 |
| --- | --- | --- | --- |
| 本地既有授权标签 | Chrome MV3 由用户手势获得 `activeTab` 临时主机权限。它可跨同源路径延续，应用还需按 tab ID、顶层 document ID 和 URL 重新绑定。使用 `scripting` 的有限 DOM 操作，浏览器信任的手势及复杂控件支持有限。同一 profile 的登录状态仍可用于已授权页面。 | 扩展立即撤销应用会话，文档变更或标签关闭时丢弃绑定。已提交的 DOM 动作无法撤回。 | 扩展安装、生命周期及本地 MCP 桥接带来额外成本。后台 DOM 操作可避开系统输入，但目标标签可被同一用户同时操作，容易发生竞争。[activeTab](https://developer.chrome.com/docs/extensions/develop/concepts/activeTab) · [scripting 文档定位](https://developer.chrome.com/docs/extensions/reference/api/scripting) |
| 本地独立会话 | Playwright Python 的 Apache-2.0 实现可启动独立 headless Chromium，并创建临时 BrowserContext。对临时 context 和选中的 Page 授权，无需扩展或日常 profile。 | 停机先使应用会话失效，随即关闭独立 context 和浏览器；文档句柄失效或校验失败后终止。 | 需安装浏览器二进制。headless 方式没有可接管的浏览器 UI，用户可继续使用桌面。适合首个可验证的最小候选。[BrowserContext](https://playwright.dev/python/docs/api/class-browsercontext) · [源代码及许可证](https://github.com/microsoft/playwright-python) |
| 标准浏览器协议 | WebDriver BiDi 给命令和事件提供浏览上下文和导航标识。协议能力较广，仍需在代理适配层缩小权限并防止选择任意上下文。 | 可订阅失效并关闭已拥有的会话。 | 通用性较好，需要实现驱动管理与兼容测试。[W3C WebDriver BiDi](https://www.w3.org/TR/webdriver-bidi/) |

桌面 MCP 的 Windows HWND、物理焦点与系统输入只用于现有桌面路径。云浏览器还需要远程运行环境、远程会话隔离和接管 UI。候选范围是本地独立会话，后续如支持日常浏览器的授权标签，应提供独立的扩展流程。

## 仓库契约与候选边界

- 调用者：`agent_session.py` 给 stdio 进程分配身份，并基于签名记录验证工作区、PID 和进程创建时间。HTTP 在 `transport.py` 中以循环地址绑定、Bearer 凭据、Origin 和 DNS rebinding 防护建立逐凭据调用者，MCP SDK 管理 Streamable HTTP。可复用 SDK stdio 及进程身份的绑定方式。已有两个入口照旧，候选 HTTP 无公开路由。
- 授权：`permission.check_tool`、`capabilities`、`policy` 和 `execution.operation` 按工具、作用域和桌面 HWND 控制权限，在提交输入前重检世代。浏览器启动参数由用户选择固定会话目标。工具参数提供当前文档绑定，无法授权或扩大权限。桌面权限及工具注册表、复合动作和数据 tee 留在桌面入口。
- 急停：`security.latch_stop` 持久化急停，桌面还通过 `control` 的世代、物理接管和 `input_guard` 释放按键。候选复用急停文件作为只读信号，提供会话主动停止及传输取消，关闭自有会话。无需桌面监听器、释放桌面输入或改变既有授权。
- 验证：`pointer_contract` 在提交前校验 HWND 和命中点，`verify_flow` 和 `result_outcome` 区分已执行与已验证。候选以独立 Page、主文档身份和固定夹具动作验证实际 DOM 状态，复用结果词汇。跨文档导航在成功后返回新绑定，旧绑定失效。工具不接受任意 URL、JavaScript、选择器、浏览器句柄或 Chrome profile。
- 实施门槛：固定无账号网页由浏览器路由在内存交付，所有其它请求中止。使用显式启动的独立 stdio 服务器，错误、MCP 取消和急停使该会话失效。正常 MCP 客户端应能完成点击、输入、滚动、跨文档换绑和隔离验证。桌面鼠标与前台测量仅在可确认隔离的环境进行。验证结果可以区分动作已发生和动作提交结果未知。
