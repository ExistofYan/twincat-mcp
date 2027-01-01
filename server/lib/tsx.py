"""Reading of TwinCAT configuration files: axes, EtherCAT slaves, modules, TwinSAFE, graphical code. Never writes."""
import re
import common as c
from lib import chart, fs, tcobj

L = tcobj.local


def text(e, name, default=''):
    x = next((k for k in e if L(k.tag) == name), None) if e is not None else None
    return (x.text or '').strip() if x is not None and x.text else default


def child(e, *names):
    for n in names:
        e = next((k for k in e if L(k.tag) == n), None) if e is not None else None
    return e


def hexint(s):
    s = str(s or '0')
    try:
        return int(s[2:], 16) if s.startswith('#x') else int(float(s))
    except ValueError:
        return 0


def num(s):
    try:
        v = float(s)
        return int(v) if v == int(v) and abs(v) < 1e15 else v
    except (TypeError, ValueError):
        return s


class Config:
    """A .tsproj (or .sln/.xti) with its split-off .xti files put back in place."""

    def __init__(self, rel):
        from tools.analysis import _tsproj
        self.rel = _tsproj(rel)
        self.root = tcobj.tree(fs.load(self.rel)[0])
        self.missing = []
        self._xti = None
        self._expand(self.root, 0)

    def _files(self):
        if self._xti is None:
            self._xti = {}
            base = fs.resolve(self.rel)[1].parent / '_Config'
            if base.is_dir():
                for p in base.rglob('*.xti'):
                    if not fs.linked(p) and len(self._xti) < 2000:
                        self._xti.setdefault(p.name.lower(), []).append(p)
        return self._xti

    def _expand(self, node, depth):
        for e in list(node):
            f = e.get('File')
            if f and f.lower().endswith('.xti') and depth < 40:
                hits = self._files().get(re.split(r'[\\/]', f)[-1].lower(), [])
                top = None
                for p in hits:
                    try:
                        r = tcobj.tree(fs.load(fs.rel_of(p))[0])
                    except c.ToolError:
                        continue
                    top = next((x for x in r.iter() if L(x.tag) == L(e.tag) and x is not r), None)
                    if top is not None:
                        break
                if top is None:
                    self.missing.append(f)
                else:
                    for k, v in top.attrib.items():
                        e.set(k, v)
                    if e.get('Id') is None and top.get('Id'):
                        e.set('Id', top.get('Id'))
                    for x in list(top):
                        e.append(x)
            self._expand(e, depth + 1)

    def links(self):
        """[(owner a, var a, owner b, var b)] with full tree paths where the file has them."""
        out = []
        for a in self.root.iter():
            if L(a.tag) != 'OwnerA':
                continue
            for b in a:
                if L(b.tag) == 'OwnerB':
                    out += [(a.get('Name') or '', k.get('VarA') or '', b.get('Name') or '', k.get('VarB') or '') for k in b if L(k.tag) == 'Link']
        return out


# ------------------------------------------------------------------ NC axes
AXIS_TYPES = {'1': '连续轴（伺服）', '2': '高低速轴', '3': '步进轴', '5': '编码器轴'}
AXIS_FIELDS = (                         # element, attribute, name, unit
    ('AxisPara/Velo', 'Maximum', 'max_velocity', 'u/s'), ('AxisPara/Velo', 'Fast', 'fast_velocity', 'u/s'),
    ('AxisPara/Velo', 'SlowManual', 'jog_slow', 'u/s'), ('AxisPara/Velo', 'FastManual', 'jog_fast', 'u/s'),
    ('AxisPara/Velo', 'RefSearch', 'homing_towards_cam', 'u/s'), ('AxisPara/Velo', 'RefSync', 'homing_off_cam', 'u/s'),
    ('AxisPara/Dynamic', 'Acceleration', 'acceleration', 'u/s²'), ('AxisPara/Dynamic', 'Deceleration', 'deceleration', 'u/s²'),
    ('AxisPara/Dynamic', 'Jerk', 'jerk', 'u/s³'), ('AxisPara/Dynamic', 'AccelerationMaximum', 'max_acceleration', 'u/s²'),
    ('AxisPara/Dynamic', 'DecelerationMaximum', 'max_deceleration', 'u/s²'),
    ('AxisPara/PosDiffControl', 'Enable', 'following_error_monitoring', ''), ('AxisPara/PosDiffControl', 'Range', 'following_error_limit', 'u'),
    ('Controller/CtrPara/PosDiffControl', 'Enable', 'following_error_monitoring', ''), ('Controller/CtrPara/PosDiffControl', 'Range', 'following_error_limit', 'u'),
    ('AxisPara/PositionAreaControl', 'Enable', 'position_range_monitoring', ''), ('AxisPara/TargetPosControl', 'Enable', 'target_position_monitoring', ''),
    ('AxisPara/TargetPosControl', 'Range', 'target_position_window', 'u'), ('AxisPara/General', 'UnitName', 'unit', ''),
    ('Encoder/EncPara', 'ScaleFactorNumerator', 'scale_numerator', 'u'), ('Encoder/EncPara', 'ScaleFactorDenominator', 'scale_denominator', 'INC'),
    ('Encoder/EncPara', 'ModuloFactor', 'modulo', 'u'), ('Encoder/EncPara', 'Inverse', 'encoder_inverted', ''), ('Encoder/EncPara', 'Offset', 'encoder_offset', 'u'),
    ('Encoder/EncPara', 'ReferenceSystem', 'reference_system', ''),
    ('Encoder/EncPara/SoftEndMinControl', 'Enable', 'soft_limit_min_on', ''), ('Encoder/EncPara/SoftEndMinControl', 'Range', 'soft_limit_min', 'u'),
    ('Encoder/EncPara/SoftEndMaxControl', 'Enable', 'soft_limit_max_on', ''), ('Encoder/EncPara/SoftEndMaxControl', 'Range', 'soft_limit_max', 'u'),
    ('Drive/DrvPara', 'Inverse', 'drive_inverted', ''), ('Drive/DrvPara/Analog', 'VeloReferenz', 'reference_velocity', 'u/s'),
)


def axes(cfg):
    links = cfg.links()
    out = []
    for nc in cfg.root.iter():
        if L(nc.tag) != 'NC':
            continue
        task = child(nc, 'SafTask')
        tname = text(task, 'Name', 'NC-Task')
        for a in nc:
            if L(a.tag) != 'Axis':
                continue
            name = text(a, 'Name') or re.sub(r'\.xti$', '', a.get('File') or '')
            enc, drv = child(a, 'Encoder'), child(a, 'Drive')
            d = {'name': name, 'id': a.get('Id'), 'type': AXIS_TYPES.get(a.get('AxisType'), a.get('AxisType')), 'path': f'TINC^{tname}^Axes^{name}',
                 'disabled': a.get('Disabled') == 'true', 'encoder_type': enc.get('EncType') if enc is not None else None,
                 'drive_type': drv.get('DrvType') if drv is not None else None}
            if a.get('SimulationMode') == 'true':
                d['simulation'] = True
            p = {}
            for path, attr, key, unit in AXIS_FIELDS:
                e = child(a, *path.split('/'))
                if e is not None and e.get(attr) is not None:
                    v = e.get(attr)
                    p[key] = v == 'true' if v in ('true', 'false') else num(v)
            d['set_values'] = p
            me = [x for x in links if name and any(re.search(rf'(?:^|\^){re.escape(name)}(?:\^|$)', o) and 'TINC' in o for o in (x[0], x[2]))]
            io, plc = [], []
            for oa, va, ob, vb in me:
                mine = 'TINC' in oa and re.search(rf'(?:^|\^){re.escape(name)}(?:\^|$)', oa)
                other, var, own = (ob, vb, va) if mine else (oa, va, vb)
                (io if other.startswith('TIID') else plc).append({'axis': own, 'to': (other + '^' + var).strip('^')})
            lt = [x.get('ObjectId') or (x.text or '').strip() for x in a.iter() if L(x.tag) == 'LinkedTo']
            d['io_links'], d['plc_links'] = io[:12], plc[:6]
            if lt:
                d['linked_objects'] = lt[:4]
            out.append(d)
    return out


def nc_tasks(cfg):
    out = []
    for nc in cfg.root.iter():
        if L(nc.tag) == 'NC':
            for t in nc:
                if L(t.tag) in ('SafTask', 'SvbTask'):
                    out.append({'name': text(t, 'Name'), 'cycle_ms': int(t.get('CycleTime') or 0) / 10000, 'priority': num(t.get('Priority')), 'ams_port': num(t.get('AmsPort'))})
    return out


def _channel(path):
    """The box, and the channel of a multi-axis drive: the PDO name or the end number of the variable without what it carries."""
    parts = path.split('^')
    box = '^'.join(parts[:-2]) if len(parts) > 3 else '^'.join(parts[:-1])
    m = re.search(r'(?i)\b(?:ch(?:annel)?\.?\s*|axis\s*|drive\s*channel\s*)(\d+)', ' '.join(parts[-2:]))
    return box + (f' 通道 {m[1]}' if m else '')


def two_writers(rows):
    """[(target, [sources])]: outputs of a device that more than one variable of the PLC or the NC writes. rows: (owner a, variable a, owner b, variable b)."""
    got = {}
    for oa, va, ob, vb in rows:
        for (o, v), (so, sv) in (((oa, va), (ob, vb)), ((ob, vb), (oa, va))):
            if o.upper().startswith('TIID') and so.upper().startswith(('TIPC', 'TINC')) and re.search(r'(?:^|\^)(?:\w+ )?Outputs\^', sv, re.I):
                got.setdefault(o + '^' + v, []).append(so + '^' + sv)
    return [(k, list(dict.fromkeys(v))) for k, v in got.items() if len(set(v)) > 1]


def axis_findings(axs, tasks):
    out, used = [], {}
    add = lambda level, a, msg: out.append({'level': level, 'axis': a['name'] if a else None, 'message': msg})
    seen = {}
    for a in axs:
        p = a['set_values']
        if a['id'] in seen and a['id'] is not None:
            add('error', a, f'轴 Id {a["id"]} 与 {seen[a["id"]]} 重复')
        seen[a['id']] = a['name']
        if a['disabled']:
            add('info', a, '轴已禁用')
            continue
        if a.get('simulation'):
            add('info', a, '轴处于仿真模式，不会驱动实际硬件')
        if not a['io_links'] and not a.get('linked_objects'):
            add('info', a, '没有找到与驱动器或编码器的链接（虚拟轴正常；实际轴需要在 Settings 里链接 I/O）')
        if not a['plc_links']:
            add('warning', a, '没有与 PLC 的 AXIS_REF 链接，功能块无法控制该轴')
        side = {w for x in a['plc_links'] for w in ('ToPlc', 'FromPlc') if w.lower() in x['axis'].lower()}
        if len(side) == 1:
            add('error', a, f'与 PLC 只链接了一个方向：缺少 {"FromPlc（PLC 的 PlcToNc → NC 输入）" if "ToPlc" in side else "ToPlc（NC 输出 → PLC 的 NcToPlc）"}')
        ends = {k: {_channel(x['to']) for x in a['io_links'] if re.search(rf'(?:^|\^){k}\w*\^', x['axis'], re.I)} for k in ('Enc', 'Drive')}
        if ends['Enc'] and ends['Drive'] and not ends['Enc'] & ends['Drive']:
            add('warning', a, f'编码器和驱动器接在不同的设备或通道上：编码器 {"、".join(sorted(ends["Enc"]))}；驱动器 {"、".join(sorted(ends["Drive"]))}。外部编码器属于正常情况，否则是接错了相邻的电机')
        for x in a['io_links']:
            if used.setdefault(x['to'], a['name']) != a['name'] and re.search(r'(?:^|\^)Outputs\^|^Outputs|\^Out', x['axis'], re.I):
                add('error', a, f'{x["to"]} 已由轴 {used[x["to"]]} 输出，两根轴控制同一个通道')
                break
        if 'scale_numerator' not in p and a['io_links']:
            add('warning', a, '编码器标度没有设置过（仍为默认值），位置和速度单位可能不对')
        m = p.get('max_velocity')
        if m is not None:
            for k, t in (('jog_fast', '快速点动速度'), ('jog_slow', '慢速点动速度'), ('homing_towards_cam', '回零速度'), ('fast_velocity', '快速速度')):
                if isinstance(p.get(k), (int, float)) and p[k] > m:
                    add('warning', a, f'{t} {p[k]:g} 大于最大速度 {m:g}')
            r = p.get('reference_velocity')
            if isinstance(r, (int, float)) and r and m > r:
                add('warning', a, f'最大速度 {m:g} 大于参考速度 {r:g}')
        for k, x, t in (('acceleration', 'max_acceleration', '加速度'), ('deceleration', 'max_deceleration', '减速度')):
            if isinstance(p.get(k), (int, float)) and isinstance(p.get(x), (int, float)) and p[k] > p[x]:
                add('warning', a, f'默认{t} {p[k]:g} 大于最大{t} {p[x]:g}')
        if p.get('following_error_monitoring') is False:
            add('warning', a, '跟随误差监视已关闭')
        lo, hi = p.get('soft_limit_min'), p.get('soft_limit_max')
        if p.get('soft_limit_min_on') and p.get('soft_limit_max_on'):
            if isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and lo >= hi:
                add('error', a, f'软限位下限 {lo:g} 不小于上限 {hi:g}')
        elif a['io_links'] and 'modulo' not in p:
            add('info', a, '软限位没有全部启用')
        if bool(p.get('encoder_inverted')) != bool(p.get('drive_inverted')):
            add('info', a, '编码器和驱动器只有一个取反，请确认方向一致')
    if axs and not tasks:
        add('error', None, '有轴但没有 NC 任务')
    return out


# ------------------------------------------------------------------ EtherCAT
def _guid_free(e):
    return (e.text or '').strip() if e is not None else ''


def sdo(h):
    """One CoE entry of the start-up list, or None for other mailbox data."""
    try:
        b = bytes.fromhex(h)
    except ValueError:
        return None
    if len(b) < 40 or int.from_bytes(b[2:4], 'little') != 3:
        return {'protocol': 'SoE', 'raw': h[:80]} if len(b) > 4 and b[2] == 5 else None
    size = int.from_bytes(b[4:8], 'little') - 8
    com = int.from_bytes(b[8:12], 'little')
    ccs, idx, sub = b[32], int.from_bytes(b[33:35], 'little'), b[35]
    data = b[40:40 + max(size, 0)]
    if size < 0 or ccs not in (0x20, 0x21, 0x30, 0x31):
        return None
    note = b[40 + size:40 + size + com].rstrip(b'\0')
    try:
        note = note.decode('utf-8')
    except UnicodeDecodeError:
        note = note.decode('gbk', 'replace')
    d = {'index': f'16#{idx:04X}:{sub:02X}', 'bytes': size, 'data': data[:16].hex(' ')}
    if ccs & 1:
        d['complete_access'] = True
    if size in (1, 2, 4):
        d['value'] = int.from_bytes(data, 'little')
    if note:
        d['comment'] = note[:120]
    return d


def boxes(cfg, pdo=True):
    links = cfg.links()
    out = []

    def linked(path):
        n = 0
        for oa, va, ob, vb in links:
            for o, v in ((oa, va), (ob, vb)):
                full = o + '^' + v
                if full.startswith(path + '^'):
                    n += 1
        return n

    def walk(node, path, dev, off):
        for b in node:
            if L(b.tag) != 'Box':
                continue
            nm = text(b, 'Name') or re.sub(r'\.xti$', '', b.get('File') or '')
            pth, dis = path + '^' + nm, off or b.get('Disabled') == 'true'
            e = child(b, 'EtherCAT')
            d = {'name': nm, 'path': pth, 'device': dev, 'disabled': dis}
            if e is not None:
                d.update(type=e.get('Type'), vendor=hexint(e.get('VendorId')), product=f'16#{hexint(e.get("ProductCode")):08X}', revision=f'16#{hexint(e.get("RevisionNo")):08X}')
                pdos, startup = [], []
                for x in e:
                    t = L(x.tag)
                    if t == 'Pdo':
                        ent = [{'name': k.get('Name') or '', 'index': f'{hexint(k.get("Index")):04X}:{hexint(k.get("Sub")):02X}', 'type': text(k, 'Type')} for k in x if L(k.tag) == 'Entry']
                        pdos.append({'name': x.get('Name'), 'index': f'16#{hexint(x.get("Index")):04X}', 'direction': {'2': 'output', '3': 'input'}.get(x.get('SyncMan')) or ('output' if x.get('InOut') == '1' else 'input'),
                                     'active': x.get('SyncMan') is not None, 'entries': [k for k in ent if k['name']]})
                    elif t == 'MBoxUserCmdData' and x.text:
                        s = sdo(x.text.strip())
                        if s:
                            startup.append(s)
                    elif t == 'DcMode' and x.text and 'dc_mode' not in d:
                        try:
                            raw = bytes.fromhex(x.text.strip())
                            d['dc_mode'] = raw[:16].split(b'\0')[0].decode('latin-1')
                        except ValueError:
                            pass
                active = [k for k in pdos if k['active']]
                d.update(pdo_count=len(pdos), active_pdos=[k['name'] for k in active], startup_list=startup)
                if pdo:
                    d['pdos'] = active
                if pdo == 'all':
                    d['idle_pdos'] = [k for k in pdos if not k['active']]
                d['links'] = linked(pth)
            out.append(d)
            walk(b, pth, dev, dis)

    devs = []
    for io in cfg.root.iter():
        for d in io:
            if L(d.tag) == 'Device':
                nm = text(d, 'Name') or re.sub(r'\.xti$', '', d.get('File') or '') or d.get('RemoteName') or ''
                devs.append({'name': nm, 'dev_type': d.get('DevType'), 'disabled': d.get('Disabled') == 'true', 'netid': d.get('AmsNetId')})
                walk(d, 'TIID^' + nm, nm, d.get('Disabled') == 'true')
    return devs, out


# ------------------------------------------------------------------ TwinSAFE (read only)
def safety(rel):
    """Inventory of one .splcproj. No logic is judged; this is a listing."""
    root = tcobj.tree(fs.load(rel)[0])
    out = {'file': rel, 'name': next((x.text for x in root.iter() if L(x.tag) == 'IntProjName'), None) or rel.rsplit('/', 1)[-1][:-9],
           'version': next((x.text for x in root.iter() if L(x.tag) == 'SPlcProjVersion'), None),
           'target': next((x.text for x in root.iter() if L(x.tag) == 'TargetSystem'), None), 'groups': [], 'alias_devices': [], 'unreadable': []}
    inc = [x.get('Include') for x in root.iter() if x.get('Include') and L(x.tag) in ('None', 'Compile', 'Content')]
    for i in inc:
        low = i.lower()
        if not low.endswith(('.sal', '.sds', 'targetsystemconfig.xml')):
            continue
        try:
            r = tcobj.tree(fs.load(fs.join(rel, i))[0])
        except c.ToolError as e:
            out['unreadable'].append({'file': i, 'problem': e.error})
            continue
        if low.endswith('targetsystemconfig.xml'):
            g = lambda k: next(((x.text or '').strip() for x in r.iter() if L(x.tag) == k), '')
            out['target_system'] = {'type': g('TargetSystemType'), 'external_device': g('IsExternalDevice'), 'serial': g('SerialNumber'),
                                    'project_crc': g('ProjectCRC'), 'fsoe_address': g('FSOEAddress')}
        elif low.endswith('.sal'):
            nets, fbs = [], []
            for x in r.iter():
                t = L(x.tag)
                if t == 'Network':
                    nets.append(x.get('networkName') or x.get('name'))
                    for h in x.iter():
                        if L(h.tag) == 'networkHasFunctionBlocks':
                            for b in h:
                                kind = L(b.tag)
                                fbs.append({'name': b.get('instanceName') or b.get('name'), 'type': b.get('functionName') or kind, 'network': nets[-1],
                                            'inputs': [{'name': p.get('name'), 'contact': [p[k] for k in ('deactivate1', 'deactivate2') if p.get(k)]}
                                                       for p in (q.attrib for q in b.iter() if L(q.tag) == 'inPort') if p.get('deactivate1')],
                                            'parameters': {p.get('name'): num(p.get('timing') or p.get('value')) for p in b.iter() if L(p.tag) == 'parameterPort' and p.get('name')}})
            out['groups'].append({'file': i, 'crc': r.get('Crc'), 'networks': nets, 'function_blocks': fbs[:200],
                                  'variables': [x.get('name') for x in r.iter() if L(x.tag) == 'variable' and x.get('name')][:200]})
        else:
            g = lambda k: next(((x.text or '').strip() for x in r.iter() if L(x.tag) == k and x.text), None)
            io = [n for n in (text(x, 'Name') for x in r.iter() if L(x.tag) == 'IO') if n and not n.startswith('FSoE')]
            conn = any(L(x.tag) in ('FSoEAddress', 'ConnectionId', 'WatchdogTime') for x in r.iter())
            out['alias_devices'].append({'name': fs.join(rel, i).rsplit('/', 1)[-1][:-4], 'crc': r.get('Crc'), 'sds_id': g('SDSID'), 'linking': g('LinkingMode'), 'io': io,
                                         **({k2: g(k1) for k1, k2 in (('FSoEAddress', 'fsoe_address'), ('ConnectionId', 'connection_id'), ('WatchdogTime', 'watchdog_ms')) if g(k1)} if conn else {})})
    return out


# ------------------------------------------------------------------ ladder and function block diagrams as text
_OP = {'AND': ' AND ', 'OR': ' OR ', 'XOR': ' XOR ', 'ADD': ' + ', 'SUB': ' - ', 'MUL': ' * ', 'DIV': ' / ', 'EQ': ' = ', 'NE': ' <> ', 'GT': ' > ', 'GE': ' >= ',
       'LT': ' < ', 'LE': ' <= ', 'MOD': ' MOD '}


class _Net:
    def __init__(self):
        self.pre, self.demux, self.n = [], {}, 0

    def f(self, o):
        return {k.get('n'): k for k in o}

    def s(self, e):
        return (e.text or '').strip('"') if e is not None and e.tag == 'v' else ''

    def flags(self, d):
        x = d.get('Flags')
        v = x.find("v[@n='Flags']") if x is not None else None
        return int(v.text) if v is not None and v.text else 0

    def operand(self, o):
        d = self.f(o)
        t = self.s(d.get('Operand')) or '???'
        fl = self.flags(d)
        if fl & 16: t = f'R_EDGE({t})'
        if fl & 32: t = f'F_EDGE({t})'
        if fl & 1 and self.s(d.get('LValue')) != 'true': t = 'NOT ' + t
        return t

    def items(self, e):
        out = []
        for x in (e if e is not None else ()):
            out.append((x, x.get('t') or e.get('cet')) if x.tag == 'o' else (None, None))
        return out

    def expr(self, o, t):
        if o is None or o.tag == 'n':
            return None
        t = o.get('t') or t
        d = self.f(o)
        if t == 'BoxTreeOperand':
            return self.operand(d['Operand'])
        if t == 'BoxTreeTerminator':
            return self.expr(d.get('Input'), None)
        if t == 'BoxTreeDemux':
            k = self.s(d.get('VarId'))
            if k not in self.demux:
                self.demux[k] = f'_n{len(self.demux) + 1}'
                e = self.expr(d.get('Input'), None)
                if e is not None:
                    self.pre.append(f'{self.demux[k]} := {e};')
            return self.demux[k]
        if t == 'BoxTreeParallel':
            trees = [self.expr(x, y) for x, y in self.items(d.get('Trees'))]
            base = self.expr(d.get('Input'), None)
            p = '(' + ' OR '.join(x for x in trees if x) + ')'
            return f'{base} AND {p}' if base else p
        if t == 'BoxTreeBox':
            return self.box(d)
        if t == 'BoxTreeAssign':
            self.assign(d)
            return None
        return f'<{t}>'

    def outs(self, d):
        o = d.get('OutputItems')
        inner = self.f(o).get('OutputItems') if o is not None else None
        return [None if x is None else x for x, _ in self.items(inner)]

    def box(self, d):
        kind = self.s(d.get('BoxType'))
        ins = [self.expr(x, y) for x, y in self.items(d.get('InputItems'))]
        neg = [int(x.find("v[@n='Flags']").text or 0) for x, _ in self.items(d.get('InputFlags')) if x is not None] if d.get('InputFlags') is not None else []
        ins = [('NOT (' + v + ')' if i < len(neg) and neg[i] & 1 and v else v) for i, v in enumerate(ins)]
        names = [x.text or '' for x in (self.f(d['InputParam']).get('Names') if d.get('InputParam') is not None else None) or ()]
        onames = [x.text or '' for x in (self.f(d['OutputParam']).get('Names') if d.get('OutputParam') is not None else None) or ()]
        en = self.s(d.get('EN')) == 'true'
        inst = self.operand(d['Instance']) if d.get('Instance') is not None and self.s(self.f(d['Instance']).get('Operand')) else ''
        outs = [self.s(self.f(x).get('Operand')) if x is not None else '' for x in self.outs(d)]
        cond = None
        if en and ins:
            cond, ins = ins[0], ins[1:]
            names = names[1:] if len(names) > len(ins) else names
        if kind == 'EXECUTE' or d.get('STSnippet') is not None and d['STSnippet'].tag == 'v':
            code = self.s(d.get('STSnippet'))
            self.pre.append(f'IF {cond} THEN {code} END_IF' if cond else code)
            return cond
        if inst:
            args = [f'{names[i]}:={v}' if i < len(names) else v for i, v in enumerate(ins) if v not in (None, '???', '')]
            args += [f'{onames[i]}=>{v}' for i, v in enumerate(outs) if v and i < len(onames)]
            call = f'{inst}({", ".join(args)})  // {kind}'
            self.pre.append(f'IF {cond} THEN {inst}({", ".join(args)}); END_IF  // {kind}' if cond else call.replace(')  //', ');  //'))
            return cond if cond else f'{inst}.{onames[0]}' if onames else inst
        vals = [v or '???' for v in ins]
        if kind.upper() in _OP and len(vals) > 1:
            r = '(' + _OP[kind.upper()].join(vals) + ')'
        elif kind.upper() == 'MOVE' and len(vals) == 1:
            r = vals[0]
        else:
            r = f'{kind}({", ".join(vals)})'
        named = [v for v in outs if v]
        if named and (cond or kind.upper() == 'MOVE'):
            self.pre.append(f'IF {cond} THEN {named[0]} := {r}; END_IF' if cond else f'{named[0]} := {r};')
            return cond or named[0]
        if named:
            self.pre.append(f'{named[0]} := {r};')
        return r if not cond else cond

    def assign(self, d):
        v = self.expr(d.get('RValue'), None) or '???'
        for x in self.outs(d):
            if x is None:
                continue
            k = self.f(x)
            n, fl = self.s(k.get('Operand')) or '???', self.flags(k)
            if fl & 4:
                self.pre.append(f'IF {v} THEN JMP {n}; END_IF' if v != 'TRUE' else f'JMP {n};')
            elif fl & 8:
                self.pre.append(f'IF {v} THEN RETURN; END_IF')
            elif fl & 2:
                self.pre.append(f'IF {v} THEN {n} := {"FALSE" if fl & 1 else "TRUE"}; END_IF  // {"复位" if fl & 1 else "置位"}')
            else:
                self.pre.append(f'{n} := {"NOT (" + v + ")" if fl & 1 else v};')


def networks(xml):
    """[(object label, language, [networks])] of a TcPOU with ladder or function block diagrams."""
    root = tcobj.tree(xml)
    out = []

    def scan(node, label):
        for ch in node:
            t = L(ch.tag)
            if t in ('POU', 'Method', 'Action', 'Property', 'Get', 'Set', 'Transition'):
                scan(ch, (label + '.' if label else '') + (ch.get('Name') or t))
            elif t == 'Implementation':
                for lang in ch:
                    k = L(lang.tag)
                    if k == 'NWL':
                        nets = []
                        impl = next((o for o in lang.iter('o') if o.get('t') == 'NWLImplementationObject'), None)
                        lst = next((x for x in impl if x.get('n') == 'NetworkList'), ()) if impl is not None else ()
                        view = next((x.text for x in impl if x.get('n') == 'DefaultViewMode'), '') if impl is not None else ''
                        for i, o in enumerate(lst, 1):
                            w = _Net()
                            d = w.f(o)
                            for x, y in w.items(d.get('NetworkItems')):
                                e = w.expr(x, y)
                                if e and (y or x.get('t')) not in ('BoxTreeAssign',) and not w.pre:
                                    w.pre.append(e + ';')
                            nets.append({'n': i, 'title': w.s(d.get('Title')), 'comment': w.s(d.get('Comment')), 'label': w.s(d.get('Label')),
                                         'disabled': w.s(d.get('OutCommented')) == 'true', 'code': '\n'.join(w.pre)})
                        out.append((label, {'"Ld"': 'LD', '"Fbd"': 'FBD', '"Il"': 'IL'}.get(view or '', 'LD/FBD'), nets))
                    elif k != 'ST':
                        out.append((label, k, {'SFC': chart.sfc, 'CFC': chart.cfc}.get(k, lambda x: None)(lang)))
    scan(root, '')
    return out
