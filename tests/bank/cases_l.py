"""Module L: PLC visualization. Pages are written as files and drawn as a sketch; how they look is decided by XAE."""
import re
from bank import q

XAE = '真实 XAE 或面板上的显示'
SEE = '在 XAE 中登录仿真运行时，逐页查看'


@q('L01', 'src xae', left=XAE, block='TargetVisu、WebVisu 的运行时授权', nxt=SEE)
def l01(x):
    x.motion(1, parts=['nc', 'visu'])
    m = x.call('visu_manager', project=x.plc)['manager']
    x.ok(m['start_visu'] == 'Visu_Axis1' and m['file'].endswith('.TcVMO') and m['clients'] == [], f'管理器 {m["file"].split("/")[-1]}，起始画面是主界面；没有客户端时标明是集成 VISU')
    r = x.raw('xae_visu_create', kind='target_visu')
    x.ok(r.get('created') or r.get('code') == 'OBJECT_EXISTS' and 'TargetVisualization' in r['path'], '目标面板客户端由 XAE 自己创建；已经有时指出，不重复建')
    t = x.call('plc_reference', query='TF1800')
    x.ok(t['count'], 'TargetVisu、WebVisu 的授权编号可查')
    b = x.call('xae_build')
    x.ok(b['verdict'] == 'SUCCESS', '编译流程已走通（模拟的 XAE）')
    x.ok(x.call('visu_preview', project=x.plc, name='Visu_Axis1')['file'], '主界面预览图已生成')


@q('L02', 'src doc', left=XAE, nxt=SEE)
def l02(x):
    x.motion(1, parts=['nc', 'visu'])
    r = x.call('mc_reference')
    ops = {b['name']: x.k.call('mc_reference', name=b['name'])['operate'] for g in r['groups'] for b in g['blocks']}
    page = {e['text'] for e in x.call('visu_read', project=x.plc, name='Visu_McList')['elements'] if e.get('text', '').startswith('MC_')}
    x.ok(page == set(ops), f'{len(ops)} 条指令全部列在总表里，写明在哪个画面操作')
    off = [n for n, o in ops.items() if '禁用' in o or '未放' in o or '需要' in o]
    x.ok(len(off) >= 8 and '保存轴参数' in ops['MC_WriteParameterPersistent'], f'{len(off)} 条没有按钮，各写明原因')


@q('L03', 'src sim', left=XAE, nxt=SEE)
def l03(x):
    x.motion(1, parts=['nc', 'visu'])
    f = {i['params']['STCMD'].split('.')[-1] for i in x.call('visu_preview', project=x.plc, name='Visu_Axis1')['frames']['Visu_Axis1'] if 'STCMD' in i['params']}
    x.ok({'Power', 'Reset', 'Home', 'JogFwd', 'JogBwd', 'MoveAbs', 'MoveRel', 'MoveVelo', 'Halt', 'Stop'} <= f, '单轴页的按钮齐全，每个都接到指令结构（请求和应答在一起）')
    b = [e for e in x.call('visu_read', project=x.plc, name='VF_McButton')['elements'] if e['type'] == 'Button']
    x.ok(any(e.get('tap_variable', '').lower().endswith('bexecute') for e in b), '按钮按下为 TRUE、松开为 FALSE：点动松手即停')
    ix = x.call('visu_check', project=x.plc, index=True)['index']
    x.ok(not [i for i in ix if re.search(r'\.nTarget|nControl|GVL_Servo', i['symbol'])], '没有画面直接写驱动过程数据')
    c = 'GVL_Motion.stCmd1.'
    x.test([('点动：松开后停下', [({c + 'Power.bExecute': True}, 10, {}), ({c + 'JogFwd.bExecute': True}, 100, {'GVL_Motion.stState1.bMoving': True}), ({c + 'JogFwd.bExecute': False}, 200, {'GVL_Motion.stState1.bMoving': False})])], program='PRG_Nc')


@q('L04', 'src sim', left=XAE, nxt=SEE)
def l04(x):
    x.motion(0, parts=['servo', 'visu'])
    e = x.call('visu_read', project=x.plc, name='Visu_Drive')['elements']
    v = {str(i.get('text_variable') or '').split('.')[-1] for i in e} | {str(i.get(k) or '').split('.')[-1] for i in e for k in ('tap_variable', 'toggle_variable', 'color_variable')}
    x.ok({'fPosition', 'fTargetVelo', 'fTargetTorque', 'sMode', 'bModeCsp', 'bModeCsv', 'bModeCst'} <= v, 'CSP、CSV、CST 的参数、切换按钮和当前模式在同一页')
    t = ' '.join(str(i.get('text') or '') for i in e)
    x.ok('度' in t and '%' in t, '参数带单位')
    c, s = 'GVL_Motion.stServoCmd.', 'GVL_Motion.stServoState.'
    st = {'stuck': {'fbSim.nModeDelay': -30000}}
    x.test([('切换没有确认：不发送新模式的目标', [({c + 'bEnable': True}, 60, {s + 'bModeOk': True}), ({c + 'bModeCst': True}, 1, {}, st), ({c + 'bModeCst': False, c + 'bRunTorque': True}, 100, {s + 'bModeOk': False, 'fbServo.stOut.nTargetTorque': 0}, st)])], program='PRG_Drive', cycle_ms=2)


LAMP = r"""
TYPE ST_AxisView :
STRUCT
    nAxis : INT; bValid : BOOL; bInvalid : BOOL; bEnabled, bHomed, bStill, bMoving, bLimit, bError : BOOL; nAgeMs : UDINT; sQuality : STRING(20);
    fSetPos, fActPos, fDiff, fSetVelo, fActVelo, fActTorque : LREAL; bTorqueUsed : BOOL;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_AxisView
VAR_INPUT
    nAxis : INT := 1; bBusOk : BOOL; bPosMode : BOOL := TRUE; tMaxAge : TIME := T#100MS;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    stView : ST_AxisView;
END_VAR
VAR
    t1 : TON;
END_VAR
//--
Axis.ReadStatus();
t1(IN := NOT bBusOk, PT := tMaxAge);
stView.nAxis := nAxis; stView.nAgeMs := TIME_TO_UDINT(t1.ET);
stView.bValid := NOT t1.Q; stView.bInvalid := t1.Q; stView.sQuality := SEL(stView.bValid, 'NO DATA', 'OK');
stView.bEnabled := stView.bValid AND Axis.Status.Operational;
stView.bHomed := stView.bValid AND Axis.Status.Homed;
stView.bStill := stView.bValid AND Axis.Status.NotMoving;
stView.bMoving := stView.bValid AND Axis.Status.Moving;
stView.bError := stView.bValid AND Axis.Status.Error;
IF stView.bValid THEN
    stView.fSetPos := Axis.NcToPlc.SetPos; stView.fActPos := Axis.NcToPlc.ActPos; stView.fDiff := Axis.NcToPlc.PosDiff;
    stView.fSetVelo := Axis.NcToPlc.SetVelo; stView.fActVelo := Axis.NcToPlc.ActVelo; stView.fActTorque := Axis.NcToPlc.ActTorque;
END_IF
stView.bTorqueUsed := stView.bValid AND NOT bPosMode;
PROGRAM PRG_View
VAR
    Axis1, Axis2 : AXIS_REF; fbP : MC_Power; v1, v2 : FB_AxisView; bBus : BOOL := TRUE; st1, st2 : ST_AxisView;
END_VAR
//--
fbP(Axis := Axis1, Enable := TRUE, Enable_Positive := TRUE, Enable_Negative := TRUE, Override := 100.0);
v1(Axis := Axis1, nAxis := 1, bBusOk := bBus); v2(Axis := Axis2, nAxis := 2, bBusOk := bBus);
st1 := v1.stView; st2 := v2.stView;
"""
MC = ('Tc2_MC2',)


def lamps(names, src):
    out = []
    for i, n in enumerate(names):
        out += [{'type': 'Lamp', 'x': 10, 'y': 10 + 40 * i, 'width': 30, 'height': 30, 'variable': f'{src}.{n}', 'style': 'Red' if n in ('bError', 'bInvalid') else 'Green'}, {'type': 'Label', 'x': 50, 'y': 10 + 40 * i, 'width': 160, 'height': 30, 'text': n[1:]}]
    return out


@q('L05', 'src sim', left=XAE, nxt=SEE)
def l05(x):
    x.write(LAMP, libs=MC)
    names = ['bEnabled', 'bHomed', 'bStill', 'bMoving', 'bLimit', 'bError', 'bInvalid']
    x.call('visu_write', project=x.plc, name='Visu_State', elements=lamps(names, 'PRG_View.st1') + [{'type': 'TextField', 'x': 10, 'y': 300, 'width': 120, 'height': 30, 'text': '%s', 'text_variable': 'PRG_View.st1.sQuality'}])
    ix = {i['symbol']: i['used_by'] for i in x.call('visu_check', project=x.plc, index=True)['index']}
    x.ok(all(len(ix['PRG_View.st1.' + n]) == 1 for n in names), '每盏灯各接一个状态，没有共用')
    x.test([('断线：绿灯全灭，红色无效灯亮', [({}, 10, {'st1.bEnabled': True, 'st1.bStill': True}), ({'bBus': False}, 15, {'st1.bEnabled': False, 'st1.bStill': False, 'st1.bInvalid': True, 'st1.sQuality': 'NO DATA'})])], program='PRG_View')


@q('L06', 'src sim', left=XAE, nxt=SEE)
def l06(x):
    x.write(LAMP, libs=MC)
    rows = [('位置指令', 'fSetPos', '%.2f mm'), ('位置反馈', 'fActPos', '%.2f mm'), ('跟随误差', 'fDiff', '%.3f mm'), ('速度指令', 'fSetVelo', '%.1f mm/s'), ('速度反馈', 'fActVelo', '%.1f mm/s'), ('转矩反馈', 'fActTorque', '%.1f %%'), ('数据时间 ms', 'nAgeMs', '%d')]
    els = [y for i, (t, v, f) in enumerate(rows) for y in ({'type': 'Label', 'x': 10, 'y': 10 + 34 * i, 'width': 150, 'height': 30, 'text': t}, dict({'type': 'TextField', 'x': 170, 'y': 10 + 34 * i, 'width': 140, 'height': 30, 'text': f, 'text_variable': 'PRG_View.st1.' + v}, **({'hide_variable': 'NOT PRG_View.st1.bTorqueUsed'} if v == 'fActTorque' else {})))]
    r = x.call('visu_write', project=x.plc, name='Visu_Values', elements=els)
    c = x.call('visu_check', project=x.plc, text_fit=True)
    x.ok(c['check']['error'] == 0 and not c['text_too_long'], '数值带来源和单位，占位符和类型匹配，文字放得下')
    x.test([('位置模式：转矩显示为不可用；断线：数值停在最后值并累计时间', [({}, 10, {'st1.bTorqueUsed': False}), ({'bBus': False}, 15, {'st1.nAgeMs': 100, 'st1.bValid': False})])], program='PRG_View')


@q('L07', 'src sim', left=XAE)
def l07(x):
    x.motion(1, parts=['nc', 'visu'])
    r = {n: {o['name'] for o in x.call('mc_reference', name=n)['outputs']} for n in ('MC_MoveAbsolute', 'MC_Power', 'MC_GearIn', 'MC_ReadStatus', 'MC_CamIn')}
    x.ok('Done' in r['MC_MoveAbsolute'] and 'Done' not in r['MC_Power'] and 'InGear' in r['MC_GearIn'] and 'InSync' in r['MC_CamIn'], '各指令的结果引脚不同，都按声明列出')
    c = 'GVL_Motion.stCmd1.MoveAbs.'
    x.test([('Done 只有一个周期，画面上的结果保持到下次发令', [({'GVL_Motion.stCmd1.Power.bExecute': True}, 10, {}), ({'GVL_Motion.stPar1.fPosition': 1.0, c + 'bExecute': True}, 1, {}), ({c + 'bExecute': False}, 400, {c + 'bDone': True}), ({}, 100, {c + 'bDone': True}), ({c + 'bExecute': True}, 1, {c + 'bDone': False})])], program='PRG_Nc')


HMI = """
FUNCTION_BLOCK FB_HmiButton
VAR_INPUT
    bPressed : BOOL; nClient : UINT; nHeart : UDINT;      // 客户端号和它的心跳计数
    bRelease : BOOL; tAlive : TIME := T#300MS; tMaxHold : TIME := T#5S;
END_VAR
VAR_OUTPUT
    bRequest : BOOL; nOwner : UINT; sReason : STRING(30);
END_VAR
VAR
    r : R_TRIG; tHeart, tHold : TON; nOld : UDINT;
END_VAR
//--
r(CLK := bPressed);
tHeart(IN := nHeart = nOld, PT := tAlive);
IF nHeart <> nOld THEN tHeart(IN := FALSE); END_IF
nOld := nHeart;
IF r.Q THEN
    IF nOwner = 0 AND nClient <> 0 AND NOT tHeart.Q THEN nOwner := nClient; bRequest := TRUE; sReason := '';
    ELSE sReason := 'owned by other client'; END_IF
END_IF
tHold(IN := bRequest, PT := tMaxHold);
IF bRequest THEN
    IF NOT bPressed THEN bRequest := FALSE; sReason := 'released';
    ELSIF tHeart.Q THEN bRequest := FALSE; sReason := 'connection lost';
    ELSIF tHold.Q THEN bRequest := FALSE; sReason := 'held too long';
    ELSIF nClient <> nOwner THEN bRequest := FALSE; sReason := 'client changed'; END_IF
END_IF
IF NOT bRequest THEN nOwner := 0; END_IF
"""


@q('L08', 'src sim', left='真实浏览器断网和切页')
def l08(x):
    x.write(HMI)
    alive = [({'nHeart': i, 'bPressed': True, 'nClient': 1}, 5, {}) for i in range(1, 5)]
    x.test([('断网：300 ms 后撤销，重连不补发', alive + [({}, 40, {'bRequest': False, 'sReason': 'connection lost'}), ({'nHeart': 99}, 5, {'bRequest': False})]),
            ('松开', alive + [({'bPressed': False}, 1, {'bRequest': False, 'nOwner': 0})]),
            ('丢失鼠标释放：按住过久自动撤销', [({'nHeart': i, 'bPressed': True, 'nClient': 1}, 10, {}) for i in range(1, 52)] + [({}, 1, {'bRequest': False, 'sReason': 'held too long'})]),
            ('第二个客户端抢占：撤销', alive + [({'nClient': 2, 'nHeart': 9}, 1, {'bRequest': False, 'sReason': 'client changed'})])], fb='FB_HmiButton')


@q('L09', 'src sim', left=XAE)
def l09(x):
    x.write("""
FUNCTION_BLOCK FB_NumberInput
VAR_INPUT
    sText : STRING(30); bConfirm : BOOL; fMin : LREAL := -100.0; fMax : LREAL := 100.0; nDecimals : INT := 2;
END_VAR
VAR_OUTPUT
    fValue : LREAL := 5.0; sReason : STRING(40); nPreview : LREAL;
END_VAR
VAR
    r : R_TRIG; i, nDot, nAfter : INT; nChar : BYTE; bBad : BOOL; f : LREAL;
END_VAR
//--
r(CLK := bConfirm);
bBad := LEN(sText) = 0; nDot := 0; nAfter := 0;
FOR i := 1 TO LEN(sText) DO
    nChar := sText[i - 1];
    IF nChar = 16#2E THEN nDot := nDot + 1;
    ELSIF nChar >= 16#30 AND nChar <= 16#39 THEN IF nDot > 0 THEN nAfter := nAfter + 1; END_IF
    ELSIF NOT (nChar = 16#2D AND i = 1) THEN bBad := TRUE; END_IF
END_FOR
IF r.Q THEN
    IF LEN(sText) = 0 THEN sReason := 'empty';
    ELSIF bBad OR nDot > 1 THEN sReason := 'not a number';
    ELSIF nAfter > nDecimals THEN sReason := 'too many decimals';
    ELSE
        f := STRING_TO_LREAL(sText);
        IF f < fMin OR f > fMax THEN sReason := 'out of range'; ELSE fValue := f; sReason := ''; END_IF
    END_IF
END_IF
""")
    bad = lambda s, why: (f'"{s}" 不接受', [({'sText': s, 'bConfirm': True}, 1, {'fValue': 5.0, 'sReason': why})])
    x.test([('确认后才生效', [({'sText': '-12.5'}, 5, {'fValue': 5.0}), ({'bConfirm': True}, 1, {'fValue': -12.5, 'sReason': ''})]), bad('', 'empty'), bad('12,5', 'not a number'), bad('1.2.3', 'not a number'), bad('1.234', 'too many decimals'), bad('500', 'out of range')], fb='FB_NumberInput')
    x.write('GVL GVL_In\nVAR_GLOBAL\n    fEdit : LREAL; bConfirm : BOOL;\nEND_VAR\n')
    r = x.call('visu_write', project=x.plc, name='Visu_In', elements=[{'type': 'TextField', 'x': 10, 'y': 10, 'width': 140, 'height': 30, 'text': '%.2f mm', 'text_variable': 'GVL_In.fEdit', 'actions': [{'action': 'write', 'variable': 'GVL_In.fEdit', 'min': '-100', 'max': '100', 'title': '目标位置'}]}, {'type': 'Button', 'x': 160, 'y': 10, 'width': 80, 'height': 30, 'text': '确认', 'tap_variable': 'GVL_In.bConfirm'}])
    x.ok(x.call('visu_check', project=x.plc)['check']['error'] == 0, '画面输入框带上下限，另有确认按钮')


@q('L10', 'src sim', left=XAE)
def l10(x):
    x.write(LAMP + """
FUNCTION_BLOCK FB_AxisSelect
VAR_INPUT
    nSelect : INT := 1; bMove : BOOL; fEdit : LREAL; bEditOpen : BOOL;
END_VAR
VAR_OUTPUT
    nTarget : INT; bRequest : BOOL; bBlockEdit : BOOL;
END_VAR
VAR
    nOld : INT := 1; bWait : BOOL;
END_VAR
//--
IF nSelect <> nOld THEN bRequest := FALSE; bEditOpen := FALSE; fEdit := 0.0; bWait := bMove; END_IF   // 换轴：旧请求和未提交参数作废
nOld := nSelect;
IF NOT bMove THEN bWait := FALSE; END_IF
bRequest := bMove AND NOT bWait; nTarget := nSelect;
""", libs=MC)
    x.call('visu_write', project=x.plc, name='VF_Axis', interface=[{'name': 'st', 'type': 'ST_AxisView'}], elements=[{'type': 'TextField', 'x': 0, 'y': 0, 'width': 120, 'height': 30, 'text': 'Axis %d', 'text_variable': 'st.nAxis'}] + [dict(e, y=e['y'] + 30) for e in lamps(['bEnabled', 'bError'], 'st')])
    x.call('visu_write', project=x.plc, name='Visu_Two', elements=[{'type': 'Frame', 'x': 10 + 260 * i, 'y': 10, 'width': 240, 'height': 140, 'visu': 'VF_Axis', 'params': {'st': f'PRG_View.st{i + 1}'}} for i in range(2)])
    f = x.call('visu_preview', project=x.plc, name='Visu_Two')['frames']['Visu_Two']
    x.ok([i['params']['ST'] for i in f] == ['PRG_View.st1', 'PRG_View.st2'], '同一个视图用两次，各接自己的轴')
    x.test([('两轴数据不同', [({}, 10, {'st1.nAxis': 1, 'st2.nAxis': 2, 'st1.bEnabled': True, 'st2.bEnabled': False})])], program='PRG_View')
    x.test([('换轴时按钮还按着：新轴不动，未提交的参数清空', [({'bMove': True, 'fEdit': 33.0, 'bEditOpen': True}, 3, {'bRequest': True, 'nTarget': 1}), ({'nSelect': 2}, 5, {'bRequest': False, 'fEdit': 0.0, 'bEditOpen': False}), ({'bMove': False}, 1, {}), ({'bMove': True}, 1, {'bRequest': True, 'nTarget': 2})])], fb='FB_AxisSelect')


@q('L11', 'src sim', left=XAE, nxt='需要永久保存时用 csv_log 或 EventLogger')
def l11(x):
    x.write("""
TYPE ST_AlarmRow :
STRUCT
    nId : UINT; sText : STRING(60); sAdvice : STRING(80); bActive, bAcked : BOOL; nCome, nGone, nAckTime : UDINT; sUser : STRING(20); bFirst : BOOL;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_AlarmPage
VAR_INPUT
    aIn : ARRAY[1..4] OF BOOL; bAck : BOOL; sUser : STRING(20); nNow : UDINT; bOnlyActive : BOOL; bReset : BOOL;
END_VAR
VAR_OUTPUT
    aHist : ARRAY[0..7] OF ST_AlarmRow; nCount : INT; aShow : ARRAY[0..7] OF INT; nShow : INT; nFirst : INT := -1; bDriveReset : BOOL;
END_VAR
VAR
    aOld : ARRAY[1..4] OF BOOL; aRow : ARRAY[1..4] OF INT; r, z : R_TRIG; i, k : INT;
END_VAR
//--
r(CLK := bAck); z(CLK := bReset); bDriveReset := z.Q;       // 确认和驱动复位是两个信号
FOR i := 1 TO 4 DO
    IF aIn[i] AND NOT aOld[i] AND nCount < 8 THEN
        aHist[nCount].nId := INT_TO_UINT(i); aHist[nCount].bActive := TRUE; aHist[nCount].nCome := nNow; aRow[i] := nCount;
        aHist[nCount].bFirst := nFirst < 0; IF nFirst < 0 THEN nFirst := nCount; END_IF
        nCount := nCount + 1;
    ELSIF NOT aIn[i] AND aOld[i] THEN aHist[aRow[i]].bActive := FALSE; aHist[aRow[i]].nGone := nNow; END_IF
    aOld[i] := aIn[i];
END_FOR
IF r.Q THEN
    FOR k := 0 TO nCount - 1 DO IF NOT aHist[k].bAcked THEN aHist[k].bAcked := TRUE; aHist[k].sUser := sUser; aHist[k].nAckTime := nNow; END_IF END_FOR
END_IF
nShow := 0;
FOR k := nCount - 1 TO 0 BY -1 DO IF NOT bOnlyActive OR aHist[k].bActive THEN aShow[nShow] := k; nShow := nShow + 1; END_IF END_FOR
""")
    x.test([('首发故障、筛选', [({'aIn[2]': True, 'nNow': 100}, 1, {'nFirst': 0, 'aHist[0].nId': 2}), ({'aIn[3]': True, 'nNow': 101}, 1, {'aHist[1].bFirst': False}), ({'aIn[2]': False, 'bOnlyActive': True, 'nNow': 120}, 1, {'nShow': 1, 'aShow[0]': 1, 'aHist[0].nGone': 120})]),
            ('确认记下人和时间，不触发驱动复位', [({'aIn[1]': True}, 1, {}), ({'bAck': True, 'sUser': 'operator', 'nNow': 200}, 1, {'aHist[0].bAcked': True, 'aHist[0].sUser': 'operator', 'aHist[0].nAckTime': 200, 'bDriveReset': False, 'aHist[0].bActive': True})])], fb='FB_AlarmPage')
    x.ok(x.call('plc_snippet', kind='event_message')['implementation'], 'EventLogger 模板可用')


@q('L12', 'src sim', left='真实的用户登录', nxt='在 XAE 的可视化管理器里建立用户组，本工具不写密码')
def l12(x):
    x.write("""
TYPE E_Level : (NoUser, Operator, Commissioner, Maintainer); END_TYPE
FUNCTION_BLOCK FB_Permission
VAR_INPUT
    eLevel : E_Level; nCommand : INT; bCall : BOOL; nNow : UDINT;
END_VAR
VAR_OUTPUT
    bAllowed : BOOL; nRejected : UDINT; aAudit : ARRAY[0..9] OF UDINT; nAudit : INT; sWhy : STRING(40);
END_VAR
VAR
    aNeed : ARRAY[1..3] OF E_Level := [E_Level.Operator, E_Level.Commissioner, E_Level.Maintainer]; r : R_TRIG;
END_VAR
//--
r(CLK := bCall); bAllowed := FALSE;
IF r.Q THEN
    IF nCommand < 1 OR nCommand > 3 THEN sWhy := 'unknown command'; nRejected := nRejected + 1;
    ELSIF eLevel < aNeed[nCommand] THEN sWhy := 'level too low'; nRejected := nRejected + 1;
    ELSE sWhy := ''; bAllowed := TRUE; END_IF
    aAudit[nAudit] := nNow * 100 + INT_TO_UDINT(nCommand) * 10 + SEL(bAllowed, 0, 1); nAudit := (nAudit + 1) MOD 10;
END_IF
GVL GVL_User
VAR_GLOBAL
    bNotMaintainer : BOOL := TRUE; bMaint : BOOL;
END_VAR
""")
    x.test([('操作员调用维护指令：PLC 拒绝并留记录', [({'eLevel': 1, 'nCommand': 3, 'bCall': True, 'nNow': 7}, 1, {'bAllowed': False, 'nRejected': 1, 'aAudit[0]': 730, 'sWhy': 'level too low'})]), ('维护员：放行', [({'eLevel': 3, 'nCommand': 3, 'bCall': True, 'nNow': 8}, 1, {'bAllowed': True, 'aAudit[0]': 831})]),
            ('未登录、未知指令', [({'nCommand': 1, 'bCall': True}, 1, {'nRejected': 1}), ({'bCall': False}, 1, {}), ({'nCommand': 9, 'bCall': True, 'eLevel': 3}, 1, {'nRejected': 2})])], fb='FB_Permission')
    x.call('visu_write', project=x.plc, name='Visu_M', elements=[{'type': 'Button', 'x': 10, 'y': 10, 'width': 120, 'height': 40, 'text': '维护', 'tap_variable': 'GVL_User.bMaint', 'hide_variable': 'GVL_User.bNotMaintainer'}])
    x.ok(x.call('visu_check', project=x.plc, index=True)['check']['error'] == 0, '界面同时隐藏按钮')
    x.kit_level = None
    x.k.fresh(1)
    e = x.raw('plc_edit', file=x.files()['FB_Permission'], edits=[{'op': 'replace', 'old': 'x', 'new': 'y'}])
    x.ok(e.get('_isError'), '服务端按级别拒绝越权工具：' + str(e.get('code')))


@q('L13', 'src', left=XAE, nxt=SEE)
def l13(x):
    x.write('GVL GVL_L\nVAR_GLOBAL\n    fPos : LREAL; bGo : BOOL; bMetric : BOOL := TRUE;\nEND_VAR\n')
    long = '伺服驱动器过电流，请检查电机电缆和负载'
    x.call('visu_write', project=x.plc, name='Visu_L', elements=[{'type': 'Button', 'x': 10, 'y': 10, 'width': 90, 'height': 40, 'text': '回零', 'tap_variable': 'GVL_L.bGo'}, {'type': 'Rectangle', 'x': 10, 'y': 60, 'width': 180, 'height': 30, 'text': long},
                                                        {'type': 'Button', 'x': 110, 'y': 10, 'width': 80, 'height': 40, 'text': 'EN', 'actions': [{'action': 'language', 'language': 'English'}]}])
    x.call('plc_textlist', project=x.plc, action='translate', languages=['English'], rows=[{'text': '回零', 'translations': ['Return to home']}, {'text': long, 'translations': ['Servo drive overcurrent, check the motor cable and the load']}])
    r = x.call('visu_check', project=x.plc, name='Visu_L', text_fit=True, screen=[800, 480])
    bad = {(t['language'], t['text'][:4]) for t in r['text_too_long']}
    x.ok(('English', 'Retu') in bad and ('默认', '伺服驱动') in bad, '放不下的文字按语言逐个列出，含所需宽度')
    ids = {e['type'] + e.get('text', ''): e['id'] for e in x.call('visu_read', project=x.plc, name='Visu_L')['elements']}
    x.call('visu_edit', project=x.plc, name='Visu_L', update=[{'id': ids['Button回零'], 'width': 130}, {'id': ids['ButtonEN'], 'x': 150}, {'id': ids['Rectangle' + long], 'width': 400, 'height': 44, 'text_format': 'LINEBREAK'}])
    r = x.call('visu_check', project=x.plc, name='Visu_L', text_fit=True, screen=[800, 480])
    x.ok(not r['text_too_long'] and r['check']['error'] == 0 and not [i for i in r['issues'] if '重叠' in i['message']], '改宽和换行后两种语言都放得下，没有重叠')
    x.write('FUNCTION F_Show : LREAL\nVAR_INPUT\n    fMm : LREAL; bMetric : BOOL;\nEND_VAR\n//--\nF_Show := SEL(bMetric, fMm / 25.4, fMm);\nFUNCTION_BLOCK FB_Unit\nVAR_INPUT\n    fPar : LREAL; bMetric : BOOL;\nEND_VAR\nVAR_OUTPUT\n    fShow : LREAL;\nEND_VAR\n//--\nfShow := F_Show(fPar, bMetric);\n')
    x.test([('切换单位只改显示，参数不变', [({'fPar': 25.4, 'bMetric': True}, 1, {'fShow': 25.4}), ({'bMetric': False}, 1, {'fShow': 1.0, 'fPar': 25.4})])], fb='FB_Unit')


@q('L14', 'src')
def l14(x):
    x.write('GVL GVL_V\nVAR_GLOBAL\n    bRun : BOOL; fSet : LREAL;\nEND_VAR\n')
    x.call('visu_write', project=x.plc, name='Visu_V', elements=[{'type': 'Lamp', 'x': 10, 'y': 10, 'width': 30, 'height': 30, 'variable': 'GVL_V.bRun'}, {'type': 'TextField', 'x': 50, 'y': 10, 'width': 120, 'height': 30, 'text': '%.1f', 'text_variable': 'GVL_V.fSet'}, {'type': 'Button', 'x': 10, 'y': 60, 'width': 100, 'height': 30, 'text': '无动作'}])
    f = x.files()['GVL_V']
    x.call('plc_edit', file=f, edits=[{'op': 'replace', 'old': 'bRun', 'new': 'bRunning', 'part': 'declaration'}])                                # renamed by hand: the page keeps the old name
    r = x.call('visu_check', project=x.plc, index=True)
    d = [i for i in r['index'] if i.get('dangling')]
    x.ok([i['symbol'] for i in d] == ['GVL_V.bRun'] and len(r['buttons_without_action']) == 1, '反向索引标出悬空绑定，并列出没有动作的按钮')
    x.call('plc_edit', file=f, edits=[{'op': 'replace', 'old': 'bRunning', 'new': 'bRun', 'part': 'declaration'}])
    x.call('plc_rename_symbol', project=x.plc, object='GVL_V', name='bRun', new_name='bRunning', everywhere=True)
    x.ok(x.call('visu_check', project=x.plc)['check']['error'] == 0, '用改名工具：画面里的引用一起改')
    from lib import fs
    p = fs.resolve(next(v['file'] for v in x.call('visu_read', project=x.plc)['visus'] if v['name'] == 'Visu_V'))[1]
    t = p.read_text(encoding='utf-8-sig')
    ids = [e['id'] for e in x.call('visu_read', project=x.plc, name='Visu_V')['elements']]
    n = re.sub(rf'(<v n="VisualElementId"[^>]*>){ids[1]}<', rf'\g<1>{ids[0]}<', t)
    x.ok(n != t, '已在副本里制造重复编号')
    p.write_text(n, encoding='utf-8')
    c = x.call('visu_check', project=x.plc)
    x.ok(any('重复' in i['message'] for i in c['issues']), '重复的控件编号能查出来')


@q('L15', 'doc src', left='各种界面的实际授权', nxt='按现场选定的方案核对授权')
def l15(x):
    r = {k: x.call('plc_reference', query=k)['count'] for k in ('TargetVisu', 'WebVisu', 'TF1800', 'TF1810', 'TF2000')}
    x.ok(all(r.values()), '集成 VISU、TargetVisu、WebVisu、TwinCAT HMI 的组件和授权分别可查：' + str(r))
    x.motion(1, parts=['nc', 'visu'])
    m = x.call('visu_check', project=x.plc)
    x.ok(any('TargetVisu/WebVisu' in i['message'] for i in m['issues']), '没有客户端时明确提示只能在 XAE 里看')
    x.ok(x.call('visu_preview', project=x.plc, name='Visu_Axis1')['evidence'] == 'SOURCE_ONLY', '预览图标明是示意，不代替 VISU')
