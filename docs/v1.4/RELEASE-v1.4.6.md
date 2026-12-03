# Icon Control v1.4.6

独立网页 MCP 运行后台浏览器。用户可以在自己的浏览器里打开只读预览，看到 AI 正在操作的页面和虚拟光标。Windows 桌面 MCP 继续提供原有 97 个工具。

## 安装与旁观

使用 Python 3.12 创建独立环境，在安装包目录安装。默认浏览器为 Chromium。

```sh
python -m pip install "icon_control-1.4.6-py3-none-any.whl[browser]"
python -m playwright install chromium
```

在 MCP 客户端添加 stdio 服务，`command` 使用该环境的 Python 绝对路径，示例参数如下。

```json
["-m", "computer_mcp.launcher", "browser-stdio", "--browser-web", "https://example.com/", "--browser-preview"]
```

调用 `browser_status`，在本机浏览器打开返回的 `preview_url`。预览只显示截图和虚拟光标。AI 的鼠标与键盘事件由独立浏览器处理，预览不会转发用户鼠标操作。预览链接含当前会话的访问凭证，请勿转发。调用 `browser_stop` 或关闭 MCP 会话即可停止共享画面。原来桌面 MCP 的 `stdio` 和 `http` 配置可以继续使用。

## 兼容范围

- 原生桌面模式支持 Windows。Windows、macOS 和 Linux 的独立网页模式支持 Playwright Chromium、Firefox 和 WebKit，Chrome 和 Edge 另在 Windows 浏览器矩阵中验证。
- WebKit 是实验性兼容选项，自动 HTTP 跳转受阻，网络响应缓冲后交付，单个响应解压后最多 16 MiB。WebKit 使用 Playwright 构建，Safari 本体不在交付范围内。
- 坐标动作会比较目标周围画面，并在移动虚拟鼠标后检查命中的 DOM 元素。异步动画和刷新可能要求重新截图。需要可靠定位时优先使用控件引用，再观察目标效果。
- 浏览器视口为 1280×800。控件快照每次最多 80 项，可按名称或角色筛选。文字等待每轮最多检查 40 个候选，覆盖不足时返回未确认。
- 浏览器会话使用临时配置、受限代理和 Origin 白名单。系统级网络隔离仍依赖部署环境。
