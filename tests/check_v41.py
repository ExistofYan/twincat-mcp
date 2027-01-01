"""Selftest part 13: XAE crashes. The service has to notice it, start XAE again without asking, and stop after two crashes."""
import json, os, struct, time
from pathlib import Path
import common as c
from check_v3 import Kit
from lib import crash, fs, jobs, minidump, winobs
from tools import automation

SIG = 'TwinCAT System Manager.dll 3.1.0.4394 c0000005 +'


def _side(name):
    return Path(os.environ['FAKE_XAE_ROT'] + '.' + name)


def plan(k, *ops, times=1, **kw):
    _side('crash').write_text(json.dumps(dict(ops=ops, times=times, **kw)))


def recovery(k):
    k.t.section('v4.1 XAE 崩溃：自动重开，不弹确认窗口，最多两次')
    asked = []
    hook, c.CONFIRM_HOOK = c.CONFIRM_HOOK, lambda t, x: asked.append(t) or None        # nobody is at the machine
    c.settings()['xae']['confirm_start'], was = False, c.settings()['xae']['confirm_start']
    try:
        k.fresh(3)
        k.call('project_checkout', source='DemoMachine', name='V41A')
        sln = 'workspace/V41A/DemoMachine.sln'
        k.call('xae_start')
        c.settings()['xae']['confirm_start'] = True
        plan(k, 'open')
        t = time.time()
        r = k.call('xae_open', solution=sln)
        k.ok(r['recovered']['how'].startswith('XAE 崩溃，自动重开') and r['recovered']['before'][0]['crash'] == SIG + '00b1d5f3', 'XAE crashes while opening: opened in a new one, with the crash named')
        k.ok(asked == [] and k.n('launches') == 2 and time.time() - t < 20, 'nobody was asked and nothing waited for')
        k.ok(crash.gentle() and [x['pid'] for x in k.desk.rows()] == [r['pid']], 'remembered; one XAE, not two')
        plan(k, 'open', times=9, normal_only=True)
        k.ok('recovered' not in k.call('xae_open', solution=sln, force=True), 'after a crash the first try is already the gentle one')
        plan(k, 'open', times=9)
        n = k.n('launches')
        e = k.err('xae_open', solution=sln, force=True)
        k.ok(e['code'] == 'XAE_CRASHED' and len(e['tries']) == 2 and k.n('launches') == n + 1 and SIG in e['error'], 'crashes every time: two tries, then the finding')
        k.ok('不要反复重试' in e['hint'] and '工程文件可以排除' in e['hint'] and e['repair'] and asked == [], 'the files are unchanged since they last loaded: it is XAE')
        e2 = k.err('xae_open', solution=sln)
        k.ok(e2['code'] == 'XAE_CRASHED' and '没有再试' in e2['error'] and k.n('launches') == n + 1, 'the same again: answered at once')
        k.err('xae_open', solution=sln, force=True)
        _side('crash').unlink()
        k.ok(k.call('xae_open', solution=sln, force=True)['project_loaded'] and crash.history()['given_up'] == 0, 'after the repair it works again')
        k.ok(asked == [], 'still nobody asked')

        for mode, title in (('rpc', 'XAE_FAILED with an RPC error is a crash'), ('reporting', 'the process stays while Windows writes the dump')):
            plan(k, 'open', mode=mode)
            t = time.time()
            r = k.call('xae_open', solution=sln, force=True)
            k.ok(r['recovered']['before'][0]['crash'].startswith(SIG) and time.time() - t < 20 and asked == [], title)
        k.ok(k.call('xae_status')['started'] and k.call('xae_open', solution=sln)['load_mode'] == 'none', 'work goes on next to the process that Windows still reports on')
        k.desk.save([x for x in k.desk.rows() if not x.get('reporting')])

        plan(k, 'build')
        e = k.err('xae_build', force=True)
        k.ok(e['code'] == 'XAE_DIED' and e['crash']['module_built'] == '2026-09-28' and e['crash']['offset'] == '00b1d5f3', 'a crash in a build is reported with its record; after so many crashes in a row the build is not repeated any more')
        k.ok(k.call('xae_open', solution=sln)['project_loaded'] and asked == [], 'the next call starts XAE without asking again')

        # a crash while nothing was running, noticed by xae_status
        pid = k.call('xae_status')['pid']
        row = next(x for x in k.desk.rows() if x['pid'] == pid)
        k.desk.change(pid, created=777)
        automation._remember(pid, True)
        with open(_side('events'), 'a', encoding='utf-8') as f:
            f.write(_ev('Application Error', 1000, ['TcXaeShell.exe', '1', '0', 'x.dll', '1.0.0.0', '0', 'c0000005', '1', f'{pid:x}', f'{777:x}']))
        k.desk.close(pid)
        k.ok(not k.call('xae_status')['started'] and k.call('xae_open', solution=sln)['project_loaded'] and asked == [], 'crashed while idle: opened again without asking')
        n = len(crash.history()['crashes'])
        plan(k, 'build')
        k.err('xae_build', force=True)
        k.err('xae_save')
        k.ok(len(crash.history()['crashes']) == n + 1, 'one crash is counted once')
        k.call('xae_open', solution=sln)

        # what the user closes stays closed
        now = k.call('xae_status')['pid']
        k.desk.change(now, created=5)          # an earlier XAE with the same number has crashed, this one has not
        automation._remember(now, True)
        k.desk.close(now)
        e = k.err('xae_build')
        k.ok(e['code'] in ('XAE_CLOSED', 'XAE_NOT_STARTED', 'NO_SOLUTION', 'XAE_NOT_RUNNING') and [x['pid'] for x in k.desk.rows()] == [], 'closed without a crash record: closed by the user, not opened again')

        # an XAE of the user: since 4.9 a crash (not a window that was closed) is followed by a new one, as the user asked for on 2026-12-30
        k.fresh(3)
        path = str(fs.resolve(sln)[1])
        k.desk.add(701, path)
        plan(k, 'open')
        r = k.call('xae_open', solution=sln, force=True)
        k.ok(r['recovered']['before'][0]['crash'].startswith(SIG) and k.n('launches') == 1 and asked == [], 'the XAE of the user crashed: opened again, and said so')

        # a running XAE of ours in which the project does not load
        k.fresh(3)
        c.settings()['xae']['confirm_start'] = False
        k.call('xae_open', solution=sln)
        c.settings()['xae']['confirm_start'] = True
        _side('broken').write_text('2')
        r = k.call('xae_open', solution=sln, force=True)
        k.ok(r['recovered']['how'] == '重新启动 XAE 后再打开' and len(k.desk.rows()) == 1 and asked == [], 'loaded nothing twice: our own XAE is replaced without asking')
        _side('broken').write_text('2')
        k.desk.change(k.desk.rows()[0]['pid'], sticky=True)
        e = k.err('xae_open', solution=sln, force=True)
        k.ok(e['code'] == 'PROJECT_LOAD_FAILED' and '没有关掉' in e['restart_xae'] and len(k.desk.rows()) == 1 and asked == [], 'with something unsaved it stays open, no second window, no waiting for a person')
    finally:
        c.CONFIRM_HOOK = hook
        c.settings()['xae']['confirm_start'] = was
        _side('broken').unlink(missing_ok=True)


def new_project(k):
    k.t.section('v4.1 新建工程时崩溃')
    asked = []
    hook, c.CONFIRM_HOOK = c.CONFIRM_HOOK, lambda t, x: asked.append(t) or None
    was, c.settings()['xae']['confirm_start'] = c.settings()['xae']['confirm_start'], False
    try:
        k.fresh(3)
        k.call('xae_start')
        c.settings()['xae']['confirm_start'] = True
        plan(k, 'new_project', mode='rpc')
        r = k.call('tc_new_project', name='V41N')
        k.ok(r['recovered']['before'][0]['crash'].startswith(SIG) and r['solution_rel'] == 'workspace/V41N/V41N.sln' and asked == [], 'the half-made folder is put aside and the project is made in a new XAE')
        plan(k, 'new_project', times=9)
        e = k.err('tc_new_project', name='V41M')
        k.ok(e['code'] == 'XAE_CRASHED' and len(e['tries']) == 2 and '新建空工程时也崩溃过' in e['hint'], 'an empty project crashes too: not the files')
        k.ok(not (fs.AREAS['workspace'] / 'V41M').exists(), 'the name is free again')
        k.err('tc_new_project', name='V41M')
        n = k.n('launches')
        e = k.err('tc_new_project', name='V41M')
        k.ok(len(e['tries']) == 1 and k.n('launches') == n + 1, 'known to crash: one try is enough')
        _side('crash').unlink()

        k.fresh(3)
        c.settings()['xae']['confirm_start'] = False
        k.call('xae_start')
        c.settings()['xae']['confirm_start'] = True
        plan(k, 'build')
        r = k.call('motion_project', name='V41P', axes=[{}])
        s = {x['step']: x for x in r['steps']}
        k.ok(r['resumed_after_crash'] == {'step': '第一次编译', 'crash': SIG + '00b1d5f3'} and s['检查代码、MC 引脚和画面']['detail']['unchanged'] and k.n('launches') == 2 and asked == [],
             'a crash in the middle of motion_project: goes on in a new XAE, finished steps are kept')
        plan(k, 'build', times=2)
        e = k.err('motion_project', project='workspace/V41P/V41P.sln', axes=[{}], overwrite=True)
        k.ok(e['code'] == 'XAE_DIED' and k.n('launches') == 3, 'a second crash ends it')
        k.ok(jobs.outcome({'state': 'failed', 'result': {'code': 'XAE_CRASHED'}}) == {'category': 'XAE 自身故障', 'code': 'XAE_CRASHED', 'retryable': False, 'next': jobs.CLASS[1][2]}, 'a job says that repeating does not help')
        k.ok(jobs.outcome({'state': 'unknown'})['next'].startswith('先读回'), 'the other outcomes are as before')
    finally:
        c.CONFIRM_HOOK = hook
        c.settings()['xae']['confirm_start'] = was


# ------------------------------------------------------------------ the evidence
def _ev(who, eid, data):
    return (f"<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><Provider Name='{who}'/><EventID>{eid}</EventID>"
            f"<TimeCreated SystemTime='2026-12-28T01:30:00.0Z'/></System><EventData>" + ''.join(f'<Data>{x}</Data>' for x in data) + '</EventData></Event>')


def _wer(kind, module, version, stamp, a, b):
    return _ev('Windows Error Reporting', 1001, ['1', '4', kind, 'x', '0', 'TcXaeShell.exe', '15.0.0.0', '5a000000', module, version, stamp, a, b, '', '', 'files',
                                                 r'C:\ProgramData\Microsoft\Windows\WER\ReportQueue\AppCrash_TcXaeShell.exe_0'])


def dump(target=0x10):
    """A small 32 bit dump: one crash in System Manager, called from the PLC part, with a foreign module in the process."""
    mods = [(0x10000000, 0x2000000, r'C:\TwinCAT\3.1\x\TwinCAT System Manager.dll', (3, 1, 0, 4394), 0x6ABA6281), (0x20000000, 0x100000, r'C:\TwinCAT\3.1\x\TCatPlc.dll', (3, 1, 0, 9), 0x6ABA6000),
            (0x30000000, 0x100000, r'C:\Program Files\Pinyin\ime.dll', (1, 2, 3, 4), 0x60000000), (0x70000000, 0x100000, r'C:\Windows\System32\ntdll.dll', (10, 0, 0, 1), 0x1)]
    head, body = 32 + 12 * 4, bytearray()
    put = lambda b: (body.extend(b), head + len(body) - len(b))[1]
    names = [put(struct.pack('<I', 2 * len(m[2])) + m[2].encode('utf-16-le') + b'\0\0') for m in mods]
    ml = struct.pack('<I', len(mods))
    for (base, size, _, v, stamp), n in zip(mods, names):
        ml += struct.pack('<QIIII', base, size, 0, stamp, n) + struct.pack('<IIII', 0xFEEF04BD, 0x10000, v[0] << 16 | v[1], v[2] << 16 | v[3]) + b'\0' * 36 + b'\0' * 32
    ctx = bytearray(716); struct.pack_into('<I', ctx, 0xC4, 0x5000)
    stack = put(struct.pack('<6I', 7, 0x20001234, 0x5010, 0x30000010, 0x20001234, 0x10000001))
    ctx_at, ml_at = put(bytes(ctx)), put(ml)
    ex = put(struct.pack('<II', 1, 0) + struct.pack('<IIQQII', 0xC0000005, 0, 0, 0x10BCE808, 2, 0) + struct.pack('<15Q', 0, target, *[0] * 13) + struct.pack('<II', 716, ctx_at))
    mem = put(struct.pack('<I', 1) + struct.pack('<QII', 0x5000, 24, stack))
    si = put(struct.pack('<H', 0) + b'\0' * 54)
    dirs = b''.join(struct.pack('<III', k, 0, a) for k, a in ((4, ml_at), (5, mem), (6, ex), (7, si)))
    return b'MDMP' + struct.pack('<III', 0xA793, 4, 32) + b'\0' * 16 + dirs + bytes(body)


def evidence(k):
    k.t.section('v4.1 崩溃证据：事件日志、转储、版本')
    k.fresh(1)
    rows = [_wer('APPCRASH', 'TwinCAT System Manager.dll', '3.1.0.4394', '6aba6281', 'c0000005', '00bce808'), _wer('APPCRASH', 'TwinCAT System Manager.dll', '3.1.0.4394', '6aba6281', 'c0000005', '00b1d5f3'),
            _wer('APPCRASH', 'TwinCAT System Manager.dll', '3.1.0.4394', '6aba6281', 'c0000005', '00bce808'), _wer('APPCRASH', 'msenv.dll', '15.0.35826.140', '67000000', 'c0000005', '00117a63'),
            _wer('BEX', 'StackHash_2beb', '0.0.0.0', '00000000', '0007315c', 'c0000005'), _ev('Application Error', 1000, ['notepad.exe'] + ['1'] * 11), '<Event broken</Event>']
    old, crash.SOURCE = crash.SOURCE, lambda: ''.join(rows)
    try:
        got = crash.read_events()
        k.ok(len(got) == 5 and got[4]['code'] == 'c0000005' and got[4]['offset'] == '0007315c', 'crash records of XAE only, BEX with its other field order')
        r = k.call('xae_crash_log', count=2)
        k.ok(r['found'] == 5 and r['signatures'][0] == {'signature': SIG + '00bce808', 'count': 2, 'last': '2026-12-28 01:30:00', 'module_built': '2026-09-28'} and len(r['events']) == 2, 'the same crash is counted, the most frequent first')
        k.ok(any('4 个不同位置' in x for x in r['conclusions']), 'different places: not one broken file')
        k.ok(not crash.gentle(), 'since 4.6: crashes from before the service started are shown, but do not slow down every opening')
        f = fs.AREAS['workspace'] / 'V41.hdmp'
        f.write_bytes(dump())
        r = k.call('xae_crash_log', dump='workspace/V41.hdmp')
        e = r['last_dump']['exception']
        k.ok(e['at'] == 'TwinCAT System Manager.dll+0x00bce808' and e['null_pointer'] and e['access'] == '读', 'the dump names the module, the offset and a null pointer')
        k.ok(r['last_dump']['stack'][:2] == ['TCatPlc.dll+0x00001234', 'ime.dll+0x00000010'] and [m['name'] for m in r['last_dump']['foreign_modules']] == ['ime.dll'], 'the callers and the modules that are not from Windows or Beckhoff')
        f.write_bytes(dump(0x7FFF0000)[:900])
        k.ok(k.call('xae_crash_log', dump='workspace/V41.hdmp')['dump_problem'], 'a cut dump is said to be unreadable')
        f.unlink()
        k.ok(minidump.built(0) is None and minidump.built(0xFFFFFFF0) is None, 'a stamp that is no date is not shown as one')
    finally:
        crash.SOURCE = old


def on_site(k):
    k.t.section('v4.1 xae_crash_check：结论')
    import sys
    sys.path.insert(0, str(c.ROOT / 'scripts'))
    import crash_check as cc
    all_ok = {n: 'OK' for n in cc.CASES}
    k.ok('silent_mode' in cc.conclude('no', {1: 'OK', 2: 'OK', 3: 'OK', 4: 'OK', 5: 'CRASH'}), 'only the way of the service crashes: it says so and names the setting')
    k.ok('也不是本服务的调用方式' in cc.conclude(None, {1: 'OK', 2: 'OK', 3: 'CRASH'}) and '某个工程' in cc.conclude('no', all_ok) and '不是每次出现' in cc.conclude('yes', all_ok), 'the other endings')
    k.ok('没有崩溃' in cc.conclude(None, {1: 'ERROR'}), 'a step that was not finished proves nothing')
    os.environ['COMPUTERNAME'], old = 'LINEPC77', os.environ.get('COMPUTERNAME')
    k.ok('linepc77' not in cc.mask('on linepc77'), 'no machine name in the report')
    os.environ.pop('COMPUTERNAME') if old is None else os.environ.update(COMPUTERNAME=old)


def run(t, s):
    k = Kit(t, s)
    k.t.ANSWER['yes'] = True
    wait, crash.WAIT_S, corpse, automation.CORPSE_S = crash.WAIT_S, 0, automation.CORPSE_S, 0
    old, crash.SOURCE = crash.SOURCE, lambda: _side('events').read_text(encoding='utf-8') if _side('events').exists() else ''
    try:
        for part in (recovery, new_project, evidence, on_site):
            part(k)
    finally:
        crash.WAIT_S, crash.SOURCE, automation.CORPSE_S = wait, old, corpse
        k.fresh(3)
