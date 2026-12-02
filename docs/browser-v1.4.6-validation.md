# v1.4.6 浏览器会话候选：运行与验收

基线为 GitHub 正式版 v1.4.5 的提交 `9ced480f6404dbd81b591cdc51e4506eaa4b1d4c`。在本地候选提交 `6f0d909` 的基础上，继续在 `codex/v1.4.6-browser-session` 验收自建 HTTP 站点。本页记录 59eb501 的 HTTP 验收，该提交的包版本为 1.4.5。后续安装产物与独占 Windows 操作见 [RC1 试用手册](browser-v1.4.6rc1-trial.md)。前期依据见 [调研记录](browser-v1.4.6-research.md)。

## 运行

在隔离 checkout 中使用 Python 3.12 虚拟环境。PowerShell 示例：

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e '.[browser]'
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PWD '.runtime/playwright'
.venv\Scripts\python.exe -m playwright install chromium --only-shell
.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_browser*.py' -v
```

测试套件自行启动并关闭随机端口的回环 HTTP 站点。手工在 MCP 客户端运行时，命令为虚拟环境的 `python.exe`，参数为 `-m computer_mcp.launcher browser-stdio --browser-url http://127.0.0.1:<port>/icon-control-test/<page>`。客户端环境使用同一个绝对 `PLAYWRIGHT_BROWSERS_PATH`。用独立名称注册该 MCP 实例。旧内存夹具入口 `--browser-fixture controls` 仍可用，每进程只能选一种入口。

- 自建站的 HTTP 响应须带 `X-Icon-Control-Test-Site: 1`。最终页面须返回 UTF-8 HTML，并包含唯一的 `button#click`、`output#count` 和 `textarea#text`。点击须同步将整数计数增加 1。嵌入的样式和脚本由自建站提供。参考 [测试站实现](../tests/test_browser_http.py)。
- 先用 `browser_status` 获取所选文档的绑定，再调用 click、type 或 scroll。HTTP 模式的 `browser_navigate` 只接受 `/icon-control-test/` 下的路径。重定向落地或重新加载后使用响应中新返回的绑定。工具集只包含这 6 个浏览器操作，桌面工具仍由原有入口提供。
- 纯数字回环地址与端口在启动时固定。代理只执行该来源测试路径内的顶层 GET，关闭系统代理和自动重定向，逐跳校验测试站响应和目标。最多跟随 4 跳，正文上限 256 KiB。重定向跳之间不转发 Cookie。实际 HTTP 内容在有独立临时上下文的 headless Chromium 中渲染。浏览器上下文保持离线，仅向已绑定标签履行查验通过的顶层响应。页面发起的网络请求、弹出页和非授权导航没有获得代理访问权。该边界适用于自有测试站。
- `browser_stop`、连接关闭、MCP 请求取消和本地急停使当前会话终止。急停检查 `ICON_CONTROL_HOME/state/emergency-stop.json`，轮询间隔 50 ms。该文件出现后，当前进程会话保持停用，即使文件随后消失。启动时若该文件仍存在，也会阻止候选动作。候选不修改该文件。停止可中断进行中的 HTTP 等待，已发送的请求或已提交的页面动作无法撤回。

## 验收证据

| 项目 | Windows 上的观测结果 |
| --- | --- |
| HTTP 实际响应与动作 | MCP 客户端经安装版的 `computer_mcp.launcher` 启动。回环站点记录真实 GET。Chromium 文档回读验证点击计数、Unicode 输入和 350 CSS 像素滚动。 |
| 多标签隔离 | 受控页面尝试打开额外标签，原会话停止，站点未收到弹出目标的请求。并行的第二个独立会话保留自己的计数和绑定，随后仍可正常点击。 |
| 重定向与换绑 | 站点记录 302、307 两跳后的落地请求，后续跳的 Cookie 为空。返回的 URL 和 DOM 状态来自落地页，旧绑定被拒绝。 |
| 跨源拒绝 | 重定向目标为另一回环端口，目标服务记录为零请求。来源会话返回 `redirect_rejected` 后保持停止。 |
| 错误即停 | 页面自行试图导航、重复控件、缺少测试站标识、非回环启动目标、互斥选项同时启用均被拒绝或使会话停止。终止后未发出后续导航请求。 |
| 取消和急停 | 等待站点确认收到慢速请求后，测试通过真实 stdio 发送 `notifications/cancelled`。会话在服务器释放慢速响应前失效，以 `request_cancelled` 拒绝后续请求。另一用例在同样的等待阶段写入临时急停文件，未等站点放行便返回 `emergency_stop`。 |
| 桌面兼容 | SDK 验证原桌面 stdio 与 loopback Streamable HTTP 的 97 个工具及 schema 指纹一致。未认证 HTTP 请求返回 401。原有 6 项传输测试通过，工具快照一致。测试未调用桌面动作。 |
| 原生桌面指标 | 仅有用户宿主 Windows 可确认使用。未发现可使用且获授权的独占 Windows 交互桌面。未在宿主桌面做焦点或输入测试。物理光标、实际系统输入事件、前台 HWND、原生急停热键和桌面 GUI 客户端配置尚未独立验证。 |

测试使用 Windows、CPython 3.12.15、MCP SDK 1.30.0、Playwright 1.65.3 和 Chromium Headless Shell 159.0.8154.6。浏览器只渲染自建测试页面或原内存夹具。取消行为依据 [MCP Cancellation](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation)。线路通过 [Playwright BrowserContext](https://playwright.dev/python/docs/api/class-browsercontext) 和 [route.fulfill](https://playwright.dev/python/docs/api/class-route#route-fulfill) 隔离上下文并交付已查验页面。

## 后续验收

在专用 Windows 测试机或隔离 VM 持续采样光标、系统输入和前台 HWND，并验证原生急停热键到浏览器停止的完整链路。随后再决定是否扩展到其它自有网页和单独的 Chrome 现有标签授权方案。本轮继续使用 v1.4.6 候选。仅在发现必须另开一轮的缺口时使用 v1.4.7。
