"""Module J: CSP, CSV and CST. The drive is the simulated one of the template (FB_ServoSim)."""
import math
from bank import q
from bank import samples as sm

C, S, P = 'GVL_Motion.stServoCmd.', 'GVL_Motion.stServoState.', 'GVL_Motion.stServoPar.'
SIM, OUT = 'fbSim.', 'fbServo.stOut.'
STUCK = {'stuck': {SIM + 'nModeDelay': -30000}}          # the drive never confirms the mode
DRIVE = '真实驱动器的切换时间、限速行为和故障码'


def drive(x, extra=''):
    x.motion(0, parts=['servo'])
    if extra:
        x.write(extra)


def on(mode='Csp', n=60):
    return [({C + 'bMode' + mode: True}, 2, {}), ({C + 'bMode' + mode: False, C + 'bEnable': True}, n, {S + 'bOperational': True, S + 'bModeOk': True})]


def go(x, cases, **kw):
    return x.test(cases, program='PRG_Drive', cycle_ms=2, **kw)


@q('J01', 'data doc', left='固件的实际行为', block='实际驱动器的型号、固件版本和手册', nxt='把实际 ESI 文件放进工作区再读一次，并对照手册')
def j01(x):
    a = x.call('esi_read', file=x.file('SV1.xml', sm.esi()))['drive']
    b = x.call('esi_read', file=x.file('SV2.xml', sm.esi(velocity=False)))['drive']
    x.ok(all(a['modes'][m]['pdo_ready'] for m in ('CSP', 'CSV', 'CST')) and a['mode_switch']['request_6060_in_pdo'] and a['mode_switch']['display_6061_in_pdo'], '三种模式的 PDO 是否齐全、能否动态切换、能否读回，都从 ESI 得出')
    x.ok(a['modes']['CST']['speed_limit_mapped'] is False and a['modes']['CSP']['declared_in_6502'] is None, '限速没有映射、0x6502 没有声明：标明没有证据')
    x.ok(not b['modes']['CSV']['pdo_ready'] and '60FF' in b['modes']['CSV']['missing_in_pdo'][0], '缺少目标速度的型号：CSV 判为不可用并指出缺哪个对象')
    m = x.call('mc_reference', name='MC_WriteDriveOperationMode')
    x.ok('0x6060' in m['note'], 'NC 侧切换模式的指令和条件可查')


@q('J02', 'src sim xae', left='真实工程的链接', block='', nxt='对真实工程运行 io_read，确认没有多个写入者')
def j02(x):
    x.motion(1, drives=(1,), parts=['nc', 'servo'])
    m = x.call('xae_mapping')
    x.ok(not m.get('problems') and any('Drive' in str(l) for l in m['links']), '架构一：驱动器过程数据只由 NC 写')
    p = x.plc = None
    x.project(name='Q_J02b')
    rows = sm.axis_links(1, 1) + [('TIPC^PLC1^PLC1 Instance', 'PlcTask Outputs^GVL_Servo.nTargetPos', 'TIID^Master^Drive 1', 'Ch1 Outputs^Target position')]
    f = x.tsproj(['Axis 1'], sm.drives(1), rows)
    e = [i for i in x.call('io_read', file=f)['findings'] if i['level'] == 'error']
    x.ok(len(e) == 1 and 'Target position' in e[0]['item'] and 'TINC' in e[0]['message'] and 'TIPC' in e[0]['message'], '反例：0x607A 同时由 NC 和 PLC 写，指出字段和两个写入者')
    rows = sm.axis_links(1, plc=('ToPlc', 'FromPlc')) + [('TIPC^PLC1^PLC1 Instance', 'PlcTask Outputs^GVL_Servo.' + v, 'TIID^Master^Drive 1', 'Ch1 Outputs^' + d) for v, d in (('nTargetPos', 'Target position'), ('nControlWord', 'Controlword'), ('nMode', 'Modes of operation'))]
    f = x.tsproj(['Axis 1'], sm.drives(1), rows)
    x.ok(not [i for i in x.call('io_read', file=f)['findings'] if i['level'] == 'error'], '架构二：过程数据只由 PLC 主站写，没有冲突')


@q('J03', 'calc src sim', left='厂商自定义位', nxt='按实际手册补充 bit 4 到 15 的含义')
def j03(x):
    seq = [(0x06, 0x0231), (0x07, 0x0233), (0x0F, 0x0237), (0x0F, 0x0218), (0x80, 0x0250)]
    r = x.call('code_lookup', items=[y for a, b in seq for y in ({'code': hex(a), 'kind': 'controlword'}, {'code': hex(b), 'kind': 'statusword', 'mode': 8})] + [{'code': '8', 'kind': 'mode'}, {'code': '10', 'kind': 'mode'}])['items']
    st = [i['state'] for i in r if 'state' in i]
    x.ok(st == ['Ready to switch on', 'Switched on', 'Operation enabled', 'Fault', 'Switch on disabled'], '控制字、状态字逐步解码：' + ' → '.join(st))
    x.ok('CSP' in r[-2]['mode'] and 'CST' in r[-1]['mode'], '请求模式和实际模式分开解码')
    drive(x)
    go(x, [('使能过程中四个量各自独立', [({}, 5, {}), ({C + 'bModeCsv': True}, 1, {OUT + 'nMode': 9, 'stIn.nModeDisplay': 8}), ({C + 'bModeCsv': False, C + 'bEnable': True}, 60, {OUT + 'nControlWord': 0x0F, 'stIn.nStatusWord': 0x0237, OUT + 'nMode': 9, 'stIn.nModeDisplay': 9})])],
       record=[OUT + 'nControlWord', 'stIn.nStatusWord', OUT + 'nMode', 'stIn.nModeDisplay'])
    ev = x.call('signal_analyze', file=x.last['recorded']['file'], simulated=True, analyses=[{'type': 'events', 'columns': [OUT + 'nControlWord', 'stIn.nStatusWord', OUT + 'nMode', 'stIn.nModeDisplay']}])['analyses'][0]['result']['events']
    x.ok(len({e['signal'] for e in ev}) == 4, '控制字、状态字、请求模式、实际模式四栏都有变化时刻')


@q('J04', 'src sim data calc', left=DRIVE)
def j04(x):
    drive(x)
    r = go(x, [('CSP 定位 90 度', on() + [({P + 'fPosition': 90.0, C + 'bMoveAbs': True}, 400, {S + 'bInPosition': True, S + 'fActPos': 90.0}, {'tolerance': 0.2})]),
               ('驱动器跟不上：跟随误差超限切断', on() + [({P + 'fMaxLag': 1.0, P + 'fPosition': 360.0, C + 'bMoveAbs': True, 'GVL_Motion.fSimLoad': 250.0}, 200, {S + 'bTrip': True, 'fbServo.eTrip': 2})])],
           record=[S + 'fSetPos', S + 'fActPos', OUT + 'nTargetPos', 'stIn.nActPosition'])
    a = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, report=True, analyses=[{'type': 'tracking', 'cmd': S + 'fSetPos', 'fb': S + 'fActPos'}, {'type': 'tracking', 'cmd': OUT + 'nTargetPos', 'fb': 'stIn.nActPosition'}])['analyses']
    e, raw = a[0]['result']['max_abs'], a[1]['result']['max_abs']
    x.ok(0 < e < 30, f'跟随误差最大 {e:.3f} 度；原始值 0x607A 和 0x6064 相差 {raw:.0f} 计数')
    k = x.call('motion_calc', kind='convert', counts_per_motor_rev=131072, gear_ratio=1, counts=[int(raw)])
    x.ok(k, '计数和角度的换算依据：131072 计数对应 360 度')


@q('J05', 'src sim data', left=DRIVE)
def j05(x):
    drive(x)
    r = go(x, [('正转、换向、退出', on('Csv') + [({P + 'fTargetVelo': 180.0, C + 'bRunVelo': True}, 150, {S + 'fActVelo': 180.0, 'stIn.nModeDisplay': 9}, {'tolerance': 5}), ({P + 'fTargetVelo': -180.0}, 250, {S + 'fActVelo': -180.0}, {'tolerance': 5}),
                                        ({C + 'bHalt': True}, 200, {S + 'bMoving': False, C + 'bRunVelo': False}), ({C + 'bHalt': False, C + 'bEnable': False}, 60, {S + 'bOperational': False})]),
               ('反馈没有确认 CSV：不给速度', [({C + 'bModeCsv': True}, 2, {}, STUCK), ({C + 'bModeCsv': False, C + 'bEnable': True}, 60, {}, STUCK), ({C + 'bRunVelo': True}, 100, {S + 'bModeOk': False, OUT + 'nTargetVelo': 0}, STUCK)])],
           record=[S + 'fSetVelo', S + 'fActVelo', OUT + 'nTargetVelo', 'stIn.nActVelocity'])
    a = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, report=True, analyses=[{'type': 'tracking', 'cmd': S + 'fSetVelo', 'fb': S + 'fActVelo'}])['analyses'][0]['result']
    x.ok(a['max_abs'] < 60, f'0x60FF 和 0x606C 的斜坡跟随，误差最大 {a["max_abs"]:.1f} 度/秒')


@q('J06', 'src sim calc', left=DRIVE, block='电机额定转矩和转矩常数', nxt='从电机铭牌或 0x6076 取额定转矩')
def j06(x):
    drive(x)
    go(x, [('3% 转矩：斜坡、反馈和速度', on('Cst') + [({P + 'fTargetTorque': 3.0, P + 'fTorqueRamp': 20.0, C + 'bRunTorque': True}, 40, {OUT + 'nTargetTorque': 16}, {'tolerance': 2}), ({}, 60, {OUT + 'nTargetTorque': 30, 'stIn.nActTorque': 30, S + 'fActTorque': 3.0}, {'tolerance': 1})]),
           ('接近软限位：自动转到 CSV 减速', on('Cst') + [({P + 'fSoftMax': 40.0, P + 'fTargetTorque': 30.0, P + 'fTorqueRamp': 200.0, C + 'bRunTorque': True}, 800, {OUT + 'nMode': 9, S + 'bMoving': False})])])
    r = x.call('motion_calc', kind='torque', raw=30)
    x.ok(r['motor_torque'] is None and r['percent_of_rated'] == 3 and 'N·m' in r['problem'], '没有额定转矩时只给百分比，不写成 N·m')
    r = x.call('motion_calc', kind='torque', raw=30, rated_torque=1.27, gear_ratio=100, efficiency=0.7)
    x.ok(abs(r['motor_torque'] - 0.0381) < 1e-9 and r['output_torque'] < r['output_torque_without_loss'], '有额定转矩、减速比和效率时，电机侧和输出侧分开')


@q('J07', 'src sim data', left=DRIVE)
def j07(x):
    drive(x)
    m = {'Csp': 8, 'Csv': 9, 'Cst': 10}
    cases = []
    for a in m:
        for b in m:
            if a != b:
                cases.append((f'{a.upper()} 到 {b.upper()}：正常', on(a) + [({C + 'bMode' + b: True}, 1, {S + 'bSwitching': True}), ({C + 'bMode' + b: False}, 60, {'stIn.nModeDisplay': m[b], S + 'bModeOk': True, S + 'bSwitching': False, OUT + 'nTargetTorque': 0})]))
                cases.append((f'{a.upper()} 到 {b.upper()}：不确认，超时切断', on(a) + [({C + 'bMode' + b: True}, 1, {}, STUCK), ({C + 'bMode' + b: False}, 1200, {'fbServo.eTrip': 5, S + 'bOperational': False, C + 'bEnable': False}, STUCK)]))
    go(x, cases, title='六条路径的正常和超时')
    go(x, [('运行中切换：先减速到 0，再切', on('Csv') + [({C + 'bRunVelo': True}, 150, {}), ({C + 'bModeCst': True}, 2, {OUT + 'nMode': 9}), ({C + 'bModeCst': False}, 300, {OUT + 'nMode': 10, 'stIn.nModeDisplay': 10, S + 'bMoving': False})]),
           ('切换中途驱动器报警：切断，不继续切', on('Csp') + [({C + 'bModeCst': True}, 1, {}), ({C + 'bModeCst': False, 'GVL_Motion.bSimFault': True}, 5, {'fbServo.eTrip': 1, S + 'bTrip': True}), ({}, 100, {S + 'bOperational': False})])], title='拒绝和中途失败')
    x.write("""
PROGRAM PRG_Lost
VAR
    fb : FB_ServoCia402; sim : FB_ServoSim; bCom : BOOL := TRUE;
END_VAR
//--
sim(stOut := fb.stOut, fCycle := 0.002, fLoad := 0.0, bFault := FALSE);
fb(fCycle := 0.002, bComOk := bCom, stIn := sim.stIn, stCmd := GVL_Motion.stServoCmd, stPar := GVL_Motion.stServoPar, stState := GVL_Motion.stServoState);
""")
    x.test([('切换中途失联：按通信故障切断，恢复后不自动启动', [({C + 'bEnable': True}, 60, {S + 'bOperational': True}), ({C + 'bModeCst': True}, 1, {}), ({'bCom': False}, 1, {'fb.eTrip': 4}), ({'bCom': True, C + 'bModeCst': False}, 300, {'fb.eTrip': 4, S + 'bOperational': False}),
                                               ({C + 'bReset': True}, 100, {'fb.eTrip': 0, S + 'bOperational': False})])], program='PRG_Lost', cycle_ms=2)


GATE = """
TYPE E_CstBlock : (Ready, LimitNotMapped, LimitOrder, NotSupported, ModeUnknown); END_TYPE

FUNCTION_BLOCK FB_CstGate       // 三个条件都满足才允许输出转矩
VAR_INPUT
    bLimitMapped   : BOOL;      // 限速输入在 PDO 中或已写入并读回
    bLimitSupported : BOOL;     // 驱动器手册说明支持
    fLimitLow, fLimitHigh : LREAL;
    nModeActual    : SINT;
    bRequest       : BOOL;
    fTorque        : LREAL;
END_VAR
VAR_OUTPUT
    eBlock         : E_CstBlock;
    bAllow         : BOOL;
    fTorqueOut     : LREAL;
    sMissing       : STRING(60);
END_VAR
//--
IF NOT bLimitSupported THEN eBlock := E_CstBlock.NotSupported; sMissing := 'drive has no speed limit in CST';
ELSIF NOT bLimitMapped THEN eBlock := E_CstBlock.LimitNotMapped; sMissing := 'speed limit object not mapped';
ELSIF NOT (fLimitLow < fLimitHigh) OR fLimitLow > 0.0 OR fLimitHigh < 0.0 THEN eBlock := E_CstBlock.LimitOrder; sMissing := 'limits must enclose 0, low < high';
ELSIF nModeActual <> 10 THEN eBlock := E_CstBlock.ModeUnknown; sMissing := '6061 is not 10';
ELSE eBlock := E_CstBlock.Ready; sMissing := ''; END_IF
bAllow := bRequest AND eBlock = E_CstBlock.Ready;
fTorqueOut := SEL(bAllow, 0.0, fTorque);
"""


@q('J08', 'src sim data', left=DRIVE)
def j08(x):
    e = x.call('esi_read', file=x.file('SV1.xml', sm.esi()))['drive']['modes']['CST']
    x.ok(e['pdo_ready'] and not e['speed_limit_mapped'], 'ESI 里转矩对象齐全，但没有映射限速：能查出来')
    x.write(GATE)
    base = {'bLimitMapped': True, 'bLimitSupported': True, 'fLimitLow': -50.0, 'fLimitHigh': 50.0, 'nModeActual': 10, 'bRequest': True, 'fTorque': 3.0}
    x.test([('条件齐全：放行', [(base, 1, {'bAllow': True, 'fTorqueOut': 3.0})]),
            ('没有映射', [(dict(base, bLimitMapped=False), 1, {'eBlock': 1, 'fTorqueOut': 0.0})]),
            ('上下限颠倒', [(dict(base, fLimitLow=50.0, fLimitHigh=-50.0), 1, {'eBlock': 2, 'fTorqueOut': 0.0})]),
            ('不支持限速', [(dict(base, bLimitSupported=False), 1, {'eBlock': 3, 'fTorqueOut': 0.0, 'sMissing': 'drive has no speed limit in CST'})]),
            ('运行中限速失效：转矩立即回 0', [(base, 3, {'fTorqueOut': 3.0}), ({'bLimitMapped': False}, 1, {'fTorqueOut': 0.0})])], fb='FB_CstGate')


@q('J09', 'src sim', left=DRIVE)
def j09(x):
    x.write("""
PROGRAM PRG_Stay
VAR
    Axis : AXIS_REF; fbPower : MC_Power; fbRead : MC_ReadDriveOperationMode; fbWrite : MC_WriteDriveOperationMode; fbMove : MC_MoveAbsolute;
    bEnable, bMove, bBack : BOOL; bKnown : BOOL; bPositionMode : BOOL; sBlock : STRING(40); nWait : INT;
END_VAR
//--
Axis.ReadStatus();
nWait := nWait + 1;
fbRead(Axis := Axis, Execute := NOT fbRead.Done AND NOT fbRead.Error AND nWait > 2);           // 每次都重新读回
IF fbRead.Done THEN bKnown := TRUE; bPositionMode := fbRead.DriveOperationMode = E_DriveOperationMode.DriveOperationMode_Pos1; nWait := 0; END_IF
IF fbRead.Error THEN bKnown := FALSE; bPositionMode := FALSE; nWait := 0; END_IF
IF NOT bKnown THEN sBlock := 'mode unknown'; ELSIF NOT bPositionMode THEN sBlock := 'still not in position mode'; ELSE sBlock := ''; END_IF
fbWrite(Axis := Axis, Execute := bBack AND NOT fbPower.Enable, DriveOperationMode := E_DriveOperationMode.DriveOperationMode_Pos1);
fbPower(Axis := Axis, Enable := bEnable AND (sBlock = '' OR fbPower.Status), Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
fbMove(Axis := Axis, Execute := bMove AND sBlock = '' AND fbPower.Status, Position := 10.0, Velocity := 100.0);
""", libs=('Tc2_MC2',))
    r = x.call('mc_reference', name='E_DriveOperationMode')['values']
    cst = next(v for k, v in r.items() if k.endswith('_Torque'))
    pos = next(v for k, v in r.items() if k.endswith('_Pos1'))
    stay = {'Axis._nMode': cst, 'Axis._nModeWant': cst}
    x.test([('PLC 重启后驱动器仍在 CST：不使能、不定位', [(stay, 10, {'bKnown': True, 'bPositionMode': False}), ({'bEnable': True, 'bMove': True}, 30, {'fbPower.Status': False, 'Axis.NcToPlc.ActPos': 0.0, 'sBlock': 'still not in position mode'})]),
            ('明确切回位置模式并读回后才放行', [(stay, 10, {}), ({'bBack': True}, 20, {'bPositionMode': True}), ({'bEnable': True}, 10, {'fbPower.Status': True}), ({'bMove': True}, 60, {'fbMove.Done': True})]),
            ('正常启动', [({'Axis._nMode': pos, 'Axis._nModeWant': pos}, 10, {'sBlock': ''}), ({'bEnable': True}, 10, {'fbPower.Status': True})])], program='PRG_Stay')
    drive(x)
    go(x, [('CST 中驱动器故障：切断；复位后仍要重新使能', on('Cst') + [({C + 'bRunTorque': True}, 50, {}), ({'GVL_Motion.bSimFault': True}, 5, {'fbServo.eTrip': 1, OUT + 'nTargetTorque': 0}), ({'GVL_Motion.bSimFault': False}, 5, {}), ({C + 'bReset': True}, 60, {S + 'bOperational': False, OUT + 'nTargetTorque': 0, C + 'bRunTorque': False})])])


@q('J10', 'src sim data', left=DRIVE)
def j10(x):
    x.write("""
TYPE E_ModeCause : (Pending, Confirmed, BusBad, NotMapped, StateNotAllowed, OtherWriter, NotSupported); END_TYPE

FUNCTION_BLOCK FB_ModeWatch
VAR_INPUT
    bRequest : BOOL; nRequest : SINT; nReadBack : SINT; nOutputSeen : SINT;   // nOutputSeen：总线上实际发出的 0x6060
    bMapped, bBusOk, bStateOk : BOOL; nSupported : UDINT;                      // 0x6502
    tMax : TIME := T#100MS;
END_VAR
VAR_OUTPUT
    eCause : E_ModeCause; stSnap : STRING(120);
END_VAR
VAR
    t1 : TON; trig : R_TRIG; nBit : INT;
END_VAR
//--
trig(CLK := bRequest);
IF trig.Q THEN eCause := E_ModeCause.Pending; stSnap := ''; END_IF
t1(IN := bRequest AND eCause = E_ModeCause.Pending, PT := tMax);
IF bRequest AND eCause = E_ModeCause.Pending THEN
    IF nReadBack = nRequest AND bBusOk AND bMapped THEN eCause := E_ModeCause.Confirmed;
    ELSIF t1.Q THEN
        nBit := SINT_TO_INT(nRequest) - 1;
        IF NOT bBusOk THEN eCause := E_ModeCause.BusBad;
        ELSIF NOT bMapped THEN eCause := E_ModeCause.NotMapped;
        ELSIF nOutputSeen <> nRequest THEN eCause := E_ModeCause.OtherWriter;
        ELSIF (SHR(nSupported, nBit) AND 1) = 0 THEN eCause := E_ModeCause.NotSupported;
        ELSIF NOT bStateOk THEN eCause := E_ModeCause.StateNotAllowed;
        ELSE eCause := E_ModeCause.StateNotAllowed; END_IF
        stSnap := CONCAT(CONCAT(CONCAT('req ', SINT_TO_STRING(nRequest)), CONCAT(' read ', SINT_TO_STRING(nReadBack))), CONCAT(' out ', SINT_TO_STRING(nOutputSeen)));
    END_IF
END_IF
""")
    b = {'bRequest': True, 'nRequest': 9, 'nReadBack': 8, 'nOutputSeen': 9, 'bMapped': True, 'bBusOk': True, 'bStateOk': True, 'nSupported': 0x380}
    x.test([('确认', [(b, 2, {'eCause': 0}), ({'nReadBack': 9}, 1, {'eCause': 1})]), ('总线无效', [(dict(b, bBusOk=False), 15, {'eCause': 2})]), ('没有映射 0x6061', [(dict(b, bMapped=False), 15, {'eCause': 3})]),
            ('状态不允许切换', [(dict(b, bStateOk=False), 15, {'eCause': 4})]), ('输出被别处改写', [(dict(b, nOutputSeen=8), 15, {'eCause': 5, 'stSnap': 'req 9 read 8 out 8'})]), ('驱动器不支持', [(dict(b, nSupported=0x80), 15, {'eCause': 6})])], fb='FB_ModeWatch')
    x.write(sm_two := 'GVL GVL_M\nVAR_GLOBAL\n    nMode AT %Q* : SINT;\nEND_VAR\nPROGRAM PRG_X\nVAR\nEND_VAR\n//--\nGVL_M.nMode := 8;\nPROGRAM PRG_Y\nVAR\nEND_VAR\n//--\nGVL_M.nMode := 9;\n')
    w = [h for h in x.call('plc_xref', project=x.plc, name='GVL_M.nMode')['hits'] if h['kind'] == 'write']
    x.ok({h['object'] for h in w} == {'PRG_X', 'PRG_Y'}, '其他写入者由交叉引用列出')


@q('J11', 'src sim data', left=DRIVE)
def j11(x):
    drive(x)
    r = go(x, [('CSV 走了一段后回到 CSP：第一帧目标等于实际位置', on('Csv') + [({C + 'bRunVelo': True}, 200, {}), ({C + 'bModeCsp': True}, 1, {}), ({C + 'bModeCsp': False}, 400, {'stIn.nModeDisplay': 8, S + 'bModeOk': True, S + 'fPosDiff': 0.0}, {'tolerance': 0.3})])],
           record=[OUT + 'nTargetPos', 'stIn.nActPosition', 'stIn.nModeDisplay', S + 'fPosDiff'])
    t = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, report=True, analyses=[{'type': 'tracking', 'cmd': OUT + 'nTargetPos', 'fb': 'stIn.nActPosition'}])['analyses'][0]['result']
    x.ok(t['max_abs'] < 0.5 * 364, f'整个过程目标和实际最多差 {t["max_abs"]:.0f} 计数，没有沿用旧目标')
    x.write("""
FUNCTION_BLOCK FB_Takeover
VAR_INPUT
    bTake : BOOL; nTargetFirst, nActual : DINT; nWindow : DINT := 100; fVeloFirst, fVeloActual : LREAL; fVeloWindow : LREAL := 5.0;
END_VAR
VAR_OUTPUT
    bTaken, bRejected : BOOL; nJump : DINT; fVeloJump : LREAL; nOut : DINT;
END_VAR
VAR
    r : R_TRIG;
END_VAR
//--
r(CLK := bTake);
nJump := nTargetFirst - nActual; fVeloJump := fVeloFirst - fVeloActual;
IF r.Q THEN bTaken := ABS(nJump) <= nWindow AND ABS(fVeloJump) <= fVeloWindow; bRejected := NOT bTaken; END_IF
nOut := SEL(bTaken, nActual, nTargetFirst);
""")
    x.test([('旧目标没有更新：差 50000 计数，拒绝接管', [({'bTake': True, 'nTargetFirst': 0, 'nActual': 50000}, 1, {'bRejected': True, 'nJump': -50000, 'nOut': 50000})]),
            ('目标已对齐：接管', [({'bTake': True, 'nTargetFirst': 50010, 'nActual': 50000}, 1, {'bTaken': True, 'nOut': 50010})]),
            ('速度不连续：拒绝', [({'bTake': True, 'fVeloFirst': 0.0, 'fVeloActual': 80.0}, 1, {'bRejected': True, 'fVeloJump': -80.0})])], fb='FB_Takeover')


@q('J12', 'calc', left='负载侧转矩的实测', block='额定转矩、转矩常数和效率的来源', nxt='从电机铭牌、驱动器参数和减速机样本取值，并记下来源')
def j12(x):
    r = x.call('motion_calc', kind='torque', raw=500)
    x.ok(r['motor_torque'] is None and r['problem'], '参数不足：不输出负载转矩')
    a = x.call('motion_calc', kind='torque', raw=500, rated_torque=1.27)
    b = x.call('motion_calc', kind='torque', raw=500, rated_current=4.0, torque_constant=0.32)
    x.ok(a['motor_torque_from'] == '额定转矩' and '估算' in b['motor_torque_from'] and a['output_torque'] is None, '两种基准（额定转矩、额定电流 × 转矩常数）分别标明，没有减速比和效率就不给输出侧')
    d = x.call('motion_calc', kind='torque', raw=500, rated_torque=1.27, gear_ratio=100, efficiency=0.65)
    x.ok(d['output_torque'] < d['output_torque_without_loss'] and '不是负载侧实测' in d['output_note'], '电机侧、输出侧、有无效率分开')


@q('J13', 'data src sim', left='驱动器手册', block='该型号驱动器的手册', nxt='按手册确认通道 2 的对象编号和 SDO 刷新率')
def j13(x):
    d = x.call('esi_read', file=x.file('two.xml', sm.esi(channels=2)))
    ob = {e['object'][:4] for p in d['tx_pdos'] for e in p['entries'] if e['object']}
    x.ok({'6061', '6861'} <= ob, '双通道驱动器：第二通道的模式读回是 0x6861')
    text = sm.esi().replace(sm._ent(0x6061, 0, 8, 'Modes of operation display', 'SINT'), '')
    n = x.call('esi_read', file=x.file('no61.xml', text))['drive']['mode_switch']
    x.ok(not n['display_6061_in_pdo'] and '6061' in n['verdict'], '没有映射 0x6061：指出，并说明要用 SDO 或状态字替代')
    s = x.call('plc_snippet', kind='coe_read')
    x.ok(s['implementation'], '替代路径：用 CoE 读 0x6061，程序模板可用')
    x.write("""
FUNCTION_BLOCK FB_ModeByCoe
VAR_INPUT
    bNew : BOOL; nValue : SINT; bError : BOOL; tFresh : TIME := T#500MS;
END_VAR
VAR_OUTPUT
    nMode : SINT; bKnown : BOOL; nAgeMs : UDINT;
END_VAR
VAR
    t1 : TON;
END_VAR
//--
IF bNew AND NOT bError THEN nMode := nValue; bKnown := TRUE; END_IF
t1(IN := NOT (bNew AND NOT bError), PT := tFresh);
nAgeMs := TIME_TO_UDINT(t1.ET);
IF t1.Q OR bError THEN bKnown := FALSE; END_IF
""")
    x.test([('读到新值：已知', [({'bNew': True, 'nValue': 9}, 1, {'nMode': 9, 'bKnown': True})]), ('500 ms 没有新值：标为未知', [({'bNew': True, 'nValue': 9}, 1, {}), ({'bNew': False}, 60, {'bKnown': False})]), ('SDO 出错：标为未知', [({'bNew': True, 'nValue': 9}, 1, {}), ({'bError': True}, 1, {'bKnown': False})])], fb='FB_ModeByCoe')


@q('J14', 'data xae', left='真实的两组记录', nxt='换成现场两次切换的 Scope 导出文件')
def j14(x):
    f = lambda i, d, j: (round(i * 0.001, 4), 8 if i < 100 else 9, 100.0, 100.0 + (j * math.exp(-(i - 100 - d) / 20) * math.sin((i - 100 - d) / 3) if i >= 100 + d else 0.0))
    a = x.csv('a.csv', ['Time [s]', 'mode', 'v_set', 'v_act'], [f(i, 0, 4.0) for i in range(300)])
    b = x.csv('b.csv', ['Time [s]', 'mode', 'v_set', 'v_act'], [f(i, 6, 9.0) for i in range(300)])
    out = []
    for n in (a, b):
        r = x.call('signal_analyze', file=n, simulated=True, analyses=[{'type': 'trigger', 'column': 'mode', 'level': 8.5, 'pre': 0.02, 'post': 0.1, 'columns': ['v_act']}, {'type': 'tracking', 'cmd': 'v_set', 'fb': 'v_act', 'from_time': 0.1}, {'type': 'info'}])['analyses']
        out.append((r[0]['result']['time'], r[1]['result']['max_abs'], r[1]['result']['peak_time']))
    x.ok(out[1][1] > out[0][1] and out[1][2] > out[0][2], f'两组记录按同一触发对齐：抖动峰值 {out[0][1]:.1f} 和 {out[1][1]:.1f}，出现时刻晚 {1000 * (out[1][2] - out[0][2]):.0f} ms')
    p = x.tsproj(['Axis 1'], sm.drives(1), sm.axis_links(1, 1))
    n = x.call('nc_read', file=p)
    x.ok(n['nc_tasks'], 'NC 周期可只读核对；死时间补偿等参数只列出，不修改')
    x.ok(x.call('mc_reference', name='MC_AxisParameter')['values'], '死时间补偿等轴参数编号可查')
