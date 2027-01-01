"""Checks of a whole project and of this service itself: what is missing for a hand-over, what was left behind, which tools are really reachable."""
import hashlib, importlib.util, inspect, json, os, re, socket, struct, sys, time
from pathlib import Path
import common as c
from lib import fs, loadcheck, offline, plclibs, plcproj, st, tables, tcobj, tsx
from tools import analysis, automation, system
from tools.projects import find_plcproj

L = tcobj.local
SKIP = {'.vs', '_boot', '_compileinfo', '_libraries', '_export', '_trash', '.git', 'bin', 'obj'}
BUILT = {'.tmc', '.tpy', '.suo', '.user', '.bak', '.~u', '.tclrs', '.compileinfo', '.app', '.crc', '.occ', '.oce', '.ocm', '.log', '.autostart'}
SOURCE = {'.tcpou', '.tcgvl', '.tcdut', '.tcio', '.tcitf', '.tctto', '.plcproj', '.tsproj', '.xti', '.sln', '.tcvis', '.tcvmo', '.tcgtlo', '.tctlo', '.tcipo', '.tcscopex', '.tcmproj', '.vcxproj', '.cpp', '.h', '.splcproj', '.sal', '.sds'}
ABSOLUTE = re.compile(r'(?<![\w/\\])(?:[A-Za-z]:[\\/](?![\\/])|\\\\[\w.-]+\\)[^"\'<>|*?\r\n;,]{0,200}')
OUTSIDE = re.compile(r'(?:Include|PrjFilePath|File|FileName|Path|HintPath)\s*=\s*"([^"]+)"')
LEFT = (('仿真开关', r'(?:b|x|f_?)?(?:is|use|en|enable)?_?(?:sim(?:ulation|ulate|ulated|mode)?|demo|mock|virtual)(?:mode|active|enable|on|_\w*)?\d*'), ('调试或旁路开关', r'(?:b|x)?_?(?:debug|bypass|override_?safety|skip|ignore|force|test(?:mode)?|temp|tmp|dummy)\w*'))


def _folder(project):
    """(solution or project file, folder of the whole solution)."""
    rel = project
    if project.lower().endswith('.plcproj'):
        p = fs.resolve(project)[1]
        for up in list(p.parents)[:3]:
            s = [x for x in up.glob('*.sln')]
            if len(s) == 1 and not fs.linked(s[0]):
                try:
                    rel = fs.rel_of(s[0])
                except c.ToolError:
                    pass
                break
    return rel, fs.resolve(rel)[1].parent


def _files(root):
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP and not fs.linked(Path(base) / d))
        for n in sorted(names):
            p = Path(base) / n
            if not n.startswith('~$') and not fs.linked(p):
                yield p


def fingerprint(root):
    """Hash of every source file, with line ends made equal, so that two copies of the same project agree."""
    rows = {}
    for p in _files(root):
        if p.suffix.lower() in BUILT or p.name.startswith('.'):
            continue
        b = p.read_bytes()
        rows[p.relative_to(root).as_posix()] = hashlib.sha256(b.replace(b'\r\n', b'\n') if p.suffix.lower() in SOURCE | {'.csv', '.json', '.st', '.txt', '.xml'} else b).hexdigest()
    return hashlib.sha256('\n'.join(f'{k}:{v}' for k, v in sorted(rows.items())).encode()).hexdigest(), rows


def _versions(root, rel):
    out, find = {'solutions': [], 'tsproj': [], 'plc': []}, []
    for p in _files(root):
        low = p.suffix.lower()
        try:
            if low == '.sln':
                t = fs.text_of(p)
                m = re.search(r'VisualStudioVersion\s*=\s*([\d.]+)', t)
                out['solutions'].append({'file': p.relative_to(root).as_posix(), 'shell': m[1] if m else None})
            elif low == '.tsproj':
                a = re.search(r'<TcSmProject\b[^>]*>', fs.text_of(p))
                g = lambda k: (m[1] if a and (m := re.search(rf'\b{k}="([^"]*)"', a[0])) else None)
                out['tsproj'].append({'file': p.relative_to(root).as_posix(), 'tc_version': g('TcVersion'), 'pinned': g('TcVersionFixed') == 'true'})
            elif low == '.plcproj':
                t = fs.text_of(p)
                i = plcproj.info(t)
                m = re.search(r'<ProgramVersion>([^<]+)<', t)
                fixed = {x['name'].split(',')[0].strip().lower(): x['resolution'] for x in i['libraries'] if x['kind'] == 'PlaceholderResolution'}
                libs = []
                for x in i['libraries']:
                    if x['kind'] == 'PlaceholderResolution':
                        continue
                    want = fixed.get(x['name'].split(',')[0].strip().lower()) or x['resolution'] or x['name']
                    ver = re.search(r',\s*([\d.]+|\*)\s*(?:\(|$)', want)
                    libs.append({'name': x['name'].split(',')[0].strip(), 'requested': want, 'version': ver[1] if ver else None, 'floating': not ver or ver[1] == '*'})
                out['plc'].append({'file': p.relative_to(root).as_posix(), 'program_version': m[1] if m else None, 'libraries': libs})
        except (OSError, c.ToolError) as e:
            find.append({'level': 'error', 'kind': '读不了', 'file': p.relative_to(root).as_posix(), 'message': str(getattr(e, 'error', e))[:200]})
    here = {}
    for x in out['plc']:
        for q in x['libraries']:
            if q['name'] not in here:
                try:
                    here[q['name']] = sorted({r['version'] for r in plclibs.installed(q['name'])})
                except Exception:
                    here[q['name']] = []
            if here[q['name']]:
                q['installed_here'] = here[q['name']]
                if not q['floating'] and q['version'] not in here[q['name']]:
                    find.append({'level': 'warning', 'kind': '库版本', 'file': x['file'], 'message': f'{q["name"]} 固定为 {q["version"]}，本机没有这个版本（有：{"、".join(here[q["name"]])}）'})
            if q['floating']:
                find.append({'level': 'info', 'kind': '库版本', 'file': x['file'], 'message': f'{q["name"]} 没有固定版本，换电脑后可能解析到别的版本；用 plc_library_lock 固定'})
    return out, find


def _paths(root):
    find = []
    names = {p.relative_to(root).as_posix().lower() for p in _files(root)}
    for p in _files(root):
        low, at = p.suffix.lower(), p.relative_to(root).as_posix()
        if low not in SOURCE or p.stat().st_size > 32 << 20:
            continue
        t = fs.text_of(p)
        for m in list(ABSOLUTE.finditer(t))[:20]:
            line = t.count('\n', 0, m.start()) + 1
            code = low in ('.tcpou', '.tcgvl', '.tcdut')
            if re.match(r'(?i)https?:', t[max(0, m.start() - 6):m.end()]):
                continue
            find.append({'level': 'info' if code else 'warning', 'kind': '绝对路径', 'file': at, 'line': line, 'message': m[0][:160] + ('（代码中的运行时路径，核对目标机上是否存在）' if code else '（工程文件引用了本机路径，换电脑后会失效）')})
        if low in ('.plcproj', '.tsproj', '.sln', '.xti', '.tcgtlo', '.tctlo', '.tcipo', '.tcvmo'):
            refs = [m[1] for m in OUTSIDE.finditer(t)] + (re.findall(r'(?m)^Project\("[^"]*"\)\s*=\s*"[^"]*",\s*"([^"]+)"', t) if low == '.sln' else []) + (re.findall(r'"([^"\r\n]+\.(?:bmp|png|jpe?g|svg|gif|csv|xml|txt))"', t, re.I) if low == '.tcipo' else [])
            for x in dict.fromkeys(refs):
                if re.match(r'(?i)[a-z]:|https?:|%|\$', x) or not re.search(r'\.\w{1,8}$', x) or x.lower().endswith(tuple(BUILT)):
                    continue
                q = os.path.normpath(os.path.join(os.path.dirname(at), x.replace('\\', '/'))).replace('\\', '/')
                if q.startswith('..'):
                    find.append({'level': 'warning', 'kind': '工程外的文件', 'file': at, 'message': x + '（不在方案文件夹内，归档时容易漏掉）'})
                elif q.lower() not in names and (low != '.xti' or x.lower().endswith('.xti')):
                    find.append({'level': 'error', 'kind': '缺文件', 'file': at, 'message': x + '（被引用，但不存在）'})
    return find


def _leftovers(root):
    """Switches for simulation, debugging and bypassing that are on in the source, and inputs that the program writes."""
    find = []
    for p in _files(root):
        if p.suffix.lower() not in ('.tcpou', '.tcgvl'):
            continue
        at = p.relative_to(root).as_posix()
        try:
            o = tcobj.parse(fs.text_of(p))
        except (c.ToolError, UnicodeDecodeError):
            continue
        for label, part, text in analysis._parts(at, o):
            clean = st.clean(text)
            for i, line in enumerate(clean.splitlines(), 1):
                m = re.search(r'\b(\w+)\s*(?:AT\s*%[\w.*]+\s*)?:\s*BOOL\s*:=\s*TRUE\b', line, re.I) if part == 'declaration' else re.match(r'\s*((?:\w+\.)*\w+)\s*:=\s*TRUE\s*;', line, re.I)
                if m:
                    k = next((n for n, pat in LEFT if re.fullmatch(pat, m[1].split('.')[-1], re.I)), None)
                    if k:
                        find.append({'level': 'warning', 'kind': k, 'file': at, 'object': o.get('name'), 'line': i, 'message': line.strip()[:160], 'about': '初值为 TRUE，上电就生效' if part == 'declaration' else '程序中固定置位'})
            for m in re.finditer(r'\{warning disable[^}]*\}', text, re.I):
                find.append({'level': 'info', 'kind': '关闭的编译警告', 'file': at, 'line': text.count('\n', 0, m.start()) + 1, 'message': m[0]})
    return find


def _written_inputs(rel):
    """%I variables that the program writes: usually feedback left over from a simulation."""
    find = []
    try:
        _, _, objs, _ = analysis._objects(rel)
    except c.ToolError:
        return find
    ins = {}
    for r, o in objs:
        for v in st.vars_of(o.get('declaration') or ''):
            if str(v.get('at') or '').upper().startswith('%I'):
                ins[(o['name'] + '.' + v['name']) if o['tag'] == 'GVL' else v['name']] = r
    for n, r in ins.items():
        for h in analysis.xref(rel, n, qualified=False)['hits']:
            if h['kind'] == 'write' and (('.' in n) or h['file'] == r):
                find.append({'level': 'warning', 'kind': '写了输入变量', 'file': h['file'], 'object': h['object'], 'line': h['line'], 'message': h['code'], 'about': '输入变量由现场提供，程序写入多半是仿真反馈残留'})
    return find


@c.tool('project_audit', '交付、归档或换电脑前检查整个工程：版本（XAE、TwinCAT、每个库是否固定、本机有没有）、缺少的文件、绝对路径、方案文件夹外的引用、归档会漏掉的内容，以及留在程序里的仿真/调试/旁路开关和被程序写入的输入变量；同时算出全部源文件的指纹。'
        'baseline 给另一份工程或以前保存的检查结果时，列出两次之间的差异（源文件、库版本、工具版本）。只读。', ('project',),
        params={'project': c.S('.sln、.tsproj 或 .plcproj'), 'baseline': c.S('另一份工程的 .sln/.tsproj，或以前返回的 saved 文件名（output/state/audit_….json）'), 'save': c.B('保存这次结果，供以后比较'), 'limit': c.I('每类最多返回的条数，默认 100', 1, 2000)}, group='project')
def project_audit(project, baseline=None, save=False, limit=100):
    rel, root = _folder(project)
    total, rows = fingerprint(root)
    ver, find = _versions(root, rel)
    find += _paths(root) + _leftovers(root)
    if rel.lower().endswith('.sln'):
        have = {(f['kind'], f['file']) for f in find}
        find += [{'level': 'error' if x['blocks'] else 'warning', 'kind': '加载', 'file': x['file'], 'message': x['problem']} for x in loadcheck.check(rel) if ('缺文件', x['file']) not in have]
    for p in _files(root):
        if p.suffix.lower() == '.plcproj':
            try:
                find += _written_inputs(fs.rel_of(p))
            except c.ToolError:
                pass
    kinds = {}
    for n in rows:
        e = Path(n).suffix.lower()
        kinds[e or '(无扩展名)'] = kinds.get(e or '(无扩展名)', 0) + 1
    pick = lambda *e: [n for n in rows if n.lower().endswith(e)]
    data = {'project': rel, 'fingerprint': total, 'files': len(rows), 'versions': ver, 'mcp_version': c.VERSION, 'python': sys.version.split()[0]}
    scope = {'plc_archive_tpzip': '只含一个 PLC 工程和它引用的库', 'twincat_archive_tszip': 'TwinCAT 工程（PLC、IO、轴、任务），不含方案里的 Scope、HMI、安全工程',
             'whole_solution': 'workspace_export 打包整个方案文件夹', 'not_in_any': [x for x in ('现场设备的 ESI 文件（TwinCAT\\3.1\\Config\\Io\\EtherCAT）', 'TwinCAT 授权', '驱动器内部参数', '目标机上的路由和引导工程')],
             'beside_the_twincat_project': {'scope': pick('.tcscopex', '.tcmproj'), 'hmi': pick('.hmiproj'), 'safety': pick('.splcproj'), 'images': pick('.png', '.bmp', '.jpg', '.jpeg', '.svg', '.gif')[:50], 'data': pick('.csv', '.json', '.xlsx')[:50]}}
    out = dict(data, file_types=dict(sorted(kinds.items())), counts={k: sum(1 for f in find if f['level'] == k) for k in ('error', 'warning', 'info')}, archive_scope=scope)
    grp = {}
    for f in find:
        grp.setdefault(f['kind'], []).append({k: v for k, v in f.items() if k != 'kind'})
    out['findings'] = {k: v[:limit] for k, v in grp.items()}
    out['not_visible_here'] = ['在线强制值不保存在工程里：登录后在 XAE 的“强制”列表中由工程师核对', '驱动器和控制器中的当前值要在现场读回比较']
    if baseline:
        if baseline.lower().endswith('.json'):
            n = Path(baseline.replace('\\', '/')).name
            p = c.output_dir() / 'state' / n
            if not re.fullmatch(r'audit_[\w-]+\.json', n) or not p.is_file():
                raise c.ToolError('FILE_NOT_FOUND', '没有这份检查结果：' + baseline)
            old = json.loads(p.read_text(encoding='utf-8'))
        else:
            r0, b0 = _folder(baseline)
            t0, h0 = fingerprint(b0)
            old = {'project': r0, 'fingerprint': t0, 'versions': _versions(b0, r0)[0], 'hashes': h0, 'mcp_version': c.VERSION, 'python': data['python']}
        h0 = old['hashes']
        lib = lambda v: {(x['file'], q['name']): q['requested'] for x in v['plc'] for q in x['libraries']}
        a, b = lib(old['versions']), lib(ver)
        env = [{'item': k, 'before': x, 'after': y} for k, x, y in (('TwinCAT 版本', [t['tc_version'] for t in old['versions']['tsproj']], [t['tc_version'] for t in ver['tsproj']]), ('方案的 Shell 版本', [t['shell'] for t in old['versions']['solutions']], [t['shell'] for t in ver['solutions']]),
                                                                       ('MCP 版本', old.get('mcp_version'), c.VERSION), ('Python 版本', old.get('python'), data['python'])) if x != y]
        out['compare'] = {'with': old['project'], 'same': old['fingerprint'] == total and not env, 'same_source': old['fingerprint'] == total, 'added': sorted(set(rows) - set(h0))[:limit], 'removed': sorted(set(h0) - set(rows))[:limit], 'changed': sorted(k for k in rows if k in h0 and rows[k] != h0[k])[:limit],
                          'libraries': [{'plc': k[0], 'library': k[1], 'before': a.get(k), 'after': b.get(k)} for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)], 'environment': env}
    if save:
        d = c.output_dir() / 'state'
        d.mkdir(exist_ok=True)
        n = f'audit_{time.strftime("%Y%m%d_%H%M%S")}_{total[:8]}.json'
        (d / n).write_text(json.dumps(dict(data, hashes=rows), ensure_ascii=False), encoding='utf-8')
        out['saved'] = 'output/state/' + n
    out['evidence'] = 'SOURCE_ONLY'
    return out


# ------------------------------------------------------------------ point table
HEAD = {'tag': ('tag', '变量', '名称', 'name', 'symbol', '信号名'), 'terminal': ('terminal', '端子', '地址', 'address', '通道', 'channel'), 'direction': ('direction', '方向', 'io', 'i/o', '类型io', '输入输出'), 'type': ('type', '数据类型', '类型'), 'polarity': ('polarity', '极性', '常开常闭', 'no/nc', '接点'), 'comment': ('comment', '说明', '描述', '注释', '备注', '功能')}
DIR = {**dict.fromkeys(('di', 'ai', 'i', 'in', 'input', '输入', '数字输入', '模拟输入'), 'in'), **dict.fromkeys(('do', 'ao', 'q', 'o', 'out', 'output', '输出', '数字输出', '模拟输出'), 'out')}


def _points(file, rows):
    if (file is None) == (rows is None):
        raise c.ToolError('INVALID_ARGS', 'file 和 rows 二选一')
    if file:
        t = tables.load(file)
        by = {}
        for k, names in HEAD.items():
            for x in t['columns']:
                n = x['name'].strip().lower()
                if n in names or any(n.startswith(q) for q in names if len(q) > 2):
                    by.setdefault(k, x)
                    break
        miss = [k for k in ('tag', 'direction') if k not in by]
        if miss:
            raise c.ToolError('INVALID_ARGS', '点表缺少列：' + '、'.join(miss), '认识的列名：' + '；'.join(f'{k}={"/".join(v[:3])}' for k, v in HEAD.items()))
        rows = [{k: ('' if x['v'][i] is None or x['v'][i] != x['v'][i] else str(int(x['v'][i])) if isinstance(x['v'][i], float) and x['v'][i].is_integer() else str(x['v'][i])).strip() for k, x in by.items()} for i in range(t['rows'])]
    out, bad = [], []
    tags, terms = {}, {}
    for i, r in enumerate(rows, 2 if file else 1):
        r = {k: str(v).strip() for k, v in r.items()}
        d = DIR.get(r.get('direction', '').lower())
        typ = (r.get('type') or ('INT' if r.get('direction', '').lower() in ('ai', 'ao', '模拟输入', '模拟输出') else 'BOOL')).upper()
        pol = r.get('polarity', '').lower()
        owner, _, short = r.get('tag', '').rpartition('.')
        q = {'row': i, 'tag': short, 'owner': owner,  'terminal': r.get('terminal') or None, 'direction': d, 'type': typ, 'inverted': pol in ('nc', '常闭', '反', '取反', 'low', 'active low', '低有效', '-', '负'), 'comment': r.get('comment', '')}
        if not re.fullmatch(r'[A-Za-z_]\w{0,60}', q['tag']) or owner and not re.fullmatch(r'[A-Za-z_]\w*(\.[A-Za-z_]\w*)*', owner):
            bad.append({'row': i, 'tag': q['tag'], 'problem': '变量名为空或含有不允许的字符'})
        elif r['tag'].lower() in tags:
            bad.append({'row': i, 'tag': r['tag'], 'problem': f'和第 {tags[r["tag"].lower()]} 行重名'})
        tags.setdefault(r.get('tag', '').lower(), i)
        if d is None:
            bad.append({'row': i, 'tag': q['tag'], 'problem': '方向不明确：' + (r.get('direction') or '空')})
        t = (q['terminal'] or '').lower()
        if not t:
            bad.append({'row': i, 'tag': q['tag'], 'problem': '没有物理端子（漏接）'})
        elif t in terms:
            bad.append({'row': i, 'tag': q['tag'], 'problem': f'端子 {q["terminal"]} 已被第 {terms[t]} 行使用（错接或重复）'})
        terms.setdefault(t, i)
        m = re.search(r'(?i)\bE[LPK][\s-]?([12345])\d{3}', q['terminal'] or '')
        if m and d and {'1': 'in', '2': 'out', '3': 'in', '4': 'out', '5': 'in'}[m[1]] != d:
            bad.append({'row': i, 'tag': q['tag'], 'problem': f'方向冲突：端子 {m[0]} 是{"输入" if d == "out" else "输出"}，表中写的是{"输出" if d == "out" else "输入"}'})
        if q['type'] == 'BOOL' and m and m[1] in '34':
            bad.append({'row': i, 'tag': q['tag'], 'problem': '模拟量端子不能用 BOOL'})
        out.append(q)
    return out, bad


@c.tool('io_points', '用电气点表（.csv/.xlsx 或直接给行）生成并核对 PLC 的 I/O 变量：检查重名、漏接、同一端子重复使用、输入输出方向冲突；action="generate" 返回带 AT %I*/%Q* 的 GVL、极性换算程序和变量到端子的链接清单（不写文件）；'
        'action="check" 时和工程比较：点表有而工程没有、方向或类型不同、没有链接、输出被多处写入。', ('action',),
        params={'action': c.S('', 10, ('generate', 'check')), 'file': c.S('点表文件，列名如 变量、端子、方向、类型、极性、说明'), 'rows': c.A(c.O({k: c.S('', 200, min_len=0) for k in HEAD}, ('tag', 'direction')), '点表的行', 2000), 'project': c.S('check：.plcproj'), 'system': c.S('check：.sln 或 .tsproj，用来核对链接'),
                'gvl': c.S('生成的 GVL 名，默认 GVL_IO', 60, pattern=r'[A-Za-z_]\w*')}, group='project')
def io_points(action, file=None, rows=None, project=None, system=None, gvl='GVL_IO'):
    pts, bad = _points(file, rows)
    out = {'points': len(pts), 'inputs': sum(p['direction'] == 'in' for p in pts), 'outputs': sum(p['direction'] == 'out' for p in pts), 'problems': bad}
    if action.lower() == 'generate':
        if any('方向' in b['problem'] or '重名' in b['problem'] or '不允许' in b['problem'] for b in bad):
            return dict(out, result='FAIL', next='先改正点表中的重名和方向问题，没有生成代码')
        other = sorted({p['owner'] for p in pts if p['owner'] and p['owner'].split('.')[-1].lower() != gvl.lower()})
        if other:
            raise c.ToolError('INVALID_ARGS', f'点表里的变量属于 {"、".join(other)}，这次生成的是 {gvl}', '点表只写变量名，或用 gvl 给出同一个名称')
        note = lambda p: f'// {p["comment"]}' + (f'；端子 {p["terminal"]}' if p['terminal'] else '；端子待定') + ('；常闭，逻辑取反' if p['inverted'] else '')
        raw = lambda p: p['tag'] + '_Raw' if p['inverted'] else p['tag']
        dec = "{attribute 'qualified_only'}\nVAR_GLOBAL\n" + ''.join(f'    {raw(p)} AT %{"I" if p["direction"] == "in" else "Q"}* : {p["type"]};  {note(p)}\n' + (f'    {p["tag"]} : {p["type"]};  // 逻辑信号：TRUE 表示条件成立\n' if p['inverted'] else '') for p in pts) + 'END_VAR\n'
        i = ''.join(f'{gvl}.{p["tag"]} := NOT {gvl}.{raw(p)};\n' for p in pts if p['inverted'] and p['direction'] == 'in' and p['type'] == 'BOOL')
        o = ''.join(f'{gvl}.{raw(p)} := NOT {gvl}.{p["tag"]};\n' for p in pts if p['inverted'] and p['direction'] == 'out' and p['type'] == 'BOOL')
        prog = {'PRG_IoIn': i, 'PRG_IoOut': o}
        return dict(out, result='PASS' if not bad else 'WARNING', gvl={'kind': 'GVL', 'name': gvl, 'declaration': dec}, programs=[{'kind': 'PROGRAM', 'name': n, 'declaration': f'PROGRAM {n}\nVAR\nEND_VAR\n', 'implementation': t, 'call': '任务开头调用' if n == 'PRG_IoIn' else '任务结尾调用'} for n, t in prog.items() if t],
                    links=[{'variable': f'{gvl}.{raw(p)}', 'terminal': p['terminal'], 'direction': p['direction']} for p in pts], next='用 plc_change 写入工程；链接用 xae_batch 的 link，端子路径以 xae_tree 读到的为准')
    if not project:
        raise c.ToolError('INVALID_ARGS', 'check 需要 project')
    pp = find_plcproj(project)
    _, _, objs, _ = analysis._objects(pp)
    have = {}
    for r, o in objs:
        for v in st.vars_of(o.get('declaration') or ''):
            if v.get('at'):
                have[(o['name'] + '.' + v['name']).lower()] = have[v['name'].lower()] = {'path': o['name'] + '.' + v['name'], 'type': v['type'], 'dir': 'in' if str(v['at']).upper().startswith('%I') else 'out', 'gvl': o['tag'] == 'GVL'}
    linked = None
    if system:
        linked = {}
        for a, va, b, vb in tsx.Config(system).links():
            for own, var, other, ov in ((a, va, b, vb), (b, vb, a, va)):
                if own.upper().startswith('TIPC'):
                    linked[var.split('^')[-1].lower()] = (other + '^' + ov)
    more, table = [], []
    for p in pts:
        pre = p['owner'].split('.')[-1].lower() + '.' if p['owner'] else ''
        v = have.get(pre + (p['tag'] + '_raw').lower()) or have.get(pre + p['tag'].lower())
        row = {'tag': p['tag'], 'terminal': p['terminal'], 'variable': v['path'] if v else None}
        if v is None:
            more.append({'row': p['row'], 'tag': p['tag'], 'problem': '工程里没有这个 I/O 变量'})
        else:
            if p['direction'] and v['dir'] != p['direction']:
                more.append({'row': p['row'], 'tag': p['tag'], 'problem': '方向冲突：点表是' + ('输入' if p['direction'] == 'in' else '输出') + '，工程里相反'})
            if v['type'].upper() != p['type']:
                more.append({'row': p['row'], 'tag': p['tag'], 'problem': f'类型不同：点表 {p["type"]}，工程 {v["type"]}'})
            if linked is not None:
                row['linked_to'] = linked.get(v['path'].lower())
                if row['linked_to'] is None:
                    more.append({'row': p['row'], 'tag': p['tag'], 'problem': '没有链接到端子'})
            if v['dir'] == 'out':
                w = [h for h in analysis.xref(pp, v['path'] if v['gvl'] else p['tag'], qualified=False)['hits'] if h['kind'] == 'write']
                row['writers'] = [f'{h["object"]}{"." + h["member"] if h["member"] else ""}:{h["line"]}' for h in w]
                if len({(h['object'], h['member']) for h in w}) > 1:
                    more.append({'row': p['row'], 'tag': p['tag'], 'problem': '输出在多个对象里被写入：' + '、'.join(row['writers'])})
            else:
                w = [h for h in analysis.xref(pp, v['path'] if v['gvl'] else p['tag'], qualified=False)['hits'] if h['kind'] == 'write']
                if w:
                    more.append({'row': p['row'], 'tag': p['tag'], 'problem': '程序写了输入变量：' + '、'.join(f'{h["object"]}:{h["line"]}' for h in w)})
        table.append(row)
    named = {p['tag'].lower() for p in pts} | {(p['tag'] + '_raw').lower() for p in pts}
    extra = [v['path'] for k, v in have.items() if '.' not in k and k not in named]
    return dict(out, result='PASS' if not bad and not more else 'FAIL', table=table, project_problems=more, not_in_table=extra, evidence='SOURCE_ONLY')


# ------------------------------------------------------------------ this service
def _where(f):
    f = inspect.unwrap(f)
    try:
        return Path(inspect.getsourcefile(f)).resolve().relative_to(c.ROOT.resolve()).as_posix(), inspect.getsourcelines(f)[1]
    except (OSError, TypeError, ValueError):
        return None, None


def _inventory(name):
    rows, bad = [], []
    doc = (c.ROOT / 'docs/工具清单.md').read_text(encoding='utf-8') if (c.ROOT / 'docs/工具清单.md').is_file() else ''
    vis = c.visible()
    for k, (meta, f, group, lv) in c.TOOLS.items():
        props = meta['inputSchema']['properties']
        sig = inspect.signature(inspect.unwrap(f)).parameters
        kw = any(p.kind == p.VAR_KEYWORD for p in sig.values())
        file, line = _where(f)
        miss = [p for p in props if p not in sig and not kw] + [n for n, p in sig.items() if p.default is p.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) and n not in props]
        need = [n for n, p in sig.items() if p.default is p.empty and p.kind == p.POSITIONAL_OR_KEYWORD and n not in meta['inputSchema'].get('required', [])]
        rows.append({'tool': k, 'level': lv, 'group': group, 'visible': k in vis, 'file': file, 'line': line, 'parameters': len(props), 'required': meta['inputSchema'].get('required', []), 'read_only': meta['annotations']['readOnlyHint']})
        if miss or need:
            bad.append({'tool': k, 'problem': '参数和处理函数不一致：' + '、'.join(dict.fromkeys(miss + need))})
        if doc and f'`{k}`' not in doc and k not in doc:
            bad.append({'tool': k, 'problem': '工具清单文档里没有'})
    out = {'registered': len(rows), 'visible_now': len(vis), 'listed_now': len(c.listed()), 'hidden_now': [r['tool'] for r in rows if not r['visible']], 'by_level': {str(k): sum(r['level'] == k for r in rows) for k in range(5)}, 'tools': [r for r in rows if not name or name.lower() in r['tool']], 'problems': bad,
           'paging': 'tools/list 一次返回，不分页，没有别名' + ('；只列常用工具，其余用 twincat_call 执行（settings.json 的 tool_list）' if c.short_list() else '')}
    ps = c.ROOT / 'scripts/xae_worker.ps1'
    if ps.is_file():
        t = ps.read_text(encoding='utf-8-sig')
        at = t.find("'ping'")
        ops = set(re.findall(r"(?m)^        '([a-z_]+)' \{", t[max(0, at - 200):]))
        used, src = set(), ''
        for p in list((c.ROOT / 'server').rglob('*.py')):
            src += p.read_text(encoding='utf-8')
        used = set(re.findall(r"\.call\(\s*'([a-z_]+)'", src)) | {o for o in ops if re.search(rf"'{o}'", src)}
        out['worker'] = {'file': 'scripts/xae_worker.ps1', 'operations': len(ops), 'called_but_missing': sorted(o for o in set(re.findall(r"BRIDGE\.call\(\s*'([a-z_]+)'", src)) if o not in ops), 'never_called': sorted(ops - used)}
        out['problems'] += [{'worker_operation': o, 'problem': '服务会调用，但工作进程里没有'} for o in out['worker']['called_but_missing']]
    return out


def _probe(name, f):
    t = time.perf_counter()
    try:
        r, why = f()
    except Exception as e:                        # a probe that fails must not hide the others
        r, why = 'FAIL', f'{type(e).__name__}: {str(e)[:200]}'
    return {'layer': name, 'result': r, 'detail': why, 'ms': round((time.perf_counter() - t) * 1000, 1)}


def _layers():
    def py():
        ok = sys.version_info >= (3, 9)
        return 'OK' if ok else 'FAIL', f'Python {sys.version.split()[0]}，{struct.calcsize("P") * 8} 位' + ('' if ok else '；需要 3.9 以上')

    def deps():
        need = ('ctypes', 'json', 'sqlite3', 'ssl', 'http.server', 'xml.etree.ElementTree', 'zipfile')
        miss = [n for n in need if importlib.util.find_spec(n.split('.')[0]) is None]
        return ('FAIL' if miss else 'OK'), ('缺少：' + '、'.join(miss)) if miss else '只用标准库，不需要 pip 安装'

    def conf():
        c.settings(reload=True)
        return 'OK', 'config/settings.json 可读；离线模式 ' + ('开' if offline.enabled() else '关')

    def folders():
        bad = []
        for n in ('workspace', 'output'):
            d = c.output_dir() if n == 'output' else fs.base_of(n)
            p = d / f'.probe_{os.getpid()}'
            try:
                d.mkdir(exist_ok=True)
                p.write_bytes(b'1')
                p.unlink()
            except OSError as e:
                bad.append(f'{n}：{type(e).__name__}')
        free = __import__('shutil').disk_usage(c.ROOT).free / 2 ** 30
        return ('FAIL' if bad else 'OK' if free > 1 else 'WARN'), ('不能写入 ' + '、'.join(bad)) if bad else f'workspace 和 output 可写，剩余 {free:.0f} GB'

    def tools():
        return 'OK', f'{len(c.TOOLS)} 个已注册，当前级别可见 {len(c.visible())} 个'

    def port():
        n = c.settings()['port']
        with socket.socket() as s:
            s.settimeout(0.5)
            used = s.connect_ex(('127.0.0.1', n)) == 0
        return 'OK', f'本机端口 {n} ' + ('有程序在监听（服务已运行或被占用）' if used else '空闲')

    def powershell():
        if os.name != 'nt':
            return 'UNKNOWN', '不是 Windows'
        p = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
        return ('OK', p) if os.path.isfile(p) else ('FAIL', '找不到 powershell.exe')

    def worker():
        p = c.ROOT / 'scripts/xae_worker.ps1'
        if not p.is_file():
            return 'FAIL', '缺少 scripts/xae_worker.ps1'
        return 'OK', 'SHA-256 ' + hashlib.sha256(p.read_bytes()).hexdigest()[:16] + ('；工作进程正在运行' if automation.BRIDGE.alive() else '；工作进程没有启动，本检查不会启动它')

    def com():
        from tools import environment
        if os.name != 'nt':
            return 'UNKNOWN', '不是 Windows，无法检查 XAE'
        v = environment.com_versions()
        return ('OK', '已注册 ' + '、'.join(v)) if v else ('FAIL', '没有注册 TcXaeShell.DTE')

    def adsdll():
        from lib import ads
        if os.name != 'nt':
            return 'UNKNOWN', '不是 Windows，无法检查 ADS'
        v = [p for p in ads.dll_candidates() if os.path.isfile(p)]
        return ('OK', v[0]) if v else ('FAIL', '没有找到 TcAdsDll.dll')

    def runtime():
        return 'UNKNOWN', '没有连接：运行时状态用 ads_status，本检查不访问 PLC'
    return [_probe(n, f) for n, f in (('Python', py), ('依赖', deps), ('配置', conf), ('文件夹', folders), ('工具注册', tools), ('监听端口', port), ('PowerShell', powershell), ('XAE 工作进程', worker), ('XAE 自动化接口', com), ('ADS', adsdll), ('PLC 运行时', runtime))]


@c.tool('service_check', '检查 MCP 服务本身，不启动 XAE，也不访问 PLC。action="layers" 从 Python 到 XAE、ADS 逐层探测，指出第一层失败的位置；action="tools" 列出每个工具的级别、处理函数所在文件和行号，核对参数与函数是否一致、文档有没有漏、XAE 工作进程的操作是否都能到达。',
        params={'action': c.S('默认 layers', 10, ('layers', 'tools')), 'name': c.S('tools：只看名称含此文字的工具', 60)}, group='system')
def service_check(action='layers', name=None):
    if action.lower() == 'tools':
        return _inventory(name)
    rows = _layers()
    first = next((r['layer'] for r in rows if r['result'] == 'FAIL'), None)
    return {'version': c.VERSION, 'layers': rows, 'first_failure': first, 'result': 'FAIL' if first else 'OK', 'unknown': [r['layer'] for r in rows if r['result'] == 'UNKNOWN'], 'note': 'UNKNOWN 表示这一层没有检查，不等于正常'}
