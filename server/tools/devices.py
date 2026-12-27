"""Device descriptions, error codes and recorded bus traffic. Everything here reads files; nothing talks to a bus."""
import math, re, struct
import common as c
from pathlib import Path
from lib import codes, esi, fs, tables, tsx
from tools import system

ESI = c.S('设备描述文件：projects/、workspace/ 或 @目录 中的 .xml；也可以只写本机 TwinCAT 设备描述文件夹里的文件名（io_catalog 返回的 file）')
HEX = c.S('如 16#0003、0x3、3', 20)


def _esi(file):
    name = file.replace('\\', '/')
    if '/' not in name and name.lower().endswith('.xml'):
        root = system.tc_root()
        p = root / 'Config' / 'Io' / 'EtherCAT' / name if root else None
        if p is not None and p.is_file() and not fs.linked(p):
            raw = p.read_bytes()
            return esi.read(tables.text(raw, name), name)
    raw, _ = tables.data(file, {'.xml'})
    return esi.read(tables.text(raw, file), file)


def _num(s, what):
    if s is None:
        return None
    try:
        return codes.number(s)[0]
    except ValueError:
        raise c.ToolError('INVALID_ARGS', f'{what} 不是数字：{s}')


def _pick(devs, device, product, revision, file):
    sel = [d for d in devs if (device is None or device.lower() in d['type'].lower() or device.lower() in d['name'].lower()) and (product is None or d['product'] == product) and (revision is None or d['revision'] == revision)]
    if not sel:
        raise c.ToolError('OBJECT_NOT_FOUND', '文件里没有这个设备或版本：' + file, '用不带 device 的调用列出全部', devices=[_id(d) for d in devs[:30]])
    return sorted(sel, key=lambda d: d['revision'] or 0)


def _id(d):
    return {'type': d['type'], 'name': d['name'], 'product': None if d['product'] is None else f'16#{d["product"]:08X}', 'revision': None if d['revision'] is None else f'16#{d["revision"]:08X}'}


@c.tool('esi_read', '读取 EtherCAT 设备描述文件（ESI .xml）：型号和版本、每个 PDO 的条目（对象、类型、位偏移、长度）、邮箱和同步模式、对象字典，并判断 CSP/CSV/CST 需要的对象是否能放进过程数据。给 compare_file 或 compare_revision 时比较两个版本的过程数据，'
        '说明哪些条目移位。给 project 和 box 时核对工程中这个从站启用的 PDO 与描述是否一致。只读。',
        ('file',), params={'file': ESI, 'device': c.S('型号或名称片段', 80), 'product': HEX, 'revision': HEX, 'compare_file': ESI, 'compare_revision': HEX,
                           'project': c.S('.sln 或 .tsproj：核对其中的从站'), 'box': c.S('从站名称', 120), 'limit': c.I('对象字典最多返回的条数，默认 60', 0, 2000)}, group='project')
def esi_read(file, device=None, product=None, revision=None, compare_file=None, compare_revision=None, project=None, box=None, limit=60):
    vendor, devs = _esi(file)
    pc, rv = _num(product, 'product'), _num(revision, 'revision')
    if project and not box:
        raise c.ToolError('INVALID_ARGS', 'project 需要和 box 一起给')
    used = None
    if project:
        used = system._pick(tsx.boxes(tsx.Config(project), pdo=True)[1], box)[0]
        if not used.get('product'):
            raise c.ToolError('INVALID_ARGS', '不是 EtherCAT 从站：' + used['name'])
        pc = pc if pc is not None else _num(used['product'], 'product')
    if len(devs) > 1 and device is None and pc is None and rv is None:
        return {'file': file, 'vendor': vendor, 'device_count': len(devs), 'devices': [_id(d) for d in devs[:200]], 'next': '用 device、product、revision 选一个设备查看过程数据'}
    sel = _pick(devs, device, pc, rv, file)
    if len({d['type'] for d in sel}) > 1:
        return {'file': file, 'vendor': vendor, 'device_count': len(sel), 'devices': [_id(d) for d in sel[:200]], 'next': '有多个型号，写得更具体一些'}
    d = sel[-1]
    rx, tx, objs = esi.detail(d)
    out = {'file': file, 'vendor': vendor, **_id(d), 'revisions_in_file': [_id(x)['revision'] for x in sel], 'mailbox': d['mailbox'], 'coe': d['coe'], 'dc_modes': d['dc'], 'rx_pdos': rx, 'tx_pdos': tx,
           'direction': 'RxPDO 是从站接收（PLC 输出），TxPDO 是从站发送（PLC 输入）', 'evidence': 'SOURCE_ONLY'}
    prob = [{'pdo': p['index'], 'entry': x['object'], 'problem': x['problem']} for p in rx + tx for x in p['entries'] if x.get('problem')]
    seen = {}
    for p in rx + tx:
        if p['sync_manager'] is not None:
            for x in p['entries']:
                if x['object']:
                    seen.setdefault(x['object'], []).append(p['index'])
    prob += [{'entry': k, 'pdo': '、'.join(v), 'problem': '默认分配里重复映射'} for k, v in seen.items() if len(v) > 1]
    if any(p['sync_manager'] is not None and p['bits'] % 8 for p in rx + tx):
        prob.append({'problem': '有默认分配的 PDO 不是整字节，核对填充位'})
    out['problems'] = prob
    if any(x['object'] and x['object'][:2] in ('60', '68', '70') for p in rx + tx for x in p['entries']) or any(o['index'] in (0x6040, 0x6502) for o in objs):
        out['drive'] = esi.support(rx, tx, objs)
        chan = sorted({(int(x['object'][:4], 16) - 0x6000) // 0x800 for p in rx + tx for x in p['entries'] if x['object'] and 0x6000 <= int(x['object'][:4], 16) < 0xA000})
        if len(chan) > 1:
            out['channels'] = [{'channel': k + 1, 'object_base': f'{0x6000 + k * 0x800:04X}', 'pdos': [p['index'] for p in rx + tx if any(x['object'] and (int(x['object'][:4], 16) - 0x6000) // 0x800 == k for x in p['entries'])]} for k in chan]
            out['channel_note'] = '每个通道的对象以文件为准；CiA 402 多轴设备通常每轴相隔 16#800，但不能对别的设备按固定偏移推断'
    out['object_count'] = len(objs)
    if objs:
        out['objects'] = [dict(o, index=f'{o["index"]:04X}') for o in objs[:limit]]
    if compare_file or compare_revision is not None:
        other = _esi(compare_file)[1] if compare_file else devs
        o = _pick(other, None if d['type'] == '' else d['type'], d['product'] if not compare_file else None, _num(compare_revision, 'compare_revision'), compare_file or file)[-1]
        diff = esi.compare((rx, tx), esi.detail(o)[:2])
        out['compare'] = dict(diff, with_device=_id(o), same_product=o['product'] == d['product'], verdict='过程数据没有变化' if not (diff['removed'] or diff['added'] or diff['changed']) else
                              '已有链接要逐条核对：changed 和 removed 中的条目会移位或失效' if diff['removed'] or diff['changed'] else '只有新增的条目，原有条目不移位')
    if used:
        desc = {(p['index'], x['object']): (x['type'], x['bits']) for p in rx + tx for x in p['entries'] if x['object']}
        rows, bad = [], []
        for p in used.get('pdos', []):
            for x in p['entries']:
                k = (p['index'][3:], x['index'])
                rows.append({'pdo': k[0], 'object': k[1], 'name': x['name'], 'type': x['type'], 'direction': p['direction'], 'in_description': k in desc})
                if k not in desc and int(k[1][:4], 16):
                    bad.append({'pdo': k[0], 'object': k[1], 'problem': '工程启用了描述里没有的条目'})
                elif k in desc and x['type'] and desc[k][0] and x['type'].upper() != desc[k][0].upper():
                    bad.append({'pdo': k[0], 'object': k[1], 'problem': f'类型不同：工程 {x["type"]}，描述 {desc[k][0]}' + ('（有符号和无符号混用）' if {x['type'].upper() in esi.SIGNED, desc[k][0].upper() in esi.SIGNED} == {True, False} else '')})
        out['project_box'] = {'box': used['path'], 'revision': used['revision'], 'same_revision': used['revision'] == _id(d)['revision'], 'entries': rows, 'problems': bad, 'links': used.get('links')}
    return out


@c.tool('eds_read', '读取 CANopen 设备描述（.eds）或配置文件（.dcf）：设备身份、对象字典（类型、读写、上下限、默认值）、PDO 映射和 COB-ID，检查映射长度、重复 COB-ID、超限的默认值。给 compare_file 时比较两个版本。只读，不下发。',
        ('file',), params={'file': c.S('.eds 或 .dcf 相对路径'), 'node': c.I('节点号，用来计算 $NODEID 表达式', 1, 127), 'search': c.S('只列对象号或名称含此文字的对象', 60), 'compare_file': c.S('另一个 .eds/.dcf'),
                           'limit': c.I('对象最多返回的条数，默认 100', 1, 5000)}, group='project')
def eds_read(file, node=None, search=None, compare_file=None, limit=100):
    kinds = {'.eds', '.dcf'}
    raw, digest = tables.data(file, kinds)
    d, objs, bad, node = esi.eds(tables.text(raw, file), node)
    pdos, more = esi.co_pdos(objs, node)
    info = d['DEVICEINFO']
    dup = d.get('_DUPLICATE') or []
    rows = [o for k, o in sorted(objs.items()) if not search or search.lower() in o['object'].lower() or search.lower() in o['name'].lower()]
    out = {'file': file, 'sha256': digest, 'vendor': info.get('VENDORNAME'), 'vendor_id': info.get('VENDORNUMBER'), 'product': info.get('PRODUCTNAME'), 'product_code': info.get('PRODUCTNUMBER'), 'revision': info.get('REVISIONNUMBER'), 'node': node,
           'baud_rates_kbit': [int(m[1]) for k, v in info.items() if (m := re.fullmatch(r'BAUDRATE_(\d+)', k)) and v == '1'], 'pdos': pdos, 'object_count': len(objs), 'matched': len(rows), 'objects': rows[:limit],
           'heartbeat': {'producer_ms': (objs.get('1017') or {}).get('value'), 'object_1017': '1017' in objs, 'life_guard_100D': '100D' in objs},
           'problems': bad + more + [{'object': x['section'], 'problem': f'第 {x["line"]} 行重复定义'} for x in dup], 'evidence': 'SOURCE_ONLY'}
    if node is None:
        out['next'] = '没有节点号：给 node 后才能算出 COB-ID'
    if compare_file:
        _, other, _, _ = esi.eds(tables.text(tables.data(compare_file, kinds)[0], compare_file), node)
        keys = ('type', 'access', 'default', 'low', 'high', 'pdo')
        out['compare'] = {'with': compare_file, 'removed': [objs[k]['object'] + ' ' + objs[k]['name'] for k in objs if k not in other][:200], 'added': [other[k]['object'] + ' ' + other[k]['name'] for k in other if k not in objs][:200],
                          'changed': [{'object': objs[k]['object'], 'name': objs[k]['name'], 'before': {x: objs[k].get(x) for x in keys if objs[k].get(x) != other[k].get(x)}, 'after': {x: other[k].get(x) for x in keys if objs[k].get(x) != other[k].get(x)}}
                                      for k in objs if k in other and any(objs[k].get(x) != other[k].get(x) for x in keys)][:200]}
    return out


@c.tool('io_compare', '比较工程里的 EtherCAT 拓扑和现场快照（在线读到的从站列表或导出的表格）：按物理顺序找出缺站、多站、顺序错、型号不同、版本不同，以及相同型号互换的可能。只比较，不修改工程，也不连接设备。',
        ('file',), params={'file': system.SYSTEM, 'actual': c.A(c.O({'position': c.I('物理顺序，从 1 开始', 1, 65535), 'name': c.S('', 120, min_len=0), 'vendor': c.S('厂商号', 20, min_len=0), 'product': c.S('产品号', 20, min_len=0), 'revision': c.S('版本号', 20, min_len=0), 'serial': c.S('序列号', 40, min_len=0)}),
                                                                          '现场的从站，按物理顺序；可直接用 ethercat_status 的结果', 2000), 'table': c.S('现场快照表格（.csv/.xlsx），列名含 position、name、vendor、product、revision、serial'),
                           'expected_serials': c.O({}, description='可选：{工程中的从站名: 序列号}，用来识别相同型号互换', extra=True)}, group='project')
def io_compare(file, actual=None, table=None, expected_serials=None):
    if (actual is None) == (table is None):
        raise c.ToolError('INVALID_ARGS', 'actual 和 table 二选一')
    if table:
        t = tables.load(table)
        by = {}
        for x in t['columns']:
            for k in ('position', 'name', 'vendor', 'product', 'revision', 'serial'):
                if k in x['name'].lower() and k not in by:
                    by[k] = x
        if 'product' not in by:
            raise c.ToolError('INVALID_ARGS', '表格里没有 product 列', '现有：' + '、'.join(x['name'] for x in t['columns']))
        cell = lambda x, i: ('' if isinstance(x['v'][i], float) and math.isnan(x['v'][i]) else str(int(x['v'][i])) if isinstance(x['v'][i], float) else str(x['v'][i]))
        actual = [{k: cell(x, i) for k, x in by.items()} for i in range(t['rows'])]
        actual = [dict(r, position=int(r.get('position') or i + 1)) for i, r in enumerate(actual)]
    want = [b for b in tsx.boxes(tsx.Config(file), pdo=False)[1] if b.get('product') and not b['disabled']]
    val = lambda s: None if s in (None, '') else _num(s, '版本或产品号')
    have = [{'position': r.get('position') or i + 1, 'name': r.get('name') or '', 'vendor': val(r.get('vendor')), 'product': val(r.get('product')), 'revision': val(r.get('revision')), 'serial': r.get('serial') or None} for i, r in enumerate(actual)]
    have.sort(key=lambda r: r['position'])
    a, b = [(w['vendor'], _num(w['product'], '')) for w in want], [(h['vendor'], h['product']) for h in have]
    same = lambda x, y: x[1] == y[1] and (y[0] is None or x[0] == y[0])
    n, m = len(a), len(b)
    if n * m > 4_000_000:
        raise c.ToolError('TOO_MANY', '从站太多，请按主站分开比较')
    lcs = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            lcs[i][j] = lcs[i + 1][j + 1] + 1 if same(a[i], b[j]) else max(lcs[i + 1][j], lcs[i][j + 1])
    i = j = 0
    rows, miss, extra = [], [], []
    while i < n or j < m:
        if i < n and j < m and same(a[i], b[j]):
            rows.append((want[i], have[j]))
            i, j = i + 1, j + 1
        elif j < m and (i == n or lcs[i][j + 1] > lcs[i + 1][j]):
            extra.append(have[j])
            j += 1
        else:
            miss.append(want[i])
            i += 1
    diff = []
    for w in list(miss):                                            # the same type on both lists: it moved
        h = next((x for x in extra if same((w['vendor'], _num(w['product'], '')), (x['vendor'], x['product']))), None)
        if h:
            miss.remove(w), extra.remove(h)
            diff.append({'kind': '顺序不同', 'box': w['path'], 'project_position': want.index(w) + 1, 'actual_position': h['position']})
    for w in list(miss):                                            # another type at the same place
        h = next((x for x in extra if x['position'] == want.index(w) + 1), None)
        if h:
            miss.remove(w), extra.remove(h)
            diff.append({'kind': '型号不同', 'box': w['path'], 'position': h['position'], 'project': w['product'], 'actual': None if h['product'] is None else f'16#{h["product"]:08X}', 'actual_name': h['name']})
    diff += [{'kind': '缺站', 'box': w['path'], 'project_position': want.index(w) + 1, 'product': w['product']} for w in miss] + [{'kind': '多出的站', 'position': h['position'], 'name': h['name'], 'product': None if h['product'] is None else f'16#{h["product"]:08X}'} for h in extra]
    for w, h in rows:
        if h['revision'] is not None and h['revision'] != _num(w['revision'], ''):
            hi = lambda v: v >> 16
            pr = _num(w['revision'], '')
            diff.append({'kind': '版本不同', 'box': w['path'], 'position': h['position'], 'project': w['revision'], 'actual': f'16#{h["revision"]:08X}', 'about': '现场版本更高，通常兼容，仍要用 esi_read 比较过程数据' if h['revision'] > pr else '现场版本更低，可能缺少工程用到的功能'})
        s = (expected_serials or {}).get(w['name'])
        if s and h['serial'] and str(s) != str(h['serial']):
            swap = next((k for k, v in expected_serials.items() if str(v) == str(h['serial'])), None)
            diff.append({'kind': '相同型号互换' if swap else '更换过的设备', 'box': w['path'], 'position': h['position'], 'expected_serial': str(s), 'actual_serial': str(h['serial']), **({'belongs_to': swap} if swap else {})})
    kinds = {}
    for w in want:
        kinds.setdefault(w['product'], []).append(w['name'])
    twins = [v for v in kinds.values() if len(v) > 1]
    return {'file': file, 'project_count': n, 'actual_count': m, 'matched': len(rows), 'result': 'PASS' if not diff else 'DIFFERENT', 'differences': diff,
            **({'cannot_tell': [{'boxes': v[:20], 'about': '相同型号，没有序列号或别名时无法识别互换'} for v in twins]} if twins and not all(h['serial'] for h in have) or twins and not expected_serials else {}),
            'note': '只列差异，不修改工程拓扑；要改时由工程师确认后再用 xae_batch', 'evidence': 'SOURCE_ONLY'}


KINDS = ('al', 'sdo', 'emcy', 'modbus', 'ads', 'nc', 'ncplc')


@c.tool('code_lookup', '离线查错误码和状态字：EtherCAT AL 状态码、SDO 中止码、CANopen/CiA402 紧急码、Modbus 异常、ADS 返回码、NC 和 MC 功能块错误码；解码 0x6040 控制字、0x6041 状态字、0x6060/0x6061 模式。一次可查多个。',
        ('items',), params={'items': c.A(c.O({'code': c.S('错误码或数值：4655、0x4655、16#4655', 24), 'kind': c.S('', 20, KINDS + ('auto', 'statusword', 'controlword', 'mode')), 'mode': c.I('解码状态字时的实际模式（8/9/10）', -128, 127)}, ('code',)), '要查的码', 100)}, group='system')
def code_lookup(items):
    out = []
    for it in items:
        try:
            v, other = codes.number(it['code'])
        except ValueError:
            out.append({'code': it['code'], 'found': False, 'problem': '不是数字'})
            continue
        k = it.get('kind', 'auto').lower()
        if k == 'mode':
            v = v - 256 if v > 127 else v
            out.append({'code': it['code'], 'found': v in codes.MODES or v < 0, 'mode': codes.MODES.get(v, '厂商自定义' if v < 0 else '保留')})
        elif k in ('statusword', 'controlword'):
            v = other if other is not None and len(it['code'].strip()) == 4 and not it['code'].strip().startswith('16#') and v > 0xFFFF else v
            out.append({'code': it['code'], 'found': True, **(codes.status_word(v & 0xFFFF, it.get('mode')) if k == 'statusword' else codes.control_word(v & 0xFFFF))})
        else:
            ks = KINDS if k == 'auto' else (k,)
            hit = codes.look(v, ks) if v >= 0 else []
            if k == 'auto':
                hit = [h for h in hit if '离线表里没有' not in h['text']] or hit
                hit = [h for h in hit if not (h['kind'] in ('modbus', 'al') and v < 0x10)] or hit
            read = 'decimal' if other is not None else 'hex'
            alt = codes.look(other, ks) if other is not None and other != v else []
            alt = [h for h in alt if '离线表里没有' not in h['text']]
            if not hit and alt:
                hit, alt, read = alt, [], 'hex'
            out.append({'code': it['code'], 'found': bool(hit), 'read_as': read, 'matches': hit, **({'if_hex': alt} if alt else {}), **({} if hit else {'problem': '离线表里没有；查 Beckhoff 帮助或设备手册'})})
    return {'items': out, 'found': sum(1 for x in out if x['found']), 'note': '同一个数字在不同表里含义不同，先确认它来自哪一层；十进制和十六进制两种读法都给出'}


# ------------------------------------------------------------------ recorded traffic
def _time(s):
    s = str(s).strip().strip('()')
    m = re.fullmatch(r'(?:.*[ T])?(\d{1,2}):(\d{2}):(\d{2})[.:,]?(\d*)', s)
    if m:
        return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + (float('0.' + m[4]) if m[4] else 0.0)
    return tables.number(s)


def _frames(t):
    """[(time or None, id, bytes, line)] from candump, ASC and tables with the columns time, id, data."""
    out, lost = [], 0
    lines = t.splitlines()
    head = next((i for i, x in enumerate(lines[:20]) if re.search(r'(?i)\bid\b', x) and re.search(r'(?i)\bdata\b', x) and re.search(r'[,;\t]', x)), None)
    if head is not None:
        sep, rows = tables.rows_of('\n'.join(lines[head:]))
        h = [x.lower() for x in rows[0]]
        ti = next((i for i, x in enumerate(h) if 'time' in x or '时间' in x), None)
        ii = next(i for i, x in enumerate(h) if re.fullmatch(r'(?:can[ _-]?)?id(?:\(hex\))?', x) or x.endswith(' id') or x == 'cob-id' or x == 'cobid') if any(re.fullmatch(r'(?:can[ _-]?)?id(?:\(hex\))?', x) or x.endswith(' id') or x in ('cob-id', 'cobid') for x in h) else None
        di = next((i for i, x in enumerate(h) if 'data' in x or '数据' in x), None)
        if ii is None or di is None:
            raise c.ToolError('PARSE_ERROR', '报文表需要 ID 和 Data 列', '现有：' + '、'.join(rows[0]))
        for n, r in enumerate(rows[1:], head + 2):
            try:
                hx = re.sub(r'0x|[^0-9A-Fa-f]', '', ''.join(r[di:]) if di == len(h) - 1 else r[di])
                out.append((_time(r[ti]) if ti is not None else None, int(re.sub(r'(?i)^0x|h$', '', r[ii]), 16), bytes.fromhex(hx), n))
            except (ValueError, IndexError):
                lost += 1
        return out, lost
    for n, x in enumerate(lines, 1):
        m = re.search(r'\((\d+(?:\.\d+)?)\)\s+\S+\s+([0-9A-Fa-f]{3,8})#([0-9A-Fa-f]*)', x) or re.match(r'\s*(\d+\.\d+)\s+\d+\s+([0-9A-Fa-f]{1,8})x?\s+[TR]x\s+d\s+\d+((?:\s+[0-9A-Fa-f]{2})*)', x)
        if m:
            try:
                out.append((float(m[1]), int(m[2], 16), bytes.fromhex(m[3].replace(' ', '')), n))
            except ValueError:
                lost += 1
        elif x.strip() and not re.match(r'\s*(?:date|base|//|internal|begin|end|;)', x, re.I):
            lost += 1
    return out, lost


def _can(file, nodes, heartbeat_ms, sdo_timeout_ms):
    t = tables.text(tables.data(file, tables.TEXT | {'.asc', '.trc'})[0], file)
    fr, lost = _frames(t)
    if not fr:
        raise c.ToolError('PARSE_ERROR', '没有认出报文：' + file, '支持：带 Time、ID、Data 列的 CSV，candump 日志，Vector ASC')
    count, state, beat, events, sdo, open_, pdo, back = {}, {}, {}, [], {'ok': 0, 'abort': 0, 'timeout': 0, 'retry': 0, 'problems': []}, {}, {}, 0
    last_t = None
    for tm, cob, data, line in fr:
        f = codes.frame(cob, data)
        count[f['kind']] = count.get(f['kind'], 0) + 1
        if tm is not None and last_t is not None and tm < last_t - 1e-9:
            back += 1
        last_t = tm if tm is not None else last_t
        n = f['node']
        if nodes and n not in nodes and f['kind'] not in ('NMT', 'SYNC'):
            continue
        for k, q in list(open_.items()):
            if tm is not None and q['t'] is not None and tm - q['t'] > sdo_timeout_ms / 1000:
                sdo['timeout'] += 1
                sdo['problems'].append({'t': q['t'], 'node': k, 'object': q['object'], 'step': q['step'], 'problem': f'{sdo_timeout_ms} ms 内没有回答', 'line': q['line']})
                q['done'] = True
                del open_[k]
        if f['kind'] == 'NMT':
            events.append({'t': tm, 'line': line, 'event': f'主站命令：{f["command"]}', 'node': n or '全部'})
        elif f['kind'] == 'EMCY':
            events.append({'t': tm, 'line': line, 'node': n, 'event': '紧急报文已清除' if f['cleared'] else f'紧急报文 {f["code"]}：{f["text"]}'})
        elif f['kind'] == 'HEARTBEAT':
            b = beat.setdefault(n, {'count': 0, 'gaps': [], 'last': None, 'boots': 0})
            if b['last'] is not None and tm is not None:
                b['gaps'].append((tm - b['last'], b['last']))
            b['count'] += 1
            b['last'] = tm
            if f['boot']:
                b['boots'] += 1
                events.append({'t': tm, 'line': line, 'node': n, 'event': '节点启动（boot-up）' + ('：运行中重启过' if state.get(n) else '')})
            if state.get(n) != f['state']:
                if state.get(n) and not f['boot']:
                    events.append({'t': tm, 'line': line, 'node': n, 'event': f'状态 {state[n]} → {f["state"]}'})
                state[n] = f['state']
        elif f['kind'] == 'SDO' and 'object' in f:
            if f['from'] == 'client' and f['step'] in ('read', 'write'):
                o = open_.get(n)
                if o and o['object'] == f['object']:
                    sdo['retry'] += 1
                open_[n] = {'t': tm, 'object': f['object'], 'step': f['step'], 'line': line, 'value': f.get('value')}
            elif f['step'] == 'abort':
                sdo['abort'] += 1
                q = open_.pop(n, None)
                sdo['problems'].append({'t': tm, 'node': n, 'object': f['object'], 'step': q['step'] if q else None, 'problem': f'中止 {f["abort"]}：{f["text"]}', 'line': line})
            elif f['from'] == 'server':
                q = open_.pop(n, None)
                if q is None:
                    sdo['problems'].append({'t': tm, 'node': n, 'object': f['object'], 'problem': '没有对应的请求（迟到的回答）', 'line': line})
                elif q['object'] != f['object']:
                    sdo['problems'].append({'t': tm, 'node': n, 'object': f['object'], 'problem': '回答的对象和请求不同：' + q['object'], 'line': line})
                else:
                    sdo['ok'] += 1
        elif f['kind'] == 'PDO':
            p = pdo.setdefault(cob, {'node': n, 'pdo': f['pdo'], 'count': 0, 'last': None, 'gap': 0.0, 'lengths': set(), 'data': None, 'same': 0, 'frozen': 0})
            p['count'] += 1
            p['lengths'].add(len(data))
            if p['last'] is not None and tm is not None:
                p['gap'] = max(p['gap'], tm - p['last'])
            p['last'] = tm
            p['same'] = p['same'] + 1 if data == p['data'] else 0
            p['frozen'], p['data'] = max(p['frozen'], p['same']), data
    for k, q in open_.items():
        sdo['timeout'] += 1
        sdo['problems'].append({'t': q['t'], 'node': k, 'object': q['object'], 'step': q['step'], 'problem': '到记录结束都没有回答', 'line': q['line']})
    beats = []
    for n, b in sorted(beat.items()):
        g = sorted(x for x, _ in b['gaps'])
        typ = g[len(g) // 2] if g else None
        lim = heartbeat_ms / 1000 if heartbeat_ms else (typ or 0) * 1.5
        late = [{'after': at, 'gap_ms': round(x * 1000, 3)} for x, at in b['gaps'] if lim and x > lim]
        end = fr[-1][0]
        if lim and end is not None and b['last'] is not None and end - b['last'] > lim:
            late.append({'after': b['last'], 'gap_ms': round((end - b['last']) * 1000, 3), 'about': '之后到记录结束都没有心跳'})
        beats.append({'node': n, 'count': b['count'], 'boot_ups': b['boots'], 'period_ms': None if typ is None else round(typ * 1000, 3), 'last_state': state.get(n), 'lost': late[:50], 'lost_count': len(late)})
    ts = [x[0] for x in fr if x[0] is not None]
    return {'file': file, 'kind': 'canopen', 'frames': len(fr), 'unreadable_lines': lost, 'time_goes_back': back, 'span_s': round(max(ts) - min(ts), 6) if ts else None, 'by_kind': count, 'heartbeat': beats,
            'sdo': {**sdo, 'problems': sdo['problems'][:100]}, 'pdo': [{'cob_id': f'0x{k:X}', 'node': p['node'], 'pdo': p['pdo'], 'count': p['count'], 'max_gap_ms': round(p['gap'] * 1000, 3), 'lengths': sorted(p['lengths']), 'longest_unchanged': p['frozen']} for k, p in sorted(pdo.items())][:100],
            'events': events[:200], 'event_count': len(events), 'evidence': 'RECORDED', 'note': '按默认标识符分配解释；设备改过 COB-ID 时用 eds_read 核对。只分析记录，不发送报文'}


def _ethercat(file, columns):
    tab = tables.load(file)
    need = columns or {}
    find = lambda k, *names: tables.col(tab, need[k]) if k in need else next((x for n in names for x in tab['columns'] if n in x['name'].lower()), None)
    tm, st = find('time', 'time', '时间'), find('state', 'al_state', 'state', '状态')
    sl, code = find('slave', 'slave', 'box', 'station', '从站', '站'), find('code', 'al_code', 'alstatuscode', 'status code', '状态码', 'code')
    wc = find('wcstate', 'wcstate', 'wc_state', 'wc')
    if tm is None or st is None and wc is None:
        raise c.ToolError('INVALID_ARGS', '需要时间列，以及状态列或 WcState 列', '用 columns 指定，如 {"time": "t", "state": "AL"}；现有：' + '、'.join(x['name'] for x in tab['columns']))
    names = {1: 'INIT', 2: 'PREOP', 3: 'BOOT', 4: 'SAFEOP', 8: 'OP'}
    order = {'INIT': 1, 'PREOP': 2, 'BOOT': 3, 'SAFEOP': 4, 'OP': 8}
    cur, events, first, bad_from, windows = {}, [], None, {}, []
    for i in range(tab['rows']):
        t = tm['v'][i] if tm['numeric'] else _time(tm['v'][i])
        who = str(int(sl['v'][i]) if sl['numeric'] else sl['v'][i]) if sl else '全部'
        cd = 0
        if code is not None:
            v = code['v'][i]
            cd = 0 if v == '' or isinstance(v, float) and math.isnan(v) else int(v) if isinstance(v, float) else codes.number(v)[0]
        if st is not None:
            v = st['v'][i]
            err = False
            if isinstance(v, float):
                err, s = bool(int(v) & 0x10), names.get(int(v) & 0x0F, str(int(v)))
            else:
                s = v.upper().replace('-', '').replace(' ', '')
                err, s = 'ERR' in s, next((k for k in ('SAFEOP', 'PREOP', 'INIT', 'BOOT', 'OP') if k in s), s)
            old = cur.get(who)
            if old != (s, err, cd):
                hit = codes.look(cd, ('al',)) if cd else []
                e = {'t': t, 'row': i + 2, 'slave': who, 'from': old[0] if old else None, 'to': s, **({'error_flag': True} if err else {}), **({'al_code': f'16#{cd:04X}', 'text': hit[0]['text'] if hit else '未知', **({'hint': hit[0]['hint']} if hit and hit[0].get('hint') else {})} if cd else {})}
                if old and order.get(s, 0) < order.get(old[0], 0) or cd or err:
                    first = first or e
                    e['drop'] = bool(old and order.get(s, 0) < order.get(old[0], 0))
                events.append(e)
                cur[who] = (s, err, cd)
        if wc is not None:
            v = wc['v'][i]
            bad = not (isinstance(v, float) and v == 0 or str(v).strip().lower() in ('0', 'false', ''))
            if bad and who not in bad_from:
                bad_from[who] = t
            elif not bad and who in bad_from:
                windows.append({'slave': who, 'from': bad_from.pop(who), 'to': t})
    windows += [{'slave': k, 'from': v, 'to': None} for k, v in bad_from.items()]
    stuck = [{'slave': k, 'state': v[0], 'al_code': f'16#{v[2]:04X}' if v[2] else None} for k, v in cur.items() if v[0] != 'OP']
    return {'file': file, 'kind': 'ethercat', 'rows': tab['rows'], 'first_abnormal': first, 'not_in_op_at_end': stuck, 'events': events[:300], 'event_count': len(events), 'data_invalid': windows[:200], 'evidence': 'RECORDED',
            'note': 'first_abnormal 是记录中最早的异常，其余多为后果；WcState 不为 0 的时间段内，过程数据是旧值，不能当作实时测量'}


@c.tool('bus_replay', '离线分析录下来的总线数据：kind="canopen" 读 CAN 报文（带 Time/ID/Data 的 CSV、candump、ASC），统计心跳丢失、节点重启、紧急报文、SDO 超时/中止/迟到、PDO 间隔和冻结；'
        'kind="ethercat" 读从站状态历史表（时间、从站、状态、AL 状态码、WcState），找出最早掉站的从站和数据无效的时间段。给 eds 时再按各节点的 PDO 映射把报文译成数值（位数、正负号、对象名），长度不符的不译。只分析文件，不发送任何报文。',
        ('file', 'kind'), params={'file': c.S('记录文件的相对路径'), 'kind': c.S('', 10, ('canopen', 'ethercat')), 'nodes': c.A(c.I('', 0, 127), '只看这些节点', 127), 'heartbeat_ms': c.I('心跳超时；默认按记录中典型间隔的 1.5 倍', 1, 100000),
                                  'sdo_timeout_ms': c.I('SDO 超时，默认 1000', 1, 100000), 'columns': c.O({k: c.S('列名', 80) for k in ('time', 'slave', 'state', 'code', 'wcstate')}, description='ethercat 时指定列名'),
                                  'eds': c.A(c.O({'node': c.I('节点号', 1, 127), 'file': c.S('该节点的 .eds 或 .dcf')}, ('node', 'file')), 'canopen：用来把 PDO 译成数值', 32), 'csv': c.B('canopen：把译出的数值存成 CSV，可直接交给 signal_analyze')}, group='project')
def bus_replay(file, kind, nodes=None, heartbeat_ms=None, sdo_timeout_ms=1000, columns=None, eds=None, csv=False):
    if kind == 'canopen':
        out = _can(file, set(nodes or ()), heartbeat_ms, sdo_timeout_ms)
        return dict(out, **_pdo_values(file, eds, csv)) if eds else out
    return _ethercat(file, columns)


def _signal(data, bit, bits, typ):
    v = int.from_bytes(data, 'little') >> bit & (1 << bits) - 1
    if typ in ('REAL', 'LREAL'):
        return struct.unpack('<f' if bits == 32 else '<d', v.to_bytes(bits // 8, 'little'))[0]
    return v - (1 << bits) if typ in ('SINT', 'INT', 'INT24', 'DINT', 'LINT') and v >> bits - 1 else v


def _pdo_values(file, eds, csv):
    maps, problems = {}, []
    for e in eds:
        kinds = {'.eds', '.dcf'}
        _, objs, _, node = esi.eds(tables.text(tables.data(e['file'], kinds)[0], e['file']), e['node'])
        pdos, more = esi.co_pdos(objs, node)
        problems += [dict(x, node=e['node']) for x in more]
        for p in pdos:
            if p['cob_id'] and p['enabled']:
                for x in p['entries']:
                    i, s = x['object'].split(':')
                    o = objs.get(f'{i}SUB{int(s, 16):X}') or objs.get(i) or {}
                    x['type'] = o.get('type')
                if int(p['cob_id'], 16) in maps:
                    problems.append({'node': e['node'], 'pdo': p['pdo'], 'problem': f'COB-ID {p["cob_id"]} 已被另一个节点使用，后面的没有采用'})
                else:
                    maps[int(p['cob_id'], 16)] = (e['node'], p)
    rows, sig, short = [], {}, {}
    for tm, cob, data, line in _frames(tables.text(tables.data(file, tables.TEXT | {'.asc', '.trc'})[0], file))[0]:
        if cob not in maps:
            continue
        node, p = maps[cob]
        if len(data) * 8 != (p['bits'] + 7) // 8 * 8:
            short.setdefault(cob, [0, line, len(data)])[0] += 1
            continue
        for x in p['entries']:
            if x['name'] is None and not x['type']:
                continue                                       # filler, or an object that the EDS does not hold
            k = (node, p['pdo'], x['object'])
            v = _signal(data, x['bit_offset'], x['bits'], x['type'])
            s = sig.setdefault(k, {'node': node, 'pdo': p['pdo'], 'object': x['object'], 'name': x['name'], 'type': x['type'], 'count': 0, 'first': v, 'last': v, 'min': v, 'max': v})
            s.update(count=s['count'] + 1, last=v, min=min(s['min'], v), max=max(s['max'], v))
            rows.append((tm, k, v))
    problems += [{'node': maps[k][0], 'pdo': maps[k][1]['pdo'], 'problem': f'{n} 帧的长度是 {size} 字节，映射是 {(maps[k][1]["bits"] + 7) // 8} 字节：没有译，先核对映射', 'line': line} for k, (n, line, size) in short.items()]
    out = {'values': list(sig.values()), 'mapping_problems': problems, 'scaling': '数值是原始整数，单位和换算以设备手册为准'}
    if csv and rows:
        f = tables.beside(file, Path(file).stem + '_pdo.csv')
        if f.exists():
            raise c.ToolError('OBJECT_EXISTS', '文件已存在，不会覆盖：' + fs.rel_of(f), '先移走旧文件')
        heads = [f'{n}_{s["name"] or o}_{o.replace(":", ".")}'.replace(',', ' ') for (n, _, o), s in sig.items()]
        table, at = {}, {k: i for i, k in enumerate(sig)}
        for tm, k, v in rows:
            table.setdefault(tm, [''] * len(at))[at[k]] = repr(v)
        f.write_text('time_s,' + ','.join(heads) + '\n' + '\n'.join(f'{tm!r},' + ','.join(v) for tm, v in table.items()) + '\n', encoding='utf-8')
        out['csv'] = {'file': fs.rel_of(f), 'columns': heads, 'rows': len(table), 'note': '每行是一个收到报文的时刻；空格表示这一刻没有这个数'}
    return out
