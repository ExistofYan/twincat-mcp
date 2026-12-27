"""TwinCAT Scope View projects (.tcscopex): read what they record, write a new one for PLC variables."""
import json, re, uuid
from pathlib import Path
from xml.sax.saxutils import escape, unescape
import common as c
from lib import tcobj

L = tcobj.local
TYPES = {'BOOL': ('BIT', 1), 'BIT': ('BIT', 1), 'BYTE': ('UINT8', 1), 'USINT': ('UINT8', 1), 'SINT': ('INT8', 1), 'INT': ('INT16', 2), 'UINT': ('UINT16', 2),
         'WORD': ('UINT16', 2), 'DINT': ('INT32', 4), 'UDINT': ('UINT32', 4), 'DWORD': ('UINT32', 4), 'TIME': ('UINT32', 4), 'LINT': ('INT64', 8),
         'ULINT': ('UINT64', 8), 'LWORD': ('UINT64', 8), 'REAL': ('REAL32', 4), 'LREAL': ('REAL64', 8)}
COLORS = (0x1F77B4, 0xD62728, 0x2CA02C, 0xFF7F0E, 0x9467BD, 0x8C564B, 0xE377C2, 0x17BECF)      # one per channel, repeated after eight
_TPL = None


def _tpl():
    global _TPL
    if _TPL is None:
        _TPL = json.loads((Path(__file__).resolve().parent.parent / 'data' / 'scope_template.json').read_text(encoding='utf-8'))
    return _TPL


def _fresh(xml, keep=()):
    """New object ids; references inside the same piece follow."""
    table = {g: str(uuid.uuid4()) for g in re.findall(r'<Guid>([0-9a-f-]{36})</Guid>', xml) if g not in keep}
    return re.sub(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', lambda m: table.get(m[0], m[0]), xml)


def _fill(xml, **kv):
    for k, v in kv.items():
        xml = xml.replace(f'@{k}@', escape(str(v)))
    return xml


def _argb(rgb):
    v = 0xFF000000 | rgb
    return v - (1 << 32)


def _acquisition(s, netid, port, sample_ms):
    kind, size = TYPES[s['type'].upper()]
    own = sample_ms is not None                                # a time of its own; without one the channel follows the task
    return _fresh(_fill(_tpl()['acquisition'].replace('<UseTaskSampleTime>true', f'<UseTaskSampleTime>{"false" if own else "true"}'), NETID=netid, PORT=port, SYMBOL=s['symbol'], TYPE=kind, SIZE=size, NAME=s['name'], COMMENT=s.get('comment') or '',
                        SAMPLE=max(1, round((sample_ms if own else 1.0) * 10000)))).rstrip()


def _channel(s, n, acq):
    x = _fresh(_fill(_tpl()['channel'], NAME=s['name'], ACQ=acq)).replace('-16744448', str(_argb(COLORS[n % len(COLORS)])))
    return x.rstrip().replace('<SortPriority>10</SortPriority>', f'<SortPriority>{(n + 1) * 10}</SortPriority>', 1)


def _chart(name, i, chans):
    b = _fresh(_fill(_tpl()['chart'], NAME=name)).rstrip()
    b = b.replace('<SortPriority>10</SortPriority>', f'<SortPriority>{(i + 1) * 10}</SortPriority>', 1)
    end = _GROUP_END.search(b)
    return b[:end.start()] + '\n' + '\n'.join(chans) + b[end.start():]


_GROUP_END = re.compile(r'\n[ ]*</SubMember>\s*<Suffix>\.svagroup</Suffix>')
_CHART = re.compile(r'<YTChart\s.*?</YTChart>', re.S)


def _own_name(block):
    return re.search(r'<Name>(.*?)</Name>', block, re.S)


def extend(text, charts, rename=(), netid='127.0.0.1.1.1', port=851, sample_ms=None):
    """Add channels to charts of a file, or whole charts, and rename. Settings, colours and windows of the file stay."""
    text = text.replace('\r\n', '\n')
    if '<DataPool' not in text:
        raise c.ToolError('NOT_A_PROJECT', '不是可以修改的 Scope View 工程')
    title = max([int(x) for x in re.findall(r'<Title>[A-Za-z]+_(\d+)</Title>', text)] or [102])
    have = {}
    for a in re.finditer(r'<AdsAcquisition\s.*?</AdsAcquisition>', text, re.S):
        g = lambda k: (re.search(rf'<{k}>(.*?)</{k}>', a[0], re.S) or [0, ''])[1]
        have[g('SymbolName').upper(), g('AmsNetId'), g('TargetPort')] = g('Guid')
    spans = [(m.start(), m.end(), unescape(_own_name(m[0])[1])) for m in _CHART.finditer(text)]
    names = [n for _, _, n in spans]
    todo, seen = [], set()                         # (position, length, new text), applied from the end
    for old, new in rename:
        if names.count(old) != 1:
            raise c.ToolError('OBJECT_NOT_FOUND' if old not in names else 'AMBIGUOUS', f'图表 {old} ' + ('不存在' if old not in names else '不止一个'), candidates=names)
        if new in names:
            raise c.ToolError('OBJECT_EXISTS', '已有图表 ' + new)
        a, b, _ = spans[names.index(old)]
        m = _own_name(text[a:b])
        todo.append((a + m.start(1), len(m[1]), escape(new)))
    acqs, blocks, added = [], [], []
    for ch in charts:
        hit = [s for s in spans if s[2] == ch['name']]
        if len(hit) > 1:
            raise c.ToolError('AMBIGUOUS', f'有 {len(hit)} 个图表叫 {ch["name"]}')
        if ch['name'] in seen:
            raise c.ToolError('INVALID_ARGS', '图表重复：' + ch['name'])
        seen.add(ch['name'])
        body = text[hit[0][0]:hit[0][1]] if hit else ''
        n = len(re.findall(r'<Channel\s', body))
        chans = []
        for s in ch['signals']:
            key = (s['symbol'].upper(), netid, str(port))
            if key not in have:
                a = _acquisition(s, netid, port, sample_ms)
                have[key] = re.search(r'<Guid>([^<]+)</Guid>', a)[1]
                acqs.append(a)
            elif f'<AcquisitionGUID>{have[key]}</AcquisitionGUID>' in body:
                raise c.ToolError('OBJECT_EXISTS', f'{ch["name"]} 中已有 {s["symbol"]}')
            chans.append(_channel(s, n + len(chans), have[key]))
        if hit:
            end = _GROUP_END.search(body)
            if not end:
                raise c.ToolError('UNSUPPORTED', f'图表 {ch["name"]} 的结构不认识，没有修改', '用新的图表名')
            todo.append((hit[0][0] + end.start(), 0, _titles('\n' + '\n'.join(chans), title)))
        else:
            blocks.append(_titles(_chart(ch['name'], len(spans) + len(blocks), chans), title))
        title += 1000
        added.append({'chart': ch['name'], 'new_chart': not hit, 'signals': [s['symbol'] for s in ch['signals']]})
    pool = text.index('<DataPool')
    end = text.index('</DataPool>', pool)
    if acqs:
        m = re.compile(r'<SubMember>|<SubMember\s*/>').search(text, pool, end)
        if not m:
            raise c.ToolError('UNSUPPORTED', '数据池的结构不认识，没有修改')
        block = _titles('\n' + '\n'.join(acqs), title)
        todo.append((m.start(), len(m[0]), '<SubMember>' + block + ('' if m[0] == '<SubMember>' else '\n</SubMember>')))
    if blocks:
        todo.append((spans[-1][1] if spans else end + len('</DataPool>'), 0, '\n' + '\n'.join(blocks)))
    for at, size, new in sorted(todo, key=lambda x: -x[0]):
        text = text[:at] + new + text[at + size:]
    return text, added


def _titles(xml, start):
    n = iter(range(start + 1, start + 100000))
    return re.sub(r'(<Title>[A-Za-z]+_)\d+(</Title>)', lambda m: f'{m[1]}{next(n)}{m[2]}', xml)


def build(name, charts, netid='127.0.0.1.1.1', port=851, sample_ms=None, record_s=600):
    """charts: [{'name', 'signals': [{'symbol', 'type', 'name', 'comment'}]}]"""
    t = _tpl()
    acqs, blocks, by_symbol = [], [], {}
    for i, ch in enumerate(charts):
        chans = []
        for n, s in enumerate(ch['signals']):
            key = s['symbol'].upper()
            if key not in by_symbol:
                a = _acquisition(s, netid, port, sample_ms)
                by_symbol[key] = re.search(r'<Guid>([^<]+)</Guid>', a)[1]
                acqs.append(a)
            chans.append(_channel(s, n, by_symbol[key]))
        blocks.append(_chart(ch['name'], i, chans))
    p = re.sub(r'<Layout>.*?</Layout>', '<Layout />', t['project'], flags=re.S)       # window arrangement: Scope View makes a new one
    p = _fresh(_fill(p, NAME=name, RECORD=round(record_s * 10_000_000)))
    i = p.index('<SubMember>', p.index('<DataPool')) + len('<SubMember>')
    p = p[:i] + '\n' + '\n'.join(acqs) + p[i:]
    i = p.index('</DataPool>') + len('</DataPool>')
    p = p[:i] + '\n' + '\n'.join(blocks) + p[i:]
    return _titles(p, 102)


def read(text):
    root = tcobj.tree(text)
    if L(root.tag) != 'ScopeProject':
        raise c.ToolError('NOT_A_PROJECT', '不是 Scope View 工程')
    g = lambda e, k: next(((x.text or '').strip() for x in e if L(x.tag) == k), '')
    num = lambda s: float(s) if re.fullmatch(r'-?\d+(\.\d+)?', s or '') else 0.0
    acq = {}
    for a in root.iter():
        if L(a.tag).endswith('Acquisition') and g(a, 'Guid'):
            acq[g(a, 'Guid')] = {'symbol': g(a, 'SymbolName') or f'{g(a, "IndexGroup")}:{g(a, "IndexOffset")}', 'type': g(a, 'DataType'), 'netid': g(a, 'AmsNetId'),
                                 'port': g(a, 'TargetPort'), 'sample_ms': num(g(a, 'BaseSampleTime')) / 10000, 'task_cycle': g(a, 'UseTaskSampleTime') == 'true',
                                 'enabled': g(a, 'Enabled') != 'false'}
    used, charts = set(), []
    for ch in root.iter():
        if L(ch.tag).endswith('Chart') and L(ch.tag) != 'OverviewChart' and ch.get('AssemblyName'):
            sig = []
            for x in ch.iter():
                if L(x.tag) != 'Channel':
                    continue
                ids = [(k.text or '').strip() for k in x.iter() if L(k.tag) == 'AcquisitionGUID']
                used.update(ids)
                sig.append({'name': g(x, 'Name'), **(acq.get(ids[0], {'symbol': None}) if ids else {'symbol': None})})
            charts.append({'name': g(ch, 'Name'), 'kind': L(ch.tag), 'signals': sig})
    return {'name': g(root, 'Name'), 'record_s': num(g(root, 'RecordTime')) / 1e7, 'charts': charts,
            'not_shown': [v['symbol'] for k, v in acq.items() if k not in used]}


def retarget(text, replace=(), netid=None, port=None):
    """Point every channel at other variables or another target: a finished Scope project becomes the template for the next axis. Returns (text, {old symbol: new symbol})."""
    text, moved = text.replace('\r\n', '\n'), {}
    swap = lambda s: _swap(s, replace)

    def acq(m):
        b = m[0]
        s = re.search(r'<SymbolName>(.*?)</SymbolName>', b, re.S)
        if s and swap(s[1]) != s[1]:
            moved[unescape(s[1])] = unescape(swap(s[1]))
        b = re.sub(r'(<(?:SymbolName|Name)>)(.*?)(</)', lambda k: k[1] + swap(k[2]) + k[3], b, flags=re.S)
        for tag, v in (('AmsNetId', netid), ('TargetPort', port)):
            if v is not None:
                b = re.sub(rf'(<{tag}>).*?(</{tag}>)', lambda k: f'{k[1]}{v}{k[2]}', b)
        return b

    text = re.sub(r'<AdsAcquisition\s.*?</AdsAcquisition>', acq, text, flags=re.S)
    if replace:
        text = _CHART.sub(lambda m: re.sub(r'(<Name>)(.*?)(</Name>)', lambda k: k[1] + swap(k[2]) + k[3], m[0], flags=re.S), text)
    return _fresh(text), moved


def _swap(s, replace):
    for old, new in replace:
        s = re.sub(r'(?<!\w)' + re.escape(escape(old)) + r'(?!\w)', lambda _: escape(new), s, flags=re.I)
    return s
