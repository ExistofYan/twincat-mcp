"""What an online change from one version of a PLC project to the next would touch, read from the sources only.

Rules from the TwinCAT 3 documentation: "Command Online Change", "Operating cases" and "Pointers, references, interfaces".
TwinCAT itself decides whether an online change is possible; this only names what is known in advance.
"""
import re
from lib import st

CHECKS = re.compile(r'(?i)^Check(Bounds|Div\w+|L?Range(Signed|Unsigned)|Pointer)$')
OPEN, CLOSE = r'IF|CASE|FOR|WHILE|REPEAT', r'END_IF|END_CASE|END_FOR|END_WHILE|END_REPEAT'


def _base(t):
    """The innermost named type and whether a pointer or reference leads to it."""
    far = False
    while t and t[0] in ('array', 'pointer'):
        far |= t[0] == 'pointer'
        t = t[3] if t[0] == 'array' else t[2]
    return (t[2].upper() if t and t[0] not in ('string',) and isinstance(t[2], str) else ''), far


def _kind(u):
    return u.header.get('kind') or u.kind


def _assigned(code, name):
    """'cycle' when the pointer is set outside every branch and loop, 'branch' when only inside one, None when never."""
    found, clean = None, st.clean(code or '')
    for m in re.finditer(rf'(?i)(?<![\w.]){re.escape(name)}\s*(?::=|REF\s*=)', clean):
        words = re.findall(rf'(?i)\b(?:{CLOSE}|{OPEN})\b', clean[:m.start()])
        if sum(-1 if w.upper().startswith('END_') else 1 for w in words) == 0:
            return 'cycle'
        found = 'branch'
    return found


def _holders(model, names):
    """Every type and place that contains one of these types by value: ({types}, [place])."""
    names, places, grown = set(names), [], True
    while grown:
        grown = False
        for u in model.units.values():
            kind = _kind(u)
            if u.obj.upper() in names or kind not in ('FUNCTION_BLOCK', 'STRUCT', 'UNION'):
                continue
            if any(b in names and not far for b, far in (_base(v['type']) for v in u.vars if v.get('scope') != 'VAR_IN_OUT')):
                names.add(u.obj.upper())
                grown = True
    for u in model.units.values():
        if _kind(u) in ('PROGRAM', 'GVL'):
            places += [f'{u.obj}.{v["name"]}' for v in u.vars if (q := _base(v['type']))[0] in names and not q[1]]
    return names, places


def impact(a, b, type_text):
    """a, b: the models before and after."""
    stop, moved, fresh, types = [], set(), [], {u.obj.upper() for m in (a, b) for u in m.units.values()}
    say = lambda what, why: stop.append({'object': what, 'why': why})
    for k in dict.fromkeys([*a.units, *b.units]):
        x, y = a.units.get(k), b.units.get(k)
        if x is None or y is None:
            if CHECKS.match((x or y).obj):
                say((x or y).obj, '增加或删除隐含检查函数后只能下载')
            continue
        kind = _kind(y)
        if CHECKS.match(y.obj) and x.decl_text != y.decl_text:
            say(y.obj, '隐含检查函数的声明变了，只能下载')
        if (x.header.get('extends') or '').upper() != (y.header.get('extends') or '').upper():
            say(y.label, f'基类变了：{x.header.get("extends") or "没有"} → {y.header.get("extends") or "没有"}')
        ia, ib = ([i.upper() for i in (z if isinstance(z, list) else re.split(r'\s*,\s*', z) if z else [])] for z in (x.header.get('implements'), y.header.get('implements')))
        if ib[:len(ia)] != ia:
            say(y.label, '接口列表变了（只有在末尾增加接口可以在线变更）')
        va, vb = {v['name'].upper(): v for v in x.vars}, {v['name'].upper(): v for v in y.vars}
        lay = False
        for n in dict.fromkeys([*va, *vb]):
            p, q = va.get(n), vb.get(n)
            if p is None or q is None:
                lay |= (p or q).get('scope') != 'VAR_TEMP'
                if q is not None and kind in ('PROGRAM', 'GVL', 'FUNCTION_BLOCK', 'STRUCT'):
                    fresh.append({'variable': f'{y.label}.{q["name"]}', 'becomes': '初值'})
                continue
            ta, tb = type_text(p['type']), type_text(q['type'])
            if ta.upper() == tb.upper():
                continue
            lay = True
            (na, fa), (nb, fb) = _base(p['type']), _base(q['type'])
            if na != nb and na in types and not fa and not fb:
                say(f'{y.label}.{q["name"]}', f'类型 {ta} → {tb}：自定义类型之间，或从自定义类型改成基本类型，不能在线变更；同时换一个变量名就可以（新变量从初值开始）')
            else:
                fresh.append({'variable': f'{y.label}.{q["name"]}', 'becomes': f'{ta} → {tb}：旧值能否保留以对话框为准'})
        if lay and kind != 'FUNCTION':
            moved.add(y.obj.upper())
    ta, tb = ({t['name']: (t['cycle_ms'], t['calls']) for t in m.tasks} for m in (a, b))
    for n in dict.fromkeys([*ta, *tb]):
        if ta.get(n) != tb.get(n):
            say('任务 ' + n, '任务配置变了，只能下载')
    if getattr(a, 'defines', {}) != getattr(b, 'defines', {}):
        say('编译定义', '编译定义变了，只能下载')
    names, places = _holders(b, moved)
    copied = []
    for u in b.units.values():
        if u.obj.upper() in names and _kind(u) == 'FUNCTION_BLOCK' and u.label == u.obj:
            have = [m for m in ('FB_exit', 'FB_init', 'FB_reinit') if f'{u.obj}.{m}'.upper() in {z.label.upper() for z in b.units.values()}]
            copied.append({'block': u.obj, 'why': '声明改变' if u.obj.upper() in moved else '里面有声明改变的块或结构', 'instances': [p for p in places if _is(b, p, u.obj)][:20], 'own_methods': have})
    pointers = []
    for u in b.units.values():
        code = u.impl_text if u.label == u.obj else ''
        for v in u.vars:
            if v['type'] and v['type'][0] == 'pointer' and v.get('scope') in ('VAR', 'VAR_OUTPUT', 'VAR_GLOBAL', 'VAR_STAT') and u.label == u.obj:
                how = _assigned(code, v['name'])
                if how != 'cycle':
                    pointers.append({'variable': f'{u.obj}.{v["name"]}', 'type': type_text(v['type']), 'why': '只在某个分支里赋值' if how else '本对象的主体里没有赋值', 'do': '每个周期使用前重新赋值（ADR 或 REF=）；指向 __NEW 对象的除外'})
    logic = [u.label for k, u in b.units.items() if k in a.units and a.units[k].impl_text != u.impl_text]
    return {'possible': '不能，要下载' if stop else '没有发现已知的禁止项，以 XAE 的对话框为准', 'must_download': stop[:100], 'addresses_may_move': sorted(places)[:100], 'copied_blocks': copied[:100], 'starts_with_initial_value': fresh[:100],
            'pointers_to_check': pointers[:100], 'only_code_changed': [n for n in logic if n.split('.')[0].upper() not in moved][:100],
            'clients': [{'who': '用句柄访问的 ADS 客户端', 'do': '收到 0x711（符号版本无效）后重新取句柄'}, {'who': '按名称读写的客户端', 'do': '重新读符号表后继续；被删除或改类型的变量要改客户端'}, {'who': '画面', 'do': '用 visu_check 核对绑定，被删除或改名的变量要重新绑定'}],
            'not_done_by_it': '在线变更不重启程序：回零等工艺初始化不会重新执行，机器保持原来的状态', 'source': 'TwinCAT 3 手册：Command Online Change、Operating cases、Pointers, references, interfaces'}


def _is(model, place, block):
    obj, name = place.split('.', 1)
    u = next(z for z in model.units.values() if z.obj == obj and z.label == z.obj)
    return any(v['name'] == name and _base(v['type'])[0] == block.upper() for v in u.vars)
