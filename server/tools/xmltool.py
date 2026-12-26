"""L1: read and change the project files that are not PLC code - .plcproj, .tsproj, .TcTTO, .TcVMO, .TcGTLO, .sln and the like.
Text is replaced exactly; the result must still be a valid file of its kind; every change can be undone with workspace_undo."""
import difflib, re
import common as c
from lib import fs, plcproj, tcobj
from tools import workspace as ws

READ = {'.plcproj', '.tsproj', '.xti', '.sln', '.tctto', '.tcvmo', '.tcgtlo', '.tctlo', '.tcipo', '.tcscopex', '.tcvis', '.tmc', '.xml', '.splcproj', '.sal', '.sds'}
WRITE = {'.plcproj', '.tsproj', '.xti', '.sln', '.tctto', '.tcvmo', '.tcgtlo', '.tctlo', '.tcipo', '.tcscopex', '.xml'}
# Things that would run a program while XAE loads or builds the project.
_RUNS = re.compile(r'(?i)<\s*(Target|Import|UsingTask|Exec|PreBuildEvent|PostBuildEvent|PreLinkEvent|CustomBuild\w*)\b|<!(?:DOCTYPE|ENTITY)')
_SAFE = re.compile(r'(?i)TwinSAFE|TISC\^|\.splcproj|SafetyProject')
CODE = 60000


def view(file, start=None, end=None, find=None, limit=12000):
    _, p, rel = fs.resolve(file)
    if p.suffix.lower() not in READ:
        raise c.ToolError('NOT_A_SOURCE', '这个工具只读工程文件：' + ' '.join(sorted(READ)), 'PLC 代码用 plc_read，C++ 用 cpp_read')
    text, digest = fs.load(rel)
    rows = text.replace('\r\n', '\n').split('\n')
    out = {'file': rel, 'sha256': digest, 'kind': p.suffix.lower()[1:], 'total_lines': len(rows)}
    if find:
        hits = [i + 1 for i, l in enumerate(rows) if find.lower() in l.lower()]
        return dict(out, matches=[{'line': i, 'text': rows[i - 1].strip()[:400]} for i in hits[:200]], match_count=len(hits))
    a = start or 1
    if a > len(rows):
        raise c.ToolError('INVALID_ARGS', f'文件只有 {len(rows)} 行')
    b, size, got = min(end or len(rows), len(rows)), 0, []
    for l in rows[a - 1:b]:
        size += len(l) + 1
        if size > limit and got:
            break
        got.append(l[:limit])
    last = a + len(got) - 1
    return dict(out, start=a, end=last, text='\n'.join(got), **({'truncated': True, 'next': f'start={last + 1} 继续读'} if last < b else {}))


def _check(rel, old, new):
    low = rel.lower()
    added = {m[0].lower() for m in _RUNS.finditer(new)} - {m[0].lower() for m in _RUNS.finditer(old)}
    if added or len(_RUNS.findall(new)) > len(_RUNS.findall(old)):
        raise c.ToolError('NOT_ALLOWED', '修改会加入编译时执行程序的内容（Target、Import、Exec 等），没有写入', '这类内容由工程师在 XAE 中处理')
    if low.endswith('.sln'):
        if 'Microsoft Visual Studio Solution File' not in new or len(re.findall(r'(?m)^Project\(', new)) != len(re.findall(r'(?m)^EndProject\s*$', new)):
            raise c.ToolError('CHECK_FAILED', '修改后不是有效的解决方案文件，没有写入', '')
        return
    try:
        a, b = tcobj.tree(old), tcobj.tree(new)
    except c.ToolError as e:
        raise c.ToolError('CHECK_FAILED', '修改后不是有效的 XML，没有写入：' + e.error, '检查标签是否成对、& 和 < 是否转义')
    if a.tag != b.tag:
        raise c.ToolError('CHECK_FAILED', '根元素变了，没有写入')
    if low.endswith('.plcproj'):
        inc = [x['include'].lower() for x in plcproj.info(new)['compiles']]
        twice = sorted({x for x in inc if inc.count(x) > 1})
        if twice:
            raise c.ToolError('CHECK_FAILED', '同一个文件登记了两次，没有写入：' + '、'.join(twice[:5]))
    if low.endswith('.tctto'):
        tcobj.parse(new)


@c.tool('project_file', '读取或修改工程文件的原文：.plcproj .tsproj .xti .sln .TcTTO .TcVMO .TcGTLO .TcTLO .TcIPO .TcScopeX。read 按行读，find 查找含某段文字的行；replace 把一段原文换成新文字（可多处，全部成功才写入）。'
        '写入前检查 XML 有效、根元素不变、没有重复登记，可用 workspace_undo 撤销。有专门工具的事优先用专门工具（库 plc_library、任务 plc_task_file、代码 plc_edit、画面 visu_edit）。TwinSAFE 只读。',
        ('file',), params={'file': c.S('文件相对路径；replace 只能改 workspace/…', 400), 'action': c.S('read（默认）、find 或 replace', enum=('read', 'find', 'replace')),
                           'start': c.I('read：起始行，默认 1', 1), 'end': c.I('read：结束行', 1), 'find': c.S('find：要找的文字，不分大小写', 400),
                           'edits': c.A(c.O({'old': c.S('原文，必须完全一致，可以多行', CODE), 'new': c.S('新文字，空为删除', CODE, min_len=0), 'count': c.I('old 应出现的次数，默认 1；不符时不修改', 1, 1000)}, ('old', 'new')), 'replace：按顺序执行', 50),
                           'dry_run': c.B('replace：只看差异，不写入')}, group='workspace', readonly=False)
def project_file(file, action='read', start=None, end=None, find=None, edits=None, dry_run=False):
    if action == 'read':
        return view(file, start, end)
    if action == 'find':
        if not find:
            raise c.ToolError('INVALID_ARGS', 'find 需要 find')
        return view(file, find=find)
    if not edits:
        raise c.ToolError('INVALID_ARGS', 'replace 需要 edits')
    ws.need_ws(file)
    _, p, rel = fs.resolve(file)
    if p.suffix.lower() not in WRITE:
        raise c.ToolError('SAFETY_READ_ONLY' if p.suffix.lower() in ('.splcproj', '.sal', '.sds') else 'NOT_ALLOWED', '这种文件不能用本工具修改：' + p.suffix, '画面用 visu_edit，代码用 plc_edit；.tmc 由编译生成')
    text, _, info = fs.load(rel, meta=True)
    old = new = text.replace('\r\n', '\n')
    for i, e in enumerate(edits, 1):
        a, b, n = e['old'].replace('\r\n', '\n'), e['new'].replace('\r\n', '\n'), new.count(e['old'].replace('\r\n', '\n'))
        want = e.get('count') or 1
        if n != want:
            first = next((l for l in a.split('\n') if l.strip()), a).strip()
            near = [{'line': k + 1, 'text': l.strip()[:300]} for k, l in enumerate(new.split('\n')) if first and first.lower() in l.lower()][:5]
            raise c.ToolError('OBJECT_NOT_FOUND' if not n else 'AMBIGUOUS', f'第 {i} 处：原文出现 {n} 次，应为 {want} 次，没有修改', '用 action="read" 照抄原文（含缩进），或给出 count', near=near)
        # The changed text itself and the element around it must have nothing to do with TwinSAFE.
        at = new.index(a)
        if _SAFE.search(a + b) or p.suffix.lower() == '.xti' and _SAFE.search(new[:3000]) or _SAFE.search(new[new.rfind('\n', 0, at) + 1:at]):
            raise c.ToolError('SAFETY_READ_ONLY', f'第 {i} 处涉及 TwinSAFE，没有修改', '安全功能由有资质的工程师在 XAE 的安全编辑器中修改')
        new = new.replace(a, b)
    if new == old:
        raise c.ToolError('NO_CHANGES', '修改前后相同')
    _check(rel, old, new)
    diff = list(difflib.unified_diff(old.split('\n'), new.split('\n'), 'before', 'after', lineterm='', n=1))[:200]
    if dry_run:
        return {'dry_run': True, 'file': rel, 'diff': '\n'.join(diff)[:12000]}
    _, digest = fs.save(rel, new, info)
    ws.touched()
    return {'file': rel, 'sha256': digest, 'edits': len(edits), 'diff': '\n'.join(diff)[:12000], 'next': 'xae_build 会先重新加载工程再编译；不对时用 workspace_undo'}
