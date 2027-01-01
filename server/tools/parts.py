"""L2: the parts of a TwinCAT project besides PLC, EtherCAT and NC - fieldbuses, C++, TcCOM modules, project variants,
Analytics, library versions - and many tree changes in one call.

Sub types, XML and interface names follow Beckhoff's Automation Interface documentation. The list of functions was
compared with TwinCAT-XAE-MCP (MIT licence, see docs/第三方说明.md); no code was taken over.
"""
import re, time
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
import common as c
from lib import cppenv, fs, links as lk, offline, tcobj
from tools import automation, engineering as eng, mapping as mp
from tools.automation import BRIDGE, T_SHORT
from tools.engineering import NAME, PATH, T_EDIT

L = tcobj.local
LONG = 400
VAR = 'TIID^Device 1 (EtherCAT)^Term 2 (EL1008)^Channel 1^Input'


# ------------------------------------------------------------------ many changes in one call
# operation: (required fields, optional fields)
STEPS = {'add': (('parent', 'name', 'subtype'), ('info', 'before')), 'box': (('parent', 'name', 'product'), ('before',)), 'set': (('path', 'values'), ()),
         'rename': (('path', 'name'), ()), 'delete': (('path',), ()), 'disable': (('path',), ()), 'enable': (('path',), ()),
         'link': (('a', 'b'), ()), 'unlink': (('a',), ('b',)), 'xml': (('path', 'xml'), ()),
         'fieldbus': (('kind', 'name'), ('parent', 'data_type', 'file', 'module_ident', 'box_flags', 'dap_number', 'position', 'address', 'subtype'))}
STEP = c.O({'op': c.S('操作', enum=tuple(STEPS)), 'parent': PATH, 'name': NAME, 'subtype': c.I('add 的子类型编号', 0, 100000),
            'info': c.S('add 的附加信息', LONG), 'product': c.S('box 的 EtherCAT 型号，如 EL1008-0000-0017 或 EL1008-latest', 80), 'path': PATH, 'before': eng.BEFORE,
            'values': c.O({}, (), 'set：{"元素路径": 值}，同 xae_set_values', extra=True),
            'a': c.S('变量 A 完整路径', LONG), 'b': c.S('变量 B 完整路径；unlink 不给时取消 a 的全部链接', LONG),
            'xml': c.S('xml：以 <TreeItem> 为根、只含要改的部分，同 xae_set_item_xml', 60000), 'kind': c.S('fieldbus：种类，见 fieldbus_catalog', 60), 'data_type': c.S('同 fieldbus_add', 120),
            'file': c.S('同 fieldbus_add', LONG), 'module_ident': c.S('同 fieldbus_add', 40), 'box_flags': c.A(c.S('选项', 40), '同 fieldbus_add', 3), 'dap_number': c.I('同 fieldbus_add', 0, 1000),
            'position': c.I('同 fieldbus_add', 0, 5000), 'address': c.I('同 fieldbus_add', 0, 255)}, ('op',))


def _check_steps(steps):
    bad = []
    for i, s in enumerate(steps):
        need, more = STEPS[s['op']]
        miss = [k for k in need if s.get(k) in (None, '', {})]
        extra = [k for k in s if k != 'op' and k not in need + more]
        if miss:
            bad.append(f'第 {i + 1} 步 {s["op"]} 缺少 {", ".join(miss)}')
        if extra:
            bad.append(f'第 {i + 1} 步 {s["op"]} 不使用 {", ".join(extra)}')
        for op in ('delete', 'link'):
            offline.check_safety(op, {k: v for k, v in s.items() if k in ('path', 'parent', 'a', 'b')})
        if miss or extra:
            continue
        try:
            if s['op'] == 'xml':
                tcobj.tree(s['xml'])
                offline.check_worker('consume', s)
            elif s['op'] == 'fieldbus':
                _bus_plan(**{k: v for k, v in s.items() if k != 'op'})
        except c.ToolError as e:
            if e.code in ('OFFLINE_MODE', 'SAFETY_READ_ONLY'):
                raise
            bad.append(f'第 {i + 1} 步 {s["op"]}：{e.error}')
    if bad:
        raise c.ToolError('INVALID_ARGS', '；'.join(bad[:10]), '一步也没有执行；改正后重新提交')


def _step(s):
    op = s['op']
    if op in ('add', 'box'):
        base = {'parent': s['parent'], 'name': s['name'], **eng.at(s.get('before'))}
        r = eng.add_box(base, s['product'], eng.box_tries(s['product'], s.get('subtype'))) if op == 'box' else BRIDGE.call('create', {**base, 'subtype': s['subtype'], 'info': s.get('info') or ''}, timeout=T_EDIT)
        out = {'path': r.get('path') or s['parent'] + '^' + (r.get('name') or s['name'])}
        if s.get('before'):
            out['placed'] = r.get('placed')
        if r.get('name') and r['name'] != s['name']:
            out['actual_name'] = r['name']
        return out
    if op == 'xml':
        BRIDGE.call('consume', {'path': s['path'], 'xml': s['xml']}, timeout=T_EDIT)
        return {'path': s['path']}
    if op == 'fieldbus':
        p = _bus_plan(**{k: v for k, v in s.items() if k != 'op'})
        r = BRIDGE.call('create', {k: p[k] for k in ('parent', 'name', 'subtype', 'info')}, timeout=T_EDIT)
        out = {'path': r.get('path') or p['parent'] + '^' + (r.get('name') or s['name'])}
        if s.get('address') is not None:
            out['address'] = _set_address(out['path'], s['address'])
        return dict(out, **({'notes': p['notes']} if p['notes'] else {}))
    if op == 'set':
        rows = eng.apply_values(s['path'], s['values'])['changes']
        lost = [x['element'] for x in rows if not x['applied']]
        if lost:
            raise c.ToolError('NOT_APPLIED', 'XAE 没有接受：' + ', '.join(lost), '用 xae_item_xml 查看这些元素的当前值和格式')
        return {'path': s['path']}
    if op in ('disable', 'enable'):
        r = BRIDGE.call('disable', {'path': s['path'], 'disable': op == 'disable'}, timeout=T_EDIT)
        return {'path': s['path'], 'disabled': r['disabled']}
    if op in ('link', 'unlink'):
        return mp.connect(op, s['a'], s['b']) if s.get('b') else mp.unlink_all(s['a'])
    r = BRIDGE.call(op, {k: s[k] for k in ('path', 'name') if k in s}, timeout=T_EDIT)
    return {'path': r.get('path') or s['path']}


@c.tool('xae_set_disabled', '停用或启用工程树里的节点（IO 设备、端子、轴、PLC 等），等于右键的 Disable/Enable。没有接硬件时先停用 IO 设备，再编译、激活。只改工程，重新激活后才在运行时生效；TwinSAFE 不能改。',
        ('paths',), params={'paths': c.A(c.S('树路径，如 TIID^Device 1 (EtherCAT)', 400), '一个或多个节点', 50), 'disabled': c.B('true 停用（默认），false 启用')}, group='automation', readonly=False)
def set_disabled(paths, disabled=True):
    eng._need_open()
    eng._keep()
    rows = []
    for p in paths:
        try:
            r = BRIDGE.call('disable', {'path': p, 'disable': bool(disabled)}, timeout=T_EDIT)
            rows.append({'path': p, 'disabled': r['disabled'], 'ok': r['disabled'] == bool(disabled)})
        except c.ToolError as e:
            if e.code in ('XAE_DIED', 'XAE_BUSY', 'TIMEOUT', 'CANCELLED'):
                raise
            if len(paths) == 1:
                raise
            rows.append({'path': p, 'ok': False, 'problem': e.error})
    return eng._modified({'items': rows, 'result': 'DONE' if all(r['ok'] for r in rows) else 'PARTIAL'})


@c.tool('xae_batch', '一次执行多个工程树修改（最多 200 步）：add 新建节点、box 加 EtherCAT 端子、fieldbus 加现场总线对象和变量（参数同 fieldbus_add）、set 改参数、xml 写一段 XML、rename、delete、disable、enable、link 链接变量、unlink。'
        '先检查全部步骤再执行，逐步报告结果，最后只保存一次；链接会从工程映射中读回核对。建几十个端子或链接时用它，不要逐个调用。', ('steps',),
        params={'steps': c.A(STEP, '按顺序执行；后面的步骤可以使用前面新建的路径', 200), 'stop_on_error': c.B('遇到第一个失败就停止，默认 false（继续其余步骤）')},
        group='automation', readonly=False, destructive=True)
def batch(steps, stop_on_error=False):
    _check_steps(steps)
    eng._need_open()
    BRIDGE.call('save', timeout=T_SHORT)
    eng._keep()
    rows, failed = [], 0
    for i, s in enumerate(steps):
        row = {'step': i + 1, 'op': s['op'], 'ok': True}
        try:
            row.update(_step(s))
        except c.ToolError as e:
            if e.code == 'BAD_NODE':
                # An empty node cannot be removed by name. Load the project as it was before this call.
                automation.ensure_open(c.STATE['solution'], force=True)
                raise c.ToolError('BAD_NODE', f'第 {i + 1} 步：{e.error}', '子类型或型号不适合这个父节点。工程已恢复到本次调用之前的状态，改正这一步后重新提交全部步骤',
                                  step=i + 1, rolled_back=True)
            if e.extra.get('outcome_unknown') or e.code in ('XAE_BUSY', 'XAE_NOT_STARTED'):
                e.extra.update(step=i + 1, done=rows)
                raise
            failed += 1
            row.update(ok=False, code=e.code, error=e.error, **{k: s[k] for k in ('path', 'parent', 'name', 'a', 'b') if k in s})
            if e.extra.get('path_problems'):
                row.update(path_problems=e.extra['path_problems'])
        rows.append(row)
        if stop_on_error and failed:
            break
    out = {'steps': len(steps), 'done': sum(r['ok'] for r in rows), 'failed': failed, 'not_run': len(steps) - len(rows), 'results': rows}
    links = [r for r in rows if r['ok'] and r['op'] == 'link']
    if links:
        have = {lk.key(p) for p in lk.parse(mp.current())}
        for r in links:
            r['read_back'] = lk.key((r['a'], r['b'])) in have
        lost = [r['step'] for r in links if not r['read_back']]
        out['links_not_read_back'] = lost
        if lost:
            out['note'] = '这些链接没有在映射中按原路径找到：用 xae_mapping 核对（数组或结构的一部分会以别的名称列出）'
    return eng._modified(out)


# ------------------------------------------------------------------ fieldbuses
# kind: (sub type, where it belongs, description, hardware it stands for)
BUS = {
    'canopen_master': (87, 'TIID', 'CANopen 主站 EL6751'), 'canopen_slave': (98, 'TIID', 'CANopen 从站接口 EL6751-0010'),
    'canopen_node': (5003, 'box', '通用 CANopen 节点'), 'canopen_bk5120': (5004, 'box', 'BK5120 总线耦合器'),
    'profinet_controller': (113, 'TIID', 'PROFINET 控制器（网卡，RT）'), 'profinet_controller_ccat': (140, 'TIID', 'PROFINET 控制器（CCAT，RT）'),
    'profinet_controller_el6631': (119, 'TIID', 'PROFINET 控制器 EL6631（RT）'), 'profinet_controller_el6632': (126, 'TIID', 'PROFINET 控制器 EL6632（RT+IRT）'),
    'profinet_device': (115, 'TIID', 'PROFINET 设备（网卡，RT）'), 'profinet_device_ccat': (142, 'TIID', 'PROFINET 设备（CCAT，RT）'),
    'profinet_device_ccat_irt': (143, 'TIID', 'PROFINET 设备（CCAT，RT+IRT）'), 'profinet_device_el6631': (118, 'TIID', 'PROFINET 设备 EL6631-0010（RT）'),
    'profinet_box': (9121, 'gsd', 'PROFINET 站点（任意厂商的 GSDML 文件）'), 'profinet_bk9102': (9125, 'gsd', 'BK9102/BK9103'),
    'profinet_ek9300': (9128, 'gsd', 'EK9300'), 'profinet_box_el6631': (9130, 'gsd', 'EL6631-0010 站点'),
    'profibus_master': (86, 'TIID', 'PROFIBUS 主站 EL6731'), 'profibus_slave': (97, 'TIID', 'PROFIBUS 从站接口 EL6731-0010'),
    'profibus_box': (1003, 'gsd', 'PROFIBUS 站点（GSD 文件）'), 'profibus_bk3120': (1010, 'box', 'BK3120 总线耦合器'),
    'devicenet_master': (88, 'TIID', 'DeviceNet 主站 EL6752'), 'devicenet_slave': (99, 'TIID', 'DeviceNet 从站接口 EL6752-0010'),
    'devicenet_box': (5203, 'box', '通用 DeviceNet 节点'),
    'eap': (112, 'TIID', 'EtherCAT 自动化协议（网络变量）'), 'eap_publisher': (9051, 'box', '网络变量发布端'), 'eap_subscriber': (9052, 'box', '网络变量订阅端'),
    'variable': (0, 'var', '节点中的变量（需要 data_type）'), 'module': (None, 'module', 'PROFINET 模块（position 为模块在 GSDML 中的序号）'),
}
# The terminal in the EtherCAT line that carries the interface; the interface itself is a device of its own under TIID.
TERMINAL = {'canopen_master': 'EL6751', 'canopen_slave': 'EL6751-0010', 'profibus_master': 'EL6731', 'profibus_slave': 'EL6731-0010', 'devicenet_master': 'EL6752', 'devicenet_slave': 'EL6752-0010',
            'profinet_controller_el6631': 'EL6631', 'profinet_controller_el6632': 'EL6632', 'profinet_device_el6631': 'EL6631-0010'}
_BOX_FLAGS = {'name_from_pab': 0x4, 'get_stationname': 0x400, 'ip_not_to_os': 0x4000}


def _gsd_dir():
    from tools.system import tc_root
    root = tc_root()
    return [root / 'Config' / 'Io' / n for n in ('Profinet', 'Profibus')] if root else []


def _device_file(name, kinds):
    """A device description: a file in the workspace or a configured folder, or a bare file name in TwinCAT's own folders."""
    if '/' in name or '\\' in name:
        return fs.resolve(name.replace('\\', '/'), kinds=set(kinds))[1]
    for d in _gsd_dir():
        p = d / name
        if p.is_file() and p.suffix.lower() in kinds:
            return p
    raise c.ToolError('FILE_NOT_FOUND', '找不到设备描述文件：' + name,
                      '把文件放入 TwinCAT\\3.1\\Config\\Io\\Profinet（或 Profibus），或放入工作区后写 workspace/…；文件向设备厂商取得')


def read_gsdml(path):
    raw = Path(path).read_bytes()
    if b'<!ENTITY' in raw[:50000] or b'<!DOCTYPE' in raw[:50000]:
        raise c.ToolError('PARSE_ERROR', '拒绝含 DTD 或实体的 XML：' + path.name)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise c.ToolError('PARSE_ERROR', f'GSDML 格式错误：{e}')
    ids = {}
    for t in root.iter():
        if L(t.tag) == 'PrimaryLanguage':
            ids = {x.get('TextId'): x.get('Value') for x in t}

    def item(e):
        info = next((x for x in e if L(x.tag) == 'ModuleInfo'), None)
        name = next((x.get('TextId') for x in info if L(x.tag) == 'Name'), None) if info is not None else None
        order = next((x.get('Value') for x in info if L(x.tag) == 'OrderNumber'), None) if info is not None else None
        return {'id': e.get('ID'), 'module_ident': e.get('ModuleIdentNumber'), 'name': ids.get(name, name), 'order_number': order}
    dev = next((e for e in root.iter() if L(e.tag) == 'DeviceIdentity'), None)
    dap, mods = [], []
    for e in root.iter():
        if L(e.tag) == 'DeviceAccessPointItem':
            use = {x.get('ModuleItemTarget') for x in e.iter() if L(x.tag) == 'ModuleItemRef'}
            dap.append(dict(item(e), number=len(dap) + 1, station_name=e.get('DNS_CompatibleName'), slots=e.get('PhysicalSlots'), modules=use))
        elif L(e.tag) == 'ModuleItem':
            mods.append(dict(item(e), position=len(mods) + 1))
    if not dap:
        raise c.ToolError('PARSE_ERROR', '不是 PROFINET 的 GSDML 文件：没有设备接入点（DeviceAccessPointItem）')
    return {'vendor_id': dev.get('VendorID') if dev is not None else None, 'device_id': dev.get('DeviceID') if dev is not None else None,
            'access_points': dap, 'modules': mods}


@c.tool('fieldbus_catalog', '现场总线设备目录：不给参数时列出 fieldbus_add 支持的全部种类和本机的 GSD/GSDML 文件；给出 GSDML 文件时列出其设备接入点（ModuleIdentNumber）和可插模块的序号，这是添加 PROFINET 站点所必需的。只读。',
        params={'file': c.S('GSDML 文件：TwinCAT 设备文件夹中的文件名，或 workspace/…、@目录/… 路径', LONG), 'access_point': c.S('只列这个接入点能用的模块（id 或 ModuleIdentNumber）', 120),
                'search': c.S('按名称、订货号或文件名过滤', 80), 'limit': c.I('默认 100', 1, 1000)}, group='project')
def catalog(file=None, access_point=None, search='', limit=100):
    f = search.lower()
    if not file:
        files = [{'file': p.name, 'folder': d.name} for d in _gsd_dir() if d.is_dir() for p in sorted(d.iterdir())
                 if p.suffix.lower() in ('.xml', '.gsd', '.gse', '.gsg') and f in p.name.lower()]
        return {'kinds': {k: v[2] for k, v in BUS.items()}, 'device_files': files[:limit], 'file_count': len(files),
                'note': None if files else '本机的 TwinCAT 没有 PROFINET 或 PROFIBUS 设备描述文件；第三方设备的文件向厂商取得'}
    r = read_gsdml(_device_file(file, ('.xml',)))
    mods = r['modules']
    if access_point:
        ap = next((d for d in r['access_points'] if access_point.lower() in ((d['id'] or '').lower(), (d['module_ident'] or '').lower())), None)
        if not ap:
            raise c.ToolError('OBJECT_NOT_FOUND', '没有接入点 ' + access_point, '', candidates=[d['id'] for d in r['access_points']])
        mods = [m for m in mods if m['id'] in ap['modules']]
    mods = [m for m in mods if f in f'{m["name"]} {m["order_number"]} {m["id"]}'.lower()]
    for d in r['access_points']:
        d['usable_modules'] = len(d.pop('modules'))
    return dict(r, modules=mods[:limit], module_count=len(mods), truncated=len(mods) > limit)


@c.tool('fieldbus_add', '添加现场总线对象：CANopen、PROFINET、PROFIBUS、DeviceNet 的主站/从站接口、站点和模块，EAP 网络变量（发布/订阅）以及节点中的变量、任务过程映像中的变量（parent 写 TIRT^任务^Inputs 或 Outputs）。'
        '全部种类见 fieldbus_catalog。EtherCAT 用 io_add。主站/从站接口用 EL67xx、EL66xx 端子时，parent 写耦合器路径：会先放端子，再在 TIID 下建接口并绑定。只改工程，不接触总线。', ('kind', 'name'),
        params={'kind': c.S('种类', enum=tuple(BUS)), 'name': NAME, 'parent': PATH, 'data_type': c.S('variable：数据类型，如 INT、BOOL、ST_Data', 120),
                'file': c.S('站点的 GSDML/GSD 文件（文件名，或 workspace/…）', LONG), 'module_ident': c.S('PROFINET 接入点的 ModuleIdentNumber，如 0x3；默认用文件中唯一或第一个接入点', 40),
                'box_flags': c.A(c.S('选项', enum=tuple(_BOX_FLAGS)), 'PROFINET 站点选项', 3), 'dap_number': c.I('PROFINET 接入点编号', 0, 1000),
                'position': c.I('module：模块在 GSDML 模块列表中的序号，见 fieldbus_catalog', 0, 5000), 'address': c.I('同时设置站地址/节点号', 0, 255),
                'subtype': c.I('覆盖默认子类型', 0, 100000)}, group='automation', readonly=False)
def add(kind, name, address=None, **kw):
    under = (kw.get('parent') or '').strip()
    if kind in BUS and BUS[kind][1] == 'TIID' and under and under.upper() != 'TIID':
        # The caller named the coupler: that is where the terminal goes. The master or slave interface belongs to TIID.
        if kind not in TERMINAL:
            raise c.ToolError('INVALID_ARGS', f'{kind} 只能建在 TIID 下', '去掉 parent')
        kw['parent'] = None
    else:
        under = ''
    p = _bus_plan(kind, name, address=address, **kw)
    eng._need_open()
    box = None
    if under:
        term = TERMINAL[kind]
        box = eng.add_box({'parent': under, 'name': f'{name} ({term})'}, term)
    r = eng._create({k: p[k] for k in ('parent', 'name', 'subtype', 'info')})
    path = r.get('path') or p['parent'] + '^' + (r.get('name') or name)
    r.update(kind=kind, description=p['label'], path=path)
    if address is not None:
        r['address'] = _set_address(path, address)
    if box:
        r['terminal'] = {'path': box.get('path'), 'product': box['used']['info']}
        try:                                                # the terminal is in the project now, so there is something to bind to
            n = BRIDGE.call('claim', {'path': path, 'index': 0}, timeout=T_EDIT)['resources']
            if n:
                BRIDGE.call('claim', {'path': path, 'index': n}, timeout=T_EDIT)
                r['terminal']['bound'], p['notes'] = True, []
        except c.ToolError as e:
            r['terminal']['problem'] = e.error
    if p['notes']:
        r['notes'] = p['notes']
    return eng._modified(r)


def _bus_plan(kind, name, parent=None, data_type=None, file=None, module_ident=None, box_flags=None, dap_number=None, position=None, address=None, subtype=None):
    """What to create, checked before XAE is asked."""
    if kind not in BUS:
        raise c.ToolError('INVALID_ARGS', '没有这个种类：' + kind, '用 fieldbus_catalog 查看')
    sub, where, label = BUS[kind]
    info, notes = '', []
    if where == 'TIID':
        parent = parent or 'TIID'
    elif not parent:
        raise c.ToolError('INVALID_ARGS', f'{kind} 需要 parent（所属主站或节点的路径）', '用 xae_tree(path="TIID", depth=2) 查看')
    if where == 'var':
        if not data_type:
            raise c.ToolError('INVALID_ARGS', 'variable 需要 data_type', '例如 INT；自定义类型须已在工程的类型系统中')
        info = data_type
        if re.match(r'(?i)\s*TIRT\^', parent):
            sub = -1                          # image of a task: -1 puts the variable behind the last one
            if not re.search(r'(?i)\^(Inputs|Outputs)$', parent.strip()):
                raise c.ToolError('INVALID_ARGS', '任务映像变量的 parent 应以 ^Inputs 或 ^Outputs 结尾', '例如 TIRT^IoTask^Inputs；任务须带过程映像')
    if where == 'module':
        if position is None:
            raise c.ToolError('INVALID_ARGS', 'module 需要 position', '用 fieldbus_catalog(file=…, access_point=…) 查看模块序号')
        sub = position
    if where == 'gsd':
        if not file:
            raise c.ToolError('INVALID_ARGS', f'{kind} 需要 file（设备描述文件）', '用 fieldbus_catalog 查看本机已有的文件')
        profinet = kind.startswith('profinet')
        p = _device_file(file, ('.xml',) if profinet else ('.gsd', '.gse', '.gsg'))
        info = str(p)
        if profinet:
            aps = read_gsdml(p)['access_points']
            same = lambda x, y: x and y and (x.lower() == y.lower() or _hex(x) == _hex(y))
            ap = next((d for d in aps if same(d['module_ident'], module_ident)), None) if module_ident else aps[0]
            if not ap:
                raise c.ToolError('OBJECT_NOT_FOUND', '设备文件中没有接入点 ' + module_ident, '', candidates=[f'{d["module_ident"]} {d["name"]}' for d in aps])
            if not module_ident and len(aps) > 1:
                notes.append(f'文件有 {len(aps)} 个接入点，用了第一个：{ap["module_ident"]} {ap["name"]}。不对时用 module_ident 指定')
            flags = 0
            for x in box_flags or ():
                flags |= _BOX_FLAGS[x]
            info += '#' + ap['module_ident']
            if flags or dap_number is not None:
                info += f'#{flags}' + (f'#{dap_number}' if dap_number is not None else '')
    if where == 'TIID' and kind != 'eap':
        notes.append('新主站还没有绑定硬件：在接有硬件的电脑上用 fieldbus_config(action="claim")，或在 XAE 的 Adapter 页选择网卡')
    return {'parent': parent, 'name': name, 'subtype': sub if subtype is None else subtype, 'info': info, 'label': label, 'notes': notes}


def _hex(x):
    try:
        return int(x.lower().replace('#x', '0x'), 16 if x.lower().lstrip('#').startswith(('0x', 'x')) else 10)
    except ValueError:
        return x


_ADDRESS = ('BoxDef/FieldbusAddress', 'FieldbusAddress', 'NodeId', 'StationNo', 'StationAddress')


def _set_address(path, address):
    """Station number of a box. The element is looked up in the box's own description; the documented one is the fallback."""
    root = tcobj.tree(BRIDGE.call('xml', {'path': path, 'max': 3000000}, timeout=T_EDIT)['xml'])
    key = next((k for k in _ADDRESS if len(root.findall('.//' + k)) == 1), None)
    if key:
        ch = eng.apply_values(path, {key: address})['changes'][0]
        return {'element': ch['element'], 'old': ch['old'], 'now': ch['now'], 'applied': ch['applied']}
    BRIDGE.call('consume', {'path': path, 'xml': f'<TreeItem><BoxDef><FieldbusAddress>{address}</FieldbusAddress></BoxDef></TreeItem>'}, timeout=T_EDIT)
    root = tcobj.tree(BRIDGE.call('xml', {'path': path, 'max': 3000000}, timeout=T_EDIT)['xml'])
    now = root.findtext('.//FieldbusAddress')
    return {'element': 'BoxDef/FieldbusAddress', 'old': None, 'now': now, 'applied': now == str(address)}


_BAUD = {10: '10 k', 20: '20 k', 50: '50 k', 100: '100 k', 125: '125 k', 250: '250 k', 500: '500 k', 800: '800 k', 1000: '1 M'}


@c.tool('fieldbus_config', '配置现场总线对象：address 设站地址或节点号；baudrate 设 CANopen 主站波特率；dbc_import 向 CANopen 主站导入 DBC 文件；resources 查看可绑定的硬件数；claim 绑定硬件（只写工程）。',
        ('action', 'path'), params={'action': c.S('操作', enum=('address', 'baudrate', 'dbc_import', 'resources', 'claim')), 'path': PATH, 'address': c.I('站地址/节点号', 0, 255),
                                    'kbit': c.I('波特率 kbit/s：' + '、'.join(map(str, _BAUD)), 10, 1000), 'file': c.S('DBC 文件，workspace/… 或 @目录/…', LONG),
                                    'extended': c.B('导入 29 位标识符的报文，默认 true'), 'multiplexed': c.B('导入复用报文，默认 true'), 'keep_unchanged': c.B('保留未变化的报文，默认 true'),
                                    'as_slaves': c.B('与 DBC 中的节点通信（默认 true）', None), 'index': c.I('claim：第几个硬件，从 1 开始', 1, 64)},
        group='automation', readonly=False)
def config(action, path, address=None, kbit=None, file=None, extended=True, multiplexed=True, keep_unchanged=True, as_slaves=True, index=1):
    if action == 'dbc_import':
        if not file:
            raise c.ToolError('INVALID_ARGS', 'dbc_import 需要 file')
        p = fs.resolve(file.replace('\\', '/'), kinds={'.dbc'})[1]
        text = p.read_text(encoding='latin-1')
        ids = [int(x) for x in re.findall(r'(?m)^\s*BO_\s+(\d+)\s', text)]
        if not ids:
            raise c.ToolError('PARSE_ERROR', 'DBC 文件中没有报文（BO_）', '确认文件是 Vector DBC 格式')
        wide = [i for i in ids if i & 0x80000000]
    if action == 'address' and address is None:
        raise c.ToolError('INVALID_ARGS', '需要 address')
    if action == 'baudrate' and kbit not in _BAUD:
        raise c.ToolError('INVALID_ARGS', 'kbit 只能是 ' + '、'.join(map(str, _BAUD)))
    eng._need_open()
    if action == 'address':
        r = dict(path=path, **_set_address(path, address))
        if not r['applied']:
            raise c.ToolError('NOT_APPLIED', 'XAE 没有接受这个站地址', '用 xae_item_xml 查看该节点的地址元素，再用 xae_set_values 设置', result=r)
        return eng._modified(r)
    if action == 'baudrate':
        return eng._modified(eng.apply_values(path, {'Baudrate': _BAUD[kbit]}))
    if action in ('resources', 'claim'):
        r = BRIDGE.call('claim', {'path': path, 'index': index if action == 'claim' else 0}, timeout=T_EDIT)
        return eng._modified(r) if action == 'claim' else r
    before = {k['name'] for k in eng._children(path) or []}
    flag = lambda t, v: f'<{t}>{"true" if v else "false"}</{t}>'
    xml = ('<TreeItem><DeviceDef><CanOpenMaster><ImportDbcFile>' f'<FileName>{escape(str(p))}</FileName>' + flag('ImportExtendedMessages', extended)
           + flag('ImportMultiplexedDataMessages', multiplexed) + flag('KeepUnchangedMessages', keep_unchanged) + flag('CommunicateWithSlavesFromDbcFile', as_slaves)
           + '</ImportDbcFile></CanOpenMaster></DeviceDef></TreeItem>')
    BRIDGE.call('consume', {'path': path, 'xml': xml}, timeout=300)
    new = [k['name'] for k in eng._children(path) or [] if k['name'] not in before]
    return eng._modified({'path': path, 'file': file, 'messages_in_file': len(ids), 'extended_in_file': len(wide), 'new_nodes': new,
                          'note': None if new else '主站下没有新节点：用 xae_tree 查看，或在 XAE 中确认主站类型支持 DBC'})


# ------------------------------------------------------------------ TcCOM modules
_GUID = re.compile(r'\{?[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}?')


@c.tool('tc_module', 'TcCOM 模块（C++、Simulink 等生成的实时模块）：list 列出实例和对象号；add 按类 GUID 或模块名添加实例；symbols 打开参数和数据区的 ADS 符号；task 把模块的上下文绑定到实时任务。',
        ('action',), params={'action': c.S('操作', enum=('list', 'add', 'symbols', 'task')), 'name': NAME, 'module': c.S('add：类 GUID 或模块类型名', 200), 'path': PATH,
                             'parameters': c.B('symbols：参数，默认 true'), 'data_areas': c.B('symbols：数据区，默认 true'), 'enable': c.B('symbols：false 为关闭'),
                             'task': c.S('task：实时任务名，如 PlcTask', 80), 'context': c.I('task：上下文编号，默认 0', 0, 63)}, group='automation', readonly=False)
def module(action, name=None, module=None, path=None, parameters=True, data_areas=True, enable=True, task=None, context=0):
    need = {'list': (), 'add': ('name', 'module'), 'symbols': ('path',), 'task': ('path', 'task')}[action]
    given = {'name': name, 'module': module, 'path': path, 'task': task}
    miss = [k for k in need if not given[k]]
    if miss:
        raise c.ToolError('INVALID_ARGS', f'{action} 需要 {", ".join(miss)}')
    eng._need_open()
    if action == 'list':
        rows = BRIDGE.call('modules', timeout=T_EDIT)['modules']
        for r in rows:
            r['object_id'], r['parent_object_id'] = f'0x{r["object_id"]:08X}', f'0x{r["parent_object_id"]:08X}'
        return {'count': len(rows), 'modules': rows}
    if action == 'add':
        by_id = bool(_GUID.fullmatch(module))
        info = '{' + module.strip('{}').upper() + '}' if by_id else module
        r = eng._create({'parent': 'TIRC^TcCOM Objects', 'name': name, 'subtype': 0 if by_id else 1, 'info': info})
        r['next'] = 'tc_module(action="task", path=…, task=…) 绑定任务'
        return eng._modified(r)
    if action == 'task':
        root = tcobj.tree(BRIDGE.call('xml', {'path': 'TIRT^' + task, 'max': 3000000}, timeout=T_EDIT)['xml'])
        oid = next((e.text.strip() for e in root.iter() if L(e.tag) == 'ObjectId' and (e.text or '').strip()), None)
        if not oid:
            raise c.ToolError('OBJECT_NOT_FOUND', f'任务 {task} 的描述中没有对象号（ObjectId）', '用 xae_item_xml 查看该任务')
        want = _hex(oid)
        r = BRIDGE.call('module_context', {'path': path, 'context': context, 'task_object_id': want}, timeout=T_EDIT)
        if r['task_object_id'] != want:
            raise c.ToolError('NOT_APPLIED', f'绑定后读回的对象号是 0x{r["task_object_id"]:08X}，应为 0x{want:08X}')
        return eng._modified({'path': path, 'context': context, 'task': task, 'task_object_id': f'0x{want:08X}'})
    root = tcobj.tree(BRIDGE.call('xml', {'path': path, 'max': 20000000}, timeout=T_EDIT)['xml'])
    par = {ch: p for p in root.iter() for ch in p}
    val, n = 'true' if enable else 'false', {'parameters': 0, 'data_areas': 0}
    for e in root.iter():
        if parameters and L(e.tag) == 'Parameter' and L(par[e].tag) == 'Parameters':
            e.set('CreateSymbol', val)
            n['parameters'] += 1
        if data_areas and L(e.tag) == 'AreaNo' and L(par[e].tag) == 'DataArea':
            e.set('CreateSymbols', val)
            n['data_areas'] += 1
    if not any(n.values()):
        raise c.ToolError('OBJECT_NOT_FOUND', '该节点没有模块参数或数据区', '用 tc_module(action="list") 查看模块')
    BRIDGE.call('consume', {'path': path, 'xml': ET.tostring(root, encoding='unicode')}, timeout=T_EDIT)
    return eng._modified({'path': path, 'enabled': enable, **n})


# ------------------------------------------------------------------ C++
CPP = {'driver': 'TcVersionedDriverWizard', 'classic': 'TwinCAT C++ Project Wizard'}
CPP_MODULE = {'cyclic': 'TcModuleCyclicCallerWizard', 'class': 'TwinCAT Class Wizard'}


def _wizard(parent, name, info, subtypes):
    if any((k.get('name') or '').lower() == name.lower() for k in eng._children(parent) or []):
        raise c.ToolError('OBJECT_EXISTS', '已经有这个 C++ 对象：' + parent + '^' + name)
    try:
        return BRIDGE.call('cpp_create', {'parent': parent, 'name': name, 'tries': [{'subtype': s, 'info': i} for i in cppenv.tries(info) for s in subtypes]}, timeout=300)
    except c.ToolError as e:
        if e.code == 'CPP_WIZARD_FAILED':
            e.hint = '方案文件夹里可能留下了同名的空文件夹，先用 file_manage 移走再试；0x80070057 多半是 XAE 不支持 C++ 或缺少模板，看 cpp'
            e.extra['cpp'] = cppenv.look(True)
        raise


@c.tool('cpp_project', 'TwinCAT C++ 工程：create 新建；add_module 添加模块类；open 加入工作区中已有的 .vcxproj/.tczip；codegen 运行 TMC 代码生成器；build 只编译这一个工程。'
        '需要装有 C++ 组件的 Visual Studio 版 XAE，单独的 TcXaeShell 不行；缺什么会先说明，也可用 twincat_environment 查看。含自定义编译命令的工程不会编译。不发布、不下载。', ('action',),
        params={'action': c.S('操作', enum=('create', 'add_module', 'open', 'codegen', 'build')), 'name': c.S('create/add_module：名称', 40, pattern=r'[A-Za-z][A-Za-z0-9_]*'),
                'project': c.S('C++ 工程名（add_module、codegen、build）', 80), 'template': c.S('create：driver（默认，带版本）或 classic；add_module：cyclic（默认，周期调用）或 class；也可写向导全名', 120),
                'file': c.S('open：workspace/… 中的 .vcxproj 或 .tczip', LONG), 'config': c.S('build：Release（默认）或 Debug', enum=('Release', 'Debug')),
                'platform': c.S('build：默认 TwinCAT RT (x64)', 60), 'max_items': c.I('最多返回条目，默认 100', 1, 500)}, group='automation', readonly=False)
def cpp(action, name=None, project=None, template=None, file=None, config='Release', platform='TwinCAT RT (x64)', max_items=100):
    need = {'create': ('name',), 'add_module': ('project', 'name'), 'open': ('file',), 'codegen': ('project',), 'build': ('project',)}[action]
    given = {'name': name, 'project': project, 'file': file}
    miss = [k for k in need if not given[k]]
    if miss:
        raise c.ToolError('INVALID_ARGS', f'{action} 需要 {", ".join(miss)}')
    if action == 'open':
        _, p, rel = fs.resolve(file.replace('\\', '/'), kinds={'.vcxproj', '.tczip'})
        if not rel.startswith('workspace/'):
            raise c.ToolError('READ_ONLY', 'open 只接受 workspace/ 中的文件', '先用 project_checkout 建立工作副本')
    if action != 'open':
        cppenv.need()
    eng._need_open()
    if action != 'build':
        eng._keep()
    if action == 'create':
        return eng._modified(_wizard('TIXC', name, CPP.get(template or 'driver', template), (0,)))
    if action == 'add_module':
        r = _wizard('TIXC^' + project, name, CPP_MODULE.get(template or 'cyclic', template), (1, 0))      # the manual has 1 in C# and 0 in PowerShell
        r['next'] = f'cpp_project(action="codegen", project="{project}")，再 build；之后 tc_module(action="add") 添加实例'
        return eng._modified(r)
    if action == 'open':
        here = p.suffix.lower() == '.vcxproj' and p.resolve().is_relative_to(fs.resolve(c.STATE['solution'])[1].parent.resolve())
        r = BRIDGE.call('cpp_create', {'parent': 'TIXC', 'name': '', 'subtype': 2 if here else 0, 'info': str(p)}, timeout=300)
        r['used'] = '原位置' if here else '复制到方案文件夹'
        return eng._modified(r)
    if action == 'codegen':
        path = 'TIXC^' + project
        BRIDGE.call('consume', {'path': path, 'xml': '<TreeItem><CppProjectDef><Methods><StartTmcCodeGenerator><Active>true</Active></StartTmcCodeGenerator></Methods></CppProjectDef></TreeItem>'}, timeout=300)
        return eng._modified({'path': path, 'code_generated': 'requested', 'note': '生成器没有返回值：用 cpp_project(action="build") 核对结果'})
    automation.refuse_cpp_events()
    t0 = time.time()
    r = BRIDGE.call('build_project', {'project': project, 'config': f'{config}|{platform}', 'max': max_items}, timeout=automation.T_BUILD)
    r['verdict'], r['verdict_reason'], r['summary'] = automation.verdict(r)
    r['success'] = r['verdict'] == 'SUCCESS'
    r['evidence'] = 'NATIVE_XAE' if automation.BRIDGE_IS_REAL() else 'MOCK'
    automation.local_files(r.get('items'))
    r['seconds'] = round(time.time() - t0, 1)
    return r


# ------------------------------------------------------------------ project variants
def _variants(xml):
    root = tcobj.tree(xml) if (xml or '').strip() else ET.Element('ProjectVariants')
    names = lambda tag: [n for n in root if L(n.tag) == tag]
    return root, [(v.findtext('Name') or '').strip() for v in names('Variant')], \
        [{'name': (g.findtext('Name') or '').strip(), 'members': [(m.text or '').strip() for m in g if L(m.tag) == 'Member']} for g in names('Group')]


@c.tool('tc_variant', '工程变体（同一工程的多种机型配置）：get 查看；define 增加变体和变体组（已有的保留）；remove 删除变体或变体组；select 切换当前变体；disable/enable 设置某个节点在某个变体中是否禁用。需要 TwinCAT 3.1.4024 以上。',
        ('action',), params={'action': c.S('操作', enum=('get', 'define', 'remove', 'select', 'disable', 'enable')), 'variants': c.A(c.S('变体名', 63, pattern=r'[\w\- ]+'), 'define；remove：要删除的变体', 50),
                             'groups': c.A(c.O({'name': c.S('组名', 63, pattern=r'[\w\- ]+'), 'members': c.A(c.S('变体名', 63), '', 50)}, ('name', 'members')), 'define：变体组', 50), 'remove_groups': c.A(c.S('组名', 63), 'remove：要删除的变体组（其中的变体保留）', 50),
                             'variant': c.S('select/disable/enable：变体名；组写 [组名]', 65), 'path': PATH}, group='automation', readonly=False)
def variant(action, variants=None, groups=None, variant=None, path=None, remove_groups=None):
    if action == 'remove' and not variants and not remove_groups:
        raise c.ToolError('INVALID_ARGS', 'remove 需要 variants 或 remove_groups')
    if remove_groups and action != 'remove':
        raise c.ToolError('INVALID_ARGS', 'remove_groups 只用于 remove')
    if action == 'define' and not variants and not groups:
        raise c.ToolError('INVALID_ARGS', 'define 需要 variants 或 groups')
    if action in ('select', 'disable', 'enable') and not variant or action in ('disable', 'enable') and not path:
        raise c.ToolError('INVALID_ARGS', f'{action} 需要 variant' + ('' if action == 'select' else ' 和 path'))
    eng._need_open()
    cur = BRIDGE.call('variant_get', timeout=T_EDIT)
    root, have, grp = _variants(cur['config'])
    if action == 'get':
        return {'variants': have, 'groups': grp, 'current': cur['current'] or None}
    if action == 'remove':
        gone, gg = set(variants or ()), set(remove_groups or ())
        unknown = sorted(gone - set(have)) + sorted(gg - {g['name'] for g in grp})
        if unknown:
            raise c.ToolError('OBJECT_NOT_FOUND', '没有这些变体或变体组：' + '、'.join(unknown), candidates=have + ['[' + g['name'] + ']' for g in grp])
        if cur['current'] in gone or cur['current'] in {f'[{g}]' for g in gg}:
            raise c.ToolError('IN_USE', f'{cur["current"]} 是当前变体，没有删除', '先用 tc_variant(action="select") 切换到另一个变体')
        empty = [g['name'] for g in grp if g['name'] not in gg and g['members'] and not set(g['members']) - gone]
        if empty:
            raise c.ToolError('IN_USE', '删除后这些变体组会变空：' + '、'.join(empty), '把它们也写进 remove_groups')
        for n in list(root):
            if L(n.tag) == 'Variant' and (n.findtext('Name') or '').strip() in gone or L(n.tag) == 'Group' and (n.findtext('Name') or '').strip() in gg:
                root.remove(n)
            elif L(n.tag) == 'Group':
                for m in [m for m in n if L(m.tag) == 'Member' and (m.text or '').strip() in gone]:
                    n.remove(m)
        eng._keep()
        now = BRIDGE.call('variant_set', {'config': ET.tostring(root, encoding='unicode')}, timeout=T_EDIT)
        _, names, grp = _variants(now['config'])
        if gone & set(names) or gg & {g['name'] for g in grp}:
            raise c.ToolError('NOT_APPLIED', '写入后读回，这些变体仍在', '在 XAE 的 Project Variants 窗口核对', variants=names)
        return eng._modified({'removed': sorted(gone) + [f'[{g}]' for g in sorted(gg)], 'variants': names, 'groups': grp, 'current': now['current'] or None,
                              'note': '各节点中按这些变体保存的启用/禁用设置由 XAE 处理'})
    if action == 'define':
        every = have + [v for v in variants or () if v not in have]
        lost = sorted({m for g in groups or () for m in g['members'] if m not in every})
        if lost:
            raise c.ToolError('OBJECT_NOT_FOUND', '变体组引用了不存在的变体：' + '、'.join(lost), candidates=every)
        for g in groups or ():
            node = next((n for n in root if L(n.tag) == 'Group' and (n.findtext('Name') or '').strip() == g['name']), None)
            if node is None:
                node = ET.Element('Group')
                ET.SubElement(node, 'Name').text = g['name']
                root.insert(sum(L(n.tag) == 'Group' for n in root), node)
            for m in g['members']:
                if m not in [(x.text or '').strip() for x in node if L(x.tag) == 'Member']:
                    ET.SubElement(node, 'Member').text = m
        for v in every[len(have):]:
            ET.SubElement(ET.SubElement(root, 'Variant'), 'Name').text = v
        now = BRIDGE.call('variant_set', {'config': ET.tostring(root, encoding='unicode')}, timeout=T_EDIT)
        _, names, grp = _variants(now['config'])
        if [v for v in every if v not in names]:
            raise c.ToolError('NOT_APPLIED', '写入后读回的变体不完整', '在 XAE 的 Project Variants 窗口核对', variants=names)
        return eng._modified({'variants': names, 'groups': grp, 'current': now['current'] or None})
    if variant not in have + ['[' + g['name'] + ']' for g in grp]:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有变体 ' + variant, 'tc_variant(action="define") 先定义', candidates=have + ['[' + g['name'] + ']' for g in grp])

    def select(v):
        now = BRIDGE.call('variant_set', {'current': v}, timeout=T_EDIT)['current']
        if now != v:
            raise c.ToolError('NOT_APPLIED', f'切换到 {v} 后当前变体是 {now}')
    select(variant)
    if action == 'select':
        return eng._modified({'current': variant, 'previous': cur['current'] or None})
    try:
        r = BRIDGE.call('disable', {'path': path, 'disable': action == 'disable', 'per_variant': True}, timeout=T_EDIT)
    finally:
        if cur['current'] and cur['current'] != variant:
            select(cur['current'])
    return eng._modified({'path': path, 'variant': variant, 'disabled': r['disabled'], 'current': cur['current'] or variant})


# ------------------------------------------------------------------ Analytics, library versions
@c.tool('tc_analytics', 'ANALYTICS 部分：add 添加数据记录器（logger，把变量写到文件或 MQTT）或 StreamHelper（stream）；list 列出；delete 删除。参数用 xae_item_xml 查看、xae_set_values 修改。运行需要 TF3500 授权。',
        ('action',), params={'action': c.S('操作', enum=('list', 'add', 'delete')), 'kind': c.S('logger（默认）或 stream', enum=('logger', 'stream')), 'name': NAME}, group='automation', readonly=False)
def analytics(action, kind='logger', name=None):
    if action != 'list' and not name:
        raise c.ToolError('INVALID_ARGS', '需要 name')
    eng._need_open()
    kids = eng._children('TIAN')
    if kids is None:
        raise c.ToolError('UNSUPPORTED', '工程树中没有 ANALYTICS 节点', '需要安装 TE3500/TF3500 组件的 XAE')
    names = [k['name'] for k in kids]
    if action == 'list':
        return {'items': names}
    if action == 'add':
        return eng._modified(eng._create({'parent': 'TIAN', 'name': name, 'subtype': 1 if kind == 'logger' else 0, 'info': ''}))
    hit = next((n for n in (name, f'{name}_Obj1 (StreamHelper)', f'{name} (StreamHelper)') if n in names), None)
    if not hit:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有 ' + name, candidates=names)
    return eng._modified(BRIDGE.call('delete', {'path': 'TIAN^' + hit}, timeout=T_EDIT))


@c.tool('plc_library_lock', 'PLC 库版本锁定：list 列出占位符实际使用的版本；set 把占位符固定到指定版本；freeze 把一个或全部占位符固定到当前版本（避免换电脑或升级后版本变化）。',
        ('action',), params={'action': c.S('操作', enum=('list', 'set', 'freeze')), 'name': c.S('占位符名，如 Tc2_Standard；freeze 不给则全部', 120), 'library': c.S('set：库名，默认与占位符同名', 120),
                             'version': c.S('set：版本，如 3.3.3.0；* 为始终最新', 40, pattern=r'\*|\d+(\.\d+){1,3}'), 'vendor': c.S('set：厂商，默认 Beckhoff Automation GmbH', 120), 'plc': c.S('PLC 名称', 63)},
        group='automation', readonly=False)
def library_lock(action, name='', library=None, version=None, vendor='Beckhoff Automation GmbH', plc=None):
    if action == 'set' and not (name and version):
        raise c.ToolError('INVALID_ARGS', 'set 需要 name 和 version', '已安装的版本见 plc_libraries_installed')
    eng._need_open()
    refs = eng._plc_project(plc)['project_path'] + '^References'
    old = BRIDGE.call('references', {'refs_path': refs}, timeout=T_EDIT)['references']
    if action == 'list':
        return {'references': old, 'note': 'resolved=true 表示占位符已有生效的库版本；是否写死在工程中，以 XAE 的库管理器为准'}
    if name and name.lower() not in [r['name'].lower() for r in old if r['kind'] == 'placeholder']:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有占位符 ' + name, 'plc_library 添加引用后再锁定', candidates=[r['name'] for r in old if r['kind'] == 'placeholder'])
    if action == 'set' and version != '*':
        have = eng.libraries_installed(library or name, plc, 3000)['libraries']
        if not any(x['name'].lower() == (library or name).lower() and x['version'] == version for x in have):
            raise c.ToolError('OBJECT_NOT_FOUND', f'本机没有安装 {library or name} {version}', '选择已安装的版本', candidates=[f'{x["name"]} {x["version"]}' for x in have][:20])
    now = BRIDGE.call('placeholder', {'refs_path': refs, 'name': name, 'library': library or name, 'version': version or '', 'vendor': vendor, 'freeze': action == 'freeze'}, timeout=T_EDIT)['references']
    was = {r['name']: (r['version'], r['resolved']) for r in old}
    return eng._modified({'references': now, 'changed': [r['name'] for r in now if was.get(r['name']) != (r['version'], r['resolved'])]})
