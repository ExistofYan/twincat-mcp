"""The process data of a CiA402 drive: does it carry what CSP, CSV and CST need, and if not, enable or extend a PDO.
The whole <ProcessData> of the slave is read, changed in place and sent back, as Beckhoff's Automation Interface asks for
(infosys: "Configuring PDO assignments"). Every change is read back; links that existed must still exist afterwards."""
import itertools
import re
import xml.etree.ElementTree as ET
import common as c
from lib import esi, links, offline, tcobj, tsx
from tools import automation, devices, drive as drv, engineering as eng, mapping, system
from tools.automation import BRIDGE
from tools.engineering import T_EDIT

MODES = ('CSP', 'CSV', 'CST')
# object: (name, type, direction, bits). Position, velocity and the state are needed in every mode: limits and monitoring in the PLC use them.
OBJ = {0x6040: ('Controlword', 'UINT', 'out', 16), 0x6041: ('Statusword', 'UINT', 'in', 16), 0x6060: ('Modes of operation', 'SINT', 'out', 8), 0x6061: ('Modes of operation display', 'SINT', 'in', 8),
       0x607A: ('Target position', 'DINT', 'out', 32), 0x60FF: ('Target velocity', 'DINT', 'out', 32), 0x6071: ('Target torque', 'INT', 'out', 16),
       0x6064: ('Position actual value', 'DINT', 'in', 32), 0x606C: ('Velocity actual value', 'DINT', 'in', 32), 0x6077: ('Torque actual value', 'INT', 'in', 16)}
ALWAYS = (0x6040, 0x6041, 0x6064, 0x606C)
NEED = {'CSP': (0x607A,), 'CSV': (0x60FF,), 'CST': (0x6071, 0x6077)}
SAFE = re.compile(r'(?i)FSoE|TwinSAFE|safety')
UNVERIFIED = '写法来自倍福资料，用模拟的 XAE 测试过，还没有在真实 XAE 和真实驱动器上验证'
MAIL = '；'.join(('在 XAE 选中驱动器 → Process Data 页，确认下方的 PDO Assignment 和 PDO Configuration 已勾选（灰色不可选时由设备描述决定）', '改动在从站重新经过 PreOP → SafeOP 后才生效'))


def normal(modes):
    """The PLC program starts in CSP and brakes in CSV before it leaves or enters another mode, so CST needs all three."""
    return MODES if 'CST' in modes else ('CSP', 'CSV') if 'CSV' in modes else ('CSP',)


def needed(modes, channel=0):
    """The objects for these modes. With one mode only, 0x6060/0x6061 may stay out: the start-up list sets the mode."""
    out = set(ALWAYS) | {i for m in modes for i in NEED[m]} | ({0x6060, 0x6061} if len(modes) > 1 else set())
    return {i + channel * drv.STEP for i in out}


def base(i):
    return i - (i - 0x6000) // drv.STEP * drv.STEP


def title(i):
    return f'0x{i:04X} {drv.esi.DRIVE.get(base(i), (OBJ[base(i)][0],))[0]}'


# ------------------------------------------------------------------ reading
def _read(path):
    return tcobj.tree(BRIDGE.call('xml', {'path': path, 'max': 3000000}, timeout=T_EDIT)['xml'])


def _data(root):
    return root.find('EtherCAT/Slave/ProcessData')


def _managers(pd):
    """{'out': element of the sync manager of the outputs, 'in': …}"""
    out = {}
    for e in pd:
        if re.fullmatch(r'Sm\d', e.tag):
            side = {'outputs': 'out', 'inputs': 'in'}.get(esi.txt(e, 'Type').lower())
            if side:
                out.setdefault(side, e)
    return out


def _pdos(pd):
    sm = {side: {esi.num(x.text) for x in esi.kids(e, 'Pdo')} for side, e in _managers(pd).items()}
    out = []
    for e in pd:
        if e.tag in ('RxPdo', 'TxPdo'):
            p, side = esi.pdo(e), 'out' if e.tag == 'RxPdo' else 'in'
            i = int(p['index'], 16)
            out.append({'index': i, 'dir': side, 'name': p['name'], 'fixed': p['fixed'], 'mandatory': p['mandatory'] or bool(SAFE.search(p['name'])), 'exclude': {int(x, 16) for x in p['exclude']},
                        'active': i in sm[side] if side in sm else p['sync_manager'] is not None, 'objects': [int(x['object'][:4], 16) for x in p['entries'] if x['object']], 'bits': p['bits'], 'element': e})
    return out


# ------------------------------------------------------------------ the decision
def _clash(a, b):
    return b['index'] in a['exclude'] or a['index'] in b['exclude']


def decide(pdos, need, extend=True):
    """{'enable', 'drop': [pdo], 'add': [(pdo, object)], 'missing': [object]} for one direction. Nothing that is mandatory is dropped; as little as possible changes."""
    on, off = [p for p in pdos if p['active']], [p for p in pdos if not p['active']]
    free = lambda p: extend and not p['fixed']
    lack = need - {i for p in on for i in p['objects']}
    if not lack:
        return {'enable': [], 'drop': [], 'add': [], 'missing': []}
    useful = [p for p in off if lack & set(p['objects']) or free(p)][:24]
    best = None
    for n in range(0, 4):
        for new in itertools.combinations(useful, n):
            if any(_clash(a, b) for a, b in itertools.combinations(new, 2)):
                continue
            has = {i for p in new for i in p['objects']}
            drop = [p for p in on if any(_clash(p, x) for x in new) or new and p['objects'] and set(p['objects']) <= has]
            if any(p['mandatory'] for p in drop):
                continue
            keep = [p for p in on if p not in drop] + list(new)
            every = [i for p in keep for i in p['objects']]
            rest = need - set(every)
            room = [p for p in keep if free(p)]
            lost = {i for p in drop for i in p['objects']} - set(every)
            twice = len(every) - len(set(every))
            cost = (0 if room else len(rest), twice, len(lost), len(rest), len(drop) + len(new), [p['index'] for p in new])
            if best is None or cost < best[0]:
                add = []
                for i in sorted(rest, key=lambda i: (-OBJ[base(i)][3], i)):               # wide objects first: they stay aligned
                    ch = (i - 0x6000) // drv.STEP
                    p = max(room, key=lambda p: (sum((o - 0x6000) // drv.STEP == ch and o >= 0x6000 for o in p['objects']), p['active'], -p['index']), default=None)
                    if p:
                        add.append((p, i))
                best = cost, {'enable': list(new), 'drop': drop, 'add': add, 'missing': [] if room else sorted(rest), 'lost': sorted(lost)}
    return best[1]


def _description(box, file):
    """(dictionary of the drive or None, may PDOs be extended or None when unknown, name of the file)"""
    try:
        if not file:
            hits = [d for d in system.io_catalog(box.get('type') or box['name'], limit=50)['devices'] if esi.num((d['product'] or '').lower()) == esi.num((box.get('product') or '').replace('16#', '0x'))]
            if not hits:
                return None, None, None
            file = hits[0]['file']
        devs = devices._esi(file)[1]
    except c.ToolError:
        return None, None, None
    pc = esi.num((box.get('product') or '').replace('16#', '0x'))
    hit = sorted((d for d in devs if d['product'] == pc), key=lambda d: d['revision'] or 0)
    rev = esi.num((box.get('revision') or '').replace('16#', '0x'))
    d = next((x for x in hit if x['revision'] == rev), hit[-1] if hit else None)
    if d is None:
        return None, None, file
    return {o['index']: o for o in esi.objects(d['element'])}, d['coe'].get('PdoConfig') if d['coe'] else None, file


def _wants(drives, only):
    rows = [b for b in drives if not only or only.lower() in b['path'].lower()]
    if only and not rows:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有这个驱动器：' + only, '现有：' + '、'.join(b['path'] for b in drives) if drives else '工程里没有 CiA402 驱动器，先 io_scan 或 io_add')
    return rows


def drives():
    """The CiA402 drives of the open project (as saved): [box with 'channels']"""
    out = []
    for b in tsx.boxes(tsx.Config(c.STATE['solution']), pdo='all')[1]:
        kind, n, _ = drv.identify(b)
        if kind == 'CiA402' and not b['disabled']:
            out.append(dict(b, channels=n))
    return out


def examine(box, modes, file=None):
    """What is there and what has to change for one drive. Nothing is written."""
    root = _read(box['path'])
    pd = _data(root)
    pdos = _pdos(pd) if pd is not None else []
    row = {'drive': box['path'], 'channels': box['channels']}
    if not pdos:
        return dict(row, ok=False, problem='XAE 没有给出这个驱动器的 PDO 列表：没有设备描述（ESI）。把厂家的 .xml 放进 TwinCAT 的 Config\\Io\\EtherCAT，重启 XAE 后重新扫描', plan=None), root
    have = {i for p in pdos if p['active'] for i in p['objects']}
    row['modes'] = {m if box['channels'] == 1 else f'通道{ch} {m}': '可以用' if not needed([m], ch) - have else '缺 ' + '、'.join(title(i) for i in sorted(needed([m], ch) - have)) for ch in range(box['channels']) for m in MODES}
    need = set().union(*(needed(modes, ch) for ch in range(box['channels'])))
    lack = need - have
    row['missing_before'] = [title(i) for i in sorted(lack)]
    if not lack:
        return dict(row, ok=True, plan=None), root
    side = lambda s, ext: decide([p for p in pdos if p['dir'] == s], {i for i in need if OBJ[base(i)][2] == s}, ext)
    plan = {s: side(s, True) for s in ('out', 'in')}
    if any(p['add'] for p in plan.values()):
        dic, ext, used = _description(box, file)
        row['esi'] = used
        no = [i for p in plan.values() for _, i in p['add'] if dic and i not in dic]
        if ext is False or no:
            plan = {s: side(s, False) for s in ('out', 'in')} if ext is False else plan
            if no and ext is not False:
                return dict(row, ok=False, plan=None, problem='驱动器的对象字典里没有 ' + '、'.join(title(i) for i in no) + '：这台驱动器不支持对应的模式', unsupported=[f'0x{i:04X}' for i in no]), root
        elif dic is None:
            row['note'] = '没有找到设备描述，不能确认驱动器允许映射新增的对象；驱动器不接受时会停在 PreOP 并报 0x001D～0x0025 一类的错误'
    miss = [i for p in plan.values() for i in p['missing']]
    if miss:
        return dict(row, ok=False, plan=None, problem='没有 PDO 含有 ' + '、'.join(title(i) for i in miss) + '，现有 PDO 的内容又是固定的（或设备描述不允许修改）', unsupported=[f'0x{i:04X}' for i in miss]), root
    lost = [i for p in plan.values() for i in p.get('lost', [])]
    tag = lambda p: f'0x{p["index"]:04X} {p["name"]}'
    row['changes'] = [f'启用 {tag(p)}' for s in plan.values() for p in s['enable']] + [f'停用 {tag(p)}（和新启用的互斥或重复）' for s in plan.values() for p in s['drop']] + [f'在 {tag(p)} 中增加 {title(i)}' for s in plan.values() for p, i in s['add']]
    if lost:
        row['lost'] = [f'0x{i:04X}' for i in lost]
    return dict(row, ok=True, plan=plan), root


# ------------------------------------------------------------------ writing
def _entry(i):
    name, typ, _, bits = OBJ[base(i)]
    ch = (i - 0x6000) // drv.STEP
    e = ET.Element('Entry')
    for k, v in (('Index', f'#x{i:04x}'), ('SubIndex', '0'), ('BitLen', str(bits)), ('Name', name + (f' {ch + 1}' if ch else '')), ('DataType', typ)):
        ET.SubElement(e, k).text = v
    return e


def apply(box, plan, root, before=None):
    """Write the plan and read it back. Existing links that would disappear end it before anything is saved."""
    path, pd = box['path'], _data(root)
    before = links.parse(mapping.current()) if before is None else before
    mine = [q for q in before if any(x.lower().startswith(path.lower() + '^') for x in q)]
    gone = [q for q in mine for p in (*plan['out']['drop'], *plan['in']['drop']) if any(x.lower().startswith(f'{path}^{p["name"]}^'.lower()) for x in q)]
    if gone:
        raise c.ToolError('IN_USE', '要停用的 PDO 已经有链接，没有改动', '先用 xae_link(unlink=true) 取消这些链接', links=[{'a': a, 'b': b} for a, b in gone[:20]])
    sm = _managers(pd)
    if any(plan[s]['enable'] and s not in sm for s in plan):
        raise c.ToolError('PDO_MISSING', '这个驱动器没有对应方向的同步管理器，没有改动', '在 XAE 的 Process Data 页检查')
    for s, p in plan.items():
        for x in p['drop']:
            for k in [k for k in esi.kids(sm[s], 'Pdo') if esi.num(k.text) == x['index']]:
                sm[s].remove(k)
            x['element'].attrib.pop('Sm', None)
        for x in p['enable']:
            ET.SubElement(sm[s], 'Pdo').text = str(x['index'])
            x['element'].set('Sm', sm[s].tag[2:])
            on = esi.kid(sm[s], 'Enable')
            if on is not None and (on.text or '').strip() in ('0', 'false'):
                on.text = '1'
        for x, i in p['add']:
            x['element'].append(_entry(i))
    BRIDGE.call('consume', {'path': path, 'xml': '<TreeItem><EtherCAT><Slave>' + ET.tostring(pd, encoding='unicode') + '</Slave></EtherCAT></TreeItem>'}, timeout=T_EDIT)
    now = _read(path)
    have = {i for p in _pdos(_data(now)) if p['active'] for i in p['objects']} if _data(now) is not None else set()
    want = {i for p in plan.values() for x in p['enable'] for i in x['objects']} | {i for p in plan.values() for _, i in p['add']}
    after = links.parse(mapping.current())
    kept = {links.key(q) for q in after}
    lost = [q for q in before if links.key(q) not in kept]
    if want - have or lost:
        mapping._discard('XAE 没有接受 PDO 改动' if want - have else f'改 PDO 后有 {len(lost)} 个原有链接消失，已放弃', not_applied=[f'0x{i:04X}' for i in sorted(want - have)], lost_links=[{'a': a, 'b': b} for a, b in lost[:20]])
    down = {esi.num(esi.txt(x, 'Index')) for x in drv._commands(now)}
    return {'downloads_at_startup': bool(down & {0x1C12, 0x1C13})}, after


def ensure(modes=MODES, only=None, file=None, dry=False):
    """Every drive (or those whose path holds this text, or a set of paths) gets what the modes need. All are examined before the first is changed."""
    boxes = [b for b in drives() if b['path'] in only] if isinstance(only, (set, dict)) else _wants(drives(), only)
    looked = [(b, *examine(b, modes, file)) for b in boxes]
    bad = [r for _, r, _ in looked if not r['ok']]
    rows = [{k: v for k, v in r.items() if k != 'plan'} for _, r, _ in looked]
    if dry or bad or not looked:
        return rows, bad, []
    changed, have = [], None
    for (b, r, root), row in zip(looked, rows):
        if r['plan']:
            more, have = apply(b, r['plan'], root, have)          # what the project holds after one drive is what it holds before the next
            row.update(more, changed=True)
            changed.append(b['path'])
    return rows, [], changed


@c.tool('pdo_setup', '检查工程里 CiA402 驱动器的 PDO 是否够 CSP、CSV、CST 用（控制字、状态字、模式和模式显示、目标位置/速度/转矩、实际位置/速度/转矩），不够就补：优先启用驱动器已有的 PDO，'
        '没有合适的再往内容可改的 PDO 里增加对象；互斥的 PDO 自动换掉。写完读回核对，原有链接少一条就放弃。先用 dry_run=true 看要改什么。只改工程，不激活、不接触设备。',
        params={'drive': c.S('只处理路径含此文字的驱动器；默认全部', 400), 'modes': c.A(c.S('模式', enum=MODES), '需要的模式，默认三种都要。程序从 CSP 起步、用 CSV 减速，所以要 CST 时三种都会检查', 3), 'esi': c.S('驱动器的 ESI 文件；不给就在本机 TwinCAT 的设备描述里找'), 'dry_run': c.B('只检查，不写，默认 false')}, group='automation', readonly=False)
def pdo_setup(drive=None, modes=None, esi=None, dry_run=False):
    eng._need_open()
    if drive:
        offline.check_safety('consume', {'path': drive})
    rows, bad, changed = ensure(normal(modes or MODES), drive, esi, dry_run)
    if not rows:
        raise c.ToolError('NO_DRIVES', '工程里没有 CiA402（CoE）驱动器', '先 io_scan(target="all") 或 io_add；倍福 AX5000（SoE）和伺服端子不用这套 PDO，走 NC 轴（io_bind）')
    out = {'drives': rows, 'changed': changed, 'evidence': 'NATIVE_XAE' if automation.BRIDGE_IS_REAL() else 'MOCK', 'unverified': UNVERIFIED}
    if bad:
        if not dry_run:
            raise c.ToolError('PDO_MISSING', '；'.join(f'{r["drive"].split("^")[-1]}：{r["problem"]}' for r in bad[:5]) + '。没有改动任何驱动器', '驱动器支持几种模式就用几种：例如 modes=["CSP","CSV"]；或向厂家要支持该模式的固件和 ESI', drives=rows)
        return dict(out, dry_run=True, next='有驱动器做不到：看 problem')
    if dry_run:
        return dict(out, dry_run=True, next='确认后去掉 dry_run')
    if changed:
        out['on_site'] = MAIL
        return eng._modified(dict(out, next='servo_project 生成 402 程序并把 PDO 链接到 PLC 变量'))
    return dict(out, next='PDO 已经够用，没有改动')
