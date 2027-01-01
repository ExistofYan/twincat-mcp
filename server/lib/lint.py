# -*- coding: utf-8 -*-
"""Coding rules and metrics on the parsed ST source.

The rules carry the number of the matching rule in PLC Static Analysis (TE1200), so findings can be compared.
This is an own, smaller implementation: no finding here does not mean TE1200 reports nothing.
"""
import re

from lib import layout, st, stsim
from lib.stsim import INTS, Unsupported

RULES = {
    'SA0001': '执行不到的代码', 'SA0002': '空对象', 'SA0006': '多个任务写同一个变量', 'SA0009': '返回值没有使用', 'SA0010': '只有一个元素的数组', 'SA0011': '只有一个成员的类型',
    'SA0012': '可以声明为常量的变量', 'SA0013': '局部变量遮住同名的全局变量', 'SA0014': '功能块实例之间赋值', 'SA0016': '结构体中有填充空隙', 'SA0021': '保存了临时变量的地址',
    'SA0022': '返回值可能没有赋值', 'SA0023': '返回值太大', 'SA0025': '枚举常量没有写类型名', 'SA0029': '大小写与声明不同', 'SA0032': '没有使用的枚举常量', 'SA0033': '没有使用的变量',
    'SA0035': '没有使用的输入', 'SA0036': '没有赋值的输出', 'SA0037': '在内部给输入赋值', 'SA0040': '可能除以 0', 'SA0043': '只有一个对象使用的全局变量', 'SA0046': '调用接口前没有检查是否为空',
    'SA0039': '解引用指针前没有检查是否为空', 'SA0047': '直接访问地址', 'SA0048': '声明在固定地址上的变量', 'SA0051': '对 BOOL 用大小比较', 'SA0053': '移位位数超过变量宽度', 'SA0054': '浮点数用 = 或 <> 比较',
    'SA0055': '无符号数与 0 的多余比较', 'SA0058': '对枚举变量做算术运算', 'SA0062': '表达式里有多余的常量', 'SA0072': '循环体内修改了计数变量', 'SA0075': 'CASE 没有 ELSE',
    'SA0076': 'CASE 缺少枚举值', 'SA0078': 'CASE 没有分支', 'SA0081': 'FOR 的上限不是常量', 'SA0090': 'RETURN 不在末尾', 'SA0095': '条件里有赋值', 'SA0100': '变量太大', 'SA0101': '名称太长或太短',
    'SA0102': '从外部访问功能块或程序的内部变量', 'SA0105': '同一个实例在多处调用', 'SA0107': '调用时缺少输入参数', 'SA0111': '指针变量', 'SA0112': '引用变量', 'SA0113': 'WSTRING 变量', 'SA0115': '共用体',
    'SA0122': '数组下标是表达式', 'SA0140': '被注释掉的代码', 'SA0145': '使用引用前没有检查', 'SA0150': '指标超过限值', 'SA0160': '递归调用', 'SA0161': '紧凑结构里有非紧凑结构', 'SA0162': '缺少注释',
    'SA0163': '嵌套注释', 'SA0166': '输入输出太多', 'SA0167': '临时的功能块实例', 'SA0168': '赋值给自己', 'SA0171': "枚举没有 'strict' 属性", 'SA0172': '下标可能越界', 'SA0178': '认知复杂度太高',
    'NAME': '名称不符合命名规则', 'EDGE': '边沿检测用错'}
# Off unless asked for: matters of style, or common on purpose.
QUIET = {'SA0012', 'SA0013', 'SA0016', 'SA0025', 'SA0029', 'SA0032', 'SA0036', 'SA0037', 'SA0043', 'SA0048', 'SA0081', 'SA0090', 'SA0102', 'SA0107', 'SA0111', 'SA0112', 'SA0113', 'SA0115', 'SA0122', 'SA0140', 'SA0161', 'SA0162', 'SA0167',
         'SA0171', 'NAME', 'SA0009', 'SA0033', 'SA0035'}
SEVERE = {'EDGE', 'SA0001', 'SA0006', 'SA0021', 'SA0039', 'SA0040', 'SA0046', 'SA0053', 'SA0072', 'SA0095', 'SA0145', 'SA0160', 'SA0172'}
LIMITS = {'statements': 200, 'complexity': 25, 'cognitive': 40, 'nesting': 6, 'inputs': 15, 'outputs': 15, 'variables': 120, 'lines': 400}
PREFIX = {'BOOL': 'b', 'INT': 'n', 'SINT': 'n', 'DINT': 'n', 'LINT': 'n', 'UINT': 'n', 'USINT': 'n', 'UDINT': 'n', 'ULINT': 'n', 'BYTE': 'n', 'WORD': 'n', 'DWORD': 'n', 'LWORD': 'n',
          'REAL': 'f', 'LREAL': 'f', 'STRING': 's', 'TIME': 't', 'LTIME': 't', 'enum': 'e', 'struct': 'st', 'fb': 'fb', 'array': 'a', 'pointer': 'p'}
OBJECT = {'FUNCTION_BLOCK': 'FB_', 'FUNCTION': 'F_', 'STRUCT': 'ST_', 'ENUM': 'E_', 'UNION': 'U_', 'ALIAS': 'T_', 'INTERFACE': 'I_', 'GVL': 'GVL'}
EXPR = {'lit', 'id', 'global', 'addr', 'un', 'bin', 'call', 'member', 'index', 'deref', 'bit', 'assignexpr', 'type'}


def children(n):
    """Expressions directly inside an expression."""
    k = n[0]
    if k == 'un':
        return [n[3]]
    if k == 'bin':
        return [n[3], n[4]]
    if k == 'call':
        return [n[2]] + [a[2] for a in n[3] if a[2] is not None]
    if k in ('member', 'deref', 'bit'):
        return [n[2]]
    if k == 'index':
        return [n[2]] + list(n[3])
    if k == 'assignexpr':
        return [n[2], n[3]]
    return []


def walk(n):
    stack = [n]
    while stack:
        n = stack.pop()
        yield n
        stack += children(n)


def exprs(s):
    """Expressions written in the statement itself, not in its blocks."""
    k = s[0]
    if k == 'assign':
        return list(s[2]) + [s[3]]
    if k == 'expr':
        return [s[2]]
    if k == 'if':
        return [c for c, _ in s[2]]
    if k == 'case':
        return [s[2]] + [x for labels, _ in s[3] for a, z in labels for x in (a, z) if x]
    if k == 'for':
        return [e for e in s[2:6] if e]
    if k == 'while':
        return [s[2]]
    if k == 'repeat':
        return [s[3]]
    if k == 'try':
        return [s[3]] if s[3] else []
    return []


def blocks(s):
    k = s[0]
    if k == 'if':
        return [b for _, b in s[2]] + ([s[3]] if s[3] else [])
    if k == 'case':
        return [b for _, b in s[3]] + ([s[4]] if s[4] else [])
    return {'for': lambda: [s[6]], 'while': lambda: [s[3]], 'repeat': lambda: [s[2]], 'try': lambda: [b for b in (s[2], s[4], s[5]) if b]}.get(k, list)()


def statements(body):
    for s in body:
        yield s
        for b in blocks(s):
            yield from statements(b)


def key(n):
    """Text form of a variable expression, for comparing two places."""
    k = n[0]
    if k in ('id', 'global'):
        return n[2].upper()
    if k == 'member':
        return key(n[2]) + '.' + n[3].upper()
    if k == 'deref':
        return key(n[2]) + '^'
    if k == 'bit':
        return key(n[2]) + f'.{n[3]}'
    if k == 'index':
        return key(n[2]) + '[' + ','.join(key(e) for e in n[3]) + ']'
    if k == 'lit':
        return str(n[2])
    if k in ('bin', 'un'):
        return '(' + ' '.join(key(e) for e in children(n)) + n[2] + ')'
    return '?' + str(id(n))


def show(n):
    """The expression as written, for messages."""
    k = n[0]
    if k in ('id', 'global'):
        return n[2]
    if k == 'member':
        return show(n[2]) + '.' + n[3]
    if k == 'deref':
        return show(n[2]) + '^'
    if k == 'bit':
        return show(n[2]) + f'.{n[3]}'
    if k == 'index':
        return show(n[2]) + '[' + ', '.join(show(e) for e in n[3]) + ']'
    if k == 'lit':
        return repr(n[2]) if isinstance(n[2], str) else str(n[2]).upper()
    if k == 'un':
        return ('NOT ' if n[2] == 'NOT' else n[2]) + show(n[3])
    if k == 'bin':
        return f'{show(n[3])} {n[2]} {show(n[4])}'
    if k == 'call':
        return show(n[2]) + '(…)'
    return '…'


def root(n):
    while n[0] in ('member', 'index', 'deref', 'bit'):
        n = n[2]
    return n[2].upper() if n[0] in ('id', 'global') else None


def metrics(unit):
    """Size and complexity of one unit."""
    text = unit.impl_text
    clean = st.clean(text)
    lines = [x for x in text.splitlines() if x.strip()]
    code = [x for x in clean.splitlines() if x.strip()]
    out = {'lines': len(lines), 'code_lines': len(code), 'comment_lines': max(0, len(lines) - len(code)), 'statements': 0, 'complexity': 1, 'cognitive': 0, 'nesting': 0,
           'variables': len(unit.vars), 'inputs': sum(v['scope'] == 'VAR_INPUT' for v in unit.vars), 'outputs': sum(v['scope'] == 'VAR_OUTPUT' for v in unit.vars), 'inouts': sum(v['scope'] == 'VAR_IN_OUT' for v in unit.vars)}

    def visit(body, depth):
        out['nesting'] = max(out['nesting'], depth)
        for s in body:
            k = s[0]
            out['statements'] += k != 'label'
            if k == 'if':
                out['complexity'] += len(s[2])
                out['cognitive'] += 1 + depth + len(s[2]) - 1 + bool(s[3])
            elif k == 'case':
                out['complexity'] += len(s[3])
                out['cognitive'] += 1 + depth
            elif k in ('for', 'while', 'repeat'):
                out['complexity'] += 1
                out['cognitive'] += 1 + depth
            elif k == 'jmp':
                out['cognitive'] += 1
            for b in blocks(s):
                visit(b, depth + 1)
    visit(unit.code, 0)
    return out


class Lint:
    """All rules over one project."""

    def __init__(self, model, limits=None):
        self.p, self.out, self.limits = model, [], {**LIMITS, **(limits or {})}
        self.reads, self.writes, self.calls = {}, {}, {}      # global variable -> objects
        self.enums, self.spelling = set(), {}

    def add(self, rule, unit, line, text, part='impl'):
        self.out.append({'rule': rule, 'title': RULES[rule], 'severity': 'warning' if rule in SEVERE else 'info', 'object': unit.label, 'file': str(unit.file),
                         'part': 'implementation' if part == 'impl' else 'declaration', 'line': line, 'message': text})

    def run(self):
        for u in self.p.units.values():
            self.declaration(u)
            if u.syntax or u.skip:
                continue
            self.code(u)
        self.project()
        order = {'warning': 0, 'info': 1}
        self.out.sort(key=lambda d: (order[d['severity']], d['rule'], d['object'], d['line']))
        return self.out

    # ---- declarations
    def declaration(self, u):
        kind = u.header.get('kind') or ('GVL' if u.kind == 'GVL' else None)
        name = u.member.split('.')[0] or u.obj
        want = OBJECT.get(kind) if not u.member else None
        if want and not name.upper().startswith(want):
            self.add('NAME', u, 1, f'{name} 应以 {want} 开头', 'decl')
        if not 3 <= len(name) <= 40 and not u.member:
            self.add('SA0101', u, 1, f'名称 {name} 有 {len(name)} 个字符', 'decl')
        if kind == 'UNION':
            self.add('SA0115', u, 1, f'{u.obj} 是共用体', 'decl')
        if kind == 'ENUM' and not re.search(r"attribute\s+'strict'", u.decl_text):
            self.add('SA0171', u, 1, f"{u.obj} 建议加 {{attribute 'strict'}}", 'decl')
        if kind in ('ENUM', 'STRUCT') and len(u.header.get('members') or u.vars) == 1:
            self.add('SA0011', u, 1, f'{u.obj} 只有一个成员', 'decl')
        if not u.member and kind in ('PROGRAM', 'FUNCTION_BLOCK', 'FUNCTION') and u.lang == 'ST' and not u.syntax and not u.code and not any(k[0] == u.obj.upper() and k[1] for k in self.p.units):
            self.add('SA0002', u, 1, f'{u.obj} 没有代码')
        if kind == 'STRUCT':
            self.structure(u)
        globals_ = self.p.memo()._var
        for v in u.vars:
            line, t = v['line'], v['type']
            if t[0] == 'array' and len(t[2]) == 1:
                try:
                    if self.p.const(t[2][0][0], u) == self.p.const(t[2][0][1], u):
                        self.add('SA0010', u, line, f'{v["name"]} 只有一个元素', 'decl')
                except Unsupported:
                    pass
            inner = t
            while inner[0] == 'array':
                inner = inner[3]
            if inner[0] == 'pointer':
                self.add('SA0111' if inner[3] == 'POINTER' else 'SA0112', u, line, v['name'], 'decl')
            if inner[0] == 'string' and inner[3] == 'WSTRING' or inner[0] == 'name' and inner[2].upper() == 'WSTRING':
                self.add('SA0113', u, line, v['name'], 'decl')
            if v['scope'] == 'VAR_TEMP' and inner[0] == 'name' and self.kind(inner, u) == 'fb' or u.header.get('kind') == 'FUNCTION' and v['scope'] == 'VAR' and self.kind(inner, u) == 'fb':
                self.add('SA0167', u, line, f'{v["name"]} 每次调用都会重新初始化，定时器和边沿检测不会工作', 'decl')
            if v.get('at') and not v['at'].endswith('*'):
                self.add('SA0048', u, line, f'{v["name"]} 固定在 {v["at"]}，建议写成 {v["at"][:2]}* 再链接', 'decl')
            if v['scope'] != 'VAR_EXTERNAL' and u.kind != 'GVL' and v['name'].upper() in globals_:
                self.add('SA0013', u, line, f'{v["name"]} 与 {globals_[v["name"].upper()][0]} 中的全局变量同名', 'decl')
            try:
                n = layout.size(self.p, t, u)[0]
                if n > 1024 and v['scope'] in ('VAR_INPUT', 'VAR_OUTPUT') or n > 1024 * 1024:
                    self.add('SA0100', u, line, f'{v["name"]} 有 {n} 字节' + ('，每次调用都会复制；改用 VAR_IN_OUT 或 REFERENCE' if v['scope'] in ('VAR_INPUT', 'VAR_OUTPUT') else ''), 'decl')
            except (layout.Unknown, Unsupported, TypeError, ValueError):
                pass
            self.naming(u, v, inner if t[0] != 'array' else t)
        if len([v for v in u.vars if v['scope'] in ('VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT')]) > self.limits['inputs'] + self.limits['outputs']:
            self.add('SA0166', u, 1, f'共 {len(u.vars)} 个接口变量', 'decl')
        if u.header.get('returns'):
            try:
                n = layout.size(self.p, u.header['returns'], u)[0]
                if n > 256:
                    self.add('SA0023', u, 1, f'返回值有 {n} 字节', 'decl')
            except (layout.Unknown, Unsupported, TypeError, ValueError):
                pass
        if not u.member and kind in ('PROGRAM', 'FUNCTION_BLOCK', 'FUNCTION') and not re.search(r'//|\(\*', u.decl_text.split('VAR')[0]) and not re.search(r'//|\(\*', u.impl_text[:300]):
            self.add('SA0162', u, 1, f'{u.obj} 开头没有说明', 'decl')
        for part, text in (('decl', u.decl_text), ('impl', u.impl_text)):
            for m in re.finditer(r'\(\*(?:(?!\*\)).)*?\(\*', text, re.S):
                self.add('SA0163', u, text.count('\n', 0, m.start()) + 1, '注释里又有 (*', part)
                break
            for m in re.finditer(r'//[ \t]*([A-Za-z_][\w.\[\]]*[ \t]*:=[^;\n]*;|(?:END_)?(?:IF|FOR|CASE|WHILE)\b[^\n]*(?:THEN|DO|OF|;)[ \t]*$)', text, re.M):
                self.add('SA0140', u, text.count('\n', 0, m.start()) + 1, m[1].strip()[:80], part)

    def kind(self, t, u):
        try:
            return (self.p.resolve(t) or ('opaque',))[0]
        except KeyError:
            return 'opaque'

    def naming(self, u, v, t):
        if v.get('constant') :
            return
        k = 'array' if t[0] == 'array' else 'pointer' if t[0] == 'pointer' and t[3] == 'POINTER' else None
        if k is None and t[0] == 'name':
            try:
                r = self.p.resolve(t)
            except KeyError:
                return
            k = r[1] if r[0] == 'b' else 'fb' if r[0] == 'std' else r[0]
        elif t[0] == 'string':
            k = 'STRING'
        want = PREFIX.get(k)
        if want and not re.match(want + r'[A-Z_]', v['name']):
            self.add('NAME', u, v['line'], f'{v["name"]}：{k if k.isupper() else ({"enum": "枚举", "struct": "结构体", "fb": "功能块", "array": "数组", "pointer": "指针"}[k])} 变量的前缀应为 {want}', 'decl')

    def structure(self, u):
        try:
            r = layout.members(self.p, u)
        except (layout.Unknown, Unsupported, TypeError, ValueError):
            return
        if r['padding']:
            self.add('SA0016', u, 1, f'{u.obj} 共 {r["size"]} 字节，其中 {r["padding"]} 字节是空隙；与其他设备交换数据时按字节对齐会错位', 'decl')
        if r['pack_mode'] < 8:
            for v in u.vars:
                if v['type'][0] == 'name' and self.kind(v['type'], u) == 'struct' and layout.pack_mode(self.p.top(v['type'][2])) > r['pack_mode']:
                    self.add('SA0161', u, v['line'], f'{v["name"]} 的类型没有设置 pack_mode', 'decl')

    def edges(self, u):
        """R_TRIG and F_TRIG: Q is TRUE for one cycle. Read above the call it is the one of the last cycle; "IF NOT x.Q" is true in almost every cycle."""
        trig = set()
        for v in u.vars:
            if v['type'][0] == 'name' and v['type'][2].upper().split('.')[-1] in ('R_TRIG', 'F_TRIG'):
                trig.add(v['name'].upper())
        if not trig:
            return
        called, early = set(), {}
        is_q = lambda n: n[0] == 'member' and n[3].upper() == 'Q' and n[2][0] == 'id' and n[2][2].upper() in trig
        for s in statements(u.code):
            for top in exprs(s):
                for n in walk(top):
                    if n[0] == 'call' and n[2][0] == 'id' and n[2][2].upper() in trig:
                        called.add(n[2][2].upper())
                    elif is_q(n) and n[2][2].upper() not in called:
                        early.setdefault(n[2][2].upper(), (s[1], n[2][2]))
            if s[0] == 'if':
                q = s[2][0][0]
                if q[0] == 'un' and q[2].upper() == 'NOT':
                    inner = next(iter(children(q)))
                    if is_q(inner) and s[2][0][1]:
                        self.add('EDGE', u, s[1], f'IF NOT {inner[2][2]}.Q 几乎每个周期都成立（Q 只在一个周期为 TRUE）：里面的复位或清零会每周期执行，峰值、计数记不住。要在边沿时清零就写 IF {inner[2][2]}.Q')
        for k, (line, name) in early.items():
            if k in called:
                self.add('EDGE', u, line, f'{name}.Q 在调用 {name}(…) 之前读取，得到的是上一个周期的结果；先调用，再判断 Q')

    # ---- code
    def code(self, u):
        ck = stsim.Checker(self.p, u)
        ck.run()
        ck.part = 'impl'
        self.ck = ck
        own = {v['name'].upper(): v for v in u.vars}
        scope = {k: x[1] for k, x in ck.scope.items()}
        used, written, called = set(), set(), {}
        self.edges(u)
        m = metrics(u)
        for k, limit in self.limits.items():
            if m.get(k, 0) > limit:
                self.add('SA0178' if k == 'cognitive' else 'SA0150', u, 1, f'{k} = {m[k]}，限值 {limit}')
        for s in statements(u.code):
            line = s[1]
            self.statement(u, s, scope)
            targets = {id(x) for x in (s[2] if s[0] == 'assign' else ())}
            for top in exprs(s):
                for n in walk(top):
                    k = n[0]
                    if k in ('id', 'global'):
                        name = n[2].upper()
                        used.add(name)
                        v = scope.get(name) if k == 'id' else None
                        if v is None:
                            g = self.p.memo()._var.get(name)
                            if g:
                                v = g[1]
                                self.reads.setdefault((g[0], name), set()).add(u.obj)
                            elif name in self.p.memo()._const:
                                self.enums.add((self.p.memo()._const[name], name))
                                self.add('SA0025', u, line, f'{n[2]} 建议写成 {self.p.top(self.p.memo()._const[name]).obj}.{n[2]}')
                        if v is not None and v['name'] != n[2] and 'line' in v:
                            self.add('SA0029', u, line, f'{n[2]} 声明为 {v["name"]}')
                    elif k == 'member':
                        self.member(u, n, line)
                    elif k == 'call':
                        self.call(u, n, line, called, s)
                    elif k == 'bin':
                        self.binary(u, n, line)
                    elif k == 'index' and any(e[0] in ('bin', 'call') for e in n[3]):
                        self.add('SA0122', u, line, show(n)[:80])
                    elif k == 'addr':
                        self.add('SA0047', u, line, n[2])
                    elif k == 'assignexpr':
                        self.add('SA0095', u, line, '表达式里有赋值')
                if id(top) in targets:
                    r = root(top)
                    if r:
                        written.add(r)
                        g = self.p.memo()._var.get(r) if r not in scope else None
                        if g:
                            self.writes.setdefault((g[0], r), {}).setdefault(u.obj, (u, line))
                        elif top[0] == 'member' and top[2][0] == 'id' and self.p.top(top[2][2]) is not None and self.p.top(top[2][2]).kind == 'GVL' and r not in scope:
                            self.writes.setdefault((r, top[3].upper()), {}).setdefault(u.obj, (u, line))
        for inst, lines in called.items():
            if len(lines) > 1:
                self.add('SA0105', u, lines[1], f'{inst} 在第 {", ".join(map(str, lines[:6]))} 行都有调用')
        self.guards(u, scope)
        self.unused(u, own, used, written)

    def unused(self, u, own, used, written):
        inner = [x for (o, m), x in self.p.units.items() if o == u.obj.upper() and m]
        text = ' '.join(st.clean(x.impl_text) for x in inner).upper() if not u.member else ''
        words = set(re.findall(r'\w+', text)) | set(re.findall(r'\w+', st.clean(u.decl_text).upper().split('END_VAR', 1)[-1])) if text else set()
        for k, v in own.items():
            sc = v['scope']
            if u.header.get('kind') == 'FUNCTION_BLOCK' and k in ('FB_INIT',):
                continue
            if sc == 'VAR_OUTPUT':
                if k not in written and k not in words:
                    self.add('SA0036', u, v['line'], v['name'], 'decl')
            elif k not in used and k not in words and not v.get('at') and not self.in_types(u, k):
                self.add('SA0035' if sc in ('VAR_INPUT', 'VAR_IN_OUT') else 'SA0033', u, v['line'], v['name'], 'decl')
            if sc == 'VAR_INPUT' and k in written:
                self.add('SA0037', u, v['line'], v['name'], 'decl')
            if sc == 'VAR' and v['init'] is not None and k in used and k not in written and k not in words and not v.get('constant') and v['type'][0] == 'name' and self.kind(v['type'], u) in ('b', 'enum') \
                    and not v.get('at') and u.header.get('kind') != 'PROGRAM' and not re.search(r'(?:=>|ADR\s*\(|REF\s*=)\s*' + re.escape(v['name']) + r'\b', u.impl_text, re.I):
                self.add('SA0012', u, v['line'], f'{v["name"]} 只有初值，从没有被赋值', 'decl')
        r = (u.member.split('.')[0] or u.obj).upper()
        if u.header.get('returns') and not u.member.lower().endswith('.set') and u.code and r not in written and r not in used:
            self.add('SA0022', u, 1, f'{r} 没有赋值')

    def in_types(self, u, k):
        return bool(re.search(r'(?:\[|\.\.|:=)[^;:]*\b' + re.escape(k) + r'\b', st.clean(u.decl_text), re.I))

    def member(self, u, n, line):
        t = self.type(n[2])
        if t[0] == 'enumtype':
            self.enums.add((t[1], n[3].upper()))
        elif t[0] in ('fb', 'prog') and t[1] != u.obj.upper() and not (n[2][0] == 'deref' and n[2][2][-1] in ('THIS', 'SUPER')):
            v = self.p.fields(t[1]).get(n[3].upper())
            if v and v['scope'] in ('VAR', 'VAR_TEMP') and not v.get('constant') and t[1] not in {x.obj.upper() for x in self.p.chain(u.obj)}:
                self.add('SA0102', u, line, f'{show(n)[:80]} 是 {t[1]} 的内部变量')
        elif t[0] == 'gvl':
            self.reads.setdefault((t[1], n[3].upper()), set()).add(u.obj)

    def type(self, n):
        try:
            return self.ck.typ(n) or ('opaque',)
        except (Unsupported, KeyError, TypeError, AttributeError):
            return ('opaque',)

    def call(self, u, n, line, called, s):
        f = n[2]
        t = self.type(f)
        if f[0] == 'id' and f[2].upper() == (u.member.split('.')[0] or u.obj).upper() and u.header.get('kind') in ('FUNCTION', 'METHOD'):
            self.calls.setdefault(u.label, set()).add(u.label)          # its own name also stands for the return value
        if t[0] in ('fb', 'std') and f[0] in ('id', 'member'):
            called.setdefault(show(f), []).append(line)
        if t[0] == 'func':
            self.calls.setdefault(u.label, set()).add(t[1])
            fn = self.p.top(t[1])
            need = [v['name'] for v in fn.vars if v['scope'] in ('VAR_INPUT', 'VAR_IN_OUT') and v['init'] is None]
            if s[0] == 'expr' and s[2] is n and fn.header.get('returns'):
                self.add('SA0009', u, line, f'{fn.obj} 的返回值')
        elif t[0] == 'method':
            m = self.p.member(t[1], t[2])
            self.calls.setdefault(u.label, set()).add(m.label)
            need = [v['name'] for v in m.vars if v['scope'] in ('VAR_INPUT', 'VAR_IN_OUT') and v['init'] is None]
            if s[0] == 'expr' and s[2] is n and m.header.get('returns'):
                self.add('SA0009', u, line, f'{m.label} 的返回值')
        elif t[0] == 'fb':
            need = [v['name'] for v in self.p.fields(t[1]).values() if v['scope'] == 'VAR_INPUT' and v['init'] is None]
        else:
            name = f[2].upper() if f[0] == 'id' else ''
            if name in ('SHL', 'SHR', 'ROL', 'ROR') and len(n[3]) == 2 and n[3][1][2][0] == 'lit':
                w = self.type(n[3][0][2])
                if w[0] == 'b' and w[1] in INTS and n[3][1][2][2] >= INTS[w[1]][0]:
                    self.add('SA0053', u, line, f'{name} 移 {n[3][1][2][2]} 位，变量只有 {INTS[w[1]][0]} 位')
            return
        given = {a[0].upper() for a in n[3] if a[0]}
        if (given or not n[3]) and t[0] == 'fb':
            miss = [x for x in need if x.upper() not in given]
            if miss and len(given) + len(miss) > 1 and n[3]:
                self.add('SA0107', u, line, f'{show(f)} 没有给 {", ".join(miss[:6])}')

    def binary(self, u, n, line):
        op, a, b = n[2], n[3], n[4]
        if op in ('/', 'MOD') and not (b[0] == 'lit' and b[2]):
            self.divide(u, b, line)
        ta, tb = self.type(a), self.type(b)
        basic = [t[1] for t in (ta, tb) if t[0] == 'b']
        if op in ('=', '<>') and any(x in ('REAL', 'LREAL') for x in basic) and not any(x[0] == 'lit' and x[2] == 0 for x in (a, b)):
            self.add('SA0054', u, line, f'{show(a)[:40]} {op} {show(b)[:40]}')
        if op in ('<', '>', '<=', '>=') and 'BOOL' in basic:
            self.add('SA0051', u, line, f'{show(a)[:40]} {op} {show(b)[:40]}')
        if op in ('<', '>=') and b[0] == 'lit' and b[2] == 0 and ta[0] == 'b' and ta[1] in INTS and not INTS[ta[1]][1]:
            self.add('SA0055', u, line, f'{ta[1]} 永远不小于 0')
        if op in ('+', '-', '*', '/') and 'enum' in (ta[0], tb[0]):
            self.add('SA0058', u, line, f'{show(a)[:40]} {op} {show(b)[:40]}')
        if op in ('=', '<>', 'AND', 'OR', 'XOR') and any(x[0] == 'lit' and x[3] == 'BOOL' for x in (a, b)):
            self.add('SA0062', u, line, '与 TRUE/FALSE 的运算可以去掉')

    def divide(self, u, b, line):
        r = key(b)
        if b[0] == 'call' or r in self.guarded(u) or any(x in self.guarded(u) for x in [key(x) for x in walk(b) if x[0] in ('id', 'member', 'index')]):
            return
        try:
            if self.p.const(b, u):
                return
        except Unsupported:
            pass
        self.add('SA0040', u, line, f'除数 {show(b)[:60]} 没有先检查是否为 0')

    def guarded(self, u):
        """Expressions that appear in any condition of the unit."""
        if getattr(self, '_guard', (None,))[0] is not u:
            found = set()
            for s in statements(u.code):
                cond = [c for c, _ in s[2]] if s[0] == 'if' else [s[2]] if s[0] == 'while' else [s[3]] if s[0] == 'assign' else []
                for c in cond:
                    for n in walk(c):
                        if n[0] == 'bin' and n[2] in ('=', '<>', '<', '>', '<=', '>='):
                            found |= {key(n[3]), key(n[4])}
                            found |= {key(x) for x in walk(n[3]) if x[0] in ('id', 'member')}
                        elif n[0] == 'call' and n[2][0] == 'id' and n[2][2].upper() in ('__ISVALIDREF', '__QUERYINTERFACE', '__QUERYPOINTER', 'MAX', 'LIMIT'):
                            found |= {key(x) for a in n[3] if a[2] for x in walk(a[2]) if x[0] in ('id', 'member')}
            self._guard = (u, found)
        return self._guard[1]

    def guards(self, u, scope):
        """Pointers, references and interfaces used without a check anywhere in the unit."""
        seen, fixed, bound = set(), set(), set()
        for s in statements(u.code):
            if s[0] == 'assign':
                names = {root(t) for t in s[2] if t[0] == 'id'}
                fixed |= names
                bound |= names if s[4] == 'REF=' else set()
        for s in statements(u.code):
            for e in exprs(s):
                for n in walk(e):
                    base = n[2] if n[0] in ('deref', 'member') else n if n[0] == 'id' else None
                    if base is None or base[0] != 'id' or base[2].upper() in ('THIS', 'SUPER') or (base[2].upper(), n[0]) in seen or n[0] == 'member' and (base[2].upper(), 'id') in seen or n[0] == 'id' and (base[2].upper(), 'member') in seen:
                        continue
                    name = base[2].upper()
                    v = scope.get(name)
                    if v is None or v.get('init') is not None or 'type' not in v or name in self.guarded(u) or name in (bound if v['type'][0] == 'pointer' and v['type'][3] == 'REFERENCE' else fixed):
                        continue
                    t = v['type']
                    if n[0] == 'id' and not (t[0] == 'pointer' and t[3] == 'REFERENCE'):
                        continue
                    seen.add((name, n[0]))
                    if n[0] == 'deref' and t[0] == 'pointer':
                        self.add('SA0039', u, n[1], f'{v["name"]}^')
                    elif n[0] in ('id', 'member') and t[0] == 'pointer' and t[3] == 'REFERENCE' and v['scope'] != 'VAR_IN_OUT':
                        self.add('SA0145', u, n[1], v['name'])
                    elif n[0] == 'member' and t[0] == 'name' and self.p.top(t[2]) is not None and self.p.top(t[2]).kind == 'Itf':
                        self.add('SA0046', u, n[1], v['name'])

    def statement(self, u, s, scope):
        k, line = s[0], s[1]
        for b in [u.code] if s is u.code[0] else []:
            self.dead(u, b)
        for b in blocks(s):
            self.dead(u, b)
        if k == 'assign':
            for t in s[2]:
                if key(t) == key(s[3]) and s[4] == ':=':
                    self.add('SA0168', u, line, f'{show(t)[:60]}')
            if s[4] == ':=' and self.type(s[2][0])[0] in ('fb', 'std') and self.type(s[3])[0] in ('fb', 'std'):
                self.add('SA0014', u, line, f'{show(s[2][0])[:60]}')
            if s[3][0] == 'call' and s[3][2][0] == 'id' and s[3][2][2].upper() == 'ADR' and s[3][3] and s[3][3][0][2]:
                r, v = root(s[3][3][0][2]), scope.get(root(s[3][3][0][2]) or '')
                goal = scope.get(root(s[2][0]) or '')
                short = lambda x: x['scope'] == 'VAR_TEMP' or x['scope'] == 'VAR' and u.header.get('kind') in ('FUNCTION', 'METHOD')
                if v and r in {x['name'].upper() for x in u.vars} and short(v) and (goal is None or not short(goal)):
                    self.add('SA0021', u, line, f'{show(s[3][3][0][2])} 在调用结束后不再有效')
        elif k == 'case':
            if not s[3]:
                self.add('SA0078', u, line, '')
            t = self.type(s[2])
            if t[0] == 'enum' and self.p.top(t[1]) is not None:
                got = set()
                for labels, _ in s[3]:
                    for a, z in labels:
                        n = a[3] if a[0] == 'member' else a[2] if a[0] == 'id' else None
                        if isinstance(n, str):
                            got.add(n.upper())
                miss = [n for n, _ in self.p.top(t[1]).header['members'] if n.upper() not in got]
                if miss and s[4] is None:
                    self.add('SA0076', u, line, f'缺 {", ".join(miss[:8])}')
            elif s[4] is None:
                self.add('SA0075', u, line, f'CASE {show(s[2])[:40]}')
        elif k == 'for':
            name, text = key(s[2]), show(s[2])
            if any(x[0] == 'assign' and any(key(t) == name for t in x[2]) for x in statements(s[6])):
                self.add('SA0072', u, line, text)
            try:
                hi = self.p.const(s[4], u)
                lo = self.p.const(s[3], u)
                if s[5] is None and lo <= hi:
                    self.range(u, s, name, lo, hi)
            except Unsupported:
                self.add('SA0081', u, line, f'上限 {show(s[4])[:40]}')
        elif k == 'return' and s is not u.code[-1]:
            self.add('SA0090', u, line, 'RETURN')

    def range(self, u, s, name, lo, hi):
        """The counter as index: does the loop leave the array?"""
        for x in statements(s[6]):
            for e in exprs(x):
                for n in walk(e):
                    if n[0] == 'index' and len(n[3]) == 1 and key(n[3][0]) == name:
                        t = self.type(n[2])
                        if t[0] == 'array' and len(t[1]) == 1 and t[1][0][0] != '*':
                            try:
                                a, z = self.p.const(t[1][0][0], u), self.p.const(t[1][0][1], u)
                            except Unsupported:
                                continue
                            if (min(lo, hi) < a or max(lo, hi) > z) and not any(q[0] == 'if' for q in s[6]):
                                self.add('SA0172', u, n[1], f'{show(n)[:50]}：循环 {lo}..{hi}，数组 {a}..{z}')
                                return

    def dead(self, u, body):
        for a, b in zip(body, body[1:]):
            if a[0] in ('return', 'exit', 'continue', 'jmp') and b[0] != 'label':
                self.add('SA0001', u, b[1], f'前面的 {a[0].upper()} 之后')
                return

    # ---- over all objects
    def project(self):
        users = {}
        for (g, name), objs in self.reads.items():
            users.setdefault((g, name), set()).update(objs)
        for (g, name), objs in self.writes.items():
            users.setdefault((g, name), set()).update(objs)
        for (g, name), objs in users.items():
            u = self.p.top(g)
            v = next((v for v in u.vars if v['name'].upper() == name), None) if u else None
            if v and len(objs) == 1 and not v.get('constant') and not v.get('at'):
                self.add('SA0043', u, v['line'], f'{v["name"]} 只有 {next(iter(objs))} 使用', 'decl')
        tasks = self.tasks()
        for (g, name), objs in self.writes.items():
            by = {}
            for o in objs:
                for t in tasks.get(o.upper(), ()):
                    by.setdefault(t, o)
            if len(by) > 1:
                u, line = next(iter(objs.values()))
                self.add('SA0006', u, line, f'{g}.{name} 被任务 {", ".join(f"{t}（{o}）" for t, o in sorted(by.items()))} 写入')
        for (o, m), u in self.p.units.items():
            if u.header.get('kind') == 'ENUM' and len(u.header['members']) > 1:
                miss = [n for n, _ in u.header['members'] if (o, n.upper()) not in self.enums]
                if miss and len(miss) < len(u.header['members']):
                    self.add('SA0032', u, 1, ', '.join(miss[:10]), 'decl')
        for label in self.calls:
            seen, stack = set(), [x.upper() for x in self.calls[label]]
            while stack:
                x = stack.pop()
                if x == label.upper():
                    u = next(u for u in self.p.units.values() if u.label == label)
                    self.add('SA0160', u, 1, f'{label} 会调用到自己')
                    break
                if x not in seen:
                    seen.add(x)
                    stack += [y.upper() for k, v in self.calls.items() if k.upper() == x for y in v]

    def tasks(self):
        """object -> names of the tasks it runs in, over calls and instances."""
        uses = {}
        for (o, _), u in self.p.units.items():
            s = uses.setdefault(o, set())
            for v in u.vars:
                t = v['type']
                while t[0] == 'array':
                    t = t[3]
                if t[0] == 'name' and self.p.top(t[2]) is not None and v['scope'] not in ('VAR_IN_OUT', 'VAR_EXTERNAL'):
                    s.add(t[2].upper().split('.')[-1])
            s |= {w for w in re.findall(r'\b(\w+)\s*(?:\.\s*\w+\s*)?\(', st.clean(u.impl_text).upper()) if self.p.top(w) is not None}
        out = {}
        for t in self.p.tasks:
            stack = [x.upper().split('.')[-1] for x in t['calls']]
            seen = set()
            while stack:
                x = stack.pop()
                if x in seen:
                    continue
                seen.add(x)
                out.setdefault(x, set()).add(t['name'])
                stack += uses.get(x, ())
        return out
