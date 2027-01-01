"""L1: working copies in workspace/ — check out, create/modify/remove PLC objects.

Originals in projects/ are never modified. Every change only touches workspace/, or a project that the person has
released for changes in place (project_attach), and is recorded in output/audit.log. Removed files are moved to workspace/_trash/, not deleted.
"""
import os, re, json, shutil, time, hashlib
from pathlib import Path
import common as c
from lib import fs, st, tcobj, plclibs, plcproj, history, loadcheck
from tools.projects import find_plcproj
from tools.generate import make, VARS

SKIP_DIRS = {'.vs', '_boot', '_compileinfo', '.git', '.svn', '_trash'}
SKIP_EXT = {'.suo', '.user', '.bak', '.orig', '.~u'}
DEFAULT_FOLDER = {'PROGRAM': 'POUs', 'FUNCTION_BLOCK': 'POUs', 'FUNCTION': 'POUs', 'GVL': 'GVLs',
                  'STRUCT': 'DUTs', 'ENUM': 'DUTs', 'UNION': 'DUTs', 'ALIAS': 'DUTs', 'INTERFACE': 'ITFs', 'PARAMETER_LIST': 'GVLs'}
WS = c.S('工作区中的路径（以 workspace/ 开头）')


def touched(project=None):
    c.touched(project)


def need_ws(rel):
    if fs.split(rel)[0] != 'workspace':
        raise c.ToolError('READ_ONLY', 'projects/ 是只读副本：' + rel,
                          '先用 project_checkout 检出到工作区，再对 workspace/... 路径操作')


def _folder_ok(folder):
    parts = folder.replace('\\', '/').strip('/').split('/')
    if len(parts) > 4 or any(not re.fullmatch(r'[\w\- ]{1,40}', p) or p.strip() != p for p in parts):
        raise c.ToolError('INVALID_ARGS', '文件夹名不合法：' + folder, '使用字母数字下划线，最多 4 级，如 POUs/Axis')
    return '\\'.join(parts)


@c.tool('project_checkout', '把 projects/ 或外部工程目录（@名称/…）中的工程文件夹（或 .sln）复制到 workspace/ 形成可修改的工作副本。原件不会被修改（除非之后用 workspace_writeback 写回）。',
        ('source',), params={'source': c.S('如 DemoMachine、DemoMachine/DemoMachine.sln、@d/Line1/Line1.sln'),
                             'name': c.S('工作副本名称（可选，默认 源名_时间）', 60, pattern=r'[A-Za-z0-9_\-]+')},
        group='workspace', readonly=False)
def checkout(source, name=None):
    area, chunks = fs.split(source)
    if area == 'workspace':
        raise c.ToolError('INVALID_ARGS', '只能从 projects/ 或外部工程目录检出')
    _, p, rel = fs.resolve(source, kinds={'.sln'}, allow_dir=True)
    src = p if p.is_dir() else p.parent
    if src.resolve() == fs.base_of(area).resolve():
        raise c.ToolError('INVALID_ARGS', '请指定具体的工程文件夹，而不是根目录')
    lim = c.settings()['limits']
    total, files = 0, []
    for folder, dirs, names in os.walk(src):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not fs.linked(Path(folder) / d)]
        for n in names:
            f = Path(folder) / n
            if fs.linked(f) or f.suffix.lower() in SKIP_EXT:
                continue
            total += f.stat().st_size
            files.append(f)
            if len(files) > lim['checkout_max_files'] or total > lim['checkout_max_mib'] * 1048576:
                raise c.ToolError('FILE_TOO_LARGE', '工程过大，超出 checkout 限制',
                                  '只放需要的工程到 projects/，或调整 settings.json 的 limits')
    if not any(f.suffix.lower() == '.sln' for f in files):
        raise c.ToolError('NOT_A_PROJECT', '该文件夹中没有 .sln', '把整个 TwinCAT 解决方案文件夹放到 projects/ 下')
    dest_name = name or (re.sub(r'[^A-Za-z0-9_\-]', '_', src.name) + time.strftime('_%Y%m%d_%H%M%S'))
    dest = fs.AREAS['workspace'] / dest_name
    if dest.exists():
        raise c.ToolError('OBJECT_EXISTS', '工作副本已存在：workspace/' + dest_name, '换一个 name，或直接使用已有副本')
    fs.AREAS['workspace'].mkdir(exist_ok=True)
    for f in files:
        to = dest / f.relative_to(src)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, to)
    meta = {'source': fs.rel_of(src), 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'files': len(files)}
    (dest / '.tcmcp_checkout.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    slns = sorted(fs.rel_of(x) for x in dest.rglob('*.sln'))
    touched(dest_name)
    return {'workspace': 'workspace/' + dest_name, 'source': meta['source'], 'files': len(files),
            'bytes': total, 'solutions': slns, 'next': '用 plc_project_tree 查看结构；修改后用 xae_open + xae_build 编译验证'}


@c.tool('workspace_list', '列出 workspace/ 中的工作副本：来源、检出时间、解决方案文件。', group='workspace')
def ws_list():
    base = fs.AREAS['workspace']
    base.mkdir(exist_ok=True)
    out = []
    for d in sorted(base.iterdir()):
        if not d.is_dir() or d.name.startswith(('.', '_')) or fs.linked(d):
            continue
        if d.name in fs.links():
            continue
        meta = {}
        try:
            meta = json.loads((d / '.tcmcp_checkout.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
        out.append({'workspace': 'workspace/' + d.name, 'source': meta.get('source'), 'time': meta.get('time'),
                    'solutions': sorted(fs.rel_of(x) for x in d.rglob('*.sln') if not fs.linked(x))[:10]})
    for name, d in sorted(fs.links().items()):
        out.append({'workspace': 'workspace/' + name, 'in_place': str(d), 'time': fs.link_rows()[name].get('time'),
                    'solutions': [f'workspace/{name}/{x.name}' for x in sorted(d.glob('*.sln'))][:10] if d.is_dir() else [], **({} if d.is_dir() else {'missing': True})})
    return {'workspaces': out}


def _project_names(pp):
    text, _ = fs.load(pp)
    names = {}
    for comp in plcproj.info(text)['compiles']:
        stem = re.split(r'[\\/]', comp['include'])[-1].rsplit('.', 1)[0]
        names[stem.upper()] = comp['include']
    return text, names


@c.tool('plc_write_object', '在工作区 PLC 工程中新建（或 overwrite=true 时覆盖）POU/GVL/DUT/接口/参数列表：写入 .TcPOU 等文件并登记到 .plcproj。给 declaration 原文，或给 variables 自动生成声明。',
        ('project', 'kind', 'name'),
        params={'project': c.S('工作区中的 .plcproj（或 .sln/.tsproj），以 workspace/ 开头'),
                'kind': c.S('PROGRAM/FUNCTION_BLOCK/FUNCTION/GVL/STRUCT/ENUM/UNION/ALIAS/INTERFACE/PARAMETER_LIST（库参数列表）', enum=tuple(tcobj.KINDS)),
                'name': c.S('对象名', 63, pattern=r'[A-Za-z_][A-Za-z0-9_]*'),
                'declaration': c.S('完整声明文本', 60000), 'variables': VARS,
                'implementation': c.S('ST 实现', 60000, min_len=0),
                'folder': c.S('工程内文件夹，默认 POUs/GVLs/DUTs/ITFs', 160),
                'overwrite': c.B('已存在时覆盖声明和实现（保留对象 Id），默认 false'),
                'return_type': c.S('FUNCTION 返回类型', 60), 'extends': c.S('EXTENDS', 63),
                'implements': c.S('IMPLEMENTS，逗号分隔', 200), 'base_type': c.S('ENUM/ALIAS 基类型', 60)},
        group='workspace', readonly=False)
def write_object(project, kind, name, folder=None, overwrite=False, **kw):
    need_ws(project)
    kind = kind.upper()
    pp = find_plcproj(project)
    need_ws(pp)
    filename, declaration, xml = make(kind, name, **kw)
    text, names = _project_names(pp)
    if name.upper() in names:
        inc = names[name.upper()]
        rel = fs.join(pp, inc)
        if not overwrite:
            raise c.ToolError('OBJECT_EXISTS', f'工程中已有 {name}：{inc}',
                              '用 overwrite=true 覆盖，或用 plc_update_code 只改某一部分', file=rel)
        old, _, info = fs.load(rel, meta=True)
        was = tcobj.parse(old)
        if was['tag'] != tcobj.KINDS[kind][0] or was['tag'] == 'GVL' and bool(was.get('parameter_list')) != (kind == 'PARAMETER_LIST'):
            raise c.ToolError('INVALID_ARGS', f'已有对象 {name} 的类型与 kind={kind} 不同', '换个名字，或先 plc_remove_object')
        impl = kw.get('implementation') if tcobj.KINDS[kind][0] == 'POU' else None
        new = tcobj.set_code(old, declaration=declaration, implementation=impl)
        nrel, digest = fs.save(rel, new, info)
        touched()
        return {'file': nrel, 'sha256': digest, 'created': False, 'overwritten': True, 'plcproj_changed': False,
                'next': 'xae_open（如已打开则重新打开以加载修改）→ xae_build'}
    folder = _folder_ok(folder or DEFAULT_FOLDER[kind])
    include = folder + '\\' + filename
    rel = fs.join(pp, include)
    _, path, _ = fs.resolve(rel, must_exist=False)
    if path.exists():
        raise c.ToolError('OBJECT_EXISTS', '文件已存在但未登记在 plcproj：' + rel, '换名字，或手动检查该文件')
    nrel, digest = fs.save(rel, xml, {'encoding': 'utf-8', 'bom': True, 'newline': '\r\n'}, create=True)
    try:
        _, _, pinfo = fs.load(pp, meta=True)
        fs.save(pp, plcproj.add_compile(text, include, folder), pinfo)
    except Exception:
        os.unlink(path)
        raise
    touched()
    return {'file': nrel, 'sha256': digest, 'created': True, 'plcproj': pp, 'include': include,
            'next': 'xae_open（如已打开则重新打开以加载新文件）→ xae_build'}


@c.tool('plc_update_code', '修改工作区中已有 PLC 对象的声明和/或 ST 实现；member 指定方法/动作/属性，accessor 指定属性的 Get/Set。其余内容保持不变。',
        ('file',), params={'file': WS, 'declaration': c.S('新的完整声明', 60000),
                           'implementation': c.S('新的完整 ST 实现', 60000, min_len=0),
                           'member': c.S('方法/动作/属性名，可选', 63), 'accessor': c.S('Get 或 Set', enum=('Get', 'Set'))},
        group='workspace', readonly=False)
def update_code(file, declaration=None, implementation=None, member=None, accessor=None):
    need_ws(file)
    if declaration is None and implementation is None:
        raise c.ToolError('INVALID_ARGS', 'declaration 和 implementation 至少给一个')
    text, _, info = fs.load(file, meta=True)
    obj = tcobj.parse(text)
    kind = None
    if member:
        ch = next((x for x in obj['children'] if x['name'].lower() == member.lower()), None)
        if not ch:
            raise c.ToolError('OBJECT_NOT_FOUND', f'{obj["name"]} 中没有成员 {member}',
                              '可用：' + ', '.join(x['name'] for x in obj['children']) if obj['children'] else '用 plc_add_member 新建')
        kind = ch['kind']
        if declaration is not None and kind in ('ACTION', 'TRANSITION'):
            raise c.ToolError('INVALID_ARGS', kind + ' 没有声明区，只能改 implementation')
    elif declaration is not None:
        h = st.header(declaration)
        if obj['tag'] != 'GVL' and h.get('name') and h['name'].upper() != obj['name'].upper():
            raise c.ToolError('INVALID_ARGS', f'声明中的名称 {h["name"]} 与对象 {obj["name"]} 不一致，改名请新建对象')
    acc = accessor.capitalize() if accessor else None
    new = tcobj.set_code(text, declaration, implementation, kind, member, acc)
    nrel, digest = fs.save(file, new, info)
    touched()
    return {'file': nrel, 'sha256': digest, 'object': obj['name'], 'member': member,
            'next': 'xae_open 重新加载 → xae_build；用 project_diff 对比原件'}


@c.tool('plc_add_member', '给工作区中的功能块/程序/接口添加 METHOD、ACTION、PROPERTY 或 TRANSITION（SFC 用的转换条件）。属性：implementation 为 Get 实现，set_implementation 为 Set 实现，不给 Set 即只读；'
        '接口的属性用 accessors 说明有 get、set 或两者。',
        ('file', 'kind', 'name'), params={'file': WS, 'kind': c.S('METHOD / ACTION / PROPERTY / TRANSITION', enum=('METHOD', 'ACTION', 'PROPERTY', 'TRANSITION')),
                                          'name': c.S('成员名', 63, pattern=r'[A-Za-z_][A-Za-z0-9_]*'),
                                          'declaration': c.S('METHOD 默认 "METHOD 名 : BOOL"；PROPERTY 必须给，如 "PROPERTY P_Speed : LREAL"', 60000),
                                          'implementation': c.S('ST 实现（PROPERTY 为 Get；TRANSITION 为一个 BOOL 表达式，如 bStart AND NOT bError）', 60000, min_len=0),
                                          'set_implementation': c.S('PROPERTY 的 Set 实现', 60000, min_len=0),
                                          'accessors': c.S('接口的 PROPERTY：get（默认）、set 或 both', enum=('get', 'set', 'both'))},
        group='workspace', readonly=False)
def add_member(file, kind, name, declaration=None, implementation='', set_implementation=None, accessors=None):
    need_ws(file)
    kind = kind.upper()
    if not st.valid_ident(name):
        raise c.ToolError('INVALID_ARGS', '名称不合法：' + name)
    if kind in ('ACTION', 'TRANSITION') and declaration:
        raise c.ToolError('INVALID_ARGS', kind + ' 没有声明区')
    if set_implementation is not None and kind != 'PROPERTY':
        raise c.ToolError('INVALID_ARGS', 'set_implementation 只用于 PROPERTY')
    if kind == 'TRANSITION':
        code = st.clean(implementation or '').strip().rstrip(';').strip()
        if not code or ';' in code:
            raise c.ToolError('INVALID_ARGS', 'TRANSITION 的 implementation 应为一个 BOOL 表达式', '例如 "bStart AND NOT bError"')
        implementation = implementation.rstrip().rstrip(';')
    if kind in ('METHOD', 'PROPERTY'):
        if kind == 'METHOD':
            declaration = declaration or f'METHOD {name} : BOOL\nVAR_INPUT\nEND_VAR\n'
        elif not declaration:
            raise c.ToolError('INVALID_ARGS', 'PROPERTY 需要声明，如 "PROPERTY ' + name + ' : LREAL"')
        h = st.header(declaration)
        if h['kind'] != kind or (h.get('name') or '').upper() != name.upper():
            raise c.ToolError('INVALID_ARGS', f'声明第一行应为 "{kind} {name} : 类型"')
    text, _, info = fs.load(file, meta=True)
    itf = tcobj.parse(text)['tag'] == 'Itf'
    if itf and (implementation or set_implementation):
        raise c.ToolError('INVALID_ARGS', '接口成员没有实现', '实现写在实现该接口的功能块中；接口属性用 accessors 指定 get/set')
    if accessors and not (itf and kind == 'PROPERTY'):
        raise c.ToolError('INVALID_ARGS', 'accessors 只用于接口的 PROPERTY', '功能块的属性用 implementation 和 set_implementation')
    if kind == 'PROPERTY':
        body = ('' if accessors != 'set' else None, '' if accessors in ('set', 'both') else None) if itf else (implementation or '', set_implementation)
    else:
        body = implementation or ''
    new = tcobj.add_child(text, kind, name, declaration or '', body)
    nrel, digest = fs.save(file, new, info)
    touched()
    out = {'file': nrel, 'sha256': digest, 'added': f'{kind} {name}', 'next': '编译验证：xae_build 或 plc_change'}
    if kind == 'TRANSITION':
        out['note'] = '转换对象按动作对象的文件结构写入，还没有用真实 XAE 核对过：写完请编译一次，不符时用 workspace_undo'
    return out


LIB = c.S('库名，如 Tc2_MC2、Tc2_Utilities。remove 也接受工程里的完整写法，如 VisuSymbols,3.5.10.0,System', 160, pattern=r'[A-Za-z0-9_.\-]+(?:[A-Za-z0-9_.\- ]|, ?[A-Za-z0-9_.*])*')


@c.tool('plc_library', 'PLC 库引用：list 查看；add 添加（如运动控制 Tc2_MC2）；remove 移除。add/remove 只改工作区。库必须已安装在离线机的库仓库中，编译时才能解析。',
        ('project', 'action'), params={'project': c.S('.plcproj/.tsproj/.sln'), 'action': c.S('list/add/remove', enum=('list', 'add', 'remove')),
                                       'name': LIB, 'version': c.S('版本，默认 * 表示最新；remove 时用来区分同名的固定版本引用', 30, pattern=r'\*|[0-9.]+'),
                                       'vendor': c.S('厂商，默认 Beckhoff Automation GmbH', 80)},
        group='workspace', readonly=False)
def library(project, action, name=None, version='*', vendor='Beckhoff Automation GmbH'):
    pp = find_plcproj(project)
    text, _, info = fs.load(pp, meta=True)
    if action == 'list':
        rows = plclibs.installed()
        libs = [dict(l, **({'on_this_pc': plclibs.state(l, rows)} if rows is not None and l['kind'] != 'PlaceholderResolution' else {})) for l in plcproj.info(text)['libraries']]
        bad = [l['resolution'] or l['name'] for l in libs if l.get('on_this_pc') in ('missing', 'version_missing')]
        return {'plcproj': pp, 'libraries': libs, **({'not_installed': bad, 'next': '本机没有这些库或版本：安装，或改版本，或 remove；否则 XAE 可能打不开工程'} if bad else {}),
                **({'note': '没有找到本机的库文件夹，无法判断是否已安装'} if rows is None else {})}
    need_ws(pp)
    if not name:
        raise c.ToolError('INVALID_ARGS', 'add/remove 需要 name')
    if action == 'add' and ',' in name:
        raise c.ToolError('INVALID_ARGS', 'add 只写库名，版本和厂商用 version、vendor')
    new = plcproj.add_library(text, name, version, vendor) if action == 'add' else plcproj.remove_library(text, name, version)
    fs.save(pp, new, info)
    touched()
    return {'plcproj': pp, 'action': action, 'library': name, 'libraries': [l['name'] for l in plcproj.info(new)['libraries']],
            'next': '编译验证；库未安装时编译会报找不到库'}


def _ws_dir(name):
    if re.fullmatch(r'[^/\\@]+', name.strip()):            # only the name of the copy
        name = 'workspace/' + name.strip()
    area, chunks = fs.split(name)
    if area == 'workspace' and len(chunks) > 1:              # a file in it, such as the .sln
        chunks = chunks[:1]
    if area != 'workspace' or len(chunks) != 1:
        raise c.ToolError('INVALID_ARGS', '请给出工作副本，如 workspace/DemoMachine_20261221_101500')
    d = fs.place(chunks[0])
    if not d.is_dir() or fs.linked(d) or chunks[0].startswith(('_', '.')):
        raise c.ToolError('FILE_NOT_FOUND', '没有这个工作副本：' + name, '用 workspace_list 查看')
    return d, chunks[0]


@c.tool('workspace_export', '把一个工作副本打包成 zip，放到离线机工具包的 output 文件夹，便于拷走或交给他人在 XAE 中打开。',
        ('workspace',), params={'workspace': c.S('工作副本，如 workspace/CSP_Demo'),
                                'save_to': c.S('另外保存一份到已登记的工程目录，如 @d/Backup；离线机弹窗确认，不覆盖已有文件', 400)}, group='workspace', readonly=False)
def export(workspace, save_to=None):
    import zipfile
    from lib import outside
    d, name = _ws_dir(workspace)
    out = c.output_dir() / (name + time.strftime('_%Y%m%d_%H%M%S') + '.zip')
    goal = outside.prepare(save_to, out.name)
    n = 0
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(d.rglob('*')):
            if f.is_file() and not fs.linked(f) and f.name != '.tcmcp_checkout.json' and not any(p.startswith('.vs') for p in f.relative_to(d).parts):
                z.write(f, (name + '/' + f.relative_to(d).as_posix()))
                n += 1
    return dict({'zip': str(out), 'file': 'output/' + out.name, 'files': n, 'bytes': out.stat().st_size, 'open_again': f'project_open_archive(file="output/{out.name}")'}, **outside.deliver(out, goal))


@c.tool('workspace_delete', '删除一个不再需要的工作副本：移到 workspace/_trash（不是真删除）。如果 XAE 正打开它，先 xae_close。',
        ('workspace',), params={'workspace': c.S('工作副本，如 workspace/CSP_Demo')}, group='workspace', readonly=False, destructive=True)
def delete(workspace):
    d, name = _ws_dir(workspace)
    if name in fs.links():
        raise c.ToolError('PATH_NOT_ALLOWED', '这是用户的原工程，不能删除', '不再直接修改它时用 project_attach(detach="workspace/' + name + '")，文件不动')
    if c.STATE.get('solution') and c.STATE['solution'].startswith('workspace/' + name + '/'):
        raise c.ToolError('FILE_LOCKED', 'XAE 正打开这个副本', '先 xae_close')
    trash = fs.AREAS['workspace'] / '_trash' / time.strftime('%Y%m%d_%H%M%S')
    trash.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(d), str(trash / name))
    except PermissionError:
        raise c.ToolError('FILE_LOCKED', '有文件被占用，无法移动', '关闭 XAE 中的这个工程后重试')
    return {'moved_to': f'workspace/_trash/{trash.name}/{name}'}


@c.tool('plc_remove_object', '从工作区 PLC 工程移除一个对象：从 .plcproj 注销，并把文件移到 workspace/_trash/（不删除）。',
        ('project', 'file'), params={'project': c.S('工作区中的 .plcproj/.sln/.tsproj'), 'file': WS},
        group='workspace', readonly=False, destructive=True)
def remove_object(project, file):
    need_ws(project)
    need_ws(file)
    pp = find_plcproj(project)
    _, path, rel = fs.resolve(file)
    text, _, pinfo = fs.load(pp, meta=True)
    pdir = fs.resolve(pp)[1].parent
    try:
        include = str(path.resolve().relative_to(pdir.resolve())).replace('/', '\\')
    except ValueError:
        raise c.ToolError('INVALID_ARGS', '该文件不在此 PLC 工程目录中')
    new = plcproj.remove_compile(text, include)
    trash = fs.AREAS['workspace'] / '_trash' / time.strftime('%Y%m%d_%H%M%S')
    trash.mkdir(parents=True, exist_ok=True)
    fs.save(pp, new, pinfo)
    history.record(rel, deleting=True)
    shutil.move(str(path), str(trash / path.name))
    touched()
    return {'removed': rel, 'include': include, 'moved_to': 'workspace/_trash/' + trash.name + '/' + path.name,
            'next': 'xae_open 重新加载 → xae_build，确认没有其它对象引用它（可先 plc_xref）'}


# ------------------------------------------------------------------ rename / copy
_IDENT_EDGE = r'(?<![A-Za-z0-9_.])%s(?![A-Za-z0-9_])'


def rename_in_code(text, old, new):
    """Replace identifier `old` by `new` inside CDATA code only (not in comments or strings). Returns (text, count)."""
    pat = re.compile(_IDENT_EDGE % re.escape(old), re.I)
    out, pos, n = [], 0, 0
    for m in re.finditer(r'<!\[CDATA\[(.*?)\]\]>', text, re.S):
        body, masked = m[1], st.mask(m[1])
        parts, last = [], 0
        for mm in pat.finditer(masked):
            parts += [body[last:mm.start()], new]
            last = mm.end()
            n += 1
        parts.append(body[last:])
        out += [text[pos:m.start(1)], ''.join(parts)]
        pos = m.end(1)
    out.append(text[pos:])
    return ''.join(out), n


def _drop_all_lineids(text):
    return re.sub(r'[ \t]*<LineIds Name="[^"]*">.*?</LineIds>\r?\n?', '', text, flags=re.S)


def _find(objs, name):
    for rel, o in objs:
        if o.get('name') and o['name'].upper() == name.upper() and o.get('tag') in ('POU', 'GVL', 'DUT', 'Itf'):
            return rel, o
    raise c.ToolError('OBJECT_NOT_FOUND', f'工程中没有对象 {name}', '用 plc_overview 查看对象名')


@c.tool('plc_rename_object', '重命名或移动工作区中的 PLC 对象（POU/GVL/DUT/接口）。new_name 改名：同时更新文件名、plcproj，以及整个工程代码中对它的引用（不改注释和字符串）；程序或 GVL 若有 IO 链接，改名后需重新链接。'
        'folder 移到另一个文件夹：对象的 GUID 和内容不变，引用和链接不受影响。两个可以一起给。',
        ('project', 'name'), params={'project': c.S('工作区中的 .sln/.tsproj/.plcproj'),
                                                 'name': c.S('原名', 63, pattern=r'[A-Za-z_][A-Za-z0-9_]*'),
                                                 'new_name': c.S('新名', 63, pattern=r'[A-Za-z_][A-Za-z0-9_]*'),
                                                 'folder': c.S('移到这个文件夹，如 POUs/Axes；写 . 表示工程根', 160)},
        group='workspace', readonly=False)
def rename_object(project, name, new_name=None, folder=None):
    need_ws(project)
    if not new_name and not folder:
        raise c.ToolError('INVALID_ARGS', 'new_name 和 folder 至少给一个')
    if folder and folder != '.':
        folder = _folder_ok(folder)
    from tools.projects import project_objects
    pp = find_plcproj(project)
    need_ws(pp)
    if new_name and not st.valid_ident(new_name):
        raise c.ToolError('INVALID_ARGS', '新名不合法或是关键字：' + new_name)
    _, _, objs = project_objects(pp)
    objs = [(r, o) for r, o in objs if 'tag' in o]
    trel, tobj = _find(objs, name)
    old = tobj['name']
    new_name = new_name or old
    if new_name.upper() != old.upper() and any(o.get('name', '').upper() == new_name.upper() for _, o in objs):
        raise c.ToolError('OBJECT_EXISTS', f'工程中已有 {new_name}')
    tpath = fs.resolve(trel)[1]
    pdir = fs.resolve(pp)[1].parent
    old_inc = str(tpath.resolve().relative_to(pdir.resolve())).replace('/', '\\')
    sub = ('' if folder == '.' else folder) if folder else old_inc.rpartition('\\')[0]
    new_inc = (sub + '\\' if sub else '') + new_name + tpath.suffix
    new_rel = fs.join(pp, new_inc)
    if new_rel == trel:
        raise c.ToolError('NO_CHANGES', f'{old} 已经在这个位置，名称也相同')
    if new_rel.lower() != trel.lower() and fs.resolve(new_rel, must_exist=False)[1].exists():
        raise c.ToolError('OBJECT_EXISTS', '目标文件已存在：' + new_rel)
    plan = []
    for rel, o in objs if new_name != old else [(trel, tobj)]:
        text, _, info = fs.load(rel, meta=True)
        if new_name == old:                  # moved only: not one byte of the object changes
            plan.append((rel, text, info, 0))
            break
        new_text, n = rename_in_code(text, old, new_name)
        if o['tag'] == 'Task':
            new_text, k = re.subn(r'(<Name>\s*)' + re.escape(old) + r'(\s*</Name>)', lambda m: m[1] + new_name + m[2], new_text, flags=re.I)
            n += k
        if rel == trel:
            new_text = re.sub(r'(<(?:POU|GVL|DUT|Itf)\s+Name=")' + re.escape(old) + '"', lambda m: m[1] + new_name + '"', new_text, count=1)
            new_text = _drop_all_lineids(new_text)
        if new_text != text:
            tcobj.parse(new_text)
            plan.append((rel, new_text, info, n))
    ptext, _, pinfo = fs.load(pp, meta=True)
    new_ptext = plcproj.move_compile(ptext, old_inc, new_inc, sub if folder else None)
    links = 0
    for ts in [] if new_name == old else fs.resolve(pp)[1].parents[1].rglob('*.tsproj') if len(fs.resolve(pp)[1].parents) > 1 else []:
        try:
            links += len(re.findall(r'[>^]' + re.escape(old) + r'\.', fs.text_of(ts), re.I))
        except OSError:
            pass
    files = []
    for rel, new_text, info, n in plan:
        if rel == trel:
            fs.save(new_rel, new_text, info, create=True)
            if new_rel.lower() != trel.lower():
                history.record(trel, deleting=True)
                os.unlink(tpath)
            files.append({'file': new_rel, 'renamed_from': trel, 'replacements': n})
        else:
            fs.save(rel, new_text, info)
            files.append({'file': rel, 'replacements': n})
    fs.save(pp, new_ptext, pinfo)
    touched()
    out = {'renamed': f'{old} → {new_name}'} if new_name != old else {}
    if folder:
        out['moved'] = f'{old_inc} → {new_inc}'
    out.update(files=files, plcproj=pp)
    if links:
        out['warning'] = f'tsproj 中有 {links} 处以 {old}. 开头的变量/链接，改名后这些 IO 链接会失效，编译后需要重新链接（xae_link）'
    out['next'] = '编译验证：plc_change(build) 或 xae_build；不满意可 workspace_undo'
    return out


def _needs(objs, start):
    """Objects of the same project that `start` uses, directly or through others, in the order they are found."""
    by = {o['name'].upper(): (rel, o) for rel, o in objs if o.get('name') and o.get('tag') in ('POU', 'GVL', 'DUT', 'Itf')}
    todo, seen = [start.upper()], []
    while todo:
        k = todo.pop(0)
        if k in seen:
            continue
        seen.append(k)
        words = set()
        for _, dec, impl in tcobj.all_code(by[k][1]):
            words |= {w.upper() for w in re.findall(r'(?<![\w.])[A-Za-z_]\w*', st.clean(dec) + ' ' + st.clean(impl))}
        todo += [w for w in sorted(words) if w in by and w not in seen]
    return [by[k] for k in seen[1:]]


@c.tool('plc_copy_object', '复制 PLC 对象为新名字（新文件、新 GUID，对象内部对自身名字的引用一并改名），登记到 plcproj。给 from_project 时从另一个工程（projects/、另一个工作副本或 @目录）复制过来，'
        '并列出它还需要而本工程没有的对象；with_dependencies=true 时一起复制。',
        ('project', 'name'), params={'project': c.S('目标：工作区中的 .sln/.tsproj/.plcproj'),
                                                 'name': c.S('原名', 63, pattern=r'[A-Za-z_][A-Za-z0-9_]*'),
                                                 'new_name': c.S('新名；从另一个工程复制时默认用原名', 63, pattern=r'[A-Za-z_][A-Za-z0-9_]*'),
                                                 'folder': c.S('放到哪个文件夹，默认与原对象相同', 160),
                                                 'from_project': c.S('来源工程的 .sln/.tsproj/.plcproj，默认就是 project'),
                                                 'with_dependencies': c.B('连同它用到的、本工程没有的对象一起复制，默认 false')},
        group='workspace', readonly=False)
def copy_object(project, name, new_name=None, folder=None, from_project=None, with_dependencies=False):
    need_ws(project)
    from tools.projects import project_objects
    pp = find_plcproj(project)
    need_ws(pp)
    sp = find_plcproj(from_project) if from_project else pp
    other = sp.lower() != pp.lower()
    if with_dependencies and not other:
        raise c.ToolError('INVALID_ARGS', 'with_dependencies 只用于从另一个工程复制')
    if not new_name and not other:
        raise c.ToolError('INVALID_ARGS', '在同一工程中复制需要 new_name')
    _, sinfo, src = project_objects(sp)
    src = [(r, o) for r, o in src if 'tag' in o]
    trel, tobj = _find(src, name)
    new_name = new_name or tobj['name']
    if not st.valid_ident(new_name):
        raise c.ToolError('INVALID_ARGS', '新名不合法或是关键字：' + new_name)
    _, tinfo, objs = project_objects(pp) if other else (None, sinfo, src)
    have = {(o.get('name') or '').upper() for _, o in objs}
    if new_name.upper() in have:
        raise c.ToolError('OBJECT_EXISTS', f'工程中已有 {new_name}', '用 new_name 换一个名字' if other else '')
    jobs, missing, kept = [(trel, tobj, new_name)], [], []
    if other:
        for rel, o in _needs(src, tobj['name']):
            if o['name'].upper() in have:
                kept.append(o['name'])
            elif with_dependencies:
                jobs.append((rel, o, o['name']))
            else:
                missing.append(o['name'])
    sdir, plan = fs.resolve(sp)[1].parent.resolve(), []
    ptext, _, pinfo = fs.load(pp, meta=True)
    for rel, o, to in jobs:
        text, _, info = fs.load(rel, meta=True)
        n = 0
        if o['name'] != to:
            text, n = rename_in_code(text, o['name'], to)
            text = re.sub(r'(<(?:POU|GVL|DUT|Itf)\s+Name=")' + re.escape(o['name']) + '"', lambda m: m[1] + to + '"', text, count=1)
        elif rel != trel and tobj['name'] != new_name:
            text, _ = rename_in_code(text, tobj['name'], new_name)
        text = _drop_all_lineids(re.sub(r'Id="\{[0-9A-Fa-f-]{36}\}"', lambda m: f'Id="{tcobj.guid()}"', text))
        tcobj.parse(text)
        path = fs.resolve(rel)[1]
        where = path.parent.resolve().relative_to(sdir) if path.parent.resolve().is_relative_to(sdir) else Path('.')
        inc = _folder_ok(folder) if folder and rel == trel else '' if str(where) == '.' else str(where).replace('/', '\\')
        include = (inc + '\\' if inc else '') + to + path.suffix
        new_rel = fs.join(pp, include)
        if fs.resolve(new_rel, must_exist=False)[1].exists():
            raise c.ToolError('OBJECT_EXISTS', '文件已存在：' + new_rel)
        ptext = plcproj.add_compile(ptext, include, inc or None)
        plan.append((new_rel, text, info, include, n))
    for new_rel, text, info, _, _ in plan:
        fs.save(new_rel, text, info, create=True)
    fs.save(pp, ptext, pinfo)
    touched()
    out = {'copied': f'{tobj["name"]} → {new_name}', 'file': plan[0][0], 'include': plan[0][3], 'self_references_renamed': plan[0][4]}
    if other:
        libs = {x['name'].split(',')[0].lower() for x in tinfo['libraries']}
        out.update(from_project=sp, also_copied=[j[2] for j in jobs[1:]], used_from_target=kept, still_missing=missing,
                   libraries_only_in_source=[x['name'].split(',')[0] for x in sinfo['libraries'] if x['name'].split(',')[0].lower() not in libs])
        if kept:
            out['note'] = '本工程已有的同名对象没有覆盖，内容可能与来源不同：' + '、'.join(kept[:20])
    out['next'] = ('缺少的对象用 with_dependencies=true 或逐个复制；' if missing else '') + '编译验证；需要时用 plc_change 修改新对象'
    return out


# ------------------------------------------------------------------ history / undo
@c.tool('workspace_history', '查看工作副本的修改历史（每次工具调用一步，最近 50 步）：时间、工具、改动的文件。', ('workspace',),
        params={'workspace': c.S('工作副本，如 workspace/DemoMachine_20261221_101500')}, group='workspace')
def ws_history(workspace):
    d, name = _ws_dir(workspace)
    steps = history.listing(name)
    return {'workspace': 'workspace/' + name, 'steps': steps, 'count': len(steps),
            'note': '包含通过本服务对工程树（IO、任务、链接等）的修改；用户在 XAE 中手动保存的修改不在内'}


@c.tool('workspace_undo', '撤销工作副本最近的 steps 步修改（恢复改动前的文件、删除新建的文件），包括通过本服务对工程树做的修改（IO、任务、链接、导入）。XAE 正打开该副本时会重新加载。撤销后需重新编译。', ('workspace',),
        params={'workspace': c.S('工作副本'), 'steps': c.I('撤销几步，默认 1', 1, 50), 'force': c.B('文件在那之后又被改过时也撤销，会丢掉后来的改动；默认 false')}, group='workspace', readonly=False)
def ws_undo(workspace, steps=1, force=False):
    d, name = _ws_dir(workspace)
    r = history.undo(name, steps, force)
    sln = c.STATE.get('solution') or ''
    if r['xae_step'] and sln.startswith('workspace/' + name + '/') and c.LEVEL >= 2:
        # XAE still holds the state before the undo and would write it back at its next save.
        from tools import automation
        c.STATE['xae_changed_at'] = time.time()
        try:
            automation.ensure_started(want=str(fs.resolve(sln)[1]))
            automation.ensure_open(sln, force=True)
            r['xae_reloaded'] = True
        except c.ToolError as e:
            r['xae_reloaded'] = False
            r['xae_problem'] = f'文件已恢复，但 XAE 没有重新加载（{e.error}）。不要在 XAE 中保存，先重新加载工程'
    r['next'] = '编译验证：xae_build 或 plc_change'
    return r


# ------------------------------------------------------------------ write back
WB_SKIP = SKIP_DIRS | {'_export'}


def _files(root, only_types=False):
    out = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if x.lower() not in WB_SKIP and not fs.linked(Path(folder) / x)]
        for n in names:
            f = Path(folder) / n
            if n == '.tcmcp_checkout.json' or n.startswith('.tcmcp-') or fs.linked(f) or f.suffix.lower() in SKIP_EXT:
                continue
            if only_types and f.suffix.lower() not in fs.ALL:
                continue
            out[f.relative_to(root).as_posix()] = f
    return out


def _sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


@c.tool('workspace_writeback', '把工作副本写回原工程（或 target 指定的位置）。先用 apply=false 预览改动清单；apply=true 时检查编译、在离线机弹窗确认、把将被覆盖/删除的原文件备份到 output/backups，再写入。',
        ('workspace',), params={'workspace': c.S('工作副本'), 'apply': c.B('true 才真正写入，默认 false（只预览）'),
                                'target': c.S('写到其它位置，如 @d/Line1_new（新建工程必须给）'),
                                'skip_build_check': c.B('跳过“必须 0 错误编译”的检查，默认 false')},
        group='workspace', readonly=False, destructive=True)
def writeback(workspace, apply=False, target=None, skip_build_check=False):
    d, name = _ws_dir(workspace)
    if name in fs.links():
        raise c.ToolError('NO_CHANGES', '这个工程是直接修改的，改动已经在原文件里，不需要写回', '看改了什么用 workspace_history，撤销用 workspace_undo')
    try:
        meta = json.loads((d / '.tcmcp_checkout.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        meta = {}
    dest_rel = target or meta.get('source')
    if not dest_rel:
        raise c.ToolError('INVALID_ARGS', '这个副本没有原位置（新建的工程）', '用 target 指定写到哪里，如 @d/NewProject')
    area, chunks = fs.split(dest_rel)
    if area == 'workspace' or not chunks:
        raise c.ToolError('PATH_NOT_ALLOWED', '只能写回 projects/ 或外部工程目录中的文件夹')
    base = fs.base_of(area)
    dest = base.joinpath(*chunks)
    if not dest.resolve().is_relative_to(base.resolve()) or (dest.exists() and fs.linked(dest)):
        raise c.ToolError('PATH_NOT_ALLOWED', '目标路径不合法')
    if target and dest.exists() and any(dest.iterdir()) and fs.norm(area, chunks) != meta.get('source'):
        raise c.ToolError('OBJECT_EXISTS', '目标文件夹已存在且不是这个副本的原位置：' + dest_rel, '换一个新的 target')
    mine = _files(d)
    theirs = _files(dest) if dest.exists() else {}
    new = sorted(r for r in mine if r not in theirs)
    changed = sorted(r for r in mine if r in theirs and _sha(mine[r]) != _sha(theirs[r]))
    src_types = _files(dest, only_types=True) if dest.exists() else {}
    deleted = sorted(r for r in src_types if r not in mine)
    plan = {'workspace': 'workspace/' + name, 'target': fs.norm(area, chunks), 'target_path': str(dest),
            'changed': changed[:200], 'new': new[:200], 'deleted': deleted[:200],
            'counts': {'changed': len(changed), 'new': len(new), 'deleted': len(deleted)}}
    if not (changed or new or deleted):
        return dict(plan, applied=False, note='没有差异，无需写回')
    if not apply:
        return dict(plan, applied=False, next='确认无误后 workspace_writeback(apply=true)；离线机会弹窗确认')
    cfg = c.settings()['writeback']
    if not cfg.get('enabled', True):
        raise c.ToolError('WRITE_NOT_ALLOWED', '离线机设置禁止写回（writeback.enabled=false）')
    if cfg.get('require_clean_build', True) and not skip_build_check:
        from tools import automation
        try:
            automation.need_clean_build(f'workspace/{name}/')
        except c.ToolError as why:
            raise c.ToolError('BUILD_REQUIRED', '这个副本还没有在当前修改下 0 错误编译：' + why.error,
                              '先 plc_change（会编译）或 xae_open + xae_build；确实不需要编译时 skip_build_check=true')
    c.confirm('写回工程', f'将把工作副本 {name} 写入：\n{dest}\n修改 {len(changed)} 个、新增 {len(new)} 个、删除 {len(deleted)} 个文件。\n'
                         '被覆盖和删除的原文件会先备份到 output\\backups。')
    backup = c.output_dir() / 'backups' / (name + time.strftime('_%Y%m%d_%H%M%S'))
    for r in changed + deleted:
        b = backup / r
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(theirs.get(r) or src_types[r], b)
    try:
        for r in changed + new:
            t = dest / r
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(mine[r], t)
            data = t.read_bytes()
            if t.suffix.lower() in loadcheck.PROJECT and not fs.is_utf8(data):         # XAE saved it in GBK: the original gets UTF-8
                try:
                    t.write_bytes(fs.decode(data)[0].encode('utf-8'))
                except UnicodeError:
                    pass
        for r in deleted:
            (dest / r).unlink()
    except PermissionError as e:
        raise c.ToolError('FILE_LOCKED', '写回时有文件被占用：' + str(e)[:200], '关闭打开原工程的 XAE 后重试；已写入的文件可从备份恢复', backup=str(backup))
    meta.update(last_writeback=time.strftime('%Y-%m-%d %H:%M:%S'), last_writeback_target=fs.norm(area, chunks))
    if not meta.get('source'):
        meta['source'] = fs.norm(area, chunks)
    (d / '.tcmcp_checkout.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    return dict(plan, applied=True, backup=str(backup))
