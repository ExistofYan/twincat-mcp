"""Stand-in for scripts/xae_worker.ps1 speaking the same line protocol. Selftest only."""
import sys, base64, hashlib, json, os, time
from pathlib import Path

MARK = '@@TCX@@'
CUR = {}
state = {'started': False, 'solution': None, 'target': '5.1.2.3.1.1', 'built': None, 'log': [],
         'tree': {'TIPC': ['PLC1'], 'TIPC^PLC1': ['PLC1 Project'], 'TIPC^PLC1^PLC1 Project': ['References', 'POUs'], 'TINC': [], 'TIID': [], 'TIRT': ['PlcTask']}, 'task': {'Priority': '20', 'CycleTime': '100000'},
         'links': [], 'disabled': {}, 'context': {}, 'pv': ['', ''],
         'refs': {'Tc2_Standard': ['3.3.3.0', False], 'Tc2_System': ['3.4.26.0', False]}}
state['tree'].update({'TIAN': [], 'TIXC': [], 'TIRC': ['TcCOM Objects'], 'TIRC^TcCOM Objects': []})
import re as _re


def out(obj):
    sys.stdout.write(MARK + json.dumps(obj, ensure_ascii=False) + '\n')
    sys.stdout.flush()


def fail(code, msg, hint=''):
    raise RuntimeError(json.dumps({'code': code, 'error': msg, 'hint': hint}))


# ---- running XAEs are kept in a file (FAKE_XAE_ROT), so that they outlive this process as real ones do
ROT = os.environ.get('FAKE_XAE_ROT', '')


def rot():
    try:
        return json.loads(Path(ROT).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []


def rot_save(rows):
    if ROT:
        Path(ROT).write_text(json.dumps(rows), encoding='utf-8')


def me(**change):
    rows = rot()
    row = next((r for r in rows if r['pid'] == state.get('pid')), None)
    if row and change:
        row.update(change)
        rot_save(rows)
    return row


def alive():
    if state['started'] and not me():
        state.update(started=False, solution=None)
        fail('XAE_NOT_STARTED', 'XAE 已被关闭或失去连接')


def status():
    h = {'worker_pid': os.getpid(), 'started': state['started'], 'owned': state.get('owned', True), 'progid': 'Fake.DTE',
         'pid': state.get('pid', 0) if state['started'] else 0}
    if state['started']:
        h.update(solution_open=bool(state['solution']), solution=state['solution'] or '')
        if state['solution']:
            h['project_loaded'] = not state.get('dead')
        if state['solution']:
            h.update(target=state['target'], twincat_started=True,
                     plcs=[{'name': 'PLC1', 'path': 'TIPC^PLC1', 'project_path': 'TIPC^PLC1^PLC1 Project'}])
    return h


# ---- the loaded project: like XAE it compiles what it has loaded, not what is on disk
# An NC axis as ProduceXml of 3.1.4026 shows it (element names from public projects), reduced to what the tests use.
AXIS = {'AxisType': '1', 'AxisParam/Unit': 'mm', 'AxisParam/Dynamic/Acceleration': '1500', 'AxisParam/Dynamic/Deceleration': '1500', 'AxisParam/Dynamic/Jerk': '2250', 'AxisParam/Velo/RefSearch': '30', 'AxisParam/Velo/RefSync': '30',
        'AxisParam/Velo/SlowManual': '100', 'AxisParam/Velo/FastManual': '600', 'AxisParam/Velo/Fast': '2000', 'AxisParam/Velo/Maximum': '2000', 'Encoder/EncType': '1', 'Encoder/EncParam/ScaleFactorNumerator': '0.0001',
        'Encoder/EncParam/ScaleFactorDenominator': '1', 'Encoder/EncParam/Inverse': 'false', 'Encoder/EncParam/SoftEndMinControl/Enable': 'false', 'Encoder/EncParam/SoftEndMinControl/Range': '0',
        'Encoder/EncParam/SoftEndMaxControl/Enable': 'false', 'Encoder/EncParam/SoftEndMaxControl/Range': '0', 'Drive/DrvType': '5', 'Drive/DrvParam/Inverse': 'false', 'Drive/DrvParam/Analog/VeloReferenz': '2200',
        'Controller/CtrType': '1', 'Controller/CtrParam/PosDiffControl/Enable': 'true', 'Controller/CtrParam/PosDiffControl/Range': '5', 'Controller/CtrParam/PID/PosKp': '1'}
TYPES = {'CANopen-DS402': ('19', '16'), 'Sercos': ('5', '7')}


def axis_state(path):
    return state.setdefault('axes', {}).setdefault(path, {k: v for k, v in AXIS.items() if k not in state.get('axis_without', ())})


def axis_xml(path):
    tree = {}
    for k, v in axis_state(path).items():
        node = tree
        for part in k.split('/')[:-1]:
            node = node.setdefault(part, {})
        node[k.split('/')[-1]] = v
    emit = lambda d: ''.join(f'<{k}>{emit(v) if isinstance(v, dict) else v}</{k}>' for k, v in d.items())
    return f'<TreeItem><ItemName>{path.split("^")[-1]}</ItemName><NcAxisDef>{emit(tree)}</NcAxisDef></TreeItem>'


def axis_consume(path, xml):
    """Like the real one: only what was sent changes, a wrong number becomes 0, an unknown element is ignored, and nothing is reported."""
    import xml.etree.ElementTree as ET
    ax = axis_state(path)

    def walk(e, base):
        for x in e:
            k = base + x.tag
            if len(x):
                walk(x, k + '/')
            elif k.startswith('IoItem/') or k == 'AxisIoType':
                if k == 'AxisIoType' and ax.get(k) != x.text:            # another kind of axis: encoder and drive start again with their defaults
                    ax.update({n: v for n, v in AXIS.items() if n.startswith(('Encoder/', 'Drive/')) and n in ax})
                    ax['Encoder/EncType'], ax['Drive/DrvType'] = TYPES[x.text]
                ax[k] = x.text
            elif k in ax and k not in state.get('axis_deaf', ()):
                old, new = ax[k], x.text or ''
                try:
                    float(old)
                    try:
                        float(new)
                    except ValueError:
                        new = '0'
                except ValueError:
                    pass
                ax[k] = new
    walk(ET.fromstring(xml).find('NcAxisDef'), '')


def unsaved():
    """'unsaved': a number of files elsewhere. 'docs': {path: {text, sha, auto}}; auto: XAE loads the file again when it changes on disk."""
    row = me() or {}
    docs = row.get('docs') or {}
    left = {p: d for p, d in docs.items() if not (d.get('auto') and hashlib.sha256(Path(p).read_bytes()).hexdigest() != d['sha'])}
    if len(left) != len(docs):
        me(docs=left)
    return ['x'] * row.get('unsaved', 0) + list(left)


def load_project(count=True):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
    from lib import stsim
    state['project'] = stsim.Project.from_folder(Path(state['solution']).parent)
    if count:
        counter('opens')


def counter(name):
    if ROT:
        f = Path(ROT + '.' + name)
        f.write_text(str(int(f.read_text()) + 1 if f.exists() else 1))


# ---- what XAE writes when it saves: only after the test asked for it (op fake_persist)
def disk():
    return sorted(Path(state['solution']).parent.rglob('*.tsproj'))[0]


def fs_text(p):
    b = p.read_bytes()
    try:
        return b.decode('utf-8-sig')
    except UnicodeDecodeError:
        return b.decode('gbk')


def keep():
    return {'links': [list(x) for x in state['links']], 'tree': state['tree'], 'task': state['task'], 'platform': state.get('platform')}


def write_disk():
    if os.environ.get('FAKE_XAE_PERSIST') and not state.get('persist'):
        state['persist'] = json.dumps(keep())
    if state.get('persist'):
        p = disk()
        text = _re.sub(r'<!--FAKE .*?-->', '', fs_text(p), flags=_re.S)
        new = text + '<!--FAKE ' + base64.b64encode(json.dumps(keep()).encode()).decode() + '-->'
        if new != fs_text(p):
            p.write_text(new, encoding='utf-8')


# ---- the field: what a scan would find. Set by a test: {'devices': [{name, sub, adapter}], 'boxes': {adapter: [box]}, 'refuse': text}
# box: {name, vendor, product, rev, type, item (5/6), pdos: [(name, 'in'|'out', [(entry, type, index, sub)])], kids: [box]}
def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;')


# a drive with settable process data: 'idle': [(name, 'in'|'out', [(entry, type, index, sub)])] and 'pdo': {name: {index, fixed, mandatory, exclude: [index]}}
WIDE = {'BIT': 1, 'BOOL': 1, 'BYTE': 8, 'SINT': 8, 'USINT': 8, 'INT': 16, 'UINT': 16, 'WORD': 16, 'DINT': 32, 'UDINT': 32, 'DWORD': 32}


def pdo_index(b, name, side):
    rows = [x for x in [*b.get('pdos', ()), *b.get('idle', ())] if x[1] == side]
    return b.get('pdo', {}).get(name, {}).get('index') or (0x1A00 if side == 'in' else 0x1600) + [x[0] for x in rows].index(name)


def pdo_xml(b):
    if b.get('no_pdo_list'):
        return ''
    out = ''
    for side, n, typ in (('out', 2, 'Outputs'), ('in', 3, 'Inputs')):
        out += f'<Sm{n}><Type>{typ}</Type><StartAddress>{4096 * n}</StartAddress><ControlByte>32</ControlByte><Enable>1</Enable>' + ''.join(f'<Pdo>{pdo_index(b, x[0], side)}</Pdo>' for x in b.get('pdos', ()) if x[1] == side) + f'</Sm{n}>'
    for on, rows in ((True, b.get('pdos', ())), (False, b.get('idle', ()))):
        for name, side, ents in rows:
            o, tag = b.get('pdo', {}).get(name, {}), 'TxPdo' if side == 'in' else 'RxPdo'
            out += (f'<{tag}' + (' Fixed="true"' if o.get('fixed') else '') + (' Mandatory="true"' if o.get('mandatory') else '') + ((' Sm="3"' if side == 'in' else ' Sm="2"') if on else '') + f'><Index>#x{pdo_index(b, name, side):04x}</Index><Name>{esc(name)}</Name>'
                    + ''.join(f'<Exclude>#x{x:04x}</Exclude>' for x in o.get('exclude', ()))
                    + ''.join(f'<Entry><Index>#x{e[2]:04x}</Index><SubIndex>{e[3]}</SubIndex><BitLen>{WIDE.get(e[1], 8)}</BitLen><Name>{esc(e[0])}</Name><DataType>{e[1]}</DataType></Entry>' for e in ents) + f'</{tag}>')
    return '<ProcessData>' + out + '</ProcessData>'


def pdo_consume(path, xml):
    """Like the real one: the whole list is replaced; a PDO that is not assigned is idle, the content of a fixed one never changes."""
    import xml.etree.ElementTree as ET
    b, pd = state['found'][path], ET.fromstring(xml).find('EtherCAT/Slave/ProcessData')
    if state.get('pdo_deaf'):
        return
    num = lambda t: int(t[2:], 16) if t.startswith('#x') else int(t)
    on = {num(x.text) for sm in ('Sm2', 'Sm3') for x in pd.findall(sm + '/Pdo')}
    old = {x[0]: x[2] for x in [*b.get('pdos', ()), *b.get('idle', ())]}
    act, idle, opt = [], [], {}
    for e in [x for x in pd if x.tag in ('RxPdo', 'TxPdo')]:
        n = e.findtext('Name')
        ents = [(x.findtext('Name'), x.findtext('DataType'), num(x.findtext('Index')), num(x.findtext('SubIndex'))) for x in e.findall('Entry')]
        opt[n] = {'index': num(e.findtext('Index')), 'fixed': e.get('Fixed') == 'true', 'mandatory': e.get('Mandatory') == 'true', 'exclude': [num(x.text) for x in e.findall('Exclude')]}
        (act if num(e.findtext('Index')) in on else idle).append((n, 'in' if e.tag == 'TxPdo' else 'out', old[n] if opt[n]['fixed'] else ents))
    b.update(pdos=act, idle=idle, pdo=opt)
    if state.get('pdo_loses'):
        state['links'] = [q for q in state['links'] if not any(x.startswith(path + '^') for x in q)]
    pdo_tree(path, b)


def pdo_tree(p, b):
    kids = [k for k in state['tree'].get(p, []) if p + '^' + k in state.get('found', {})]
    state['tree'][p] = [x[0] for x in b.get('pdos', ())] + ['WcState', 'InfoData'] + kids
    if b.get('item') == 5:
        state['tree'].update({p + '^WcState': ['WcState', 'InputToggle'], p + '^InfoData': ['State'] + ([] if b.get('no_ads') else ['AdsAddr']), **({} if b.get('no_ads') else {p + '^InfoData^AdsAddr': ['netId', 'port']})})
    for name, _, ents in b.get('pdos', ()):
        state['tree'][p + '^' + name] = []
        for e in ents:
            at = p + '^' + name
            for part in e[0].split('__'):
                if part not in state['tree'].setdefault(at, []):
                    state['tree'][at].append(part)
                at += '^' + part


def field_scan(path):
    f = state['field']
    if f.get('refuse'):
        fail('XAE_FAILED', 'XAE 操作 consume 失败：' + f['refuse'])

    def add(parent, b):
        p, n = parent + '^' + b['name'], 2
        kids = state['tree'].setdefault(parent, [])
        if b['name'] in kids:
            return
        kids.append(b['name'])
        state.setdefault('found', {})[p] = b
        pdo_tree(p, b)
        for k in b.get('kids', ()):
            add(p, k)
    for b in f['boxes'].get(state.get('adapters', {}).get(path), []):
        add(path, b)


def write_io():
    """The I/O section as XAE saves it: what the scan found and is still in the tree."""
    def box(p, n):
        b = state['found'][p]
        on = [x[0] for x in b.get('pdos', ())]
        pd = ''.join(f'<Pdo Name="{esc(nm)}" Index="#x{pdo_index(b, nm, d):04x}"' + (' InOut="1"' if d == 'out' else '') + ((' SyncMan="3"' if d == 'in' else ' SyncMan="2"') if nm in on else '') + '>' + ''.join(
            f'<Entry Name="{esc(e[0])}" Index="#x{e[2]:04x}" Sub="#x{e[3]:02x}"><Type>{e[1]}</Type></Entry>' for e in ents) + '</Pdo>' for nm, d, ents in [*b.get('pdos', ()), *b.get('idle', ())])
        pd += '<DcMode>' + b'DC-Synchron\0\0\0\0\0'.hex() + '</DcMode>' if b.get('item') == 5 else ''
        return (f'<Box Id="{n}" BoxType="9099"><Name>{esc(b["name"])}</Name><EtherCAT VendorId="#x{b["vendor"]:08x}" ProductCode="#x{b["product"]:08x}" RevisionNo="#x{b["rev"]:08x}" Type="{esc(b["type"])}">{pd}</EtherCAT>'
                + ''.join(box(p + '^' + k, n * 20 + i) for i, k in enumerate(state['tree'][p]) if p + '^' + k in state['found']) + '</Box>')
    devs = ''.join(f'<Device Id="{i}" DevType="111"><Name>{esc(d)}</Name>' + ''.join(box(f'TIID^{d}^{k}', n) for n, k in enumerate(state['tree'].get('TIID^' + d, []), 1) if f'TIID^{d}^{k}' in state.get('found', {})) + '</Device>'
                   for i, d in enumerate(state['tree']['TIID'], 1))
    p = disk()
    t = fs_text(p)
    new = _re.sub(r'<Io>.*?</Io>', '', t, flags=_re.S).replace('</Project>', f'<Io>{devs}</Io></Project>', 1)
    if new != t:
        p.write_text(new, encoding='utf-8')


# ---- C++ projects on disk, as the wizards leave them (state cpp_files: {'vcx','h','cpp','tmc'} texts with @P project, @M module, @G class id)
def cpp_dir(p):
    return disk().parent / p


def cpp_write(p, m=None):
    t, d = state['cpp_files'], cpp_dir(p)
    d.mkdir(exist_ok=True)
    rows = state.setdefault('cpp', {}).setdefault(p, [])
    if m:
        rows.append(m)
        g = '{8f5bb6e5-6bfc-4ee9-a7ce-%012x}' % len(rows)
        fill = lambda s: s.replace('@P', p).replace('@M', m).replace('@G', g)
        (d / (m + '.h')).write_text(fill(t['h']), encoding='utf-8')
        (d / (m + '.cpp')).write_text(fill(t['cpp']), encoding='utf-8')
        x = d / (p + '.tmc')
        x.write_text(x.read_text(encoding='utf-8').replace('\t</Modules>', fill(t['tmc']) + '\t</Modules>'), encoding='utf-8')
    else:
        (d / (p + '.tmc')).write_text('<?xml version="1.0"?>\n<TcModuleClass>\n\t<Modules>\n\t</Modules>\n</TcModuleClass>\n', encoding='utf-8')
        (d / (p + 'Services.h')).write_text('#pragma once\n///<AutoGeneratedContent id="DataTypes">\n///</AutoGeneratedContent>\n', encoding='utf-8')
    inc = ''.join(f'    <ClCompile Include="{r}.cpp" />\n' for r in rows) + f'    <ClInclude Include="{p}Services.h" />\n' + ''.join(f'    <ClInclude Include="{r}.h" />\n' for r in rows)
    (d / (p + '.vcxproj')).write_text(t['vcx'].replace('@P', p).replace('@I', inc), encoding='utf-8')


def cpp_modules(p):
    import xml.etree.ElementTree as ET
    return ET.fromstring((cpp_dir(p) / (p + '.tmc')).read_text(encoding='utf-8')).findall('Modules/Module')


def cpp_generate(p):
    """Like the TMC code generator: structures and members from the .tmc into the marked sections."""
    if state.get('gen_deaf'):
        return
    f, body = cpp_dir(p) / (p + 'Services.h'), ''
    for m in cpp_modules(p):
        n = m.findtext('Name')
        for a in m.iterfind('DataAreas/DataArea'):
            body += f'typedef struct _{n[1:]}{a.findtext("Name")}\n{{\n' + ''.join(f'\t{s.findtext("BaseType")} {s.findtext("Name")};\n' for s in a.iterfind('Symbol')) + f'}} {n[1:]}{a.findtext("Name")};\n'
        h = cpp_dir(p) / (n[1:] + '.h')
        mem = ''.join(f'\t{x.findtext("BaseType")} m_{x.findtext("Name")};\n' for x in m.iterfind('Parameters/Parameter')) + ''.join(f'\t{n[1:]}{a.findtext("Name")} m_{a.findtext("Name")};\n' for a in m.iterfind('DataAreas/DataArea'))
        h.write_text(_re.sub(r'(<AutoGeneratedContent id="Members">\n).*?(///</Auto)', lambda k: k[1] + mem + k[2], h.read_text(encoding='utf-8'), flags=_re.S), encoding='utf-8')
    f.write_text(f'#pragma once\n///<AutoGeneratedContent id="DataTypes">\n{body}///</AutoGeneratedContent>\n', encoding='utf-8')


def cpp_instance(par, path, guid):
    """The areas of the class as nodes below the new instance."""
    for p in state.get('cpp', {}):
        for m in cpp_modules(p):
            if m.get('GUID').lower() == guid.lower():
                state['tree'][path] = [a.findtext('Name') for a in m.iterfind('DataAreas/DataArea')]
                for a in m.iterfind('DataAreas/DataArea'):
                    state['tree'][f'{path}^{a.findtext("Name")}'] = [s.findtext('Name') for s in a.iterfind('Symbol')]
                return
    fail('XAE_FAILED', 'XAE 操作 create 失败：class not found')


def read_disk():
    if state.get('persist'):
        m = _re.search(r'<!--FAKE (.*?)-->', disk().read_text(encoding='utf-8'), _re.S)
        d = json.loads(base64.b64decode(m[1])) if m else json.loads(state['persist'])
        state.update(d, links=[tuple(x) for x in d['links']])


def need_var(p):
    """A variable is checked when the test has described its group in the tree."""
    base = p.rsplit('^', 1)[0]
    if state.get('strict') and p.rsplit('^', 1)[-1] not in state['tree'].get(base, []):
        fail('XAE_FAILED', 'XAE 操作 link 失败：the variable does not exist')


def task_error():
    """The real compiler refuses a PLC task without a system task of the same priority and cycle."""
    root = Path(state['solution']).parent
    out = []
    for t in root.rglob('*.TcTTO'):
        s = t.read_text(encoding='utf-8-sig')
        cyc, pr = (int(_re.search(rf'<{k}>(\d+)<', s)[1]) for k in ('CycleTime', 'Priority'))
        for p in root.rglob('*.tsproj'):
            if t.parent.name + '.plcproj' in p.read_text(encoding='utf-8-sig') and not any(
                    f'Priority="{pr}"' in m and f'CycleTime="{cyc * 10}"' in m for m in _re.findall(r'<Task\b[^>]*>', p.read_text(encoding='utf-8-sig'))):
                out.append({'level': 'error', 'text': f'No Task below System->Tasks exists with Priority {pr} and CycleTime {cyc / 1000:g}ms', 'file': '', 'line': 0, 'project': 'PLC1'})
    return out


def errors(a=None):
    a = a or {}
    items = list(state.get('extra') or [])
    if state['solution']:
        for d in state['project'].compile():
            items.append({'level': 'error', 'text': d['code'] + ': ' + d['message'], 'file': str(d['file']), 'line': d['line'], 'project': 'PLC1'})
        items += task_error()
        for typ, member in state.get('absent') or []:          # what the installed library does not have, in the words of the real compiler
            for u in state['project'].units.values():
                if member and _re.search(rf'\.{member}\b', u.impl_text or ''):
                    items.append({'level': 'error', 'text': f"'{member}' is no component of '{typ.upper()}'", 'file': u.obj, 'line': 1, 'project': 'PLC1'})
                if not member and _re.search(rf':\s*{typ}\s*;', u.decl_text or ''):
                    items.append({'level': 'error', 'text': f"Unknown type: '{typ}'", 'file': u.obj, 'line': 1, 'project': 'PLC1'})
    items += state.get('stale') or []
    items.append({'level': 'warning', 'text': 'C0373: Dummy warning', 'file': '', 'line': 0, 'project': 'PLC1'})
    cnt = {k: sum(i['level'] == k for i in items) for k in ('error', 'warning', 'message')}
    hit = [i for i in items if (not a.get('level') or i['level'] == a['level']) and (a.get('text') or '').lower() in (i['text'] + '\n' + i['file']).lower()]
    hit.sort(key=lambda i: ('error', 'warning', 'message').index(i['level']))
    top = hit[:a.get('max') or 500]
    return {'total': len(items), 'counts': cnt, 'matched': len(hit), 'truncated': len(hit) > len(top), 'items': top}


EVENT = '''<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><Provider Name='Application Error'/><EventID Qualifiers='0'>1000</EventID>
<TimeCreated SystemTime='2026-12-28T01:30:00.000000000Z'/></System><EventData><Data>TcXaeShell.exe</Data><Data>15.0.0.0</Data><Data>5a000000</Data>
<Data>TwinCAT System Manager.dll</Data><Data>3.1.0.4394</Data><Data>6aba6281</Data><Data>c0000005</Data><Data>{offset}</Data><Data>{pid:x}</Data><Data>{born:x}</Data>
<Data>C:\\x\\TcXaeShell.exe</Data><Data>C:\\TwinCAT\\3.1\\x\\TwinCAT System Manager.dll</Data><Data>id</Data></EventData></Event>'''


def crash(name, a):
    """XAE ends in the middle of an operation. The plan is a file: {ops, times, mode, normal_only, record}."""
    f = Path(ROT + '.crash') if ROT else None
    plan = json.loads(f.read_text()) if f and f.exists() else None
    if not plan or name not in plan['ops'] or plan.get('normal_only') and a.get('plain') or plan['times'] < 1:
        return
    plan['times'] -= 1
    f.write_text(json.dumps(plan))
    if name == 'new_project':
        os.makedirs(a['dir'])                # XAE has already made the folder
    pid = state['pid']
    if plan.get('record', True):
        with open(ROT + '.events', 'a', encoding='utf-8') as e:
            e.write(EVENT.format(offset='00bce808' if plan['times'] % 2 else '00b1d5f3', pid=pid, born=pid * 10))
    if plan.get('mode') == 'reporting':     # the process is still listed while Windows writes the dump; the call never returns
        me(reporting=True)
        time.sleep(60)
    rot_save([r for r in rot() if r['pid'] != pid])
    state.update(started=False, solution=None)
    if plan.get('mode') == 'rpc':           # as reported: XAE_FAILED with the RPC error of the lost server
        fail('XAE_FAILED', f'XAE 操作 {name} 失败：远程过程调用失败。 (异常来自 HRESULT:0x800706BE)')
    fail('XAE_DIED', 'XAE 进程已退出')


def show(d, phase):
    """One window of XAE. It stays until somebody answers it, or for_s seconds."""
    out({'id': CUR['id'], 'progress': d.pop('phase', phase)})
    for_s = d.pop('for_s', None)
    me(state='dialog', dialog=d)
    end = time.time() + (for_s or 30)
    while (me() or {}).get('state') == 'dialog' and time.time() < end:
        time.sleep(0.05)
    me(state='visible', dialog=None)


def op(name, a):
    fault = os.environ.get('FAKE_XAE_FAULT', '')
    flag = Path(ROT + '.fault') if ROT else None
    if flag and flag.exists():
        fault = flag.read_text()
    crash(name, a)
    if fault == 'busy' and name in ('build', 'open', 'sync_text'):
        flag.unlink()
        fail('XAE_BUSY', 'XAE 正忙或有对话框打开', '到离线机处理对话框后重试')
    if fault == 'crash' and name in ('build', 'open'):     # XAE is gone and the call into it never returns
        flag.unlink()
        rot_save([r for r in rot() if r['pid'] != state.get('pid')])
        time.sleep(60)
    if fault == 'slow' and name in ('build', 'open'):
        flag.unlink()
        time.sleep(6)
    if fault == 'die' and name == 'build':
        flag.unlink()
        counter('builds')
        os._exit(3)                      # work was done, the answer is lost
    if name not in ('ping', 'instances', 'start', 'quit', 'sleep'):
        alive()
    need = name not in ('ping', 'status', 'start', 'quit', 'sleep', 'instances')
    if need and not state['started']:
        fail('XAE_NOT_STARTED', 'XAE 尚未启动', '先调用 xae_start')
    if name == 'ping':
        return {'pong': True}
    if name == 'status':
        if state.get('mute'):                    # XAE does not answer: the real worker asks again and again until its time is over
            if a.get('budget') and not state.get('mute_hard'):
                time.sleep(min(state['mute'], a['budget'] / 1000))
                return {'started': True, 'pid': state.get('pid'), 'incomplete': True}
            time.sleep(state['mute'])
        h = status()
        if a.get('detail'):
            h.update(silent_mode={'policy': os.environ.get('TCMCP_SILENT'), 'problem': None}, target_platform=state.get('platform') or 'TwinCAT RT (x64)')
        return h
    if name == 'fake_setup':                  # {tree: {path: [children]}, strict, persist, extra}
        state['tree'].update(a.pop('tree', {}))
        state.update(a)
        if a.get('persist'):
            state['persist'] = json.dumps(keep())
        return {}
    if name == 'start':
        if a.get('mode') == 'attach':
            row = next((r for r in rot() if r['pid'] == a.get('pid')), None)
            if not row:
                fail('XAE_NOT_RUNNING', '没有可复用的 XAE')
            state.update(started=True, owned=bool(a.get('owned')), pid=row['pid'], solution=row['solution'] or None)
            if state['solution']:
                load_project()
        elif not state['started']:
            rows = rot()
            pid = max([r['pid'] for r in rows] + [9000]) + 1
            rows.append({'pid': pid, 'created': pid * 10, 'solution': '', 'readable': True, 'unsaved': 0, 'state': 'visible'})
            rot_save(rows)
            counter('launches')
            state.update(started=True, owned=True, pid=pid)
        h = status()
        h['attached'] = a.get('mode') == 'attach'
        return h
    if name == 'instances':
        return {'instances': [{k: r.get(k) for k in ('pid', 'solution', 'unsaved', 'readable')} for r in rot() if not r.get('unlisted')]}
    if name == 'docs':
        return {'unsaved': unsaved(), 'autoload': True}
    if name == 'save_docs':
        row = me() or {}
        docs = dict(row.get('docs') or {})
        for p in list(docs):
            if p in a['files'] and not row.get('stubborn'):
                Path(p).write_bytes(docs.pop(p)['text'].encode('utf-8'))
        me(docs=docs)
        return {'unsaved': unsaved(), 'problems': []}
    if name == 'show':
        me(state='visible')
        return {'window_visible': True}
    if name == 'sleep':
        time.sleep(float(a.get('s', 3)))
        return {}
    if name == 'new_project':
        import shutil
        d = Path(a['dir'])
        if d.exists():
            fail('OBJECT_EXISTS', '目录已存在')
        shutil.copytree(os.environ['FAKE_XAE_SAMPLE'], d)
        sln = d / (a['name'] + '.sln')
        (d / 'DemoMachine.sln').rename(sln)
        state['solution'] = str(sln)
        me(solution=str(sln))
        load_project()
        h = status()
        h.update(created=str(sln), template=(a.get('templates') or [''])[0], plc_template='Standard PLC Template.plcproj')
        return h
    if name == 'open':
        if not os.path.isfile(a['path']):
            fail('FILE_NOT_FOUND', '找不到解决方案 ' + a['path'])
        broken = Path(ROT + '.broken') if ROT else None         # number of times the project does not load
        if broken and broken.exists():
            n = int(broken.read_text())
            broken.write_text(str(n - 1)) if n > 1 else broken.unlink()
            out({'id': CUR['id'], 'progress': '等待 TwinCAT 工程加载，已 10 秒'})
            state['solution'], state['dead'] = a['path'], True
            me(solution=a['path'])
            err = json.dumps({'code': 'PROJECT_LOAD_FAILED', 'error': 'XAE 的 TwinCAT 工程系统在加载时出错（等了 24 秒）', 'hint': '',
                              'detail': {'state': 'error', 'plain': bool(a.get('plain')), 'output': '未将对象引用设置到对象的实例。'}}, ensure_ascii=False)
            raise RuntimeError(err)
        row = me() or {}
        if state['solution'] == a['path'] and not a.get('reload') and not state.get('dead'):
            return dict(status(), reopened=False)
        if unsaved():
            fail('XAE_UNSAVED', 'XAE 中有未保存的文件')
        if state['solution'] == a['path'] and not a.get('reload') and not state.get('dead'):
            return dict(status(), reopened=False)
        p = sorted(Path(a['path']).parent.rglob('*.tsproj'))
        try:
            p and p[0].read_bytes().decode('utf-8-sig')
        except UnicodeDecodeError:
            fail('PROJECT_LOAD_FAILED', 'XAE 读不了这个 .tsproj 的编码')
        state['solution'] = a['path']
        for v in state['tree'].values():                 # empty nodes were never saved
            v[:] = [k for k in v if k]
        me(solution=a['path'])
        state['dead'] = False
        load_project()
        read_disk()
        return dict(status(), reopened=True)
    if name in ('close',):
        if unsaved() and not a.get('save'):
            fail('XAE_UNSAVED', 'XAE 中有未保存的文件，未关闭')
        state['solution'] = None
        me(solution='')
        return {'closed': True}
    if not state['solution'] and name not in ('quit',):
        fail('NO_SOLUTION', '尚未打开 TwinCAT 工程', '先调用 xae_open')
    if name == 'save':
        if state.get('field'):
            write_io()
        write_disk()
        if state.get('gbk'):                     # XAE on a Chinese Windows
            p = disk()
            t = fs_text(p)
            p.write_bytes((t if state['gbk'] in t else t.replace('</TcSmProject>', '<!-- ' + state['gbk'] + ' --></TcSmProject>')).encode('gbk'))
        return {'saved': True}
    if name == 'build':
        counter('builds')
        before = state.get('last') or {'items': []}
        if a.get('plcproj'):
            state['log'].append(('build_one', a['plcproj'], a['config']))
        if fault == 'skip':
            return {'total': 0, 'counts': {'error': 0, 'warning': 0, 'message': 0}, 'items': [], 'failed_projects': 0, 'before': before,
                    'output': '========== Build: 0 succeeded, 0 failed, 0 up-to-date, 1 skipped ==========\n'}
        if fault == 'stale':
            state['stale'] = [{'level': 'error', 'text': "C0046: Identifier 'nOld' not defined", 'file': '', 'line': 1, 'project': 'PLC1'}]
            before = {'items': state['stale']}
        old = state.get('stuck') or []                   # errors that no build removes; only the command does, if this XAE has it
        wiped = {'removed': bool(old) and not state.get('no_clear'), 'count': len(old), 'items': old[:10], 'problem': state.get('no_clear') or ''}
        if wiped['removed']:
            state['stuck'] = []
        elif old:
            before = {'items': before['items'] + old}
        r = errors()
        for x in state.get('stuck') or []:
            r['items'].append(dict(x))
            r['counts']['error'] += 1
            r['total'] += 1
        state['stale'] = []
        for g in state['project'].units.values() if state.get('project') else ():      # AXIS_REF variables appear in the process image after a build
            for m in _re.finditer(r'(?im)^\s*(\w+)\s+AT\s+%([IQ])\*', g.decl_text or '') if g.kind in ('GVL', 'PROGRAM') and not state.get('no_image') else ():       # so do the %I* and %Q* variables
                side = {'I': 'Inputs', 'Q': 'Outputs'}[m[2].upper()]
                for part, kid in (('TIPC^PLC1', 'PLC1 Instance'), ('TIPC^PLC1^PLC1 Instance', 'PlcTask ' + side), (f'TIPC^PLC1^PLC1 Instance^PlcTask {side}', f'{g.obj}.{m[1]}')):
                    if kid not in state['tree'].setdefault(part, []):
                        state['tree'][part].append(kid)
            for v in g.vars if g.kind == 'GVL' else ():
                if v['type'][0] == 'name' and v['type'][2].upper() == 'AXIS_REF':
                    for side, member in (('Inputs', 'NcToPlc'), ('Outputs', 'PlcToNc')):
                        n = f'{g.obj}.{v["name"]}.{member}'
                        for part, kid in (('TIPC^PLC1', 'PLC1 Instance'), ('TIPC^PLC1^PLC1 Instance', 'PlcTask ' + side), (f'TIPC^PLC1^PLC1 Instance^PlcTask {side}', n)):
                            if kid not in state['tree'].setdefault(part, []):
                                state['tree'][part].append(kid)
        bad = 1 if r['counts']['error'] - len(state.get('stuck') or []) and fault != 'stale' else 0
        if old:
            r['old_errors'] = wiped
        r.update(failed_projects=bad, before=before,
                 output=f'------ Build started ------\n========== 生成: 成功 {1 - bad} 个，失败 {bad} 个，最新 0 个，跳过 0 个 ==========\n')
        for k, v in (state.get('say') or {}).items():
            r[k] = v
        state['last'] = {'items': r['items']}
        return r
    if name == 'output':
        return {'panes': [{'name': 'TwinCAT', 'build': False, 'chars': 3, 'text': 'abc', 'problem': ''}, {'name': 'Build', 'build': True, 'chars': 1, 'text': state.get('out', 'Build started'), 'problem': ''}], 'typed': True, 'problem': ''}
    if name == 'sync_text':
        if unsaved():
            fail('XAE_UNSAVED', 'XAE 中有未保存的文件')
        if fault == 'nosync':
            fail('SYNC_UNAVAILABLE', 'XAE 未启用外部修改自动加载')
        counter('syncs')
        for it in a['items']:
            if not state['project'].set_text(it['path'].split('^')[3:], it['part'], it['text']):
                fail('OBJECT_NOT_FOUND', '树节点不存在：' + it['path'])
        return {'verified': True, 'items': []}
    if name == 'clear_errors':
        old = state.get('stuck') or []
        ok = not state.get('no_clear')
        if ok:
            state['stuck'] = []
        return {'cleared': ok, 'before': {'error': len(old)}, 'left': {'error': 0 if ok else len(old)}, 'errors': old if ok else [], 'problem': state.get('no_clear') or ''}
    if name == 'adapters':
        return {'adapters': state.get('cards', [{'description': 'Intel(R) Ethernet I219', 'connection': '以太网', 'guid': '{11111111-2222-3333-4444-555555555555}', 'mac': '00:01:05:AA:BB:CC', 'service': 'e1d', 'connected': True},
                                                {'description': 'TwinCAT-Intel PCI Ethernet Adapter (Gigabit)', 'connection': 'EtherCAT', 'guid': '{AAAAAAAA-2222-3333-4444-555555555555}', 'mac': '00:01:05:DD:EE:FF', 'service': 'TcI8254x', 'connected': True}])}
    if name == 'errors':
        return dict(errors(a), system_messages='Term 2: no physical device')
    if name == 'lookup':
        if state.get('plc_auto'):            # XAE loads a PLC again when its .plcproj has changed on disk
            load_project(False)
        top = 'TIPC^PLC1^PLC1 Project^'
        have = {u.obj.upper() for u in state['project'].units.values()} if state.get('project') else set()
        ok = lambda p: p.startswith(top) and p.rsplit('^', 1)[-1].upper() in have or p in state['tree'] or p.rsplit('^', 1)[-1] in state['tree'].get(p.rsplit('^', 1)[0], [])
        return {'items': [{'path': p, 'found': bool(ok(p)), 'tree_path': p} for p in a['paths']], 'tasks': list(state['tree']['TIRT'])}
    if name == 'tree':
        p = a.get('path') or 'TIPC'
        if p not in state['tree'] and p.rsplit('^', 1)[-1] not in state['tree'].get(p.rsplit('^', 1)[0], []):
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + p)
        def node(path, depth):
            kids = state['tree'].get(path, [])
            if state.get('lazy') and path.endswith(' Instance'):          # as reported from a real XAE: 0 children, although each can be looked up
                kids = []
            h = {'name': path.split('^')[-1], 'path': path, 'child_count': len(kids)}
            if path in state.get('found', {}):
                h['type'] = state['found'][path].get('item', 5)
            if depth > 0 and kids:
                h['children'] = [node(path + '^' + k, depth - 1) for k in kids]
            return h
        return node(p, int(a.get('depth') or 0))
    if name == 'xml':
        p = a['path']
        if p == 'TIRT^PlcTask':
            t = state['task']
            x = f"<TreeItem><ItemName>PlcTask</ItemName><TaskDef><Priority>{t['Priority']}</Priority><CycleTime>{t['CycleTime']}</CycleTime><AmsPort>350</AmsPort></TaskDef></TreeItem>"
        elif p == 'TIRS':
            r = state.setdefault('rt', {'max': '4', 'iso': '1', 'aff': '#x000000000000000f'})
            x = (f'<TreeItem><RTimeSetDef><MaxCPUs NonWindowsCPUs="{r["iso"]}">{r["max"]}</MaxCPUs><Affinity>{r["aff"]}</Affinity>'
                 '<CPUs><CPU id="3"><LoadLimit>80</LoadLimit><BaseTime>10000</BaseTime><LatencyWarning>500</LatencyWarning></CPU></CPUs>'
                 '<TargetCPUInfo><RealTimeCPUs>1</RealTimeCPUs><CPUFrequency>2400</CPUFrequency><CpuConfigValidOnTarget>true</CpuConfigValidOnTarget></TargetCPUInfo>'
                 '</RTimeSetDef></TreeItem>')
        elif p == 'TIRR':
            state['polls'] = state.get('polls', 0) + 1         # the answer arrives a little later than the search
            x = ('<TreeItem><RoutePrj><TargetList><Target><Name>CX-12345</Name><NetId>5.9.9.9.1.1</NetId><IpAddr>192.168.1.80</IpAddr>'
                 '<Version>3.1.4024</Version></Target></TargetList></RoutePrj></TreeItem>') if state.get('searched') and state['polls'] > 2 else '<TreeItem><RoutePrj/></TreeItem>'
        elif p == 'TIID' and state.get('field'):
            state['log'].append(('scan', 'devices'))
            x = '<TreeItem><DeviceGrpDef><FoundDevices>' + ''.join(f'<Device><ItemName>{d["name"]}</ItemName><ItemSubType>{d["sub"]}</ItemSubType><AddressInfo><Pnp><DeviceDesc>Realtime Ethernet</DeviceDesc><DeviceName>{d["adapter"]}</DeviceName></Pnp></AddressInfo></Device>' for d in state['field']['devices']) + '</FoundDevices></DeviceGrpDef></TreeItem>'
        elif p in state.get('found', {}) and p not in state.get('coe', {}):
            b = state['found'][p]
            x = f'<TreeItem><EtherCAT><Slave><Info><VendorId>{b["vendor"]}</VendorId><ProductCode>{b["product"]}</ProductCode><RevisionNo>{b["rev"]}</RevisionNo><ProductRevision>{esc(b["type"])}</ProductRevision></Info>{pdo_xml(b)}</Slave></EtherCAT></TreeItem>'
        elif p in state.get('subs', {}):               # a master made by this service
            x = (f'<TreeItem><ItemSubType>{state["subs"][p]}</ItemSubType><Disabled>{str(bool(state["disabled"].get((p, ""), False))).lower()}</Disabled>'
                 + (f'<DeviceDef><AddressInfo><Pnp><DeviceName>{state["adapters"][p]}</DeviceName></Pnp></AddressInfo></DeviceDef>' if p in state.get('adapters', {}) else '') + '</TreeItem>')
        elif p in state.get('adapters', {}):
            x = f'<TreeItem><DeviceDef><AddressInfo><Pnp><DeviceName>{state["adapters"][p]}</DeviceName></Pnp></AddressInfo></DeviceDef></TreeItem>'
        elif p == 'TIID':
            x = ('<TreeItem><DeviceGrpDef><FoundDevices><Device><ItemName>Device 1 (EtherCAT)</ItemName><ItemSubType>111</ItemSubType>'
                 '<AddressInfo><Pnp><DeviceDesc>Intel(R) Ethernet</DeviceDesc></Pnp></AddressInfo></Device></FoundDevices></DeviceGrpDef></TreeItem>')
        elif p.startswith('TIRT^'):
            t = state.setdefault('tasks', {}).setdefault(p, {'Priority': '1', 'CycleTime': '10000', 'AutoStart': 'false'})
            x = '<TreeItem><ItemName>T</ItemName><ObjectId>#x02010030</ObjectId><TaskDef>' + ''.join(f'<{k}>{v}</{k}>' for k, v in t.items()) + '</TaskDef></TreeItem>'
        elif _re.match(r'TIID\^(MCP )?(PB|CAN)\b', p):
            x = '<TreeItem><BoxDef><FieldbusAddress>%s</FieldbusAddress></BoxDef><DeviceDef><Fcxxxx><NodeId>127</NodeId><Baudrate>%s</Baudrate></Fcxxxx></DeviceDef></TreeItem>' % (state.get('addr', '1'), state.get('baud', '500 k'))
        elif _re.fullmatch(r'TINC\^[^^]+\^Axes\^[^^]+', p):
            x = axis_xml(p)
        elif p in state.get('coe', {}):
            x = ('<TreeItem><EtherCAT><Slave><Info><VendorId>2457</VendorId></Info><Mailbox DataLinkLayer="true"><Protocol>CoE</Protocol><CoE><InitCmds>' + ''.join(state['coe'][p])
                 + '</InitCmds><CanOpenType>39</CanOpenType></CoE></Mailbox></Slave></EtherCAT></TreeItem>')
        elif p.startswith('TIRC^TcCOM Objects^'):
            x = state.get('com') or ('<TreeItem><TcModuleInstance><Module><Parameters><Parameter HideParameter="false"><Name>k</Name></Parameter></Parameters>'
                                     '<DataAreas><DataArea><AreaNo AreaType="InputDst">0</AreaNo></DataArea></DataAreas></Module></TcModuleInstance></TreeItem>')
        else:
            x = '<TreeItem></TreeItem>'
        return {'path': p, 'length': len(x), 'xml': x, 'truncated': False}
    if name == 'create':
        par = a['parent']
        if par not in state['tree']:
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + par)
        used = None
        if a.get('tries'):                               # state['knows']: the texts this XAE accepts; None: all
            knows = state.get('knows')
            used = next((x for x in a['tries'] if knows is None or [x['subtype'], x['info']] in knows or x['info'] in knows), None)
            state['tried'] = a['tries']
            if not used:
                fail('TYPE_UNKNOWN', f'XAE 不认识这个设备，{len(a["tries"])} 种写法都被拒绝')
            a = dict(a, **used)
        if a.get('subtype') == 4711:                     # what XAE does with a type it does not know: an empty node
            state['tree'][par].append('')
            fail('BAD_NODE', 'XAE 返回了没有名称的空节点：' + par)
        if par.startswith('TIXC^') and state.get('no_instance_here'):
            fail('XAE_FAILED', 'XAE 操作 create 失败：Not implemented')
        nm = a['name'] + (' SAF' if par == 'TINC' else '') + ('_Obj1 (StreamHelper)' if par == 'TIAN' and a.get('subtype') == 0 else '')
        kids, extra = state['tree'][par], {}
        if a.get('before'):
            if a['before'] not in kids:
                fail('OBJECT_NOT_FOUND', '父节点下没有 ' + a['before'] + '，没有新建')
            kids.insert(kids.index(a['before']) + (1 if a['before'] == 'Pinned' else 0), nm)      # Pinned: XAE sorts this kind itself
            extra = {'before': a['before'], 'placed': a['before'] != 'Pinned'}
        else:
            kids.append(nm)
        path = par + '^' + nm
        state['tree'][path] = ['Axes'] if par == 'TINC' else []
        if par == 'TINC':
            state['tree'][path + '^Axes'] = []
        if state.get('cpp') and str(a.get('info')).startswith('{'):
            cpp_instance(par, path, a['info'])
        if par == 'TIRT' and a.get('subtype') == 0:
            state['tree'][path] = ['Inputs', 'Outputs']
            state['tree'].update({path + '^Inputs': [], path + '^Outputs': []})
        state['log'].append(('create', path, a.get('subtype'), a.get('info')))
        if par == 'TIID' and a.get('subtype') == 111:
            state.setdefault('subs', {})[path] = 111
        if used:
            extra = dict(extra, used=used, refused=a['tries'][:a['tries'].index(used)])
        return dict(extra, created=True, name=nm, path=path, parent=par)
    if name == 'delete':
        par, nm = a['path'].rsplit('^', 1)
        if nm not in state['tree'].get(par, []):
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + a['path'])
        state['tree'][par].remove(nm)
        for k in [k for k in state['tree'] if k == a['path'] or k.startswith(a['path'] + '^')]:
            if state.get('field'):
                del state['tree'][k]
                state.get('found', {}).pop(k, None)
        return {'deleted': a['path']}
    if name == 'rename':
        par, nm = a['path'].rsplit('^', 1)
        lst = state['tree'].get(par, [])
        if nm not in lst:
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + a['path'])
        lst[lst.index(nm)] = a['name']
        state['tree'][par + '^' + a['name']] = state['tree'].pop(a['path'], [])
        return {'renamed': a['path'], 'name': a['name'], 'path': par + '^' + a['name']}
    if name == 'consume':
        state['log'].append(('consume', a['path'], a['xml']))
        for k, key in (('FieldbusAddress', 'addr'), ('Baudrate', 'baud')):
            m = _re.search('<' + k + '>([^<]*)</', a['xml'])
            if m:
                state[key] = m.group(1)
        if a['path'].startswith('TIRC^TcCOM Objects^'):
            state['com'] = a['xml']
        if 'StartTmcCodeGenerator' in a['xml'] and state.get('cpp_files'):
            cpp_generate(a['path'].split('^')[-1])
        if 'ImportDbcFile' in a['xml']:
            state['tree'].setdefault(a['path'], []).append('Node 1')
        if a['path'].startswith('TIRT^') and a['path'] != 'TIRT^PlcTask':
            t = state.setdefault('tasks', {}).setdefault(a['path'], {'Priority': '1', 'CycleTime': '10000', 'AutoStart': 'false'})
            for k in ('Priority', 'CycleTime', 'AutoStart', 'CpuAffinity'):
                m = _re.search('<' + k + '>([^<]*)</' + k + '>', a['xml'])
                if m:
                    t[k] = m.group(1)
        if a['path'] == 'TIRT^PlcTask':
            for k in ('Priority', 'CycleTime'):
                m = _re.search('<' + k + '>([^<]*)</' + k + '>', a['xml'])
                if m:
                    state['task'][k] = m.group(1)
        if a['path'] == 'TIRS':
            r = state.setdefault('rt', {'max': '4', 'iso': '1', 'aff': '#x000000000000000f'})
            m = _re.search(r'<MaxCPUs(?: NonWindowsCPUs="(\d+)")?>(\d+)<', a['xml'])
            if m:
                r['max'] = m.group(2)
                r['iso'] = m.group(1) or r['iso']
            m = _re.search(r'<Affinity>([^<]+)<', a['xml'])
            if m:
                r['aff'] = m.group(1)
        if _re.fullmatch(r'TINC\^[^^]+\^Axes\^[^^]+', a['path']) and '<NcAxisDef>' in a['xml']:
            axis_consume(a['path'], a['xml'])
        if a['path'] in state.get('coe', {}) and '<InitCmds>' in a['xml']:
            got = _re.findall(r'<InitCmd\b.*?</InitCmd>', a['xml'], _re.S)
            state['coe'][a['path']] = got[1:] if state.get('coe_loses') else state['coe'][a['path']] if state.get('coe_deaf') else got
        if '<ProcessData>' in a['xml'] and a['path'] in state.get('found', {}):
            pdo_consume(a['path'], a['xml'])
        m = _re.search(r'<IoItem><PathName>([^<]*)</PathName>', a['xml'])
        if m and m.group(1).rsplit('^', 1)[-1].startswith('Drive'):                       # the axis is linked to the PDO of a drive, never to a terminal
            state['links'] = [l for l in state['links'] if not l[0].startswith((a['path'] + '^Drive^', a['path'] + '^Enc^'))]
            state['links'] += [(f'{a["path"]}^Drive^Inputs^In', m.group(1) + '^AT^Status Word'), (f'{a["path"]}^Drive^Outputs^Out', m.group(1) + '^MDT^Control Word'), (f'{a["path"]}^Enc^Inputs^In', m.group(1) + '^AT^Position')]
        if a['path'] == 'TIRR' and ('BroadcastSearch' in a['xml'] or '<Search>' in a['xml']):
            state['searched'], state['polls'] = True, 0
        m = _re.search(r'<DeviceName>([^<]*)</DeviceName>', a['xml']) or _re.search(r'<DeviceDesc>([^<]*)</DeviceDesc>', a['xml'])
        if m and a['path'].startswith('TIID^'):
            state.setdefault('adapters', {})[a['path']] = m[1]
        if 'ScanBoxes' in a['xml'] and state.get('field'):
            state['log'].append(('scan', a['path']))
            field_scan(a['path'])
        elif 'ScanBoxes' in a['xml']:
            state['tree'].setdefault(a['path'], []).extend(['Term 1 (EK1100)'])
            state.setdefault('found', {}).setdefault(a['path'] + '^Term 1 (EK1100)', {'name': 'Term 1 (EK1100)', 'vendor': 2, 'product': 72100946, 'rev': 1114112, 'type': 'EK1100'})
        return {'consumed': True, 'path': a['path']}
    if name in ('link', 'unlink'):
        if name == 'link' and state.get('no_struct') and a['a'].endswith(('.NcToPlc', '.PlcToNc')):
            fail('XAE_FAILED', 'XAE 操作 link 失败：Value does not fall within the expected range')
        if name == 'link':
            need_var(a['a']); need_var(a['b'])
            if state.get('link_refuses') and a['a'].endswith(state['link_refuses']):
                fail('XAE_FAILED', '类型不符')
            if state.get('link_ignores') and a['a'].endswith(state['link_ignores']):
                return {'linked': True}
            state['links'].append((a['a'], a['b']))
        elif not a.get('b'):                             # only the variable itself; links of its elements stay
            state['links'] = [l for l in state['links'] if a['a'] not in l]
        else:
            state['links'] = [l for l in state['links'] if l != (a['a'], a['b'])]
        return {name + 'ed': True}
    if name == 'link_many':
        rows = []
        for r in a['rows']:
            try:
                op('link', r)
                rows.append({'ok': True})
            except Exception as e:
                if 'XAE_DIED' in str(e):
                    raise
                rows.append({'ok': False, 'error': str(e)[:200]})
        return {'items': rows}
    if name == 'mapping':
        body = ''.join(f'<OwnerA Name="{x.rsplit("^", 1)[0]}"><OwnerB Name="{y.rsplit("^", 1)[0]}"><Link VarA="{x.rsplit("^", 1)[1]}" VarB="{y.rsplit("^", 1)[1]}"/></OwnerB></OwnerA>'
                       for x, y in state['links'])
        x = '<VarLinks>' + body + '</VarLinks>'
        return {'xml': x, 'length': len(x), 'truncated': False}
    if name == 'mapping_clear':
        state['links'] = []
        return {'cleared': True}
    if name == 'mapping_import' and state.get('no_import'):
        return {'imported': True}
    if name == 'mapping_import':
        import xml.etree.ElementTree as ET
        for oa in ET.fromstring(a['xml']):
            for ob in oa:
                for ln in ob:
                    x, y = oa.get('Name') + '^' + ln.get('VarA'), ob.get('Name') + '^' + ln.get('VarB')
                    known = all(p.rsplit('^', 1)[1] in state['tree'].get(p.rsplit('^', 1)[0], []) for p in (x, y))
                    if (known or not state.get('strict')) and (x, y) not in state['links']:
                        state['links'].append((x, y))
        if fault == 'mapping_loses':
            flag.unlink()
            state['links'].pop(0)
        return {'imported': True}
    if name in ('platform_get', 'platform_set'):
        old = state.get('platform') or 'TwinCAT RT (x64)'
        if name == 'platform_set' and fault != 'platform':
            state['platform'] = a['platform']
        return {'old': old, 'platform': state.get('platform') or old}
    if name == 'plcopen_export':
        open(a['file'], 'w').write('<project><pou name="MAIN"/></project>' if a.get('selection') == 'POUs.MAIN' else '<project/>')
        return {'exported': a['file']}
    if name == 'plcopen_import':
        state['log'].append(('plcopen_import', a.get('options'), a.get('selection'), a.get('folders')))
        if state.get('persist'):
            (Path(state['solution']).parent / 'Imported.TcDUT').write_text('<x/>')
        return {'imported': a['file']}
    if name == 'check_all':
        return errors()
    if name == 'static_analysis':
        fail('UNSUPPORTED', '静态分析不可用：no license', '需要 TE1200 静态分析许可证')
    if name in ('save_library', 'save_archive'):
        open(a['file'], 'w').write('x')
        return {'saved': a['file'], 'installed': bool(a.get('install'))}
    if name == 'export_child':
        par, nm = a['path'].rsplit('^', 1)
        if nm not in state['tree'].get(par, []):
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + a['path'])
        open(a['file'], 'w').write('<TcSmItem/>')
        return {'exported': a['file'], 'item': a['path']}
    if name == 'import_child':
        if a['parent'] not in state['tree']:
            fail('OBJECT_NOT_FOUND', '树节点不存在：' + a['parent'])
        nm = a.get('name') or Path(a['file']).stem
        state['tree'][a['parent']].append(nm)
        state['tree'][a['parent'] + '^' + nm] = []
        return {'imported': a['file'], 'parent': a['parent'], 'name': nm, 'path': a['parent'] + '^' + nm}
    if name == 'scan_libraries':
        return {'text': 'Tc2_Standard|3.3.3.0|Beckhoff Automation GmbH\nTc2_MC2|3.3.52.0|Beckhoff Automation GmbH\nTc2_System|3.4.26.0|Beckhoff Automation GmbH\n' + ''.join(x + '\n' for x in state.get('libs', []))}
    if name == 'repositories':
        return {'repositories': [{'name': 'System', 'folder': 'C:\\TwinCAT\\Managed Libraries'}]}
    if name == 'library_install':
        state['log'].append((name, a['repository'], Path(a['file']).name, a['overwrite']))
        state.setdefault('libs', []).append(Path(a['file']).stem + '|1.0.0.0|Demo')
        return {'installed': a['file'], 'repository': a['repository']}
    if name == 'task_linked':
        done = [x[2] for x in state['log'] if isinstance(x, tuple) and x[0] == 'task_assign' and x[1] == a['ref_path']]
        return {'ref': a['ref_path'], 'task': done[-1] if done else state.get('bound', 'TIRT^PlcTask')}
    if name == 'own_file':
        own = state.setdefault('own', {})
        if a.get('set') is not None and a['path'] != 'TIRS':
            own[a['path']] = a['set']
        return {'path': a['path'], 'own_file': own.get(a['path'], False)}
    if name == 'clean':
        state['log'].append(('clean',))
        return {'cleaned': True}
    if name == 'task_assign':
        state['log'].append(('task_assign', a['ref_path'], a['task_path']))
        return {'assigned': a['ref_path'], 'task': a['task_path']}
    if name == 'disable':
        state['disabled'][a['path'], state['pv'][1] if a.get('per_variant') else ''] = a['disable']
        return {'path': a['path'], 'disabled': a['disable'], 'state': int(a['disable'])}
    if name == 'variant_get':
        return {'config': state['pv'][0], 'current': state['pv'][1]}
    if name == 'variant_set':
        for i, k in enumerate(('config', 'current')):
            if a.get(k) is not None:
                state['pv'][i] = a[k]
        return {'config': state['pv'][0], 'current': state['pv'][1]}
    if name == 'remote_manager':
        return {'version': '3.1.4024.53', 'versions': ['3.1.4024.53', '3.1.4024.79']}
    if name == 'scope_list':
        return {'scopes': state.get('scopes', [])}
    if name == 'scope_add':
        if state.get('scope_refuses'):
            fail('XAE_FAILED', 'XAE 操作 scope_add 失败：E_FAIL')
        n = Path(a['file']).stem
        items = [Path(a['item']).name] if a.get('item') else _re.findall(r'Include="([^"]+\.tcscopex)"', Path(a['file']).read_text(encoding='utf-8-sig'))
        state.setdefault('scopes', []).extend({'project': n, 'name': i, 'file': str(Path(a['file']).parent / i)} for i in items)
        sln = Path(state['solution'])                      # XAE saves the solution with its new project
        t = sln.read_text(encoding='utf-8-sig')
        if n + '.tcmproj' not in t:
            rel = os.path.relpath(a['file'], sln.parent).replace('/', '\\')
            guid = _re.search(r'<ProjectGuid>([^<]+)<', Path(a['file']).read_text(encoding='utf-8-sig'))[1]
            sln.write_text(t.replace('\nGlobal', f'\nProject("{{FD9F1D59-E000-42F3-8744-88DE1BE93C06}}") = "{n}", "{rel}", "{guid}"\nEndProject\nGlobal', 1), encoding='utf-8-sig')
        state['log'].append(('scope_add', n, items))
        return {'added': True, 'scopes': state['scopes']}
    if name == 'scope_record':
        state['log'].append((name, a['item'], a['seconds']))
        if not state.get('scope_silent'):
            Path(a['file']).write_bytes(b'SVDX fake')
        return {'scope': a['item'], 'seconds': a['seconds'], 'file': a['file']}
    if name == 'claim':
        if a['index'] > 1:
            fail('OBJECT_NOT_FOUND', '可绑定的硬件只有 1 个')
        return {'path': a['path'], 'resources': 1, 'claimed': a['index']}
    if name == 'modules':
        return {'modules': [{'name': n, 'type': 'T', 'class_id': '{0}', 'object_id': 0x01010010 + i, 'parent_object_id': 0} for i, n in enumerate(state['tree']['TIRC^TcCOM Objects'])]}
    if name == 'module_context':
        if state.get('context_from') is not None and a['context'] != state['context_from']:
            return dict(a, task_object_id=0)
        state['context'][a['path'], a['context']] = a['task_object_id']
        return dict(a)
    if name in ('references', 'placeholder'):
        if name == 'placeholder':
            for n in [a['name']] if a['name'] else list(state['refs']):
                state['refs'][n] = [state['refs'][n][0] if a['freeze'] else a['version'], True]
        return {'references': [{'kind': 'placeholder', 'name': n, 'library': n, 'version': v, 'vendor': 'Beckhoff Automation GmbH', 'resolved': f} for n, (v, f) in state['refs'].items()]}
    if name == 'cpp_create':
        if a.get('tries'):
            good = next((x for x in a['tries'] if x['subtype'] in state.get('cpp_takes', (0, 1))), None)
            if not good:
                fail('CPP_WIZARD_FAILED', 'XAE 没有建成 C++ 对象：0x80070057')
            a = dict(a, **good)
        nm = a['name'] or Path(a['info']).stem
        if state.get('cpp_files'):
            cpp_write(nm) if a['parent'] == 'TIXC' else cpp_write(a['parent'].split('^')[-1], nm)
        if a['parent'] == 'TIXC' or not state.get('cpp_files'):
            state['tree'][a['parent']].append(nm)
            state['tree'][a['parent'] + '^' + nm] = []
        state['log'].append(('cpp_create', a['parent'], a['subtype'], a['info']))
        return {'created': True, 'name': nm, 'path': a['parent'] + '^' + nm, 'parent': a['parent']}
    if name == 'build_project':
        if a['project'] not in state['tree']['TIXC']:
            fail('OBJECT_NOT_FOUND', '解决方案中没有工程 ' + a['project'])
        state['log'].append(('build_project', a['project'], a['config']))
        bad = [dict(x) for x in (state.get('extra') or []) + (state.get('cpp_errors') or []) if x.get('project') == a['project']]
        for x in bad:
            if x.get('at'):                          # the line that holds this text
                f = cpp_dir(a['project']) / x['file']
                x['line'] = next(i for i, r in enumerate(f.read_text(encoding='utf-8-sig').split('\n'), 1) if x['at'] in r)
                x['file'] = str(f)
        if bad:
            return {'total': len(bad), 'counts': {'error': len(bad), 'warning': 0, 'message': 0}, 'items': bad, 'failed_projects': 1,
                    'output': '========== Build: 0 succeeded, 1 failed, 0 up-to-date, 0 skipped ==========\n'}
        return {'total': 0, 'counts': {'error': 0, 'warning': 0, 'message': 0}, 'items': [], 'failed_projects': 0,
                'output': '========== Build: 1 succeeded, 0 failed, 0 up-to-date, 0 skipped ==========\n'}
    if name == 'fake_state':
        return {'value': state.get(a['key'])}
    if name == 'fake_log':
        return {'log': [list(x) for x in state['log'] if isinstance(x, tuple)], 'disabled': [[*k, v] for k, v in state['disabled'].items()],
                'context': [[*k, v] for k, v in state['context'].items()]}
    if name == 'helpers':
        return {'interop': None, 'compiled': {}, 'errors': {}}
    if name == 'target_get':
        return {'target': state['target']}
    if name == 'target_set':
        state['target'] = a['netid']
        return {'target': state['target']}
    if name == 'activate':
        state['log'].append('activate')
        for d in state.pop('ask', []):                   # windows that open one after another; each stays until it is answered
            show(d, '激活配置')
        return {'activated': True, 'restarted': True, 'target': state['target'], 'warnings': []}
    if name == 'login':
        state['log'].append('login')
        if state.get('ask_login'):
            show(dict(state.pop('ask_login')), '登录并下载')
        return {'login': True, 'start': a.get('start'), 'plc': a['project_path']}
    if name == 'plc_command':
        state['log'].append('plc_' + a['command'])
        return {'command': a['command'], 'plc': a['project_path'], 'logged_in_first': True}
    if name == 'logout':
        return {'logout': True, 'plc': a['project_path']}
    if name == 'quit':
        closed = False
        if a.get('close_xae') and (state.get('owned') or a.get('owned')) and not (me() or {}).get('sticky'):
            rot_save([r for r in rot() if r['pid'] != state.get('pid')])
            closed = True
        return {'quit': True, 'xae_closed': closed}
    fail('UNKNOWN_OP', '未知操作 ' + name)


print('fake worker ready', flush=True)
for line in sys.stdin:
    if not line.strip():
        continue
    req = json.loads(line)
    CUR.update(id=req['id'])
    try:
        out({'id': req['id'], 'ok': True, 'data': op(req['op'], req.get('args') or {})})
    except RuntimeError as e:
        out(dict(json.loads(str(e)), id=req['id'], ok=False))
    if req['op'] == 'quit':
        break
