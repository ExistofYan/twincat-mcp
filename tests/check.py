"""Selftest: real HTTP requests on a temporary loopback port.

XAE is replaced by tests/fake_xae_worker.py and TcAdsDll by tests/fake_ads.py, so this never
launches XAE, never touches a PLC and never writes outside a temporary folder.
"""
import threading, http.client, json, sys, os, re, tempfile, shutil, time
from pathlib import Path
import common as c
sys.path.insert(0, str(c.ROOT / 'tests'))
from tools import environment, projects, automation, monitor

from lib import fs, ads, tcobj, xae_bridge, winobs, diag, jobs
from transport.http_mcp import Service
from network import validate
import fake_ads, fake_desktop

count = 0
tmp_ext = None
POPUPS = []
ANSWER = {'yes': True}


def check(flag, title):
    global count
    if not flag:
        raise RuntimeError('FAILED ' + title)
    count += 1
    print('  OK', title)


def counter(name):
    f = Path(os.environ['FAKE_XAE_ROT'] + '.' + name)
    return int(f.read_text()) if f.exists() else 0


def section(t):
    print('\n[' + t + ']')


def roundtrip(service, message, headers=None, path='/mcp'):
    conn = http.client.HTTPConnection(*service.server_address, timeout=60)
    try:
        conn.request('POST', path, json.dumps(message), {'Content-Type': 'application/json',
                     'Accept': 'application/json, text/event-stream', **(headers or {})})
        res = conn.getresponse()
        raw = res.read()
        return res.status, json.loads(raw) if raw else None
    finally:
        conn.close()


def tests(s):
    def ask(method, params=None):
        code, r = roundtrip(s, dict(jsonrpc='2.0', id=1, method=method, params=params or {}))
        if code != 200:
            raise RuntimeError(str(code))
        return r

    def raw(toolname, **kw):
        r = ask('tools/call', {'name': toolname, 'arguments': kw})
        if 'error' in r:
            return {'protocol_error': r['error']}
        d = r['result']
        return dict(json.loads(d['content'][0]['text']) if d['content'][0]['text'].startswith(('{')) else
                    {'list': json.loads(d['content'][0]['text'])}, _isError=d['isError'])

    def call(toolname, **kw):
        d = raw(toolname, **kw)
        if d.get('_isError') or 'protocol_error' in d:
            raise RuntimeError(f'{toolname} {d}')
        return d

    def err(toolname, **kw):
        d = raw(toolname, **kw)
        if not d.get('_isError') and 'protocol_error' not in d:
            raise RuntimeError(f'{toolname} expected error, got {d}')
        return d.get('code') or 'PROTOCOL'

    def names():
        return {row['name'] for row in ask('tools/list')['result']['tools']}

    # ------------------------------------------------------------ protocol
    section('协议与权限')
    check(c.settings()['port'] > 0, 'configuration')
    r = ask('initialize', dict(protocolVersion='2025-03-26', capabilities={}, clientInfo={'name': 'selftest', 'version': '1'}))
    check(r['result']['protocolVersion'] == '2025-03-26' and r['result']['serverInfo']['name'] == 'twincat-portable', 'MCP initialize')
    check(roundtrip(s, dict(jsonrpc='2.0', method='notifications/initialized'))[0] == 202, 'initialized')
    check(ask('ping')['result'] == {}, 'ping')
    c.LEVEL, c.CONTROL = 0, False
    n0 = names()
    check('server_status' in n0 and 'project_list' not in n0 and 'ads_read' not in n0, f'level 0 hides project/monitor ({len(n0)} tools)')
    check(err('twincat_describe', name='ads_write') == 'TOOL_LOCKED', 'describe locked tool explains level')
    c.LEVEL = 1
    check('plc_xref' in names() and 'xae_build' not in names(), 'level 1 adds analysis + workspace')
    c.LEVEL = 3
    n3 = names()
    check('ads_read' in n3 and 'xae_build' in n3 and 'ads_write' not in n3, 'level 3 adds XAE + monitor, no control')
    c.LEVEL, c.CONTROL = 4, True
    n4 = names()
    check({'ads_write', 'xae_activate', 'ads_plc_control', 'ads_system_mode'} <= n4, f'control listed only with CONTROL ({len(n4)} tools)')
    check(call('server_status')['plc_control'] is True, 'status reports control')
    check(call('twincat_search', query='变量')['list'], 'search')
    check(call('twincat_describe', name='plc_read')['inputSchema']['required'] == ['file'], 'schema')
    check('error' in ask('tools/call', {'name': 'twincat_execute'}), 'unknown tool denied')
    check(err('twincat_open_software', cmd='x') == 'INVALID_ARGS', 'extra argument denied')
    check(err('ads_read', symbols='MAIN.x') == 'INVALID_ARGS', 'type checked (array required)')
    check(err('ads_sample', symbols=['MAIN.nCount'], count=9999) == 'INVALID_ARGS', 'range checked')
    for f in ['../config/settings.json', 'D:/x.st', '\\\\network\\a.st', 'x.st:stream', 'workspace/../config/settings.json']:
        check(err('plc_read', file=f) in ('PATH_NOT_ALLOWED', 'FILE_NOT_FOUND'), 'path denied ' + f)
    for header in [{'Host': 'other.invalid'}, {'Origin': 'https://other.invalid'}]:
        check(roundtrip(s, {}, header)[0] == 403, 'reject ' + next(iter(header)))

    # ------------------------------------------------------------ L1 read
    section('L1 工程分析')
    file = 'DemoCounter.TcPOU'
    lst = call('project_list')
    check(file in lst['files'] and 'DemoMachine/DemoMachine.sln' in lst['solutions'], 'project_list + solutions')
    check(len(call('project_summary', file=file)['sha256']) == 64, 'summary')
    check('nCount' in call('plc_read', file=file)['implementation'], 'plc_read ST')
    check([v['type'] for v in call('plc_variables', file=file)['variables']] == ['UINT', 'BOOL'], 'variable types')
    check(not call('plc_check', file=file)['block_issues'], 'block pairs ok')
    check(call('project_diff', before=file, after=file)['identical'], 'diff identical')
    sln = 'DemoMachine/DemoMachine.sln'
    pp = 'DemoMachine/DemoMachine/PLC1/PLC1.plcproj'
    check(call('project_summary', file=pp)['libraries'] == ['Tc2_Standard', 'Tc2_System', 'Tc3_Module'], 'plcproj libraries')
    fb = call('plc_read', file='DemoMachine/DemoMachine/PLC1/POUs/FB_Axis.TcPOU')
    check([m['name'] for m in fb['members']] == ['M_Reset', 'A_Log'] and 'M_Reset := TRUE' in fb['members'][0]['implementation'], 'plc_read members')
    check(call('plc_read', file='DemoMachine/DemoMachine/PLC1/POUs/FB_Axis.TcPOU', member='a_log')['member']['kind'] == 'ACTION', 'plc_read single member')
    en = call('plc_variables', file='DemoMachine/DemoMachine/PLC1/DUTs/E_State.TcDUT')
    check([m['value'] for m in en['members']] == ['0', '10', '99'], 'enum members')
    gv = call('plc_variables', file='DemoMachine/DemoMachine/PLC1/GVLs/GVL_IO.TcGVL')['variables']
    check(gv[0]['at'] == '%I*' and gv[3]['init'] == '50.0', 'GVL AT and init')
    tree = call('plc_project_tree', project=sln)
    check(tree['counts'] == {'ENUM': 1, 'STRUCT': 1, 'GVL': 1, 'FUNCTION': 1, 'FUNCTION_BLOCK': 1, 'PROGRAM': 1}, 'project tree counts')
    check(tree['tasks'][0]['calls'] == ['MAIN'] and tree['tasks'][0]['cycle_ms'] == 10, 'task calls MAIN every 10 ms')
    x = call('plc_xref', project=pp, name='GVL_IO.bStart')
    check(x['counts'] == {'declare': 1, 'read': 1} and [(h['object'], h['kind']) for h in x['hits']] == [('GVL_IO', 'declare'), ('MAIN', 'read')],
          'xref qualified name: where it is declared and where it is read')
    x = call('plc_xref', project=pp, name='eState')
    check(x['counts'].get('write') == 2 and x['counts'].get('declare') == 1, 'xref writes/declaration')
    x = call('plc_xref', project=pp, name='bEnable')
    check(x['counts'].get('param') == 1, 'xref call parameter')
    cg = call('plc_callgraph', project=pp)
    e = {(d['from'], d['to'], d['kind']) for d in cg['edges']}
    check(('MAIN', 'FB_Axis', 'instantiates') in e and ('FB_Axis', 'F_Clamp', 'calls') in e and ('TASK PlcTask', 'MAIN', 'task_calls') in e,
          'callgraph edges')
    check(('MAIN', 'FB_Axis.M_Reset', 'calls_method') in e and ('MAIN', 'GVL_IO', 'uses_gvl') in e and not cg['unreferenced_pous'], 'callgraph methods/GVL')
    check(call('plc_search', project=pp, text='常闭')['total'] == 1, 'plc_search comments')
    cfg = call('tc_config', file=sln)
    check(cfg['tc_version'] == '3.1.4024.12' and cfg['tasks'][0]['cycle_ms'] == 10 and cfg['link_count'] == 3, 'tc_config tasks/links')
    check(cfg['plcs'][0]['process_image'][0]['count'] == 2 and cfg['io_devices'][0]['boxes'][0]['children'][1]['name'] == 'Term 3 (EL2008)', 'tc_config IO tree')
    chk = call('plc_check', file=sln)
    rules = {(i['rule'], i.get('object')) for i in chk['issues']}
    check(('fb_not_called', 'MAIN') in rules, 'check: TON never called')
    check(('unused', 'FB_Axis') in rules and ('case_no_else', 'MAIN') in rules and ('compare_bool', 'MAIN') in rules, 'check: unused/case/bool')
    check(chk['counts']['error'] == 0, 'check: no false errors on sample')
    bad = 'FUNCTION F_Bad : INT\nVAR_INPUT\n a : INT;\n a : INT;\nEND_VAR\n'
    # single-file checks run on a temp .st file in the temp workspace
    p = fs.AREAS['workspace'] / 'bad.st'
    p.write_text(bad + 'IF a := 1 THEN\n  x := a / 0;\nFOR i := 0 TO 3 DO i := 2; END_FOR', encoding='utf-8')
    r = call('plc_check', file='workspace/bad.st')
    rr = {i['rule'] for i in r['issues']}
    check({'duplicate', 'block_pair', 'divide_by_zero', 'assign_in_condition', 'for_counter_modified'} <= rr, 'check: rule set on bad code')
    p.write_text('FUNCTION_BLOCK FB_T\nVAR\n nDir : INT;\n nPos : DINT;\n fV : LREAL;\nEND_VAR\n'
                 'nDir := nPos;\nfV := INT_TO_LREAL(nPos);\nnDir := 40000;\nnPos := fV * 2.0;\n'
                 'nPos := LREAL_TO_DINT(fV);\nnDir := DINT_TO_INT(nPos);\nnPos := 2 * nPos;\nnDir := nDir + 1;', encoding='utf-8')
    ti = [(i['rule'], i['line']) for i in call('plc_check', file='workspace/bad.st')['issues'] if i['rule'].startswith(('type', 'literal', 'conversion'))]
    check(ti == [('type_narrowing', 1), ('conversion_arg_type', 2), ('literal_range', 3), ('type_float_to_int', 4)], 'type checks: exact findings, no false alarms')
    p.unlink()
    for kind in tcobj.KINDS:
        d = call('plc_generate_template', kind=kind, name='Example')
        check(tcobj.tree(d['xml']).tag == 'TcPlcObject' and d['filename'].startswith('Example.'), 'draft ' + kind)
    d = call('plc_generate_template', kind='FUNCTION_BLOCK', name='FB_T', variables=[{'name': 'bIn', 'type': 'BOOL', 'scope': 'VAR_INPUT'},
                                                                                     {'name': 'tmr', 'type': 'TON'}], implementation='tmr(IN:=bIn, PT:=T#1S);')
    check('VAR_INPUT\n    bIn : BOOL;\nEND_VAR\nVAR\n    tmr : TON;' in d['declaration'] and ']]>' in d['xml'], 'draft from variables')
    check(err('plc_generate_template', kind='PROGRAM', name='IF') == 'INVALID_ARGS', 'keyword name rejected')
    check(err('plc_generate_template', kind='GVL', name='G', implementation='x') == 'INVALID_ARGS', 'GVL implementation rejected')

    # ------------------------------------------------------------ L1 workspace
    section('L1 工作区写入')
    co = call('project_checkout', source='DemoMachine', name='T1')
    check(co['workspace'] == 'workspace/T1' and co['solutions'] == ['workspace/T1/DemoMachine.sln'], 'checkout')
    check(err('project_checkout', source='DemoMachine', name='T1') == 'OBJECT_EXISTS', 'checkout name clash')
    check(call('workspace_list')['workspaces'][0]['source'] == 'DemoMachine', 'workspace_list')
    wpp = 'workspace/T1/DemoMachine/PLC1/PLC1.plcproj'
    check(err('plc_write_object', project=pp, kind='PROGRAM', name='P_X') == 'READ_ONLY', 'projects/ is read-only')
    w = call('plc_write_object', project='workspace/T1/DemoMachine.sln', kind='FUNCTION_BLOCK', name='FB_Conveyor', folder='POUs/Conveyor',
             variables=[{'name': 'bRun', 'type': 'BOOL', 'scope': 'VAR_INPUT', 'comment': '运行'},
                        {'name': 'nSpeed', 'type': 'INT', 'scope': 'VAR_OUTPUT', 'init': 0}],
             implementation='IF bRun THEN\n    nSpeed := 100;\nELSE\n    nSpeed := 0;\nEND_IF')
    check(w['created'] and w['include'] == 'POUs\\Conveyor\\FB_Conveyor.TcPOU', 'write FB into sub folder')
    ptxt = (fs.AREAS['workspace'] / 'T1/DemoMachine/PLC1/PLC1.plcproj').read_bytes().decode('utf-8-sig')
    check('<Compile Include="POUs\\Conveyor\\FB_Conveyor.TcPOU">' in ptxt and '<Folder Include="POUs\\Conveyor" />' in ptxt
          and '\r\n' in ptxt, 'plcproj registered with folder, CRLF kept')
    raw_new = (fs.AREAS['workspace'] / 'T1/DemoMachine/PLC1/POUs/Conveyor/FB_Conveyor.TcPOU').read_bytes()
    check(raw_new.startswith(b'\xef\xbb\xbf') and b'\r\n' in raw_new, 'new file UTF-8 BOM + CRLF')
    check(err('plc_write_object', project=wpp, kind='FUNCTION_BLOCK', name='fb_conveyor') == 'OBJECT_EXISTS', 'duplicate name rejected')
    old_id = tcobj.parse(raw_new.decode('utf-8-sig'))['id']
    call('plc_write_object', project=wpp, kind='FUNCTION_BLOCK', name='FB_Conveyor', overwrite=True,
         declaration='FUNCTION_BLOCK FB_Conveyor\nVAR_INPUT\n    bRun : BOOL;\nEND_VAR\n')
    o2 = tcobj.parse((fs.AREAS['workspace'] / 'T1/DemoMachine/PLC1/POUs/Conveyor/FB_Conveyor.TcPOU').read_text(encoding='utf-8-sig'))
    check(o2['id'] == old_id and 'nSpeed := 100' in o2['implementation']['text'] and 'VAR_OUTPUT' not in o2['declaration'], 'overwrite keeps Id and body')
    for kind, name, extra in [('ENUM', 'E_Mode', {'variables': [{'name': 'Auto', 'init': 1}, {'name': 'Manual', 'init': 2}], 'base_type': 'INT'}),
                              ('STRUCT', 'ST_Recipe', {'variables': [{'name': 'fLen', 'type': 'REAL'}]}),
                              ('GVL', 'GVL_Recipe', {'variables': [{'name': 'stRecipe', 'type': 'ST_Recipe'}]}),
                              ('INTERFACE', 'I_Run', {}), ('FUNCTION', 'F_Add', {'return_type': 'INT', 'implementation': 'F_Add := 1;'})]:
        call('plc_write_object', project=wpp, kind=kind, name=name, **extra)
    t2 = call('plc_project_tree', project=wpp)
    check(t2['counts'].get('ENUM') == 2 and t2['counts'].get('INTERFACE') == 1 and t2['counts'].get('FUNCTION') == 2, 'write all kinds')
    mainf = 'workspace/T1/DemoMachine/PLC1/POUs/MAIN.TcPOU'
    before_fb = (fs.AREAS['workspace'] / 'T1/DemoMachine/PLC1/POUs/FB_Axis.TcPOU').read_bytes()
    call('plc_update_code', file=mainf, implementation='nCycles := nCycles + 2;')
    mt = (fs.AREAS['workspace'] / 'T1/DemoMachine/PLC1/POUs/MAIN.TcPOU').read_text(encoding='utf-8')
    check('nCycles := nCycles + 2;' in mt and '<LineIds Name="MAIN">' not in mt and 'eState    : E_State' in mt, 'update implementation, LineIds dropped')
    check(err('plc_update_code', file=mainf, declaration='PROGRAM OTHER\nVAR\nEND_VAR') == 'INVALID_ARGS', 'rename via update rejected')
    fbf = 'workspace/T1/DemoMachine/PLC1/POUs/FB_Axis.TcPOU'
    call('plc_update_code', file=fbf, member='m_reset', implementation='M_Reset := FALSE;')
    after = (fs.AREAS['workspace'] / 'T1/DemoMachine/PLC1/POUs/FB_Axis.TcPOU').read_text(encoding='utf-8')
    o3 = tcobj.parse(after)
    check(o3['children'][0]['implementation']['text'] == 'M_Reset := FALSE;' and 'stData.fPosition + F_Clamp' in o3['implementation']['text'],
          'update method only')
    after_b = (fs.AREAS['workspace'] / 'T1/DemoMachine/PLC1/POUs/FB_Axis.TcPOU').read_bytes()
    act = lambda bts: re.search(rb'<Action .*?</Action>', bts, re.S)[0]
    check(act(after_b) == act(before_fb) and b'\r\n' in after_b, 'untouched action byte-identical, CRLF kept')
    call('plc_add_member', file=fbf, kind='METHOD', name='M_Start', declaration='METHOD M_Start : BOOL\nVAR_INPUT\n    fVel : LREAL;\nEND_VAR\n',
         implementation='M_Start := TRUE;')
    call('plc_add_member', file=fbf, kind='ACTION', name='A_Stop', implementation='bInPos := FALSE;')
    check([m['name'] for m in call('plc_read', file=fbf)['members']] == ['M_Reset', 'A_Log', 'M_Start', 'A_Stop'], 'add method + action')
    check(err('plc_add_member', file=fbf, kind='METHOD', name='m_start') == 'OBJECT_EXISTS', 'duplicate member rejected')
    check(err('plc_update_code', file='workspace/T1/DemoMachine/PLC1/POUs/F_Add.TcPOU', member='nope', implementation='x') == 'OBJECT_NOT_FOUND', 'missing member')
    d = call('project_diff', before='DemoMachine/DemoMachine/PLC1/POUs/MAIN.TcPOU', after=mainf)
    check(not d['identical'] and d['added'] >= 1, 'diff original vs workspace')
    rm = call('plc_remove_object', project=wpp, file='workspace/T1/DemoMachine/PLC1/POUs/Conveyor/FB_Conveyor.TcPOU')
    ptxt = (fs.AREAS['workspace'] / 'T1/DemoMachine/PLC1/PLC1.plcproj').read_bytes().decode('utf-8-sig')
    check('FB_Conveyor' not in ptxt and (fs.AREAS['workspace'] / rm['moved_to'].split('/', 1)[1]).is_file(), 'remove: unregistered, moved to _trash')
    check('_trash' not in str(call('project_list', area='workspace')['files']), 'trash hidden from listing')

    section('L1 新增：库、属性、模板、导出')
    lib = call('plc_library', project=wpp, action='list')
    check([l['name'] for l in lib['libraries']] == ['Tc2_Standard', 'Tc2_System', 'Tc3_Module'], 'library list')
    check(err('plc_library', project=pp, action='add', name='Tc2_MC2') == 'READ_ONLY', 'library add refused on original')
    la = call('plc_library', project=wpp, action='add', name='Tc2_MC2')
    ptxt = (fs.AREAS['workspace'] / 'T1/DemoMachine/PLC1/PLC1.plcproj').read_bytes().decode('utf-8-sig')
    check('Tc2_MC2' in la['libraries'] and '<DefaultResolution>Tc2_MC2, * (Beckhoff Automation GmbH)</DefaultResolution>' in ptxt and '\r\n' in ptxt, 'library add (placeholder, CRLF)')
    check(err('plc_library', project=wpp, action='add', name='tc2_mc2') == 'OBJECT_EXISTS', 'library duplicate')
    call('plc_library', project=wpp, action='remove', name='Tc2_MC2')
    check('Tc2_MC2' not in call('plc_library', project=wpp, action='list')['libraries'].__str__(), 'library remove')
    call('plc_add_member', file=fbf, kind='PROPERTY', name='P_Speed', declaration='PROPERTY P_Speed : LREAL',
         implementation='P_Speed := stData.fVelocity;', set_implementation='stData.fVelocity := P_Speed;')
    pm = call('plc_read', file=fbf, member='P_Speed')['member']
    check(pm['kind'] == 'PROPERTY' and pm['get']['implementation'] == 'P_Speed := stData.fVelocity;' and 'set' in pm, 'property with Get/Set')
    call('plc_update_code', file=fbf, member='P_Speed', accessor='Set', implementation='stData.fVelocity := P_Speed * 2;')
    check(call('plc_read', file=fbf, member='P_Speed')['member']['set']['implementation'].endswith('* 2;'), 'update property Set accessor')
    check(err('plc_add_member', file=fbf, kind='PROPERTY', name='P_X') == 'INVALID_ARGS', 'property needs declaration')
    for k in ('axis_control', 'csp_profile', 'cia402_enable', 'blink'):
        sn = call('plc_snippet', kind=k)
        o = tcobj.parse(tcobj.build('FUNCTION_BLOCK', sn['name'], sn['declaration'], sn['implementation'])[1])
        issues = [i for i in __import__('tools.analysis', fromlist=['x']).check_object(o, 'x') if i['severity'] == 'error']
        typ = [i for i in __import__('tools.analysis', fromlist=['x']).check_object(o, 'x') if i['rule'].startswith(('type', 'literal', 'conversion'))]
        check(o['kind'] == 'FUNCTION_BLOCK' and not issues and not typ, f'snippet {k} parses, no rule errors, no type warnings')
    check(call('plc_snippet', kind='axis_control')['libraries'] == ['Tc2_MC2'], 'snippet lists required library')
    ex = call('workspace_export', workspace='workspace/T1')
    import zipfile
    names = zipfile.ZipFile(ex['zip']).namelist()
    check('T1/DemoMachine.sln' in names and ex['files'] > 5, 'workspace_export zip')
    os.unlink(ex['zip'])
    call('project_checkout', source='DemoMachine', name='T_del')
    dl = call('workspace_delete', workspace='workspace/T_del')
    check(dl['moved_to'].startswith('workspace/_trash/') and 'workspace/T_del' not in str(call('workspace_list')), 'workspace_delete to trash')
    check(call('tc_license_info').get('available') is False if os.name != 'nt' else True, 'license info (non-Windows: unavailable)')
    check(call('xae_crash_log').get('available') is False if os.name != 'nt' else True, 'crash log (non-Windows: unavailable)')

    # ------------------------------------------------------------ L2 XAE (fake worker)
    section('L2 XAE 自动化（模拟工作进程）')
    check(call('xae_status')['started'] is False, 'status without starting')
    POPUPS.clear()
    st = call('xae_start')
    check(st['started'] and not st['reused'] and len(POPUPS) == 1 and POPUPS[0][0] == '启动 XAE', 'no XAE running → create one, ask once')
    check(call('xae_start')['reused'] and len(POPUPS) == 1, 'second start reuses, does not ask again')
    check(err('xae_build') == 'NO_SOLUTION', 'build without solution')
    check(err('xae_open', solution=sln) == 'READ_ONLY', 'XAE refuses projects/ originals')
    op = call('xae_open', solution='workspace/T1/DemoMachine.sln')
    check(op['solution_open'] and op['plcs'][0]['name'] == 'PLC1', 'xae_open')
    b = call('xae_build')
    check(b['success'] and b['counts']['warning'] == 1, 'xae_build success with warning')
    check(call('xae_tree', path='TIPC', depth=1)['children'][0]['name'] == 'PLC1', 'xae_tree')
    check(call('xae_item_xml', path='TIPC^PLC1')['xml'].startswith('<TreeItem'), 'xae_item_xml')
    check(call('xae_set_target', netid='local')['target'] == '5.1.2.3.1.1', 'set target local (via ADS NetId)')
    check(err('xae_set_target', netid='10.0.0.9.1.1') == 'TARGET_NOT_ALLOWED', 'foreign target rejected')

    # ------------------------------------------------------------ L4 XAE deploy
    section('L4 部署门槛')
    POPUPS.clear()
    a = call('xae_activate')
    check(a['activated'] and POPUPS and POPUPS[0][0] == '激活配置' and a['runtime']['plc']['state'] == 'RUN', 'activate after clean build, popup shown')
    call('plc_update_code', file=mainf, implementation='nCycles := nCycles + 3;')
    POPUPS.clear()
    a = call('xae_activate')
    check(a['activated'] and len(POPUPS) == 1 and call('xae_status')['last_build']['stale'] is False, 'edit after build: built again, then activated')
    call('plc_update_code', file=mainf, implementation='nCycles := SYNTAX_ERROR;')
    call('xae_open', solution='workspace/T1/DemoMachine.sln')
    POPUPS.clear()
    check(err('xae_activate') == 'BUILD_FAILED' and not POPUPS, 'a project with errors is not activated')
    b = call('xae_build', clean=True)
    check(not b['success'] and b['counts']['error'] == 1, 'build reports error')
    check(err('xae_plc_login') == 'BUILD_FAILED', 'failed build blocks login')
    call('plc_update_code', file=mainf, implementation='nCycles := nCycles + 1;')
    call('xae_open', solution='workspace/T1/DemoMachine.sln')
    call('xae_build')
    ANSWER['yes'] = False
    check(err('xae_plc_login') == 'NOT_CONFIRMED', 'operator can refuse')
    ANSWER['yes'] = None
    check(err('xae_plc_login') == 'CONFIRM_TIMEOUT', 'unanswered dialog times out')
    ANSWER['yes'] = True
    lg = call('xae_plc_login', start=True)
    check(lg['login'] and lg['plc'] == 'TIPC^PLC1^PLC1 Project', 'login + start')
    check(call('xae_plc_logout')['logout'], 'logout')
    pid = automation.BRIDGE.proc.pid
    try:
        automation.BRIDGE.call('sleep', {'s': 3}, timeout=1)
        check(False, 'timeout')
    except c.ToolError as e:
        check(e.code == 'TIMEOUT', 'timeout reported')
    check(err('xae_errors') == 'XAE_BUSY', 'calls refused fast while an operation is still running')
    check(call('xae_status')['worker']['pending']['op'] == 'sleep', 'xae_status shows the stuck operation')
    time.sleep(3.2)
    st = call('xae_status')
    check(st['worker']['alive'] and 'pending' not in st['worker'] and automation.BRIDGE.proc.pid == pid, 'worker kept (XAE not dropped), recovers by itself')
    POPUPS.clear()
    q = call('xae_quit', close_xae=True)
    check(q['disconnected'] and not q['xae_closed'] and 'note' in q, 'xae_quit keeps XAE unless settings allow closing')
    st = call('xae_start')
    check(st['reused'] and st['attached'] and not POPUPS and counter('launches') == 1, 'next start reuses the running XAE, no popup')
    check(call('twincat_open_software')['reused'], 'legacy open tool goes through the same XAE')
    call('xae_open', solution='workspace/T1/DemoMachine.sln')
    check(call('xae_open', solution='workspace/T1/DemoMachine.sln')['reloaded'] is False, 'unchanged solution is not reloaded')
    call('plc_update_code', file=mainf, implementation='nCycles := nCycles + 5;')
    opens = counter('opens')
    b = call('xae_build')
    check(b['load_mode'] == 'in_place' and b['success'] and counter('opens') == opens, 'edited code is taken over in place: the solution is not closed and reopened')
    call('plc_write_object', project=wpp, kind='GVL', name='GVL_New', variables=[{'name': 'x', 'type': 'INT'}])
    b = call('xae_build')
    check(b['reloaded_before_build'] and b['success'] and counter('opens') == opens + 1, 'a new object needs one reload')

    # ------------------------------------------------------------ fast paths
    section('一步到位工具')
    ov = call('plc_overview', project=sln)
    check(ov['counts']['PROGRAM'] == 1 and ov['system']['link_count'] == 3 and ov['tasks'][0]['calls'] == ['MAIN'], 'plc_overview structure + system')
    check(any(i['rule'] == 'fb_not_called' for i in ov['check']['top']), 'plc_overview check summary')
    ch = call('plc_change', project=sln, changes=[
        {'op': 'write', 'kind': 'FUNCTION_BLOCK', 'name': 'FB_Pump', 'variables': [{'name': 'bOn', 'type': 'BOOL', 'scope': 'VAR_INPUT'}],
         'implementation': ';'},
        {'op': 'add_member', 'file': 'DemoMachine/DemoMachine/PLC1/POUs/FB_Pump.TcPOU', 'kind': 'METHOD', 'name': 'M_Run'},
        {'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := nCycles + 1;'}])
    states = {f['file'].rsplit('/', 1)[-1]: f['state'] for f in ch['files']}
    check(ch['workspace'] == 'workspace/T1' and ch['reused_copy'], 'plc_change reuses latest working copy')
    check(states.get('FB_Pump.TcPOU') == 'new' and states.get('MAIN.TcPOU') == 'changed' and states.get('PLC1.plcproj') == 'changed', 'plc_change diff summary')
    check(ch['build']['success'] and ch['build']['load_mode'] == 'reload', 'plc_change compiled in the same call')
    d = raw('plc_change', project=sln, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := 1;'},
                                                {'op': 'update', 'name': 'NOPE', 'implementation': 'x'}])
    check(d['code'] == 'OBJECT_NOT_FOUND' and d['failed_index'] == 1 and len(d['applied']) == 1, 'plc_change stops at failing item, reports progress')
    bad = call('plc_change', project='workspace/T1/DemoMachine.sln', changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := 1;\nnCycles := 2;\nnCycles := SYNTAX_ERROR;\nnCycles := 3;'}])
    e1 = [i for i in bad['build']['items'] if i['level'] == 'error'][0]
    check(not bad['build']['success'] and e1['file'].endswith('MAIN.TcPOU') and e1['impl_context']['3'] == 'nCycles := SYNTAX_ERROR;', 'compile error with code context')
    check(err('xae_build') == 'NO_CHANGES', 'rebuild without changes is refused')
    check(not call('xae_build', clean=True)['success'], 'clean rebuild still allowed')
    th = call('plc_change', project='workspace/T1/DemoMachine.sln', changes=[{'op': 'update', 'name': 'MAIN',
              'declaration': 'PROGRAM MAIN\nVAR\n    nCycles : UDINT;\n    nSmall : INT;\nEND_VAR\n', 'implementation': 'nSmall := nCycles;\nnCycles := SYNTAX_ERROR;'}])
    check(any(h['rule'] == 'type_narrowing' for h in th['build']['static_hints'])
          and 'fix_rule' in th['build'], 'failed build comes with type hints')
    check(err('plc_deploy') == 'BUILD_FAILED', 'deploy refuses failed build')
    call('plc_change', project=sln, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := nCycles + 1;'}], build=False)
    POPUPS.clear()
    dp = call('plc_deploy')
    check(dp['built'] and dp['activated'] and dp['verdict'] == 'RUNNING' and dp['plcs'][0]['executing'] and dp['runtime']['plc']['state'] == 'RUN', 'plc_deploy builds if needed, activates, runs the PLC')
    check(len(POPUPS) == 1 and POPUPS[0][0] == '部署到 PLC', 'deploy asks only once')
    nc = call('plc_change', project=sln, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := 0;'}], new_copy=True, build=False)
    check(nc['workspace'] != 'workspace/T1' and not nc['reused_copy'], 'new_copy creates a fresh working copy')
    c.LEVEL = 1
    check(call('plc_change', project=sln, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'nCycles := 2;'}])['build'].get('skipped'), 'no compile below level 2')
    c.LEVEL = 4

    # ------------------------------------------------------------ engineering
    section('L2 工程配置（模拟 XAE）')
    np_ = call('tc_new_project', name='NewProj')
    check(np_['solution_rel'] == 'workspace/NewProj/NewProj.sln' and np_['plcs'][0]['name'] == 'PLC1', 'tc_new_project creates and opens')
    check(err('tc_new_project', name='NewProj') == 'OBJECT_EXISTS', 'new project name clash')
    snip = call('plc_snippet', kind='csp_profile')
    chg = call('plc_change', project='workspace/NewProj/NewProj.sln', changes=[
        {'op': 'write', 'kind': 'FUNCTION_BLOCK', 'name': snip['name'], 'declaration': snip['declaration'], 'implementation': snip['implementation']}])
    check(chg['build']['success'] and chg['workspace'] == 'workspace/NewProj', 'write snippet into new project and compile')
    ts = call('tc_task_set', task='PlcTask', cycle_ms=2, priority=10)
    check(all(r['applied'] for r in ts['changes']) and {r['now'] for r in ts['changes']} == {'20000', '10'}, 'tc_task_set read-modify-write verified')
    check('<CycleTime>20000</CycleTime>' in ts['sent_xml'] and 'AmsPort' not in ts['sent_xml'], 'only changed values are sent')
    check(err('xae_set_values', path='TIRT^PlcTask', values={'TaskDef/Nope': 1}) == 'OBJECT_NOT_FOUND', 'unknown element reported with hint')
    check(call('xae_status')['last_build']['stale'], 'config change marks build stale')
    ax = call('nc_add_axis', name='Axis1')
    check(ax['nc_task'] == 'TINC^NC-Task 1 SAF' and ax['nc_task_created'] and ax['axis_path'] == 'TINC^NC-Task 1 SAF^Axes^Axis1', 'nc_add_axis creates task + axis (finds real task name)')
    ax2 = call('nc_add_axis', name='Axis2')
    check(not ax2['nc_task_created'], 'second axis reuses NC task')
    check(call('xae_rename_item', path='TINC^NC-Task 1 SAF^Axes^Axis2', name='AxisY')['name'] == 'AxisY', 'rename item')
    check(call('xae_delete_item', path='TINC^NC-Task 1 SAF^Axes^AxisY')['deleted'], 'delete item')
    check(err('xae_delete_item', path='TINC^NC-Task 1 SAF^Axes^Nope') == 'OBJECT_NOT_FOUND', 'delete missing item')
    check(err('io_scan', target='devices') == 'NOT_CONFIG', 'io_scan refuses while TwinCAT is in Run')
    monitor.BACKEND.states[10000] = 15
    sc = call('io_scan', target='devices')
    check(sc['found'][0]['ItemSubType'] == '111', 'io_scan devices')
    fd = call('io_add_found', index=0, name='EtherCAT Master')
    check(fd['path'] == 'TIID^EtherCAT Master', 'io_add_found')
    bx = call('io_scan', target='boxes', device='TIID^EtherCAT Master')
    monitor.BACKEND.states[10000] = 5
    check(bx['boxes'][0]['name'] == 'Term 1 (EK1100)', 'io_scan boxes')
    check(err('io_add', kind='box', name='Term 2') == 'INVALID_ARGS', 'box needs parent + product')
    call('io_add', kind='box', name='Term 2 (EL1008)', parent='TIID^EtherCAT Master', product='EL1008-0000-0017')
    a_ = 'TIPC^PLC1^PLC1 Instance^PlcTask Inputs^MAIN.bIn'
    b_ = 'TIID^EtherCAT Master^Term 2 (EL1008)^Channel 1^Input'
    call('xae_link', a=a_, b=b_)
    mp = call('xae_mapping', filter='MAIN.bIn')
    check(mp['matched'] == 1 and mp['links'][0]['var_b'] == 'Input', 'xae_link + xae_mapping')
    call('xae_link', a=a_, b=b_, unlink=True)
    check(call('xae_mapping')['total'] == 0, 'unlink')
    exf = call('plc_export_plcopen', file_name='pous', selection='POUs.MAIN')
    check(exf['exists'] and exf['file'] == 'workspace/NewProj/_export/pous.xml', 'plcopen export into working copy')
    check(call('plc_import_plcopen', file=exf['file'])['imported'], 'plcopen import')
    check(err('plc_import_plcopen', file='DemoCounter.TcPOU') == 'PATH_NOT_ALLOWED', 'import only .xml')
    ca = call('plc_check_all')
    check(ca['success'], 'plc_check_all')
    check(err('plc_static_analysis') == 'UNSUPPORTED', 'static analysis without license explained')
    sl = call('plc_save_library', file_name='MyLib')
    check(sl['exists'] and sl['file'].endswith('_export/MyLib.library') and not sl['installed'], 'save as library (no install, no popup)')
    POPUPS.clear()
    call('plc_save_library', file_name='MyLib2', install=True)
    check(POPUPS and POPUPS[0][0] == '安装 PLC 库', 'library install asks on offline PC')
    check(call('tc_save_archive', file_name='Backup')['exists'], 'tc_save_archive .tszip')
    xe = call('xae_export_item', path='TIID^EtherCAT Master', file_name='master')
    check(xe['exists'] and xe['file'].endswith('master.xti'), 'export IO device as .xti')
    xi = call('xae_import_item', parent='TIID', file=xe['file'], name='Master Copy')
    check(xi['path'] == 'TIID^Master Copy', 'import .xti')
    check(err('xae_import_item', parent='TIPC', file=xe['file'].replace('.xti', '.tpzip')) in ('FILE_NOT_FOUND', 'INVALID_ARGS'), 'import missing file')
    li = call('plc_libraries_installed', filter='mc2')
    check(li['matched'] == 1 and li['libraries'][0]['version'] == '3.3.52.0', 'installed libraries scan')
    ta = call('plc_task_assign', task='FastTask')
    check(ta['task'] == 'TIRT^FastTask' and ta['assigned'].endswith('^PlcTask'), 'plc_task_assign')
    rg = call('tc_realtime', action='get')
    check(rg['max_cpus'] == '4' and rg['isolated_cpus'] == '1' and rg['cpus'][0]['LoadLimit'] == '80' and rg['target']['CpuConfigValidOnTarget'] == 'true', 'tc_realtime get')
    rs = call('tc_realtime', action='set', max_cpus=4, isolated_cpus=2, affinity='#x000000000000000c', cpus=[{'id': 2, 'load_limit': 90}])
    check(rs['now']['isolated_cpus'] == '2' and '<CPU id="2"><LoadLimit>90</LoadLimit></CPU>' in rs['sent_xml'] and not rs['applied_to_target'], 'tc_realtime set (project only)')
    c.CONTROL = False
    check(err('tc_realtime', action='set', max_cpus=4, apply_to_target=True) == 'TOOL_LOCKED', 'apply to target needs CONTROL')
    c.CONTROL = True
    check(call('tc_routes', action='search')['found'][0]['Name'] == 'CX-12345', 'tc_routes broadcast search')
    check('routes' in call('tc_routes', action='list'), 'tc_routes list')
    POPUPS.clear()
    dp = call('plc_deploy')
    check(dp['built'] and dp['activated'] and len(POPUPS) == 1, 'deploy rebuilds after config change, one popup')
    check('interop' in call('xae_helpers'), 'xae_helpers')

    # ------------------------------------------------------------ external roots, rename, history, write-back
    section('外部工程目录 / 重命名复制 / 撤销 / 写回')
    pl = call('project_list', area='@ext')
    check(pl['solutions'] == ['@ext/Line1/DemoMachine.sln'] and '@ext' in pl['external_roots'], 'external root listed')
    check(err('project_list', area='@nope') == 'PATH_NOT_ALLOWED', 'unknown root refused')
    check(err('plc_update_code', file='@ext/Line1/DemoMachine/PLC1/POUs/MAIN.TcPOU', implementation='x') == 'READ_ONLY', 'external root is read-only')
    check(call('plc_overview', project='@ext/Line1/DemoMachine.sln')['counts']['PROGRAM'] == 1, 'analyse external project in place')
    ch = call('plc_change', project='@ext/Line1/DemoMachine.sln', changes=[{'op': 'update', 'name': 'MAIN',
              'implementation': "nCycles := nCycles + 7; // FB_Axis stays in comment\nIF LEN('FB_Axis') = 0 THEN nCycles := 0; END_IF"}], build=False)
    ws = ch['workspace']
    wsln = ws + '/DemoMachine.sln'
    check(ws.startswith('workspace/Line1_') and not ch['reused_copy'], 'plc_change checks out from external root')
    rn = call('plc_rename_object', project=wsln, name='fb_axis', new_name='FB_Motor')
    wroot = fs.AREAS['workspace'] / ws.split('/', 1)[1] / 'DemoMachine/PLC1'
    main_txt = (wroot / 'POUs/MAIN.TcPOU').read_text(encoding='utf-8')
    check('fbAxis    : FB_Motor;' in main_txt and '// FB_Axis stays in comment' in main_txt and "'FB_Axis'" in main_txt, 'rename updates code, not comments/strings')
    check((wroot / 'POUs/FB_Motor.TcPOU').is_file() and not (wroot / 'POUs/FB_Axis.TcPOU').exists() and
          tcobj.parse((wroot / 'POUs/FB_Motor.TcPOU').read_text(encoding='utf-8'))['name'] == 'FB_Motor', 'rename file + object name')
    check('POUs\\FB_Motor.TcPOU' in (wroot / 'PLC1.plcproj').read_text(encoding='utf-8'), 'rename updates plcproj')
    call('plc_rename_object', project=wsln, name='MAIN', new_name='P_Main')
    check('<Name>P_Main</Name>' in (wroot / 'PlcTask.TcTTO').read_text(encoding='utf-8'), 'renaming a program updates the task call')
    check(err('plc_rename_object', project=wsln, name='F_Clamp', new_name='GVL_IO') == 'OBJECT_EXISTS', 'rename collision')
    cp = call('plc_copy_object', project=wsln, name='F_Clamp', new_name='F_Clamp2')
    o1 = tcobj.parse((wroot / 'POUs/F_Clamp.TcPOU').read_text(encoding='utf-8'))
    o2 = tcobj.parse((wroot / 'POUs/F_Clamp2.TcPOU').read_text(encoding='utf-8'))
    check(o2['name'] == 'F_Clamp2' and o2['id'] != o1['id'] and o2['implementation']['text'].startswith('F_Clamp2 :='), 'copy: new name, new GUID, self reference')
    hs = call('workspace_history', workspace=ws)
    check(hs['count'] == 4 and hs['steps'][-1]['tool'] == 'plc_copy_object', 'history: one step per tool call')
    u = call('workspace_undo', workspace=ws)
    check(not (wroot / 'POUs/F_Clamp2.TcPOU').exists() and 'F_Clamp2' not in (wroot / 'PLC1.plcproj').read_text(encoding='utf-8'), 'undo copy')
    call('workspace_undo', workspace=ws)
    check('<Name>MAIN</Name>' in (wroot / 'PlcTask.TcTTO').read_text(encoding='utf-8') and (wroot / 'POUs/MAIN.TcPOU').is_file()
          and not (wroot / 'POUs/P_Main.TcPOU').exists(), 'undo program rename restores files')
    check(call('workspace_history', workspace=ws)['count'] == 2, 'history shrinks after undo')
    pv = call('workspace_writeback', workspace=ws)
    names = lambda lst: {x.rsplit('/', 1)[-1] for x in lst}
    check(not pv['applied'] and {'MAIN.TcPOU', 'PLC1.plcproj'} <= names(pv['changed']) and names(pv['new']) == {'FB_Motor.TcPOU'}
          and names(pv['deleted']) == {'FB_Axis.TcPOU'}, 'write-back preview lists changed/new/deleted')
    check(err('workspace_writeback', workspace=ws, apply=True) == 'BUILD_REQUIRED', 'write-back requires a clean build')
    call('xae_open', solution=wsln)
    check(call('xae_build')['success'], 'build the renamed copy')
    POPUPS.clear()
    wb = call('workspace_writeback', workspace=ws, apply=True)
    ext = tmp_ext / 'Line1/DemoMachine/PLC1/POUs'
    check(wb['applied'] and POPUPS[0][0] == '写回工程' and (ext / 'FB_Motor.TcPOU').is_file() and not (ext / 'FB_Axis.TcPOU').exists(), 'write-back applied')
    check((Path(wb['backup']) / 'DemoMachine/PLC1/POUs/FB_Axis.TcPOU').is_file(), 'originals backed up first')
    check(call('workspace_writeback', workspace=ws)['counts'] == {'changed': 0, 'new': 0, 'deleted': 0}, 'nothing left to write')
    check(err('workspace_writeback', workspace='workspace/NewProj') == 'INVALID_ARGS', 'new project needs a target')
    nw = call('workspace_writeback', workspace='workspace/NewProj', target='@ext/NewOne', apply=True, skip_build_check=True)
    check(nw['applied'] and (tmp_ext / 'NewOne/NewProj.sln').is_file(), 'new project written to a new folder')

    # ------------------------------------------------------------ L3 ADS
    section('L3 ADS 监视（模拟运行时）')
    stt = call('ads_status')
    check(stt['local_netid'] == '5.1.2.3.1.1' and stt['system']['mode'] == 'Run' and stt['plc']['state'] == 'RUN', 'ads_status')
    check(call('ads_status', port=852)['plc']['state'] == 'UNREACHABLE', 'missing PLC port reported')
    sy = call('ads_symbols', filter='MAIN.')
    check(sy['matched'] == 9 and sy['total'] == 10, 'ads_symbols substring')
    check([x['name'] for x in call('ads_symbols', filter='*.b*')['symbols']] == ['MAIN.bRun', 'GVL_IO.bLampRun'], 'ads_symbols wildcard')
    ty = call('ads_types', name='st_axisdata')
    check([m['offset'] for m in ty['members']] == [0, 8, 16], 'ads_types struct layout')
    rd = call('ads_read', symbols=['MAIN.nCount', 'MAIN.bRun', 'MAIN.fSpeed', 'MAIN.sName', 'MAIN.eState', 'MAIN.arr', 'MAIN.stData',
                                   'MAIN.tDelay', 'MAIN.wsText', 'MAIN.stData.fPosition', 'MAIN.arr[2]', 'MAIN.nope'])
    v = {r['symbol']: r.get('value') for r in rd['results']}
    check(v['MAIN.nCount'] == 42 and v['MAIN.bRun'] is True and v['MAIN.fSpeed'] == 12.5 and v['MAIN.sName'] == 'hello', 'read basic types')
    check(v['MAIN.eState'] == 10 and v['MAIN.arr'] == [1, 2, 3, 4, 5] and v['MAIN.arr[2]'] == 3, 'read enum/array/element')
    check(v['MAIN.stData'] == {'fPosition': 100.25, 'fVelocity': 2.0, 'bHomed': True} and v['MAIN.stData.fPosition'] == 100.25, 'read struct + member')
    check(v['MAIN.tDelay'] == 1500 and rd['results'][7]['display'] == 'T#1s500ms' and v['MAIN.wsText'] == 'Hi', 'read TIME/WSTRING')
    check(rd['failed'] == 1 and rd['results'][-1]['code'] == 'SYMBOL_NOT_FOUND', 'missing symbol reported per item')
    smp = call('ads_sample', symbols=['MAIN.nCount', 'MAIN.fSpeed'], interval_ms=20, count=5)
    check(len(smp['series'][0]['points']) == 5 and smp['series'][1]['mean'] == 12.5, 'ads_sample')
    check(call('ads_read', symbols=['MAIN.x; DROP'])['results'][0]['code'] == 'INVALID_ARGS', 'symbol name validated')

    section('L3 运行时诊断（模拟）')
    rt = call('rt_status')
    check(rt['cpu_usage_percent'] == 23 and rt['latency_us'] == {'current': 5, 'maximum': 40, 'limit': 100} and rt['cpu']['affinity'] == '#x000000000000000f', 'rt_status')
    dv = call('io_devices_online')
    check(dv['devices'][0]['name'] == 'Device 1 (EtherCAT)' and dv['devices'][0]['netid'] == '5.1.2.3.2.1', 'io_devices_online')
    ec = call('ethercat_status')
    check(ec['master_netid'] == '5.1.2.3.2.1' and ec['slave_count'] == 2 and ec['slaves'][1]['state'] == 'SAFEOP' and ec['not_op'] == 1, 'ethercat_status finds master, flags non-OP slave')
    check(ec['slaves'][0]['identity']['vendor'] == '0x00000002', 'slave identity')
    cr = call('coe_read', slave=1001, index=0x6060, type='SINT')
    check(cr['value'] == 8 and cr['meaning'].startswith('CSP'), 'coe_read 0x6060 = CSP')
    check(err('coe_read', slave=1003, index=0x6060) == 'ADS_ERROR', 'coe_read missing object')
    pi = call('ads_plc_info')
    check(pi['application']['ProjectName'] == 'PLC1_Demo' and pi['tasks'][0]['CycleTime_us'] == 10000 and pi['tasks'][0]['load_percent'] == 2.4, 'ads_plc_info app + task load')

    # ------------------------------------------------------------ L4 ADS
    section('L4 ADS 控制')
    POPUPS.clear()
    wr = call('ads_write', writes=[{'symbol': 'MAIN.nCount', 'value': 7}, {'symbol': 'MAIN.fSpeed', 'value': 3.25},
                                   {'symbol': 'MAIN.sName', 'value': '测试'}, {'symbol': 'MAIN.tDelay', 'value': 'T#2s'},
                                   {'symbol': 'MAIN.arr', 'value': [9, 8, 7, 6, 5]}, {'symbol': 'MAIN.stData.bHomed', 'value': False}])
    check(len(POPUPS) == 1 and 'MAIN.nCount : UDINT   42  →  7' in POPUPS[0][1], 'one popup lists old → new')
    check(all(r['verified'] for r in wr['results']), 'write verified by read-back')
    v = {r['symbol']: r['value'] for r in call('ads_read', symbols=['MAIN.nCount', 'MAIN.sName', 'MAIN.tDelay', 'MAIN.arr'])['results']}
    check(v == {'MAIN.nCount': 7, 'MAIN.sName': '测试', 'MAIN.tDelay': 2000, 'MAIN.arr': [9, 8, 7, 6, 5]}, 'values changed')
    POPUPS.clear()
    check(err('ads_write', writes=[{'symbol': 'MAIN.nCount', 'value': -1}]) == 'VALUE_INVALID' and not POPUPS, 'range error before any popup')
    check(err('ads_write', writes=[{'symbol': 'MAIN.sName', 'value': 'x' * 30}]) == 'VALUE_INVALID', 'string length checked')
    check(err('ads_write', writes=[{'symbol': 'MAIN.stData', 'value': 1}]) == 'TYPE_UNSUPPORTED', 'struct write refused')
    check(err('ads_write', writes=[{'symbol': 'MAIN.eState', 'value': 'Running'}]) == 'VALUE_INVALID', 'a target that gives no enumeration names needs the integer')
    c.settings()['control']['write_deny'] = ['GVL_IO.*']
    check(err('ads_write', writes=[{'symbol': 'GVL_IO.bLampRun', 'value': True}]) == 'WRITE_NOT_ALLOWED', 'deny list')
    c.settings()['control']['write_deny'] = []
    ANSWER['yes'] = False
    check(err('ads_write', writes=[{'symbol': 'MAIN.nCount', 'value': 99}]) == 'NOT_CONFIRMED', 'refused write')
    ANSWER['yes'] = True
    check(call('ads_read', symbols=['MAIN.nCount'])['results'][0]['value'] == 7, 'refused write changed nothing')
    POPUPS.clear()
    cw = call('coe_write', slave=1002, index=0x6060, value=9, type='SINT')
    check(cw['old'] == 8 and cw['new'] == 9 and cw['verified'] and POPUPS[0][0] == '写 CoE 参数', 'coe_write with popup and read-back')
    es = call('ethercat_set_state', slave=1002, state='OP')
    check(es['now'] == 'OP', 'ethercat_set_state')
    rs_ = call('ads_plc_control', action='reset')
    check(rs_['state'] == 'STOP' and rs_['changed'], 'PLC reset → STOP')
    call('ads_plc_control', action='start')
    pc = call('ads_plc_control', action='stop')
    check(pc['state'] == 'STOP' and pc['changed'], 'PLC stop')
    check(call('ads_status')['plc']['state'] == 'STOP', 'status shows STOP')
    check(call('ads_plc_control', action='start')['state'] == 'RUN', 'PLC start')
    m = call('ads_system_mode', mode='config')
    check(m['state'] == 'CONFIG', 'system → Config')
    check(call('ads_status')['plc']['state'] == 'UNREACHABLE', 'PLC gone in Config')
    check(call('ads_read', symbols=['MAIN.nCount'])['results'][0]['code'] == 'RUNTIME_UNREACHABLE', 'read in Config → RUNTIME_UNREACHABLE')
    check(call('ads_system_mode', mode='run')['state'] == 'RUN', 'system → Run')

    # ------------------------------------------------------------ misc
    section('其它')
    log = Path(c.AUDIT_PATH).read_text(encoding='utf-8').splitlines()
    tools_logged = {json.loads(l)['tool'] for l in log}
    check({'ads_write', 'xae_activate', 'plc_write_object', 'project_checkout'} <= tools_logged, f'audit log ({len(log)} entries)')
    check(ads.parse_time('T#1h2m3s4ms') == 3723004 and ads.fmt_time(3723004) == 'T#1h2m3s4ms', 'time literal round trip')
    c.LAN, c.LEVEL, c.CONTROL = True, 0, False
    check('plc_read' not in c.visible() and 'error' in ask('tools/call', {'name': 'plc_read', 'arguments': {'file': file}}), 'LAN level 0 hides files')
    c.LAN = False
    s.peer = '192.168.1.20'
    check(roundtrip(s, {})[0] == 403, 'deny other IP')
    s.peer = '127.0.0.1'
    check(validate('192.168.1.10') == '192.168.1.10', 'IPv4')
    saved = c.CONFIRM_HOOK
    c.CONFIRM_HOOK = None
    if os.name != 'nt':
        try:
            c.confirm('x', 'y')
            check(False, 'confirm')
        except c.ToolError as e:
            check(e.code == 'NOT_CONFIRMED', 'no desktop → never confirmed')
    c.CONFIRM_HOOK = saved


def main():
    tmp = Path(tempfile.mkdtemp(prefix='tcmcp-selftest-'))
    real_ws = fs.AREAS['workspace']
    fs.AREAS['workspace'] = tmp / 'workspace'
    fs.AREAS['workspace'].mkdir()
    c.AUDIT_PATH = tmp / 'audit.log'
    c.CONFIRM_HOOK = lambda title, text: (POPUPS.append((title, text)), ANSWER['yes'])[1]
    os.environ['FAKE_XAE_ROT'] = str(tmp / 'fake_rot')
    winobs.PROVIDER = fake_desktop.Desktop(tmp / 'fake_rot')
    c.settings()['offline_mode'] = False       # the runtime functions are tested against simulators; offline mode has its own section
    c.settings()['xae']['busy_wait_s'] = 2
    c.settings()['tool_list'] = 'full'         # what is listed by default is tested in check_v50
    automation.SETTLE_S = automation.PLC_RELOAD_S = 0
    from fake_machine import FAST
    from tools import bringup
    bringup.T.update(FAST)
    os.environ['FAKE_XAE_SAMPLE'] = str(c.ROOT / 'projects' / 'DemoMachine')
    global tmp_ext
    tmp_ext = tmp / 'ext'
    shutil.copytree(c.ROOT / 'projects' / 'DemoMachine', tmp_ext / 'Line1')
    c.settings()['project_roots'] = {'ext': str(tmp_ext)}
    c.OUTPUT = tmp / 'out'
    c.QUIET = True
    xae_bridge.COMMAND = [sys.executable, '-I', '-B', '-X', 'utf8', str(c.ROOT / 'tests' / 'fake_xae_worker.py')]
    monitor.BACKEND = fake_ads.FakeBackend()
    monitor.reset()
    settings_backup = json.dumps(c.settings())
    try:
        with Service(('127.0.0.1', 0), '127.0.0.1') as s:
            t = threading.Thread(target=s.serve_forever, daemon=True)
            t.start()
            try:
                import importlib
                only = os.environ.get('TCMCP_SELFTEST')            # one part while working on it, for example check_v36
                only = [x for x in (only or '').split(',') if x]   # several with commas; core is this file
                if not only or 'core' in only:
                    tests(s)
                for part in [x for x in only if x != 'core'] if only else ['check_v3', 'check_v31', 'check_v32', 'check_v33', 'check_v34', 'check_v35', 'check_v36', 'check_v37', 'check_v38', 'check_v39', 'check_v40', 'check_v41', 'check_v42', 'check_v43', 'check_v44', 'check_v45', 'check_v46', 'check_v47', 'check_v48', 'check_v48b', 'check_v49', 'check_v50', 'check_v51', 'check_bank']:
                    importlib.import_module(part).run(sys.modules[__name__], s)
                if only:
                    return print('\nPASS', count, 'checks of', ','.join(only))
            finally:
                s.shutdown()
                t.join()
    finally:
        automation.BRIDGE.kill()
        xae_bridge.COMMAND = None
        monitor.BACKEND = None
        monitor.reset()
        c.CONFIRM_HOOK = None
        c.AUDIT_PATH = None
        c.QUIET = False
        c.OUTPUT = None
        os.environ.pop('FAKE_XAE_ROT', None)
        winobs.PROVIDER = None
        automation.SETTLE_S = 1
        winobs.reset(); diag.reset(); jobs.reset(); c.DIRTY.clear()
        c.STATE.update(changed_at=0.0, build=None, solution=None, opened_at=0.0)
        fs.AREAS['workspace'] = real_ws
        c.settings(reload=True)
        c.LEVEL, c.CONTROL, c.LAN = 0, False, False
        shutil.rmtree(tmp, ignore_errors=True)
    print('\nEnvironment:', json.dumps(environment.env(), ensure_ascii=False))
    print('\nPASS', count, 'checks. XAE and ADS were simulated: no XAE launch, no PLC access, no real LAN.')


main()
