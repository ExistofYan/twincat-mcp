"""Device descriptions: EtherCAT ESI (.xml) and CANopen EDS/DCF. Parsing only; whatever a file does not say stays unknown."""
import re
import common as c
from lib import tcobj

L = tcobj.local
SIGNED = {'SINT': 8, 'INT': 16, 'DINT': 32, 'LINT': 64, 'INT24': 24, 'INT40': 40}
UNSIGNED = {'USINT': 8, 'UINT': 16, 'UDINT': 32, 'ULINT': 64, 'BYTE': 8, 'WORD': 16, 'DWORD': 32, 'BOOL': 1, 'BIT': 1}
# CiA 402 objects that decide what a drive can do
DRIVE = {0x603F: ('故障码', 'in'), 0x6040: ('控制字', 'out'), 0x6041: ('状态字', 'in'), 0x6060: ('模式请求', 'out'), 0x6061: ('模式显示', 'in'), 0x6064: ('实际位置', 'in'), 0x606C: ('实际速度', 'in'), 0x6071: ('目标转矩', 'out'),
         0x6077: ('实际转矩', 'in'), 0x607A: ('目标位置', 'out'), 0x607F: ('最大速度', 'out'), 0x6080: ('最大电机转速', 'out'), 0x60FF: ('目标速度', 'out'), 0x60F4: ('跟随误差', 'in'), 0x60FD: ('数字输入', 'in'), 0x60B1: ('速度前馈', 'out'),
         0x60B2: ('转矩前馈', 'out'), 0x6072: ('最大转矩', 'out'), 0x60E0: ('正向转矩限制', 'out'), 0x60E1: ('反向转矩限制', 'out'), 0x6075: ('电机额定电流', None), 0x6076: ('电机额定转矩', None), 0x6078: ('实际电流', 'in'),
         0x608F: ('编码器分辨率', None), 0x6091: ('减速比', None), 0x6092: ('进给常数', None), 0x6502: ('支持的模式', None)}
NEED = {'CSP': (0x607A, 0x6064), 'CSV': (0x60FF, 0x606C), 'CST': (0x6071, 0x6077)}
LIMIT = (0x607F, 0x6080)
MODE_BIT = {'CSP': 7, 'CSV': 8, 'CST': 9}


def num(s):
    """#x1A00, 0x1A00, 26 -> int; None when it is not a number."""
    s = (s or '').strip()
    m = re.fullmatch(r'(?:#x|0x)([0-9A-Fa-f]+)|(-?\d+)', s)
    return None if not m else int(m[1], 16) if m[1] else int(m[2])


def kids(e, name):
    return [x for x in e if L(x.tag) == name]


def kid(e, *names):
    for n in names:
        e = next((x for x in e if L(x.tag) == n), None) if e is not None else None
    return e


def txt(e, *names):
    e = kid(e, *names)
    return (e.text or '').strip() if e is not None else ''


def label(e, name='Name'):
    r = kids(e, name)
    r = next((x for x in r if x.get('LcId') == '1033'), r[0] if r else None)
    return (r.text or '').strip() if r is not None else ''


def pdo(e):
    bit, rows = 0, []
    for x in kids(e, 'Entry'):
        i, n = num(txt(x, 'Index')) or 0, num(txt(x, 'BitLen')) or 0
        sub = num(txt(x, 'SubIndex')) or 0
        t = txt(x, 'DataType')
        r = {'object': f'{i:04X}:{sub:02X}' if i else None, 'name': label(x), 'type': t or None, 'bit_offset': bit, 'bits': n}
        if not i:
            r['padding'] = True
        want = SIGNED.get(t.upper()) or UNSIGNED.get(t.upper())
        if i and want and want != n:
            r['problem'] = f'类型 {t} 应为 {want} 位，文件写的是 {n} 位'
        bit += n
        rows.append(r)
    return {'index': f'{num(txt(e, "Index")) or 0:04X}', 'name': label(e), 'sync_manager': num(e.get('Sm')), 'fixed': e.get('Fixed') in ('1', 'true'), 'mandatory': e.get('Mandatory') in ('1', 'true'),
            'exclude': [f'{num((x.text or "").strip()) or 0:04X}' for x in kids(e, 'Exclude')], 'bits': bit, 'entries': rows}


def objects(dev):
    """The object dictionary of a device, as far as the ESI contains one."""
    out = []
    for prof in kids(dev, 'Profile'):
        d = kid(prof, 'Dictionary', 'Objects')
        for o in kids(d, 'Object') if d is not None else ():
            i = num(txt(o, 'Index'))
            if i is None:
                continue
            fl = kid(o, 'Flags')
            out.append({'index': i, 'name': label(o), 'type': txt(o, 'Type'), 'bits': num(txt(o, 'BitSize')), 'default': txt(o, 'Info', 'DefaultData') or txt(o, 'Info', 'DefaultValue') or None,
                        'access': txt(fl, 'Access') if fl is not None else '', 'pdo_mapping': (txt(fl, 'PdoMapping') if fl is not None else '') or None, 'subs': len([s for s in o.iter() if L(s.tag) == 'SubItem'])})
    return out


def read(text, name):
    root = tcobj.tree(text)
    if L(root.tag) != 'EtherCATInfo':
        raise c.ToolError('PARSE_ERROR', '不是 EtherCAT 设备描述（ESI）：' + name, 'ESI 的根元素是 EtherCATInfo；CANopen 设备用 .eds，PROFINET 用 fieldbus_catalog')
    ven = kid(root, 'Vendor')
    vendor = {'id': num(txt(ven, 'Id')) if ven is not None else None, 'name': label(ven) if ven is not None else ''}
    devs = kid(root, 'Descriptions', 'Devices')
    out = []
    for d in kids(devs, 'Device') if devs is not None else ():
        t = kid(d, 'Type')
        mb = kid(d, 'Mailbox')
        coe = kid(mb, 'CoE') if mb is not None else None
        out.append({'type': (t.text or '').strip() if t is not None else '', 'product': num(t.get('ProductCode')) if t is not None else None, 'revision': num(t.get('RevisionNo')) if t is not None else None, 'name': label(d), 'element': d,
                    'mailbox': [L(x.tag) for x in mb if x.tag is not None] if mb is not None else [], 'coe': {k: coe.get(k) in ('1', 'true') for k in ('SdoInfo', 'PdoAssign', 'PdoConfig', 'CompleteAccess')} if coe is not None else None,
                    'dc': [{'name': txt(m, 'Name'), 'about': txt(m, 'Desc'), 'assign_activate': txt(m, 'AssignActivate')} for m in (kids(kid(d, 'Dc'), 'OpMode') if kid(d, 'Dc') is not None else ())]})
    return vendor, out


def detail(d):
    e = d['element']
    rx, tx = [pdo(x) for x in kids(e, 'RxPdo')], [pdo(x) for x in kids(e, 'TxPdo')]
    return rx, tx, objects(e)


def support(rx, tx, objs):
    """Which of CSP, CSV, CST the description supports, with the evidence. The file is no proof of what the firmware does."""
    where = {}
    for side, ps in (('RxPDO', rx), ('TxPDO', tx)):
        for p in ps:
            for x in p['entries']:
                if x['object']:
                    i = int(x['object'][:4], 16)
                    where.setdefault(i, []).append({'pdo': side + ' ' + p['index'], 'default_assigned': p['sync_manager'] is not None, 'type': x['type'], 'bits': x['bits'], 'bit_offset': x['bit_offset']})
    dic = {o['index']: o for o in objs}
    rows = [{'object': f'{i:04X}', 'meaning': n, 'pdo': where.get(i, []), 'in_dictionary': i in dic if dic else None, **({'access': dic[i]['access'], 'mappable': dic[i]['pdo_mapping']} if i in dic else {})}
            for i, (n, _) in DRIVE.items() if i in where or i in dic]
    raw = dic.get(0x6502, {}).get('default')
    mask = None
    if raw:
        m = re.fullmatch(r'(?:[0-9A-Fa-f]{2}){1,4}', raw)
        mask = int.from_bytes(bytes.fromhex(raw), 'little') if m else num(raw)
    modes = {}
    for m, need in NEED.items():
        miss = [f'{x:04X} {DRIVE[x][0]}' for x in need if x not in where]
        modes[m] = {'pdo_ready': not miss, 'missing_in_pdo': miss, 'declared_in_6502': None if not mask else bool(mask >> MODE_BIT[m] & 1)}
        if m == 'CST':
            modes[m]['speed_limit_mapped'] = any(x in where for x in LIMIT)
    return {'objects': rows, 'modes': modes, 'mode_switch': {'request_6060_in_pdo': 0x6060 in where, 'display_6061_in_pdo': 0x6061 in where,
            'verdict': '可以在运行中请求并读回模式（仍要看手册是否允许使能中切换）' if 0x6060 in where and 0x6061 in where else '过程数据里没有 ' + '、'.join(f'0x{x:04X}' for x in (0x6060, 0x6061) if x not in where) + '：不能只靠过程数据切换并确认模式'},
            'evidence': '只来自设备描述文件；固件实际行为、额定值和单位要用厂商手册核对'}


def flat(rx, tx):
    return {(s, p['index'], x['object'], x['name']): (x['bit_offset'], x['bits'], x['type'], p['sync_manager']) for s, ps in (('RxPDO', rx), ('TxPDO', tx)) for p in ps for x in p['entries'] if x['object']}


def compare(a, b):
    """Differences of the process data between two descriptions: (what changes, what moves)."""
    fa, fb = flat(*a[:2]), flat(*b[:2])
    name = lambda k: f'{k[0]} {k[1]} {k[2]} {k[3]}'
    moved = [{'entry': name(k), 'before': {'bit_offset': fa[k][0], 'bits': fa[k][1], 'type': fa[k][2], 'sync_manager': fa[k][3]}, 'after': {'bit_offset': fb[k][0], 'bits': fb[k][1], 'type': fb[k][2], 'sync_manager': fb[k][3]}} for k in fa if k in fb and fa[k] != fb[k]]
    return {'removed': [name(k) for k in fa if k not in fb], 'added': [name(k) for k in fb if k not in fa], 'changed': moved, 'unchanged': sum(1 for k in fa if fb.get(k) == fa[k])}


# ------------------------------------------------------------------ CANopen EDS / DCF
CO = {1: ('BOOL', 1), 2: ('SINT', 8), 3: ('INT', 16), 4: ('DINT', 32), 5: ('USINT', 8), 6: ('UINT', 16), 7: ('UDINT', 32), 8: ('REAL', 32), 9: ('STRING', None), 10: ('OCTET_STRING', None), 0x10: ('INT24', 24), 0x11: ('LREAL', 64),
      0x15: ('LINT', 64), 0x16: ('UINT24', 24), 0x1B: ('ULINT', 64)}


def ini(text):
    out, cur = {}, None
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s[0] == ';':
            continue
        m = re.fullmatch(r'\[([^\]]+)\]', s)
        if m:
            key = m[1].strip().upper()
            if key in out:
                out.setdefault('_DUPLICATE', []).append({'section': m[1], 'line': i})
            cur = out.setdefault(key, {})
        elif '=' in s and cur is not None:
            k, v = s.split('=', 1)
            cur[k.strip().upper()] = v.strip()
    return out


def value(s, node=None):
    """'$NODEID+0x180' -> int, or None without a node number."""
    s = (s or '').strip()
    if not s:
        return None
    m = re.fullmatch(r'(?i)\$NODEID\s*\+\s*(\w+)|(\w+)\s*\+\s*\$NODEID', s)
    if m:
        v = num(m[1] or m[2])
        return None if node is None or v is None else v + node
    return num(s)


def eds(text, node=None):
    d = ini(text)
    if 'DEVICEINFO' not in d or not any(re.fullmatch(r'[0-9A-F]{4}', k) for k in d):
        raise c.ToolError('PARSE_ERROR', '不是 CANopen 的 EDS/DCF：缺少 [DeviceInfo] 或对象字典')
    if node is None and 'DEVICECOMISSIONING' in d:
        node = num(d['DEVICECOMISSIONING'].get('NODEID'))
    objs, bad = {}, []
    for k, v in d.items():
        m = re.fullmatch(r'([0-9A-F]{4})(?:SUB([0-9A-F]{1,2}))?', k)
        if not m or not isinstance(v, dict):
            continue
        dt = num(v.get('DATATYPE'))
        name, bits = CO.get(dt, (None, None))
        wrap = lambda x: x - (1 << bits) if x is not None and name in ('SINT', 'INT', 'INT24', 'DINT', 'LINT') and 1 << bits - 1 <= x < 1 << bits else x      # 0xFFFF of an INT is -1
        low, high = wrap(value(v.get('LOWLIMIT'), node)), wrap(value(v.get('HIGHLIMIT'), node))
        raw = v.get('PARAMETERVALUE') or v.get('DEFAULTVALUE')
        o = {'object': f'{m[1]}:{int(m[2] or "0", 16):02X}' if m[2] else m[1], 'name': v.get('PARAMETERNAME', ''), 'type': CO.get(dt, (f'0x{dt:04X}' if dt else None, None))[0], 'bits': CO.get(dt, (None, None))[1], 'access': v.get('ACCESSTYPE', '').lower() or None,
             'pdo': v.get('PDOMAPPING') == '1' or None, 'default': raw or None, 'value': wrap(value(raw, node))}
        if low is not None:
            o['low'] = low
        if high is not None:
            o['high'] = high
        if low is not None and high is not None and low > high:
            bad.append({'object': o['object'], 'problem': f'下限 {low} 大于上限 {high}'})
        elif None not in (low, high, o['value']) and not low <= o['value'] <= high:
            bad.append({'object': o['object'], 'problem': f'默认值 {o["value"]} 不在 {low}～{high} 内'})
        objs[k] = o
    return d, objs, bad, node


def co_pdos(objs, node):
    """Mapping of the PDOs, from 0x1400/0x1600 and 0x1800/0x1A00."""
    out, bad = [], []
    for side, com, mp in (('RPDO', 0x1400, 0x1600), ('TPDO', 0x1800, 0x1A00)):
        for i in range(512):
            m0 = objs.get(f'{mp + i:04X}SUB0')
            if m0 is None:
                continue
            cob, bit, rows = objs.get(f'{com + i:04X}SUB1', {}).get('value'), 0, []
            for s in range(1, (m0['value'] or 0) + 1):
                v = objs.get(f'{mp + i:04X}SUB{s:X}', {}).get('value')
                if v is None:
                    bad.append({'pdo': f'{side}{i + 1}', 'problem': f'第 {s} 项没有映射值'})
                    continue
                idx, sub, n = v >> 16, v >> 8 & 0xFF, v & 0xFF
                o = objs.get(f'{idx:04X}SUB{sub:X}') or objs.get(f'{idx:04X}')
                rows.append({'object': f'{idx:04X}:{sub:02X}', 'name': o['name'] if o else None, 'bit_offset': bit, 'bits': n})
                if o is None and idx > 7:
                    bad.append({'pdo': f'{side}{i + 1}', 'problem': f'映射了字典里没有的对象 {idx:04X}:{sub:02X}'})
                elif o and o['bits'] and o['bits'] != n:
                    bad.append({'pdo': f'{side}{i + 1}', 'problem': f'{idx:04X}:{sub:02X} 映射 {n} 位，对象是 {o["bits"]} 位'})
                bit += n
            if bit > 64:
                bad.append({'pdo': f'{side}{i + 1}', 'problem': f'共 {bit} 位，超过 CAN 报文的 64 位'})
            out.append({'pdo': f'{side}{i + 1}', 'cob_id': None if cob is None else f'0x{cob & 0x1FFFFFFF:X}', 'enabled': None if cob is None else not cob >> 31 & 1, 'bits': bit, 'entries': rows})
    ids = {}
    for p in out:
        if p['cob_id'] and p['enabled']:
            ids.setdefault(p['cob_id'], []).append(p['pdo'])
    bad += [{'pdo': '、'.join(v), 'problem': f'使用了同一个 COB-ID {k}'} for k, v in ids.items() if len(v) > 1]
    return out, bad
