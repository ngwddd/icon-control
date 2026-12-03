# Icon Control 1.4.6rc3 试用指南

RC3 的独立 Chromium 可以按无障碍控件引用点击和填表。自绘按钮、画布和未出现在快照里的控件可以用截图定位。两种方式都在后台浏览器里操作，Windows 桌面仍可通过原有的 97 个 MCP 工具操作。

## 安装与启动

在包含 RC3 wheel 的目录执行。以下命令用 Python 3.12 创建独立环境并安装 Chromium Headless Shell。

```powershell
py -3.12 -m venv .rc3
$python = (Resolve-Path .\.rc3\Scripts\python.exe).Path
$wheel = (Resolve-Path .\icon_control-1.4.6rc3-py3-none-any.whl).Path
& $python -m pip install ($wheel + '[browser]')
& $python -m playwright install chromium --only-shell
```

在 MCP 客户端单独添加一个 stdio 服务。`command` 填 `$python` 的绝对路径。`args` 可参考下面的配置。

```json
{
  "mcpServers": {
    "icon-control-web": {
      "command": "C:\\path\\to\\.rc3\\Scripts\\python.exe",
      "args": ["-m", "computer_mcp.launcher", "browser-stdio", "--browser-web", "https://example.com/"]
    }
  }
}
```

替换示例网址即可打开指定的公网 HTTPS 网站或 `http://127.0.0.1:端口`。如果依赖其他网站来源，可以在参数里逐项添加 `"--browser-allow-origin", "https://cdn.example.com"`。每次启动创建独立的临时浏览器会话。现有桌面客户端继续使用 `stdio` 或 `http`。RC1 的两个浏览器试用入口仍可使用。

## 用控件引用操作

1. 调用 `browser_snapshot` 读取控件列表。可以传入 `{"query":"submit"}`，按控件角色或名称筛选。每次最多返回 80 项，快照省略输入框的值。
2. 用返回的 `binding` 和控件 `ref` 调用 `browser_click_ref`，或者调用 `browser_fill_ref` 替换文本框内容。一个绑定只用于一次操作，新观察或导航后请取新绑定。
3. 如果页面提交后应显示某段文字，可调用 `browser_wait_text`，例如 `{"text":"Submitted","state":"visible","timeout_ms":2000}`。它检查主页面里的精确可见文字。也可以传 `hidden` 等待文字不再可见。超时返回 `matched:false` 和 `outcome:inconclusive`。
4. 遇到找不到的控件，调用 `browser_screenshot` 切到截图坐标。可以只传感兴趣的区域，例如 `{"region":{"x":50,"y":45,"width":240,"height":100}}`。调用坐标工具时，将截图像素位置加上返回的 `region.x` 和 `region.y`，得到视口坐标。
5. 用 `browser_stop` 关闭会话。

网页重新渲染移除旧控件时，需重新读快照。填表会在可回读时返回 `verified`。一次点击是否完成业务操作，以新页面的确认文字或截图为准。

## 采用的公开方案

- Vercel 的 agent-desktop 将控件引用绑定到快照，适合借鉴到现有工具中。Icon Control 的 Windows 桌面已有 UIA、OCR 和模板匹配，RC3 将同类的控件引用加到了浏览器。 [agent-desktop](https://github.com/vercel-labs/agent-desktop)
- Playwright 提供 Chromium 无障碍快照和引用定位。RC3 直接调用这套 API，并继续提供截图坐标操作。 [Playwright 浏览器 API](https://playwright.dev/python/docs/api/class-page)
- UFO2 的观察、动作和验证分工适合用来设计工作流。RC3 用可见文字条件确认动作结果，截图用于看不到结构的界面。 [UFO2 论文](https://arxiv.org/abs/2504.14603)

检索了 2026 年 11 月 23 日至 12 月 3 日的公开资料，未找到该时段发布且可核实的 ChatGPT 鼠标助手原实现逆向源码。较接近的公开资料是 trycua 在 4 月发布的 macOS 窗口机制分析，以及 5 月发布的 BackgroundComputerUse。这两项的直接代码复用面向 macOS。 [trycua 技术文章](https://github.com/trycua/cua/blob/main/blog/inside-macos-window-internals.md) · [BackgroundComputerUse 发布](https://github.com/actuallyepic/background-computer-use/releases/tag/v0.1.0)
