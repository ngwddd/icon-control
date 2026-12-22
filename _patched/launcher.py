"""Installed entry point. Provisioning creates credentials, never user grants."""
from __future__ import annotations
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
from computer_mcp import security, __version__, _has_desktop_backend
from computer_mcp.browser_engine import BROWSER_ENGINES

def add_http_client(name):
    from computer_mcp.workspace import component
    import hashlib
    component(name)
    root = security.data_home()/'state'
    folder = root/'http-client-credentials';folder.mkdir(parents=True,exist_ok=True)
    path = folder/(name+'.token')
    credential = secrets.token_urlsafe(32)
    with path.open('x',encoding='utf-8') as stream: stream.write(credential)
    index = root/'http-clients.json'
    entries = json.loads(index.read_text(encoding='utf-8')) if index.exists() else []
    entries.append(dict(label=name,sha256=hashlib.sha256(credential.encode()).hexdigest()))
    temporary=index.with_suffix('.tmp')
    temporary.write_text(json.dumps(entries),encoding='utf-8');os.replace(temporary,index)
    return dict(client=name,credential_file=str(path),granted=False)

def initialize(bridge_port=None, register_ui=False):
    token=security.provision_token()
    config = security.data_home()/'state'/'bridge-config.json'
    previous = json.loads(config.read_text(encoding='utf-8')) if config.exists() else {}
    if bridge_port is not None:
        if not 1024 <= bridge_port <= 65535:raise ValueError('Invalid bridge port')
        previous.update(port=bridge_port)
    if previous.get('origins') in (None,['dsh-app://','dsh-app://localhost']):
        previous['origins']=['dsh-app://app']
    config.write_text(json.dumps(previous),encoding='utf-8')
    path=security.data_home()/'state'/'mcp-token.txt'
    if not path.exists():
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as stream:stream.write(secrets.token_urlsafe(32))
    candidates=[Path(sys.prefix)/'share'/'icon-control'/'plugin'/'client.js',
                Path(__file__).resolve().parents[1]/'plugin'/'client.js']
    template=next((p for p in candidates if p.is_file()),None)
    if template is None:raise RuntimeError('Packaged permission client template missing')
    output=security.data_home()/'plugin'/'client.js';output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and token in output.read_text(encoding='utf-8'):
        # Revoke the renderer's previously embedded credential during migration.
        security.token_path().unlink()
        token = security.provision_token()
        security.latch_stop()
    content=template.read_text(encoding='utf-8').replace('__BRIDGE_PORT__',str(security.bridge_port()))
    output.write_text(content,encoding='utf-8')
    if os.name == 'nt' and register_ui:
        import winreg
        native_python = Path(sys.executable).with_name('pythonw.exe')
        if not native_python.exists(): native_python = Path(sys.executable)
        bootstrap = security.data_home()/'plugin'/'open-permissions.py'
        bootstrap.write_text('import os, runpy\nos.environ["ICON_CONTROL_HOME"] = '+
            repr(str(security.data_home()))+'\nrunpy.run_module("computer_mcp.consent", run_name="__main__")\n',encoding='utf-8')
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Classes\icon-control') as key:
            winreg.SetValueEx(key, '', 0, winreg.REG_SZ, 'URL:Icon Control permissions')
            winreg.SetValueEx(key, 'URL Protocol', 0, winreg.REG_SZ, '')
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Classes\icon-control\shell\open\command') as key:
            winreg.SetValueEx(key, '', 0, winreg.REG_SZ, '"'+str(native_python)+'" "'+str(bootstrap)+'"')
    for name in ('macros','recipes','templates'):
        bundled=Path(sys.prefix)/'share'/'icon-control'/name
        if bundled.is_dir():
            destination=security.data_home()/name;destination.mkdir(parents=True,exist_ok=True)
            for source in bundled.iterdir():
                target=destination/source.name
                if source.is_file() and not target.exists():shutil.copy2(source,target)
    return dict(initialized=True,home=str(security.data_home()),client=str(output),granted=False)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['stdio','http','bridge','init','check','client-add','config','browser-stdio','seat-agent','dashboard','setup','seat','upgrade'],nargs='?',default='stdio')
    parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--bridge-port',type=int)
    parser.add_argument('--register-ui',action='store_true')
    parser.add_argument('--client-name')
    parser.add_argument('--policy', choices=['local', 'human'], default=None,
                        help='Policy to include in generated MCP client configuration')
    parser.add_argument('--browser-fixture', choices=('controls', 'secondary'),
                        help='Explicitly select a fixed, offline browser session target')
    parser.add_argument('--browser-url',
                        help='Explicitly authorize an opted-in loopback HTTP test site')
    parser.add_argument('--browser-web',
                        help='Open an approved URL in an isolated visual browser')
    parser.add_argument('--browser-allow-origin', action='append', default=[],
                        help='Allow another web origin in this visual browser session')
    parser.add_argument('--browser-engine', choices=BROWSER_ENGINES,
                        help='Select the headless web browser (default: chromium)')
    parser.add_argument('--browser-preview', action='store_true',
                        help='Serve a read-only local live preview for this web session')
    parser.add_argument('--backend', choices=['auto', 'bg_window', 'cdp_browser', 'remote_seat', 'bg_desktop', 'foreground'],
                        help='Default execution backend for config/setup generation (v1.5.0+)')
    parser.add_argument('--client', choices=['claude-desktop', 'claude-code', 'cursor', 'antigravity', 'codex'],
                        help='Target MCP client for `icon-control setup`')
    parser.add_argument('--profile', choices=['full', 'background', 'minimal', 'browser'], default='full',
                        help='Tool surface profile for config/setup (v1.5.3+)')
    parser.add_argument('--with-skill', action='store_true',
                        help='Also install the concise Agent Skill guide during `icon-control setup`')
    parser.add_argument('--dry-run', action='store_true', help='Preview config changes without writing')
    parser.add_argument('--undo', action='store_true', help='Restore latest client config backup')
    parser.add_argument('--no-open', action='store_true', help='Do not open browser automatically for dashboard')
    parser.add_argument('--seat-action', choices=['status', 'up', 'down', 'list'], default='status',
                        help='Action for `icon-control seat`')
    parser.add_argument('--seat-driver', choices=['auto', 'wsl', 'docker'], default='auto',
                        help='Isolated seat driver for `icon-control seat --seat-action up`')
    args=parser.parse_args()
    if args.browser_allow_origin and (args.command != 'browser-stdio' or args.browser_web is None):
        parser.error('--browser-allow-origin requires browser-stdio --browser-web')
    if args.browser_engine and (args.command != 'browser-stdio' or args.browser_web is None):
        parser.error('--browser-engine requires browser-stdio --browser-web')
    if args.browser_preview and (args.command != 'browser-stdio' or args.browser_web is None):
        parser.error('--browser-preview requires browser-stdio --browser-web')
    if args.command == 'browser-stdio':
        options = (args.browser_fixture, args.browser_url, args.browser_web)
        if sum(value is not None for value in options) != 1:
            parser.error('browser-stdio requires --browser-fixture, --browser-url or --browser-web, exactly one')
        try:
            if args.browser_web is not None:
                from computer_mcp.browser_network import web_origin
                from computer_mcp.browser_web import run_web_stdio
                try:
                    origins = frozenset(map(web_origin, [args.browser_web, *args.browser_allow_origin]))
                except ValueError as exc:
                    parser.error(str(exc))
                asyncio.run(run_web_stdio(args.browser_web, origins, args.browser_engine or "chromium",
                                          preview=args.browser_preview))
            else:
                from computer_mcp.browser_session import run_stdio as run_browser
                from computer_mcp.browser_test_site import LocalTestSite
                try:
                    local_site = LocalTestSite(args.browser_url) if args.browser_url is not None else None
                except ValueError as exc:
                    parser.error(str(exc))
                asyncio.run(run_browser(args.browser_fixture, local_site))
        except ImportError as exc:
            if exc.name != 'playwright':
                raise
            parser.exit(1, 'Install the icon-control[browser] extra for browser-stdio\n')
        return 0
    if any(value is not None for value in (args.browser_fixture, args.browser_url, args.browser_web)):
        parser.error('browser options are only supported by browser-stdio')
    if not _has_desktop_backend and args.command in {'stdio', 'http', 'bridge', 'check'}:
        parser.error('Native desktop mode requires Windows. Use browser-stdio for isolated web operation.')
    if args.command=='config':
        # No credential provisioning, grants or stop-state changes.
        from computer_mcp import policy, backends
        env = dict(ICON_CONTROL_HOME=str(security.data_home()),
                   ICON_CONTROL_POLICY=args.policy or policy.mode())
        if args.backend:
            env['ICON_CONTROL_BACKEND'] = args.backend
        elif backends.configured_backend() != 'auto':
            env['ICON_CONTROL_BACKEND'] = backends.configured_backend()
        if args.profile and args.profile != 'full':
            env['ICON_CONTROL_PROFILE'] = args.profile
        client = dict(command=str(Path(sys.executable).absolute()),
                      args=['-m', 'computer_mcp.launcher', 'stdio'],
                      env=env)
        print(json.dumps({'mcpServers': {'icon-control': client}}, ensure_ascii=False, indent=2))
        return 0
    if args.command == 'setup':
        if not args.client:
            parser.error('setup requires --client (claude-desktop|claude-code|cursor|antigravity|codex)')
        from computer_mcp import setup_clients
        out = setup_clients.setup_client(
            args.client,
            backend=args.backend or 'auto',
            profile=args.profile or 'full',
            policy_mode=args.policy,
            with_skill=args.with_skill,
            dry_run=args.dry_run,
            undo=args.undo,
        )
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get('ok') else 1
    if args.command == 'upgrade':
        from urllib import request as _urlreq
        repo = os.environ.get('ICON_CONTROL_RELEASE_REPO', 'ngwddd/icon-control')
        api_url = f'https://api.github.com/repos/{repo}/releases/latest'
        try:
            req = _urlreq.Request(api_url, headers={'Accept': 'application/vnd.github+json', 'User-Agent': f'icon-control/{__version__}'})
            with _urlreq.urlopen(req, timeout=8) as resp:
                rel = json.loads(resp.read().decode('utf-8', errors='replace'))
            latest_tag = str(rel.get('tag_name') or '')
            latest_ver = latest_tag.lstrip('v')
            whl = next((a for a in (rel.get('assets') or []) if str(a.get('name', '')).endswith('.whl')), None)
            sums = next((a for a in (rel.get('assets') or []) if str(a.get('name', '')) == 'SHA256SUMS.txt'), None)
            def _ver_key(v: str):
                import re as _re
                return tuple(int(x) for x in _re.findall(r'\d+', v)[:4])
            up_to_date = bool(latest_ver) and _ver_key(__version__) >= _ver_key(latest_ver)
            out = {
                'ok': True,
                'current_version': __version__,
                'latest_version': latest_ver or None,
                'latest_tag': latest_tag or None,
                'up_to_date': up_to_date,
                'release_url': rel.get('html_url'),
                'wheel_url': whl.get('browser_download_url') if whl else None,
                'sha256sums_url': sums.get('browser_download_url') if sums else None,
                'install_command': (
                    f'python -m pip install --upgrade "{whl["browser_download_url"]}"'
                    if (whl and not up_to_date) else None
                ),
            }
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        except Exception as exc:
            print(json.dumps({'ok': False, 'current_version': __version__, 'error': f'{type(exc).__name__}: {exc}'}, ensure_ascii=False, indent=2))
            return 1
    if args.command == 'seat':
        from computer_mcp.backends import seat_orchestrator
        if args.seat_action == 'up':
            out = seat_orchestrator.seat_up(driver=args.seat_driver, port=args.port if args.port != 8000 else None)
        elif args.seat_action == 'down':
            out = seat_orchestrator.seat_down()
        elif args.seat_action == 'list':
            out = {'ok': True, 'seats': seat_orchestrator.list_saved_seats()}
        else:
            out = {'ok': True, **seat_orchestrator.drivers_status()}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get('ok') else 1
    if args.command == 'dashboard':
        import time as _time
        import webbrowser
        from computer_mcp import live_preview
        started = live_preview.start()
        print(json.dumps(started, ensure_ascii=False, indent=2), flush=True)
        if not args.no_open and started.get('preview_url'):
            try:
                webbrowser.open(started['preview_url'])
            except Exception:
                pass
        try:
            while True:
                _time.sleep(0.5)
        except KeyboardInterrupt:
            live_preview.stop()
        return 0
    if args.command=='init':print(json.dumps(initialize(args.bridge_port,args.register_ui)));return 0
    if args.command=='client-add':
        print(json.dumps(add_http_client(args.client_name)));return 0
    if args.command=='check':
        from computer_mcp import tool_registry,permission
        from computer_mcp.runtime_contract import describe
        print(json.dumps(dict(version=__version__,tools=tool_registry.summary(),runtime_contract=describe(),permission=permission.status())));return 0
    if args.command=='bridge':
        from computer_mcp.permission_bridge import main as bridge_main
        sys.argv=[sys.argv[0],'--port',str(args.bridge_port or (security.bridge_port() if args.port==8000 else args.port))]
        return bridge_main()
    from computer_mcp import mcp
    from computer_mcp import process_registry
    process_registry.register_current()
    if args.command=='http':asyncio.run(mcp.run_http(args.host,args.port))
    elif args.command=='seat-agent':asyncio.run(mcp.run_http(args.host,args.port))
    else:
        # v1.4.0 headless: the local policy needs no consent host, no tray and
        # no bridge. Only the human-approval mode starts that background host.
        from computer_mcp import policy
        if not policy.is_local():
            try:
                from computer_mcp import consent_ipc
                consent_ipc.ensure_background_host()
            except Exception:
                pass
        asyncio.run(mcp.run_stdio())
    return 0

if __name__=='__main__':raise SystemExit(main())

