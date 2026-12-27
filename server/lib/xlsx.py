"""Streaming reader for the active sheet of a workbook (cached values only; formulas are never calculated)."""
import array, hashlib, io, json, math, os, posixpath, re, time, zipfile
from xml.etree import ElementTree as ET
import common as c

VERSION = 'xlsx-3'
CELL = re.compile(rb'<c r="([A-Z]+)(\d+)"(?: s="\d+")?(?: t="(\w+)")?(?:/>|>(?:<f\b[^>]*?(?:/>|>([^<]*)</f>))?(?:<v>([^<]*)</v>)?(<is>.*?</is>)?</c>)', re.S)
MAX_CELLS = 30_000_000
LIMIT_FILES, LIMIT_TOTAL, LIMIT_ONE, LIMIT_RATIO = 5000, 1_500_000_000, 400_000_000, 400
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def open_zip(source):
    """ZipFile over a path or bytes, refused when it would unpack to an unreasonable size."""
    try:
        z = zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source)
    except (zipfile.BadZipFile, OSError) as e:
        raise c.ToolError('PARSE_ERROR', '不是有效的 Office 文件：' + type(e).__name__)
    infos = z.infolist()
    total = sum(i.file_size for i in infos)
    for i in infos:
        bad = i.file_size > LIMIT_ONE or (i.file_size > 10_000_000 and i.file_size > LIMIT_RATIO * max(1, i.compress_size))
        if bad or '..' in i.filename.split('/') or i.filename.startswith(('/', '\\')):
            raise c.ToolError('FILE_TOO_LARGE', '压缩包内容异常，已拒绝解包：' + i.filename)
    if len(infos) > LIMIT_FILES or total > LIMIT_TOTAL:
        raise c.ToolError('FILE_TOO_LARGE', f'解包后过大（{len(infos)} 个文件，{total} 字节）')
    return z


def xml(data):
    if b'<!DOCTYPE' in data[:2000] or b'<!ENTITY' in data[:4000]:
        raise c.ToolError('PARSE_ERROR', 'XML 含实体定义，已拒绝')
    return ET.fromstring(data)


def rels(z, part):
    """{rId: {'type', 'target', 'external'}} of a package part."""
    d, n = posixpath.split(part)
    name = f'{d}/_rels/{n}.rels' if d else f'_rels/{n}.rels'
    out = {}
    if name not in z.namelist():
        return out
    for r in xml(z.read(name)):
        ext = r.get('TargetMode') == 'External'
        t = r.get('Target') or ''
        out[r.get('Id')] = {'type': (r.get('Type') or '').rsplit('/', 1)[-1], 'external': ext,
                            'target': t if ext else (t.lstrip('/') if t.startswith('/') else posixpath.normpath(posixpath.join(d, t)))}
    return out


def _local(tag):
    return tag.rsplit('}', 1)[-1]


def col_no(letters):
    n = 0
    for ch in letters:
        n = n * 26 + (ch - 64 if isinstance(ch, int) else ord(ch) - 64)
    return n - 1


class Sheet:
    """columns: [{'name', 'data': array('d') or list, 'numeric': bool}], rows below the header row."""
    __slots__ = ('name', 'columns', 'rows', 'header_row', 'formulas', 'missing', 'content_hash', 'sheets', 'active', 'seconds', 'macros', 'external', 'from_cache')

    def col(self, i):
        return self.columns[i]['data']


def _strings(z):
    if 'xl/sharedStrings.xml' not in z.namelist():
        return []
    out = []
    for _, e in ET.iterparse(z.open('xl/sharedStrings.xml')):
        if _local(e.tag) == 'si':
            out.append(''.join(t.text or '' for t in e.iter() if _local(t.tag) == 't'))
            e.clear()
    return out


def _cells_fast(stream, prefix_ok):
    """(row, col, type, has_formula, value) from the usual Excel layout; raises ValueError for any other."""
    if not prefix_ok:
        raise ValueError
    tail = b''
    while True:
        chunk = stream.read(4 << 20)
        buf = tail + chunk
        cut = buf.rfind(b'</row>') + 6 if chunk else len(buf)
        if cut < 6:
            tail = buf
            continue
        part, tail = buf[:cut], buf[cut:]
        n = 0
        for m in CELL.finditer(part):
            n += 1
            col, row, typ, f, v, inline = m.groups()
            if inline:
                yield int(row), col, b'inline', False, re.sub(rb'<[^>]+>', b'', inline)
            else:
                yield int(row), col, typ, f is not None, v
        if n != part.count(b'<c '):
            raise ValueError
        if not chunk:
            return


def _cells_slow(stream):
    for _, e in ET.iterparse(stream):
        if _local(e.tag) == 'c':
            m = re.match(r'([A-Z]+)(\d+)$', e.get('r') or '')
            kids = {_local(x.tag): x for x in e}
            v = kids['v'].text if 'v' in kids else ''.join(t.text or '' for t in kids['is'].iter() if _local(t.tag) == 't') if 'is' in kids else None
            if m:
                yield int(m[2]), m[1].encode(), (b'inline' if 'is' in kids else (e.get('t') or '').encode() or None), 'f' in kids, v.encode() if v is not None else None
        elif _local(e.tag) == 'row':
            e.clear()


def _load(data):
    z = open_zip(data)
    names = z.namelist()
    if 'xl/workbook.xml' not in names:
        raise c.ToolError('PARSE_ERROR', '不是 Excel 工作簿（缺少 xl/workbook.xml）')
    wb = xml(z.read('xl/workbook.xml'))
    rl = rels(z, 'xl/workbook.xml')
    sheets = [(e.get('name'), rl.get(e.get(R + 'id'), {}).get('target')) for e in wb.iter() if _local(e.tag) == 'sheet']
    view = next((e for e in wb.iter() if _local(e.tag) == 'workbookView'), None)
    active = int(view.get('activeTab') or 0) if view is not None else 0
    if not sheets or active >= len(sheets) or sheets[active][1] not in names:
        raise c.ToolError('PARSE_ERROR', '找不到活动工作表')
    strings = _strings(z)

    def run(cells):
        cols, header, formulas, missing, digest, count = {}, None, 0, 0, hashlib.sha256(), 0
        head, cur, vals = [], None, {}

        def flush(row, vals):
            nonlocal header
            if not vals:
                return
            digest.update(repr(sorted(vals.items())).encode())
            if header is None:
                texts = sum(isinstance(v, str) for v in vals.values())
                if texts * 2 > len(vals):              # heading rows; the last one before the data names the columns
                    head.append((row, vals))
                    if len(head) < 20:
                        return
                header = head[-1][0] if head else 0
                if texts * 2 > len(vals):
                    return
            for k, v in vals.items():
                cl = cols.setdefault(k, {'rows': [], 'v': []})
                cl['rows'].append(row)
                cl['v'].append(v)
        for row, col, typ, f, v in cells:
            count += 1
            if count > MAX_CELLS:
                raise c.ToolError('FILE_TOO_LARGE', '工作表单元格过多')
            if row != cur:
                flush(cur, vals)
                cur, vals = row, {}
            formulas += f
            if v is None:
                missing += f                            # a formula without cached value stays missing, it is not 0
                continue
            if typ is None or typ == b'n':
                vals[col_no(col)] = float(v)
            elif typ == b's':
                vals[col_no(col)] = strings[int(v)]
            elif typ == b'b':
                vals[col_no(col)] = v == b'1'
            else:
                vals[col_no(col)] = (v or b'').decode('utf-8')
        flush(cur, vals)
        if header is None:                              # nothing but headings: a text table
            header = head[0][0] if head else 0
            for row, vs in head[1:]:
                for k, v in vs.items():
                    cl = cols.setdefault(k, {'rows': [], 'v': []})
                    cl['rows'].append(row); cl['v'].append(v)
            head = head[:1]
        return cols, header, (head[-1][1] if head else {}), formulas, missing, digest.hexdigest()
    part = sheets[active][1]
    start = z.open(part).read(2000)
    try:
        got = run(_cells_fast(z.open(part), b'<worksheet' in start and b'<sheetData' in start or b'<worksheet ' in start))
    except (ValueError, IndexError):
        got = run(_cells_slow(z.open(part)))
    cols, header, titles, formulas, missing, digest = got
    s = Sheet()
    s.name, s.header_row, s.formulas, s.missing, s.content_hash = sheets[active][0], header, formulas, missing, digest
    s.sheets, s.active = [n for n, _ in sheets], active
    s.macros = sorted(n for n in names if n.lower().endswith('vbaproject.bin'))
    s.external = sum(1 for n in names if n.startswith('xl/externalLinks/') and n.endswith('.xml'))
    last = max((cl['rows'][-1] for cl in cols.values()), default=header)
    s.rows = last - header
    s.columns = []
    for k in range(max(list(cols) + list(titles) + [-1]) + 1):
        cl = cols.get(k, {'rows': [], 'v': []})
        numeric = bool(cl['v']) and all(type(v) is float for v in cl['v'])
        if numeric:
            if len(cl['v']) == s.rows:
                data = array.array('d', cl['v'])
            else:                                       # empty cells are NaN and stay visible as gaps
                data = array.array('d', [math.nan]) * s.rows
                for r, v in zip(cl['rows'], cl['v']):
                    data[r - header - 1] = v
        else:
            data = [None] * s.rows
            for r, v in zip(cl['rows'], cl['v']):
                data[r - header - 1] = v
        t = titles.get(k)
        s.columns.append({'name': str(t).strip() if t is not None else '', 'data': data, 'numeric': numeric})
    return s


# ------------------------------------------------------------------ cache
def _cache_dir():
    d = c.output_dir() / 'cache' / 'sheets'
    d.mkdir(parents=True, exist_ok=True)
    return d


def _store(path, s):
    meta = {k: getattr(s, k) for k in Sheet.__slots__ if k not in ('columns', 'seconds', 'from_cache')}
    meta['columns'] = [{'name': x['name'], 'numeric': x['numeric'], 'data': None if x['numeric'] else x['data']} for x in s.columns]
    tmp = path.with_suffix(f'.{os.getpid()}.tmp')
    with open(tmp, 'wb') as f:
        head = json.dumps(meta, ensure_ascii=False).encode()
        f.write(len(head).to_bytes(8, 'little') + head)
        for x in s.columns:
            if x['numeric']:
                f.write(x['data'].tobytes())
    os.replace(tmp, path)


def _restore(path):
    with open(path, 'rb') as f:
        meta = json.loads(f.read(int.from_bytes(f.read(8), 'little')))
        s = Sheet()
        for k, v in meta.items():
            setattr(s, k, v)
        for x in s.columns:
            if x['numeric']:
                x['data'] = array.array('d')
                x['data'].fromfile(f, s.rows)
    return s


def load(data, digest):
    """Sheet for workbook bytes. data may be a function, so that a cache hit does not unpack anything."""
    t = time.monotonic()
    path = _cache_dir() / f'{digest[:40]}.{VERSION}.bin'
    try:
        s = _restore(path)
        s.from_cache = True
    except (OSError, ValueError, EOFError, KeyError):
        s = _load(data() if callable(data) else data)
        s.from_cache = False
        _store(path, s)
    s.seconds = time.monotonic() - t
    return s
