"""zones/z1_capture/tools.py — 采集：截图、录屏、守护进程、模板抓取（Z1）

自动生成（R3）：定义与实现在一起，schema 是唯一来源。
不要手改生成标记之间的内容之外的 schema 结构；改工具请改本文件后跑测试。
"""

from __future__ import annotations

from computer_mcp.tool_spec import ToolSpec

SPECS: list[ToolSpec] = [
    ToolSpec(
        name='capture_config',
        effects=('config_write',),
        read_when_absent=('scale','quality','format','diff_threshold','mask_bottom'),
        zone='Z1',
        description='Get or set capture settings: scale (default 0.5 -> 1280x720), quality (75), format (jpeg|png), diff_threshold (0.8 %), mask_bottom (60 px of taskbar ignored by change detection). Call with no args to just read them.',
        read_only=True,
        schema={'type': 'object', 'properties': {'scale': {'type': 'number', 'description': 'Downscale factor, 1.0 = full resolution'}, 'quality': {'type': 'integer', 'description': 'JPEG quality 1-95'}, 'format': {'type': 'string', 'enum': ['jpeg', 'png']}, 'diff_threshold': {'type': 'number', 'description': 'Mean abs diff % that counts as changed'}, 'mask_bottom': {'type': 'integer', 'description': 'Bottom pixel rows ignored by change detection'}}},
    ),
    ToolSpec(
        name='capture_daemon',
        effects=('screen_read',),
        read_actions=('status',),
        action_default='status',
        zone='Z1',
        description='Start/stop/status of the persistent screen-capture daemon (ring buffer, default scale 0.25, 12 fps active / 3 fps idle). After start, sense/watch/probe read memory instead of grabbing the screen.',
        read_only=False,
        schema={'type': 'object', 'properties': {'action': {'type': 'string', 'enum': ['start', 'status', 'stop']}, 'scale': {'type': 'number'}, 'active_fps': {'type': 'number'}, 'idle_fps': {'type': 'number'}, 'monitor': {'type': 'integer'}}, 'additionalProperties': False},
    ),
    ToolSpec(
        name='record',
        effects=('screen_read','file_write','file_delete',),
        zone='Z1',
        description='Dump the daemon ring buffer (frames + manifest + last trace) to disk for evidence or replay.',
        read_only=False,
        schema={'type': 'object', 'properties': {'action': {'type': 'string', 'enum': ['start', 'stop']}}, 'required': ['action'], 'additionalProperties': False},
    ),
    ToolSpec(
        name='screenshot',
        effects=('screen_read',),
        zone='Z1',
        description='Capture a screenshot of the display (or one/more regions of it) and return it as base64-encoded PNG',
        read_only=True,
        schema={'type': 'object', 'properties': {
            'region': {'type': 'object', 'description': '{x,y,w,h}；只截这一块',
                       'properties': {'x': {'type': 'integer'}, 'y': {'type': 'integer'},
                                      'w': {'type': 'integer'}, 'h': {'type': 'integer'}}},
            'regions': {'type': 'array', 'items': {'type': 'object'},
                        'description': '一次截多块，每块返回一张图（省往返）'},
        }},
    ),
    ToolSpec(
        name='screenshot_window',
        effects=('screen_read',),
        zone='Z1',
        description='Capture screenshot of a specific window (PrintWindow: works while covered). Returns clipped_by_screen / visible_rect / offscreen_px because a window hanging off the screen still produces a bitmap - text visible in the image may sit at pixels the mouse cannot reach.',
        read_only=True,
        schema={'type': 'object', 'properties': {'hwnd': {'type': 'integer', 'description': 'Window handle'}}, 'required': ['hwnd']},
    ),
    ToolSpec(
        name='focus_window',
        effects=('window',),
        zone='Z1',
        description='Bring a window to the foreground and prove it: restores if minimised, tries BringWindowToTop / SetForegroundWindow / AttachThreadInput, then reads GetForegroundWindow back. focused=false means Windows refused the change (another app owns the foreground) - minimise that window and retry.',
        read_only=False,
        schema={'type': 'object', 'properties': {
            'hwnd': {'type': 'integer', 'description': 'Window handle'},
            'restore': {'type': 'boolean', 'default': True,
                        'description': 'Restore the window first when minimised'},
        }, 'required': ['hwnd']},
    ),
    ToolSpec(
        name='snapshot',
        effects=('screen_read','file_write','file_delete',),
        zone='Z1',
        description='Grab one image on demand and return its file path (no base64). Use only when pixels must be inspected.',
        read_only=True,
        schema={'type': 'object', 'properties': {'region': {'type': 'array', 'items': {'type': 'integer'}}, 'scale': {'type': 'number'}}, 'additionalProperties': False},
    ),
    ToolSpec(
        name='track',
        effects=('compose','input','screen_read',),
        zone='Z1',
        description="列车：三轮回转（入帧 30fps / 处理差分状态机 / 输出摘要+拼图）+ 看门狗。action=start 后列车常驻后台跑，随时用 status 取新鲜摘要（含一张拼图路径）；action=run 阻塞跑到结束；stop 停车；selfcheck 短跑报 fps/内存。track={'name':..,'window':{'process':..},'steps':[{name,expect,action,budget_ms}]}",
        read_only=False,
        schema={'type': 'object', 'properties': {'action': {'type': 'string', 'enum': ['run', 'start', 'status', 'stop', 'selfcheck']}, 'id': {'type': 'integer'}, 'track': {'type': 'object'}, 'recipe': {'type': 'string'}, 'hwnd': {'type': 'integer'}, 'max_total_s': {'type': 'number'}, 'wait_s': {'type': 'number'}, 'seconds': {'type': 'number'}}, 'required': ['action'], 'additionalProperties': False},
    ),
    ToolSpec(
        name='bg_capture',
        effects=('screen_read',),
        zone='Z1',
        description='Capture a window offscreen via PrintWindow(PW_RENDERFULLCONTENT) without stealing focus or moving the mouse. Works while occluded or minimized and feeds the live preview.',
        read_only=True,
        schema={
            'type': 'object',
            'properties': {
                'hwnd': {'type': 'integer', 'description': 'Target window handle'},
                'scale': {'type': 'number', 'default': 0.75},
                'format': {'type': 'string', 'enum': ['jpeg', 'png'], 'default': 'jpeg'},
                'quality': {'type': 'integer', 'default': 80},
                'include_image': {'type': 'boolean', 'default': True},
            },
            'required': ['hwnd'],
            'additionalProperties': False,
        },
    ),
    ToolSpec(
        name='bg_look',
        effects=('screen_read',),
        zone='Z1',
        description='Low-cost focus-safe background window observation: picks the cheapest sufficient view (compact UIA tree -> WinRT OCR -> offscreen PrintWindow JPEG) or mode="som" for Set-of-Mark numbered visual annotations.',
        read_only=True,
        schema={
            'type': 'object',
            'properties': {
                'hwnd': {'type': 'integer', 'description': 'Target window handle'},
                'mode': {'type': 'string', 'enum': ['auto', 'uia', 'ocr', 'image', 'som'], 'default': 'auto'},
                'max_nodes': {'type': 'integer', 'default': 60},
                'include_image': {'type': 'boolean', 'default': False},
            },
            'required': ['hwnd'],
            'additionalProperties': False,
        },
    ),
]
