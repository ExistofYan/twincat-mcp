"""L1: change an existing project in place instead of a copy of it.

The rule stays "originals are read-only". A person at the TwinCAT PC lifts it for one project folder with a yes on its screen; the
whole folder is backed up first. From then on the folder answers to the name workspace/<name>: every tool, the history, undo and
the path checks work as they do for a copy. detach takes the permission back and leaves the files as they are.
"""
import json, os, re, time, zipfile
from pathlib import Path
import common as c
from lib import fs, loadcheck, outside
from tools import workspace

BACKUPS = '_backup'
_SLN = re.compile(r'(?m)^Project\("[^"]*"\)\s*=\s*"[^"]*",\s*"([^"]+\.(?:tsproj|tspproj|tcmproj|plcproj|vcxproj))"', re.I)


def _write(rows):
    f = fs.links_file()
    f.parent.mkdir(exist_ok=True)
    tmp = f.with_suffix('.tmp')
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, f)
    fs._links['stamp'] = None


def _solution(project):
    """The .sln that is meant: a path as listed by project_list, or a full path on this PC."""
    s = project.strip().strip('"')
    if re.match(r'^[A-Za-z]:[\\/]', s) or os.name != 'nt' and s.startswith('/'):
        p = Path(s)
        if re.search(r'[~\x00-\x1f"*<>|?]', s) or '..' in p.parts:
            raise c.ToolError('PATH_NOT_ALLOWED', '路径里有不允许的写法：' + s, '写完整路径，如 D:\\Projects\\Line1\\Line1.sln')
    else:
        area, chunks = fs.split(s)
        if area == 'workspace':
            raise c.ToolError('NO_CHANGES', '这个工程已经可以直接修改：' + s, '直接用 plc_change 等工具')
        if area == 'evidence':
            raise c.ToolError('PATH_NOT_ALLOWED', 'evidence/ 只读')
        p = fs.resolve(s, kinds={'.sln'}, allow_dir=True)[1]
    if p.is_dir():
        found = sorted(p.glob('*.sln'))
        if len(found) != 1:
            raise c.ToolError('NOT_A_PROJECT' if not found else 'AMBIGUOUS', '这个文件夹里没有 .sln' if not found else '这个文件夹里有几个 .sln，请指定一个',
                              '给出 .sln 的完整路径', candidates=[x.name for x in found])
        p = found[0]
    if p.suffix.lower() != '.sln' or not p.is_file():
        raise c.ToolError('FILE_NOT_FOUND', '找不到方案文件：' + s, '给出 .sln 的完整路径；工程正开在 XAE 里时不用给 project')
    return p


def _check(sln):
    """The folder that would be released. Refuses what is not one project folder."""
    d = sln.parent
    if str(d).startswith(('\\\\', '//')):
        raise c.ToolError('PATH_NOT_ALLOWED', '网络共享上的工程不能直接修改', '把工程放到本机磁盘')
    if fs.linked(d) or fs.linked(sln):
        raise c.ToolError('PATH_NOT_ALLOWED', '不支持目录联接或链接文件：' + str(sln))
    at, me = d.resolve(), c.ROOT.resolve()
    if len(at.parts) < 2 or at == Path.home().resolve() or me.is_relative_to(at) or at.is_relative_to(me):
        raise c.ToolError('PATH_NOT_ALLOWED', '不能把整个磁盘、用户目录或 MCP 服务自己的文件夹当作工程：' + str(d), '工程要有自己的文件夹')
    text = fs.text_of(sln)
    out = [m for m in _SLN.findall(text) if '..' in re.split(r'[\\/]', m) or ':' in m or m.startswith(('\\', '/'))]
    if out:
        raise c.ToolError('PATH_NOT_ALLOWED', '方案引用了文件夹以外的工程：' + '、'.join(out[:5]), '用 project_checkout，或请用户把工程放到方案文件夹里')
    if not re.search(r'(?i)\.tsproj"', text):
        raise c.ToolError('NOT_A_PROJECT', '这个方案里没有 TwinCAT 工程')
    return d


def _backup(d, name):
    """The whole project as a zip. Nothing is released before it is complete."""
    lim, files = c.settings()['limits'], workspace._files(d)
    if len(files) > lim['checkout_max_files'] or sum(p.stat().st_size for p in files.values()) > lim['checkout_max_mib'] * 1048576:
        raise c.ToolError('FILE_TOO_LARGE', '工程文件夹太大，不能先做备份，所以没有放开', '把无关文件移出工程文件夹，或调整 settings.json 的 limits.checkout_max_mib、checkout_max_files')
    stem, n = f'{name}_{time.strftime("%Y%m%d_%H%M%S")}', 1
    to = fs.AREAS['workspace'] / BACKUPS / (stem + '.zip')
    to.parent.mkdir(parents=True, exist_ok=True)
    while to.exists():                      # an older backup is never touched
        n += 1
        to = to.with_name(f'{stem}_{n}.zip')
    try:
        with zipfile.ZipFile(to, 'x', zipfile.ZIP_DEFLATED, compresslevel=1, strict_timestamps=False) as z:
            for r, p in sorted(files.items()):
                z.write(p, r)
    except OSError as e:
        to.unlink(missing_ok=True)
        raise c.ToolError('WRITE_FAILED', '备份没有做成，所以没有放开直接修改：' + str(e)[:200], '检查磁盘空间；文件被占用时先在 XAE 里保存')
    return to, len(files)


def _detach(name):
    chunks = fs.split(name)[1]
    rows = json.loads(json.dumps(fs.link_rows()))
    if len(chunks) != 1 or not (rows.get(chunks[0]) or {}).get('on'):
        raise c.ToolError('OBJECT_NOT_FOUND', '没有直接修改的工程：' + name, '用 workspace_list 查看，带 in_place 的才是')
    rows[chunks[0]]['on'] = False
    _write(rows)
    pre = f'workspace/{chunks[0]}/'
    for k in [k for k in c.DIRTY if k.startswith(pre)]:
        c.DIRTY.pop(k, None)
    if (c.STATE.get('solution') or '').startswith(pre):
        from tools.automation import BRIDGE, _forget
        BRIDGE.stop()
        _forget()
        c.STATE.update(build=None, solution=None, opened_at=0)
    return {'detached': 'workspace/' + chunks[0], 'path': rows[chunks[0]]['path'], 'note': '原工程恢复只读，文件没有动；已打开的 XAE 也没有动'}


@c.tool('project_attach', '直接在用户现有的工程上修改，不复制副本。不给 project 时就用 XAE 里正打开的工程（不会重新加载）。第一次在离线机弹窗确认一次，并先把整个工程备份成 zip；'
        '之后用返回的 workspace/名称 调用 plc_change、io_scan、io_bind 等所有工具，改的就是原工程，每一步都能 workspace_undo。用户说“在现有工程上改”“改我打开的工程”时先用它，不要 project_checkout。detach 收回许可，文件不动。',
        params={'project': c.S('.sln 的完整路径（如 D:\\Projects\\Line1\\Line1.sln）或 project_list 里的路径；不给就用 XAE 里打开的工程', 400),
                'pid': c.I('几个 XAE 都开着工程时，指定用哪一个', 1), 'detach': c.S('收回许可：workspace/名称', 120)},
        group='workspace', readonly=False)
def attach(project=None, pid=None, detach=None):
    if detach:
        return _detach(detach)
    outside.allowed()
    from tools import automation
    row = None
    if project:
        sln = _solution(project)
    else:
        if c.LEVEL < 2:
            raise c.ToolError('INVALID_ARGS', '服务级别低于 2，看不到 XAE 里打开的工程', '用 project 给出 .sln 的完整路径')
        row = automation.open_row(pid)
        sln = Path(row['solution'])
    if automation._in_workspace(str(sln)):
        rel = fs.rel_of(sln)
        return {'workspace': '/'.join(rel.split('/')[:2]), 'solution': rel, 'already': True, **_take_over(rel, row), 'next': '直接用 plc_change 等工具，不用再确认'}
    d = _check(sln)
    rows = json.loads(json.dumps(fs.link_rows()))
    at = d.resolve()
    for n, r in rows.items():
        q = Path(r['path']).resolve()
        if r.get('on') and at != q and (at.is_relative_to(q) or q.is_relative_to(at)):
            raise c.ToolError('PATH_NOT_ALLOWED', f'这个文件夹和已放开的工程 workspace/{n} 互相包含', '先 project_attach(detach="workspace/' + n + '")')
    name = next((n for n, r in rows.items() if Path(r['path']).resolve() == at), None)
    if not name:
        base = re.sub(r'[^A-Za-z0-9_\-]+', '_', d.name).strip('_-')[:40] or 'Project'
        used = {x.lower() for x in rows} | {x.name.lower() for x in fs.AREAS['workspace'].iterdir()} if fs.AREAS['workspace'].is_dir() else set()
        name, n = base, 1
        while name.lower() in used:
            n += 1
            name = f'{base}_{n}'
    c.confirm('直接修改现有工程', f'以后允许 AI 直接修改这个工程，不再复制副本，也不再询问：\n{d}\n\n现在先把整个工程备份成 zip，之后每一步修改都能撤销。\n'
                              '激活、登录、扫描仍然每次询问。\n要收回许可，让 AI 停止直接修改这个工程。')
    zipped, n = _backup(d, name)
    rows[name] = {'path': str(d), 'on': True, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'backup': zipped.name}
    _write(rows)
    c.log(f'允许直接修改工程 {d}（workspace/{name}）')
    rel = fs.rel_of(sln)
    return {'workspace': 'workspace/' + name, 'solution': rel, 'path': str(d), 'backup': str(zipped), 'files_in_backup': n, **_take_over(rel, row),
            'next': f'直接改原工程：plc_change(project="{rel}", …)；以后不用再调用 project_attach'}


def _take_over(rel, row):
    """The XAE that has the project open is used as it is."""
    from tools import automation
    if not row:
        return {}
    try:
        return {'xae_pid': row['pid'], 'used_as_open': automation.attached(rel, row['pid'])}
    except c.ToolError as e:
        return {'xae_pid': row['pid'], 'used_as_open': False, 'xae_problem': e.error}
