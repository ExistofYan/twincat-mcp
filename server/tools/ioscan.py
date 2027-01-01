"""Scan the I/O of this PC and bind what is in the project to NC axes and PLC variables.

Scanning reaches the field bus: TwinCAT has to be in Config, and a person at this PC opens it (start.bat, then a Yes for each scan).
Binding only changes the working copy and works for boxes added by hand as well."""
import difflib, re, time
import xml.etree.ElementTree as ET
import common as c
from lib import ads, esi, fs, links, offline, st, tcobj, tsx
from tools import analysis, automation, control, drive, engineering as eng, fast, mapping, monitor, motion, workspace
from tools.automation import BRIDGE
from tools.engineering import NAME, PATH, T_EDIT
from tools.projects import find_plcproj

L = tcobj.local
MASTER, T_SCAN = 111, 300
BOX = (5, 6)                                 # ItemType of a box or terminal in the tree
MARK = '// io_bind：由 I/O 配置生成。可以改名和注释；AT 声明留在这里'
TWINSAFE = re.compile(r'(?i)\bE[LPKJ]M?-?(19|29|69)\d\d\b|TwinSAFE|FSoE')
BASE = {'BOOL', 'BYTE', 'WORD', 'DWORD', 'LWORD', 'SINT', 'USINT', 'INT', 'UINT', 'DINT', 'UDINT', 'LINT', 'ULINT', 'REAL', 'LREAL'}
SAME = {'BIT': 'BOOL', 'BITARR8': 'BYTE', 'BITARR16': 'WORD', 'BITARR32': 'DWORD'}
PREFIX = {'BOOL': 'b', 'REAL': 'f', 'LREAL': 'f'}
STATUS = re.compile(r'(?i)^(status|control|wcstate|inputtoggle|txpdo |infodata|sync error|reserved)')
CHECK = ['从站上电，网线插在主站网口，第一个从站是 IN 口', 'TwinCAT 在 Config 模式，且没有别的 TwinCAT 或软件占用这块网卡', '网卡装了 TwinCAT 实时以太网驱动（XAE：TwinCAT > Show Realtime Ethernet Compatible Devices）']


# ------------------------------------------------------------------ scanning
def _allow(to_config, text):
    """Local target, Config mode, and a Yes at this PC. Returns whether TwinCAT was switched to Config for it."""
    if offline.enabled() and not offline.run_session():
        offline.refuse('扫描现场设备', offline.HOW)
    target, local = BRIDGE.call('target_get', timeout=T_EDIT).get('target') or '', automation._local_netid()
    offline.only_local(target, local)
    try:
        state = monitor.client().state(ads.PORT_SYSTEM)['state']
    except c.ToolError as e:
        raise c.ToolError(e.code, '读不到 TwinCAT 的系统状态，没有扫描：' + e.error, '确认本机 TwinCAT 服务在运行（twincat_environment）', **e.extra)
    changed = False
    if state != 'CONFIG':
        if not to_config:
            raise c.ToolError('NOT_CONFIG', f'TwinCAT 现在是 {state}，只有 Config 模式才能扫描，没有改动', '切换到 Config 会停止所有 PLC、NC 轴和 IO。设备确实可以停时，用 to_config=true，或先 ads_system_mode(mode="config")', state=state)
        r = control.system_mode('config')
        if r['state'] != 'CONFIG':
            raise c.ToolError('NOT_CONFIG', '没有切换到 Config，没有扫描', r.get('hint', ''), state=r['state'])
        changed = True
    c.confirm('扫描 IO 设备', text + '\n扫描期间从站会被切换状态，输出不工作。扫描不使能电机，不激活配置。')
    return changed


def _adapter(root):
    """What tells two network cards apart in an AddressInfo: the device name, else the description."""
    for e in root.iter():
        if L(e.tag) == 'AddressInfo':
            d = {L(x.tag): (x.text or '').strip() for x in e.iter() if not len(x)}
            return d.get('DeviceName') or d.get('DeviceDesc') or ('（其他地址）' if any(v for k, v in d.items() if k not in ('NoAddress', 'DeviceData')) else '')
    return ''


# ------------------------------------------------------------------ the network card of a master
def _cards():
    return BRIDGE.call('adapters', timeout=T_EDIT)['adapters']


def _shown(x):
    """A card as it is reported: enough to choose it, without its whole hardware address."""
    return {'description': x['description'], 'connection': x['connection'], 'guid': x['guid'], 'mac_end': x['mac'][-8:], 'connected': x['connected'], 'twincat_driver': 'twincat' in (x['description'] + ' ' + x.get('service', '')).lower()}


def choose_adapter(text):
    want, rows = text.strip().lower().strip('{}'), _cards()
    hit = [x for x in rows if want in (x['guid'].lower().strip('{}'), x['description'].lower(), x['connection'].lower())] or [x for x in rows if want in (x['description'] + ' ' + x['connection']).lower()]
    if len(hit) != 1:
        raise c.ToolError('AMBIGUOUS' if hit else 'OBJECT_NOT_FOUND', f'有 {len(hit)} 块网卡符合“{text}”' if hit else '本机没有这块网卡：' + text, '写完整的说明、连接名或 GUID', candidates=[_shown(x) for x in hit or rows])
    return hit[0]


def bind_adapter(path, card):
    """Writes the address of the card into the project, in the form XAE itself uses, and reads it back."""
    from xml.sax.saxutils import escape
    name = '\\DEVICE\\' + card['guid'].upper()
    desc = f'{card["connection"]} ({card["description"]})' if card['connection'] else card['description']
    xml = (f'<TreeItem><DeviceDef><AddressInfo><Pnp><DeviceDesc>{escape(desc)}</DeviceDesc><DeviceName>{escape(name)}</DeviceName><DeviceData>{re.sub("[^0-9a-f]", "", card["mac"].lower())}</DeviceData></Pnp></AddressInfo></DeviceDef></TreeItem>')
    BRIDGE.call('consume', {'path': path, 'xml': xml}, timeout=T_EDIT)
    now = _adapter(tcobj.tree(BRIDGE.call('xml', {'path': path, 'max': 3000000}, timeout=T_EDIT)['xml']))
    if now.lower() != name.lower():
        raise c.ToolError('NOT_APPLIED', 'XAE 没有接受这块网卡，读回的是：' + (now or '空'), '在 XAE 的主站 Adapter 页点 Search 选择网卡')
    return dict(_shown(card), path=path, **({} if 'twincat' in (card['description'] + card.get('service', '')).lower() else {
        'warning': '这块网卡没有看到 TwinCAT 实时驱动：请用户在 XAE 菜单 TwinCAT → Show Realtime Ethernet Compatible Devices 里安装，否则激活后连不上'}))


def masters():
    """[(path, disabled, adapter)] of the EtherCAT masters in the open project."""
    rows = []
    for k in eng._children('TIID') or []:
        p = k.get('path') or 'TIID^' + k['name']
        if k.get('subtype') not in (None, MASTER):
            continue
        x = tcobj.tree(BRIDGE.call('xml', {'path': p, 'max': 3000000}, timeout=T_EDIT)['xml'])
        sub = next((e.text for e in x if L(e.tag) == 'ItemSubType'), None)
        if k.get('subtype') is None and (sub or '').strip() != str(MASTER):
            continue
        off = str(k.get('disabled') or '0') not in ('0', 'False') or any(L(e.tag) == 'Disabled' and (e.text or '').strip().lower() in ('true', '1', '2') for e in x)
        rows.append((p, bool(off), _adapter(x)))
    return rows


def before_activation(local):
    """A master without a card ends every activation with "Failed to connect to network adapter!". Said before, not after. Returns warnings."""
    try:
        rows = [r for r in masters() if not r[1]]
    except c.ToolError as e:
        if e.code in ('XAE_DIED', 'XAE_BUSY', 'TIMEOUT'):
            raise
        return []
    none = [p for p, _, a in rows if not a]
    if none:
        raise c.ToolError('NO_ADAPTER', 'EtherCAT 主站没有绑定网卡，没有激活：' + '、'.join(none), '接着硬件：io_adapter(action="set", path=…, adapter=…)；没有接硬件：xae_set_disabled(paths=[…]) 先停用这个主站', masters=none)
    if not rows or not local:
        return []
    try:
        have = {('\\device\\' + x['guid']).lower() for x in _cards()}
    except c.ToolError:
        return []
    return [f'主站 {p} 绑定的网卡不在这台电脑上，激活后会连不上' for p, _, a in rows if a.lower().startswith('\\device\\{') and a.lower() not in have]


@c.tool('io_adapter', 'EtherCAT 主站用哪块网卡：list 列出本机网卡和每个主站现在绑定的网卡；set 把主站绑定到一块网卡，写进工程并读回。只读 Windows 的网卡清单，不在网络上发送任何东西；不安装驱动，不激活。',
        params={'action': c.S('默认 list', enum=('list', 'set')), 'path': c.S('set：主站的树路径，只有一个主站时可省略', 240), 'adapter': c.S('set：网卡的说明、连接名或 GUID', 200)}, group='automation', readonly=False)
def io_adapter(action='list', path=None, adapter=None):
    if action == 'set' and not adapter:
        raise c.ToolError('INVALID_ARGS', 'set 需要 adapter', '先 io_adapter 列出网卡', candidates=[_shown(x) for x in _cards()])
    if action == 'list' and not c.STATE.get('solution'):
        return {'adapters': [_shown(x) for x in _cards()], 'masters': [], 'note': '没有打开方案'}
    eng._need_open()
    cards = _cards()
    rows = masters()
    if action == 'list':
        name = {('\\device\\' + x['guid']).lower(): x['description'] for x in cards}
        return {'adapters': [_shown(x) for x in cards], 'masters': [{'path': p, 'disabled': off, 'adapter': name.get(a.lower(), a) or None, 'on_this_pc': a.lower() in name if a else None} for p, off, a in rows]}
    if not path:
        if len(rows) != 1:
            raise c.ToolError('AMBIGUOUS' if rows else 'OBJECT_NOT_FOUND', f'工程里有 {len(rows)} 个 EtherCAT 主站', '用 path 指定' if rows else 'io_add(kind="ethercat_master", …)', candidates=[p for p, _, _ in rows])
        path = rows[0][0]
    card = choose_adapter(adapter)
    eng._keep()
    return eng._modified({'bound': bind_adapter(path, card)})


def _devices():
    root = tcobj.tree(BRIDGE.call('xml', {'path': 'TIID', 'max': 3000000}, timeout=T_SCAN)['xml'])
    found = [d for d in root.iter() if L(d.tag) == 'Device' and any(L(p.tag) == 'AddressInfo' for p in d)]
    c.STATE['found_devices'] = [ET.tostring(d, encoding='unicode') for d in found]
    rows = []
    for i, d in enumerate(found):
        row = {'index': i, **{L(ch.tag): ch.text.strip()[:120] for ch in d if not len(ch) and ch.text and ch.text.strip()}}
        row['adapter'] = _adapter(d)[:120]
        row['ethercat'] = row.get('ItemSubType') == str(MASTER)
        rows.append(row)
    return rows


def _add(index, name):
    found = c.STATE.get('found_devices') or []
    if index >= len(found):
        raise c.ToolError('OBJECT_NOT_FOUND', '没有这个序号', '先 io_scan(target="devices")')
    d = tcobj.tree(found[index])
    sub = next((int(e.text) for t in ('ItemSubType', 'ItemType', 'DevType', 'Type') for e in d if L(e.tag) == t and (e.text or '').strip().isdigit()), None)
    addr = next((ch for ch in d if L(ch.tag) == 'AddressInfo'), None)
    if sub is None or addr is None:
        raise c.ToolError('PARSE_ERROR', '扫描结果中缺少设备类型或地址信息', '用 xae_add_item 手动添加')
    r = eng._create({'parent': 'TIID', 'name': name, 'subtype': sub, 'info': ''})
    r['path'] = r.get('path') or 'TIID^' + name
    BRIDGE.call('consume', {'path': r['path'], 'xml': '<TreeItem><DeviceDef>' + ET.tostring(addr, encoding='unicode') + '</DeviceDef></TreeItem>'}, timeout=T_EDIT)
    return r


def _scan_boxes(device):
    BRIDGE.call('consume', {'path': device, 'xml': '<TreeItem><DeviceDef><ScanBoxes>1</ScanBoxes></DeviceDef></TreeItem>'}, timeout=T_SCAN)
    return _boxes(device)


def _boxes(device):
    """Every box below a device, in the order of the tree: [{path, name, vendor, product, revision, type}]"""
    out = []

    def walk(node):
        for k in node.get('children') or []:
            if k.get('type') in BOX:
                root = tcobj.tree(BRIDGE.call('xml', {'path': k['path'], 'max': 3000000}, timeout=T_EDIT)['xml'])
                info = root.find('EtherCAT/Slave/Info')
                n = lambda t: esi.num(esi.txt(info, t)) if info is not None else None
                out.append({'path': k['path'], 'name': k['name'], 'vendor': n('VendorId'), 'product': n('ProductCode'), 'revision': n('RevisionNo'), 'type': esi.txt(info, 'ProductRevision') if info is not None else ''})
                walk(k)
    walk(BRIDGE.call('tree', {'path': device, 'depth': 12, 'max': 5000}, timeout=T_SCAN))
    return out


def _masters():
    """Devices that are in the project already: [(path, adapter, number of boxes)]"""
    out = []
    for k in eng._children('TIID') or []:
        p = k.get('path') or 'TIID^' + k['name']
        root = tcobj.tree(BRIDGE.call('xml', {'path': p, 'max': 3000000}, timeout=T_EDIT)['xml'])
        out.append((p, _adapter(root), len(_boxes(p))))
    return out


def _free(name):
    have = {k['name'].lower() for k in eng._children('TIID') or []}
    return next(n for n in (name, *(f'{name} {i}' for i in range(2, 99))) if n.lower() not in have)


def _choose(rows, index):
    if index is not None:
        if index >= len(rows):
            raise c.ToolError('OBJECT_NOT_FOUND', f'只扫描到 {len(rows)} 个设备，没有序号 {index}', found=rows)
        return rows[index]
    ec = [r for r in rows if r['ethercat']]
    if not ec:
        raise c.ToolError('NO_DEVICES', '没有扫描到 EtherCAT 主站网口' + ('' if rows else '，也没有其他 IO 设备') + '，工程没有改动', '；'.join(CHECK), found=rows)
    if len(ec) > 1:
        raise c.ToolError('AMBIGUOUS', f'扫描到 {len(ec)} 个 EtherCAT 网口，没有替你选', '用 index 指定接着设备的那一个', found=ec)
    return ec[0]


def _diff(want, have):
    """Project against field, by vendor and product in the order of the bus."""
    key = lambda b: (b['vendor'], b['product'])
    brief = lambda b: {'name': b['name'], 'type': b['type'], 'product': None if b['product'] is None else f'16#{b["product"]:08X}'}
    out = {'missing_in_field': [], 'only_in_field': [], 'revision_differs': [], 'same': 0}
    for op, a, b, x, y in difflib.SequenceMatcher(None, [key(i) for i in want], [key(i) for i in have], autojunk=False).get_opcodes():
        if op == 'equal':
            for p, q in zip(want[a:b], have[x:y]):
                if p['revision'] == q['revision']:
                    out['same'] += 1
                else:
                    out['revision_differs'].append(dict(brief(p), project=p['revision'], field=q['revision']))
        else:
            out['missing_in_field'] += [brief(i) for i in want[a:b]]
            out['only_in_field'] += [dict(brief(i), after=have[x - 1]['name'] if x else None) for i in have[x:y]]
    out['matches'] = not out['missing_in_field'] and not out['only_in_field']
    return out


@c.tool('io_scan', '扫描本机连接的 IO 设备（EtherCAT 主站、耦合器、端子、驱动器）。target="all" 一次做完：找网口 → 加入工程 → 扫描全部从站 → 列出驱动器和 IO 端子，之后用 io_bind 绑定；devices 只找网口；boxes 只扫某个主站下的从站；compare 扫描实物并和工程里的配置比较，不改工程。'
        '需要 TwinCAT 在 Config 模式；默认方式下不可用，要用 start.bat 启动，每次扫描在本机弹窗确认。不激活、不使能。',
        ('target',), params={'target': c.S('all、devices、boxes 或 compare', enum=('all', 'devices', 'boxes', 'compare')), 'device': PATH, 'name': c.S('all：新主站的名称，默认 EtherCAT Master', 80, pattern=r'[^\^<>]+'),
                             'index': c.I('all、compare：有几个 EtherCAT 网口时选第几个（devices 返回的 index）', 0, 100), 'to_config': c.B('不在 Config 时切换到 Config（会停止 PLC、NC 和 IO，另外弹窗确认），默认 false')},
        group='automation', readonly=False)
def io_scan(target, device=None, name=None, index=None, to_config=False):
    if target == 'boxes' and not device:
        raise c.ToolError('INVALID_ARGS', 'boxes 扫描需要 device（如 TIID^Device 1 (EtherCAT)）')
    eng._need_open()
    offline.check_safety('consume', {'path': device or ''})
    switched = _allow(to_config, {'devices': '将查找本机的 IO 网口。', 'boxes': f'将扫描 {device} 下的全部从站，并加入工程。', 'all': '将查找本机的 IO 网口，扫描全部从站，并加入当前打开的工程。', 'compare': '将扫描全部从站，和工程比较；工程不改动。'}[target])
    more = {'switched_to_config': True, 'note': 'TwinCAT 停在 Config 模式：PLC 和 NC 没有运行'} if switched else {}
    with offline.scanning():
        return _scan(target, device, name, index, more)


def _scan(target, device, name, index, more):
    if target == 'boxes':
        had = {b['path'] for b in _boxes(device)}
        got = _scan_boxes(device)
        return eng._modified({'device': device, 'boxes': got, 'new': [b['name'] for b in got if b['path'] not in had], **({} if got else {'problem': '没有扫描到从站', 'check': CHECK}), **more})
    rows = _devices()
    if target == 'devices':
        return dict({'found': rows, 'next': 'io_add_found(index, name) 把其中一个加入工程，或 io_scan(target="all", index=…) 一次做完' if rows else '没有找到：' + '；'.join(CHECK)}, **more)
    pick = _choose(rows, index)
    have = _masters()
    same = next((m for m in have if pick['adapter'] and m[1] == pick['adapter']), None)
    if target == 'compare':
        base = same or next((m for m in have if m[2]), None)
        if not base:
            raise c.ToolError('OBJECT_NOT_FOUND', '工程里还没有带从站的主站，没有可比较的', '用 io_scan(target="all") 加入工程')
        want = _boxes(base[0])
        trial = _add(pick['index'], _free('Scan Compare'))['path']
        try:
            got = _scan_boxes(trial)
        finally:
            BRIDGE.call('delete', {'path': trial}, timeout=T_EDIT)            # never saved
        d = _diff(want, got)
        return dict({'project_device': base[0], 'project_boxes': len(want), 'field_boxes': len(got), **d, 'project_changed': False,
                     'next': '一致：可以激活' if d['matches'] and not d['revision_differs'] else '先确认接线和供电；实物是对的就按清单用 xae_batch 增减从站，不要直接激活'}, **more)
    full = same if same and same[2] else next((m for m in have if m[2] and not m[1]), None)
    if full:
        raise c.ToolError('OBJECT_EXISTS', f'工程里已经有 {full[0]}（{full[2]} 个从站），没有再加一份', '先用 io_scan(target="compare") 看实物和工程差在哪里；确实要重来，先删除旧的主站', device=full[0], boxes=full[2])
    made = None
    if same:
        path = same[0]
    else:
        made = path = _add(pick['index'], _free(name or 'EtherCAT Master'))['path']
    try:
        got = _scan_boxes(path)
    except c.ToolError as e:
        if made and e.code not in ('XAE_DIED', 'CANCELLED') and not e.extra.get('outcome_unknown'):
            BRIDGE.call('delete', {'path': made}, timeout=T_EDIT)
            e.extra['removed_again'] = made
        raise
    if not got:
        if made:
            BRIDGE.call('delete', {'path': made}, timeout=T_EDIT)
        raise c.ToolError('NO_BOXES', f'网口 {pick["adapter"] or pick["index"]} 上没有扫描到从站，工程没有改动', '；'.join(CHECK), found=rows)
    out = eng._modified({'device': path, 'adapter': pick['adapter'], 'box_count': len(got), 'boxes': [{k: b[k] for k in ('name', 'path', 'type')} for b in got]})
    unknown = [b['name'] for b in got if b['product'] is None or not b['type']]
    if unknown:
        out['no_description'] = unknown
        out['problem'] = '这些从站没有设备描述（ESI）：把厂家的 .xml 放进 TwinCAT 的 Config\\Io\\EtherCAT 文件夹，重启 XAE 后重新扫描'
    plan = _plan(_solution_boxes(), [], None)
    out.update(drives=[{'drive': d['drive'], 'kind': d['kind'], 'channels': d['channels']} for d in plan['drives']], io_channels=len(plan['points']), skipped=plan['skipped'],
               evidence='NATIVE_XAE' if automation.BRIDGE_IS_REAL() else 'MOCK', next='io_bind(dry_run=true) 看绑定方案，确认后去掉 dry_run', **more)
    return out


@c.tool('io_add_found', '把 io_scan(target="devices") 找到的第 index 个设备加入工程。', ('index', 'name'),
        params={'index': c.I('io_scan 返回的序号', 0, 100), 'name': NAME}, group='automation', readonly=False)
def io_add_found(index, name):
    eng._need_open()
    r = _add(index, name)
    r['next'] = f'io_scan(target="boxes", device="{r["path"]}") 扫描端子'
    return eng._modified(r)


# ------------------------------------------------------------------ what can be bound
def _solution_boxes():
    return tsx.boxes(tsx.Config(c.STATE['solution']), pdo='all')[1]


def _word(s):
    return ''.join(w[:1].upper() + w[1:] for w in re.findall(r'[A-Za-z0-9]+', s))


def _names(box, pdo, entry, typ, used):
    """A readable identifier that is new. Names without Latin letters fall back to numbers."""
    b = _word(re.sub(r'\(.*?\)', ' ', box)) or _word(box) or 'Box'
    e = _word(entry.split('__')[-1])
    n = PREFIX.get(typ, 'n') + '_'.join(x for x in (b, _word(pdo), e) if x)
    n = n[:55].rstrip('_')
    k, i = n, 2
    while k.lower() in used:
        k, i = f'{n}_{i}', i + 1
    used.add(k.lower())
    return k


def _plan(boxes, rows, only, include='values', used=()):
    """Drives and I/O channels that nothing is linked to yet. TwinSAFE is left out; so is what has no simple PLC type."""
    taken = {x.lower() for q in rows for x in q}
    is_taken = lambda p: any(t == p or t.startswith(p + '^') or p.startswith(t + '^') for t in taken if t.startswith('tiid^'))
    used, out = set(used), {'drives': [], 'points': [], 'skipped': []}
    for b in boxes:
        if only and only.lower() not in b['path'].lower():
            continue
        if TWINSAFE.search(f'{b.get("type") or ""} {b["name"]}'):
            out['skipped'].append({'box': b['path'], 'reason': 'TwinSAFE：由安全工程师处理'})
            continue
        if b['disabled']:
            out['skipped'].append({'box': b['path'], 'reason': '已禁用'})
            continue
        kind, n, _ = drive.identify(b)
        if kind:
            axes = sorted({m[1] for q in rows if any(x.lower().startswith(b['path'].lower() + '^') for x in q) for x in q for m in [re.match(r'(?i)(TINC\^[^^]+\^Axes\^[^^]+)\^', x)] if m})
            out['drives'].append({'drive': b['path'], 'name': b['name'], 'kind': kind, 'channels': n, 'axes': axes})
            continue
        for p in b.get('pdos') or []:
            for e in p['entries']:
                if not include == 'all' and (STATUS.match(e['name']) or STATUS.match(p['name']) and p['name'].lower() != 'status'):
                    continue
                path = f'{b["path"]}^{p["name"]}^{e["name"].replace("__", "^")}'
                if TWINSAFE.search(p['name']) or is_taken(path.lower()):
                    continue
                t = (e['type'] or '').upper().strip()
                a = re.fullmatch(r'ARRAY\s*\[\s*0\s*\.\.\s*(\d+)\s*\]\s*OF\s*(\w+)', t)
                typ = f'ARRAY [0..{a[1]}] OF {a[2]}' if a and a[2] in BASE else SAME.get(t, t if t in BASE else None)
                if not typ:
                    out['skipped'].append({'box': path, 'reason': f'类型 {e["type"] or "未知"} 没有对应的 PLC 基本类型，手动声明后用 xae_link'})
                    continue
                out['points'].append({'io': path, 'direction': p['direction'], 'type': typ, 'name': _names(b['name'], p['name'], e['name'], typ, used), 'comment': f'{b["name"]} / {p["name"]} / {e["name"].replace("__", ".")}'})
    return out


# ------------------------------------------------------------------ the variables on the PLC side
def _gvl(pp, name):
    """(file, declaration) of a GVL, or (None, None)."""
    for rel, o in analysis._objects(pp)[2]:
        if o['name'].lower() == name.lower():
            if o['tag'] != 'GVL':
                raise c.ToolError('OBJECT_EXISTS', f'{name} 已经是别的对象（{o["tag"]}）', '用 gvl 换一个名字')
            return rel, o.get('declaration') or ''
    return None, None


def _mine(pp, name, mark=MARK):
    """True when the GVL does not exist yet or was made here."""
    try:
        rel, text = _gvl(pp, name)
    except c.ToolError:
        return False
    return not rel or mark in text


def _foreign(name):
    raise c.ToolError('OBJECT_EXISTS', f'{name} 是手工写的，没有改动', '用 gvl 换一个名字，例如 GVL_IoBind；已有的变量用 points 指定')


def declare(pp, name, items, mark=MARK):
    """Add variables to the GVL that this service owns; earlier lines stay as they are. items: {name, direction in|out|None, type, comment}. Returns what is new."""
    rel, text = _gvl(pp, name)
    if rel and mark not in text:
        _foreign(name)
    have = {v['name'].lower() for v in st.vars_of(text or '', 5000)}
    new = [i for i in items if i['name'].lower() not in have]
    if not new:
        return []
    at = {'input': ' AT %I*', 'output': ' AT %Q*', None: ''}
    lines = ''.join(f'    {i["name"]}{at[i["direction"]]} : {i["type"]};  // {re.sub(r"[\r\n]+", " ", i.get("comment") or "")}\n' for i in new)
    if rel:
        k = text.upper().rindex('END_VAR')
        workspace.update_code(rel, declaration=text[:k].rstrip() + '\n' + lines + text[k:])
    else:
        workspace.write_object(pp, 'GVL', name, declaration=f"{{attribute 'qualified_only'}}\n{mark}\nVAR_GLOBAL\n{lines}END_VAR\n")
    return [i['name'] for i in new]


def compile_plc(pp):
    """New variables only appear in the process image after a build."""
    automation.ensure_open(c.STATE['solution'])
    b = automation.do_build(max_items=50)
    if not b['success']:
        raise c.ToolError('BUILD_FAILED', f'加入变量后编译没有通过（{b["verdict"]}），没有链接', '按 items 改正后再调用；新加的变量可以用 workspace_undo 撤销', items=(b.get('items') or [])[:30], static_hints=fast.static_hints(pp, b.get('items') or []))


def link_all(plc, pairs):
    """[(plc variable, direction, other end)] → (bound, failed). Read back from the mapping; an accepted link that is not there counts as failed."""
    p = eng._plc_project(plc)
    todo, bad = [], []
    rows = links.parse(mapping.current())
    sides = {'input': 'Inputs', 'output': 'Outputs'}
    paths = motion._find_vars(p, [(var, sides[d]) for var, d, _ in pairs])
    for var, direction, far in pairs:
        side = sides[direction]
        path = paths[var, side]
        if not path:
            bad.append({'variable': var, 'io': far, 'problem': f'PLC 过程映像的 {side} 里没有这个变量：声明要带 AT %{"I" if side == "Inputs" else "Q"}*，方向要一致'})
            continue
        other = [q for q in rows if any(x.lower() == path.lower() for x in q) and not any(x.lower() == far.lower() for x in q)]
        if other:
            bad.append({'variable': var, 'io': far, 'problem': '变量已经链接到 ' + next(x for x in other[0] if x.lower() != path.lower())})
            continue
        todo.append((var, path, far))
    new = [(path, far) for _, path, far in todo if not mapping.linked(path, far, rows)]
    said = mapping.connect_many(new) if new else {}
    bad += [{'variable': v, 'io': f, 'problem': said[a, f]} for v, a, f in todo if said.get((a, f))]
    todo = [t for t in todo if not said.get(t[1:])]
    now = links.parse(mapping.current()) if new else rows
    good = [{'variable': v, 'io': f} for v, a, f in todo if mapping.linked(a, f, now)]
    bad += [{'variable': v, 'io': f, 'problem': 'XAE 接受了，但映射里没有出现'} for v, a, f in todo if not mapping.linked(a, f, now)]
    return good, bad


def _axis_refs(pp):
    out = []
    for _, o in analysis._objects(pp)[2]:
        if o['tag'] == 'GVL' or o.get('kind') == 'PROGRAM':
            out += [f'{o["name"]}.{v["name"]}' for v in st.vars_of(o.get('declaration') or '', 5000) if str(v['type']).strip().upper() == 'AXIS_REF']
    return out


POINT = c.O({'io': c.S('IO 变量完整路径，如 TIID^…^Term 2 (EL1008)^Channel 1^Input', 400), 'var': c.S('PLC 变量。带点的（GVL_Hand.bStart）是工程里已有的；不带点的在生成的 GVL 里新建', 200, pattern=r'[A-Za-z_]\w*(\.\w+|\[\d+\])*')}, ('io', 'var'))
DRIVE = c.O({'drive': c.S('驱动器名称或完整路径', 400), 'channel': c.I('通道，从 0 开始，默认 0', 0, 7), 'axis': c.S('NC 轴名，没有就新建；默认 Axis 1、Axis 2…', 80, pattern=r'[^\^<>]+'),
             'axis_ref': c.S('PLC 的 AXIS_REF 变量，如 GVL_Axis.stAxis1；不给就用还没接的，没有就新建', 200, pattern=r'[A-Za-z_]\w*(\.\w+|\[\d+\])+'), 'motor': c.O({}, (), '电机数据，同 drive_setup 的 motor；给了就同时写标度和速度', extra=True)}, ('drive',))


@c.tool('io_bind', '把工程里的 IO（扫描到的或手动添加的）绑定到 NC 轴和 PLC 变量：每个驱动器通道建一根 NC 轴并接上 PLC 的 AXIS_REF；每个 IO 通道在 GVL 中生成 AT %I*/%Q* 变量；编译一次后全部链接，再读回核对。已经链接的不动，可以重复调用。'
        'TwinSAFE 不绑定。只改工作副本，不激活、不使能。先用 dry_run=true 看方案。',
        params={'dry_run': c.B('只返回方案，不写入，默认 false'), 'only': c.S('只处理路径含此文字的从站', 200), 'include': c.S('values 只绑定数值和开关量（默认），all 连状态位和控制位也绑定', enum=('values', 'all')),
                'points': c.A(POINT, '指定名称，或把 IO 接到已有的 PLC 变量；没列出的按 auto 处理', 500), 'drives': c.A(DRIVE, '指定轴名、AXIS_REF 或电机数据；没列出的按 auto 处理', 32), 'auto': c.B('没有列出的 IO 和驱动器也自动绑定，默认 true'),
                'gvl': c.S('生成变量的 GVL，默认 GVL_IO；工程里已有手写的 GVL_IO 时用 GVL_IoBind', 60, pattern=r'[A-Za-z_]\w*'), 'plc': c.S('PLC 名称，只有一个时可省略', 63)}, group='automation', readonly=False)
def io_bind(dry_run=False, only=None, include='values', points=None, drives=None, auto=True, gvl=None, plc=None):
    eng._need_open()
    sln = c.STATE['solution']
    pp = _plcproj(sln, plc)
    if not gvl:                              # many projects have a GVL_IO of their own: leave it alone
        gvl = next((n for n in ('GVL_IO', 'GVL_IoBind') if _mine(pp, n)), 'GVL_IoBind')
    elif not _mine(pp, gvl):
        _foreign(gvl)
    rel, text = _gvl(pp, gvl)
    boxes, rows = _solution_boxes(), links.parse(mapping.current())
    known = [v['name'].lower() for v in st.vars_of(text or '', 5000)]
    # a variable that an earlier call declared for the same channel is used again: its comment names the channel
    before = {m[2].strip(): m[1] for m in re.finditer(r'(?m)^\s*(\w+)\s+AT\s+%[IQ]\*[^;]*;\s*//\s*(.+)$', text or '')}
    plan = _plan(boxes, rows, only, include, known)
    for p in plan['points']:
        p['name'] = before.get(p['comment'], p['name'])
    every = {p['io'].lower(): p for p in _plan(boxes, [], None, 'all')['points']}
    # -- the I/O channels
    jobs, seen = [], {}
    for w in points or []:
        p = every.get(w['io'].lower())
        if not p:
            offline.check_safety('link', {'a': w['io']})
            near = difflib.get_close_matches(w['io'].lower(), list(every), 3, 0.5)
            raise c.ToolError('OBJECT_NOT_FOUND', '没有这个 IO 变量，没有做任何改动：' + w['io'], '可能是：' + '；'.join(every[n]['io'] for n in near) if near else '用 io_bind(dry_run=true, include="all") 看全部', io=w['io'])
        for k, what in ((w['io'].lower(), 'IO ' + w['io']), ('v ' + w['var'].lower(), '变量 ' + w['var'])):
            if k in seen:
                raise c.ToolError('INVALID_ARGS', what + ' 在 points 中出现两次')
            seen[k] = 1
        jobs.append(dict(p, name=w['var']) if '.' not in w['var'] and '[' not in w['var'] else dict(p, name=None, var=w['var']))
    if auto:
        jobs += [p for p in plan['points'] if p['io'].lower() not in seen]
    names = [j['name'].lower() for j in jobs if j['name']]
    if len(set(names)) != len(names):
        raise c.ToolError('INVALID_ARGS', '变量名重复：' + '、'.join(sorted({n for n in names if names.count(n) > 1})))
    # -- the drives
    want = []
    for d in drives or []:
        hit = [x for x in plan['drives'] if d['drive'].lower() in (x['name'].lower(), x['drive'].lower())]
        if len(hit) != 1:
            raise c.ToolError('AMBIGUOUS' if hit else 'OBJECT_NOT_FOUND', ('不止一个驱动器叫 ' if hit else '没有这个驱动器：') + d['drive'], '现有：' + '、'.join(x['drive'] for x in plan['drives']))
        ch = d.get('channel') or 0
        if ch >= hit[0]['channels']:
            raise c.ToolError('INVALID_ARGS', f'{d["drive"]} 只有 {hit[0]["channels"]} 个通道')
        if any(w['drive'] == hit[0]['drive'] and w['channel'] == ch for w in want):
            raise c.ToolError('INVALID_ARGS', f'{d["drive"]} 的通道 {ch} 写了两次')
        if d.get('motor') is not None:
            wrong = c.validate(c.O(drive.MOTOR, ()), d['motor'], d['drive'] + ' 的 motor')
            if wrong:
                raise c.ToolError('INVALID_ARGS', wrong)
            drive.calc(d['motor'])
        want.append({**hit[0], **{k: d.get(k) for k in ('axis', 'axis_ref', 'motor')}, 'channel': ch})
    if auto:
        for x in plan['drives']:
            if x['axes'] and len(x['axes']) >= x['channels']:
                continue
            taken = {drive._io(drive._axis_xml(a))[1] for a in x['axes']}
            want += [{**x, 'axis': None, 'axis_ref': None, 'motor': None, 'channel': ch} for ch in range(x['channels']) if ch not in taken and not any(w['drive'] == x['drive'] and w['channel'] == ch for w in want)]
    axes = {k['name'].lower() for t in eng._children('TINC') or [] for k in eng._children(f'TINC^{t["name"]}^Axes') or []}
    refs = [r for r in _axis_refs(pp) if not any(x.lower().endswith(f'^{r.lower()}.nctoplc') for q in rows for x in q)]
    refs = [r for r in refs if r.lower() not in {(w['axis_ref'] or '').lower() for w in want}]
    fresh, n = [], 1
    for w in want:
        if not w['axis']:
            while f'axis {n}' in axes or any((o['axis'] or '').lower() == f'axis {n}' for o in want):
                n += 1
            w['axis'] = f'Axis {n}'
        if not w['axis_ref']:
            if refs:
                w['axis_ref'] = refs.pop(0)
            else:
                v = 'st' + (_word(w['axis']) or f'Axis{len(fresh) + 1}')
                w['axis_ref'] = f'{gvl}.{v}'
                fresh.append({'name': v, 'direction': None, 'type': 'AXIS_REF', 'comment': f'NC 轴 {w["axis"]}'})
    double = [w['axis_ref'].lower() for w in want]
    if len(set(double)) != len(double) or len({w['axis'].lower() for w in want}) != len(want):
        raise c.ToolError('INVALID_ARGS', '两个驱动器用了同一根轴或同一个 AXIS_REF')
    declared = [{'name': j['name'], 'direction': j['direction'], 'type': j['type'], 'comment': j['comment']} for j in jobs if j['name']]
    out = {'plc': pp, 'gvl': gvl, 'io': [{'variable': j.get('var') or f'{gvl}.{j["name"]}', 'io': j['io'], 'direction': j['direction'], 'type': j['type']} for j in jobs],
           'axes': [{'axis': w['axis'], 'drive': w['drive'], 'channel': w['channel'], 'axis_ref': w['axis_ref'], 'kind': w['kind'], 'scaling': '按 motor 数据写入' if w['motor'] else '还没有'} for w in want], 'skipped': plan['skipped']}
    if not jobs and not want:
        return dict(out, result='NOTHING_TO_BIND', next='IO 和驱动器都已经链接，或工程里还没有 IO：用 drive_info、io_read 查看')
    if dry_run:
        return dict(out, dry_run=True, next='核对后去掉 dry_run。要给电机写标度，在 drives 里给 motor')
    # everything is checked; now the files, one build, then the tree
    if want and not any(l['name'].upper() == 'TC2_MC2' for l in workspace.library(pp, 'list')['libraries']):
        workspace.library(pp, 'add', 'Tc2_MC2')
        out['library_added'] = 'Tc2_MC2'
    out['new_variables'] = declare(pp, gvl, declared + fresh)
    compile_plc(pp)
    todo, done = [], []
    for w in want:
        if w['motor']:
            r = drive.configure(w['axis'], w['motor'], drive.calc(w['motor']), w['drive'], w['channel'], w['axis_ref'], plc, None, None, False)
            done.append({'axis': r['axis'], 'drive': w['drive'], 'channel': w['channel'], 'axis_ref': w['axis_ref'], 'result': r['result'], 'problems': r['problems'], 'calculation': r['calculation'], 'on_site': r['on_site']})
            todo += [f'{w["axis"]}：{t}' for t in r['todo']]
            continue
        path = drive._axis_path(w['axis']) or eng.nc_add_axis(w['axis'])['axis_path']
        kind = drive.KINDS[w['kind']][0]
        r = motion.nc_axis_link(path, plc_variable=w['axis_ref'], drive=w['drive'], channel=w['channel'], plc=plc, **({'drive_type': kind} if kind else {}))
        done.append({'axis': path, 'drive': w['drive'], 'channel': w['channel'], 'axis_ref': w['axis_ref'], 'result': r['result'], 'problems': [x + '没有接上' for x in r['not_linked']]})
        todo.append(f'{w["axis"]} 还没有标度和速度：用 drive_setup 给出编码器每圈计数、减速比、每圈单位、最高转速，之前不要使能')
    good, bad = link_all(plc, [(j.get('var') or f'{gvl}.{j["name"]}', j['direction'], j['io']) for j in jobs])
    wrong = bool(bad) or any(d['problems'] for d in done)
    out.pop('io'), out.pop('axes')
    out.update(result='PARTIAL' if wrong else 'BOUND', bound=good, failed=bad, axes=done, todo=todo, evidence='NATIVE_XAE' if automation.BRIDGE_IS_REAL() else 'MOCK',
               not_verified='链接已从映射中读回；接线是否和名称一致要现场逐点核对。没有激活', next='xae_build → drive_info 复查 → 工程师核对后激活')
    return eng._modified(out)


def _plcproj(sln, plc):
    """The .plcproj of the PLC that is meant; with one PLC the name may be left out."""
    if not plc:
        return find_plcproj(sln)
    cfg = tsx.Config(sln)
    all_ = [fs.join(cfg.rel, p.get('PrjFilePath')) for p in cfg.root.iter() if L(p.tag) == 'Project' and p.get('PrjFilePath')]
    hit = [r for r in all_ if r.rsplit('/', 1)[-1][:-8].lower() == plc.lower()]
    if len(hit) != 1:
        raise c.ToolError('OBJECT_NOT_FOUND', '工程中没有 PLC ' + plc, candidates=[r.rsplit('/', 1)[-1][:-8] for r in all_])
    return hit[0]
