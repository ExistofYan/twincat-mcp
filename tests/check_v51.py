"""Selftest part 24: gaps that a test on a real PC found in version 5.0, closed in 5.1. Own questions W01-.
TCMCP_SELFTEST=check_v51 [TCMCP_IOQ=W03]. XAE, Windows and the PLC are simulated: everything here is MOCK."""
import hashlib, http.client, json, os, re, struct
import common as c
from check_v45 import Rig
from fake_ads import sym_entry
from fake_machine import On
from lib import ads, cppenv, fs, winobs
from tools import control, engineering as eng, monitor, visu as pages
from tools.automation import BRIDGE

Q = []
OLD = {'level': 'error', 'text': 'Failed to connect to network adapter!', 'file': '', 'line': 0, 'project': 'TwinCAT'}


def q(no, title):
    def deco(fn):
        Q.append((no, title, fn))
        return fn
    return deco


def run(t, s):
    from check_v3 import Kit
    k = Kit(t, s)
    t.section(f'v5.1 实测缺口：自出 {len(Q)} 题（模拟）')
    only = {x for x in os.environ.get('TCMCP_IOQ', '').split(',') if x}
    r = Rig(k)
    try:
        for no, title, fn in Q:
            if only and no not in only:
                continue
            try:
                good = fn(r, k)
            except Exception as e:
                if os.environ.get('DBG'):
                    raise
                good, title = False, f'{title}：{type(e).__name__} {str(e)[:900]}'
            if not good and os.environ.get('TCMCP_KEEP_GOING'):
                print('  BAD', no, title)
                continue
            k.ok(good, f'{no} {title}')
    finally:
        k.t.ANSWER['yes'] = True
        c.settings()['offline_mode'] = False
        c.RUN_SESSION = c.CONTROL = False
        k.fresh(3)


def base(r):
    return r.sln.rsplit('/', 1)[0]


def plc(r):
    return base(r) + '/DemoMachine/PLC1/PLC1.plcproj'


def tsproj(r):
    return next(fs.rel_of(p) for p in fs.walk(fs.resolve(r.sln)[1].parent) if p.suffix == '.tsproj')


def put(k, url, data, **head):
    host, path = re.match(r'http://([^/]+)(/.*)', url).groups()
    conn = http.client.HTTPConnection(*k.s.server_address, timeout=30)
    try:
        conn.request('PUT', path, data, {'Host': host, **head})
        a = conn.getresponse()
        raw = a.read()
        return a.status, json.loads(raw) if raw else {}
    finally:
        conn.close()


# ------------------------------------------------------------------ A
@q('W01', 'A1 激活失败留下的旧错误：编译前自动清掉，结论 SUCCESS，激活不再被挡住')
def _(r, k):
    r.open(stuck=[OLD])
    b = k.call('xae_build')
    a = k.call('xae_activate')
    return b['verdict'] == 'SUCCESS' and b['old_errors']['removed'] and b['counts']['error'] == 0 and a['activated']


@q('W02', 'A1 清除命令不可用时：旧错误单独列出，照样能判成功；真正的新错误仍判失败')
def _(r, k):
    r.open(stuck=[OLD], no_clear='命令不可用')
    a = k.call('xae_build')
    ok = k.call('xae_activate')['activated']
    k.call('plc_write_object', project=r.sln, kind='PROGRAM', name='MAIN', declaration='PROGRAM MAIN\nVAR\nEND_VAR\n', implementation='nNope := 1;\n', overwrite=True)
    b = k.call('xae_build')
    return a['verdict'] == 'SUCCESS' and a['ignored_old_errors']['count'] == 1 and ok and b['verdict'] == 'FAILED' and k.err('xae_activate')['code'] == 'BUILD_FAILED'


@q('W03', 'A1 xae_clear_errors 单独清除，并说出清掉了什么')
def _(r, k):
    r.open(stuck=[OLD])
    a = k.call('xae_clear_errors')
    r.set(stuck=[OLD], no_clear='命令不可用')
    b = k.call('xae_clear_errors')
    return a['cleared'] and a['removed_errors'][0]['text'] == OLD['text'] and not b['cleared'] and '不影响' in b['note']


@q('W04', '所有提示里点名的工具都真实存在')
def _(r, k):
    names, bad = set(c.TOOLS), {}
    pre = {n.split('_')[0] for n in names if '_' in n}
    for p in sorted((fs.ROOT / 'server' if hasattr(fs, 'ROOT') else c.ROOT / 'server').rglob('*.py')):
        for m in re.finditer(r"""(?<![\w./\\'"])([a-z]+_[a-z_0-9]+)(?=\(|[  ，。；：、）)])""", '\n'.join(re.findall(r"""['"][^'"\n]*[\u4e00-\u9fff][^'"\n]*['"]""", p.read_text(encoding='utf-8')))):
            if m[1].split('_')[0] in pre and m[1] not in names:
                bad.setdefault(m[1], p.name)
    known = {'xae_worker'}
    bad = {a: b for a, b in bad.items() if a not in known and not re.search(rf'\b{a}\s*=|def {a}\b|[\'"]{a}[\'"]', ''.join(p.read_text(encoding='utf-8') for p in (c.ROOT / 'server').rglob('*.py')))}
    if bad:
        raise RuntimeError(str(bad))
    return 'xae_set_disabled' in names


@q('W05', 'A2 停用和启用节点，TwinSAFE 不能碰')
def _(r, k):
    r.open()
    k.call('io_add', kind='ethercat_master', name='Device 1 (EtherCAT)')
    a = k.call('xae_set_disabled', paths=['TIID^Device 1 (EtherCAT)'])
    b = k.call('xae_set_disabled', paths=['TIID^Device 1 (EtherCAT)'], disabled=False)
    e = k.err('xae_set_disabled', paths=['TISC^Safety'])
    return a['items'][0]['disabled'] and not b['items'][0]['disabled'] and e['code'] in ('OFFLINE_MODE', 'SAFETY_READ_ONLY', 'NOT_ALLOWED')


def scope_file(r, name='Extra'):
    p = fs.resolve(r.sln)[1].parent / 'Measure' / (name + '.tcscopex')
    p.parent.mkdir(exist_ok=True)
    p.write_text('<?xml version="1.0" encoding="utf-8"?>\n<ScopeProject AssemblyName="TwinCAT.Measurement.Scope.API.Model"><Name>x</Name></ScopeProject>\n', encoding='utf-8')
    return fs.rel_of(p)


@q('W06', 'A3 已有的 .tcscopex 加进方案：不重新加载，马上能列出和记录')
def _(r, k):
    r.open()
    f, n = scope_file(r), k.count('opens') if hasattr(k, 'count') else None
    before = k.call('scope_record')
    a = k.call('scope_add', file=f)
    after = k.call('scope_record')
    text = fs.load(r.sln)[0]
    again = k.call('scope_add', file=f)
    return not before['scopes'] and f in before['not_in_solution'] and a.get('in_xae') and [x['name'] for x in after['scopes']] == ['Extra.tcscopex'] and again['already'] and text.count('.tcmproj') == 1


@q('W07', 'A3 XAE 不接受时写进 .sln；两个文件共用一个 Scope 工程，GUID 不变')
def _(r, k):
    r.open(scope_refuses=True)
    k.call('scope_add', file=scope_file(r, 'A1'))
    k.call('scope_add', file=scope_file(r, 'A2'))
    text = fs.load(r.sln)[0]
    proj = fs.load(re.search(r'"([^"]*\.tcmproj)"', text)[1].replace('\\', '/').join([base(r) + '/', '']))[0]
    return text.count('.tcmproj') == 1 and proj.count('<Content Include=') == 2 and re.search(r'<ProjectGuid>(\{[^}]+\})', proj)[1].upper() in text.upper()


@q('W08', 'A4 工作副本内的文件：不弹窗，删除进 _trash，可以复制和改名；方案在用的文件不让删')
def _(r, k):
    r.open()
    f = scope_file(r, 'Scope_ToolTest1')
    k.t.POPUPS.clear()
    a = k.call('file_manage', action='trash', items=[{'path': f}])
    used = k.err('file_manage', action='trash', items=[{'path': base(r) + '/DemoMachine/PLC1/POUs/FB_Axis.TcPOU'}])
    return not fs.resolve(f, must_exist=False)[1].exists() and '_trash' in json.dumps(a) and not k.t.POPUPS and used['code'] == 'PROJECT_FILE'


@q('W09', 'A5 删除事件和事件类；程序还在用时不删，并指出在哪里用')
def _(r, k):
    r.open()
    ts = tsproj(r)
    ev = [{'id': 1, 'name': 'Fault', 'text': '故障', 'severity': 'Error'}, {'id': 2, 'name': 'Ready', 'text': '就绪', 'severity': 'Info'}]
    whole = fs.load(ts)[0]
    k.call('tc_event_class', file=ts, name='KeepEvents', events=ev)
    keep = fs.load(ts)[0]
    k.call('tc_event_class', file=ts, name='ServoEvents', events=ev)
    k.call('plc_write_object', project=r.sln, kind='PROGRAM', name='PRG_Use', declaration='PROGRAM PRG_Use\nVAR\nEND_VAR\n', implementation='// TC_EVENTS.ServoEvents.Ready\nx := TC_EVENTS.ServoEvents.Fault;\n')
    e = k.err('tc_event_class', file=ts, name='ServoEvents', delete=True)
    k.call('tc_event_class', file=ts, name='ServoEvents', remove=[2])
    f = k.err('tc_event_class', file=ts, name='ServoEvents', remove=[1])
    k.call('plc_write_object', project=r.sln, kind='PROGRAM', name='PRG_Use', declaration='PROGRAM PRG_Use\nVAR\nEND_VAR\n', implementation=';\n', overwrite=True)
    k.call('tc_event_class', file=ts, name='ServoEvents', delete=True)
    now = fs.load(ts)[0]
    k.call('tc_event_class', file=ts, name='KeepEvents', delete=True)
    return e['code'] == f['code'] == 'IN_USE' and len(e['used_by']) == 1 and 'ServoEvents' not in now and re.sub(r'\s', '', now) == re.sub(r'\s', '', keep) and 'KeepEvents' not in fs.load(ts)[0] and len(whole) > 0


@q('W10', 'A6 删除可视化客户端，其余内容不变')
def _(r, k):
    r.open()
    k.call('visu_write', project=plc(r), name='Page1', elements=[{'type': 'Label', 'text': 'x'}])
    x = pages.Ctx(plc(r))
    f = x.rel(x.manager)
    text, _, info = fs.load(f, meta=True)
    i = text.rindex('</VisualizationManager') if '</VisualizationManager' in text else text.rindex('</')
    one = '<TargetVisu Name="TargetVisualization" Id="{0f0e0d0c-0000-0000-0000-000000000001}">\n      <X />\n    </TargetVisu>\n'
    fs.save(f, text[:i] + one + text[i:], info)
    e = k.err('visu_manager', project=plc(r), remove_client='Web1')
    a = k.call('visu_manager', project=plc(r), remove_client='targetvisualization')
    return e['code'] == 'OBJECT_NOT_FOUND' and e['candidates'] == ['TargetVisualization'] and a['client_removed']['left'] == [] and 'TargetVisu ' not in fs.load(f)[0] and '没有客户端' in a['client_removed']['note']


@q('W11', 'A7 用真实 HTTP 传一个文件：核对 SHA-256，地址只能用一次，不覆盖，不收程序，别的主机名不行')
def _(r, k):
    k.fresh(1)
    data = os.urandom(50000)
    from io import BytesIO
    import zipfile
    b = BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr('word/document.xml', data)
        z.writestr('[Content_Types].xml', '<Types/>')
    data, name = b.getvalue(), f'W11_{os.getpid()}.docx'
    sha = hashlib.sha256(data).hexdigest()
    p = fs.AREAS['evidence'] / name
    try:
        t = k.call('file_upload', name=name, size=len(data), sha256=sha)
        bad = put(k, t['upload_url'], data[:-1] + b'x')
        gone = not p.exists()
        t = k.call('file_upload', name=name, size=len(data), sha256=sha)
        alien = put(k, t['upload_url'].replace(t['upload_url'].split('/')[2], 'evil.example:80'), data)
        ok = put(k, t['upload_url'], data)
        twice = put(k, t['upload_url'], data)
        same = k.err('file_upload', name=name, size=len(data), sha256=sha)
        exe = k.err('file_upload', name='a.exe', size=5, sha256=sha)
        return bad[0] == 400 and gone and alien[0] == 403 and ok[0] == 201 and ok[1]['saved'] == 'evidence/' + name and p.read_bytes() == data and twice[0] == 404 and same['code'] == 'OBJECT_EXISTS' and exe['code'] == 'PATH_NOT_ALLOWED'
    finally:
        p.unlink(missing_ok=True)


@q('W12', 'A8 主站没有网卡：激活前就说明，不弹窗；绑定后或停用后可以激活；说错网卡列出全部')
def _(r, k):
    r.open()
    k.call('io_add', kind='ethercat_master', name='EC1')
    k.call('xae_build')
    k.t.POPUPS.clear()
    e = k.err('xae_activate')
    quiet = not k.t.POPUPS
    wrong = k.err('io_adapter', action='set', adapter='Realtek')
    b = k.call('io_adapter', action='set', adapter='EtherCAT')
    m = k.call('io_adapter')
    k.call('xae_build')
    ok = k.call('xae_activate')['activated']
    k.call('io_add', kind='ethercat_master', name='EC2')
    k.call('xae_set_disabled', paths=['TIID^EC2'])
    k.call('xae_build')
    return (e['code'] == 'NO_ADAPTER' and 'io_adapter' in e['hint'] and quiet and len(wrong['candidates']) == 2 and b['bound']['twincat_driver'] and m['masters'][0]['on_this_pc'] and ok
            and k.call('xae_activate')['activated'] and '00:01:05' not in json.dumps([m, b]))


@q('W13', 'A8 新建主站时直接给网卡；工程里的网卡不在这台电脑上时弹窗写明')
def _(r, k):
    r.open()
    a = k.call('io_add', kind='ethercat_master', name='EC1', adapter='EtherCAT')
    r.set(cards=[{'description': 'Other', 'connection': 'LAN', 'guid': '{99999999-0000-0000-0000-000000000000}', 'mac': '00:00:00:00:00:01', 'service': 'x', 'connected': True}])
    k.call('xae_build')
    k.t.POPUPS.clear()
    k.call('xae_activate')
    return a['adapter']['connection'] == 'EtherCAT' and '不在这台电脑上' in str(k.t.POPUPS[-1])


@q('W14', 'A9 C++ 环境不全：环境检查列出缺什么；建工程和 dry_run 都先说明，不调用向导')
def _(r, k):
    r.open()
    was = cppenv.LOOK
    code = dict(name='Cpp1', module='Mod1', code='m_Out = 1;', outputs=[{'name': 'Out', 'type': 'LREAL'}])
    try:
        cppenv.LOOK = lambda: {'ready': False, 'missing': ['没有装 Visual Studio'], 'visual_studio': []}
        env = k.call('twincat_environment')['cpp']
        a = k.err('cpp_project', action='create', name='ToolCpp')
        d = k.call('cpp_program', **dict(code, dry_run=True))
        e = k.err('cpp_program', **code)
        n = sum(x[0] == 'cpp_create' for x in r.log())
        cppenv.LOOK = lambda: {'ready': True, 'missing': []}
        r.set(cpp_takes=[0])
        b = k.call('cpp_project', action='create', name='ToolCpp')
        m = k.call('cpp_project', action='add_module', project='ToolCpp', name='ModA')
        r.set(cpp_takes=[7])
        f = k.err('cpp_project', action='add_module', project='ToolCpp', name='ModB')
    finally:
        cppenv.LOOK = was
    return env['missing'] and a['code'] == e['code'] == 'CPP_NOT_READY' and d['can_run'] is False and n == 0 and b['created'] and m['created'] and f['code'] == 'CPP_WIZARD_FAILED' and 'cpp' in f


@q('W15', 'A10 向导窗口：先填名称再点下一步、完成，或直接关掉；激活和许可证窗口不能这样点')
def _(r, k):
    r.open()
    pid = k.desk.rows()[0]['pid']
    wiz = {'title': 'TwinCAT Driver Wizard', 'text': ['Project name'], 'inputs': ['Untitled1'], 'buttons': ['Next >', 'Cancel'], 'pages': {'text': ['Ready'], 'buttons': ['< Back', 'Finish', 'Cancel']}}
    k.desk.change(pid, state='dialog', dialog=wiz)
    a = k.call('xae_dialog')['dialogs'][0]
    b = k.call('xae_dialog', action='press', button='Next >', text=['ToolCpp'])
    f = k.desk.rows()[0].get('filled')
    done = k.call('xae_dialog', action='press', button='Finish')
    k.desk.change(pid, state='dialog', dialog={'title': 'TwinCAT Module Class Wizard', 'text': [], 'buttons': []})
    shut = k.call('xae_dialog', action='close')
    k.desk.change(pid, state='dialog', dialog={'title': 'TwinCAT License Wizard', 'text': ['Activate license'], 'buttons': ['Next >', 'Cancel']})
    no = [k.err('xae_dialog', action='press', button='Next >')['code'], k.err('xae_dialog', action='close')['code']]
    k.desk.change(pid, state='visible', dialog=None)
    return a['wizard'] and a['inputs'] == ['Untitled1'] and f == ['ToolCpp'] and not b['closed'] and b['now'][0]['buttons'] and done['closed'] and shut['closed'] and set(no) == {'NOT_ALLOWED'}


ROWS = [{'type': 'EL7211', 'vendor_id': 2, 'product': '#x1c2b3052', 'revisions': ['#x00110000', '#x00190000'], 'name': '1Ch. Servo', 'vendor': 'Beckhoff', 'file': 'x'}]


@q('W16', 'A11 复杂端子：依次换写法直到 XAE 接受；都不行时说明本机有没有描述')
def _(r, k):
    from tools import system
    r.open()
    k.call('io_add', kind='ethercat_master', name='EC1')
    was = system.io_catalog
    system.io_catalog = lambda t, limit=0: {'devices': [d for d in ROWS if t.upper() in d['type'].upper()]}
    try:
        r.set(knows=['V2_P1C2B3052_R190000'])
        a = k.call('io_add', kind='box', name='Drive', parent='TIID^EC1', product='EL7211')
        r.set(knows=['EL7211-0000-0017'])
        b = k.call('io_add', kind='box', name='Drive2', parent='TIID^EC1', product='EL7211-0000-0017')
        r.set(knows=[])
        e = k.err('io_add', kind='box', name='Drive3', parent='TIID^EC1', product='EL7211')
        g = k.err('io_add', kind='box', name='Drive4', parent='TIID^EC1', product='EL5101')
        r.set(knows=None)
    finally:
        system.io_catalog = was
    return a['product'] == 'V2_P1C2B3052_R190000' and a['tried_before'] and b['product'] == 'EL7211-0000-0017' and e['code'] == g['code'] == 'TYPE_UNKNOWN' and '没有 EL5101' in g['hint'] and '没有 EL7211' not in e['hint']


# ------------------------------------------------------------------ B
@q('W17', 'B6 库缺标题、版本、公司：补上并写进工程；已有的不改')
def _(r, k):
    r.open()
    p, _, info = fs.load(plc(r), meta=True)
    fs.save(plc(r), re.sub(r'[ \t]*<(Title|Company|ProjectVersion)>[^<]*</\1>\r?\n', '', p), info)
    a = k.call('plc_save_library', file_name='Lib51', company='Demo')
    t = fs.load(plc(r))[0]
    b = k.call('plc_save_library', file_name='Lib52')
    return a['project_info_written'] == {'title': 'PLC1', 'version': '0.1.0.0', 'company': 'Demo'} and all(x in t for x in ('<Title>PLC1</Title>', '<ProjectVersion>0.1.0.0</ProjectVersion>', '<Company>Demo</Company>')) and 'project_info_written' not in b


@q('W18', 'B8 导入 .xti：指向原工程的链接不带进来，并列出；原文件不变')
def _(r, k):
    r.open()
    p = fs.resolve(r.sln)[1].parent / 'Term.xti'
    text = ('<?xml version="1.0"?>\n<TcSmItem><Box Id="1"><Name>T</Name></Box>\n<Mappings><OwnerA Name="TIID^EC^T"><OwnerB Name="TIPC^Old^Old Instance"><Link VarA="Ch 1^Input" VarB="In^GVL.b1"/></OwnerB></OwnerA></Mappings>\n</TcSmItem>\n')
    p.write_text(text, encoding='utf-8')
    a = k.call('xae_import_item', parent='TIID', file=fs.rel_of(p))
    b = k.call('xae_import_item', parent='TIID', file=fs.rel_of(p), keep_links=True, name='T2')
    plain, rows = eng.without_links(text)
    return a['name'] == 'Term' and a['links_not_imported'] == [{'a': 'TIID^EC^T^Ch 1^Input', 'b': 'TIPC^Old^Old Instance^In^GVL.b1'}] and 'links_not_imported' not in b and p.read_text(encoding='utf-8') == text and 'Mappings' not in plain and '<Box' in plain and len(rows) == 1


# ------------------------------------------------------------------ C
FB_CASE = ('FUNCTION_BLOCK FB_Cov\nVAR_INPUT\n    nIn : INT;\nEND_VAR\nVAR_OUTPUT\n    nOut : INT;\nEND_VAR\nVAR\n    a : ARRAY[0..1] OF INT;\nEND_VAR\n',
           'CASE nIn OF\n0: nOut := 1;\n1: nOut := 2; a[0] := 3;\n2:\n    a[nIn] := 5;\n    nOut := 9;\nEND_CASE\n')


@q('W19', 'C 覆盖率：CASE 分支里的语句逐条计，没有运行的列出行号；中途报错时写明不完整')
def _(r, k):
    r.open()
    k.call('plc_write_object', project=r.sln, kind='FUNCTION_BLOCK', name='FB_Cov', declaration=FB_CASE[0], implementation=FB_CASE[1])
    f = lambda *v: k.call('st_test', project=plc(r), fb='FB_Cov', coverage=True, cases=[{'steps': [{'set': {'nIn': x}} for x in v]}])['coverage']
    a, b, e = f(0), f(0, 1), f(2)
    return a['statements'] == 6 and a['executed'] == 2 and a['percent'] == 33 and a['missed'][0]['lines'] == [3, 5, 6] and b['executed'] == 4 and e['percent'] < 100 and '不代表' in e['note'] and 6 in e['missed'][0]['lines']


@q('W20', 'C 边沿误用（DV 峰值每周期被清零的那种写法）：静态检查指出行号；正确写法不报')
def _(r, k):
    r.open()
    dec = 'PROGRAM {}\nVAR\n    fbArm : R_TRIG;\n    bArm : BOOL;\n    fPeak : LREAL;\n    fAct : LREAL;\nEND_VAR\n'
    k.call('plc_write_object', project=r.sln, kind='PROGRAM', name='PRG_BadPeak', declaration=dec.format('PRG_BadPeak'), implementation='IF NOT fbArm.Q THEN\n    fPeak := 0;\nEND_IF\nfbArm(CLK := bArm);\nfPeak := MAX(fPeak, fAct);\n')
    k.call('plc_write_object', project=r.sln, kind='PROGRAM', name='PRG_GoodPeak', declaration=dec.format('PRG_GoodPeak'), implementation='fbArm(CLK := bArm);\nIF fbArm.Q THEN\n    fPeak := 0;\nEND_IF\nfPeak := MAX(fPeak, fAct);\n')
    f = [x for x in json.loads(json.dumps(k.call('plc_lint', project=plc(r))))['findings'] if x['rule'] == 'EDGE']
    return len(f) == 2 and {x['object'] for x in f} == {'PRG_BadPeak'} and {x['line'] for x in f} == {1} and all(x['severity'] == 'warning' for x in f)


@q('W21', 'C 画面检查：结构体没有的成员是错误，ok=false；一次写错多处时全部列出')
def _(r, k):
    r.open()
    k.call('plc_library', project=plc(r), action='add', name='Tc3_JsonXml')
    k.call('plc_write_object', project=r.sln, kind='STRUCT', name='ST_Ax', declaration='TYPE ST_Ax :\nSTRUCT\n    fPos : LREAL;\nEND_STRUCT\nEND_TYPE\n')
    k.call('plc_write_object', project=r.sln, kind='GVL', name='GVL_Ax', declaration='VAR_GLOBAL\n    stAx : ST_Ax;\nEND_VAR\n')
    a = k.call('visu_write', project=plc(r), name='P1', elements=[{'type': 'TextField', 'text': '%.1f', 'text_variable': 'GVL_Ax.stAx.fNope'}, {'type': 'TextField', 'text': '%.1f', 'text_variable': 'Lib.fUnknown', 'x': 300}])
    e = k.err('visu_write', project=plc(r), name='P2', elements=[{'type': 'Lamp', 'text': 'x'}, {'type': 'Label', 'text': 'ok'}, {'type': 'Nope'}, {'type': 'Rectangle', 'style': 'Red'}])
    ck = k.call('visu_check', project=plc(r))['check']
    return a['check']['error'] == 1 and not a['check']['ok'] and a['check']['unresolved'] == 1 and not ck['ok'] and e['wrong'] == 3 and '第 1 个' in e['error'] and '第 4 个' in e['error'] and 'variable' in e['allowed']['Lamp']


@q('W22', 'C 画面 Frame 传参不重复计数')
def _(r, k):
    r.open()
    k.call('visu_write', project=plc(r), name='Sub', elements=[{'type': 'Label', 'text': 'x'}], interface=[{'name': 'fA', 'type': 'LREAL'}, {'name': 'fB', 'type': 'LREAL'}])
    a = k.call('visu_write', project=plc(r), name='Top', elements=[{'type': 'Frame', 'visu': 'Sub', 'params': {'fA': 'MAIN.nope1', 'fB': 'MAIN.nope2'}}])
    b = k.call('visu_check', project=plc(r), name='Top', index=True)
    keys = [(x.get('element'), x.get('property'), x['message']) for x in b['issues'] if x.get('element') is not None]
    return a['check']['error'] == 2 and len(keys) == len(set(keys)) == 2 and all(len(v) == len({json.dumps(x, sort_keys=True) for x in v}) for v in [x['used_by'] for x in b['index']])


@q('W23', 'C 交叉引用：只写变量名也能找到带前缀的引用，并按前缀分开计数')
def _(r, k):
    r.open()
    k.call('plc_write_object', project=r.sln, kind='GVL', name='GVL_Drive', declaration='VAR_GLOBAL\n    bDvArm : BOOL;\nEND_VAR\n')
    k.call('plc_write_object', project=r.sln, kind='PROGRAM', name='PRG_X', declaration='PROGRAM PRG_X\nVAR\n    b : BOOL;\n    bDvArm2 : BOOL;\nEND_VAR\n', implementation='GVL_Drive.bDvArm := TRUE;\nb := GVL_Drive.bDvArm;\nIF GVL_Drive.bDvArm THEN b := bDvArm; END_IF\nbDvArm2 := b;\n')
    a = k.call('plc_xref', project=plc(r), name='bDvArm')
    b = k.call('plc_xref', project=plc(r), name='GVL_Drive.bDvArm')
    return a['total'] == 5 and a['written_as'] == {'bDvArm': 2, 'GVL_Drive.bDvArm': 3} and a['counts']['write'] == 1 and b['total'] == 4


@q('W24', 'C 没有 EtherCAT 主站时说明是没有主站，不说 PLC 没运行；CONFIG 模式另外说明')
def _(r, k):
    r.open()
    from tools import runtime
    was, runtime._io_devices = runtime._io_devices, lambda: []
    try:
        with On() as m:
            a = k.err('ethercat_status')
    finally:
        runtime._io_devices = was
    with On(running=False) as m:
        b = k.err('ethercat_status')
    return a['code'] == b['code'] == 'OBJECT_NOT_FOUND' and '没有 EtherCAT 主站' in a['error'] and 'CONFIG' in b['error'].upper()


@q('W25', 'C servo_project 可以作为任务提交；撤销和写回可以只写副本名')
def _(r, k):
    r.open()
    j = k.call('job', action='submit', tool='servo_project', args={'name': 'JobServo'}, request_key='w25-servo-1')
    k.call('job', action='wait', handle=j['handle'], wait_s=20)
    name = base(r).split('/')[1]
    k.call('plc_write_object', project=r.sln, kind='GVL', name='GVL_Undo', declaration='VAR_GLOBAL\n    x : BOOL;\nEND_VAR\n')
    u = k.call('workspace_undo', workspace=name)
    w = k.call('workspace_writeback', workspace=name)
    return j['handle'] and 'undone' in json.dumps(u) and w and '还开着' in k.call('xae_quit')['note']


@q('W26', 'C 查找工具：中文说法和英文名互通')
def _(r, k):
    k.fresh(4)
    f = lambda t: {x['name'] for x in json.loads(k.t.roundtrip(k.s, dict(jsonrpc='2.0', id=1, method='tools/call', params={'name': 'twincat_search', 'arguments': {'query': t}}))[1]['result']['content'][0]['text'])}
    return {'scope_record', 'scope_create', 'scope_add'} <= f('示波器') & f('scope') and 'file_upload' in f('传文件') and 'xae_set_disabled' in f('禁用 IO') and 'workspace_undo' in f('回滚') and 'io_adapter' in f('网卡')


@q('W27', 'C 点表可以写带前缀的全名')
def _(r, k):
    r.open()
    rows = [{'tag': 'GVL_IO.bStart', 'direction': 'DI', 'terminal': 'EL1008 1'}, {'tag': 'GVL_IO.bNo', 'direction': 'DI', 'terminal': 'EL1008 2'}, {'tag': 'GVL_Other.bStart', 'direction': 'DI', 'terminal': 'EL1008 3'}]
    a = k.call('io_points', action='check', rows=rows, project=plc(r))
    g = k.call('io_points', action='generate', rows=rows[:2], gvl='GVL_IO')
    e = k.err('io_points', action='generate', rows=rows, gvl='GVL_IO')
    return a['table'][0]['variable'] == 'GVL_IO.bStart' and a['table'][1]['variable'] is None and a['table'][2]['variable'] is None and 'GVL_IO.GVL_IO' not in json.dumps(g) and 'bStart AT %I*' in g['gvl']['declaration'] and 'GVL_Other' in e['error']


@q('W28', 'C 曲线分析：按文字列分段，时间每例归零时给出提醒，where 只取一个用例')
def _(r, k):
    r.open()
    p = fs.resolve(r.sln)[1].parent / 'cases.csv'
    p.write_text('time,case,cmd,fb\n' + ''.join(f'{i * 0.01:.2f},{n},{a},{a * (1 - 0.5 ** i) if i else 0}\n' for n, a in (('up', 10), ('high', 50)) for i in range(40)), encoding='utf-8')
    f = fs.rel_of(p)
    a = k.call('signal_analyze', file=f, analyses=[{'type': 'steady', 'column': 'fb', 'by': 'case'}, {'type': 'tracking', 'cmd': 'cmd', 'fb': 'fb'}, {'type': 'tracking', 'cmd': 'cmd', 'fb': 'fb', 'from_time': 0.2, 'where': {'column': 'case', 'value': 'high'}},
                                                   {'type': 'info', 'where': {'column': 'case', 'value': 'nope'}}])['analyses']
    return [x['by'] for x in a[0]['result']['segments']] == ['up', 'high'] and 'where' in a[1]['result']['time_restarts'] and 'time_restarts' not in a[2]['result'] and 'problem' not in a[2]['result'] and '没有 nope' in a[3]['result']['problem']


@q('W29', 'C 系数正确时不再列“可能原因”')
def _(r, k):
    f = lambda g: k.call('motion_calc', kind='scaling', counts_per_motor_rev=1000, gear_ratio=4, given_factor=g)['check']
    a = f(0.09)
    return a['match'] and 'likely' not in a and f(0.09 * 4).get('likely')


@q('W30', 'C 符号注释：GBK、UTF-8、西文都认得；点名结构体成员也能找到')
def _(r, k):
    x = [ads._comment(b) for b in ('伺服状态字'.encode('gbk'), '伺服状态字'.encode('utf-8'), 'Temp 25 °C'.encode('cp1252'), b'plain', '温度°C'.encode('gbk'), 'Größe für Übergröße'.encode('cp1252'))]
    types = {'ST_AX': {'dims': [], 'subitems': [{'name': 'fPos', 'type': 'LREAL', 'size': 8, 'comment': '位置'}, {'name': 'stIn', 'type': 'ST_IN', 'size': 4}]}, 'ST_IN': {'dims': [], 'subitems': [{'name': 'nWord', 'type': 'UINT', 'size': 2}]}}
    syms = [{'name': 'GVL.stAx', 'type': 'ST_AX', 'size': 12, 'comment': ''}, {'name': 'GVL.b', 'type': 'BOOL', 'size': 1, 'comment': ''}]
    f = lambda t: [s['name'] for s in monitor._members(syms, types, t, set())]
    return x == ['伺服状态字', '伺服状态字', 'Temp 25 °C', 'plain', '温度°C', 'Größe für Übergröße'] and f('stAx.fPos') == ['GVL.stAx.fPos'] and f('GVL.*.nWord') == ['GVL.stAx.stIn.nWord']


# ------------------------------------------------------------------ speed
@q('W31', '提速：新建、修改、加入 Scope 文件都不重新加载工程，也不使上次编译作废')
def _(r, k):
    r.open()
    k.call('xae_build')
    n = k.n('opens'), k.n('builds')
    a = k.call('scope_create', project=plc(r), name='Fast1', charts=[{'name': 'A', 'signals': [{'symbol': 'MAIN.nCycles'}]}])
    k.call('scope_edit', file=a['file'], add=[{'symbol': 'MAIN.nCycles', 'name': 'again'}]) if 'add' in c.TOOLS['scope_edit'][0]['inputSchema']['properties'] else None
    names = [x['name'] for x in k.call('scope_record')['scopes']]
    k.call('xae_activate')
    return (k.n('opens'), k.n('builds')) == n and 'Fast1.tcscopex' in names


@q('W32', '提速：查设备描述只解析相关的几段，结果和整份解析一样')
def _(r, k):
    import xml.etree.ElementTree as ET
    from tools import system
    d = c.ROOT / 'output' / '_w32'
    d.mkdir(parents=True, exist_ok=True)
    f = d / 'x.xml'
    row = lambda n, extra='': f'<Device Physics="YY"><Type ProductCode="#x1" RevisionNo="#x00{n}0000">EL{n}</Type><Name LcId="1033">EL{n} T{extra}</Name><DeviceX/></Device>'
    try:
        out = []
        for pre, post in (('', ''), ('<!-- <Device> -->', ''), ('', '<Device><Type>broken EL11</Type><Device><Type>EL11</Type></Device></Device>')):
            f.write_text('<?xml version="1.0" encoding="utf-8"?><E>' + pre + ''.join(row(n) for n in (10, 11, 12)) + row(13, ' like EL11') + post + '</E>', encoding='utf-8')
            fast = [''.join(e.itertext()) for e in system._devices(f.read_bytes(), 'el11', f)]
            full = [''.join(t for x in e if x.tag in ('Type', 'Name') for t in x.itertext()) for e in ET.parse(f).iter('Device')]
            out.append([x for x in fast if 'EL11' in x] == [x for x in full if 'EL11' in x] or sorted(x for x in fast if 'EL11' in x) == sorted(x for x in full if 'EL11' in x))
            if not pre and not post:
                out.append(len(fast) == 2)
        return all(out)
    finally:
        f.unlink(missing_ok=True)
        d.rmdir()


# ------------------------------------------------------------------ code that only a real Windows runs
@q('W33', '真 Windows 才会走到的代码：没有用到未定义的名字；VisualStudio 只有写进设置才算 XAE')
def _(r, k):
    import builtins, dis, importlib
    from lib import winobs
    bad = []
    for f in sorted((c.ROOT / 'server').rglob('*.py')):
        rel = f.relative_to(c.ROOT / 'server').with_suffix('').parts
        if rel[0] not in ('lib', 'tools', 'transport', 'review') or rel[-1] == '__init__':
            continue
        try:
            m = importlib.import_module('.'.join(rel))
        except ImportError:
            continue
        todo = [compile(f.read_text(encoding='utf-8-sig'), str(f), 'exec')]
        while todo:
            code = todo.pop()
            todo += [x for x in code.co_consts if hasattr(x, 'co_code')]
            if code.co_name != '<module>':
                bad += [f'{f.name}:{code.co_name}:{i.argval}' for i in dis.get_instructions(code)
                        if i.opname == 'LOAD_GLOBAL' and not hasattr(m, i.argval) and not hasattr(builtins, i.argval)]
    class Fake:
        processes = lambda self: [(1, 0, 'tcxaeshell.exe'), (2, 0, 'devenv.exe'), (3, 0, 'notepad.exe')]
    xae = c.settings()['xae']
    old = xae['progids']
    try:
        a = winobs._Win.pids(Fake())
        xae['progids'] = ['VisualStudio.DTE.17.0'] + old
        b = winobs._Win.pids(Fake())
    finally:
        xae['progids'] = old
    if bad: print(sorted(set(bad)))
    return not bad and a == [1] and b == [1, 2]
