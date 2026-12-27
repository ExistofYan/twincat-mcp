"""Module I: how motion commands are given, answered, interrupted and recorded."""
import re
from bank import q

XAE = '真实 NC 的切换时刻'
AXIS = """
    Axis : AXIS_REF; fbPower : MC_Power;
"""
POWER = """
Axis.ReadStatus();
fbPower(Axis := Axis, Enable := TRUE, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
"""
MC = ('Tc2_MC2',)


@q('I01', 'src doc', left='本机库的实际签名', nxt='在本机用 plc_library_types 核对引脚')
def i01(x):
    r = x.call('mc_reference')
    kinds = {}
    for g in r['groups']:
        for b in g['blocks']:
            d = x.k.call('mc_reference', name=b['name'])
            pins = [i['name'] for i in d['inputs']]
            k = '函数' if d['kind'] == '函数' else '上升沿 Execute' if 'Execute' in pins else '电平' if {'Enable', 'JogForward'} & set(pins) else '周期供给'
            kinds.setdefault(k, []).append(b['name'])
    x.ok('MC_Power' in kinds['电平'] and 'MC_Jog' in kinds['电平'] and 'MC_MoveAbsolute' in kinds['上升沿 Execute'] and 'MC_ExtSetPointGenFeed' in kinds['函数'], '按引脚分类：' + '，'.join(f'{k} {len(v)} 条' for k, v in kinds.items()))
    x.write('PROGRAM PRG_Bad\nVAR' + AXIS + '    jog : MC_Jog;\nEND_VAR\n//--\nfbPower(Axis := Axis, Execute := TRUE);\njog(Axis := Axis, Execute := TRUE);\n', libs=MC)
    m = [i for i in x.call('mc_check', project=x.plc)['issues'] if i['level'] == 'error']
    x.ok(len(m) == 2 and all('Execute' in i['message'] for i in m), '给 MC_Power 和 MC_Jog 套用 Execute：两处都报错并给出行号')
    x.ok(x.call('plc_callgraph', project=x.plc), '调用图可列出每条指令由谁调用')


@q('I02', 'src sim', left=XAE)
def i02(x):
    x.write("""
TYPE E_Cmd : (Nothing, StopIt, ResetIt, PowerIt, HomeIt, MoveIt); END_TYPE
TYPE E_Reject : (Accepted, HigherPriority, NotEnabled, AxisFault, NotHomed); END_TYPE
FUNCTION_BLOCK FB_CmdArbiter
VAR_INPUT
    bStop, bReset, bPower, bHome, bMove : BOOL;    // 同一周期的请求
    bEnabled, bFault, bHomed : BOOL;
END_VAR
VAR_OUTPUT
    eCmd : E_Cmd; aReject : ARRAY[1..5] OF E_Reject; nCmdNo : UDINT;
END_VAR
VAR
    aTrig : ARRAY[1..5] OF R_TRIG; i : INT;
END_VAR
//--
// 优先级：停止 > 复位 > 使能 > 回零 > 定位
aTrig[1](CLK := bStop); aTrig[2](CLK := bReset); aTrig[3](CLK := bPower); aTrig[4](CLK := bHome); aTrig[5](CLK := bMove);
eCmd := E_Cmd.Nothing;
FOR i := 1 TO 5 DO
    IF aTrig[i].Q THEN
        aReject[i] := E_Reject.Accepted;
        IF eCmd <> E_Cmd.Nothing THEN aReject[i] := E_Reject.HigherPriority;
        ELSIF i >= 3 AND bFault THEN aReject[i] := E_Reject.AxisFault;
        ELSIF i >= 4 AND NOT bEnabled THEN aReject[i] := E_Reject.NotEnabled;
        ELSIF i = 5 AND NOT bHomed THEN aReject[i] := E_Reject.NotHomed;
        ELSE eCmd := i; nCmdNo := nCmdNo + 1; END_IF
    END_IF
END_FOR
""")
    al = {'bEnabled': True, 'bHomed': True}
    x.test([('五个请求同时来：只执行停止', [(dict(al, bStop=True, bReset=True, bPower=True, bHome=True, bMove=True), 1, {'eCmd': 1, 'aReject[2]': 1, 'aReject[5]': 1, 'nCmdNo': 1})]),
            ('复位和定位同时来：只复位，之后也不自动定位', [(dict(al, bFault=True, bReset=True, bMove=True), 1, {'eCmd': 2, 'aReject[5]': 1}), ({'bFault': False}, 20, {'eCmd': 0, 'nCmdNo': 1})]),
            ('逐项拒绝码', [({'bMove': True}, 1, {'aReject[5]': 2}), ({'bMove': False, 'bEnabled': True}, 1, {}), ({'bMove': True}, 1, {'aReject[5]': 4}), ({'bPower': True, 'bFault': True}, 1, {'aReject[3]': 3, 'eCmd': 0})]),
            ('回零和定位冲突：先回零', [(dict(al, bHome=True, bMove=True), 1, {'eCmd': 4, 'aReject[5]': 1})])], fb='FB_CmdArbiter')


MOVE = 'PROGRAM PRG_M\nVAR' + AXIS + """    mv : MC_MoveAbsolute; bReq : BOOL; fPos : LREAL := 10.0; fUsed : LREAL; nTaken : UDINT; tr : R_TRIG;
END_VAR
//--""" + POWER + """
tr(CLK := bReq);
IF tr.Q AND NOT mv.Busy THEN fUsed := fPos; nTaken := nTaken + 1; END_IF
mv(Axis := Axis, Execute := (tr.Q OR mv.Busy) AND nTaken > 0, Position := fUsed, Velocity := 100.0);
"""


@q('I03', 'src sim', left=XAE)
def i03(x):
    x.write(MOVE, libs=MC)
    on = ({}, 5, {})
    x.test([('长按：只动作一次', [on, ({'bReq': True}, 100, {'nTaken': 1, 'Axis.NcToPlc.ActPos': 10.0})]),
            ('一个周期的短脉冲：走完', [on, ({'bReq': True}, 1, {}), ({'bReq': False}, 60, {'nTaken': 1, 'Axis.NcToPlc.ActPos': 10.0})]),
            ('Busy 期间第二个上升沿：不当成新动作', [on, ({'bReq': True}, 2, {}), ({'bReq': False}, 1, {}), ({'bReq': True}, 60, {'nTaken': 1})]),
            ('Busy 期间改参数：仍用接收瞬间的值', [on, ({'bReq': True}, 3, {}), ({'fPos': 50.0}, 60, {'Axis.NcToPlc.ActPos': 10.0, 'fUsed': 10.0})]),
            ('完成后再来一次：用新参数', [on, ({'bReq': True}, 60, {}), ({'bReq': False, 'fPos': 20.0}, 1, {}), ({'bReq': True}, 60, {'nTaken': 2, 'Axis.NcToPlc.ActPos': 20.0})])], program='PRG_M')


@q('I04', 'src sim data', left=XAE)
def i04(x):
    code = 'PROGRAM PRG_S\nVAR' + AXIS + """    mv : MC_MoveAbsolute; nStep : INT; bGo, bSkip, bGot : BOOL; nCalls, nCycles : UDINT;
END_VAR
//--""" + POWER + """
CASE nStep OF
    0: IF bGo THEN nStep := 10; END_IF
    10: IF bSkip THEN nStep := 20; ELSIF mv.Done THEN bGot := TRUE; nStep := 20; END_IF
END_CASE
%s
IF nStep = 10 THEN nCycles := nCycles + 1; END_IF
"""
    call = "mv(Axis := Axis, Execute := nStep = 10, Position := 10.0, Velocity := 100.0); nCalls := nCalls + 1;"
    x.write(code % f'IF nStep = 10 THEN {call} END_IF', libs=MC)
    x.test([('故障重现：切走后不再调用，Busy 一直挂着', [({}, 5, {}), ({'bGo': True}, 5, {}), ({'bSkip': True}, 100, {'mv.Busy': True, 'Axis.Status.NotMoving': True, 'bGot': False})])], program='PRG_S', title='复现')
    m = [i for i in x.call('mc_check', project=x.plc)['issues'] if '条件分支' in i['message']]
    x.ok(len(m) == 1 and 'MV' in m[0]['message'], 'mc_check 指出功能块只在条件分支里调用')
    x.write(code % call, libs=MC)
    r = x.test([('每周期都调用：Busy 清除', [({}, 5, {}), ({'bGo': True}, 5, {}), ({'bSkip': True}, 100, {'mv.Busy': False})]), ('正常完成：上层收到 Done', [({}, 5, {}), ({'bGo': True}, 80, {'bGot': True, 'nStep': 20})])], program='PRG_S', record=['nCalls', 'mv.Busy', 'mv.Done'], title='修正')
    a = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, analyses=[{'type': 'events', 'columns': ['mv.Busy', 'mv.Done']}])['analyses'][0]['result']['events']
    x.ok({e['signal'] for e in a} == {'mv.Busy', 'mv.Done'}, '从发令到终态的轨迹已记录')


ANSWER = """
TYPE E_Answer : (Idle, Accepted, Active, Completed, Aborted, Faulted, TimedOut); END_TYPE
TYPE ST_Answer :
STRUCT
    nNo : UDINT; eState : E_Answer; bFinal : BOOL; nErrorId : UDINT; bAxisStopped : BOOL;
END_STRUCT
END_TYPE
"""


@q('I05', 'src sim', left=XAE)
def i05(x):
    x.write(ANSWER + 'PROGRAM PRG_A\nVAR' + AXIS + """    mv : MC_MoveAbsolute; hl : MC_Halt; bReq, bAbort : BOOL; fPos : LREAL := 10.0; tr : R_TRIG; st : ST_Answer; tMax : TIME := T#2S; t1 : TON; nFinals : UDINT;
END_VAR
//--""" + POWER + """
tr(CLK := bReq);
IF tr.Q THEN st.nNo := st.nNo + 1; st.eState := E_Answer.Accepted; st.bFinal := FALSE; st.nErrorId := 0; END_IF
mv(Axis := Axis, Execute := bReq, Position := fPos, Velocity := 20.0);
t1(IN := NOT st.bFinal AND st.eState <> E_Answer.Idle, PT := tMax);
IF NOT st.bFinal AND st.eState <> E_Answer.Idle AND NOT tr.Q THEN
    IF mv.Error THEN st.eState := E_Answer.Faulted; st.nErrorId := mv.ErrorID;
    ELSIF mv.CommandAborted THEN st.eState := E_Answer.Aborted;
    ELSIF mv.Done THEN st.eState := E_Answer.Completed;
    ELSIF t1.Q THEN st.eState := E_Answer.TimedOut;
    ELSIF mv.Active THEN st.eState := E_Answer.Active; END_IF
    st.bFinal := st.eState >= E_Answer.Completed;
    IF st.bFinal THEN nFinals := nFinals + 1; END_IF
END_IF
st.bAxisStopped := Axis.Status.NotMoving;
hl(Axis := Axis, Execute := bAbort);
""", libs=MC)
    on = ({}, 5, {})
    x.test([('完成', [on, ({'bReq': True}, 1, {'st.eState': 1}), ({}, 10, {'st.eState': 2}), ({}, 80, {'st.eState': 3, 'nFinals': 1})]), ('被停止指令打断', [on, ({'bReq': True}, 10, {}), ({'bAbort': True}, 30, {'st.eState': 4, 'nFinals': 1})]),
            ('没有使能：故障，带错误号', [({'bReq': True}, 3, {'st.eState': 5, 'st.bFinal': True, 'st.nErrorId': 0x4225})]),
            ('超时：轴可能还在动，两者分开', [on, ({'fPos': 100.0, 'tMax': 500, 'bReq': True}, 60, {'st.eState': 6, 'st.bAxisStopped': False}), ({}, 600, {'st.eState': 6, 'nFinals': 1, 'st.bAxisStopped': True})])], program='PRG_A')


@q('I06', 'src sim', left='真实故障源')
def i06(x):
    x.write("""
TYPE E_FaultState : (Healthy, Faulted, Acknowledged, ResetDone); END_TYPE
FUNCTION_BLOCK FB_FaultLatch
VAR_INPUT
    bFault, bAck, bReset, bAuthorize, bStart : BOOL;
END_VAR
VAR_OUTPUT
    eState : E_FaultState; bRun : BOOL; bLatched : BOOL;
END_VAR
VAR
    a, r, u, s : R_TRIG;
END_VAR
//--
a(CLK := bAck); r(CLK := bReset); u(CLK := bAuthorize); s(CLK := bStart);
IF bFault THEN eState := E_FaultState.Faulted; bRun := FALSE; END_IF
CASE eState OF
    E_FaultState.Faulted: IF a.Q THEN eState := E_FaultState.Acknowledged; END_IF
    E_FaultState.Acknowledged: IF r.Q AND NOT bFault THEN eState := E_FaultState.ResetDone; END_IF
    E_FaultState.ResetDone: IF u.Q THEN eState := E_FaultState.Healthy; END_IF
    E_FaultState.Healthy: IF s.Q THEN bRun := TRUE; END_IF
END_CASE
bLatched := eState <> E_FaultState.Healthy;
""")
    x.test([('只确认不复位', [({'bFault': True}, 1, {}), ({'bFault': False, 'bAck': True}, 5, {'eState': 2, 'bLatched': True})]), ('没确认先复位：无效', [({'bFault': True}, 1, {}), ({'bFault': False, 'bReset': True}, 5, {'eState': 1})]),
            ('复位、授权后不自动启动，要新命令', [({'bStart': True}, 1, {'bRun': True}), ({'bFault': True}, 1, {'bRun': False}), ({'bFault': False, 'bAck': True}, 1, {}), ({'bReset': True}, 1, {'eState': 3, 'bRun': False}), ({'bAuthorize': True}, 5, {'eState': 0, 'bRun': False}), ({'bStart': False}, 1, {}), ({'bStart': True}, 1, {'bRun': True})]),
            ('故障还在：复位不掉', [({'bFault': True}, 1, {}), ({'bAck': True}, 1, {}), ({'bReset': True}, 3, {'eState': 1})])], fb='FB_FaultLatch')


BUF = 'PROGRAM PRG_B\nVAR' + AXIS + """    m1, m2, m3 : MC_MoveAbsolute; b1, b2, b3 : BOOL; eMode : MC_BufferMode; f1 : LREAL := 20.0; f2 : LREAL := 40.0; v2 : LREAL := 50.0;
END_VAR
//--""" + POWER + """
m1(Axis := Axis, Execute := b1, Position := f1, Velocity := 100.0, Acceleration := 1000.0, Deceleration := 1000.0);
m2(Axis := Axis, Execute := b2, Position := f2, Velocity := v2, Acceleration := 1000.0, Deceleration := 1000.0, BufferMode := eMode);
m3(Axis := Axis, Execute := b3, Position := 60.0, Velocity := 100.0, BufferMode := eMode);
"""


@q('I07', 'src sim data', left=XAE)
def i07(x):
    x.write(BUF, libs=MC)
    on = ({}, 5, {})
    r = x.test([('Aborting：第一段被中断', [on, ({'b1': True}, 10, {}), ({'b2': True, 'eMode': 0}, 1, {}), ({}, 2, {'m1.CommandAborted': True, 'm2.Active': True})]),
                ('Buffered：第一段走完才开始第二段', [on, ({'b1': True}, 10, {}), ({'b2': True, 'eMode': 1}, 3, {'m1.Busy': True, 'm2.Busy': True, 'm2.Active': False}), ({}, 120, {'m1.Done': True, 'm1.CommandAborted': False, 'm2.Done': True, 'Axis.NcToPlc.ActPos': 40.0})]),
                ('缓冲已占用，第三条报错', [on, ({'b1': True}, 5, {}), ({'b2': True, 'eMode': 1}, 2, {}), ({'b3': True}, 3, {'m3.Error': True}), ({}, 120, {'m2.Done': True, 'Axis.NcToPlc.ActPos': 40.0})])], program='PRG_B', record=['Axis.NcToPlc.SetPos', 'm1.Done', 'm1.CommandAborted', 'm2.Active', 'm2.Done', 'm3.Error'])
    ev = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, analyses=[{'type': 'events', 'columns': ['m1.Done', 'm1.CommandAborted', 'm2.Active', 'm3.Error']}])['analyses'][0]['result']['events']
    x.ok({e['signal'] for e in ev} >= {'m1.CommandAborted', 'm2.Active', 'm3.Error'}, '切换点、是否中断和队列满都有时刻')


@q('I08', 'src sim doc', left=XAE, nxt='真实的段间速度要在 NC 上录制')
def i08(x):
    modes = x.call('mc_reference', name='MC_BufferMode')['values']
    x.ok(len([m for m in modes if 'Blending' in m]) == 4, '融合方式清单：' + '、'.join(m for m in modes if 'Blending' in m))
    x.write(BUF, libs=MC)
    on = ({}, 5, {})
    want = {'MC_BlendingLow': 50.0, 'MC_BlendingPrevious': 100.0, 'MC_BlendingNext': 50.0, 'MC_BlendingHigh': 100.0}
    seen = {}
    for m, v in want.items():
        r = x.test([(f'{m}', [on, ({'b1': True}, 5, {}), ({'b2': True, 'eMode': modes[m]}, 120, {'m1.Done': True, 'm2.Done': True, 'Axis.NcToPlc.ActPos': 40.0})])], program='PRG_B', record=['Axis.NcToPlc.SetPos', 'Axis.NcToPlc.SetVelo'], title=m)
        a = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, analyses=[{'type': 'trigger', 'column': 'Axis.NcToPlc.SetPos', 'level': 20.0, 'pre': 0.0, 'post': 0.01, 'columns': ['Axis.NcToPlc.SetVelo']}])['analyses'][0]['result']
        seen[m] = a['columns'][0] if isinstance(a['columns'], list) else a['columns']
    x.note('段间速度：' + str(seen)[:300])
    x.test([('反向段：不能带速度通过，先停再反向', [on, ({'b1': True, 'f2': 0.0}, 5, {}), ({'b2': True, 'eMode': modes['MC_BlendingHigh']}, 200, {'m1.Done': True, 'm2.Done': True, 'Axis.NcToPlc.ActPos': 0.0})]),
            ('很短的第二段', [on, ({'b1': True, 'f2': 20.5}, 5, {}), ({'b2': True, 'eMode': modes['MC_BlendingLow']}, 200, {'m2.Done': True, 'Axis.NcToPlc.ActPos': 20.5}, {'tolerance': 0.01})])], program='PRG_B', title='反向和短行程')


@q('I09', 'src sim')
def i09(x):
    x.write("""
FUNCTION_BLOCK FB_InPlace
VAR_INPUT
    fPos, fTarget, fVelo : LREAL; fPosWin : LREAL := 0.1; fVeloWin : LREAL := 1.0; tHold : TIME := T#50MS; bValid : BOOL := TRUE;
END_VAR
VAR_OUTPUT
    bInPlace : BOOL; tInside : TIME;
END_VAR
VAR
    t1 : TON;
END_VAR
//--
t1(IN := bValid AND ABS(fPos - fTarget) <= fPosWin AND ABS(fVelo) <= fVeloWin, PT := tHold);
bInPlace := t1.Q; tInside := t1.ET;
""")
    x.test([('瞬时穿过窗口：不算', [({'fTarget': 10.0, 'fPos': 10.0, 'fVelo': 100.0}, 10, {'bInPlace': False})]), ('停住 50 ms 才算', [({'fTarget': 10.0, 'fPos': 10.05}, 5, {'bInPlace': False}), ({}, 1, {'bInPlace': True})]),
            ('离开一次，重新计时', [({'fTarget': 10.0, 'fPos': 10.0}, 4, {}), ({'fPos': 10.2}, 1, {'tInside': 0}), ({'fPos': 10.0}, 5, {'bInPlace': False}), ({}, 1, {'bInPlace': True})]), ('反馈无效：不到位', [({'fTarget': 10.0, 'fPos': 10.0, 'bValid': False}, 20, {'bInPlace': False})])], fb='FB_InPlace')


@q('I10', 'src sim data', left='真实故障的先后', nxt='接入 ads_watch 或 Scope 的真实记录')
def i10(x):
    x.write("""
TYPE E_Owner10 : (NoOne, Bus, DriveUnit, Axis, Library, Process); END_TYPE
FUNCTION_BLOCK FB_FaultChain
VAR_INPUT
    bBusBad : BOOL; nDriveCode : UINT; nAxisError : UDINT; nBlockError : UDINT; bTimeout : BOOL; bClear : BOOL;
END_VAR
VAR_OUTPUT
    eFirst : E_Owner10; nFirstCode : UDINT; nChain : INT; aChain : ARRAY[1..5] OF E_Owner10;
END_VAR
VAR
    aNow, aOld : ARRAY[1..5] OF BOOL; aCode : ARRAY[1..5] OF UDINT; i : INT;
END_VAR
//--
aNow[1] := bBusBad; aNow[2] := nDriveCode <> 0; aNow[3] := nAxisError <> 0; aNow[4] := nBlockError <> 0; aNow[5] := bTimeout;
aCode[1] := 1; aCode[2] := nDriveCode; aCode[3] := nAxisError; aCode[4] := nBlockError; aCode[5] := 0;
IF bClear AND NOT (aNow[1] OR aNow[2] OR aNow[3] OR aNow[4] OR aNow[5]) THEN eFirst := E_Owner10.NoOne; nChain := 0; nFirstCode := 0; END_IF
FOR i := 1 TO 5 DO
    IF aNow[i] AND NOT aOld[i] AND nChain < 5 THEN
        nChain := nChain + 1; aChain[nChain] := i;
        IF nChain = 1 THEN eFirst := i; nFirstCode := aCode[i]; END_IF
    END_IF
    aOld[i] := aNow[i];
END_FOR
""")
    x.test([('总线先断，后面三个是连带', [({'bBusBad': True}, 1, {'eFirst': 1}), ({'nAxisError': 0x4655}, 1, {}), ({'nBlockError': 0x4655}, 1, {}), ({'bTimeout': True}, 1, {'eFirst': 1, 'nChain': 4, 'aChain[2]': 3, 'aChain[4]': 5})]),
            ('驱动报警先发生', [({'nDriveCode': 0x7300}, 1, {'eFirst': 2, 'nFirstCode': 0x7300}), ({'nAxisError': 0x4650}, 3, {'eFirst': 2, 'nChain': 2})]), ('故障没消除：不能清除', [({'bTimeout': True}, 1, {}), ({'bClear': True}, 2, {'eFirst': 5}), ({'bTimeout': False}, 1, {'eFirst': 0})])], fb='FB_FaultChain')
    r = x.call('code_lookup', items=[{'code': '16#4655', 'kind': 'nc'}, {'code': '0x7300', 'kind': 'emcy'}, {'code': '0x4B07', 'kind': 'ncplc'}, {'code': '0x745', 'kind': 'ads'}, {'code': '0x001B', 'kind': 'al'}])
    x.ok(r['found'] == 5, '五层错误码各查各的表')


@q('I11', 'src sim')
def i11(x):
    x.write("""
TYPE ST_CmdRecord :
STRUCT
    nNo : UINT; eCmd : INT; fTarget : LREAL; eResult : INT; nErrorId : UDINT;     // 只有结果，没有可触发的控制位
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_CmdHistory
VAR_INPUT
    bAdd : BOOL; stNew : ST_CmdRecord; bExport : BOOL;
END_VAR
VAR_OUTPUT
    aSorted : ARRAY[0..4] OF ST_CmdRecord; nCount : INT; nNo : UINT;
END_VAR
VAR
    aRing : ARRAY[0..4] OF ST_CmdRecord; nNext : INT; r, e : R_TRIG; i : INT;
END_VAR
//--
r(CLK := bAdd); e(CLK := bExport);
IF r.Q THEN
    nNo := nNo + 1; stNew.nNo := nNo; aRing[nNext] := stNew; nNext := (nNext + 1) MOD 5; nCount := MIN(nCount + 1, 5);
END_IF
IF e.Q THEN
    FOR i := 0 TO nCount - 1 DO aSorted[i] := aRing[(nNext - nCount + i + 5) MOD 5]; END_FOR
END_IF
""")
    add = [y for i in range(7) for y in (({'bAdd': True, 'stNew.eCmd': i}, 1, {}), ({'bAdd': False}, 1, {}))]
    x.test([('写 7 条，留最近 5 条，按顺序', add + [({'bExport': True}, 1, {'nCount': 5, 'aSorted[0].nNo': 3, 'aSorted[4].nNo': 7, 'aSorted[4].eCmd': 6})]),
            ('序号回绕后仍按先后', [({'nNo': 65533}, 1, {})] + add[:10] + [({'bExport': True}, 1, {'aSorted[0].nNo': 65534, 'aSorted[1].nNo': 65535, 'aSorted[2].nNo': 0, 'aSorted[4].nNo': 2})])], fb='FB_CmdHistory')
    m = {v['name'] for v in x.call('plc_variables', file=x.files()['ST_CmdRecord'])['members']}
    x.ok(not any(re.match(r'b(Exec|Start|Go)', n) for n in m), '历史记录里没有可触发动作的控制位')
    s = x.call('plc_snippet', kind='csv_log')
    x.ok(s['implementation'], '重启前导出：CSV 模板可用（运行时写文件要授权）')
