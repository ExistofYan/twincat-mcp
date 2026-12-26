"""L2: what a library type really contains in the version installed on this computer.

The online manual describes the newest library. Members differ between versions, and only two things can prove what the
installed one has: the type description (.tmc) that TwinCAT writes when it builds, and the compiler itself."""
import re, time
import common as c
from lib import fs, mc2, plcproj, plclibs, tcobj
from tools import automation, engineering as eng, workspace
from tools.projects import find_plcproj

L = tcobj.local
PROBE = 'LibProbe'
_PAIR = re.compile(r"['‘’\"“”„«»]([A-Za-z_]\w*)['‘’\"“”„«»]")


def tmc_types(folder, names):
    """{NAME: {'name', 'file', 'members'}} from the .tmc files under a folder."""
    want, out = {n.upper() for n in names}, {}
    for p in sorted(folder.rglob('*.tmc'))[:200]:
        if fs.linked(p):
            continue
        try:
            root = tcobj.tree(fs.load(fs.rel_of(p))[0])
        except (c.ToolError, OSError):
            continue
        for e in root.iter():
            if L(e.tag) != 'DataType':
                continue
            nm = next((k for k in e if L(k.tag) == 'Name'), None)
            key = (nm.text or '').strip().split('.')[-1].upper() if nm is not None else ''
            if key not in want or key in out:
                continue
            rows = []
            for s in e:
                if L(s.tag) == 'SubItem':
                    g = {L(k.tag): (k.text or '').strip() for k in s}
                    rows.append({'name': g.get('Name'), 'type': g.get('Type'), 'bits': int(g['BitSize']) if g.get('BitSize', '').isdigit() else None})
            base = next(((k.text or '').strip() for k in e if L(k.tag) in ('BaseType', 'ExtendsType')), None)
            out[key] = {'name': nm.text.strip(), 'file': fs.rel_of(p), 'namespace': nm.get('Namespace'), 'members': rows, **({'base': base} if base else {}),
                        'values': [v for v in ((next((x.text for x in s if L(x.tag) == 'Text'), None)) for s in e if L(s.tag) == 'EnumInfo') if v] or None}
    return out


def _probe_code(types, ask):
    dec = ['PROGRAM MAIN', 'VAR', '    nSize : ULINT;']
    impl = []
    for i, t in enumerate(types, 1):
        dec.append(f'    v{i} : {t};')
        impl.append(f'nSize := SIZEOF(v{i});')
        impl += [f'nSize := SIZEOF(v{i}.{m});' for m in ask.get(t.upper(), ())]
    return '\n'.join(dec + ['END_VAR', '']), '\n'.join(impl) + '\n'


def judge(items, types, ask):
    """(missing types, {TYPE: missing members}, errors that say something else). Only the quoted names are used: the words depend on the language of XAE."""
    gone, miss, other = set(), {}, []
    up = {t.upper(): t for t in types}
    for i in items:
        if i.get('level') != 'error':
            continue
        q = [x.upper() for x in _PAIR.findall(i.get('text') or '')]
        t = next((x for x in q if x in up), None)
        members = [m for x in up if x in q for m in ask.get(x, ()) if m.upper() in q and m.upper() != x]
        if t and members:
            miss.setdefault(t, set()).update(members)
        elif t:
            gone.add(t)
        else:
            other.append(i)
    return gone, miss, other


@c.tool('plc_library_types', '核对本机已安装的库里某个类型的真实成员（如 Tc2_MC2 的 ST_AxisParameterSet），不靠在线手册。先查已有工程编译出的 .tmc；没有时新建一个临时小工程，把类型和要核对的成员写进去让 TwinCAT 编译，'
        '由编译器回答哪些成员存在，再从 .tmc 读出完整成员表。只编译，不激活、不下载；完成后恢复原来打开的工程。编译器说没有的成员就不要用。',
        ('library', 'types'), params={'library': c.S('库名，如 Tc2_MC2', 80, pattern=r'[A-Za-z0-9_.\-]+'), 'types': c.A(c.S('结构、枚举或功能块名', 80, pattern=r'[A-Za-z_]\w*'), '要核对的类型', 20),
                                      'members': c.A(c.S('成员名', 80, pattern=r'[A-Za-z_]\w*'), '要逐个核对的成员；不给时核对手册中列出的全部成员', 200),
                                      'compile': c.B('.tmc 里已有时也重新用编译器核对，默认 false')}, group='automation', readonly=False)
def library_types(library, types, members=None, compile=False):
    disk = plclibs.installed(library)
    vers = [r['version'] for r in disk or []]
    out = {'library': library, 'installed_versions': vers if disk is not None else None}
    if disk is not None and not vers:
        raise c.ToolError('NOT_INSTALLED', f'本机没有安装库 {library}', '用 plc_libraries_installed 查看，或用 plc_library_install 安装')
    types = list(dict.fromkeys(types))
    root = fs.AREAS['workspace']
    found = {}
    if not compile:
        cur = c.STATE.get('solution')
        dirs = [fs.resolve(cur)[1].parent] if cur else []
        for d in dirs + ([root / PROBE] if (root / PROBE).is_dir() else []):
            for k, v in tmc_types(d, types).items():
                found.setdefault(k, v)
    rows = []
    if all(t.upper() in found and (found[t.upper()]['members'] or found[t.upper()]['values']) for t in types):
        for t in types:
            v = found[t.upper()]
            have = {m['name'].upper() for m in v['members']}
            rows.append(dict(v, exists=True, **({'missing': [m for m in members if m.upper() not in have]} if members else {})))
        return dict(out, types=rows, source='tmc', evidence='NATIVE_XAE' if automation.BRIDGE_IS_REAL() else 'MOCK', note='来自以前编译生成的 .tmc；换过库版本后用 compile=true 重新核对')
    # ---- ask the compiler
    model = {o: u for (o, m), u in mc2.units().items() if not m}
    ask = {t.upper(): list(dict.fromkeys(members or [v['name'] for v in getattr(model.get(t.upper()), 'vars', ())])) for t in types}
    if sum(map(len, ask.values())) > 400:
        raise c.ToolError('INVALID_ARGS', '一次最多核对 400 个成员', '分几次调用')
    before = c.STATE.get('solution')
    sln = f'workspace/{PROBE}/{PROBE}.sln'
    try:
        if (root / PROBE / (PROBE + '.sln')).is_file():
            automation.ensure_started()
        else:
            eng.new_project(PROBE)
        pp = find_plcproj(sln)
        text, _, info = fs.load(pp, meta=True)
        if not any(plclibs.split(l['name'])[0].lower() == library.lower() for l in plcproj.info(text)['libraries']):
            workspace.library(pp, 'add', library)
        main = next(f for f in ('/'.join(pp.split('/')[:-1]) + '/' + x['include'].replace('\\', '/') for x in plcproj.info(text)['compiles']) if f.lower().endswith('/main.tcpou'))

        def build(ts, a):
            dec, impl = _probe_code(ts, a)
            workspace.update_code(main, declaration=dec, implementation=impl)
            automation.ensure_open(sln)
            return automation.do_build(max_items=500)
        r = build(types, ask)
        gone, miss, other = judge(r.get('items') or [], types, ask)
        if r['verdict'] != 'SUCCESS':
            if not gone and not miss:
                raise c.ToolError('BUILD_FAILED', f'临时工程编译结果 {r["verdict"]}，错误没有提到要核对的类型或成员，不能得出结论', r.get('verdict_reason') or '', items=(r.get('items') or [])[:20], output=r.get('output'))
            # The second compilation contains only what is said to exist. It must succeed, or nothing is proven.
            left = [t for t in types if t.upper() not in gone]
            keep = {k: [m for m in v if m not in miss.get(k, ())] for k, v in ask.items()}
            if left:
                r = build(left, keep)
                if r['verdict'] != 'SUCCESS':
                    raise c.ToolError('BUILD_FAILED', '去掉不存在的成员后仍不能编译，不能得出结论', r.get('verdict_reason') or '', missing={k: sorted(v) for k, v in miss.items()}, missing_types=sorted(gone), items=(r.get('items') or [])[:20])
        full = tmc_types(root / PROBE, types)
    finally:
        if before and before != sln and c.STATE.get('solution') != before:
            try:
                automation.ensure_open(before)
            except c.ToolError as e:
                out['reopen_problem'] = f'没有恢复打开 {before}：{e.error}'
    for t in types:
        k = t.upper()
        if k in gone:
            rows.append({'name': t, 'exists': False})
            continue
        bad = miss.get(k, set())
        v = full.get(k)
        rows.append({'name': t, 'exists': True, 'confirmed': [m for m in ask[k] if m not in bad], 'missing': sorted(bad), **({'members': v['members'], 'values': v['values']} if v else {'members': None})})
    return dict(out, types=rows, source='compiler', evidence=r['evidence'], probe='workspace/' + PROBE,
                note='confirmed 由编译成功证明，missing 是编译器报“不是成员”的；members 为 null 表示 .tmc 没有写出这个类型的完整成员表，只能逐个核对')
