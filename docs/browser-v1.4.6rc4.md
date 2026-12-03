# Icon Control 1.4.6rc4 Demo

Icon Control 提供 Windows 桌面 MCP 和独立的后台网页 MCP。浏览器模式由 Icon Control 启动临时会话，在网页内操作虚拟指针和键盘。Windows 桌面模式继续使用原有 97 个工具。

## 安装

使用 64 位 Python 3.12。在安装包所在目录创建虚拟环境，激活后安装。

```sh
python -m venv .rc4
```

Windows PowerShell 用 `.\.rc4\Scripts\Activate.ps1` 激活。macOS 或 Linux 用 `source .rc4/bin/activate` 激活。然后安装包和所需浏览器。

```sh
python -m pip install "icon_control-1.4.6rc4-py3-none-any.whl[browser]"
python -m playwright install chromium
```

使用 Firefox 或 WebKit 时，将安装命令中的 `chromium` 改为 `firefox` 或 `webkit`。Linux 缺少系统库时，运行对应的 `python -m playwright install --with-deps <浏览器>`。使用已经安装的 Google Chrome 或 Microsoft Edge 时，分别选 `chrome` 或 `msedge`。

## MCP 客户端

为浏览器单独添加 stdio 服务。`command` 填虚拟环境里 Python 的绝对路径，使用以下参数。

```json
["-m", "computer_mcp.launcher", "browser-stdio", "--browser-web", "https://example.com/", "--browser-engine", "chromium"]
```

浏览器可选 `chromium`、`chrome`、`msedge`、`firefox` 或 `webkit`。省略时用 Chromium。用 `browser_status` 查询实际浏览器及版本。网页操作说明见 [RC3 试用指南](browser-v1.4.6rc3.md)。Windows 桌面 MCP 继续使用之前的 `stdio` 或 `http` 配置。

## 兼容范围

Windows 桌面 MCP 保留 Windows UI Automation、原生输入和 OCR 路径。macOS、Linux 矩阵验证的是独立网页模式。WebKit 和 Firefox 由 Playwright 提供，WebKit 代表 Safari 使用的网页引擎。默认浏览器和当前用户的浏览器资料无需改变。

WebKit 的引用点击激活实际 DOM 控件。需要真实指针事件的页面，可以使用截图坐标点击。WebKit 会话拦截自动 HTTP 跳转。使用 WebKit 时，请直接填写已获准的最终网址。HTTPS 连接须通过证书校验。

GitHub Actions 矩阵覆盖具体系统、Python 版本和浏览器组合。架构、操作系统版本或浏览器在矩阵之外时，应单独运行相同回归用例。桌面实机验收需要图形会话，浏览器单独运行无需用户操作系统鼠标。

- [浏览器矩阵](https://github.com/ngwddd/icon-control/actions/workflows/browser-compatibility.yml)
- [Playwright 支持的浏览器与系统](https://playwright.dev/python/docs/browsers)
