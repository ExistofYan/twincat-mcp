"""Decides whether a compile error has exactly one plausible repair.

propose() returns either a small text edit with its reason, or a stop with the options a person has to
choose from. A repair is only offered when a trial run of the offline checker (stsim) shows that the
error disappears and nothing new appears. It never deletes code, comments logic out, changes a
condition, touches tests, or narrows a value.
"""
import re
from pathlib import Path
import common as c
from lib import st, stsim, tcobj

MSG = [('undefined', re.compile(r"[Ii]dentifier '([^']+)' (?:is )?not defined|标识符\s*['“]?(\w+)['”]?\s*(?:未定义|没有定义)")),
       ('unknown_type', re.compile(r"[Uu]nknown type:?\s*'([^']+)'|未知类型[:：]?\s*['“]?(\w+)")),
       ('no_member', re.compile(r"'([^']+)' is no component of '([^']+)'")),
       ('conversion', re.compile(r"[Cc]annot convert type '([^']+)' to type '([^']+)'|无法将类型\s*['“]([^'”]+)['”]\s*转换为\s*['“]([^'”]+)['”]")),
       ('syntax', re.compile(r"'([^']+)' expected instead of '?([^']*)'?|[Uu]nexpected token|[Ee]xpression expected|[Ii]dentifier expected")),
       ('library', re.compile(r"(?i)(?:library|placeholder)[^.]*(?:not found|could not|missing|not installed|not resolved)|库.*(?:找不到|未安装|无法)"))]
SAFE_TOKENS = {';', 'THEN', 'DO', 'OF'}


def classify(text):
    for kind, pat in MSG:
        m = pat.search(text or '')
        if m:
            return kind, [g for g in m.groups() if g]
    return 'other', []


# ------------------------------------------------------------------ project model with workspace paths
def load(project, texts=None):
    """stsim project whose units carry workspace paths. Returns (model, plcproj, {file: text})."""
    from lib import fs, plcproj
    from tools.projects import find_plcproj
    pp = find_plcproj(project)
    ptext = (texts or {}).get(pp) or fs.load(pp)[0]
    info = plcproj.info(ptext)
    m = stsim.Project()
    m.libs = {x['name'].split(',')[0].strip().upper() for x in info['libraries']}
    m.defines = info['defines']
    out = {pp: ptext}
    files = fs.Batch(pp)
    for x in info['compiles']:
        rel = files.join(pp, x['include'])
        if not rel.lower().endswith(stsim.SOURCES):
            continue
        t = (texts or {}).get(rel)
        if t is None:
            t = files.load(rel)[0]
        out[rel] = t
        m.add(t, rel)
    return m, pp, out


def key(d):
    return (d['file'], d['object'], d['code'], d['message'])


def split_member(unit):
    """('M_X', None) or ('Prop', 'Get') for the text editor; (None, None) for the object itself."""
    if not unit.member:
        return None, None
    n, _, acc = unit.member.partition('.')
    return n, acc.capitalize() or None


# ------------------------------------------------------------------ names
def distance(a, b):
    """Edit distance where swapping two neighbouring letters counts as one."""
    a, b = a.upper(), b.upper()
    prev2, prev = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (x != y)))
            if prev2 is not None and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cur[-1] = min(cur[-1], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]


def near(name, names):
    """The single close match, or None. Names that differ only in digits (bIn1/bIn2) are never swapped."""
    limit = 1 if len(name) < 8 else 2
    if len(name) < 4:
        return None, []
    rows = sorted((distance(name, n), n) for n in {x for x in names if x.upper() != name.upper()})
    rows = [r for r in rows if r[0] <= limit]
    if not rows or (len(rows) > 1 and rows[1][0] == rows[0][0]):
        return None, [n for _, n in rows]
    best = rows[0][1]
    strip = lambda s: re.sub(r'\d', '', s).upper()
    if strip(best) == strip(name):
        return None, [best]
    return best, [n for _, n in rows]


def scope_names(model, unit):
    out = {v['name'] for v in unit.vars}
    out |= {v['name'] for v in model.fields(unit.obj).values()}
    out |= {u.member for (o, m), u in model.units.items() if m and '.' not in m and o in [b.obj.upper() for b in model.chain(unit.obj)]}
    for (o, m), u in model.units.items():
        if not m:
            if u.kind != 'Task':
                out.add(u.obj)
            if u.kind == 'GVL' and o not in model.qualified:
                out |= {v['name'] for v in u.vars}
            if u.header.get('kind') == 'ENUM' and o not in model.qualified:
                out |= {n for n, _ in u.header['members']}
    return out


# ------------------------------------------------------------------ edits
def replace_ident(text, old, new):
    masked = st.mask(text)
    pat = re.compile(r'(?<![A-Za-z0-9_.#])' + re.escape(old) + r'(?![A-Za-z0-9_])', re.I)
    out, last, n = [], 0, 0
    for m in pat.finditer(masked):
        if re.match(r'\s*(:=|=>)', masked[m.end():]) and re.search(r'[(,]\s*$', masked[:m.start()]):
            continue                         # the name of a call parameter, not the variable
        out += [text[last:m.start()], new]
        last, n = m.end(), n + 1
    return ''.join(out) + text[last:], n


def append_to_line(text, line, token):
    """Put a missing token at the end of the code of a line, before its comment."""
    lines = text.split('\n')
    masked = st.mask(text).split('\n')
    if not 0 < line <= len(lines):
        return None
    code = masked[line - 1].rstrip()
    if not code.strip():
        return None
    cut = len(code)
    sep = '' if token == ';' else ' '
    lines[line - 1] = lines[line - 1][:cut] + sep + token + lines[line - 1][cut:]
    return '\n'.join(lines)


def edit(unit, part, new, reason, rule):
    member, acc = split_member(unit)
    return {'action': 'edit', 'file': unit.file, 'object': unit.label, 'member': member, 'accessor': acc, 'part': part, 'new': new,
            'reason': reason, 'rule': rule}


def stop(kind, why, options):
    return {'action': 'stop', 'kind': kind, 'why': why, 'options': options}


# ------------------------------------------------------------------ the decision
class Judge:
    def __init__(self, model, good=None, allow_library=False):
        self.m, self.good, self.allow_library = model, good, allow_library
        self.now = model.compile()

    def trial(self, unit, part, new, gone):
        """True when the edit removes the error and creates none."""
        old = unit.decl_text if part == 'decl' else unit.impl_text
        setattr(unit, part + '_text', new)
        unit.reset()
        try:
            after = self.m.compile()
        finally:
            setattr(unit, part + '_text', old)
            unit.reset()
        before = {key(d) for d in self.now}
        left = {key(d) for d in after}
        if gone in left:
            return False
        # A syntax error hides what follows it; type findings it uncovers are the next round's work.
        syntax = gone[2] in ('C0005', 'C0006', 'C0007', 'C0009')
        return all(k in before or (syntax and k[0] == gone[0] and k[2] not in ('C0005', 'C0006', 'C0007', 'C0009')) for k in left)

    def units(self, file):
        return [u for u in self.m.units.values() if u.file == file]

    def propose(self, item):
        kind, args = classify(item['text'])
        file = item.get('file') or ''
        if kind == 'library':
            return stop(kind, '库缺失或版本无法解析', ['在 XAE 的库管理器安装或解析该库', '确认要使用的库版本后再改引用（不会自动升级库）'])
        # The same finding in the offline checker gives object, part and line.
        mine = [d for d in self.now if d['file'] == file and self.same(kind, args, d)]
        if item.get('line'):
            mine.sort(key=lambda d: abs(d['line'] - item['line']))
        if not mine:
            return stop(kind, '离线检查器没有重现这个错误，无法确认唯一的修法', ['按 XAE 给出的位置人工检查'])
        d = mine[0]
        unit = next(u for u in self.units(file) if u.label == d['object'])
        fn = getattr(self, 'fix_' + kind, None)
        return fn(unit, d, args) if fn else stop(kind, '这类错误没有唯一的自动修法', ['查看出错行，明确意图后用 plc_change 修改'])

    @staticmethod
    def same(kind, args, d):
        k, a = classify(d['message'])
        if k != kind:
            return False
        if kind in ('undefined', 'unknown_type', 'no_member'):
            return a[:1] and args[:1] and a[0].upper() == args[0].upper()
        if kind == 'conversion':
            return [x.upper() for x in a] == [x.upper() for x in args]
        return True

    # ---- undefined identifier
    def fix_undefined(self, unit, d, args):
        name, part = args[0], d['part']
        text = unit.decl_text if part == 'decl' else unit.impl_text
        old = self.good_unit(unit)
        was = next((v for v in (old.vars if old else []) if v['name'].upper() == name.upper()), None)
        before = {v['name'].upper() for v in old.vars} if old else set()
        # 1. exact name in a global list that needs its prefix
        owners = [u.obj for (o, m), u in self.m.units.items() if not m and u.kind == 'GVL' and any(v['name'].upper() == name.upper() for v in u.vars)]
        if len(owners) == 1 and not was:
            new, n = replace_ident(text, name, owners[0] + '.' + name)
            if n and self.trial(unit, part, new, key(d)):
                return edit(unit, part, new, f'{name} 只在 {owners[0]} 中定义且该表要求带前缀，补上 {owners[0]}.', 'gvl_prefix')
        if len(owners) > 1:
            return stop('undefined', f'{name} 在多个全局表中都有定义：' + '、'.join(owners), [f'明确使用哪一个：{o}.{name}' for o in owners])
        # 2. a single close match in scope
        best, close = near(name, scope_names(self.m, unit))
        renamed = was and best and best.upper() not in before          # its declaration was renamed, the use was not
        if best and (not was or renamed):
            new, n = replace_ident(text, name, best)
            if n and self.trial(unit, part, new, key(d)):
                why = '声明已改名' if renamed else '作用域内唯一相近的名字'
                return edit(unit, part, new, f'{name} → {best}（{why}，替换 {n} 处，类型检查通过）', 'near_name')
        # 3. the declaration existed in the last version that compiled
        if was and not best:
            new = self.restore_line(unit, old, was)
            if new and self.trial(unit, 'decl', new, key(d)):
                return edit(unit, 'decl', new, f'恢复声明 {name}：上次编译通过的版本中有它，代码仍在使用', 'restore_declaration')
        hint = [f'改为已有变量：{x}' for x in close[:5]]
        return stop('undefined', f'{name} 没有声明，且无法确定唯一意图' + ('（相近的名字不止一个或只差数字）' if close else ''),
                    hint + [f'声明新变量 {name}（请给出类型和含义）', '删除或改写这处使用（需要您决定）'])

    def good_unit(self, unit):
        return self.good.units.get((unit.obj.upper(), unit.member.upper())) if self.good else None

    @staticmethod
    def restore_line(unit, old, var):
        lines = old.decl_text.split('\n')
        line = lines[var['line'] - 1] if var['line'] <= len(lines) else ''
        if not re.match(r'\s*' + re.escape(var['name']) + r'\s*(AT\b|:)', line, re.I) or ';' not in st.mask(line):
            return None
        cur, masked = unit.decl_text.split('\n'), st.mask(unit.decl_text).split('\n')
        inside = False
        for i, m in enumerate(masked):
            w = m.split()
            if w and w[0].upper() == var['scope'] and bool(var.get('constant')) == ('CONSTANT' in m.upper()):
                inside = True
            elif inside and w and w[0].upper() == 'END_VAR':
                return '\n'.join(cur[:i] + [line] + cur[i:])
        return None

    # ---- unknown type
    def fix_unknown_type(self, unit, d, args):
        name = args[0]
        lib = self.m.lib_of(name)
        if lib:
            proper = stsim.lib_index()[lib][0]
            had = self.good and lib in self.good.libs
            if had or self.allow_library:
                return {'action': 'library', 'library': proper, 'rule': 'restore_library' if had else 'add_library', 'file': unit.file, 'object': unit.label,
                        'reason': f'{name} 属于 {proper}；' + ('上次编译通过的版本引用了它，恢复引用' if had else '已允许添加标准库引用')}
            return stop('missing_library', f'{name} 属于 {proper}，工程没有引用这个库', [f'同意添加 {proper} 引用：plc_autofix(allow_library=true)', '改用工程已有的类型'])
        types = [u.obj for (o, m), u in self.m.units.items() if not m and u.header.get('kind') in ('FUNCTION_BLOCK', 'STRUCT', 'ENUM', 'ALIAS', 'UNION')]
        types += [t for t in stsim.BASIC if t not in ('BIT',)] + [t for x in self.m.libs for t in stsim.LIBS.get(x, ()) if not t.startswith(('FOPEN_', 'PATH_'))]
        best, close = near(name, types)
        if best:
            new, n = replace_ident(unit.decl_text, name, best)
            if n and self.trial(unit, 'decl', new, key(d)):
                return edit(unit, 'decl', new, f'类型 {name} → {best}（唯一相近的类型）', 'near_type')
        return stop('unknown_type', f'类型 {name} 不存在', [f'改为：{x}' for x in close[:5]] + ['新建这个类型，或补充提供它的库'])

    # ---- member
    def fix_no_member(self, unit, d, args):
        name, owner = args[0], args[1]
        names = [v['name'] for v in self.m.fields(owner).values()] + [u.member for (o, m), u in self.m.units.items() if m and o == owner.upper()]
        u = self.m.top(owner)
        if u and u.header.get('kind') == 'ENUM':
            names = [n for n, _ in u.header['members']]
        best, close = near(name, names)
        text = unit.decl_text if d['part'] == 'decl' else unit.impl_text
        if best:
            masked, lines = st.mask(text), text.split('\n')
            m = list(re.finditer(r'\.\s*' + re.escape(name) + r'(?![A-Za-z0-9_])', masked.split('\n')[d['line'] - 1], re.I))
            if len(m) == 1:
                s = lines[d['line'] - 1]
                lines[d['line'] - 1] = s[:m[0].start()] + '.' + best + s[m[0].end():]
                new = '\n'.join(lines)
                if self.trial(unit, d['part'], new, key(d)) or name.upper() in st.mask(new).upper():
                    return edit(unit, d['part'], new, f'成员 {name} → {best}（{owner} 中唯一相近的成员）', 'near_member')
        return stop('no_member', f'{owner} 没有成员 {name}', [f'改为：{x}' for x in (close or names)[:6]])

    # ---- type conversion
    def fix_conversion(self, unit, d, args):
        src, dst = args[0].upper(), args[1].upper()
        text = unit.decl_text if d['part'] == 'decl' else unit.impl_text
        lines = text.split('\n')
        line = lines[d['line'] - 1]
        masked = st.mask(text).split('\n')[d['line'] - 1]
        # 1. a declaration whose type was changed since the last good version
        old = self.good_unit(unit) or (self.good.units.get((unit.obj.upper(), '')) if self.good else None)
        hits = []
        if old:
            owner = unit if any(v for v in unit.vars) else self.m.top(unit.obj)
            was = {v['name'].upper(): v for v in old.vars}
            for v in owner.vars:
                o = was.get(v['name'].upper())
                if o and re.search(r'(?<![\w.])' + re.escape(v['name']) + r'(?!\w)', masked, re.I) and o['type'][0] == v['type'][0] == 'name' \
                        and o['type'][2].upper() != v['type'][2].upper():
                    dl = owner.decl_text.split('\n')
                    if v['type'][1] - 1 < len(dl):
                        dl[v['type'][1] - 1], n = re.subn(r'(:\s*)' + re.escape(v['type'][2]) + r'\b', lambda m: m[1] + o['type'][2], dl[v['type'][1] - 1], count=1)
                        new = '\n'.join(dl)
                        if n and self.trial(owner, 'decl', new, key(d)):
                            hits.append(edit(owner, 'decl', new, f'{v["name"]} 的类型 {v["type"][2]} → {o["type"][2]}（恢复为上次编译通过的类型）', 'restore_type'))
        if len(hits) == 1:
            return hits[0]
        # 2. conversion function that names the wrong source type
        m = list(re.finditer(r'\b' + re.escape(dst) + r'_TO_(\w+)\s*\(', masked, re.I))
        if len(m) == 1 and stsim.convertible(('b', src), ('b', m[0][1].upper())):
            lines[d['line'] - 1] = line[:m[0].start()] + src + '_TO_' + m[0][1] + line[m[0].start() + len(dst) + 4 + len(m[0][1]):]
            new = '\n'.join(lines)
            if self.trial(unit, d['part'], new, key(d)):
                return edit(unit, d['part'], new, f'{dst}_TO_{m[0][1]} → {src}_TO_{m[0][1]}（源变量是 {src}，转换不丢失数据）', 'conversion_source')
        # 3. BOOL into an integer: no information is lost
        a = re.match(r'(\s*[\w.\[\]]+\s*:=\s*)([^;]+?)(\s*;.*)$', masked)
        if src == 'BOOL' and dst in stsim.INTS and a and d['part'] == 'impl':
            lines[d['line'] - 1] = line[:a.end(1)] + f'BOOL_TO_{dst}(' + line[a.start(2):a.end(2)] + ')' + line[a.end(2):]
            new = '\n'.join(lines)
            if self.trial(unit, 'impl', new, key(d)):
                return edit(unit, 'impl', new, f'显式转换 BOOL_TO_{dst}（不丢失数据）', 'lossless_conversion')
        return stop('conversion', f'{src} 赋给 {dst} 可能丢失数据或改变含义，不自动缩窄', [f'把目标变量改为 {src}', f'确认取值范围和取整方式后显式转换 {src}_TO_{dst}', '检查这一行的变量是否用错'])

    # ---- missing token
    def fix_syntax(self, unit, d, args):
        want = args[0].upper() if args else ''
        if want in SAFE_TOKENS:
            text = unit.decl_text if d['part'] == 'decl' else unit.impl_text
            m = re.search(r"'([^']+)' expected", d['message'])
            token = m[1] if m else want
            if token.upper() in SAFE_TOKENS:
                new = append_to_line(text, d['line'], token)
                if new and self.trial(unit, d['part'], new, key(d)):
                    return edit(unit, d['part'], new, f'第 {d["line"]} 行末尾补上缺少的 {token}', 'missing_token')
        return stop('syntax', f'语法错误（{d["message"]}），缺少的结构应放在哪里不唯一', [f'检查 {unit.label} 第 {d["line"]} 行附近的块配对，再用 plc_change 修改'])


# ------------------------------------------------------------------ project conditions
_EVENT = re.compile(r'<(PreBuildEvent|PostBuildEvent|Exec|UsingTask)\b[^>]*?(/>|>(.*?)</\1>)', re.S | re.I)


def build_events(files):
    """Commands a build would run on this PC. files: {name: text}."""
    out = []
    for name, text in files.items():
        for m in _EVENT.finditer(text):
            if m[1].lower() in ('exec', 'usingtask') or (m[3] or '').strip():
                out.append({'file': name, 'element': m[1], 'command': re.sub(r'\s+', ' ', m[0])[:300]})
    return out


_CPP_EVENT = re.compile(r'<(PreBuildEvent|PreLinkEvent|PostBuildEvent|CustomBuildStep|CustomBuild)\b(?:[^>]*[^/>])?>(.*?)</\1>', re.S | re.I)


def cpp_events(folder):
    """The same for the C++ projects below a solution folder. An event counts when it has a command."""
    out = []
    folder = Path(folder)
    for f in sorted(folder.rglob('*.vcxproj')) + sorted(folder.rglob('Directory.Build.*')):
        text, rel = f.read_text(encoding='utf-8-sig', errors='replace'), f.relative_to(folder).as_posix()
        for m in _CPP_EVENT.finditer(text):
            cmd = re.search(r'<Command\b[^>]*>(.*?)</Command>', m[2], re.S | re.I)
            if cmd and cmd[1].strip():
                out.append({'file': rel, 'element': m[1], 'command': re.sub(r'\s+', ' ', cmd[1].strip())[:300]})
        for m in re.finditer(r'<(Exec|UsingTask)\b[^>]*>', text, re.I):
            out.append({'file': rel, 'element': m[1], 'command': re.sub(r'\s+', ' ', m[0])[:300]})
    return out
