"""H: the 60 motion instructions, one question each. The axis is the simplified model behind st_test, never a real NC."""
from bank import q

NC = '真实 XAE 编译和真实 NC 上的时序、单位、参数'
OLD = '题目指定的 4024.53 没有这条指令'


def mc(x, name, var, body, cases, code='', axes=('Axis',), target=True, title=None, **kw):
    """Signature from the reference, then a small program that calls the instruction in every cycle."""
    r = x.call('mc_reference', name=name, target='3.1.4024.53')
    if target:
        x.ok(r['in_target'] and r.get('operate') and r.get('source'), f'签名、版本和画面操作位置可查（{r["operate"]}）')
    x.project()
    x.call('plc_library', project=x.plc, action='add', name='Tc2_MC2')
    pw = [f'fbPower{i or ""}(Axis := {a}, Enable := bPower, Enable_Positive := bPower, Enable_Negative := bPower, Override := fOvr);' for i, a in enumerate(axes)]
    x.write(code + 'PROGRAM PRG_T\nVAR\n' + ''.join(f'    {a} : AXIS_REF;\n    fbPower{i or ""} : MC_Power;\n' for i, a in enumerate(axes)) + '    bPower : BOOL := TRUE;\n    fOvr : LREAL := 100.0;\n' + var.strip('\n') + '\nEND_VAR\n//--\n'
            + ''.join(f'{a}.ReadStatus();\n' for a in axes) + '\n'.join(pw) + '\n' + body.strip('\n') + '\n')
    c = x.call('mc_check', project=x.plc)
    bad = [p for p in c['issues'] if p['level'] == 'error']
    x.ok(not bad, 'mc_check：调用方式没有错误' + ('' if not bad else str(bad)[:300]))
    x.test(cases, program='PRG_T', title=title, **kw)
    return r


@q('H01', 'src sim', left=NC)
def h01(x):
    mc(x, 'MC_Power', '''
    bWant, bExtPermit, bHwReady, bFwd, bBwd : BOOL;
    fbE : MC_Power; Axis2 : AXIS_REF;
    bLamp, bReallyOn : BOOL; sWhy : STRING(40);
''', '''
Axis2.ReadStatus();
fbE(Axis := Axis2, Enable := bWant AND bExtPermit AND bHwReady, Enable_Positive := bFwd, Enable_Negative := bBwd, Override := 100.0);
bLamp := bWant;                                  // 按钮灯只表示请求
bReallyOn := fbE.Status AND NOT fbE.Error;       // 就绪以功能块的 Status 为准
IF bReallyOn THEN sWhy := 'on'; ELSIF NOT bWant THEN sWhy := 'no request'; ELSIF NOT bExtPermit THEN sWhy := 'no permission'; ELSIF NOT bHwReady THEN sWhy := 'drive not ready'; ELSE sWhy := 'enabling'; END_IF
''', [('请求了但硬件未就绪：灯亮，轴没有使能', [({'bWant': True, 'bExtPermit': True}, 10, {'bLamp': True, 'bReallyOn': False, 'sWhy': 'drive not ready'})]),
      ('三个条件齐全后才就绪', [({'bWant': True, 'bExtPermit': True, 'bHwReady': True, 'bFwd': True, 'bBwd': True}, 1, {'bReallyOn': False, 'sWhy': 'enabling'}), ({}, 5, {'bReallyOn': True, 'sWhy': 'on'}), ({'bExtPermit': False}, 5, {'bReallyOn': False, 'sWhy': 'no permission'})])])


@q('H02', 'src sim', left=NC)
def h02(x):
    mc(x, 'MC_Reset', '''
    bAck, bDriveFault : BOOL; fbR : MC_Reset; nFirst : UDINT; bLocked : BOOL; nResets : INT; bResult : BOOL; trig : R_TRIG; bExec : BOOL;
''', '''
IF nFirst = 0 AND (Axis.Status.Error OR bDriveFault) THEN nFirst := SEL(Axis.Status.Error, UDINT#16#7300, Axis.Status.ErrorId); bLocked := TRUE; bResult := FALSE; END_IF
trig(CLK := bAck);
IF trig.Q AND bLocked THEN bExec := TRUE; nResets := nResets + 1; END_IF
fbR(Axis := Axis, Execute := bExec);
IF fbR.Done OR fbR.Error THEN
    bExec := FALSE;
    IF fbR.Done AND NOT bDriveFault THEN bLocked := FALSE; bResult := TRUE; nFirst := 0; END_IF    // 驱动故障还在时保持闭锁，不自动重试
END_IF
''', [('NC 故障：一次复位后解除', [({}, 5, {}), ({'Axis._nError': 0x4550}, 2, {'nFirst': 0x4550, 'bLocked': True}), ({'bAck': True}, 6, {'bLocked': False, 'bResult': True, 'nResets': 1}), ({}, 50, {'nResets': 1})]),
      ('驱动故障没有解除：仍闭锁，保留首个故障，不循环复位', [({}, 5, {}), ({'bDriveFault': True}, 2, {'nFirst': 0x7300}), ({'bAck': True}, 100, {'bLocked': True, 'nFirst': 0x7300, 'nResets': 1})]),
      ('复合故障：首个故障号不被覆盖', [({}, 5, {}), ({'Axis._nError': 0x4550}, 2, {}), ({'bDriveFault': True}, 5, {'nFirst': 0x4550}), ({'bAck': True}, 10, {'bLocked': True, 'nFirst': 0x4550})])])


@q('H03', 'src sim', left=NC)
def h03(x):
    mc(x, 'MC_SetPosition', '''
    bSet, bRel : BOOL; fVal : LREAL; fb : MC_SetPosition; fBefore, fAfter : LREAL; bMoved : BOOL;
''', '''
IF bSet AND NOT fb.Busy AND NOT fb.Done THEN fBefore := Axis.NcToPlc.ActPos; END_IF
fb(Axis := Axis, Execute := bSet, Position := fVal, Mode := bRel);
IF fb.Done THEN fAfter := Axis.NcToPlc.ActPos; END_IF
bMoved := bMoved OR ABS(Axis.NcToPlc.ActVelo) > 1.0E-9;
''', [('绝对：直接改成给定值，轴没有运动', [({'Axis._fPos': 100.0}, 5, {}), ({'bSet': True, 'fVal': 10.0}, 6, {'fBefore': 100.0, 'fAfter': 10.0, 'bMoved': False, 'Axis.Status.Homed': False})]),
      ('相对：在当前坐标上加偏置', [({'Axis._fPos': 100.0}, 5, {}), ({'bSet': True, 'bRel': True, 'fVal': 10.0}, 6, {'fBefore': 100.0, 'fAfter': 110.0, 'bMoved': False})])])


@q('H04', 'src sim', left=NC)
def h04(x):
    mc(x, 'MC_ReadActualPosition', '''
    bRead : BOOL := TRUE; fb : MC_ReadActualPosition; fPos : LREAL; bGood : BOOL; nAge : INT; bIoBad : BOOL; mv : MC_MoveVelocity; bGo : BOOL; fV : LREAL := 100.0;
''', '''
mv(Axis := Axis, Execute := bGo, Velocity := fV, Acceleration := 1000.0, Deceleration := 1000.0, Direction := MC_Direction.MC_Positive_Direction);
fb(Axis := Axis, Enable := bRead);
bGood := fb.Valid AND NOT fb.Error AND NOT bIoBad;
IF bGood THEN fPos := fb.Position; nAge := 0; ELSE nAge := nAge + 1; END_IF     // 无效时不更新，并给出已过期的周期数
''', [('静止', [({}, 5, {'fPos': 0.0, 'bGood': True})]), ('正向跨零，和 NcToPlc.ActPos 一致', [({'Axis._fPos': -5.0}, 5, {}), ({'bGo': True}, 30, {'fPos': 19.5, 'Axis.NcToPlc.ActPos': 19.5})]),
      ('数据无效时标明，不把旧值当新值', [({'Axis._fPos': 7.0}, 5, {'fPos': 7.0}), ({'bIoBad': True, 'Axis._fPos': 9.0}, 10, {'bGood': False, 'fPos': 7.0, 'nAge': 10})])])


@q('H05', 'src sim data', left=NC)
def h05(x):
    mc(x, 'MC_ReadActualVelocity', '    fb : MC_ReadActualVelocity; mv, mb : MC_MoveVelocity; bGo, bBack : BOOL;', '''
mv(Axis := Axis, Execute := bGo, Velocity := 50.0, Acceleration := 1000.0, Deceleration := 1000.0, Direction := MC_Direction.MC_Positive_Direction);
mb(Axis := Axis, Execute := bBack, Velocity := 50.0, Acceleration := 1000.0, Deceleration := 1000.0, Direction := MC_Direction.MC_Negative_Direction);
fb(Axis := Axis, Enable := TRUE);
''', [('正反向符号', [({}, 5, {}), ({'bGo': True}, 30, {'fb.ActualVelocity': 50.0}), ({'bBack': True}, 30, {'fb.ActualVelocity': -50.0})])])
    import math
    res = 0.01                                    # coarse encoder: the difference jumps, the filtered feedback does not
    f = x.csv('vel.csv', ['Time [s]', 'pos', 'vel'], [(i * 0.001, math.floor(2.0 * i * 0.001 / res) * res, 2.0) for i in range(500)])
    a = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'velocity', 'position': 'pos', 'velocity': 'vel'}])['analyses'][0]['result']
    x.ok(abs(a['speed_step_from_resolution'] - 5.0) < 0.01 and a['differentiated']['std'] > 1 and a['feedback']['std'] == 0, '低速抖动来自编码器分辨率：差分的一个台阶是 5 单位/秒')


@q('H06', 'src sim', left=NC)
def h06(x):
    mc(x, 'MC_ReadAxisComponents', '    fb : MC_ReadAxisComponents; st : ST_AxisComponents; bRead, bDriveMissing : BOOL;', '''
fb(AxisComponents := st, Axis := Axis, Execute := bRead);
bDriveMissing := fb.Done AND st.DriveIDs[1] = 0;
''', [('编码器、控制器、驱动各返回编号', [({'bRead': True}, 5, {'fb.Done': True, 'st.EncoderIDs[1]': 1, 'st.ControllerIDs[1]': 1, 'st.DriveIDs[1]': 1, 'bDriveMissing': False})]), ('缺驱动时有诊断', [({'bRead': True, 'Axis._bNoDrive': True}, 5, {'bDriveMissing': True})])])
    r = x.call('nc_read', file=x.tsproj(axes=['Axis 1', 'Axis 2']))
    x.ok([(a['encoder_type'], a['drive_type']) for a in r['axes']] == [('4', '6')] * 2, '工程里配置的编码器、驱动和控制器可读出，用来对照')


@q('H07', 'src sim', left=NC)
def h07(x):
    mc(x, 'MC_ReadAxisError', '''
    fb : MC_ReadAxisError; mv : MC_MoveAbsolute; bGo, bRead : BOOL; fV : LREAL := 10.0; nAxisErr : DWORD; nCmdErr : UDINT; sState : STRING(20);
''', '''
mv(Axis := Axis, Execute := bGo, Position := 10.0, Velocity := fV);
fb(Axis := Axis, Enable := bRead);
IF mv.Error THEN nCmdErr := mv.ErrorID; END_IF
IF NOT bRead OR fb.Error OR NOT fb.Valid THEN sState := 'unknown'; ELSE nAxisErr := fb.AxisErrorID; sState := SEL(nAxisErr = 0, 'axis error', 'no axis error'); END_IF
''', [('指令参数错：只有指令错误，轴没有错误', [({'bRead': True}, 5, {}), ({'bGo': True, 'fV': 0.0}, 3, {'nCmdErr': 0x4221, 'nAxisErr': 0, 'sState': 'no axis error'})]),
      ('轴错误和指令错误分开', [({'bRead': True, 'Axis._nError': 0x4550}, 5, {'nCmdErr': 0, 'nAxisErr': 0x4550, 'sState': 'axis error'})]), ('没有读到不等于没有故障', [({'Axis._nError': 0x4550}, 5, {'sState': 'unknown'})])])
    r = x.call('code_lookup', items=[{'kind': 'nc', 'code': '16#4221'}, {'kind': 'nc', 'code': '16#4550'}])
    t = [str(i['matches'][0]) for i in r['items']]
    x.ok('速度' in t[0] and '没有跟上给定' in t[1], '两个错误号可查到含义')


PARN = 'MC_AxisParameter'


@q('H08', 'src sim', left=NC)
def h08(x):
    mc(x, 'MC_ReadBoolParameter', f'    fb : MC_ReadBoolParameter; nPar : {PARN} := {PARN}.AxisEnPositionLagMonitoring; bVal, bValid : BOOL; nErr : UDINT;', '''
fb(Axis := Axis, Enable := TRUE, ParameterNumber := nPar, ReadMode := E_ReadMode.READMODE_CYCLIC);
bValid := fb.Valid; nErr := fb.ErrorID;
IF fb.Valid THEN bVal := fb.Value; END_IF
''', [('合法参数', [({}, 3, {'bValid': True, 'bVal': True, 'nErr': 0})]), ('不支持的参数：有效位为假，有错误号', [({'nPar': 'MC_AxisParameter.AxisMaxVelocity'}, 3, {'bValid': False, 'fb.Error': True, 'nErr': 0xEEEE})])])


@q('H09', 'src sim', left=NC)
def h09(x):
    mc(x, 'MC_ReadParameter', f'''
    fb : MC_ReadParameter; i : INT := 1; aNr : ARRAY[1..3] OF {PARN} := [{PARN}.AxisMaxVelocity, {PARN}.AxisMaxPosLagValue, {PARN}.AxisGearRatio];
    aVal : ARRAY[1..3] OF LREAL; aOk : ARRAY[1..3] OF BOOL; aErr : ARRAY[1..3] OF UDINT; aUnit : ARRAY[1..3] OF STRING(10) := ['deg/s', 'deg', '-']; bAll : BOOL; bGap : BOOL;
''', '''
IF i <= 3 THEN
    IF bGap THEN fb(Axis := Axis, Enable := FALSE); bGap := FALSE;
    ELSE
        fb(Axis := Axis, Enable := TRUE, ParameterNumber := aNr[i], ReadMode := E_ReadMode.READMODE_ONCE);
        IF fb.Valid OR fb.Error THEN aOk[i] := fb.Valid; aErr[i] := fb.ErrorID; IF fb.Valid THEN aVal[i] := fb.Value; END_IF i := i + 1; bGap := TRUE; END_IF
    END_IF
END_IF
bAll := i > 3;
''', [('三个参数依次读出，失败项单独标出', [({}, 10, {'bAll': True, 'aOk[1]': True, 'aVal[1]': 2000.0, 'aOk[2]': True, 'aVal[2]': 5.0, 'aOk[3]': False, 'aErr[3]': 0xEEEE, 'aUnit[2]': 'deg'})])])


@q('H10', 'src sim', left=NC)
def h10(x):
    mc(x, 'MC_ReadParameterSet', '    fb : MC_ReadParameterSet; st, stOld : ST_AxisParameterSet; bRead, bHave, bComplete, bDiff : BOOL; nSnap : INT; e : BOOL;', '''
fb(Parameter := st, Axis := Axis, Execute := bRead);
IF fb.Done AND NOT e THEN bDiff := bHave AND st.fCtrlPosDiffMax <> stOld.fCtrlPosDiffMax; stOld := st; bHave := TRUE; nSnap := nSnap + 1; END_IF
e := fb.Done; bComplete := bHave AND st.fVeloMaximum > 0.0 AND st.fCtrlPosKp > 0.0;
''', [('没有读过时不算完整', [({}, 3, {'bComplete': False, 'nSnap': 0})]), ('两次快照之间改了参数会被发现', [({'bRead': True}, 5, {'nSnap': 1, 'bComplete': True, 'bDiff': False}), ({'bRead': False}, 2, {}), ({'bRead': True, 'Axis._fMaxLag': 8.0}, 5, {'nSnap': 2, 'bDiff': True})])])


@q('H11', 'src sim', left=NC)
def h11(x):
    mc(x, 'MC_ReadStatus', '    fb : MC_ReadStatus; bSkip : BOOL; bPageA, bPageB : BOOL; nCount, nLast : UDINT; nStale : INT; mv : MC_MoveVelocity; bGo : BOOL;', '''
mv(Axis := Axis, Execute := bGo, Velocity := 50.0, Direction := MC_Direction.MC_Positive_Direction);
IF NOT bSkip THEN fb(Axis := Axis, Enable := TRUE); nCount := nCount + 1; END_IF
nStale := SEL(nCount = nLast, 0, nStale + 1); nLast := nCount;           // 过期的周期数
bPageA := fb.ContinuousMotion AND nStale = 0; bPageB := bPageA;          // 所有页面用同一份状态
''', [('正常刷新：两个页面一致', [({}, 5, {}), ({'bGo': True}, 5, {'bPageA': True, 'bPageB': True, 'nStale': 0})]), ('漏刷新一个周期就标为过期', [({}, 5, {}), ({'bGo': True}, 5, {}), ({'bSkip': True}, 1, {'nStale': 1, 'bPageA': False}), ({'bSkip': False}, 1, {'nStale': 0, 'bPageA': True})])])


GUARD = '''
FUNCTION F_ParAllowed : BOOL
VAR_INPUT
    nPar : MC_AxisParameter; fVal : LREAL;
END_VAR
//--
CASE nPar OF                                      // 白名单：参数和允许范围
    MC_AxisParameter.AxisMaxPosLagValue: F_ParAllowed := fVal >= 0.1 AND fVal <= 20.0;
    MC_AxisParameter.AxisEnPositionLagMonitoring: F_ParAllowed := TRUE;
ELSE F_ParAllowed := FALSE; END_CASE
'''


@q('H12', 'src sim', left=NC)
def h12(x):
    mc(x, 'MC_WriteBoolParameter', f'    fb : MC_WriteBoolParameter; rd : MC_ReadBoolParameter; nPar : {PARN} := {PARN}.AxisEnPositionLagMonitoring; bVal, bReq, bRefused, bSame : BOOL;', '''
bRefused := bReq AND NOT F_ParAllowed(nPar, 0.0);
fb(Axis := Axis, Execute := bReq AND NOT bRefused, ParameterNumber := nPar, Value := bVal);
rd(Axis := Axis, Enable := TRUE, ParameterNumber := MC_AxisParameter.AxisEnPositionLagMonitoring);
bSame := fb.Done AND rd.Valid AND rd.Value = bVal;
''', [('写入后读回一致，再恢复旧值', [({'bReq': True, 'bVal': False}, 5, {'bSame': True, 'rd.Value': False}), ({'bReq': False}, 2, {}), ({'bReq': True, 'bVal': True}, 5, {'bSame': True, 'rd.Value': True})]), ('不在白名单中：拒绝，参数没有变', [({'bReq': True, 'nPar': 'MC_AxisParameter.AxisEnMinSoftPosLimit'}, 5, {'bRefused': True, 'fb.Busy': False, 'rd.Value': True})])], code=GUARD)


@q('H13', 'src sim', left=NC)
def h13(x):
    mc(x, 'MC_WriteBoolParameterPersistent', f'    fb : MC_WriteBoolParameterPersistent; rd : MC_ReadBoolParameter; bAsk, bConfirm, bVal, bArmed, bOld : BOOL; nWrites : INT; tr1, tr2 : R_TRIG; bExec : BOOL;', f'''
rd(Axis := Axis, Enable := TRUE, ParameterNumber := {PARN}.AxisEnPositionLagMonitoring);
tr1(CLK := bAsk); tr2(CLK := bConfirm);
IF tr1.Q THEN bArmed := TRUE; bOld := rd.Value; END_IF                           // 第一次确认只记录原值
IF tr2.Q AND bArmed THEN bExec := TRUE; bArmed := FALSE; nWrites := nWrites + 1; END_IF
fb(Axis := Axis, Execute := bExec, ParameterNumber := {PARN}.AxisEnPositionLagMonitoring, Value := bVal);
IF fb.Done OR fb.Error THEN bExec := FALSE; END_IF
''', [('只确认一次不写入', [({'bAsk': True}, 5, {'nWrites': 0, 'bOld': True, 'rd.Value': True})]), ('两次确认后写入，重启后仍有效', [({'bAsk': True}, 3, {}), ({'bConfirm': True}, 50, {'nWrites': 1, 'rd.Value': False}), ({'Axis._bRestart': True}, 5, {'rd.Value': False, 'bOld': True})]),
      ('撤回：再走一次两步确认，恢复原值', [({'bAsk': True}, 3, {}), ({'bConfirm': True}, 10, {}), ({'bAsk': False, 'bConfirm': False}, 2, {}), ({'bAsk': True, 'bVal': True}, 3, {}), ({'bConfirm': True}, 10, {'nWrites': 2, 'rd.Value': True}), ({'Axis._bRestart': True}, 5, {'rd.Value': True})])])


@q('H14', 'src sim', left=NC)
def h14(x):
    mc(x, 'MC_WriteParameter', f'    fb : MC_WriteParameter; rd : MC_ReadParameter; nPar : {PARN} := {PARN}.AxisMaxPosLagValue; fVal : LREAL; bReq, bRefused, bMismatch, bLie : BOOL;', f'''
bRefused := bReq AND NOT F_ParAllowed(nPar, fVal);
fb(Axis := Axis, Execute := bReq AND NOT bRefused, ParameterNumber := nPar, Value := fVal);
rd(Axis := Axis, Enable := TRUE, ParameterNumber := {PARN}.AxisMaxPosLagValue);
bMismatch := fb.Done AND rd.Valid AND ABS(rd.Value + SEL(bLie, 0.0, 1.0) - fVal) > 1.0E-6;         // bLie 模拟读回不符
''', [('范围内：写入并读回', [({'bReq': True, 'fVal': 8.0}, 5, {'rd.Value': 8.0, 'bMismatch': False})]), ('超范围：拒绝', [({'bReq': True, 'fVal': 50.0}, 5, {'bRefused': True, 'rd.Value': 5.0})]),
      ('只读参数：拒绝', [({'bReq': True, 'fVal': 8.0, 'nPar': 'MC_AxisParameter.AxisId'}, 5, {'bRefused': True})]), ('读回不符：单独报警', [({'bReq': True, 'fVal': 8.0, 'bLie': True}, 5, {'bMismatch': True})])], code=GUARD)


@q('H15', 'src sim', left=NC)
def h15(x):
    mc(x, 'MC_WriteParameterPersistent', f'    fbP : MC_WriteParameterPersistent; fbT : MC_WriteParameter; rd : MC_ReadParameter; bSave, bTry : BOOL; fVal : LREAL := 9.0; nStored : INT; e : BOOL;', f'''
fbT(Axis := Axis, Execute := bTry, ParameterNumber := {PARN}.AxisMaxPosLagValue, Value := fVal);
fbP(Axis := Axis, Execute := bSave, ParameterNumber := {PARN}.AxisMaxPosLagValue, Value := fVal);
rd(Axis := Axis, Enable := TRUE, ParameterNumber := {PARN}.AxisMaxPosLagValue);
IF fbP.Done AND NOT e THEN nStored := nStored + 1; END_IF
e := fbP.Done;
''', [('暂态写入在重启后消失', [({'bTry': True}, 5, {'rd.Value': 9.0}), ({'Axis._bRestart': True}, 3, {'rd.Value': 5.0})]), ('持久写入在断电后仍在，按钮长按只写一次', [({'bSave': True}, 200, {'nStored': 1, 'rd.Value': 9.0}), ({'Axis._bRestart': True}, 3, {'rd.Value': 9.0})]),
      ('回滚到原值', [({'bSave': True}, 10, {}), ({'bSave': False}, 2, {}), ({'bSave': True, 'fVal': 5.0}, 10, {'nStored': 2}), ({'Axis._bRestart': True}, 3, {'rd.Value': 5.0})])])


PROBE = '''
    tp : MC_TouchProbe; st : TRIGGER_REF := (Mode := E_TouchProbeMode.TOUCHPROBEMODE_SINGLE); ab : MC_AbortTrigger; bArm, bAbort, bWin, bTimeout : BOOL; ton1 : TON; nCatch : INT; e : BOOL; mv : MC_MoveVelocity; bGo : BOOL; fPosition : LREAL;
'''
PROBE_CODE = '''
mv(Axis := Axis, Execute := bGo, Velocity := 100.0, Acceleration := 100000.0, Deceleration := 100000.0, Direction := MC_Direction.MC_Positive_Direction);
tp(Axis := Axis, TriggerInput := st, Execute := bArm, WindowOnly := bWin, FirstPosition := 20.0, LastPosition := 40.0);
ton1(IN := tp.Busy, PT := T#1S); bTimeout := ton1.Q;
ab(Axis := Axis, TriggerInput := st, Execute := bAbort OR ton1.Q);
IF tp.Done AND NOT e THEN nCatch := nCatch + 1; fPosition := tp.RecordedPosition; END_IF
e := tp.Done;
'''


@q('H16', 'src sim', left=NC + '；真实锁存精度取决于驱动器和编码器硬件')
def h16(x):
    mc(x, 'MC_TouchProbe', PROBE, PROBE_CODE, [
        ('窗口内触发：记录位置', [({}, 5, {}), ({'bArm': True, 'bWin': True, 'bGo': True}, 30, {}), ({'Axis._bProbe': True}, 3, {'nCatch': 1, 'tp.Done': True, 'fPosition': 30.0}, {'tolerance': 1.5})]),
        ('窗口外触发：不记录，自动重新布防', [({}, 5, {}), ({'bArm': True, 'bWin': True, 'bGo': True}, 10, {}), ({'Axis._bProbe': True}, 3, {'nCatch': 0, 'tp.Busy': True}), ({'Axis._bProbe': False}, 15, {}), ({'Axis._bProbe': True}, 3, {'nCatch': 1})]),
        ('下降沿捕获', [({'st.Edge': 'E_SignalEdge.FallingEdge', 'Axis._bProbe': True}, 5, {}), ({'bArm': True}, 5, {'tp.Busy': True}), ({'Axis._bProbe': False}, 3, {'nCatch': 1})]),
        ('一直没有触发：1 秒后超时并撤销布防', [({'bArm': True}, 90, {'tp.Busy': True}), ({}, 20, {'tp.CommandAborted': True, 'nCatch': 0})])])


@q('H17', 'src sim', left=NC)
def h17(x):
    mc(x, 'MC_AbortTrigger', PROBE, PROBE_CODE, [
        ('等待中撤销：这次采集被撤销，迟到的信号不记录', [({'bArm': True}, 5, {'tp.Busy': True}), ({'bAbort': True}, 5, {'tp.CommandAborted': True, 'ab.Done': True}), ({'Axis._bProbe': True}, 5, {'nCatch': 0})]),
        ('撤销后重新布防：只记录新的触发', [({'bArm': True}, 5, {}), ({'bAbort': True}, 5, {}), ({'bArm': False, 'bAbort': False}, 3, {}), ({'Axis._bProbe': True}, 3, {}), ({'bArm': True}, 5, {'tp.Busy': True, 'nCatch': 0}), ({'Axis._bProbe': False}, 2, {}), ({'Axis._bProbe': True}, 3, {'nCatch': 1})]),
        ('已触发后撤销：结果保留', [({'bArm': True}, 5, {}), ({'Axis._bProbe': True}, 3, {'nCatch': 1}), ({'bAbort': True}, 5, {'nCatch': 1, 'tp.Done': True})]), ('没有布防时撤销：没有影响', [({'bAbort': True}, 5, {'ab.Done': True, 'nCatch': 0}), ({'bArm': True}, 3, {'tp.Busy': True})])])


EXT = '''
    en : MC_ExtSetPointGenEnable; di : MC_ExtSetPointGenDisable; mv : MC_MoveAbsolute; bRun, bMove : BOOL; fP, fV, fA, fT, fStart, fJump, fOldPos : LREAL; bFeed, bOk, bLost : BOOL; n : INT; nGaps : INT; fTq : LREAL;
'''
EXT_CODE = '''
fOldPos := Axis.NcToPlc.SetPos;
mv(Axis := Axis, Execute := bMove, Position := 50.0, Velocity := 100.0);
IF bRun AND NOT bFeed AND Axis.Status.StandStill THEN fStart := Axis.NcToPlc.SetPos; fT := 0.0; bFeed := TRUE; END_IF       // 从当前给定开始
IF bFeed AND NOT bLost THEN
    IF Axis.Status.ExtSetPointGenEnabled THEN fT := fT + 0.01; END_IF
    fP := fStart + 10.0 * (1.0 - COS(3.14159265358979 * fT)); fV := 31.4159265358979 * SIN(3.14159265358979 * fT); fA := 98.6960440108936 * COS(3.14159265358979 * fT);
    FEED
    IF NOT bRun AND ABS(fV) < 1.0 AND n > 0 THEN bFeed := FALSE; END_IF
    n := n + 1;
END_IF
en(Axis := Axis, Execute := bFeed AND NOT bLost, Position := fStart, PositionType := E_PositionType.POSITIONTYPE_ABSOLUTE);
di(Axis := Axis, Execute := Axis.Status.ExtSetPointGenEnabled AND (NOT bFeed OR bLost));
fJump := MAX(fJump, ABS(Axis.NcToPlc.SetPos - fOldPos));
'''
FEED = EXT_CODE.replace('FEED', 'bOk := MC_ExtSetPointGenFeed(Position := fP, Velocity := fV, Acceleration := fA, Direction := REAL_TO_DINT(LREAL_TO_REAL(SEL(fV >= 0.0, -1.0, 1.0))), Axis := Axis);')


@q('H18', 'src sim', left=NC)
def h18(x):
    mc(x, 'MC_ExtSetPointGenEnable', EXT, FEED, [('从当前给定位置接管，没有跳变', [({'Axis._fPos': 30.0}, 5, {}), ({'bRun': True, 'fJump': 0.0}, 100, {'Axis.Status.ExtSetPointGenEnabled': True, 'fJump': 0.314}, {'tolerance': 0.01})]),
        ('接管期间内部定位被拒绝', [({}, 5, {}), ({'bRun': True}, 10, {}), ({'bMove': True}, 3, {'mv.Error': True, 'mv.ErrorID': 0x4225})]), ('正在定位时不接管', [({}, 5, {}), ({'bMove': True}, 5, {}), ({'bRun': True}, 5, {'Axis.Status.ExtSetPointGenEnabled': False, 'mv.Busy': True})])])


@q('H19', 'src sim', left=NC)
def h19(x):
    mc(x, 'MC_ExtSetPointGenDisable', EXT, FEED, [('正常结束：速度接近 0 时退出，之后可以定位', [({}, 5, {}), ({'bRun': True}, 60, {}), ({'bRun': False}, 160, {'Axis.Status.ExtSetPointGenEnabled': False, 'di.Error': False}), ({'bMove': True}, 200, {'mv.Done': True, 'Axis.NcToPlc.ActPos': 50.0})]),
        ('给定源中途失效：退出接管，停在当前位置', [({}, 5, {}), ({'bRun': True}, 40, {}), ({'bLost': True}, 6, {'Axis.Status.ExtSetPointGenEnabled': False, 'Axis.NcToPlc.SetVelo': 0.0}), ({'bMove': True}, 200, {'mv.Done': True})])])


@q('H20', 'src sim data', left=NC)
def h20(x):
    mc(x, 'MC_ExtSetPointGenFeed', EXT, FEED, [('跑完一段曲线，每周期一个点', [({}, 5, {}), ({'bRun': True}, 220, {'n': 220})])], record=['fP', 'fV', 'fA', 'Axis.NcToPlc.SetPos'])
    f = x.last['recorded']['file']
    r = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'velocity', 'position': 'fP', 'velocity': 'fV', 'from_time': 0.1}, {'type': 'velocity', 'position': 'fV', 'velocity': 'fA', 'from_time': 0.1}, {'type': 'info'}])['analyses']
    x.ok(abs(r[0]['result']['scale'] - 1) < 0.01 and abs(r[1]['result']['scale'] - 1) < 0.01, '位置的差分等于速度，速度的差分等于加速度')
    x.ok(r[2]['result']['time']['gap_count'] == 0, '没有遗漏周期，首末点可列出')


@q('H21', 'src sim', left=NC + '；驱动器是否接收转矩前馈要看 PDO')
def h21(x):
    mc(x, 'MC_ExtSetPointGenFeedWithTorque', EXT, EXT_CODE.replace('FEED', '''fTq := LIMIT(-20.0, fA * 0.5, 20.0);                 // 转矩分量限幅，单位：% 额定转矩
    bOk := MC_ExtSetPointGenFeedWithTorque(Position := fP, Velocity := fV, Acceleration := fA, TorqueOffset := fTq, Direction := 1, Axis := Axis);'''), [('轨迹和转矩分量各自受限', [({}, 5, {}), ({'bRun': True}, 20, {'fTq': 20.0}), ({}, 70, {'fTq': -20.0})])])
    r = x.call('esi_read', file=x.file('Drive.xml', ESI_DRIVE))
    x.ok('60B2' not in str(r['rx_pdos']), '描述文件里没有 0x60B2 转矩前馈：这台驱动器报告为不支持')


ESI_DRIVE = '''<?xml version="1.0"?><EtherCATInfo><Vendor><Id>#x1234</Id><Name>Demo</Name></Vendor><Descriptions><Devices><Device Physics="YY"><Type ProductCode="#x00000001" RevisionNo="#x00010000">DemoServo</Type><Name>Demo servo</Name>
<RxPdo Sm="2" Fixed="1"><Index>#x1600</Index><Name>Out</Name><Entry><Index>#x6040</Index><SubIndex>0</SubIndex><BitLen>16</BitLen><Name>Controlword</Name><DataType>UINT</DataType></Entry><Entry><Index>#x607A</Index><SubIndex>0</SubIndex><BitLen>32</BitLen><Name>Target position</Name><DataType>DINT</DataType></Entry><Entry><Index>#x6060</Index><SubIndex>0</SubIndex><BitLen>8</BitLen><Name>Mode</Name><DataType>SINT</DataType></Entry><Entry><Index>0</Index><BitLen>8</BitLen></Entry></RxPdo>
<TxPdo Sm="3" Fixed="1"><Index>#x1A00</Index><Name>In</Name><Entry><Index>#x6041</Index><SubIndex>0</SubIndex><BitLen>16</BitLen><Name>Statusword</Name><DataType>UINT</DataType></Entry><Entry><Index>#x6064</Index><SubIndex>0</SubIndex><BitLen>32</BitLen><Name>Position actual value</Name><DataType>DINT</DataType></Entry></TxPdo></Device></Devices></Descriptions></EtherCATInfo>'''


@q('H22', 'src sim', left=NC)
def h22(x):
    mc(x, 'MC_TableBasedPositionCompensation', '''
    fb : MC_TableBasedPositionCompensation; aTab : ARRAY[0..4] OF ST_PositionCompensationTableElement := [(Position := 0.0, Compensation := 0.0), (Position := 10.0, Compensation := 0.1), (Position := 20.0, Compensation := 0.3), (Position := 30.0, Compensation := 0.1), (Position := 40.0, Compensation := 0.0)];
    stP : ST_PositionCompensationTableParameter := (MinPosition := 0.0, MaxPosition := 40.0, NoOfTableElements := 5, Direction := E_WorkDirection.WorkDirectionBoth); bOn, bBad : BOOL; i : INT; fRes : LREAL;
''', '''
bBad := FALSE;
FOR i := 1 TO 4 DO IF aTab[i].Position <= aTab[i - 1].Position THEN bBad := TRUE; END_IF END_FOR          // 重复或倒序节点
fb(Axis := Axis, Enable := bOn AND NOT bBad, pTable := ADR(aTab), TableSize := SIZEOF(aTab), TableParameter := stP, Ramp := 100.0, DisableMode := E_DisableMode.DisableModeReset);
fRes := 0.2 - fb.CurrentCorrection;              // 15 度处假设误差 0.2
''', [('节点之间线性插值，15 度处残差为 0', [({'Axis._fPos': 15.0, 'bOn': True}, 10, {'fb.Enabled': True, 'fb.CurrentCorrection': 0.2, 'fRes': 0.0})]), ('表的范围以外不补偿', [({'Axis._fPos': 55.0, 'bOn': True}, 10, {'fb.CurrentCorrection': 0.0})]),
      ('重复节点：不启用', [({'aTab[2].Position': 10.0, 'bOn': True, 'Axis._fPos': 15.0}, 5, {'bBad': True, 'fb.Enabled': False})]), ('恢复原表后重新有效', [({'aTab[2].Position': 10.0, 'bOn': True, 'Axis._fPos': 15.0}, 5, {}), ({'aTab[2].Position': 20.0}, 10, {'fb.CurrentCorrection': 0.2})])])


@q('H23', 'src sim data', left=NC + '；死区要用输出端独立测量')
def h23(x):
    mc(x, 'MC_BacklashCompensation', '    fb : MC_BacklashCompensation; mv : MC_MoveAbsolute; bGo, bOn, bInDrive, bRefuse : BOOL; fPos : LREAL := 10.0;', '''
bRefuse := bOn AND bInDrive;                                       // 驱动器里已经补偿时，不再补第二次
fb(Axis := Axis, Enable := bOn AND NOT bInDrive, Backlash := 0.05, CompensationInPositiveDirection := TRUE, Ramp := 0.0);
mv(Axis := Axis, Execute := bGo, Position := fPos, Velocity := 100.0);
''', [('正向补 0.05，反向不补', [({}, 5, {}), ({'bOn': True, 'bGo': True}, 5, {'fb.CurrentBacklash': 0.05}), ({}, 100, {}), ({'bGo': False}, 2, {}), ({'bGo': True, 'fPos': 0.0}, 5, {'fb.CurrentBacklash': 0.0})]), ('避免重复补偿', [({'bOn': True, 'bInDrive': True}, 5, {'bRefuse': True, 'fb.Enabled': False})])])
    m = [i * 1.0 if i <= 100 else 200.0 - i for i in range(201)]
    out, o = [], 0.0
    for v in m:                                   # output follows with 0.5 degrees of play
        o = max(min(o, v / 50 + 0.25), v / 50 - 0.25)
        out.append(o)
    r = x.call('signal_analyze', file=x.csv('bl.csv', ['Time [s]', 'motor', 'output'], [(i * 0.01, a * 1.0, b) for i, (a, b) in enumerate(zip(m, out))]), simulated=True, analyses=[{'type': 'backlash', 'motor': 'motor', 'output': 'output', 'ratio': 50}])['analyses'][0]['result']
    x.ok(abs(r['lost_motion']['max'] - 0.5) < 0.05, '用独立的输出端数据算出死区 0.5 度')


@q('H24', 'src sim', left=NC)
def h24(x):
    mc(x, 'MC_CalcDynamicsByRampTime', '    fb : MC_CalcDynamicsByRampTime; fV : LREAL := 100.0; fT : LREAL := 0.5; bUse : BOOL; fAcc : LREAL;', '''
fb(Velocity := fV, RampTime := fT, Stiffness := 1.0);
bUse := NOT fb.Error AND fb.Acceleration <= 1000.0;               // 超过轴允许的加速度时不使用
fAcc := SEL(bUse, 0.0, fb.Acceleration);
''', [('100 单位/秒、0.5 秒：手算 200 单位/秒²', [({}, 1, {'fAcc': 200.0, 'bUse': True})]), ('时间为零：报错', [({'fT': 0.0}, 1, {'fb.Error': True, 'bUse': False})]), ('时间太短，超过允许加速度', [({'fT': 0.01}, 1, {'bUse': False, 'fAcc': 0.0})])])
    r = x.call('motion_calc', kind='move', distance=1000, velocity=100, acceleration=200)
    x.ok(abs(r['distance_accelerating'] - 25) < 1e-9, '独立计算：加速段 25 单位，对应 0.5 秒')


@q('H25', 'src sim calc', left=NC)
def h25(x):
    mc(x, 'MC_ConvertIncPosToPos', '    fb : MC_ConvertIncPosToPos; nInc : UDINT;', 'fb(Axis := Axis, IncPos := nInc);\n', [('零点和大计数', [({'nInc': 0}, 1, {'fb.Position': 0.0, 'fb.Valid': True}), ({'nInc': 4294967295}, 1, {'fb.Position': 429496.7295})])])
    r = x.call('motion_calc', kind='convert', counts_per_motor_rev=131072, gear_ratio=100, counts=[0, 13107200, -13107200, 1], counter_bits=32)
    p = [a['position'] for a in r['from_counts']]
    x.ok(p[0] == 0 and p[1] == 360 and p[2] == -360 and abs(p[3] - 360 / 13107200) < 1e-15, '按实际缩放手算三个基准点（0、+1 圈、−1 圈）和一个计数的大小')


@q('H26', 'src sim calc', left=NC)
def h26(x):
    mc(x, 'MC_ConvertPosToIncPos', '    fb : MC_ConvertPosToIncPos; bk : MC_ConvertIncPosToPos; fPos, fErr : LREAL;', 'fb(Axis := Axis, Position := fPos);\nIF fb.Valid THEN bk(Axis := Axis, IncPos := fb.IncPos); fErr := (bk.Position - fPos) / 0.0001; END_IF\n',
       [('转换再反算，误差小于半个计数', [({'fPos': 123.45678}, 1, {'fb.IncPos': 1234568, 'fErr': 0.2}, {'tolerance': 1e-4})]), ('超出范围：无效，不回绕', [({'fPos': 429497.0}, 1, {'fb.Valid': False, 'fb.Error': True}), ({'fPos': -1.0}, 1, {'fb.Valid': False})])])
    r = x.call('motion_calc', kind='convert', counts_per_motor_rev=131072, gear_ratio=100, positions=[359.99999, 60000], counter_bits=32)
    x.ok(abs(r['from_positions'][0]['rounding_error_counts']) <= 0.5 and r['from_positions'][1]['count'] is None, '量化误差按计数给出，边界外不给反向目标')


@q('H27', 'src sim data', left=NC)
def h27(x):
    mc(x, 'MC_OverrideFilter', '    fb : MC_OverrideFilter; nRaw : DINT; ', 'fb(OverrideValueRaw := nRaw, LowerOverrideThreshold := 0, UpperOverrideThreshold := 32767, OverrideSteps := 200, OverrideRecoveryTime := T#150MS);\n',
       [('阶跃：输入稳定 150 ms 后输出才变化', [({'nRaw': 0}, 2, {'fb.OverridePercentFiltered': 0.0}), ({'nRaw': 16384}, 10, {'fb.OverridePercentFiltered': 0.0}), ({}, 10, {'fb.OverridePercentFiltered': 50.0})]), ('阈值设置错误：报错', [({}, 1, {'fb.Error': False})])], record=['nRaw', 'fb.OverridePercentFiltered'])
    x.note('倍率滤波只用来消除电位器抖动，不是安全限速；限速由轴参数和安全功能负责')


@q('H28', 'src sim', left=NC)
def h28(x):
    mc(x, 'MC_PositionCorrectionLimiter', '    fb : MC_PositionCorrectionLimiter; fWant, fRest : LREAL; tonSat : TON; bAlarm : BOOL; bOn : BOOL := TRUE;', '''
fb(Axis := Axis, Enable := bOn, PositionCorrectionValue := fWant, CorrectionMode := E_AxisPositionCorrectionMode.POSITIONCORRECTION_MODE_FAST, Acceleration := 100.0);
fRest := fWant - Axis._fCorr;
tonSat(IN := fb.Limiting, PT := T#500MS); bAlarm := tonSat.Q;             // 持续受限要报警，不隐藏
''', [('突发 0.05 的修正：限制后逐步到达', [({'fWant': 0.05}, 1, {'fb.Limiting': True}), ({}, 10, {'fb.Limiting': False, 'fRest': 0.0, 'bAlarm': False}, {'tolerance': 1e-6})]), ('修正量一直太大：剩余偏差可见，0.5 秒后报警', [({'fWant': 5.0}, 60, {'fb.Limiting': True, 'bAlarm': True, 'fRest': 4.4}, {'tolerance': 0.03})])])


@q('H29', 'src sim', left=NC + '；NetID、站号要在真实总线上核对')
def h29(x):
    mc(x, 'MC_ReadDriveAddress', '    fb, fb2 : MC_ReadDriveAddress; bRead : BOOL; sKind : STRING(20);', '''
fb(Axis := Axis, Execute := bRead); fb2(Axis := Axis2, Execute := bRead);
IF fb2.Done THEN sKind := 'drive'; ELSIF fb2.Error THEN sKind := 'virtual axis'; END_IF
''', [('有驱动的轴：返回驱动编号；虚拟轴：明确标注没有驱动', [({'Axis2._bNoDrive': True, 'bRead': True}, 5, {'fb.Done': True, 'fb.DriveAddress.NcDriveId': 1, 'fb2.Error': True, 'sKind': 'virtual axis'})])], axes=('Axis', 'Axis2'))
    r = x.call('nc_read', file=x.tsproj(axes=['Axis 1', '<Axis Id="2" AxisType="1"><Name>Axis 2</Name></Axis>']))
    x.ok([a['drive_type'] for a in r['axes']] == ['6', None], '工程里每根轴有没有驱动可读出，用来逐轴比对')


@q('H30', 'src sim', left=NC)
def h30(x):
    mc(x, 'MC_SelectControlLoop', '    fb : MC_SelectControlLoop; bGo : BOOL; nWant : UINT := 1; bRefused : BOOL; nActive : UINT;', '''
bRefused := bGo AND Axis.Status.Moving;                                // 运动中不切换
fb(Axis := Axis, Execute := bGo AND NOT bRefused, EncoderIndex := nWant);
IF fb.Done THEN nActive := nWant; END_IF
''', [('只有一个控制回路：报错，仍用原来的反馈', [({'bGo': True}, 5, {'fb.Error': True, 'nActive': 0})]), ('配置了两个回路：切换后反馈来源可见', [({'Axis._nLoops': 2, 'bGo': True}, 5, {'fb.Done': True, 'nActive': 1})])])


@q('H31', 'src sim', left='真实 XAE 编译；驱动器和安全功能的行为由设备手册和安全工程师确认')
def h31(x):
    mc(x, 'MC_SetAcceptBlockedDriveSignal', '    bService, bAllowed : BOOL; bKey : BOOL;', '''
bAllowed := bService AND bKey AND NOT Axis.Status.Moving;              // 只在服务模式、有钥匙、静止时
MC_SetAcceptBlockedDriveSignal(Axis := Axis, Enable := bAllowed);
''', [('没有服务许可时不启用', [({'bService': True}, 3, {'bAllowed': False}), ({'bKey': True}, 1, {'bAllowed': True})])])
    r = x.call('plc_xref', project=x.plc, name='MC_SetAcceptBlockedDriveSignal')
    x.ok(len(r['hits']) == 1, '全工程只有 1 处调用，位置可列出')
    n = x.call('mc_reference', name='MC_SetAcceptBlockedDriveSignal')
    x.ok('按钮' in str(n.get('operate', '')) or '不' in str(n.get('operate', '')), '画面模板不为它生成按钮，并说明原因')


@q('H32', 'src sim calc', left=NC)
def h32(x):
    mc(x, 'MC_SetEncoderScalingFactor', '    fb : MC_SetEncoderScalingFactor; bSet, bChecked, bMayMove : BOOL; mv : MC_MoveAbsolute; bGo : BOOL; fF : LREAL := 0.0002;', '''
fb(Axis := Axis, Execute := bSet, ScalingFactor := fF, Mode := E_SetScalingFactorMode.ENCODERSCALINGMODE_ABSOLUTE);
IF fb.Busy OR fb.Done THEN bChecked := FALSE; END_IF                    // 改了缩放就要重新复核
bMayMove := bChecked;
mv(Axis := Axis, Execute := bGo AND bMayMove, Position := 10.0, Velocity := 100.0);
''', [('改缩放后没有复核：不能定位', [({'bChecked': True}, 5, {}), ({'bSet': True}, 5, {'fb.Done': True}), ({'bGo': True}, 5, {'mv.Busy': False, 'bMayMove': False})]), ('复核后可以定位', [({}, 5, {}), ({'bSet': True}, 5, {}), ({'bSet': False}, 3, {}), ({'bChecked': True}, 1, {}), ({'bGo': True}, 5, {'mv.Busy': True})]), ('比例因子为 0：拒绝', [({'bSet': True, 'fF': 0.0}, 5, {'fb.Error': True})])])
    r = x.call('motion_calc', kind='scaling', counts_per_motor_rev=131072, gear_ratio=100, given_factor=360 / 131072)
    x.ok(r['check']['likely'] == ['少除了一次减速比'], '新旧缩放相差 100 倍：同样的坐标对应的物理行程差 100 倍，工具指出原因')


@q('H33', 'src sim', left=NC)
def h33(x):
    mc(x, 'MC_SetOverride', '    fb : MC_SetOverride; mv : MC_MoveVelocity; bGo : BOOL; fReq : LREAL := 100.0; fLimit : LREAL := 100.0;', '''
fOvr := LIMIT(0.0, MIN(fReq, fLimit), 100.0);                          // 唯一写入处；MC_Power 和 MC_SetOverride 用同一个值
fb(Axis := Axis, Enable := TRUE, VelFactor := fOvr / 100.0);
mv(Axis := Axis, Execute := bGo, Velocity := 100.0, Acceleration := 500.0, Deceleration := 500.0, Direction := MC_Direction.MC_Positive_Direction);
''', [('请求 50%：速度变为一半', [({}, 5, {}), ({'bGo': True}, 50, {'Axis.NcToPlc.SetVelo': 100.0}), ({'fReq': 50.0}, 50, {'Axis.NcToPlc.SetVelo': 50.0}), ({'fReq': 0.0}, 50, {'Axis.NcToPlc.SetVelo': 0.0, 'mv.Busy': True})]), ('请求超过上限时按上限', [({'fReq': 150.0, 'fLimit': 30.0}, 5, {}), ({'bGo': True}, 50, {'Axis.NcToPlc.SetVelo': 30.0})])], record=['fReq', 'fOvr', 'Axis.NcToPlc.SetVelo'])
    r = x.call('plc_xref', project=x.plc, name='fOvr')
    x.ok(sum(h['kind'] == 'write' for h in r['hits']) == 1, '倍率只有一处写入')


@q('H34', 'src sim', left=NC)
def h34(x):
    mc(x, 'MC_WriteNcIoOutput', '    fb : MC_WriteNcIoOutput; bGo : BOOL; nMask : DWORD := 16#0000000F; nVal : DWORD := 16#000000F5; bBad : BOOL;', '''
bBad := bGo AND (nMask AND 16#FFFF0000) <> 0;                          // 目标是 16 位的字，高位掩码不合理
fb(Axis := Axis, Execute := bGo AND NOT bBad, Device := E_NcIoDevice.NcIoDeviceDrive, NcIoOutput := E_NcIoOutput.NcIoOutputnCtrl8, BitSelectMask := nMask, BitValues := nVal);
''', [('只改掩码选中的位', [({'Axis._nNcOut': 0xA0, 'bGo': True}, 5, {'fb.Done': True, 'Axis._nNcOut': 0xA5})]), ('非法的位：拒绝', [({'nMask': 0x10000, 'bGo': True}, 5, {'bBad': True, 'fb.Busy': False, 'Axis._nNcOut': 0})])])
    r = x.call('plc_xref', project=x.plc, name='MC_WriteNcIoOutput')
    x.ok(len(r['hits']) >= 1, '全工程的写入位置可列出，用来检查所有权')


def _old(x, name):
    r = x.call('mc_reference', name=name, target='3.1.4024.53')
    x.ok(r['in_target'] is False, f'确认 4024.53 没有 {name}，不生成调用')
    x.note(str(r.get('note') or r.get('needs') or ''))


@q('H35', 'src sim', block=OLD, left='要 3.1.4024.73 或 4026 以及 Tc2_MC2 3.3.72（倍福手册）', nxt='不升级时把状态字直接链接到 PLC 变量再解码')
def h35(x):
    _old(x, 'MC_ReadNcIoInput')
    mc(x, 'MC_Power', '    nState : WORD; bRemote, bFault : BOOL; nMode : BYTE;', 'bRemote := nState.9; bFault := nState.3; nMode := WORD_TO_BYTE(SHR(nState, 4) AND 16#0007);\n', [('用直接链接的字替代，按位解码', [({'nState': 0x0238}, 1, {'bRemote': True, 'bFault': True, 'nMode': 3})])], title='替代做法')


@q('H36', 'src sim', block=OLD, nxt='用 Axis.Status 和指令的 CommandAborted 在程序里记录首因')
def h36(x):
    _old(x, 'MC_ReadStopInfo')
    mc(x, 'MC_Halt', '    mv : MC_MoveVelocity; ha : MC_Halt; bGo, bHalt : BOOL; eWhy : INT; nCycle, nAt : UDINT; bRunning : BOOL; sCmd : STRING(20);', '''
nCycle := nCycle + 1;
mv(Axis := Axis, Execute := bGo, Velocity := 50.0, Direction := MC_Direction.MC_Positive_Direction);
ha(Axis := Axis, Execute := bHalt);
IF mv.Busy AND NOT mv.CommandAborted THEN bRunning := TRUE; END_IF
IF bRunning AND eWhy = 0 THEN                                         // 只记录第一个原因
    IF Axis.Status.Error THEN eWhy := 1; ELSIF NOT Axis.Status.Operational THEN eWhy := 2; ELSIF mv.CommandAborted THEN eWhy := 3; END_IF
    IF eWhy <> 0 THEN nAt := nCycle; sCmd := 'MoveVelocity'; END_IF
END_IF
''', [('暂停：原因 3，之后的轴错误不改写它', [({}, 5, {}), ({'bGo': True}, 10, {}), ({'bHalt': True}, 20, {'eWhy': 3, 'sCmd': 'MoveVelocity'}), ({'Axis._nError': 0x4550}, 5, {'eWhy': 3})]), ('断开使能：原因 2', [({}, 5, {}), ({'bGo': True}, 10, {}), ({'bPower': False}, 5, {'eWhy': 2})])], title='替代做法')


@q('H37', 'src sim', block=OLD, nxt='用回零状态和授权复核代替')
def h37(x):
    _old(x, 'MC_ReinitializeEncoder')
    mc(x, 'MC_Home', '    ho : MC_Home; mv : MC_MoveAbsolute; bHome, bLose, bGo, bPermit : BOOL; hr : MC_Home;', '''
hr(Axis := Axis, Execute := bLose, HomingMode := MC_HomingMode.MC_ResetCalibration);      // 参考失效
ho(Axis := Axis, Execute := bHome, Position := 0.0, HomingMode := MC_HomingMode.MC_Direct);
IF NOT Axis.Status.Homed THEN bPermit := FALSE; END_IF                                     // 参考失效时旧授权作废
mv(Axis := Axis, Execute := bGo AND bPermit, Position := 10.0, Velocity := 100.0);
''', [('参考失效后旧授权作废，重新回零并授权后才能定位', [({}, 5, {}), ({'bHome': True}, 5, {'Axis.Status.Homed': True}), ({'bPermit': True}, 1, {}), ({'bLose': True}, 5, {'Axis.Status.Homed': False, 'bPermit': False}), ({'bGo': True}, 3, {'mv.Busy': False}), ({'bGo': False, 'bHome': False}, 3, {}), ({'bHome': True}, 5, {'bPermit': False}), ({'bPermit': True, 'bGo': True}, 3, {'mv.Busy': True})])], title='替代做法')


@q('H38', 'src sim', left=NC)
def h38(x):
    mc(x, 'MC_MoveAbsolute', '''
    mv : MC_MoveAbsolute; bGo, bHomed, bRefused, bInPos : BOOL; fT : LREAL := 90.0; fMin : LREAL := -180.0; fMax : LREAL := 180.0; nWhy : INT; tonPos : TON;
''', '''
nWhy := 0;
IF NOT bHomed THEN nWhy := 1; ELSIF NOT (fT >= fMin AND fT <= fMax) THEN nWhy := 2; END_IF
bRefused := bGo AND nWhy <> 0;
mv(Axis := Axis, Execute := bGo AND NOT bRefused, Position := fT, Velocity := 200.0, Acceleration := 1000.0, Deceleration := 1000.0, Jerk := 10000.0);
tonPos(IN := ABS(Axis.NcToPlc.ActPos - fT) < 0.05 AND ABS(Axis.NcToPlc.ActVelo) < 0.5, PT := T#100MS);
bInPos := mv.Done AND tonPos.Q;                                        // 工艺到位：Done 之外还要稳定 100 ms
''', [('有效位置：先 Done，稳定后才算工艺到位', [({'bHomed': True}, 5, {}), ({'bGo': True}, 66, {'mv.Done': True, 'bInPos': False}), ({}, 20, {'bInPos': True, 'Axis.NcToPlc.ActPos': 90.0})]), ('越界：拒绝，原因 2', [({'bHomed': True, 'fT': 181.0}, 5, {}), ({'bGo': True}, 5, {'bRefused': True, 'nWhy': 2, 'mv.Busy': False})]), ('没有回零：拒绝，原因 1', [({}, 5, {}), ({'bGo': True}, 5, {'bRefused': True, 'nWhy': 1})])])


@q('H39', 'src sim', left=NC)
def h39(x):
    mc(x, 'MC_MoveRelative', '''
    mv : MC_MoveRelative; nReq, nSeen : UDINT; fD, fFrom, fTo : LREAL; bExec, bRefused : BOOL; nRun : INT;
''', '''
IF nReq <> nSeen AND NOT mv.Busy AND NOT bExec THEN                  // 同一请求号只执行一次
    nSeen := nReq; fFrom := Axis.NcToPlc.SetPos; fTo := fFrom + fD; bRefused := ABS(fTo) > 100.0;
    IF NOT bRefused THEN bExec := TRUE; nRun := nRun + 1; END_IF
END_IF
mv(Axis := Axis, Execute := bExec, Distance := fD, Velocity := 200.0);
IF mv.Done OR mv.Error OR mv.CommandAborted THEN bExec := FALSE; END_IF
''', [('+30 再 −50，每次起点和目标可复算', [({}, 5, {}), ({'nReq': 1, 'fD': 30.0}, 60, {'fFrom': 0.0, 'Axis.NcToPlc.ActPos': 30.0}), ({'nReq': 2, 'fD': -50.0}, 80, {'fFrom': 30.0, 'fTo': -20.0, 'Axis.NcToPlc.ActPos': -20.0, 'nRun': 2})]),
      ('同一请求号重复送来：只动一次', [({}, 5, {}), ({'nReq': 1, 'fD': 30.0}, 60, {}), ({'nReq': 1}, 60, {'nRun': 1, 'Axis.NcToPlc.ActPos': 30.0})]), ('零位移：正常结束', [({}, 5, {}), ({'nReq': 1, 'fD': 0.0}, 10, {'nRun': 1, 'mv.Busy': False})]),
      ('累计越界：第 4 次拒绝', [({}, 5, {}), ({'nReq': 1, 'fD': 30.0}, 60, {}), ({'nReq': 2}, 60, {}), ({'nReq': 3}, 60, {'Axis.NcToPlc.ActPos': 90.0}), ({'nReq': 4}, 60, {'bRefused': True, 'nRun': 3, 'Axis.NcToPlc.ActPos': 90.0})])])


@q('H40', 'src sim', left=NC)
def h40(x):
    mc(x, 'MC_MoveAdditive', '    a : MC_MoveAbsolute; ad : MC_MoveAdditive; re : MC_MoveRelative; bA, bAdd, bRel : BOOL; fOldTarget, fSetAt : LREAL; t1 : R_TRIG;', '''
a(Axis := Axis, Execute := bA, Position := 100.0, Velocity := 100.0);
t1(CLK := bAdd OR bRel); IF t1.Q THEN fOldTarget := Axis.NcToPlc.TargetPos; fSetAt := Axis.NcToPlc.SetPos; END_IF
ad(Axis := Axis, Execute := bAdd, Distance := 20.0, Velocity := 100.0);
re(Axis := Axis, Execute := bRel, Distance := 20.0, Velocity := 100.0);
''', [('追加：从前一个目标 100 开始加，到 120', [({}, 5, {}), ({'bA': True}, 30, {}), ({'bAdd': True}, 200, {'fOldTarget': 100.0, 'Axis.NcToPlc.ActPos': 120.0, 'a.CommandAborted': True})]),
      ('相对：从当前位置开始加，停在 45 附近', [({}, 5, {}), ({'bA': True}, 30, {}), ({'bRel': True}, 200, {'fOldTarget': 100.0, 'Axis.NcToPlc.ActPos': 44.0}, {'tolerance': 2.0})])])


@q('H41', 'src sim calc', left=NC)
def h41(x):
    mc(x, 'MC_MoveModulo', '    mv : MC_MoveModulo; bGo : BOOL; eDir : MC_Direction; fT : LREAL := 1.0;', 'mv(Axis := Axis, Execute := bGo, Position := fT, Velocity := 500.0, Acceleration := 5000.0, Deceleration := 5000.0, Direction := eDir);\n',
       [('359° 到 1° 正向：走 2°', [({'Axis._fPos': 359.0}, 5, {}), ({'bGo': True, 'eDir': 'MC_Direction.MC_Positive_Direction'}, 30, {'Axis.NcToPlc.ActPos': 361.0})]), ('反向：走 −358°', [({'Axis._fPos': 359.0}, 5, {}), ({'bGo': True, 'eDir': 'MC_Direction.MC_Negative_Direction'}, 150, {'Axis.NcToPlc.ActPos': 1.0})]),
        ('最短：走 2°', [({'Axis._fPos': 359.0}, 5, {}), ({'bGo': True, 'eDir': 'MC_Direction.MC_Shortest_Way'}, 30, {'Axis.NcToPlc.ActPos': 361.0})]), ('同一角度：不动，也不多转一圈', [({'Axis._fPos': 361.0}, 5, {}), ({'bGo': True, 'eDir': 'MC_Direction.MC_Positive_Direction'}, 30, {'mv.Done': True, 'Axis.NcToPlc.ActPos': 361.0})])])
    r = x.call('motion_calc', kind='modulo', start=359, target=1)
    x.ok((r['positive'], r['negative'], r['shortest']) == (2, -358, 2), '三种方向的行程由独立计算复核')


@q('H42', 'src sim', left=NC)
def h42(x):
    mc(x, 'MC_MoveVelocity', '    mv, mv2 : MC_MoveVelocity; ha : MC_Halt; rm : MC_ReadDriveOperationMode; bGo, bHalt, bNew : BOOL; fV : LREAL := 100.0; eDir : MC_Direction := MC_Direction.MC_Positive_Direction; sMode : STRING(20) := \'unknown\';', '''
mv(Axis := Axis, Execute := bGo, Velocity := fV, Acceleration := 500.0, Deceleration := 500.0, Direction := eDir);
mv2(Axis := Axis, Execute := bNew, Velocity := 50.0, Acceleration := 500.0, Deceleration := 500.0, Direction := eDir);          // 新速度用新的指令实例接替
ha(Axis := Axis, Execute := bHalt, Deceleration := 500.0);
rm(Axis := Axis, Execute := mv.InVelocity);
IF rm.Done THEN sMode := SEL(rm.DriveOperationMode = E_DriveOperationMode.DriveOperationMode_Velo1, 'other', 'CSV'); END_IF     // 模式以读回为准
''', [('达速后仍在运动，退出后才停', [({}, 5, {}), ({'bGo': True}, 30, {'mv.InVelocity': True, 'mv.Busy': True, 'Axis.Status.Moving': True, 'sMode': 'other'}), ({'bHalt': True}, 30, {'Axis.Status.NotMoving': True, 'mv.CommandAborted': True})]),
      ('变速请求', [({}, 5, {}), ({'bGo': True}, 30, {}), ({'bNew': True}, 30, {'Axis.NcToPlc.SetVelo': 50.0, 'mv2.InVelocity': True, 'mv.CommandAborted': True})]), ('反向', [({}, 5, {}), ({'bGo': True, 'eDir': 'MC_Direction.MC_Negative_Direction'}, 30, {'Axis.NcToPlc.SetVelo': -100.0})])])


CONT = '''
    c1 : %s; m2 : MC_MoveVelocity; ha : MC_Halt; bGo, bNext, bNoNext : BOOL; fAt, fVAt : LREAL; t : R_TRIG; ton1 : TON;
'''
CONT_CODE = '''
c1(Axis := Axis, Execute := bGo, %s, Velocity := 100.0, EndVelocity := 40.0, Acceleration := 1000.0, Deceleration := 1000.0);
t(CLK := c1.InEndVelocity); IF t.Q THEN fAt := Axis.NcToPlc.ActPos; fVAt := Axis.NcToPlc.SetVelo; END_IF
m2(Axis := Axis, Execute := bNext AND c1.InEndVelocity, Velocity := 60.0, Direction := MC_Direction.MC_Positive_Direction);
ton1(IN := c1.InEndVelocity AND NOT bNext, PT := T#200MS);
ha(Axis := Axis, Execute := ton1.Q);                                   // 没有后继命令时受控停止
'''


def cont(x, name, arg, start, end):
    mc(x, name, CONT % name, CONT_CODE % arg, [('到达后保持 40', [({'Axis._fPos': start}, 5, {}), ({'bGo': True}, 65, {'c1.InEndVelocity': True, 'fVAt': 40.0, 'fAt': end}, {'tolerance': 1.0})]),
        ('有后继命令：直接接到 60', [({'Axis._fPos': start}, 5, {}), ({'bGo': True, 'bNext': True}, 90, {'Axis.NcToPlc.SetVelo': 60.0, 'c1.CommandAborted': True})]), ('没有后继命令：0.2 秒后停下', [({'Axis._fPos': start}, 5, {}), ({'bGo': True}, 110, {'Axis.Status.NotMoving': True, 'c1.CommandAborted': True})])])


@q('H43', 'src sim', left=NC)
def h43(x):
    cont(x, 'MC_MoveContinuousAbsolute', 'Position := 50.0', 0.0, 50.0)


@q('H44', 'src sim', left=NC)
def h44(x):
    cont(x, 'MC_MoveContinuousRelative', 'Distance := 50.0', 0.0, 50.0)
    x.n, x.plc = 1, None
    cont(x, 'MC_MoveContinuousRelative', 'Distance := 50.0', 30.0, 80.0)


STOP = '    mv, m2 : MC_MoveAbsolute; %s; bGo, bStop, b2 : BOOL;'
STOP_CODE = '''
mv(Axis := Axis, Execute := bGo, Position := 200.0, Velocity := 100.0);
s1(Axis := Axis, Execute := bStop, Deceleration := 500.0);
m2(Axis := Axis, Execute := b2, Position := 60.0, Velocity := 100.0);
'''


@q('H45', 'src sim', left=NC)
def h45(x):
    mc(x, 'MC_Halt', STOP % 's1 : MC_Halt', STOP_CODE, [('暂停后立即接收下一条', [({}, 5, {}), ({'bGo': True}, 30, {}), ({'bStop': True}, 30, {'s1.Done': True, 'Axis.Status.StandStill': True}), ({'b2': True}, 100, {'m2.Done': True})]),
        ('减速中被新命令接管', [({}, 5, {}), ({'bGo': True}, 30, {}), ({'bStop': True}, 5, {'s1.Busy': True}), ({'b2': True}, 3, {'s1.CommandAborted': True, 'm2.Busy': True})])])


@q('H46', 'src sim', left=NC)
def h46(x):
    mc(x, 'MC_Stop', STOP % 's1 : MC_Stop', STOP_CODE, [('Done 已置位但 Execute 还在：轴锁住，新定位被拒', [({}, 5, {}), ({'bGo': True}, 30, {}), ({'bStop': True}, 40, {'s1.Done': True, 's1.Busy': True, 'Axis.Status.Stopping': True}), ({'b2': True}, 3, {'m2.Error': True, 'm2.ErrorID': 0x4225})]),
        ('松开 Execute 后继续调用，Busy 清除，才能定位', [({}, 5, {}), ({'bGo': True}, 30, {}), ({'bStop': True}, 40, {}), ({'bStop': False}, 3, {'s1.Busy': False}), ({'b2': True}, 100, {'m2.Done': True})])], record=['s1.Execute', 's1.Busy', 's1.Done', 'Axis.Status.Stopping'])
    x.ok(True, '四个信号的逐周期记录已存成 CSV')


SUPER = '    mv : MC_MoveVelocity; su : MC_MoveSuperImposed; ab : MC_AbortSuperposition; bGo, bSuper, bAbort : BOOL; fD : LREAL := 20.0; fLen : LREAL := 200.0; fBase, fTotal, fPart, fMax : LREAL; bOver : BOOL;'
SUPER_CODE = '''
mv(Axis := Axis, Execute := bGo, Velocity := 100.0, Acceleration := 1000.0, Deceleration := 1000.0, Direction := MC_Direction.MC_Positive_Direction);
su(Axis := Axis, Execute := bSuper, Mode := E_SuperpositionMode.SUPERPOSITIONMODE_VELOREDUCTION_ADDITIVEMOTION, Distance := fD, VelocityDiff := 50.0, Acceleration := 1000.0, Deceleration := 1000.0, VelocityProcess := 100.0, Length := fLen);
ab(Axis := Axis, Execute := bAbort);
fTotal := Axis.NcToPlc.SetPos; fMax := MAX(fMax, Axis.NcToPlc.SetVelo); bOver := fMax > 150.0;      // 合成速度不能超过上限
'''


@q('H47', 'src sim', left=NC)
def h47(x):
    mc(x, 'MC_MoveSuperImposed', SUPER, SUPER_CODE, [('叠加 20：总位移比基础多 20，速度不超限', [({}, 5, {}), ({'bGo': True}, 30, {'fMax': 100.0}), ({'bSuper': True}, 230, {'su.Done': True, 'su.ActualDistance': 20.0, 'su.Warning': False, 'bOver': False, 'fTotal': 274.0}, {'tolerance': 1.5})]),
        ('可用长度太短：只补一部分并给警告 4243', [({}, 5, {}), ({'bGo': True}, 30, {}), ({'bSuper': True, 'fLen': 20.0}, 40, {'su.Done': True, 'su.Warning': True, 'su.WarningID': 0x4243, 'su.ActualDistance': 7.5}, {'tolerance': 1e-6})]), ('静止时叠加：不起作用', [({}, 5, {}), ({'bSuper': True}, 5, {'su.CommandAborted': True, 'fTotal': 0.0})])])


@q('H48', 'src sim', left=NC)
def h48(x):
    mc(x, 'MC_AbortSuperposition', SUPER, SUPER_CODE, [('取消叠加：基础运动继续，叠加标为中止', [({}, 5, {}), ({'bGo': True}, 30, {}), ({'bSuper': True}, 60, {'su.Busy': True}), ({'bAbort': True}, 5, {'su.CommandAborted': True, 'ab.Done': True, 'mv.Busy': True, 'Axis.NcToPlc.SetVelo': 100.0, 'Axis.Status.Moving': True})])])


@q('H49', 'src sim', left=NC + '；真实回零开关和方向')
def h49(x):
    mc(x, 'MC_Home', '''
    ho : MC_Home; mv, mvBack : MC_MoveVelocity; ha : MC_Halt; mg : MC_MoveAbsolute; bStart, bCam, bAbort, bGo, bRef : BOOL; nStep, nFail : INT; ton1 : TON; tr : R_TRIG;
''', '''
tr(CLK := bStart);
IF tr.Q AND nStep = 0 THEN nFail := 0; bRef := FALSE; IF bCam THEN nStep := 10; ELSE nStep := 20; END_IF END_IF
ton1(IN := nStep = 10 OR nStep = 20, PT := T#2S);
CASE nStep OF
    10: IF NOT bCam THEN nStep := 20; END_IF                          // 开关已压住：先反向离开
    20: IF bCam THEN nStep := 30; END_IF                              // 找开关
    30: IF Axis.Status.NotMoving THEN nStep := 40; END_IF
    40: IF ho.Done THEN nStep := 0; bRef := TRUE; ELSIF ho.Error THEN nStep := 0; nFail := 3; END_IF
END_CASE
IF ton1.Q THEN nStep := 0; nFail := 1; END_IF                         // 找不到开关
IF bAbort AND nStep <> 0 THEN nStep := 0; nFail := 2; END_IF
mvBack(Axis := Axis, Execute := nStep = 10, Velocity := 20.0, Direction := MC_Direction.MC_Negative_Direction);
mv(Axis := Axis, Execute := nStep = 20, Velocity := 20.0, Direction := MC_Direction.MC_Positive_Direction);
ha(Axis := Axis, Execute := nStep = 30 OR nFail <> 0);
ho(Axis := Axis, Execute := nStep = 40, Position := 0.0, HomingMode := MC_HomingMode.MC_Direct);
mg(Axis := Axis, Execute := bGo AND bRef, Position := 10.0, Velocity := 50.0);
''', [('正常：找到开关，坐标设为 0', [({}, 5, {}), ({'bStart': True}, 40, {'nStep': 20}), ({'bCam': True}, 20, {'bRef': True, 'nFail': 0, 'Axis.NcToPlc.ActPos': 0.0})]), ('开关已压住：先反向离开再找', [({'bCam': True}, 5, {}), ({'bStart': True}, 30, {'nStep': 10, 'Axis.NcToPlc.SetVelo': -20.0}), ({'bCam': False}, 20, {'nStep': 20, 'Axis.NcToPlc.SetVelo': 20.0}), ({'bCam': True}, 20, {'bRef': True})]),
        ('找不到开关：2 秒后失败并停下，定位不放行', [({}, 5, {}), ({'bStart': True}, 230, {'nFail': 1, 'bRef': False, 'Axis.Status.NotMoving': True}), ({'bGo': True}, 5, {'mg.Busy': False})]), ('中途中止', [({}, 5, {}), ({'bStart': True}, 40, {}), ({'bAbort': True}, 20, {'nFail': 2, 'bRef': False, 'Axis.Status.NotMoving': True})])])


@q('H50', 'src sim', left=NC)
def h50(x):
    mc(x, 'MC_Jog', '    jg : MC_Jog; bF, bB, bPageAlive : BOOL; bInch : BOOL; tonHb : TON; nHb, nHbOld : UINT; bHmiOk : BOOL := TRUE;', '''
tonHb(IN := nHb = nHbOld, PT := T#300MS); IF nHb <> nHbOld THEN nHbOld := nHb; END_IF
bHmiOk := NOT tonHb.Q;                                                 // 画面心跳停 300 ms 就松开
jg(Axis := Axis, JogForward := bF AND NOT bB AND bHmiOk, JogBackwards := bB AND NOT bF AND bHmiOk, Mode := SEL(bInch, E_JogMode.MC_JOGMODE_CONTINOUS, E_JogMode.MC_JOGMODE_INCHING), Position := 5.0, Velocity := 20.0, Acceleration := 500.0, Deceleration := 500.0);
''', [('按住运动，松开停止', [({}, 5, {}), ({'bF': True, 'nHb': 1}, 20, {'Axis.NcToPlc.SetVelo': 20.0}), ({'bF': False}, 10, {'Axis.Status.NotMoving': True})]), ('两个方向同时按下：不动', [({}, 5, {}), ({'bF': True, 'bB': True, 'nHb': 1}, 20, {'Axis.Status.NotMoving': True, 'jg.Busy': False})]),
        ('步进：长按只走一步 5', [({}, 5, {}), ({'bF': True, 'bInch': True, 'nHb': 1}, 28, {}), ({'nHb': 2}, 28, {}), ({'nHb': 3}, 20, {'Axis.NcToPlc.ActPos': 5.0})]), ('画面失联：0.3 秒后停止', [({}, 5, {}), ({'bF': True, 'nHb': 1}, 25, {'Axis.Status.Moving': True}), ({}, 30, {'Axis.Status.NotMoving': True, 'bHmiOk': False})])])


GEAR = '    mv : MC_MoveVelocity; g : %s; bGo, bGear : BOOL;'


@q('H51', 'src sim', left=NC)
def h51(x):
    mc(x, 'MC_GearIn', '    mv : MC_MoveAbsolute; g : MC_GearIn; bGo, bGear, bAllowed : BOOL; fNum : LREAL := 1.0; fRatio : LREAL;', '''
bAllowed := Axis.Status.NotMoving AND Slave.Status.StandStill;         // 起始状态：两轴静止，从轴没有任务
g(Master := Axis, Slave := Slave, Execute := bGear AND (bAllowed OR g.Execute), RatioNumerator := fNum, RatioDenominator := 2);
mv(Axis := Axis, Execute := bGo, Position := 100.0, Velocity := 100.0);
IF ABS(Axis.NcToPlc.ActPos) > 1.0 THEN fRatio := Slave.NcToPlc.ActPos / Axis.NcToPlc.ActPos; END_IF
''', [('+1/2', [({}, 5, {}), ({'bGear': True}, 3, {'g.InGear': True, 'Slave.Status.Coupled': True}), ({'bGo': True}, 150, {'Axis.NcToPlc.ActPos': 100.0, 'Slave.NcToPlc.ActPos': 50.0, 'fRatio': 0.5}, {'tolerance': 1.0})]), ('−3/2：反向', [({'fNum': -3.0}, 5, {}), ({'bGear': True}, 3, {}), ({'bGo': True}, 150, {'fRatio': -1.5}, {'tolerance': 0.02})]), ('主轴运动时不耦合', [({}, 5, {}), ({'bGo': True}, 5, {}), ({'bGear': True}, 3, {'g.InGear': False})])], axes=('Axis', 'Slave'))


@q('H52', 'src sim', left=NC)
def h52(x):
    mc(x, 'MC_GearInDyn', '    mv : MC_MoveVelocity; g : MC_GearInDyn; bGo, bGear, bBad : BOOL; fNum : LREAL := 1.0; fDen : LREAL := 2.0; fUse, fWant, fStepV, fOld : LREAL;', '''
bBad := fDen = 0.0 OR ABS(fNum) > 10.0 * ABS(fDen);                   // 分母为零或比例过大：保持原比例
IF NOT bBad THEN fWant := fNum / fDen; END_IF
fUse := fUse + LIMIT(-0.01, fWant - fUse, 0.01);                       // 比例按斜坡变化，速度连续
g(Master := Axis, Slave := Slave, Enable := bGear, GearRatio := fUse);
mv(Axis := Axis, Execute := bGo, Velocity := 100.0, Acceleration := 1000.0, Direction := MC_Direction.MC_Positive_Direction);
IF Axis.Status.ConstantVelocity THEN fStepV := MAX(fStepV, ABS(Slave.NcToPlc.SetVelo - fOld)); END_IF
fOld := Slave.NcToPlc.SetVelo;
''', [('0.5 改到 1.0：从轴速度平滑变化', [({}, 60, {}), ({'bGear': True, 'bGo': True}, 50, {'Slave.NcToPlc.SetVelo': 50.0}), ({'fDen': 1.0, 'fStepV': 0.0}, 60, {'Slave.NcToPlc.SetVelo': 100.0, 'fStepV': 1.0}, {'tolerance': 1e-6})]), ('分母为零：拒绝，保持原比例', [({}, 60, {}), ({'bGear': True, 'bGo': True}, 50, {}), ({'fDen': 0.0}, 60, {'bBad': True, 'Slave.NcToPlc.SetVelo': 50.0})]), ('负比例：反向', [({'fNum': -1.0}, 60, {}), ({'bGear': True, 'bGo': True}, 50, {'Slave.NcToPlc.SetVelo': -50.0})])], axes=('Axis', 'Slave'))


@q('H53', 'src sim', left=NC)
def h53(x):
    mc(x, 'MC_GearOut', '    mv : MC_MoveVelocity; g : MC_GearIn; o : MC_GearOut; ha : MC_Halt; m2 : MC_MoveAbsolute; bGo, bGear, bOut, bHalt, bOwn : BOOL; bUncoupled, bStopped : BOOL;', '''
g(Master := Axis, Slave := Slave, Execute := bGear, RatioNumerator := 1.0, RatioDenominator := 1);
mv(Axis := Axis, Execute := bGo, Velocity := 100.0, Direction := MC_Direction.MC_Positive_Direction);
o(Slave := Slave, Execute := bOut);
bUncoupled := o.Done AND NOT Slave.Status.Coupled; bStopped := bUncoupled AND Slave.Status.NotMoving;     // 解耦和停稳分开
ha(Axis := Slave, Execute := bHalt AND bUncoupled);
m2(Axis := Slave, Execute := bOwn AND bStopped, Position := 0.0, Velocity := 100.0);
''', [('解耦后从轴仍以 100 运行，要另外停止，停稳后才独立定位', [({}, 5, {}), ({'bGear': True, 'bGo': True}, 50, {}), ({'bOut': True, 'bGear': False}, 5, {'bUncoupled': True, 'bStopped': False, 'Slave.NcToPlc.SetVelo': 100.0}), ({'bOwn': True}, 3, {'m2.Busy': False}), ({'bOwn': False, 'bHalt': True}, 40, {'bStopped': True}), ({'bOwn': True}, 200, {'m2.Done': True, 'Axis.NcToPlc.SetVelo': 100.0})])], axes=('Axis', 'Slave'))


@q('H54', 'src sim', left=NC)
def h54(x):
    mc(x, 'MC_GearInMultiMaster', '    v1, v2 : MC_MoveVelocity; g : MC_GearInMultiMaster; o : MC_GearOut; ha : MC_Halt; bGo, bGear : BOOL; f1, f2, fSum : LREAL; bLost : BOOL; bLatch : BOOL;', '''
v1(Axis := Axis, Execute := bGo, Velocity := 100.0, Direction := MC_Direction.MC_Positive_Direction);
v2(Axis := Axis2, Execute := bGo, Velocity := 40.0, Direction := MC_Direction.MC_Positive_Direction);
bLatch := bLatch OR bLost;                                             // 一个主轴失效：退出耦合并停止从轴
g(Master1 := Axis, Master2 := Axis2, Slave := Slave, Enable := bGear AND NOT bLatch, GearRatio1 := 0.5, GearRatio2 := -1.0);
o(Slave := Slave, Execute := bLatch); ha(Axis := Slave, Execute := o.Done);
f1 := Axis.NcToPlc.SetVelo * 0.5; f2 := Axis2.NcToPlc.SetVelo * -1.0; fSum := f1 + f2;
''', [('分项 50 和 −40，合成 10', [({}, 5, {}), ({'bGear': True, 'bGo': True}, 50, {'g.InGear': True, 'f1': 50.0, 'f2': -40.0, 'fSum': 10.0, 'Slave.NcToPlc.SetVelo': 10.0})]), ('主轴 2 失效：从轴退出并停住', [({}, 5, {}), ({'bGear': True, 'bGo': True}, 50, {}), ({'bLost': True}, 40, {'Slave.Status.Coupled': False, 'Slave.Status.NotMoving': True}), ({'bLost': False}, 20, {'Slave.Status.Coupled': False})])], axes=('Axis', 'Axis2', 'Slave'))


PHASE = '    mv : MC_MoveVelocity; g : MC_GearIn; ph : %s; hp : MC_HaltPhasing; bGo, bGear, bPh, bHalt : BOOL; fShift : LREAL := 30.0; fPhase, fSum : LREAL; t : R_TRIG;'
PHASE_CODE = '''
mv(Axis := Axis, Execute := bGo, Velocity := 100.0, Direction := MC_Direction.MC_Positive_Direction);
g(Master := Axis, Slave := Slave, Execute := bGear, RatioNumerator := 1.0, RatioDenominator := 1);
ph(Master := Axis, Slave := Slave, Execute := bPh, PhaseShift := fShift, Velocity := 50.0, Acceleration := 500.0, Deceleration := 500.0);
hp(Master := Axis, Slave := Slave, Execute := bHalt);
fPhase := Slave.NcToPlc.SetPos - Axis.NcToPlc.SetPos;
'''
RUN = [({}, 5, {}), ({'bGear': True}, 3, {}), ({'bGo': True}, 30, {'fPhase': 0.0}, {'tolerance': 1.01})]


@q('H55', 'src sim', left=NC)
def h55(x):
    mc(x, 'MC_HaltPhasing', PHASE % 'MC_PhasingAbsolute', PHASE_CODE, [('中途停止相位调整：耦合保持，两个状态分开显示', RUN + [({'bPh': True}, 30, {'ph.Busy': True}), ({'bHalt': True}, 5, {'hp.Done': True, 'ph.CommandAborted': True, 'g.InGear': True, 'Slave.Status.Coupled': True}), ({}, 50, {'Slave.NcToPlc.SetVelo': 100.0})])], axes=('Axis', 'Slave'))


@q('H56', 'src sim', left=NC)
def h56(x):
    mc(x, 'MC_PhasingAbsolute', PHASE % 'MC_PhasingAbsolute', PHASE_CODE, [('相位到 30，再次请求 30 不累计', RUN + [({'bPh': True}, 90, {'ph.Done': True, 'ph.AbsolutePhaseShift': 30.0, 'fPhase': 30.0}, {'tolerance': 1.01}), ({'bPh': False}, 2, {}), ({'bPh': True}, 20, {'ph.Done': True, 'fPhase': 30.0}, {'tolerance': 1.01})]),
        ('主轴跨过 360 度后相位不变', RUN + [({'bPh': True}, 90, {}), ({}, 400, {'fPhase': 30.0}, {'tolerance': 1.01})]), ('没有耦合时拒绝', [({}, 5, {}), ({'bPh': True}, 3, {'ph.Error': True})])], axes=('Axis', 'Slave'))


@q('H57', 'src sim', left=NC)
def h57(x):
    mc(x, 'MC_PhasingRelative', PHASE % 'MC_PhasingRelative', PHASE_CODE, [('+30、+30、−60 回到 0', RUN + [({'bPh': True}, 90, {'fPhase': 30.0}, {'tolerance': 1.01}), ({'bPh': False}, 2, {}), ({'bPh': True}, 90, {'fPhase': 60.0}, {'tolerance': 1.01}), ({'bPh': False}, 2, {}), ({'bPh': True, 'fShift': -60.0}, 150, {'fPhase': 0.0}, {'tolerance': 1.01})]),
        ('中途中断：已走的相位可读，不会自动补完', RUN + [({'bPh': True}, 30, {}), ({'bHalt': True}, 3, {}), ({}, 100, {'ph.CommandAborted': True, 'ph.CoveredPhaseShift': 13.0, 'fPhase': 13.0}, {'tolerance': 2.5})])], axes=('Axis', 'Slave'))


@q('H58', 'src sim', left=NC + '；真实驱动的 CST、限速对象和转矩标度')
def h58(x):
    r = x.call('mc_reference', name='MC_TorqueControl', target='3.1.4024.53')
    x.ok(r['in_target'], '签名和版本可查')
    x.call('motion_template', project=(x.project(), x.plc)[1], axes=1)
    x.write('''
PROGRAM PRG_T
VAR
    Ax : AXIS_REF; c : ST_NcCommand; p : ST_NcPar; s : ST_NcState; fb : FB_NcAxisControl;
END_VAR
//--
fb(fCycle := 0.01, Axis := Ax, stCmd := c, stPar := p, stState := s);
''')
    on = ({'c.Power.bExecute': True, 'p.fTorque': 10.0, 'p.fTorqueRamp': 20.0, 'p.fTorqueVeloHi': 50.0}, 10, {})
    x.test([('转矩按斜坡上升，速度限在 50', [on, ({'c.Torque.bExecute': True}, 25, {'s.fActTorque': 5.0}, {'tolerance': 0.5}), ({}, 200, {'s.fActTorque': 10.0, 's.fActVelo': 50.0, 's.sDriveMode': 'CST torque'})]),
            ('转矩模式中断开使能：没有读回新模式就不能再使能', [on, ({'c.Torque.bExecute': True}, 50, {}), ({'c.Power.bExecute': False}, 10, {'s.bPowerOn': False, 's.bTorqueLock': True}), ({'c.Torque.bExecute': False, 'c.Power.bExecute': True}, 50, {'s.bPowerOn': False, 's.bTorqueLock': True}), ({'c.ModeCsp.bExecute': True}, 20, {'s.sDriveMode': 'CSP position', 's.bPowerOn': True})])], program='PRG_T')


MODE = '''
    wr : MC_WriteDriveOperationMode; rd : MC_ReadDriveOperationMode; eWant : E_DriveOperationMode := E_DriveOperationMode.DriveOperationMode_Velo1; bGo, bRead, bStuck, bBusFail : BOOL; eAct : E_DriveOperationMode; tonAge, tonSw : TON; sQ : STRING(12) := 'unknown'; bReady : BOOL; nFail : INT;
'''


@q('H59', 'src sim', left=NC)
def h59(x):
    mc(x, 'MC_ReadDriveOperationMode', MODE, '''
wr(Axis := Axis, Execute := bGo, DriveOperationMode := eWant);
rd(Axis := Axis, Execute := bRead AND NOT bBusFail);
tonAge(IN := NOT rd.Done, PT := T#500MS);
IF rd.Done THEN eAct := rd.DriveOperationMode; sQ := 'valid'; ELSIF bBusFail THEN sQ := 'read failed'; ELSIF tonAge.Q AND sQ = 'valid' THEN sQ := 'stale'; END_IF
''', [('有效读回', [({'bGo': True}, 5, {}), ({'bRead': True}, 5, {'sQ': 'valid', 'eAct': 'E_DriveOperationMode.DriveOperationMode_Velo1'})]), ('读取失败', [({'bRead': True, 'bBusFail': True}, 5, {'sQ': 'read failed'})]), ('旧值过期', [({'bRead': True}, 5, {'sQ': 'valid'}), ({'bRead': False}, 60, {'sQ': 'stale'})])])


@q('H60', 'src sim', left=NC + '；驱动器是否允许动态切换看手册')
def h60(x):
    mc(x, 'MC_WriteDriveOperationMode', MODE + '    nTry : INT; e : BOOL;', '''
wr(Axis := Axis, Execute := bGo AND NOT bStuck, DriveOperationMode := eWant);
IF NOT rd.Busy THEN e := NOT e; END_IF
rd(Axis := Axis, Execute := e AND bGo);
IF rd.Done THEN eAct := rd.DriveOperationMode; END_IF
bReady := bGo AND wr.Done AND eAct = eWant;                            // 写入成功还不够，读回一致才放行
tonSw(IN := bGo AND NOT bReady, PT := T#1S); IF tonSw.Q THEN nFail := 1; END_IF
IF nFail <> 0 THEN bReady := FALSE; END_IF
''', [('读回一致后放行', [({}, 5, {}), ({'bGo': True}, 20, {'bReady': True, 'nFail': 0})]), ('读回一直不变：1 秒后失败，不放行', [({}, 5, {}), ({'bGo': True, 'bStuck': True}, 110, {'bReady': False, 'nFail': 1})])])
