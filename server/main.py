import os, sys, json, atexit
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as c
import network
from tools import (libtypes, xmltool, environment, xae, projects, analysis, generate, workspace, automation, monitor, control, fast, visu,
                   engineering, mapping, edit, runtime, jobs, repair, review, system, parts, cpp, plc, files, motion, devices, signals, motioncalc, audit, scopeio)
from transport.http_mcp import Service
from lib import offline, winobs


def ask_level(default):
    print('开放级别：')
    for k in range(4):
        print(f'  {k} = {c.LEVEL_NAMES[k] if k == 0 else " ".join(c.LEVEL_NAMES[i] for i in range(1, k + 1))}')
    raw = input(f'输入 0-3 [回车用 {default}] > ').strip()
    if raw == '':
        return default
    if raw not in ('0', '1', '2', '3'):
        raise ValueError('开放级别只能是 0-3')
    return int(raw)


def ask_control():
    cfg = c.settings()
    if offline.enabled():
        print('\n离线工程助手模式：不提供激活、下载、启停、写变量等操作（settings.json 的 offline_mode）。')
        return False
    if not cfg['control_available'] or c.LEVEL < 3:
        return False
    print('\n运行控制（L4）：激活配置、登录下载、PLC 启停、Run/Config 切换、写变量。')
    print('开启后每次操作仍需在本机弹窗中点“是”。仅用于获准的测试设备。')
    return input('输入 CONTROL 开启，回车保持关闭 > ').strip() == 'CONTROL'


def serve(mode):
    cfg = c.settings()
    c.LAN = mode == 'lan'
    if c.LAN:
        host, peer, port = network.select()
        print('仅用于获准的隔离测试网。明文 HTTP，按来源 IP 限制，无用户认证。')
        c.LEVEL = ask_level(cfg['lan_default_level'])
    else:
        host = peer = '127.0.0.1'
        port = cfg['port']
        c.LEVEL = cfg['local_level']
    c.SHARE = c.LEVEL >= 1
    c.CONTROL = ask_control()
    if c.CONTROL:
        c.LEVEL = 4
    with Service((host, port), peer) as http:
        url = f'http://{host}:{port}/mcp'
        entry = {'type': 'streamable_http', 'url': url, 'oauth': False, 'timeout': 300000,
                 'disabled': False, 'autoApprove': []}
        output = c.output_json('mcp.' + mode + '.json', {'mcpServers': {'twincat': entry}})
        atexit.register(automation.shutdown)
        lv = ' '.join(c.LEVEL_NAMES[i] for i in range(0, c.LEVEL + 1))
        print(f'\nTwinCAT Portable {c.VERSION} | {len(c.visible())} tools | 级别 {c.LEVEL}: {lv}')
        print(f'运行控制 {"ON（每次弹窗确认）" if c.CONTROL else "OFF"}')
        print(f'{url}   client={peer}\n配置片段 {output}\n审计日志 {c.ROOT / "output/audit.log"}\nCtrl+C 停止。', flush=True)
        if c.LEVEL >= 2 and cfg['xae'].get('prestart'):
            import threading
            winobs.start_monitor(automation.managed_pids)
            c.log('后台连接已打开的 XAE（不新开窗口）…' if cfg['xae']['prestart'] == 'reuse' else '后台预启动 XAE（复用已打开的，或新建一个）…')
            threading.Thread(target=automation.prestart, daemon=True).start()
        http.serve_forever()


def write_docs():
    """Regenerate docs/工具清单.md from the registry."""
    names = {0: 'L0 基础', 1: 'L1 工程', 2: 'L2 XAE', 3: 'L3 监视', 4: 'L4 控制'}
    lines = ['# 工具清单（自动生成）', '', f'版本 {c.VERSION}，共 {len(c.TOOLS)} 个工具。级别累进：服务启动时选择的级别及以下的工具才会出现在 tools/list 中。L4 需要启动时输入 CONTROL，且每次调用在离线机弹窗确认。', '',
             '| 级别 | 分组 | 工具 | 参数（*必填） | 说明 |', '|---|---|---|---|---|']
    for name, (meta, fn, group, lv) in sorted(c.TOOLS.items(), key=lambda x: (x[1][3], x[1][2], x[0])):
        props = meta['inputSchema']['properties']
        req = meta['inputSchema']['required']
        ps = ', '.join(('*' if k in req else '') + k for k in props) or '无'
        lines.append(f'| {names[lv]} | {group} | {name} | {ps} | {meta["description"]} |')
    (c.ROOT / 'docs/工具清单.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('written docs/工具清单.md', len(c.TOOLS))


def diagnose():
    """Read-only checks on the real machine: no XAE window, no PLC change."""
    c.LEVEL = 3
    print('TwinCAT MCP 诊断（只读：不打开 XAE、不改变 PLC）\n')
    e = environment.env()
    for k in ('platform', 'python', 'python_bits', 'xae_found', 'xae_path', 'registered', 'powershell', 'ads_dll',
              'local_netid', 'twincat_mode', 'ads_problem', 'build_dirs'):
        if k in e:
            print(f'  {k:14} {e[k]}')
    print('\n[ADS]')
    try:
        st = monitor.status(851)
        print('  系统', st['system'].get('mode'), st['system'].get('device'))
        print('  PLC 851', st['plc'].get('state'), st['plc'].get('device', ''))
        if st.get('hint'):
            print('  提示', st['hint'])
    except c.ToolError as ex:
        print('  不可用：', ex.error, '|', ex.hint)
    print('\n[XAE 工作进程]')
    try:
        print('  ping', automation.BRIDGE.call('ping', timeout=90))
        print('  status', automation.BRIDGE.call('status', timeout=30))
    except c.ToolError as ex:
        print('  失败：', ex.code, ex.error, '|', ex.hint, getattr(ex, 'extra', ''))
    finally:
        automation.BRIDGE.stop()
    print('\n诊断结束。')



def main(mode):
    if mode in ('local', 'lan'):
        serve(mode)
    elif mode == 'firewall':
        network.firewall()
    elif mode == 'selftest':
        import runpy
        runpy.run_path(str(c.ROOT / 'tests/check.py'), run_name='__main__')
    elif mode == 'onsite':
        import runpy
        runpy.run_path(str(c.ROOT / 'tests/onsite.py'), run_name='__main__')
    elif mode == 'crash':
        import runpy
        runpy.run_path(str(c.ROOT / 'scripts/crash_check.py'), run_name='__main__')
    elif mode == 'bench_tools':
        import runpy
        sys.argv = [sys.argv[0]] + sys.argv[2:]
        runpy.run_path(str(c.ROOT / 'tests/bench_tools.py'), run_name='__main__')
    elif mode == 'docs':
        write_docs()
    elif mode == 'diagnose':
        diagnose()
    else:
        raise ValueError('local | lan | firewall | selftest | onsite | crash | bench_tools | diagnose | docs')


if __name__ == '__main__':
    try:
        main(sys.argv[1] if len(sys.argv) > 1 else 'selftest')
    except KeyboardInterrupt:
        print('Stopped.')
    except Exception as e:
        print('ERROR:', str(e) + (' | ' + e.hint if getattr(e, 'hint', '') else ''), file=sys.stderr)
        if getattr(e, 'winerror', 0) == 10048:
            print('端口已被占用。先关闭旧版 server_http.py 或修改 config/settings.json。', file=sys.stderr)
        sys.exit(1)
