"""L2: TwinCAT engineering through XAE — new projects, system tree editing, links, IO, NC axes, tasks, PLCopen.

All changes go to the solution open in XAE (always a workspace copy) and are saved right away,
so a later reload never drops them. Nothing here touches the runtime; activation stays in L4.
"""
import os, json, time, re, uuid
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
import common as c
from lib import fs, history, offline, outside, plclibs, tcobj, tsx
from tools import automation
from tools.automation import BRIDGE, T_SHORT, T_OPEN

T_EDIT = 120
PATH = c.S('工程树路径，用 ^ 分隔，如 TINC^NC-Task 1^Axes^Axis 1、TIID^Device 1 (EtherCAT)', 300)
NAME = c.S('名称', 120, pattern=r'[^\^\n\r\t]+')
SAVE_TO = c.S('另外保存一份到已登记的工程目录，如 @d/Backup；离线机弹窗确认，不覆盖已有文件。不给就只放在 _export', 400)
BEFORE = c.S('插入到同一父节点下的这个节点之前（写节点名称）；不给时加在最后', 120, pattern=r'[^\^\n\r\t]+')


def _need_open():
    if not c.STATE.get('solution'):
        raise c.ToolError('NO_SOLUTION', '还没有在 XAE 中打开工作区方案', '先 xae_open，或用 tc_new_project 新建。用户自己在 XAE 里打开的工程只能激活和登录；要改它（包括扫描 IO、绑定），先 project_attach()，在离线机上确认一次，之后直接改原工程')
    automation.ensure_started(want=str(fs.resolve(c.STATE['solution'])[1]))
    automation.ensure_open(c.STATE['solution'])


def _keep():
    """Keep the files before XAE writes them, for workspace_undo. Tools that make XAE write at once call it first."""
    return history.guard(c.STATE.get('solution'))


def _modified(result):
    """Save XAE changes at once, record them as one undo step and mark the build as stale."""
    kept = _keep()
    try:
        BRIDGE.call('save', timeout=T_SHORT)
        result['saved'] = True
        automation.in_step()
        if kept:
            history.settle(c.STATE.get('solution'))
        else:
            result['undo'] = '这一步不能用 workspace_undo 撤销（文件太大或无法备份）'
    except c.ToolError as e:
        result['saved'] = False
        result['save_problem'] = e.error
    c.STATE['xae_changed_at'] = time.time()
    return result


def _create(args):
    """Create a node. XAE answers a wrong sub type with an empty node: the project is then loaded again without saving.
    A node of this name that is there already is reported, not made twice: the answer to the first request may have been lost."""
    try:
        there = next((k for k in _children(args['parent']) or [] if (k.get('name') or '').lower() == args['name'].lower()), None)
    except c.ToolError:
        there = None
    if there:
        path = there.get('path') or args['parent'] + '^' + there['name']
        raise c.ToolError('OBJECT_EXISTS', '已经有这个节点：' + path, '上一次请求可能已经成功：用 xae_tree 或 xae_item_xml 读回核对；确实要另建一个就换名字', path=path)
    try:
        return BRIDGE.call('create', args, timeout=T_EDIT)
    except c.ToolError as e:
        if e.code == 'BAD_NODE':
            automation.ensure_open(c.STATE['solution'], force=True)
            e.hint = '子类型或型号不适合这个父节点。工程已不保存重新加载，空节点已丢弃'
            e.extra['reloaded_without_saving'] = True
        raise


def at(before):
    return {'before': before} if before else {}


def placed(r):
    if r.get('placed') is False:
        r['note'] = f'已新建，但 XAE 没有把它放在 {r.get("before")} 前面（这类节点可能由 XAE 自己排序）：用 xae_tree 查看顺序'
    return r


def _templates():
    cfg = c.settings()['xae']
    out = []
    if cfg.get('project_template'):
        out.append(cfg['project_template'])
    tpl = os.path.join('Components', 'Base', 'PrjTemplate', 'TwinCAT Project.tsproj')
    for k in ('TWINCAT3DIR', 'TwinCAT3Dir'):
        if os.environ.get(k):
            out.append(os.path.join(os.environ[k], tpl))
    drive = os.environ.get('SystemDrive', 'C:')
    out.append(os.path.join(drive + os.sep, 'TwinCAT', '3.1', tpl))
    pf86 = os.environ.get('ProgramFiles(x86)')
    if pf86:
        out.append(os.path.join(pf86, 'Beckhoff', 'TwinCAT', '3.1', tpl))
    return list(dict.fromkeys(out))


def _children(path, depth=1):
    try:
        node = BRIDGE.call('tree', {'path': path, 'depth': depth, 'max': 500}, timeout=T_SHORT)
    except c.ToolError as e:
        if e.code == 'OBJECT_NOT_FOUND':
            return None
        raise
    return node.get('children') or []


# ------------------------------------------------------------------ project
PLC_TEMPLATES = ('Standard PLC Template.plcproj', 'Standard PLC Template')


def _add_plc(name):
    """One more PLC project in the open solution."""
    _need_open()
    have = [x.get('name') for x in BRIDGE.call('status', timeout=T_SHORT).get('plcs') or []]
    if name.lower() in [str(x).lower() for x in have]:
        raise c.ToolError('OBJECT_EXISTS', '方案中已有 PLC ' + name, '换一个名字', plcs=have)
    _keep()
    for i, tpl in enumerate(PLC_TEMPLATES):
        try:
            r = BRIDGE.call('create', {'parent': 'TIPC', 'name': name, 'subtype': 0, 'info': tpl}, timeout=300)
            break
        except c.ToolError as e:
            if e.code != 'XAE_FAILED' or i == len(PLC_TEMPLATES) - 1:
                raise
    return _modified({'plc': r.get('name') or name, 'path': r.get('path'), 'template': tpl, 'plcs_before': have,
                      'note': '新 PLC 的 ADS 端口由 XAE 分配（第一个是 851，之后依次加 1）；有多个 PLC 时，其它工具要用 plc 参数指定',
                      'next': 'plc_change 写代码并编译；任务绑定用 plc_task_assign'})


@c.tool('tc_new_project', '用 XAE 自己的模板新建一个 TwinCAT 工程（含 Standard PLC 工程），放在 workspace/<name>/，并在 XAE 中打开。比从样例检出可靠，编译/部署测试请用它。'
        'add_to_open=true 时不新建工程，而是在已打开的方案中再加一个名为 plc_name 的 PLC。',
        params={'name': c.S('工程名（英文、数字、下划线）；add_to_open 时不用给', 40, pattern=r'[A-Za-z][A-Za-z0-9_]*'),
                           'plc_name': c.S('PLC 名称，默认 PLC1；空字符串表示不建 PLC', 40, min_len=0, pattern=r'([A-Za-z][A-Za-z0-9_]*)?'),
                           'add_to_open': c.B('在已打开的方案中增加一个 PLC，默认 false')},
        group='automation', readonly=False)
def new_project(name=None, plc_name=None, add_to_open=False):
    if add_to_open:
        if name or not plc_name:
            raise c.ToolError('INVALID_ARGS', 'add_to_open 需要 plc_name，不使用 name')
        return _add_plc(plc_name)
    if not name:
        raise c.ToolError('INVALID_ARGS', '需要 name')
    plc_name = 'PLC1' if plc_name is None else plc_name
    _, d, rel = fs.resolve('workspace/' + name, must_exist=False, allow_dir=True, kinds=None)
    if d.exists():
        raise c.ToolError('OBJECT_EXISTS', '工作区已有同名文件夹：workspace/' + name, '换一个名字，或 workspace_delete 旧的')
    automation.ensure_started(explicit=True, want=str(d / (name + '.sln')))
    if BRIDGE.call('status', timeout=T_SHORT).get('solution_open'):
        automation.save_open_documents()
    args = {'dir': str(d), 'name': name, 'plc_name': plc_name, 'templates': _templates(), 'workspace_root': automation._roots()}

    def do(how, **more):
        return BRIDGE.call('new_project', dict(args, **more), timeout=300)

    def fresh():
        """The half-made folder of the failed try goes to the trash; the work starts from nothing."""
        args['plain'] = True
        if d.exists():
            to = fs.AREAS['workspace'] / '_trash' / (time.strftime('%Y%m%d_%H%M%S') + '_' + name + '_unfinished')
            to.parent.mkdir(parents=True, exist_ok=True)
            for i in range(10):             # XAE has just gone: its files may be held for a moment
                try:
                    d.rename(to)
                    break
                except OSError:
                    if i == 9:
                        raise c.ToolError('FILE_LOCKED', '上次没有建完的文件夹还被占用：workspace/' + name, '换一个工程名，或稍后再试')
                    time.sleep(1)
    tries, notes = automation._Tries(rel, False), []
    st = tries.run('新建工程', do, None, fresh, notes)
    if st is None:
        try:
            fresh()                         # the same name can be used again after the repair
        except c.ToolError as e:
            notes.append(e.error)
        code, error, hint = tries.failure('新建工程', '看 tries 里 detail.output 的报错；模板见 twincat_environment')
        raise c.ToolError(code, error if code == 'XAE_CRASHED' else 'XAE 没有建出 TwinCAT 工程', hint, **tries.extra(), restart_xae=notes[-1] if notes else None)
    if tries.rows:
        st['recovered'] = {'how': tries.how, 'before': [{k: x[k] for k in ('how', 'seconds', 'problem', 'crash') if x.get(k)} for x in tries.rows]}
    sln = f'workspace/{name}/{name}.sln'
    (d / '.tcmcp_checkout.json').write_text(json.dumps({'source': None, 'created': 'tc_new_project',
                                                        'time': time.strftime('%Y-%m-%d %H:%M:%S')}, ensure_ascii=False), encoding='utf-8')
    c.STATE.update(solution=sln, opened_at=time.time(), build=None)
    c.DIRTY.clear()
    automation._loaded_at(sln)
    c.log(f'新建工程 {sln}')
    st.pop('worker_pid', None)
    return dict(st, solution_rel=sln, next='plc_change(project="' + sln + '", …) 写代码并编译')


# ------------------------------------------------------------------ generic tree editing
@c.tool('xae_add_item', '在工程树中新建节点（通用）：任务、NC 任务/轴、IO 设备/端子、PLC 等。subtype 和 info 取决于节点类型，常用值见技能 references；不确定时先在 XAE 中看同类节点的 xae_item_xml。',
        ('parent', 'name', 'subtype'), params={'parent': PATH, 'name': NAME, 'subtype': c.I('子类型编号', 0, 100000),
                                               'info': c.S('附加信息，如端子型号 EK1100-0000-0017', 200), 'before': BEFORE},
        group='automation', readonly=False)
def add_item(parent, name, subtype, info=None, before=None):
    _need_open()
    r = _create({'parent': parent, 'name': name, 'subtype': subtype, 'info': info or '', **at(before)})
    return _modified(placed(r))


@c.tool('xae_delete_item', '删除工程树中的一个节点（只影响工作区工程，未激活前不影响运行时）。',
        ('path',), params={'path': PATH}, group='automation', readonly=False, destructive=True)
def delete_item(path):
    _need_open()
    return _modified(BRIDGE.call('delete', {'path': path}, timeout=T_EDIT))


@c.tool('xae_rename_item', '重命名工程树中的节点。', ('path', 'name'), params={'path': PATH, 'name': NAME},
        group='automation', readonly=False)
def rename_item(path, name):
    _need_open()
    return _modified(BRIDGE.call('rename', {'path': path, 'name': name}, timeout=T_EDIT))


def _find(root, key):
    parts = [p for p in key.strip('/').split('/') if p]
    if not parts or not all(re.fullmatch(r'[A-Za-z_][\w.\-]*', p) for p in parts):
        raise c.ToolError('INVALID_ARGS', '元素路径格式如 TaskDef/CycleTime：' + key)
    hits = root.findall('./' + '/'.join(parts))
    if not hits:
        hits = root.findall('.//' + '/'.join(parts))
    return hits


def _path_of(root, target):
    parent = {ch: p for p in root.iter() for ch in p}
    out = []
    node = target
    while node is not root:
        out.append(node.tag)
        node = parent[node]
    return list(reversed(out))


@c.tool('xae_set_values', '修改工程树节点的参数：先读出该节点 XML，按“元素路径: 新值”定位（如 {"TaskDef/CycleTime": 100000}），只把这些值写回，再读出核对。适合任务周期、轴参数等。',
        ('path', 'values'), params={'path': PATH,
                                    'values': c.O({}, (), '键为元素路径（如 TaskDef/Priority），值为数字/字符串/布尔', extra=True)},
        group='automation', readonly=False)
def set_values(path, values):
    _need_open()
    return _modified(apply_values(path, values))


def apply_values(path, values):
    """Write single values of a node and read them back. The caller saves."""
    if not values or len(values) > 30:
        raise c.ToolError('INVALID_ARGS', 'values 需要 1–30 项')
    xml = BRIDGE.call('xml', {'path': path, 'max': 3000000}, timeout=T_EDIT)['xml']
    root = tcobj.tree(xml)
    plan, tree = [], {}
    for key, val in values.items():
        if isinstance(val, (dict, list)) or val is None:
            raise c.ToolError('INVALID_ARGS', f'{key} 的值只能是数字、字符串或布尔')
        hits = _find(root, key)
        if not hits:
            top = sorted({ch.tag for ch in root})
            raise c.ToolError('OBJECT_NOT_FOUND', f'节点 XML 中没有 {key}', '先用 xae_item_xml 查看实际元素名；顶层有：' + ', '.join(top[:30]))
        if len(hits) > 1:
            raise c.ToolError('AMBIGUOUS', f'{key} 匹配到 {len(hits)} 处', '写更完整的路径，或用 xae_set_item_xml')
        if len(hits[0]):
            raise c.ToolError('INVALID_ARGS', f'{key} 不是叶子元素', '指定到具体的值元素')
        text = ('true' if val else 'false') if type(val) is bool else str(val)
        parts = _path_of(root, hits[0])
        plan.append((key, parts, hits[0].text, text))
        node = tree
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = text

    def emit(d):
        return ''.join(f'<{k}>{emit(v) if isinstance(v, dict) else escape(v)}</{k}>' for k, v in d.items())
    minimal = f'<{root.tag}>{emit(tree)}</{root.tag}>'
    BRIDGE.call('consume', {'path': path, 'xml': minimal}, timeout=T_EDIT)
    after = tcobj.tree(BRIDGE.call('xml', {'path': path, 'max': 3000000}, timeout=T_EDIT)['xml'])
    rows = []
    for key, parts, old, new in plan:
        cur = after.findall('./' + '/'.join(parts))
        now = cur[0].text if cur else None
        rows.append({'element': '/'.join(parts), 'old': old, 'requested': new, 'now': now, 'applied': now == new})
    return {'path': path, 'changes': rows, 'sent_xml': minimal[:2000]}


@c.tool('xae_set_item_xml', '把一段 XML 直接写入工程树节点（ConsumeXml，高级用法）。先用 xae_item_xml 读出格式；只写需要改的部分。',
        ('path', 'xml'), params={'path': PATH, 'xml': c.S('以 <TreeItem> 为根的 XML', 200000)},
        group='automation', readonly=False)
def set_item_xml(path, xml):
    _need_open()
    tcobj.tree(xml)
    return _modified(BRIDGE.call('consume', {'path': path, 'xml': xml}, timeout=T_EDIT))


# ------------------------------------------------------------------ links
@c.tool('xae_link', '链接（或 unlink=true 取消链接）两个工程树变量，例如 PLC 变量与 IO 通道、PLC 的 AXIS_REF 与 NC 轴、驱动器 PDO 与 PLC 变量。'
        'NC 轴整体和 AXIS_REF 整体也可以直接链接：a=TINC^…^Axes^Axis 1，b=GVL_Axis.stAxis1，会自动分成两个方向。unlink=true 且不给 b 时取消 a 的全部链接，并列出取消了哪些。路径不存在时返回最接近的变量（path_problems）。',
        ('a',), params={'a': c.S('变量 A 完整路径，如 TIPC^PLC1^PLC1 Instance^PlcTask Inputs^MAIN.bIn', 400),
                            'b': c.S('变量 B 完整路径，如 TIID^Device 1 (EtherCAT)^Term 2 (EL1008)^Channel 1^Input；链接时必填', 400),
                            'unlink': c.B('取消链接，默认 false')}, group='automation', readonly=False)
def link(a, b=None, unlink=False):
    from tools import mapping as m
    if not b and not unlink:
        raise c.ToolError('INVALID_ARGS', '链接需要 b', '取消 a 的全部链接时用 unlink=true')
    offline.check_safety('link', {'a': a, 'b': b})
    _need_open()
    if not b:
        return _modified(m.unlink_all(a))
    axis = next((x for x in (a, b) if re.fullmatch(r'(?i)TINC\^[^\^]+\^Axes\^[^\^]+', x)), None)
    if axis and not unlink:                  # a whole axis with a whole AXIS_REF: two links, one in each direction
        from tools import motion
        other = b if axis == a else a
        if other.upper().startswith('TIID^'):
            return motion.nc_axis_link(axis, drive=other)
        var = re.sub(r'(?i)[.^](NcToPlc|PlcToNc)$', '', other.split('^')[-1] if '^' in other else other)
        return dict(motion.nc_axis_link(axis, plc_variable=var, plc=other.split('^')[1] if other.upper().startswith('TIPC^') else None), linked=True)
    r = m.connect('unlink' if unlink else 'link', a, b)
    r['unlinked' if unlink else 'linked'] = True
    return _modified(r)


@c.tool('xae_mapping', '列出当前工程中的全部变量链接（映射），可按文字过滤。', params={'filter': c.S('过滤文字', 120), 'limit': c.I('默认 300', 1, 3000)},
        group='automation')
def mapping(filter='', limit=300):
    if not c.STATE.get('solution'):
        raise c.ToolError('NO_SOLUTION', '还没有打开方案', '先 xae_open')
    r = BRIDGE.call('mapping', {'max': 20000000}, timeout=T_EDIT)
    links = []
    try:
        root = tcobj.tree(r['xml']) if r.get('xml') else None
    except c.ToolError:
        root = None
    if root is not None:
        parent = {ch: p for p in root.iter() for ch in p}
        for ln in root.iter():
            if tcobj.local(ln.tag) == 'Link':
                ob = parent.get(ln)
                oa = parent.get(ob) if ob is not None else None
                links.append({'owner_a': oa.get('Name') if oa is not None else None, 'var_a': ln.get('VarA'),
                              'owner_b': ob.get('Name') if ob is not None else None, 'var_b': ln.get('VarB')})
    f = (filter or '').lower()
    sel = [l for l in links if not f or f in json.dumps(l, ensure_ascii=False).lower()]
    two = tsx.two_writers([tuple(x or '' for x in l.values()) for l in links])
    return {'total': len(links), 'matched': len(sel), 'links': sel[:limit], 'truncated': len(sel) > limit or r.get('truncated'),
            **({'problems': [{'output': k, 'written_by': v, 'problem': '同一个输出有多个写入者，只能保留一个'} for k, v in two[:50]]} if two else {})}


# ------------------------------------------------------------------ NC
@c.tool('nc_add_axis', '新建 NC 轴（没有 NC 任务时自动新建）。之后用 xae_set_values 设参数、用 xae_link 链接驱动器与 PLC 的 AXIS_REF。',
        ('name',), params={'name': NAME, 'nc_task': c.S('NC 任务名，默认 NC-Task 1', 60), 'subtype': c.I('轴子类型，默认 1（标准连续轴）', 0, 1000)},
        group='automation', readonly=False)
def nc_add_axis(name, nc_task='NC-Task 1', subtype=1):
    _need_open()
    tasks = _children('TINC') or []
    task = next((t for t in tasks if t.get('name', '').startswith(nc_task)), None)
    created_task = False
    if not task:
        _create({'parent': 'TINC', 'name': nc_task, 'subtype': 1, 'info': ''})
        created_task = True
        tasks = _children('TINC') or []
        task = next((t for t in tasks if t.get('name', '').startswith(nc_task)), None)
        if not task:
            raise c.ToolError('XAE_FAILED', 'NC 任务创建后没有找到', '用 xae_tree(path="TINC", depth=2) 查看')
    tpath = 'TINC^' + task['name']
    kids = _children(tpath) or []
    axes = next((k for k in kids if k.get('name', '').lower() == 'axes'), None)
    if not axes:
        raise c.ToolError('OBJECT_NOT_FOUND', f'{tpath} 下没有 Axes 节点', '用 xae_tree 查看 NC 任务结构')
    apath = tpath + '^' + axes['name']
    try:
        r = _create({'parent': apath, 'name': name, 'subtype': subtype, 'info': ''})
    except c.ToolError as e:
        if e.code != 'OBJECT_EXISTS':
            raise
        return {'created': False, 'existing': True, 'axis_path': e.extra['path'], 'nc_task': tpath, 'nc_task_created': False, 'note': '已经有这根轴，没有重复新建'}
    r.update(nc_task=tpath, nc_task_created=created_task, axis_path=r.get('path') or apath + '^' + name,
             next='xae_item_xml(path=axis_path) 查看参数 → xae_set_values 修改；xae_link 链接驱动器和 PLC AXIS_REF')
    return _modified(r)


# ------------------------------------------------------------------ tasks
@c.tool('tc_task_set', '修改或新建实时任务：周期（毫秒）、优先级、自动启动、运行在哪个核心。先读出任务 XML，只改给出的几项，再读回核对。create=true 时先新建任务；with_image=true 建带过程映像的任务，'
        '映像变量用 fieldbus_add(kind="variable", parent="TIRT^任务^Inputs") 添加。',
        ('task',), params={'task': c.S('任务名，如 PlcTask', 80), 'cycle_ms': {'type': 'number', 'minimum': 0.05, 'maximum': 10000,
                                                                              'description': '周期（ms），如 1、2、10'},
                           'priority': c.I('优先级（数字越小越高）', 1, 255), 'auto_start': c.B('随 TwinCAT 自动启动'),
                           'core': c.I('运行在第几个核心（从 0 开始）；该核心要先在 tc_realtime 中启用', 0, 63),
                           'create': c.B('任务不存在，先新建，默认 false'), 'with_image': c.B('新建时带过程映像，默认 false')},
        group='automation', readonly=False)
def task_set(task, cycle_ms=None, priority=None, auto_start=None, core=None, create=False, with_image=False):
    if cycle_ms is None and priority is None and auto_start is None and core is None and not create:
        raise c.ToolError('INVALID_ARGS', 'cycle_ms、priority、auto_start、core 至少给一个')
    if with_image and not create:
        raise c.ToolError('INVALID_ARGS', 'with_image 只用于新建任务（create=true）')
    if '^' in task:
        raise c.ToolError('INVALID_ARGS', 'task 只写任务名，如 PlcTask')
    values = {}
    if auto_start is not None:
        values['TaskDef/AutoStart'] = auto_start
    if cycle_ms is not None:
        ticks = cycle_ms * 10000
        if abs(ticks - round(ticks)) > 1e-6:
            raise c.ToolError('INVALID_ARGS', '周期需为 0.0001 ms 的整数倍')
        values['TaskDef/CycleTime'] = int(round(ticks))
    if priority is not None:
        values['TaskDef/Priority'] = priority
    _need_open()
    path, out = 'TIRT^' + task, {}
    if core is not None:
        rt = tcobj.tree(BRIDGE.call('xml', {'path': 'TIRS', 'max': 500000}, timeout=T_EDIT)['xml'])
        mask = next((e.text or '' for e in rt.iter() if tcobj.local(e.tag) == 'Affinity'), '').strip().lower()
        if re.fullmatch(r'#x[0-9a-f]{1,16}', mask) and not int(mask[2:], 16) >> core & 1:
            raise c.ToolError('NOT_APPLIED', f'核心 {core} 没有启用为实时核心（当前掩码 {mask}），没有修改', '先用 tc_realtime(action="set", affinity=…) 启用这个核心，或换一个核心')
    if create:
        if any(str(k.get('name')).lower() == task.lower() for k in _children('TIRT') or []):
            raise c.ToolError('OBJECT_EXISTS', '已有任务 ' + task, '去掉 create 修改它')
        _keep()
        made = _create({'parent': 'TIRT', 'name': task, 'subtype': 0 if with_image else 1, 'info': ''})
        path = made.get('path') or path
        out.update(created=path, with_image=bool(with_image))
    r = apply_values(path, values) if values else {'path': path, 'changes': []}
    if core is not None:
        want = f'#x{1 << core:016x}'
        BRIDGE.call('consume', {'path': path, 'xml': f'<TreeItem><TaskDef><CpuAffinity>{want}</CpuAffinity></TaskDef></TreeItem>'}, timeout=T_EDIT)
        now = tcobj.tree(BRIDGE.call('xml', {'path': path, 'max': 3000000}, timeout=T_EDIT)['xml']).findtext('TaskDef/CpuAffinity')
        num = lambda x: int(x.strip()[2:], 16) if re.fullmatch(r'\s*#x[0-9A-Fa-f]+\s*', x or '') else None
        r['changes'].append({'element': 'TaskDef/CpuAffinity', 'requested': want, 'now': now, 'applied': num(now) == 1 << core})
    r = _modified(dict(out, **r))
    lost = [x['element'] for x in r['changes'] if not x['applied']]
    if lost:
        r['not_applied'] = lost
    if with_image:
        r['next'] = f'fieldbus_add(kind="variable", parent="{path}^Inputs", name=…, data_type="BOOL")'
    r['note'] = 'CycleTime 以 100 ns 为单位（10000 = 1 ms）；PLC 中按周期计算的代码（如 csp_profile 的 fCycle）要同步修改。PLC 自己的任务请用 plc_task_file：它把 .TcTTO、系统任务和 PLC 实例一起改，只改其中一处编译会被拒绝'
    return r


# ------------------------------------------------------------------ IO
@c.tool('io_add', '手动添加 IO：kind="ethercat_master" 在 TIID 下加 EtherCAT 主站；kind="box" 在主站或耦合器下加端子/驱动器（product 为型号，如 EK1100-0000-0017、EL1008-0000-0017）。',
        ('kind', 'name'), params={'kind': c.S('ethercat_master 或 box', enum=('ethercat_master', 'box')), 'name': NAME,
                                  'parent': PATH, 'product': c.S('box 的型号：EL7211、EL7211-latest 或带版本的 EL7211-0000-0025；也可写 V2_P1C2B3052_R190000。按型号会自动换用手册里的各种写法，不换版本', 80),
                                  'adapter': c.S('ethercat_master：绑定哪块网卡（io_adapter 列出的说明、连接名或 GUID）；不给时激活前还要用 io_adapter 绑定', 200),
                                  'subtype': c.I('覆盖默认子类型（主站 111，端子一般 9099，EL67xx、EL60xx 等通讯端子会自动用自己的类型）', 0, 100000), 'before': BEFORE},
        group='automation', readonly=False)
def io_add(kind, name, parent=None, product=None, subtype=None, before=None, adapter=None):
    if adapter and kind != 'ethercat_master':
        raise c.ToolError('INVALID_ARGS', 'adapter 只用于 ethercat_master')
    if kind == 'box':
        if not parent or not product:
            raise c.ToolError('INVALID_ARGS', 'box 需要 parent（主站或耦合器路径）和 product（型号）')
        tries = box_tries(product, subtype)
    _need_open()
    if kind == 'ethercat_master':
        from tools import ioscan
        card = ioscan.choose_adapter(adapter) if adapter else None
        r = _create({'parent': parent or 'TIID', 'name': name, 'subtype': subtype or 111, 'info': '', **at(before)})
        if card:
            r['adapter'] = ioscan.bind_adapter(r.get('path') or f'TIID^{name}', card)
        else:
            r['next'] = '主站还没有绑定网卡：io_adapter(action="set", path=…, adapter=…)，或接好从站后 io_scan。不绑定时激活会报 Failed to connect to network adapter'
    else:
        r = add_box({'parent': parent, 'name': name, **at(before)}, product, tries)
        got, r = r, {k: v for k, v in r.items() if k not in ('used', 'refused')}
        r['product'] = got['used']['info']
        if got.get('refused'):
            r['tried_before'] = [x['info'] for x in got['refused']]
    return _modified(placed(r))


# Terminals whose box is not of the general type 9099 (table in the Automation Interface manual, "Creating and handling EtherCAT devices").
BOX_TYPES = {'EP6002': 9101, 'EL6001': 9101, 'EL6002': 9101, 'EP6001-0002': 9101, 'EP6002-0002': 9101, 'EL6021': 9103, 'EL6022': 9103, 'EL6021-0021': 9103, 'BK1120': 9081, 'ILXB11': 9086,
             'EL6731': 9093, 'EL6751': 9094, 'EL6752': 9095, 'EL6731-0010': 9096, 'EL6751-0010': 9097, 'EL6752-0010': 9098, 'EL6601': 9100, 'EL6720': 9104, 'EL6631': 9106, 'EL6631-0010': 9107,
             'EL6632': 9108, 'EL6652-0010': 9109, 'EL6652': 9110}


def _type_and_revision(product):
    """EL7211-0010-0025 -> ('EL7211-0010', 25); EL7211 and EL7211-latest -> ('EL7211', None). Names of other makers stay whole."""
    p = re.sub(r'(?i)-latest$', '', product.strip())
    m = re.fullmatch(r'(?i)([A-Z]{2,3}\d{3,4}[A-Z]?)(?:-(\d{4}))?(?:-(\d{4}))?', p)
    if not m:
        return p, None
    return m[1] + ('-' + m[2] if m[2] and m[2] != '0000' else ''), int(m[3]) if m[3] else None


def box_tries(product, subtype=None):
    """Every documented way to name this device, the likeliest first: XAE takes the text form only for revisions it knows,
    and the form with vendor, product code and revision (V…_P…_R…) for each device whose description is on this computer."""
    from tools import system
    typ, rev = _type_and_revision(product)
    subs = [subtype] if subtype else list(dict.fromkeys([BOX_TYPES.get(typ.upper(), 9099), 9099]))
    try:
        rows = [d for d in system.io_catalog(typ, limit=500)['devices'] if d['type'].lower() == typ.lower()]
    except c.ToolError:
        rows = []                                           # no descriptions here: XAE decides alone
    if product.lower().endswith('-latest'):
        first = [newest(product)]
    else:
        first = [product.strip()]
    codes, texts, long = [], [], len(typ.split('-')) > 1
    for d in rows:
        for x in reversed(d['revisions']):
            n = int(x.lower().replace('#x', ''), 16)
            codes.append((rev is None or n >> 16 == rev, f'V{d["vendor_id"]:X}_P{_num(d["product"]):08X}_R{n:X}' if d.get('vendor_id') else None))
            texts.append((rev is None or n >> 16 == rev, f'{typ}-{n >> 16:04d}' if long else f'{typ}-{n & 0xFFFF:04d}-{n >> 16:04d}'))
    beckhoff = bool(re.fullmatch(r'(?i)[A-Z]{2,3}\d{3,4}[A-Z]?(-\d{4})?', typ))
    same = [t for ok, t in codes if ok and t]
    # Never another revision than the one asked for: PDOs can differ.
    names = [*same[:1], *first] if rows and not beckhoff else [*first, *([typ] if rev is None else []), *[t for ok, t in texts if ok][:4], *same[:4]]
    return [{'subtype': s, 'info': n} for s in subs for n in dict.fromkeys(names)][:16]


def _num(x):
    return int(x.lower().replace('#x', ''), 16)


def add_box(args, product, tries=None):
    try:
        return _create({**args, 'tries': tries or box_tries(product)})
    except c.ToolError as e:
        if e.code != 'TYPE_UNKNOWN':
            raise
        from tools import system
        typ, rev = _type_and_revision(product)
        try:
            rows = [d for d in system.io_catalog(typ, limit=500)['devices'] if d['type'].lower() == typ.lower()]
            have = [f'{n >> 16:04d}' for d in rows for n in map(_num, d['revisions'])]
            why = f'本机的设备描述里没有 {typ}' if not rows else f'本机的 {typ} 没有版本 {rev:04d}，有：{"、".join(have)}' if rev is not None and f'{rev:04d}' not in have else f'描述文件里有 {typ}（{rows[0]["file"]}），但 XAE 没有收下'
        except c.ToolError:
            why = '本机没有读到设备描述文件夹'
        e.hint = why + '。处理：① 设备描述（ESI）放进 TwinCAT\\3.1\\Config\\Io\\EtherCAT 后，在 XAE 菜单 TwinCAT → EtherCAT Devices → Reload Device Descriptions；② parent 要是主站、耦合器或它前面的端子；③ 有别的工程用过这个设备时，在那里 xae_export_item 导出 .xti，再 xae_import_item 导入，不经过型号'
        raise


def newest(product):
    """EL1008-latest -> the newest revision in this computer's device descriptions, e.g. EL1008-0000-0017. Other texts stay as they are."""
    if not product.lower().endswith('-latest'):
        return product
    from tools import system
    base = product[:-7]
    parts = base.split('-')
    typ = parts[0] if len(parts) == 1 or parts[1] == '0000' else '-'.join(parts[:2])
    rows = [d for d in system.io_catalog(typ, limit=500)['devices'] if d['type'].lower() == typ.lower()]
    revs = sorted({int(x.lower().replace('#x', ''), 16) for d in rows for x in d['revisions']})
    if not revs:
        raise c.ToolError('OBJECT_NOT_FOUND', f'本机的设备描述中没有 {typ}', '用 io_catalog 查看型号；第三方设备的 ESI 文件向厂商取得')
    if len({d['product'] for d in rows}) > 1:
        raise c.ToolError('AMBIGUOUS', f'{typ} 对应多个产品号', '写出完整版本', candidates=rows[:10])
    return f'{typ if "-" in typ else typ + f"-{revs[-1] & 0xFFFF:04d}"}-{revs[-1] >> 16:04d}'


# ------------------------------------------------------------------ PLCopen
def _plc_project(plc):
    st = BRIDGE.call('status', timeout=T_SHORT)
    plcs = st.get('plcs') or []
    if not plcs:
        raise c.ToolError('NOT_A_PROJECT', '工程中没有 PLC')
    p = next((x for x in plcs if x.get('name', '').lower() == (plc or '').lower()), None) if plc else (plcs[0] if len(plcs) == 1 else None)
    if not p:
        raise c.ToolError('AMBIGUOUS' if not plc else 'OBJECT_NOT_FOUND', '请指定 PLC', candidates=[x.get('name') for x in plcs])
    if not p.get('project_path'):
        raise c.ToolError('OBJECT_NOT_FOUND', f'在工程树中没有找到 PLC {p.get("name")} 的程序节点（“… Project”）',
                          f'PLC 工程可能没有加载成功：看 xae_errors，或在 XAE 中展开 {p.get("name")}；用 xae_tree(path="{p.get("path")}", depth=2) 核对', plc=p)
    return p


@c.tool('plc_export_plcopen', '把 PLC 对象导出为 PLCopen XML（放在当前工作副本的 _export 文件夹），用于交换或备份。selection 用分号分隔，如 "POUs.MAIN;DUTs.ST_Data"，空表示全部。',
        ('file_name',), params={'file_name': c.S('文件名（不含路径）', 60, pattern=r'[A-Za-z0-9_\-]+'),
                                'selection': c.S('选择，如 POUs.MAIN', 2000, min_len=0), 'plc': c.S('PLC 名称', 63), 'save_to': SAVE_TO},
        group='automation', readonly=False)
def plcopen_export(file_name, selection='', plc=None, save_to=None):
    _need_open()
    goal = outside.prepare(save_to, file_name + '.xml')
    p = _plc_project(plc)
    sln_dir = fs.resolve(c.STATE['solution'])[1].parent
    out = sln_dir / '_export' / (file_name + '.xml')
    out.parent.mkdir(exist_ok=True)
    BRIDGE.call('plcopen_export', {'project_path': p['project_path'], 'file': str(out), 'selection': selection}, timeout=T_EDIT)
    return dict({'file': fs.rel_of(out), 'exists': out.is_file()}, **outside.deliver(out, goal))


CONFLICT = {'replace': 1, 'rename': 2, 'skip': 3}      # PLCIMPORTOPTIONS of TCatSysManagerLib; 0 is none


def _plcproj_of(name):
    """The .plcproj file of a PLC of the open solution."""
    from tools.projects import find_plcproj
    try:
        return find_plcproj(c.STATE['solution'])
    except c.ToolError as e:
        hit = [x for x in e.extra.get('candidates') or [] if re.split(r'[\\/]', x)[-1].rsplit('.', 1)[0].lower() == name.lower()]
        if e.code == 'AMBIGUOUS' and len(hit) == 1:
            return hit[0]
        raise


def _plcopen_names(path):
    root = tcobj.tree(fs.decode(path.read_bytes())[0])
    return list(dict.fromkeys(e.get('name') for e in root.iter() if tcobj.local(e.tag) in ('pou', 'dataType', 'globalVars') and e.get('name')))


@c.tool('plc_import_plcopen', '把工作区中的 PLCopen XML 文件导入当前 PLC 工程。文件中的对象已存在时按 on_conflict 处理：stop 不导入并列出同名对象，replace 覆盖，rename 改名，skip 跳过；返回同名对象清单。可用 workspace_undo 撤销。', ('file',),
        params={'file': c.S('workspace/ 下的 .xml'), 'plc': c.S('PLC 名称', 63), 'on_conflict': c.S('同名对象怎么办；不给时由 XAE 自己决定', enum=('stop', 'replace', 'rename', 'skip')),
                'selection': c.S('只导入这些对象，分号分隔，如 "POUs.MAIN;DUTs.ST_Data"', 2000), 'keep_folders': c.B('按文件中的文件夹结构导入，默认 false')}, group='automation', readonly=False)
def plcopen_import(file, plc=None, on_conflict=None, selection='', keep_folders=False):
    _need_open()
    area, path, rel = fs.resolve(file, kinds={'.xml'})
    if area != 'workspace':
        raise c.ToolError('READ_ONLY', '只导入工作区中的文件')
    p = _plc_project(plc)
    same = []
    names = _plcopen_names(path)
    if names:
        from tools.projects import project_objects
        try:
            have = {(o.get('name') or '').upper() for _, o in project_objects(_plcproj_of(p['name']))[2]}
            same = [n for n in names if n.upper() in have]
        except c.ToolError:
            same = None
    if on_conflict == 'stop':
        if same is None:
            raise c.ToolError('AMBIGUOUS', '无法读取该 PLC 的对象清单，不能判断是否同名，没有导入', '用 on_conflict="skip" 或 "rename"')
        if same:
            raise c.ToolError('OBJECT_EXISTS', f'{len(same)} 个对象已存在，没有导入：' + '、'.join(same[:20]), '用 on_conflict="replace"（覆盖）、"rename" 或 "skip"', conflicts=same)
    _keep()
    r = BRIDGE.call('plcopen_import', {'project_path': p['project_path'], 'file': str(path), 'options': CONFLICT.get(on_conflict, 0), 'selection': selection,
                                       'folders': bool(keep_folders)}, timeout=T_EDIT)
    r.update(objects_in_file=names[:200], conflicts=same, on_conflict=on_conflict or 'xae')
    return _modified(r)


@c.tool('xae_helpers', '诊断：TwinCAT 互操作库是否找到、各类型化辅助是否可用（链接、引导项目、PLCopen 依赖它们）。', group='automation')
def helpers():
    return BRIDGE.call('helpers', timeout=T_OPEN)


# ------------------------------------------------------------------ PLC project services
def _export_dir():
    if not c.STATE.get('solution'):
        raise c.ToolError('NO_SOLUTION', '还没有打开方案', '先 xae_open')
    d = fs.resolve(c.STATE['solution'])[1].parent / '_export'
    d.mkdir(exist_ok=True)
    return d


FNAME = c.S('文件名（不含路径和扩展名）', 60, pattern=r'[A-Za-z0-9_\-]+')


@c.tool('plc_check_all', '在 XAE 中对 PLC 工程执行“检查全部对象”（比编译更全面，也检查未被调用的对象），返回错误列表。',
        params={'plc': c.S('PLC 名称', 63), 'max_items': c.I('默认 100', 1, 500)}, group='automation', readonly=False)
def check_all(plc=None, max_items=100):
    _need_open()
    p = _plc_project(plc)
    r = BRIDGE.call('check_all', {'project_path': p['project_path'], 'max': max_items}, timeout=automation.T_BUILD)
    automation.add_output_errors(r)
    r['success'] = (r.get('counts') or {}).get('error', 0) == 0 and r.get('list_readable') is not False
    if r.get('list_readable') is False:
        r['note'] = '没有读到错误列表，不能当作 0 错误'
    r['output'] = (r.get('output') or '')[-1500:]
    return r


@c.tool('plc_static_analysis', '运行 PLC 静态分析（编码规范、命名、复杂度等，需要 TE1200 许可证），结果进入错误列表。',
        params={'plc': c.S('PLC 名称', 63), 'max_items': c.I('默认 200', 1, 500)}, group='automation', readonly=False)
def static_analysis(plc=None, max_items=200):
    _need_open()
    p = _plc_project(plc)
    return BRIDGE.call('static_analysis', {'project_path': p['project_path'], 'max': max_items}, timeout=automation.T_BUILD)


@c.tool('plc_save_library', '把 PLC 工程另存为库（.library 或 .compiled-library，放在工作副本 _export 中）。库必须有标题、版本和公司：工程里没有时用这里给的，都没有就用 PLC 名称、0.1.0.0 和“-”，并写进工程。install=true 时同时安装到离线机的库仓库（会改变本机库仓库，离线机弹窗确认）。',
        ('file_name',), params={'file_name': FNAME, 'install': c.B('同时安装到库仓库，默认 false'), 'plc': c.S('PLC 名称', 63),
                                'compiled': c.B('存为编译库 .compiled-library（看不到源码），默认 false 存 .library'), 'save_to': SAVE_TO,
                                'title': c.S('库标题', 120), 'version': c.S('库版本，如 1.0.0.0', 40, pattern=r'\d+(\.\d+){1,3}'), 'company': c.S('公司', 120)},
        group='automation', readonly=False)
def save_library(file_name, install=False, plc=None, compiled=False, save_to=None, title=None, version=None, company=None):
    _need_open()
    filled = _library_info(_plc_project(plc)['name'], title, version, company)
    if filled:
        _need_open()
    name = file_name + ('.compiled-library' if compiled else '.library')
    goal = outside.prepare(save_to, name)
    p = _plc_project(plc)
    out = _export_dir() / name
    if install:
        c.confirm('安装 PLC 库', f'将把 {p["name"]} 另存为库并安装到本机的库仓库：\n{out.name}\n同名同版本的库会被覆盖。')
    BRIDGE.call('save_library', {'project_path': p['project_path'], 'file': str(out), 'install': bool(install)}, timeout=automation.T_BUILD)
    if compiled and not out.exists():
        raise c.ToolError('UNSUPPORTED', 'XAE 没有生成 .compiled-library', '请用户在 XAE 中右键 PLC 工程 → Save as library，保存类型选 Compiled library')
    return dict({'file': fs.rel_of(out) if out.exists() else str(out), 'exists': out.exists(), 'installed': bool(install), **({'project_info_written': filled} if filled else {})}, **outside.deliver(out, goal))


def _library_info(name, title, version, company):
    """XAE refuses a library without title, version and company ("'Title' not specified"). What is missing is written to the .plcproj."""
    from tools import system
    rel = _plcproj_of(name)
    text, _, info = fs.load(rel, meta=True)
    want = {}
    for key, tag, given, default in (('title', 'Title', title, name), ('version', 'ProjectVersion', version, '0.1.0.0'), ('company', 'Company', company, '-')):
        now = (re.search(rf'<{tag}>([^<]*)</{tag}>', text) or [0, ''])[1].strip()
        if given and given != now or not now:
            want[key] = given or default
    if want:
        fs.save(rel, system.with_properties(text, want), info)
        c.touched()
    return want


@c.tool('tc_save_archive', '把 TwinCAT 工程（含其中的 PLC、IO、轴）保存为归档 .tszip，放在工作副本 _export 中。不含方案里的 HMI、Scope 等其它工程；要全部带走用 workspace_export。',
        ('file_name',), params={'file_name': FNAME, 'save_to': SAVE_TO}, group='automation', readonly=False)
def save_archive(file_name, save_to=None):
    _need_open()
    goal = outside.prepare(save_to, file_name + '.tszip')
    out = _export_dir() / (file_name + '.tszip')
    BRIDGE.call('save_archive', {'file': str(out)}, timeout=automation.T_BUILD)
    return dict({'file': fs.rel_of(out) if out.exists() else str(out), 'exists': out.exists()}, **outside.deliver(out, goal))


@c.tool('xae_export_item', '把工程树中的一个节点导出为模板文件：IO 设备、端子、NC 轴导出为 .xti；PLC 导出为 .tpzip。文件放在工作副本 _export 中，可用 xae_import_item 在其它工程中复用。',
        ('path', 'file_name'), params={'path': PATH, 'file_name': FNAME, 'save_to': SAVE_TO}, group='automation', readonly=False)
def export_item(path, file_name, save_to=None):
    _need_open()
    ext = '.tpzip' if path.upper().startswith('TIPC^') and path.count('^') == 1 else '.xti'
    goal = outside.prepare(save_to, file_name + ext)
    out = _export_dir() / (file_name + ext)
    BRIDGE.call('export_child', {'path': path, 'file': str(out)}, timeout=T_EDIT)
    return dict({'file': fs.rel_of(out) if out.exists() else str(out), 'exists': out.exists(), 'item': path}, **outside.deliver(out, goal))


@c.tool('xae_import_item', '把模板文件导入到工程树：.xti（IO 设备、端子、轴）导入到 parent 下；.tpzip / .plcproj（PLC 工程）导入到 TIPC。文件必须在工作区中。.xti 里带的变量链接指向原来的工程，导入时默认去掉（否则编译会失败），并列出来，之后用 xae_link 重新链接。',
        ('parent', 'file'), params={'parent': PATH, 'file': c.S('workspace/ 下的 .xti / .tpzip / .plcproj'), 'name': NAME, 'keep_links': c.B('保留 .xti 里的链接，只用于导回同一个工程，默认 false')},
        group='automation', readonly=False)
def import_item(parent, file, name='', keep_links=False):
    _need_open()
    area, path, rel = fs.resolve(file, kinds={'.xti', '.tpzip', '.plcproj'})
    if area != 'workspace':
        raise c.ToolError('READ_ONLY', '只导入工作区中的文件', '先 project_checkout 或把文件放进工作副本')
    if path.suffix.lower() in ('.tpzip', '.plcproj') and not name:
        raise c.ToolError('INVALID_ARGS', '导入 PLC 工程需要 name')
    _keep()
    dropped, use = [], path
    if path.suffix.lower() == '.xti' and not keep_links:
        text, _, info = fs.load(rel, meta=True)
        plain, dropped = without_links(text)
        if dropped is not None and plain != text:
            use = _export_dir() / f'_import_{uuid.uuid4().hex[:8]}.xti'
            use.write_bytes((b'\xef\xbb\xbf' if info.get('bom') else b'') + plain.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-8'))
    try:
        r = BRIDGE.call('import_child', {'parent': parent, 'file': str(use), 'name': name or path.stem if use != path else name or ''}, timeout=T_OPEN)
    finally:
        if use != path:
            use.unlink(missing_ok=True)
    r['imported'] = rel
    if dropped:
        r['links_not_imported'] = dropped[:100]
        r['next'] = '这些链接指向原来的工程，没有导入；需要时用 xae_link 或 xae_batch 重新链接'
    return _modified(r)


def without_links(text):
    """(text of an .xti without its <Mappings>, the links that were in it)"""
    rows = []

    def drop(m):
        for o in re.finditer(r'<OwnerA\b[^>]*Name="([^"]*)"[^>]*>(.*?)</OwnerA>', m[0], re.S):
            for b in re.finditer(r'<OwnerB\b[^>]*Name="([^"]*)"[^>]*>(.*?)</OwnerB>', o[2], re.S):
                rows.extend({'a': f'{o[1]}^{x}', 'b': f'{b[1]}^{y}'} for x, y in re.findall(r'<Link\b[^>]*VarA="([^"]*)"[^>]*VarB="([^"]*)"', b[2]))
        return ''
    return re.sub(r'[ \t]*<Mappings\b(?:[^>]*/>|.*?</Mappings>)[ \t]*\r?\n?', drop, text, flags=re.S), rows


def _lib_rows(refs):
    rows = []
    for line in BRIDGE.call('scan_libraries', {'refs_path': refs}, timeout=T_EDIT).get('text', '').splitlines():
        parts = line.split('|')
        if parts and parts[0]:
            rows.append({'name': parts[0], 'version': parts[1] if len(parts) > 1 else None, 'vendor': parts[2] if len(parts) > 2 else None})
    return rows


@c.tool('plc_library_install', '把一个 PLC 库文件（.library / .compiled-library）安装到离线机的库仓库，之后才能引用。会改变本机的库仓库，离线机弹窗确认；默认不覆盖已有的同版本库。不能卸载库，也不改变仓库设置。',
        ('file',), params={'file': c.S('workspace/… 或 @目录/… 中的库文件', 400), 'repository': c.S('库仓库名称，默认第一个（通常是 System）；用 plc_libraries_installed 查看', 80),
                           'overwrite': c.B('覆盖同名同版本的库，默认 false'), 'plc': c.S('PLC 名称', 63)}, group='automation', readonly=False)
def library_install(file, repository=None, overwrite=False, plc=None):
    _, path, rel = fs.resolve(file.replace('\\', '/'), kinds={'.library', '.compiled-library', '.compiled-library-ge33'})
    _need_open()
    refs = _plc_project(plc)['project_path'] + '^References'
    repos = BRIDGE.call('repositories', {'refs_path': refs}, timeout=T_EDIT)['repositories']
    hit = next((x for x in repos if not repository or x['name'].lower() == repository.lower()), None)
    if not hit:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有这个库仓库：' + (repository or ''), '', candidates=[x['name'] for x in repos])
    before = {tuple(x.values()) for x in _lib_rows(refs)}
    c.confirm('安装 PLC 库', f'将把库文件安装到本机的库仓库【{hit["name"]}】：\n{rel}\n' + ('同名同版本的库会被覆盖。' if overwrite else '已有同名同版本的库时不会覆盖。'))
    BRIDGE.call('library_install', {'refs_path': refs, 'repository': hit['name'], 'file': str(path), 'overwrite': bool(overwrite)}, timeout=automation.T_BUILD)
    new = [x for x in _lib_rows(refs) if tuple(x.values()) not in before]
    return {'file': rel, 'repository': hit['name'], 'installed': new, 'verified': bool(new),
            'note': None if new else '仓库清单中没有出现新的库：可能原来就有同名同版本的库' + ('，已覆盖' if overwrite else ''),
            'next': 'plc_library(action="add", name=…) 添加引用后编译'}


def _installed(rows, repos, source, filter, limit):
    f = (filter or '').lower()
    sel = [r for r in rows if not f or f in (r.get('name') or '').lower()]
    return {'total': len(rows), 'matched': len(sel), 'libraries': sel[:limit], 'repositories': repos, 'source': source}


@c.tool('plc_libraries_installed', '列出离线机库仓库中已安装的 PLC 库（名称、版本、厂商）和库仓库的位置，添加库引用前确认库存在。直接读库文件夹，不需要打开工程；读不到时才通过 XAE 查。',
        params={'filter': c.S('按名称过滤，如 MC2', 60), 'plc': c.S('PLC 名称', 63), 'limit': c.I('默认 300', 1, 3000)},
        group='automation')
def libraries_installed(filter='', plc=None, limit=300):
    disk = plclibs.installed()
    if disk is not None:                     # the repository folders say the same and need neither XAE nor an open project
        return _installed([{k: r[k] for k in ('name', 'version', 'vendor')} for r in disk], [{'folder': str(r)} for r in plclibs.repositories()], '库文件夹', filter, limit)
    _need_open()
    p = _plc_project(plc)
    refs = p['project_path'] + '^References'
    rows = _lib_rows(refs)
    try:
        repos = BRIDGE.call('repositories', {'refs_path': refs}, timeout=T_EDIT)['repositories']
    except c.ToolError as e:
        repos = {'problem': e.error}
    return _installed(rows, repos, 'XAE', filter, limit)


@c.tool('plc_task_assign', '把 PLC 工程中的任务引用（如 PlcTask）绑定到某个实时任务（TIRT^任务名）；不给 task 时只读取现在绑定的任务。新建任务用 tc_task_set(create=true)。',
        params={'task': c.S('实时任务名，如 PlcTask 或 FastTask；不给时只读取', 80), 'task_ref': c.S('PLC 中的任务引用名，默认 PlcTask', 80),
                           'plc': c.S('PLC 名称', 63)}, group='automation', readonly=False)
def task_assign(task=None, task_ref='PlcTask', plc=None):
    _need_open()
    p = _plc_project(plc)
    if not task:
        now = BRIDGE.call('task_linked', {'ref_path': p['project_path'] + '^' + task_ref}, timeout=T_EDIT)['task']
        return {'task_ref': p['project_path'] + '^' + task_ref, 'task': now or None}
    r = BRIDGE.call('task_assign', {'ref_path': p['project_path'] + '^' + task_ref, 'task_path': 'TIRT^' + task}, timeout=T_EDIT)
    return _modified(r)


# ------------------------------------------------------------------ target platform
PLATFORMS = {'x86': 'TwinCAT RT (x86)', 'x64': 'TwinCAT RT (x64)'}


@c.tool('tc_project_options', '工程的目标平台：不给参数时读取；platform 设为 x86（32 位运行时）或 x64（64 位运行时）。只改工程，不接触目标机；改后上次编译作废，需要重新编译。平台要和目标机的 Windows 与 TwinCAT 运行时一致。'
        '给 path 时查看或设置这个节点（IO 设备、轴、PLC 等）是否单独存成一个文件，便于版本比较和合并；TwinSAFE 不能改。',
        params={'platform': c.S('x86 或 x64', enum=tuple(PLATFORMS)), 'path': PATH, 'own_file': c.B('给 path 时：true 单独存文件，false 存回工程文件；不给时只读取')}, group='automation', readonly=False)
def project_options(platform=None, path=None, own_file=None):
    if path and platform or own_file is not None and not path:
        raise c.ToolError('INVALID_ARGS', 'platform 和 path 分开用；own_file 需要 path')
    _need_open()
    if path:
        if own_file is None:
            return BRIDGE.call('own_file', {'path': path}, timeout=T_EDIT)
        offline.check_safety('own_file', {'path': path})
        _keep()
        r = BRIDGE.call('own_file', {'path': path, 'set': bool(own_file)}, timeout=T_EDIT)
        if r['own_file'] != own_file:
            raise c.ToolError('NOT_APPLIED', 'XAE 没有接受这个设置：' + path, '这类节点可能不能单独存文件（通常可以的是 IO 设备、NC 任务和轴、PLC）')
        return _modified(r)
    short = lambda t: next((k for k, v in PLATFORMS.items() if v == t), None)
    if platform is None:
        t = BRIDGE.call('platform_get', timeout=T_EDIT)['platform']
        return {'platform': short(t), 'platform_id': t}
    want = PLATFORMS[platform]
    r = BRIDGE.call('platform_set', {'platform': want}, timeout=T_EDIT)
    if r['platform'] != want:
        raise c.ToolError('NOT_APPLIED', f'设置后读回的平台是 {r["platform"]}', '在 XAE 工具栏中查看可用的平台')
    out = {'platform': platform, 'platform_id': want, 'previous': short(r['old']) or r['old'], 'changed': r['old'] != want}
    if not out['changed']:
        return out
    out['next'] = 'xae_build(clean=true) 重新编译'
    return _modified(out)


# ------------------------------------------------------------------ real-time and routes
CPU = c.O({'id': c.I('核心号', 0, 255), 'load_limit': c.I('负载上限 %', 10, 100), 'base_time': c.I('基准时间（与 XML 相同单位，读出值为参考）', 1, 10000000),
           'latency_warning': c.I('延迟报警（与 XML 相同单位）', 1, 10000000)}, ('id',))


@c.tool('tc_realtime', '实时核心配置：action="get" 读取（在线时含目标机 CPU 信息）；action="set" 修改工程中的核心数、隔离核心、亲和掩码、各核心负载上限/基准时间。apply_to_target=true 时写入目标机并可能要求重启（属于运行控制，需要 CONTROL 并在离线机确认）。',
        ('action',), params={'action': c.S('get 或 set', enum=('get', 'set')), 'max_cpus': c.I('目标机核心总数', 1, 256),
                             'isolated_cpus': c.I('隔离给实时的核心数', 0, 256), 'affinity': c.S('实时核心掩码，如 #x000000000000000f', 20, pattern=r'#x[0-9A-Fa-f]{1,16}'),
                             'cpus': c.A(CPU, '各核心参数', 64), 'apply_to_target': c.B('写入目标机，默认 false')},
        group='automation', readonly=False)
def realtime(action, max_cpus=None, isolated_cpus=None, affinity=None, cpus=None, apply_to_target=False):
    _need_open()
    if action == 'get':
        root = tcobj.tree(BRIDGE.call('xml', {'path': 'TIRS', 'max': 500000}, timeout=T_EDIT)['xml'])
        rt = next((e for e in root.iter() if tcobj.local(e.tag) == 'RTimeSetDef'), None)
        if rt is None:
            return {'raw': ET.tostring(root, encoding='unicode')[:4000]}
        mc = rt.find('MaxCPUs')
        out = {'max_cpus': mc.text if mc is not None else None, 'isolated_cpus': mc.get('NonWindowsCPUs') if mc is not None else None,
               'affinity': rt.findtext('Affinity'),
               'cpus': [{'id': cp.get('id'), **{tcobj.local(x.tag): x.text for x in cp}} for cp in rt.iter() if tcobj.local(cp.tag) == 'CPU']}
        tci = next((e for e in rt.iter() if tcobj.local(e.tag) == 'TargetCPUInfo'), None)
        if tci is not None:
            out['target'] = {tcobj.local(x.tag): x.text for x in tci}
        return out
    if max_cpus is None and affinity is None and not cpus:
        raise c.ToolError('INVALID_ARGS', 'set 至少给 max_cpus、affinity 或 cpus 之一')
    parts = ['<TreeItem><RTimeSetDef>']
    if max_cpus is not None:
        attr = f' NonWindowsCPUs="{isolated_cpus}"' if isolated_cpus is not None else ''
        parts.append(f'<MaxCPUs{attr}>{max_cpus}</MaxCPUs>')
    if affinity:
        parts.append(f'<Affinity>{affinity}</Affinity>')
    if cpus:
        parts.append('<CPUs>')
        for cp in cpus:
            parts.append(f'<CPU id="{cp["id"]}">' + ''.join(f'<{tag}>{cp[k]}</{tag}>' for k, tag in
                         (('load_limit', 'LoadLimit'), ('base_time', 'BaseTime'), ('latency_warning', 'LatencyWarning')) if k in cp) + '</CPU>')
        parts.append('</CPUs>')
    if apply_to_target:
        if not c.CONTROL:
            raise c.ToolError('TOOL_LOCKED', '写入目标机属于运行控制，服务未开启 CONTROL', '只改工程设置（apply_to_target=false），或在离线机以 CONTROL 启动服务')
        c.confirm('实时核心配置', '将把实时核心配置写入本机 TwinCAT，可能要求重启 Windows 才能生效。\n' + ''.join(parts)[:600])
        parts.append('<Methods><SetOnTarget>true</SetOnTarget><RequestReboot>true</RequestReboot></Methods>')
    parts.append('</RTimeSetDef></TreeItem>')
    xml = ''.join(parts)
    BRIDGE.call('consume', {'path': 'TIRS', 'xml': xml}, timeout=T_EDIT)
    r = _modified({'sent_xml': xml, 'applied_to_target': bool(apply_to_target)})
    r['now'] = realtime('get')
    return r


@c.tool('tc_routes', 'ADS 路由：action="list" 列出本机静态路由（StaticRoutes.xml）；action="search" 广播搜索网络中的 TwinCAT 设备（search 可指定主机名或 IP），等到有回答或最多 wait_s 秒。添加远程路由需要远程机器密码，请用户在 XAE 中自己操作。',
        ('action',), params={'action': c.S('list 或 search', enum=('list', 'search')), 'search': c.S('主机名或 IP（可选）', 80, pattern=r'[A-Za-z0-9.\-_]+'),
                             'wait_s': c.I('search 最多等几秒，默认 5', 1, 30)},
        group='automation')
def routes(action, search=None, wait_s=5):
    if action == 'list':
        out = []
        for base in (os.environ.get('SystemDrive', 'C:') + os.sep + os.path.join('TwinCAT', '3.1', 'Target'),):
            f = Path(base) / 'StaticRoutes.xml'
            if f.is_file():
                try:
                    root = tcobj.tree(f.read_text(encoding='utf-8-sig', errors='replace'))
                except c.ToolError:
                    continue
                for r in root.iter():
                    if tcobj.local(r.tag) == 'Route':
                        out.append({k: (r.findtext(k) or '').strip() for k in ('Name', 'Address', 'NetId', 'Type') if r.find(k) is not None})
        return {'routes': out, 'file_found': bool(out) or (Path(os.environ.get('SystemDrive', 'C:') + '/TwinCAT/3.1/Target/StaticRoutes.xml').is_file())}
    _need_open()
    inner = f'<Search>{escape(search)}</Search>' if search else '<BroadcastSearch>true</BroadcastSearch>'
    BRIDGE.call('consume', {'path': 'TIRR', 'xml': f'<TreeItem><RoutePrj><TargetList>{inner}</TargetList></RoutePrj></TreeItem>'}, timeout=T_EDIT)
    # The answers come in one by one. Stop when a named device has answered, or when no new one came for a second.
    t0, found, last = time.time(), [], time.time()
    while True:
        root = tcobj.tree(BRIDGE.call('xml', {'path': 'TIRR', 'max': 500000}, timeout=T_EDIT)['xml'])
        rows = [{tcobj.local(x.tag): (x.text or '').strip() for x in t if len(x) == 0} for t in root.iter() if tcobj.local(t.tag) == 'Target']
        rows = [r for r in rows if r]
        if len(rows) > len(found):
            found, last = rows, time.time()
        if found and (search or time.time() - last >= 1) or time.time() - t0 >= wait_s:
            break
        time.sleep(0.25)
    out = {'found': found[:200], 'waited_s': round(time.time() - t0, 1)}
    if not found:
        out['note'] = '没有设备回答：确认网线、IP 网段和防火墙的 UDP 48899 端口（由用户检查，本服务不改防火墙）'
    return out
