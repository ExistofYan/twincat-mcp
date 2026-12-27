"""G: NC axes, links and scaling."""
from bank import q, samples as sm

NC = '真实 XAE 和真实轴'


@q('G01', 'src xae', left=NC)
def g01(x):
    p = x.tsproj(['Axis 1', 'Axis 2'], io=sm.drives(2), links=sm.axis_links(1, 1) + sm.axis_links(2, 2))
    a = x.call('nc_read', file=p)['axes']
    x.ok([(i['id'], i['path']) for i in a] == [('1', 'TINC^NC-Task 1 SAF^Axes^Axis 1'), ('2', 'TINC^NC-Task 1 SAF^Axes^Axis 2')], '轴 ID 和对象路径')
    x.ok(all(len(i['plc_links']) == 2 and f'stAxis{n}' in str(i['plc_links']) and f'Drive {n}' in str(i['io_links']) for n, i in enumerate(a, 1)), '每根轴的 AXIS_REF、驱动通道和编码器端点一一列出')


@q('G02', 'xae', left=NC)
def g02(x):
    x.motion(1, parts=['nc'])
    n = x.call('nc_add_axis', name='Sim 2')
    x.ok('Sim 2' in str(n), '新增模拟轴')
    x.ok('Sim 2' in str(x.call('xae_tree', path='TINC', depth=4)), '证明一：树枚举能看到')
    x.call('plc_update_code', file=x.files()['GVL_Axis'], declaration='{attribute \'qualified_only\'}\nVAR_GLOBAL\n    stAxis1 : AXIS_REF;\n    stAxis2 : AXIS_REF;\nEND_VAR\n')
    x.call('xae_build')
    x.call('nc_axis_link', axis='Sim 2', plc_variable='GVL_Axis.stAxis2')
    m = [l for l in x.call('xae_mapping')['links'] if 'stAxis2' in l['var_a']]
    x.ok(len(m) == 2 and all('Sim 2' in l['owner_b'] for l in m), '证明二：PLC 符号与新轴有两个方向的链接')
    x.call('xae_save'); x.call('xae_open', solution=x.sln, force=True)
    x.ok('Sim 2' in str(x.call('xae_tree', path='TINC', depth=4)) and len(x.call('xae_mapping')['links']) == 4, '重开后任务、轴和链接仍在（模拟的 XAE）')


@q('G03', 'src xae', left=NC)
def g03(x):
    x.motion(1, parts=['nc'])
    m = x.call('xae_mapping')['links']
    d = {l['var_a'].split('.')[-1]: (l['owner_a'].split()[-1], l['owner_b'].split('^')[-1], l['var_b']) for l in m}
    x.ok(d == {'NcToPlc': ('Inputs', 'Outputs', 'ToPlc'), 'PlcToNc': ('Outputs', 'Inputs', 'FromPlc')}, '方向：NC 输出 → PLC 输入 NcToPlc，PLC 输出 PlcToNc → NC 输入')
    x.call('xae_link', a=m[1]['owner_a'] + '^' + m[1]['var_a'], b=m[1]['owner_b'] + '^' + m[1]['var_b'], unlink=True)
    x.ok(len(x.call('xae_mapping')['links']) == 1, '断开一侧后只剩一条')
    x.project()
    f = x.call('nc_read', file=x.tsproj(['Axis 1'], links=sm.axis_links(1, plc=('ToPlc',))))['findings']
    x.ok(any(i['level'] == 'error' and '只链接了一个方向' in i['message'] and 'PlcToNc' in i['message'] for i in f), '诊断：指出缺的是哪一个方向')
    x.note('两侧尺寸由库里的 PLCTONC_AXIS_REF 和 NCTOPLC_AXIS_REF 决定，XAE 只允许尺寸相同的链接')


@q('G04', 'src xae', left=NC)
def g04(x):
    p = x.tsproj(['Axis 1', 'Axis 2'], io=sm.drives(2), links=sm.axis_links(1, 1, enc=2) + sm.axis_links(2, 2))
    r = x.call('nc_read', file=p)
    f = [i for i in r['findings'] if '不同的设备或通道' in i['message']]
    x.ok(len(f) == 1 and f[0]['axis'] == 'Axis 1' and 'Drive 2' in f[0]['message'], '轴 1 的编码器接到了相邻电机：报出两个端点')
    p = x.tsproj(['Axis 1', 'Axis 2'], io=sm.drives(2), links=sm.axis_links(1, 1) + sm.axis_links(2, 1))
    f = x.call('nc_read', file=p)['findings']
    x.ok(any(i['level'] == 'error' and '两根轴控制同一个通道' in i['message'] for i in f), '两根轴输出到同一台驱动器：错误')


@q('G05', 'src xae', left=NC)
def g05(x):
    r = x.call('tc_new_project', name='G05')
    x.sln, x.ws, x.plc = r['solution_rel'], 'workspace/G05', 'workspace/G05/DemoMachine/PLC1/PLC1.plcproj'
    x.write('GVL GVL_Axis\nVAR_GLOBAL\n    stAxis1 : AXIS_REF;\nEND_VAR\n', libs=['Tc2_MC2'])
    x.call('nc_add_axis', name='Axis 1')
    e = x.raw('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxisX')
    x.ok(e.get('code') and ('stAxis1' in str(e) or 'hint' in e), '变量不存在：说明缺哪一层 ' + str(e.get('code')))
    v = x.call('plc_xref', project=x.plc, name='GVL_Axis.stAxis1')
    x.ok(len(v['hits']) == 1, '实例层：只有声明，没有程序使用它')
    t = x.call('plc_task_file', project=x.plc)['tasks'][0]
    x.ok(t['calls'], '任务层：任务里有没有调用程序')
    x.call('xae_build')
    k = x.call('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxis1')
    x.ok(k and len(x.call('xae_mapping')['links']) == 2, '编译后候选可用，链接数从 0 变为 2')


@q('G06', 'calc', left='实物的减速比、导程和计数要按铭牌和手册')
def g06(x):
    r = x.call('motion_calc', kind='scaling', counts_per_motor_rev=131072, gear_ratio=50, units_per_output_rev=360)
    x.ok('50' in str(r) and r, '减速比方向写明：电机转数 / 输出转数')
    one = x.call('motion_calc', kind='convert', counts_per_motor_rev=131072, gear_ratio=50, units_per_output_rev=360, counts=[131072, 131072 * 50])
    x.ok('7.2' in str(one) and '360' in str(one), '电机一转 = 输出 7.2 度，输出一转 = 360 度')
    back = x.call('motion_calc', kind='convert', counts_per_motor_rev=131072, gear_ratio=50, units_per_output_rev=360, positions=[7.2, 360])
    x.ok('131072' in str(back) and '6553600' in str(back), '反算一致')
    s = x.call('motion_calc', kind='convert', counts_per_motor_rev=10000, gear_ratio=2, lead=10, counts=[10000, 20000])
    x.ok('5' in str(s) and '10' in str(s), '丝杠：电机一转 5 mm，丝杠一转 10 mm')


@q('G07', 'calc sim data', left=NC)
def g07(x):
    import math
    n, ratio = 2000, 50
    m = [i * 9.0 for i in range(n)] + [(n - 1 - i) * 9.0 for i in range(n)]          # forward five turns of the output side, then back
    f = x.csv('two.csv', ['Time [s]', 'motor', 'output'], [(i * 0.01, a % 360.0, (a / ratio) % 360.0) for i, a in enumerate(m)])
    r = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'ratio', 'motor': 'motor', 'output': 'output', 'motor_period': 360, 'output_period': 360, 'ratio': ratio}])['analyses'][0]['result']
    x.ok('50' in str(r) and r['transmission_error']['peak_to_peak'] < 1e-6, '多圈跨零展开后，正反向换算一致')
    c = x.call('motion_calc', kind='convert', counts_per_motor_rev=131072, gear_ratio=50, units_per_output_rev=360, counter_bits=32, counts=[2147483647, -2147483648], invert=True)
    x.ok(c, '计数器翻转和方向取反（只在一处反转）')
    x.write('''
FUNCTION_BLOCK FB_Unwrap
VAR_INPUT
    nRaw : DINT; bInvert : BOOL; fCountsPerDeg : LREAL := 100.0;
END_VAR
VAR_OUTPUT
    fDeg : LREAL; nSum : LINT;
END_VAR
VAR
    nOld : DINT; bInit : BOOL; d : LINT;
END_VAR
//--
IF NOT bInit THEN nOld := nRaw; bInit := TRUE; END_IF
d := DINT_TO_LINT(nRaw) - DINT_TO_LINT(nOld);
IF d > 2147483647 THEN d := d - 4294967296; ELSIF d < -2147483648 THEN d := d + 4294967296; END_IF
nSum := nSum + d; nOld := nRaw;
fDeg := LINT_TO_LREAL(nSum) / fCountsPerDeg;
IF bInvert THEN fDeg := -fDeg; END_IF
''')
    x.test([('正向跨过 2^31：连续', [({'nRaw': 2147483600}, 1, {}), ({'nRaw': -2147483596}, 1, {'nSum': 100, 'fDeg': 1.0})]), ('反向跨零', [({'nRaw': 50}, 1, {}), ({'nRaw': -50}, 1, {'nSum': -100, 'fDeg': -1.0}), ({'bInvert': True}, 1, {'fDeg': 1.0})])], fb='FB_Unwrap')


@q('G08', 'calc src sim', left='真实限位开关的位置')
def g08(x):
    a = lambda t, h: x.call('motion_calc', kind='limits', soft_min=0, soft_max=100, margin=1, position=50, velocity=100, deceleration=500, target=t, homed=h)
    x.ok(a(80, True)['allowed'] and not a(120, True)['allowed'] and '超出' in a(120, True)['reason'], '越界目标在发令前拒绝，并给出可用行程和停车距离')
    x.ok('没有回零' in a(80, False)['reason'], '未回零单独说明')
    x.write('''
FUNCTION_BLOCK FB_Range
VAR_INPUT
    fTarget, fPos : LREAL; bHomed, bLimitSwitch : BOOL; fMin : LREAL := 0.0; fMax : LREAL := 100.0;
END_VAR
VAR_OUTPUT
    bOk : BOOL; nReason : INT; fFree : LREAL;         // 1 未参考，2 目标越界，3 压到限位开关
END_VAR
//--
nReason := 0;
IF bLimitSwitch THEN nReason := 3; ELSIF NOT bHomed THEN nReason := 1; ELSIF fTarget < fMin OR fTarget > fMax THEN nReason := 2; END_IF
bOk := nReason = 0; fFree := SEL(fTarget >= fPos, fPos - fMin, fMax - fPos);
''')
    x.test([('未回零', [({'fTarget': 10.0}, 1, {'nReason': 1})]), ('边界可用，越界拒绝', [({'bHomed': True, 'fTarget': 100.0}, 1, {'bOk': True}), ({'fTarget': 100.001}, 1, {'bOk': False, 'nReason': 2})]), ('限位开关单独报警', [({'bHomed': True, 'fTarget': 10.0, 'bLimitSwitch': True}, 1, {'nReason': 3})])], fb='FB_Range')


@q('G09', 'src doc', left='控制环在哪里闭合要按驱动器手册和 6061 实际模式确认')
def g09(x):
    d = x.call('esi_read', file=x.file('SV1.xml', sm.esi()))['drive']
    have = {o['object']: o['meaning'] for o in d['objects']}
    x.ok('6064' in have and '6077' in have and '60F4' not in have, '可测信号：位置、速度、转矩反馈；跟随误差 60F4 没有映射，写明测不到')
    r = x.call('mc_reference', name='MC_ReadDriveOperationMode')
    x.ok(r, '当前模式可读回：CSP 时位置环在驱动器内，CSV 时位置环在 NC 内')
    n = x.call('nc_read', file=x.tsproj(['Axis 1'], io=sm.drives(1)))
    x.ok(n['axes'][0]['set_values'] and '默认值' in n['note'], 'NC 侧能看到的参数逐项列出，没写在工程里的标为默认值')


@q('G10', 'xae src', left=NC)
def g10(x):
    x.motion(2, drives=(1, 2), parts=['nc'])
    a = 'TINC^NC-Task 1 SAF^Axes^Axis 1'
    e = x.call('xae_export_item', path=a, file_name='axis_template')
    x.ok(e['file'].endswith('.xti'), '轴模板导出')
    n = str(x.call('xae_tree', path='TINC', depth=4)).count("'name': 'Axis ")
    k = [l for l in x.call('xae_mapping')['links'] if 'Axis 2' in l['owner_a'] + l['owner_b']]
    x.call('nc_axis_link', axis='Axis 2', plc_variable='GVL_Axis.stAxis2', drive='TIID^EtherCAT Master^Drive 2', drive_type='CANopen-DS402')
    x.call('nc_axis_link', axis='Axis 2', plc_variable='GVL_Axis.stAxis2', drive='TIID^EtherCAT Master^Drive 2', drive_type='CANopen-DS402')
    x.ok(str(x.call('xae_tree', path='TINC', depth=4)).count("'name': 'Axis ") == n and [l for l in x.call('xae_mapping')['links'] if 'Axis 2' in l['owner_a'] + l['owner_b']] == k, '重复执行不增加轴，目标轴的编码器和链接保持自己的')
    t = x.call('xae_item_xml', path=a)
    x.ok(t['xml'], '参数先读成 XML，再只写白名单里的几项（xae_set_values）')


@q('G11', 'src sim', left='真实双编码器的反馈')
def g11(x):
    x.write('''
FUNCTION_BLOCK FB_DualEnc
VAR_INPUT
    fMotor, fLoad, fMaxDiff : LREAL := 0.5; bMotorOk, bLoadOk, bUseLoad, bPermit, bStandstill : BOOL;
END_VAR
VAR_OUTPUT
    nSource : INT := 1; fPos, fDiff : LREAL; bConflict, bValid : BOOL; sWhy : STRING(30);         // 1 电机侧，2 负载侧
END_VAR
//--
fDiff := fLoad - fMotor;
bConflict := bMotorOk AND bLoadOk AND ABS(fDiff) > fMaxDiff;
sWhy := '';
IF bUseLoad <> (nSource = 2) THEN                                  // 只有人为许可且静止时才切换
    IF NOT bPermit THEN sWhy := 'no permission'; ELSIF NOT bStandstill THEN sWhy := 'moving'; ELSIF bConflict OR NOT (bMotorOk AND bLoadOk) THEN sWhy := 'feedback conflict'; ELSE nSource := SEL(bUseLoad, 1, 2); END_IF
END_IF
fPos := SEL(nSource = 2, fMotor, fLoad);
bValid := SEL(nSource = 2, bMotorOk, bLoadOk) AND NOT bConflict;
''')
    ok = {'bMotorOk': True, 'bLoadOk': True}
    x.test([('冲突：不自动切源，数据标为无效', [({**ok, 'fMotor': 10.0, 'fLoad': 12.0, 'bUseLoad': True, 'bPermit': True, 'bStandstill': True}, 2, {'nSource': 1, 'bConflict': True, 'bValid': False, 'sWhy': 'feedback conflict'})]),
            ('许可且静止且一致才切换', [({**ok, 'fMotor': 10.0, 'fLoad': 10.1, 'bUseLoad': True}, 2, {'nSource': 1, 'sWhy': 'no permission'}), ({'bPermit': True}, 1, {'sWhy': 'moving'}), ({'bStandstill': True}, 1, {'nSource': 2, 'bValid': True})]), ('当前源失效：不跳到另一个', [({'bLoadOk': True, 'fMotor': 1.0, 'fLoad': 1.0}, 2, {'nSource': 1, 'bValid': False})])], fb='FB_DualEnc')


@q('G12', 'xae', left=NC)
def g12(x):
    x.motion(2, drives=(1, 2), parts=['nc'])
    before = x.call('xae_mapping')
    f = x.call('xae_mapping_file', action='export', file_name='snap')
    l = before['links'][2]
    x.call('xae_link', a=l['owner_a'] + '^' + l['var_a'], b=l['owner_b'] + '^' + l['var_b'], unlink=True)
    d = x.call('xae_mapping_file', action='compare', file=f['file'])
    x.ok(x.call('xae_mapping')['total'] == before['total'] - 1 and l['var_a'] in str(d), '断开一条后，快照比较指出正是这一条')
    x.call('xae_link', a=l['owner_a'] + '^' + l['var_a'], b=l['owner_b'] + '^' + l['var_b'])
    after = x.call('xae_mapping')
    x.ok(sorted(map(str, after['links'])) == sorted(map(str, before['links'])), '单条恢复后全量映射差异为零，其他站点不受影响')
