"""L1: project-wide analysis — structure, cross reference, call graph, search, system config, checks."""
import collections, functools, re, time
import common as c
from lib import fs, st, tcobj
from tools.projects import project_objects, find_plcproj, sections

PROJECT = c.S('PLC 工程：.plcproj，或含唯一 PLC 的 .tsproj / .sln（相对路径）')
STD_FUNCS = {'MIN', 'MAX', 'ABS', 'SQRT', 'SIN', 'COS', 'TAN', 'ASIN', 'ACOS', 'ATAN', 'EXP', 'LN', 'LOG', 'EXPT',
             'TRUNC', 'LIMIT', 'SEL', 'MUX', 'SHL', 'SHR', 'ROL', 'ROR', 'LEN', 'LEFT', 'RIGHT', 'MID', 'CONCAT',
             'INSERT', 'DELETE', 'REPLACE', 'FIND', 'ADR', 'SIZEOF', 'REF', 'MEMCPY', 'MEMSET', 'MEMCMP'}


_ARRAY_OF = re.compile(r'(?i)^\s*ARRAY\s*\[[^\]]*\]\s*OF\s+')
_POINTER_TO = re.compile(r'(?i)^\s*(POINTER|REFERENCE)\s+TO\s+')


@functools.lru_cache(maxsize=8192)
def _base_type(t):
    t = _ARRAY_OF.sub('', t or '')
    t = _POINTER_TO.sub('', t)
    return t.strip().split('(')[0].strip()


def _objects(project):
    if isinstance(project, tuple):            # already read by the caller
        return project
    pp, info, items = project_objects(project)
    good = [(rel, o) for rel, o in items if 'tag' in o]
    errs = [{'file': rel, 'problem': o.get('error')} for rel, o in items if o.get('error')]
    return pp, info, good, errs


# ------------------------------------------------------------------ structure
@c.tool('plc_project_tree', '列出 PLC 工程结构：全部 POU/GVL/DUT/接口（类型、语言、方法、继承）、任务及其调用的程序、库引用。',
        ('project',), params={'project': PROJECT}, group='project')
def project_tree(project):
    pp, info, objs, errs = _objects(project)
    out, tasks, counts = [], [], {}
    for rel, o in objs:
        if o['tag'] == 'Task':
            t = o['task']
            us = int(t['cycle_us']) if t['cycle_us'].isdigit() else None
            tasks.append({'name': o['name'], 'file': rel, 'priority': t['priority'],
                          'cycle_ms': us / 1000 if us is not None else None, 'calls': t['calls']})
            continue
        kind = o.get('kind') or o['tag']
        counts[kind] = counts.get(kind, 0) + 1
        d = {'name': o['name'], 'kind': kind, 'file': rel}
        lang = (o.get('implementation') or {}).get('lang')
        if lang: d['language'] = lang
        for k in ('extends', 'implements', 'return_type'):
            if o.get(k): d[k] = o[k]
        if o['children']:
            d['members'] = [f'{ch["kind"]} {ch["name"]}' for ch in o['children']]
        out.append(d)
    return {'plcproj': pp, 'name': info['name'], 'counts': counts, 'objects': out, 'tasks': tasks,
            'libraries': info['libraries'], 'folders': info['folders'], 'unreadable': errs}


# ------------------------------------------------------------------ xref
def _parts(rel, o):
    for label, dec, impl in tcobj.all_code(o):
        yield label, 'declaration', dec
        if impl:
            yield label, 'implementation', impl


@c.tool('plc_xref', '变量/符号交叉引用：在整个 PLC 工程中查找 name 出现的位置，标注声明、读、写、调用、参数名。支持 GVL_IO.bStart 形式；只写 bStart 时也包括 GVL_IO.bStart、fbA.bStart 这类带前缀的引用，并按前缀分别计数。',
        ('project', 'name'), params={'project': PROJECT, 'name': c.S('标识符，如 bStart、GVL_IO.bStart、fbAxis.M_Reset', 120,
                                                                     pattern=r'[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*'),
                                     'limit': c.I('最多返回条数，默认 300', 1, 1000)}, group='project')
def xref_tool(project, name, limit=300):
    return xref(project, name, limit)


def xref(project, name, limit=300, qualified=True):
    pp, info, objs, errs = _objects(project)
    pieces = name.split('.')
    bare = qualified and len(pieces) == 1
    pat = re.compile((r'(?<![A-Za-z0-9_.])((?:[A-Za-z_]\w*(?:\s*\[[^\]\n]*\]|\s*\([^()\n]*\)|\^)*\s*\.\s*)*)' if bare else r'(?<![A-Za-z0-9_.])') + r'\s*\.\s*'.join(re.escape(p) for p in pieces) + r'(?![A-Za-z0-9_])', re.I)
    hits, counts, last, names = [], {}, pieces[-1].lower(), {}
    for rel, o in objs:
        for label, part, text in _parts(rel, o):
            clean = st.clean(text)
            if clean.isascii() and last not in st.folded(clean):
                continue
            raw = text.splitlines()
            own = part == 'declaration' and not label and len(pieces) > 1 and o['name'].lower() == pieces[-2].lower()       # GVL_X.a is declared as a
            for m in (re.finditer(rf'(?im)(?<![\w.]){re.escape(pieces[-1])}(?=\s*(?:,|:(?!=)|AT\b))', clean) if own else pat.finditer(clean)):
                full = re.sub(r'\s+', '', m[0]) if bare and not own and m[1] else None
                line = st.line_of(clean, m.start())
                if part == 'declaration':
                    kind = 'declare'
                else:
                    before = clean[:m.start()].rstrip()
                    after = clean[m.end():]
                    if re.match(r'(?:\s*\.\s*\w+|\s*\[[^\]]*\])*\s*:=', after):
                        kind = 'param' if before.endswith(('(', ',')) else 'write'
                    elif re.match(r'(?:\s*\.\s*\w+)*\s*\(', after):
                        kind = 'call'
                    elif before.endswith('=>'):
                        kind = 'write'
                    else:
                        kind = 'read'
                counts[kind] = counts.get(kind, 0) + 1
                if bare:
                    k = re.sub(r'\[[^\]]*\]|\([^()]*\)', '', full or name).lower()
                    names.setdefault(k, [full or name, 0])[1] += 1
                if len(hits) < limit:
                    code = raw[line - 1].strip()[:160] if line - 1 < len(raw) else ''
                    hits.append({'file': rel, 'object': o['name'], 'member': label or None, 'part': part,
                                 'line': line, 'kind': kind, 'code': code, **({'as': full} if full else {})})
    total = sum(counts.values())
    via = _aliases(objs, pieces)
    return {'name': name, 'total': total, 'counts': counts, 'hits': hits, 'truncated': total > len(hits), **({'written_as': {a: n for a, n in names.values()}} if len(names) > 1 else {}), **({'indirect': via[:100]} if via else {}),
            'note': '基于文本规则：write/param 需结合代码确认；库中的引用不在范围内' + ('。indirect 是经引用、指针或整个结构赋值到达的位置，是否真的写到这个成员要结合代码确认' if via else '')}


def _aliases(objs, pieces):
    """Places that can reach a variable without naming it: a reference or pointer to it or to the structure around it, and copies of the whole structure."""
    out, whole, tail = [], [r'\s*\.\s*'.join(map(re.escape, pieces[:n])) for n in range(len(pieces), 0, -1)], pieces[-1]
    take = re.compile(r'(?i)(?<![\w.])([A-Za-z_][\w.]*)\s*(REF=\s*|:=\s*ADR\s*\(\s*)(?:' + '|'.join(whole) + r')(?:\s*\[[^\]]*\])?\s*(?=[;,)])')
    copy = re.compile(r'(?i)(?:^|(?<=;)|(?<=\bTHEN)|(?<=\bELSE))\s*(?:' + '|'.join(whole[1:]) + r')(?:\s*\[[^\]]*\])?\s*:=(?!=)', re.M) if len(pieces) > 1 else None
    found = []
    for rel, o in objs:
        for label, part, text in _parts(rel, o):
            if part == 'declaration':
                continue
            clean = st.clean(text)
            raw = text.splitlines()
            at = lambda i: {'file': rel, 'object': o['name'], 'member': label or None, 'line': st.line_of(clean, i), 'code': raw[st.line_of(clean, i) - 1].strip()[:160]}
            for m in take.finditer(clean):
                kind = 'reference' if m[2].upper().startswith('REF') else 'pointer'
                out.append(dict(at(m.start(1)), how='取引用' if kind == 'reference' else '取地址', alias=m[1]))
                found.append((o['name'], m[1], kind))
            for m in copy.finditer(clean) if copy else ():
                out.append(dict(at(m.end() - 1), how='给整个结构赋值，成员同时被写'))
    for owner, alias, kind in dict.fromkeys(found):
        last = alias.split('.')[-1]
        pat = re.compile(r'(?i)(?<![\w])' + re.escape(last) + (r'\s*\^' if kind == 'pointer' else '') + r'(?:\s*\[[^\]]*\])?((?:\s*\.\s*\w+)*)\s*:=(?!=)')
        for rel, o in objs:
            for label, part, text in _parts(rel, o):
                if part == 'declaration' or o['name'] != owner and '.' not in alias and not re.search(r'(?i)\b' + re.escape(last) + r'\b', o.get('declaration') or ''):
                    continue
                clean = st.clean(text)
                raw = text.splitlines()
                for m in pat.finditer(clean):
                    path = m[1].replace(' ', '')
                    if path and not (path.lower().endswith('.' + tail.lower()) or len(pieces) == 1):
                        continue
                    n = st.line_of(clean, m.start())
                    out.append({'file': rel, 'object': o['name'], 'member': label or None, 'line': n, 'code': raw[n - 1].strip()[:160], 'how': '经别名写入', 'alias': alias, 'undecided': True})
    return out


# ------------------------------------------------------------------ call graph
def _symbols(objs):
    pous, gvls, types = {}, {}, set()
    for rel, o in objs:
        k = o.get('kind')
        if o['tag'] == 'POU' and k in ('PROGRAM', 'FUNCTION_BLOCK', 'FUNCTION'):
            pous[o['name'].upper()] = (o['name'], k, rel)
        elif o['tag'] == 'GVL':
            gvls[o['name'].upper()] = (o['name'], rel, st.vars_of(o['declaration']))
        elif o['tag'] in ('DUT', 'Itf'):
            types.add(o['name'].upper())
    return pous, gvls, types


_CALLED = re.compile(r'\b([A-Za-z_]\w*)(?:\s*\.\s*([A-Za-z_]\w*))?\s*\(')
_DOTTED = re.compile(r'\b([A-Za-z_]\w*)\s*\.')
_MEMBERS = re.compile(r'\b([A-Za-z_]\w*)\s*\.\s*[A-Za-z_]\w*')
_USES, _FOUND = {}, {}          # source text -> what it uses; source text and surroundings -> findings
KEEP = 6000


def _remember(store, key, value):
    if len(store) >= KEEP:
        for old in list(store)[:KEEP // 4]:
            store.pop(old, None)
    store[key] = value
    return value


def _uses(o):
    """(local variables with their type, calls, names before a dot, names with a member) of one object, from its text alone."""
    code = tuple(tcobj.all_code(o))
    got = _USES.get(code)
    if got is None:
        local, called, dotted, members = {}, {}, {}, set()
        for _, dec, _ in code:
            for v in st.vars_of(dec):
                local[v['name'].upper()] = _base_type(v['type'])
        for _, _, impl in code:
            text = st.clean(impl)
            called.update(((m[1].upper(), m[2] or ''), 1) for m in _CALLED.finditer(text))
            dotted.update((m[1].upper(), 1) for m in _DOTTED.finditer(text))
            members.update(m[1].upper() for m in _MEMBERS.finditer(text))
        got = _remember(_USES, code, (local, tuple(called), tuple(dotted), members))
    return got


@c.tool('plc_callgraph', 'PLC 调用关系：任务→程序、程序/功能块→实例化的功能块、调用的函数和方法、使用的 GVL；列出未被引用的 POU。',
        ('project',), params={'project': PROJECT}, group='project')
def callgraph(project):
    pp, info, objs, errs = _objects(project)
    pous, gvls, types = _symbols(objs)
    edges, seen, referenced = [], set(), set()

    def edge(a, b, kind):
        key = (a, b, kind)
        if key not in seen:
            seen.add(key)
            edges.append({'from': a, 'to': b, 'kind': kind})
            referenced.add(b.split('.')[0].upper())

    roots = []
    for rel, o in objs:
        if o['tag'] == 'Task':
            for call in o['task']['calls']:
                edge('TASK ' + o['name'], call, 'task_calls')
                roots.append(call)
            continue
        if o['tag'] != 'POU':
            continue
        src = o['name']
        local, called, dotted, members = _uses(o)
        for typ in local.values():
            tu = typ.upper()
            if tu in pous and pous[tu][1] == 'FUNCTION_BLOCK':
                edge(src, pous[tu][0], 'instantiates')
            elif tu in st.STD_FBS:
                edge(src, typ, 'instantiates_std')
            elif tu in types:
                edge(src, typ, 'uses_type')
        for a, b in called:
            if a in pous and not b and pous[a][1] in ('FUNCTION', 'PROGRAM'):
                edge(src, pous[a][0], 'calls')
            elif a in local:
                target = local[a]
                edge(src, f'{target}.{b}' if b else target, 'calls_method' if b else 'calls_instance')
        for a in dotted:
            if a in gvls:
                edge(src, gvls[a][0], 'uses_gvl')
            elif a in pous and pous[a][1] == 'PROGRAM' and a != src.upper():
                edge(src, pous[a][0], 'accesses_program')
        referenced |= members & types
    nodes = [{'name': n, 'kind': k, 'file': r} for n, k, r in pous.values()]
    nodes += [{'name': n, 'kind': 'GVL', 'file': r} for n, r, _ in gvls.values()]
    unref = sorted(n for key, (n, k, r) in pous.items() if key not in referenced)
    return {'plcproj': pp, 'roots': roots, 'nodes': nodes, 'edges': edges[:1500],
            'unreferenced_pous': unref, 'truncated': len(edges) > 1500,
            'note': '未被引用的 POU 可能由库、HMI 或 ADS 使用；基于文本规则'}


# ------------------------------------------------------------------ search
def _safe_regex(text, case_sensitive):
    """A pattern that cannot run for minutes on one line: no repeat around a repeat or a choice, at most three open repeats."""
    parser = getattr(re, '_parser', None)
    if parser is None:
        import sre_parse as parser
    try:
        pat, tree = re.compile(text, 0 if case_sensitive else re.I), parser.parse(text)
    except (re.error, OverflowError, RecursionError) as e:
        raise c.ToolError('INVALID_ARGS', f'正则表达式不正确：{e}', '搜索原文时不要用 regex=true')
    count = [0]

    def walk(node, inside):
        for op, arg in node:
            name = str(op)
            if name in ('MAX_REPEAT', 'MIN_REPEAT', 'POSSESSIVE_REPEAT'):
                lo, hi, sub = arg
                if hi > 1 and inside:
                    raise c.ToolError('UNSUPPORTED', '正则中重复的括号里不能再有重复或多选', '例如把 (a+)+ 写成 a+')
                if hi > 50:
                    count[0] += 1
                walk(sub, inside or hi > 1)
            elif name == 'BRANCH':
                if inside:
                    raise c.ToolError('UNSUPPORTED', '正则中重复的括号里不能再有重复或多选', '例如分成两次搜索')
                for x in arg[1]:
                    walk(x, inside)
            elif name in ('SUBPATTERN', 'ASSERT', 'ASSERT_NOT', 'ATOMIC_GROUP'):
                walk(arg[-1] if isinstance(arg, tuple) else arg, inside)
            elif name.startswith('GROUPREF'):
                raise c.ToolError('UNSUPPORTED', '正则中不支持反向引用')
    walk(tree, False)
    if count[0] > 3:
        raise c.ToolError('UNSUPPORTED', '正则中最多用 3 个不限次数的重复（* 或 +）')
    return pat


@c.tool('plc_search', '在整个 PLC 工程的代码和注释中搜索文字，返回文件、对象、行号和该行代码。',
        ('project', 'text'), params={'project': PROJECT, 'text': c.S('要搜索的文字', 120),
                                     'case_sensitive': c.B('区分大小写，默认 false'),
                                     'regex': c.B('text 是正则表达式（逐行匹配），默认 false'),
                                     'limit': c.I('最多返回条数，默认 200', 1, 1000)}, group='project')
def search(project, text, case_sensitive=False, limit=200, regex=False):
    pat = _safe_regex(text, case_sensitive) if regex else None
    pp, info, objs, errs = _objects(project)
    needle = text if case_sensitive else text.lower()
    hits, total, stop = [], 0, time.time() + 10
    for rel, o in objs:
        for label, part, body in _parts(rel, o):
            if not pat and needle not in (body if case_sensitive else st.folded(body)):
                continue
            for i, line in enumerate(body.splitlines(), 1):
                if pat and time.time() > stop:
                    raise c.ToolError('TIMEOUT', '正则搜索超过 10 秒，已停止', '写得更具体一些，或先用普通文字搜索')
                if pat.search(line[:300]) if pat else needle in (line if case_sensitive else line.lower()):
                    total += 1
                    if len(hits) < limit:
                        hits.append({'file': rel, 'object': o['name'], 'member': label or None, 'part': part,
                                     'line': i, 'code': line.strip()[:200]})
    return {'text': text, 'total': total, 'hits': hits, 'truncated': total > len(hits)}


# ------------------------------------------------------------------ system configuration
def _tsproj(rel):
    low = rel.lower()
    if low.endswith('.sln'):
        text, _ = fs.load(rel)
        ts = re.findall(r'(?m)^Project\(.*?=\s*"[^"]*",\s*"([^"]+\.tsproj)"', text)
        if not ts:
            raise c.ToolError('NOT_A_PROJECT', '解决方案中没有 .tsproj')
        return fs.join(rel, ts[0])
    if low.endswith(('.tsproj', '.xti')):
        return fs.resolve(rel)[2]
    raise c.ToolError('NOT_A_PROJECT', '需要 .tsproj、.xti 或 .sln')


@c.tool('tc_config', '读取 TwinCAT 系统配置（tsproj/xti）：版本、目标 NetId、实时任务、PLC 实例与过程映像变量、IO 设备/端子树、变量链接（映射）。',
        ('file',), params={'file': c.S('.tsproj、.xti 或 .sln 相对路径'), 'limit': c.I('每类最多条数，默认 300', 1, 2000)},
        group='project')
def tc_config(file, limit=300):
    rel = _tsproj(file)
    text, digest = fs.load(rel)
    root = tcobj.tree(text)
    L = tcobj.local
    out = {'file': rel, 'sha256': digest, 'tc_version': root.get('TcVersion')}
    proj = next((p for p in root if L(p.tag) == 'Project'), None)
    if proj is not None:
        out['target_netid'] = proj.get('TargetNetId')
    tasks = []
    for t in root.iter():
        if L(t.tag) == 'Task' and t.get('Priority') is not None:
            ct = t.get('CycleTime')
            tasks.append({'name': (t.findtext('Name') or '').strip() or t.findtext('{*}Name'), 'id': t.get('Id'),
                          'priority': t.get('Priority'), 'ams_port': t.get('AmsPort'),
                          'cycle_ms': int(ct) / 10000 if ct and ct.isdigit() else None})
    out['tasks'] = tasks[:limit]
    plcs = []
    for p in root.iter():
        if L(p.tag) == 'Project' and p.get('PrjFilePath'):
            d = {'name': p.get('Name'), 'plcproj': fs.join(rel, p.get('PrjFilePath')) if p.get('PrjFilePath') else None,
                 'ams_port': p.get('AmsPort'), 'process_image': []}
            for inst in p.iter():
                if L(inst.tag) != 'Instance':
                    continue
                d['instance'] = (inst.findtext('Name') or '').strip()
                for vs in inst.iter():
                    if L(vs.tag) != 'Vars':
                        continue
                    grp = (vs.findtext('Name') or '').strip()
                    names = [((v.findtext('Name') or '').strip(), (v.findtext('Type') or '').strip())
                             for v in vs if L(v.tag) == 'Var']
                    d['process_image'].append({'group': grp, 'direction': {'1': 'input', '2': 'output'}.get(vs.get('VarGrpType'), vs.get('VarGrpType')),
                                               'count': len(names), 'vars': [{'name': n, 'type': t} for n, t in names[:limit]]})
            plcs.append(d)
    out['plcs'] = plcs

    def boxes(node, depth, path):
        res = []
        for b in node:
            if L(b.tag) == 'Box':
                nm = (b.findtext('Name') or '').strip()
                item = {'name': nm, 'type': b.get('BoxType'), 'path': path + '^' + nm}
                if depth < 6:
                    sub = boxes(b, depth + 1, path + '^' + nm)
                    if sub: item['children'] = sub
                res.append(item)
        return res
    devices = []
    for d in root.iter():
        if L(d.tag) == 'Device':
            nm = (d.findtext('Name') or '').strip() or d.get('RemoteName') or ''
            item = {'name': nm, 'dev_type': d.get('DevType'), 'path': 'TIID^' + nm}
            if d.get('File'):
                item['external_file'] = d.get('File')
                item['hint'] = '设备配置在独立 .xti 文件，用 tc_config 读取该文件'
            item['boxes'] = boxes(d, 0, 'TIID^' + nm)
            devices.append(item)
    out['io_devices'] = devices[:limit]
    links = []
    for a in root.iter():
        if L(a.tag) != 'OwnerA':
            continue
        for b in a:
            if L(b.tag) != 'OwnerB':
                continue
            for ln in b:
                if L(ln.tag) == 'Link':
                    links.append({'owner_a': a.get('Name'), 'var_a': ln.get('VarA'),
                                  'owner_b': b.get('Name'), 'var_b': ln.get('VarB')})
    out['link_count'] = len(links)
    out['links'] = links[:limit]
    out['truncated'] = len(links) > limit or len(tasks) > limit
    return out


# ------------------------------------------------------------------ type checks
INT_SIZE = {'SINT': 1, 'USINT': 1, 'BYTE': 1, 'INT': 2, 'UINT': 2, 'WORD': 2, 'DINT': 4, 'UDINT': 4, 'DWORD': 4,
            'LINT': 8, 'ULINT': 8, 'LWORD': 8}
FLOAT_SIZE = {'REAL': 4, 'LREAL': 8}
INT_RANGE = {'SINT': (-128, 127), 'USINT': (0, 255), 'BYTE': (0, 255), 'INT': (-32768, 32767), 'UINT': (0, 65535),
             'WORD': (0, 65535), 'DINT': (-2 ** 31, 2 ** 31 - 1), 'UDINT': (0, 2 ** 32 - 1), 'DWORD': (0, 2 ** 32 - 1),
             'LINT': (-2 ** 63, 2 ** 63 - 1), 'ULINT': (0, 2 ** 64 - 1), 'LWORD': (0, 2 ** 64 - 1)}
PASS_FUNCS = {'ABS', 'MIN', 'MAX', 'LIMIT', 'SEL', 'MUX', 'MOD', 'TRUNC'}
_STMT = re.compile(r'(?<![\w.])([A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)?)\s*:=\s*([^;]+?)\s*;')
_CONV = re.compile(r'\b([A-Z]+)_TO_([A-Z]+)\s*\(\s*([^()]*?)\s*\)', re.I)


_KEYWORD_IN = re.compile(r'\b(?:TO|DO|THEN|OF|BY)\b', re.I)
_TYPED = re.compile(r'\b(SINT|USINT|BYTE|INT|UINT|WORD|DINT|UDINT|DWORD|LINT|ULINT|LWORD|REAL|LREAL)#[\w.+\-]+', re.I)
_DATED = re.compile(r'\b(?:T|TIME|LTIME|TOD|DT|D|DATE)#', re.I)
_RELATION = re.compile(r'[<>=]')
_BLANK = re.compile(r'\s+')
_LITERAL = re.compile(r'\s*(-?)\s*(\d+)\s*')
_OPERAND = re.compile(r'__T_(\w+?)__|(\d+\.\d*(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)|(16#[0-9A-Fa-f_]+|2#[01_]+|8#[0-7_]+|\d[\d_]*)|([A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)?)(\s*\()?')


def type_table(vs):
    out = {}
    for v in vs:
        t = (v.get('type') or '').upper().strip()
        if t.startswith(('ARRAY', 'POINTER', 'REFERENCE')):
            continue
        out[v['name'].upper()] = t.split('(')[0].strip()
    return out


def _tsize(t):
    if t in INT_SIZE:
        return ('int', INT_SIZE[t])
    if t in FLOAT_SIZE:
        return ('float', FLOAT_SIZE[t])
    return None


def type_issues(code, table):
    """Heuristic assignment type checks on ST code. Returns [(rule, message, line)]."""
    masked = st.mask(code)
    out = []
    for m in _STMT.finditer(masked):
        ttype = table.get(_BLANK.sub('', m[1]).upper())
        tk = _tsize(ttype) if ttype else None
        if not tk:
            continue
        before = m.start() - 1
        while before >= 0 and masked[before].isspace():
            before -= 1
        if before >= 0 and masked[before] in '(,':
            continue                      # named call parameter
        expr = m[2]
        if _KEYWORD_IN.search(expr):
            continue
        line = masked.count('\n', 0, m.start()) + 1
        operands, unknown = [], False
        e = expr
        for _ in range(4 if '_to_' in expr.lower() else 0):                 # resolve conversion functions, innermost first
            def conv(cm):
                src, dst, arg = cm[1].upper(), cm[2].upper(), _BLANK.sub('', cm[3]).upper()
                at = table.get(arg)
                if at and _tsize(at) and _tsize(src) and at != src:
                    a, b = _tsize(at), _tsize(src)
                    if a[0] == 'float' and b[0] == 'int' or (a[0] == b[0] and a[1] > b[1]):
                        out.append(('conversion_arg_type', f'{cm[1]}_TO_{cm[2]}({cm[3].strip()}) 的参数是 {at}，与 {src} 不符，很可能编译报错；改用 {at}_TO_{dst}', line))
                return f' __T_{dst}__ '
            e2 = _CONV.sub(conv, e)
            if e2 == e:
                break
            e = e2
        if '#' in e:
            e = _TYPED.sub(lambda mm: f' __T_{mm[1].upper()}__ ', e)
            if _DATED.search(e):
                continue
        if _RELATION.search(e):
            continue
        for tok in _OPERAND.finditer(e):
            if tok[1]:
                operands.append(tok[1].upper())
            elif tok[2]:
                operands.append('LREAL')
            elif tok[3]:
                continue
            elif tok[4]:
                name = _BLANK.sub('', tok[4]).upper()
                if name in st.KEYWORDS:
                    continue
                if tok[5]:
                    if name in PASS_FUNCS:
                        continue
                    unknown = True
                    break
                t = table.get(name)
                if not t or not _tsize(t):
                    unknown = True
                    break
                operands.append(t)
        if unknown:
            continue
        lit = _LITERAL.fullmatch(expr)
        if lit and tk[0] == 'int':
            v = int(lit[2]) * (-1 if lit[1] else 1)
            lo, hi = INT_RANGE[ttype]
            if not lo <= v <= hi:
                out.append(('literal_range', f'{m[1].strip()} : {ttype} 的取值范围是 {lo}..{hi}，不能赋值 {v}', line))
            continue
        if tk[0] != 'int' or not operands:
            continue
        kinds = [_tsize(t) for t in operands if _tsize(t)]
        if any(k[0] == 'float' for k in kinds):
            out.append(('type_float_to_int', f'{m[1].strip()} : {ttype} 被赋值浮点表达式，需要显式转换（如 LREAL_TO_{ttype}）', line))
        elif kinds and max(k[1] for k in kinds) > tk[1]:
            big = sorted({t for t in operands if _tsize(t) and _tsize(t)[1] > tk[1]})
            out.append(('type_narrowing', f'{m[1].strip()} : {ttype} 被赋值 {"/".join(big)} 类型的表达式，会报“Cannot convert type”；把目标改成更大的类型或显式转换（如 {big[0]}_TO_{ttype}）', line))
    return out


def global_types(objs):
    table = {}
    for _, o in objs:
        if o.get('tag') != 'GVL':
            continue
        qualified = 'qualified_only' in (o.get('declaration') or '')
        for k, t in type_table(st.vars_of(o['declaration'])).items():
            table[o['name'].upper() + '.' + k] = t
            if not qualified:
                table.setdefault(k, t)
    return table


# ------------------------------------------------------------------ checks
_WORD = re.compile(r'\w+')
_FREE = re.compile(r'(?<![A-Za-z0-9_.])([A-Za-z_]\w*)')
_ASSIGNED = re.compile(r'\b(?=([A-Za-z_]\w*)(?:\s*\.\s*\w+|\s*\[[^\]]*\])*\s*:=)')
_INVOKED = re.compile(r'\b(?=([A-Za-z_]\w*)\s*(?:\[[^\]]*\]\s*)?(?:\.\s*\w+\s*)?\()')
_AFTER_EQUAL = re.compile(r'(?<![<>:=])=\s*([A-Za-z_]\w*)')
_BEFORE_EQUAL = re.compile(r'\b([A-Za-z_]\w*)\s*=(?![>=])')
_SET = re.compile(r'\b([A-Za-z_]\w*)\s*:=')
_EQUALS = re.compile(r'(?<![<>:=])=(?![>=])')
_CONDITION = re.compile(r'\b(?:IF|ELSIF|WHILE)\b([^;]*?)\b(?:THEN|DO)\b', re.I | re.S)
_BOOL_CONST = re.compile(r'=\s*(TRUE|FALSE)\b', re.I)
_CASE = re.compile(r'\bCASE\b(.*?)\bEND_CASE\b', re.I | re.S)
_FOR = re.compile(r'\bFOR\s+(\w+)\s*:=(.*?)\bEND_FOR\b', re.I | re.S)
_BY_ZERO = re.compile(r'(?:/|\bMOD\b)\s*0(?:\.0*)?(?![\w.#])', re.I)
_PAIRS = tuple((a, 'END_' + a) for a in ('IF', 'CASE', 'FOR', 'WHILE', 'REPEAT', 'STRUCT', 'UNION', 'TYPE'))


def _names(pattern, text):
    return set(map(str.upper, set(pattern.findall(text))))


class Types(dict):
    """Types of the names of one object, then those of the global variables."""
    __slots__ = ('others',)

    def get(self, name):
        return self[name]

    def __missing__(self, name):
        return self.others.get(name)


def surroundings(objs):
    """What the check of one object needs to know about the others: (function blocks, types of global variables, key)."""
    fbs = tuple(o['name'] for _, o in objs if o.get('kind') == 'FUNCTION_BLOCK')
    gt = global_types(objs)
    return fbs, gt, hash((fbs, frozenset(gt.items())))


def check_object(o, rel, project_fbs=(), globals_=None, key=None):
    """Findings of one object. key stands for project_fbs and globals_: with it a result is kept for the same text."""
    if key is None:
        return _check_object(o, project_fbs, globals_)
    k = (key, o['name'], o.get('kind'), tuple(tcobj.all_code(o)))
    got = _FOUND.get(k)
    if got is None:
        got = _remember(_FOUND, k, _check_object(o, project_fbs, globals_))
    return [dict(i) for i in got]


def _check_object(o, project_fbs, globals_):
    issues = []
    top_types = type_table(st.vars_of(o.get('declaration', '')))
    fbs = {x.upper() for x in project_fbs} | st.STD_FBS

    def add(sev, rule, msg, member=None, line=None):
        d = {'severity': sev, 'rule': rule, 'message': msg}
        if member: d['member'] = member
        if line: d['line'] = line
        issues.append(d)

    globals_ = globals_ or {}
    all_impl = ' \n'.join(st.clean(impl) for _, _, impl in tcobj.all_code(o))
    kind = o.get('kind')
    everywhere = _names(_FREE, all_impl), _names(_ASSIGNED, all_impl), _names(_INVOKED, all_impl)
    for label, dec, impl in tcobj.all_code(o):
        cd, ci = st.clean(dec), st.clean(impl)
        in_decl = collections.Counter(map(str.upper, _WORD.findall(cd)))
        words = in_decl + collections.Counter(map(str.upper, _WORD.findall(ci)))
        for a, b in _PAIRS:
            x, y = words[a], words[b]
            if x != y:
                add('error', 'block_pair', f'{a} {x} 个 / {b} {y} 个，不成对', label)
        x, y = sum(n for w, n in in_decl.items() if w == 'VAR' or w.startswith('VAR_')), in_decl['END_VAR']
        if x != y:
            add('error', 'block_pair', f'VAR 区 {x} 个 / END_VAR {y} 个，不成对', label)
        vs = st.vars_of(dec)
        names = [v['name'].upper() for v in vs]
        for dup in sorted(n for n, k in collections.Counter(names).items() if k > 1):
            add('error', 'duplicate', f'变量重复声明：{dup}', label)
        free, assigned, invoked = everywhere if not label else (_names(_FREE, ci), _names(_ASSIGNED, ci), _names(_INVOKED, ci))
        compares, equal = bool(_EQUALS.search(ci)), None
        for v in vs:
            nm, sc, typ = v['name'], v['scope'], _base_type(v['type']).upper()
            up = nm.upper()
            used, used_decl = up in free, in_decl[up] > 1
            if sc.startswith(('VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR_GLOBAL')):
                if sc.startswith('VAR_OUTPUT') and kind in ('FUNCTION_BLOCK', 'FUNCTION') and up not in assigned:
                    add('info', 'output_unassigned', f'输出 {nm} 在本对象中从未赋值', label, v.get('line'))
                continue
            if not used and not used_decl:
                sev = 'info'
                note = '（PROGRAM 变量也可能被 HMI/ADS 访问）' if kind == 'PROGRAM' and not label else ''
                add(sev, 'unused', f'变量 {nm} 声明后未使用{note}', label, v.get('line'))
                continue
            if typ in fbs and up not in invoked:
                add('warning', 'fb_not_called', f'功能块实例 {nm} : {typ} 从未被调用，其输出不会更新', label, v.get('line'))
            if compares and typ in ('REAL', 'LREAL'):
                if equal is None:
                    equal = (_names(_AFTER_EQUAL, ci) | _names(_BEFORE_EQUAL, ci)) - _names(_SET, ci)
                if up not in equal:
                    continue
                add('info', 'float_equal', f'浮点变量 {nm} 用 = 比较，建议用差值的绝对值小于阈值判断', label, v.get('line'))
        for m in _CONDITION.finditer(ci):
            if ':=' in m[1] and '(' not in m[1]:
                add('warning', 'assign_in_condition', '条件中出现 :=，确认不是误写的比较 =', label, st.line_of(ci, m.start()))
            if _BOOL_CONST.search(m[1]):
                add('info', 'compare_bool', '与 TRUE/FALSE 比较可以直接写布尔表达式', label, st.line_of(ci, m.start()))
        for m in _CASE.finditer(ci):
            if not re.search(r'\bELSE\b', re.sub(r'(?is)\bIF\b.*?\bEND_IF\b', ' ', m[1])):
                add('info', 'case_no_else', 'CASE 没有 ELSE 分支，未知状态会被静默忽略', label, st.line_of(ci, m.start()))
        for m in _FOR.finditer(ci):
            body = m[2].split('DO', 1)[-1] if re.search(r'\bDO\b', m[2], re.I) else m[2]
            if re.search(r'\b' + re.escape(m[1]) + r'\s*:=', body, re.I):
                add('warning', 'for_counter_modified', f'FOR 循环体内修改了计数变量 {m[1]}', label, st.line_of(ci, m.start()))
        for m in _BY_ZERO.finditer(ci):
            add('error', 'divide_by_zero', '除以常数 0', label, st.line_of(ci, m.start()))
        table = Types(top_types)
        table.others = globals_
        if label:
            table.update(type_table(vs))
        if kind == 'FUNCTION' and o.get('return_type') and not label:
            table[o['name'].upper()] = o['return_type'].upper()
        for rule, msg, line in type_issues(impl, table):
            add('error' if rule == 'literal_range' else 'warning', rule, msg, label, line)
        if not label and kind in ('PROGRAM', 'FUNCTION_BLOCK', 'FUNCTION') and \
                (o.get('implementation') or {}).get('lang') == 'ST' and not ci.strip():
            add('info', 'empty_body', '实现为空', label)
    if kind == 'FUNCTION':
        impl = st.clean((o.get('implementation') or {}).get('text', ''))
        if o['name'].upper() not in _names(_SET, impl):
            add('warning', 'function_no_return', f'函数 {o["name"]} 没有给返回值赋值')
    return issues


@c.tool('plc_check', '静态检查（规则，不是编译）：类型不匹配（整数缩窄、浮点赋给整数、常数越界、转换函数用错类型）、块配对、重复/未使用变量、功能块实例未调用、条件误用 :=、CASE 缺 ELSE、FOR 计数器被改、除零、函数无返回值、浮点 = 比较等。file 可为单个源文件或整个工程。',
        ('file',), params={'file': c.S('PLC 源文件，或 .plcproj/.tsproj/.sln 检查整个工程')}, group='project')
def check(file, loaded=None):
    low = file.lower()
    if low.endswith(('.plcproj', '.tsproj', '.sln')):
        pp, info, objs, errs = loaded = loaded or _objects(file)
        fbs, gt, key = surroundings(objs)
        results, counts = [], {'error': 0, 'warning': 0, 'info': 0}
        for rel, o in objs:
            if o['tag'] == 'Task':
                continue
            for i in check_object(o, rel, fbs, gt, key):
                i['file'] = rel
                i['object'] = o['name']
                counts[i['severity']] += 1
                results.append(i)
        cg = callgraph(loaded)
        for n in cg['unreferenced_pous']:
            results.append({'severity': 'info', 'rule': 'unreferenced_pou', 'object': n,
                            'message': f'{n} 在工程内未被调用或实例化（库/HMI 使用时可忽略）'})
            counts['info'] += 1
        order = {'error': 0, 'warning': 1, 'info': 2}
        results.sort(key=lambda x: order[x['severity']])
        return {'plcproj': pp, 'counts': counts, 'issues': results[:500], 'unreadable': errs,
                'truncated': len(results) > 500, 'compiled': False,
                'note': '规则检查只是线索，最终以 XAE 编译（xae_build）为准'}
    dec, impl, digest, obj = sections(file)
    if obj is None:
        obj = {'tag': 'POU', 'name': st.header(dec).get('name') or 'ST', 'kind': st.header(dec)['kind'],
               'declaration': dec, 'implementation': {'lang': 'ST', 'text': impl}, 'children': []}
    issues = check_object(obj, file)
    counts = {s: sum(1 for i in issues if i['severity'] == s) for s in ('error', 'warning', 'info')}
    block = [i['message'] for i in issues if i['rule'] == 'block_pair']
    dups = sorted({i['message'].split('：')[-1] for i in issues if i['rule'] == 'duplicate'})
    return {'file': fs.resolve(file)[2], 'counts': counts, 'issues': issues, 'block_issues': block,
            'repeated_names': dups, 'compiled': False}
