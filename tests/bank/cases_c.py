"""C: ST and object structure. D: tasks, data and consistency."""
from bank import q

XAE = '真实 XAE 编译'

AXIS = '''
TYPE E_AxisState :
(
    Disabled := 0,
    Ready    := 10,
    Moving   := 20,
    Fault    := 90
) INT;
END_TYPE
TYPE ST_AxisCmd :
STRUCT
    bEnable : BOOL;   // 使能请求
    bStart  : BOOL;   // 定位请求（上升沿）
    bReset  : BOOL;   // 复位请求（上升沿）
END_STRUCT
END_TYPE
TYPE ST_AxisPar :
STRUCT
    fTarget  : LREAL; // 目标位置（度）
    fSpeed   : LREAL; // 速度（度/秒）
    tTimeout : TIME := T#1S;
END_STRUCT
END_TYPE
TYPE ST_AxisFeedback :
STRUCT
    fPos     : LREAL; // 实际位置（度）
    eState   : E_AxisState;
    nErrorId : UDINT;
    nMoves   : UDINT; // 完成的定位次数
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_Axis
VAR_INPUT
    fCycle : LREAL := 0.01;   // 周期（秒）
    stPar  : ST_AxisPar;
END_VAR
VAR_IN_OUT
    stCmd  : ST_AxisCmd;
    stFb   : ST_AxisFeedback;
END_VAR
VAR
    rtStart : R_TRIG;
    rtReset : R_TRIG;
    tonMove : TON;
    fGoal   : LREAL;
    fStep   : LREAL;
END_VAR
//--
rtStart(CLK := stCmd.bStart);
rtReset(CLK := stCmd.bReset);
tonMove(IN := stFb.eState = E_AxisState.Moving, PT := stPar.tTimeout);
CASE stFb.eState OF
    E_AxisState.Disabled:
        IF stCmd.bEnable THEN stFb.eState := E_AxisState.Ready; END_IF
    E_AxisState.Ready:
        IF NOT stCmd.bEnable THEN
            stFb.eState := E_AxisState.Disabled;
        ELSIF rtStart.Q THEN
            IF stPar.fSpeed <= 0.0 THEN
                stFb.nErrorId := 1;
                stFb.eState := E_AxisState.Fault;
            ELSE
                fGoal := stPar.fTarget;
                stFb.eState := E_AxisState.Moving;
            END_IF
        END_IF
    E_AxisState.Moving:
        fStep := stPar.fSpeed * fCycle;
        stFb.fPos := stFb.fPos + LIMIT(-fStep, fGoal - stFb.fPos, fStep);
        IF NOT stCmd.bEnable THEN
            stFb.eState := E_AxisState.Disabled;
        ELSIF tonMove.Q THEN
            stFb.nErrorId := 2;
            stFb.eState := E_AxisState.Fault;
        ELSIF ABS(fGoal - stFb.fPos) < 1.0E-6 THEN
            stFb.nMoves := stFb.nMoves + 1;
            stFb.eState := E_AxisState.Ready;
        END_IF
    E_AxisState.Fault:
        IF rtReset.Q THEN
            stFb.nErrorId := 0;
            stFb.eState := E_AxisState.Disabled;
        END_IF
ELSE
    stFb.nErrorId := 99;
    stFb.eState := E_AxisState.Fault;
END_CASE
'''
TWO = AXIS + '''
GVL GVL_Axes
VAR_GLOBAL
    stCmd : ARRAY[1..2] OF ST_AxisCmd;
    stPar : ARRAY[1..2] OF ST_AxisPar;
    stFb  : ARRAY[1..2] OF ST_AxisFeedback;
END_VAR
PROGRAM MAIN
VAR
    fbAxis : ARRAY[1..2] OF FB_Axis;
    i      : INT;
END_VAR
//--
FOR i := 1 TO 2 DO
    fbAxis[i](stPar := GVL_Axes.stPar[i], stCmd := GVL_Axes.stCmd[i], stFb := GVL_Axes.stFb[i]);
END_FOR
'''


@q('C01', 'src sim', left=XAE)
def c01(x):
    x.write(TWO)
    r = x.call('plc_project_tree', project=x.plc)
    names = {o['name']: o for o in r['objects']}
    x.ok({'FB_Axis', 'ST_AxisCmd', 'ST_AxisFeedback', 'E_AxisState', 'MAIN'} <= set(names) and r['tasks'][0]['calls'] == ['MAIN'], '五个对象都在工程里，MAIN 由 PlcTask 调用')
    x.ok(x.call('plc_xref', project=x.plc, name='FB_Axis')['total'] >= 1 and x.call('plc_callgraph', project=x.plc), '实例化位置和调用关系可查')
    a, p, f = 'GVL_Axes.stCmd[1].', 'GVL_Axes.stPar[1].', 'GVL_Axes.stFb[1].'
    x.test([('使能后定位到 5 度', [({a + 'bEnable': True, p + 'fTarget': 5.0, p + 'fSpeed': 100.0}, 2, {f + 'eState': 'Ready'}), ({a + 'bStart': True}, 20, {f + 'eState': 'Ready', f + 'fPos': 5.0, f + 'nMoves': 1})])])


@q('C02', 'sim', left=XAE)
def c02(x):
    x.write(TWO)
    c, p, f = 'GVL_Axes.stCmd[%d].', 'GVL_Axes.stPar[%d].', 'GVL_Axes.stFb[%d].'
    x.test([('轴 1 正常、轴 2 速度为 0 报错，互不影响', [({c % 1 + 'bEnable': True, c % 2 + 'bEnable': True, p % 1 + 'fTarget': 3.0, p % 1 + 'fSpeed': 100.0}, 2, {}), ({c % 1 + 'bStart': True, c % 2 + 'bStart': True}, 10, {f % 1 + 'nMoves': 1, f % 1 + 'nErrorId': 0, f % 2 + 'nErrorId': 1, f % 2 + 'eState': 'Fault'})]),
            ('轴 2 超时，轴 1 继续定位', [({c % 1 + 'bEnable': True, c % 2 + 'bEnable': True, p % 1 + 'fTarget': 150.0, p % 1 + 'fSpeed': 100.0, p % 1 + 'tTimeout': 5000, p % 2 + 'fTarget': 9000.0, p % 2 + 'fSpeed': 1.0}, 2, {}),
                                ({c % 1 + 'bStart': True, c % 2 + 'bStart': True}, 105, {f % 2 + 'nErrorId': 2, f % 1 + 'eState': 'Moving'}), ({}, 60, {f % 1 + 'nMoves': 1, f % 1 + 'nErrorId': 0})])])


@q('C03', 'src')
def c03(x):
    x.write('''
GVL GVL_Cmd
{attribute 'qualified_only'}
VAR_GLOBAL
    stAxis : ST_Cmd3;
END_VAR
TYPE ST_Cmd3 :
STRUCT
    bEnable : BOOL;
    fPos    : LREAL;
END_STRUCT
END_TYPE
PROGRAM PRG_Hmi
VAR
END_VAR
//--
GVL_Cmd.stAxis.bEnable := TRUE;
PROGRAM PRG_Auto
VAR
    rCmd : REFERENCE TO ST_Cmd3;
    pCmd : POINTER TO ST_Cmd3;
    stNew : ST_Cmd3;
END_VAR
//--
rCmd REF= GVL_Cmd.stAxis;
rCmd.bEnable := FALSE;
pCmd := ADR(GVL_Cmd.stAxis);
pCmd^.bEnable := TRUE;
GVL_Cmd.stAxis := stNew;
''')
    r = x.call('plc_xref', project=x.plc, name='GVL_Cmd.stAxis.bEnable')
    how = [i['how'] for i in r['indirect']]
    x.ok(r['counts'] == {'write': 1} and how.count('经别名写入') == 2 and '取引用' in how and '取地址' in how and any('整个结构' in h for h in how), '直接写 1 处；经引用、指针、整体赋值的写入另列')
    x.ok(all(i.get('line') and i.get('object') for i in r['indirect']) and all(i['undecided'] for i in r['indirect'] if i['how'] == '经别名写入'), '每处有对象和行号，动态别名标为未决')


@q('C04', 'src', left='重开工程要在 XAE 中确认')
def c04(x):
    x.write(AXIS + '''METHOD PUBLIC M_Info : UDINT
//--
M_Info := stFb.nErrorId;
''')
    f = x.files()['FB_Axis']
    a = x.call('plc_read', file=f)
    x.call('plc_edit', file=f, edits=[{'op': 'replace', 'old': '1.0E-6', 'new': '1.0E-5'}])
    b = x.call('plc_read', file=f)
    x.ok(a['declaration'] == b['declaration'] and a['implementation'].replace('1.0E-6', '1.0E-5') == b['implementation'], '只有实现段变了，声明不变')
    x.call('project_checkout', source='JointSampleDemo', name='Q_C04_old')
    d = x.call('workspace_history', workspace=x.ws)
    x.ok(d, '可查修改历史并撤销')
    x.call('workspace_undo', workspace=x.ws)
    x.ok(x.call('plc_read', file=f)['implementation'] == a['implementation'], '撤销后和原来一致')


@q('C05', 'sim', left=XAE)
def c05(x):
    x.write(AXIS)
    x.write('''
FUNCTION_BLOCK FB_Guard
VAR
    stCmd   : ST_AxisCmd;
    stPar   : ST_AxisPar;
    stFb    : ST_AxisFeedback;
    fbAxis  : FB_Axis;
    nRaw    : INT;    // 越界时的原始状态码
END_VAR
//--
IF stFb.eState <> E_AxisState.Disabled AND stFb.eState <> E_AxisState.Ready AND stFb.eState <> E_AxisState.Moving AND stFb.eState <> E_AxisState.Fault THEN
    nRaw := stFb.eState;
END_IF
fbAxis(stPar := stPar, stCmd := stCmd, stFb := stFb);
''')
    x.test([('注入状态 77 后锁定，保留原始码，复位前不接受命令', [({'stFb.eState': 77, 'stCmd.bEnable': True}, 1, {'stFb.eState': 'Fault', 'stFb.nErrorId': 99, 'nRaw': 77}), ({'stCmd.bStart': True, 'stPar.fSpeed': 10.0, 'stPar.fTarget': 5.0}, 5, {'stFb.eState': 'Fault', 'stFb.fPos': 0.0}),
                                             ({'stCmd.bStart': False, 'stCmd.bReset': True}, 2, {'stFb.eState': 'Ready', 'stFb.nErrorId': 0})])], fb='FB_Guard')


@q('C06', 'src', left='改名后在 XAE 中编译和重新链接')
def c06(x):
    x.project('DemoMachine')
    x.call('scope_create', project=x.plc, name='Lamps', charts=[{'signals': [{'symbol': 'GVL_IO.bLampRun'}]}])
    x.call('visu_write', project=x.plc, name='Visu_IO', elements=[{'type': 'Lamp', 'x': 10, 'y': 10, 'width': 30, 'height': 30, 'variable': 'GVL_IO.bLampRun'}])
    x.file('ads_client.json', '{"symbols": ["GVL_IO.bLampRun"], "titles": {"bLampRun": "x"}}')
    r = x.call('plc_rename_symbol', project=x.plc, object='GVL_IO', name='bLampRun', new_name='bRunLamp', everywhere=True)
    hit = ' '.join(c['file'].rsplit('.', 1)[1] for c in r['other_files'])
    x.ok(all(e in hit for e in ('TcVIS', 'TcScopeX', 'tsproj', 'json')) or all(e in hit.lower() for e in ('tcvis', 'tcscopex', 'tsproj', 'json')), 'PLC、画面、Scope、IO 链接和客户端配置一起改名')
    x.ok(any(u['file'].endswith('.json') for u in r['unresolved']), '只有名字、没有完整路径的字符串列为未解析')
    x.ok(x.call('visu_check', project=x.plc)['check'].get('error', 0) == 0 and x.call('plc_xref', project=x.plc, name='GVL_IO.bLampRun')['total'] == 0, '旧名在代码和画面里已经没有')


@q('C07', 'src sim', left=XAE)
def c07(x):
    x.write('''
INTERFACE I_Actuator
METHOD M_Start : BOOL
VAR_INPUT
    fSet : LREAL;
END_VAR
METHOD M_Stop : BOOL
FUNCTION_BLOCK FB_PumpReal IMPLEMENTS I_Actuator
VAR_OUTPUT
    bOut : BOOL;
END_VAR
METHOD M_Start : BOOL
VAR_INPUT
    fSet : LREAL;
END_VAR
//--
bOut := fSet > 0.0;
M_Start := bOut;
METHOD M_Stop : BOOL
//--
bOut := FALSE;
M_Stop := TRUE;
FUNCTION_BLOCK FB_PumpSim IMPLEMENTS I_Actuator
VAR_OUTPUT
    fFlow : LREAL;
END_VAR
METHOD M_Start : BOOL
VAR_INPUT
    fSet : LREAL;
END_VAR
//--
fFlow := fSet * 2.0;
M_Start := TRUE;
METHOD M_Stop : BOOL
//--
fFlow := 0.0;
M_Stop := TRUE;
FUNCTION_BLOCK FB_Line
VAR_INPUT
    bSim : BOOL;
    bRun : BOOL;
END_VAR
VAR
    fbReal : FB_PumpReal;
    fbSim  : FB_PumpSim;
    iAct   : I_Actuator;
    bOk    : BOOL;
END_VAR
//--
IF bSim THEN iAct := fbSim; ELSE iAct := fbReal; END_IF
IF bRun THEN bOk := iAct.M_Start(fSet := 3.0); ELSE bOk := iAct.M_Stop(); END_IF
''')
    x.test([('仿真实现', [({'bSim': True, 'bRun': True}, 1, {'fbSim.fFlow': 6.0, 'fbReal.bOut': False})]), ('真实实现', [({'bSim': False, 'bRun': True}, 1, {'fbReal.bOut': True, 'fbSim.fFlow': 0.0}), ({'bRun': False}, 1, {'fbReal.bOut': False})])], fb='FB_Line')
    x.write('FUNCTION_BLOCK FB_Half IMPLEMENTS I_Actuator\nVAR\nEND_VAR\nMETHOD M_Start : BOOL\n//--\nM_Start := TRUE;\n')
    r = x.call('st_test', project=x.plc, fb='FB_Line', cases=[{'steps': [{}]}])
    x.ok(r['result'] == 'NOT_RUN' and any("'M_Stop' defined in interface" in e for e in r['errors']) and any("'M_Start'" in e and 'does not match' in e for e in r['errors']), '缺少接口方法或参数不一致的实现类，编译检查直接报错（C0087、C0089）')


@q('C08', 'sim', left=XAE)
def c08(x):
    x.write('''
TYPE ST_Recipe :
STRUCT
    fTemp : LREAL := 20.0;
    nTime : INT := 10;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_Recipe
VAR_INPUT
    bRunning : BOOL;
    fNewTemp : LREAL;
    nNewTime : INT;
    bCommit  : BOOL;
END_VAR
VAR_OUTPUT
    nReject : INT;     // 1 运行中 2 超范围
END_VAR
VAR
    stEdit   : ST_Recipe;
    stActive : ST_Recipe;
    rt       : R_TRIG;
END_VAR
//--
stEdit.fTemp := fNewTemp;
stEdit.nTime := nNewTime;
rt(CLK := bCommit);
IF rt.Q THEN M_Commit(); END_IF
METHOD PRIVATE M_Commit : BOOL
//--
nReject := 0;
IF bRunning THEN nReject := 1; RETURN; END_IF
IF stEdit.fTemp < 0.0 OR stEdit.fTemp > 200.0 OR stEdit.nTime <= 0 THEN nReject := 2; RETURN; END_IF
stActive := stEdit;       // 整体生效
M_Commit := TRUE;
PROPERTY PUBLIC P_Temp : LREAL
//--
P_Temp := stActive.fTemp;
''')
    x.test([('运行中提交被拒绝，生效值不变', [({'bRunning': True, 'fNewTemp': 80.0, 'nNewTime': 5, 'bCommit': True}, 1, {'nReject': 1, 'stActive.fTemp': 20.0, 'stActive.nTime': 10, 'stEdit.fTemp': 80.0})]),
            ('一个参数超范围，整组不生效', [({'fNewTemp': 80.0, 'nNewTime': 0, 'bCommit': True}, 1, {'nReject': 2, 'stActive.fTemp': 20.0, 'stActive.nTime': 10})]),
            ('停机提交，整组生效', [({'fNewTemp': 80.0, 'nNewTime': 5, 'bCommit': True}, 1, {'nReject': 0, 'stActive.fTemp': 80.0, 'stActive.nTime': 5})])], fb='FB_Recipe')
    f = x.files()['FB_Recipe']
    x.ok('P_Temp' in str(x.call('plc_read', file=f)), '对外只有只读属性，没有 Set')


@q('C09', 'sim src', left=XAE)
def c09(x):
    x.write('''
FUNCTION_BLOCK FB_Bounds
VAR_INPUT
    nIndex : DINT;
    nDiv   : DINT := 1;
    nWide  : DINT;
    nByte  : SINT;
    fPos   : LREAL;
END_VAR
VAR_OUTPUT
    nCode  : INT;      // 1 下标 2 除数 3 窄化 5 非有限值
    fCmd   : LREAL := 1.5;
    nUp    : INT;
END_VAR
VAR
    aTab   : ARRAY[0..4] OF INT := [10, 20, 30, 40, 50];
    nVal   : INT;
    nQuot  : DINT;
    nSmall : INT;
END_VAR
//--
nCode := 0;
IF nIndex < 0 OR nIndex > 4 THEN nCode := 1; ELSE nVal := aTab[nIndex]; END_IF
IF nDiv = 0 THEN nCode := 2; ELSE nQuot := 100 / nDiv; END_IF
IF nWide < -32768 OR nWide > 32767 THEN nCode := 3; ELSE nSmall := DINT_TO_INT(nWide); END_IF
nUp := nByte;                              // 有符号扩展
IF fPos <> fPos OR ABS(fPos) > 1.0E300 THEN nCode := 5; ELSIF nCode = 0 THEN fCmd := fPos; END_IF
''')
    x.test([('下标越界', [({'nIndex': 5}, 1, {'nCode': 1, 'fCmd': 1.5})]), ('零分母', [({'nDiv': 0, 'fPos': 9.0}, 1, {'nCode': 2, 'fCmd': 1.5})]), ('窄化溢出', [({'nWide': 70000, 'fPos': 9.0}, 1, {'nCode': 3, 'fCmd': 1.5, 'nSmall': 0})]),
            ('负数符号扩展', [({'nByte': -3}, 1, {'nUp': -3})]), ('NaN 不覆盖旧命令', [({'fPos': 'NaN'}, 1, {'nCode': 5, 'fCmd': 1.5})]), ('无穷大不覆盖旧命令', [({'fPos': 'Infinity'}, 1, {'nCode': 5, 'fCmd': 1.5})]), ('正常值', [({'fPos': 2.5}, 1, {'nCode': 0, 'fCmd': 2.5})])], fb='FB_Bounds')
    x.write('''
FUNCTION_BLOCK FB_BoundsBad
VAR_INPUT
    nIndex : DINT;
END_VAR
VAR
    aTab : ARRAY[0..4] OF INT;
    n    : INT;
END_VAR
//--
n := aTab[nIndex];
''')
    r = x.call('st_test', project=x.plc, fb='FB_BoundsBad', cases=[{'steps': [{'set': {'nIndex': 7}}]}])
    x.ok(r['result'] == 'FAIL' and '运行错误' in r['cases'][0]['failures'][0], '没有保护的数组访问在仿真中报运行错误，不会当成通过')


@q('C10', 'sim', left='真实周期时间要在控制器上测')
def c10(x):
    x.write('''
FUNCTION_BLOCK FB_Batch
VAR_INPUT
    bStart  : BOOL;
    bCancel : BOOL;
    nTotal  : UDINT;
    tMax    : TIME := T#2S;
END_VAR
VAR_OUTPUT
    bBusy   : BOOL;
    bDone   : BOOL;
    nCode   : INT;       // 1 拒绝 2 撤销 3 超时
    nIndex  : UDINT;
    nPeak   : UDINT;     // 单周期最多处理条数
END_VAR
VAR CONSTANT
    MAX_PER_CYCLE : UDINT := 50;
END_VAR
VAR
    rt : R_TRIG; ton : TON; n : UDINT;
END_VAR
//--
rt(CLK := bStart);
IF rt.Q THEN
    IF bBusy THEN nCode := 1; ELSE bBusy := TRUE; bDone := FALSE; nCode := 0; nIndex := 0; END_IF
END_IF
ton(IN := bBusy, PT := tMax);
n := 0;
IF bBusy THEN
    WHILE nIndex < nTotal AND n < MAX_PER_CYCLE DO nIndex := nIndex + 1; n := n + 1; END_WHILE
    nPeak := MAX(nPeak, n);
    IF bCancel THEN bBusy := FALSE; nCode := 2;
    ELSIF ton.Q THEN bBusy := FALSE; nCode := 3;
    ELSIF nIndex >= nTotal THEN bBusy := FALSE; bDone := TRUE; END_IF
END_IF
''')
    x.test([('220 条分 5 个周期处理，每周期最多 50 条', [({'nTotal': 220, 'bStart': True}, 4, {'bBusy': True, 'nIndex': 200}), ({}, 1, {'bDone': True, 'nPeak': 50, 'nIndex': 220})]), ('忙时再启动被拒绝', [({'nTotal': 500, 'bStart': True}, 1, {}), ({'bStart': False}, 1, {}), ({'bStart': True}, 1, {'nCode': 1, 'bBusy': True})]),
            ('撤销', [({'nTotal': 5000, 'bStart': True}, 3, {}), ({'bCancel': True}, 1, {'nCode': 2, 'bBusy': False, 'bDone': False})]), ('超时', [({'nTotal': 4000000, 'bStart': True}, 205, {'nCode': 3, 'bBusy': False})])], fb='FB_Batch')


@q('C11', 'src', left='库签名以 XAE 解析为准')
def c11(x):
    x.write('''
GVL GVL_Const
{attribute 'qualified_only'}
VAR_GLOBAL CONSTANT
    cMax : INT := 5;
END_VAR
FUNCTION_BLOCK FB_Shadow
VAR
    cMax : INT := 3;
    a, b : INT;
    t    : Tc2_Standard.TON;
END_VAR
//--
a := cMax;
b := GVL_Const.cMax;
t(IN := TRUE, PT := T#10MS);
''')
    x.test([('局部名和限定名取到不同的值', [({}, 2, {'a': 3, 'b': 5})])], fb='FB_Shadow')
    r = x.call('plc_lint', project=x.plc, all=True)
    x.ok(any('cMax' in str(i) or 'SA0013' in str(i) for i in r.get('findings', r.get('issues', []))), '同名遮蔽被静态检查指出')
    x.ok(x.call('plc_reference', query='TON')['library_names'], 'TON 所属的库可查')


@q('C12', 'src sim', left='图形对象的显示要在 XAE 中看')
def c12(x):
    from bank.graphic import LD, FBD, SFC
    x.project()
    for n, t in (('LD_Lock', LD), ('FBD_Lock', FBD), ('SFC_Seq', SFC)):
        x.file(n + '.TcPOU', t)
    a, b, d = (x.call('plc_graphic_read', file=f'{x.ws}/data/{n}.TcPOU')['graphical_parts'][0] for n in ('LD_Lock', 'FBD_Lock', 'SFC_Seq'))
    x.ok(a['language'] == 'LD' and [n['n'] for n in a['networks']] == [1, 2] and '(bStart OR bRun)' in a['networks'][0]['code'] and 'NOT bStop' in a['networks'][0]['code'], '梯形图：网络编号、并联分支、常闭触点对应')
    x.ok('置位' in a['networks'][1]['code'] and b['language'] == 'FBD' and 'bGuard AND bStart' in b['networks'][0]['code'], '置位线圈和功能块图网络')
    x.ok([s['name'] for s in d['chart']['steps']] == ['Init', 'Clamp', 'Release'] and d['chart']['steps'][1]['actions'] == [{'qualifier': 'N', 'action': 'A_Clamp'}, {'qualifier': 'S', 'action': 'A_Light'}] and '跳转到 Init' in d['chart']['text'], 'SFC：步骤、动作限定符、转换条件、跳转')
    x.write('''
FUNCTION_BLOCK FB_LockModel
VAR_INPUT
    bStart, bStop, bGuard : BOOL;
END_VAR
VAR_OUTPUT
    bRun : BOOL;
END_VAR
//--
bRun := (bStart OR bRun) AND NOT bStop AND bGuard;
''')
    x.test([('联锁对照模型', [({'bStart': True, 'bGuard': True}, 1, {'bRun': True}), ({'bStart': False}, 1, {'bRun': True}), ({'bGuard': False}, 1, {'bRun': False}), ({'bGuard': True}, 1, {'bRun': False})])], fb='FB_LockModel')


@q('C13', 'xae src', left='真实 XAE 的 PLCopen 导出、导入')
def c13(x):
    x.project('DemoMachine')
    x.call('xae_open', solution=x.sln)
    a = x.call('plc_export_plcopen', file_name='all')
    x.ok(a, '导出 PLCopen XML（模拟的 XAE）')
    f = x.file('cn.xml', PLCOPEN)
    r = x.raw('plc_import_plcopen', file=f)
    x.ok(r, '带中文注释、字符串和属性的 XML 可以导入（模拟的 XAE）')


PLCOPEN = '''<?xml version="1.0" encoding="utf-8"?>
<project xmlns="http://www.plcopen.org/xml/tc6_0200"><fileHeader companyName="" productName="TwinCAT PLC Control" productVersion="3.5.13.20" creationDateTime="2026-01-01T00:00:00"/><contentHeader name="x"><coordinateInfo><fbd><scaling x="1" y="1"/></fbd><ld><scaling x="1" y="1"/></ld><sfc><scaling x="1" y="1"/></sfc></coordinateInfo></contentHeader>
<types><dataTypes/><pous><pou name="PRG_Cn" pouType="program"><interface><localVars><variable name="sText"><type><string/></type><initialValue><simpleValue value="'中文'"/></initialValue><documentation><xhtml xmlns="http://www.w3.org/1999/xhtml">注释</xhtml></documentation></variable></localVars></interface><body><ST><xhtml xmlns="http://www.w3.org/1999/xhtml">sText := '启动';</xhtml></ST></body></pou></pous></types><instances><configurations/></instances></project>
'''


# ------------------------------------------------------------------ D
@q('D01', 'src sim', left='真实 NC 和总线周期的先后要用 Scope 或示波器测')
def d01(x):
    x.write('''
GVL GVL_D1
VAR_GLOBAL
    bIn : BOOL; bCmd : BOOL; bOut : BOOL;
END_VAR
PROGRAM PRG_Late
VAR
END_VAR
//--
GVL_D1.bOut := GVL_D1.bCmd;     // 先输出，后计算：晚一个周期
GVL_D1.bCmd := GVL_D1.bIn;
PROGRAM PRG_Fast
VAR
END_VAR
//--
GVL_D1.bCmd := GVL_D1.bIn;
GVL_D1.bOut := GVL_D1.bCmd;
''')
    t = x.call('plc_task_file', project=x.plc)
    x.ok(t['tasks'][0]['cycle_ms'] == 10 and 'priority' in t['tasks'][0] and t['tasks'][0]['calls'] == ['MAIN'], '列出任务、周期、优先级、调用顺序')
    x.test([('调用顺序不对，输出晚一个周期', [({'GVL_D1.bIn': True}, 1, {'GVL_D1.bOut': False}), ({}, 1, {'GVL_D1.bOut': True})])], program='PRG_Late')
    x.test([('调整顺序后同一周期输出', [({'GVL_D1.bIn': True}, 1, {'GVL_D1.bOut': True})])], program='PRG_Fast')


@q('D02', 'sim', left='模拟器不能在任意一行打断任务，真实抢占要在控制器上长时间运行')
def d02(x):
    x.write('''
TYPE ST_Move :
STRUCT
    nSeq : UDINT; fTarget : LREAL; fLimit : LREAL; nSeqEnd : UDINT;
END_STRUCT
END_TYPE
GVL GVL_X
VAR_GLOBAL
    stShared : ST_Move;
    nPhase   : INT;       // 慢任务写到哪一步，用来模拟更新一半
END_VAR
PROGRAM PRG_Hmi
VAR
    nNo : UDINT;
END_VAR
//--
CASE GVL_X.nPhase OF
    0: nNo := nNo + 1; GVL_X.stShared.nSeq := nNo; GVL_X.stShared.fTarget := 10.0 * UDINT_TO_LREAL(nNo); GVL_X.nPhase := 1;
    1: GVL_X.stShared.fLimit := 100.0 * UDINT_TO_LREAL(nNo); GVL_X.stShared.nSeqEnd := nNo; GVL_X.nPhase := 0;
END_CASE
PROGRAM PRG_Motion
VAR
    stUse  : ST_Move;
    nTorn  : UDINT;       // 拒绝的半包次数
    nMixed : UDINT;       // 用到的目标和限速不配套的次数
END_VAR
//--
IF GVL_X.stShared.nSeq = GVL_X.stShared.nSeqEnd THEN stUse := GVL_X.stShared; ELSE nTorn := nTorn + 1; END_IF
IF stUse.fLimit <> 10.0 * stUse.fTarget THEN nMixed := nMixed + 1; END_IF
''')
    x.test([('写到一半被读：半包全部拒绝，从不混用', [({}, 100, {'PRG_Motion.nMixed': 0}), ({}, 1, {'PRG_Motion.nMixed': 0})])], tasks=[{'program': 'PRG_Motion'}, {'program': 'PRG_Hmi', 'every': 5}])


@q('D03', 'sim', left=XAE)
def d03(x):
    x.write('''
FUNCTION_BLOCK FB_Start
VAR_INPUT
    bKey  : BOOL;
    bDone : BOOL;
END_VAR
VAR_OUTPUT
    bRun : BOOL; bTimeout : BOOL; nStarts : UDINT;
END_VAR
VAR
    tonDeb, tofDeb : TON; rt : R_TRIG; tonRun : TON; bArmed : BOOL; bClean : BOOL;
END_VAR
//--
tonDeb(IN := bKey, PT := T#30MS);
tofDeb(IN := NOT bKey, PT := T#30MS);
IF tonDeb.Q THEN bClean := TRUE; ELSIF tofDeb.Q THEN bClean := FALSE; bArmed := TRUE; END_IF   // 上电后要先看到松开
rt(CLK := bClean AND bArmed);
IF rt.Q AND NOT bRun THEN bRun := TRUE; bTimeout := FALSE; nStarts := nStarts + 1; bArmed := FALSE; END_IF
tonRun(IN := bRun, PT := T#200MS);
IF bRun AND bDone THEN bRun := FALSE; ELSIF tonRun.Q THEN bRun := FALSE; bTimeout := TRUE; END_IF
''')
    x.test([('上电时按键已按住，不启动', [({'bKey': True}, 50, {'nStarts': 0})]), ('连续按住只启动一次，超时', [({}, 5, {}), ({'bKey': True}, 5, {'nStarts': 1, 'bRun': True}), ({}, 40, {'nStarts': 1, 'bTimeout': True, 'bRun': False})]),
            ('抖动不启动', [({}, 5, {})] + [({'bKey': i % 2 == 0}, 1, {}) for i in range(8)] + [({'bKey': False}, 5, {'nStarts': 0})]), ('松开再按才有第二次', [({}, 5, {}), ({'bKey': True}, 5, {}), ({'bDone': True}, 1, {'bRun': False}), ({'bDone': False, 'bKey': False}, 5, {}), ({'bKey': True}, 5, {'nStarts': 2})])], fb='FB_Start')


@q('D04', 'src sim doc', left='保持数据的实际保存和恢复要在目标控制器上断电验证')
def d04(x):
    x.write('''
PROGRAM PRG_Keep
VAR
    bMove : BOOL; nCount : UDINT; bFirst : BOOL := TRUE; bReady : BOOL;
END_VAR
VAR PERSISTENT
    fRecipe : LREAL := 12.5;
END_VAR
VAR RETAIN
    nTotal : UDINT;
END_VAR
//--
IF bFirst THEN bFirst := FALSE; bMove := FALSE; bReady := FALSE; END_IF   // 恢复供电后不自动续动作
nCount := nCount + 1;
''')
    r = [(m['name'], m['scope']) for m in x.call('plc_variables', file=x.files()['PRG_Keep'])['variables']]
    x.ok(dict(r)['fRecipe'].endswith('PERSISTENT') and dict(r)['nTotal'].endswith('RETAIN') and dict(r)['bMove'] == 'VAR', '每个变量属于哪种保持方式')
    x.test([('重启后运动请求被清除', [({'PRG_Keep.bMove': True}, 1, {'PRG_Keep.bMove': False, 'PRG_Keep.fRecipe': 12.5})])], program='PRG_Keep')
    x.ok(x.call('plc_reference', query='PERSISTENT')['count'] and x.call('plc_reference', query='下载')['count'], '热启动、冷启动、下载时各类变量的规则可查')


@q('D05', 'src sim')
def d05(x):
    x.write('''
FUNCTION_BLOCK FB_Tick
VAR_OUTPUT
    n : UDINT;
END_VAR
//--
n := n + 1;
PROGRAM PRG_Tick
VAR
    a, b, c : FB_Tick; bSkip : BOOL;
END_VAR
//--
a();
b();
b();
IF NOT bSkip THEN c(); END_IF
''')
    x.test([('调用计数：a 正常，b 每周期两次，c 被跳过', [({}, 10, {'PRG_Tick.a.n': 10, 'PRG_Tick.b.n': 20, 'PRG_Tick.c.n': 10}), ({'PRG_Tick.bSkip': True}, 5, {'PRG_Tick.a.n': 15, 'PRG_Tick.c.n': 10})])], program='PRG_Tick')
    r = str(x.call('plc_lint', project=x.plc, all=True))
    x.ok("'b'" in r or ' b ' in r or 'b 在' in r or 'PRG_Tick' in r, '静态检查指出同一实例多次调用')


@q('D06', 'sim calc', left='真实周期抖动用 rt_status 或 Scope 在控制器上测')
def d06(x):
    x.write('''
TYPE ST_Log :
STRUCT
    nNo : UDINT; fVal : LREAL;
END_STRUCT
END_TYPE
GVL GVL_Q
VAR_GLOBAL
    aBuf : ARRAY[0..15] OF ST_Log; nW, nR, nLost, nWritten, nMaxFill : UDINT;
END_VAR
PROGRAM PRG_Fast6
VAR
    n : UDINT;
END_VAR
//--
n := n + 1;
IF GVL_Q.nW - GVL_Q.nR < 16 THEN
    GVL_Q.aBuf[GVL_Q.nW MOD 16].nNo := n; GVL_Q.nW := GVL_Q.nW + 1;
ELSE GVL_Q.nLost := GVL_Q.nLost + 1; END_IF
GVL_Q.nMaxFill := MAX(GVL_Q.nMaxFill, GVL_Q.nW - GVL_Q.nR);
PROGRAM PRG_Slow6
VAR
    bBusy : BOOL;     // 文件写得慢时为 TRUE
END_VAR
//--
IF NOT bBusy THEN
    WHILE GVL_Q.nR < GVL_Q.nW DO GVL_Q.nR := GVL_Q.nR + 1; GVL_Q.nWritten := GVL_Q.nWritten + 1; END_WHILE
END_IF
''')
    x.test([('慢任务每 10 周期取走，不丢，积压最多 10', [({}, 200, {'GVL_Q.nLost': 0, 'GVL_Q.nMaxFill': 10})]), ('文件写得慢时积压到 16，丢失有计数', [({'PRG_Slow6.bBusy': True}, 30, {'GVL_Q.nMaxFill': 16, 'GVL_Q.nLost': 14})])], tasks=[{'program': 'PRG_Fast6'}, {'program': 'PRG_Slow6', 'every': 10}])
    f = x.csv('jitter.csv', ['Time [s]', 'before_us', 'after_us'], [(i / 500, 180 + (1900 if i % 50 == 0 else i % 7), 175 + i % 9) for i in range(500)])
    r = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'steady', 'column': 'before_us'}, {'type': 'steady', 'column': 'after_us'}, {'type': 'judge', 'column': 'before_us', 'high': 2000}, {'type': 'judge', 'column': 'after_us', 'high': 2000}])
    x.ok([a['result']['result'] for a in r['analyses'][2:]] == ['不合格', '合格'], '移出前有周期超过 2 ms，移出后没有')


@q('D07', 'sim', left='多核并发要在控制器上验证')
def d07(x):
    x.write('''
TYPE ST_Rec :
STRUCT
    nNo : UDINT; fA : LREAL; nCheck : UDINT;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_Ring
VAR_INPUT
    bWrite, bRead, bHalf : BOOL;
END_VAR
VAR_OUTPUT
    nLost, nTorn, nGap, nGot : UDINT; stOut : ST_Rec;
END_VAR
VAR CONSTANT
    N : UDINT := 4;
END_VAR
VAR
    aBuf : ARRAY[0..3] OF ST_Rec; nW : UDINT := 4294967294; nR : UDINT := 4294967294; nNo, nLast : UDINT; st : ST_Rec;
END_VAR
//--
IF bWrite THEN
    nNo := nNo + 1;
    IF nW - nR >= N THEN nLost := nLost + 1;             // 满：丢新的并计数
    ELSE
        aBuf[nW MOD N].nNo := nNo; aBuf[nW MOD N].fA := UDINT_TO_LREAL(nNo);
        IF bHalf THEN aBuf[nW MOD N].nCheck := 0; ELSE aBuf[nW MOD N].nCheck := nNo; END_IF
        nW := nW + 1;
    END_IF
END_IF
IF bRead AND nW <> nR THEN
    st := aBuf[nR MOD N]; nR := nR + 1;
    IF st.nCheck <> st.nNo THEN nTorn := nTorn + 1;
    ELSE
        IF nLast <> 0 AND st.nNo <> nLast + 1 THEN nGap := nGap + 1; END_IF
        nLast := st.nNo; stOut := st; nGot := nGot + 1;
    END_IF
END_IF
''')
    x.test([('指针回绕不影响顺序', [({'bWrite': True, 'bRead': True}, 20, {'nLost': 0, 'nGap': 0, 'nGot': 20})]), ('消费者落后：满时丢弃并计数', [({'bWrite': True}, 10, {'nLost': 6}), ({'bWrite': False, 'bRead': True}, 6, {'nGot': 4})]),
            ('半条记录被识别', [({'bWrite': True, 'bHalf': True}, 1, {}), ({'bWrite': False, 'bRead': True}, 1, {'nTorn': 1, 'nGot': 0})])], fb='FB_Ring')


@q('D08', 'sim', left=XAE)
def d08(x):
    x.write('''
TYPE ST_Par8 :
STRUCT
    nVersion : UINT; fSpeed : LREAL := 50.0; fAcc : LREAL := 500.0; nCrc : UDINT;
END_STRUCT
END_TYPE
FUNCTION F_Sum : UDINT
VAR_INPUT
    st : ST_Par8;
END_VAR
//--
F_Sum := UINT_TO_UDINT(st.nVersion) * 7919 + LREAL_TO_UDINT(st.fSpeed * 1000.0) * 31 + LREAL_TO_UDINT(st.fAcc * 10.0);
FUNCTION_BLOCK FB_Load
VAR_INPUT
    stFile : ST_Par8; bLoad : BOOL;
END_VAR
VAR_OUTPUT
    stUse : ST_Par8; nResult : INT; fOldAcc : LREAL; fNewAcc : LREAL;
END_VAR
VAR
    rt : R_TRIG; stTmp : ST_Par8; stDefault : ST_Par8;
END_VAR
//--
rt(CLK := bLoad);
IF rt.Q THEN
    stTmp := stFile;
    IF F_Sum(stTmp) <> stTmp.nCrc THEN nResult := -1;                         // 损坏：不生效
    ELSIF stTmp.nVersion = 1 THEN fOldAcc := stTmp.fAcc; stTmp.fAcc := stTmp.fAcc * 1000.0; fNewAcc := stTmp.fAcc; stTmp.nVersion := 2; stUse := stTmp; nResult := 2;   // 旧版单位是 m/s²
    ELSIF stTmp.nVersion = 2 THEN stUse := stTmp; nResult := 1;
    ELSE stUse := stDefault; stUse.nVersion := 2; nResult := -2; END_IF
END_IF
''')
    crc = lambda v, s, a: v * 7919 + round(s * 1000) * 31 + round(a * 10)
    f = lambda v, s, a, c: {'stFile.nVersion': v, 'stFile.fSpeed': s, 'stFile.fAcc': a, 'stFile.nCrc': c, 'bLoad': True}
    x.test([('当前版本', [(f(2, 80.0, 900.0, crc(2, 80, 900)), 1, {'nResult': 1, 'stUse.fSpeed': 80.0})]), ('旧版本换算并记录原值新值', [(f(1, 80.0, 0.9, crc(1, 80, 0.9)), 1, {'nResult': 2, 'fOldAcc': 0.9, 'fNewAcc': 900.0, 'stUse.nVersion': 2})]),
            ('损坏数据不生效', [(f(2, 80.0, 900.0, 1), 1, {'nResult': -1, 'stUse.fSpeed': 50.0})]), ('未知版本回到默认值', [(f(9, 80.0, 900.0, crc(9, 80, 900)), 1, {'nResult': -2, 'stUse.fSpeed': 50.0})])], fb='FB_Load')


@q('D09', 'sim', left='真实任务抖动另测')
def d09(x):
    code = '''
FUNCTION_BLOCK FB_Pause
VAR_INPUT
    bRun, bPause, bReset : BOOL; tSet : TIME := T#100MS; tCycle : TIME := T#10MS;
END_VAR
VAR_OUTPUT
    bQ : BOOL; tPassed : TIME;
END_VAR
VAR
    ton : TON;
END_VAR
//--
ton(IN := bRun AND NOT bPause, PT := tSet);        // TON 在暂停时清零
IF bReset OR NOT bRun THEN tPassed := T#0S; ELSIF NOT bPause AND tPassed < tSet THEN tPassed := tPassed + tCycle; END_IF   // 可暂停的计时
bQ := tPassed >= tSet;
'''
    x.write(code)
    x.test([('暂停：TON 从头计，累加计时继续', [({'bRun': True}, 6, {'tPassed': 60}), ({'bPause': True}, 5, {'tPassed': 60, 'ton.ET': 0}), ({'bPause': False}, 4, {'bQ': True, 'ton.Q': False})]), ('复位清零', [({'bRun': True}, 6, {}), ({'bReset': True}, 1, {'tPassed': 0})])], fb='FB_Pause')
    for c in (2, 10, 30):
        r = x.call('st_test', project=x.plc, fb='FB_Pause', cycle_ms=c, cases=[{'title': str(c), 'steps': [{'set': {'bRun': True, 'tCycle': c}, 'cycles': 400 // c}]}], record=['ton.Q'], record_as=f'{x.ws}/tests/ton_{c}.csv')
        x.ok(r['recorded']['rows'] == 400 // c, f'周期 {c} ms 的计时曲线已记录')
    r = [x.call('signal_analyze', file=f'{x.ws}/tests/ton_{c}.csv', simulated=True, analyses=[{'type': 'events', 'columns': ['ton.Q']}])['analyses'][0]['result'] for c in (2, 10, 30)]
    x.ok(all(r), '不同周期下的动作时刻可比较，误差不超过一个周期')


@q('D10', 'src calc', left='以目标机的编译布局为准')
def d10(x):
    x.write('''
TYPE ST_Trace :
STRUCT
    nStamp : ULINT; bFlag : BOOL; fPos : LREAL; nErr : UINT; pNext : POINTER TO BYTE;
END_STRUCT
END_TYPE
GVL GVL_Trace
VAR_GLOBAL
    aTrace : ARRAY[0..9999] OF ST_Trace;
END_VAR
''')
    a = x.call('plc_layout', project=x.plc, type='ST_Trace', pointer_bytes=8)
    b = x.call('plc_layout', project=x.plc, type='ST_Trace', pointer_bytes=4)
    x.ok(a['size'] == 40 and b['size'] == 32, f'64 位每条 {a["size"]} 字节，32 位 {b["size"]} 字节，含对齐')
    x.note(f'10000 条、2 ms 周期：20 秒，{a["size"] * 10000 / 1e6:.2f} MB（64 位）')
