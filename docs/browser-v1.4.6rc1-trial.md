# v1.4.6rc1 本地试用与验收

RC 基于 v1.4.5 正式版的提交 9ced480f，并延续浏览器候选 59eb501。预发布版本号沿用仓库的 rcN 格式。构建、安装和验证仅在本地隔离目录进行。正式发布流程另行验收。

## 浏览器可操作范围

browser-stdio 默认关闭。--browser-url 实际只接受 `http://127.0.0.1:<port>/icon-control-test/<page>`，端口为 1024–65535。服务器响应必须包含 `X-Icon-Control-Test-Site: 1`。操作发生在新建临时 Chromium 的一张标签页中，点击、输入和滚动直接作用于其文档。试用页须遵循测试控件契约。[浏览器调研](browser-v1.4.6-research.md) · [HTTP 测试验收](browser-v1.4.6-validation.md)

保留自建回环测试边界。公网授权需要独立验证 DNS 结果和实际连接目的地址一致、每次重定向都受授权源约束，并在浏览器进程的网络层阻止访问本机、私网及特殊地址。Playwright 的离线仿真只覆盖常规浏览器网络流量，不能承担系统网络隔离。当前支持受信任的自建试用站。通用公网 URL、登录态网页及现有标签接管尚未交付。[Playwright 离线仿真](https://playwright.dev/python/docs/api/class-browsercontext#browser-context-set-offline) · [OWASP 服务器发起请求防护](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)

## 安装与实地试用

在本地候选仓库根目录运行。以下使用现有的 uv 和 Python 3.12：

~~~powershell
uv venv --python 3.12 .runtime\trial-146rc1
$trial = Join-Path $PWD '.runtime\trial-146rc1\Scripts\python.exe'
$wheel = Join-Path $PWD 'dist\icon_control-1.4.6rc1-py3-none-any.whl'
uv pip install --python $trial ($wheel + '[browser]')
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PWD '.runtime\playwright'
& $trial -m playwright install chromium --only-shell
$env:ICON_CONTROL_HOME = Join-Path $PWD ".runtime\browser-trial-$([guid]::NewGuid().ToString('N'))"
& $trial tests\test_browser_http.py --serve
~~~

最后一行仅监听本机随机端口并打印完整测试 URL，终端需要保持运行。使用单独的 MCP 配置条目。command 填 $trial 指向的 python.exe 绝对路径，args 填 `["-m","computer_mcp.launcher","browser-stdio","--browser-url","<上一步打印的完整测试 URL>"]`。env 填同一终端的 PLAYWRIGHT_BROWSERS_PATH 和 ICON_CONTROL_HOME 的绝对值。

1. 调用 browser_status，确认 URL、count 为 0，并取得 binding。
2. 用该 binding 调用 browser_click，确认 count 为 1。调用 browser_type，value 例如 trial，确认 text。调用 browser_scroll，value 例如 350，确认 scroll_y。
3. 用当前 binding 调用 browser_navigate，path 为 /icon-control-test/redirect。返回 URL 应以 /finish 结尾，count 为 4，返回新 binding。再次操作时使用新值。
4. 调用 browser_stop，再调用 browser_status，应返回 user_stop。断开该 MCP 实例，再到测试站终端按 Ctrl+C。

## 停止与恢复

- 出现 user_stop、request_cancelled 或 stale_binding 后，断开该 MCP 实例。确认操作者仍授权后，重新启动独立实例，重新调用 browser_status 获取新绑定。候选不重播失败的操作。
- 出现 emergency_stop 时，核对该试用实例的 ICON_CONTROL_HOME。候选把该目录中的急停文件视为停用信号。现有桌面 policy resume 使用独立的恢复记录，不会清除此候选的停用状态。保留原试用目录与急停证据。操作者明确同意恢复后，为新试用实例分配新的专用目录。用户的日常授权及急停文件应保留原状。
- 候选使用独立虚拟环境。退出试用时断开该配置并停止自建站。原有桌面配置继续使用自己的环境。普通 stdio 与 HTTP 走原有入口，浏览器错误没有桌面回退。

## 可复现回归

以下使用已安装 wheel 的同一 $trial 解释器，在仓库根目录运行。测试均使用本地自建站或内存夹具：

~~~powershell
& $trial -m unittest discover -s tests -p 'test_browser*.py' -v
& $trial -m unittest discover -s tests -p 'test_stability_transport.py' -v
& $trial tools\snapshot_tools.py --check
$env:ICON_CONTROL_HOME = Join-Path $PWD '.runtime\rc146-protocol'
$env:ICON_CONTROL_POLICY = 'local'
$env:DSH_MOUSE_BRIDGE = 'off'
& $trial -m computer_mcp.launcher init
& $trial tools\protocol_smoke.py --home $env:ICON_CONTROL_HOME
~~~

浏览器清单覆盖动作回读、双会话隔离、弹出页停止、同源两跳重定向、跨源服务零请求、自动导航停止、重复控件、临时急停文件及真实 MCP 取消。桌面回归覆盖初始化、工具清单和认证，使用 97 个原工具，未调用操作桌面的工具。本地 RC 产物不代表已满足正式发布门槛。

## 仅在独占 Windows 测试机或 VM

在已有获授权的独占 Windows 交互会话上完成下面两项。当前可用 Windows 为正在使用的宿主机，未执行以下实测。

1. 使用上面的 wheel 和浏览器安装命令。在专用 Windows 会话中选择一个稳定前台窗口，运行脚本后保持鼠标与键盘静止。脚本查询光标位置、前台窗口句柄和会话最后输入时间，只输出变化次数、采样数和最长采样间隔。通过需要浏览器用例通过、三类变化均为 0、采样间隔不超过 100 ms。采样无法证明间隙内绝无瞬态，最后输入时间也不区分事件来源。[GetCursorPos](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getcursorpos) · [GetForegroundWindow](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getforegroundwindow) · [GetLastInputInfo](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getlastinputinfo)

   ~~~powershell
   & $trial tools\browser_windows_observe.py --confirm-isolated-windows-guest
   ~~~

2. 单独验证原生急停。使用新的专用 ICON_CONTROL_HOME，从同一隔离环境运行 launcher init 与 `python -m computer_mcp.panic_watch`。在 MCP 客户端启动上述测试站会话，确认 browser_status 成功。操作者在专用 Windows 会话中人工连按两次 Esc，然后确认 browser_status 返回 emergency_stop，继续调用 browser_click 也被拒绝。记录报告、候选提交和 VM 版本。按停止与恢复说明收尾。此步骤使用已有看守程序的系统热键监听，和无输入的被动采样分开进行。
