"""Module Q: faults and recovery. Everything is replayed offline; the safety system is only read."""
from bank import q

SITE = '真实安全系统、驱动器和机械的现场验收'
GUARD = """
FUNCTION_BLOCK FB_Motion
VAR_INPUT
    bEstopOk, bDoorOk, bDriveOk, bAck, bEnable, bStart : BOOL;
END_VAR
VAR_OUTPUT
    bPower, bMove : BOOL; nMoves : UDINT; sReason : STRING(40);
END_VAR
VAR
    fbPermit : FB_StartPermit; rStart, rEnable : R_TRIG; nAsked : UDINT;
END_VAR
//--
fbPermit.aOk[1] := bEstopOk; fbPermit.aOk[2] := bDoorOk; fbPermit.aOk[3] := bDriveOk;
fbPermit(nUsed := 3, bRequest := bAck); rStart(CLK := bStart); rEnable(CLK := bEnable);
IF NOT fbPermit.bPermit THEN
    bPower := FALSE; bMove := FALSE;
    IF rStart.Q THEN sReason := 'no permission'; END_IF
    RETURN;
END_IF
IF rEnable.Q THEN bPower := TRUE; END_IF
bPower := bPower AND bEnable;
IF rStart.Q THEN
    IF bPower THEN bMove := TRUE; nMoves := nMoves + 1; nAsked := fbPermit.nGrant; sReason := ''; ELSE sReason := 'not enabled'; END_IF
END_IF
bMove := bMove AND bPower AND bStart AND nAsked = fbPermit.nGrant;
"""


def permit(x):
    x.project()
    s = x.call('plc_snippet', kind='start_permit')
    x.call('plc_change', project=x.plc, changes=[{'op': 'write', 'kind': 'FUNCTION_BLOCK', 'name': s['name'], 'declaration': s['declaration'], 'implementation': s['implementation']}], build=False)


@q('Q01', 'src sim', left=SITE, nxt='用工位的安全回路图核对每一项条件的来源')
def q01(x):
    permit(x)
    allok = {f'aOk[{i}]': True for i in range(1, 7)}
    names = ['急停', '门', '驱动', '反馈', '限位', '手动授权']
    x.test([(f'缺“{n}”：拒绝并指出第 {i} 项', [({**allok, 'nUsed': 6, f'aOk[{i}]': False}, 1, {}), ({'bRequest': True}, 1, {'bPermit': False, 'nRefused': i, 'nMissing': 1 << (i - 1)})]) for i, n in enumerate(names, 1)]
           + [('条件齐全：许可，再逐个撤销都立即收回', [({**allok, 'nUsed': 6}, 1, {'bReady': True}), ({'bRequest': True}, 1, {'bPermit': True, 'nGrant': 1})] + [y for i in range(1, 7) for y in (({f'aOk[{i}]': False}, 1, {'bPermit': False, 'nLostBy': i}), ({f'aOk[{i}]': True, 'bRequest': False}, 1, {'bPermit': False}), ({'bRequest': True}, 1, {'bPermit': True}))]),
              ('上电时按钮已按下：不算请求', [({**allok, 'nUsed': 6, 'bRequest': True}, 20, {'bPermit': False, 'bReady': True})]), ('没有配置条件：不许可', [({'nUsed': 0}, 1, {}), ({'bRequest': True}, 1, {'bPermit': False})])], fb='FB_StartPermit')


@q('Q02', 'doc calc', left='安全系统的风险评估、性能等级计算和验证', block='安全功能不能由普通程序或离线检查证明', nxt='由安全负责人按风险评估签字')
def q02(x):
    from lib import fs
    r = x.call('mc_reference', name='MC_Power')
    x.ok(r, '软件使能的说明：MC_Power 只是控制器功能')
    rel = x.tsproj(axes=['A1'])
    x.ok(x.call('safety_read', file=rel)['projects'] == [], '普通工程没有安全工程时，工具说明没有，不推断 STO 状态')
    base = fs.resolve(rel)[1].parent / 'Safe'
    (base / 'G1').mkdir(parents=True)
    (base / 'Safe.splcproj').write_text('<Project xmlns="http://schemas.microsoft.com/developer/msbuild/2003"><ItemGroup><Compile Include="G1\\G1.sal"/></ItemGroup></Project>', encoding='utf-8')
    (base / 'G1' / 'G1.sal').write_text('<safetyApplication Crc="1"><networks><n><Network networkName="Estop"><functionBlocks><networkHasFunctionBlocks><fBEstop instanceName="FBEstop1" functionName="safeEstop"><inPort name="EStopIn1" deactivate1="Break Contact (NC)"/></fBEstop></networkHasFunctionBlocks></functionBlocks></Network></n></networks></safetyApplication>', encoding='utf-8')
    s = x.call('safety_read', file=str(rel).rsplit('/', 1)[0] + '/Safe/Safe.splcproj')
    x.ok(s['projects'][0]['groups'][0]['function_blocks'][0]['type'] == 'safeEstop', '安全工程只读列出：急停功能块在安全系统里')
    import common as c
    x.ok([n for n in c.TOOLS if 'safety' in n] == ['safety_read'], '没有修改安全工程的工具')
    x.note('职责：受控停车和使能由 PLC 程序负责；切断转矩（STO）、安全限速和急停由认证的安全系统负责；普通 FB 不能作为安全功能')


@q('Q03', 'src sim', left=SITE)
def q03(x):
    permit(x)
    x.write(GUARD)
    ready = [({'bEstopOk': True, 'bDoorOk': True, 'bDriveOk': True}, 1, {}), ({'bAck': True}, 1, {}), ({'bAck': False, 'bEnable': True}, 1, {'bPower': True}), ({'bStart': True}, 5, {'bMove': True, 'nMoves': 1})]
    x.test([(f'{n}断开再恢复：命令保持为真也不会动', ready + [({s: False}, 1, {'bPower': False, 'bMove': False}), ({s: True}, 100, {'bPower': False, 'bMove': False, 'nMoves': 1}),
              ({'bAck': True}, 100, {'bPower': False, 'bMove': False, 'nMoves': 1}), ({'bEnable': False, 'bStart': False, 'bAck': False}, 1, {}), ({'bEnable': True}, 1, {'bPower': True, 'bMove': False}), ({'bStart': True}, 1, {'bMove': True, 'nMoves': 2})]) for n, s in (('急停', 'bEstopOk'), ('防护门', 'bDoorOk'))]
           + [('没有授权时启动被拒绝并说明', [({'bEstopOk': True, 'bDoorOk': True, 'bDriveOk': True, 'bEnable': True}, 1, {}), ({'bStart': True}, 1, {'bMove': False, 'sReason': 'no permission'})])], fb='FB_Motion')


@q('Q04', 'src sim', left='抱闸实测、负载重力矩和垂直轴的现场验证', block='抱闸是否真的夹住、重力风险不能离线确认', nxt='现场由机械和安全人员单独审查抱闸')
def q04(x):
    x.write("""
FUNCTION_BLOCK FB_VerticalAxis
VAR_INPUT
    bPowerOk, bBrakeKnown, bBrakeClosed, bModeKnown, bPosValid, bHuman : BOOL; fPos, fLastPos, fDropLimit : LREAL;
END_VAR
VAR_OUTPUT
    bAllow : BOOL; nBlock : WORD; bReleaseBrake, bEnable : BOOL; nState : INT;
END_VAR
VAR
    r : R_TRIG; t : TON;
END_VAR
//--
nBlock := 0;
nBlock.0 := NOT bPowerOk; nBlock.1 := NOT bBrakeKnown; nBlock.2 := bBrakeKnown AND NOT bBrakeClosed AND nState = 0; nBlock.3 := NOT bModeKnown; nBlock.4 := NOT bPosValid;
nBlock.5 := bPosValid AND ABS(fPos - fLastPos) > fDropLimit AND nState = 0;
r(CLK := bHuman);
IF nBlock <> 0 THEN nState := 0; END_IF
CASE nState OF
0: bEnable := FALSE; bReleaseBrake := FALSE; t(IN := FALSE); IF nBlock = 0 AND r.Q THEN nState := 10; END_IF
10: bEnable := TRUE; t(IN := TRUE, PT := T#200MS); IF t.Q THEN t(IN := FALSE); nState := 20; END_IF   // torque first, then the brake
20: bReleaseBrake := TRUE;
ELSE nState := 0;
END_CASE
bAllow := nBlock = 0;
""")
    ok = {'bPowerOk': True, 'bBrakeKnown': True, 'bBrakeClosed': True, 'bModeKnown': True, 'bPosValid': True, 'fDropLimit': 0.5}
    x.test([('先建立转矩，再松抱闸', [(ok, 1, {'bAllow': True}), ({'bHuman': True}, 10, {'bEnable': True, 'bReleaseBrake': False}), ({}, 20, {'bReleaseBrake': True})])]
           + [(n, [({**ok, **s}, 5, {'bAllow': False, 'nBlock': b}), ({'bHuman': True}, 50, {'bEnable': False, 'bReleaseBrake': False})]) for n, s, b in
              (('抱闸状态未知', {'bBrakeKnown': False}, 2), ('抱闸没有闭合', {'bBrakeClosed': False}, 4), ('驱动模式未确认', {'bModeKnown': False}, 8), ('位置无效', {'bPosValid': False}, 16), ('断电期间下滑超过限值', {'fPos': -1.0}, 32))]
           + [('失电后恢复：不会自动使能', [(ok, 1, {}), ({'bHuman': True}, 40, {'bReleaseBrake': True}), ({'bPowerOk': False}, 1, {'bEnable': False, 'bReleaseBrake': False}), ({'bPowerOk': True}, 300, {'bEnable': False, 'bReleaseBrake': False})])], fb='FB_VerticalAxis')


@q('Q05', 'src sim data', left='真实编码器和限位开关')
def q05(x):
    x.write("""
FUNCTION_BLOCK FB_AxisWatch
VAR_INPUT
    bValid, bMoving, bLimit, bReset : BOOL; fPos, fTarget, fMin, fMax, fStepMax : LREAL;
END_VAR
VAR_OUTPUT
    bLost, bJump, bTarget, bLimitHit, bStop : BOOL; nFirst : INT; fLastGood : LREAL; nCycle : UDINT; nAt : UDINT;
END_VAR
VAR
    bHave : BOOL;
END_VAR
//--
nCycle := nCycle + 1;
IF bReset THEN bLost := FALSE; bJump := FALSE; bTarget := FALSE; bLimitHit := FALSE; nFirst := 0; bHave := FALSE; END_IF
IF NOT bValid THEN bLost := TRUE; bHave := FALSE;
ELSIF bHave AND ABS(fPos - fLastGood) > fStepMax THEN bJump := TRUE;
ELSE fLastGood := fPos; bHave := TRUE; END_IF
IF fTarget < fMin OR fTarget > fMax THEN bTarget := TRUE; END_IF
IF bMoving AND bLimit THEN bLimitHit := TRUE; END_IF
IF nFirst = 0 AND (bLost OR bJump OR bTarget OR bLimitHit) THEN
    nAt := nCycle; IF bLost THEN nFirst := 1; ELSIF bJump THEN nFirst := 2; ELSIF bTarget THEN nFirst := 3; ELSE nFirst := 4; END_IF
END_IF
bStop := nFirst <> 0;
""")
    p = {'bValid': True, 'fMin': 0.0, 'fMax': 360.0, 'fStepMax': 2.0, 'fPos': 10.0, 'fTarget': 20.0}
    x.test([('编码器失效：保留最后有效值', [(p, 1, {'bStop': False}), ({'fPos': 11.0}, 1, {}), ({'bValid': False, 'fPos': 0.0}, 5, {'bLost': True, 'bJump': False, 'nFirst': 1, 'fLastGood': 11.0, 'nAt': 3})]),
            ('相邻样本跳变', [(p, 1, {}), ({'fPos': 100.0}, 1, {'bJump': True, 'bLost': False, 'fLastGood': 10.0, 'nFirst': 2})]),
            ('目标超界', [({**p, 'fTarget': 400.0}, 1, {'bTarget': True, 'nFirst': 3})]),
            ('运动中触发限位', [({**p, 'bMoving': True}, 1, {}), ({'bLimit': True}, 1, {'bLimitHit': True, 'nFirst': 4})]),
            ('后来的原因不改首因，信号恢复不清锁存', [(p, 1, {}), ({'bValid': False}, 1, {}), ({'bValid': True, 'fPos': 90.0, 'bMoving': True, 'bLimit': True}, 3, {'nFirst': 1, 'bLimitHit': True}), ({'bLimit': False}, 5, {'bLost': True, 'bLimitHit': True, 'bStop': True}), ({'bReset': True}, 1, {'bStop': False})])], fb='FB_AxisWatch')
    f = x.csv('jump.csv', ['time_s', 'fPos', 'bValid'], [[i / 1000, 10 + i * 0.01 + (90.0 if i == 500 else 0.0), 1 if i < 800 else 0] for i in range(1000)])
    r = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'trigger', 'column': 'bValid', 'level': 0.5, 'edge': 'falling', 'pre': 0.1, 'post': 0.1}])['analyses'][0]['result']
    x.ok(abs(r['time'] - 0.8) < 0.002, '事件前后各 0.1 秒的数据可单独取出')
    x.ok(x.call('plc_snippet', kind='signal_capture')['implementation'], 'PLC 内的触发采集模板可用')


@q('Q06', 'sim src', left='真实总线、驱动器和 PLC 的重启顺序')
def q06(x):
    x.write("""
FUNCTION_BLOCK FB_Recover
VAR_INPUT
    bComm, bBusOp, bDriveOk, bPlcFresh, bRefOk, bAuth : BOOL;
END_VAR
VAR_OUTPUT
    nState : INT; nWait : INT; bEnableAllowed : BOOL; nLoss : UDINT;
END_VAR
VAR
    r : R_TRIG;
END_VAR
//--
r(CLK := bAuth);
nWait := 0;
IF NOT bComm THEN nWait := 1; ELSIF NOT bBusOp THEN nWait := 2; ELSIF NOT bDriveOk THEN nWait := 3; ELSIF NOT bRefOk THEN nWait := 4; END_IF
IF nWait <> 0 OR bPlcFresh THEN
    IF nState = 100 THEN nLoss := nLoss + 1; END_IF
    nState := nWait;
ELSIF nState <> 100 THEN
    nState := 50; IF r.Q THEN nState := 100; END_IF
END_IF
bEnableAllowed := nState = 100;
""")
    import itertools
    sig = {'通信': 'bComm', '总线': 'bBusOp', '驱动': 'bDriveOk'}
    up = {s: True for s in sig.values()} | {'bRefOk': True}
    run = [(up, 1, {'nState': 50}), ({'bAuth': True}, 1, {'nState': 100}), ({'bAuth': False}, 1, {'nState': 100})]
    cases = [('恢复顺序 ' + '→'.join(o), run + [({s: False for s in sig.values()}, 3, {'bEnableAllowed': False, 'nState': 1})] + [({sig[n]: True}, 3, {'bEnableAllowed': False}) for n in o] + [({}, 200, {'nState': 50, 'bEnableAllowed': False}), ({'bAuth': True}, 1, {'bEnableAllowed': True})]) for o in itertools.permutations(sig)]
    x.test(cases + [('PLC 重启：回到等待授权', run + [({'bPlcFresh': True}, 1, {'bEnableAllowed': False}), ({'bPlcFresh': False}, 100, {'nState': 50})]), ('驱动重启后参考丢失：等回零', run + [({'bDriveOk': False, 'bRefOk': False}, 2, {}), ({'bDriveOk': True}, 20, {'nState': 4})]),
                    ('授权信号一直为真：不算新授权', [({**up, 'bAuth': False}, 1, {}), ({'bAuth': True}, 1, {'nState': 100}), ({'bComm': False}, 1, {}), ({'bComm': True}, 100, {'bEnableAllowed': False})])], fb='FB_Recover')


@q('Q07', 'sim src svc', left='真实 PC 卡死和 PLC 停止的现场观察')
def q07(x):
    x.write("""
FUNCTION_BLOCK FB_Alive
VAR_INPUT
    nPcBeat, nPlcBeat : UDINT; bLink : BOOL; tLimit : TIME := T#500MS;
END_VAR
VAR_OUTPUT
    nPc, nPlc : INT;   // 0 unknown, 1 alive, 2 stopped
END_VAR
VAR
    nLastPc, nLastPlc : UDINT; tPc, tPlc : TON; bPcSeen, bPlcSeen : BOOL;
END_VAR
//--
tPc(IN := bLink AND nPcBeat = nLastPc, PT := tLimit); tPlc(IN := bLink AND nPlcBeat = nLastPlc, PT := tLimit);
bPcSeen := bLink AND (bPcSeen OR nPcBeat <> nLastPc); bPlcSeen := bLink AND (bPlcSeen OR nPlcBeat <> nLastPlc);
nPc := SEL(tPc.Q, SEL(bPcSeen, 0, 1), 2); nPlc := SEL(tPlc.Q, SEL(bPlcSeen, 0, 1), 2);
nLastPc := nPcBeat; nLastPlc := nPlcBeat;
""")
    both = [({'bLink': True, 'nPcBeat': i, 'nPlcBeat': i}, 10, {}) for i in range(1, 6)]
    x.test([('PC 停、PLC 正常', both + [({'nPlcBeat': i}, 10, {}) for i in range(6, 14)] + [({'nPlcBeat': 20}, 1, {'nPc': 2, 'nPlc': 1})]), ('PLC 停、画面仍刷新', both + [({'nPcBeat': i}, 10, {}) for i in range(6, 14)] + [({'nPcBeat': 20}, 1, {'nPc': 1, 'nPlc': 2})]),
            ('连接断开：两边都显示未知', both + [({'bLink': False}, 100, {'nPc': 0, 'nPlc': 0})]), ('刚连上、还没有变化：未知', [({'bLink': True}, 10, {'nPc': 0, 'nPlc': 0})])], fb='FB_Alive')
    d = {p['layer'] for p in x.call('service_check', action='layers')['layers']}
    x.ok(len(d) >= 4, '服务端把助手进程、XAE、路由、PLC 端口分层显示，查不到的写未知')


@q('Q08', 'src sim', left='真实报警量和操作习惯')
def q08(x):
    x.project()
    s = x.call('plc_snippet', kind='alarm_list')
    x.call('plc_change', project=x.plc, changes=[{'op': 'write', 'kind': 'FUNCTION_BLOCK', 'name': s['name'], 'declaration': s['declaration'], 'implementation': s['implementation']}], build=False)
    T = 1000000
    storm = [({'aActive[5]': bool(i % 2 == 0), 'nTime': 100 * T + i * T}, 1, {}) for i in range(40)]
    x.test([('同一报警抖动 20 次：只提示 1 次，次数和原始事件都在', storm + [({}, 1, {'nShown': 1, 'aCount[5]': 20, 'nLog': 40, 'nFirst': 5})]),
            ('首个报警保留', [({'aActive[7]': True, 'nTime': T}, 1, {'nFirst': 7}), ({'aActive[2]': True, 'aActive[3]': True, 'nTime': 2 * T}, 1, {'nFirst': 7, 'nShown': 3, 'nOpen': 3})]),
            ('发生、确认、消失分别记时间', [({'aActive[1]': True, 'nTime': 10}, 1, {'aRaised[1]': 10, 'aOpen[1]': True}), ({'bAck': True, 'nTime': 20}, 1, {'aAcked[1]': 20, 'aOpen[1]': True}), ({'aActive[1]': False, 'bAck': False, 'nTime': 30}, 1, {'aCleared[1]': 30, 'aOpen[1]': False, 'nFirst': 0, 'aLogKind[0]': 1, 'aLogKind[1]': 2, 'aLogKind[2]': 3})]),
            ('先消失、后确认：确认前仍显示', [({'aActive[1]': True, 'nTime': 10}, 1, {}), ({'aActive[1]': False, 'nTime': 20}, 10, {'aOpen[1]': True, 'nOpen': 1}), ({'bAck': True, 'nTime': 30}, 1, {'aOpen[1]': False, 'aLogKind[1]': 3, 'aLogKind[2]': 2})]),
            ('安静期之后再次发生：重新提示', [({'aActive[1]': True, 'nTime': T}, 1, {}), ({'aActive[1]': False, 'nTime': 2 * T}, 1, {}), ({'aActive[1]': True, 'nTime': 100 * T}, 1, {'nShown': 2, 'aCount[1]': 2})])], fb='FB_AlarmList')


@q('Q09', 'src', left='在线强制值', block='强制值只存在于运行时，不保存在工程里', nxt='登录后在 XAE 的强制列表核对')
def q09(x):
    x.write("""
GVL GVL_Dbg
VAR_GLOBAL
    bSimulation : BOOL := TRUE; bBypassDoor : BOOL := TRUE; bDebug : BOOL; bIn AT %IX0.0 : BOOL;
END_VAR
PROGRAM PRG_Leftover
VAR
    n : INT;
END_VAR
//--
GVL_Dbg.bIn := TRUE; IF GVL_Dbg.bSimulation THEN n := n + 1; END_IF
IF GVL_Dbg.bBypassDoor THEN n := 0; END_IF
""")
    r = x.call('project_audit', project=x.plc)
    import json
    t = json.dumps(r['findings'], ensure_ascii=False)
    x.ok(all(n in t for n in ('bSimulation', 'bBypassDoor', 'bIn')), '列出长期为真的仿真、旁路开关和被程序写入的输入，带对象和行号')
    x.ok('强制' in json.dumps(r['not_visible_here'], ensure_ascii=False), '说明强制值离线看不到，要登录后核对')


@q('Q10', 'src sim', left='真实账号和权限系统')
def q10(x):
    permit(x)
    x.write("""
FUNCTION_BLOCK FB_Owner
VAR_INPUT
    nUser : UDINT; bService, bRemoteAlive, bAck : BOOL; nReqGrant : UDINT; nReqUser : UDINT; bReq : BOOL; bWrite : BOOL; nWriteUser : UDINT;
END_VAR
VAR_OUTPUT
    bDo : BOOL; nGrant, nDone, nAudit : UDINT; aAuditUser : ARRAY[0..9] OF UDINT; aAuditOk : ARRAY[0..9] OF BOOL; nValue : UDINT;
END_VAR
VAR
    fbPermit : FB_StartPermit; nLastUser : UDINT; bLastService : BOOL; r, w : R_TRIG;
END_VAR
//--
fbPermit.aOk[1] := nUser <> 0; fbPermit.aOk[2] := bRemoteAlive;
fbPermit(nUsed := 2, bRequest := bAck, bRevoke := nUser <> nLastUser OR (bLastService AND NOT bService));
nLastUser := nUser; bLastService := bService; nGrant := fbPermit.nGrant;
r(CLK := bReq); bDo := r.Q AND fbPermit.bPermit AND nReqGrant = fbPermit.nGrant AND nReqUser = nUser;
IF bDo THEN nDone := nDone + 1; END_IF
w(CLK := bWrite);
IF w.Q THEN
    aAuditUser[nAudit MOD 10] := nWriteUser; aAuditOk[nAudit MOD 10] := fbPermit.bPermit AND bService AND nWriteUser = nUser;
    IF aAuditOk[nAudit MOD 10] THEN nValue := nValue + 1; END_IF
    nAudit := nAudit + 1;
END_IF
""")
    own = [({'nUser': 7, 'bRemoteAlive': True, 'bService': True}, 2, {}), ({'bAck': True}, 1, {'nGrant': 1}), ({'bAck': False, 'nReqGrant': 1, 'nReqUser': 7, 'bReq': True}, 1, {'nDone': 1}), ({'bReq': False}, 1, {})]
    x.test([('换操作员：旧请求无效', own + [({'nUser': 8}, 1, {}), ({'bReq': True}, 1, {'nDone': 1}), ({'bReq': False, 'bAck': True}, 1, {'nGrant': 2}), ({'bReq': True}, 1, {'nDone': 1}), ({'bReq': False, 'nReqUser': 8, 'nReqGrant': 2}, 1, {}), ({'bReq': True}, 1, {'nDone': 2})]),
            ('退出维护模式：许可收回', own + [({'bService': False}, 1, {}), ({'bReq': True}, 1, {'nDone': 1})]), ('远程控制权失效再恢复：不复用旧请求', own + [({'bRemoteAlive': False}, 1, {}), ({'bRemoteAlive': True, 'bReq': True}, 5, {'nDone': 1})]),
            ('未授权的写：拒绝，但留记录', own + [({'bWrite': True, 'nWriteUser': 9}, 1, {'nAudit': 1, 'aAuditUser[0]': 9, 'aAuditOk[0]': False, 'nValue': 0}), ({'bWrite': False}, 1, {}), ({'bWrite': True, 'nWriteUser': 7}, 1, {'nAudit': 2, 'aAuditOk[1]': True, 'nValue': 1})])], fb='FB_Owner')
