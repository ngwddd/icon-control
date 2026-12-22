# Icon Control v1.5.2 — 视觉定位大脑、现代 Web/办公穿透与零门槛控制中心

Icon Control `v1.5.2` 在**保持 105 个桌面/后台工具零膨胀**的前提下，围绕“视觉定位精度、现代 Web/办公穿透、零门槛控制中心与一键隔离舱”四大短板完成全面升级。

## 核心更新

### 1. 离线 Set-of-Mark（SoM）与可插拔视觉定位大脑
- **`bg_look(hwnd, mode="som")`**：融合 UIA 控件、WinRT OCR 文字与 OpenCV 视觉轮廓，在离屏截图上绘制高对比度数字标签 `[1..N]` 并缓存客户区中心映射表，离线可用、零额外成本。
- **`bg_act(mark_id=...)` & `bg_act(visual_query=...)`**：支持直接按编号点选或通过可插拔视觉定位模型（OpenAI 兼容端点如 UI-TARS / Qwen2.5-VL / Ollama，或 Google Gemini `box_2d` 原生协议）精确定位图标与自绘控件，告别盲猜坐标。

### 2. CDP v2 深度穿透与人机协作交接
- **Shadow DOM & 同源 iframe 递归穿透**：`cdp_act` 的 `query`、`snapshot`、`click`、`type`、`wait_for` 自动递归进入开放 Shadow DOM 与同源 iframe，并自动累加 iframe 视口偏移，确保点击坐标精确命中。
- **紧凑无障碍引用（`action="snapshot"` + `ref="e1"`）**：一次快照生成短引用编号，点击和输入直接传 `ref`，无需脆弱的 CSS 选择器。
- **人机登录/验证码交接（`action="handoff"`）**：遇到扫码/登录/验证码时自动安全暂停并在 Live Preview 控制中心高亮提示人工接管，完成后一键恢复，登录态持久化保留在专属 Profile 中。

### 3. 高频办公软件无焦点 COM 直达通道
- `bg_act(action="office_read"|"office_write", office_app="excel"|"word", ...)`：通过原生 Windows COM 零焦点、零鼠标精准读写 Excel 工作表/单元格区域与 Word 段落。

### 4. 一键本地控制中心与客户端自动配置
- **`icon-control dashboard`**（Live Preview v3）：集成实时画面、AI 虚拟光标、30 条动作时间线、一键暂停/急停恢复、人工交接确认横幅、一键启动后台持久化浏览器及全客户端配置一键复制。
- **`icon-control setup --client claude-desktop|claude-code|cursor|antigravity|codex`**：自动备份（`.bak`）并幂等写入 JSON 或 Codex TOML 配置，支持 `--dry-run` 预览与 `--undo` 一键还原。

### 5. 一键隔离舱编排（WSL2 / Docker / 命名 VM 库）
- 新增命名席位库（`state/seats.json`，免重复输入 URL 与 Token）、精确 UTF-16LE WSL2 发行版探测、Docker 探测及 `icon-control seat --seat-action up|down|status|list` 一键编排。

## 安装与体验

```powershell
python -m pip install icon_control-1.5.2-py3-none-any.whl
icon-control setup --client claude-desktop --backend auto
icon-control dashboard
```
