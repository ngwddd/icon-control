# Icon Control v1.5.3 — 通用插件终极打磨版

Icon Control `v1.5.3` 是 1.5 系列的通用插件封关打磨版，在保持 **105 个桌面/后台工具零膨胀** 的同时，彻底补齐通用 Computer Use 插件的 5 块核心内功：工具档位瘦身、因果与死循环刹车、网页静默传/下文件、后台停靠/黑帧自救/多屏 DPI、以及一键 Agent Skill 注入与自检升级。

## 核心更新

### 1. Tool Profiles 精简工具档位（最高省 85% 上下文 Token）
- 通过 `ICON_CONTROL_PROFILE`（或 `icon-control setup --profile ...`）按需裁剪 `tools/list` 暴露的工具集合：
  - `minimal`（12 工具）：核心后台观测 + 操作 + CDP + Worker + Seat；
  - `background`（25 工具）：全套高频无焦点后台与透明路由工具；
  - `browser`（8 工具）：极简后台浏览器自动化组合；
  - `full`（105 工具，默认完全兼容）。

### 2. 动作因果检测与死循环刹车
- `bg_act` 与 `cdp_act` 新增 `verify_change=true`：动作前后自动对比窗口离屏差量或页面 DOM 签名，直接回报 `visual_changed` / `dom_changed`；
- 同一目标连续 3 次零变化时，自动触发 `stuck_loop_warning=true` 与换策略提示，避免模型盲目死点。

### 3. CDP 后台静默上传与下载管理
- **`cdp_act(action="upload_file", files=[...])`**：基于 `DOM.setFileInputFiles`（支持穿透开放 Shadow DOM 与同源 iframe），100% 后台静默给 `<input type="file">` 附加文件并回读验证，**绝不弹出 Windows 系统文件选择框**。
- **`cdp_act(action="downloads")`**：通过 `Browser.setDownloadBehavior` 将浏览器下载定向到受控目录并列举最新下载文件。

### 4. 后台离屏停靠、黑帧自救、每窗口 DPI 与 1 ms 原生读全文
- **`bg_act(action="park"|"unpark")`**：无激活将窗口停靠到虚拟屏幕外侧安全区，保持 GPU/DWM 活跃绘制且零闪烁、零遮挡，`unpark` 无激活精准归位。
- **`bg_act(action="read_text")`** + **`select_all` / `undo` / `clear` / `copy` / `paste`**：通过 RichEdit TOM / `WM_GETTEXT` / UIA 极速直读完整后台文本与原生编辑操作。
- **`bg_capture`** 新增黑帧重绘自救、WGC 能力探测与 Per-Monitor `GetDpiForWindow` 缩放信息。

### 5. 一键注入 Agent Skill、`doctor --fix` 与 `upgrade`
- `icon-control setup --client claude-code|codex|cursor|antigravity --profile background --with-skill`：一次命令完成 MCP 配置写入与精简版 `SKILL.md` 技能指南安装（支持 `--undo` 同步清理）。
- 新增 `python doctor.py --fix`（自动清理过期僵尸窗口锁与解除卡住的本地急停）与 `icon-control upgrade`（检查 GitHub Latest Release 与 SHA256SUMS）。

## 安装与体验

```powershell
python -m pip install icon_control-1.5.3-py3-none-any.whl
icon-control setup --client cursor --profile background --with-skill
python doctor.py --fix
```
