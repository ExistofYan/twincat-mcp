import calendar, os, re, sys, json, time, atexit
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as c
import network, startup
from tools import (libtypes, xmltool, environment, xae, projects, analysis, generate, workspace, automation, monitor, control, fast, visu,
                   engineering, mapping, edit, attach, runtime, jobs, repair, review, system, parts, cpp, plc, files, motion, devices, signals, motioncalc, audit, scopeio, bringup, drive, ioscan, pdo, servo, cppprog)
from transport.http_mcp import Service
from lib import console, crash, hostcheck, instance, offline, winobs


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


def ask_control(run=False):
    cfg = c.settings()
    if run and offline.enabled():
        if not cfg['control_available']:
            print('\nsettings.json 的 control_available 为 false：不提供运行命令。')
            return False
        print('\n本次开放 TwinCAT 运行命令：激活配置、Config、Run/重启、下载、启动/停止/复位 PLC、写 PLC 变量。只对本机 TwinCAT。')
        print('激活和重启会停下本机正在运行的 PLC 和轴。每次操作都要在这台电脑的弹窗中点“是”。写驱动器参数仍不提供。')
        c.RUN_SESSION = input('确认可以在这台电脑上运行，输入 CONTROL 开启，回车则不开启 > ').strip() == 'CONTROL'
        return c.RUN_SESSION
    if offline.enabled():
        print('\n离线工程助手模式：不提供激活、下载、启停、写变量等操作（settings.json 的 offline_mode）。')
        return False
    if not cfg['control_available'] or c.LEVEL < 3:
        return False
    print('\n运行控制（L4）：激活配置、登录下载、PLC 启停、Run/Config 切换、写变量。')
    print('开启后每次操作仍需在本机弹窗中点“是”。仅用于获准的测试设备。')
    return input('输入 CONTROL 开启，回车保持关闭 > ').strip() == 'CONTROL'


def which_service():
    """1, or the number of a further service next to the one that runs already."""
    if 1 in instance._held or instance.claim(1):
        return 1
    print('这个文件夹里已经有一个服务在运行。可以再开一个，给另一个 AI 会话单独用：有自己的端口和自己的 XAE，两边互不等待。')
    print('每个服务只做一个工程，不要让两个服务改同一个工程。多开一个 XAE 会多占内存。')
    if input('再开一个 = 直接回车，不开 = 输入 N > ').strip().upper() == 'N':
        raise SystemExit(0)
    for n in range(2, instance.MOST + 1):
        if instance.claim(n):
            instance.use(n)
            return n
    raise ValueError(f'已经开了 {instance.MOST} 个服务，不再多开')


def serve(mode, reset=False):
    cfg = c.settings()
    number = which_service()
    known = startup.choose(reset) if mode == 'start' else None
    if known:
        mode = known['mode']
    run = mode == 'control'
    if run:
        mode = 'lan' if input('装 AI 的电脑和装 TwinCAT 的是同一台吗？是 = 直接回车，不是（在局域网里的另一台）= 输入 2 > ').strip() == '2' else 'local'
    c.LAN = mode == 'lan'
    if c.LAN:
        host, peer, port = (known['host'], known['peer'], known['port']) if known else network.select()
        print('仅用于获准的隔离测试网。明文 HTTP，按来源 IP 限制，无用户认证。')
        c.LEVEL = known['level'] if known else 3 if run else ask_level(cfg['lan_default_level'])
    else:
        host = peer = '127.0.0.1'
        port = cfg['port']
        c.LEVEL = 3 if run else cfg['local_level']
    port += number - 1
    c.HOST_IP = host
    c.SHARE = c.LEVEL >= 1
    if known and offline.enabled():
        c.CONTROL = c.RUN_SESSION = known['control']
    else:
        c.CONTROL = ask_control(run)
    if c.CONTROL:
        c.LEVEL = 4
    with Service((host, port), peer) as http:
        url = f'http://{host}:{port}/mcp'
        entry = {'type': 'streamable_http', 'url': url, 'oauth': False, 'timeout': 300000,
                 'disabled': False, 'autoApprove': []}
        output = c.output_json('mcp.' + mode + '.json', {'mcpServers': {'twincat' if number == 1 else f'twincat{number}': entry}})
        atexit.register(automation.shutdown)
        lv = ' '.join(c.LEVEL_NAMES[i] for i in range(0, c.LEVEL + 1))
        print(f'\nTwinCAT Portable {c.VERSION} | {len(c.visible())} tools | 级别 {c.LEVEL}: {lv}')
        if number > 1:
            print(f'这是第 {number} 个服务。在另一个 AI 会话里用下面这个地址（端口 {port}），名称 twincat{number}；第一个会话的设置不用改。'
                  + (f'另一台电脑连不上时，这个端口也要在防火墙里放行：双击 open_firewall.bat，在“第几个服务”输入 {number}。' if c.LAN else ''))
        print(f'运行控制 {"ON（每次弹窗确认）" if c.CONTROL else "OFF"}')
        print(f'{url}   client={peer}\n配置片段 {output}\n审计日志 {c.ROOT / "output/audit.log"}\nCtrl+C 停止。', flush=True)
        if c.LEVEL >= 2 and cfg['xae'].get('prestart'):
            import threading
            winobs.start_monitor(automation.managed_pids)
            c.log('后台连接已打开的 XAE（不新开窗口）…' if cfg['xae']['prestart'] == 'reuse' else '后台预启动 XAE（复用已打开的，或新建一个）…')
            threading.Thread(target=automation.prestart, daemon=True).start()
        import threading
        from transport import http_mcp
        sys.unraisablehook = threading.excepthook = lambda e: c.log(f'内部错误：{e.exc_type.__name__} {e.exc_value}')
        threading.Thread(target=http_mcp.pulse, name='pulse', daemon=True).start()
        atexit.register(c.flush_log)
        console.no_selecting()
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


def last_commands(n=8):
    """The last run commands this service was asked for, refused ones included."""
    try:
        lines = Path(c.AUDIT_PATH or c.ROOT / 'output/audit.log').read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return []
    out = []
    for l in reversed(lines):
        try:
            x = json.loads(l)
        except ValueError:
            continue
        if isinstance(x, dict) and x.get('tool') in c.RUN_TOOLS | {'io_scan'}:
            out.append(x)
            if len(out) == n:
                break
    return out[::-1]


def xae_report():
    """Lines about the XAE processes that are left, and how XAE ended in the last 24 hours. Read-only."""
    names = {'visible': '窗口正常显示', 'hidden': '在运行，但窗口看不见', 'minimized': '窗口最小化了', 'no_window': '在运行，但没有窗口（正在启动，或者残留）', 'dialog': '停在对话框上，等人选择', 'busy': '没有响应（可能正在加载）', 'off_screen': '窗口在屏幕外面'}
    def local(utc):
        try:
            return time.strftime('%m-%d %H:%M:%S', time.localtime(calendar.timegm(time.strptime(utc, '%Y-%m-%d %H:%M:%S'))))
        except ValueError:
            return utc
    out, rows = [], winobs.snapshot()
    if rows is None:
        out.append('XAE 进程：没有读到')
    elif not rows:
        out.append('没有正在运行的 XAE')
    for r in rows or []:
        since = time.strftime('%m-%d %H:%M', time.localtime(r['created'] / 1e7 - 11644473600)) if r.get('created') else '未知'      # FILETIME
        out.append(f'XAE 进程 {r["pid"]}（{since} 启动）：{names.get(r["state"], r["state"])}' + (f'，标题“{r["title"]}”' if r.get('title') else ''))
        for d in r.get('dialogs') or []:
            out.append(f'  对话框“{d}”：请先处理它')
        if r['state'] in ('hidden', 'no_window', 'busy'):
            out.append('  打不开 XAE 可能和它有关：先等一分钟；仍这样，确认没有要保存的内容后，在任务管理器里结束它')
    try:
        ends = crash.read_events(300, 86400)
    except c.ToolError as e:
        ends = None
    if ends is None:
        out.append('XAE 崩溃记录：没有读到')
    else:
        out.append(f'最近 24 小时 XAE 崩溃或没有响应：{len(ends)} 次' + ('。双击 xae_crash_check.bat 查原因' if ends else ''))
        out += [f'  {local(r["time"])}  {r["signature"]}' for r in ends[:5]]
    return out


def stalls(days=7):
    """Times at which the window, the whole service or XAE stood still, from the records of all services in this folder."""
    since, found = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - days * 86400)), {}
    for n in range(1, instance.MOST + 1):
        for name in ('events.1.jsonl', 'events.jsonl'):
            try:
                lines = (instance.folder(n) / 'diag' / name).read_text(encoding='utf-8', errors='replace').splitlines()
            except OSError:
                continue
            for l in lines:
                if '"console_frozen"' not in l and '"service_stalled"' not in l and '"xae_queue"' not in l:
                    continue
                try:
                    x = json.loads(l)
                except ValueError:
                    continue
                if (x.get('time') or '') >= since:
                    kind = x['event'] if x['event'] != 'call' else 'xae_queue'
                    found.setdefault(kind, []).append((x['time'], x['seconds'] if kind != 'xae_queue' else (x.get('phases') or {}).get('xae_queue', 0)))
    say = {'console_frozen': '黑窗口停住显示（多半是被鼠标点过，标题有“选择”；4.9 起不影响 AI）', 'service_stalled': '整个服务停住（电脑睡眠、安全软件或 CPU 占满）', 'xae_queue': '几个请求排队等同一个 XAE'}
    out = []
    for k, text in say.items():
        rows = [r for r in found.get(k, []) if r[1] >= 2]
        if rows:
            worst = max(rows, key=lambda r: r[1])
            out.append(f'{text}：{len(rows)} 次，最长 {worst[1]:.0f} 秒（{worst[0]}）')
    return out or [f'最近 {days} 天没有记录']


def diagnose():
    """Read-only checks on the real machine: no XAE window, no PLC change."""
    c.LEVEL = 3
    print('TwinCAT MCP 诊断（只读：不打开 XAE、不改变 PLC）\n')
    e = environment.env()
    for k in ('platform', 'python', 'python_bits', 'xae_found', 'xae_path', 'registered', 'powershell', 'ads_dll',
              'local_netid', 'twincat_mode', 'ads_problem', 'build_dirs'):
        if k in e:
            print(f'  {k:14} {e[k]}')
    print('  本机 IP        ' + ('、'.join(network.addresses()) or '没有读到') + '（local_netid 是 TwinCAT 的编号，不是 IP）')
    print('\n[ADS]')
    try:
        st = monitor.status(851)
        print('  系统', st['system'].get('mode'), st['system'].get('device'))
        print('  PLC 851', st['plc'].get('state'), st['plc'].get('device', ''))
        if st.get('hint'):
            print('  提示', st['hint'])
    except c.ToolError as ex:
        print('  不可用：', ex.error, '|', ex.hint)
    print('\n[TwinCAT 能不能在这台电脑上运行]')
    for k, v in hostcheck.describe():
        print(f'  {k}：{v}')
    found = hostcheck.problems()
    for x in found:
        print(f'  × {x["why"]}\n    怎么办：{x["next"]}')
    if not found:
        print('  没有发现会妨碍运行的 Windows 设置（没有读到的项目不算通过）')
    seen = {}
    for x in hostcheck.read().get('events', []):
        seen.setdefault(re.sub(r'Timestamp:.*?ms ', '', x), x)
    for x in seen.values():
        print('  最近两小时的 TwinCAT 报错：', x[:300])
    print('\n[有没有卡住过]')
    for x in stalls():
        print('  ' + x)
    print('\n[XAE 打不打得开]')
    for x in xae_report():
        print('  ' + x)
    print('\n[最近的激活、登录、启停命令]（output/audit.log）')
    rows = last_commands()
    for x in rows:
        r = x.get('result') or {}
        print(f'  {x.get("time")}  {x.get("tool")}  ' + ('完成' if r.get('ok') else '没有成功 ' + str(r.get('code') or '')) + f'  {r.get("verdict") or ""}')
    if not rows:
        print('  没有记录：在这个文件夹里启动的服务还没有收到过这些命令')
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
    if mode in ('start', 'local', 'lan', 'control'):
        serve(mode, 'reset' in sys.argv[2:])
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
        raise ValueError('start | local | lan | control | firewall | selftest | onsite | crash | bench | bench_tools | diagnose | docs | pack')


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
