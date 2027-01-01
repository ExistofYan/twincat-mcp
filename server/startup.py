"""start.bat: asks once, remembers the answers, and from then on starts without questions.

The answers are kept outside the program folder (%LOCALAPPDATA%\\TwinCAT_MCP\\start.json), so a new version starts the same way.
The run commands are never opened from memory: the person at this PC types CONTROL at each start that needs them, and every
command still needs a Yes in the window on this PC. control_available=false in settings.json hides the question.
"""
import json, os, time
from pathlib import Path
import common as c
import network
from lib import offline

FILE = None              # tests put a path here
WAIT_S = 3
FULL = 3                 # change project copies, use XAE, read live values


def path():
    if FILE is not None:
        return Path(FILE)
    base = os.environ.get('LOCALAPPDATA')
    return Path(base) / 'TwinCAT_MCP/start.json' if base else c.output_dir() / 'state/start.json'


def load():
    """The saved answers, or None when there are none or they do not make sense."""
    try:
        d = json.loads(path().read_text(encoding='utf-8'))
        if d['mode'] not in ('local', 'lan') or type(d['full']) is not bool or type(d['ask_run']) is not bool:
            return None
        return {'mode': d['mode'], 'full': d['full'], 'ask_run': d['ask_run'], 'peer': network.validate(d['peer']) if d['mode'] == 'lan' else None}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def save(d):
    p = path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        t = p.with_suffix('.tmp')
        t.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(t, p)
        return True
    except OSError as e:
        print(f'设置没有保存（{type(e).__name__}），下次启动会再问一次。')
        return False


def pressed(seconds):
    """Has somebody pressed a key in the meantime?"""
    if os.name != 'nt':
        return False
    import msvcrt
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if msvcrt.kbhit():
            while msvcrt.kbhit():
                msvcrt.getwch()
            return True
        time.sleep(0.05)
    return False


def ask():
    print('第一次启动，回答几个问题，以后双击 start.bat 就直接启动。\n')
    d = {'mode': 'lan' if input('装 AI 的电脑和装 TwinCAT 的是同一台吗？是 = 直接回车，不是 = 输入 2 > ').strip() == '2' else 'local', 'peer': None, 'full': True, 'ask_run': False}
    if d['mode'] == 'lan':
        old = c.settings()['suggested_client']
        d['peer'] = network.validate(input(f'装 AI 的那台电脑的 IPv4 [回车用 {old}] > ') or old)
        d['full'] = input(f'允许 {d["peer"]} 上的 AI 改工程副本、操作 XAE、读在线值吗？允许 = 输入 Y，只给基础查询 = 直接回车 > ').strip().upper() == 'Y'
    if d['full'] and offline.enabled() and c.settings()['control_available']:
        d['ask_run'] = input('要用 AI 激活、登录、启停 PLC 或扫描 IO 吗？要 = 输入 Y（每次启动时再确认），不要 = 直接回车 > ').strip().upper() == 'Y'
    return d


def choose(reset=False):
    """-> {'mode', 'host', 'peer', 'port', 'control'}"""
    d = None if reset else load()
    if d:
        print(f'使用上次的设置：AI 在{"这台电脑" if d["mode"] == "local" else "另一台电脑 " + d["peer"]}，权限：{"改工程副本、操作 XAE、读在线值" if d["full"] else "基础查询"}')
        if os.name == 'nt':
            print(f'要修改，请在 {WAIT_S} 秒内按任意键…', flush=True)
        if pressed(WAIT_S):
            d = None
    if not d:
        d = ask()
        save(d)
    now = False
    if d['full'] and d['ask_run'] and offline.enabled() and c.settings()['control_available']:
        print('激活和重启会停下正在运行的 PLC 和轴；每个命令仍要在这台电脑的弹窗中点“是”。')
        now = input('这次开放激活、登录、启停 PLC、扫描 IO 吗？输入 CONTROL 开放，直接回车不开放 > ').strip() == 'CONTROL'
    port = c.settings()['port']
    host = peer = '127.0.0.1'
    if d['mode'] == 'lan':
        peer = d['peer']
        host = network.route_to(peer)
        if not host or host == peer:
            raise ValueError(f'找不到通往 {peer} 的网卡：检查网线和两台电脑的 IP；AI 电脑的 IP 变了就按任意键重新设置')
    return {'mode': d['mode'], 'host': host, 'peer': peer, 'port': port, 'level': FULL if d['full'] else c.settings()['lan_default_level'], 'control': now}
