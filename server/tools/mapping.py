"""L2: links between PLC, I/O and axes - set, remove, save to a file, restore, clear.

A mapping file contains no TwinSAFE links and never changes one. After an import or a clear the mapping is read
back before the project is saved; if a link was lost that should have stayed, the project is loaded again unsaved.
"""
import time
from pathlib import Path
import common as c
from lib import fs, links, outside
from tools import automation, engineering as eng
from tools.automation import BRIDGE, T_SHORT
from tools.engineering import FNAME, SAVE_TO, T_EDIT

LONG = 400
NOT_A_PATH_PROBLEM = ('XAE_BUSY', 'XAE_NOT_STARTED', 'TIMEOUT', 'SAFETY_READ_ONLY', 'NO_SOLUTION', 'LICENSE')


def current():
    r = BRIDGE.call('mapping', {'max': 20000000}, timeout=T_EDIT)
    if r.get('truncated'):
        raise c.ToolError('FILE_TOO_LARGE', '映射超过 2000 万字符，无法完整读取')
    return r.get('xml') or ''


# ------------------------------------------------------------------ a path that does not exist
def _tree(path, depth, limit):
    try:
        return BRIDGE.call('tree', {'path': path, 'depth': depth, 'max': limit}, timeout=T_SHORT)
    except c.ToolError as e:
        if e.code == 'OBJECT_NOT_FOUND':
            return None
        raise


def exists(paths):
    """{path: path as XAE writes it, or None}. One request for all; XAE finds a node by its path even when its parent still looks empty."""
    paths = list(dict.fromkeys(paths))
    r = BRIDGE.call('lookup', {'paths': paths}, timeout=T_SHORT)
    return {i['path']: (i.get('tree_path') or i['path']) if i['found'] else None for i in r['items']}


def connect_many(pairs):
    """[(a, b)] → {pair: what XAE said against it, None when it was accepted}. One request for up to 60 links. What is refused gets the careful
    way of connect(), which corrects a path or explains it. Read the mapping back afterwards."""
    out = {}
    for n in range(0, len(pairs), 60):
        part = pairs[n:n + 60]
        r = BRIDGE.call('link_many', {'rows': [{'a': a, 'b': b} for a, b in part]}, timeout=T_EDIT + 2 * len(part))
        for (a, b), i in zip(part, r['items']):
            out[a, b] = None
            if not i['ok']:
                try:
                    connect('link', a, b)
                except c.ToolError as e:
                    if e.code in ('XAE_DIED', 'CANCELLED') or e.extra.get('outcome_unknown'):
                        raise
                    out[a, b] = e.error
        c.check_cancel()
    return out


def tasks():
    return BRIDGE.call('lookup', {'paths': []}, timeout=T_SHORT)['tasks']


def suggest(path):
    """None when the path exists; otherwise how far it exists and which paths are close to it."""
    if _tree(path, 0, 1):
        return None
    parts = path.split('^')
    bases = ['^'.join(parts[:n]) for n in range(len(parts) - 1, 0, -1)]
    hit = exists(bases) if bases else {}
    good = next((b for b in bases if hit[b]), None)
    if not good:
        return {'path': path, 'exists_up_to': None, 'did_you_mean': [], 'hint': '根节点写错了：TIPC(PLC) TIID(IO) TINC(NC) TIRT(任务)'}
    found = links.rank(path, [p for p, _ in links.paths(_tree(good, 2, 1500) or {}) if p != good])
    if not (found and found[0]['exact']) and good.count('^') >= 2:
        # Often only the group is wrong, for example Inputs instead of Outputs.
        up = good.rsplit('^', 1)[0]
        found = links.rank(path, [r['path'] for r in found] + [p for p, _ in links.paths(_tree(up, 2, 3000) or {}) if p not in (up, good)])
    if found and found[0]['path'] == path:
        return None
    return {'path': path, 'exists_up_to': good, 'did_you_mean': [r['path'] for r in found], 'same_variable': next((r['path'] for r in found if r['exact']), None)}


def explain(e, *paths):
    """Add what is wrong with the paths to a failed link call."""
    if e.code in NOT_A_PATH_PROBLEM or e.extra.get('outcome_unknown'):
        return []
    try:
        rows = [r for r in (suggest(p) for p in paths if p) if r]
    except c.ToolError:
        return []
    if rows:
        e.extra['path_problems'] = rows
        e.hint = '路径不存在：' + '；'.join(r['path'] + (' → 可能是 ' + r['did_you_mean'][0] if r['did_you_mean'] else '') for r in rows)
    return rows


def connect(op, a, b):
    """Link or unlink. A path that differs only in "." and "^" or in case is corrected and reported; nothing is guessed."""
    try:
        BRIDGE.call(op, {'a': a, 'b': b or ''}, timeout=T_EDIT)
        return {'a': a, 'b': b}
    except c.ToolError as e:
        rows = explain(e, a, b)
        same = {r['path']: r.get('same_variable') for r in rows}
        if not rows or not all(same.values()):
            raise
        a2, b2 = same.get(a, a), same.get(b, b)
        BRIDGE.call(op, {'a': a2, 'b': b2 or ''}, timeout=T_EDIT)
        return {'a': a2, 'b': b2, 'corrected_paths': same}


def whole(a, b):
    """Link two structures (NcToPlc with ToPlc). LinkVariables is the first way; where XAE refuses it for a structure, the same link is
    written in the form in which TwinCAT stores it: one <Link> between the two structures."""
    try:
        return connect('link', a, b)
    except c.ToolError as e:
        # The interface of an NC axis is not always found by its path, so only a wrong path on another side ends it here.
        wrong = [p for p in e.extra.get('path_problems') or [] if not p['path'].upper().startswith('TINC^')]
        if e.code in NOT_A_PATH_PROBLEM + ('OBJECT_NOT_FOUND', 'XAE_DIED', 'CANCELLED') or e.extra.get('outcome_unknown') or wrong:
            raise
        try:
            return write_pair(a, b, e)
        except c.ToolError as e2:
            if e2.code in NOT_A_PATH_PROBLEM + ('XAE_DIED', 'CANCELLED') or e2.extra.get('outcome_unknown') or e2.extra.get('lost_links'):
                raise
        return _members(a, b, e)


def linked(a, b, rows):
    """True when a and b are linked, as a whole or member by member."""
    a, b = a.lower(), b.lower()
    under = lambda x, p: x == p or x.startswith(p + '^')
    return any(under(x.lower(), p) and under(y.lower(), q) for x, y in rows for p, q in ((a, b), (b, a)))


def _members(a, b, first):
    """The last way: member by member. Only when both sides have the same members; never half of them."""
    left, right = ({k['name'].lower(): k['name'] for k in eng._children(p) or []} for p in (a, b))
    if not left or set(left) != set(right):
        first.extra['members'] = {'a': sorted(left.values())[:40], 'b': sorted(right.values())[:40]}
        raise first
    done = []
    try:
        for k, n in left.items():
            connect('link', f'{a}^{n}', f'{b}^{right[k]}')
            done.append((f'{a}^{n}', f'{b}^{right[k]}'))
    except c.ToolError:
        for x, y in done:
            connect('unlink', x, y)
        raise
    return {'a': a, 'b': b, 'method': 'members', 'links': len(done)}


def write_pair(a, b, first=None):
    had = links.parse(current())
    BRIDGE.call('mapping_import', {'xml': links.build([(a, b)])}, timeout=T_EDIT)
    now = {links.key(p) for p in links.parse(current())}
    lost = [p for p in had if links.key(p) not in now]
    if lost:
        _discard(f'写入链接后有 {len(lost)} 个原有链接消失，已放弃', lost_links=_brief(lost))
    if links.key((a, b)) not in now:
        raise first or c.ToolError('NOT_APPLIED', 'XAE 接受了链接但映射中没有出现', '在 XAE 中手动链接这两个变量', a=a, b=b)
    return {'a': a, 'b': b, 'method': 'mapping'}


def unlink_all(a):
    """Remove every link of one variable, after listing them."""
    have = links.parse(current())
    mine = [p for p in have if links.touches(p, a)]
    if any(links.is_safety(p) for p in mine):
        raise c.ToolError('SAFETY_READ_ONLY', '这个变量有 TwinSAFE 链接，没有取消：' + a, '安全链接由有资质的工程师在 XAE 中修改；其余链接用 b 逐个指定', links=mine)
    if not mine:
        e = c.ToolError('OBJECT_NOT_FOUND', '这个变量没有链接：' + a, '用 xae_mapping(filter=…) 查看现有链接')
        rows = explain(e, a)
        same = rows[0].get('same_variable') if rows else None
        if same:
            return dict(unlink_all(same), corrected_paths={a: same})
        raise e
    BRIDGE.call('unlink', {'a': a, 'b': ''}, timeout=T_EDIT)
    left = {links.key(p) for p in links.parse(current())}
    gone = [p for p in have if links.key(p) not in left]
    for p in [p for p in mine if links.key(p) in left]:      # links of single elements are not covered by the call for the whole variable
        BRIDGE.call('unlink', {'a': p[0], 'b': p[1]}, timeout=T_EDIT)
    if len(gone) < len(mine):
        left = {links.key(p) for p in links.parse(current())}
        gone = [p for p in have if links.key(p) not in left]
    out = {'a': a, 'removed': [{'a': x, 'b': y} for x, y in gone]}
    rest = [p for p in mine if links.key(p) in left]
    if rest:
        out['not_removed'] = [{'a': x, 'b': y} for x, y in rest]
    return out


# ------------------------------------------------------------------ mapping file
def _brief(rows, n=100):
    return [{'a': a, 'b': b} for a, b in rows[:n]]


def _export(name, xml=None):
    xml = current() if xml is None else xml
    body, safety = links.without_safety(xml) if xml.strip() else ('<VarLinks></VarLinks>', 0)
    out = eng._export_dir() / (name + '.xml')
    out.write_text(body, encoding='utf-8')
    r = {'file': fs.rel_of(out), 'links': len(links.parse(body))}
    if safety:
        r['safety_links_left_out'] = safety
    return r


def _discard(message, **extra):
    automation.ensure_open(c.STATE['solution'], force=True)
    raise c.ToolError('NOT_APPLIED', message, '工程没有保存，已重新加载为操作前的状态', rolled_back=True, **extra)


@c.tool('xae_mapping_file', '整个工程的变量链接存成文件或从文件恢复：export 导出（放在工作副本 _export）；compare 比较文件和当前工程，不改动；import 导入文件中的链接并读回核对；'
        'clear 清除全部链接（先自动导出备份）。换硬件、重建 IO 或改名之前先 export，之后 import。TwinSAFE 链接不导出、不修改。', ('action',),
        params={'action': c.S('操作', enum=('export', 'compare', 'import', 'clear')), 'file_name': FNAME, 'file': c.S('compare/import：workspace/ 下的映射 .xml', LONG), 'save_to': SAVE_TO},
        group='automation', readonly=False, destructive=True)
def mapping_file(action, file_name=None, file=None, save_to=None):
    if save_to and action != 'export':
        raise c.ToolError('INVALID_ARGS', 'save_to 只用于 export')
    if action in ('compare', 'import'):
        if not file:
            raise c.ToolError('INVALID_ARGS', f'{action} 需要 file', '先用 export 导出，或给出 workspace/ 下的文件')
        area, path, rel = fs.resolve(file, kinds={'.xml'})
        if area != 'workspace':
            raise c.ToolError('READ_ONLY', '只使用工作区中的文件')
        xml = fs.load(rel)[0]
        want = links.parse(xml)
        if any(links.is_safety(p) for p in want):
            raise c.ToolError('SAFETY_READ_ONLY', '文件中含 TwinSAFE 链接，没有导入', '安全链接由有资质的工程师在 XAE 中修改；先从文件中去掉这些链接')
        if not want:
            raise c.ToolError('INVALID_ARGS', '文件中没有链接：' + rel)
    eng._need_open()
    if action == 'export':
        name = file_name or 'mapping'
        goal = outside.prepare(save_to, name + '.xml')
        r = _export(name)
        return dict(r, **outside.deliver(eng._export_dir() / (name + '.xml'), goal))
    now_xml = current()
    now = links.parse(now_xml)
    if action == 'clear':
        safe = [p for p in now if links.is_safety(p)]
        if safe:
            raise c.ToolError('SAFETY_READ_ONLY', f'工程中有 {len(safe)} 个 TwinSAFE 链接，没有清除映射', '用 xae_batch 的 unlink 逐个取消普通链接')
        if not now:
            return {'cleared': 0, 'note': '工程中没有链接'}
        backup = _export('mapping_backup_' + time.strftime('%Y%m%d_%H%M%S'), now_xml)
        BRIDGE.call('mapping_clear', timeout=T_EDIT)
        left = links.parse(current())
        return eng._modified({'cleared': len(now) - len(left), 'left': _brief(left), 'backup': backup['file'], 'next': f'恢复：xae_mapping_file(action="import", file="{backup["file"]}")'})
    d = links.compare(want, now)
    out = {'file': rel, 'links_in_file': len(want), 'already_linked': d['same'], 'new_links': len(d['missing_in_project']), 'only_in_project': len(d['only_in_project'])}
    if action == 'compare':
        return dict(out, would_add=_brief(d['missing_in_project']), not_in_file=_brief(d['only_in_project']))
    if not d['missing_in_project']:
        return dict(out, added=0, note='文件中的链接在工程中都已存在，没有改动')
    BRIDGE.call('mapping_import', {'xml': xml}, timeout=300)
    after = {links.key(p) for p in links.parse(current())}
    lost = [p for p in now if links.key(p) not in after]
    if lost:
        _discard(f'导入后有 {len(lost)} 个原有链接消失，已放弃导入', lost_links=_brief(lost))
    miss = [p for p in d['missing_in_project'] if links.key(p) not in after]
    out.update(added=len(d['missing_in_project']) - len(miss), not_added=_brief(miss))
    if miss:
        out['note'] = '这些链接没有建立，多半是变量或通道已改名或不存在：用 xae_link 逐个核对'
        out['path_problems'] = [r for r in (suggest(x) for p in miss[:5] for x in p) if r]
    return eng._modified(out)
