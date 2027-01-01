"""Selftest part 18: opening XAE quickly again, the local target, windows that do not block, start.bat. Own questions S01-.
TCMCP_SELFTEST=check_v46 [TCMCP_IOQ=S03]. XAE, windows and TwinCAT are simulated: everything here is MOCK."""
import builtins, contextlib, io, os, shutil, tempfile, time
from pathlib import Path
import common as c
import network, startup
from check_v3 import Kit
from check_v45 import Rig
from fake_machine import On
from lib import crash, fs
from tools import automation
from tools.automation import BRIDGE

Q = []


def q(no, title):
    def deco(fn):
        Q.append((no, title, fn))
        return fn
    return deco


def crashed(op, hours):
    crash._keep({'crashes': [{'at': time.time() - hours * 3600, 'time': '', 'op': op, 'gentle': False, 'solution': None, 'signature': None}]})


@q('S01', '打开工程时刚崩溃过：慢速打开；超过一天，或崩溃发生在编译时：按正常速度；隔天又崩溃过的电脑一周内保持慢速')
def _(r, k):
    old = crash.history()
    try:
        out = []
        for op, h in (('open', 1), ('new_project', 23), ('start', 1), ('open', 25), ('build', 1)):
            crashed(op, h)
            out.append(crash.gentle())
        crash._keep({'crashes': [{'at': time.time() - d * 86400, 'op': 'open'} for d in (5, 2)]})
        again = crash.gentle()
        crash._keep({'crashes': [{'at': time.time() - d * 86400, 'op': 'open'} for d in (12, 9)]})
        return out == [True, True, True, False, False] and again and not crash.gentle()
    finally:
        crash._keep(old)


@q('S02', 'Windows 事件日志里有前几天的 XAE 崩溃：不会让每次打开都变慢')
def _(r, k):
    old, src = crash.history(), crash.SOURCE
    try:
        crash._keep({})
        crash.SOURCE = lambda: (_ for _ in ()).throw(AssertionError('not asked'))
        return crash.gentle() is False
    finally:
        crash.SOURCE = src
        crash._keep(old)


def local_target(r, k):
    r.open(boxes=[])
    BRIDGE.call('target_set', {'netid': '127.0.0.1.1.1'})
    k.call('xae_build')
    k.t.POPUPS.clear()


@q('S03', '工程目标写成 127.0.0.1.1.1（本机）：能激活并运行，仍要在本机弹窗点“是”')
def _(r, k):
    local_target(r, k)
    with On() as m:
        x = k.call('plc_deploy')
        return x['success'] and len(k.t.POPUPS) == 1 and 'activate' in str(m.ops)


@q('S04', '同样的目标：能登录')
def _(r, k):
    local_target(r, k)
    with On():
        k.call('plc_deploy')
        x = k.call('xae_plc_login')
        return x['login'] and x['success']


@q('S05', '同样的目标：能扫描 IO')
def _(r, k):
    r.open()
    BRIDGE.call('target_set', {'netid': '127.0.0.1.1.1'})
    x = r.scan()
    return x.get('box_count') == 6


@q('S06', '目标是别的控制器：照旧拒绝，不弹窗')
def _(r, k):
    local_target(r, k)
    BRIDGE.call('target_set', {'netid': '5.9.9.9.1.1'})
    with On() as m:
        return [k.err(n)['code'] for n in ('plc_deploy', 'xae_activate', 'xae_plc_login')] == ['TARGET_NOT_ALLOWED'] * 3 and not m.ops and not k.t.POPUPS


ASK = {'title': 'Find', 'text': ['Find what'], 'buttons': ['Find Next', 'Replace']}


@q('S07', 'XAE 上开着不影响操作的小窗口：照常激活')
def _(r, k):
    local_target(r, k)
    pid = k.desk.rows()[0]['pid']
    k.desk.change(pid, state='dialog', dialog=dict(ASK, modal=False))
    try:
        with On():
            return k.call('xae_activate')['success']
    finally:
        k.desk.change(pid, state='visible', dialog=None)


@q('S08', '真正挡住 XAE 的对话框：不激活，并说出标题')
def _(r, k):
    local_target(r, k)
    pid = k.desk.rows()[0]['pid']
    k.desk.change(pid, state='dialog', dialog=dict(ASK, title='Save?'))
    try:
        with On() as m:
            e = k.err('xae_activate')
            return e['code'] == 'XAE_DIALOG' and 'Save?' in e['error'] and not m.ops
    finally:
        k.desk.change(pid, state='visible', dialog=None)


# ------------------------------------------------------------------ the project that is open in XAE
def mine(r, k, *pids):
    """The person has opened the project in XAE by hand; it is not in the workspace."""
    r.open(boxes=[])
    src = fs.resolve(r.sln)[1].parent
    k.fresh(4)
    c.settings()['offline_mode'], c.RUN_SESSION, c.CONTROL = True, True, True
    k.t.POPUPS.clear()
    out = []
    for pid in pids or (501,):
        d = Path(tempfile.mkdtemp()) / 'Line'
        shutil.copytree(src, d)
        k.desk.add(pid, str(d / 'DemoMachine.sln'))
        out.append(d)
    return out


def files(d):
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob('*') if p.is_file()}


@q('S13', '用户自己在 XAE 里打开的工程：直接激活，不用副本，不另开 XAE；文件不变，做完放开这个 XAE')
def _(r, k):
    d, = mine(r, k)
    was = files(d)
    with On() as m:
        x = k.call('xae_activate')
    return (x['success'] and x['project'] == str(d / 'DemoMachine.sln') and len(k.t.POPUPS) == 1 and str(d) in k.t.POPUPS[0][1] and '不是副本' in k.t.POPUPS[0][1] and '真实电机' in k.t.POPUPS[0][1]
            and k.n('launches') == 0 and files(d) == was and not BRIDGE.alive() and BRIDGE.only is None and c.STATE['solution'] is None and [y['pid'] for y in k.desk.rows()] == [501])


@q('S14', '同样的工程：plc_deploy、登录也直接可用')
def _(r, k):
    mine(r, k)
    with On() as m:
        a, b = k.call('plc_deploy'), k.call('xae_plc_login')
        return a['success'] and b['success'] and b['login'] and k.n('launches') == 0 and len(k.t.POPUPS) == 2


@q('S15', '两个 XAE 都打开着工程：问用哪一个，指定 pid 后执行')
def _(r, k):
    a, b = mine(r, k, 501, 502)
    with On() as m:
        e = k.err('xae_activate')
        ok = e['code'] == 'XAE_AMBIGUOUS' and len(e['candidates']) == 2 and not m.ops and not k.t.POPUPS
        return ok and k.call('xae_activate', pid=502)['project'] == str(b / 'DemoMachine.sln')


@q('S16', '本机的人点“否”，或工程目标是别的控制器：不激活，并放开 XAE')
def _(r, k):
    mine(r, k)
    k.t.ANSWER['yes'] = False
    with On() as m:
        a = k.err('xae_activate')['code'] == 'NOT_CONFIRMED' and not m.ops and not BRIDGE.alive()
        k.t.ANSWER['yes'] = True
        k.t.POPUPS.clear()
        old, automation._local_netid = automation._local_netid, lambda: '9.9.9.9.1.1'
        try:
            b = k.err('xae_activate')['code'] == 'TARGET_NOT_ALLOWED' and not m.ops and not k.t.POPUPS and BRIDGE.only is None
        finally:
            automation._local_netid = old
        return a and b


@q('S17', '用户自己的工程：写程序、改配置的工具仍然不能碰它')
def _(r, k):
    d, = mine(r, k)
    was = files(d)
    a = k.err('xae_start', pid=501)['code'] == 'XAE_OTHER_PROJECT'
    b = k.err('xae_build')['code'] in ('NO_SOLUTION', 'XAE_NOT_STARTED')
    BRIDGE.only = -1
    try:
        BRIDGE.call('status')
        e = None
    except c.ToolError as x:
        e = x.code
    finally:
        BRIDGE.only = None
    return a and b and e == 'XAE_BUSY' and files(d) == was


@q('S18', '重新启动服务后直接激活：接上原来的 XAE，自动编译，不重新打开工程，不另开 XAE')
def _(r, k):
    r.open(boxes=[])
    k.restart_service()
    k.t.POPUPS.clear()
    n, o = k.n('launches'), k.n('opens')          # the stand-in counts the connection to a running XAE as one; loading the project again would be a second
    with On() as m:
        x = k.call('xae_activate')
        return x['success'] and k.n('launches') == n and k.n('opens') == o + 1 and len(k.t.POPUPS) == 1 and len(k.desk.rows()) == 1


@q('S19', 'XAE 里什么都没打开：说清楚，不启动 XAE')
def _(r, k):
    k.fresh(4)
    c.settings()['offline_mode'], c.RUN_SESSION, c.CONTROL = True, True, True
    with On() as m:
        return k.err('xae_activate')['code'] == 'NO_SOLUTION' and k.n('launches') == 0 and not m.ops


# ------------------------------------------------------------------ start.bat
@contextlib.contextmanager
def typed(*answers, key=False):
    """What the person types. Asking for more than that is an error."""
    left, asked = list(answers), []

    def fake(prompt=''):
        asked.append(prompt)
        return left.pop(0)
    old = builtins.input, startup.pressed, network.route_to
    builtins.input, startup.pressed, network.route_to = fake, lambda s: key, lambda peer: '192.168.1.10'
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            yield asked
    finally:
        builtins.input, startup.pressed, network.route_to = old


@contextlib.contextmanager
def answers_file():
    old, startup.FILE = startup.FILE, Path(tempfile.mkdtemp()) / 'start.json'
    c.settings()['offline_mode'] = True
    try:
        yield startup.FILE
    finally:
        startup.FILE = old


@q('S20', 'start.bat：第一次问，以后不用 AI 激活时一个问题也不问')
def _(r, k):
    with answers_file():
        with typed('2', '192.168.1.20', 'y', ''):
            a = startup.choose()
        with typed() as asked:
            b = startup.choose()
        return a == b and not asked and a == {'mode': 'lan', 'host': '192.168.1.10', 'peer': '192.168.1.20', 'port': c.settings()['port'], 'level': 3, 'control': False}


@q('S21', '激活、登录等命令：每次启动都要重新输入 CONTROL，不会记住')
def _(r, k):
    with answers_file() as f:
        with typed('', 'Y', 'CONTROL'):
            a = startup.choose()
        with typed(''):
            b = startup.choose()
        with typed('CONTROL'):
            d = startup.choose()
        return [x['control'] for x in (a, b, d)] == [True, False, True] and 'CONTROL' not in f.read_text(encoding='utf-8') and '"control"' not in f.read_text(encoding='utf-8')


@q('S22', '另一台电脑没有明确允许：只给基础查询，也不问 CONTROL；control_available=false 时不问')
def _(r, k):
    with answers_file():
        with typed('2', '', ''):
            a = startup.choose()
    old, c.settings()['control_available'] = c.settings()['control_available'], False
    try:
        with answers_file():
            with typed(''):
                b = startup.choose()
    finally:
        c.settings()['control_available'] = old
    return a['level'] == c.settings()['lan_default_level'] == 0 and not a['control'] and not b['control']


@q('S23', '记录损坏、按键修改或 reset：重新询问')
def _(r, k):
    with answers_file() as f:
        f.write_text('{"mode": "lan", "full": "yes"}', encoding='utf-8')
        ok = startup.load() is None
        with typed('', ''):
            startup.choose()
        with typed('2', '192.168.1.20', 'Y', '', key=True):
            ok = ok and startup.choose()['mode'] == 'lan'
        with typed('', ''):
            return ok and startup.choose(reset=True)['mode'] == 'local'


def run(t, s):
    k = Kit(t, s)
    t.section(f'v4.6 恢复打开速度、本机目标、不挡操作的窗口、start.bat：自出 {len(Q)} 题（模拟）')
    only = {x for x in os.environ.get('TCMCP_IOQ', '').split(',') if x}
    r = Rig(k)
    try:
        for no, title, fn in Q:
            if only and no not in only:
                continue
            try:
                good = fn(r, k)
            except Exception as e:
                good, title = False, f'{title}：{type(e).__name__} {str(e)[:900]}'
            if not good and os.environ.get('TCMCP_KEEP_GOING'):
                print('  BAD', no, title)
                continue
            k.ok(good, f'{no} {title}')
    finally:
        k.t.ANSWER['yes'] = True
        c.RUN_SESSION = c.CONTROL = False
        k.fresh(3)
