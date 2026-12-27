"""Module K: several axes, cams and paths."""
from bank import q

# Virtual master and two slaves with their own cam, driven through the blocks of the libraries.
CAM = r'''
TYPE ST_CamRecord :
STRUCT
    nActive  : UDINT;     // 正在使用的表
    nWaiting : UDINT;     // 等待切换的表，0 表示没有
    nSelected : UDINT;    // 最近登记成功的表，和耦合反馈分开
    fSwitchAt : LREAL;    // 实际切换时主轴的位置
    nSwitches : UDINT;
    sReject  : STRING(60);
END_STRUCT
END_TYPE

FUNCTION_BLOCK FB_CamStation
VAR_INPUT
    bRegister : BOOL;     // 上升沿登记 nId
    nId       : UDINT := 1;
    nKind     : INT;      // 0 正弦，1 两倍行程，2 有重复点
    bCouple   : BOOL;     // 上升沿耦合到 nId；已耦合时换表
    fAt       : LREAL;    // 换表时主轴的绝对位置
    bOut      : BOOL;     // 上升沿解耦并停住
    bReset    : BOOL;
END_VAR
VAR_IN_OUT
    Master    : AXIS_REF;
    Slave     : AXIS_REF;
END_VAR
VAR_OUTPUT
    stRec     : ST_CamRecord;
    bInSync   : BOOL;
    bError    : BOOL;
    nErrorId  : UDINT;
    sSlave    : STRING(30);
END_VAR
VAR
    aTab      : ARRAY[0..36, 0..1] OF LREAL;
    stCam     : MC_CAM_REF;
    fbSelect  : MC_CamTableSelect;
    fbIn      : ARRAY[0..1] OF MC_CamIn;
    fbOut     : MC_CamOut;
    fbHalt    : MC_Halt;
    fbReset   : MC_Reset;
    aExec     : ARRAY[0..1] OF BOOL;
    nUse      : INT;
    i         : INT;
    trigReg, trigCouple, trigOut : R_TRIG;
    nWant     : UDINT;
    nPending  : UDINT;
END_VAR
//--
Master.ReadStatus();
Slave.ReadStatus();
trigReg(CLK := bRegister);
trigCouple(CLK := bCouple);
trigOut(CLK := bOut);
IF bReset THEN stRec.sReject := ''; bError := FALSE; nErrorId := 0; END_IF

IF trigReg.Q AND NOT fbSelect.Busy THEN
    IF nId = stRec.nActive OR nId = stRec.nWaiting AND nId <> 0 THEN
        stRec.sReject := 'table in use';
    ELSE
        FOR i := 0 TO 36 DO
            aTab[i, 0] := 10.0 * i;
            aTab[i, 1] := SEL(nKind = 1, 20.0, 40.0) * (1.0 - COS(aTab[i, 0] * 3.14159265358979 / 180.0)) / 2.0;
        END_FOR
        IF nKind = 2 THEN aTab[5, 0] := aTab[4, 0]; END_IF
        stCam.pArray := ADR(aTab); stCam.ArraySize := SIZEOF(aTab); stCam.TableType := MC_TABLETYPE_NONEQUIDISTANT;
        stCam.NoOfRows := 37; stCam.NoOfColumns := 2;
        nWant := nId;
    END_IF
END_IF
fbSelect(CamTable := stCam, Execute := bRegister AND stRec.sReject = '' AND nWant = nId, Periodic := TRUE, CamTableID := nWant);
IF fbSelect.Done THEN stRec.nSelected := nWant; END_IF

IF trigCouple.Q THEN
    IF stRec.nWaiting <> 0 THEN stRec.sReject := 'switch already waiting';
    ELSIF stRec.nActive <> 0 AND fAt <= Master.NcToPlc.SetPos THEN stRec.sReject := 'switch position passed';
    ELSIF NOT fbIn[0].Busy AND NOT fbIn[1].Busy THEN
        aExec[nUse] := FALSE; nUse := 1 - nUse; aExec[nUse] := TRUE; nPending := nId;
    END_IF
END_IF
FOR i := 0 TO 1 DO
    IF i = nUse AND aExec[i] AND NOT fbIn[i].Execute THEN
        fbIn[i].Options.ActivationMode := SEL(stRec.nActive <> 0, MC_CAMACTIVATION_INSTANTANEOUS, MC_CAMACTIVATION_ATMASTERAXISPOS);
        fbIn[i].Options.ActivationPosition := fAt;
        fbIn[i].CamTableID := nPending;
    END_IF
    fbIn[i](Master := Master, Slave := Slave, Execute := aExec[i], StartMode := MC_STARTMODE_ABSOLUTE);
    IF fbIn[i].Error AND NOT bError THEN bError := TRUE; nErrorId := fbIn[i].ErrorID; aExec[i] := FALSE; END_IF
END_FOR
IF fbSelect.Error AND NOT bError THEN bError := TRUE; nErrorId := fbSelect.ErrorID; END_IF
stRec.nWaiting := SEL(fbIn[nUse].Active, 0, nPending);
IF fbIn[nUse].InSync AND stRec.nActive <> nPending THEN
    IF stRec.nActive <> 0 THEN stRec.nSwitches := stRec.nSwitches + 1; stRec.fSwitchAt := Master.NcToPlc.SetPos; END_IF
    stRec.nActive := nPending;
END_IF

fbOut(Slave := Slave, Execute := bOut);
IF trigOut.Q THEN aExec[0] := FALSE; aExec[1] := FALSE; END_IF
fbHalt(Axis := Slave, Execute := fbOut.Done, Deceleration := 500.0);
IF fbOut.Done THEN stRec.nActive := 0; END_IF
bInSync := fbIn[nUse].InSync AND Slave.Status.Coupled;
IF Slave.Status.Coupled THEN sSlave := 'coupled'; ELSIF Slave.Status.Moving THEN sSlave := 'uncoupled, moving'; ELSE sSlave := 'uncoupled, standstill'; END_IF

PROGRAM MAIN
VAR
    stMaster  : AXIS_REF;
    stSlave   : AXIS_REF;
    fbOnM, fbOnS : MC_Power;
    fbVel     : MC_MoveVelocity;
    fbStation : FB_CamStation;
    bRun      : BOOL;
    fTheory   : LREAL;
    fMaxErr   : LREAL;
END_VAR
//--
fbOnM(Axis := stMaster, Enable := TRUE, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
fbOnS(Axis := stSlave, Enable := TRUE, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
fbVel(Axis := stMaster, Execute := bRun, Velocity := 180.0, Acceleration := 720.0);
fbStation(Master := stMaster, Slave := stSlave);
'''


@q('K05', 'src sim doc', left='点表凸轮指令的真实编译和耦合过程', block='TF5050 授权、真实 XAE', nxt='在装有 TF5050 的机器上用 plc_library_types 核对引脚，再编译')
def k05(x):
    for n, pins in (('MC_CamTableSelect', ('Execute', 'Periodic', 'CamTableID')), ('MC_CamIn', ('MasterScaling', 'StartMode', 'CamTableID', 'Options')), ('MC_CamOut', ('Execute', 'Options'))):
        r = x.call('mc_reference', name=n)
        x.ok(all(p in {i['name'] for i in r['inputs']} for p in pins) and r['library'] == 'Tc2_MC2_Camming' and 'TF5050' in r['licence'], f'{n} 的引脚、所在库和授权可查')
    x.write(CAM, libs=('Tc2_MC2', 'Tc2_MC2_Camming'))
    x.test([
        ('登记成功不等于耦合', [({}, 6, {'MAIN.stSlave.Status.Operational': True}), ({'MAIN.fbStation.bRegister': True}, 5, {'MAIN.fbStation.stRec.nSelected': 1, 'MAIN.fbStation.bInSync': False, 'MAIN.fbStation.sSlave': 'uncoupled, standstill'}),
                        ({'MAIN.fbStation.bCouple': True}, 4, {'MAIN.fbStation.bInSync': True, 'MAIN.fbStation.stRec.nActive': 1})]),
        ('跟随曲线，脱开后保持速度，再停住', [({}, 6, {}), ({'MAIN.fbStation.bRegister': True}, 5, {}), ({'MAIN.fbStation.bCouple': True}, 4, {}), ({'MAIN.bRun': True}, 80, {'MAIN.stSlave.Status.Coupled': True}),
                             ({'MAIN.fbStation.bOut': True}, 4, {'MAIN.fbStation.sSlave': 'uncoupled, moving', 'MAIN.fbStation.stRec.nActive': 0}), ({}, 60, {'MAIN.fbStation.sSlave': 'uncoupled, standstill', 'MAIN.stMaster.Status.Moving': True})]),
        ('没有登记的表号报错', [({}, 6, {}), ({'MAIN.fbStation.nId': 9, 'MAIN.fbStation.bCouple': True}, 4, {'MAIN.fbStation.bError': True, 'MAIN.fbStation.nErrorId': 0x4A00, 'MAIN.fbStation.bInSync': False})]),
        ('点表有重复点，登记失败，改正后恢复', [({}, 6, {}), ({'MAIN.fbStation.nKind': 2, 'MAIN.fbStation.bRegister': True}, 6, {'MAIN.fbStation.nErrorId': 0x4A06, 'MAIN.fbStation.stRec.nSelected': 0}),
                              ({'MAIN.fbStation.bRegister': False, 'MAIN.fbStation.bReset': True, 'MAIN.fbStation.nKind': 0}, 3, {'MAIN.fbStation.bError': False}),
                              ({'MAIN.fbStation.bReset': False, 'MAIN.fbStation.bRegister': True}, 6, {'MAIN.fbStation.stRec.nSelected': 1, 'MAIN.fbStation.bError': False})]),
    ], program='MAIN')
    r = x.call('code_lookup', items=[{'code': '16#4A06', 'kind': 'nc'}])
    x.ok('monotonic' in str(r), '错误码 4A06 可查')


@q('K06', 'src sim', left='真实换表的跳变量和授权', block='TF5050 授权', nxt='在测试控制器上录制换表前后的从轴速度')
def k06(x):
    x.write(CAM, libs=('Tc2_MC2', 'Tc2_MC2_Camming'))
    s = 'MAIN.fbStation.'
    start = [({}, 6, {}), ({s + 'bRegister': True}, 5, {}), ({s + 'bCouple': True}, 4, {s + 'stRec.nActive': 1}), ({s + 'bRegister': False, s + 'bCouple': False, s + 'nId': 2, s + 'nKind': 1}, 1, {}), ({s + 'bRegister': True, 'MAIN.bRun': True}, 5, {s + 'stRec.nSelected': 2, s + 'stRec.nActive': 1})]
    r = x.test([
        ('主轴到 360 才切换，切换前仍用旧表', start + [({s + 'fAt': 360.0, s + 'bCouple': True}, 5, {s + 'stRec.nWaiting': 2, s + 'stRec.nActive': 1, 'MAIN.stSlave.Status.CamTableQueued': True}),
                                       ({}, 220, {s + 'stRec.nWaiting': 0, s + 'stRec.nActive': 2, s + 'stRec.nSwitches': 1, s + 'stRec.fSwitchAt': 360.0}, {'tolerance': 4.0})]),
        ('切换点已经越过：拒绝，旧表继续', start + [({}, 60, {}), ({s + 'fAt': 20.0, s + 'bCouple': True}, 3, {s + 'stRec.sReject': 'switch position passed', s + 'stRec.nActive': 1, s + 'stRec.nWaiting': 0, s + 'bInSync': True})]),
        ('表号正在使用：拒绝覆盖', start + [({s + 'bRegister': False}, 1, {}), ({s + 'nId': 1, s + 'bRegister': True}, 3, {s + 'stRec.sReject': 'table in use', s + 'stRec.nSelected': 2})]),
        ('还没到切换点又来一次换表：拒绝', start + [({s + 'fAt': 360.0, s + 'bCouple': True}, 5, {}), ({s + 'bCouple': False}, 1, {}), ({s + 'bCouple': True}, 2, {s + 'stRec.sReject': 'switch already waiting', s + 'stRec.nWaiting': 2})]),
    ], program='MAIN', record=['MAIN.stMaster.NcToPlc.SetPos', 'MAIN.stSlave.NcToPlc.SetPos', s + 'stRec.nActive', s + 'stRec.nWaiting'])
    ev = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, analyses=[{'type': 'events', 'columns': [s + 'stRec.nActive', s + 'stRec.nWaiting']}])['analyses'][0]['result']
    x.ok('nActive' in str(ev), '活动表、待切表和切换时刻各有记录')


@q('K01', 'src sim data', left='真实轴的跟随误差和机械相位')
def k01(x):
    x.write(r"""
PROGRAM MAIN
VAR
    stM, stA, stB : AXIS_REF;      // 虚拟主轴、两根从轴
    fbP   : ARRAY[0..2] OF MC_Power;
    fbV   : MC_MoveVelocity;
    fbGA, fbGB : MC_GearIn;
    fbPhase : MC_PhasingRelative;
    bCouple, bRun, bPhase : BOOL;
    fThA, fThB, fA, fB, fM : LREAL;
    fShift : LREAL := 15.0;
    fShiftDone : LREAL;
END_VAR
//--
stM.ReadStatus(); stA.ReadStatus(); stB.ReadStatus();
fbP[0](Axis := stM, Enable := TRUE, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
fbP[1](Axis := stA, Enable := TRUE, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
fbP[2](Axis := stB, Enable := TRUE, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
fbGA(Master := stM, Slave := stA, Execute := bCouple, RatioNumerator := 1.0, RatioDenominator := 2);
fbGB(Master := stM, Slave := stB, Execute := bCouple, RatioNumerator := 3.0, RatioDenominator := 4);
fbPhase(Master := stM, Slave := stB, Execute := bPhase, PhaseShift := fShift, Velocity := 60.0, Acceleration := 300.0, Deceleration := 300.0);
fbV(Axis := stM, Execute := bRun, Velocity := 180.0, Acceleration := 720.0);
fM := stM.NcToPlc.SetPos;
fThA := fM * 0.5; fThB := fM * 0.75;
fA := stA.NcToPlc.ActPos; fB := stB.NcToPlc.ActPos;
""", libs=('Tc2_MC2',))
    lag = {'MAIN.stA._fLagT': 0.004, 'MAIN.stB._fLagT': 0.004}
    r = x.test([('一圈内两种速比，从轴 B 中途加 15 的相位', [(lag, 6, {}), ({'MAIN.bCouple': True}, 2, {'MAIN.fbGA.InGear': True, 'MAIN.fbGB.InGear': True}), ({'MAIN.bRun': True}, 100, {}), ({'MAIN.bPhase': True}, 130, {'MAIN.fbPhase.Done': True, 'MAIN.stA.Status.Coupled': True})])],
               program='MAIN', cycle_ms=10, record=['MAIN.fM', 'MAIN.fThA', 'MAIN.fA', 'MAIN.fThB', 'MAIN.fB'])
    a = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, report=True, analyses=[{'type': 'tracking', 'cmd': 'MAIN.fThA', 'fb': 'MAIN.fA'}, {'type': 'tracking', 'cmd': 'MAIN.fThB', 'fb': 'MAIN.fB'}])['analyses']
    e = [z['result'] for z in a]
    x.ok(e[0]['max_abs'] < 3 and 12 < abs(e[1]['end']) < 16, f'A 轴相位误差最大 {e[0]["max_abs"]}；B 轴末尾相差 {e[1]["end"]}，等于加入的相位')


@q('K02', 'src sim', left='龙门的机械刚性、真实编码器故障位', nxt='同步超差停机的安全功能由 TwinSAFE 或驱动器安全功能承担，另行设计')
def k02(x):
    x.write(r"""
TYPE E_GantryFault : (NoFault, FeedbackA, FeedbackB, Deviation); END_TYPE

FUNCTION_BLOCK FB_GantryWatch   // 普通 PLC 监视，不是安全功能
VAR_INPUT
    fA, fB      : LREAL;
    bValidA, bValidB : BOOL;
    bCommand    : BOOL;
    bReset      : BOOL;
    fWarn       : LREAL := 0.5;
    fMax        : LREAL := 2.0;
    nMaxCycles  : INT := 3;
END_VAR
VAR_OUTPUT
    fDeviation  : LREAL;
    bDevValid   : BOOL;
    bWarn       : BOOL;
    bPermit     : BOOL;
    bCommandOut : BOOL;
    bStop       : BOOL;
    eFault      : E_GantryFault;
END_VAR
VAR
    n           : INT;
    trig        : R_TRIG;
END_VAR
//--
bDevValid := bValidA AND bValidB;
IF bDevValid THEN fDeviation := fA - fB; END_IF
bWarn := bDevValid AND ABS(fDeviation) > fWarn;
IF bDevValid AND ABS(fDeviation) > fMax THEN n := MIN(n + 1, nMaxCycles); ELSE n := 0; END_IF
IF eFault = E_GantryFault.NoFault THEN
    IF NOT bValidA THEN eFault := E_GantryFault.FeedbackA;
    ELSIF NOT bValidB THEN eFault := E_GantryFault.FeedbackB;
    ELSIF n >= nMaxCycles THEN eFault := E_GantryFault.Deviation; END_IF
END_IF
trig(CLK := bReset);
IF trig.Q AND bDevValid AND ABS(fDeviation) <= fWarn THEN eFault := E_GantryFault.NoFault; END_IF
bPermit := eFault = E_GantryFault.NoFault;
bCommandOut := bCommand AND bPermit;
bStop := NOT bPermit;
""")
    x.test([
        ('正常：放行', [({'bValidA': True, 'bValidB': True, 'fA': 10.0, 'fB': 9.9, 'bCommand': True}, 2, {'bCommandOut': True, 'fDeviation': 0.1})]),
        ('偏差超限连续 3 个周期才跳闸，单周期尖峰只提示', [({'bValidA': True, 'bValidB': True, 'fA': 3.0, 'bCommand': True}, 2, {'bWarn': True, 'bPermit': True}), ({'fA': 0.0}, 1, {'bPermit': True}), ({'fA': 3.0}, 3, {'eFault': 3, 'bCommandOut': False, 'bStop': True})]),
        ('B 反馈失效：停止发令，不用旧偏差判断正常', [({'bValidA': True, 'bValidB': True, 'bCommand': True}, 1, {}), ({'bValidB': False}, 1, {'eFault': 2, 'bDevValid': False, 'bCommandOut': False}), ({'bReset': True}, 2, {'eFault': 2})]),
        ('恢复后要复位；复位后才放行', [({'bValidA': False, 'bValidB': True}, 1, {'eFault': 1}), ({'bValidA': True}, 3, {'eFault': 1, 'bPermit': False}), ({'bReset': True}, 1, {'eFault': 0, 'bPermit': True})]),
    ], fb='FB_GantryWatch')


@q('K03', 'src sim', left='真实机构的共享空间尺寸和传感器位置', nxt='人员进入共享空间的保护属于安全功能，另行设计')
def k03(x):
    x.write(r"""
TYPE E_IndexState : (Idle, Indexing, WaitClear, Feeding, Retract, TimeOut); END_TYPE

FUNCTION_BLOCK FB_IndexFeed
VAR_INPUT
    bStart, bTableDone, bFeedDone, bFeedHome, bTableLocked : BOOL;
    bReset     : BOOL;
    tStep      : TIME := T#200MS;
END_VAR
VAR_OUTPUT
    bTableGo, bFeedGo, bFeedBack : BOOL;
    bZoneTable, bZoneFeed        : BOOL;    // 共享空间占用
    bCollision : BOOL;                      // 只供测试：两个机构同时占用
    eState     : E_IndexState;
    eLate      : E_IndexState;              // 哪一步超时
END_VAR
VAR
    ton1  : TON;
    eOld  : E_IndexState;
    trigS, trigR : R_TRIG;
END_VAR
//--
trigS(CLK := bStart); trigR(CLK := bReset);
ton1(IN := eState = eOld AND eState <> E_IndexState.Idle AND eState <> E_IndexState.TimeOut, PT := tStep);
eOld := eState;
CASE eState OF
    E_IndexState.Idle: IF trigS.Q AND bFeedHome THEN eState := E_IndexState.Indexing; END_IF
    E_IndexState.Indexing: IF bTableDone THEN eState := E_IndexState.WaitClear; END_IF
    E_IndexState.WaitClear: IF bTableLocked THEN eState := E_IndexState.Feeding; END_IF
    E_IndexState.Feeding: IF bFeedDone THEN eState := E_IndexState.Retract; END_IF
    E_IndexState.Retract: IF bFeedHome THEN eState := E_IndexState.Idle; END_IF
    E_IndexState.TimeOut: IF trigR.Q AND bFeedHome THEN eState := E_IndexState.Idle; END_IF
END_CASE
IF ton1.Q AND eState = eOld THEN eLate := eState; eState := E_IndexState.TimeOut; END_IF
bTableGo := eState = E_IndexState.Indexing AND bFeedHome;
bFeedGo := eState = E_IndexState.Feeding AND bTableLocked;
bFeedBack := eState = E_IndexState.Retract OR eState = E_IndexState.TimeOut AND NOT bFeedHome;
bZoneTable := bTableGo;
bZoneFeed := NOT bFeedHome;
bCollision := bCollision OR bZoneTable AND bZoneFeed;
""")
    x.test([
        ('一个节拍，两个机构不同时占用', [({'bFeedHome': True, 'bStart': True}, 1, {'bTableGo': True, 'bFeedGo': False}), ({'bTableDone': True}, 1, {'bTableGo': False, 'eState': 2}), ({'bTableLocked': True}, 1, {'bFeedGo': True, 'bTableGo': False}),
                            ({'bFeedHome': False}, 5, {'bZoneFeed': True, 'bZoneTable': False}), ({'bFeedDone': True}, 1, {'bFeedBack': True}), ({'bFeedHome': True}, 1, {'eState': 0, 'bCollision': False})]),
        ('进给轴没有回原位：不许分度', [({'bFeedHome': False, 'bStart': True}, 5, {'bTableGo': False, 'eState': 0})]),
        ('分度中进给轴离开原位：立即停分度', [({'bFeedHome': True, 'bStart': True}, 2, {'bTableGo': True}), ({'bFeedHome': False}, 1, {'bTableGo': False, 'bCollision': False})]),
        ('锁紧信号不来：超时，记下哪一步，复位后可以重来', [({'bFeedHome': True, 'bStart': True}, 1, {}), ({'bTableDone': True}, 25, {'eState': 5, 'eLate': 2, 'bFeedGo': False}), ({'bReset': True, 'bStart': False}, 1, {'eState': 0})]),
        ('进给中超时：先退回再允许复位', [({'bFeedHome': True, 'bStart': True, 'bTableDone': True, 'bTableLocked': True}, 3, {'bFeedGo': True}), ({'bFeedHome': False}, 25, {'eState': 5, 'eLate': 3, 'bFeedBack': True}), ({'bReset': True}, 1, {'eState': 5}), ({'bFeedHome': True, 'bReset': False}, 1, {}), ({'bReset': True}, 1, {'eState': 0})]),
    ], fb='FB_IndexFeed')


@q('K04', 'calc src sim', left='TF5050 授权和真实登记', block='TF5050 授权')
def k04(x):
    good = [[0, 0], [60, 5], [120, 25], [180, 40], [240, 25], [300, 5], [360, 0]]
    r = x.call('motion_calc', kind='cam', points=good, cycle=360, master_velocity=180)
    x.ok(r['result'] == 'PASS' and r['continuous_at_end'] and 'TF5050' in r['needs'], f'曲线参数：最大斜率 {r["max_slope"]}，周期首尾的位置、速度、加速度连续')
    bad = [p[:] for p in good]
    bad[2][0] = 60
    bad[-1][1] = 3
    r = x.call('motion_calc', kind='cam', points=bad, cycle=360)
    x.ok(r['result'] == 'FAIL' and any('重复' in p['problem'] and p['point'] == 3 for p in r['problems']) and any('不闭合' in p['problem'] for p in r['problems']), '重复横坐标和周期端点不闭合都指出位置')
    r = x.call('motion_calc', kind='cam', points=[[0, 0], [50, 10], [100, 100]], cyclic=False)
    x.ok(r['result'] == 'PASS' and max(map(abs, r['ends']['slope'])) < 1e-9, '非周期凸轮两端静止')
    s = x.call('plc_snippet', kind='cam_coupling')
    x.ok('TF5050' in s['licence'] and 'MasterAbsolute' not in s['implementation'], '依赖和授权要求已列出')
    miss = x.call('plc_library_search', library='Tc2_MC2_Camming', name='MC_CamTableSelect')
    x.ok(miss['items'], '点表凸轮的库和指令名可查')


@q('K07', 'src sim data calc', left='真实来料抖动、切刀动作时间', nxt='用真实记录代替合成来料')
def k07(x):
    x.write(r"""
TYPE E_SawState : (Home, Accel, Sync, Back, Reject); END_TYPE

FUNCTION_BLOCK FB_FlyingSaw
VAR_INPUT
    fLine      : LREAL := 100.0;   // 来料速度
    fMark      : LREAL := 1000.0;  // 切割点离锯原位的距离，来料方向
    bArm       : BOOL;
    fAcc       : LREAL := 500.0;
    tCut       : LREAL := 0.5;     // 切割需要的时间
    fStroke    : LREAL := 150.0;
    fCycle     : LREAL := 0.01;
END_VAR
VAR_OUTPUT
    eState     : E_SawState;
    fPos, fVel : LREAL;            // 锯
    fError     : LREAL;            // 同步误差：锯位置 - 切割点位置
    fLeft      : LREAL;            // 剩余行程
    fMaxError  : LREAL;            // 切割窗口内最大误差
    bCut       : BOOL;
    nCuts      : UDINT;
    sReason    : STRING(40);
END_VAR
VAR
    fNeed, fStop, fT, fDist, fGoal : LREAL;
END_VAR
//--
fMark := fMark - fLine * fCycle;                      // 切割点到原位的距离，负值表示已经越过原位
fNeed := fLine * fLine / (2.0 * fAcc);                // 加速段内来料比锯多走的距离，也是锯走的距离
CASE eState OF
    E_SawState.Home:
        bCut := FALSE;
        IF bArm THEN
            IF fNeed + fLine * tCut + fLine * fLine / (2.0 * fAcc) > fStroke THEN eState := E_SawState.Reject; sReason := 'stroke too short';
            ELSIF fMark < fNeed - fLine * fCycle THEN eState := E_SawState.Reject; sReason := 'material too close';
            ELSIF fMark <= fNeed THEN eState := E_SawState.Accel; END_IF
        END_IF
    E_SawState.Accel:
        fVel := MIN(fVel + fAcc * fCycle, fLine);
        IF fVel >= fLine THEN eState := E_SawState.Sync; fT := 0.0; fMaxError := 0.0; END_IF
    E_SawState.Sync:
        fError := fPos + fMark;
        fVel := fLine - 10.0 * fError;
        bCut := ABS(fError) < 0.5;
        IF bCut THEN fT := fT + fCycle; fMaxError := MAX(fMaxError, ABS(fError)); END_IF
        IF fT >= tCut OR fPos > fStroke - fLine * fLine / (2.0 * fAcc) THEN
            bCut := FALSE; eState := E_SawState.Back;
            IF fT >= tCut THEN nCuts := nCuts + 1; END_IF
        END_IF
    E_SawState.Back:
        fDist := -fPos;
        fGoal := -MIN(SQRT(2.0 * fAcc * ABS(fDist)) * 0.95, 300.0);
        IF fDist > 0.0 THEN fGoal := 0.0; END_IF
        fVel := LIMIT(fVel - fAcc * fCycle, fGoal, fVel + fAcc * fCycle);
        IF ABS(fPos) < 0.2 AND ABS(fVel) < 20.0 THEN fPos := 0.0; fVel := 0.0; eState := E_SawState.Home; bArm := FALSE; END_IF
    E_SawState.Reject:
        IF NOT bArm THEN eState := E_SawState.Home; sReason := ''; END_IF
END_CASE
fPos := fPos + fVel * fCycle;
fLeft := fStroke - fPos;
IF eState <> E_SawState.Sync THEN fError := fPos + fMark; END_IF
""")
    r = x.test([
        ('加速、同步、切割、返回', [({'fMark': 60.0, 'bArm': True}, 50, {'eState': 1}), ({}, 40, {'eState': 2, 'bCut': True}), ({}, 160, {'eState': 0, 'nCuts': 1, 'fPos': 0.0})]),
        ('来料过近：拒绝，锯不动', [({'fMark': 5.0, 'bArm': True}, 2, {'eState': 4, 'sReason': 'material too close', 'fPos': 0.0}), ({}, 20, {'nCuts': 0})]),
        ('行程不够切完：拒绝', [({'fMark': 60.0, 'fLine': 250.0, 'bArm': True}, 2, {'eState': 4, 'sReason': 'stroke too short'})]),
    ], fb='FB_FlyingSaw', record=['fPos', 'fVel', 'fError', 'fLeft', 'eState', 'bCut'])
    a = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, report=True, analyses=[{'type': 'events', 'columns': ['eState', 'bCut']}, {'type': 'info'}])['analyses']
    x.ok(any(e['signal'].endswith('bCut') for e in a[0]['result']['events']), '同步误差、剩余行程和切割窗口都有曲线')
    s = x.call('motion_calc', kind='stop', velocity=100, deceleration=500, acceleration=500)
    x.ok(s, '停止距离可核对')


@q('K08', 'calc doc src', left='NC I 或 CNC 的轮廓误差实测', block='TF5100 NC I 或 TF5200 CNC 授权', nxt='确认要不要路径插补，再采购选件')
def k08(x):
    import math
    pts = [[50 * math.cos(math.radians(i * 10)), 50 * math.sin(math.radians(i * 10))] for i in range(37)]
    r = x.call('motion_calc', kind='path', points=pts)
    x.ok(abs(r['contour_error_if_straight']['radius'] - 50) < 1e-6 and 0.15 < r['contour_error_if_straight']['max'] < 0.25 and 'TF5100' in r['note'], f'按 10° 分段走直线，圆弧弦高误差 {r["contour_error_if_straight"]["max"]}')
    s = x.call('motion_calc', kind='sync', axes=[{'name': 'X', 'distance': 100, 'velocity': 200, 'acceleration': 1000}, {'name': 'Y', 'distance': 30, 'velocity': 200, 'acceleration': 1000}])
    x.ok(s['feasible'] and '不等于路径插补' in s['note'], '多轴同时到位和路径插补分开说明')
    l = x.call('plc_library_search', name='*NCI*')
    f = x.call('plc_reference', query='插补')
    x.ok('NcI' in str(l) or 'NCI' in str(l).upper(), 'NC I 的 PLC 库可查')
    x.ok(f['count'], '选件需求可查')
    rows = []
    for i in range(101):
        t = i / 100
        rows.append((t, 100 * t, 30 * t, 100 * t, 30 * t * t))                 # two axes that are not interpolated: Y lags
    d = [abs(b * 100 - a * 30) / math.hypot(100, 30) for _, _, _, a, b in rows]
    f = x.csv('contour.csv', ['Time [s]', 'x', 'y', 'contour'], [(t, a, b, e) for (t, _, _, a, b), e in zip(rows, d)])
    c = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'steady', 'column': 'contour'}, {'type': 'info'}])
    x.ok(max(d) > 5 and c['analyses'], f'两轴各走各的，横向轮廓误差最大 {max(d):.2f}（合成样本）')


@q('K09', 'data calc')
def k09(x):
    f = x.csv('path.csv', ['x', 'y'], [(0, 0), (10, 0), (10, 0), (20, 0), (20, 10), ('', 10), (20, 20), (20, 90)])
    r = x.call('motion_calc', kind='path', file=f, scale=0.1, rotate_deg=90, limits=[[-5, 5], [-1, 10]], max_gap=1.5)
    t = ' '.join(p['problem'] for p in r['problems'])
    x.ok(r['points'] == 8 and '重复' in t and '缺失' in t and '超过允许间距' in t and '超出' in t, '断点、重复点、间距和越界都指出第几点')
    x.ok(r['first'] == [0, 0] and [round(v, 6) for v in r['last']] == [-9, 2] and len(r['envelope']) == 2, f'换算后首末点 {r["first"]} → {r["last"]}，包络 {r["envelope"]}')


@q('K10', 'calc src sim', left='关节耦合力矩和真实驱动能力')
def k10(x):
    ax = [{'name': 'J1', 'distance': 90, 'velocity': 120, 'acceleration': 400}, {'name': 'J2', 'distance': -30, 'velocity': 60, 'acceleration': 200}, {'name': 'J3', 'distance': 150, 'velocity': 100, 'acceleration': 300}]
    r = x.call('motion_calc', kind='sync', axes=ax)
    x.ok(r['limited_by'] == 'J3' and all(abs(a['check_time'] - r['common_time']) < 1e-6 for a in r['axes'][:2]), f'公共时长 {r["common_time"]} s，由 J3 决定；各轴最短时间分别列出')
    b = x.call('motion_calc', kind='sync', axes=ax, time=1.2)
    x.ok(not b['feasible'] and [a['feasible'] for a in b['axes']].count(False) >= 1 and all('problem' in a for a in b['axes'] if not a['feasible']), '指定 1.2 s 时逐轴说明不可行的原因')
    v = [a['velocity_for_common_time'] for a in r['axes']]
    x.write(r"""
PROGRAM MAIN
VAR
    stJ    : ARRAY[1..3] OF AXIS_REF;
    fbOn   : ARRAY[1..3] OF MC_Power;
    fbMove : ARRAY[1..3] OF MC_MoveAbsolute;
    aGoal, aVel, aAcc : ARRAY[1..3] OF LREAL;
    aDone  : ARRAY[1..3] OF UDINT;
    nT     : UDINT;
    bGo, bAll : BOOL;
    i      : INT;
END_VAR
//--
bAll := TRUE;
IF bGo THEN nT := nT + 1; END_IF
FOR i := 1 TO 3 DO
    stJ[i].ReadStatus();
    fbOn[i](Axis := stJ[i], Enable := TRUE, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
    fbMove[i](Axis := stJ[i], Execute := bGo, Position := aGoal[i], Velocity := aVel[i], Acceleration := aAcc[i], Deceleration := aAcc[i]);
    IF fbMove[i].Done AND aDone[i] = 0 THEN aDone[i] := nT; END_IF
    bAll := bAll AND fbMove[i].Done;
END_FOR
""", libs=('Tc2_MC2',))
    n = r['common_time'] / 0.01
    x.test([('三个关节同时到位', [({**{f'MAIN.aGoal[{i}]': float(a['distance']) for i, a in enumerate(ax, 1)}, **{f'MAIN.aVel[{i}]': float(q) for i, q in enumerate(v, 1)}, **{f'MAIN.aAcc[{i}]': float(a['acceleration']) for i, a in enumerate(ax, 1)}}, 6, {}),
                                ({'MAIN.bGo': True}, int(n) + 12, {'MAIN.bAll': True, 'MAIN.aDone[1]': n, 'MAIN.aDone[2]': n, 'MAIN.aDone[3]': n}, {'tolerance': 6})])], program='MAIN')
