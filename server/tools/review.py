"""Read-only review of a TwinCAT project, plus test copy and regression helpers."""
import re
import common as c
from lib import diag, fs, st


# ------------------------------------------------------------------ TwinCAT project, read-only
_UNIT = re.compile(r'\[\s*([^\]\d][^\]]{0,11})\s*\]|单位\s*[：:]?\s*([^\s，,。;；)]{1,12})')
_CANOPEN = {'6040': '控制字', '6041': '状态字', '6060': '模式给定', '6061': '模式显示', '6064': '位置反馈', '606C': '速度反馈', '6071': '转矩给定', '6077': '转矩反馈', '607A': '位置给定', '60FF': '速度给定', '6079': '母线电压'}


def _comment(line):
    m = re.search(r'//(.*)$|\(\*(.*?)\*\)', line)
    return (m[1] or m[2] or '').strip() if m else ''


@c.tool('review_twincat_project', '只读核查 TwinCAT 工程：任务与周期、PLC 符号、信号方向（现场输入/输出给定/程序计算）、单位、映射。只读源文件，不启动 XAE，不编译。',
        ('project',), params={'project': c.S('projects、workspace 或 @名称 下的 .sln/.tsproj'), 'limit': c.I('最多列出多少个信号，默认 80', 1, 500)}, group='project')
def review_twincat_project(project, limit=80):
    from tools import analysis
    from tools.projects import project_objects
    pp, info, objs = project_objects(project)
    cfg, problems = None, []
    if project.lower().endswith(('.sln', '.tsproj')):
        cfg = analysis.tc_config(project, limit=2000)
    links = cfg['links'] if cfg else []
    linked = ' '.join(str(x['var_a']) + ' ' + str(x['var_b']) for x in links)
    rows, hits = [], []
    for rel, o in objs:
        if o.get('error'):
            problems.append(f'{rel}：{o["error"]}')
        if 'tag' not in o:
            continue
        src = o.get('declaration', '').splitlines()
        text = o.get('declaration', '') + '\n' + ((o.get('implementation') or {}).get('text') or '')
        for code, what in _CANOPEN.items():
            if re.search(r'(?i)(?:0x|16#)' + code + r'\b', text):
                hits.append({'object': '0x' + code, 'meaning': what, 'found_in': o.get('name')})
        for v in st.vars_of(o.get('declaration', '')):
            at = (v.get('at') or v.get('address') or '').upper()
            if not at.startswith('%'):
                continue
            line = src[v['line'] - 1] if v.get('line') and v['line'] <= len(src) else ''
            note = _comment(line)
            u = _UNIT.search(note)
            rows.append({'symbol': f'{o["name"]}.{v["name"]}', 'type': v['type'], 'address': at, 'source': '现场输入（可能是实测值）' if at.startswith('%I') else '程序输出（给定值）' if at.startswith('%Q') else '内部标记区（程序计算值）',
                         'unit': (u[1] or u[2]).strip() if u else None, 'comment': note or None, 'mapped': bool(re.search(r'(?<!\w)' + re.escape(v['name']) + r'(?!\w)', linked)) if cfg else None, 'file': rel, 'line': v.get('line')})
    tasks = cfg['tasks'] if cfg else []
    gaps = []
    if not cfg:
        gaps.append('只给了 PLC 工程：没有任务周期和映射信息，请改用 .sln')
    elif not links:
        gaps.append('工程里没有变量映射：输入来自哪个设备没有依据，不能称为实测值')
    bare = [r for r in rows if r['unit'] is None and r['type'].upper() not in ('BOOL', 'BIT')]
    if bare:
        gaps.append(f'{len(bare)} 个数值型输入输出没有写单位')
    if not rows:
        gaps.append('没有绑定地址的输入输出信号')
    return {'project': project, 'plcproj': pp, 'evidence': 'SOURCE_ONLY', 'tc_version': cfg['tc_version'] if cfg else None, 'tasks': [{k: t[k] for k in ('name', 'cycle_ms', 'priority')} for t in tasks],
            'clock_chain': {'plc_cycle_ms': [t['cycle_ms'] for t in tasks], 'io_devices': [d['name'] for d in cfg['io_devices']] if cfg else None,
                            'note': '任务周期决定 PLC 能看到的最小时间间隔。微秒级抖动要用示波器或总线仪器的时间戳，不能用任务周期、Windows 时间或本服务的调用时间推算'},
            'signals': rows[:limit], 'signals_omitted': max(0, len(rows) - limit), 'mapping_count': len(links), 'canopen_objects_in_source': hits,
            'gaps': gaps, 'unreadable': problems, 'libraries': [l['name'] for l in info['libraries']] if info.get('libraries') else [],
            'next': 'build_test_copy 在工作副本中编译；真实编译需要级别 2 和已安装的 XAE'}


# ------------------------------------------------------------------ test copy and regression
DEMO = 'JointSampleDemo/JointSampleDemo.sln'
DEMO_TEST = 'JointSampleDemo/tests/joint_cases.json'


def _prints(project):
    from lib import autofix
    return {k: hash(v) for k, v in autofix.load(project)[2].items()}


@c.tool('build_test_copy', '把工程复制成新的测试副本并编译一次，不修改原工程。engine="xae" 是真实编译（需级别 2）；"offline" 用离线检查器，结果标为 MOCK，不是 TwinCAT 编译。不给 project 就用自带的虚拟数据测试工程 JointSampleDemo。',
        params={'project': c.S('projects 或 @名称 下的 .sln，默认 ' + DEMO), 'engine': c.S('xae 或 offline，默认 offline', enum=('xae', 'offline'))}, group='workspace', readonly=False)
def build_test_copy(project=DEMO, engine='offline'):
    from tools import repair
    from tools.fast import Copy
    if engine == 'xae' and c.LEVEL < 2:
        raise c.ToolError('LEVEL_TOO_LOW', '服务级别低于 2，不能使用 XAE 编译', '以级别 2 以上启动服务，或用 engine="offline"')
    from lib import autofix
    before = _prints(project)
    cp = Copy(project, new_copy=True)
    pp, texts = autofix.load(cp.project)[1:]
    others = {rel: fs.load(rel)[0] for rel in (cp.solution(), repair.find_tsproj(cp.solution())) if rel}
    ev = autofix.build_events({pp: texts[pp], **others})
    if ev:
        raise c.ToolError('CUSTOM_BUILD_EVENT', '工程含自定义编译命令，编译时会在本机执行程序，已停止', '请工程师确认这些命令后手动编译', events=ev, workspace=cp.root)
    transient = []
    r = repair._compile(cp, engine, transient)
    return {'workspace': cp.root, 'project': cp.project, 'source': project, 'source_unchanged': _prints(project) == before, 'verdict': r['verdict'], 'reason': r['verdict_reason'], 'evidence': r['evidence'], 'seconds': r.get('seconds'),
            'errors': repair._errors(r), 'transient': transient, 'next': 'run_regression(project=…) 运行逻辑测试；有错误时用 plc_autofix'}


@c.tool('run_regression', '运行测试工程的 ST 逻辑回归（离线模拟器，MOCK）。测试文件和预期不会被修改；结果不等于 TwinCAT 编译或真机验证。',
        params={'project': c.S('ST 测试用的工程，默认 ' + DEMO), 'test': c.S('ST 测试文件，默认 ' + DEMO_TEST)}, group='project')
def run_regression(project=DEMO, test=DEMO_TEST):
    from tools import repair
    with diag.span('regression_st'):
        r = repair.run_tests(project, test)
    out = {k: r[k] for k in ('result', 'evidence', 'summary', 'note', 'test_sha256') if k in r}
    out['failures'] = [x for x in r['cases'] if x['result'] != 'PASS'][:20] or r.get('errors', [])
    out['not_covered'] = 'TwinCAT 编译、PLC 运行时和真实设备不在本测试内'
    return out
