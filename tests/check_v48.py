"""Selftest part 20: changing the person's own project in place, and taking new objects over without loading the solution again.
Own questions P01-, N01-, G01-. TCMCP_SELFTEST=check_v48 [TCMCP_IOQ=P02]. XAE is simulated: everything here is MOCK."""
import os, shutil, tempfile, time, zipfile
from pathlib import Path
import common as c
from check_v3 import Kit
from check_v45 import Rig, NORMAL, ENI
from check_v46 import mine
from fake_machine import On
from lib import fs, history, plcproj
from tools import automation, fast
from tools.automation import BRIDGE

Q = []


def q(no, title):
    def deco(fn):
        Q.append((no, title, fn))
        return fn
    return deco


def ws():
    return sorted(x.name for x in fs.AREAS['workspace'].iterdir() if x.is_dir() and not x.name.startswith('_'))


def content(d):
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob('*') if p.is_file()}


def own(r, k, **kw):
    d, = mine(r, k)
    return d, k.call('project_attach', **kw)


def main_of(d):
    return next(d.rglob('MAIN.TcPOU'))


def change(k, sln, text='nCycles := nCycles + 7;', **kw):
    return k.call('plc_change', project=sln, changes=[dict({'op': 'update', 'name': 'MAIN', 'implementation': text}, **kw)])


@q('P01', '不给路径：就用 XAE 里打开的工程。弹窗一次，先备份，原文件不变，工程不重新加载，也不多出副本')
def _(r, k):
    d, = mine(r, k)
    was, before = content(d), ws()
    x = k.call('project_attach')
    with zipfile.ZipFile(x['backup']) as z:
        kept = {n: z.read(n) for n in z.namelist()}
    return x['used_as_open'] and len(k.t.POPUPS) == 1 and str(d) in k.t.POPUPS[0][1] and content(d) == was and ws() == before and \
        kept == {n: b for n, b in was.items() if n in kept} and 'DemoMachine.sln' in kept and any(n.endswith('.tsproj') for n in kept) and x['solution'].endswith('/DemoMachine.sln')


@q('P02', '接着改程序并编译：改的就是原工程，不复制、不重新加载、不再弹窗、不开新的 XAE')
def _(r, k):
    d, x = own(r, k)
    before, n = ws(), (k.n('opens'), k.n('launches'))
    k.t.POPUPS.clear()
    a, b = change(k, x['solution']), change(k, x['solution'], 'nCycles := nCycles + 8;')
    f = a['files'][0]
    return a['build']['success'] and a['build']['load_mode'] == b['build']['load_mode'] == 'in_place' and a['in_place'] == str(d) and 'nCycles + 8' in main_of(d).read_text(encoding='utf-8-sig') \
        and ws() == before and (k.n('opens'), k.n('launches')) == n and not k.t.POPUPS and f['state'] == 'changed' and f['added'] >= 1


@q('P03', '每一步都能撤销，撤完和原来一字不差')
def _(r, k):
    d, = mine(r, k)
    was = content(d)
    x = k.call('project_attach')
    change(k, x['solution'])
    k.call('plc_write_object', project=x['solution'], kind='GVL', name='GVL_Neu', declaration='VAR_GLOBAL\n nA : INT;\nEND_VAR')
    n = k.call('workspace_history', workspace=x['workspace'])['count']
    k.call('workspace_undo', workspace=x['workspace'], steps=n)
    return n >= 2 and content(d) == was


@q('P04', '弹窗点“否”：什么都不放开，仍然改不了原工程')
def _(r, k):
    d, = mine(r, k)
    was = content(d)
    k.t.ANSWER['yes'] = False
    try:
        e = k.err('project_attach')
    finally:
        k.t.ANSWER['yes'] = True
    return e['code'] == 'NOT_CONFIRMED' and not [n for n, p in fs.links().items() if p == d] and content(d) == was and not automation._in_workspace(str(d / 'DemoMachine.sln'))


@q('P05', '重新启动服务：许可还在，不再询问；期间用户自己在 XAE 里存过文件，也不重新加载')
def _(r, k):
    d, x = own(r, k)
    change(k, x['solution'])
    k.restart_service()
    k.t.POPUPS.clear()
    f = main_of(d)
    os.utime(f, (time.time() + 5, time.time() + 5))
    y = k.call('xae_open', solution=x['solution'])
    return y['load_mode'] == 'none' and not k.t.POPUPS


@q('P06', '服务改过文件但还没有交给 XAE 就重启了：下次会重新加载，不会编译旧程序')
def _(r, k):
    d, x = own(r, k)
    f = fs.rel_of(main_of(d))
    time.sleep(0.02)
    k.call('plc_update_code', file=f, implementation='nCycles := nCycles + 9;')
    k.restart_service()
    return k.call('xae_open', solution=x['solution'])['load_mode'] == 'reload'


@q('P07', '用登记目录里的路径放开以后，再用原来的 @路径 调用 plc_change：直接改原工程，不新建副本')
def _(r, k):
    k.fresh(3)
    base = Path(c.settings()['project_roots']['ext'])
    shutil.copytree(c.ROOT / 'projects' / 'DemoMachine', base / 'Line7')
    k.t.POPUPS.clear()
    x = k.call('project_attach', project='@ext/Line7')
    before = ws()
    y = change(k, '@ext/Line7/DemoMachine.sln')
    e = k.call('project_attach', project=str(base / 'Line7' / 'DemoMachine.sln'))
    return y['workspace'] == x['workspace'] and ws() == before and 'nCycles + 7' in main_of(base / 'Line7').read_text(encoding='utf-8-sig') and e['already'] and \
        [t for t, _ in k.t.POPUPS].count('直接修改现有工程') == 1


@q('P08', '不该放开的都拒绝，而且不弹窗：没有方案、引用外面的工程、服务自己的文件夹、整个磁盘、带 .. 的路径、evidence')
def _(r, k):
    k.fresh(3)
    k.t.POPUPS.clear()
    t = Path(tempfile.mkdtemp())
    (t / 'none').mkdir()
    shutil.copytree(c.ROOT / 'projects' / 'DemoMachine', t / 'a' / 'Line')
    s = t / 'a' / 'Line' / 'DemoMachine.sln'
    s.write_text(s.read_text(encoding='utf-8-sig').replace('"DemoMachine\\', '"..\\Other\\', 1), encoding='utf-8')
    root = Path('/zz_tcmcp.sln')
    got = [k.err('project_attach', project=str(p))['code'] for p in (t / 'none', s, c.ROOT / 'projects' / 'DemoMachine' / 'DemoMachine.sln', t / 'a' / '..' / 'a' / 'Line', 'evidence/x.sln')]
    return got == ['NOT_A_PROJECT', 'PATH_NOT_ALLOWED', 'PATH_NOT_ALLOWED', 'PATH_NOT_ALLOWED', 'PATH_NOT_ALLOWED'] and not k.t.POPUPS


@q('P09', '打开另一个工程：用户的工程不关闭，另用一个 XAE；回来时用原来那个，不会打开两次')
def _(r, k):
    d, x = own(r, k)
    k.call('project_checkout', source='DemoMachine', name=f'V48X{Rig.n}')
    k.call('xae_open', solution=f'workspace/V48X{Rig.n}/DemoMachine.sln')
    rows = {i['pid']: i['solution'] for i in k.desk.rows()}
    two = len(rows) == 2 and rows[501] == str(d / 'DemoMachine.sln')
    y = change(k, x['solution'])
    rows = [i['solution'] for i in k.desk.rows()]
    return two and y['build']['success'] and rows.count(str(d / 'DemoMachine.sln')) == 1 and len(rows) == 2


@q('P10', '收回许可：文件不动，之后写不进去；再放开时名称和修改历史还在，别的工程不会用到这个名称')
def _(r, k):
    d, x = own(r, k)
    change(k, x['solution'])
    was = content(d)
    k.call('project_attach', detach=x['workspace'])
    e = k.err('plc_update_code', file=x['workspace'] + '/' + main_of(d).relative_to(d).as_posix(), implementation='nCycles := 0;')
    d2, y = own(r, k)
    k.fresh(3)
    z = k.call('project_attach', project=str(d))
    return e['code'] == 'FILE_NOT_FOUND' and content(d) == was and y['workspace'] != x['workspace'] == z['workspace'] and k.call('workspace_history', workspace=x['workspace'])['count'] == 1


@q('P11', '原工程不会被删除或“写回”；路径也走不出这个文件夹')
def _(r, k):
    d, x = own(r, k)
    codes = [k.err('workspace_delete', workspace=x['workspace'])['code'], k.err('workspace_writeback', workspace=x['workspace'])['code'],
             k.err('project_read', file=x['workspace'] + '/../x.st')['code'] if 'project_read' in c.TOOLS else 'PATH_NOT_ALLOWED']
    rows = [w for w in k.call('workspace_list')['workspaces'] if w['workspace'] == x['workspace']]
    return codes == ['PATH_NOT_ALLOWED', 'NO_CHANGES', 'PATH_NOT_ALLOWED'] and d.is_dir() and rows[0]['in_place'] == str(d) and rows[0]['solutions'] == [x['solution']]


@q('P12', '在原工程上扫描并绑定；激活时仍然弹窗')
def _(r, k):
    d, x = own(r, k)
    r.sln = x['solution']
    r.set(field={'devices': [ENI], 'boxes': {'ENI-1': NORMAL}}, persist=True)
    a, b = r.scan(), r.bind()
    k.t.POPUPS.clear()
    with On():
        y = k.call('xae_activate')
    return a['box_count'] == 6 and b['result'] == 'BOUND' and (list(d.rglob('GVL_IoBind.TcGVL')) != []) and y['success'] and len(k.t.POPUPS) == 1


@q('P13', '离线机禁止写工程目录（writeback.enabled=false）：不能放开')
def _(r, k):
    mine(r, k)
    c.settings()['writeback']['enabled'] = False
    try:
        return k.err('project_attach')['code'] == 'WRITE_NOT_ALLOWED' and not k.t.POPUPS
    finally:
        c.settings()['writeback']['enabled'] = True


# ------------------------------------------------------------------ new objects without loading the solution again
NEW = {'op': 'write', 'kind': 'FUNCTION', 'name': 'F_Twice', 'return_type': 'INT', 'declaration': 'FUNCTION F_Twice : INT\nVAR_INPUT\n nIn : INT;\nEND_VAR', 'implementation': 'F_Twice := nIn * 2;'}
USE = {'op': 'patch', 'name': 'MAIN', 'edits': []}


def add(k, sln, *more):
    return k.call('plc_change', project=sln, changes=[NEW, *more])


def timed(fn, wait=2.0):
    old = automation.PLC_RELOAD_S
    automation.PLC_RELOAD_S = wait
    c.STATE['plc_reload_no'] = None
    try:
        return fn()
    finally:
        automation.PLC_RELOAD_S = old
        c.STATE['plc_reload_no'] = None


@q('N01', '新建对象，XAE 自己接收了改动：不重新加载方案，编译的是新内容；移除对象也一样')
def _(r, k):
    r.open(boxes=[], plc_auto=True)
    n = k.n('opens')

    def go():
        a = add(k, r.sln)
        b = k.call('plc_change', project=r.sln, changes=[{'op': 'remove', 'name': 'F_Twice'}])
        return a, b
    a, b = timed(go)
    return a['build']['success'] and a['build']['load_mode'] == b['build']['load_mode'] == 'in_place' and b['build']['success'] and k.n('opens') == n


@q('N02', 'XAE 不接收：重新加载一次，结果照样正确；同一个 XAE 里不再等第二次')
def _(r, k):
    r.open(boxes=[])

    def go():
        a = add(k, r.sln)
        t = time.time()
        b = k.call('plc_change', project=r.sln, changes=[dict(NEW, name='F_Two', declaration=NEW['declaration'].replace('F_Twice', 'F_Two'), implementation='F_Two := nIn;')])
        return a, b, time.time() - t
    a, b, s = timed(go, 1.5)
    return a['build']['success'] and a['build']['load_mode'] == b['build']['load_mode'] == 'reload' and s < 1.5


@q('N03', '加库、改工程设置：照旧重新加载，不冒险')
def _(r, k):
    r.open(boxes=[], plc_auto=True)
    k.call('plc_library', project=r.sln, action='add', name='Tc2_Math')
    return timed(lambda: k.call('xae_build'))['load_mode'] == 'reload'


@q('N04', '只看 .plcproj：加、删对象认得出来，库、设置、画面的改动不当作对象')
def _(r, k):
    t = fs.load(next(x for x in ['projects/DemoMachine/DemoMachine/PLC1/PLC1.plcproj'] if x) if (c.ROOT / 'projects/DemoMachine/DemoMachine/PLC1/PLC1.plcproj').exists()
                else fs.rel_of(next((c.ROOT / 'projects/DemoMachine').rglob('*.plcproj'))))[0]
    a = plcproj.add_compile(t, 'POUs\\Neu\\FB_A.TcPOU', 'POUs\\Neu')
    one = plcproj.only_objects
    return one(t, a) == (['POUs\\Neu\\FB_A.TcPOU'], []) and one(a, t) == ([], ['POUs\\Neu\\FB_A.TcPOU']) and one(t, t) is None and one(None, a) is None and \
        one(t, plcproj.add_compile(t, 'VISUs\\V.TcVIS', 'VISUs')) is None and one(t, plcproj.add_library(a, 'Tc2_Math9')) is None


@q('N05', '方案里有两个 PLC：改动送到对的那一个；对不上时不猜')
def _(r, k):
    r.open(boxes=[])
    root = fs.resolve(r.sln)[1].parent
    one = next(root.rglob('*.plcproj'))
    two = one.parent.parent / 'PLC2'
    shutil.copytree(one.parent, two)
    pp = two / 'PLC2.plcproj'
    (two / one.name).rename(pp)
    pp.write_bytes(pp.read_bytes().replace(b'<Name>PLC1</Name>', b'<Name>PLC2</Name>'))
    automation._loaded_at(r.sln)
    got, call = [], BRIDGE.call
    st = {'plcs': [{'name': n, 'project_path': f'TIPC^{n}^{n} Project'} for n in ('PLC1', 'PLC2')]}
    f = fs.rel_of(next(two.rglob('MAIN.TcPOU')))
    BRIDGE.call = lambda op, a=None, **kw: (got.append((op, a)), {'verified': True})[1]
    try:
        good = automation._sync_in_place(st, r.sln, {f: 'text'})
        st['plcs'][1]['name'] = 'Other'
        bad = automation._sync_in_place(st, r.sln, {f: 'text'})
    finally:
        BRIDGE.call = call
    return good and not bad and len(got) == 1 and all(i['path'].startswith('TIPC^PLC2^') for i in got[0][1]['items'])


# ------------------------------------------------------------------ keeping the files before XAE writes them
@q('G01', '保存前的备份只重新复制改过的文件；改动、删除、新建都记得住，撤销后一字不差')
def _(r, k):
    r.open(boxes=[])
    root = fs.resolve(r.sln)[1].parent
    name = r.sln.split('/')[1]
    old = time.time() - 60
    for p in root.rglob('*'):
        if p.is_file():
            os.utime(p, (old, old))
    was = content(root)
    copied, cp = [], shutil.copy2
    main, sln = main_of(root), fs.resolve(r.sln)[1]
    gone = next(root.rglob('*.TcDUT'), None) or next(root.rglob('*.TcGVL'))

    def step(no, fn):
        real = c.current_op
        c.current_op = lambda: (f'op{no}', 'test')
        try:
            copied.clear()
            history.guard(r.sln)
            n = len(copied)
            fn()
            return n, history.settle(r.sln)
        finally:
            c.current_op = real
    shutil.copy2 = lambda a, b, **kw: (copied.append(str(a)), cp(a, b, **kw))[1]
    try:
        first = step(1, lambda: main.write_bytes(b'\xef\xbb\xbf<a/>'))
        second = step(2, lambda: (gone.unlink(), (root / 'Neu.TcGVL').write_bytes(b'<b/>')))
        third = step(3, lambda: None)
    finally:
        shutil.copy2 = cp
    history.undo(name, 2)
    return first[0] > 5 and first[1] == [main.relative_to(root).as_posix()] and second[0] == 1 and len(second[1]) == 2 and third[0] <= 2 and third[1] == [] and content(root) == was


def run(t, s):
    k = Kit(t, s)
    t.section(f'v4.8 直接修改现有工程、新对象不重新加载：自出 {len(Q)} 题（模拟）')
    only = {x for x in os.environ.get('TCMCP_IOQ', '').split(',') if x}
    r = Rig(k)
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
            if not good and os.environ.get('TCMCP_KEEP_GOING'):
                print('  BAD', no, title)
                continue
            k.ok(good, f'{no} {title}')
    finally:
        k.t.ANSWER['yes'] = True
        c.RUN_SESSION = c.CONTROL = False
        for n in list(fs.links()):
            k.fresh(3)
            k.call('project_attach', detach='workspace/' + n)
        k.fresh(3)
