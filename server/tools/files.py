"""Files and folders in the registered project folders (@name/...), and opening TwinCAT archives."""
import os, re, shutil, stat, time, uuid, zipfile
from pathlib import Path, PurePosixPath
import common as c
from lib import fs, history, instance, outside, uploads
from tools.workspace import touched

PROJECT = {'.sln', '.tsproj', '.plcproj', '.vcxproj', '.splcproj'}
ARCHIVES = {'.tnzip', '.tszip', '.tpzip', '.zip'}
NAMES = {'mkdir': '新建文件夹', 'copy': '复制', 'move': '移动/改名', 'trash': '删除（移到回收文件夹）'}


def _made_here(file):
    """An archive that this service has put into its output folder (workspace_export, tc_save_archive), by its short or its full path."""
    s = file.replace('\\', '/')
    for d in dict.fromkeys([c.output_dir(), *(instance.folder(n) for n in range(1, instance.MOST + 1))]):
        full = str(d).replace('\\', '/').rstrip('/') + '/'
        name = s[7:] if s.lower().startswith('output/') else s[len(full):] if s.lower().startswith(full.lower()) else ''
        p = d / name if name and '/' not in name and not outside.ODD.search(name) and ':' not in name else None
        if p and p.suffix.lower() in ARCHIVES and p.is_file() and not fs.linked(p):
            return p, 'output/' + p.name
    return None


@c.tool('file_list', '列出一个文件夹里的文件和子文件夹（所有类型），用于找保存位置、核对移动或删除的结果。path 如 "@d"、"@d/Line1"、"workspace/Line1/_export"；"output" 列出本服务导出的归档。',
        ('path',), params={'path': c.S('文件夹'), 'filter': c.S('只列名称含这段文字的', 100), 'recursive': c.B('含所有下级，默认 false'),
                           'max_items': c.I('最多返回条数，默认 200', 1, 2000)}, group='project')
def file_list(path, filter=None, recursive=False, max_items=200):
    s = path.replace('\\', '/').strip('/')
    if s.lower() == 'output':
        rows = sorted((p for p in c.output_dir().iterdir() if p.suffix.lower() in ARCHIVES and p.is_file() and not fs.linked(p) and (not filter or filter.lower() in p.name.lower())), key=lambda p: -p.stat().st_mtime)
        return {'folder': 'output', 'real_path': str(c.output_dir()), 'truncated': len(rows) > max_items, 'note': '这里只列导出的归档',
                'items': [{'path': 'output/' + p.name, 'type': 'file', 'bytes': p.stat().st_size, 'modified': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(p.stat().st_mtime))} for p in rows[:max_items]]}
    if s.lower() in fs.AREAS or (s.startswith('@') and '/' not in s):
        p, rel = fs.base_of(s.lower() if s.lower() in fs.AREAS else s), s
        if not p.is_dir():
            raise c.ToolError('FILE_NOT_FOUND', '文件夹不存在：' + s)
    else:
        _, p, rel = outside.locate(path)
    if not p.is_dir():
        raise c.ToolError('INVALID_ARGS', '这是文件，不是文件夹：' + path)
    rows, cut = [], False
    want = (filter or '').lower()
    for at, dirs, files in os.walk(p):
        here = Path(at)
        dirs[:] = sorted(d for d in dirs if not fs.linked(here / d))
        for n, is_dir in [(d, True) for d in dirs] + [(f, False) for f in sorted(files)]:
            if want and want not in n.lower():
                continue
            if len(rows) >= max_items:
                cut = True
                break
            inner = (here / n).relative_to(p).as_posix()
            row = {'path': rel + '/' + inner, 'type': 'folder' if is_dir else 'file'}
            if not is_dir:
                st = os.lstat(here / n)
                row.update(bytes=st.st_size, modified=time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st.st_mtime)))
            rows.append(row)
        if cut or not recursive:
            break
    return {'folder': rel, 'real_path': str(p), 'items': rows, 'truncated': cut}


def _inside_project(area, p):
    """The folder above p (within the root) that holds a project file, so that p is a part of that project."""
    base = fs.base_of(area)
    for d in p.parents:
        if not d.is_relative_to(base):
            return None
        if any(f.suffix.lower() in PROJECT for f in d.iterdir()):
            return d
        if d == base:
            return None


def _tree(p):
    """All files and folders below p; refuses links."""
    out = []
    for at, dirs, files in os.walk(p):
        for n in dirs + files:
            f = Path(at) / n
            if fs.linked(f):
                raise c.ToolError('PATH_NOT_ALLOWED', '文件夹中有链接，不处理：' + str(f))
            out.append(f)
    return out


def _copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_file():
        return outside.copy_file(src, dst)
    found = _tree(src)
    dst.mkdir()                                              # fails if it appeared in the meantime
    for f in found:
        t = dst / f.relative_to(src)
        if f.is_dir():
            t.mkdir(parents=True, exist_ok=True)
        else:
            t.parent.mkdir(parents=True, exist_ok=True)
            outside.copy_file(f, t)


_OTHER_TOOL = {'.tcpou': 'plc_remove_object', '.tcgvl': 'plc_remove_object', '.tcdut': 'plc_remove_object', '.tcio': 'plc_remove_object', '.tcitf': 'plc_remove_object', '.tcvis': 'visu_page(action="delete")',
               '.cpp': 'cpp_file', '.h': 'cpp_file', '.tcvmo': 'visu_manager'}


def _users_of(p, name):
    """The project files of this working copy that name the file, or the folder."""
    word, out = p.name.lower(), []
    pat = re.compile(r'(?:^|["\\\\/>])' + re.escape(word) + (r'[\\\\/]' if p.is_dir() else r'(?=["<])'))
    for f in fs.walk(fs.place(name)):
        if f.suffix.lower() in PROJECT | {'.tcmproj', '.filters', '.xti'} and f != p and not f.is_relative_to(p):
            if pat.search(fs.text_of(f).lower().replace('&amp;', '&')):
                out.append(f)
    return out


def _in_copy(rel, p, taking, allow_project):
    """Inside a working copy files may be managed without a question; what belongs to the project keeps its own tools."""
    parts = rel.split('/')
    if len(parts) < 3 or parts[1] in ('_linked.json', '_history'):
        raise c.ToolError('PATH_NOT_ALLOWED', '只能处理工作副本里面的文件和文件夹：' + rel, '整个工作副本用 workspace_delete')
    if not taking:
        if parts[1] == '_trash':
            raise c.ToolError('PATH_NOT_ALLOWED', '不能写入回收文件夹：' + rel)
        if not fs.place(parts[1]).is_dir() and parts[1] != '_incoming':
            raise c.ToolError('FILE_NOT_FOUND', '没有这个工作副本：workspace/' + parts[1], '用 workspace_list 查看')
        return []
    if parts[1] in ('_trash', '_incoming'):
        return []
    if p.suffix.lower() in PROJECT and not allow_project:
        raise c.ToolError('PROJECT_FILE', '这是工程文件：' + rel, '确认不要它时 allow_project_files=true')
    users = _users_of(p, parts[1])
    scope = [f for f in users if f.suffix.lower() == '.tcmproj'] if p.suffix.lower() == '.tcscopex' else []
    left = [f for f in users if f not in scope]
    if left and not allow_project:
        raise c.ToolError('PROJECT_FILE', f'工程还在用它：{rel}（见 {fs.rel_of(left[0])}）', f'用 {_OTHER_TOOL.get(p.suffix.lower(), "对应的工程工具")} 移除，它会同时改工程文件', used_by=[fs.rel_of(f) for f in left[:10]])
    return scope


def _forget_scope(rel, project):
    text, _, info = fs.load(project, meta=True)
    name = re.escape(rel.rsplit('/', 1)[1].replace('&', '&amp;'))
    fs.save(project, re.sub(r'(?is)[ \t]*<Content\b[^>]*Include="' + name + r'"[^>]*?(?:/>|>.*?</Content>)[ \t]*\n?', '', text), info)


def _plan(action, item, allow_project):
    path = item['path']
    if action == 'mkdir':
        if path.replace('\\', '/').lower().startswith('workspace/'):
            _, p, rel = outside.locate(path, must_exist=False)
            _in_copy(rel, p, False, False)
        else:
            p, rel = outside.folder(path)
        if p.exists():
            raise c.ToolError('OBJECT_EXISTS', '文件夹已存在：' + rel)
        return {'path': rel, '_to': p}
    area, src, rel = outside.locate(path)
    scopes = []
    if action != 'copy' and area == 'workspace':
        scopes = _in_copy(rel, src, True, allow_project)
        if action == 'trash' and rel.split('/')[1] == '_trash':
            raise c.ToolError('PATH_NOT_ALLOWED', '已经在回收文件夹里：' + rel, '要彻底删除，请用户在资源管理器中自己删除；要恢复用 action="move"')
    elif action != 'copy':
        outside.writable(area, src, rel)
        inner = rel.lower().split('/')
        if inner[1:] == [outside.TRASH] or (action == 'trash' and inner[1] == outside.TRASH):
            raise c.ToolError('PATH_NOT_ALLOWED', '已经在回收文件夹里：' + rel, '要彻底删除，请用户在资源管理器中自己删除；要恢复用 action="move"')
        home = None if allow_project or inner[1] == outside.TRASH else _inside_project(area, src)
        if home:
            raise c.ToolError('PROJECT_FILE', f'这是工程的一部分：{rel}（{home} 里有工程文件）。单独移动或删除会让工程找不到它',
                              'PLC 对象用 plc_rename_object、plc_remove_object（先检出副本，再写回）；要移动整个工程就给工程文件夹；确认与工程无关时 allow_project_files=true')
    if action == 'trash':
        return {'path': rel, '_from': src, '_area': area, '_scopes': scopes}
    to = item.get('to')
    if not to:
        raise c.ToolError('INVALID_ARGS', action + ' 需要 to', 'to 以 / 结尾表示放进这个文件夹，否则就是新的完整名称')
    if to.replace('\\', '/').endswith('/') or re.fullmatch(r'@[A-Za-z0-9_]+', to):
        to = to.replace('\\', '/').rstrip('/') + '/' + src.name
    area2, dst, rel2 = outside.locate(to, must_exist=False)
    if area2 == 'workspace':
        _in_copy(rel2, dst, False, False)
    else:
        outside.writable(area2, dst, rel2)
        outside.writable_folder(area2, dst.parent, rel2.rpartition('/')[0])
    same = action == 'move' and dst.exists() and dst.samefile(src) and rel != rel2      # only capitals change
    if os.path.lexists(dst) and not same:
        raise c.ToolError('OBJECT_EXISTS', '目标已存在：' + rel2, '换一个名称，或先把旧的移走；不会覆盖')
    if src.is_dir() and not same and dst.resolve().is_relative_to(src.resolve()):
        raise c.ToolError('INVALID_ARGS', '不能把文件夹放进它自己里面：' + rel2)
    if src.is_dir() and (action == 'copy' or area != area2):
        _tree(src)
    return {'path': rel, 'to': rel2, '_from': src, '_to': dst, '_area': area, '_area2': area2, '_scopes': scopes}


def _do(action, r):
    if action == 'mkdir':
        r['_to'].mkdir(parents=True)
    elif action == 'copy':
        _copy(r['_from'], r['_to'])
    elif action == 'move' and r['_area'] == r['_area2']:
        r['_to'].parent.mkdir(parents=True, exist_ok=True)
        os.rename(r['_from'], r['_to'])
    else:
        if r['_area'] == 'workspace':
            return _trash_in_copy(action, r)
        if action == 'move':                                 # another root, maybe another disk: copy, then keep the original in the trash
            _copy(r['_from'], r['_to'])
        box = outside.trash_place(r['_area'], r['_from'])
        box.parent.mkdir(parents=True, exist_ok=True)
        os.rename(r['_from'], box)
        r['original_in_trash' if action == 'move' else 'moved_to'] = r['_area'] + '/' + box.relative_to(fs.base_of(r['_area'])).as_posix()


def _trash_in_copy(action, r):
    if action == 'move':
        _copy(r['_from'], r['_to'])
    name = r['path'].split('/')[1]
    for f in ([r['_from']] if r['_from'].is_file() else [f for f in _tree(r['_from']) if f.is_file()])[:500]:
        history.record(fs.rel_of(f), deleting=True)
    n, box = 1, fs.AREAS['workspace'] / '_trash' / time.strftime('%Y%m%d_%H%M%S')
    while os.path.lexists(box / r['path'].split('/', 1)[1]):
        n += 1
        box = box.with_name(box.name.split('-')[0] + f'-{n}')
    to = box / r['path'].split('/', 1)[1]
    to.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(r['_from']), str(to))
    r['original_in_trash' if action == 'move' else 'moved_to'] = fs.rel_of(to)
    if name != '_trash':
        for f in r.get('_scopes') or ():
            _forget_scope(r['path'], fs.rel_of(f))
            r['removed_from'] = fs.rel_of(f)


@c.tool('file_manage', '管理文件和文件夹，工作副本（workspace/…）和已登记的工程目录（@名称/…）都可以：mkdir 新建文件夹，copy 复制，move 移动或改名，trash 删除（移到 workspace/_trash 或同一目录的 _tcmcp_trash，可以再 move 回来）。'
        '不覆盖已有文件；工程还在用的文件不会动，并说明该用哪个工具。copy 的来源也可以是 projects/、evidence/。一次最多 100 项。工作副本里直接执行；@目录 里离线机弹窗确认一次，先用 dry_run=true 看计划。',
        ('action', 'items'),
        params={'action': c.S('操作', enum=tuple(NAMES)),
                'items': c.A(c.O({'path': c.S('要处理的文件或文件夹；mkdir 时是新文件夹', 400),
                                  'to': c.S('copy/move 的目标，如 @d/Backup/（以 / 结尾：放进该文件夹）或 @d/Line1_old（新名称）', 400)}, ('path',)), '要处理的项', 100),
                'dry_run': c.B('只检查并返回计划，默认 false'),
                'allow_project_files': c.B('允许移动或删除工程文件夹内部的文件，默认 false；只用于确认与工程无关的文件')},
        group='workspace', readonly=False, destructive=True)
def file_manage(action, items, dry_run=False, allow_project_files=False):
    if not items:
        raise c.ToolError('INVALID_ARGS', 'items 不能为空')
    local = lambda s: (s or '').replace('\\', '/').lower().startswith('workspace/')
    own = {n.lower() for n in fs.links()}
    inner = all((not i.get('to') or local(i['to'])) and (local(i['path']) or action == 'copy') and not any(local(x) and x.replace('\\', '/').lower().split('/')[1] in own for x in (i['path'], i.get('to') or '')) for i in items)
    if not inner:                      # a registered folder, or the person's own project that is changed in place
        outside.allowed()
    rows = [_plan(action, i, allow_project_files) for i in items]
    froms = [r['_from'].resolve() for r in rows if '_from' in r]
    tos = [str(r['_to']).lower() for r in rows if '_to' in r]
    nested = action != 'copy' and any(a != b and a.is_relative_to(b) for a in froms for b in froms)
    if len(set(tos)) < len(tos) or (action != 'copy' and len(set(froms)) < len(froms)) or nested:
        raise c.ToolError('INVALID_ARGS', '同一次调用里有重复或互相包含的项', '去掉重复的；整个文件夹只给一次')
    show = lambda r: {k: v for k, v in r.items() if k[0] != '_'}
    if dry_run:
        return {'action': action, 'dry_run': True, 'plan': [show(r) for r in rows], 'next': '去掉 dry_run 执行' if inner else '用户同意后去掉 dry_run 执行；离线机会弹窗确认'}
    lines = [str(r.get('_from', r.get('_to'))) + (f'\n    → {r["_to"]}' if '_from' in r and '_to' in r else '') for r in rows]
    if not inner:
        c.confirm(NAMES[action], f'{NAMES[action]} {len(rows)} 项：\n' + '\n'.join(lines[:12]) + (f'\n…… 另有 {len(lines) - 12} 项' if len(lines) > 12 else ''))
    done = []
    for r in rows:
        try:
            _do(action, r)
        except (OSError, c.ToolError) as e:
            why = e.error if isinstance(e, c.ToolError) else str(e)
            raise c.ToolError('FILE_LOCKED' if isinstance(e, PermissionError) else 'WRITE_FAILED', f'{r["path"]} 没有完成：{why[:200]}',
                              '关闭正在使用它的程序（XAE、资源管理器预览）后，只重试没有完成的项；目标处可能留有不完整的文件夹，先用 file_list 查看',
                              done=[show(x) for x in done], failed=show(r), not_started=len(rows) - len(done) - 1)
        done.append(r)
    return {'action': action, 'done': [show(r) for r in done], 'count': len(done)}


# ------------------------------------------------------------------ files from the computer of the AI
@c.tool('file_upload', '把 AI 所在电脑上的文件传到离线机：记录（.csv .xlsx .xlsm .docx）放进 evidence/，之后 signal_analyze 等就能用；归档、.xti、.tcscopex、ESI/GSDML 等放进 workspace/_incoming/。'
        '先给文件名、大小和 SHA-256，返回一次性地址和现成的命令，在 AI 所在电脑上执行一次即可；小的文本文件可以直接用 text 写入。不覆盖同名文件，不收程序和脚本，传完核对 SHA-256。',
        ('name',), params={'name': c.S('保存的文件名，如 record.csv', 160), 'size': c.I('文件字节数', 1, 1 << 40), 'sha256': c.S('文件的 SHA-256（64 位十六进制）', 64, pattern=r'[0-9A-Fa-f]{64}'),
                           'text': c.S('直接写入的文本内容（.csv .json .xml .dbc .xti .tcscopex），不用 size 和 sha256', 400000, min_len=0)}, group='workspace', readonly=False)
def file_upload(name, size=None, sha256=None, text=None):
    ext = os.path.splitext(name)[1].lower()
    if text is not None:
        if ext not in uploads.TEXT:
            raise c.ToolError('INVALID_ARGS', 'text 只用于文本文件：' + ' '.join(sorted(uploads.TEXT)), '其他文件给 size 和 sha256')
        out = uploads.save(name, [text.encode('utf-8-sig' if ext == '.csv' else 'utf-8')])
        return dict(out, next=_after(out['saved']))
    if not size or not sha256:
        raise c.ToolError('INVALID_ARGS', '需要 size 和 sha256', 'Windows：(Get-Item 文件).Length 和 (Get-FileHash 文件 -Algorithm SHA256).Hash；Linux：stat -c %s 文件 和 sha256sum 文件')
    ticket = uploads.announce(name, size, sha256)
    host, port = c.SERVER_ADDRESS or ('<离线机地址>', c.settings()['port'])
    url = f'http://{host}:{port}/upload/{ticket}'
    return {'upload_url': url, 'valid_seconds': uploads.LIFE_S, 'once': True, 'will_be': ('evidence/' if ext in uploads.REPORTS else 'workspace/_incoming/') + name,
            'commands': {'curl': f'curl -sS --noproxy {host} -H "Expect:" -T "<本机文件路径>" "{url}"', 'powershell': f'Invoke-RestMethod -Method Put -InFile "<本机文件路径>" -Uri "{url}"'},
            'next': '在 AI 所在的电脑上执行其中一条（把 <本机文件路径> 换成文件）；返回 saved 就是传好了。' + _after(('evidence/' if ext in uploads.REPORTS else 'workspace/_incoming/') + name)}


def _after(rel):
    ext = os.path.splitext(rel)[1].lower()
    return {'.csv': f'signal_analyze(file="{rel}")', '.xlsx': f'signal_analyze(file="{rel}")', '.xlsm': f'signal_analyze(file="{rel}")',
            '.svdx': f'scope_export(file="{rel}")', '.tcscopex': '用 file_manage(action="copy") 放进工作副本，再 scope_add', '.xti': f'xae_import_item(parent=…, file="{rel}")',
            '.library': f'plc_library_install(file="{rel}")', '.xml': '设备描述文件要由用户放进 TwinCAT\\3.1\\Config\\Io 的对应文件夹，再在 XAE 里重新加载'}.get(ext, f'project_open_archive(file="{rel}")' if ext in ARCHIVES else f'文件在 {rel}')


# ------------------------------------------------------------------ archives
def _entries(z):
    """[(ZipInfo, parts)] of the files, or an error for anything that could leave the folder or fill the disk."""
    lim = c.settings()['limits']
    out, seen, total = [], set(), 0
    for i in z.infolist():
        name = i.filename.replace('\\', '/')
        if name.endswith('/'):
            continue
        parts = PurePosixPath(name).parts
        bad = not parts or name.startswith('/') or any(a in ('.', '..') or ':' in a or a[-1] in ' .' or a[0] == ' ' or fs.RESERVED.match(a) or outside.ODD.search(a) for a in parts)
        if bad or stat.S_ISLNK(i.external_attr >> 16):
            raise c.ToolError('UNSAFE_ARCHIVE', '归档中有不安全的路径，没有解压：' + name[:200])
        if i.flag_bits & 1:
            raise c.ToolError('UNSUPPORTED', '归档有密码，没有解压', '请用户在 XAE 中打开')
        if name.lower() in seen:
            raise c.ToolError('UNSAFE_ARCHIVE', '归档中有重复的文件名：' + name[:200])
        seen.add(name.lower())
        total += i.file_size
        out.append((i, parts))
    if len(out) > lim['checkout_max_files'] or total > lim['checkout_max_mib'] * 1048576:
        raise c.ToolError('FILE_TOO_LARGE', f'归档过大：{len(out)} 个文件，{total // 1048576} MiB', '调整 settings.json 的 limits')
    return out


@c.tool('project_open_archive', '把 TwinCAT 归档解压成新的工作副本：.tnzip（整个方案）、.tszip（TwinCAT 项目）、.tpzip（PLC 工程）或工程 .zip。来源可以是 @目录、projects/、evidence/、workspace/，或 workspace_export 导出到 output/ 的 zip，原归档不改。',
        ('file',), params={'file': c.S('归档文件，如 @d/Backup/Line1.tnzip', 400),
                           'name': c.S('工作副本名称', 60, pattern=r'[A-Za-z0-9][A-Za-z0-9_\-]*'),
                           'make_sln': c.B('归档里没有 .sln 且只有一个 .tsproj 时，生成一个最简单的 .sln，默认 false')},
        group='workspace', readonly=False)
def open_archive(file, name=None, make_sln=False):
    src, rel = _made_here(file) or fs.resolve(file, kinds=ARCHIVES)[1:]
    name = name or re.sub(r'[^A-Za-z0-9_\-]', '_', src.stem).lstrip('_-')[:36] + time.strftime('_%Y%m%d_%H%M%S')
    name = name.lstrip('_-')
    ws = fs.AREAS['workspace']
    ws.mkdir(exist_ok=True)
    dest = ws / name
    if os.path.lexists(dest):
        raise c.ToolError('OBJECT_EXISTS', '工作副本已存在：workspace/' + name, '换一个 name')
    tmp = ws / ('_unpack_' + uuid.uuid4().hex[:8])
    try:
        with zipfile.ZipFile(src) as z:
            found = _entries(z)
            if not any(PurePosixPath(p[-1]).suffix.lower() in PROJECT for _, p in found):
                raise c.ToolError('NOT_A_PROJECT', '归档里没有 TwinCAT 工程文件（.sln/.tsproj/.plcproj）')
            for i, parts in found:
                to = tmp.joinpath(*parts)
                to.parent.mkdir(parents=True, exist_ok=True)
                left = i.file_size
                with z.open(i) as f, open(to, 'xb') as o:
                    while block := f.read(1 << 20):
                        left -= len(block)
                        if left < 0:
                            raise c.ToolError('UNSAFE_ARCHIVE', '归档中文件的实际大小与记录不符：' + i.filename[:200])
                        o.write(block)
        os.rename(tmp, dest)
    except (zipfile.BadZipFile, NotImplementedError, EOFError) as e:
        raise c.ToolError('UNSUPPORTED', '不能按 ZIP 格式读取这个归档：' + str(e)[:150], '文件可能损坏或格式不同；请用户在 XAE 中用 File > Open 打开')
    except (OSError, RuntimeError) as e:
        raise c.ToolError('WRITE_FAILED', '解压没有完成，没有留下工作副本：' + str(e)[:200])
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    find = lambda ext: sorted(f for f in dest.rglob('*' + ext) if f.suffix.lower() == ext)
    slns, ts, plc = find('.sln'), find('.tsproj'), find('.plcproj')
    made = False
    if not slns and len(ts) == 1 and make_sln:
        t = ts[0].relative_to(dest)
        sln = dest / (ts[0].stem + '.sln')
        sln.write_text('\r\nMicrosoft Visual Studio Solution File, Format Version 12.00\r\n'
                       'Project("{B1E792BE-AA5F-4E3C-8C82-674BF9C0715B}") = "%s", "%s", "{%s}"\r\nEndProject\r\nGlobal\r\nEndGlobal\r\n'
                       % (ts[0].stem, str(t).replace('/', '\\'), str(uuid.uuid4()).upper()), encoding='utf-8-sig', newline='')
        slns, made = [sln], True
    touched(name)
    out = {'workspace': 'workspace/' + name, 'source': rel, 'files': len(found), 'solutions': [fs.rel_of(x) for x in slns],
           'tsproj': [fs.rel_of(x) for x in ts], 'plcproj': [fs.rel_of(x) for x in plc]}
    if made:
        out['sln_generated'] = '这个 .sln 由本服务生成，没有在真实 XAE 中验证；打不开时请用户在 XAE 中用 File > Open 打开原归档'
    out['next'] = 'xae_open + xae_build 编译确认' if slns else \
        '没有 .sln：只读分析和改代码可直接用上面的 .tsproj/.plcproj；要在 XAE 中打开，' + \
        ('用 make_sln=true 重新解压到另一个 name' if len(ts) == 1 else '先打开一个方案，再用 xae_import_item 导入 .plcproj 或 .tpzip')
    return out
