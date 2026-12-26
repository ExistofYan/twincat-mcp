"""L1: change parts of the code of one PLC object without sending the whole text again.

All edits of one call are checked first and written once. Line numbers always mean the text before the call,
so several line edits do not shift each other. An edit that does not match exactly changes nothing.
"""
import difflib, re
import common as c
from lib import fs, st, tcobj
from tools import workspace as ws

EDIT_OPS = ('replace', 'lines', 'insert', 'var', 'append')
FIELDS = {'replace': (('old', 'new'), ('count',)), 'lines': (('start', 'end', 'new'), ('expect',)), 'insert': (('text',), ('line', 'anchor', 'where')),
          'var': (('text',), ('scope',)), 'append': (('text',), ())}
CODE = 60000
EDIT = c.O({'op': c.S('replace 把 old 换成 new | lines 把第 start–end 行换成 new（new 为空即删除） | insert 在某行或某段文字前后插入 | var 在声明的变量区末尾加变量 | append 加在末尾', enum=EDIT_OPS),
            'old': c.S('replace：原文，必须与代码完全一致（可以多行）', CODE), 'new': c.S('replace/lines：新文字，可为空', CODE, min_len=0),
            'count': c.I('replace：old 应出现的次数，默认 1；次数不符时不修改', 1, 1000),
            'start': c.I('lines：起始行，从 1 开始（修改前的行号）', 1), 'end': c.I('lines：结束行（含）', 1),
            'expect': c.S('lines：这些行现在的内容，用于防止改错位置', CODE, min_len=0),
            'text': c.S('insert/var/append：要加入的文字；var 如 "nCount : INT; // 计数"', CODE),
            'line': c.I('insert：行号（修改前）', 1), 'anchor': c.S('insert：定位文字，必须唯一', 4000), 'where': c.S('insert：before 或 after（默认）', enum=('before', 'after')),
            'scope': c.S('var：变量区，默认 VAR，如 VAR_INPUT、VAR_OUTPUT、VAR CONSTANT', 60),
            'part': c.S('改哪一部分，默认 implementation；var 总是改 declaration', enum=('declaration', 'implementation'))}, ('op',))
_BLOCK = re.compile(r'(?is)\b(VAR(?:_[A-Z]+)?)\b((?:[ \t]+(?:CONSTANT|RETAIN|PERSISTENT))*)(.*?)\bEND_VAR\b')


def _nl(t):
    return (t or '').replace('\r\n', '\n').replace('\r', '\n')


def _bad(i, op, text, hint='', code='INVALID_ARGS', **more):
    return c.ToolError(code, f'第 {i + 1} 处修改（{op}）：{text}', hint or '没有修改任何内容；改正后重新提交', edit=i + 1, **more)


def _nearest(text, old):
    """Where the code looks most like the text that was not found."""
    lines, want = text.split('\n'), old.strip('\n').split('\n')
    flat = ' '.join(old.split())
    best = []
    for i in range(max(1, len(lines) - len(want) + 1)):
        part = ' '.join(' '.join(lines[i:i + len(want)]).split())
        m = difflib.SequenceMatcher(None, part, flat, autojunk=False)
        if m.real_quick_ratio() > 0.5 and m.quick_ratio() > 0.5:
            best.append((m.ratio(), i))
    best = sorted(best, key=lambda x: (-x[0], x[1]))[:3]
    return [{'line': i + 1, 'text': '\n'.join(lines[i:i + len(want)])[:600], 'only_spacing_differs': r == 1.0} for r, i in best if r > 0.5]


def _add_var(i, text, decl, scope):
    scope = ' '.join((scope or 'VAR').upper().split())
    if scope.split()[0] not in {s.split()[0] for s in tcobj.SCOPES}:
        raise _bad(i, 'var', '不支持的变量区：' + scope, '可用：' + ', '.join(tcobj.SCOPES))
    new = st.vars_of(f'VAR\n{decl}\nEND_VAR')
    if not new or re.search(r'(?i)\bEND_VAR\b|\bVAR(_\w+)?\b', st.clean(decl)):
        raise _bad(i, 'var', 'text 应是变量声明，如 "nCount : INT;"，不含 VAR 和 END_VAR')
    if not st.clean(decl).rstrip().endswith(';'):
        raise _bad(i, 'var', '变量声明缺少结尾的分号')
    have = {v['name'].upper() for v in st.vars_of(text, 5000)}
    seen, twice = set(), []
    for v in new:
        k = v['name'].upper()
        if k in have or k in seen:
            twice.append(v['name'])
        seen.add(k)
    if twice:
        raise _bad(i, 'var', '变量已存在：' + ', '.join(twice), '用 replace 修改已有变量', code='OBJECT_EXISTS')
    masked, hit = st.mask(text), None
    for m in _BLOCK.finditer(masked):
        if ' '.join((m[1] + ' ' + m[2]).upper().split()) == scope:
            hit = m
    body = '\n'.join(('\t' + l.strip() if l.strip() and not l[:1].isspace() else l) for l in decl.strip('\n').split('\n'))
    if hit:
        end = hit.end() - len('END_VAR')
        line = text.rfind('\n', 0, end) + 1
        if text[line:end].strip():                      # END_VAR on the same line as a variable
            return text[:end].rstrip() + '\n' + body + '\n' + text[end:]
        return text[:line] + body + '\n' + text[line:]
    kind = st.header(text).get('kind')
    if kind in ('STRUCT', 'UNION', 'ENUM', 'ALIAS'):
        raise _bad(i, 'var', f'{kind} 没有变量区', '用 insert 或 replace 修改成员')
    return text.rstrip('\n') + ('\n' if text.strip() else '') + f'{scope}\n{body}\nEND_VAR\n'


def apply(texts, edits):
    """texts: {'declaration': str|None, 'implementation': str|None}. Returns the changed parts; raises without a change."""
    old = {k: None if v is None else _nl(v) for k, v in texts.items()}
    plan = {'declaration': [], 'implementation': []}
    for i, e in enumerate(edits):
        op = e['op']
        need, more = FIELDS[op]
        miss = [k for k in need if e.get(k) is None]
        extra = [k for k in e if k not in need + more + ('op', 'part')]
        if miss or extra:
            raise _bad(i, op, ('缺少 ' + ', '.join(miss) if miss else '') + (' 不使用 ' + ', '.join(extra) if extra else ''))
        part = 'declaration' if op == 'var' else e.get('part') or 'implementation'
        if old[part] is None:
            raise _bad(i, op, '这个对象没有可以按文本修改的' + ('声明区' if part == 'declaration' else ' ST 实现'), code='UNSUPPORTED')
        plan[part].append((i, e))
    out = {}
    for part, todo in plan.items():
        if not todo:
            continue
        text = old[part]
        lines = text.split('\n')
        last = len(lines) - 1 if lines[-1] == '' and len(lines) > 1 else len(lines)
        by_line, used = [], []
        for i, e in todo:
            if e['op'] == 'lines':
                a, b = e['start'], e['end']
                if not a <= b <= last:
                    raise _bad(i, 'lines', f'行号应在 1–{last} 之间且 start 不大于 end')
                if e.get('expect') is not None and [x.rstrip() for x in _nl(e['expect']).rstrip('\n').split('\n')] != [x.rstrip() for x in lines[a - 1:b]]:
                    raise _bad(i, 'lines', '这些行的内容与 expect 不同', '代码已变化：按 current 重新定位', code='CONFLICT', current='\n'.join(lines[a - 1:b])[:2000])
                for x, y, j in used:
                    if a <= y and x <= b:
                        raise _bad(i, 'lines', f'与第 {j + 1} 处修改的行重叠')
                used.append((a, b, i))
                by_line.append((a, b, i, _nl(e['new'])))
            elif e['op'] == 'insert' and e.get('line') is not None:
                if e.get('anchor'):
                    raise _bad(i, 'insert', 'line 和 anchor 只给一个')
                n = e['line']
                if n > last:
                    raise _bad(i, 'insert', f'行号应在 1–{last} 之间')
                at = n if e.get('where') == 'before' else n + 1
                by_line.append((at, at - 1, i, _nl(e['text'])))
        for a, b, i, _ in by_line:
            if a > b and any(x < a <= y for x, y, _ in used):
                raise _bad(i, 'insert', '插入位置在另一处修改的行中间')
        # Bottom up; at the same place an insert goes before the replaced line and keeps the order of the call.
        for a, b, i, new in sorted(by_line, key=lambda x: (-x[0], x[0] > x[1], -x[2])):
            lines[a - 1:b] = new.rstrip('\n').split('\n') if new != '' else []
        text = '\n'.join(lines)
        for i, e in todo:
            op = e['op']
            if op == 'replace':
                o, want = _nl(e['old']), e.get('count') or 1
                n = text.count(o)
                if n == 0:
                    near = _nearest(text, o)
                    raise _bad(i, op, '代码中没有这段原文', '没有修改任何内容。按 closest 中的实际文字重写 old' if near else '没有修改任何内容。先用 plc_read 读取代码',
                               code='OBJECT_NOT_FOUND', part=part, closest=near)
                if n != want:
                    at = [text.count('\n', 0, m.start()) + 1 for m in re.finditer(re.escape(o), text)]
                    raise _bad(i, op, f'原文出现 {n} 次，不是 {want} 次', '在 old 中多写几行使它唯一，或用 count 说明次数', code='AMBIGUOUS', part=part, lines=at[:20])
                text = text.replace(o, _nl(e['new']))
            elif op == 'insert' and e.get('line') is None:
                anchor = _nl(e.get('anchor') or '')
                if not anchor.strip():
                    raise _bad(i, op, '需要 line 或 anchor')
                n = text.count(anchor)
                if n != 1:
                    raise _bad(i, op, f'anchor 出现 {n} 次，应为 1 次', code='AMBIGUOUS' if n else 'OBJECT_NOT_FOUND', part=part, closest=[] if n else _nearest(text, anchor))
                p = text.index(anchor)
                body = _nl(e['text']).strip('\n')
                if e.get('where') == 'before':
                    q = text.rfind('\n', 0, p) + 1
                    text = text[:q] + body + '\n' + text[q:]
                else:
                    q = text.find('\n', p + len(anchor.rstrip('\n')))
                    text = text.rstrip('\n') + '\n' + body + '\n' if q < 0 else text[:q + 1] + body + '\n' + text[q + 1:]
            elif op == 'append':
                text = (text.rstrip('\n') + '\n' if text.strip() else '') + _nl(e['text']).strip('\n') + '\n'
            elif op == 'var':
                text = _add_var(i, text, _nl(e['text']), e.get('scope'))
        if text != old[part]:
            out[part] = text
    return out, old


def part_of(obj, member, accessor):
    """Declaration and ST text of the object or of one member. None where there is none to edit."""
    node = obj
    if member:
        node = next((x for x in obj['children'] if x['name'].lower() == member.lower()), None)
        if node is None:
            raise c.ToolError('OBJECT_NOT_FOUND', f'{obj["name"]} 中没有成员 {member}', '可用：' + ', '.join(x['name'] for x in obj['children']) if obj['children'] else '用 plc_add_member 新建')
        if node['kind'] == 'PROPERTY' and accessor:
            if accessor.lower() not in node:
                raise c.ToolError('OBJECT_NOT_FOUND', f'属性 {member} 没有 {accessor}')
            node = node[accessor.lower()]
        elif accessor:
            raise c.ToolError('INVALID_ARGS', 'accessor 只用于属性')
    elif accessor:
        raise c.ToolError('INVALID_ARGS', 'accessor 需要 member')
    im = node.get('implementation') or {}
    return {'declaration': None if node.get('kind') in ('ACTION', 'TRANSITION') else node.get('declaration'), 'implementation': im.get('text') if im.get('lang') == 'ST' else None}


def patch(file, edits, member=None, accessor=None, dry_run=False):
    ws.need_ws(file)
    obj = tcobj.parse(fs.load(file)[0])
    new, old = apply(part_of(obj, member, accessor), edits)
    diff = []
    for part, text in new.items():
        diff += difflib.unified_diff(old[part].split('\n'), text.split('\n'), part, part, lineterm='', n=1)
    out = {'object': obj['name'], 'member': member, 'changed': sorted(new), 'diff': '\n'.join(diff)[:6000]}
    if len('\n'.join(diff)) > 6000:
        out['diff_truncated'] = True
    if dry_run or not new:
        return dict(out, file=file, written=False, note='只试算，没有写入' if dry_run else '修改后与原来相同，没有写入')
    r = ws.update_code(file, new.get('declaration'), new.get('implementation'), member, accessor)
    return dict(out, written=True, **{k: r[k] for k in ('file', 'sha256', 'next')})


@c.tool('plc_edit', '只改 PLC 代码中的几行：替换一段文字、改或删若干行、在某处插入、往变量区加变量。不用重发整段代码；全部修改先核对再一次写入，有一处不符就都不写；返回差异。'
        '原文找不到时给出最接近的行。修改几行时优先用它（或 plc_change 的 patch 并编译）；重写整个对象用 plc_update_code。', ('file', 'edits'),
        params={'file': c.S('workspace/ 中的 .TcPOU/.TcGVL/.TcDUT 等文件'), 'edits': c.A(EDIT, '修改列表；行号都指修改前的行号', 50), 'member': c.S('方法/动作/属性名，可选', 63),
                'accessor': c.S('属性的 Get 或 Set', enum=('Get', 'Set')), 'dry_run': c.B('只返回差异，不写入，默认 false')}, group='workspace', readonly=False)
def plc_edit(file, edits, member=None, accessor=None, dry_run=False):
    return patch(file, edits, member, accessor, dry_run)
