"""Selftest part 3: what version 3.1 added - visualizations, the topics around the PLC code, code templates.
Files are checked offline; XAE is simulated. Nothing here was opened in a real XAE."""
import json, re
import xml.etree.ElementTree as ET
import common as c
from lib import fs, scope, stsim, tcobj, visu
from tools import generate
from check_v3 import Kit


def bad(r):
    return sum(i['level'] == 'error' for i in r['issues'])


def visualization(k):
    k.t.section('PLC 可视化（VISUs）：生成、修改、检查、预览')
    k.fresh(1)
    k.call('project_checkout', source='DemoMachine', name='Vis')
    P = 'workspace/Vis/DemoMachine.sln'
    k.call('plc_write_object', project=P, kind='FUNCTION_BLOCK', name='FB_Motor', implementation=';',
           declaration='FUNCTION_BLOCK FB_Motor\nVAR_INPUT\n bStart : BOOL;\n nSetSpeed : INT;\nEND_VAR\nVAR_OUTPUT\n bRunning : BOOL;\nEND_VAR\n')
    k.call('plc_write_object', project=P, kind='PROGRAM', name='PRG_M', implementation='fbMotor();',
           declaration='PROGRAM PRG_M\nVAR\n bInFeedback AT %I* : BOOL;\n bOutFwd AT %Q* : BOOL;\n nOutSpeed AT %Q* : INT;\n bEnable : BOOL;\n fSet : LREAL;\n fbMotor : FB_Motor;\nEND_VAR\n')
    t = k.call('visu_types')
    k.ok({'Rectangle', 'Button', 'Lamp', 'Meter360', 'Frame'} <= set(t['types']), f'{len(t["types"])} element types listed')
    r = k.call('visu_generate', project=P, source='PRG_M', controls=['bEnable', 'fSet'], title='电机')
    name = r['visu']
    page = k.call('visu_read', project=P, name=name)
    used = json.dumps(page, ensure_ascii=False)
    k.ok('PRG_M.bOutFwd' in used and 'PRG_M.nOutSpeed' in used and bad(r) == 0, 'a page is generated from the variables of a program without errors')
    k.call('visu_generate', project=P, source='FB_Motor')
    r = k.call('visu_write', project=P, name='Visu_Main', elements=[
        {'type': 'Frame', 'x': 10, 'y': 10, 'width': 400, 'height': 200, 'visu': 'Visu_FB_Motor', 'params': {'fbMotor': 'PRG_M.fbMotor'}},
        {'type': 'Lamp', 'x': 430, 'y': 10, 'variable': 'PRG_M.bInFeedback'},
        {'type': 'Button', 'x': 430, 'y': 100, 'text': '启动', 'tap_variable': 'PRG_M.fbMotor.bStart'},
        {'type': 'Meter360', 'x': 430, 'y': 150, 'variable': 'PRG_M.nOutSpeed', 'scale_start': 0, 'scale_end': 3000}])
    k.ok(bad(r) == 0 and not any('刻度' in i['message'] for i in r['issues']), 'a page with a frame, lamp, button and gauge is written, tick marks fit the scale')
    info = k.call('plc_project_tree', project=P)
    rel = next(f for f in _files('Vis') if f.lower().endswith('visu_main.tcvis'))
    root = tcobj.tree(fs.load(rel)[0])
    k.ok(tcobj.local(root.tag) == 'TcPlcObject' and any(tcobj.local(e.tag) == 'Visu' for e in root), 'the page is a well-formed TcVIS file')
    pp = next(f for f in _files('Vis') if f.endswith('.plcproj'))
    txt = fs.load(pp)[0]
    k.ok(all(x in txt for x in ('.TcVIS', '.TcVMO', '.TcGTLO', 'VisuElems')), 'page, manager, text list and libraries are registered in the project')
    k.ok(visu.Page(fs.load(rel)[0]).render() == fs.load(rel)[0].replace('\r\n', '\n') or visu.Page(fs.load(rel)[0]).render() == fs.load(rel)[0], 'reading and writing a page again changes nothing')
    r = k.raw('visu_edit', project=P, name='Visu_Main', add=[{'type': 'Lamp', 'x': 500, 'y': 10, 'variable': 'PRG_M.nOutSpeed'}, {'type': 'Lamp', 'x': 560, 'y': 10, 'variable': 'PRG_M.bNone'}])
    chk = k.call('visu_check', project=P)
    k.ok(bad(chk) == 2, 'a lamp on an INT and a missing variable are both reported')
    ids = [e['id'] for e in k.call('visu_read', project=P, name='Visu_Main')['elements']]
    k.call('visu_edit', project=P, name='Visu_Main', remove=ids[-2:])
    k.ok(bad(k.call('visu_check', project=P)) == 0, 'removing them clears the errors')
    k.ok(k.err('visu_page', project=P, action='remove', name='Visu_FB_Motor')['code'] == 'IN_USE', 'a page used by a frame is not removed')
    k.call('visu_page', project=P, action='rename', name='Visu_FB_Motor', new_name='Visu_Motor')
    k.ok('Visu_Motor' in json.dumps(k.call('visu_read', project=P, name='Visu_Main')), 'renaming a page updates the frame that shows it')
    k.call('visu_manager', project=P, start_visu='Visu_Main')
    k.call('plc_textlist', project=P, action='write', name='Modes', languages=['English'], rows=[{'id': '0', 'text': '手动', 'translations': ['Manual']}, {'id': '1', 'text': '自动', 'translations': ['Auto']}])
    k.ok(len(k.call('plc_textlist', project=P, action='read', name='Modes')['rows']) == 2, 'text list with a translation')
    r = k.call('visu_preview', project=P)
    k.ok(bool(re.search(r'\.html$', str(r.get('file') or r.get('path') or ''))), 'offline preview page is written')
    k.ok(k.err('visu_write', project='DemoMachine/DemoMachine.sln', name='V', elements=[{'type': 'Label', 'x': 0, 'y': 0, 'text': 'x'}])['code'] == 'READ_ONLY', 'projects/ stays read-only')
    # through XAE (simulated)
    k.fresh(2)
    k.call('xae_open', solution=P)
    r = k.call('xae_visu_create', kind='visu', name='Visu_New')
    k.ok(r['evidence'] == 'MOCK' and any(p.endswith('^VISUs^Visu_New') for p in r['created']), 'XAE creates manager, folder and page (simulated worker, labelled MOCK)')
    r = k.call('xae_visu_create', kind='target_visu')
    k.ok('TF1800' in r['license'], 'TargetVisu client names the licence it needs')
    k.call('xae_close')
    return P


def _files(copy):
    base = fs.AREAS['workspace'] / copy
    return [fs.rel_of(p) for p in sorted(base.rglob('*')) if p.is_file()]


def topics(k, P):
    k.t.section('其他主题：轴、I/O、系统、安全、Scope、库、属性、事件类、图形代码')
    k.fresh(1)
    r = k.call('nc_read', file=P)
    k.ok('axes' in r and 'findings' in r, f'NC axes read ({r["axis_count"]})')
    r = k.call('io_read', file=P)
    k.ok('devices' in r and 'boxes' in r, f'I/O read ({r["box_count"]} boxes)')
    c.LEVEL = 1
    ts = next(f for f in _files('Vis') if f.endswith('.tsproj'))
    path = fs.resolve(ts)[1]
    text = path.read_text(encoding='utf-8-sig')
    nc = ('<Motion><NC><SafTask Priority="4" CycleTime="20000" AmsPort="501"><Name>NC-Task 1 SAF</Name></SafTask>'
          '<Axis Id="1" AxisType="1"><Name>Axis 1</Name><AxisPara VelocityMaximum="100" JogVelocityFast="200" AccelerationMaximum="10"/><Encoder EncType="4"/><Drive DrvType="6"/></Axis>'
          '<Axis Id="1" AxisType="1" Disabled="true"><Name>Axis 2</Name></Axis></NC></Motion>')
    io = ('<Io><Device Id="1" DevType="111"><Name>Device 9 (EtherCAT)</Name><Box Id="1" BoxType="9099"><Name>Term 1 (EK1100)</Name><EtherCAT VendorId="#x00000002" ProductCode="#x044c2c52" RevisionNo="#x00110000" Type="EK1100"/>'
          '<Box Id="2" BoxType="9099" Disabled="true"><Name>Term 2 (EL1008)</Name><EtherCAT VendorId="#x00000002" ProductCode="#x03f03052" Type="EL1008"><Pdo Name="Channel 1" Index="#x1a00" SyncMan="0"/></EtherCAT></Box></Box></Device></Io>')
    end = text.rindex('</Project>')
    path.write_text(text[:end] + nc + io + text[end:], encoding='utf-8')
    r = k.call('nc_read', file=ts)
    msg = ' '.join(f['message'] for f in r['findings'])
    k.ok(r['axis_count'] >= 2 and '重复' in msg and '禁用' in msg and 'AXIS_REF' in msg, 'duplicate axis id, disabled axis and missing PLC link are found')
    k.ok(not re.search(r'增益|kv', msg, re.I), 'axis findings never suggest gains')
    r = k.call('io_read', file=ts, box='Device 9 (EtherCAT)^Term 1 (EK1100)^Term 2')
    k.ok(r['boxes'][0]['type'] == 'EL1008' and r['boxes'][0]['disabled'] and r['boxes'][0]['path'].startswith('TIID^Device 9 (EtherCAT)^Term 1 (EK1100)^'), 'EtherCAT slave with its tree path and state')
    r = k.call('tc_event_class', file=ts, name='MachineEvents', events=[{'id': 1, 'name': 'DoorOpen', 'text': '门 {0} 打开', 'severity': 'Error'}])
    r = k.call('tc_event_class', file=ts, name='MachineEvents', events=[{'id': 2, 'name': 'Ready', 'text': '就绪 ]]> <x>', 'severity': 'Info'}])
    s = k.call('tc_system_read', file=ts)
    ev = next(e for e in s['event_classes'] if e['name'] == 'MachineEvents')
    k.ok([e['name'] for e in ev['events']] == ['DoorOpen', 'Ready'] and ev['events'][1]['text'] == '就绪 ]]> <x>', 'event class created, then extended, text kept literally')
    k.ok(k.call('safety_read', file=ts)['projects'] == [], 'project without TwinSAFE')
    base = path.parent / 'Safe'
    (base / 'G1').mkdir(parents=True)
    (base / 'Safe.splcproj').write_text('<Project xmlns="http://schemas.microsoft.com/developer/msbuild/2003"><ItemGroup><Compile Include="G1\\G1 %28A%29.sal"/></ItemGroup></Project>', encoding='utf-8')
    (base / 'G1' / 'G1 (A).sal').write_text('<safetyApplication Crc="123"><networks><n><Network networkName="Estop"><functionBlocks><networkHasFunctionBlocks><fBEstop instanceName="FBEstop1" functionName="safeEstop">'
                                             '<inPort name="EStopIn1" deactivate1="Break Contact (NC)"/><parameterPort name="Delay Time (ms)" timing="100"/></fBEstop></networkHasFunctionBlocks></functionBlocks></Network></n></networks></safetyApplication>', encoding='utf-8')
    r = k.call('safety_read', file=ts)['projects'][0]
    k.ok(r['groups'][0]['function_blocks'] == [{'name': 'FBEstop1', 'type': 'safeEstop', 'network': 'Estop', 'inputs': [{'name': 'EStopIn1', 'contact': ['Break Contact (NC)']}], 'parameters': {'Delay Time (ms)': 100}}], 'TwinSAFE group listed')
    k.ok(not [n for n, (m, f, g, l) in c.TOOLS.items() if 'safety' in n and n != 'safety_read'], 'there is no tool that changes TwinSAFE')
    r = k.call('scope_create', project=P, name='Motor', charts=[{'name': 'Speed', 'signals': [{'symbol': 'PRG_M.nOutSpeed'}, {'symbol': 'PRG_M.fSet'}]}, {'signals': [{'symbol': 'PRG_M.bOutFwd'}, {'symbol': 'PRG_M.nOutSpeed'}]}])
    back = k.call('scope_read', file=r['file'])
    k.ok([[s['symbol'] for s in ch['signals']] for ch in back['charts']] == [['PRG_M.nOutSpeed', 'PRG_M.fSet'], ['PRG_M.bOutFwd', 'PRG_M.nOutSpeed']]
         and [s['type'] for s in back['charts'][0]['signals']] == ['INT16', 'REAL64'] and back['record_s'] == 600, 'Scope project with two charts reads back')
    guids = re.findall(r'<Guid>([^<]+)</Guid>', fs.load(r['file'])[0])
    k.ok(len(guids) == len(set(guids)), 'every Scope object has its own id')
    e = k.err('scope_create', project=P, name='Bad', charts=[{'signals': [{'symbol': 'PRG_M.fbMotor'}, {'symbol': 'PRG_M.nope'}, {'symbol': 'PRG_M.bOutFwd'}]}])
    k.ok(e['code'] == 'CHECK_FAILED' and len(e['problems']) == 2 and not (fs.AREAS['workspace'] / 'Vis/Scope/Bad.tcscopex').exists(), 'unsuitable variables are refused before a file is written')
    k.call('plc_project_settings', project=P, title='Demo & Co', version='1.2.0.0', compiler_defines=['SIM', 'NCI'])
    r = k.call('plc_project_settings', project=P)['settings']
    k.ok(r['title'] == 'Demo & Co' and r['version'] == '1.2.0.0' and r['compiler_defines'] == ['SIM', 'NCI'], 'project properties written and read')
    k.ok(k.err('plc_project_settings', project='DemoMachine/DemoMachine.sln', title='x')['code'] == 'READ_ONLY', 'properties of originals stay untouched')
    r = k.call('plc_library_search', name='MC_GearIn')
    k.ok(r['items'][0]['name'] == 'MC_GearIn' and r['items'][0]['library'] == 'Tc2_MC2', 'library of a function block found, the usual one first')
    k.ok(k.call('plc_library_search', name='FB_DoesNotExist')['matched'] == 0, 'unknown block: no guess')
    k.ok(k.raw('io_catalog', search='EL3064').get('code', 'FILE_NOT_FOUND') == 'FILE_NOT_FOUND', 'device catalogue answers clearly without TwinCAT')
    ld = '''<?xml version="1.0" encoding="utf-8"?>
<TcPlcObject Version="1.1.0.1"><POU Name="P_Ld" Id="{11111111-1111-1111-1111-111111111111}"><Declaration><![CDATA[PROGRAM P_Ld]]></Declaration><Implementation><ST><![CDATA[;]]></ST></Implementation></POU></TcPlcObject>'''
    (fs.AREAS['workspace'] / 'Vis' / 'P_Ld.TcPOU').write_text(ld, encoding='utf-8')
    k.ok(k.call('plc_graphic_read', file='workspace/Vis/P_Ld.TcPOU')['graphical_parts'] == [], 'text code is not taken for a diagram')


def templates(k):
    k.t.section('代码模板：库、名称、语法和逻辑')
    k.fresh(1)
    lst = k.call('plc_snippet')['templates']
    k.ok(len(lst) == len(generate.SNIPPETS) >= 22, f'{len(lst)} templates listed')
    k.call('project_checkout', source='DemoMachine', name='Tpl')
    P = 'workspace/Tpl/DemoMachine.sln'
    have = json.dumps(k.call('plc_library', project=P, action='list'))
    for lib in sorted({x for t in lst for x in t['libraries'] if x != 'TcUnit' and x not in have}):
        k.call('plc_library', project=P, action='add', name=lib)
    for t in lst:
        if 'TcUnit' in t['libraries']:
            continue
        s = k.call('plc_snippet', kind=t['kind'])
        body = {'implementation': s['implementation']} if s['implementation'] else {}
        k.call('plc_write_object', project=P, kind=s['kind'], name=s['name'], declaration=s['declaration'], **body)
    from lib import autofix
    from tools.projects import find_plcproj
    errs = autofix.load(find_plcproj(P))[0].compile()
    k.ok(not errs, 'offline checker finds no error in any template' + (': ' + json.dumps(errs[:4], ensure_ascii=False) if errs else ''))
    p = stsim.Project()
    p.libs = {'TC2_STANDARD'}
    for kind in ('pid', 'analog_scale', 'step_sequence'):
        s = generate.snippet(kind)
        p.add(tcobj.build(s['kind'], s['name'], s['declaration'], s['implementation'])[1], s['name'])
    p.add(tcobj.build('PROGRAM', 'MAIN', 'PROGRAM MAIN\nVAR\n pid : FB_Pid;\n an : FB_AnalogScale;\n sq : FB_StepSequence;\n y : LREAL;\n sp : LREAL := 50;\n auto : BOOL := TRUE;\n raw : INT := 16384;\n go : BOOL;\n nxt : BOOL;\nEND_VAR\n',
          'pid(bAuto := auto, fSetpoint := sp, fActual := y, fKp := 1.0, fTn := 0.5, fManual := 30.0, fCycle := 0.01);\ny := y + (pid.fOut - y) * 0.02;\n'
          'an(nRaw := raw);\nsq(bStart := go, bStepDone := nxt, tStepTimeout := T#100MS);\n')[1], 'MAIN')
    return p


def logic(k, p):
    sim = stsim.Sim(p)
    m = lambda path: _get(sim, path)
    step = lambda n=1: [_scan(sim) for _ in range(n)]
    step(1500)
    k.ok(abs(m('y') - 50) < 0.5, f'PID settles on the setpoint in simulation ({m("y"):.2f})')
    sim.globals['MAIN'].v['SP'] = 500.0
    step(1000)
    k.ok(m('pid.bLimited') and m('pid.fOut') == 100.0, 'output stays within its limit')
    sim.globals['MAIN'].v['SP'] = 50.0
    step(200)
    k.ok(m('pid.fOut') < 100.0 and not m('pid.bLimited'), 'no wind-up after the limit')
    k.ok(abs(m('an.fValue') - 50.0) < 0.01 and not m('an.bRangeError'), 'analog value scaled')
    v = sim.globals['MAIN'].v
    v['GO'] = True
    step()
    k.ok(m('sq.nStep') == 1, 'sequence starts')
    v['NXT'] = True
    step(3)
    k.ok(m('sq.nStep') == 0 and m('sq.bDone'), 'sequence ends after its last step')
    v['GO'] = False
    v['NXT'] = False
    step()
    v['GO'] = True
    step(15)
    k.ok(m('sq.bError') and m('sq.nErrorStep') == 1, 'step timeout is reported with its step')


GSDML = """<?xml version="1.0"?><ISO15745Profile xmlns="http://www.profibus.com/GSDML/2003/11/DeviceProfile"><ProfileBody><DeviceIdentity VendorID="0x0120" DeviceID="0x0021"/>
<ApplicationProcess><DeviceAccessPointList><DeviceAccessPointItem ID="DAP1" ModuleIdentNumber="0x00000001" DNS_CompatibleName="ek" PhysicalSlots="0..64"><ModuleInfo><Name TextId="T1"/></ModuleInfo><UseableModules><ModuleItemRef ModuleItemTarget="M2"/></UseableModules></DeviceAccessPointItem>
<DeviceAccessPointItem ID="DAP3" ModuleIdentNumber="0x00000003" DNS_CompatibleName="ek3" PhysicalSlots="0..64"><ModuleInfo><Name TextId="T3"/></ModuleInfo></DeviceAccessPointItem></DeviceAccessPointList>
<ModuleList><ModuleItem ID="M1" ModuleIdentNumber="0x10"><ModuleInfo><Name TextId="TM1"/><OrderNumber Value="KL1"/></ModuleInfo></ModuleItem><ModuleItem ID="M2" ModuleIdentNumber="0x20"><ModuleInfo><Name TextId="TM2"/><OrderNumber Value="KL2"/></ModuleInfo></ModuleItem></ModuleList>
<ExternalTextList><PrimaryLanguage><Text TextId="T1" Value="Old head"/><Text TextId="T3" Value="New head"/><Text TextId="TM1" Value="1 byte in"/><Text TextId="TM2" Value="2 byte out"/></PrimaryLanguage></ExternalTextList></ApplicationProcess></ProfileBody></ISO15745Profile>"""


def parts(k):
    k.t.section('现场总线、C++、TcCOM、变体、Analytics、批量操作、库版本（XAE 为模拟）')
    from tools.automation import BRIDGE
    k.fresh()
    sln, _ = k.copy('Parts', 'DemoMachine')
    ws = fs.AREAS['workspace'] / 'Parts'
    k.call('xae_open', solution=sln)
    log = lambda: BRIDGE.call('fake_log')
    last = lambda op: [x for x in log()['log'] if x[0] == op][-1]
    steps = [{'op': 'add', 'parent': 'TIID', 'name': 'Dev', 'subtype': 111}, {'op': 'box', 'parent': 'TIID^Dev', 'name': 'T1', 'product': 'EK1100-0000-0017'}]
    steps += [{'op': 'box', 'parent': 'TIID^Dev^T1', 'name': f'DI{i}', 'product': 'EL1008-0000-0017'} for i in range(20)]
    steps += [{'op': 'link', 'a': f'TIPC^PLC1^In^MAIN.b{i}', 'b': f'TIID^Dev^T1^DI{i}^Channel 1^Input'} for i in range(20)]
    steps += [{'op': 'delete', 'path': 'TIID^Dev^None'}, {'op': 'set', 'path': 'TIRT^PlcTask', 'values': {'TaskDef/Priority': 7}}, {'op': 'disable', 'path': 'TIID^Dev^T1^DI3'}]
    r = k.call('xae_batch', steps=steps)
    k.ok(r['done'] == 44 and r['failed'] == 1 and r['results'][42]['code'] == 'OBJECT_NOT_FOUND' and r['links_not_read_back'] == [], '45 tree changes in one call: one failure is reported, the others are done, links are read back')
    k.ok(['TIID^Dev^T1^DI3', '', True] in log()['disabled'] and r['saved'], 'node disabled, project saved once')
    e = k.err('xae_batch', steps=[{'op': 'add', 'parent': 'TIID', 'name': 'X', 'subtype': 111}, {'op': 'link', 'a': 'x'}])
    k.ok(e['code'] == 'INVALID_ARGS' and 'X' not in str(k.call('xae_tree', path='TIID')), 'an incomplete step stops the whole call before anything is changed')
    e = k.err('xae_batch', steps=[{'op': 'add', 'parent': 'TIID', 'name': 'Y', 'subtype': 4711}])
    k.ok(e['code'] == 'BAD_NODE' and e['rolled_back'] and not any(not n['name'] for n in k.call('xae_tree', path='TIID')['children']), 'an empty node from a wrong type is thrown away')
    e = k.err('xae_add_item', parent='TIID', name='Y', subtype=4711)
    k.ok(e['code'] == 'BAD_NODE' and e['reloaded_without_saving'], 'the single tool does the same')
    codes = {k.err('xae_batch', steps=[{'op': 'delete', 'path': ' tisc^Safe'}])['code'], k.err('xae_delete_item', path='TISC^Safe')['code'], k.err('xae_rename_item', path='TISC^Safe', name='x')['code'],
             k.err('xae_set_item_xml', path='TISC^Safe', xml='<TreeItem/>')['code'], k.err('xae_link', a='TISC^Safe^In', b='TIID^x')['code'], k.err('xae_add_item', parent='TISC', name='x', subtype=0)['code']}
    k.ok(codes == {'SAFETY_READ_ONLY'}, 'TwinSAFE nodes cannot be changed through any general tool')

    r = k.call('fieldbus_add', kind='canopen_master', name='CAN')
    k.ok(last('create')[2:] == [87, ''] and '硬件' in r['notes'][0], 'CANopen master')
    r = k.call('fieldbus_add', kind='canopen_node', name='CAN Node', parent='TIID^CAN', address=5)
    k.ok(last('create')[1:3] == ['TIID^CAN^CAN Node', 5003] and r['address']['applied'] and r['address']['now'] == '5', 'CANopen node with its node id')
    k.ok(k.call('fieldbus_config', action='baudrate', path='TIID^CAN', kbit=250)['changes'][0]['now'] == '250 k' and k.err('fieldbus_config', action='baudrate', path='TIID^CAN', kbit=300)['code'] == 'INVALID_ARGS', 'CANopen baud rate')
    (ws / 'net.dbc').write_text('VERSION ""\nBO_ 100 M1: 8 A\n SG_ s : 0|8@1+ (1,0) [0|0] "" B\nBO_ 2566844672 M2: 8 A\n', encoding='latin-1')
    r = k.call('fieldbus_config', action='dbc_import', path='TIID^CAN', file='workspace/Parts/net.dbc', as_slaves=False)
    x = last('consume')[2]
    k.ok(r['messages_in_file'] == 2 and r['extended_in_file'] == 1 and r['new_nodes'] == ['Node 1'] and '<DeviceDef><CanOpenMaster><ImportDbcFile>' in x and '<CommunicateWithSlavesFromDbcFile>false<' in x, 'DBC file imported')
    k.ok(k.call('fieldbus_config', action='resources', path='TIID^CAN')['resources'] == 1 and k.call('fieldbus_config', action='claim', path='TIID^CAN')['claimed'] == 1, 'hardware counted and claimed')
    (ws / 'dev.xml').write_text(GSDML, encoding='utf-8')
    r = k.call('fieldbus_catalog', file='workspace/Parts/dev.xml', access_point='0x00000001')
    k.ok([m['position'] for m in r['modules']] == [2] and r['access_points'][1]['name'] == 'New head', 'GSDML: access points and the modules that fit')
    k.call('fieldbus_add', kind='profinet_controller', name='PN')
    r = k.call('fieldbus_add', kind='profinet_box', name='St1', parent='TIID^PN', file='workspace/Parts/dev.xml', module_ident='0x3', box_flags=['name_from_pab', 'get_stationname'])
    k.ok(last('create')[2] == 9121 and last('create')[3].endswith('dev.xml#0x00000003#1028'), 'PROFINET station from its GSDML file')
    k.ok(k.err('fieldbus_add', kind='profinet_box', name='S', parent='TIID^PN', file='workspace/Parts/dev.xml', module_ident='0x9')['code'] == 'OBJECT_NOT_FOUND', 'unknown access point is refused with the possible ones')
    k.call('fieldbus_add', kind='module', name='Slot 1', parent='TIID^PN^St1', position=2)
    k.ok(last('create')[2] == 2, 'PROFINET module by its position')
    k.call('fieldbus_add', kind='profibus_master', name='PB')
    k.ok(k.call('fieldbus_add', kind='profibus_bk3120', name='B1', parent='TIID^PB', address=44)['address']['now'] == '44', 'PROFIBUS station address')
    k.call('fieldbus_add', kind='eap', name='EAP')
    k.call('fieldbus_add', kind='eap_publisher', name='Pub', parent='TIID^EAP')
    k.call('fieldbus_add', kind='variable', name='nValue', parent='TIID^EAP^Pub', data_type='INT')
    k.ok(last('create')[2:] == [0, 'INT'], 'network variable')

    r = k.call('tc_module', action='add', name='Obj1', module='8F5FDCFF-EE4B-4EE5-80B1-25EB23BD1B45')
    k.ok(last('create')[2:] == [0, '{8F5FDCFF-EE4B-4EE5-80B1-25EB23BD1B45}'] and k.call('tc_module', action='list')['modules'][0]['object_id'] == '0x01010010', 'TcCOM object by class id')
    r = k.call('tc_module', action='symbols', path=r['path'])
    k.ok(r['parameters'] == 1 and r['data_areas'] == 1 and 'CreateSymbol="true"' in last('consume')[2] and 'CreateSymbols="true"' in last('consume')[2], 'ADS symbols of a module')
    k.call('xae_add_item', parent='TIRT', name='Fast', subtype=1)
    k.ok(k.call('tc_module', action='task', path='TIRC^TcCOM Objects^Obj1', task='Fast')['task_object_id'] == '0x02010030' and log()['context'][-1][2] == 0x02010030, 'module bound to a task')

    k.call('tc_variant', action='define', variants=['Small', 'Large'], groups=[{'name': 'All', 'members': ['Small', 'Large']}])
    r = k.call('tc_variant', action='define', variants=['Test'])
    k.ok(r['variants'] == ['Small', 'Large', 'Test'] and r['groups'][0]['members'] == ['Small', 'Large'], 'variants are added, earlier ones stay')
    k.call('tc_variant', action='select', variant='Small')
    r = k.call('tc_variant', action='disable', variant='Large', path='TIID^Dev^T1')
    k.ok(['TIID^Dev^T1', 'Large', True] in log()['disabled'] and r['current'] == 'Small' and k.call('tc_variant', action='get')['current'] == 'Small', 'node disabled in one variant, the selected variant stays')
    k.ok(k.err('tc_variant', action='select', variant='Nope')['code'] == 'OBJECT_NOT_FOUND', 'unknown variant')

    k.call('tc_analytics', action='add', name='Log1')
    k.call('tc_analytics', action='add', kind='stream', name='S1')
    k.call('tc_analytics', action='delete', name='S1')
    k.ok(k.call('tc_analytics', action='list')['items'] == ['Log1'], 'Analytics logger and stream')
    r = k.call('plc_library_lock', action='set', name='Tc2_Standard', version='3.3.3.0')
    k.ok(r['changed'] == ['Tc2_Standard'] and k.err('plc_library_lock', action='set', name='Tc2_Standard', version='9.9.9.9')['code'] == 'OBJECT_NOT_FOUND', 'library version fixed; a version that is not installed is refused')
    k.ok(all(x['resolved'] for x in k.call('plc_library_lock', action='freeze')['references']), 'all placeholders frozen')

    k.call('cpp_project', action='create', name='Drv')
    k.call('cpp_project', action='add_module', project='Drv', name='Mod')
    k.call('cpp_project', action='codegen', project='Drv')
    k.ok('<CppProjectDef><Methods><StartTmcCodeGenerator>' in last('consume')[2] and k.call('cpp_project', action='build', project='Drv')['verdict'] == 'SUCCESS' and last('build_project')[2] == 'Release|TwinCAT RT (x64)', 'C++ project: create, module, generator, build')
    d = ws / 'DemoMachine' / 'Drv'
    d.mkdir()
    empty = '<Project><ItemDefinitionGroup><PostBuildEvent><Command></Command></PostBuildEvent></ItemDefinitionGroup></Project>'
    (d / 'Drv.vcxproj').write_text(empty, encoding='utf-8')
    k.ok(k.call('cpp_project', action='build', project='Drv')['success'], 'an empty build event is no obstacle')
    (d / 'Drv.vcxproj').write_text(empty.replace('<Command>', '<Command>copy a b'), encoding='utf-8')
    k.ok(k.err('cpp_project', action='build', project='Drv')['code'] == 'CUSTOM_BUILD_EVENT' and k.err('xae_build')['code'] == 'CUSTOM_BUILD_EVENT', 'C++ projects that run commands are not built')
    k.fresh(1)
    k.ok(k.raw('fieldbus_add', kind='eap', name='E')['_isError'] and 'kinds' in k.call('fieldbus_catalog'), 'level 1 sees the catalogue only')


def _scan(sim):
    sim.scan(['MAIN'], 10)


def _get(sim, path):
    o = sim.globals['MAIN']
    for x in path.upper().split('.'):
        o = o.v[x]
    return o


def run(t, s):
    k = Kit(t, s)
    P = visualization(k)
    topics(k, P)
    logic(k, templates(k))
    parts(k)
