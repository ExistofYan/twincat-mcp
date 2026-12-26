"""L1: read and change the source code of TwinCAT C++ projects in a working copy.

Works on files, so XAE is not needed. Lines owned by the TMC code generator are protected; inputs, outputs and
parameters of a module are changed in its .tmc (cpp_module) and written into the sources by the generator.
"""
import difflib, os, re, shutil, time
from pathlib import Path
import common as c
from lib import cpp, fs, history
from tools import edit, workspace as ws

OPS = ('replace', 'lines', 'insert', 'append')
CODE = 200000
EDIT = c.O({'op': c.S('replace 把 old 换成 new | lines 把第 start–end 行换成 new（new 为空即删除） | insert 在某行或某段文字前后插入 | append 加在文件末尾', enum=OPS),
            **{k: edit.EDIT['properties'][k] for k in ('old', 'new', 'count', 'start', 'end', 'expect', 'line', 'anchor', 'where')},
            'text': c.S('insert/append：要加入的代码', edit.CODE)}, ('op',))
NAME = r'[A-Za-z_][A-Za-z0-9_]{0,59}'
FILE = c.S('源文件，如 workspace/Demo/Drv/Module1.cpp')
PROJECT = c.S('.vcxproj、工程文件夹或方案文件夹；不给时用 XAE 中打开的方案')


def _projects(project):
    if not project:
        if not c.STATE.get('solution'):
            raise c.ToolError('INVALID_ARGS', '需要 project 或 file', '例如 project="workspace/Demo"')
        project = c.STATE['solution'].rsplit('/', 1)[0]
    if project.lower().endswith('.vcxproj'):
        return [fs.resolve(project, kinds={'.vcxproj'})[2]]
    hit = cpp.projects_below(project)
    if not hit:
        raise c.ToolError('OBJECT_NOT_FOUND', '这里没有 C++ 工程（.vcxproj）：' + project, '用 cpp_project(action="create") 新建，或用 project_list 查看文件')
    return hit


def _sources(p):
    out = []
    for x in p['items']:
        if x['kind'] in ('ClCompile', 'ClInclude') and x['file'] and fs.resolve(x['file'], must_exist=False, kinds=None)[1].is_file() and Path(x['file']).suffix.lower() in cpp.SOURCES:
            out.append(x['file'])
    return list(dict.fromkeys(out))


def _overview(rel):
    p = cpp.project(rel)
    files, broken = [], []
    for f in _sources(p):
        text, info = cpp.load(f)
        o = cpp.outline(text)
        files.append({'file': f, 'lines': text.count('\n') + 1, 'classes': [x['name'] for x in o['classes']], 'functions': [x['name'] for x in o['functions']][:60],
                      'generated_sections': sum(1 for g in cpp.generated(text) if g['end'])})
    here = {f.lower() for f in _sources(p)}
    broken = [x['include'] for x in p['items'] if x['kind'] in ('ClCompile', 'ClInclude') and x['file'] and x['file'].lower() not in here]
    out = {'project': p['name'], 'file': rel, 'configurations': p['configs'], 'precompiled_header': p['pch'], 'sources': files, 'missing_files': broken}
    tmc = cpp.tmc_of(p)
    if tmc:
        out['module_description'] = tmc
        out['modules'] = cpp.modules(cpp.Tmc(tmc).root)
    return out


@c.tool('cpp_read', '读取 TwinCAT C++ 工程（不需要 XAE）：给 project 时列出源文件、类、函数、模块的输入输出和参数；给 file 时返回代码，可只读某个函数或某几行；给 search 时在工程源码中搜索文字。'
        '返回自动生成的代码段的行号，这些行不能直接改。', params={'project': PROJECT, 'file': FILE, 'function': c.S('只读这个函数，如 CModule1::CycleUpdate 或 CycleUpdate', 200),
                                              'start': c.I('起始行，默认 1', 1), 'end': c.I('结束行', 1), 'search': c.S('要搜索的文字（不是正则，不区分大小写）', 200)}, group='project')
def cpp_read(project=None, file=None, function=None, start=None, end=None, search=None):
    if search and not file:
        hits, n = [], 0
        for rel in _projects(project):
            for f in _sources(cpp.project(rel)):
                for i, line in enumerate(cpp.load(f)[0].split('\n'), 1):
                    if search.lower() in line.lower():
                        n += 1
                        if len(hits) < 200:
                            hits.append({'file': f, 'line': i, 'text': line.strip()[:300]})
        return {'search': search, 'hits': hits, 'count': n, 'truncated': n > len(hits)}
    if not file:
        found = _projects(project)
        if len(found) > 10:
            return {'projects': found, 'note': '工程较多，用 project 指定其中一个'}
        return {'projects': [_overview(rel) for rel in found]}
    text, info = cpp.load(file)
    lines, o, gen = text.split('\n'), cpp.outline(text), cpp.generated(text)
    out = {'file': info['file'], 'sha256': info['sha256'], 'encoding': info['encoding'], 'total_lines': len(lines), 'project': cpp.project_of(info['file'])}
    if search:
        hit = [i for i, line in enumerate(lines, 1) if search.lower() in line.lower()]
        return dict(out, search=search, hits=[{'line': i, 'text': lines[i - 1].strip()[:300]} for i in hit[:200]], count=len(hit))
    if function:
        hit = [f for f in o['functions'] if f['name'].lower() == function.lower() or f['name'].lower().endswith('::' + function.lower())]
        if not hit:
            raise c.ToolError('OBJECT_NOT_FOUND', '文件中没有函数 ' + function, '可用：' + ', '.join(f['name'] for f in o['functions'][:60]))
        if len(hit) > 1:
            out['same_name'] = [{'name': f['name'], 'line': f['line'], 'signature': f['signature']} for f in hit]
        start, end = hit[0]['line'], hit[0]['end'] or len(lines)
        while start > 1 and re.match(r'\s*(//|template\b)', lines[start - 2]) and not cpp._MARK.match(lines[start - 2]):
            start -= 1
    else:
        out['outline'] = o
    a, b = start or 1, min(end or len(lines), len(lines))
    if a > b:
        raise c.ToolError('INVALID_ARGS', f'行号应在 1–{len(lines)} 之间且 start 不大于 end')
    size, last = 0, a - 1
    for i in range(a, b + 1):
        size += len(lines[i - 1]) + 1
        if size > 40000 and i > a:
            break
        last = i
    out.update(start=a, end=last, text='\n'.join(lines[a - 1:last]), generated=[{k: g[k] for k in ('id', 'start', 'end')} for g in gen])
    if last < b:
        out.update(truncated=True, next=f'cpp_read(file="{info["file"]}", start={last + 1})')
    return out


def _report(old, new, file):
    """What to look at after a change. Nothing here replaces a build."""
    had = {x['problem'] for x in cpp.problems(old)} if old else set()
    out = {'syntax_problems': [x for x in cpp.problems(new) if x['problem'] not in had], 'realtime_notes': [] if file.lower().rsplit('.', 1)[0].endswith('w32') else cpp.realtime_notes(new, old)}
    return {k: v for k, v in out.items() if v}


def _done(p, **out):
    ws.touched()
    name = p['name'] if p else '工程名'
    return dict(out, next=f'编译验证：cpp_project(action="build", project="{name}")；需要装有 Visual Studio C++ 组件的 XAE')


def _write(rel, text, info, create=False):
    _, p, nrel = fs.resolve(rel, must_exist=not create, kinds=cpp.SOURCES)
    data, now = cpp.encode(text, info)
    if len(data) > fs.limit_for(p):
        raise c.ToolError('FILE_TOO_LARGE', '写入内容过大')
    fs.write(p, nrel, data, 'source')
    return now


@c.tool('cpp_edit', '修改 TwinCAT C++ 源码（.cpp、.h）：只改几行（edits），或用 content 重写整个文件。全部修改先核对再一次写入，有一处不符就都不写；返回差异。'
        '自动生成的代码段受保护；会指出没有结束的括号、字符串，以及实时模块中不可用的写法。保留原文件的编码和换行。可用 workspace_undo 撤销。', ('file',),
        params={'file': FILE, 'edits': c.A(EDIT, '修改列表；行号都指修改前的行号', 50), 'content': c.S('整个文件的新内容；自动生成的代码段要原样保留', CODE, min_len=0),
                'expect_sha256': c.S('读取时得到的 sha256；文件在那之后变过就不写', 64, pattern=r'[0-9a-fA-F]{64}'), 'dry_run': c.B('只返回差异，不写入，默认 false')}, group='workspace', readonly=False)
def cpp_edit(file, edits=None, content=None, expect_sha256=None, dry_run=False):
    ws.need_ws(file)
    if (edits is None) == (content is None):
        raise c.ToolError('INVALID_ARGS', 'edits 和 content 给且只给一个')
    if Path(file).suffix.lower() not in cpp.SOURCES:
        raise c.ToolError('PATH_NOT_ALLOWED', 'cpp_edit 只修改 C++ 源文件：' + file, '模块的输入、输出、参数用 cpp_module；增加或移除文件用 cpp_file')
    old, info = cpp.load(file)
    if expect_sha256 and expect_sha256.lower() != info['sha256']:
        raise c.ToolError('CONFLICT', '文件在读取之后又变过，没有写入', '重新 cpp_read 后再修改', sha256=info['sha256'])
    if content is not None:
        new = content.replace('\r\n', '\n')
    else:
        try:
            new = edit.apply({'declaration': None, 'implementation': old}, edits)[0].get('implementation', old)
        except c.ToolError as e:
            e.hint = e.hint.replace('plc_read', 'cpp_read')
            e.extra.pop('part', None)
            raise
    if '\0' in new:
        raise c.ToolError('INVALID_ARGS', '代码中含空字节')
    cpp.keep_generated(old, new, info['file'])
    d = '\n'.join(difflib.unified_diff(old.split('\n'), new.split('\n'), 'before', 'after', lineterm='', n=2))
    out = {'file': info['file'], 'diff': d[:8000], **({'diff_truncated': True} if len(d) > 8000 else {}), **_report(old, new, info['file'])}
    if new == old or dry_run:
        return dict(out, written=False, note='修改后与原来相同，没有写入' if new == old else '只试算，没有写入')
    now = _write(file, new, info)
    if now['bom'] != info['bom']:
        out['note'] = '文件原来只有英文字符。加入中文后存为带签名的 UTF-8，否则中文 Windows 上的编译器会读错'
    rel = cpp.project_of(info['file'])
    return _done(cpp.project(rel) if rel else None, **out, written=True, sha256=cpp.load(file)[1]['sha256'])


def _skeleton(proj, name, text):
    if Path(name).suffix.lower() in cpp.HEADERS:
        return '#pragma once\n\n' if text is None else text
    head = f'#include "{proj["pch"]}"\n#pragma hdrstop\n\n' if proj['pch'] else ''
    own = Path(name).with_suffix('.h').name
    if text is None:
        return head + f'#include "{own}"\n\n'
    if proj['pch'] and not re.search(r'(?m)^\s*#\s*include\s*["<]%s[">]' % re.escape(proj['pch']), cpp.mask(text, strings=False)):
        return head + text          # the compiler refuses a source without the precompiled header (C1010)
    return text


@c.tool('cpp_file', '在 TwinCAT C++ 工程中增加、移除、改名源文件，并同步 .vcxproj 和 .filters。create 新建 .cpp/.h（自动加上工程的预编译头）；add 登记文件夹中已有的文件；remove 移除（文件放入 _trash，仍被引用时拒绝）；'
        'rename 改名并更新 #include。新建模块类用 cpp_project(action="add_module")。', ('action', 'project', 'name'),
        params={'action': c.S('操作', enum=('create', 'add', 'remove', 'rename')), 'project': c.S('.vcxproj 或工程文件夹'), 'name': c.S('文件名，如 Filter.cpp、Filter.h，可带子文件夹', 160),
                'content': c.S('create：文件内容，可选', CODE, min_len=0), 'new_name': c.S('rename：新文件名（同一文件夹、同类扩展名）', 80)}, group='workspace', readonly=False)
def cpp_file(action, project, name, content=None, new_name=None):
    ws.need_ws(project)
    found = _projects(project)
    if len(found) != 1:
        raise c.ToolError('AMBIGUOUS', '这里有多个 C++ 工程', '用 .vcxproj 指定：' + ', '.join(found[:20]))
    p = cpp.project(found[0])
    parts = name.replace('\\', '/').split('/')
    ext = Path(name).suffix.lower()
    if ext not in cpp.SOURCES or len(parts) > 4 or any(not re.fullmatch(r'[\w\-]{1,60}', x) for x in parts[:-1]) or not re.fullmatch(NAME, Path(parts[-1]).stem):
        raise c.ToolError('INVALID_ARGS', '文件名不合法：' + name, '字母、数字、下划线，扩展名 ' + ' '.join(sorted(cpp.SOURCES)))
    include, rel = '\\'.join(parts), fs.join(p['file'], '/'.join(parts))
    kind = 'ClInclude' if ext in cpp.HEADERS else 'ClCompile'
    known = next((x for x in p['items'] if x['file'] and x['file'].lower() == rel.lower() and x['kind'] in ('ClCompile', 'ClInclude')), None)
    path = fs.resolve(rel, must_exist=False, kinds=cpp.SOURCES)[1]
    if (content is not None and action != 'create') or (new_name and action != 'rename') or (action == 'rename' and not new_name):
        raise c.ToolError('INVALID_ARGS', 'content 只用于 create，new_name 只用于 rename 且必须给出')

    def save_project(rows):
        for f, text, info in rows:
            fs.save(f, text, info, kinds={'.vcxproj', '.filters'})

    if action in ('create', 'add'):
        if known:
            raise c.ToolError('OBJECT_EXISTS', '工程中已有这个文件：' + include, '修改内容用 cpp_edit')
        if path.exists() != (action == 'add'):
            raise c.ToolError('OBJECT_EXISTS' if path.exists() else 'FILE_NOT_FOUND', ('文件已在文件夹中，但没有登记：' if path.exists() else '文件夹中没有这个文件：') + rel, '用 action="add" 登记' if path.exists() else '用 action="create" 新建')
        rows = cpp.register(p, include, kind)
        out = {'file': rel, 'project': p['file'], 'registered_as': kind}
        if action == 'create':
            text = _skeleton(p, parts[-1], None if content is None else content.replace('\r\n', '\n'))
            if cpp.generated(text):
                raise c.ToolError('GENERATED_CODE', '新文件中不能带自动生成标记', '模块类用 cpp_project(action="add_module") 新建')
            _write(rel, text, None, create=True)
            out.update(_report('', text, rel), sha256=cpp.load(rel)[1]['sha256'])
        save_project(rows)
        return _done(p, **out)
    if not known:
        raise c.ToolError('OBJECT_NOT_FOUND', '工程中没有登记这个文件：' + include, '用 cpp_read(project=…) 查看文件')
    text, info = cpp.load(rel)
    if cpp.generated(text) or parts[-1].lower() == (p['pch'] or '').lower() or re.search(r'(?i)(ClassFactory|Interfaces|Services|Driver|Ctrl|W32|Version|resource|TcPch)\.', parts[-1]):
        raise c.ToolError('GENERATED_CODE', '这是模块或工程框架的文件，代码生成器和 XAE 要用到：' + include, '整个模块由用户在 XAE 中删除')
    users = []
    pat = re.compile(r'(?m)^([ \t]*#[ \t]*include[ \t]*["<])((?:[^">\n]*[/\\])?)%s(?=[">])' % re.escape(parts[-1]), re.I)
    for f in _sources(p):
        if f.lower() != rel.lower():
            t, i = cpp.load(f)
            if pat.search(t):
                users.append((f, t, i))
    if action == 'remove':
        if users:
            raise c.ToolError('IN_USE', '还有文件在引用它，没有移除：' + ', '.join(f for f, _, _ in users), '先用 cpp_edit 去掉 #include 和相关代码')
        rows = cpp.register(p, known['include'], known['kind'], remove=True)
        history.record(rel, deleting=True)
        dst = fs.AREAS['workspace'] / '_trash' / time.strftime('cpp_%Y%m%d_%H%M%S') / Path(*fs.split(rel)[1])
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(dst))
        save_project(rows)
        return _done(p, removed=rel, moved_to=dst.relative_to(c.ROOT).as_posix() if dst.is_relative_to(c.ROOT) else dst.name)
    if not re.fullmatch(NAME, Path(new_name).stem) or '/' in new_name or '\\' in new_name or (Path(new_name).suffix.lower() in cpp.HEADERS) != (ext in cpp.HEADERS) or Path(new_name).suffix.lower() not in cpp.SOURCES:
        raise c.ToolError('INVALID_ARGS', '新文件名不合法：' + new_name)
    new_include = '\\'.join(parts[:-1] + [new_name])
    new_rel = fs.join(p['file'], '/'.join(parts[:-1] + [new_name]))
    target = fs.resolve(new_rel, must_exist=False, kinds=cpp.SOURCES)[1]
    if target.exists():
        raise c.ToolError('OBJECT_EXISTS', '文件已存在：' + new_rel)
    rows = cpp.register(p, known['include'], known['kind'], remove=True)
    again = dict(p, text=rows[0][1])
    added = cpp.register(again, new_include, known['kind'])
    data = path.read_bytes()
    fs.write(target, new_rel, data, 'source')
    history.record(rel, deleting=True)
    path.unlink()
    save_project([added[0]])
    if len(rows) > 1:                    # the .filters entry keeps its folder
        f, _, i = rows[1]
        t = cpp.load_xml(f)[0].replace('\r\n', '\n')
        save_project([(f, re.sub(r'(?i)(<%s\s+Include=")%s(")' % (known['kind'], re.escape(known['include'])), lambda m: m[1] + new_include + m[2], t), i)])
    for f, t, i in users:
        _write(f, pat.sub(lambda m: m[1] + m[2] + new_name, t), i)
    return _done(p, renamed=rel, file=new_rel, includes_updated=[f for f, _, _ in users])


STEP = c.O({'op': c.S('add_variable 在数据区加变量 | add_area 加数据区 | add_parameter 加参数 | remove 删除参数、数据区或变量', enum=('add_variable', 'add_area', 'add_parameter', 'remove')),
            'name': c.S('名称', 60, pattern=NAME), 'area': c.S('变量所在的数据区，如 Inputs、Outputs', 60), 'type': c.S('add_variable/add_parameter：' + '、'.join(cpp.TYPES), 20),
            'elements': c.I('add_variable：数组元素个数，可选', 1, 4096), 'direction': c.S('add_area：input 输入、output 输出、standard 标准、internal 内部', enum=tuple(cpp.AREAS)),
            'default': c.S('add_parameter：默认值，可选', 60), 'comment': c.S('注释，可选', 200)}, ('op', 'name'))


@c.tool('cpp_module', '修改 TwinCAT C++ 模块的输入、输出、参数（写入工程的 .tmc）：加变量、加数据区、加参数、删除。全部步骤先核对再一次写入；之后用 cpp_project(action="codegen") 让 XAE 把它们写进源码，再编译。'
        '类型只支持基本类型；查看现有内容用 cpp_read(project=…)。', ('project', 'steps'),
        params={'project': c.S('.vcxproj 或工程文件夹'), 'module': c.S('模块名，如 CModule1；只有一个模块时可不给', 80), 'steps': c.A(STEP, '修改步骤', 50), 'dry_run': c.B('只返回差异，不写入，默认 false')},
        group='workspace', readonly=False)
def cpp_module(project, steps, module=None, dry_run=False):
    ws.need_ws(project)
    found = _projects(project)
    if len(found) != 1:
        raise c.ToolError('AMBIGUOUS', '这里有多个 C++ 工程', '用 .vcxproj 指定：' + ', '.join(found[:20]))
    p = cpp.project(found[0])
    rel = cpp.tmc_of(p)
    if not rel:
        raise c.ToolError('FILE_NOT_FOUND', '工程中没有模块描述文件（.tmc）', '先用 cpp_project(action="add_module") 新建模块')
    t = cpp.Tmc(rel).module(module)
    before, done = t.text, []
    need = {'add_variable': ('area', 'type'), 'add_area': ('direction',), 'add_parameter': ('type',), 'remove': ()}
    more = {'add_variable': ('elements', 'comment'), 'add_area': (), 'add_parameter': ('default', 'comment'), 'remove': ('area',)}
    for i, s in enumerate(steps, 1):
        op = s['op']
        miss, extra = [k for k in need[op] if s.get(k) is None], [k for k in s if k not in ('op', 'name') + need[op] + more[op]]
        try:
            if miss or extra:
                raise c.ToolError('INVALID_ARGS', ('缺少 ' + ', '.join(miss) if miss else '') + (' 不使用 ' + ', '.join(extra) if extra else ''))
            if op == 'add_area':
                done.append(t.add_area(s['name'], s['direction']))
            elif op == 'add_variable':
                done.append(t.add_variable(s['area'], s['name'], s['type'], s.get('elements'), s.get('comment')))
            elif op == 'add_parameter':
                done.append(t.add_parameter(s['name'], s['type'], s.get('default'), s.get('comment')))
            else:
                done.append(t.remove(s['name'], s.get('area')))
        except c.ToolError as e:
            raise c.ToolError(e.code, f'第 {i} 步（{op}）：{e.error}', (e.hint + '；' if e.hint else '') + '没有修改任何内容', step=i, **e.extra)
    d = '\n'.join(difflib.unified_diff(before.split('\n'), t.text.split('\n'), 'before', 'after', lineterm='', n=1))
    out = {'file': rel, 'steps': done, 'diff': d[:8000]}
    if dry_run:
        return dict(out, written=False, note='只试算，没有写入')
    _, sha = fs.save(rel, t.text, t.info)
    ws.touched()
    return dict(out, written=True, sha256=sha, next=f'cpp_project(action="codegen", project="{p["name"]}") → cpp_edit 使用新成员 → cpp_project(action="build", project="{p["name"]}")',
                note='删除过的变量或参数如果还在自己的代码里使用，编译会报错；用 cpp_read(search=…) 查找')
