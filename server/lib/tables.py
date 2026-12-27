"""Tables from exports: CSV and XLSX with a heading row, and the CSV export of TwinCAT Scope. Values are never filled in or smoothed."""
import csv, hashlib, io, math, re
import common as c
from lib import fs, xlsx

TEXT = {'.csv', '.txt', '.tsv', '.log'}
KINDS = TEXT | {'.xlsx', '.xlsm'}
MAX = 200 * 1024 * 1024


def data(rel, kinds=KINDS):
    """(bytes, sha256) of a file in projects/, workspace/, evidence/ or a configured folder. Only read."""
    p = fs.resolve(rel, kinds=kinds)[1]
    if p.stat().st_size > MAX:
        raise c.ToolError('FILE_TOO_LARGE', '文件大于 200 MiB：' + rel, '按时间段拆分后再分析')
    raw = p.read_bytes()
    return raw, hashlib.sha256(raw).hexdigest()


def beside(rel, name):
    """Where a table made from file `rel` goes: next to it in workspace/, otherwise workspace/_data/. Both can be read back by the other tools."""
    area, p, _ = fs.resolve(rel, kinds={'.' + rel.rsplit('.', 1)[-1].lower()})
    d = p.parent if area == 'workspace' else fs.AREAS['workspace'] / '_data'
    d.mkdir(exist_ok=True)
    return d / name


def text(raw, rel):
    for enc in ('utf-16',) if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else ('utf-8-sig', 'gb18030'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise c.ToolError('ENCODING', '文件编码无法识别：' + rel)


def number(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _split(line, sep):
    return [x.strip() for x in next(csv.reader([line], delimiter=sep))]


def rows_of(t):
    """(separator, rows) without empty lines."""
    lines = [x for x in t.splitlines() if x.strip()]
    head = '\n'.join(lines[:30])
    sep = max(('\t', ';', ','), key=lambda s: (head.count(s) >= min(len(lines), 30) - 1, head.count(s)))
    if sep == ';' and ',' in head:                             # decimal comma
        lines = [re.sub(r'(?<=\d),(?=\d)', '.', x) for x in lines]
    return sep, [_split(x, sep) for x in lines]


def scope(rows):
    """The columns of a TwinCAT Scope export: a block of names with their properties, then pairs of time and value."""
    at = next((i for i, r in enumerate(rows[:200]) if r and r[0].lower() == 'name' and len(r) >= 2 and any(x[:1] and x[0].lower() in ('symbolname', 'sampletime[ms]', 'data-type', 'symbolbased') for x in rows[i + 1:i + 30])), None)
    if at is None:
        return None
    first = next((i for i in range(at + 1, len(rows)) if rows[i][0] and number(rows[i][0]) is not None and len(rows[i]) >= 2 and number(rows[i][1]) is not None), None)
    if first is None:
        return None
    meta = {}
    for r in rows[at:first]:
        for k in range(0, len(r) - 1, 2):
            if r[k]:
                meta.setdefault(k, {})[r[k].lower()] = r[k + 1]
    cols = []
    for k, m in sorted(meta.items()):
        t, v = [], []
        for r in rows[first:]:
            if k + 1 < len(r) and r[k] != '':
                a, b = number(r[k]), number(r[k + 1])
                if a is not None:
                    t.append(a), v.append(b if b is not None else math.nan)
        cols.append({'name': m.get('name') or m.get('symbolname') or f'#{k // 2}', 'symbol': m.get('symbolname'), 'sample_ms': number(m.get('sampletime[ms]')), 'unit': m.get('unit') or None, 't': t, 'v': v})
    return cols


def load(rel, sheet=None):
    """{'columns': [{'name', 'v': [float], 'numeric'}], 'rows', 'sha256', 'format'}. The columns of a Scope export carry their own times."""
    raw, digest = data(rel)
    if rel.lower().endswith(('.xlsx', '.xlsm')):
        s = xlsx.load(raw, digest)
        return {'format': 'xlsx', 'sha256': digest, 'rows': s.rows, 'columns': [{'name': x['name'], 'numeric': x['numeric'], 'v': list(x['data'])} for x in s.columns]}
    _, rows = rows_of(text(raw, rel))
    if len(rows) < 2:
        raise c.ToolError('PARSE_ERROR', '没有数据行：' + rel)
    cols = scope(rows)
    if cols:
        return {'format': 'twincat_scope', 'sha256': digest, 'rows': max(len(x['t']) for x in cols), 'columns': [dict(x, numeric=True) for x in cols]}
    head, body, out = rows[0], rows[1:], []
    for k, h in enumerate(head):
        col = [r[k] if k < len(r) else '' for r in body]
        num = [number(x) for x in col]
        ok = sum(v is not None for v in num)
        if ok and all(v is not None or x == '' for v, x in zip(num, col)):
            out.append({'name': h, 'numeric': True, 'v': [math.nan if v is None else v for v in num]})
        else:
            out.append({'name': h, 'numeric': False, 'v': col})
    return {'format': 'csv', 'sha256': digest, 'rows': len(body), 'columns': out}


def col(tab, name):
    """A column by its exact name, else by the only name that contains the text."""
    cs = tab['columns']
    hit = [x for x in cs if x['name'] == name or x.get('symbol') == name] or [x for x in cs if name.lower() in x['name'].lower()]
    if len(hit) != 1:
        raise c.ToolError('OBJECT_NOT_FOUND', ('没有这一列：' if not hit else '有多列匹配：') + name, '现有：' + '、'.join(x['name'] for x in (hit or cs)[:40]))
    return hit[0]
