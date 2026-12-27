# -*- coding: utf-8 -*-
"""PLC work on the parsed source: reference, coding rules, metrics, memory layout, documentation, renaming a
variable, tasks, recorded tests, comparing two versions, attributes, symbol lists and plain-text exchange.

Everything here works without TwinCAT. Results are read from the source, not from a TwinCAT build.
"""
import csv, functools, hashlib, html, io, json, re, time
import common as c
from lib import autofix, fs, layout, lint, onlinechange, st, stsim, tasksync, tcobj
from lib.stsim import Unsupported
from lib.symbols import UNKNOWN, Symbols
from tools import repair, workspace
from tools.projects import find_plcproj, project_objects

PROJECT = c.S('projects 或 workspace 中的 .sln/.tsproj/.plcproj')
WS_PROJECT = c.S('工作区中的 .sln/.tsproj/.plcproj')
IDENT = r'[A-Za-z_][A-Za-z0-9_]*'
SOURCE = '按源码计算，不是 TwinCAT 编译结果'


def report(kind, name, text):
    """Write a report below output/ and return its relative path."""
    d = c.output_dir() / kind
    d.mkdir(parents=True, exist_ok=True)
    f = d / (re.sub(r'[^\w.\-]+', '_', name))
    f.write_text(text, encoding='utf-8-sig' if f.suffix == '.csv' else 'utf-8', newline='')
    return f'output/{kind}/{f.name}'


def plc_name(pp):
    return pp.rsplit('/', 1)[-1].rsplit('.', 1)[0]


def pick(model, name):
    """Unit of 'FB_X' or 'FB_X.M_Do' (also 'FB_X.Prop.Get')."""
    o, _, m = name.partition('.')
    u = model.units.get((o.upper(), m.upper()))
    if u is None:
        near = [x.label for x in model.units.values() if (m or o).upper() in x.label.upper()][:10]
        raise c.ToolError('OBJECT_NOT_FOUND', f'工程中没有 {name}', '相近的名称：' + '、'.join(near) if near else '用 plc_overview 查看对象名')
    return u


# ------------------------------------------------------------------ reference
@functools.lru_cache(maxsize=1)
def reference_data():
    return json.loads((c.ROOT / 'server' / 'data' / 'plc_ref.json').read_text(encoding='utf-8'))


@c.tool('plc_reference', '离线速查 PLC 和 TwinCAT 的全部功能和方法：数据类型、运算符、语句、变量区、面向对象、属性（pragma）、静态分析规则、菜单命令、自动化接口方法、ADS 服务、标准库函数和功能块。'
        '给 query 按名称或中文说明查找；给 area 列出一类；都不给时列出类别和数量。每条注明本服务用哪个工具完成，做不到的也写明。',
        params={'query': c.S('名称或关键字，如 __NEW、pack_mode、SA0040、TON、下载', 80), 'area': c.S('类别编号或名称，如 operator、attribute', 40), 'limit': c.I('最多返回几条，默认 40', 1, 300)},
        group='system')
def plc_reference(query=None, area=None, limit=40):
    d = reference_data()
    areas = d['areas']
    if not query and not area:
        return {'areas': [{'area': k, 'title': v['title'], 'count': len(v['items'])} for k, v in areas.items()], 'libraries': len(stsim.lib_index()),
                'library_names': sum(len(n) for _, n in stsim.lib_index().values()), 'sources': d['sources'], 'note': '状态：有工具 / 部分 / 没有 / 不做（安全原因）'}
    if area:
        hit = [k for k, v in areas.items() if area.lower() == k or area in v['title']]
        if not hit:
            raise c.ToolError('NOT_FOUND', '没有这个类别：' + area, '可用：' + '、'.join(f'{k}（{v["title"]}）' for k, v in areas.items()))
        areas = {k: areas[k] for k in hit}
    q = (query or '').strip().upper()
    ranked = []
    for k, v in areas.items():
        for it in v['items']:
            name = it['name'].upper()
            if not q:
                rank = 0
            elif q == name or q in re.split(r'[\s,/、（）()]+', name):
                rank = 0
            elif q in name:
                rank = 1
            elif q in (it.get('about', '') + it.get('group', '') + it.get('tool', '')).upper():
                rank = 2
            else:
                continue
            ranked.append((rank, len(ranked), {'area': k, **it}))
    ranked.sort(key=lambda r: r[:2])
    out = {'count': len(ranked), 'items': [r[2] for r in ranked[:limit]]}
    if q and not area:
        libs = [{'library': lib, 'name': n} for lib, (_, names) in stsim.lib_index().items() for n in names if n == q or len(q) > 3 and q in n]
        libs.sort(key=lambda x: (x['name'] != q, x['library'] not in stsim.PLAIN_LIBS, x['name']))
        if libs:
            out['library_names'] = libs[:limit]
            out['library_count'] = len(libs)
            out['library_hint'] = '参数和版本用 plc_library_search 或 Beckhoff 帮助核对；这里只确认名称属于哪个库'
    if not ranked and 'library_names' not in out:
        out['hint'] = '没有找到；换一个词，或不带参数查看类别'
    return out


# ------------------------------------------------------------------ coding rules and metrics
@c.tool('plc_lint', '离线检查 PLC 代码规范和隐患，规则编号与 PLC Static Analysis（TE1200）对应：执行不到的代码、除以 0、空指针、数组越界、多任务写同一变量、浮点相等比较、CASE 缺枚举值、递归、复杂度、没用到的变量、命名等 60 条。'
        '默认只报容易出错的规则；all=true 加上风格类规则。不给 rules 时不带命名检查。没有报告不等于 TE1200 也不报告。',
        ('project',), params={'project': PROJECT, 'rules': c.A(c.S('SA 编号或 NAME', 10), '只查这些规则', 80), 'objects': c.A(c.S('对象名', 130), '只看这些对象', 200),
                              'all': c.B('包括风格类规则，默认 false'), 'limits': c.O({k: c.I(minimum=1, maximum=100000) for k in lint.LIMITS}, description='改变复杂度等限值'),
                              'limit': c.I('最多返回几条，默认 100；全部写入报告', 1, 1000)}, group='project')
def plc_lint(project, rules=None, objects=None, all=False, limits=None, limit=100):
    model, pp, _ = autofix.load(project)
    want = {r.upper() for r in rules or ()}
    bad = sorted(want - set(lint.RULES))
    if bad:
        raise c.ToolError('INVALID_ARGS', '没有这些规则：' + '、'.join(bad), '可用：' + '、'.join(f'{k} {v}' for k, v in lint.RULES.items()))
    found = lint.Lint(model, limits).run()
    if want:
        found = [d for d in found if d['rule'] in want]
    else:
        hidden = {'NAME'} if all else lint.QUIET
        found = [d for d in found if d['rule'] not in hidden]
    if objects:
        names = {o.upper() for o in objects}
        found = [d for d in found if d['object'].upper() in names or d['object'].split('.')[0].upper() in names]
    by = {}
    for d in found:
        by[d['rule']] = by.get(d['rule'], 0) + 1
    rows = io.StringIO()
    w = csv.writer(rows)
    w.writerow(['规则', '名称', '级别', '对象', '部分', '行', '说明', '文件'])
    w.writerows([d['rule'], d['title'], '警告' if d['severity'] == 'warning' else '提示', d['object'], '声明' if d['part'] == 'declaration' else '实现', d['line'], d['message'], d['file']] for d in found)
    gaps = model.unchecked()
    out = {'project': pp, 'count': len(found), 'by_rule': [{'rule': k, 'title': lint.RULES[k], 'count': n} for k, n in sorted(by.items(), key=lambda x: -x[1])], 'findings': found[:limit],
           'report': report('lint', plc_name(pp) + '.csv', rows.getvalue()), 'basis': SOURCE}
    if gaps:
        out['not_checked'] = gaps[:20]
        out['not_checked_count'] = len(gaps)
    if not all and not want:
        out['quiet_rules'] = sorted(lint.QUIET)
    return out


@c.tool('plc_metrics', '统计每个 PLC 对象的规模和复杂度：行数、语句数、圈复杂度、认知复杂度、嵌套层数、输入输出和变量个数、注释比例；给出最复杂的对象和全工程合计，便于决定先重构哪里。',
        ('project',), params={'project': PROJECT, 'sort': c.S('排序依据，默认 complexity', enum=('complexity', 'cognitive', 'nesting', 'statements', 'lines', 'variables')), 'limit': c.I('返回几个对象，默认 30', 1, 1000)}, group='project')
def plc_metrics(project, sort='complexity', limit=30):
    model, pp, _ = autofix.load(project)
    rows = []
    for u in model.units.values():
        if u.syntax or u.skip or not (u.impl_text or '').strip():
            continue
        rows.append({'object': u.label, **lint.metrics(u)})
    rows.sort(key=lambda r: (-r.get(sort, 0), r['object']))
    kinds = {}
    for (_, m), u in model.units.items():
        k = u.header.get('kind') or u.kind
        kinds[k] = kinds.get(k, 0) + 1
    return {'project': pp, 'objects': kinds, 'total': {k: sum(r.get(k, 0) for r in rows) for k in ('lines', 'statements', 'variables')}, 'sorted_by': sort, 'rows': rows[:limit],
            'above_limit': [r['object'] for r in rows if any(r.get(k, 0) > v for k, v in lint.LIMITS.items())][:50], 'limits': lint.LIMITS, 'not_read': len(model.unchecked()), 'basis': SOURCE}


# ------------------------------------------------------------------ memory layout
@c.tool('plc_layout', '计算结构体/共用体的内存布局：每个成员的偏移、大小、对齐、填充字节和总大小，按 TwinCAT 3 的对齐规则和 pack_mode。用来核对 ADS、EtherCAT、TCP 报文或上位机结构体是否一致，并给出 pack_mode 1 时的大小。'
        '不带 type 时列出全部结构体的大小。功能块有隐藏成员，不计算。', ('project',),
        params={'project': PROJECT, 'type': c.S('结构体、共用体或枚举名', 130), 'pointer_bytes': c.I('指针大小：64 位运行时 8（默认），32 位 4', 4, 8)}, group='project')
def plc_layout(project, type=None, pointer_bytes=8):
    if pointer_bytes not in (4, 8):
        raise c.ToolError('INVALID_ARGS', 'pointer_bytes 只能是 4 或 8')
    model, pp, _ = autofix.load(project)
    if type:
        u = model.top(type)
        if u is None:
            raise c.ToolError('OBJECT_NOT_FOUND', '工程中没有类型 ' + type)
        if u.header.get('kind') not in ('STRUCT', 'UNION', 'ENUM', 'ALIAS'):
            raise c.ToolError('UNSUPPORTED', f'{type} 不是结构体、共用体、枚举或别名', '功能块含隐藏的方法表和接口指针，请在 TwinCAT 里用 SIZEOF 核对')
        try:
            if u.header['kind'] in ('ENUM', 'ALIAS'):
                n, a = layout.size(model, ('name', 0, type), None, pointer_bytes)
                return {'type': u.obj, 'kind': u.header['kind'], 'size': n, 'align': a, 'basis': SOURCE}
            r = layout.members(model, u, pointer_bytes)
        except (layout.Unknown, Unsupported) as e:
            raise c.ToolError('UNKNOWN_TYPE', f'{type} 里有大小未知的类型：{e}', '该类型来自库或功能块；在 TwinCAT 里用 SIZEOF 核对') from None
        types = {v['name']: _type_text(v['type']) for b in model.chain(u.obj) for v in b.vars}
        r['members'] = [{'name': m['name'], 'type': types.get(m['name'], ''), **{k: v for k, v in m.items() if k != 'name' and not (k == 'pad' and not v)}} for m in r['members']]
        packed = sum(m['size'] for m in r['members']) if u.header['kind'] == 'STRUCT' else r['size']
        return {'type': u.obj, 'kind': u.header['kind'], 'pointer_bytes': pointer_bytes, **r, 'without_padding': packed, 'basis': SOURCE,
                'hint': '有填充字节：与其他设备交换时，两边必须用同样的对齐，或两边都改成 pack_mode 1' if r['padding'] else '没有填充字节'}
    rows, unknown = [], []
    for (o, m), u in model.units.items():
        if m or u.header.get('kind') not in ('STRUCT', 'UNION'):
            continue
        try:
            r = layout.members(model, u, pointer_bytes)
            rows.append({'type': u.obj, 'kind': u.header['kind'], 'size': r['size'], 'padding': r['padding'], 'pack_mode': r['pack_mode'], 'members': len(r['members'])})
        except (layout.Unknown, Unsupported) as e:
            unknown.append({'type': u.obj, 'reason': '大小未知的类型：' + str(e)})
    rows.sort(key=lambda r: -r['size'])
    return {'project': pp, 'types': rows[:300], 'count': len(rows), 'unknown': unknown[:50], 'basis': SOURCE}


def _expr_text(e):
    return '*' if e == '*' else lint.show(e)


def _type_text(t):
    if t is None:
        return ''
    k = t[0]
    if k == 'array':
        return 'ARRAY[' + ', '.join('*' if lo == '*' else f'{_expr_text(lo)}..{_expr_text(hi)}' for lo, hi in t[2]) + '] OF ' + _type_text(t[3])
    if k == 'pointer':
        return t[3] + ' TO ' + _type_text(t[2])
    if k == 'string':
        return f'{t[3]}({_expr_text(t[2])})'
    return t[2]


# ------------------------------------------------------------------ comments and symbol lists
def comments(text):
    """{line: comment written on the line, or on the lines directly above it}."""
    out, above = {}, []
    for n, line in enumerate((text or '').split('\n'), 1):
        m = re.search(r'//+\s*(.*?)\s*$|\(\*\s*(.*?)\s*\*\)\s*$', line)
        note = (m[1] or m[2] or '').strip(' -=*') if m else ''
        code = (line[:m.start()] if m else line).strip()
        if m and not code:
            above.append(note)
            continue
        if code.startswith('{'):
            continue
        got = note or ' '.join(x for x in above if x)
        if got and code:
            out[n] = got
        above = []
    return out


def expand(model, max_depth, limit):
    """Yield all symbols of programs and global lists: (path, variable, unit, leaf type text, inherited flags)."""
    count = 0
    stack = []
    for (o, m), u in model.units.items():
        if not m and (u.kind == 'GVL' or u.header.get('kind') == 'PROGRAM'):
            stack += [(f'{u.obj}.{v["name"]}', v, u, v['type'], 0, ()) for v in u.vars if v['scope'] not in ('VAR_TEMP', 'VAR_EXTERNAL')]
    stack.reverse()
    while stack:
        path, v, u, t, depth, flags = stack.pop()
        flags = tuple(sorted(set(flags) | {v[k] if k == 'keep' else 'constant' for k in ('keep', 'constant') if v.get(k)}))
        yield path, v, u, t, flags
        count += 1
        if count >= limit:
            return
        inner, idx = t, ''
        if inner[0] == 'array' and inner[3][0] == 'name':
            inner, idx = inner[3], '[*]'
        if depth < max_depth and inner[0] == 'name':
            x = model.top(inner[2])
            for _ in range(10):
                if x is not None and x.header.get('kind') == 'ALIAS' and x.header['alias'][0] == 'name':
                    x = model.top(x.header['alias'][2])
            if x is not None and x.header.get('kind') in ('STRUCT', 'UNION', 'FUNCTION_BLOCK'):
                more = [(f'{path}{idx}.{w["name"]}', w, b, w['type'], depth + 1, flags) for b in reversed(model.chain(x.obj)) for w in b.vars
                        if w['scope'] not in ('VAR_TEMP', 'VAR_IN_OUT', 'VAR_EXTERNAL', 'VAR_STAT')]
                stack += reversed(more)


@c.tool('plc_symbols', '列出 PLC 的全部变量路径（程序和全局变量，展开功能块和结构体的成员），含类型、大小、注释、AT 地址、是否掉电保持。可只看保持变量、带地址的变量、OPC UA 变量或某个名字；完整清单写成 CSV，供 HMI、OPC、点表和掉电数据核对使用。',
        ('project',), params={'project': PROJECT, 'filter': c.S('all（默认）、persistent 掉电保持、io 带 AT 地址、opcua 带 OPC UA 属性、constant 常量', enum=('all', 'persistent', 'io', 'opcua', 'constant')),
                              'text': c.S('只要路径、类型或注释里含这段文字的', 80), 'depth': c.I('展开几层成员，默认 3', 0, 8), 'limit': c.I('直接返回几条，默认 100', 1, 2000)}, group='project')
def plc_symbols(project, filter='all', text=None, depth=3, limit=100):
    model, pp, _ = autofix.load(project)
    notes, rows, cut = {}, [], False
    want = (text or '').upper()
    n = 0
    for path, v, u, t, flags in expand(model, depth, 200000):
        n += 1
        if filter == 'persistent' and not {'PERSISTENT', 'RETAIN'} & set(flags) or filter == 'constant' and 'constant' not in flags or filter == 'io' and not v.get('at'):
            continue
        if filter == 'opcua' and not _pragma_near(u.decl_text, v['line'], 'OPC.UA'):
            continue
        if id(u) not in notes:
            notes[id(u)] = comments(u.decl_text)
        note, typ = notes[id(u)].get(v['line'], ''), _type_text(t)
        if want and want not in path.upper() and want not in typ.upper() and want not in note.upper():
            continue
        try:
            size = layout.size(model, t, u)[0]
        except (layout.Unknown, Unsupported, TypeError, ValueError):
            size = None
        rows.append({'path': path, 'type': typ, **({'bytes': size} if size is not None else {}), **({'at': v['at']} if v.get('at') else {}), **({'keep': 'PERSISTENT' if 'PERSISTENT' in flags else 'RETAIN'} if {'PERSISTENT', 'RETAIN'} & set(flags) else {}),
                     **({'comment': note} if note else {})})
    cut = n >= 200000
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(['变量路径', '类型', '字节', '地址', '掉电保持', '注释'])
    w.writerows([r['path'], r['type'], r.get('bytes', ''), r.get('at', ''), r.get('keep', ''), r.get('comment', '')] for r in rows)
    out = {'project': pp, 'filter': filter, 'count': len(rows), 'symbols': rows[:limit], 'report': report('symbols', f'{plc_name(pp)}_{filter}.csv', f.getvalue()), 'basis': SOURCE + '；数组只列一次，写成 [*]'}
    if cut:
        out['truncated'] = '超过 200000 个变量，只列出前面的部分；减小 depth 或用 text 缩小范围'
    return out


def _pragma_near(text, line, word):
    """An attribute containing `word` stands directly above the line."""
    lines = text.split('\n')
    i = line - 2
    while i >= 0:
        s = lines[i].strip()
        if s.startswith('{'):
            if word in s:
                return True
        elif s and not s.startswith(('//', '(*')):
            return False
        i -= 1
    return False


# ------------------------------------------------------------------ documentation
GROUPS = (('VAR_INPUT', '输入'), ('VAR_OUTPUT', '输出'), ('VAR_IN_OUT', '输入输出'), ('VAR_GLOBAL', '全局变量'))


def _about(u):
    """Comment at the top of the declaration, or at the top of the code."""
    for text in (u.decl_text, u.impl_text):
        found = []
        for line in (text or '').split('\n'):
            s = line.strip()
            if s.startswith('{') or not s:
                continue
            m = re.match(r'//+\s*(.*)|\(\*+\s*(.*?)\s*\**\)?$', s)
            if m:
                found.append((m[1] or m[2] or '').strip(' -=*'))
            elif found and not s.upper().startswith(('VAR', 'FUNCTION', 'PROGRAM', 'TYPE', 'METHOD', 'PROPERTY', 'INTERFACE')) and '(*' in text[:text.find(s)] and '*)' not in text[:text.find(s)]:
                found.append(s.rstrip('*) '))
            else:
                break
        if any(found):
            return ' '.join(x for x in found if x)
    return ''


@c.tool('plc_doc', '由源码生成 PLC 工程说明文档（Markdown 或 HTML）：任务、库、每个程序/功能块/函数/结构体/枚举/全局变量的用途、接口表（类型、初值、注释）、方法、调用关系。只写源码里有的内容，缺注释的对象单独列出。',
        ('project',), params={'project': PROJECT, 'format': c.S('md（默认）或 html', enum=('md', 'html')), 'objects': c.A(c.S('对象名', 130), '只写这些对象', 200), 'private': c.B('也写出内部变量，默认 false')}, group='project')
def plc_doc(project, format='md', objects=None, private=False):
    model, pp, _ = autofix.load(project)
    only = {o.upper() for o in objects or ()}
    miss = sorted(o for o in only if model.top(o) is None)
    if miss:
        raise c.ToolError('OBJECT_NOT_FOUND', '工程中没有：' + '、'.join(miss))
    name = plc_name(pp)
    D = [('h1', name + ' PLC 说明'), ('p', f'由源码生成，时间 {time.strftime("%Y-%m-%d %H:%M")}。')]
    if not only:
        if model.tasks:
            D += [('h2', '任务'), ('table', ['任务', '周期 (ms)', '调用'], [[t['name'], f'{t["cycle_ms"]:g}', '、'.join(t['calls'])] for t in model.tasks])]
        if model.libs:
            D += [('h2', '引用的库'), ('p', '、'.join(sorted(model.libs)))]
    order = (('PROGRAM', '程序'), ('FUNCTION_BLOCK', '功能块'), ('FUNCTION', '函数'), ('INTERFACE', '接口'), ('GVL', '全局变量'), ('STRUCT', '结构体'), ('UNION', '共用体'), ('ENUM', '枚举'), ('ALIAS', '类型别名'))
    silent, n = [], 0
    tops = [u for (_, m), u in model.units.items() if not m and (not only or u.obj.upper() in only)]
    users = _users(model)
    for kind, title in order:
        us = sorted((u for u in tops if (u.header.get('kind') or ('GVL' if u.kind == 'GVL' else 'INTERFACE' if u.kind == 'Itf' else '')) == kind), key=lambda u: u.obj.upper())
        if us:
            D.append(('h2', title))
        for u in us:
            n += 1
            about = _about(u)
            if not about:
                silent.append(u.obj)
            D.append(('h3', u.obj))
            D.append(('p', about or '（源码里没有说明）'))
            facts = []
            if u.header.get('extends'):
                facts.append('继承 ' + u.header['extends'])
            if u.header.get('implements'):
                facts.append('实现接口 ' + '、'.join(u.header['implements']))
            if u.header.get('returns'):
                facts.append('返回 ' + _type_text(u.header['returns']))
            if kind == 'ALIAS' and u.header.get('alias'):
                facts.append('等于 ' + _type_text(u.header['alias']))
            if u.lang not in ('ST', 'NONE', None):
                facts.append('编程语言 ' + u.lang)
            if users.get(u.obj.upper()):
                facts.append('被使用于 ' + '、'.join(sorted(users[u.obj.upper()])[:12]))
            if facts:
                D.append(('p', '；'.join(facts) + '。'))
            note = comments(u.decl_text)
            if kind == 'ENUM':
                try:
                    vals = model.enum(u.obj)
                except Unsupported:
                    vals = {}
                at = {m[1].upper(): i for i, l in enumerate(st.clean(u.decl_text).split('\n'), 1) for m in re.finditer(r'(\w+)\s*(?::=[^,]*)?(?:,|$)', l)}
                D.append(('table', ['值', '数字', '说明'], [[k, str(vals.get(k.upper(), '')), note.get(at.get(k.upper()), '')] for k, _ in u.header['members']]))
            else:
                D += _tables(u, note, private, kind)
            for (o, m), x in model.units.items():
                if o == u.obj.upper() and m and (private or not re.search(r'\bPRIVATE\b', x.decl_text.split('VAR')[0], re.I)):
                    D.append(('h4', x.member + (f' : {_type_text(x.header["returns"])}' if x.header.get('returns') else '')))
                    a = _about(x)
                    if a:
                        D.append(('p', a))
                    D += _tables(x, comments(x.decl_text), private, 'METHOD')
    if silent:
        D += [('h2', '没有说明的对象'), ('p', '、'.join(silent))]
    text = _html(D, name) if format == 'html' else _markdown(D)
    return {'project': pp, 'objects': n, 'without_comment': silent[:50], 'without_comment_count': len(silent), 'report': report('docs', f'{name}.{format}', text), 'bytes': len(text.encode('utf-8'))}


def _users(model):
    out, words = {}, re.compile(r'[A-Za-z_]\w*')
    tops = {o for (o, m) in model.units if not m}
    for u in model.units.values():
        for w in {x.upper() for x in words.findall(st.clean(u.decl_text) + ' ' + st.clean(u.impl_text))} & tops:
            if w != u.obj.upper():
                out.setdefault(w, set()).add(u.obj)
    return out


def _tables(u, note, private, kind):
    out = []
    groups = [('', '成员')] if kind in ('STRUCT', 'UNION') else list(GROUPS) + ([('VAR', '内部变量')] if private or kind == 'PROGRAM' else [])
    for scope, title in groups:
        rows = [[v['name'], _type_text(v['type']), lint.show(v['init']) if v.get('init') and v['init'][0] in lint.EXPR else ('…' if v.get('init') else ''), (f'[{v["at"]}] ' if v.get('at') else '') + note.get(v['line'], '')]
                for v in u.vars if not scope or v['scope'] == scope]
        if rows:
            out += [('b', title), ('table', ['名称', '类型', '初值', '说明'], rows)]
    return out


def _markdown(D):
    esc = lambda s: str(s).replace('|', '\\|').replace('\n', ' ')
    out = []
    for d in D:
        k = d[0]
        if k == 'table':
            out += ['| ' + ' | '.join(d[1]) + ' |', '|' + '---|' * len(d[1])] + ['| ' + ' | '.join(esc(x) for x in r) + ' |' for r in d[2]] + ['']
        else:
            out += [{'h1': '# ', 'h2': '## ', 'h3': '### ', 'h4': '#### '}.get(k, '') + (f'**{d[1]}**' if k == 'b' else d[1]), '']
    return '\n'.join(out)


def _html(D, title):
    e = lambda s: html.escape(str(s))
    out = ['<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>' + e(title) + '</title><style>body{font:15px/1.6 "Microsoft YaHei",sans-serif;max-width:1000px;margin:32px auto;padding:0 16px;color:#1a1a1a}'
           'table{border-collapse:collapse;width:100%;margin:8px 0 16px}td,th{border:1px solid #ccc;padding:4px 8px;text-align:left;vertical-align:top}th{background:#f3f3f3}h2{margin-top:40px}h3{margin-top:28px}</style></head><body>']
    for d in D:
        if d[0] == 'table':
            out.append('<table><tr>' + ''.join(f'<th>{e(x)}</th>' for x in d[1]) + '</tr>' + ''.join('<tr>' + ''.join(f'<td>{e(x)}</td>' for x in r) + '</tr>' for r in d[2]) + '</table>')
        else:
            tag = 'p' if d[0] == 'b' else d[0]
            out.append(f'<{tag}>' + (f'<b>{e(d[1])}</b>' if d[0] == 'b' else e(d[1])) + f'</{tag}>')
    return '\n'.join(out) + '</body></html>'


# ------------------------------------------------------------------ rename a variable or member
RESERVED = {'FB_INIT', 'FB_EXIT', 'FB_REINIT', 'MAIN'}


@c.tool('plc_rename_symbol', '改变量名、结构体成员名、枚举值名、方法名或属性名，并同时改掉整个工程中真正指向它的每一处引用：按类型判断归属，同名但属于别的对象的变量不会被改。包括功能块调用的参数名、继承和接口中的同名方法。'
        '判断不了的位置会列出并停止（force=true 时保留这些位置不改）；改完离线检查，出现新错误就不写入。先用 dry_run=true 查看。everywhere=true 时，GVL 和程序中的变量还会同步改工作副本里的画面、Scope、IO 链接和客户端配置文件（按完整名字 GVL_X.name 匹配）；其余写法列出由人判断。',
        ('project', 'object', 'name', 'new_name'),
        params={'project': WS_PROJECT, 'object': c.S('变量所在的对象，如 FB_Axis、GVL_Main、ST_Data、E_State；方法内的局部变量写 FB_Axis.M_Move', 130, pattern=IDENT + r'(?:\.' + IDENT + '){0,2}'),
                'name': c.S('原名', 63, pattern=IDENT), 'new_name': c.S('新名', 63, pattern=IDENT), 'dry_run': c.B('只列出会改哪些地方'), 'force': c.B('不确定的位置保留原样，其余照改'),
                'everywhere': c.B('同时改画面、Scope、IO 链接、配置文件里的完整名字')}, group='workspace', readonly=False)
def plc_rename_symbol(project, object, name, new_name, dry_run=False, force=False, everywhere=False):
    if not dry_run:
        workspace.need_ws(project)
    if not st.valid_ident(new_name):
        raise c.ToolError('INVALID_ARGS', '新名不合法或是关键字：' + new_name)
    if name == new_name:
        raise c.ToolError('NO_CHANGES', '新旧名称相同')
    model, pp, texts = autofix.load(project)
    unit = pick(model, object)
    sym = Symbols(model)
    n, new = name.upper(), new_name.upper()
    if unit.skip or [p for p, _ in unit.syntax if p == 'decl']:
        raise c.ToolError('PARSE_ERROR', f'{unit.label} 的声明无法读懂，不能安全改名', '先修正语法错误')
    own = next((('var', unit.obj.upper(), unit.member.upper()) for v in unit.vars if v['name'].upper() == n), None)
    if own is None and any(k.upper() == n for k, _ in unit.header.get('members', ())):
        own = ('var', unit.obj.upper(), '')
    if own is None and not unit.member and any((unit.obj.upper(), m) in model.units for m in (n, n + '.GET', n + '.SET')):
        own = ('member', unit.obj.upper())
    if own is None:
        base = sym.inside(unit.obj, n)[0]
        raise c.ToolError('OBJECT_NOT_FOUND', f'{unit.label} 中没有声明 {name}', f'它声明在 {base[1]}，请把 object 改成那个对象' if base else '用 plc_variables 查看变量；改对象名用 plc_rename_object')
    targets = {own}
    if own[0] == 'member':
        if n in RESERVED:
            raise c.ToolError('INVALID_ARGS', f'{name} 是系统调用的方法，不能改名')
        objs, outside = sym.family(unit.obj, name)
        if outside and (model.top(unit.obj).header.get('extends') or model.top(unit.obj).header.get('implements')):
            foreign = [o for o in outside if o not in ('', 'ITCUNKNOWN', '__SYSTEM.IQUERYINTERFACE')]
            if foreign and not force:
                raise c.ToolError('UNCERTAIN', f'{name} 可能是在实现库里的基类或接口：{"、".join(foreign)}', '确认它不是库规定的方法后，用 force=true')
        targets = {('member', o) for o in objs}
    related = {o for k in targets for o in [k[1]]}
    if new != n:
        clash = _clash(model, own, related, new)
        if clash:
            raise c.ToolError('OBJECT_EXISTS', f'{new_name} 已经存在：{clash}', '换一个名字')
    places = sym.places(name)
    hits = [p for p in places if p[3] in targets]
    unsure = [p for p in places if p[3] == UNKNOWN]
    show = lambda p: {'object': p[0].label, 'part': '声明' if p[1] == 'decl' else '实现', 'line': st.line_of(p[0].decl_text if p[1] == 'decl' else p[0].impl_text, p[2]),
                      'text': (p[0].decl_text if p[1] == 'decl' else p[0].impl_text).split('\n')[st.line_of(p[0].decl_text if p[1] == 'decl' else p[0].impl_text, p[2]) - 1].strip()[:160]}
    graphic = [u.label for u in model.units.values() if u.lang not in ('ST', 'NONE', None) and re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', texts.get(str(u.file), ''), re.I)]
    out = {'symbol': f'{unit.label}.{name}', 'new_name': new_name, 'places': len(hits), 'files': len({str(p[0].file) for p in hits}), 'changes': [show(p) for p in hits[:80]],
           'same_name_elsewhere': len(places) - len(hits) - len(unsure)}
    if own[0] == 'member' and len(targets) > 1:
        out['also_in'] = sorted(k[1] for k in targets)
    if unsure:
        out['uncertain'] = [show(p) for p in unsure[:40]]
        out['uncertain_count'] = len(unsure)
    if graphic:
        out['graphic'] = graphic[:20]
    out['outside_code'] = _outside(pp, name, own)
    others = {}
    if everywhere:
        if own[0] != 'var' or own[2] or unit.kind != 'GVL' and unit.header.get('kind') != 'PROGRAM':
            raise c.ToolError('UNSUPPORTED', 'everywhere 只用于 GVL 和程序中的变量', '结构体和功能块的成员没有唯一的完整名字，画面等处要按 outside_code 逐个改')
        out['other_files'], others, out['unresolved'] = _elsewhere(pp, unit.obj, name, new_name)
    if (unsure or graphic) and not force and not dry_run:
        raise c.ToolError('UNCERTAIN', f'有 {len(unsure)} 处无法判断是不是同一个变量' + (f'，{len(graphic)} 个图形程序里出现同名' if graphic else '') + '；没有写入', '看过 uncertain 和 graphic 后，确认它们不是这个变量就用 force=true', **{k: v for k, v in out.items() if k != 'changes'})
    # New texts, built and checked in memory before anything is written.
    edits = {}
    for u, part, pos, _ in hits:
        edits.setdefault((id(u), part), (u, part, []))[2].append(pos)
    files = {}
    for u, part, at in edits.values():
        old = u.decl_text if part == 'decl' else u.impl_text
        bits, last = [], 0
        for p in sorted(at):
            bits += [old[last:p], new_name]
            last = p + len(name)
        files.setdefault(str(u.file), []).append((u, part, ''.join(bits) + old[last:]))
    if own[0] == 'member':
        for _, o in targets:
            files.setdefault(str(model.top(o).file), [])
    fresh = dict(texts)
    for f, changes in files.items():
        t = fresh[f]
        for u, part, text in changes:
            member, acc = autofix.split_member(u)
            kind = None
            if member:
                kind = 'PROPERTY' if acc else next(ch['kind'] for ch in tcobj.parse(t)['children'] if ch['name'].upper() == member.upper())
            t = tcobj.set_code(t, **{'declaration' if part == 'decl' else 'implementation': text}, child_kind=kind, child_name=member, accessor=acc)
        if own[0] == 'member':
            for ch in tcobj.parse(t)['children']:
                if ch['name'].upper() == n:
                    if ch['kind'] == 'PROPERTY':
                        t = tcobj.set_code(t, declaration=autofix.replace_ident(ch['declaration'], name, new_name)[0], child_kind='PROPERTY', child_name=ch['name'])
                    t = re.sub(r'(<(?:Method|Action|Property|Transition)\s+Name=")' + re.escape(ch['name']) + '"', lambda m: m[1] + new_name + '"', t)
                    t = tcobj.drop_lineids(t, tcobj.parse(t)['name'] + '.' + ch['name'])
        fresh[f] = t
    before = {(d['file'], d['line'], d['code']) for d in model.compile()}
    worse = [d for d in autofix.load(project, fresh)[0].compile() if (d['file'], d['line'], d['code']) not in before]
    if worse:
        raise c.ToolError('CHECK_FAILED', '改名后离线检查出现新错误，没有写入任何文件', '名称可能与别处冲突；换一个名字', errors=[f'{d["object"]} 第 {d["line"]} 行：{d["message"]}' for d in worse[:10]])
    out['offline_check'] = '没有新错误'
    if dry_run:
        out['dry_run'] = True
        return out
    for f in files:
        fs.save(f, fresh[f], fs.load(f, meta=True)[2])
    for f, (text, info) in others.items():
        fs.save(f, text, info, kinds={'.' + f.rsplit('.', 1)[1].lower()})
    workspace.touched()
    out['written'] = sorted([*files, *others])
    out['next'] = '编译验证：plc_change(build) 或 xae_build；不满意可 workspace_undo'
    return out


def _clash(model, own, related, new):
    if own[0] == 'var' and own[2]:
        u = model.units[(own[1], own[2])]
        return next((f'{u.label}.{v["name"]}' for v in u.vars if v['name'].upper() == new), None) or (f'{own[1]} 的成员会被遮住' if new in model.fields(own[1]) or model.member(own[1], new) else None)
    for (o, m), u in model.units.items():
        if o in related or own[0] == 'var' and own[1] in {x.obj.upper() for x in model.chain(o)}:
            if m.split('.')[0] == new:
                return u.label
            hit = next((v['name'] for v in u.vars if v['name'].upper() == new), None) or next((k for k, _ in u.header.get('members', ()) if k.upper() == new), None)
            if hit:
                return f'{u.label}.{hit}'
    top = model.top(own[1])
    if top.kind == 'GVL' and own[1] not in model.qualified:
        g = model.memo()._var.get(new)
        if g:
            return f'{g[0]}.{new}'
        return next((u.label + '.' + v['name'] for u in model.units.values() for v in u.vars if v['name'].upper() == new and u.kind != 'GVL' and u.header.get('kind') not in ('STRUCT', 'UNION')), None)
    return None


def _elsewhere(pp, obj, name, new_name):
    """(changes, {file: (new text, file info)}, places a person has to look at) in everything of the working copy that is not ST."""
    root = fs.resolve('/'.join(fs.norm(*fs.split(pp)).split('/')[:2]), allow_dir=True)[1]
    full = re.compile(r'(?<![\w.])(' + re.escape(obj) + r'\.)' + re.escape(name) + r'(?!\w)', re.I)
    loose = re.compile(r'(?<![\w])' + re.escape(name) + r'(?!\w)', re.I)
    kinds = {'.tcvis', '.tcscopex', '.tsproj', '.xti', '.tcrecipe', '.xml', '.json', '.csv', '.ini', '.cfg', '.config', '.yaml', '.yml', '.view', '.content', '.usercontrol', '.py', '.cs'}
    changes, new, left = [], {}, []
    for f in sorted(root.rglob('*')):
        if f.suffix.lower() not in kinds or not f.is_file() or fs.linked(f) or {x.lower() for x in f.relative_to(root).parts[:-1]} & {'_trash', '_export', '_boot', '_compileinfo', '_libraries', '.vs'} or f.stat().st_size > 32 << 20:
            continue
        rel = fs.rel_of(f)
        text, _, info = fs.read(fs.resolve(rel, kinds={f.suffix.lower()})[1], rel)
        if f.suffix.lower() in ('.tsproj', '.xti') and 'TISC^' in text and full.search(text):
            left.append({'file': rel, 'line': text.count('\n', 0, full.search(text).start()) + 1, 'text': obj + '.' + name, 'why': '工程含 TwinSAFE 链接，配置文件没有改；在 XAE 编译后重新核对链接'})
            continue
        done, n = full.subn(lambda m: m[1] + new_name, text)
        if n:
            new[rel] = (done, info)
            changes.append({'file': rel, 'places': n, 'lines': sorted({text.count('\n', 0, m.start()) + 1 for m in full.finditer(text)})[:20]})
        for m in list(loose.finditer(done))[:20]:
            i = done.rfind('\n', 0, m.start()) + 1
            left.append({'file': rel, 'line': done.count('\n', 0, m.start()) + 1, 'text': done[max(i, m.start() - 60):m.end() + 40].split('\n')[0].strip(), 'why': '只有名字，没有完整路径，无法判断是不是这个变量'})
    return changes, new, left[:60]


def _outside(pp, name, own):
    """Places outside the ST code that may use the name: pages, IO links, HMI and recipe files. Only counted."""
    root = fs.resolve(pp)[1].parents[1]
    pat = re.compile(r'(?<!\w)' + re.escape(own[1]) + r'(?:\.\w+)*\.' + re.escape(name) + r'(?!\w)|\.' + re.escape(name) + r'(?!\w)', re.I)
    out = []
    for f in root.rglob('*'):
        if f.suffix.lower() in ('.tcvis', '.tsproj', '.xti', '.view', '.content', '.usercontrol', '.tcrecipe', '.tcgtlo') and f.is_file():
            try:
                k = len(pat.findall(f.read_text(encoding='utf-8-sig', errors='replace')))
            except OSError:
                continue
            if k:
                out.append({'file': f.name, 'possible_places': k})
    return out or '画面、IO 链接和 HMI 文件中没有出现这个名字'


# ------------------------------------------------------------------ tasks
@c.tool('plc_task_file', '查看或修改 PLC 任务（.TcTTO）：周期、优先级、调用哪些程序及顺序。周期和优先级同时写到 .tsproj 的系统任务和 PLC 实例，三处保持一致；查看时会指出不一致。只改工作区；修改后需在 XAE 中编译和激活才生效，本工具不激活。检查：周期是 0.05 ms 的整数倍、被调用的程序存在、同一程序不被两个任务调用。',
        ('project',), params={'project': PROJECT, 'task': c.S('任务名；只有一个任务时可省略', 63), 'cycle_ms': {'type': 'number', 'minimum': 0.05, 'maximum': 60000, 'description': '新周期（毫秒），如 1、2、10'},
                              'priority': c.I('新优先级（1 最高）', 1, 62), 'calls': c.A(c.S('程序名', 130), '新的调用列表（按顺序，整体替换）', 50)}, group='workspace', readonly=False)
def plc_task_file(project, task=None, cycle_ms=None, priority=None, calls=None):
    pp, _, objs = project_objects(project)
    tasks = [(rel, o) for rel, o in objs if o.get('tag') == 'Task']
    programs = {o['name'].upper(): o['name'] for _, o in objs if o.get('kind') == 'PROGRAM'}
    view = [{'task': o['name'], 'file': rel, 'cycle_ms': int(o['task']['cycle_us'] or 0) / 1000, 'priority': int(o['task']['priority'] or 0), 'calls': o['task']['calls']} for rel, o in tasks]
    if cycle_ms is None and priority is None and calls is None:
        called = {x.upper().split('.')[-1] for t in view for x in t['calls']}
        off = tasksync.problems(pp, view)
        return {'project': pp, 'tasks': view, **({'system_differs': off, 'fix': '编译器会拒绝：再用同样的 cycle_ms（和 priority）调用一次，会把 .tsproj 改成一致'} if off else {'system_matches': True}), 'programs_without_task': sorted(n for k, n in programs.items() if k not in called), 'note': '没有被任务直接调用的程序可能由别的程序调用'}
    hit = [x for x in tasks if not task or x[1]['name'].upper() == task.upper()]
    if len(hit) != 1:
        raise c.ToolError('OBJECT_NOT_FOUND', f'没有任务 {task}' if task else f'工程有 {len(tasks)} 个任务，请给出 task', '可用：' + '、'.join(o['name'] for _, o in tasks))
    rel, o = hit[0]
    workspace.need_ws(rel)
    text, _, info = fs.load(rel, meta=True)
    new = text
    if cycle_ms is not None:
        us = round(cycle_ms * 1000)
        if us % 50 or abs(us - cycle_ms * 1000) > 1e-6:
            raise c.ToolError('INVALID_ARGS', '周期必须是 0.05 ms 的整数倍')
        new = re.sub(r'(<CycleTime>)\s*\d*\s*(</CycleTime>)', lambda m: f'{m[1]}{us}{m[2]}', new, count=1)
    if priority is not None:
        other = [t['task'] for t in view if t['priority'] == priority and t['task'] != o['name']]
        if other:
            raise c.ToolError('INVALID_ARGS', f'优先级 {priority} 已被任务 {other[0]} 使用', '每个任务用不同的优先级；周期短的任务优先级数字小')
        new = re.sub(r'(<Priority>)\s*\d*\s*(</Priority>)', lambda m: f'{m[1]}{priority}{m[2]}', new, count=1)
    if calls is not None:
        miss = [x for x in calls if x.upper().split('.')[-1] not in programs]
        if miss:
            raise c.ToolError('OBJECT_NOT_FOUND', '工程中没有程序：' + '、'.join(miss), '可用：' + '、'.join(sorted(programs.values())))
        twice = [x for x in calls for t in view if t['task'] != o['name'] and x.upper() in {y.upper() for y in t['calls']}] + [x for x in {y.upper() for y in calls} if [y.upper() for y in calls].count(x) > 1]
        if twice:
            raise c.ToolError('INVALID_ARGS', '程序被调用两次：' + '、'.join(twice), '同一程序由两个任务调用会互相覆盖数据')
        nl = '\r\n' if '\r\n' in text else '\n'
        body = nl.join(f'    <PouCall>{nl}      <Name>{programs[x.upper().split(".")[-1]]}</Name>{nl}    </PouCall>' for x in calls)
        spans = list(re.finditer(r'[ \t]*<PouCall>.*?</PouCall>[ \t]*(?:\r?\n)?', new, re.S))
        if spans:
            new = new[:spans[0].start()] + body + nl + re.sub(r'[ \t]*<PouCall>.*?</PouCall>[ \t]*(?:\r?\n)?', '', new[spans[0].start():], flags=re.S)
        else:
            i = new.rindex('</Task>')
            i = new.rfind('\n', 0, i) + 1
            new = new[:i] + body + nl + new[i:]
    got = tcobj.parse(new)['task']
    same = new == text
    sys_ = None
    if cycle_ms is not None or priority is not None:      # the system task and the PLC context must say the same, or the compiler refuses the project
        sys_ = tasksync.sync(pp, o['name'], int(got['cycle_us'] or 0) / 1000, int(got['priority'] or 0), int(o['task']['priority'] or 0))
    if same and not (sys_ or {}).get('files'):
        raise c.ToolError('NO_CHANGES', '任务已经是这样')
    if not same:
        fs.save(rel, new, info)
    workspace.touched()
    out = {'task': o['name'], 'file': rel, 'before': o['task'], 'after': got, **({'system': sys_} if sys_ else {}), 'next': '在 XAE 中编译；周期和优先级要激活配置后才生效，需工程师确认'}
    if cycle_ms is not None:
        out['check'] = [*([] if sys_['synced'] else ['系统任务没有同步：' + sys_['reason'] + '；编译会报 No Task below System->Tasks']), '定时、滤波、积分等按周期计算的代码要重新核对', '周期变短会增加 CPU 负荷，用 plc_metrics 和实际测量确认']
    return out


# ------------------------------------------------------------------ recorded tests
def _probe(model, t, u, limits=()):
    """Values worth trying for one input: by type, and around the numbers the code compares with."""
    r = model.resolve(t)
    if r[0] == 'enum':
        return list(dict.fromkeys(model.enum(r[1]).values()))[:12]
    if r[0] != 'b':
        return []
    k = r[1]
    if k == 'BOOL':
        return [True]
    if k in stsim.INTS:
        bits, signed = stsim.INTS[k][0], stsim.INTS[k][1]
        lo, hi = (-2 ** (bits - 1), 2 ** (bits - 1) - 1) if signed else (0, 2 ** bits - 1)
        near = [n + d for n in limits if n == int(n) for d in (-1, 0, 1)]
        return list(dict.fromkeys(int(x) for x in near[:12] + [1, hi, lo] if x and lo <= x <= hi))
    if k in ('REAL', 'LREAL'):
        return list(dict.fromkeys([float(n) + d for n in limits[:6] for d in (-0.001, 0.0, 0.001)] + [1.0, -1.0, 1000.0]))
    if k in ('TIME', 'LTIME'):
        return [100]
    return []


def _plain(v):
    return isinstance(v, (bool, int, str)) or isinstance(v, float) and v == v and abs(v) != float('inf')


@c.tool('st_test_generate', '为功能块自动生成 st_test 测试文件：逐个改变输入（开关、边界值、枚举各值、非法枚举值），在离线模拟器里运行并把当前输出记为期望值。用途是改代码前先固定现有行为，之后任何变化都会被发现。'
        '期望值只代表“现在是这样”，不代表“正确”，需人核对。不覆盖已有测试文件。', ('project', 'fb'),
        params={'project': WS_PROJECT, 'fb': c.S('功能块名', 130), 'file': c.S('写到哪里，默认 工作副本/tests/<功能块>.recorded.json'), 'cycle_ms': c.I('周期（毫秒），默认 10', 1, 1000), 'cycles': c.I('每一步运行几个周期，默认 3', 1, 1000)},
        group='workspace', readonly=False)
def st_test_generate(project, fb, file=None, cycle_ms=10, cycles=3):
    workspace.need_ws(project)
    model, pp, _ = autofix.load(project)
    u = model.top(fb)
    if u is None or u.header.get('kind') != 'FUNCTION_BLOCK':
        raise c.ToolError('OBJECT_NOT_FOUND', '工程中没有功能块 ' + fb)
    rel = file or '/'.join(fs.split(pp)[1][:1] and ['workspace', fs.split(pp)[1][0], 'tests', u.obj + '.recorded.json'])
    workspace.need_ws(rel)
    if not rel.lower().endswith('.json'):
        raise c.ToolError('INVALID_ARGS', 'file 必须以 .json 结尾')
    if fs.resolve(rel, must_exist=False, kinds={'.json'})[1].exists():
        raise c.ToolError('OBJECT_EXISTS', '测试文件已存在，不会覆盖：' + rel, '换一个 file，或确认后手动删除旧文件')
    bad = model.compile()
    if bad:
        raise c.ToolError('CHECK_FAILED', '源码有错误，先修正再生成测试', errors=[f'{d["object"]} 第 {d["line"]} 行：{d["message"]}' for d in bad[:10]])
    f = model.fields(u.obj)
    inputs = [v for v in f.values() if v['scope'] == 'VAR_INPUT']
    outputs = [v['name'] for v in f.values() if v['scope'] == 'VAR_OUTPUT']
    plan = [('默认输入', [({}, cycles)])]
    limits = sorted({abs(x[2]) for (o, _), b in model.units.items() if o in {y.obj.upper() for y in model.chain(u.obj)} for stm in lint.statements(b.code) for e in lint.exprs(stm) for n in lint.walk(e)
                     if n[0] == 'bin' and n[2] in ('=', '<>', '<', '>', '<=', '>=') for x in n[3:5] if x[0] == 'lit' and isinstance(x[2], (int, float)) and not isinstance(x[2], bool) and abs(x[2]) < 1e9})
    probes = {v['name']: _probe(model, v['type'], u, limits) for v in inputs}
    for v in inputs:
        for val in probes[v['name']]:
            back = False if val is True else 0 if not isinstance(val, float) else 0.0
            plan.append((f'{v["name"]} = {val}', [({v['name']: val}, 1), ({}, cycles), ({v['name']: back}, cycles)]))
    flags = [v['name'] for v in inputs if model.resolve(v['type']) == ('b', 'BOOL')]
    if 1 < len(flags) <= 16:
        plan.append(('全部开关为 TRUE', [({k: True for k in flags}, cycles), ({flags[0]: False}, cycles)]))
        for a in flags[1:6]:
            plan.append((f'{flags[0]} 之后 {a}', [({flags[0]: True}, cycles), ({a: True}, cycles), ({flags[0]: False}, cycles)]))
    # Conditions often need several inputs at once: all switches on, every mode with every number.
    modes = [(v['name'], x) for v in inputs if model.resolve(v['type'])[0] == 'enum' for x in probes[v['name']]] or [None]
    numbers = [(v['name'], x) for v in inputs if model.resolve(v['type'])[0] == 'b' and model.resolve(v['type'])[1] != 'BOOL' for x in probes[v['name']]] or [None]
    if (flags or modes != [None]) and len(inputs) > 1:
        for m in modes:
            for n in numbers:
                extra = dict(x for x in (m, n) if x)
                if extra:
                    plan.append(('开关全开，' + '，'.join(f'{k} = {x}' for k, x in extra.items()), [({**{k: True for k in flags}, **extra}, cycles)]))
    try:
        sim, cases, failed = stsim.Sim(model, coverage=True), [], []
    except (Unsupported, KeyError, IndexError, ValueError, TypeError) as e:
        raise c.ToolError('UNSUPPORTED', f'{fb} 不能离线模拟：{e}', '它依赖库或硬件；把这部分放进接口后再测试') from None
    for i, (title, steps) in enumerate(plan[:200], 1):
        if i > 1:
            sim.reset()
        try:
            inst = sim.default(('fb', u.obj.upper()))
            rows = []
            for set_, n in steps:
                for k, val in set_.items():
                    repair._set(sim, inst, k, val)
                for _ in range(n):
                    sim.run_fb(inst)
                    sim.now += cycle_ms
                got = {k: repair._get(sim, inst, k) for k in outputs}
                rows.append({'set': set_, 'cycles': n, 'expect': {k: x for k, x in got.items() if _plain(x)}})
            cases.append({'id': f'{i:03d}', 'title': title, 'steps': rows})
        except stsim.RuntimeProblem as e:
            failed.append({'case': title, 'problem': '运行错误：' + str(e)})
        except (Unsupported, KeyError, IndexError, ValueError, TypeError) as e:
            raise c.ToolError('UNSUPPORTED', f'{fb} 不能离线模拟：{e}', '它依赖库或硬件；把这部分放进接口后再测试') from None
    spec = {'fb': u.obj, 'cycle_ms': cycle_ms, 'origin': 'recorded', 'note': '期望值由离线模拟器记录现有代码的行为，不代表正确；请工程师核对后再作为验收依据', 'cases': cases}
    if cases:
        fs.save(rel, json.dumps(spec, ensure_ascii=False, indent=1), create=True, kinds={'.json'})
    cov = repair.coverage(model, sim, u.obj)
    return {'test': rel if cases else None, 'fb': u.obj, 'cases': len(cases), 'inputs': [v['name'] for v in inputs], 'outputs': outputs, 'runtime_errors': failed, 'coverage': cov, 'evidence': 'MOCK', **({'left_out': len(plan) - 200} if len(plan) > 200 else {}),
            'next': '核对期望值；改代码后运行 st_test' + ('；没有执行到的行要手工补测试' if cov['missed'] else '')}


# ------------------------------------------------------------------ compare
def _code(text):
    return re.sub(r'\s+', ' ', st.clean(text)).strip().upper()


@c.tool('plc_compare', '按含义对比两个 PLC 工程或同一工程的两个版本：新增/删除/改动的对象，接口变量的增减和类型变化，枚举值、任务和库的变化；区分“只改注释或空格”和“逻辑改变”，并标出会影响调用方、掉电保持数据、内存布局的改动。',
        ('before', 'after'), params={'before': PROJECT, 'after': PROJECT, 'limit': c.I('最多列几个对象，默认 100', 1, 1000), 'online_change': c.B('同时分析从 before 在线变更到 after 的影响：哪些改动只能下载，哪些实例会被复制，指针、ADS 句柄和画面要做什么')}, group='project')
def plc_compare(before, after, limit=100, online_change=False):
    a, pa, _ = autofix.load(before)
    b, pb, _ = autofix.load(after)
    rows, only_text = [], []
    for k in dict.fromkeys(list(a.units) + list(b.units)):
        x, y = a.units.get(k), b.units.get(k)
        if x is None or y is None:
            u = y or x
            rows.append({'object': u.label, 'change': '新增' if x is None else '删除', 'breaking': y is None})
            continue
        if x.decl_text == y.decl_text and x.impl_text == y.impl_text and x.lang == y.lang:
            continue
        if _code(x.decl_text) == _code(y.decl_text) and _code(x.impl_text) == _code(y.impl_text) and re.findall(r'\{[^}]*\}', x.decl_text) == re.findall(r'\{[^}]*\}', y.decl_text) \
                and re.findall(r"'[^'\n]*'", x.impl_text) == re.findall(r"'[^'\n]*'", y.impl_text) and re.findall(r"'[^'\n]*'", x.decl_text) == re.findall(r"'[^'\n]*'", y.decl_text):
            only_text.append(x.label)
            continue
        row = {'object': x.label, 'change': '修改', 'breaking': False}
        va, vb = {v['name'].upper(): v for v in x.vars}, {v['name'].upper(): v for v in y.vars}
        notes = []
        for n in dict.fromkeys(list(va) + list(vb)):
            p, q = va.get(n), vb.get(n)
            face = (p or q)['scope'] in ('VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR_GLOBAL') or x.header.get('kind') in ('STRUCT', 'UNION')
            kept = any(v and v.get('keep') for v in (p, q))
            if p is None or q is None:
                notes.append(f'{"新增" if p is None else "删除"}{(p or q)["scope"] or "成员"} {(p or q)["name"]} : {_type_text((p or q)["type"])}' + ('（掉电保持）' if kept else ''))
                row['breaking'] |= q is None and face or kept or p is None and q['scope'] == 'VAR_IN_OUT'
            else:
                ta, tb = _type_text(p['type']).upper(), _type_text(q['type']).upper()
                if ta != tb:
                    notes.append(f'{p["name"]} 类型 {_type_text(p["type"])} → {_type_text(q["type"])}' + ('（掉电保持）' if kept else ''))
                    row['breaking'] |= face or kept
                if p['scope'] != q['scope']:
                    notes.append(f'{p["name"]} 从 {p["scope"]} 移到 {q["scope"]}')
                    row['breaking'] = True
                ia, ib = (repr(_strip_lines(v['init'])) if v.get('init') is not None else None for v in (p, q))
                if ia != ib:
                    notes.append(f'{p["name"]} 初值改变')
                if p.get('at') != q.get('at'):
                    notes.append(f'{p["name"]} 地址 {p.get("at")} → {q.get("at")}')
                    row['breaking'] = True
        if x.header.get('kind') == 'ENUM' and y.header.get('kind') == 'ENUM':
            try:
                ea, eb = a.enum(x.obj), b.enum(y.obj)
                for n in dict.fromkeys(list(ea) + list(eb)):
                    if ea.get(n) != eb.get(n):
                        notes.append(f'枚举 {n}：{ea.get(n, "没有")} → {eb.get(n, "没有")}')
                        row['breaking'] |= n in ea
            except Unsupported:
                notes.append('枚举值无法全部计算')
        if x.header.get('kind') in ('STRUCT', 'UNION'):
            try:
                la, lb = layout.members(a, x), layout.members(b, y)
                if la['size'] != lb['size']:
                    notes.append(f'大小 {la["size"]} → {lb["size"]} 字节')
                    row['breaking'] = True
            except (layout.Unknown, Unsupported):
                pass
        for key, title in (('extends', '基类'), ('implements', '接口'), ('returns', '返回类型')):
            p, q = x.header.get(key), y.header.get(key)
            p, q = (_type_text(p), _type_text(q)) if key == 'returns' else (p, q)
            if (p or None) != (q or None):
                notes.append(f'{title} {p or "没有"} → {q or "没有"}')
                row['breaking'] = True
        if _code(x.impl_text) != _code(y.impl_text) or re.findall(r"'[^'\n]*'", x.impl_text) != re.findall(r"'[^'\n]*'", y.impl_text):
            la, lb = ([' '.join(l.split()).upper() for l in st.clean(t).split('\n') if l.strip()] for t in (x.impl_text, y.impl_text))
            import difflib
            ops = [o for o in difflib.SequenceMatcher(None, la, lb, autojunk=False).get_opcodes() if o[0] != 'equal'] if len(la) * len(lb) < 4_000_000 else []
            notes.append(f'逻辑改变：删除 {sum(o[2] - o[1] for o in ops)} 行，新增 {sum(o[4] - o[3] for o in ops)} 行')
            row['logic'] = True
        if x.lang != y.lang:
            notes.append(f'语言 {x.lang} → {y.lang}')
        row['details'] = notes[:40] or ['属性或格式改变']
        rows.append(row)
    ta, tb = ({t['name']: (t['cycle_ms'], t['calls']) for t in m.tasks} for m in (a, b))
    tasks = [{'task': n, 'before': ta.get(n), 'after': tb.get(n)} for n in dict.fromkeys(list(ta) + list(tb)) if ta.get(n) != tb.get(n)]
    rows.sort(key=lambda r: (not r['breaking'], r['object'].upper()))
    return {'before': pa, 'after': pb, 'same': not rows and not tasks and a.libs == b.libs, 'changed': len(rows), 'breaking': sum(r['breaking'] for r in rows), 'objects': rows[:limit], 'only_comments_or_format': only_text[:100],
            'tasks': tasks, 'libraries_added': sorted(b.libs - a.libs), 'libraries_removed': sorted(a.libs - b.libs),
            'note': 'breaking 表示调用方、保持数据、画面或通信对方可能受影响，下载前要核对；是否能在线修改以 TwinCAT 判断为准', 'basis': SOURCE, **({'online_change': onlinechange.impact(a, b, _type_text)} if online_change else {})}


def _strip_lines(n):
    """An expression without its line numbers."""
    if isinstance(n, tuple):
        return tuple(_strip_lines(x) for i, x in enumerate(n) if not (i == 1 and isinstance(x, int) and isinstance(n[0], str)))
    return [_strip_lines(x) for x in n] if isinstance(n, list) else n


# ------------------------------------------------------------------ attributes
ATTR = re.compile(r"\{\s*attribute\s+'([^']+)'\s*(?::=\s*'([^']*)')?\s*\}", re.I)


@c.tool('plc_attribute', "查看、添加或去掉 PLC 属性（{attribute '…'}），如 pack_mode、qualified_only、strict、TcRpcEnable、OPC.UA.DA、no_assign。target 是对象本身或某个变量；添加前核对属性名是否存在、是否适合这种对象。只改工作区。",
        ('file',), params={'file': c.S('.TcPOU/.TcDUT/.TcGVL/.TcIO 文件'), 'action': c.S('list 查看（默认）| set 添加或改值 | remove 去掉', enum=('list', 'set', 'remove')), 'name': c.S('属性名', 80, pattern=r"[A-Za-z_][\w.\-]*"),
                           'value': c.S('属性值，可选', 200, pattern=r"[^'{}\n]*", min_len=0), 'variable': c.S('放在这个变量上；不给时放在对象上', 63, pattern=IDENT), 'member': c.S('方法/属性/动作名', 63, pattern=IDENT)}, group='workspace', readonly=False)
def plc_attribute(file, action='list', name=None, value=None, variable=None, member=None):
    text, _, info = fs.load(file, meta=True)
    obj = tcobj.parse(text)
    ch = None
    if member:
        ch = next((x for x in obj['children'] if x['name'].upper() == member.upper()), None)
        if ch is None:
            raise c.ToolError('OBJECT_NOT_FOUND', f'{obj["name"]} 中没有成员 {member}')
    if action == 'list':
        rows = []
        for part, decl, _ in tcobj.all_code(obj):
            lines = decl.split('\n')
            for i, l in enumerate(lines):
                for m in ATTR.finditer(l):
                    after = next((x.strip() for x in lines[i + 1:] if x.strip() and not x.strip().startswith(('{', '//', '(*'))), '')
                    rows.append({'in': part or obj['name'], 'line': i + 1, 'name': m[1], **({'value': m[2]} if m[2] is not None else {}), 'before': after[:80]})
        return {'file': file, 'object': obj['name'], 'attributes': rows}
    workspace.need_ws(file)
    if not name:
        raise c.ToolError('INVALID_ARGS', '缺少 name')
    decl = (ch or obj)['declaration']
    nl = '\r\n' if '\r\n' in decl else '\n'
    lines = decl.replace('\r\n', '\n').split('\n')
    if variable:
        v = [x for x in st.vars_of(decl) + ([dict(m, line=0) for m in st.struct_members(decl)] if obj.get('kind') in ('STRUCT', 'UNION') else []) if x['name'].upper() == variable.upper()]
        if not v:
            raise c.ToolError('OBJECT_NOT_FOUND', f'没有变量 {variable}')
        clean = st.mask('\n'.join(lines)).split('\n')
        at = next((i for i, l in enumerate(clean) if re.match(r'\s*(?:\w+\s*,\s*)*' + re.escape(variable) + r'\s*(?:,|:(?!=)|AT\b)', l, re.I)), None)
        if at is None:
            raise c.ToolError('UNSUPPORTED', f'{variable} 不在自己单独的一行', '先把声明分成一行一个变量')
        if ',' in clean[at].split(':')[0]:
            raise c.ToolError('UNSUPPORTED', '这一行同时声明了几个变量，属性会作用于全部', '先把声明分成一行一个变量')
    else:
        clean = st.mask('\n'.join(lines)).split('\n')
        at = next((i for i, l in enumerate(clean) if l.strip()), 0)
    # Attributes stand on the lines directly above the target.
    top = at
    while top > 0 and (lines[top - 1].strip().startswith(('{', '//', '(*')) or not variable and not lines[top - 1].strip()):
        top -= 1
    have = next((i for i in range(top, at + 1) for m in ATTR.finditer(lines[i]) if m[1].upper() == name.upper()), None)
    if action == 'remove':
        if have is None:
            raise c.ToolError('NO_CHANGES', f'没有属性 {name}')
        left = ATTR.sub(lambda m: '' if m[1].upper() == name.upper() else m[0], lines[have])
        if left.strip():
            lines[have] = left
        else:
            del lines[have]
    else:
        known = next((i for i in reference_data()['areas']['attribute']['items'] if i['name'].upper() == name.upper()), None)
        new = f"{{attribute '{known['name'] if known else name}'" + (f" := '{value}'" if value is not None else '') + '}'
        if have is not None:
            lines[have] = ATTR.sub(lambda m: new if m[1].upper() == name.upper() else m[0], lines[have])
        else:
            lines.insert(at, re.match(r'[ \t]*', lines[at])[0] + new)
    out = nl.join(lines)
    if out == decl:
        raise c.ToolError('NO_CHANGES', '属性已经是这样')
    fresh = tcobj.set_code(text, declaration=out, child_kind=ch['kind'] if ch else None, child_name=ch['name'] if ch else None)
    fs.save(file, fresh, info)
    workspace.touched()
    r = {'file': file, 'object': obj['name'] + ('.' + ch['name'] if ch else ''), 'target': variable or '对象本身', 'action': action, 'attribute': name, **({'value': value} if value is not None else {}), 'next': '编译验证：plc_change(build) 或 xae_build'}
    if action == 'set' and not known:
        r['warning'] = f'{name} 不在已知属性表里；TwinCAT 会忽略不认识的属性，请核对拼写'
    elif action == 'set':
        r['about'] = known['about']
        if name.lower() == 'pack_mode':
            r['warning'] = '改变 pack_mode 会改变内存布局：通信对方、保持数据和上位机结构体要一起改；用 plc_layout 核对'
    return r


# ------------------------------------------------------------------ plain text exchange
MARK = re.compile(r'^//@ (.+?) (declaration|implementation)[ \t]*\r?$', re.M)


def _sections(o):
    """(label, part, text, editable) for every piece of an object."""
    yield 'OBJECT', 'declaration', o['declaration'], True
    im = o.get('implementation') or {}
    if im:
        yield 'OBJECT', 'implementation', im.get('text') or '', im.get('lang') == 'ST'
    for ch in o['children']:
        label = f'{ch["kind"]} {ch["name"]}'
        if ch['kind'] not in ('ACTION', 'TRANSITION'):
            yield label, 'declaration', ch['declaration'], True
        im = ch.get('implementation') or {}
        if ch['kind'] != 'PROPERTY' and im:
            yield label, 'implementation', im.get('text') or '', im.get('lang') == 'ST'
        for acc in ('get', 'set'):
            if acc in ch:
                yield f'{label}.{acc}', 'declaration', ch[acc]['declaration'], True
                im = ch[acc].get('implementation') or {}
                yield f'{label}.{acc}', 'implementation', im.get('text') or '', im.get('lang') == 'ST'


@c.tool('plc_text', '把 PLC 工程导出成纯文本 .st 文件（每个对象一个文件，按文件夹存放），便于阅读、全文搜索、Git 对比或用别的编辑器修改；改完后再导入工作副本。导入时逐段核对：源文件在导出后被改过、标记被破坏或不是 ST 的部分都会拒绝，全部通过才一起写入。',
        ('project', 'action'), params={'project': PROJECT, 'action': c.S('export 导出 | import 导入（只改工作区）', enum=('export', 'import')), 'folder': c.S('output/plc_text 下的文件夹名，默认用工程名', 80, pattern=r'[\w.\-]+'), 'dry_run': c.B('import：只列出会改什么')},
        group='workspace', readonly=False)
def plc_text(project, action, folder=None, dry_run=False):
    pp, _, objs = project_objects(project)
    folder = folder or plc_name(pp)
    if set(folder) <= {'.'}:
        raise c.ToolError('INVALID_ARGS', 'folder 不合法')
    root = c.output_dir() / 'plc_text' / folder
    base = pp.rsplit('/', 1)[0] + '/'
    if action == 'export':
        files = {}
        for rel, o in objs:
            if o.get('tag') not in ('POU', 'GVL', 'DUT', 'Itf'):
                continue
            inside = rel[len(base):] if rel.startswith(base) else rel.rsplit('/', 1)[-1]
            text = f'//@ {inside}\n'
            for label, part, body, ok in _sections(o):
                text += f'//@ {label} {part}\n' + (body.replace('\r\n', '\n').rstrip('\n') + '\n' if ok else '// 图形语言，不能用文本表示\n')
            files[inside.rsplit('.', 1)[0] + '.st'] = (text, rel, o['sha256'])
        if root.exists() and not (root / 'manifest.json').is_file():
            raise c.ToolError('OBJECT_EXISTS', f'output/plc_text/{folder} 已存在，但不是本工具导出的', '换一个 folder')
        if root.exists():
            old = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
            changed = [n for n, x in old['files'].items() if (root / n).is_file() and hashlib.sha256((root / n).read_bytes()).hexdigest() != x['text_sha256']]
            if changed:
                raise c.ToolError('OBJECT_EXISTS', f'文件夹里有 {len(changed)} 个改过但还没导入的文件，不会覆盖：' + '、'.join(changed[:5]), '先 import，或换一个 folder')
        man = {}
        root.mkdir(parents=True, exist_ok=True)
        for n, (text, rel, sha) in files.items():
            f = root / n
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(text.encode('utf-8'))
            man[n] = {'source': rel, 'sha256': sha, 'text_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest()}
        (root / 'manifest.json').write_text(json.dumps({'plcproj': pp, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'files': man}, ensure_ascii=False, indent=1), encoding='utf-8')
        return {'folder': f'output/plc_text/{folder}', 'files': len(files), 'next': '修改 .st 文件时保留 //@ 开头的标记行；完成后 action=import'}
    workspace.need_ws(pp)
    try:
        man = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise c.ToolError('NOT_FOUND', f'没有导出记录：output/plc_text/{folder}', '先 action=export') from None
    if man['plcproj'] != pp:
        raise c.ToolError('CONFLICT', f'这个文件夹是从 {man["plcproj"]} 导出的，不是 {pp}')
    by = {rel: o for rel, o in objs}
    plan, changes = [], []
    for n, x in man['files'].items():
        f = root / n
        if not f.is_file() or fs.linked(f):
            continue
        data = f.read_bytes()
        if hashlib.sha256(data).hexdigest() == x['text_sha256']:
            continue
        rel, o = x['source'], by.get(x['source'])
        if o is None or o.get('sha256') != x['sha256']:
            raise c.ToolError('CONFLICT', f'{rel} 在导出之后被改过或移除，没有导入任何文件', '重新 export 到新的 folder，再把修改合并过去')
        text = data.decode('utf-8-sig').replace('\r\n', '\n')
        marks = list(MARK.finditer(text))
        got = {(m[1], m[2]): text[m.end() + 1:marks[i + 1].start() if i + 1 < len(marks) else len(text)] for i, m in enumerate(marks)}
        want = {(a, b): (t, ok) for a, b, t, ok in _sections(o)}
        if set(got) != set(want) or len(marks) != len(want):
            raise c.ToolError('PARSE_ERROR', f'{n} 的标记行被改动，没有导入任何文件', '只修改标记之间的代码；新增方法用 plc_add_member')
        src, _, info = fs.load(rel, meta=True)
        new = src
        for (label, part), body in got.items():
            old, ok = want[(label, part)]
            body = body.rstrip('\n')
            if not ok or body == old.replace('\r\n', '\n').rstrip('\n'):
                continue
            kind, _, member = label.partition(' ')
            member, _, acc = member.partition('.')
            new = tcobj.set_code(new, **{part: body}, child_kind=None if label == 'OBJECT' else kind, child_name=member or None, accessor=acc.capitalize() or None)
            changes.append({'file': rel, 'part': label + ' ' + part})
        if tcobj.parse(new)['declaration'] and st.header(tcobj.parse(new)['declaration']).get('name') not in (None, o['name']):
            raise c.ToolError('INVALID_ARGS', f'{n} 改了对象名，没有导入任何文件', '改对象名用 plc_rename_object')
        if new != src:
            plan.append((n, rel, new, info))
    if not dry_run:
        for n, rel, new, info in plan:
            _, sha = fs.save(rel, new, info)
            man['files'][n].update(sha256=sha, text_sha256=hashlib.sha256((root / n).read_bytes()).hexdigest())
        if plan:
            (root / 'manifest.json').write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding='utf-8')
            workspace.touched()
    return {'changed_files': len(plan), 'changes': changes[:200], 'dry_run': dry_run, 'next': '编译验证：plc_change(build) 或 xae_build；不满意可 workspace_undo' if plan and not dry_run else '没有写入'}
