"""One PLC task is written in three places: the .TcTTO of the PLC project (µs), the system task in the .tsproj (100 ns)
and the context of the PLC instance (ns). The compiler refuses the project when they differ:
"No Task below System->Tasks exists with Priority 20 and CycleTime 2ms". Here all three are read and kept equal in the files,
so nothing depends on XAE accepting a change of a tree item."""
import re
from xml.sax.saxutils import unescape
import common as c
from lib import fs

_TASK = re.compile(r'<Task\b[^>]*>(?=(?:(?!</Task>).)*?<Name>([^<]*)</Name>)', re.S)
_INST = re.compile(r'<Instance\b.*?</Instance>', re.S)
_CTX = re.compile(r'<Context>.*?</Context>', re.S)


def files(pp):
    """The .tsproj that contains this .plcproj, followed by the parts of it that XAE has split off (.xti)."""
    _, p, rel = fs.resolve(pp)
    parts = rel.split('/')
    folder = p.parent
    for up in range(1, 4):
        folder = folder.parent
        base = '/'.join(parts[:-1 - up])
        if len(parts) - 1 - up < 1:
            break
        hits = [f for f in sorted(folder.glob('*.tsproj')) if not fs.linked(f)]
        for f in hits:
            r = f'{base}/{f.name}'
            text = fs.load(r)[0]
            split = [f'{base}/' + x.relative_to(folder).as_posix() for x in sorted((folder / '_Config').rglob('*.xti'))[:2000] if not fs.linked(x)] if (folder / '_Config').is_dir() else []
            inc = '/'.join(parts[-1 - up:]).replace('/', '\\').lower()
            mine = [x for x in split if '/_config/plc/' in x.lower() and p.name.lower() in fs.load(x)[0].lower()]
            if inc in text.lower() or mine:
                return [r] + mine + [x for x in split if '/_config/' in x.lower() and x not in mine and re.search(r'/_config/(?:system|tasks?)/', x.lower())]
    return []


def _num(x):
    return int(x) if (x or '').strip().isdigit() else None


def _attr(tag, name):
    m = re.search(rf'\b{name}="([^"]*)"', tag)
    return m[1] if m else None


def system_tasks(texts):
    out = []
    for rel, text in texts.items():
        for m in _TASK.finditer(text):
            if _attr(m[0], 'CycleTime') is not None:
                out.append({'name': unescape(m[1]).strip(), 'file': rel, 'priority': _num(_attr(m[0], 'Priority')), 'cycle_us': (_num(_attr(m[0], 'CycleTime')) or 0) / 10, 'id': _num(_attr(m[0], 'Id')), 'span': m.span()})
    return out


def contexts(texts, plcproj_name):
    """Contexts of the instances of this PLC."""
    out = []
    for rel, text in texts.items():
        blocks = [g for g in re.finditer(r'<Project\b[^>]*PrjFilePath="[^"]*"[^>]*>.*?</Project>', text, re.S) if plcproj_name.lower() in g[0][:2000].lower()]
        for b in blocks:
            for i in _INST.finditer(b[0]):
                for x in _CTX.finditer(i[0]):
                    get = lambda t: (re.search(rf'<{t}>\s*([^<]*?)\s*</{t}>', x[0]) or (None, None))[1]
                    oid = re.search(r'<OTCID>\s*#x0201([0-9A-Fa-f]{3})0\s*</OTCID>', x[0])       # object id of the system task: #x02010030 is the task with Id 3
                    out.append({'task_id': int(oid[1], 16) if oid else None, 'name': unescape(get('Name') or ''), 'file': rel, 'priority': _num(get('Priority')), 'cycle_us': (_num(get('CycleTime')) or 0) / 1000 if get('CycleTime') else None,
                                'span': (b.start() + i.start() + x.start(), b.start() + i.start() + x.end())})
    return out


def _load(pp):
    return {f: fs.load(f)[0] for f in files(pp)}


def _match(rows, name, priority):
    return next((r for r in rows if r['name'].lower() == name.lower()), None) or next((r for r in rows if priority is not None and r['priority'] == priority), None)


def _system(rows, ctx, name, priority):
    """The system task behind a PLC task. Two PLCs in one solution both call theirs "PlcTask", so the link in the context comes first,
    then the priority, which is unique among the system tasks; the name is only the last hint."""
    x = _match(ctx, name, priority)
    if x and x['task_id'] is not None:
        hit = next((r for r in rows if r['id'] == x['task_id']), None)
        if hit:
            return hit
    return next((r for r in rows if priority is not None and r['priority'] == priority), None) or next((r for r in rows if r['name'].lower() == name.lower()), None)


def problems(pp, tasks):
    """tasks: [{'task', 'cycle_ms', 'priority'}] as the .TcTTO files say. Differences the compiler would refuse."""
    texts = _load(pp)
    if not texts:
        return []
    sysrows, out = system_tasks(texts), []
    ctx = contexts(texts, pp.rsplit('/', 1)[-1])
    for t in tasks:
        us = t['cycle_ms'] * 1000
        if any(r['priority'] == t['priority'] and abs(r['cycle_us'] - us) < 0.05 for r in sysrows):
            hit = _match(ctx, t['task'], t['priority'])
            if hit and hit['cycle_us'] is not None and (abs(hit['cycle_us'] - us) >= 0.05 or hit['priority'] != t['priority']):
                out.append({'task': t['task'], 'where': 'PLC 实例的任务上下文', 'file': hit['file'], 'plc': {'cycle_ms': t['cycle_ms'], 'priority': t['priority']}, 'system': {'cycle_ms': hit['cycle_us'] / 1000, 'priority': hit['priority']}})
            continue
        r = _system(sysrows, ctx, t['task'], t['priority'])
        out.append({'task': t['task'], 'where': 'SYSTEM → Tasks', 'file': r['file'] if r else next(iter(texts)), 'plc': {'cycle_ms': t['cycle_ms'], 'priority': t['priority']},
                    'system': {'name': r['name'], 'cycle_ms': r['cycle_us'] / 1000, 'priority': r['priority']} if r else None})
    return out


def sync(pp, name, cycle_ms, priority, old_priority=None):
    """Write cycle and priority of one PLC task to the system task and to the PLC context. Returns what was changed."""
    texts, infos = {}, {}
    for f in files(pp):
        texts[f], _, infos[f] = fs.load(f, meta=True)
    if not texts:
        return {'synced': False, 'reason': '没有找到包含这个 PLC 的 .tsproj'}
    sysrows = system_tasks(texts)
    ctx = contexts(texts, pp.rsplit('/', 1)[-1])
    t = _system(sysrows, ctx, name, old_priority if old_priority is not None else priority)
    if not t:
        return {'synced': False, 'reason': f'.tsproj 的 SYSTEM → Tasks 中没有对应 {name} 的任务', 'tasks': [r['name'] for r in sysrows]}
    clash = [r['name'] for r in sysrows if r is not t and r['priority'] == priority]
    if clash:
        raise c.ToolError('INVALID_ARGS', f'优先级 {priority} 已被系统任务 {clash[0]} 使用', '每个任务用不同的优先级')
    edits = {f: [] for f in texts}
    tag = texts[t['file']][t['span'][0]:t['span'][1]]
    new = re.sub(r'\bCycleTime="[^"]*"', f'CycleTime="{round(cycle_ms * 10000)}"', tag)
    new = re.sub(r'\bPriority="[^"]*"', f'Priority="{priority}"', new) if _attr(tag, 'Priority') is not None else new.replace('<Task ', f'<Task Priority="{priority}" ', 1)
    edits[t['file']].append((*t['span'], new))
    x = _match(ctx, name, old_priority if old_priority is not None else priority)
    if x:
        old = texts[x['file']][x['span'][0]:x['span'][1]]
        fresh = re.sub(r'(<CycleTime>)[^<]*(</CycleTime>)', lambda m: f'{m[1]}{round(cycle_ms * 1000000)}{m[2]}', old)
        fresh = re.sub(r'(<Priority>)[^<]*(</Priority>)', lambda m: f'{m[1]}{priority}{m[2]}', fresh)
        edits[x['file']].append((*x['span'], fresh))
        if old_priority is not None and old_priority != priority:
            for m in re.finditer(rf'<TaskPouOid\b[^>]*\bPrio="{old_priority}"[^>]*>', texts[x['file']]):
                if texts[x['file']].rfind('<Instance ', 0, m.start()) == texts[x['file']].rfind('<Instance ', 0, x['span'][0]):
                    edits[x['file']].append((*m.span(), m[0].replace(f'Prio="{old_priority}"', f'Prio="{priority}"')))
    changed = []
    for f, rows in edits.items():
        text = texts[f]
        for a, b, n in sorted(rows, reverse=True):
            text = text[:a] + n + text[b:]
        if text != texts[f]:
            from lib import tcobj
            tcobj.tree(text)
            fs.save(f, text, infos[f])
            changed.append(f)
    return {'synced': True, 'system_task': t['name'], 'files': changed, 'before': {'cycle_ms': t['cycle_us'] / 1000, 'priority': t['priority']}, 'context': bool(x)}
