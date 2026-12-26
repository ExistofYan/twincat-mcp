"""Selftest part 8: what version 3.6 added - motion control: the MC blocks and their pins, templates, pages, Scope charts, axis links.
The axis is the simplified model behind st_test and XAE is simulated: nothing here was compiled by TwinCAT."""
import json
from pathlib import Path
from lib import fs, mc2, stsim
from check_v3 import Kit


def reference(k):
    k.t.section('v3.6 MC 指令速查')
    r = k.call('mc_reference')
    names = [b['name'] for g in r['groups'] for b in g['blocks']]
    k.ok(sorted(names) == sorted(u.obj for u in mc2.blocks()) and len(names) == len(set(names)), f'every known instruction is listed once ({len(names)})')
    r = k.call('mc_reference', name='mc_moveabsolute')
    k.ok([p['name'] for p in r['inputs']] == ['Execute', 'Position', 'Velocity', 'Acceleration', 'Deceleration', 'Jerk', 'BufferMode', 'Options'] and [p['name'] for p in r['in_out']] == ['Axis'] and
         [p['name'] for p in r['outputs']] == ['Done', 'Busy', 'Active', 'CommandAborted', 'Error', 'ErrorID'], 'pins of MC_MoveAbsolute')
    r = k.call('mc_reference', name='E_DriveOperationMode')['values']
    k.ok((r['DriveOperationMode_Torque'], r['DriveOperationMode_Velo1'], r['DriveOperationMode_Pos1']) == (1, 2, 4), 'drive modes')
    k.ok(k.call('mc_reference', name='MC_Power')['inputs'][3]['default'] == '100.0' and 'MC_Direction' in k.call('mc_reference', name='MC_MoveVelocity')['enums'], 'defaults and enumerations')
    k.ok(k.err('mc_reference', name='MC_Nope')['code'] == 'NOT_FOUND' and 'ReadStatus()' in k.call('mc_reference', name='AXIS_REF')['actions'], 'unknown name; AXIS_REF')
    bad = [u.label for u in mc2.units().values() if u.skip or u.syntax]
    k.ok(not bad, 'all declarations can be read')


def pins(k):
    k.t.section('v3.6 MC 引脚检查')
    ws = k.call('project_checkout', source='projects/DemoMachine', name='v36p')['workspace']
    pp = ws + '/DemoMachine/PLC1/PLC1.plcproj'
    k.ok(k.call('mc_check', project=pp)['uses_library'] is False, 'a project without Tc2_MC2')
    k.call('plc_library', project=pp, action='add', name='Tc2_MC2')

    def errors(var, code):
        k.call('plc_write_object', project=pp, kind='PROGRAM', name='PRG_T', overwrite=True, declaration=f'PROGRAM PRG_T\nVAR\n    a : AXIS_REF;\n    x : LREAL;\n    b : BOOL;\n    {var}\nEND_VAR\n', implementation=code)
        r = k.call('mc_check', project=pp)
        return [i['message'] for i in r['issues'] if i['level'] == 'error'], [i['message'] for i in r['issues'] if i['level'] == 'warning'], r
    e, _, _ = errors('f : MC_MoveAbsolute;', 'f(Axis := a, Execute := TRUE, Positon := 1.0);')
    k.ok(len(e) == 1 and 'Positon' in e[0], 'misspelt input')
    e, _, _ = errors('f : MC_MoveAbsolute;', 'f(Execute := TRUE);')
    k.ok(len(e) == 1 and "'Axis'" in e[0], 'forgotten axis')
    e, _, _ = errors('f : MC_Power;', 'f(Axis := a); b := f.Done;')
    k.ok(len(e) == 1 and 'Done' in e[0], 'output that the block does not have')
    e, _, _ = errors('f : MC_Jog;', 'f(Axis := a, Mode := E_JogMode.MC_JOGMODE_CONTINUOUS);')
    k.ok(len(e) == 1, 'enumeration member that does not exist')
    e, w, r = errors('f : MC_MoveVelocity; g : MC_Halt;', 'a.ReadStatus();\nf(Axis := a, Direction := MC_Positive_Direction, BufferMode := MC_Aborting);\nx := a.NcToPlc.ActPos; b := a.Status.SomethingNew;')
    k.ok(not e and len(w) == 1 and 'g（MC_Halt）' in w[0] and r['used'] == ['MC_MoveVelocity'] and r['axes'] == ['PRG_T.a'], 'correct code gives no error; a block that is never called is named')
    e, w, _ = errors('f : MC_TorqueControl;', 'f(Axis := a);')
    k.ok(len(w) == 2, 'status never refreshed; torque mode never confirmed')
    k.ok(k.call('plc_overview', project=pp) and not any('MC_' in str(o) for o in k.call('plc_project_tree', project=pp)['counts']), 'library blocks are not listed as project objects')


def template(k):
    k.t.section('v3.6 电机控制模板')
    ws = k.call('project_checkout', source='projects/DemoMachine', name='v36m')['workspace']
    pp = ws + '/DemoMachine/PLC1/PLC1.plcproj'
    r = k.call('motion_template', project=pp, axes=2, dry_run=True)
    k.ok(r['dry_run'] and 'Tc2_MC2' in r['libraries_added'] and k.call('mc_check', project=pp)['uses_library'] is False, 'dry_run writes nothing')
    k.ok(k.err('motion_template', project=pp, parts=['couple', 'nc'], axes=1)['code'] == 'INVALID_ARGS' and k.err('motion_template', project=pp, parts=['visu'])['code'] == 'INVALID_ARGS', 'parts that need each other')
    r = k.call('motion_template', project=pp, axes=2)
    k.ok(not r['visu_problems'] and not r['note'] and r['called_from'] == 'MAIN', f'{len(r["objects"])} objects, {len(r["visus"])} pages, {len(r["files"])} files')
    m = k.call('mc_check', project=pp)
    k.ok(m['result'] == 'PASS' and not m['issues'] and m['used_count'] >= 40, f'{m["used_count"]} MC instructions used, no complaint')
    v = k.call('visu_check', project=pp)
    k.ok(not [i for i in v['issues'] if i['level'] == 'error'], 'pages: all variables exist and fit')
    if [i for i in v['issues']]:
        print('   ', v['issues'][:5])
    for f in ('motion_nc', 'motion_servo'):
        t = k.call('st_test', project=pp, test=f'{ws}/tests/{f}.json')
        k.ok(t['result'] == 'PASS', f'st_test {f}: {t.get("summary")} ' + str([c for c in t['cases'] if c['result'] != 'PASS'])[:600])
    s = k.call('scope_read', file=ws + '/Scope/Scope_Axis1.tcscopex')
    k.ok([x['symbol'] for x in s['charts'][0]['signals']] == ['GVL_Motion.stState1.fSetPos', 'GVL_Motion.stState1.fActPos'], 'Scope: set and actual position in one YT chart')
    k.ok(k.err('motion_template', project=pp, axes=2)['code'] == 'OBJECT_EXISTS', 'existing objects are not replaced')
    main = k.call('plc_read', file=ws + '/DemoMachine/PLC1/POUs/MAIN.TcPOU')['implementation']
    k.call('motion_template', project=pp, axes=2, overwrite=True)
    k.ok(k.call('plc_read', file=ws + '/DemoMachine/PLC1/POUs/MAIN.TcPOU')['implementation'] == main and main.count('PRG_Motion') == 1, 'overwrite: MAIN calls it only once')

    ws = k.call('project_checkout', source='projects/DemoMachine', name='v36one')['workspace']
    pp = ws + '/DemoMachine/PLC1/PLC1.plcproj'
    r = k.call('motion_template', project=pp, parts=['servo', 'scope', 'test'], call_from='')
    k.ok('Tc2_MC2' not in r['libraries_added'] and r['axes'] == 0 and k.call('mc_check', project=pp)['uses_library'] is False, 'CiA402 only: no NC, no library')
    k.ok(k.call('st_test', project=pp, test=ws + '/tests/motion_servo.json')['result'] == 'PASS', 'and its test passes')
    ws = k.call('project_checkout', source='projects/DemoMachine', name='v36bad')['workspace']
    pp = ws + '/DemoMachine/PLC1/PLC1.plcproj'
    k.call('plc_write_object', project=pp, kind='STRUCT', name='ST_McCmd', declaration='TYPE ST_McCmd :\nSTRUCT\n    x : BOOL;\nEND_STRUCT\nEND_TYPE\n')
    k.ok('ST_McCmd' in k.err('motion_template', project=pp)['error'], 'a name that is taken stops everything')


def axis(k):
    k.t.section('v3.6 NC 轴绑定')
    k.fresh(3)
    k.t.ANSWER['yes'] = True
    ws = k.call('project_checkout', source='projects/DemoMachine', name='v36x')['workspace']
    k.call('motion_template', project=ws + '/DemoMachine/PLC1/PLC1.plcproj', parts=['nc'])
    k.call('xae_open', solution=ws + '/DemoMachine.sln')
    k.ok(k.err('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxis1')['code'] == 'OBJECT_NOT_FOUND', 'no axis yet')
    a = k.call('nc_add_axis', name='Axis 1')['axis_path']
    e = k.err('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxis1')
    k.ok(e['code'] == 'OBJECT_NOT_FOUND' and k.call('xae_mapping')['total'] == 0, 'PLC not compiled: told so, nothing linked')
    k.call('xae_build')
    r = k.call('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxis1')
    k.ok(r['result'] == 'LINKED' and r['plc_linked'] and {(x['a'], x['b']) for x in r['plc_links']} == {
        ('TIPC^PLC1^PLC1 Instance^PlcTask Inputs^GVL_Axis.stAxis1.NcToPlc', a + '^Outputs^ToPlc'), ('TIPC^PLC1^PLC1 Instance^PlcTask Outputs^GVL_Axis.stAxis1.PlcToNc', a + '^Inputs^FromPlc')}, 'both directions linked and read back')
    k.ok(k.call('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxis1')['plc_linked'] and k.call('xae_mapping')['total'] == 2, 'again: no second link')
    k.call('nc_add_axis', name='Axis 2')
    k.ok(k.err('nc_axis_link', axis='Axis 2', plc_variable='GVL_Axis.stAxis1')['code'] == 'IN_USE' and k.call('xae_mapping')['total'] == 2, 'a variable that belongs to another axis stays there')
    k.ok(k.err('nc_axis_link', axis='Axis 1', drive='TIID^Nope^Drive')['code'] == 'OBJECT_NOT_FOUND', 'a drive that does not exist')
    k.call('io_add', kind='ethercat_master', name='EC')
    k.call('io_add', kind='box', name='Drive 1', parent='TIID^EC', product='EL7211-0010')
    r = k.call('nc_axis_link', axis='Axis 1', drive='TIID^EC^Drive 1', drive_type='CANopen-DS402')
    k.ok(r['result'] == 'LINKED' and r['drive_links_added'] == 3 and '<PathName>TIID^EC^Drive 1</PathName>' in r['sent_xml'] and '<AxisIoType>CANopen-DS402</AxisIoType>' in r['sent_xml'], 'drive linked, links read back')
    r = k.call('nc_axis_link', axis='Axis 1')
    k.ok(r['linked'] == {'plc': True, 'drive': True}, 'only looking')
    k.call('io_add', kind='box', name='Drive 2', parent='TIID^EC', product='EL7211-0010')
    k.ok(k.call('nc_axis_link', axis='Axis 2', drive='TIID^EC^Drive 2')['drive_linked'], 'second drive')
    k.call('io_add', kind='box', name='Term 9', parent='TIID^EC', product='EL1008')
    r = k.call('nc_axis_link', axis='Axis 2', drive='TIID^EC^Term 9')
    k.ok(r['result'] == 'PARTIAL' and r['not_linked'] == ['驱动器'], 'XAE took the setting but made no link: reported, not hidden')


def run(t, s):
    k = Kit(t, s)
    k.fresh(1)
    reference(k)
    pins(k)
    template(k)
    axis(k)
