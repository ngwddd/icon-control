# v1.4.6 浏览器会话候选：运行与验收

候选基线为 `9ced480f6404dbd81b591cdc51e4506eaa4b1d4c`，本地分支为 `codex/v1.4.6-browser-session`。可安装包仍标为 1.4.5。前期依据与取舍见 [调研记录](browser-v1.4.6-research.md)。

## 运行

在隔离 checkout 中使用 Python 3.12 虚拟环境。可选依赖和浏览器二进制均在运行候选之前安装。PowerShell 示例：

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e '.[browser]'
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PWD '.runtime/playwright'
.venv\Scripts\python.exe -m playwright install chromium --only-shell
.venv\Scripts\python.exe -m unittest discover -s tests -p test_browser_session.py -v
```

MCP 客户端将命令设为隔离虚拟环境中的 `python.exe`，参数为 `-m computer_mcp.launcher browser-stdio --browser-fixture controls`，并在客户端环境中传入同一个绝对 `PLAYWRIGHT_BROWSERS_PATH`。可选目标为 `controls` 或 `secondary`。使用单独的 MCP 实例名称便于识别。通过 `browser_status` 获取文档绑定，再发送点击、输入或滚动请求。经 `browser_navigate` 切换夹具后使用返回的新绑定。`browser_stop`、断开客户端或本地急停会使当前会话终止。

启动进程和继承的 stdio 是候选的调用者边界。浏览器路径创建专用 headless Chromium 临时上下文，只接受固定文档名和有限动作。页面由内存路由交付。急停以 `ICON_CONTROL_HOME/state/emergency-stop.json` 存在为信号，轮询间隔 50 ms，每次动作前后也检查。现存的急停文件会阻止该候选的动作，即使桌面路径已恢复。候选不写入或清除该文件。取消后，已经提交到浏览器的动作可能已经发生，失败返回相应地保留执行结果未知。

## 验收结果

| 项目 | 证据 |
| --- | --- |
| 固定页面动作 | 官方 MCP SDK 通过安装包的 `computer_mcp.launcher` 加载 browser-stdio。浏览器返回点击计数、Unicode 和引号文本、换行归一化及 550 CSS 像素滚动的页面状态。 |
| 会话隔离与导航 | 两个独立 stdio 进程产生不同的文档绑定，跨会话绑定被拒绝，另一个会话计数保持原值。导航后页面状态归零并返回新绑定，旧绑定被拒绝且使会话终止。 |
| 停止与错误 | 通过真实 stdio 验证显式停止、空闲时急停信号，以及非法目标停止。模拟挂起的 MCP handler 验证收到任务取消时使会话失效。 |
| 桌面兼容 | 现有 `tools/protocol_smoke.py` 通过 SDK 验证桌面 stdio 和 loopback Streamable HTTP，均为 97 个工具且名称、说明、schema 指纹相同。HTTP 未认证请求返回 401。另有 6 个原有传输测试通过，工具快照一致。 |
| 安装包 | Windows 上构建 wheel 和 sdist。浏览器测试在 editable 安装和独立 wheel 安装中均为 7/7；通过 `tools/check_artifacts.py`，验证代码与打包内容一致、无本地凭据。 |
| 系统物理输入和前台 | 候选动作经 DOM 运行，源代码未调用系统输入、浏览器置前、窗口聚焦或桌面回退。运行环境使用独立 headless 进程和无账号夹具。没有可确认独占的 Windows 交互桌面，物理鼠标位置、系统输入事件和前台 HWND 的变化尚未独立测量。 |

环境：Windows、CPython 3.12.15、MCP SDK 1.30.0、Playwright 1.65.3、Chromium Headless Shell 159.0.8154.6。桌面测试只读取工具契约和检查认证，未执行桌面动作。浏览器测试未打开日常标签、登录会话或外部网页。桌面 GUI 客户端配置和原生急停热键的端到端效果尚未验证。

## 后续验收

在专用 Windows 测试机或隔离 VM 中，用持续的只读采样记录物理光标、输入事件和前台 HWND，并在专用环境验证急停热键到浏览器停止的完整链路。通过后再决定是否支持用户自有网页。若支持 Chrome 现有标签，单独验收用户手势授权、文档更换后复核和个人 profile 边界。首轮候选维持 v1.4.6，只有其验收遇到必须另轮处理的明确问题才使用 v1.4.7。
