"""E: sequences, I/O and process. F: fieldbus."""
from bank import q

SITE = '真实 XAE 编译和现场信号'


@q('E01', 'src', left='与实物端子逐点核对')
def e01(x):
    f = x.csv('points.csv', ['变量', '端子', '方向', '类型', '极性', '说明'], [('bStart', 'Term 2.1', 'DI', 'BOOL', '常开', '启动'), ('bStop', 'Term 2.2', 'DI', 'BOOL', '常闭', '停止'), ('bValve', 'Term 3.1', 'DO', 'BOOL', '', '阀'), ('bLamp', 'Term 3.1', 'DO', 'BOOL', '', '灯')])
    e = x.call('io_points', action='generate', file=f)
    x.ok('Term 3.1' in str(e['problems']) and e['result'] == 'WARNING', '同一端子用了两次：报出')
    rows = [{'tag': 'bStart', 'terminal': 'Term 2 (EL1008)^Channel 1^Input', 'direction': 'DI', 'type': 'BOOL', 'comment': '启动'}, {'tag': 'bStop', 'terminal': 'Term 2 (EL1008)^Channel 2^Input', 'direction': 'DI', 'type': 'BOOL', 'polarity': '常闭', 'comment': '停止'},
            {'tag': 'bValve', 'terminal': 'Term 3 (EL2008)^Channel 1^Output', 'direction': 'DO', 'type': 'BOOL', 'comment': '阀'}]
    g = x.call('io_points', action='generate', rows=rows)
    code = g['gvl']['declaration']
    x.ok('AT %I*' in code and 'AT %Q*' in code and '逻辑取反' in code and g['programs'], '每点生成变量、方向和说明，常闭点生成取反后的逻辑信号')
    x.project()
    x.call('plc_change', project=x.plc, build=False, changes=[dict({k: v for k, v in o.items() if k != 'call'}, op='write') for o in [g['gvl'], *g['programs']]])
    x.ok(x.call('io_points', action='check', rows=rows, project=x.plc)['result'] == 'PASS', '点表和程序一致')
    x.write('PROGRAM PRG_W\nVAR\nEND_VAR\n//--\nGVL_IO.bValve := GVL_IO.bStart;\nPROGRAM PRG_W2\nVAR\nEND_VAR\n//--\nGVL_IO.bValve := FALSE;\nGVL_IO.bStop_Raw := TRUE;\n')
    p = {i['tag']: i['problem'] for i in x.call('io_points', action='check', rows=rows, project=x.plc)['project_problems']}
    x.ok('写了输入变量' in p['bStop'] and '多个对象' in p['bValve'], '核对：程序写了输入变量、同一输出在两处写入')
    rows[0]['direction'] = 'DO'
    r = x.call('io_points', action='check', rows=rows + [{'tag': 'bMissing', 'terminal': 'T9', 'direction': 'DI', 'type': 'BOOL'}], project=x.plc)
    p = {i['tag']: i['problem'] for i in r['project_problems']}
    x.ok('方向冲突' in p['bStart'] and '没有这个' in p['bMissing'] and r['result'] == 'FAIL', '方向冲突和漏接报错')


@q('E02', 'src sim', left=SITE)
def e02(x):
    x.write('''
FUNCTION_BLOCK FB_Cyl
VAR_INPUT
    bExtend, bRetract, bReset, bSwOut, bSwIn : BOOL; tMax : TIME := T#2S;
END_VAR
VAR_OUTPUT
    qOut, qIn, bError : BOOL; nError : INT; sLast : STRING(10) := 'unknown';
END_VAR
VAR
    tMove, tNone : TON;
END_VAR
//--
qOut := bExtend AND NOT bRetract AND NOT bError;
qIn := bRetract AND NOT bExtend AND NOT bError;
tMove(IN := (qOut AND NOT bSwOut) OR (qIn AND NOT bSwIn), PT := tMax);
tNone(IN := NOT qOut AND NOT qIn AND NOT bSwOut AND NOT bSwIn AND NOT bError, PT := tMax);
IF NOT bError THEN
    IF bSwOut AND bSwIn THEN nError := 1; ELSIF tMove.Q THEN nError := 2; ELSIF tNone.Q THEN nError := 3; END_IF
    bError := nError <> 0;
END_IF
IF bError THEN qOut := FALSE; qIn := FALSE; END_IF
IF bSwOut XOR bSwIn THEN sLast := SEL(bSwOut, 'in', 'out'); END_IF
IF bReset AND NOT bExtend AND NOT bRetract THEN bError := FALSE; nError := 0; END_IF
''')
    x.test([('伸出、缩回', [({'bSwIn': True}, 1, {'sLast': 'in'}), ({'bExtend': True}, 20, {'qOut': True, 'qIn': False}), ({'bSwIn': False, 'bSwOut': True}, 5, {'sLast': 'out', 'bError': False}), ({'bExtend': False, 'bRetract': True}, 5, {'qIn': True, 'qOut': False})]),
            ('两端同亮', [({'bSwIn': True}, 1, {}), ({'bSwOut': True}, 1, {'nError': 1, 'sLast': 'in'})]), ('两端皆灭', [({'bSwIn': True}, 1, {}), ({'bSwIn': False}, 210, {'nError': 3, 'sLast': 'in'})]),
            ('运动超时并锁存，保留最后有效位置', [({'bSwIn': True}, 1, {}), ({'bExtend': True, 'bSwIn': False}, 210, {'nError': 2, 'qOut': False, 'sLast': 'in'}), ({'bSwOut': True}, 10, {'nError': 2, 'bError': True}), ({'bExtend': False, 'bReset': True}, 2, {'bError': False})]),
            ('两个线圈同时请求：都不输出', [({'bSwIn': True, 'bExtend': True, 'bRetract': True}, 3, {'qOut': False, 'qIn': False})])], fb='FB_Cyl')


SEQ = '''
TYPE E_Mode :
(
    Auto := 0, Manual := 1, SingleStep := 2
) INT;
END_TYPE
TYPE E_Step :
(
    Idle := 0, Clamp := 10, Move := 20, Check := 30, Release := 40, Back := 50, Fault := 900
) INT;
END_TYPE
FUNCTION_BLOCK FB_Seq
VAR_INPUT
    eMode : E_Mode; bStart, bNext, bStop, bReset : BOOL; bClamped, bInPos, bChecked, bReleased, bHome : BOOL; tMax : TIME := T#1S;
END_VAR
VAR_OUTPUT
    eStep : E_Step; eFrom : E_Step; qClamp, qMove, qCheck, qBack : BOOL; nParts : UDINT; sWait : STRING(20);
END_VAR
VAR
    t : TON; rNext, rStart, rReset : R_TRIG; bGo : BOOL; eOld : E_Step;
END_VAR
//--
rNext(CLK := bNext); rStart(CLK := bStart); rReset(CLK := bReset);
bGo := NOT bStop AND (eMode = E_Mode.Auto OR rNext.Q);                 // 单步和手动：每个上升沿走一步
t(IN := eStep <> E_Step.Idle AND eStep <> E_Step.Fault AND eStep = eOld AND NOT bStop AND sWait <> '', PT := tMax);
eOld := eStep; sWait := '';
CASE eStep OF
    E_Step.Idle:    IF rStart.Q AND bHome THEN eStep := E_Step.Clamp; END_IF
    E_Step.Clamp:   IF NOT bClamped THEN sWait := 'clamped'; ELSIF bGo THEN eStep := E_Step.Move; END_IF
    E_Step.Move:    IF NOT bInPos THEN sWait := 'in position'; ELSIF bGo THEN eStep := E_Step.Check; END_IF
    E_Step.Check:   IF NOT bChecked THEN sWait := 'checked'; ELSIF bGo THEN eStep := E_Step.Release; END_IF
    E_Step.Release: IF NOT bReleased THEN sWait := 'released'; ELSIF bGo THEN eStep := E_Step.Back; END_IF
    E_Step.Back:    IF NOT bHome THEN sWait := 'home'; ELSIF bGo THEN eStep := E_Step.Idle; nParts := nParts + 1; END_IF
    E_Step.Fault:   IF rReset.Q THEN eStep := SEL(eFrom >= E_Step.Release, E_Step.Clamp, eFrom); END_IF     // 恢复点
END_CASE
IF t.Q THEN eFrom := eOld; eStep := E_Step.Fault; END_IF
qClamp := eStep >= E_Step.Clamp AND eStep <= E_Step.Check;
qMove := eStep = E_Step.Move AND NOT bStop; qCheck := eStep = E_Step.Check AND NOT bStop; qBack := eStep = E_Step.Back AND NOT bStop;
'''


@q('E03', 'src sim', left=SITE)
def e03(x):
    x.write(SEQ)
    x.test([('自动：条件依次满足走完一件', [({'bHome': True}, 1, {}), ({'bStart': True}, 1, {'eStep': 10, 'qClamp': True}), ({'bClamped': True}, 1, {'eStep': 20, 'qMove': True}), ({'bInPos': True, 'bHome': False}, 1, {'eStep': 30}), ({'bChecked': True}, 1, {'eStep': 40, 'qClamp': False}), ({'bReleased': True}, 1, {'eStep': 50}), ({}, 1, {'sWait': 'home'}), ({'bHome': True}, 1, {'eStep': 0, 'nParts': 1})]),
            ('单步：每按一次走一步', [({'eMode': 2, 'bHome': True, 'bClamped': True, 'bInPos': True}, 1, {}), ({'bStart': True}, 20, {'eStep': 10}), ({'bNext': True}, 20, {'eStep': 20}), ({'bNext': False}, 1, {}), ({'bNext': True}, 5, {'eStep': 30})]),
            ('超时：停在故障步并给恢复点', [({'bHome': True}, 1, {}), ({'bStart': True}, 120, {'eStep': 900, 'eFrom': 10, 'qClamp': False}), ({'bReset': True}, 2, {'eStep': 10})]), ('停止时输出关闭，不计超时', [({'bHome': True}, 1, {}), ({'bStart': True}, 1, {}), ({'bClamped': True}, 1, {'eStep': 20}), ({'bStop': True}, 300, {'eStep': 20, 'qMove': False})])], fb='FB_Seq')


@q('E04', 'sim calc', left='短脉冲的硬件采集要用带时间戳或锁存的端子')
def e04(x):
    x.write('''
FUNCTION_BLOCK FB_Debounce
VAR_INPUT
    bIn : BOOL; tMin : TIME := T#30MS; tPulse : TIME; tCycle : TIME := T#10MS;
END_VAR
VAR_OUTPUT
    bOut : BOOL; bNotDetectable : BOOL;
END_VAR
VAR
    a, b : TON;
END_VAR
//--
a(IN := bIn, PT := tMin); b(IN := NOT bIn, PT := tMin);
IF a.Q THEN bOut := TRUE; ELSIF b.Q THEN bOut := FALSE; END_IF
bNotDetectable := tPulse < tCycle + tCycle;                  // 短于两个周期：软件不能保证看到
''')
    x.test([('抖动被滤掉', [({'bIn': True}, 1, {}), ({'bIn': False}, 1, {}), ({'bIn': True}, 2, {'bOut': False}), ({}, 2, {'bOut': True}), ({'bIn': False}, 2, {'bOut': True}), ({'bIn': True}, 2, {'bOut': True})]),
            ('5 ms 脉冲在 10 ms 周期下不能保证采到：明确提示', [({'tPulse': 5}, 1, {'bNotDetectable': True}), ({'tPulse': 40}, 1, {'bNotDetectable': False})])], fb='FB_Debounce')
    x.note('可检出范围：脉宽 ≥ 2 个周期才保证至少采到一次；10 ms 周期时为 20 ms')


@q('E05', 'src sim', left='传感器的校准证书和端子的故障位')
def e05(x):
    x.write('''
TYPE ST_Ana :
STRUCT
    nRaw : INT; fmA : LREAL; fValue : LREAL; bValid : BOOL; nState : INT;       // 0 正常，1 断线，2 饱和，3 量程不符
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_Ana
VAR_INPUT
    nRaw : INT; fLow : LREAL := 0.0; fHigh : LREAL := 10.0; fZero : LREAL; fTermHigh : LREAL := 10.0;
END_VAR
VAR_OUTPUT
    st : ST_Ana;
END_VAR
//--
st.nRaw := nRaw;
st.fmA := 4.0 + INT_TO_LREAL(nRaw) * 16.0 / 32767.0;
st.nState := 0;
IF st.fmA < 3.6 THEN st.nState := 1; ELSIF nRaw >= 32767 THEN st.nState := 2; ELSIF fHigh <> fTermHigh THEN st.nState := 3; END_IF
st.bValid := st.nState = 0;
IF st.bValid THEN st.fValue := fLow + (st.fmA - 4.0) / 16.0 * (fHigh - fLow) - fZero; END_IF
''')
    x.test([('12 mA = 5.0，零偏 0.1 后 4.9', [({'nRaw': 16384}, 1, {'st.fValue': 5.0, 'st.bValid': True}, {'tolerance': 0.001}), ({'fZero': 0.1}, 1, {'st.fValue': 4.9}, {'tolerance': 0.001})]), ('断线：无效，保留原始码，不显示有效的 0', [({'nRaw': 16384}, 1, {}), ({'nRaw': -8191}, 1, {'st.bValid': False, 'st.nState': 1, 'st.nRaw': -8191})]),
            ('饱和', [({'nRaw': 32767}, 1, {'st.nState': 2, 'st.bValid': False})]), ('量程不符', [({'nRaw': 100, 'fTermHigh': 16.0}, 1, {'st.nState': 3})])], fb='FB_Ana')


@q('E06', 'sim data', left='参数只用于模拟对象，不能带到现场')
def e06(x):
    x.write('''
FUNCTION_BLOCK FB_Pi
VAR_INPUT
    bAuto : BOOL; fSet, fAct, fMan : LREAL; bSensorOk : BOOL := TRUE; fKp : LREAL := 4.0; fTi : LREAL := 20.0; fMin : LREAL := 0.0; fMax : LREAL := 100.0; fCycle : LREAL := 0.1;
END_VAR
VAR_OUTPUT
    fOut : LREAL; bLimited : BOOL; nState : INT;            // 0 手动，1 自动，2 传感器失效
END_VAR
VAR
    fI, fRaw : LREAL;
END_VAR
//--
IF NOT bSensorOk THEN nState := 2; fOut := fMin; fI := 0.0; bLimited := FALSE; RETURN; END_IF
IF NOT bAuto THEN nState := 0; fOut := LIMIT(fMin, fMan, fMax); fI := fOut - fKp * (fSet - fAct); RETURN; END_IF     // 跟随：切换无扰
nState := 1;
fRaw := fKp * (fSet - fAct) + fI;
fOut := LIMIT(fMin, fRaw, fMax);
bLimited := fRaw <> fOut;
IF NOT bLimited OR (fRaw > fMax AND fSet < fAct) OR (fRaw < fMin AND fSet > fAct) THEN fI := fI + fKp * (fSet - fAct) * fCycle / fTi; END_IF     // 抗积分饱和
PROGRAM PRG_Heat
VAR
    pi1 : FB_Pi; fT : LREAL := 20.0; fDead : ARRAY[0..19] OF LREAL; i : INT; fOut : LREAL;
END_VAR
//--
pi1(fAct := fT); fOut := pi1.fOut;
fT := fT + (fDead[i] * 1.0 - (fT - 20.0)) * 0.1 / 60.0;             // 一阶对象加 2 s 滞后
fDead[i] := fOut; i := (i + 1) MOD 20;
''')
    r = x.test([('阶跃到 60 度', [({'pi1.fSet': 60.0, 'pi1.bAuto': True}, 6000, {'fT': 60.0}, {'tolerance': 0.5})]), ('手自动切换没有跳变', [({'pi1.fSet': 60.0, 'pi1.fMan': 30.0}, 3000, {'pi1.nState': 0, 'fOut': 30.0}), ({'pi1.bAuto': True}, 1, {'fOut': 30.0}, {'tolerance': 0.5})]),
                ('传感器故障：输出回最小并单独标明', [({'pi1.fSet': 60.0, 'pi1.bAuto': True}, 100, {'pi1.nState': 1}), ({'pi1.bSensorOk': False}, 1, {'pi1.nState': 2, 'fOut': 0.0})])], program='PRG_Heat', cycle_ms=100, record=['pi1.fSet', 'fT', 'fOut'])
    s = x.call('signal_analyze', file=r['recorded']['file'], simulated=True, report=True, analyses=[{'type': 'step', 'cmd': 'pi1.fSet', 'fb': 'fT', 'band': 1.0, 'to_time': 599.0}])['analyses'][0]['result']
    x.ok('steps' in s, '阶跃响应曲线和报告已生成（只代表模拟对象）')


@q('E07', 'src sim', left=SITE)
def e07(x):
    x.write('''
FUNCTION_BLOCK FB_Track
VAR_INPUT
    bIn, bOut, bDownstreamFull : BOOL; fStep : LREAL := 1.0; fLength : LREAL := 50.0; fWindow : LREAL := 6.0;
END_VAR
VAR_OUTPUT
    bRun : BOOL; nIn, nOut, nLost, nExtra, nOn, nLastOut : UDINT;
END_VAR
VAR
    aNo : ARRAY[1..16] OF UDINT; aPos : ARRAY[1..16] OF LREAL; i, k : INT; rIn, rOut : R_TRIG; nNo : UDINT;
END_VAR
//--
rIn(CLK := bIn); rOut(CLK := bOut);
bRun := NOT bDownstreamFull;
IF bRun THEN FOR i := 1 TO 16 DO IF aNo[i] <> 0 THEN aPos[i] := aPos[i] + fStep; END_IF END_FOR END_IF
IF rIn.Q THEN
    FOR i := 1 TO 16 DO IF aNo[i] = 0 THEN nNo := nNo + 1; aNo[i] := nNo; aPos[i] := 0.0; nIn := nIn + 1; EXIT; END_IF END_FOR
END_IF
IF rOut.Q THEN
    k := 0;
    FOR i := 1 TO 16 DO IF aNo[i] <> 0 AND ABS(aPos[i] - fLength) <= fWindow THEN k := i; EXIT; END_IF END_FOR
    IF k = 0 THEN nExtra := nExtra + 1; ELSE nLastOut := aNo[k]; aNo[k] := 0; nOut := nOut + 1; END_IF
END_IF
FOR i := 1 TO 16 DO IF aNo[i] <> 0 AND aPos[i] > fLength + fWindow THEN aNo[i] := 0; nLost := nLost + 1; END_IF END_FOR
nOn := nIn - nOut - nLost;
''')
    one = ({'bIn': True}, 1, {}), ({'bIn': False}, 9, {})
    x.test([('连续来料：两件依次离开，序号正确', [*one, *one, ({}, 31, {'nIn': 2, 'nOn': 2}), ({'bOut': True}, 1, {'nOut': 1, 'nLastOut': 1}), ({'bOut': False}, 9, {}), ({'bOut': True}, 1, {'nOut': 2, 'nLastOut': 2, 'nOn': 0, 'nLost': 0})]),
            ('掉件：到出口没有看到，计入丢失，数量守恒', [*one, ({}, 60, {'nLost': 1, 'nOn': 0, 'nOut': 0, 'nIn': 1})]), ('下游占满：停带，位置不变', [*one, ({'bDownstreamFull': True}, 200, {'bRun': False, 'nLost': 0, 'nOn': 1})]), ('多出来的件单独标记', [({'bOut': True}, 1, {'nExtra': 1, 'nOut': 0})])], fb='FB_Track')


@q('E08', 'src sim', left='真实网络断开的时序')
def e08(x):
    x.write('''
FUNCTION_BLOCK FB_HandS
VAR_INPUT
    bRequest, bComOk, bJobDone : BOOL; nReqNo : UDINT; nAckNo : UDINT;
END_VAR
VAR_OUTPUT
    bPermit, bBusy, bComplete : BOOL; nDoneNo, nJobs : UDINT; sIgnored : STRING(20);
END_VAR
//--
sIgnored := '';
bPermit := bComOk AND NOT bBusy AND NOT bComplete;
IF bRequest AND bComOk THEN
    IF nReqNo = nDoneNo THEN sIgnored := 'already done';
    ELSIF bPermit AND nReqNo > nDoneNo THEN bBusy := TRUE; nJobs := nJobs + 1;
    ELSIF nReqNo < nDoneNo THEN sIgnored := 'old number'; END_IF
END_IF
IF bBusy AND bJobDone THEN bBusy := FALSE; bComplete := TRUE; nDoneNo := nReqNo; END_IF
IF bComplete AND bComOk AND nAckNo = nDoneNo THEN bComplete := FALSE; END_IF
''')
    x.test([('一次完整握手', [({'bComOk': True, 'bRequest': True, 'nReqNo': 1}, 1, {'bBusy': True}), ({'bJobDone': True}, 1, {'bComplete': True, 'nDoneNo': 1}), ({'bJobDone': False, 'nAckNo': 1}, 2, {'bComplete': False, 'nJobs': 1})]),
            ('完成后断线重连，请求仍在：不重复加工', [({'bComOk': True, 'bRequest': True, 'nReqNo': 1}, 1, {}), ({'bJobDone': True}, 1, {}), ({'bJobDone': False, 'bComOk': False}, 50, {'bComplete': True}), ({'bComOk': True}, 5, {'nJobs': 1, 'sIgnored': 'already done'})]),
            ('迟到的旧确认和旧请求不起作用', [({'bComOk': True, 'bRequest': True, 'nReqNo': 5}, 1, {}), ({'bJobDone': True}, 1, {}), ({'bJobDone': False, 'nAckNo': 4}, 3, {'bComplete': True}), ({'nReqNo': 3}, 1, {'nJobs': 1, 'sIgnored': 'old number'})])], fb='FB_HandS')


@q('E09', 'src sim', left='真实相机的通信')
def e09(x):
    x.write('''
FUNCTION_BLOCK FB_Vision
VAR_INPUT
    bPart : BOOL; nPartNo : UDINT; bResult : BOOL; nResultNo : UDINT; bGood : BOOL; tMax : TIME := T#200MS;
END_VAR
VAR_OUTPUT
    aNo : ARRAY[0..3] OF UDINT; aState : ARRAY[0..3] OF INT;           // 0 空，1 等待，2 合格，3 不合格，4 超时
    aLoose : ARRAY[0..7] OF UDINT; nLoose : INT;
END_VAR
VAR
    r1, r2 : R_TRIG; aTon : ARRAY[0..3] OF TON; i : INT; bFound : BOOL;
END_VAR
//--
r1(CLK := bPart); r2(CLK := bResult);
IF r1.Q THEN i := UDINT_TO_INT(nPartNo MOD 4); aNo[i] := nPartNo; aState[i] := 1; aTon[i](IN := FALSE); END_IF
FOR i := 0 TO 3 DO aTon[i](IN := aState[i] = 1, PT := tMax); IF aTon[i].Q THEN aState[i] := 4; END_IF END_FOR
IF r2.Q THEN
    i := UDINT_TO_INT(nResultNo MOD 4);
    IF aNo[i] = nResultNo AND aState[i] = 1 THEN aState[i] := SEL(bGood, 3, 2);
    ELSIF nLoose < 8 THEN aLoose[nLoose] := nResultNo; nLoose := nLoose + 1; END_IF
END_IF
''')
    p = lambda n: [({'bPart': True, 'nPartNo': n}, 1, {}), ({'bPart': False}, 1, {})]
    x.test([('错序到达：按工件号绑定', [*p(1), *p(2), ({'bResult': True, 'nResultNo': 2, 'bGood': True}, 1, {'aState[2]': 2, 'aState[1]': 1}), ({'bResult': False}, 1, {}), ({'bResult': True, 'nResultNo': 1, 'bGood': False}, 1, {'aState[1]': 3})]),
            ('超时后晚到：不改工件状态，进未匹配队列', [*p(1), ({}, 30, {'aState[1]': 4}), ({'bResult': True, 'nResultNo': 1, 'bGood': True}, 1, {'aState[1]': 4, 'nLoose': 1, 'aLoose[0]': 1})]), ('不认识的号不绑到下一件', [*p(1), ({'bResult': True, 'nResultNo': 9}, 1, {'aState[1]': 1, 'nLoose': 1})])], fb='FB_Vision')


@q('E10', 'src sim', left=SITE)
def e10(x):
    x.write('''
TYPE ST_Rec :
STRUCT
    nId : UINT; fSpeed : LREAL; fForce : LREAL;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_Recipe
VAR_INPUT
    stEdit : ST_Rec; bStage, bChange, bRunning, bEmpty, bHome : BOOL; bPart : BOOL; nOrder : UDINT := 10; bFailAt : BOOL;
END_VAR
VAR_OUTPUT
    stActive : ST_Rec := (nId := 1, fSpeed := 100.0, fForce := 10.0); stStaged : ST_Rec; bStaged, bOrderDone : BOOL; nCount : UDINT; sReason : STRING(30);
END_VAR
VAR
    r1, r2, r3 : R_TRIG; stOld : ST_Rec;
END_VAR
//--
r1(CLK := bStage); r2(CLK := bChange); r3(CLK := bPart);
IF r1.Q THEN stStaged := stEdit; bStaged := TRUE; END_IF                    // 运行中只进暂存区
IF r2.Q THEN
    sReason := '';
    IF NOT bStaged THEN sReason := 'nothing staged'; ELSIF bRunning THEN sReason := 'running'; ELSIF NOT bEmpty THEN sReason := 'parts inside'; ELSIF NOT bHome THEN sReason := 'not home';
    ELSIF stStaged.nId = 0 OR stStaged.fSpeed <= 0.0 OR stStaged.fSpeed > 500.0 THEN sReason := 'value out of range';
    ELSE stOld := stActive; stActive := stStaged; IF bFailAt THEN stActive := stOld; sReason := 'restored'; ELSE bStaged := FALSE; nCount := 0; END_IF END_IF
END_IF
IF r3.Q AND nCount < nOrder THEN nCount := nCount + 1; END_IF
bOrderDone := nCount >= nOrder;
''')
    s = {'stEdit.nId': 2, 'stEdit.fSpeed': 200.0, 'stEdit.fForce': 5.0, 'bStage': True}
    ready = {'bEmpty': True, 'bHome': True}
    x.test([('运行中：只进暂存区', [({**s, 'bRunning': True, 'bChange': True}, 1, {'stActive.nId': 1, 'stStaged.nId': 2, 'sReason': 'running'})]), ('条件齐全后切换', [({**s, **ready, 'bChange': True}, 1, {'stActive.nId': 2, 'nCount': 0, 'sReason': ''})]),
            ('切换失败：恢复上一有效版本', [({**s, **ready, 'bChange': True, 'bFailAt': True}, 1, {'stActive.nId': 1, 'stActive.fSpeed': 100.0, 'sReason': 'restored'})]), ('超范围拒绝', [({**s, **ready, 'stEdit.fSpeed': 900.0, 'bChange': True}, 1, {'stActive.nId': 1, 'sReason': 'value out of range'})]),
            ('工单计数', [({'nOrder': 2, 'bPart': True}, 1, {'nCount': 1}), ({'bPart': False}, 1, {}), ({'bPart': True}, 5, {'nCount': 2, 'bOrderDone': True})])], fb='FB_Recipe')


@q('E11', 'src sim', left=SITE)
def e11(x):
    x.write('''
TYPE E_Resume :
(
    GoOn := 0, Recheck := 1, Scrap := 2
) INT;
END_TYPE
FUNCTION_BLOCK FB_Resume
VAR_INPUT
    bPause, bResume, bPowerLoss, bConfirm : BOOL; nStep : INT; fForceHeld : LREAL; nPartNo : UDINT;
END_VAR
VAR_OUTPUT
    bRun : BOOL := TRUE; eResume : E_Resume; nGoto : INT; sReason : STRING(40); aTrace : ARRAY[0..7] OF UDINT; nTrace : INT;
END_VAR
VAR
    r1, r2 : R_TRIG; aRule : ARRAY[0..3] OF E_Resume := [E_Resume.GoOn, E_Resume.GoOn, E_Resume.Recheck, E_Resume.Scrap]; bLost : BOOL;
END_VAR
//--
r1(CLK := bPause OR bPowerLoss); r2(CLK := bResume);
IF r1.Q THEN
    bRun := FALSE; bLost := bPowerLoss; eResume := aRule[LIMIT(0, nStep, 3)]; nGoto := nStep; sReason := '';
    IF bLost AND eResume = E_Resume.GoOn AND nStep > 0 THEN eResume := E_Resume.Recheck; END_IF
    IF eResume = E_Resume.Recheck THEN sReason := 'check again first'; nGoto := MAX(nStep - 1, 0); ELSIF eResume = E_Resume.Scrap THEN sReason := 'joining interrupted'; nGoto := 0; END_IF
    IF nTrace < 8 THEN aTrace[nTrace] := nPartNo * 1000 + INT_TO_UDINT(nStep) * 10 + INT_TO_UDINT(eResume); nTrace := nTrace + 1; END_IF
END_IF
IF r2.Q AND NOT bRun AND NOT bPause AND NOT bPowerLoss AND (eResume = E_Resume.GoOn OR bConfirm) THEN bRun := TRUE; END_IF
''')
    x.test([('搬运中暂停：可直接续做', [({'nStep': 1, 'nPartNo': 7, 'bPause': True}, 1, {'bRun': False, 'eResume': 0}), ({'bPause': False, 'bResume': True}, 1, {'bRun': True, 'nGoto': 1, 'aTrace[0]': 7010})]),
            ('掉电：退一步重检，不自动继续', [({'nStep': 1, 'nPartNo': 7, 'bPowerLoss': True}, 1, {'eResume': 1, 'nGoto': 0}), ({'bPowerLoss': False, 'bResume': True}, 1, {'bRun': False, 'sReason': 'check again first'}), ({'bResume': False, 'bConfirm': True}, 1, {}), ({'bResume': True}, 1, {'bRun': True})]),
            ('焊接、压合中断：报废并写原因', [({'nStep': 3, 'nPartNo': 7, 'bPause': True}, 1, {'eResume': 2, 'sReason': 'joining interrupted', 'aTrace[0]': 7032})])], fb='FB_Resume')


# ------------------------------------------------------------------ F: fieldbus
from bank import samples as sm        # noqa: E402

BUS = '真实总线'


@q('F01', 'src', left=BUS + '：现场快照用 ethercat_status 只读获取')
def f01(x):
    p = x.tsproj(io=sm.drives(4))
    esi = x.file('SV1.xml', sm.esi('#x00020000'))
    row = lambda n, pr='0x1234', rev='0x10000', sn='': {'name': n, 'vendor': '0x999', 'product': pr, 'revision': rev, 'serial': sn}
    r = x.call('io_compare', file=p, actual=[row('Drive 1'), row('Drive 3', rev='0x20000'), row('Drive 4')])
    x.ok(r['result'] == 'DIFFERENT' and '缺' in str(r['differences']), '缺站按物理位置报出')
    r = x.call('io_compare', file=p, actual=[row('Drive 1'), row('Drive 2', rev='0x20000'), row('X', pr='0x7777'), row('Drive 4')])
    x.ok('版本' in str(r['differences']) and '型号' in str(r['differences']), '不同 Revision 和不同型号分别报出')
    r = x.call('io_compare', file=p, actual=[row('Drive 1', sn='11'), row('Drive 2', sn='33'), row('Drive 3', sn='22'), row('Drive 4', sn='44')], expected_serials={'Drive 2': '22', 'Drive 3': '33'})
    x.ok(r['result'] == 'DIFFERENT' and '相同型号互换' in str(r['differences']), '相同型号互换：靠序列号识别')
    e = x.call('esi_read', file=esi, project=p, box='Drive 1')
    x.ok(e['project_box']['same_revision'] is False, 'ESI 版本与工程不同时写明，只比较，不改拓扑')


@q('F02', 'src', left='NC 侧的单位以驱动器手册为准')
def f02(x):
    f = x.file('SV1.xml', sm.esi())
    d = x.call('esi_read', file=f)
    r, t = d['rx_pdos'][0]['entries'], d['tx_pdos'][0]['entries']
    x.ok([(e['object'], e['bit_offset'], e['bits']) for e in r[:3]] == [('6040:00', 0, 16), ('607A:00', 16, 32), ('60FF:00', 48, 32)] and d['direction'].startswith('RxPDO 是从站接收'), '以从站为方向基准，列出位偏移、长度、类型')
    x.write('GVL GVL_D\nVAR_GLOBAL\n    nStatus AT %I* : UINT;\n    nPos AT %I* : UDINT;\n    nTarget AT %Q* : DINT;\nEND_VAR\n')
    p = x.tsproj(['Axis 1'], io=sm.drives(1), links=[('TIPC^PLC1^PLC1 Instance', 'PlcTask Inputs^GVL_D.nPos', 'TIID^Master^Drive 1', 'Ch1 Inputs^Position actual value'), ('TIPC^PLC1^PLC1 Instance', 'PlcTask Inputs^GVL_D.nStatus', 'TIID^Master^Drive 1', 'Ch1 Inputs^Statusword')])
    b = x.call('esi_read', file=f, project=p, box='Drive 1')['project_box']
    x.ok(all(e['in_description'] for e in b['entries']) and b['same_revision'], '工程里的 PDO 与设备描述逐项一致')
    want = {e['name']: e['type'] for e in t}
    have = {'GVL_D.' + s['name']: s['type'] for s in x.call('plc_variables', file=x.files()['GVL_D'])['variables']}
    x.ok(want['Position actual value'] == 'DINT' and have['GVL_D.nPos'] == 'UDINT', '有符号类型错误：设备是 DINT，PLC 用了 UDINT')
    rows = [{'tag': 'nPos', 'terminal': 'Drive 1^Position actual value', 'direction': 'AI', 'type': 'DINT'}]
    c = x.call('io_points', action='check', rows=rows, project=x.plc, system=p)
    x.ok(any('类型不同' in i['problem'] for i in c['project_problems']), '类型核对也可用点表一次做完')


@q('F03', 'data', left=BUS)
def f03(x):
    f = x.file('al.csv', 'Time,Slave,State,Code,WcState\n0,1,OP,0,0\n0,2,OP,0,0\n0,3,OP,0,0\n1.5,2,SAFEOP+ERR,16#001B,1\n1.6,3,SAFEOP+ERR,16#001B,1\n2,4,PREOP,16#001D,1\n')
    r = x.call('bus_replay', file=f, kind='ethercat')
    a = r['first_abnormal']
    x.ok(a['slave'] == '2' and a['t'] == 1.5 and a['al_code'] == '16#001B' and a['hint'], '最早掉站的是 2 号站，1.5 秒，状态码 16#001B 有含义和检查方向')
    x.ok({i['slave']: i['state'] for i in r['not_in_op_at_end']} == {'2': 'SAFEOP', '3': 'SAFEOP', '4': 'PREOP'}, '停在 PREOP 和掉出 OP 的站分开列')


@q('F04', 'src sim data', left=BUS)
def f04(x):
    x.write('''
FUNCTION_BLOCK FB_Fresh
VAR_INPUT
    bWcState : BOOL; nFrame : UINT; fIn : LREAL; tMax : TIME := T#50MS;
END_VAR
VAR_OUTPUT
    fOut : LREAL; bValid, bGrey : BOOL; tAge : TIME; nLost : UDINT;
END_VAR
VAR
    nOld : UINT; t : TON;
END_VAR
//--
t(IN := bWcState OR nFrame = nOld, PT := T#10M);
tAge := t.ET;
IF bWcState OR nFrame = nOld THEN nLost := nLost + 1; ELSE fOut := fIn; END_IF       // fOut 是最后一个有效值
nOld := nFrame;
bValid := NOT bWcState AND tAge < tMax;
bGrey := NOT bValid;
''')
    x.test([('计数在变：有效', [({'nFrame': 1, 'fIn': 5.0}, 1, {'fOut': 5.0, 'bValid': True})]), ('WcState 异常：立刻置灰，标为旧值', [({'nFrame': 1, 'fIn': 5.0}, 1, {}), ({'bWcState': True, 'nFrame': 2, 'fIn': 0.0}, 1, {'bValid': False, 'bGrey': True, 'fOut': 5.0})]),
            ('冻结：帧计数不动 50 ms 后置灰', [({'nFrame': 1, 'fIn': 5.0}, 1, {}), ({}, 4, {'bValid': True}), ({}, 6, {'bValid': False, 'bGrey': True})])], fb='FB_Fresh')
    f = x.csv('fz.csv', ['Time [s]', 'pos'], [(i * 0.01, i * 0.5 if i < 50 else 25.0) for i in range(200)])
    c = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'info'}])['analyses'][0]['result']['columns'][-1]
    x.ok('冻结' in c['verdict'] and c['longest_constant']['samples'] == 150, '记录里的冻结段能找出')


@q('F05', 'src', left='缩放和单位要查该驱动器的手册')
def f05(x):
    d = x.call('esi_read', file=x.file('SV1.xml', sm.esi()))
    o = {i['object']: i for i in d['drive']['objects']}
    x.ok({'6040', '6041', '6060', '6061', '6064', '606C', '6077'} <= set(o) and o['6060']['pdo'][0]['type'] == 'SINT', '控制字、状态字、模式请求和显示、位置、速度、转矩逐项列出')
    x.ok(o['6060']['in_dictionary'] is None, '描述文件里没有对象字典时写“未知”，不猜')
    x.ok(all(d['drive']['modes'][m]['pdo_ready'] for m in ('CSP', 'CSV', 'CST')) and d['drive']['modes']['CST']['speed_limit_mapped'] is False, '三种模式所需的 PDO 是否齐全，CST 没有映射限速已指出')
    n = x.call('esi_read', file=x.file('SV2.xml', sm.esi(velocity=False)))['drive']['modes']['CSV']
    x.ok(n['pdo_ready'] is False and n['missing_in_pdo'], '缺目标速度时 CSV 标为不可用')


EDS = '''[FileInfo]
FileName=d.eds
[DeviceInfo]
VendorName=Demo
ProductName=SV-1
[MandatoryObjects]
SupportedObjects=1
1=0x1000
[1000]
ParameterName=Device type
ObjectType=0x7
DataType=0x0007
AccessType=ro
DefaultValue=0x00020192
PDOMapping=0
[OptionalObjects]
SupportedObjects=2
1=0x6072
2=0x6080
[6072]
ParameterName=Max torque
ObjectType=0x7
DataType=0x0006
AccessType=rw
DefaultValue=1000
LowLimit=0
HighLimit=3000
PDOMapping=1
[6080]
ParameterName=Max motor speed
ObjectType=0x7
DataType=0x0007
AccessType=rw
DefaultValue=3000
PDOMapping=0
'''


@q('F06', 'src', left='在线值用 coe_read 只读读取')
def f06(x):
    p = x.tsproj(io=sm.drives(1, startup=sm.sdo(0x6072, 0, 800, 2, 'Max torque')))
    s = x.call('io_read', file=p, box='Drive 1')['boxes'][0]['startup_list']
    x.ok(s == [{'index': '16#6072:00', 'bytes': 2, 'data': '20 03', 'value': 800, 'comment': 'Max torque'}], '启动列表：每次启动都会写 6072 = 800')
    a = x.file('d.eds', EDS)
    b = x.file('d.dcf', EDS.replace('DefaultValue=3000', 'DefaultValue=3000\nParameterValue=2500'))
    r = x.call('eds_read', file=a, compare_file=b)
    d = {o['object']: o for o in r['objects']}
    x.ok(next(v for k, v in d.items() if k.startswith('6072'))['default'] in (1000, '1000') and r.get('compare'), '设备默认值 1000，与启动列表不同；两份参数文件的差异可列出')
    x.note('覆盖顺序：设备默认值 → 驱动器已保存值 → 每次进入 SAFEOP 前的启动列表 → 运行中 SDO 写入。没有进启动列表也没有保存的参数，重启后失效')


@q('F07', 'src sim', left='真实从站的应答时间')
def f07(x):
    x.write('''
TYPE ST_Mbx :
STRUCT
    bRequest, bAnswer, bAbort : BOOL; nAbort : UDINT; nLen : UDINT; nData : UDINT;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_SdoRead
VAR_INPUT
    bExecute : BOOL; nSlave, nIndex : UINT; nSub : USINT; nWantLen : UDINT := 4; tMax : TIME := T#100MS; nMaxTry : INT := 3;
END_VAR
VAR_IN_OUT
    mbx : ST_Mbx;
END_VAR
VAR_OUTPUT
    bBusy, bDone, bError : BOOL; nData, nErrorId : UDINT; nState, nTry : INT; sWhere : STRING(30);       // nState 1 中止，2 超时，3 长度不符
END_VAR
VAR
    r : R_TRIG; t : TON;
END_VAR
//--
r(CLK := bExecute);
IF r.Q AND NOT bBusy THEN bBusy := TRUE; bDone := FALSE; bError := FALSE; nTry := 1; nState := 0; nErrorId := 0; mbx.bRequest := TRUE; mbx.bAnswer := FALSE; mbx.bAbort := FALSE;
    sWhere := CONCAT(CONCAT(UINT_TO_STRING(nSlave), ':'), CONCAT(CONCAT(UINT_TO_STRING(nIndex), ':'), USINT_TO_STRING(nSub))); END_IF
t(IN := bBusy AND NOT mbx.bAnswer AND NOT mbx.bAbort, PT := tMax);
IF bBusy THEN
    IF mbx.bAbort THEN bBusy := FALSE; bError := TRUE; nState := 1; nErrorId := mbx.nAbort;                // 中止不重试
    ELSIF mbx.bAnswer THEN bBusy := FALSE; IF mbx.nLen = nWantLen THEN bDone := TRUE; nData := mbx.nData; ELSE bError := TRUE; nState := 3; nErrorId := mbx.nLen; END_IF
    ELSIF t.Q THEN IF nTry < nMaxTry THEN nTry := nTry + 1; t(IN := FALSE); mbx.bRequest := TRUE; ELSE bBusy := FALSE; bError := TRUE; nState := 2; END_IF END_IF
END_IF
PROGRAM PRG_S
VAR
    m : ST_Mbx; fb : FB_SdoRead := (nSlave := 1001, nIndex := 16#6041); bGo : BOOL;
END_VAR
//--
fb(bExecute := bGo, mbx := m);
''')
    x.test([('正常', [({'bGo': True}, 3, {'fb.bBusy': True}), ({'m.bAnswer': True, 'm.nLen': 4, 'm.nData': 99}, 1, {'fb.bDone': True, 'fb.nData': 99, 'fb.sWhere': '1001:24641:0'})]), ('中止：保留原始错误码，不重试', [({'bGo': True}, 3, {}), ({'m.bAbort': True, 'm.nAbort': 0x06020000}, 1, {'fb.bError': True, 'fb.nState': 1, 'fb.nErrorId': 0x06020000, 'fb.nTry': 1})]),
            ('超时：重试到上限为止', [({'bGo': True}, 45, {'fb.bError': True, 'fb.nState': 2, 'fb.nTry': 3})]), ('长度不符', [({'bGo': True}, 3, {}), ({'m.bAnswer': True, 'm.nLen': 2}, 1, {'fb.nState': 3, 'fb.bDone': False})])], program='PRG_S')
    c = x.call('code_lookup', items=[{'kind': 'sdo', 'code': '16#06020000'}])['items'][0]
    x.ok(c['found'], '中止码含义：' + c['matches'][0]['text'])


@q('F08', 'data src', left='真实抖动用 rt_status 和 Scope 测')
def f08(x):
    p = x.tsproj(io=sm.drives(1))
    n = 1000
    dc = [0.2 + (15.0 if 500 <= i < 505 else 0.05 * (i % 3)) for i in range(n)]
    f = x.csv('dc.csv', ['Time [s]', 'dc_us', 'exceed', 'lag'], [(i * 0.001, dc[i], int(500 <= i < 505), 0.01 + (0.4 if 502 <= i < 508 else 0.0)) for i in range(n)])
    r = x.call('signal_analyze', file=f, simulated=True, report=True, analyses=[{'type': 'events', 'columns': ['exceed']}, {'type': 'trigger', 'column': 'lag', 'level': 0.2, 'pre': 0.01, 'post': 0.01, 'columns': ['dc_us', 'exceed', 'lag']}, {'type': 'judge', 'column': 'dc_us', 'high': 1.0}])['analyses']
    x.ok(r[0]['result']['events'][0]['t'] == 0.5 and r[1]['result']['time'] == 0.502 and r[2]['result']['out_of_limit'] == 5, '同一时间轴：任务超周期在 0.500 秒，同步偏差同时变大，跟随误差尖峰晚 2 ms 出现')
    d = x.call('esi_read', file=x.file('SV1.xml', sm.esi()))['dc_modes']
    x.ok(d[0]['assign_activate'], '从站支持的同步模式和激活字')
    x.ok(x.call('nc_read', file=x.tsproj(['Axis 1'], io=sm.drives(1)))['nc_tasks'][0]['cycle_ms'] == 2, 'NC 任务周期可读，用来和 Sync 周期对照')


@q('F09', 'src', left='链接位置以 XAE 重新加载后的映射为准')
def f09(x):
    a, b = x.file('r1.xml', sm.esi()), x.file('r2.xml', sm.esi('#x00020000', velocity=False))
    r = x.call('esi_read', file=a, compare_file=b)['compare']
    x.ok(len(r['removed']) == 1 and {c['entry'].split()[2] for c in r['changed']} == {'6071:00', '6060:00'} and r['unchanged'] == 7, '去掉 1 个条目后有 2 个条目移位，7 个不变')
    p = x.tsproj(['Axis 1'], io=sm.drives(1), links=sm.axis_links(1, 1))
    io = x.call('nc_read', file=p)['axes'][0]['io_links']
    x.ok(any('Controlword' in i['to'] for i in io), '受影响的链接可从工程里逐条列出，没变的通道不动')


@q('F10', 'src sim', left='真实掉站恢复')
def f10(x):
    x.write('''
FUNCTION_BLOCK FB_Ready
VAR_INPUT
    bOp, bWcOk, bDriveOk, bEncValid, bModeOk, bAck, bMoveReq : BOOL; tStable : TIME := T#100MS;
END_VAR
VAR_OUTPUT
    bReady, bBus, bDrive, bFeedback, bMode, bMove : BOOL; sFirst : STRING(12);
END_VAR
VAR
    t1, t2 : TON; rAck, rMove : R_TRIG; bLost : BOOL := TRUE;
END_VAR
//--
t1(IN := bOp AND bWcOk, PT := tStable); bBus := t1.Q;
bDrive := bBus AND bDriveOk;
t2(IN := bBus AND bEncValid, PT := tStable); bFeedback := t2.Q;
bMode := bBus AND bModeOk;
sFirst := '';
IF NOT bBus THEN sFirst := 'bus'; ELSIF NOT bDrive THEN sFirst := 'drive'; ELSIF NOT bFeedback THEN sFirst := 'feedback'; ELSIF NOT bMode THEN sFirst := 'mode'; END_IF
rAck(CLK := bAck);
IF sFirst <> '' THEN bLost := TRUE; ELSIF rAck.Q THEN bLost := FALSE; END_IF
bReady := sFirst = '' AND NOT bLost;
rMove(CLK := bMoveReq);
IF NOT bReady THEN bMove := FALSE; ELSIF rMove.Q THEN bMove := TRUE; END_IF             // 掉线前的命令不会重放
''')
    all_ = {'bOp': True, 'bWcOk': True, 'bDriveOk': True, 'bModeOk': True}
    x.test([('回到 OP 但编码器无效：不就绪', [(all_, 50, {'bBus': True, 'bDrive': True, 'bMode': True, 'bFeedback': False, 'bReady': False, 'sFirst': 'feedback'})]),
            ('四项都恢复并确认后才就绪，先前的运动不重放', [({**all_, 'bEncValid': True}, 30, {'bReady': False}), ({'bAck': True}, 1, {'bReady': True}), ({'bMoveReq': True}, 1, {'bMove': True}), ({'bOp': False}, 1, {'bMove': False, 'sFirst': 'bus'}), ({'bOp': True, 'bAck': False}, 40, {'bReady': False}), ({'bAck': True}, 5, {'bReady': True, 'bMove': False})])], fb='FB_Ready')


@q('F11', 'src', left='互换测试要在授权的空载台架上做')
def f11(x):
    d = x.call('esi_read', file=x.file('two.xml', sm.esi(channels=2)))
    x.ok(d['channels'] == [{'channel': 1, 'object_base': '6000', 'pdos': ['1600', '1A00']}, {'channel': 2, 'object_base': '6800', 'pdos': ['1610', '1A10']}], '两个通道各自的对象和 PDO 由描述文件读出，不按固定偏移推断')
    t = 'TIID^Master^Drive 1'
    ch = lambda i, c: [(f'TINC^NC-Task 1 SAF^Axes^Axis {i}', 'Drive^Outputs^Out^nCtrl1', t, f'Ch{c} Outputs^Controlword'), (f'TINC^NC-Task 1 SAF^Axes^Axis {i}', 'Enc^Inputs^In^nDataIn1', t, f'Ch{3 - c if i == 1 else c} Inputs^Position actual value')]
    f = x.call('nc_read', file=x.tsproj(['Axis 1', 'Axis 2'], io=sm.drives(1), links=ch(1, 1) + ch(2, 2)))['findings']
    x.ok([i['axis'] for i in f if '不同的设备或通道' in i['message']] == ['Axis 1'], '轴 1 的编码器接到了通道 2：报出')
