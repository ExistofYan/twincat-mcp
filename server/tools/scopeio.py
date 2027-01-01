"""TwinCAT Scope: record with the Scope project of the open solution, and turn a recording into a table for signal_analyze."""
import os, re, subprocess, uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape
import common as c
from lib import fs, tables
from tools import automation, engineering
from tools.automation import BRIDGE

UNVERIFIED = '按倍福 Scope 自动化接口手册编写，用模拟的 XAE 测试过；没有在装有 Scope 的真实 XAE 上运行过'
FUNCTIONS = ('TE130x-Scope-View', 'TE130X-Scope-View', 'TF3300-Scope-Server')
FNAME = c.S('文件名，不含扩展名', 80, pattern=r'[\w\u4e00-\u9fff][\w\u4e00-\u9fff .-]*')


def export_tools():
    """The converter that TwinCAT Scope installs, newest location first."""
    base = [os.environ.get('TWINCAT3DIR', '')] + [os.path.join(os.environ.get(k, ''), 'Beckhoff', 'TwinCAT') for k in ('ProgramFiles(x86)', 'ProgramFiles')]
    out = []
    for b in base:
        b = re.sub(r'[\\/]3\.1[\\/]?$', '', b.rstrip('\\/'))
        for f in FUNCTIONS:
            p = os.path.join(b, 'Functions', f, 'TC3ScopeExportTool.exe')
            if b and os.path.isfile(p) and p.lower() not in [x.lower() for x in out]:
                out.append(p)
    return out


# ------------------------------------------------------------------ Scope files as a part of the solution
KIND = '{FD9F1D59-E000-42F3-8744-88DE1BE93C06}'          # the project type of TwinCAT Measurement in a .sln
_IN_SLN = re.compile(r'(?m)^Project\("(\{[0-9A-Fa-f-]+\})"\)\s*=\s*"([^"]*)",\s*"([^"]*)",\s*"(\{[0-9A-Fa-f-]+\})"')


def _solution_of(rel):
    """The .sln the file belongs to: the open one, else the only one of the working copy."""
    name = rel.split('/')[1]
    if (c.STATE.get('solution') or '').split('/')[1:2] == [name]:
        return c.STATE['solution']
    found = [fs.rel_of(p) for p in fs.walk(fs.place(name)) if p.suffix.lower() == '.sln']
    if len(found) != 1:
        raise c.ToolError('AMBIGUOUS' if found else 'FILE_NOT_FOUND', f'工作副本里有 {len(found)} 个 .sln' if found else '工作副本里没有 .sln', '用 solution 指定', candidates=found[:20])
    return found[0]


def _measurements(sln):
    """[(name, .tcmproj, [its files])] of the solution."""
    out = []
    for m in _IN_SLN.finditer(fs.load(sln)[0]):
        if not m[3].lower().endswith('.tcmproj'):
            continue
        try:
            rel = fs.join(sln, m[3])
            root = ET.fromstring(fs.load(rel)[0].encode('utf-8'))
            out.append((m[2], rel, [fs.join(rel, e.get('Include')) for e in root.iter() if e.get('Include')]))
        except (c.ToolError, ET.ParseError):
            continue
    return out


def _item(name):
    return f'    <Content Include="{escape(name, {chr(34): "&quot;"})}">\n      <SubType>Content</SubType>\n    </Content>\n'


def _measurement(name):
    n, plain = escape(name), {'encoding': 'utf-8', 'bom': True, 'newline': '\r\n'}
    return ('<?xml version="1.0" encoding="utf-8"?>\n<Project ToolsVersion="4.0" DefaultTargets="Build" xmlns="http://schemas.microsoft.com/developer/msbuild/2003">\n  <PropertyGroup>\n'
            f'    <ProjectGuid>{{{uuid.uuid4()}}}</ProjectGuid>\n    <AssemblyName>{n}</AssemblyName>\n    <Name>{n}</Name>\n    <RootNamespace>{n}</RootNamespace>\n  </PropertyGroup>\n  <ItemGroup>\n  </ItemGroup>\n</Project>\n'), plain


def register(file, solution=None):
    """Makes a .tcscopex a part of the solution, inside one measurement project per folder. XAE takes it over without loading the solution again where it can."""
    rel = fs.resolve(file, kinds={'.tcscopex'})[2]
    if not rel.startswith('workspace/'):
        raise c.ToolError('READ_ONLY', '只能加入 workspace/ 中的方案：' + rel, '先用 project_checkout 建立工作副本，再把 .tcscopex 放进去')
    sln = solution or _solution_of(rel)
    fs.resolve(sln, kinds={'.sln'})
    if sln.split('/')[:2] != rel.split('/')[:2]:
        raise c.ToolError('INVALID_ARGS', 'Scope 文件和方案不在同一个工作副本里')
    have = _measurements(sln)
    hit = next((n for n, _, files in have if rel.lower() in [f.lower() for f in files]), None)
    if hit:
        return {'file': rel, 'solution': sln, 'scope_project': hit, 'already': True}
    folder = rel.rsplit('/', 1)[0]
    mine = next(((n, p) for n, p, _ in have if p.rsplit('/', 1)[0].lower() == folder.lower()), None)
    title = folder.rsplit('/', 1)[1] if folder.count('/') > 1 else 'Scope'
    name, proj = mine or (title, f'{folder}/{title}.tcmproj')
    if fs.resolve(proj, must_exist=False)[1].exists():
        text, _, info = fs.load(proj, meta=True)
        new = False
    else:
        (text, info), new = _measurement(name), True
    child = rel.rsplit('/', 1)[1]
    if f'Include="{escape(child)}"'.lower() not in text.lower():
        i = text.find('  </ItemGroup>')
        text = text[:i] + _item(child) + text[i:] if i >= 0 else text.replace('</Project>', '  <ItemGroup>\n' + _item(child) + '  </ItemGroup>\n</Project>')
    guid = (re.search(r'<ProjectGuid>\s*(\{[0-9A-Fa-f-]+\})', text) or [None, '{' + str(uuid.uuid4()) + '}'])[1].upper()
    dirty = dict(c.DIRTY)
    fs.save(proj, text, info, create=new)
    out = {'file': rel, 'solution': sln, 'scope_project': name, 'project_file': proj}
    open_now = BRIDGE.alive() and c.STATE.get('solution') == sln
    if open_now:
        try:
            r = BRIDGE.call('scope_add', {'file': str(fs.resolve(proj)[1]), 'item': '' if not mine else str(fs.resolve(rel)[1])}, timeout=engineering.T_EDIT)
            if any(x['name'].lower() == child.lower() for x in r['scopes']):
                if proj not in dirty:
                    c.DIRTY.pop(proj, None)                    # XAE has it now: nothing to load again
                return dict(out, in_xae='已加入打开的方案，没有重新加载')
        except c.ToolError as e:
            out['xae_problem'] = str(e.error)[:200]
    s, _, sinfo = fs.load(sln, meta=True)
    if not mine and not any(m[4].upper() == guid for m in _IN_SLN.finditer(s)):
        path = os.path.relpath(fs.resolve(proj)[1], fs.resolve(sln)[1].parent).replace('/', '\\')
        line = f'Project("{KIND}") = "{name}", "{path}", "{guid}"\nEndProject\n'
        i = s.find('\nGlobal')
        if i < 0:
            raise c.ToolError('PARSE_ERROR', '.sln 里没有 Global 段，没有改动：' + sln)
        fs.save(sln, s[:i + 1] + line + s[i + 1:], sinfo)
    if open_now:
        c.touched()
        out['next'] = '下一次 xae_open 会重新加载方案，之后 scope_record 就能看到它'
    return out


@c.tool('scope_add', '把工作副本里已有的 .tcscopex 加进方案（.sln），之后 XAE 里能看到它，scope_record 才能录制。同一文件夹的 Scope 文件放在同一个测量工程里；方案正在 XAE 中打开时直接加入，不用重新加载。scope_create 新建的文件会自动加入。',
        ('file',), params={'file': c.S('workspace/ 中的 .tcscopex', 400), 'solution': c.S('加进哪个 .sln；工作副本里只有一个时可省略', 400)}, group='workspace', readonly=False)
def scope_add(file, solution=None):
    return dict(register(file, solution), verification='工程格式取自公开的 TwinCAT Scope 工程；没有在真实 XAE 上运行过')


def _loose(rows):
    """Scope files of the open working copy that the solution does not contain."""
    try:
        inside = {str(Path(r['file']).resolve()).lower() for r in rows if r.get('file')}
        names = {r['name'].lower() for r in rows if not r.get('file')}
        return [fs.rel_of(p) for p in fs.walk(fs.place(c.STATE['solution'].split('/')[1])) if p.suffix.lower() == '.tcscopex' and str(p.resolve()).lower() not in inside and p.name.lower() not in names][:50]
    except (OSError, c.ToolError, KeyError, IndexError):
        return []


def _target(name, ext, sub):
    d = engineering._export_dir() / sub
    d.mkdir(exist_ok=True)
    p = d / (name + ext)
    if p.exists():
        raise c.ToolError('OBJECT_EXISTS', '文件已存在，不会覆盖：' + fs.rel_of(p), '换一个 file_name')
    return p


@c.tool('scope_record', '用当前打开方案中的 Scope 工程记录一段数据并保存为 .svdx：开始、等待指定秒数、停止、保存。只读取变量，不写 PLC、不启动 PLC、不使能轴；机器要不要动由现场人员决定。需要运行中的控制器，记录对象和目标以 .tcscopex 中的设置为准（先用 scope_read 核对）。'
        'action="list" 只列出方案中的 Scope 工程。' + UNVERIFIED + '。',
        params={'action': c.S('默认 list', 10, ('list', 'record')), 'scope': c.S('record：Scope 工程文件名（方案里只有一个时可省略）', 260), 'seconds': c.I('record：记录时长，默认 10', 1, 300), 'file_name': FNAME, 'to_csv': c.B('record：保存后用倍福的导出程序再转成 CSV')},
        group='monitor', readonly=False)
def scope_record(action='list', scope=None, seconds=10, file_name=None, to_csv=False):
    engineering._need_open()
    rows = BRIDGE.call('scope_list', timeout=automation.T_SHORT)['scopes']
    if action.lower() == 'list':
        loose = _loose(rows)
        return {'scopes': rows, 'export_tool': export_tools()[:1], 'verification': UNVERIFIED,
                **({'not_in_solution': loose, 'next': 'scope_add(file=…) 把它们加进方案；scope_record(action="record", scope="workspace/…/x.tcscopex") 会自动先加入'} if loose else {})}
    if not file_name:
        raise c.ToolError('INVALID_ARGS', 'record 需要 file_name')
    want = (scope or '').replace('\\', '/')
    if want.lower().startswith('workspace/') and want.lower().endswith('.tcscopex') and not any(r['name'].lower() == want.rsplit('/', 1)[1].lower() for r in rows):
        register(want)
        engineering._need_open()
        rows = BRIDGE.call('scope_list', timeout=automation.T_SHORT)['scopes']
    hit = [r for r in rows if not scope or r['name'].lower() in (scope.lower(), scope.lower() + '.tcscopex', Path(scope.replace('\\', '/')).name.lower())]
    if len(hit) != 1:
        raise c.ToolError('OBJECT_NOT_FOUND', '方案中没有这个 Scope 工程' if not hit else '有多个 Scope 工程，请用 scope 指定', '用 scope_create 新建，或用 scope_add 把已有的 .tcscopex 加进方案' if not hit else '', candidates=[r['name'] for r in rows])
    out = _target(file_name, '.svdx', 'scope')
    r = BRIDGE.call('scope_record', {'project': hit[0]['project'], 'item': hit[0]['name'], 'seconds': seconds, 'file': str(out)}, timeout=seconds + 90)
    if not out.is_file() or not out.stat().st_size:
        raise c.ToolError('NOT_SAVED', 'Scope 没有生成数据文件', '在 XAE 的 Scope 窗口查看提示：目标是否可达、变量是否存在、Scope 授权是否有效', scope=r)
    res = {'recorded': True, 'scope': hit[0]['name'], 'seconds': r.get('seconds', seconds), 'file': fs.rel_of(out), 'bytes': out.stat().st_size, 'verification': UNVERIFIED, 'next': 'scope_export 转成 CSV，再用 signal_analyze 分析'}
    if to_csv:
        res['csv'] = scope_export(res['file'])
    return res


@c.tool('scope_export', '把 Scope 记录（.svdx/.svd）用倍福自带的 TC3ScopeExportTool 转成 CSV，返回列、行数和时间间隔，可直接交给 signal_analyze。离线转换，不连接控制器，也不启动 XAE；原记录不变。需要本机装有 TwinCAT Scope。',
        ('file',), params={'file': c.S('.svdx 或 .svd 相对路径（projects/、workspace/ 或 @目录）'), 'output': c.S('输出 .csv 的相对路径（在 workspace/ 中），默认放在记录旁边；记录不在 workspace/ 时放到 workspace/_data/')}, group='project', readonly=False)
def scope_export(file, output=None):
    area, src, rel = fs.resolve(file, kinds={'.svdx', '.svd'})
    if output:
        a, dst, _ = fs.resolve(output, must_exist=False, kinds={'.csv'})
        if a != 'workspace':
            raise c.ToolError('READ_ONLY', '只写入 workspace/', '')
    else:
        dst = tables.beside(file, src.stem + '.csv')
    if dst.exists():
        raise c.ToolError('OBJECT_EXISTS', '文件已存在，不会覆盖：' + dst.name, '换一个 output')
    tools = export_tools()
    if not tools:
        raise c.ToolError('TOOL_NOT_FOUND', '本机没有找到 TC3ScopeExportTool.exe', '它随 TwinCAT 3 Scope View（TE130x）或 Scope Server（TF3300）安装；也可以在 Scope 中手动导出 CSV')
    if any('"' in str(x) for x in (src, dst)):
        raise c.ToolError('INVALID_ARGS', '路径中不能有引号')
    # The tool takes name=value pairs; the whole pair is quoted when the path holds a space.
    args = [tools[0], f'svd={src}', f'target={dst}', 'silent']
    try:
        r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=600, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        raise c.ToolError('TIMEOUT', '导出超过 10 分钟，已停止', '记录太长时在 Scope 中分段导出')
    except OSError as e:
        raise c.ToolError('TOOL_FAILED', '无法运行 TC3ScopeExportTool：' + type(e).__name__)
    if not dst.is_file():
        raise c.ToolError('TOOL_FAILED', f'导出失败，退出码 {r.returncode}', '在 Scope 中打开该记录确认文件完整', output=(r.stdout + r.stderr).decode('utf-8', 'replace')[-800:])
    try:
        out = {'exported': True, 'source': rel, 'file': fs.rel_of(dst)}
        t = tables.load(out['file'])
        out.update(rows=t['rows'], columns=[x['name'] for x in t['columns']], format=t['format'])
    except c.ToolError as e:
        out = {'exported': True, 'source': rel, 'file': str(dst), 'note': '已导出，但这里读不出表格：' + str(e.error)}
    return dict(out, tool=tools[0], verification=UNVERIFIED)
