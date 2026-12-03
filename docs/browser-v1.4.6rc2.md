# Icon Control 1.4.6rc2 试用指南

RC2 可以为 AI 单独启动一个 Chromium 标签页。AI 接收网页截图，再用画面内的虚拟指针点击、滚动或输入。浏览器后台运行，截图上的红圈表示最近一次虚拟鼠标操作的位置。原有桌面 MCP 配置仍可用于桌面操作。

## 安装

在包含 RC2 wheel 的目录执行。以下命令用 Python 3.12 创建独立环境并安装 Chromium Headless Shell。

```powershell
py -3.12 -m venv .rc2
$python = (Resolve-Path .\.rc2\Scripts\python.exe).Path
$wheel = (Resolve-Path .\icon_control-1.4.6rc2-py3-none-any.whl).Path
& $python -m pip install ($wheel + '[browser]')
& $python -m playwright install chromium --only-shell
```

## 配置浏览器 MCP

在 MCP 客户端单独添加一个 stdio 服务，`command` 填上面的 `$python` 绝对路径。下面是示例 JSON。

```json
{
  "mcpServers": {
    "icon-control-web": {
      "command": "C:\\path\\to\\.rc2\\Scripts\\python.exe",
      "args": [
        "-m", "computer_mcp.launcher", "browser-stdio",
        "--browser-web", "https://example.com/"
      ]
    }
  }
}
```

把示例网址换成要操作的网页。启动网址所属来源自动获准。网站依赖独立 CDN 或跳转到另一个来源时，可以在 `args` 中逐项加入 `"--browser-allow-origin", "https://cdn.example.com"`。来源按协议、主机和端口匹配。公网使用 HTTPS 域名，本机开发站可用显式的 `http://127.0.0.1:端口`。

旧版桌面客户端继续使用 `stdio` 或 `http`。RC1 的 `--browser-fixture` 和 `--browser-url` 也可以继续使用。

## 操作一次网页

1. 调用 `browser_screenshot` 获取 1280×800 的视口截图和 `binding`。坐标原点是截图左上角。
2. 用该 `binding` 调用 `browser_click`，传入截图坐标 `x`、`y` 和 `button`，例如 `left`。移动或滚动分别用 `browser_move`、`browser_scroll`。
3. 若要输入内容，先点击输入框，再获取新截图，用新 `binding` 调用 `browser_type`。常用按键由 `browser_press` 提供。
4. 按效果复查截图。每个截图绑定只用于一次输入，页面导航会使旧绑定过期。输入成功表示 Chromium 接受了操作，网页是否完成预期变化以新截图为准。
5. 用 `browser_navigate` 打开已获准来源的网页。结束时调用 `browser_stop`。

浏览器会话使用临时配置，关闭后丢弃 Cookie 和网页状态。桌面上的 Chrome 登录态、公用剪贴板、弹窗标签、文件下载、WebSocket 和实时接管界面均不在此次交付范围内。桌面急停文件可停止当前浏览器会话。页面内容来自已选网站，应由 MCP 客户端决定哪些动作需要用户确认。

## 公开实现参考

OpenAI 的公开资料描述了独立虚拟浏览器和截图反馈。其开源示例使用 Playwright 向独立浏览器发送操作。RC2 沿用项目自己的 Python 代码和浏览器会话，调用 Playwright 的页面鼠标、键盘及截图接口。

- [OpenAI Computer Use 示例](https://github.com/openai/openai-cua-sample-app)
- [Playwright 页面鼠标 API](https://playwright.dev/python/docs/api/class-mouse)
- [Microsoft Playwright MCP](https://github.com/microsoft/playwright-mcp)
