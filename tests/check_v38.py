"""Selftest part 10: what version 3.8 repaired after the first runs on a real TwinCAT (XAE with Tc2_MC2 3.3.75.0): task written in three
places, library references, installed libraries, project files as text, members of library types, reload question, output panes.
XAE, the library folder and the desktop are simulated here; nothing in this file was run on a real XAE."""
import re, shutil
from pathlib import Path
import common as c
from lib import fs, mc2, plclibs, plcproj, tasksync, winobs, xae_bridge
from tools import automation, libtypes
from tools.automation import BRIDGE
from check_v3 import Kit


def tasks(k):
    k.t.section('v3.8 任务周期三处一致')
    k.fresh(3)
    k.call('project_checkout', source='DemoMachine', name='V38')
    sln, ts = 'workspace/V38/DemoMachine.sln', 'workspace/V38/DemoMachine/DemoMachine.tsproj'
    r = k.call('plc_task_file', project=sln)
    k.ok(r.get('system_matches') is True, 'the sample agrees in all places')
    r = k.call('plc_task_file', project=sln, cycle_ms=2)
    text = fs.load(ts)[0]
    k.ok(r['system']['synced'] and r['system']['context'] and 'CycleTime="20000"' in text and '<CycleTime>2000000</CycleTime>' in text, 'system task (100 ns) and PLC context (ns) follow the .TcTTO (µs)')
    k.call('xae_open', solution=sln)
    k.ok(k.call('xae_build')['verdict'] == 'SUCCESS', 'the compiler finds the system task')
    p = fs.resolve(ts)[1]
    p.write_text(text.replace('CycleTime="20000"', 'CycleTime="100000"'), encoding='utf-8')
    off = k.call('plc_task_file', project=sln)['system_differs']
    k.ok(off[0]['plc']['cycle_ms'] == 2 and off[0]['system']['cycle_ms'] == 10, 'the state reported from the real machine (2 ms and 10 ms) is named')
    r = k.call('xae_build', clean=True)
    k.ok(r['verdict'] == 'FAILED' and r['task_differs'] and 'plc_task_file' in r['next'], 'a refused compilation says how to repair it')
    r = k.call('plc_task_file', project=sln, cycle_ms=2)
    k.ok(r['system']['files'] == [ts] and k.call('xae_build')['verdict'] == 'SUCCESS', 'the same call again repairs the system task')
    r = k.call('plc_task_file', project=sln, priority=15)
    text = fs.load(ts)[0]
    k.ok('Priority="15"' in text and '<Priority>15</Priority>' in text and 'Prio="15"' in text and k.call('xae_build')['verdict'] == 'SUCCESS', 'priority in all places, also in the list of programs')
    k.ok(k.err('plc_task_file', project=sln, cycle_ms=2)['code'] == 'NO_CHANGES', 'nothing to do is said')


def libraries(k, base):
    k.t.section('v3.8 库：移除、已安装、版本')
    k.fresh(3)
    sln = 'workspace/V38/DemoMachine.sln'
    pp = 'workspace/V38/DemoMachine/PLC1/PLC1.plcproj'
    text, _, info = fs.load(pp, meta=True)
    ref = '    <LibraryReference Include="VisuSymbols,3.5.10.0,System">\r\n      <Namespace>VisuSymbols</Namespace>\r\n    </LibraryReference>\r\n'
    at = text.index('    <PlaceholderReference')
    fs.save(pp, text[:at] + ref + text[at:], info)
    plclibs.ROOTS = None if base is None else [str(base)]
    r = k.call('plc_library', project=pp, action='list')
    k.ok('VisuSymbols,3.5.10.0,System' in r['not_installed'] and not any('Tc2_Standard' in x for x in r['not_installed']), 'the reference that kept the project from loading is found')
    k.ok(any('VisuSymbols' in i['message'] and i['level'] == 'error' for i in k.call('visu_check', project=pp)['issues']), 'visu_check names it too')
    k.call('plc_library', project=pp, action='remove', name='VisuSymbols,3.5.10.0,System')
    k.ok(fs.load(pp)[0] == text, 'removed by its full name, nothing else changed')
    fs.save(pp, text[:at] + ref + text[at:], info)
    k.call('plc_library', project=pp, action='remove', name='VisuSymbols')
    k.ok(fs.load(pp)[0] == text and k.err('plc_library', project=pp, action='remove', name='Nope')['candidates'], 'removed by its short name; a wrong name lists the references')
    two = text[:at] + ref + ref.replace('3.5.10.0', '3.5.13.0') + text[at:]
    fs.save(pp, two, info)
    k.ok(k.err('plc_library', project=pp, action='remove', name='VisuSymbols')['code'] == 'AMBIGUOUS', 'two versions: asks which')
    k.call('plc_library', project=pp, action='remove', name='VisuSymbols', version='3.5.10.0')
    k.ok('3.5.13.0' in fs.load(pp)[0] and '3.5.10.0,System' not in fs.load(pp)[0], 'version tells them apart')
    fs.save(pp, text, info)

    r = k.call('plc_libraries_installed', filter='mc2')
    k.ok(r['libraries'] == [{'name': 'Tc2_MC2', 'version': '3.3.75.0', 'vendor': 'Beckhoff Automation GmbH'}] and r['source'] == '库文件夹' and k.n('launches') == 0, 'installed libraries without XAE and without an open project')
    r = k.call('plc_library_search', name='FB_SocketConnect')
    k.ok(r['on_this_pc']['Tc2_TcpIp'] == {'state': 'not_installed'}, 'not installed')
    r = k.call('plc_library_search', library='Tc2_MC2', name='MC_NoSuchThing')
    k.ok(r['on_this_pc']['Tc2_MC2'] == {'state': 'installed', 'versions': ['3.3.75.0'], 'indexed': False} and '不表示不存在' in r['next'], 'installed but not indexed is a different answer')
    new, added, absent = plcproj.add_visu_libs(text, plclibs.installed())
    k.ok('VisuSymbols' not in new and 'VisuElems, 3.5.13.30 (System)' in new and absent == ['VisuNativeControl'] and 'System_VisuElems' in added, 'visualization libraries: the installed version, and none that is missing')
    plclibs.ROOTS = []
    k.ok('VisuSymbols' not in plcproj.add_visu_libs(text)[0] and 'on_this_pc' not in k.call('plc_library', project=pp, action='list')['libraries'][0], 'unknown repository: no guess')
    plclibs.ROOTS = [str(base)]
    return sln, pp


def files(k, pp):
    k.t.section('v3.8 工程文件原文')
    d = pp.rsplit('/', 1)[0]
    r = k.call('project_file', file=d + '/PlcTask.TcTTO')
    k.ok('<CycleTime>2000</CycleTime>' in r['text'] and k.call('plc_read', file=d + '/PlcTask.TcTTO')['text'] == r['text'], 'a task file is read, by plc_read too')
    k.ok(k.call('project_file', file=pp, action='find', find='tc2_standard')['match_count'] >= 1, 'find')
    old = fs.load(pp)[0]
    e = [{'old': '</ItemGroup>', 'new': '</ItemGroup>'}]
    k.ok(k.err('project_file', file=pp, action='replace', edits=e)['code'] in ('AMBIGUOUS', 'OBJECT_NOT_FOUND', 'NO_CHANGES'), 'an unclear place is refused')
    name = re.search(r'<Name>[^<]*</Name>', old)[0]
    k.ok(k.call('project_file', file=pp, action='replace', edits=[{'old': name, 'new': '<Name>PLCX</Name>'}], dry_run=True)['diff'].count('PLCX') == 1 and fs.load(pp)[0] == old, 'dry_run writes nothing')
    for new, code, title in (('<Name>PLC1<Name>', 'CHECK_FAILED', 'broken XML'), ('<Name>PLC1</Name><Target Name="x"><Exec Command="calc"/></Target>', 'NOT_ALLOWED', 'a command that would run at build time'),
                             ('<Name>TwinSAFE</Name>', 'SAFETY_READ_ONLY', 'TwinSAFE')):
        k.ok(k.err('project_file', file=pp, action='replace', edits=[{'old': name, 'new': new}])['code'] == code and fs.load(pp)[0] == old, 'refused: ' + title)
    r = k.call('project_file', file=pp, action='replace', edits=[{'old': name, 'new': '<Name>PLCX</Name>'}])
    k.ok('<Name>PLCX</Name>' in fs.load(pp)[0] and c.DIRTY.get(pp) == 'structure', 'written, XAE will reload')
    k.call('workspace_undo', workspace='workspace/V38')
    k.ok(fs.load(pp)[0] == old, 'undone')
    k.ok(k.err('project_file', file='projects/DemoMachine/DemoMachine.sln', action='replace', edits=[{'old': 'x', 'new': 'y'}])['code'] == 'READ_ONLY', 'the original is not written')


def types(k):
    k.t.section('v3.8 本机库的真实成员')
    k.fresh(3)
    k.t.ANSWER['yes'] = True
    sln = 'workspace/V38/DemoMachine.sln'
    k.call('xae_open', solution=sln)
    BRIDGE.call('fake_setup', {'absent': [['ST_AxisParameterSet', 'fOldName'], ['ST_NotThere', '']]})
    r = k.call('plc_library_types', library='Tc2_MC2', types=['ST_AxisParameterSet', 'ST_NotThere'], members=['fCtrlPosKp', 'fOldName'])
    a, b = r['types']
    k.ok(a['confirmed'] == ['fCtrlPosKp'] and a['missing'] == ['fOldName'] and b['exists'] is False and r['source'] == 'compiler' and r['evidence'] == 'MOCK', 'the compiler answers which members exist')
    k.ok(c.STATE['solution'] == sln and k.n('builds') == 2, 'two compilations; the project that was open is open again')
    tmc = fs.AREAS['workspace'] / 'V38/DemoMachine/PLC1/PLC1.tmc'
    tmc.write_text('<?xml version="1.0"?><TcModuleClass><DataTypes><DataType><Name Namespace="Tc2_MC2">ST_AxisParameterSet</Name><BitSize>64</BitSize><SubItem><Name>fCtrlPosKp</Name><Type>LREAL</Type>'
                   '<BitSize>64</BitSize><BitOffs>0</BitOffs></SubItem></DataType></DataTypes></TcModuleClass>', encoding='utf-8')
    r = k.call('plc_library_types', library='Tc2_MC2', types=['ST_AxisParameterSet'], members=['fEncScaleFactor'])
    k.ok(r['source'] == 'tmc' and r['types'][0]['members'] == [{'name': 'fCtrlPosKp', 'type': 'LREAL', 'bits': 64}] and r['types'][0]['missing'] == ['fEncScaleFactor'] and k.n('builds') == 2, 'a .tmc that TwinCAT wrote answers without compiling')
    tmc.unlink()
    k.ok(k.err('plc_library_types', library='Tc3_Nope', types=['X'])['code'] == 'NOT_INSTALLED', 'a library that is not installed')
    de = [{'level': 'error', 'text': "'fEncScaleFactor' ist keine Komponente von 'ST_AXISPARAMETERSET'"}, {'level': 'error', 'text': "“fB”不是“ST_AXISPARAMETERSET”的组件"}]
    k.ok(libtypes.judge(de, ['ST_AxisParameterSet'], {'ST_AXISPARAMETERSET': ['fEncScaleFactor', 'fB', 'fOk']})[1] == {'ST_AXISPARAMETERSET': {'fEncScaleFactor', 'fB'}}, 'the language of XAE does not matter')


def templates(k):
    k.t.section('v3.8 模板不再使用随版本变化的成员')
    text = (mc2.DATA / 'motion.st').read_text(encoding='utf-8')
    k.ok(not any(re.search(p, text) for p, _, _ in mc2.DOUBTFUL), 'the four compiler errors: none of these members is left in the template')
    k.fresh(3)
    r = k.call('motion_project', name='V38m', axes=[{}])
    pp = r['project'] if r['project'].endswith('.plcproj') else 'workspace/V38m/DemoMachine/PLC1/PLC1.plcproj'
    k.ok(r['result'] == 'DONE' and k.call('plc_task_file', project=r['project'])['system_matches'], 'a new motion project: 2 ms in all places before the compiler sees it')
    nc = 'workspace/V38m/DemoMachine/PLC1/POUs/Motion/NC/PRG_Nc.TcPOU'
    good = k.call('plc_read', file=nc)['implementation']
    k.call('plc_update_code', file=nc, implementation=good + '\nIF GVL_Axis.stAxis1.NcToPlc.OpModeDWord.OpModeSimulationAxis THEN ; END_IF\n')
    r = k.call('mc_check', project=pp)
    k.ok(r['result'] == 'FAIL' and any('DWORD' in i['message'] for i in r['issues']), 'mc_check finds the member access on a DWORD ' + str([r['issues'][:3], pp])[:600])
    k.call('plc_update_code', file=nc, implementation=good)
    k.ok('verify' in k.call('mc_reference', name='ST_AxisParameterSet'), 'the reference says that the installed version decides')
    # A project of 3.7: with the four errors in it
    fb = 'workspace/V38m/DemoMachine/PLC1/POUs/Motion/NC/FB_NcAxisControl.TcPOU'
    k.call('plc_update_code', file=fb, implementation=k.call('plc_read', file=fb, part='file')['text'] and '// 3.7\n;')
    ts = 'workspace/V38m/DemoMachine/DemoMachine.tsproj'
    p = fs.resolve(ts)[1]
    p.write_text(fs.load(ts)[0].replace('CycleTime="20000"', 'CycleTime="100000"'), encoding='utf-8')
    k.restart_service()
    r = k.call('motion_project', project='workspace/V38m/V38m.sln', axes=[{}], cycle_ms=2, overwrite=True)
    k.ok(r['result'] == 'DONE' and 'CycleTime="20000"' in fs.load(ts)[0], 'overwrite=true repairs a project made by 3.7')
    r = k.call('visu_write', project=pp, name='V38_Page', elements=[{'type': 'TextField', 'x': 10, 'y': 10, 'text': 'A'}, {'type': 'button', 'x': 10, 'y': 60, 'text': 'B'}])
    k.ok(r, 'element types in any upper and lower case')


ASK = {'title': 'TcXaeShell', 'text': ['The project “PLC1” has been modified outside the environment. Do you want to reload it?'], 'buttons': ['&Yes', 'Yes to &All', '&No']}


def dialogs(k):
    k.t.section('v3.8 重新加载询问与输出')
    d = lambda t, b: {'title': 'T', 'text': [t], 'buttons': [{'text': x, 'enabled': True} for x in b]}
    pick = lambda t, b: (winobs.reload_button(d(t, b)) or {}).get('text')
    k.ok(pick(ASK['text'][0], ASK['buttons']) == 'Yes to &All' and pick('文件 A.plcproj 已在源编辑器外部被修改。是否重新加载？', ['是(&Y)', '否(&N)']) == '是(&Y)' and
         pick('Die Datei wurde außerhalb geändert. Neu laden?', ['Ja', 'Nein']) == 'Ja', 'the question is known in English, Chinese and German')
    k.ok(not any(pick(t, ['Yes', 'No']) for t in ('Modified outside the editor. Reload it and lose the changes made here?', 'Activate configuration and reload?', 'Save changes?', '文件在外部被修改，重新加载会丢失未保存的更改')),
         'never when edits would be lost, and no other question')
    k.fresh(3)
    sln = 'workspace/V38/DemoMachine.sln'
    k.desk.add(801, str(fs.resolve(sln)[1]))                 # an XAE the user opened
    k.call('xae_open', solution=sln)
    k.desk.change(801, state='dialog', dialog=ASK)
    r = k.call('xae_dialog')
    k.ok([b['press_allowed'] for b in r['dialogs'][0]['buttons']] == [False, True, False], 'only the button that loads the files again')
    k.ok(k.call('xae_dialog', action='press', button='Yes to All')['closed'], 'pressed in the XAE of the user, because nothing is lost')
    k.desk.change(801, state='dialog', dialog=ASK)
    k.ok(not automation._watch('status') and k.desk.rows()[0]['state'] == 'dialog', 'without a change of our own the question waits for the user')
    k.call('plc_task_file', project=sln, cycle_ms=4)
    k.ok(automation._watch('open') and k.desk.rows()[0]['pressed'] == 'Yes to &All' and automation.ANSWERED, 'after our own change it is answered while XAE works')
    k.desk.change(801, state='visible', dialog=None)

    r = k.call('xae_output')
    k.ok([p['name'] for p in r['panes']] == ['TwinCAT', 'Build'] and k.err('xae_output', pane='x')['candidates'], 'every pane of the output window')
    t = ('------ Build started: Project: PLC1 ------\nC:\\ws\\PLC1\\POUs\\MAIN.TcPOU(12,3): error : C0046: Identifier \'x\' not defined\nerror: No Task below System->Tasks exists with Priority 20 and CycleTime 2ms\n'
         'C0032: Cannot convert\nwarning C0373: w\nCompile complete -- 3 errors, 1 warnings\n========== Build: 0 succeeded, 1 failed, 0 up-to-date, 0 skipped ==========\n')
    got = automation.output_items(t)
    k.ok([i['level'] for i in got] == ['error', 'error', 'error', 'warning'] and got[0]['line'] == 12 and got[0]['file'].endswith('MAIN.TcPOU') and got[0]['text'].startswith('C0046'), 'errors are read from the output when the list is empty')
    r = {'counts': {'error': 0}, 'items': [], 'output': t, 'list_readable': False}
    k.ok(automation.add_output_errors(r)['counts']['error'] == 3 and r['errors_from'] == 'output' and automation.verdict(r)[0] == 'FAILED', 'an unreadable list never looks like zero errors')
    k.ok(xae_bridge.WATCH is automation._watch, 'watching is on')


def run(t, s):
    k = Kit(t, s)
    base = c.output_dir() / 'v38_tc'
    for v, n, ver in (('Beckhoff Automation GmbH', 'Tc2_MC2', '3.3.75.0'), ('Beckhoff Automation GmbH', 'Tc2_Standard', '3.3.3.0'), ('System', 'VisuElems', '3.5.13.30'), ('System', 'VisuElems', '3.5.13.4'), ('System', 'VisuElemMeter', '3.5.13.0'),
                      ('System', 'VisuElemsSpecialControls', '3.5.13.0'), ('System', 'VisuElemsWinControls', '3.5.13.20'), ('System', 'VisuElemTextEditor', '3.5.13.0'), ('System', 'visuinputs', '3.5.13.0')):
        (base / 'Components/Plc/Managed Libraries' / v / n / ver).mkdir(parents=True, exist_ok=True)
    try:
        tasks(k)
        _, pp = libraries(k, base)
        files(k, pp)
        types(k)
        plclibs.ROOTS = []
        templates(k)
        dialogs(k)
    finally:
        plclibs.ROOTS = None
        shutil.rmtree(base, ignore_errors=True)
