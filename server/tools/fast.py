"""One-call workflows, to cut the number of agent round trips.

plc_overview : structure + system configuration + check summary          (L1)
plc_change   : reuse/create a working copy, apply many edits, compile    (L1, compile needs L2)
plc_deploy   : compile if needed, one confirmation, activate + download   (L4)
"""
import os, json, time, difflib
from pathlib import Path
import common as c
from lib import fs, history, sessions, tcobj
from tools import analysis, workspace, automation, edit
from tools.projects import find_plcproj, project_objects
from tools.generate import VARS

OPS = ('write', 'update', 'patch', 'add_member', 'remove')
CHANGE = c.O({
    'op': c.S('write 新建/覆盖对象 | update 换掉整个声明或实现 | patch 只改几行（edits） | add_member 加方法/动作/属性/转换 | remove 移除对象', enum=OPS),
    'kind': c.S('write：PROGRAM/FUNCTION_BLOCK/FUNCTION/GVL/STRUCT/ENUM/UNION/ALIAS/INTERFACE；write 还可用 PARAMETER_LIST；add_member：METHOD/ACTION/PROPERTY/TRANSITION', 20),
    'name': c.S('对象名（write/add_member），或 update/remove 或 patch 时代替 file 指定对象', 63, pattern=r'[A-Za-z_][A-Za-z0-9_]*'),
    'file': c.S('update/patch/add_member/remove 的目标文件（projects 路径会自动换成工作副本路径）'),
    'declaration': c.S('完整声明', 60000), 'implementation': c.S('完整 ST 实现（PROPERTY 为 Get）', 60000, min_len=0), 'set_implementation': c.S('add_member PROPERTY：Set 实现', 60000, min_len=0),
    'variables': VARS, 'folder': c.S('write 的文件夹', 160), 'overwrite': c.B('write 时覆盖已有对象'),
    'edits': c.A(edit.EDIT, 'patch：修改列表，同 plc_edit', 50), 'member': c.S('update/patch：方法/动作/属性名', 63), 'accessor': c.S('Get 或 Set', enum=('Get', 'Set')),
    'return_type': c.S('FUNCTION 返回类型', 60), 'extends': c.S('EXTENDS', 63), 'implements': c.S('IMPLEMENTS', 200),
    'base_type': c.S('ENUM/ALIAS 基类型', 60)}, ('op',))


# ------------------------------------------------------------------ working copy resolution
def _solution_folder(area, chunks):
    base = fs.base_of(area)
    for i in range(len(chunks) - 1, 0, -1):
        d = base.joinpath(*chunks[:i])
        if d.is_dir() and any(d.glob('*.sln')):
            return fs.norm(area, chunks[:i])
    raise c.ToolError('NOT_A_PROJECT', '找不到包含 .sln 的工程文件夹', '把整个解决方案文件夹放到 projects/ 下')


def _latest_checkout(source):
    here = fs.resolve(source, kinds=None, allow_dir=True)[1].resolve()
    for name, d in fs.links().items():
        if d.resolve() == here:
            return name                     # released for changes in place: no copy
    best = None
    base = fs.AREAS['workspace']
    if not base.is_dir():
        return None
    for d in base.iterdir():
        if not d.is_dir() or d.name.startswith(('.', '_')) or fs.linked(d):
            continue
        try:
            meta = json.loads((d / '.tcmcp_checkout.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if meta.get('source') == source and (best is None or (meta.get('time') or '', d.name) > best[0]):
            best = ((meta.get('time') or '', d.name), d.name)
    return best[1] if best else None


class Copy:
    """Maps a projects/ path to its working copy (reusing the newest checkout of the same project)."""

    def __init__(self, project, new_copy=False):
        area, chunks = fs.split(project)
        fs.resolve(project)
        if area == 'workspace':
            self.root, self.source, self.reused, self.project = 'workspace/' + chunks[0], None, True, fs.norm(area, chunks)
            return
        self.source = _solution_folder(area, chunks)
        name = None if new_copy else _latest_checkout(self.source)
        self.reused = bool(name)
        if not name:
            name = workspace.checkout(self.source)['workspace'].split('/', 1)[1]
        self.root = 'workspace/' + name
        self.project = self.map(project)

    def map(self, path):
        area, chunks = fs.split(path)
        if area == 'workspace':
            return fs.norm(area, chunks)
        rel = fs.norm(area, chunks)
        if not self.source or not (rel + '/').startswith(self.source + '/'):
            raise c.ToolError('PATH_NOT_ALLOWED', f'{path} 不属于这个工程')
        return self.root + rel[len(self.source):]

    def original(self, ws_rel):
        if not self.source:
            meta = {}
            try:
                meta = json.loads((fs.place(self.root.split('/', 1)[1]) / '.tcmcp_checkout.json').read_text(encoding='utf-8'))
            except (OSError, ValueError):
                pass
            src = meta.get('source')
        else:
            src = self.source
        if not src:
            return None
        rel = src + ws_rel[len(self.root):]
        try:
            return rel if fs.resolve(rel, kinds=None)[1].is_file() else None
        except c.ToolError:
            return None

    def solution(self):
        if self.project.lower().endswith('.sln'):
            return self.project
        d = fs.place(self.root.split('/', 1)[1])
        slns = sorted(d.glob('*.sln')) or sorted(d.rglob('*.sln'))
        if not slns:
            raise c.ToolError('NOT_A_PROJECT', '工作副本中没有 .sln')
        return fs.rel_of(slns[0])


def _object_file(project, name):
    for rel, o in project_objects(project)[2]:
        if o.get('name') and o['name'].upper() == name.upper():
            return rel
    raise c.ToolError('OBJECT_NOT_FOUND', f'工程中没有对象 {name}', '用 plc_overview 查看对象名')


def _diffstat(copy, files):
    out = []
    in_place = copy.root.split('/', 1)[1] in fs.links()
    for f in sorted(set(files)):
        orig = None if in_place else copy.original(f)
        try:
            new = fs.load(f)[0].splitlines()
        except c.ToolError:
            out.append({'file': f, 'state': 'removed'})
            continue
        known, was = history.before(f) if in_place else (False, None)
        if not orig and was is None:
            out.append({'file': f, 'state': 'new', 'lines': len(new)})
            continue
        old = (fs.load(orig)[0] if orig else was).splitlines()
        d = list(difflib.unified_diff(old, new, lineterm='', n=0))
        out.append({'file': f, 'state': 'changed' if d else 'same',
                    'added': sum(1 for l in d if l.startswith('+') and not l.startswith('+++')),
                    'removed': sum(1 for l in d if l.startswith('-') and not l.startswith('---'))})
    return out


def static_hints(project, items):
    """Type and structure findings for the objects that failed to compile."""
    files = {it.get('file') for it in items if it.get('level') == 'error' and it.get('file')}
    try:
        _, _, objs = project_objects(project)
    except c.ToolError:
        return []
    objs = [(r, o) for r, o in objs if 'tag' in o]
    fbs, gt, key = analysis.surroundings(objs)
    keep = {'type_narrowing', 'type_float_to_int', 'literal_range', 'conversion_arg_type', 'block_pair', 'duplicate', 'divide_by_zero'}
    out = []
    for rel, o in objs:
        if files and rel not in files:
            continue
        for i in analysis.check_object(o, rel, fbs, gt, key):
            if i['rule'] in keep:
                i['file'] = rel
                out.append(i)
    return out[:30]


def _context(item):
    f, line = item.get('file') or '', item.get('line') or 0
    if not f.startswith('workspace/') or not f.lower().endswith('.tcpou') or line <= 0:
        return
    try:
        obj = tcobj.parse(fs.load(f)[0])
    except c.ToolError:
        return
    lines = ((obj.get('implementation') or {}).get('text') or '').splitlines()
    if 0 < line <= len(lines):
        lo, hi = max(1, line - 2), min(len(lines), line + 2)
        item['impl_context'] = {str(i): lines[i - 1] for i in range(lo, hi + 1)}


def _surely_wrong(files, was):
    """Mistakes that no compiler accepts and that these edits have brought in: blocks without their end, a name declared twice."""
    def found(text, rel):
        return [i for i in analysis.check_object(tcobj.parse(text), rel) if i['severity'] == 'error' and i['rule'] in ('block_pair', 'duplicate')]
    out = []
    for rel in sorted({f for f in files if f and f.lower().endswith('.tcpou')}):
        try:
            now = found(fs.load(rel)[0], rel)
            old = {i['message'] for i in found(was[rel], rel)} if now and rel in was else set()
        except (c.ToolError, ValueError):
            continue
        out += [dict({k: i[k] for k in ('rule', 'message', 'line', 'where') if i.get(k)}, file=rel) for i in now if i['message'] not in old]
    return out


# ------------------------------------------------------------------ tools
@c.tool('plc_overview', '一次看懂工程：对象清单、任务与调用的程序、库、TwinCAT 版本与目标、IO 设备与链接数、静态检查摘要。代替 plc_project_tree + tc_config + plc_check 多次调用。',
        ('project',), params={'project': c.S('.sln（推荐）、.tsproj 或 .plcproj 相对路径')}, group='project')
def overview(project):
    loaded = analysis._objects(project)                # read the files once for all parts
    tree = analysis.project_tree(loaded)
    out = {'plcproj': tree['plcproj'], 'name': tree['name'], 'counts': tree['counts'], 'tasks': tree['tasks'],
           'libraries': [l['name'] for l in tree['libraries']],
           'objects': [{k: o[k] for k in ('name', 'kind', 'file', 'members', 'extends', 'implements', 'language') if k in o}
                       for o in tree['objects']]}
    if project.lower().endswith(('.sln', '.tsproj')):
        try:
            cfg = analysis.tc_config(project, limit=50)
            out['system'] = {'tc_version': cfg['tc_version'], 'target_netid': cfg.get('target_netid'),
                             'rt_tasks': cfg['tasks'],
                             'plcs': [{'name': p['name'], 'ams_port': p['ams_port'],
                                       'process_image': {g['group']: g['count'] for g in p['process_image']}} for p in cfg['plcs']],
                             'io_devices': [{'name': d['name'], 'boxes': len(d['boxes'])} for d in cfg['io_devices']],
                             'link_count': cfg['link_count']}
        except c.ToolError as e:
            out['system'] = {'unavailable': e.error}
    chk = analysis.check(project if project.lower().endswith(('.sln', '.tsproj', '.plcproj')) else loaded[0], loaded)
    top = [i for i in chk['issues'] if i['severity'] in ('error', 'warning')][:15]
    out['check'] = {'counts': chk['counts'], 'top': top, 'note': '静态规则；info 级提示用 plc_check 查看全部'}
    if tree['unreadable']:
        out['unreadable'] = tree['unreadable']
    return out


@c.tool('plc_change', '一次完成“改代码 → 编译”：自动复用（或新建）该工程的工作副本，按顺序执行多项修改，然后在 XAE 中加载并编译（需 L2），返回改动统计和编译错误（附出错处代码）。原件永不修改。',
        ('project', 'changes'),
        params={'project': c.S('projects 或 workspace 中的 .sln/.tsproj/.plcproj'),
                'changes': c.A(CHANGE, '修改列表，按顺序执行', 20),
                'build': c.B('修改后编译，默认 true（L2 以上）'),
                'build_all': c.B('方案里有几个 PLC 工程时也编译全部，默认只编译改过的那一个'), 'force_build': c.B('代码有明显写错的地方也照样让 XAE 编译，默认 false'),
                'new_copy': c.B('强制新建工作副本而不是复用最近的副本，默认 false'),
                'max_errors': c.I('最多返回的编译条目，默认 30', 1, 200)},
        group='workspace', readonly=False)
def change(project, changes, build=True, new_copy=False, max_errors=30, build_all=False, force_build=False):
    cp = Copy(project, new_copy)
    applied, touched, was = [], [], {}
    for i, ch in enumerate(changes):
        op = ch['op']
        try:
            if op == 'write':
                if not ch.get('kind') or not ch.get('name'):
                    raise c.ToolError('INVALID_ARGS', 'write 需要 kind 和 name')
                kw = {k: ch[k] for k in ('declaration', 'variables', 'implementation', 'return_type', 'extends',
                                         'implements', 'base_type') if k in ch}
                r = workspace.write_object(cp.project, ch['kind'], ch['name'], folder=ch.get('folder'),
                                           overwrite=ch.get('overwrite', False), **kw)
                touched.append(r['file'])
                if r.get('plcproj'):
                    touched.append(r['plcproj'])
            else:
                target = cp.map(ch['file']) if ch.get('file') else (_object_file(cp.project, ch['name']) if ch.get('name') and op != 'add_member' else None)
                if target and target not in was and target.lower().endswith('.tcpou'):
                    was[target] = fs.load(target)[0]
                if op == 'add_member':
                    if not ch.get('file') and not ch.get('name'):
                        raise c.ToolError('INVALID_ARGS', 'add_member 需要 file（或用 update 的 name 指定对象）')
                    if not ch.get('kind') or not ch.get('name'):
                        raise c.ToolError('INVALID_ARGS', 'add_member 需要 file、kind 和 name')
                    r = workspace.add_member(target, ch['kind'], ch['name'], ch.get('declaration'), ch.get('implementation', ''), ch.get('set_implementation'))
                elif op == 'update':
                    if not target:
                        raise c.ToolError('INVALID_ARGS', 'update 需要 file 或 name')
                    r = workspace.update_code(target, ch.get('declaration'), ch.get('implementation'), ch.get('member'), ch.get('accessor'))
                elif op == 'patch':
                    if not target or not ch.get('edits'):
                        raise c.ToolError('INVALID_ARGS', 'patch 需要 file 或 name，以及 edits')
                    r = edit.patch(target, ch['edits'], ch.get('member'), ch.get('accessor'))
                else:
                    if not target:
                        raise c.ToolError('INVALID_ARGS', 'remove 需要 file 或 name')
                    r = workspace.remove_object(cp.project, target)
                    touched.append(find_plcproj(cp.project))
                touched.append(target)
            r.pop('next', None)
            applied.append(dict(r, op=op))
        except c.ToolError as e:
            e.error = f'第 {i + 1} 项（{op}）失败：{e.error}'
            e.extra.update(workspace=cp.root, applied=applied, failed_index=i)
            raise
    out = {'workspace': cp.root, 'project': cp.project, 'reused_copy': cp.reused, 'applied': applied,
           'files': _diffstat(cp, touched), **({'in_place': str(fs.place(cp.root.split('/', 1)[1]))} if cp.root.split('/', 1)[1] in fs.links() else {})}
    if cp.source and not cp.reused:
        out['note'] = '这是新复制的副本，原工程没有动。用户想直接改原工程时用 project_attach，之后不再复制'
    if not build:
        return out
    if c.LEVEL < 2:
        out['build'] = {'skipped': '服务级别低于 2，无法编译；请用户在离线机以级别 2 以上启动服务'}
        return out
    sln = cp.solution()
    out['solution'] = sln
    sessions.remember(sln)
    wrong = [] if force_build else _surely_wrong(touched, was)
    if wrong:
        out['build'] = {'verdict': 'NOT_RUN', 'success': False, 'static_errors': wrong[:20], 'evidence': 'SOURCE_ONLY',
                        'next': '代码已写入，但有明显写错的地方（编译一定会失败），所以没有让 XAE 去编译。先改正再用 plc_change；认为判断不对时加 force_build=true'}
        return out
    parts = automation.plc_projects(sln)
    only = next((p for p in parts if p == find_plcproj(cp.project)), None) if len(parts) > 1 and not build_all and not cp.project.lower().endswith(('.sln', '.tsproj')) else None
    if len(parts) > 1 and not build_all and not only:
        home = {next((p for p in parts if t.startswith(p.rsplit('/', 1)[0] + '/')), None) for t in touched}
        only = home.pop() if len(home) == 1 else None

    def run():
        automation.ensure_started(want=str(fs.resolve(sln)[1]))
        op = automation.ensure_open(sln)
        return dict(automation.do_build(max_items=max_errors, plcproj=only), _op=op)
    try:
        r = automation.surviving(run)
        op = r.pop('_op')
    except c.ToolError as e:
        if e.code != 'XAE_BUSY' or e.extra.get('dialogs'):
            raise
        # The edits are on the disk. Sending them again would fail or do them twice; only the build is left to do.
        out['build'] = {'verdict': 'NOT_RUN', 'success': False, 'waiting_for': e.error, 'next': '修改已经写好，不要重发。约 30 秒后调用 xae_build(solution="' + sln + '")，只补编译'}
        return out
    if only and r.get('built_whole_solution'):
        only = None
    if only:
        r['only'] = only
        r['only_note'] = '只编译了改过的这个 PLC 工程；激活前会编译整个方案'
        c.STATE['build'] = None              # one PLC of the solution proves nothing about the others
    for it in r.get('items') or []:
        if it.get('level') == 'error':
            _context(it)
    r['reloaded'], r['load_mode'] = op.get('reloaded'), op.get('load_mode')
    if op.get('saved_in_xae_first'):
        r['saved_in_xae_first'] = op['saved_in_xae_first']
    if r['verdict'] == 'FAILED':
        r['static_hints'] = static_hints(cp.project, r.get('items') or [])
        r['fix_rule'] = '先按 items 和 static_hints 修改代码，再用 plc_change 编译；同一错误最多修 3 轮'
    out['build'] = r
    return out


@c.tool('plc_deploy', '【运行控制】“激活后直接运行 PLC”一步做完：需要时先编译（必须 0 错误）→ 离线机弹窗确认一次 → 激活配置 → TwinCAT 重启到 Run → PLC 自启动（没有自启动就登录下载并启动）→ 用任务周期计数证明程序在执行。success=true 才算运行起来；否则看 verdict、cause、next。目标必须是本机。',
        params={'plc': c.S('必须运行的 PLC；不给则工程里的全部 PLC', 63), 'start': c.B('启动 PLC，默认 true；false 则只下载，保持停止'),
                'boot_project': c.B('生成引导项目，默认 true；start=true 时设为自启动，以后开机也会运行'),
                'pid': automation.PID},
        group='control', readonly=False, destructive=True)
def deploy(plc=None, start=True, boot_project=True, pid=None):
    with automation.open_project(pid) as own:
        built_now = None if own else automation.build_if_needed()
        st = automation._gate(own)
        plcs = st.get('plcs') or []
        if not plcs:
            raise c.ToolError('NOT_A_PROJECT', '工程中没有 PLC', '只激活配置用 xae_activate')
        only = automation._plc_path(plc)['name'] if plc else None
        names = only or '、'.join(p['name'] for p in plcs)
        cards = automation._cards_ok(st)
        c.confirm('部署到 PLC', ''.join('注意：' + x + '\n' for x in cards) + f'将在目标 {st.get("target")} 上依次：\n  1. 激活配置并重启 TwinCAT（正在运行的程序和轴会停止）\n'
                            f'  2. 装入 PLC【{names}】的新程序' + ('，然后【运行】' if start else '，保持停止') +
                            f'\n解决方案：{st.get("solution")}\n引导项目：{("生成并自启动" if start else "生成，不自启动") if boot_project else "不生成"}' +
                            automation.REAL + (automation.OWN if own else ''))
        r = automation.bring_up(plcs, boot_project, start, only, own)
        return dict({'built': bool(built_now)}, **r, project=own or c.STATE['solution'], runtime=automation._plc_state())
