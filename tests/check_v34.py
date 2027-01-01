"""Selftest part 6: what version 3.4 added - PLC reference, coding rules, memory layout, renaming by meaning, tasks,
recorded tests, comparing, attributes, symbol lists, plain text, new templates. No XAE and no controller takes part."""
import json
import common as c
from lib import autofix, fs, layout, lint, stsim, tcobj
from tools import generate
from check_v3 import Kit

FB = '''// 泵：带计数
FUNCTION_BLOCK FB_Pump
VAR_INPUT
    bStart : BOOL;    // 启动
    nLevel : INT;
    eMode  : E_PumpMode;
END_VAR
VAR_OUTPUT
    bRun   : BOOL;    // 运行
    nCount : UDINT;
END_VAR
VAR
    fbEdge : R_TRIG;
END_VAR'''
CODE = '''fbEdge(CLK := bStart);
IF fbEdge.Q THEN
    nCount := nCount + 1;
END_IF
CASE eMode OF
    E_PumpMode.Off: bRun := FALSE;
    E_PumpMode.On: bRun := bStart AND nLevel > 10;
ELSE
    bRun := FALSE;
END_CASE
'''
MAIN = '''PROGRAM PRG_Pump
VAR
    fbPump : FB_Pump;
    stData : ST_Pump := (nCount := 3);
    pData  : POINTER TO ST_Pump;
    nCount : INT;                  // 与泵的 nCount 无关
END_VAR
VAR PERSISTENT
    nTotal : UDINT;
END_VAR'''
BODY = '''// nCount 在注释里不改
pData := ADR(stData);
fbPump(bStart := TRUE, nLevel := 20, eMode := E_PumpMode.On, nCount => nTotal);
nCount := nCount + 1;
stData.nCount := fbPump.nCount;
pData^.nCount := 7;
'''


def base(k, name):
    ws = k.call('project_checkout', source='projects/DemoMachine', name=name)['workspace']
    pp = next(f for f in _files(ws) if f.endswith('.plcproj'))
    w = lambda kind, n, d, i='': k.call('plc_write_object', project=pp, kind=kind, name=n, declaration=d, implementation=i)
    w('ENUM', 'E_PumpMode', "{attribute 'qualified_only'}\nTYPE E_PumpMode :\n(\n    Off := 0,   // 关\n    On := 5\n);\nEND_TYPE")
    w('STRUCT', 'ST_Pump', 'TYPE ST_Pump :\nSTRUCT\n    bOn    : BOOL;\n    fFlow  : LREAL;  // 流量\n    nCount : UDINT;\nEND_STRUCT\nEND_TYPE')
    w('FUNCTION_BLOCK', 'FB_Pump', FB, CODE)
    w('PROGRAM', 'PRG_Pump', MAIN, BODY)
    return ws, pp


def _files(ws):
    root = fs.resolve(ws, kinds=None, allow_dir=True)[1]
    return [fs.rel_of(f) for f in root.rglob('*') if f.is_file() and not f.name.startswith('.')]


def reference(k):
    k.t.section('v3.4 资料速查')
    r = k.call('plc_reference')
    k.ok(len(r['areas']) == 17 and sum(a['count'] for a in r['areas']) > 900, '17 areas are listed with their counts')
    r = k.call('plc_reference', query='__NEW')
    k.ok(r['items'][0]['name'] == '__NEW' and r['items'][0]['area'] == 'operator', 'exact name comes first')
    k.ok(k.call('plc_reference', query='SA0040')['items'][0]['tool'].startswith('plc_lint'), 'a rule names the tool')
    k.ok(any(x['library'] == 'TC2_STANDARD' for x in k.call('plc_reference', query='TON')['library_names']), 'library names are found')
    k.ok(k.call('plc_reference', area='attribute', limit=300)['count'] > 80, 'one area can be listed')
    k.ok(k.err('plc_reference', area='xyz')['code'] == 'NOT_FOUND', 'unknown area')
    d = json.loads((c.ROOT / 'server' / 'data' / 'plc_ref.json').read_text(encoding='utf-8'))
    import re
    named = {w for a in d['areas'].values() for i in a['items'] for w in re.findall(r'\b(?:plc|xae|tc|ads|io|nc|cpp|visu|st|scope|fieldbus|project|workspace|safety|coe|ethercat|rt)_[a-z_]+', i['tool'])}
    k.ok(not [w for w in named if w.rstrip('_') not in c.TOOLS and not any(t.startswith(w) for t in c.TOOLS)], 'every tool named in the reference exists')
    k.ok({i['name'] for i in d['areas']['rule']['items'] if 'plc_lint' in i['tool']} >= set(lint.RULES) - {'NAME', 'EDGE'}, 'every own rule is in the reference')


# rule -> (declarations of helper objects, variables, code that must be reported)
CASES = {
    'SA0001': ('a : INT;', 'a := 1; RETURN; a := 2;'), 'SA0021': ('PTR', ''), 'SA0009': ('a : INT;', 'F_Add(1, 2);'), 'SA0010': ('a : ARRAY[1..1] OF INT;', 'a[1] := 1;'), 'SA0012': ('FBCONST', ''),
    'SA0014': ('a : TON; b : TON; f1 : FB_Two; f2 : FB_Two;', 'f1 := f2;'), 'SA0029': ('nVal : INT;', 'NVAL := 1;'), 'SA0033': ('a : INT;', ';'), 'SA0040': ('a : INT; b : INT;', 'a := a / b;'),
    'SA0047': ('a : BOOL;', 'a := %MX0.1;'), 'SA0048': ('a AT %QX0.0 : BOOL;', 'a := TRUE;'), 'SA0051': ('a : BOOL; b : BOOL;', 'IF a < b THEN a := b; END_IF'), 'SA0053': ('a : WORD;', 'a := SHL(a, 16);'),
    'SA0054': ('a : LREAL;', 'IF a = 1.5 THEN a := 2.0; END_IF'), 'SA0055': ('a : UINT;', 'IF a >= 0 THEN a := 1; END_IF'), 'SA0062': ('a : BOOL;', 'a := a AND TRUE;'),
    'SA0072': ('i : INT;', 'FOR i := 0 TO 3 DO i := i + 1; END_FOR'), 'SA0075': ('a : INT;', 'CASE a OF 1: a := 2; END_CASE'), 'SA0078': ('a : INT;', 'CASE a OF ELSE a := 2; END_CASE'),
    'SA0081': ('i : INT; n : INT;', 'FOR i := 0 TO n DO ; END_FOR'), 'SA0095': ('a : BOOL; b : BOOL;', 'IF (a := b) THEN ; END_IF'), 'SA0105': ('t : TON;', 't(IN := TRUE); t(IN := FALSE);'),
    'SA0111': ('p : POINTER TO INT;', ';'), 'SA0112': ('r : REFERENCE TO INT;', ';'), 'SA0113': ('w : WSTRING;', ';'), 'SA0122': ('a : ARRAY[0..9] OF INT; i : INT;', 'a[i + 1] := 0;'), 'SA0140': ('a : INT;', '// a := 5;\na := 1;'),
    'SA0163': ('a : INT;', '(* x (* y *) *) a := 1;'), 'SA0168': ('a : INT;', 'a := a;'), 'SA0172': ('a : ARRAY[0..3] OF INT; i : INT;', 'FOR i := 0 TO 4 DO a[i] := 0; END_FOR'), 'SA0058': ('e : E_T;', 'e := e + 1;'),
    'SA0025': ('e : E_T;', 'e := B;'), 'SA0076': ('e : E_T;', 'CASE e OF E_T.A: ; END_CASE'), 'SA0160': ('a : INT;', 'a := F_Self(3);'), 'SA0039': ('p : POINTER TO INT;', 'p^ := 1;'), 'SA0145': ('r : REFERENCE TO INT;', 'r := 1;')}


def model(vars_, code, tasks=()):
    p = stsim.Project()
    p.libs = {'TC2_STANDARD'}

    def add(kind, name, decl, impl=''):
        p.add(next(x for x in tcobj.build(kind, name, decl, impl) if 'TcPlcObject' in x), name)
    add('FUNCTION', 'F_Add', '// x\nFUNCTION F_Add : INT\nVAR_INPUT\n    a : INT; b : INT;\nEND_VAR', 'F_Add := a + b;')
    add('FUNCTION', 'F_Self', '// x\nFUNCTION F_Self : INT\nVAR_INPUT\n    a : INT;\nEND_VAR', 'IF a > 0 THEN F_Self := F_Self(a - 1); END_IF')
    add('FUNCTION', 'F_Addr', '// x\nFUNCTION F_Addr : BOOL\nVAR\n    a : INT;\nEND_VAR', 'GVL_T.pX := ADR(a); F_Addr := TRUE;')
    add('FUNCTION_BLOCK', 'FB_Two', '// x\nFUNCTION_BLOCK FB_Two\nVAR\n    nLimit : INT := 5;\n    nX : INT;\nEND_VAR', 'IF nX < nLimit THEN nX := nX + 1; END_IF')
    add('ENUM', 'E_T', 'TYPE E_T : (A, B, C); END_TYPE')
    add('GVL', 'GVL_T', "{attribute 'qualified_only'}\nVAR_GLOBAL\n    pX : POINTER TO INT;\n    nShared : INT;\nEND_VAR")
    add('PROGRAM', 'MAIN', '// x\nPROGRAM MAIN\nVAR\n' + ('' if vars_.isupper() else vars_.replace('; ', ';\n')) + '\nEND_VAR', code)
    add('PROGRAM', 'PRG_2', '// x\nPROGRAM PRG_2', 'GVL_T.nShared := 1;')
    p.tasks = list(tasks)
    return p


def rules(k):
    k.t.section('v3.4 代码规范')
    lost = []
    for rule, (v, code) in CASES.items():
        got = {d['rule'] for d in lint.Lint(model(v, code)).run()}
        if rule not in got:
            lost.append(rule)
    k.ok(not lost, f'{len(CASES)} rules report their example {lost}')
    t = [{'name': 'Fast', 'cycle_ms': 1, 'calls': ['MAIN']}, {'name': 'Slow', 'cycle_ms': 10, 'calls': ['PRG_2']}]
    k.ok(any(d['rule'] == 'SA0006' for d in lint.Lint(model('a : INT;', 'GVL_T.nShared := 2;', t)).run()), 'two tasks writing one variable are reported')
    k.ok(not any(d['rule'] == 'SA0006' for d in lint.Lint(model('a : INT;', 'a := GVL_T.nShared;', t)).run()), 'reading in the second task is fine')
    quiet = [('a : INT; b : INT;', 'IF b <> 0 THEN a := a / b; END_IF'), ('p : POINTER TO INT;', 'IF p <> 0 THEN p^ := 1; END_IF'), ('r : REFERENCE TO INT;', 'IF __ISVALIDREF(r) THEN r := 1; END_IF'),
             ('a : ARRAY[0..3] OF INT; i : INT;', 'FOR i := 0 TO 3 DO a[i] := 0; END_FOR'), ('a : WORD;', 'a := SHL(a, 15);'), ('a : LREAL;', 'IF a > 1.5 THEN a := 2.0; END_IF')]
    known = {(d['rule'], d['object']) for d in lint.Lint(model('a : INT;', 'a := 1;')).run()}
    noisy = [(code, d['rule']) for v, code in quiet for d in lint.Lint(model(v, code)).run() if d['rule'] in lint.SEVERE and (d['rule'], d['object']) not in known]
    k.ok(not noisy, f'guarded code is not reported {noisy}')
    ws, pp = base(k, 'v34_lint')
    r = k.call('plc_lint', project=pp)
    k.ok(r['count'] == len(r['findings']) and (c.output_dir() / r['report'].split('/', 1)[1]).is_file(), 'findings and CSV report')
    k.ok({d['rule'] for d in k.call('plc_lint', project=pp, all=True)['findings']} & lint.QUIET, 'style rules only on request')
    k.ok({d['rule'] for d in k.call('plc_lint', project=pp, rules=['NAME'])['findings']} <= {'NAME'}, 'single rule')
    k.ok(k.err('plc_lint', project=pp, rules=['SA9999'])['code'] == 'INVALID_ARGS', 'unknown rule is refused')
    r = k.call('plc_metrics', project=pp, sort='complexity')
    m = next(x for x in r['rows'] if x['object'] == 'FB_Pump')
    k.ok(m['complexity'] == 4 and m['inputs'] == 3 and m['outputs'] == 2, f'metrics {m["complexity"]}')
    return ws, pp


def data(k, pp):
    k.t.section('v3.4 内存布局、变量清单、说明文档')
    r = k.call('plc_layout', project=pp, type='ST_Pump')
    k.ok([m['offset'] for m in r['members']] == [0, 8, 16] and r['size'] == 24 and r['padding'] == 11 and r['without_padding'] == 13, 'offsets 0, 8, 16 and 24 bytes in total')
    f = next(x for x in _files(pp.split('/')[0] + '/' + pp.split('/')[1]) if x.endswith('ST_Pump.TcDUT'))
    k.call('plc_attribute', file=f, action='set', name='pack_mode', value='1')
    k.ok(k.call('plc_layout', project=pp, type='ST_Pump')['size'] == 13, 'pack_mode 1 removes the padding')
    k.ok(k.call('plc_attribute', file=f)['attributes'][0]['name'] == 'pack_mode', 'attribute is listed')
    k.call('plc_attribute', file=f, action='set', name='OPC.UA.DA', value='1', variable='fFlow')
    a = k.call('plc_attribute', file=f)['attributes']
    k.ok(a[1]['before'].startswith('fFlow'), 'attribute stands above its variable')
    k.call('plc_attribute', file=f, action='remove', name='pack_mode')
    k.call('plc_attribute', file=f, action='remove', name='OPC.UA.DA', variable='fFlow')
    k.ok(not k.call('plc_attribute', file=f)['attributes'], 'attributes are removed again')
    k.ok('warning' in k.call('plc_attribute', file=f, action='set', name='pack_mod', value='1'), 'misspelled attribute gives a warning')
    k.call('plc_attribute', file=f, action='remove', name='pack_mod')
    k.ok(k.err('plc_layout', project=pp, type='FB_Pump')['code'] == 'UNSUPPORTED', 'function blocks have no stated size')
    r = k.call('plc_symbols', project=pp, text='PRG_Pump', limit=200)
    s = {x['path']: x for x in r['symbols']}
    k.ok(s['PRG_Pump.fbPump.bRun']['comment'] == '运行' and s['PRG_Pump.stData.fFlow']['bytes'] == 8, 'members of blocks and structures with comments and sizes')
    r = k.call('plc_symbols', project=pp, filter='persistent')
    k.ok([x['path'] for x in r['symbols'] if 'Pump' in x['path']] == ['PRG_Pump.nTotal'], 'persistent variables only')
    for fmt in ('md', 'html'):
        r = k.call('plc_doc', project=pp, format=fmt)
        text = (c.output_dir() / r['report'].split('/', 1)[1]).read_text(encoding='utf-8')
        k.ok('FB_Pump' in text and '启动' in text and '泵：带计数' in text, f'documentation as {fmt}')
    k.ok('ST_Pump' in r['without_comment'], 'objects without a description are named')


def rename(k, ws, pp):
    k.t.section('v3.4 改变量名')
    keep = {f: fs.load(f)[0] for f in _files(ws) if f.lower().endswith(('.tcpou', '.tcdut'))}
    r = k.call('plc_rename_symbol', project=pp, object='FB_Pump', name='nCount', new_name='nStarts', dry_run=True)
    k.ok(r['places'] == 5 and r['same_name_elsewhere'] >= 5, f'five places belong to the block, the others stay {r["places"]} {r["same_name_elsewhere"]}')
    k.ok(all(fs.load(f)[0] == t for f, t in keep.items()), 'dry_run writes nothing')
    k.call('plc_rename_symbol', project=pp, object='FB_Pump', name='nCount', new_name='nStarts')
    text = next(fs.load(f)[0] for f in keep if f.endswith('PRG_Pump.TcPOU'))
    k.ok('nStarts => nTotal' in text and 'fbPump.nStarts' in text and 'nCount := nCount + 1' in text and 'stData.nCount' in text and '// nCount' in text, 'call parameter and member changed, local variable, structure and comment not')
    r = k.call('plc_rename_symbol', project=pp, object='ST_Pump', name='nCount', new_name='nPieces')
    text = next(fs.load(f)[0] for f in keep if f.endswith('PRG_Pump.TcPOU'))
    k.ok('(nPieces := 3)' in text and 'pData^.nPieces' in text and 'stData.nPieces := fbPump.nStarts' in text, 'initial value and pointer access changed')
    k.call('plc_rename_symbol', project=pp, object='E_PumpMode', name='On', new_name='Running')
    k.ok(not autofix.load(pp)[0].compile(), 'project still checks after renaming an enumeration value')
    k.ok(k.err('plc_rename_symbol', project=pp, object='FB_Pump', name='bStart', new_name='bRun')['code'] == 'OBJECT_EXISTS', 'existing name is refused')
    k.ok(k.err('plc_rename_symbol', project=pp, object='FB_Pump', name='bStart', new_name='IF')['code'] == 'INVALID_ARGS', 'keyword is refused')
    k.ok(k.err('plc_rename_symbol', project='projects/DemoMachine/DemoMachine.sln', object='MAIN', name='x', new_name='y')['code'] == 'READ_ONLY', 'original is read-only')
    k.call('plc_write_object', project=pp, kind='INTERFACE', name='I_Dev', declaration='INTERFACE I_Dev')
    f = lambda n: next(x for x in _files(ws) if x.rsplit('/', 1)[-1].split('.')[0] == n)
    k.call('plc_add_member', file=f('I_Dev'), kind='METHOD', name='M_Stop', declaration='METHOD M_Stop : BOOL')
    k.call('plc_write_object', project=pp, kind='FUNCTION_BLOCK', name='FB_Dev', declaration='FUNCTION_BLOCK FB_Dev IMPLEMENTS I_Dev', implementation='')
    k.call('plc_add_member', file=f('FB_Dev'), kind='METHOD', name='M_Stop', declaration='METHOD M_Stop : BOOL', implementation='M_Stop := TRUE;')
    k.call('plc_write_object', project=pp, kind='PROGRAM', name='PRG_Dev', declaration='PROGRAM PRG_Dev\nVAR\n    iDev : I_Dev;\n    fbDev : FB_Dev;\n    bOk : BOOL;\nEND_VAR',
           implementation='iDev := fbDev;\nbOk := iDev.M_Stop() AND fbDev.M_Stop();\n')
    r = k.call('plc_rename_symbol', project=pp, object='FB_Dev', name='M_Stop', new_name='M_Halt')
    k.ok(r['also_in'] == ['FB_DEV', 'I_DEV'] and 'iDev.M_Halt() AND fbDev.M_Halt()' in fs.load(f('PRG_Dev'))[0] and 'Name="M_Halt"' in fs.load(f('I_Dev'))[0] and 'M_Halt := TRUE' in fs.load(f('FB_Dev'))[0], 'interface and block keep the same method name')
    k.call('workspace_undo', workspace=ws)
    k.ok('M_Stop' in fs.load(f('PRG_Dev'))[0] and 'M_Stop' in fs.load(f('I_Dev'))[0], 'one undo step takes the renaming back')


def tasks(k, ws, pp):
    k.t.section('v3.4 PLC 任务文件')
    r = k.call('plc_task_file', project=pp)
    t = r['tasks'][0]
    k.ok(t['calls'] and 'PRG_Pump' in r['programs_without_task'], 'tasks and programs without a task')
    r = k.call('plc_task_file', project=pp, cycle_ms=2.5, calls=t['calls'] + ['PRG_Pump'])
    k.ok(r['after']['cycle_us'] == '2500' and r['after']['calls'][-1] == 'PRG_Pump', 'cycle and calls changed')
    k.ok(k.err('plc_task_file', project=pp, cycle_ms=0.07)['code'] == 'INVALID_ARGS', 'cycle must fit the base time')
    k.ok(k.err('plc_task_file', project=pp, calls=['PRG_None'])['code'] == 'OBJECT_NOT_FOUND', 'unknown program')
    k.ok(k.err('plc_task_file', project=pp, calls=['MAIN', 'MAIN'])['code'] == 'INVALID_ARGS', 'program twice')
    k.ok(k.err('plc_task_file', project='projects/DemoMachine/DemoMachine.sln', priority=9)['code'] == 'READ_ONLY', 'original is read-only')


def recorded(k, ws, pp):
    k.t.section('v3.4 自动生成测试和覆盖率')
    r = k.call('st_test_generate', project=pp, fb='FB_Pump')
    k.ok(r['cases'] >= 6 and r['evidence'] == 'MOCK' and not r['runtime_errors'], f'{r["cases"]} cases recorded')
    k.ok(k.err('st_test_generate', project=pp, fb='FB_Pump')['code'] == 'OBJECT_EXISTS', 'an existing test file is never overwritten')
    x = k.call('st_test', project=pp, test=r['test'], coverage=True)
    k.ok(x['result'] == 'PASS' and x['coverage']['percent'] > 0, f'recorded behaviour repeats, coverage {x["coverage"]["percent"]} %')
    f = next(y for y in _files(ws) if y.endswith('FB_Pump.TcPOU'))
    k.call('plc_edit', file=f, edits=[{'op': 'replace', 'old': 'nLevel > 10', 'new': 'nLevel >= 1'}])
    k.ok(k.call('st_test', project=pp, test=r['test'])['result'] == 'FAIL', 'changed behaviour is noticed')
    k.call('workspace_undo', workspace=ws)


def compare(k, ws, pp):
    k.t.section('v3.4 按含义对比')
    k.ok(k.call('plc_compare', before=pp, after=pp)['same'], 'a project equals itself')
    ws2, pp2 = base(k, 'v34_cmp')
    ws3, pp3 = base(k, 'v34_cmp2')
    f = lambda n: next(x for x in _files(ws3) if x.endswith('/' + n))
    k.call('plc_update_code', file=f('FB_Pump.TcPOU'), declaration=FB.replace('nLevel : INT', 'nLevel : DINT'), implementation='// neu\n' + CODE)
    k.call('plc_update_code', file=f('PRG_Pump.TcPOU'), implementation=BODY.replace('// nCount', '// other comment'))
    r = k.call('plc_compare', before=pp2, after=pp3)
    o = {x['object']: x for x in r['objects']}
    k.ok(o['FB_Pump']['breaking'] and any('INT → DINT' in d for d in o['FB_Pump']['details']) and not o['FB_Pump'].get('logic'), 'type of an input is a breaking change, the comment is not logic')
    k.ok(r['only_comments_or_format'] == ['PRG_Pump'] and r['changed'] == 1, 'comment-only change is listed apart')


def text(k, ws, pp):
    k.t.section('v3.4 纯文本导出和导入')
    r = k.call('plc_text', project=pp, action='export', folder='v34')
    root = c.output_dir() / 'plc_text' / 'v34'
    files = list(root.rglob('*.st'))
    k.ok(len(files) == r['files'] and (root / 'manifest.json').is_file(), f'{r["files"]} text files')
    k.ok(k.call('plc_text', project=pp, action='import', folder='v34')['changed_files'] == 0, 'nothing changed, nothing written')
    f = next(x for x in files if x.name == 'FB_Pump.st')
    f.write_bytes(f.read_bytes().replace(b'nLevel > 10', b'nLevel > 12'))
    k.ok(k.err('plc_text', project=pp, action='export', folder='v34')['code'] == 'OBJECT_EXISTS', 'edited text is not overwritten')
    k.call('plc_text', project=pp, action='import', folder='v34', dry_run=True)
    r = k.call('plc_text', project=pp, action='import', folder='v34')
    src = next(x for x in _files(ws) if x.endswith('FB_Pump.TcPOU'))
    k.ok(r['changed_files'] == 1 and 'nLevel > 12' in fs.load(src)[0], 'the edit arrives in the source file')
    f.write_bytes(f.read_bytes().replace(b'//@ OBJECT implementation', b'// gone'))
    k.ok(k.err('plc_text', project=pp, action='import', folder='v34')['code'] == 'PARSE_ERROR', 'damaged marker is refused')
    k.call('plc_text', project=pp, action='export', folder='v34b')
    k.call('plc_edit', file=src, edits=[{'op': 'replace', 'old': 'nLevel > 12', 'new': 'nLevel > 13'}])
    g = root.parent / 'v34b' / f.relative_to(root)
    g.write_bytes(g.read_bytes().replace(b'nLevel > 12', b'nLevel > 14'))
    k.ok(k.err('plc_text', project=pp, action='import', folder='v34b')['code'] == 'CONFLICT' and 'nLevel > 13' in fs.load(src)[0], 'source changed after the export is refused')


def templates(k):
    k.t.section('v3.4 代码模板')
    bad, p = [], stsim.Project()
    p.libs = {'TC2_STANDARD'}
    fresh = ('check_bounds', 'check_div_dint', 'check_div_lint', 'check_div_real', 'check_div_lreal', 'check_range_signed', 'check_range_unsigned', 'check_lrange_signed', 'check_lrange_unsigned', 'check_pointer',
             'lowpass', 'moving_average', 'ramp', 'alarm', 'ring_buffer', 'state_machine', 'recipe', 'fb_lifecycle')
    for n in fresh:
        s = k.call('plc_snippet', kind=n)
        x = next(y for y in tcobj.build(s['kind'], s['name'], s['declaration'], s['implementation']) if 'TcPlcObject' in y)
        for m in s.get('members', ()):
            x = tcobj.add_child(x, m['kind'], m['name'], m['declaration'], m['implementation'])
        p.add(x, n)
    p.add(next(y for y in tcobj.build('PROGRAM', 'MAIN', '''PROGRAM MAIN
VAR
    fbLow : FB_LowPass; fbAvg : FB_MovingAverage; fbRamp : FB_Ramp; fbAlarm : FB_Alarm; fbSm : FB_StateMachine; fbLife : FB_Lifecycle(nIdent := 7); fbRec : FB_Recipe;
    fSpeed : LREAL := 5; fPos : LREAL := 6; bCond : BOOL; bReady : BOOL; bStart : BOOL; bAck : BOOL; a : DINT; d : DINT; n : INT; bSave : BOOL;
END_VAR''', '''n := n + 1;
fbLow(fIn := 1.0, fTimeConst := 0.0);
fbAvg(fIn := n, nWindow := 4);
fbRamp(fTarget := 1.0, fRateUp := 10.0, fRateDown := 10.0, fCycle := 0.01);
fbAlarm(bCondition := bCond, tDelay := T#20MS, bAck := bAck);
fbSm(bStart := bStart, bReady := bReady, tTimeout := T#50MS);
fbRec(nSelect := 2, bSave := bSave, fSpeed := fSpeed, fPosition := fPos);
a := CheckBounds(12, 0, 9); d := CheckDivDInt(0);''') if 'TcPlcObject' in y), 'MAIN')
    bad = p.compile() + p.unchecked()
    k.ok(not bad, f'{len(fresh)} new templates pass the offline checker {bad[:2]}')
    s = stsim.Sim(p)
    m = s.globals['MAIN'].v
    m['BSTART'] = m['BCOND'] = m['BSAVE'] = True
    for _ in range(4):
        s.scan(['MAIN'], 10)
    k.ok(m['FBAVG'].v['FOUT'] == 2.5 and m['FBAVG'].v['BFULL'] and m['FBLOW'].v['FOUT'] == 1.0, 'moving average of 1..4 is 2.5')
    k.ok(abs(m['FBRAMP'].v['FOUT'] - 0.4) < 1e-9, 'ramp rises by its rate')
    k.ok(m['A'] == 9 and m['D'] == 1 and m['FBLIFE'].v['NID'] == 7 and m['FBREC'].v['ASPEED']['v'][1] == 5, 'check functions, FB_init parameter and recipe')
    k.ok(m['FBALARM'].v['BALARM'] and m['FBSM'].v['NSTATE'] == 10, 'alarm after its delay, machine is starting')
    m['BCOND'] = False
    for _ in range(6):
        s.scan(['MAIN'], 10)
    k.ok(m['FBALARM'].v['BALARM'] and m['FBSM'].v['NSTATE'] == 90 and m['FBSM'].v['NERRORSTATE'] == 10, 'alarm stays until acknowledged, start-up times out')
    m['BACK'] = True
    s.scan(['MAIN'], 10); s.scan(['MAIN'], 10)
    k.ok(not m['FBALARM'].v['BALARM'], 'acknowledged alarm clears')
    k.ok(k.err('plc_snippet', kind='check_bounds', name='F_X')['code'] == 'INVALID_ARGS', 'names fixed by the compiler cannot change')


def quick_reading(k):
    """The fast way to read a project must accept and refuse exactly what fs.resolve() does."""
    import os, shutil
    k.t.section('v3.4.1 成批读文件的安全检查')
    base = fs.AREAS['workspace'] / 'v341'
    (base / 'POUs' / 'Deep').mkdir(parents=True)
    out = fs.AREAS['workspace'].parent / 'v341_outside'
    out.mkdir()
    text = tcobj.build('FUNCTION', 'F_A', 'FUNCTION F_A : BOOL', 'F_A := TRUE;')
    text = next(x for x in text if 'TcPlcObject' in x)
    for p in (base / 'P.plcproj', base / 'POUs' / 'A.TcPOU', base / 'POUs' / 'Deep' / '泵 1.TcPOU', base / 'POUs' / 'note.txt', out / 'X.TcPOU'):
        p.write_text(text, encoding='utf-8')
    made = []
    try:
        os.symlink(out, base / 'LinkDir', target_is_directory=True); made.append('LinkDir\\X.TcPOU')
        os.symlink(out / 'X.TcPOU', base / 'POUs' / 'Link.TcPOU'); made.append('POUs\\Link.TcPOU')
    except (OSError, NotImplementedError):
        pass                                                   # Windows allows links only with extra rights
    try:
        os.link(out / 'X.TcPOU', base / 'POUs' / 'Hard.TcPOU'); made.append('POUs\\Hard.TcPOU')
    except (OSError, NotImplementedError):
        pass
    made = [m for m in made if os.path.lexists(base / m.replace('\\', os.sep))]      # Wine reports links it did not make
    pp = 'workspace/v341/P.plcproj'
    names = ['POUs\\A.TcPOU', 'POUs\\Deep\\泵 1.TcPOU', 'POUs/A.TcPOU', 'POUs\\none.TcPOU', 'POUs\\note.txt', 'POUs', 'POUs\\Deep\\..\\A.TcPOU', '..\\..\\v341_outside\\X.TcPOU', '..\\v341\\POUs\\A.TcPOU',
             'POUs\\\\A.TcPOU', '\\POUs\\A.TcPOU', 'C:\\Windows\\A.TcPOU', 'POUs\\A.TcPOU:x', 'POUs\\A.TcPOU.', 'POUs \\A.TcPOU', ' POUs\\A.TcPOU', 'NUL.TcPOU', 'POUs\\CON', 'POUs\\A~1.TcPOU', 'POUs%5CA.TcPOU', 'POUs\\A%2ETcPOU',
             'POUs\\%28x%29.TcPOU', '', '.', '@d/A.TcPOU', *made]

    def slow(first, inc):
        try:
            return fs.load(fs.join(first, inc))
        except c.ToolError as e:
            return e.code

    def fast(b, first, inc):
        try:
            return b.load(b.join(first, inc))
        except c.ToolError as e:
            return e.code
    b = fs.Batch(pp)
    differ = [n for n in names if slow(pp, n) != fast(b, pp, n)]
    k.ok(not differ, f'{len(names)} names: same text or same refusal as one by one {differ[:3]}')
    k.ok(all(fast(b, pp, n) == 'PATH_NOT_ALLOWED' for n in made), f'links are refused ({len(made)} kinds could be made here)')
    old = b.load('workspace/v341/POUs/A.TcPOU')[1]
    (base / 'POUs' / 'A.TcPOU').write_text(text + '\n', encoding='utf-8')
    k.ok(b.load('workspace/v341/POUs/A.TcPOU')[1] != old, 'a change on the disk is seen at once')
    top = fs.AREAS['projects'] / 'v341top.plcproj'
    top.write_text(text, encoding='utf-8')
    t = fs.Batch('v341top.plcproj')
    k.ok(slow('v341top.plcproj', 'workspace\\v341\\POUs\\A.TcPOU') == fast(t, 'v341top.plcproj', 'workspace\\v341\\POUs\\A.TcPOU'), 'a folder named like an area is treated as before')
    top.unlink()
    shutil.rmtree(base); shutil.rmtree(out)


def run(t, s):
    k = Kit(t, s)
    k.fresh(1)
    reference(k)
    ws, pp = rules(k)
    data(k, pp)
    rename(k, ws, pp)
    tasks(k, ws, pp)
    recorded(k, ws, pp)
    compare(k, ws, pp)
    text(k, ws, pp)
    templates(k)
    quick_reading(k)
