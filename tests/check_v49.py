"""Selftest part 22: a console window that stands still, several AI sessions at one XAE, a XAE that crashes, faster changes of an existing project.
Own questions T01-. TCMCP_SELFTEST=check_v49 [TCMCP_IOQ=T03]. XAE and the desktop are simulated: everything here is MOCK."""
import http.client, json, os, shutil, tempfile, threading, time, zipfile
from pathlib import Path
import common as c
import main as program
from check_v3 import Kit
from check_v41 import SIG, _side, plan
from check_v45 import Rig
from check_v46 import mine
from check_v48 import change, main_of, own
from fake_machine import On
from lib import console, crash, diag, fs, instance, sessions, tcobj, winobs
from tools import automation
from tools.automation import BRIDGE

Q = []


def q(no, title):
    def deco(fn):
        Q.append((no, title, fn))
        return fn
    return deco


class Ai:
    """One AI session with its own id."""
    def __init__(self, k, sid):
        self.k, self.sid = k, sid

    def raw(self, _tool, **kw):
        _, r = self.k.t.roundtrip(self.k.s, dict(jsonrpc='2.0', id=1, method='tools/call', params={'name': _tool, 'arguments': kw}), {'Mcp-Session-Id': self.sid})
        return dict(json.loads(r['result']['content'][0]['text']), _isError=r['result']['isError'])

    call = Kit.call
    err = Kit.err


def two(k, prefix):
    """Two sessions, each with a project copy of its own."""
    k.fresh(4)
    a, b = Ai(k, 'session-a'), Ai(k, 'session-b')
    out = []
    for ai, n in ((a, 'A'), (b, 'B')):
        ai.call('project_checkout', source='DemoMachine', name=prefix + n)
        out.append(f'workspace/{prefix}{n}/DemoMachine.sln')
    return a, b, *out


class Trace:
    """What reaches XAE, by which thread, and which solution is open."""
    def __enter__(self):
        self.rows, real = [], BRIDGE._call

        def call(op, args, timeout):
            self.rows.append((threading.get_ident(), op, (args or {}).get('path') or c.STATE.get('solution')))
            return real(op, args, timeout)
        BRIDGE._call = call
        return self

    def __exit__(self, *a):
        del BRIDGE._call


def at_once(*jobs):
    out = [None] * len(jobs)

    def run(i, f):
        t = time.monotonic()
        try:
            r = f()
        except Exception as e:
            r = {'_error': str(e)[:600]}
        out[i] = (r, time.monotonic() - t)
    ts = [threading.Thread(target=run, args=x) for x in enumerate(jobs)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    return out


# ------------------------------------------------------------------ the window
@q('T01', '黑窗口停住显示时，AI 的请求照常回答；恢复后把停住期间的记录补上，why_slow 说明停过多久')
def _(r, k):
    k.fresh(3)
    go, lines = threading.Event(), []
    c.SINK, c.QUIET = lambda t: (go.wait(30), lines.append(t)), False
    try:
        slow = 0
        for i in range(150):
            t = time.monotonic()
            k.call('server_status' if i % 2 else 'project_list')
            slow = max(slow, time.monotonic() - t)
        time.sleep(c.FROZEN_S)
        stuck, said = c.console_stuck(), k.call('why_slow')
        go.set()
        c.flush_log(5)
        time.sleep(0.2)
        after = k.call('why_slow')
    finally:
        go.set()
        c.QUIET = True
        c.flush_log(5)
        c.SINK = None
    return slow < 2 and stuck >= c.FROZEN_S and said['console_frozen']['now_s'] > 0 and len(lines) >= 150 and after['console_frozen']['times'] == 1 and any('选择' in x for x in after['next']) or print(slow, stuck, len(lines), after)


@q('T02', '停住很久时记录不会占满内存，丢掉的行数会说明；关掉“点一下就选中”只改这一个开关')
def _(r, k):
    go, lines = threading.Event(), []
    c.SINK, c.QUIET = lambda t: (go.wait(30), lines.append(t)), False
    try:
        for i in range(c.KEEP_LINES + 50):
            c.log(str(i))
        n = len(c._lines)
    finally:
        go.set()
        c.flush_log(10)
        c.QUIET, c.SINK = True, None
    return n <= c.KEEP_LINES and any('没有显示' in x for x in lines) and lines[-1].endswith(str(c.KEEP_LINES + 49)) and console.without_selecting(0x1F7) == 0x1B7 and console.without_selecting(0x7) == 0x87


@q('T03', '连接时发给每个 AI 会话一个编号；没有编号、编号是旧的，都照常服务')
def _(r, k):
    k.fresh(3)
    ids = []
    for _i in range(2):
        h = http.client.HTTPConnection(*k.s.server_address, timeout=20)
        h.request('POST', '/mcp', json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}}), {'Content-Type': 'application/json'})
        x = h.getresponse()
        ids.append(x.getheader('Mcp-Session-Id')); x.read(); h.close()
    return ids[0] and ids[1] and ids[0] != ids[1] and all(Ai(k, s).call('server_status') for s in (*ids, 'from-before-the-restart', 'x' * 500)) and k.call('server_status') and len(sessions._rows) == 3


# ------------------------------------------------------------------ several sessions
@q('T04', '两个会话各有一个工程：不带工程参数的工具只作用在自己的工程上，并提示来回换工程的代价')
def _(r, k):
    a, b, sa, sb = two(k, 'V49A')
    a.call('xae_open', solution=sa)
    b.call('xae_open', solution=sb)
    x = a.call('xae_build')
    one = c.STATE['build']['solution'] == sa and c.STATE['solution'] == sa and x['xae_shared']['was_open'] == sb
    y = b.call('xae_build')
    again = b.call('xae_build', force=True)
    return one and c.STATE['build']['solution'] == sb and y['success'] and 'xae_shared' not in again and b.call('xae_status')['my_project'] == sb


@q('T05', '两个会话同时改各自的工程并编译：一个做完另一个才进 XAE，编译的都是自己的工程')
def _(r, k):
    a, b, sa, sb = two(k, 'V49B')
    c.settings()['xae']['busy_wait_s'] = 30
    try:
        with Trace() as t:
            out = at_once(*(lambda ai=ai, s=s, i=i: change(ai, s, f'nCycles := nCycles + {i};') for i in range(1, 4) for ai, s in ((a, sa), (b, sb))))
    finally:
        c.settings()['xae']['busy_wait_s'] = 2
    builds = [(who, sln) for who, op, sln in t.rows if op == 'build']
    order = [who for i, (who, _o, _s) in enumerate(t.rows) if i == 0 or t.rows[i - 1][0] != who]
    return all(x and x[0].get('build', {}).get('success') for x in out) and len(builds) == 6 and sorted(s for _w, s in builds) == sorted([sa, sb] * 3) and len(order) == len(set(order)) or print(out, order, builds)


@q('T06', '一个会话占着 XAE 时：不用 XAE 的工具马上回答，要用的说明是谁在用、做多久了，不说成故障')
def _(r, k):
    a, b, sa, sb = two(k, 'V49C')
    a.call('xae_open', solution=sa)
    k.fault('slow')
    seen = {}

    def other():
        time.sleep(0.6)
        for n, kw in (('server_status', {}), ('project_list', {}), ('plc_overview', {'project': sb}), ('xae_status', {}), ('why_slow', {})):
            t = time.monotonic()
            seen[n] = b.call(n, **kw), time.monotonic() - t
        t = time.monotonic()
        seen['busy'] = b.err('xae_tree', path='TIPC'), time.monotonic() - t
    (x, _), _ = at_once(lambda: a.call('xae_build', force=True), other)
    e, waited = seen['busy']
    ok = all(s < 1.5 for n, (_r, s) in seen.items() if n != 'busy') and e['code'] == 'XAE_BUSY' and '会话 1' in e['error'] and 'xae_build' in e['error'] and '不是故障' in e['hint'] and 1.5 < waited < 4
    return x['success'] and ok and seen['xae_status'][0]['used_by']['tool'] == 'xae_build' and seen['why_slow'][0]['xae_used_by'] or print({n: s for n, (_r, s) in seen.items()}, e)


@q('T07', '排不到 XAE 时，已经写好的修改不用重发：只补一次编译')
def _(r, k):
    a, b, sa, sb = two(k, 'V49D')
    a.call('xae_open', solution=sa)
    k.fault('slow')
    (_, (x, _s)) = at_once(lambda: a.call('xae_build', force=True), lambda: (time.sleep(0.6), change(b, sb, 'nCycles := nCycles + 41;'))[1])
    y = b.call('xae_build', solution=x['solution'])
    return x['build']['verdict'] == 'NOT_RUN' and 'xae_build(solution="' + sb in x['build']['next'] and '+ 41;' in main_of(fs.resolve(sb)[1].parent).read_text(encoding='utf-8-sig') and y['success'] and c.STATE['solution'] == sb or print(x, y)


@q('T08', '一个会话改文件、复制工程，不会让另一个会话的工程重新加载或重新编译')
def _(r, k):
    a, b, sa, sb = two(k, 'V49E')
    a.call('xae_open', solution=sa); a.call('xae_build')
    n = k.n('opens')
    b.call('plc_change', project=sb, build=False, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := nCycles + 7;'}])
    b.call('project_checkout', source='DemoMachine', name='V49E3')
    st = a.call('xae_status')
    x = a.call('xae_build', force=True)
    c.touched()                             # a change that cannot be attributed still counts for everybody
    return x['load_mode'] == 'none' and k.n('opens') == n and not st['last_build']['stale'] and st['workspace_changed_after_open'] is False and automation._build_info()['stale']


@q('T09', '加载途中又被改的文件不会漏掉：下一次编译前会补上')
def _(r, k):
    a, b, sa, _sb = two(k, 'V49F')
    real = automation._load

    def load(*x):
        out = real(*x)
        automation._load = real
        b_change = lambda: b.call('plc_change', project=sa, build=False, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := nCycles + 77;'}])
        t = threading.Thread(target=b_change); t.start()                    # another request, while XAE loads; t.join(20)
        return out
    automation._load = load
    try:
        a.call('xae_open', solution=sa)
    finally:
        automation._load = real
    return a.call('xae_build')['load_mode'] in ('in_place', 'reload')


@q('T10', '关闭工程只关自己的；另一个会话的工程不会被顺手关掉')
def _(r, k):
    a, b, sa, sb = two(k, 'V49G')
    a.call('xae_open', solution=sa); b.call('xae_open', solution=sb)
    e = a.err('xae_close')
    still = c.STATE['solution'] == sb
    b.call('xae_close')
    return e['code'] == 'XAE_OTHER_SESSION' and still and c.STATE['solution'] is None and 'xae_close' in c.visible()


@q('T11', '两个会话同时发同样的请求，不会互相拿到对方的结果')
def _(r, k):
    a, b, sa, sb = two(k, 'V49H')
    a.call('xae_open', solution=sa); b.call('xae_open', solution=sb)
    c.settings()['xae']['busy_wait_s'] = 30
    try:
        with Trace() as t:
            (x, _), (y, _) = at_once(lambda: a.call('xae_build', force=True), lambda: b.call('xae_build', force=True))
    finally:
        c.settings()['xae']['busy_wait_s'] = 2
    return x['success'] and y['success'] and sorted(s for _w, op, s in t.rows if op == 'build') == [sa, sb] and not x.get('joined_running_call') and not y.get('joined_running_call')


# ------------------------------------------------------------------ a second service
@q('T12', '再双击一次 start.bat：第二个服务用自己的端口、记录和 XAE，不碰第一个服务的 XAE 和工程；第一个关掉后就不再避让')
def _(r, k):
    a, _b, sa, sb = two(k, 'V49I')
    root, real, out = Path(tempfile.mkdtemp()), instance.folder, c.OUTPUT
    instance.folder = lambda n: root if n == 1 else root / f'service{n}'
    try:
        first = instance.claim(1)
        c.OUTPUT = root
        a.call('xae_open', solution=sa)
        pid = automation._record()['pid']
        BRIDGE.kill(); c.STATE.update(solution=None, opened_at=0, build=None); c.DIRTY.clear()
        automation.LAST.clear()
        refused, second = instance.claim(1), instance.claim(2)
        instance.use(2)
        seen = instance.others()
        e = a.err('xae_open', solution=sa)
        x = a.call('xae_open', solution=sb)
        apart = x['pid'] != pid and {p['pid'] for p in k.desk.rows()} == {pid, x['pid']} and c.output_dir() == root / 'service2'
        instance._held.pop(1).close()          # service 1 ends
        free = instance.others()
        return first and not refused and second and [o['pid'] for o in seen] == [pid] and e['code'] == 'XAE_OTHER_SESSION' and apart and free == [] or print(seen, e, x, free)
    finally:
        instance.release()
        instance.folder, instance.NUMBER, c.OUTPUT = real, 1, out


# ------------------------------------------------------------------ crashes
@q('T13', '用户自己打开的 XAE 在编译时崩溃：自动重开原工程接着编译，修改只写一次，不弹窗')
def _(r, k):
    d, x = own(r, k)
    k.t.POPUPS.clear()
    n = k.n('launches')
    plan(k, 'build')
    y = change(k, x['solution'], 'nCycles := nCycles + 5;')
    return y['build']['success'] and y['build'].get('resumed_after_crash', y.get('resumed_after_crash'))['crash'].startswith(SIG) and k.n('launches') == n + 1 and k.t.POPUPS == [] and \
        main_of(d).read_text(encoding='utf-8-sig').count('+ 5;') == 1 and c.STATE['solution'] == x['solution'] or print(y)


@q('T14', '崩溃没有 Windows 记录时看退出代码：0xC0000005 重开，0（人关的）和 1（任务管理器结束）不重开')
def _(r, k):
    out = []
    for code, back in ((0xC0000005, True), (0, False), (1, False)):
        d, x = own(r, k)
        pid = automation._record()['pid']
        k.desk.close(pid)
        k.desk.codes[pid] = code
        n = k.n('launches')
        y = k.raw('plc_change', project=x['solution'], changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := nCycles + 6;'}])
        out.append((not y['_isError'] and y['build']['success'] and k.n('launches') == n + 1) if back else (y['_isError'] and y['code'] == 'XAE_CLOSED' and k.n('launches') == n) or print(code, y))
        k.call('project_attach', detach='/'.join(x['solution'].split('/')[:2]))
    r.open()                                # one that this service has started, closed by a person in the middle of a build
    k.desk.codes[automation._record()['pid']] = 0
    k.fault('crash')
    n, e = k.n('launches'), k.err('xae_build', force=True)
    return all(out) and '被关闭' in e['error'] and k.n('launches') == n and not crash.history().get('crashes') and k.err('xae_build')['code'] in ('XAE_CLOSED', 'XAE_NOT_STARTED', 'NO_SOLUTION', 'XAE_NOT_RUNNING') or print(out, e)


@q('T15', '只读和编译的工具崩溃后自动重做；会改工程的不重做，只重开 XAE 和工程并要求先核对')
def _(r, k):
    r.open()
    plan(k, 'build')
    x = k.call('xae_build', force=True)
    plan(k, 'tree')
    y = k.call('xae_tree', path='TIPC')
    n = k.n('launches')
    plan(k, 'create')
    e = k.err('xae_add_item', parent='TIRT', name='Task 9', subtype=1)
    return x['resumed_after_crash'] and x['success'] and y['resumed_after_crash'] and e['code'] == 'XAE_DIED' and e['xae_reopened'] and '还不知道' in e['hint'] and k.n('launches') == n + 1 and \
        c.STATE['solution'] == r.sln and k.call('xae_tree', path='TIPC') or print(x, y, e)


@q('T16', '反复崩溃会停下，不无限重开')
def _(r, k):
    r.open()
    plan(k, 'build', times=99)
    n = k.n('launches')
    got = [k.raw('xae_build', force=True) if c.STATE.get('solution') else k.raw('plc_change', project=r.sln, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': f'nCycles := {i};'}]) for i in range(6)]
    return all(x['_isError'] for x in got) and k.n('launches') - n <= 2 * 6 and not automation.restart_after_crash() or print(k.n('launches') - n, [x.get('code') for x in got])


@q('T17', '激活时 XAE 崩溃：重开 XAE，但绝不自己再激活一次')
def _(r, k):
    r.open()
    k.call('xae_build')
    with On() as m:
        plan(k, 'activate')
        k.t.POPUPS.clear()
        n = k.n('launches')
        e = k.raw('xae_activate')
        pops = [p[0] for p in k.t.POPUPS]
    return e['_isError'] and len(pops) == 1 and k.n('launches') <= n + 1 or print(e, pops)


@q('T18', '一次做完伺服工程的途中 XAE 崩溃：重开后接着做，做完的步骤不重做')
def _(r, k):
    k.fresh(4)
    plan(k, 'build')
    x = k.call('servo_project', name='V49Servo', simulate=1)
    steps = {s['step']: s for s in x['steps']}
    return x['result'] == 'DONE' and x['resumed_after_crash']['step'] == '编译' and steps['写入 402 程序、SDO 和画面']['detail'].get('kept') and steps['离线仿真测试']['detail'].get('unchanged') and k.n('launches') == 2 or print(x)


# ------------------------------------------------------------------ faster changes
@q('T19', '改出明显写错的代码（少 END_IF、重复声明）：不去跑 XAE，马上说明；原来就有的问题不拦；force_build 照样编译')
def _(r, k):
    r.open()
    n = k.n('builds')
    x = change(k, r.sln, 'IF nCycles > 3 THEN\n  nCycles := 0;\n')
    early = k.n('builds') == n
    y = change(k, r.sln, 'IF nCycles > 4 THEN\n  nCycles := 0;\n')          # was wrong before this edit
    z = change(k, r.sln, 'nCycles := nCycles + 1;')
    w = k.call('plc_change', project=r.sln, force_build=True, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'IF nCycles > 5 THEN\n  nCycles := 0;\n'}])
    return early and x['build']['verdict'] == 'NOT_RUN' and x['build']['static_errors'][0]['rule'] == 'block_pair' and x['build']['static_errors'][0]['file'].endswith('MAIN.TcPOU') and \
        z['build']['success'] and k.n('builds') == n + 3 and w['build']['verdict'] != 'NOT_RUN' and y['build']['verdict'] != 'NOT_RUN' or print(x, y, w)


@q('T20', '方案里有两个 PLC：只编译改过的那个，并且不把它当成整个方案的编译结果')
def _(r, k):
    r.open()
    d = fs.resolve(r.sln)[1].parent
    one = next(p for p in d.rglob('*.plcproj') if '_' not in p.parent.name[:1]).parent
    other = one.parent / 'PLC2'
    shutil.copytree(one, other)
    pp = next(other.glob('*.plcproj')); pp.rename(other / 'PLC2.plcproj')
    c.touched('/'.join(r.sln.split('/')[1:2]))
    rel = fs.rel_of(next(one.glob('*.plcproj')))
    x = k.call('plc_change', project=rel, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := nCycles + 8;'}])
    y = k.call('plc_change', project=rel, build_all=True, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := nCycles + 9;'}])
    part = x['build'].get('only') == rel
    return part and 'only' not in y['build'] and c.STATE['build'] is not None and x['solution'] == r.sln or print(x, y)


# ------------------------------------------------------------------ archives and diagnosis
@q('T21', 'workspace_export 导出的 zip 可以直接再打开；output 里别的文件和外面的路径仍然不行')
def _(r, k):
    r.open()
    ws = '/'.join(r.sln.split('/')[:2])
    x = k.call('workspace_export', workspace=ws)
    a = k.call('project_open_archive', file=x['file'], name='V49Z1')
    b = k.call('project_open_archive', file=x['zip'], name='V49Z2')
    lst = k.call('file_list', path='output')
    (c.output_dir() / 'state').mkdir(exist_ok=True)
    with zipfile.ZipFile(c.output_dir() / 'state' / 'inner.zip', 'w') as z:
        z.writestr('a.sln', 'x')
    bad = [k.err('project_open_archive', file=f)['code'] for f in ('output/state/inner.zip', 'output/../config/settings.json', 'output/audit.log', str(c.ROOT / 'config' / 'settings.json'), 'output/none.zip')]
    return a['solutions'] and b['solutions'] and x['file'] in [i['path'] for i in lst['items']] and all(b_ in ('PATH_NOT_ALLOWED', 'FILE_NOT_FOUND') for b_ in bad) or print(x, a, bad)


@q('T22', 'diagnose.bat 能说出最近几天窗口、服务、排队各停过几次、最长多久')
def _(r, k):
    root, real = Path(tempfile.mkdtemp()), instance.folder
    instance.folder = lambda n: root if n == 1 else root / f'service{n}'
    try:
        none = program.stalls()
        now = time.strftime('%Y-%m-%d %H:%M:%S')
        (root / 'diag').mkdir()
        rows = [{'time': now, 'event': 'console_frozen', 'seconds': 2100.4}, {'time': '2020-01-01 00:00:00', 'event': 'console_frozen', 'seconds': 9999}, {'time': now, 'event': 'service_stalled', 'seconds': 12},
                {'time': now, 'event': 'call', 'seconds': 50, 'phases': {'xae_queue': 44.0}}, {'time': now, 'event': 'call', 'seconds': 1, 'phases': {'xae_queue': 0.1}}]
        (root / 'diag' / 'events.jsonl').write_text('\n'.join(map(json.dumps, rows)) + '\nbroken "console_frozen"\n', encoding='utf-8')
        s = program.stalls()
    finally:
        instance.folder = real
    return '没有记录' in none[0] and len(s) == 3 and '1 次，最长 2100 秒' in s[0] and '1 次，最长 12 秒' in s[1] and '1 次，最长 44 秒' in s[2] or print(none, s)


@q('T23', '做得久的调用会在窗口里说明正在做什么；整个服务停住过会记下来')
def _(r, k):
    from transport import http_mcp
    k.fresh(3)
    lines, ticks, calls = [], iter([0.0, 1.0, 20.0, 21.0]), [0]
    saved = c.SINK, c.QUIET, http_mcp.time, diag.active

    class Clock:
        @staticmethod
        def monotonic():
            try:
                return next(ticks)
            except StopIteration:
                raise SystemExit
        sleep = staticmethod(lambda s: None)
    c.SINK, c.QUIET, http_mcp.time = lines.append, False, Clock
    diag.active = lambda: [{'op': 'x', 'tool': 'xae_build', 'stage': 'xae_build', 'elapsed_s': 16.0, 'since_last_activity_s': 1}]
    try:
        http_mcp.pulse()
    except SystemExit:
        pass
    finally:
        c.flush_log(3)
        c.SINK, c.QUIET, http_mcp.time, diag.active = saved
    said = [x for x in lines if '还在做' in x]
    return len(said) == 1 and 'XAE 正在编译' in said[0] and any('19 秒没有运行' in x for x in lines) and diag.events(['service_stalled']) or print(lines)


def run(t, s):
    k = Kit(t, s)
    t.section(f'v4.9 窗口停住、多个会话、崩溃重开、现有工程提速：自出 {len(Q)} 题（模拟）')
    only = {x for x in os.environ.get('TCMCP_IOQ', '').split(',') if x}
    r = Rig(k)
    source, crash.SOURCE = crash.SOURCE, lambda: _side('events').read_text(encoding='utf-8') if _side('events').exists() else ''
    try:
        for no, title, fn in Q:
            if only and no not in only:
                continue
            try:
                good = fn(r, k)
            except Exception as e:
                if os.environ.get('DBG'):
                    raise
                good, title = False, f'{title}：{type(e).__name__} {str(e)[:900]}'
            finally:
                Path(os.environ['FAKE_XAE_ROT'] + '.crash').unlink(missing_ok=True)
            if not good and os.environ.get('TCMCP_KEEP_GOING'):
                print('  BAD', no, title)
                continue
            k.ok(good, f'{no} {title}')
    finally:
        crash.SOURCE = source
        k.t.ANSWER['yes'] = True
        c.RUN_SESSION = c.CONTROL = False
        for n in list(fs.links()):
            k.fresh(3)
            k.call('project_attach', detach='workspace/' + n)
        k.fresh(3)
