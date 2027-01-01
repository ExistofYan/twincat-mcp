"""Selftest part 2: what version 3 added. XAE, the desktop and ADS are simulated; evidence is MOCK."""
import json, os, sys, threading, time
from pathlib import Path
import common as c
from lib import sessions as ai, crash, ads, autofix, diag, fs, jobs, offline, stsim, winobs, xae_bridge
from tools import automation, engineering, repair

FAULTS = []          # rows of the fault table, written to TCMCP_FAULT_REPORT when set
DEMO = 'ReducerQualityDemo/ReducerQualityDemo.sln'
TEST = 'ReducerQualityDemo/tests/reducer_cases.json'


class Kit:
    def __init__(self, t, s):
        self.t, self.s, self.desk = t, s, winobs.PROVIDER

    def raw(self, _tool, **kw):
        code, r = self.t.roundtrip(self.s, dict(jsonrpc='2.0', id=1, method='tools/call', params={'name': _tool, 'arguments': kw}))
        if 'result' not in r:
            return {'code': 'PROTOCOL', '_isError': True, 'error': r}
        return dict(json.loads(r['result']['content'][0]['text']), _isError=r['result']['isError'])

    def call(self, _tool, **kw):
        r = self.raw(_tool, **kw)
        if r['_isError']:
            raise RuntimeError(f'{_tool} {r}')
        return r

    def err(self, _tool, **kw):
        r = self.raw(_tool, **kw)
        if not r['_isError']:
            raise RuntimeError(f'{_tool} expected error, got {str(r)[:500]}')
        return r

    def ok(self, flag, title):
        self.t.check(flag, title)

    def fresh(self, level=3):
        """A service that has just started, on a desktop without any XAE."""
        automation.BRIDGE.kill()
        self.desk.save([])
        for n in ('launches', 'opens', 'builds', 'syncs', 'fault', 'crash', 'events'):
            f = Path(os.environ['FAKE_XAE_ROT'] + '.' + n)
            if f.exists():
                f.unlink()
        automation._forget()
        c.STATE.update(changed_at=0.0, xae_changed_at=0.0, build=None, solution=None, opened_at=0.0, xae_closed=False)
        c.DIRTY.clear()
        winobs.reset(); diag.reset(); jobs.reset()
        for n in ('jobs.json', 'xae_health.json'):
            for f in (c.output_dir() / 'state').glob(n):
                f.unlink()
        automation.LAST.clear()
        c.STATE.update(xae_crashed=None, load_failed=None)
        c.LEVEL, c.CONTROL = level, False
        self.desk.shown.clear()
        self.desk.codes.clear()
        ai.reset()
        c.CHANGED.clear()

    def restart_service(self):
        """The service stops and starts; XAE stays as it is."""
        automation.BRIDGE.kill()
        c.STATE.update(changed_at=0.0, xae_changed_at=0.0, build=None, solution=None, opened_at=0.0, xae_closed=False)
        c.DIRTY.clear()
        winobs.reset()

    def fault(self, name):
        Path(os.environ['FAKE_XAE_ROT'] + '.fault').write_text(name)

    def clear_fault(self):
        f = Path(os.environ['FAKE_XAE_ROT'] + '.fault')
        if f.exists():
            f.unlink()

    def n(self, name):
        return self.t.counter(name)

    def copy(self, name, source='ReducerQualityDemo'):
        self.call('project_checkout', source=source, name=name)
        return f'workspace/{name}/{source}.sln', f'workspace/{name}/{source}/PLC1/'


# ------------------------------------------------------------------ windows and instances
def sessions(k):
    k.t.section('v3 XAE 会话与窗口（模拟桌面）')
    k.fresh()
    saved = c.settings()['xae']['prestart']
    c.settings()['xae']['prestart'] = 'reuse'
    automation.prestart()
    c.settings()['xae']['prestart'] = saved
    k.ok(k.n('launches') == 0, 'service start opens no XAE when none is open')
    k.fresh()
    sln, plc = k.copy('S1')
    path = str(fs.resolve(sln)[1])
    k.call('xae_open', solution=sln)
    k.ok(k.n('launches') == 1 and k.n('opens') == 1, 'first open starts one XAE')
    for _ in range(20):
        k.call('xae_status')
    k.call('xae_tree', path='TIPC')
    k.ok(k.n('launches') == 1 and k.n('opens') == 1 and k.n('builds') == 0, '20 reads: no new XAE, no reopen, no build')
    for _ in range(3):
        k.call('xae_build', clean=True)
    k.ok(k.n('launches') == 1 and k.n('opens') == 1 and k.n('builds') == 3, '3 builds in the same window')
    k.restart_service()
    r = k.call('xae_open', solution=sln)
    k.ok(k.n('launches') == 1 and r['load_mode'] == 'none', 'service restart: the open XAE and its loaded project are reused')
    pid = k.desk.rows()[0]['pid']
    lay = k.call('xae_status')['layers']
    k.ok(lay['window'] == 'visible' and lay['dte_answers'] == 'ok' and lay['solution_loaded'] == 'ok', 'layered state')

    # window life cycle
    winobs.observe({pid})
    k.desk.change(pid, state='hidden')
    winobs.observe({pid})
    k.ok(k.desk.shown == [pid] and winobs.find(pid)['state'] == 'visible', 'hidden window is shown again once and verified')
    k.desk.change(pid, state='hidden')
    winobs.observe({pid}); winobs.observe({pid})
    k.ok(k.desk.shown == [pid], 'hidden again: no endless restoring')
    k.desk.change(pid, state='minimized')
    winobs.observe({pid}); k.call('xae_status')
    k.ok(k.desk.shown == [pid], 'a window the user minimized is left alone')
    k.ok(k.call('xae_show')['verified'] and k.desk.shown == [pid, pid], 'xae_show restores it on request')
    k.desk.change(pid, state='dialog')
    st = k.call('xae_status')
    k.ok(st['layers']['window'] == 'dialog' and st['window']['dialogs'], 'dialog is reported, not clicked away')
    k.desk.change(pid, state='visible')
    ev = [e['event'] for e in diag.events()]
    k.ok(ev.count('xae_launch_requested') == 1 and 'window_hidden' in ev and 'window_restore' in ev, 'timeline has launch, hidden, restore')

    # the user closes XAE
    k.desk.close(pid)
    e = k.err('xae_build')
    k.ok(e['code'] in ('XAE_NOT_STARTED', 'XAE_CLOSED') and k.n('launches') == 1, 'closed by the user: no relaunch by itself')
    e = k.err('plc_change', project=sln, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'fbQuality();'}])
    k.ok(e['code'] == 'XAE_CLOSED' and k.n('launches') == 1, 'plc_change does not reopen a closed XAE either')
    k.call('xae_open', solution=sln)
    k.ok(k.n('launches') == 2, 'an explicit xae_open starts it again')

    # other people's instances
    k.fresh()
    k.desk.add(501, 'D:\\Factory\\Line.sln')
    k.call('xae_open', solution=sln)
    rows = {r['pid']: r['solution'] for r in k.desk.rows()}
    k.ok(rows[501] == 'D:\\Factory\\Line.sln' and len(rows) == 2, "the user's own project is not touched, a second XAE is used")
    k.ok(k.err('xae_start', pid=501)['code'] == 'XAE_OTHER_PROJECT', 'refuses to take over a project outside workspace')
    k.fresh()
    k.desk.add(501, path)
    r = k.call('xae_open', solution=sln)
    k.ok(k.n('launches') == 0 and r['pid'] == 501, 'the XAE that already has this project is used')
    k.fresh()
    k.desk.add(501); k.desk.add(502)
    e = k.err('xae_open', solution=sln)
    k.ok(e['code'] == 'XAE_AMBIGUOUS' and len(e['candidates']) == 2 and k.n('launches') == 0, 'two candidates: list them and pause')
    k.ok(k.call('xae_start', pid=502)['pid'] == 502, 'the user picks one')
    k.fresh()
    k.desk.add(501, '', readable=False, unlisted=True, title='ReducerQualityDemo - TcXaeShell')
    # An XAE that runs but does not answer (dialog, elevated): opening another one is how duplicates were made.
    e = k.err('xae_open', solution=sln)
    k.ok(e['code'] == 'XAE_UNREACHABLE' and k.n('launches') == 0, 'an XAE that does not answer: reported, no duplicate')
    k.fresh()
    done = []
    ts = [threading.Thread(target=lambda: done.append(k.call('xae_start'))) for _ in range(5)]
    [t.start() for t in ts]; [t.join() for t in ts]
    k.ok(len(done) == 5 and k.n('launches') == 1, '5 parallel starts share one XAE')

    # unsaved edits in XAE
    k.call('xae_open', solution=sln)
    pid = k.desk.rows()[0]['pid']
    k.call('plc_update_code', file=plc + 'POUs/MAIN.TcPOU', implementation='fbQuality();\n')
    k.desk.change(pid, unsaved=1)
    e = k.err('xae_build')
    k.ok(e['code'] == 'XAE_UNSAVED' and k.n('opens') == 1, 'unsaved edits in XAE are never thrown away')
    k.desk.change(pid, unsaved=0)
    r = k.call('xae_build')
    k.ok(r['load_mode'] == 'in_place' and r['success'] and k.n('opens') == 1, 'then the edit is taken over in place')
    k.call('plc_update_code', file=plc + 'POUs/MAIN.TcPOU', implementation='fbQuality(NewSample := FALSE);\n')
    k.fault('nosync')
    r = k.call('xae_build')
    k.clear_fault()
    k.ok(r['load_mode'] == 'reload' and r['success'], 'in place not possible: one reload instead')


# ------------------------------------------------------------------ verdict, receipts, diagnosis
def verdicts(k):
    k.t.section('v3 编译结论与任务收据')
    V = automation.verdict
    E = {'level': 'error', 'text': "C0046: Identifier 'x' not defined", 'file': 'A.TcPOU', 'line': 3}
    out = lambda a, b, u, s: f'========== Build: {a} succeeded, {b} failed, {u} up-to-date, {s} skipped ==========\n'
    k.ok(V({'items': [], 'output': out(1, 0, 0, 0)})[0] == 'SUCCESS', 'proven success')
    k.ok(V({'items': [], 'output': '========== 生成: 成功 1 个，失败 0 个，最新 0 个，跳过 0 个 ==========\n'})[0] == 'SUCCESS', 'Chinese XAE output')
    k.ok(V({'items': [], 'output': ''})[0] == 'UNKNOWN', 'an empty error list alone is not success')
    k.ok(V({'items': [], 'output': out(0, 0, 0, 1)})[0] == 'NOT_RUN', 'skipped target is NOT_RUN')
    k.ok(V({'items': [E], 'output': out(0, 1, 0, 0)})[0] == 'FAILED', 'failed')
    k.ok(V({'items': [dict(E, line=9)], 'before': {'items': [E]}, 'output': out(1, 0, 0, 0)})[0] == 'SUCCESS' and V({'items': [E], 'before': {'items': [E]}, 'output': out(0, 0, 1, 0)})[0] == 'UNKNOWN', 'old error entries are not blamed on this build')
    k.fresh()
    sln, plc = k.copy('J1')
    k.call('xae_open', solution=sln)
    a = k.call('job', action='submit', tool='xae_build', args={}, request_key='build-0001')
    b = k.call('job', action='submit', tool='xae_build', args={}, request_key='build-0001')
    w = k.call('job', action='wait', handle=a['handle'], wait_s=20)
    r = k.call('job', action='result', handle=a['handle'])
    k.ok(a['handle'] == b['handle'] and b['existing'] and w['state'] == 'done' and r['result']['success'] and k.n('builds') == 1, 'same request key runs once')
    k.ok(k.err('job', action='submit', tool='xae_build', args={'clean': True}, request_key='build-0001')['code'] == 'REQUEST_KEY_CONFLICT', 'key reuse for other work refused')
    k.ok(k.err('job', action='submit', tool='ads_read', args={}, request_key='build-0002')['code'] == 'INVALID_ARGS', 'only long work as job')
    f = c.output_dir() / 'state' / 'jobs.json'
    rows = json.loads(f.read_text(encoding='utf-8'))
    rows[0]['state'] = 'running'
    f.write_text(json.dumps(rows), encoding='utf-8')
    jobs.reset()
    k.ok(k.call('job', action='result', handle=a['handle'])['state'] == 'unknown' and k.n('builds') == 1, 'job cut by a restart is unknown and not repeated')
    w = k.call('why_slow')
    k.ok(w['slowest_call'] and w['phase_ranking']['phases'] and w['counts']['xae_launches'] == 1 and not w['repeated_launch'], 'why_slow ranks phases and counts launches')


def offline_mode(k):
    k.t.section('v3 离线工程助手模式')
    k.fresh(4)
    c.CONTROL = True
    c.settings()['offline_mode'] = True
    try:
        pops = len(k.t.POPUPS)
        for tool, args in (('xae_activate', {}), ('ads_plc_control', {'action': 'start'}), ('ads_write', {'writes': [{'symbol': 'MAIN.x', 'value': 1}]}),
                           ('ads_system_mode', {'mode': 'config'}), ('io_scan', {'target': 'devices'}), ('tc_routes', {'action': 'search'})):
            r = k.raw(tool, **args)
            k.ok(r.get('code') == 'OFFLINE_MODE', 'blocked: ' + tool)
        k.ok(len(k.t.POPUPS) == pops and not k.desk.rows(), 'blocked before any dialog or XAE')
        for op, a in (('activate', {}), ('login', {}), ('consume', {'xml': '<TreeItem><DeviceDef><ScanBoxes>1</ScanBoxes></DeviceDef></TreeItem>'})):
            try:
                automation.BRIDGE.call(op, a)
                bad = True
            except c.ToolError as e:
                bad = e.code != 'OFFLINE_MODE'
            k.ok(not bad, 'worker request blocked: ' + op)
        try:
            offline.check_ads('写入')
            bad = True
        except c.ToolError:
            bad = False
        k.ok(not bad, 'ADS write blocked in the client itself')
        k.ok(k.call('plc_overview', project=DEMO)['counts'], 'analysis still works')
    finally:
        c.settings()['offline_mode'] = False
        c.CONTROL = False


# ------------------------------------------------------------------ checker and simulator
def simulator(k):
    k.t.section('v3 ST 离线检查与周期模拟（MOCK）')
    from lib import tcobj

    def proj(decl, impl, extra=()):
        p = stsim.Project()
        p.libs = {'TC2_STANDARD'}
        p.add(tcobj.build('PROGRAM', 'MAIN', decl, impl)[1], 'MAIN')
        for kind, name, d, i in extra:
            p.add(tcobj.build(kind, name, d, i)[1], name)
        return p

    def codes(vars_, impl):
        return [d['code'] for d in proj(f'PROGRAM MAIN\nVAR\n{vars_}\nEND_VAR\n', impl).compile()]
    for title, v, i, want in (
            ('clean', 'a : INT; b : LREAL;', 'b := a; a := 5;', []), ('undeclared', 'a : INT;', 'a := q;', ['C0046']),
            ('narrowing', 'a : INT; b : DINT;', 'a := b;', ['C0032']), ('LREAL to INT', 'a : INT; b : LREAL;', 'a := b;', ['C0032']),
            ('literal range', 'a : SINT;', 'a := 300;', ['C0001']), ('unknown type', 'a : FB_Nope;', '', ['C0077']),
            ('missing ;', 'a : INT;', 'a := 1\na := 2;', ['C0006']), ('missing THEN', 'a : BOOL;', 'IF a\n a := FALSE;\nEND_IF', ['C0006']),
            ('IF on INT', 'a : INT;', 'IF a THEN a := 1; END_IF', ['C0032']), ('member', 't : TON;', 't.X := TRUE;', ['C0062']),
            ('array bound', 'a : ARRAY[1..3] OF INT;', 'a[4] := 1;', ['C0053']), ('BOOL + INT', 'a : INT; b : BOOL;', 'a := a + b;', ['C0063'])):
        k.ok(codes(v, i) == want, f'checker: {title} {want or "no error"}')

    def run(vars_, impl, n=1, extra=()):
        s = stsim.Sim(proj(f'PROGRAM MAIN\nVAR\n{vars_}\nEND_VAR\n', impl, extra))
        for _ in range(n):
            s.scan(['MAIN'], 10)
        return stsim.plain(s.globals['MAIN'])
    r = run('t : TON; q : BOOL; n : INT;', 't(IN := TRUE, PT := T#50MS, Q => q); IF NOT q THEN n := n + 1; END_IF', 10)
    k.ok(r['Q'] and r['N'] == 5, 'TON over several cycles')
    r = run('e : R_TRIG; n : INT; x : BOOL := TRUE;', 'e(CLK := x); IF e.Q THEN n := n + 1; END_IF', 5)
    k.ok(r['N'] == 1, 'R_TRIG counts once')
    r = run('a : INT := 32767; b : UINT; i : INT; s : INT; r : REAL;', 'a := a + 1; b := b - 1; FOR i := 1 TO 10 DO s := s + i; END_FOR; r := 0.1; i := REAL_TO_INT(2.5);')
    k.ok(r['A'] == -32768 and r['B'] == 65535 and r['S'] == 55 and r['I'] == 3 and r['R'] != 0.1, 'overflow, FOR, REAL precision, rounding')
    for title, impl in (('division by zero', 'a := 1 / z;'), ('array bound', 'b[z] := 1;'), ('endless loop', 'WHILE TRUE DO a := 1; END_WHILE')):
        old, stsim.Sim.MAX_STEPS = stsim.Sim.MAX_STEPS, 5000
        try:
            run('a : INT; z : INT; b : ARRAY[1..3] OF INT;', impl)
            bad = True
        except stsim.RuntimeProblem:
            bad = False
        finally:
            stsim.Sim.MAX_STEPS = old
        k.ok(not bad, 'runtime finding: ' + title)
    try:
        run('a : DWORD;', 'a := F_GetVersionTcUtilities(1);')
        bad = True
    except stsim.Unsupported:
        bad = False
    k.ok(not bad, 'an unknown construct is "not run", never "passed"')


def demo(k):
    k.t.section('v3 减速机判定示例（10 个冻结用例，MOCK / REFERENCE_MODEL）')
    k.fresh(1)
    r = k.call('st_test', project=DEMO, test=TEST)
    for x in r['cases']:
        k.ok(x['result'] == 'PASS', f'用例 {x["id"]} {x["title"]}')
    m = autofix.load(DEMO)[0]
    s = stsim.Sim(m)
    for _ in range(50):
        s.scan(['MAIN', 'PRG_ReducerTest'], 10)
    k.ok(not s.globals['PRG_REDUCERTEST'].v['BDONE'], 'PLC test program does not run by itself')
    s.globals['GVL_REDUCER'].v['BTESTRUN'] = True
    for _ in range(100):
        s.scan(['MAIN', 'PRG_ReducerTest'], 10)
    v = s.globals['PRG_REDUCERTEST'].v
    k.ok(v['BDONE'] and v['BALLPASSED'], 'PRG_ReducerTest reports all cases passed')
    import importlib.util, random
    sp = importlib.util.spec_from_file_location('reference_model', c.ROOT / 'projects/ReducerQualityDemo/tests/reference_model.py')
    ref = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(ref)
    n, bad = ref.check(c.ROOT / 'projects/ReducerQualityDemo/tests/reducer_cases.csv')
    k.ok(n == 34 and not bad, 'independent reference model agrees with the expected values')
    random.seed(7)
    fb, rm, sid, diff = s.default(('fb', 'FB_REDUCERQUALITY')), ref.Reducer(), 0, 0
    st_, rs_ = ([x for x, _ in m.top(e).header['members']] for e in ('E_QualityResult', 'E_QualityReason'))
    for _ in range(5000):
        new, ok, rst = random.random() < .5, random.random() < .9, random.random() < .003
        sid = max(-2, sid + random.choice([0, 1, 1, 1, -1, 2]))
        a, b = random.choice([990., 989., 1000., 1010., 1011., 0., -1000., 1.]), random.choice([10., -10., 0., .005, .01, -.01, .00999])
        fb.v.update(NEWSAMPLE=new, SAMPLEID=sid, VALID=ok, INPUTRPM=a, OUTPUTRPM=b, RESETSTATS=rst)
        s.run_fb(fb)
        rm.cycle(new, sid, ok, a, b, rst)
        q = fb.v['STATS'].v
        diff += [st_[fb.v['STATUS']], rs_[fb.v['REASON']], fb.v['LASTRATIO'], fb.v['RATIOVALID'], q['PASSCOUNT'], q['FAILCOUNT'], q['INVALIDCOUNT'], q['IGNOREDCOUNT']] != rm.outputs()
    k.ok(diff == 0, '5000 random cycles: ST source and reference model agree')


# ------------------------------------------------------------------ the 12 faults
def faults(k):
    k.t.section('v3 自动纠错：12 个故障（模拟 XAE）')
    FB = 'POUs/FB_ReducerQuality.TcPOU'

    def code(f, part='implementation'):
        return k.call('plc_read', file=f)[part].replace('\r\n', '\n')

    def swap(f, old, new, part='implementation'):
        t = code(f, part)
        assert t.count(old) >= 1, old
        k.call('plc_update_code', file=f, **{part: t.replace(old, new)})

    def row(no, title, inject, expect, detected, action, retest):
        FAULTS.append({'no': no, 'fault': title, 'injection': inject, 'expected': expect, 'detected': detected, 'action': action, 'retest': retest,
                       'evidence': 'MOCK'})

    def start(name):
        k.fresh()
        sln, plc = k.copy(name)
        r = k.call('plc_autofix', project=sln)
        assert r['status'] == 'CLEAN', r
        return sln, plc
    first = lambda r: (r['rounds'][0]['errors'] or [{'text': r['reason']}])[0]['text']
    fixes = lambda r: '；'.join(f['reason'] for x in r['rounds'] for f in x['fixes'])

    sln, plc = start('F01')
    swap(plc + FB, 'LastRatio := ABS(', 'LastRatoi := ABS(')
    r = k.call('plc_autofix', project=sln, test=TEST)
    k.ok(r['status'] == 'FIXED' and r['rounds'][0]['fixes'][0]['rule'] == 'near_name' and r['tests']['result'] == 'PASS', '1 undeclared variable: fixed, 10 cases pass')
    k.ok('LastRatio := ABS(' in code(plc + FB) and '-LastRatoi' in r['diff'] and (c.output_dir() / 'reports').is_dir(), '1 report has raw error and diff')
    row(1, '未声明变量（拼写错）', 'FB_ReducerQuality 中 LastRatio 写成 LastRatoi', '唯一相近名字，自动改回', first(r), fixes(r), f'{r["status"]}，冻结用例 {r["tests"]["result"]}')
    swap(plc + FB, 'bNewSampleOld := NewSample;', 'bNewSampleOld := NewSample;\nxLineReady := TRUE;')
    r = k.call('plc_autofix', project=sln)
    k.ok(r['status'] == 'STOPPED' and r['stopped_on'][0]['options'] and 'xLineReady' in code(plc + FB), '1b undeclared without unique intent: stops with options, code untouched')
    row('1b', '未声明变量（意图不明）', '新增一行 xLineReady := TRUE，没有声明', '停止并列选项，不删代码', first(r), '停止：' + r['stopped_on'][0]['why'], r['status'])

    sln, plc = start('F02')
    swap(plc + FB, 'LastSampleId : DINT', 'LastSampleId : BOOL', 'declaration')
    r = k.call('plc_autofix', project=sln, test=TEST)
    k.ok(r['status'] == 'FIXED' and 'restore_type' in str(r['rounds']) and r['tests']['result'] == 'PASS', '2 wrong type: restored')
    row(2, '类型错误', 'LastSampleId 的类型 DINT 改成 BOOL', '恢复为上次编译通过的类型', first(r), fixes(r), f'{r["status"]}，冻结用例 {r["tests"]["result"]}')
    swap(plc + FB, 'stZero        : ST_ReducerStats;', 'stZero        : ST_ReducerStats;\n    nPercent : INT;', 'declaration')
    swap(plc + FB, 'RatioValid := TRUE;', 'RatioValid := TRUE;\nnPercent := LastRatio;')
    r = k.call('plc_autofix', project=sln)
    k.ok(r['status'] == 'STOPPED' and r['stopped_on'][0]['kind'] == 'conversion', '2b LREAL to INT: never narrowed by itself')
    row('2b', '类型错误（会丢精度）', '新增 nPercent : INT 并赋值 LastRatio（LREAL）', '停止，不自动缩窄', first(r), '停止：' + r['stopped_on'][0]['why'], r['status'])

    sln, plc = start('F03')
    k.call('plc_write_object', project=sln, kind='PROGRAM', name='PRG_Axis', declaration='PROGRAM PRG_Axis\nVAR\n    fbPower : MC_Power;\nEND_VAR\n', implementation='')
    r = k.call('plc_autofix', project=sln)
    k.ok(r['status'] == 'STOPPED' and r['stopped_on'][0]['kind'] == 'missing_library', '3 missing library: stops and names Tc2_MC2')
    r2 = k.call('plc_autofix', project=sln, allow_library=True)
    k.ok(r2['status'] == 'FIXED' and 'Tc2_MC2' in r2['diff'], '3 with permission the reference is added')
    row(3, '缺少库', '使用 MC_Power，但工程没有引用 Tc2_MC2', '默认停止并说明；允许后添加引用', first(r), '停止：' + r['stopped_on'][0]['why'], f'允许后 {r2["status"]}')

    sln, plc = start('F04')
    k.fault('stale')
    before = code(plc + FB)
    r = k.call('plc_autofix', project=sln)
    k.clear_fault()
    k.ok(r['status'] == 'CLEAN' and code(plc + FB) == before, '4 stale error entries: the build proves success, nothing changed')
    row(4, '错误列表残留旧错误', '编译输出成功，但列表仍有编译前的条目', '编译成功即成功，旧条目单独列出，不据此改代码', str(r.get('reason') or '旧条目不计入结论'), '未改代码', r['status'])

    k.fault('skip')
    r = k.call('plc_autofix', project=sln)
    k.clear_fault()
    k.ok(r['status'] == 'NOT_RUN', '5 skipped target is not a success')
    row(5, '目标被跳过', '编译输出：0 成功、1 跳过，错误数为 0', '结论 NOT_RUN，不当作成功', r['reason'], '停止并提示核对', r['status'])

    n = k.n('builds')
    a = [k.call('job', action='submit', tool='plc_autofix', args={'project': sln}, request_key='autofix-dup') for _ in range(3)]
    k.call('job', action='wait', handle=a[0]['handle'], wait_s=30)
    k.ok(len({x['handle'] for x in a}) == 1 and k.n('builds') == n + 1, '6 duplicate submit: one build')
    row(6, '重复提交', '同一 request_key 连续提交 3 次', '只执行一次', '3 次提交得到同一任务号', '返回已有收据', f'编译次数增加 {k.n("builds") - n}')

    n = k.n('launches')
    k.fault('busy')
    swap(plc + FB, 'RatioValid := TRUE;', 'RatioValid := TRUE')
    r = k.call('plc_autofix', project=sln)
    k.ok(r['status'] == 'FIXED' and r['transient'][0]['code'] == 'XAE_BUSY' and k.n('launches') == n, '7 COM busy: bounded wait, then missing ; fixed')
    row(7, 'COM 忙', '第一次加载时返回 XAE_BUSY；同时缺一个分号', '有限次等待后继续，不新开 XAE', 'XAE_BUSY；' + first(r), fixes(r), f'{r["status"]}，新启动 {k.n("launches") - n}')

    pid = k.desk.rows()[0]['pid']
    k.desk.close(pid)
    r = k.call('plc_autofix', project=sln)
    k.ok(r['status'] == 'BLOCKED' and 'XAE_CLOSED' in r['reason'] and k.n('launches') == n, '8 DTE lost because XAE was closed: stops, no relaunch')
    row(8, 'DTE 丢失（XAE 被关闭）', '纠错前关闭 XAE 进程', '停止，不自动重开', r['reason'], '停止，等用户同意', f'{r["status"]}，新启动 {k.n("launches") - n}')

    sln, plc = start('F09')
    n, b = k.n('launches'), k.n('builds')
    k.fault('die')
    r = k.call('plc_autofix', project=sln)
    k.ok(r['status'] == 'CLEAN' and r['transient'] and k.n('launches') == n and k.n('builds') == b + 2, '9 answer lost: reattached to the same XAE, compiled once more')
    row(9, '响应丢失', '编译执行后工作进程退出，结果没有返回', '重新连接同一 XAE 后只重编一次（编译不改设备）', r['transient'][0]['message'], '重连，不重放写操作', f'{r["status"]}，新启动 {k.n("launches") - n}')

    sln, plc = start('F10')
    swap(plc + FB, 'LastRatio := ABS(', 'LastRatoi := ABS(')
    f = fs.resolve(plc + FB)[1]
    real = repair._compile

    def interfering(*a):
        out = real(*a)
        f.write_bytes(f.read_bytes().replace('// 编号检查'.encode(), '// 人工修改：编号检查'.encode()))
        return out
    repair._compile = interfering
    try:
        r = k.call('plc_autofix', project=sln)
    finally:
        repair._compile = real
    k.ok(r['status'] == 'CONFLICT' and '人工修改' in code(plc + FB) and 'LastRatoi' in code(plc + FB), '10 manual edit during the run: conflict, the edit is kept')
    row(10, '人工同时修改', '编译期间有人改了同一个文件', '停止，保留人工修改', r['reason'], '停止，没有覆盖', r['status'])

    sln, plc = start('F11')
    swap(plc + FB, 'LastRatio <= cRatioMax', 'LastRatio < cRatioMax')
    before, digest = code(plc + FB), repair.load_test(TEST)[1]
    r = k.call('plc_autofix', project=sln, test=TEST)
    bad = [x for x in r['tests']['cases'] if x['result'] == 'FAIL']
    k.ok(r['status'] == 'LOGIC_FAILED' and bad[0]['id'] == '04' and code(plc + FB) == before and repair.load_test(TEST)[1] == digest, '11 compiles but boundary wrong: caught, neither code nor test changed')
    row(11, '能编译但边界错', '上限判断 <= 改成 <（101 被排除）', '冻结用例发现，逻辑错误不自动改', f'用例 04：{bad[0]["failures"][0]}', '停止：' + r['reason'], r['status'])
    k.call('workspace_undo', workspace='workspace/F11')
    r = k.call('plc_autofix', project=sln, test=TEST)
    k.ok(r['status'] == 'CLEAN' and r['tests']['result'] == 'PASS', '11 after undo all cases pass')

    sln, plc = start('F12')
    swap(plc + FB, 'NewSample AND NOT bNewSampleOld', 'NewSample')
    swap(plc + FB, 'IF SampleId = LastSampleId THEN', 'IF FALSE AND SampleId = LastSampleId THEN')
    r = k.call('plc_autofix', project=sln, test=TEST)
    bad = [x for x in r['tests']['cases'] if x['result'] == 'FAIL']
    k.ok(r['status'] == 'LOGIC_FAILED' and bad[0]['id'] == '02' and 'PassCount：期望 1，实际 5' in str(bad[0]['failures']), '12 double count across cycles: caught')
    row(12, '跨周期重复计数', '去掉上升沿判断和重复编号检查', '保持 5 个周期应只计 1 次', '用例 02：' + next(x for x in bad[0]['failures'] if 'PassCount' in x), '停止：' + r['reason'], r['status'])

    # further rules
    sln, plc = start('F13')
    swap(plc + FB, 'LastSampleId : DINT;               // 最近一个被接受的编号\n', '', 'declaration')
    r = k.call('plc_autofix', project=sln, test=TEST)
    k.ok(r['status'] == 'FIXED' and 'restore_declaration' in str(r['rounds']), 'removed declaration restored from the last good build')
    swap(plc + 'POUs/MAIN.TcPOU', 'GVL_Reducer.eStatus :=', 'eStatus :=')
    swap(plc + FB, 'E_QualityResult.Pass;', 'E_QualityResult.Passs;')
    r = k.call('plc_autofix', project=sln, test=TEST)
    k.ok(r['status'] == 'FIXED' and {'gvl_prefix', 'near_member'} <= {f['rule'] for x in r['rounds'] for f in x['fixes']} and len(r['rounds']) == 2, 'two errors in two files fixed in one round')
    c.LEVEL = 1
    swap(plc + FB, 'IF ResetStats THEN', 'IF ResetStats')
    k.ok(k.err('plc_autofix', project=sln)['code'] == 'LEVEL_TOO_LOW', 'no XAE level: says so')
    r = k.call('plc_autofix', project=sln, engine='offline', test=TEST)
    k.ok(r['status'] == 'FIXED' and r['evidence'] == 'MOCK', 'offline engine works and is labelled MOCK')
    c.LEVEL = 3
    pp = fs.resolve(plc + 'PLC1.plcproj')[1]
    pp.write_bytes(pp.read_bytes().replace(b'<Name>PLC1</Name>', b'<Name>PLC1</Name><PreBuildEvent>copy a b</PreBuildEvent>', 1))
    k.ok(k.err('plc_autofix', project=sln)['code'] == 'CUSTOM_BUILD_EVENT', 'custom build command stops automatic builds')
    out = os.environ.get('TCMCP_FAULT_REPORT')
    if out:
        Path(out).write_text(json.dumps(FAULTS, ensure_ascii=False, indent=1), encoding='utf-8')


def onsite_script(k):
    """The on-site acceptance script itself, on the simulated desktop: it must say so and must notice a lost window."""
    import contextlib, io, onsite
    k.t.section('v3 现场验收脚本（模拟桌面）')
    k.fresh()
    with contextlib.redirect_stdout(io.StringIO()):
        real_newest, engineering.newest = engineering.newest, lambda p: p.replace('-latest', '-0000-0017')      # no device descriptions here
        os.environ['FAKE_XAE_PERSIST'] = '1'
        try:
            run, ok = onsite.main(idle_s=1, ask=False)
        finally:
            engineering.newest = real_newest
            del os.environ['FAKE_XAE_PERSIST']
    rows = {r['check']: r['result'] for r in run.rows}
    k.ok(ok and len(run.rows) == 55 and k.n('launches') == 1, 'all steps pass with one XAE' + ('' if ok else str([r for r in run.rows if r['result'] != '通过'])))
    d = max((c.output_dir() / 'reports').glob('onsite_*'))
    text = (d / '现场验收.txt').read_text(encoding='utf-8-sig')
    k.ok('模拟环境，不能作为现场验收' in text and '一个拼写错误自动修复' in rows, 'the result says it is simulated')
    k.fresh()
    time.sleep(1)                              # the project name has one-second resolution
    real = onsite.Run.same

    def lose(self, title, before):
        if title == '3 次编译后窗口不变':
            k.desk.save([])
        real(self, title, before)
    onsite.Run.same = lose
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            run, ok = onsite.main(idle_s=1, ask=False)
    finally:
        onsite.Run.same = real
    k.ok(not ok and any(r['result'] == '不通过' and '窗口不变' in r['check'] for r in run.rows), 'a vanished window is reported as failed')


def run(t, s):
    k = Kit(t, s)
    for part in (sessions, verdicts, offline_mode, simulator, demo, faults, onsite_script):
        part(k)
