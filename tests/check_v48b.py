"""Selftest part 21: CiA402 drives commanded by the PLC. Process data for CSP/CSV/CST, program, SDO, pages, links in one call; and xae_status that never hangs.
Own questions D01-, S01-, H01-. TCMCP_SELFTEST=check_v48b [TCMCP_IOQ=D02]. The bus, XAE and the drives are simulated: everything here is MOCK."""
import os, re, time
import common as c
from check_v3 import Kit
from check_v46 import mine
from check_v45 import Rig, ENI, line, di, term
from fake_machine import On
from lib import fs, links
from tools import automation, mapping, pdo, repair, servo
from tools.automation import BRIDGE
from tools.projects import find_plcproj

Q = []
SW, POS, VEL, TQ, DISP = ('Statusword', 'UINT', 0x6041, 0), ('Position actual value', 'DINT', 0x6064, 0), ('Velocity actual value', 'DINT', 0x606C, 0), ('Torque actual value', 'INT', 0x6077, 0), ('Mode display', 'SINT', 0x6061, 0)
CW, TP, TV, TT, MODE = ('Controlword', 'UINT', 0x6040, 0), ('Target position', 'DINT', 0x607A, 0), ('Target velocity', 'DINT', 0x60FF, 0), ('Target torque', 'INT', 0x6071, 0), ('Mode of operation', 'SINT', 0x6060, 0)


def q(no, title):
    def deco(fn):
        Q.append((no, title, fn))
        return fn
    return deco


def drv(n, rx, tx, idle=(), opt=None, **kw):
    return dict(term(f'Drive {n} (JOINT)', 'JOINT', 0x700, [('RxPDO', 'out', rx), ('TxPDO', 'in', tx)], vendor=0x999, item=5), idle=list(idle), pdo=opt or {}, **kw)


FULL = lambda n: drv(n, [CW, TP, TV, TT, MODE], [SW, POS, VEL, TQ, DISP])
SHORT = lambda n, **kw: drv(n, [CW, TP], [SW, POS], **kw)
FIX = {'RxPDO': {'index': 0x1600, 'fixed': True, 'exclude': [0x1601]}, 'TxPDO': {'index': 0x1A00, 'fixed': True}, 'Rx all': {'index': 0x1601, 'fixed': True, 'exclude': [0x1600]}, 'Tx more': {'index': 0x1A01, 'fixed': True}}
CHOICE = lambda n: SHORT(n, opt=FIX, idle=[('Rx all', 'out', [CW, TP, TV, TT, MODE]), ('Tx more', 'in', [VEL, TQ, DISP])])


def scanned(r, *boxes, **kw):
    r.open(boxes=line(more=list(boxes)), **kw).scan()
    r.k.t.POPUPS.clear()
    return r


def box(r, n=1):
    return next(b for b in pdo.drives() if b['name'].startswith(f'Drive {n}'))


def have(b):
    return {int(e['index'][:4], 16) for p in b['pdos'] for e in p['entries']}


@q('D01', 'PDO 已经够 CSP/CSV/CST：只报告，不改')
def _(r, k):
    x = scanned(r, FULL(1)).k.call('pdo_setup')
    return x['changed'] == [] and set(x['drives'][0]['modes'].values()) == {'可以用'} and not [y for y in r.log() if y[0] == 'consume' and 'ProcessData' in y[2]]


@q('D02', '驱动器里有现成的 PDO：换成含有全部对象的那一组，互斥的自动停用')
def _(r, k):
    scanned(r, CHOICE(1))
    d = k.call('pdo_setup', dry_run=True)
    was = have(box(r))
    x = k.call('pdo_setup')
    return was == {0x6040, 0x607A, 0x6041, 0x6064} and '启用 0x1601 Rx all' in d['drives'][0]['changes'] and any('停用 0x1600' in y for y in d['drives'][0]['changes']) and \
        x['saved'] and have(box(r)) >= pdo.needed(pdo.MODES) and {p['name'] for p in box(r)['pdos']} == {'Rx all', 'TxPDO', 'Tx more'} or print(d, x, box(r))


@q('D03', '没有现成的 PDO：往内容可改的 PDO 里增加对象，原来的条目不动')
def _(r, k):
    x = scanned(r, SHORT(1)).k.call('pdo_setup')
    b = box(r)
    return have(b) == pdo.needed(pdo.MODES) and [e['name'] for e in b['pdos'][0]['entries']][:2] == ['Controlword', 'Target position'] and b['pdos'][0]['entries'][-1]['index'].startswith('6060') and 'note' in x['drives'][0]


@q('D04', 'PDO 内容固定又没有别的可选：说明缺哪个对象、能用哪几种模式，任何驱动器都不改')
def _(r, k):
    fixed = drv(2, [CW, TP, TV, MODE], [SW, POS, VEL, DISP], opt={'RxPDO': {'index': 0x1600, 'fixed': True}, 'TxPDO': {'index': 0x1A00, 'fixed': True}})
    scanned(r, SHORT(1), fixed)
    n = len(r.log())
    e = k.err('pdo_setup')
    two = k.call('pdo_setup', drive='Drive 2', modes=['CSP', 'CSV'])
    return e['code'] == 'PDO_MISSING' and '0x6071' in e['error'] and 'CSP' in e['hint'] and not [y for y in r.log()[n:] if y[0] == 'consume'] and two['changed'] == [] and two['drives'][0]['modes']['CST'].startswith('缺')


@q('D05', 'XAE 没有接受改动：不报成功，工程退回原样')
def _(r, k):
    scanned(r, SHORT(1)).set(pdo_deaf=True)
    e = k.err('pdo_setup')
    return e['code'] == 'NOT_APPLIED' and e['rolled_back']


@q('D06', '安全（FSoE）PDO 和必选 PDO 不会被停用')
def _(r, k):
    opt = {'RxPDO': {'index': 0x1600, 'fixed': True, 'mandatory': True, 'exclude': [0x1601]}, 'TxPDO': {'index': 0x1A00}, 'Rx all': {'index': 0x1601, 'fixed': True}}
    scanned(r, SHORT(1, opt=opt, idle=[('Rx all', 'out', [CW, TP, TV, TT, MODE])]))
    e = k.err('pdo_setup')
    p = lambda i, n, d=(), **o: {'index': i, 'dir': 'out', 'name': n, 'fixed': True, 'mandatory': False, 'exclude': set(), 'active': False, 'objects': list(d), 'bits': 0, 'element': None, **o}
    plan = pdo.decide([p(0x1600, 'a', [0x6040], active=True, mandatory=True, exclude={0x1601}), p(0x1601, 'b', [0x6040, 0x60FF]), p(0x1602, 'c', [0x60FF])], {0x6040, 0x60FF})
    return e['code'] == 'PDO_MISSING' and [x['name'] for x in plan['enable']] == ['c'] and plan['drop'] == []


@q('D07', '双轴驱动器：两个通道都补齐')
def _(r, k):
    up = lambda e, n=0x800: (e[0] + ' 2', e[1], e[2] + n, e[3])
    b = drv(1, [CW, TP], [SW, POS])
    b['pdos'] += [('RxPDO 2', 'out', [up(CW), up(TP)]), ('TxPDO 2', 'in', [up(SW), up(POS)])]
    b['type'] = 'DUAL'
    scanned(r, b)
    k.call('pdo_setup')
    p = {x['name']: {int(e['index'][:4], 16) for e in x['entries']} for x in box(r)['pdos']}
    return have(box(r)) == pdo.needed(pdo.MODES) | pdo.needed(pdo.MODES, 1) and 0x68FF in p['RxPDO 2'] and 0x60FF in p['RxPDO']


@q('D08', '要停用的 PDO 已经有链接：不动')
def _(r, k):
    scanned(r, CHOICE(1))
    at = box(r)['path']
    r.set(links=[('TIPC^PLC1^PLC1 Instance^PlcTask Outputs^MAIN.x', f'{at}^RxPDO^Controlword')])
    e = k.err('pdo_setup')
    return e['code'] == 'IN_USE' and len(e['links']) == 1


def project(r, k, *boxes, **kw):
    r.open(boxes=line(di(2), more=list(boxes)))
    Rig.n += 1
    with On(running=False):
        return k.raw('servo_project', name=f'Servo{Rig.n}', **kw)


@q('S01', '一句话做完：新工程、1 ms、扫描、补 PDO、程序、画面、编译、链接，只弹一次扫描确认')
def _(r, k):
    x = project(r, k, SHORT(3), CHOICE(4))
    if x.get('result') != 'DONE':
        return print(x)
    pp = find_plcproj(x['project'])
    rows = links.parse(mapping.current())
    at = lambda v: next((b if a.endswith('^GVL_Pdo.' + v) else a for a, b in rows for y in (a, b) if y.endswith('^GVL_Pdo.' + v)), None)
    task = k.call('plc_task_file', project=pp)['tasks'][0]
    r.x = x
    return [s['ok'] for s in x['steps']] == [True] * len(x['steps']) and len(k.t.POPUPS) == 1 and task['cycle_ms'] == 1 and [a['name'] for a in x['axes']] == ['Drive 3 (JOINT)', 'Drive 4 (JOINT)'] and \
        at('nTargetTorque2').endswith('Drive 4 (JOINT)^Rx all^Target torque') and at('nMode1').endswith('^RxPDO^Modes of operation') and at('bWcState2').endswith('WcState^WcState') and at('nPort1').endswith('AdsAddr^port') and \
        next(s for s in x['steps'] if s['step'].startswith('PDO 链接'))['detail']['linked'] == 2 * (10 + 4) and not [y for y in r.log() if y[0] in ('activate', 'login')]


@q('S02', '再调用一次：已经做好的沿用，不重新扫描、不重写程序')
def _(r, k):
    x = project(r, k, SHORT(3))
    k.t.POPUPS.clear()
    n = len(r.log())
    y = k.raw('servo_project', project=x['project'])
    s = {a['step']: a.get('detail') for a in y['steps']}
    return y['result'] == 'DONE' and s['写入 402 程序、SDO 和画面'].get('kept') and '扫描硬件 IO' not in s and s['离线仿真测试'].get('unchanged') and not k.t.POPUPS and not [z for z in r.log()[n:] if z[0] in ('scan', 'link')] or print(y)


@q('S03', '没有硬件：先出仿真工程；接上硬件后在同一个工程再调用一次，扫描并接上')
def _(r, k):
    r.open(boxes=line(more=[FULL(1), FULL(2)]))
    Rig.n += 1
    a = k.raw('servo_project', name=f'Servo{Rig.n}', simulate=2)
    if a.get('result') != 'DONE':
        return print(a)
    m = links.parse(mapping.current())
    with On(running=False):
        b = k.raw('servo_project', project=a['project'])
    return a['axes'][0]['drive'] == '仿真' and not k.t.POPUPS[:-1] and m == [] and b.get('result') == 'DONE' and b['axes'][1]['drive'].endswith('Drive 2 (JOINT)') or print(b)


@q('S04', '没有用 CONTROL 启动：在新建工程之前就停下，并给出先用仿真的办法')
def _(r, k):
    r.open(session=False)
    e = k.err('servo_project', name='ServoNo')
    return e['code'] == 'OFFLINE_MODE' and 'simulate' in e['hint'] and not (fs.AREAS['workspace'] / 'ServoNo').exists()


@q('S05', '驱动器已经接在 NC 轴上：不让 PLC 再直接写它')
def _(r, k):
    scanned(r, FULL(1))
    at = box(r)['path']
    r.set(links=[('TINC^NC-Task 1 SAF^Axes^Axis 1^Drive^Outputs^Out', f'{at}^RxPDO^Controlword')])
    e = k.err('servo_project', project=r.sln)
    return e['code'] == 'IN_USE' and 'NC' in e['error']


@q('S06', '有一个 PDO 变量没有接上：不报完成，说明是哪个')
def _(r, k):
    for fault, says in (('link_refuses', '类型不符'), ('link_ignores', '映射里没有出现')):
        scanned(r, FULL(1)).set(**{fault: 'nTargetVelo1'})
        e = k.err('servo_project', project=r.sln)
        if not (e['code'] == 'NOT_LINKED' and 'nTargetVelo1' in e['error'] and says in e['error'] and e['failed_step'].startswith('PDO 链接') and len(e['failed']) == 1 and e['linked'] == 13):
            return print(e)
    return True


@q('S07', '给了电机数据：每度脉冲数和最大速度由数据算出；没给的在待办里列出')
def _(r, k):
    m = {'counts_per_motor_rev': 131072, 'gear_ratio': 101, 'units_per_output_rev': 360, 'motor_max_rpm': 3000}
    g = servo.objects([{'name': 'A', 'motor': m}, {'name': 'B'}])['GVL_Drive'][2]
    v = float(re.search(r'stPar1 .*?fCountsPerUnit := ([\d.]+)', g)[1])
    return abs(v - 131072 * 101 / 360) < 1e-6 and 'fMaxVelo := 178.21' in g and re.search(r'stPar2\s+: ST_ServoPar;', g)


@q('S08', '驱动器没有 AdsAddr：其余照常接好，明确说 SDO 页不可用以及怎么打开')
def _(r, k):
    x = project(r, k, dict(FULL(3), no_ads=True))
    return x['result'] == 'DONE' and any('AdsAddr' in t for t in x['todo'])


@q('S09', '8 根轴：程序能编译，画面不超出屏幕、不重叠导航')
def _(r, k):
    axes = [{'name': f'J{i}'} for i in range(1, 9)]
    for name, els, _ in servo.page_specs(axes):
        if any(e['x'] + e['width'] > 1280 or e['y'] + e['height'] > 860 for e in els):
            return print(name, [e for e in els if e['x'] + e['width'] > 1280 or e['y'] + e['height'] > 860][:3])
        nav = [e for e in els if e['y'] == 52]
        if any(a['x'] + a['width'] > b['x'] for a, b in zip(nav, nav[1:])):
            return print(name, 'nav')
    k.fresh(4)
    x = k.raw('servo_project', name=f'Eight{Rig.n}', simulate=8, axes=[{'name': f'关节 {i}'} for i in range(1, 9)])
    return x.get('result') == 'DONE' or print(x)


@q('S10', '只要 CSP、过程数据里没有 0x6060：启动列表写模式 8，画面上 CSV/CST 不能选')
def _(r, k):
    scanned(r, drv(1, [CW, TP], [SW, POS, VEL], opt={'RxPDO': {'index': 0x1600, 'fixed': True}, 'TxPDO': {'index': 0x1A00, 'fixed': True}}))
    seen = []
    real, servo.drv._startup = servo.drv._startup, lambda d, i, v, dry: seen.append((i, v)) or {'ok': True}
    try:
        x = k.raw('servo_project', project=r.sln, modes=['CSP'])
    finally:
        servo.drv._startup = real
    t = r.text('GVL_Drive')
    return x.get('result') == 'DONE' and seen == [(0x6060, 8)] and 'bAllowCst := FALSE' in t or print(x)


@q('S11', '在用户自己的现有工程里直接做：不新建工程、不开新的 XAE，原来的程序还在，任务周期改动写进提示')
def _(r, k):
    d, = mine(r, k)
    before, n = sorted(p.name for p in fs.AREAS['workspace'].iterdir() if p.is_dir() and p.name[0] != '_'), k.n('launches')
    a = k.call('project_attach')
    old = next(d.rglob('MAIN.TcPOU')).read_text(encoding='utf-8-sig')
    r.sln = a['solution']
    r.set(field={'devices': [ENI], 'boxes': {'ENI-1': line(more=[SHORT(1), CHOICE(2)])}}, persist=True)
    k.t.POPUPS.clear()
    with On(running=False):
        x = k.raw('servo_project', project=a['solution'])
    if x.get('result') != 'DONE':
        return print(x)
    new = next(d.rglob('MAIN.TcPOU')).read_text(encoding='utf-8-sig')
    body = old.split('<ST><![CDATA[')[1].split(']]>')[0].rstrip()
    return body in new and 'PRG_Servo();' in new and list(d.rglob('Visu_ServoMain.TcVIS')) and len(k.t.POPUPS) == 1 and k.n('launches') == n and \
        sorted(p.name for p in fs.AREAS['workspace'].iterdir() if p.is_dir() and p.name[0] != '_') == before and any('周期' in t and '1 ms' in t for t in x['todo']) or print(x['todo'], new[-600:], k.t.POPUPS, k.n('launches'), n)


@q('S12', '链接合并成一次请求：有一条接不上时其余照接并说明是哪一条')
def _(r, k):
    seen, real = [], mapping.BRIDGE.call
    mapping.BRIDGE.call = lambda op, *a, **kw: seen.append(op) or real(op, *a, **kw)
    try:
        r.open()
        r.scan(); r.bind()
        seen.clear()
        from tools import ioscan
        rows = links.parse(mapping.current())
        a, b = next(q for q in rows if any('GVL_IoBind.' in y for y in q))
        plc, io = (a, b) if a.startswith('TIPC') else (b, a)
        k.call('xae_link', a=plc, b=io, unlink=True)
        seen.clear()
        var = plc.rsplit('^', 1)[-1]
        side = 'input' if ' Inputs^' in plc else 'output'
        good, bad = ioscan.link_all(None, [(var, side, io), (var + 'X', side, io), (next(p.rsplit('^', 1)[-1] for q in rows for p in q if p.startswith('TIPC') and p != plc and (' Inputs^' in p) == (side == 'input')), side, 'TIID^nothing^here')])
    finally:
        mapping.BRIDGE.call = real
    return [g['variable'] for g in good] == [var] and len(bad) == 2 and seen.count('link_many') <= 1 and seen.count('link') <= 1 or print(good, bad, seen)


@q('H01', 'XAE 一直不应答：xae_status 6 秒内返回，给出原因和上次的状态')
def _(r, k):
    r.open()
    k.call('xae_status')
    r.set(mute=60)
    t = time.time()
    x = k.call('xae_status')
    return time.time() - t < 7 and x['layers']['dte_answers'] == 'busy' and x['last_known']['solution_open'] and '不用反复' in x['next']


@q('H02', '工作进程也没有按时返回：照样 7 秒内返回，之后能恢复，不重开 XAE')
def _(r, k):
    r.open()
    n = k.n('launches')
    r.set(mute=8, mute_hard=True)
    t = time.time()
    x = k.call('xae_status')
    a = time.time() - t
    r2 = BRIDGE.call('ping', timeout=30)
    return a < 7.5 and x['not_answering'] and r2['pong'] and k.n('launches') == n


@q('H03', 'XAE 有对话框或窗口无响应：不去问它，马上返回')
def _(r, k):
    r.open()
    k.call('xae_status')
    k.desk.change(k.desk.rows()[0]['pid'], state='dialog')
    r_n = len(BRIDGE.call('fake_log')['log'])
    t = time.time()
    x = k.call('xae_status')
    k.desk.change(k.desk.rows()[0]['pid'], state='visible')
    return time.time() - t < 1 and '对话框' in x['not_answering'] and x['last_known']['plcs'] is not None


def run(t, s):
    k = Kit(t, s)
    t.section(f'v4.8 CiA402 一次做完、补 PDO、SDO、状态不再卡住：自出 {len(Q)} 题（模拟）')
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
        k.fresh(3)
