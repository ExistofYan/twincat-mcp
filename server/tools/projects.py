"""L1: read staged copies (projects/) and working copies (workspace/)."""
import os, re, difflib, itertools
from pathlib import Path
import common as c
from lib import fs, st, tcobj, plcproj, cache
from lib.tcobj import tree      # kept for older extensions/tests

FILE = c.S('相对路径，来自 project_list；工作区文件以 workspace/ 开头')
BASE = fs.AREAS['projects']


def load(file):
    """Compatibility helper for extensions: returns (text, sha256)."""
    return fs.load(file)


def sections(file):
    """(declaration, st_implementation, sha256, parsed_object_or_None)."""
    text, digest = fs.load(file)
    low = file.lower()
    if low.endswith('.st'):
        ends = list(re.finditer(r'(?i)\bEND_VAR\b', text))
        cut = ends[-1].end() if ends else 0
        return text[:cut], text[cut:].lstrip('\r\n'), digest, None
    if not low.endswith(('.tcpou', '.tcgvl', '.tcdut', '.tcio', '.tcitf')):
        raise c.ToolError('NOT_A_SOURCE', '需要 PLC 源文件（.TcPOU .TcGVL .TcDUT .TcIO .st）',
                          '工程文件请用 project_summary 或 plc_project_tree')
    obj = tcobj.parse(text)
    impl = obj.get('implementation') or {}
    return obj['declaration'], impl.get('text', ''), digest, obj


def find_plcproj(rel):
    """Accept .plcproj, .tsproj or .sln and return the .plcproj path."""
    low = rel.lower()
    if low.endswith('.plcproj'):
        return fs.resolve(rel)[2]
    if low.endswith('.sln'):
        text, _ = fs.load(rel)
        ts = [fs.join(rel, x) for x in re.findall(r'(?m)^Project\(.*?=\s*"[^"]*",\s*"([^"]+\.tsproj)"', text)]
        if not ts:
            raise c.ToolError('NOT_A_PROJECT', '解决方案中没有 TwinCAT 项目 (.tsproj)')
        rel, low = ts[0], ts[0].lower()
    if low.endswith('.tsproj'):
        text, _ = fs.load(rel)
        root = tcobj.tree(text)
        plcs = [p.get('PrjFilePath') for p in root.iter() if tcobj.local(p.tag) == 'Project' and p.get('PrjFilePath')]
        if not plcs:
            raise c.ToolError('NOT_A_PROJECT', 'TwinCAT 项目中没有 PLC 工程')
        if len(plcs) > 1:
            raise c.ToolError('AMBIGUOUS', '有多个 PLC 工程，请直接给出 .plcproj 路径',
                              candidates=[fs.join(rel, p) for p in plcs])
        return fs.join(rel, plcs[0])
    raise c.ToolError('NOT_A_PROJECT', '需要 .plcproj、.tsproj 或 .sln')


def project_objects(project):
    """Load every compiled object of a PLC project. Returns (plcproj_rel, info, [(rel, obj or error)])."""
    pp = find_plcproj(project)
    text, _ = fs.load(pp)
    info = plcproj.info(text)
    items = []
    files = fs.Batch(pp)
    for comp in info['compiles']:
        inc = comp['include']
        try:
            rel = files.join(pp, inc)
        except c.ToolError as e:
            items.append((inc, {'error': e.error}))
            continue
        if not inc.lower().endswith(('.tcpou', '.tcgvl', '.tcdut', '.tcio', '.tctto', '.tcitf')):
            items.append((rel, {'skipped': True}))
            continue
        try:
            t, digest = files.load(rel)
            obj = cache.parse(rel, t, digest)
            obj['sha256'] = digest
            items.append((rel, obj))
        except c.ToolError as e:
            items.append((rel, {'error': e.code + ' ' + e.error}))
    return pp, info, items


@c.tool('project_list', '列出 projects（只读副本）、workspace（工作副本）或外部工程目录（@名称，在 settings.json 的 project_roots 中配置）里的 TwinCAT 文件，最多 500 个，并单独列出 .sln 和已配置的外部目录。',
        params={'area': c.S('projects、workspace 或 @名称，默认 projects', 31, pattern=r'projects|workspace|@[A-Za-z0-9_]{1,30}'),
                'folder': c.S('只列这个子文件夹，如 Line1', 200)}, group='project')
def listing(area='projects', folder=None):
    base = fs.base_of(area)
    if area in fs.AREAS:
        base.mkdir(exist_ok=True)
    if fs.linked(base):
        raise c.ToolError('PATH_NOT_ALLOWED', '不能使用链接目录')
    start = base
    if folder:
        _, start, _ = fs.resolve((area + '/' if area != 'projects' else '') + folder, allow_dir=True, kinds=None)
        if not start.is_dir():
            raise c.ToolError('PATH_NOT_ALLOWED', '不是文件夹：' + folder)
    items, slns = [], []
    roots = {k: str(v) for k, v in fs.roots().items()}
    for dirpath, dirs, files in os.walk(start):
        here = None                                       # links are left out, so one look per folder is enough
        dirs[:] = sorted(d for d in dirs if not d.startswith(('.', '_')) and not fs.linked(Path(dirpath) / d))
        for f in sorted(files):
            p = Path(dirpath) / f
            if p.suffix.lower() in fs.ALL and not fs.linked(p):
                if here is None:
                    here = fs.rel_of(p)[:-len(f)]
                rel = here + f
                items.append(rel)
                if p.suffix.lower() == '.sln':
                    slns.append(rel)
                if len(items) >= 500:
                    return {'area': area, 'files': items, 'solutions': slns, 'limit': 500, 'external_roots': roots,
                            'hint': '文件太多，用 folder 参数只列某个子文件夹'}
    return {'area': area, 'files': items, 'solutions': slns, 'external_roots': roots}


@c.tool('project_summary', '解析 sln、tsproj、plcproj 或 PLC 源文件，给出类型、引用和文件指纹。', ('file',),
        params={'file': FILE}, group='project')
def summary(file):
    text, digest = fs.load(file)
    low = file.lower()
    out = {'file': fs.resolve(file)[2], 'sha256': digest, 'lines': len(text.splitlines())}
    if low.endswith('.sln'):
        refs = re.findall(r'(?m)^Project\(.*?=\s*"[^"]*",\s*"([^"]+)"', text)
        out.update(kind='solution', references=refs[:200])
    elif low.endswith('.st'):
        out.update(kind='st', header=st.header(text))
    elif low.endswith('.plcproj'):
        info = plcproj.info(text)
        out.update(kind='plc_project', name=info['name'], objects=len(info['compiles']),
                   libraries=[l['name'] for l in info['libraries']], references=[x['include'] for x in info['compiles']][:200])
    elif low.endswith(('.tsproj', '.xti')):
        root = tcobj.tree(text)
        refs = [x.get('PrjFilePath') or x.get('File') for x in root.iter() if x.get('PrjFilePath') or x.get('File')]
        out.update(kind='twincat_project', tc_version=root.get('TcVersion'), references=refs[:200])
    else:
        obj = tcobj.parse(text)
        out.update(kind=obj.get('kind') or obj['tag'], name=obj['name'],
                   members=[f'{ch["kind"]} {ch["name"]}' for ch in obj['children']])
    return out


@c.tool('plc_read', '读取 PLC 源文件：声明、ST 实现，以及方法/动作/属性的代码。也能读 .TcTTO、.TcVMO、.TcGTLO、.plcproj 等工程文件的原文。每段限 12000 字符；代码更长时用 part 和 start、end 按行读取。', ('file',),
        params={'file': FILE, 'member': c.S('只读某个方法/动作/属性的名字，可选'), 'part': c.S('只读这一部分：declaration 声明、implementation 实现、get/set 属性的实现、file 文件原文（XML）',
                                                                             enum=('declaration', 'implementation', 'get', 'set', 'file')),
                'start': c.I('起始行，默认 1（行号从所选部分的第一行算起）', 1), 'end': c.I('结束行，默认到末尾', 1)}, group='project')
def read(file, member=None, part=None, start=None, end=None):
    from tools import xmltool
    if Path(file).suffix.lower() in xmltool.READ:                # tasks, text lists, visualization manager, project files: their text
        return xmltool.view(file, start, end)
    if part or start or end:
        return _lines(file, member, part or 'implementation', start or 1, end)
    dec, impl, digest, obj = sections(file)
    lim = 12000
    out = {'file': fs.resolve(file)[2], 'sha256': digest}
    trunc = False
    if obj is None:
        return dict(out, kind='st', declaration=dec[:lim], implementation=impl[:lim], truncated=max(len(dec), len(impl)) > lim)
    out.update(kind=obj.get('kind'), name=obj['name'],
               language=(obj.get('implementation') or {}).get('lang'))
    if member:
        ch = next((x for x in obj['children'] if x['name'].lower() == member.lower()), None)
        if not ch:
            raise c.ToolError('OBJECT_NOT_FOUND', f'没有成员 {member}',
                              '可用：' + ', '.join(x['name'] for x in obj['children']) if obj['children'] else '该对象没有方法/动作')
        out['member'] = _member(ch, lim)
        return out
    out['declaration'] = dec[:lim]
    out['implementation'] = impl[:lim]
    trunc = max(len(dec), len(impl)) > lim
    total = len(out['declaration']) + len(out['implementation'])
    members = []
    for ch in obj['children']:
        m = _member(ch, lim)
        size = len(m.get('declaration', '')) + len(m.get('implementation', ''))
        if total + size > 40000:
            members.append({'kind': ch['kind'], 'name': ch['name'], 'omitted': True})
            trunc = True
            continue
        total += size
        members.append(m)
    out['members'] = members
    out['truncated'] = trunc
    return out


def _lines(file, member, part, start, end):
    dec, impl, digest, obj = sections(file)
    if part == 'file':
        if member:
            raise c.ToolError('INVALID_ARGS', 'part="file" 读取整个文件，不使用 member')
        text = fs.load(file)[0]
    else:
        node = {'declaration': dec, 'implementation': {'text': impl}}
        if member:
            node = next((x for x in (obj or {}).get('children', []) if x['name'].lower() == member.lower()), None)
            if node is None:
                raise c.ToolError('OBJECT_NOT_FOUND', '没有成员 ' + member)
        if part in ('get', 'set'):
            if part not in node:
                raise c.ToolError('OBJECT_NOT_FOUND', '没有 ' + part, '用 member 指定一个有该访问器的属性')
            text = (node[part].get('implementation') or {}).get('text', '')
        else:
            text = node.get('declaration') or '' if part == 'declaration' else (node.get('implementation') or {}).get('text', '')
    rows = text.split('\n')
    if rows and rows[-1] == '' and len(rows) > 1:
        rows.pop()
    end = min(end or len(rows), len(rows))
    if start > end:
        raise c.ToolError('INVALID_ARGS', f'行号应在 1–{len(rows)} 之间且 start 不大于 end')
    size, last = 0, start - 1
    for i in range(start, end + 1):
        size += len(rows[i - 1]) + 1
        if size > 30000 and i > start:
            break
        last = i
    out = {'file': fs.resolve(file)[2], 'sha256': digest, 'member': member, 'part': part, 'start': start, 'end': last, 'total_lines': len(rows), 'text': '\n'.join(rows[start - 1:last])}
    if last < end:
        out.update(truncated=True, next_start=last + 1)
    return out


def _member(ch, lim):
    m = {'kind': ch['kind'], 'name': ch['name']}
    if ch.get('declaration'):
        m['declaration'] = ch['declaration'][:lim]
    im = ch.get('implementation') or {}
    if im:
        m['language'] = im.get('lang')
        m['implementation'] = im.get('text', '')[:lim]
    for acc in ('get', 'set'):
        if acc in ch:
            m[acc] = {'declaration': ch[acc]['declaration'][:lim],
                      'implementation': (ch[acc].get('implementation') or {}).get('text', '')[:lim]}
    return m


@c.tool('plc_variables', '提取 VAR 区变量：名称、类型、作用域、AT 地址、初值、行号，最多 500 条。含方法内变量。', ('file',),
        params={'file': FILE}, group='project')
def variables(file):
    dec, impl, digest, obj = sections(file)
    out = st.vars_of(dec)
    if obj:
        for ch in obj['children']:
            for v in st.vars_of(ch.get('declaration', '')):
                v['member'] = ch['name']
                out.append(v)
    if obj and obj.get('kind') == 'ENUM':
        return {'file': fs.resolve(file)[2], 'kind': 'ENUM', 'members': st.enum_members(dec)}
    if obj and obj.get('kind') in ('STRUCT', 'UNION'):
        return {'file': fs.resolve(file)[2], 'kind': obj['kind'], 'members': st.struct_members(dec)}
    return {'file': fs.resolve(file)[2], 'variables': out[:500], 'count': len(out), 'truncated': len(out) > 500}


@c.tool('project_diff', '对比两个文件（可一个在 projects、一个在 workspace），返回 unified diff 前 12000 字符。',
        ('before', 'after'), params={'before': FILE, 'after': FILE}, group='project')
def diff(before, after):
    from lib import cpp
    a, b = [(cpp.load if fs.split(f)[1][-1].lower().endswith(tuple(cpp.SOURCES)) else fs.load)(f)[0].splitlines() for f in (before, after)]
    if max(len(a), len(b)) > 20000:
        raise c.ToolError('FILE_TOO_LARGE', '对比仅支持每份 20000 行以内')
    lines = list(itertools.islice(difflib.unified_diff(a, b, before, after, lineterm=''), 600))
    s = '\n'.join(lines)
    added = sum(1 for l in lines if l.startswith('+') and not l.startswith('+++'))
    removed = sum(1 for l in lines if l.startswith('-') and not l.startswith('---'))
    return dict(diff=s[:12000], added=added, removed=removed, identical=not lines,
                truncated=len(s) > 12000 or len(lines) == 600)
