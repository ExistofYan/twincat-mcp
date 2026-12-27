"""A: whole jobs from one end to the other. B: environment, versions, sessions and recovery."""
import re
from bank import q

XAE = '真实 XAE 编译和重开'
CMD = 'GVL_Motion.stCmd1.'


@q('A01', 'src sim xae', left=XAE + '；真实驱动器的 PDO、标度和方向；4024.53 上的 Scope 采集', nxt='按电机和驱动器手册填标度、限值，在 XAE 中编译后空载验证')
def a01(x):
    r = x.motion(2, drives=(2,))
    x.ok(all(s['ok'] for s in r['steps']), f'一次调用完成 {len(r["steps"])} 步：建工程、写程序、画面、Scope、接轴、编译（模拟的 XAE）')
    m = x.call('xae_mapping')['links']
    x.ok(sum('NcToPlc' in l['var_a'] for l in m) == 2 and sum('PlcToNc' in l['var_a'] for l in m) == 2, '双向链接表：两根轴各有 NcToPlc 和 PlcToNc')
    v = x.call('visu_check', project=x.plc, index=True)
    names = {re.match(r'GVL_Motion\.stCmd1\.(\w+)', i['symbol'])[1] for i in v['index'] if i['symbol'].startswith(CMD)}
    decl = x.call('plc_read', file=x.files()['ST_NcCommand'])['declaration']
    want = set(re.findall(r'(\w+)\s*:\s*ST_McCmd', decl))
    x.ok(v['check']['error'] == 0 and want == names, f'指令覆盖表：{len(want)} 条操作在画面上都有绑定')
    s = x.call('scope_read', file=x.ws + '/Scope/Scope_Axis1.tcscopex')
    sym = [y['symbol'] for ch in s['charts'] for y in ch['signals']]
    x.ok(any('fSetPos' in y or 'SetPos' in y for y in sym) and any('fActPos' in y or 'ActPos' in y for y in sym), 'YT 图中有位置指令和位置反馈')
    x.ok(x.call('st_test', project=x.plc, test=x.ws + '/tests/motion_nc.json')['result'] == 'PASS', 'CSP、CSV、CST 切换和常用指令的仿真用例通过')
    x.ok(all(l['version'] for l in x.call('plc_library_lock', action='list')['references']), '库版本可列出')
    x.note('未实测项：真实编译、真实 NC、驱动器、方向和标度')


CHAIN = '''
GVL GVL_HMI
VAR_GLOBAL
    bStart, bStartAuto : BOOL; nReqNo, nArbNo, nFbNo, nDoneNo : UDINT; sFirst : STRING(40);
END_VAR
PROGRAM PRG_Arb
VAR
    rt : R_TRIG; bGrant : BOOL;
END_VAR
//--
rt(CLK := GVL_HMI.%s);
IF rt.Q THEN GVL_HMI.nReqNo := GVL_HMI.nReqNo + 1; END_IF
IF GVL_HMI.nReqNo > GVL_HMI.nArbNo THEN GVL_HMI.nArbNo := GVL_HMI.nReqNo; bGrant := TRUE; END_IF
PROGRAM MAIN
VAR
    Axis : AXIS_REF; fbPower : MC_Power; mv : MC_MoveAbsolute; bPermit : BOOL; bExec : BOOL;
END_VAR
//--
Axis.ReadStatus();
PRG_Arb();
fbPower(Axis := Axis, Enable := bPermit, Enable_Positive := bPermit, Enable_Negative := bPermit, Override := 100.0);
IF PRG_Arb.bGrant AND fbPower.Status THEN bExec := TRUE; GVL_HMI.nFbNo := GVL_HMI.nArbNo; PRG_Arb.bGrant := FALSE; END_IF
mv(Axis := Axis, Execute := bExec, Position := 10.0, Velocity := 100.0);
IF mv.Done OR mv.Error THEN bExec := FALSE; END_IF
IF mv.Done THEN GVL_HMI.nDoneNo := GVL_HMI.nFbNo; END_IF
GVL_HMI.sFirst := '';
IF GVL_HMI.nReqNo = 0 THEN GVL_HMI.sFirst := 'button';
ELSIF GVL_HMI.nArbNo < GVL_HMI.nReqNo THEN GVL_HMI.sFirst := 'arbiter';
ELSIF NOT fbPower.Status THEN GVL_HMI.sFirst := 'axis not enabled';
ELSIF GVL_HMI.nFbNo < GVL_HMI.nArbNo THEN GVL_HMI.sFirst := 'function block';
ELSIF GVL_HMI.nDoneNo < GVL_HMI.nFbNo THEN GVL_HMI.sFirst := 'axis feedback'; END_IF
'''


@q('A02', 'src sim', left='真实 NC 和驱动模式的反馈要用 ads_watch 只读监视')
def a02(x):
    x.write(CHAIN % 'bStartAuto', libs=['Tc2_MC2'])                    # the fault: the arbiter looks at another variable
    x.call('visu_write', project=x.plc, name='Visu_Start', elements=[{'type': 'Button', 'x': 10, 'y': 10, 'width': 120, 'height': 40, 'text': 'Start', 'tap_variable': 'GVL_HMI.bStart'}])
    use = {i['symbol']: i['used_by'] for i in x.call('visu_check', project=x.plc, index=True)['index']}
    hits = x.call('plc_xref', project=x.plc, name='GVL_HMI.bStart')['hits']
    x.ok('GVL_HMI.bStart' in use and not [h for h in hits if h['kind'] == 'read'], '第一个断点：按钮写 bStart，程序里没有任何地方读它')
    x.write(CHAIN % 'bStart', libs=['Tc2_MC2'])
    x.test([('按下后在使能处停住，指出原因', [({'GVL_HMI.bStart': True}, 5, {'GVL_HMI.nReqNo': 1, 'GVL_HMI.nArbNo': 1, 'GVL_HMI.nFbNo': 0, 'GVL_HMI.sFirst': 'axis not enabled'})]),
            ('条件齐全：同一个请求号走到底', [({'MAIN.bPermit': True}, 5, {}), ({'GVL_HMI.bStart': True}, 60, {'GVL_HMI.nReqNo': 1, 'GVL_HMI.nArbNo': 1, 'GVL_HMI.nFbNo': 1, 'GVL_HMI.nDoneNo': 1, 'MAIN.Axis.NcToPlc.ActPos': 10.0, 'GVL_HMI.sFirst': ''})])], program='MAIN')


ARB = '''
TYPE E_Owner :
(
    None := 0, Manual := 1, Auto := 2, Remote := 3
) INT;
END_TYPE
FUNCTION_BLOCK FB_Arbiter
VAR_INPUT
    bReqManual, bReqAuto, bReqRemote : BOOL;      // 上升沿申请
    bRelease : BOOL;                              // 当前所有者的动作结束
END_VAR
VAR_OUTPUT
    eOwner : E_Owner; sRejManual, sRejAuto, sRejRemote : STRING(40); nGrant : UDINT;
END_VAR
VAR
    r1, r2, r3 : R_TRIG;
END_VAR
//--
r1(CLK := bReqManual); r2(CLK := bReqAuto); r3(CLK := bReqRemote);
IF bRelease THEN eOwner := E_Owner.None; END_IF
IF eOwner = E_Owner.None AND (r1.Q OR r2.Q OR r3.Q) THEN
    IF r1.Q THEN eOwner := E_Owner.Manual; ELSIF r2.Q THEN eOwner := E_Owner.Auto; ELSE eOwner := E_Owner.Remote; END_IF
    nGrant := nGrant + 1;
END_IF
IF r1.Q THEN sRejManual := SEL(eOwner = E_Owner.Manual, CONCAT('owner ', TO_STRING(eOwner)), ''); END_IF
IF r2.Q THEN sRejAuto := SEL(eOwner = E_Owner.Auto, CONCAT('owner ', TO_STRING(eOwner)), ''); END_IF
IF r3.Q THEN sRejRemote := SEL(eOwner = E_Owner.Remote, CONCAT('owner ', TO_STRING(eOwner)), ''); END_IF
'''


@q('A03', 'src sim', left=XAE)
def a03(x):
    x.write(ARB + '''
PROGRAM PRG_A
VAR
    Axis : AXIS_REF; fbPower : MC_Power; arb : FB_Arbiter; jog : MC_Jog; mRemote : MC_MoveAbsolute; mAuto : MC_MoveRelative; bMan, bAut, bRem : BOOL; tr : F_TRIG; bBusy : BOOL;
END_VAR
//--
Axis.ReadStatus();
fbPower(Axis := Axis, Enable := TRUE, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
tr(CLK := (arb.eOwner = E_Owner.Manual AND bMan) OR (arb.eOwner = E_Owner.Auto AND mAuto.Busy) OR (arb.eOwner = E_Owner.Remote AND mRemote.Busy));
arb(bReqManual := bMan, bReqAuto := bAut, bReqRemote := bRem, bRelease := tr.Q AND Axis.Status.NotMoving OR (arb.eOwner = E_Owner.Manual AND NOT bMan AND Axis.Status.NotMoving));
jog(Axis := Axis, JogForward := bMan AND arb.eOwner = E_Owner.Manual, Mode := E_JogMode.MC_JOGMODE_CONTINOUS, Velocity := 20.0, Acceleration := 500.0, Deceleration := 500.0);
mAuto(Axis := Axis, Execute := arb.eOwner = E_Owner.Auto, Distance := 10.0, Velocity := 100.0);
mRemote(Axis := Axis, Execute := arb.eOwner = E_Owner.Remote, Position := 50.0, Velocity := 100.0);
''', libs=['Tc2_MC2'])
    x.test([('三方同时发令：手动胜出，另外两方各有拒绝原因', [({}, 5, {}), ({'bMan': True, 'bAut': True, 'bRem': True}, 30, {'arb.eOwner': 1, 'arb.sRejManual': '', 'arb.sRejAuto': 'owner 1', 'arb.sRejRemote': 'owner 1', 'mAuto.Busy': False, 'mRemote.Busy': False}),
                                       ({'bMan': False}, 40, {'arb.eOwner': 0, 'Axis.Status.NotMoving': True, 'arb.nGrant': 1})]),
            ('释放后没有残留触发，新的上升沿才有效', [({}, 5, {}), ({'bAut': True, 'bRem': True}, 60, {'arb.eOwner': 0, 'arb.sRejRemote': 'owner 2', 'Axis.NcToPlc.ActPos': 10.0}), ({}, 50, {'Axis.NcToPlc.ActPos': 10.0}), ({'bRem': False}, 2, {}), ({'bRem': True}, 90, {'Axis.NcToPlc.ActPos': 50.0, 'arb.nGrant': 2})])], program='PRG_A')
    g = x.call('plc_callgraph', project=x.plc)
    x.ok('FB_Arbiter' in str(g), '所有权只在一个功能块里转移，可由调用图核对')


@q('A04', 'src sim', left=XAE)
def a04(x):
    x.motion(4, parts=['nc', 'visu', 'scope'])
    v = x.call('visu_check', project=x.plc, index=True)
    cross = [(i['symbol'], u['visu']) for i in v['index'] for u in i['used_by'] for m in [re.match(r'GVL_Motion\.st(?:Cmd|Par|State)(\d)\.', i['symbol'])] if m and not re.match(rf'Visu_Axis{m[1]}(_|$)', u['visu'])]
    x.ok(not cross and v['check']['error'] == 0, '四轴映射矩阵：每个画面只绑定自己的轴' + str(cross[:3]))
    m = x.call('xae_mapping')['links']
    x.ok(all(re.search(r'stAxis(\d)', l['var_a'])[1] == re.search(r'Axis (\d)\^', l['owner_b'])[1] for l in m), 'PLC 轴 1 到 4 与 NC 轴 1 到 4 一一对应')
    on = {f'GVL_Motion.stCmd{i}.Power.bExecute': True for i in range(1, 5)}
    x.test([('改轴 2 的参数并定位，其余三轴不动', [(on, 10, {}), ({'GVL_Motion.stPar2.fPosition': 30.0, 'GVL_Motion.stPar2.fVelocity': 400.0, 'GVL_Motion.stCmd2.MoveAbs.bExecute': True}, 250,
             {'GVL_Motion.stState2.fActPos': 30.0, 'GVL_Motion.stState1.fActPos': 0.0, 'GVL_Motion.stState3.fActPos': 0.0, 'GVL_Motion.stState4.fActPos': 0.0, 'GVL_Motion.stPar1.fPosition': 360.0, 'GVL_Motion.stPar3.fPosition': 360.0}, {'tolerance': 0.001})])], program='PRG_Nc')
    f = x.files()['PRG_Nc']
    x.call('plc_edit', file=f, edits=[{'op': 'replace', 'old': 'stPar := GVL_Motion.stPar3', 'new': 'stPar := GVL_Motion.stPar2'}])            # the counterexample
    use = {n: {h['line'] for h in x.call('plc_xref', project=x.plc, name=f'GVL_Motion.stPar{n}')['hits'] if h['object'] == 'PRG_Nc'} for n in (2, 3)}
    x.ok(len(use[2]) == 2 and not use[3], '串轴反例：参数 2 被两根轴使用、参数 3 没人用，交叉引用能发现')


@q('A05', 'src sim', left='真实驱动器掉站和恢复的时序')
def a05(x):
    x.write('''
FUNCTION_BLOCK FB_ModeGuard
VAR_INPUT
    bComOk : BOOL; nModeDisplay : SINT; nModeWanted : SINT; bLimitOk : BOOL; bAuthorize : BOOL; bEnableReq : BOOL;
END_VAR
VAR_OUTPUT
    bLocked : BOOL := TRUE; bPower : BOOL; sMode : STRING(12) := 'unknown'; bModeKnown : BOOL; sMissing : STRING(40);
END_VAR
VAR
    rtAuth : R_TRIG; nSame : INT; nOld : SINT; bAuth : BOOL;
END_VAR
//--
rtAuth(CLK := bAuthorize);
IF NOT bComOk THEN bLocked := TRUE; bAuth := FALSE; nSame := 0; END_IF          // 掉线：模式未知，旧授权作废
IF bComOk AND nModeDisplay = nOld THEN nSame := MIN(nSame + 1, 100); ELSE nSame := 0; END_IF
nOld := nModeDisplay;
bModeKnown := bComOk AND nSame >= 5;
IF NOT bModeKnown THEN sMode := 'unknown';
ELSE CASE nModeDisplay OF 8: sMode := 'CSP'; 9: sMode := 'CSV'; 10: sMode := 'CST'; ELSE sMode := 'other'; END_CASE END_IF     // 只显示读回值
IF rtAuth.Q AND bModeKnown THEN bAuth := TRUE; END_IF
sMissing := '';
IF NOT bModeKnown THEN sMissing := 'mode'; ELSIF nModeDisplay <> nModeWanted THEN sMissing := 'mode differs'; ELSIF NOT bLimitOk THEN sMissing := 'speed limit'; ELSIF NOT bAuth THEN sMissing := 'authorisation'; END_IF
bLocked := sMissing <> '';
bPower := bEnableReq AND NOT bLocked;
''')
    x.test([('CST 中掉线后重连：不显示旧模式，逐项放行', [({'bComOk': True, 'nModeDisplay': 10, 'nModeWanted': 10, 'bLimitOk': True, 'bEnableReq': True}, 8, {'sMode': 'CST', 'bPower': False, 'sMissing': 'authorisation'}), ({'bAuthorize': True}, 2, {'bPower': True}),
              ({'bComOk': False}, 1, {'sMode': 'unknown', 'bPower': False, 'bLocked': True}), ({'bComOk': True}, 2, {'sMode': 'unknown', 'bPower': False}), ({}, 8, {'sMode': 'CST', 'bPower': False, 'sMissing': 'authorisation'}),
              ({'bAuthorize': False}, 1, {}), ({'bAuthorize': True, 'bLimitOk': False}, 2, {'bPower': False, 'sMissing': 'speed limit'}), ({'bLimitOk': True}, 1, {'bPower': True})]),
            ('实际模式与要求不一致：不放行', [({'bComOk': True, 'nModeDisplay': 8, 'nModeWanted': 10, 'bLimitOk': True, 'bEnableReq': True, 'bAuthorize': True}, 10, {'sMode': 'CSP', 'bPower': False, 'sMissing': 'mode differs'})])], fb='FB_ModeGuard')


@q('A06', 'src sim data', left='真实曲线用 scope_record 和 scope_export 采集')
def a06(x):
    x.write('''
PROGRAM PRG_T
VAR
    Axis : AXIS_REF; fbPower : MC_Power; mv : MC_MoveAbsolute; bGo : BOOL; fTarget : LREAL := 100.0; fRequest, fSet, fAct, fLag : LREAL;
END_VAR
//--
Axis.ReadStatus();
fbPower(Axis := Axis, Enable := TRUE, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
mv(Axis := Axis, Execute := bGo, Position := fTarget, Velocity := 100.0, Acceleration := 500.0, Deceleration := 500.0);
IF bGo THEN fRequest := fTarget; END_IF
fSet := Axis.NcToPlc.SetPos; fAct := Axis.NcToPlc.ActPos; fLag := fSet - fAct;
''', libs=['Tc2_MC2'])
    r = x.test([('定位 100', [({'Axis._fLagT': 0.01}, 5, {}), ({'bGo': True}, 150, {'mv.Done': True})])], program='PRG_T', record=['fRequest', 'fSet', 'fAct'])
    a = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, report=True, analyses=[{'type': 'tracking', 'cmd': 'fSet', 'fb': 'fAct'}, {'type': 'tracking', 'cmd': 'fRequest', 'fb': 'fAct'}])['analyses']
    x.ok(0.5 < a[0]['result']['max_abs'] < 1.5 and a[1]['result']['max_abs'] > 90, '跟随误差要用轨迹算：约 1；拿最终目标算会得到 100，是错误用法')
    s = x.call('scope_create', project=x.plc, name='Move', charts=[{'name': 'Position', 'signals': [{'symbol': 'PRG_T.fRequest'}, {'symbol': 'PRG_T.fSet'}, {'symbol': 'PRG_T.fAct'}]}])
    x.ok(len(x.call('scope_read', file=s['file'])['charts'][0]['signals']) == 3, '三条曲线在同一张 YT 图里')


@q('A07', 'src xae', left='4024.53 上的真实独立构建', nxt='在装有 4024.53 的 XAE 中用 build_test_copy 编译降级副本')
def a07(x):
    x.write("""
PROGRAM PRG_New
VAR
    Axis : AXIS_REF; fbP : MC_Power; g : MC_GearInVelo; bCam : BOOL; Slave : AXIS_REF;
END_VAR
//--
Axis.ReadStatus(); Slave.ReadStatus();
fbP(Axis := Axis, Enable := bCam);
g(Master := Axis, Slave := Slave, Execute := bCam);
""", libs=['Tc2_MC2'])
    keep = x.call('project_audit', project=x.sln, save=True)
    names = x.call('mc_reference', target='3.1.4024.53')['not_in_target']
    x.ok(len(names) == 3, '高版本才有的指令：' + '、'.join(names))
    x.ok(all(x.call('mc_reference', name=n, target='3.1.4024.53')['in_target'] is False for n in names), '每条都能查到从哪个版本开始有')
    a, n = x.sln, x.n
    x.project(name='Q_A07_down')
    d = x.call('plc_compare', before=a, after=x.sln)
    x.ok(d, '原副本与降级副本的差异按对象列出')
    au = x.call('project_audit', project=x.sln, baseline=keep['saved'].split('/')[-1])
    x.ok(au['compare']['removed'] and au['compare']['same_source'] is False, '文件级差异和库版本差异可列出')
    x.call('xae_open', solution=x.sln)
    b = x.call('xae_build', clean=True)
    x.ok(b['success'] and b['evidence'] == 'MOCK', '降级副本独立构建（模拟的 XAE）')


@q('A08', 'src sim', left='现场目标标识要在接入时填写')
def a08(x):
    x.motion(1, parts=['nc', 'servo'])
    x.test([('仿真配置：使能后真实输出仍为 0', [({'GVL_Motion.stServoCmd.bEnable': True}, 60, {'GVL_Motion.stServoState.bOperational': True, 'GVL_Servo.nControlWord': 0, 'GVL_Servo.nTargetTorque': 0})]),
            ('使能后不能切到真实驱动器', [({'GVL_Motion.stServoCmd.bEnable': True}, 60, {}), ({'GVL_Motion.bSimulation': False}, 3, {'GVL_Motion.bSimulation': True, 'GVL_Servo.nControlWord': 0})])], program='PRG_Drive', cycle_ms=2)
    x.call('plc_project_settings', project=x.plc, compiler_defines=['SIM'])
    x.write("""
FUNCTION F_TargetAllowed : BOOL
VAR_INPUT
    sTarget : STRING(23);
END_VAR
//--
{IF defined (SIM)}
F_TargetAllowed := sTarget = 'DEMO';           // 演示版只认演示目标
{ELSE}
F_TargetAllowed := sTarget <> 'DEMO' AND sTarget <> '';
{END_IF}
PROGRAM PRG_Tgt
VAR
    s : STRING(23) := 'LINE1'; bOk : BOOL;
END_VAR
//--
bOk := F_TargetAllowed(s);
""")
    x.test([('演示版：现场目标不放行', [({}, 1, {'bOk': False}), ({'s': 'DEMO'}, 1, {'bOk': True})])], program='PRG_Tgt', title='编译定义 SIM')
    x.call('plc_project_settings', project=x.plc, compiler_defines=['REAL'])
    x.test([('接入版：演示目标不放行', [({}, 1, {'bOk': True}), ({'s': 'DEMO'}, 1, {'bOk': False})])], program='PRG_Tgt', title='编译定义 REAL')
    x.ok(x.err('xae_set_target', netid='5.9.9.9.1.1')['code'], '没有在配置里登记的现场目标不能设置')


MINI = """
FUNCTION_BLOCK FB_Clamp
VAR_INPUT
    bClose, bClosed : BOOL;
END_VAR
VAR_OUTPUT
    bValve, bError : BOOL;
END_VAR
VAR
    ton1 : TON;
END_VAR
//--
bValve := bClose AND NOT bError;
ton1(IN := bValve AND NOT bClosed, PT := T#100MS);
%s
"""


@q('A09', 'src sim data', left='现场快照里没有的变量保持未知')
def a09(x):
    x.write(MINI % 'bError := ton1.Q;')                      # the fault is lost again in the next cycle
    log = x.csv('field.csv', ['Time [s]', 'bClose', 'bClosed', 'bError'], [(round(i * 0.01, 3), int(i >= 5), 0, int(i == 16)) for i in range(40)])
    ev = x.call('signal_analyze', file=log, simulated=True, analyses=[{'type': 'events', 'columns': ['bClose', 'bClosed', 'bError']}])['analyses'][0]['result']
    x.ok([(e['signal'], e['t']) for e in ev['events']][:2] == [('bClose', 0.05), ('bError', 0.16)], '从日志得到注入时间线：0.05 秒夹紧，0.16 秒报警只持续一个周期')
    steps = [{'id': '01', 'title': '到位信号一直不来：报警要保持', 'steps': [{'set': {}, 'cycles': 5}, {'set': {'bClose': True}, 'cycles': 13, 'expect': {'bError': True, 'bValve': False}}]}]
    r = x.call('st_test', project=x.plc, fb='FB_Clamp', cases=steps, save_as=x.ws + '/tests/clamp.json')
    x.ok(r['result'] != 'PASS', '最小案例复现了故障：' + str(r['cases'][0].get('failed') or r['cases'][0].get('step') or '')[:120])
    x.write(MINI % 'IF ton1.Q THEN bError := TRUE; END_IF')
    x.ok(x.call('st_test', project=x.plc, test=x.ws + '/tests/clamp.json')['result'] == 'PASS', '同一个脚本在修复后通过')
    x.note('最小变量集：bClose、bClosed、bValve、bError；气压和阀反馈在日志里没有，标为未知')


@q('A10', 'src xae', left='另一台工控机上的真实打开和检查；许可证在那台机器上读', nxt='把压缩包和检查结果拷到离线机后运行 project_audit(baseline)')
def a10(x):
    x.project()
    a = x.call('project_audit', project=x.sln, save=True)
    x.ok(any('没有固定版本' in f['message'] for f in a['findings']['库版本']), '依赖和没有固定的库版本已列出')
    z = x.call('workspace_export', workspace=x.ws)
    x.call('xae_open', solution=x.sln)
    t = x.call('tc_save_archive', file_name='handover')
    x.ok(z and t['file'].endswith('.tszip'), '整个方案 zip 和 TwinCAT 归档都已生成')
    x.ok('beside_the_twincat_project' in a['archive_scope'] and 'TwinCAT 授权' in a['archive_scope']['not_in_any'], '写明归档不含的内容：授权、ESI、驱动器参数')
    b = x.call('project_audit', project=x.sln, baseline=a['saved'].split('/')[-1])
    x.ok(b['compare']['same_source'], '换电脑后可用指纹核对源文件没有变化')
    x.ok(x.err('xae_activate'), '恢复过程不会激活：激活工具在离线模式下不开放')


# ------------------------------------------------------------------ B
@q('B01', 'svc xae', left='真实电脑上的读数', nxt='在离线机运行 twincat_environment；PLC 编译器版本看第一次编译的输出')
def b01(x):
    x.project()
    x.call('xae_open', solution=x.sln)
    v = {i['item']: i for i in x.call('twincat_environment', project=x.sln)['versions']}
    x.ok(all(i.get('source') for i in v.values()) and v['Remote Manager 当前选中']['value'] == '3.1.4024.53' and v['Remote Manager 可选版本']['value'] == ['3.1.4024.53', '3.1.4024.79'], '每个版本都写明来源，4024.53 和 4024.79 分开列')
    x.ok(v['PLC 编译器']['value'] is None and '不推断' in v['PLC 编译器']['source'] and v['XAE Shell']['value'] is None, '读不到的项目写空，不从文件夹名推断')


@q('B02', 'svc', left='真实 Windows 桌面')
def b02(x):
    from lib import fs
    x.project(name='B02a'); one = x.sln
    x.project(name='B02b'); two = x.sln
    d = x.k.desk
    d.add(601, str(fs.resolve(one)[1])); d.add(602, str(fs.resolve(two)[1]))
    r = x.call('xae_open', solution=two)
    x.ok(r['pid'] == 602 and x.k.n('launches') == 0, '两个同名方案：按绝对路径接到正确的窗口')
    x.k.fresh()
    d.add(601); d.add(602)
    e = x.err('xae_open', solution=two)
    x.ok(e['code'] == 'XAE_AMBIGUOUS' and len(e['candidates']) == 2 and x.k.n('opens') == 0, '分不清时列出候选，什么都不写')
    d.add(603, 'D:\\Factory\\JointSampleDemo.sln')
    x.ok(x.err('xae_start', pid=603)['code'] == 'XAE_OTHER_PROJECT', '工作区以外的工程不接管')


@q('B03', 'svc', left='真实 COM 绑定；TcAutomation.exe 在离线机上检查')
def b03(x):
    s = x.call('service_check')
    x.ok([l['layer'] for l in s['layers']][:4] == ['Python', '依赖', '配置', '文件夹'] and s['unknown'], '从 Python 到 XAE 逐层探测，没有检查的层写 UNKNOWN')
    x.project(); x.call('xae_open', solution=x.sln)
    x.ok('interop' in x.call('xae_helpers'), '互操作库和类型化辅助是否可用')
    st = x.call('xae_status')
    x.ok(st['layers']['dte_answers'] == 'ok' and x.call('xae_tree', path='TIPC'), '最小只读命令有回执')
    x.k.desk.change(st['pid'], state='dialog')
    st = x.call('xae_status')
    x.ok(st['layers']['window'] == 'dialog', '软件开着但不执行命令：指出被对话框挡住')


@q('B04', 'src xae', left=XAE)
def b04(x):
    r = x.call('tc_new_project', name='B04')
    x.sln, x.ws = r['solution_rel'], 'workspace/B04'
    x.plc = 'workspace/B04/DemoMachine/PLC1/PLC1.plcproj'
    x.write("""
TYPE ST_B4 :
STRUCT
    a : INT;
END_STRUCT
END_TYPE
GVL GVL_B4
VAR_GLOBAL
    st : ST_B4;
END_VAR
""", libs=['Tc2_MC2'])
    f = x.files()
    x.ok({'MAIN', 'GVL_B4', 'ST_B4'} <= set(f), '对象路径读回：' + f['GVL_B4'])
    x.ok(x.call('plc_task_file', project=x.plc)['tasks'][0]['calls'] == ['MAIN'], 'MAIN 挂在任务上')
    x.ok(x.err('plc_write_object', project=x.plc, kind='GVL', name='GVL_B4', declaration='VAR_GLOBAL\nEND_VAR')['code'] == 'OBJECT_EXISTS' and x.err('tc_new_project', name='B04')['code'] == 'OBJECT_EXISTS', '重复执行不会产生同名对象')
    x.call('xae_open', solution=x.sln, force=True)
    x.ok(x.call('xae_build')['success'], '重开后编译成功（模拟的 XAE）')


@q('B05', 'src xae', left='真实库管理器里的解析结果')
def b05(x):
    x.project(); x.call('plc_library', project=x.plc, action='add', name='Tc2_MC2')
    p = x.call('project_audit', project=x.sln)['versions']['plc'][0]['libraries']
    x.ok({'Tc2_Standard', 'Tc2_System', 'Tc2_MC2'} <= {l['name'] for l in p} and all('floating' in l for l in p), '工程请求的版本：是否为“始终最新”逐个列出')
    x.call('xae_open', solution=x.sln)
    r = x.call('plc_library_lock', action='list')['references']
    x.ok(r[0]['version'] and 'resolved' in r[0], '占位符实际解析到的版本：' + '、'.join(f'{i["name"]} {i["version"]}' for i in r))
    i = x.call('plc_libraries_installed', filter='Tc2_')
    x.ok(i['libraries'] and i['repositories'], '本机已安装的版本和库仓库位置')


@q('B06', 'doc xae', left='离线机上实际安装的 Tc2_MC2 版本', nxt='在离线机用 plc_library_types 逐个核对成员')
def b06(x):
    r = x.call('mc_reference')
    x.ok(len(r['groups']) == 17 and r['types'], f'手册候选：{r["count"]} 条指令分 {len(r["groups"])} 组，{len(r["types"])} 个类型另列')
    s = x.call('plc_library_search', library='Tc2_MC2', limit=200)
    x.ok(s['items'], f'库里的公开对象：{s["matched"]} 个')
    x.project(); x.call('plc_library', project=x.plc, action='add', name='Tc2_MC2')
    x.call('xae_open', solution=x.sln)
    t = x.call('plc_library_types', library='Tc2_MC2', types=['MC_Power', 'MC_NotThere'])['types']
    x.ok(t[0]['exists'] and not t[1]['exists'], '本机有没有、成员是否一致由编译结果证明')


@q('B07', 'svc xae', left='真实安装和许可证')
def b07(x):
    l = x.call('tc_license_info')
    x.ok(l.get('available') is False or 'licenses' in l, '许可证单独一层：读不到时写明，不当成“没有许可”')
    e = x.call('twincat_environment')
    s = {i['layer']: i['result'] for i in x.call('service_check')['layers']}
    x.ok(e['xae_found'] is False and s['ADS'] == 'UNKNOWN', '工程编辑（XAE）、运行（ADS、运行时）分开给结论')
    r = x.raw('scope_export', file='projects/none.svdx')
    x.ok(r.get('code'), '导出一层：缺导出程序或文件时有明确代码 ' + str(r.get('code')))
    x.ok(x.call('plc_reference', query='TF3300')['count'] >= 1, '所需授权编号可查')


@q('B08', 'src xae', left=XAE)
def b08(x):
    x.project(); x.call('xae_open', solution=x.sln)
    x.call('plc_library_lock', action='freeze')
    r = x.call('plc_library_lock', action='list')['references']
    x.ok(all(i['resolved'] for i in r), '占位符已固定到当前版本')
    x.call('plc_library', project=x.plc, action='add', name='Tc3_NotHere', version='9.9.9.9')
    a = x.call('project_audit', project=x.sln)
    lib = {l['name']: l for l in a['versions']['plc'][0]['libraries']}
    x.ok(lib['Tc3_NotHere']['version'] == '9.9.9.9' and not lib['Tc3_NotHere']['floating'], '缺少的库按请求版本列出，不会换成别的版本')
    i = x.call('plc_libraries_installed', filter='Tc3_NotHere')
    x.ok(i['matched'] == 0, '本机确实没有这个库')


@q('B09', 'src', left=XAE)
def b09(x):
    from lib import fs
    x.project()
    base = fs.resolve(x.sln)[1].parent
    (base / '中文 目录').mkdir()
    for n in ('JointSampleDemo', 'JointSampleDemo.sln'):
        (base / n).rename(base / '中文 目录' / n)
    x.sln, x.plc = f'{x.ws}/中文 目录/JointSampleDemo.sln', f'{x.ws}/中文 目录/JointSampleDemo/PLC1/PLC1.plcproj'
    p = fs.resolve(x.plc)[1]
    t = p.read_text(encoding='utf-8-sig')
    p.write_text(t.replace('<ItemGroup>', '<ItemGroup><None Include="pic\\logo.png" /><None Include="C:\\Old\\Line\\recipe.xml" />', 1), encoding='utf-8')
    f = x.call('project_audit', project=x.sln)['findings']
    x.ok('绝对路径' in f and any('logo.png' in i['message'] for i in f.get('缺文件', [])), '绝对路径残留和缺少的图片都列出')
    p.write_text(t, encoding='utf-8')
    f = x.call('project_audit', project=x.sln)['findings']
    x.ok('绝对路径' not in f and '缺文件' not in f, '带中文和空格的目录：改正后没有残留')
    x.call('xae_open', solution=x.sln)
    x.ok(x.call('xae_build')['success'], '副本能独立编译（模拟的 XAE）')


@q('B10', 'svc', left='真实 Windows 桌面上的窗口行为')
def b10(x):
    x.project(); x.call('xae_open', solution=x.sln)
    pid, d = x.call('xae_status')['pid'], x.k.desk
    seen = {}
    for s in ('minimized', 'dialog', 'visible'):
        d.change(pid, state=s); seen[s] = x.call('xae_status')['layers']['window']
    x.ok(seen == {'minimized': 'minimized', 'dialog': 'dialog', 'visible': 'visible'}, '最小化、对话框、正常三种状态分开')
    d.change(pid, state='dialog')
    n = len(d.shown)
    x.call('xae_dialog', action='read')
    x.ok(x.call('xae_status')['layers']['window'] == 'dialog' and len(d.shown) == n, '对话框只读取文字，不自动按')
    d.close(pid)
    x.ok(x.err('xae_build')['code'] in ('XAE_CLOSED', 'XAE_NOT_STARTED') and x.k.n('launches') == 1, '进程退出：明确报告，不自己重启')
    x.ok(x.call('why_slow'), '时间线说明慢在哪一步、有没有重复启动')


@q('B11', 'src xae', left=XAE)
def b11(x):
    x.project()
    a = x.call('project_audit', project=x.sln)['fingerprint']
    main = x.files()['MAIN']
    good = x.call('plc_read', file=main)['implementation']
    x.call('xae_open', solution=x.sln)
    r = x.raw('plc_change', project=x.sln, changes=[{'op': 'write', 'kind': 'GVL', 'name': 'GVL_Bad', 'declaration': 'VAR_GLOBAL\n    n : INT;\nEND_VAR'}, {'op': 'update', 'file': main, 'implementation': good + '\nnMissing := 1;'}])
    x.ok('nMissing' in str(r), '批量编辑后编译失败，错误定位到变量')
    h = x.call('workspace_history', workspace=x.ws)['steps']
    x.ok('GVL_Bad' in str(h) and 'MAIN' in str(h), '修改清单按步骤列出')
    x.call('workspace_undo', workspace=x.ws, steps=len(h))
    x.ok(x.call('project_audit', project=x.sln)['fingerprint'] == a, '回滚后指纹与修改前完全相同')
    x.ok(x.call('xae_build')['success'], '回滚后重新编译成功（模拟的 XAE）')
