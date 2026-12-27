"""L0: generate PLC object drafts (nothing is written to disk)."""
import common as c
from lib import st, tcobj
from lib.snippets import MORE

KIND = c.S('PROGRAM / FUNCTION_BLOCK / FUNCTION / GVL / STRUCT / ENUM / UNION / ALIAS / INTERFACE / PARAMETER_LIST（库参数列表：常量，使用该库的工程可以改初值）',
           enum=tuple(tcobj.KINDS))
NAME = c.S('英文标识符，如 FB_Conveyor', 63, pattern=r'[A-Za-z_][A-Za-z0-9_]*')
VAR = c.O({'name': c.S('变量名', 63), 'type': c.S('类型，如 BOOL、LREAL、TON、ARRAY[0..9] OF INT', 120),
           'scope': c.S('VAR_INPUT/VAR_OUTPUT/VAR_IN_OUT/VAR/VAR_TEMP/VAR_STAT/VAR CONSTANT/VAR_GLOBAL…', 40),
           'init': {'type': ['string', 'integer', 'number', 'boolean'], 'description': '初值，可选'},
           'comment': c.S('注释，可选', 120), 'at': c.S('AT 地址，如 %I* 或 %Q*', 20)}, ('name',))
VAR['properties']['init'] = c.ANY       # free basic value
VARS = c.A(VAR, '变量列表（ENUM 时为成员，init 为整数值；STRUCT 时为成员）', 200)
COMMON = {
    'kind': KIND, 'name': NAME, 'variables': VARS,
    'declaration': c.S('完整声明文本（给出时忽略 variables）', 60000),
    'implementation': c.S('ST 实现代码（PROGRAM/FUNCTION_BLOCK/FUNCTION）', 60000, min_len=0),
    'return_type': c.S('FUNCTION 返回类型，默认 BOOL', 60), 'extends': c.S('继承的功能块/接口', 63),
    'implements': c.S('实现的接口，逗号分隔', 200), 'base_type': c.S('ENUM 基类型（如 INT）或 ALIAS 目标类型', 60),
}


def make(kind, name, variables=None, declaration=None, implementation=None, return_type=None,
         extends=None, implements=None, base_type=None):
    kind = kind.upper()
    if not st.valid_ident(name):
        raise c.ToolError('INVALID_ARGS', '名称不合法或是 ST 关键字：' + name, '用英文字母开头的标识符，如 FB_Conveyor')
    if declaration is None:
        declaration = tcobj.default_declaration(kind, name, variables, return_type, extends, implements, base_type)
    else:
        h = st.header(declaration)
        expect = {'PARAMETER_LIST': 'GVL'}.get(kind, kind)
        if h['kind'] != expect:
            raise c.ToolError('INVALID_ARGS', f'声明头是 {h["kind"]}，与 kind={kind} 不一致',
                              '声明第一行应为如 "FUNCTION_BLOCK FB_X" 或 "TYPE ST_X :"，GVL 要含 VAR_GLOBAL')
        if h.get('name') and h['name'].upper() != name.upper():
            raise c.ToolError('INVALID_ARGS', f'声明中的名称 {h["name"]} 与 name={name} 不一致')
    if implementation and tcobj.KINDS[kind][0] != 'POU':
        raise c.ToolError('INVALID_ARGS', f'{kind} 没有实现区，不要传 implementation')
    filename, xml = tcobj.build(kind, name, declaration, implementation or '')
    return filename, declaration, xml


@c.tool('plc_generate_template', '生成 PLC 对象草稿（POU/GVL/DUT/接口）的声明和 TwinCAT XML。只返回文本，不写入磁盘；写入工作区请用 plc_write_object。',
        ('kind', 'name'), params=COMMON, group='draft')
def draft(kind, name, **kw):
    filename, declaration, xml = make(kind, name, **kw)
    return {'filename': filename, 'declaration': declaration, 'xml': xml, 'compiled': False, 'saved': False}


# ------------------------------------------------------------------ vetted code templates
SNIPPETS = {
    'axis_control': {
        'title': 'NC 轴控制功能块（Tc2_MC2）：使能、复位、回零、绝对定位、点动、停止',
        'libraries': ['Tc2_MC2'],
        'kind': 'FUNCTION_BLOCK',
        'declaration': '''FUNCTION_BLOCK {name}
VAR_INPUT
    bEnable       : BOOL;            // 使能（保持）
    bReset        : BOOL;            // 复位（上升沿）
    bHome         : BOOL;            // 回零（上升沿）
    bMoveAbs      : BOOL;            // 绝对定位（上升沿）
    bJogFwd       : BOOL;            // 正向点动（保持）
    bJogBwd       : BOOL;            // 反向点动（保持）
    bStop         : BOOL;            // 停止（上升沿）
    fPosition     : LREAL;           // 目标位置（轴单位）
    fVelocity     : LREAL := 10.0;   // 定位速度（轴单位/s）
    fJogVelocity  : LREAL := 5.0;    // 点动速度
    fAcc          : LREAL := 100.0;  // 加速度
    fDec          : LREAL := 100.0;  // 减速度
END_VAR
VAR_IN_OUT
    Axis          : AXIS_REF;        // 链接到 NC 轴
END_VAR
VAR_OUTPUT
    bReady        : BOOL;
    bBusy         : BOOL;
    bInPosition   : BOOL;
    bError        : BOOL;
    nErrorId      : UDINT;
    fActPos       : LREAL;
    fActVelo      : LREAL;
END_VAR
VAR
    fbPower       : MC_Power;
    fbReset       : MC_Reset;
    fbHome        : MC_Home;
    fbMoveAbs     : MC_MoveAbsolute;
    fbJog         : MC_MoveVelocity;
    fbHalt        : MC_Halt;
    fbStop        : MC_Stop;
    fbJogRelease  : F_TRIG;
END_VAR
''',
        'implementation': '''Axis.ReadStatus();

fbPower(Axis := Axis, Enable := bEnable, Enable_Positive := bEnable, Enable_Negative := bEnable, Override := 100.0);
fbReset(Axis := Axis, Execute := bReset);
fbHome(Axis := Axis, Execute := bHome AND fbPower.Status, HomingMode := MC_DefaultHoming);
fbMoveAbs(Axis := Axis, Execute := bMoveAbs AND fbPower.Status, Position := fPosition,
          Velocity := fVelocity, Acceleration := fAcc, Deceleration := fDec);

// 点动：按住运行，松开减速停止
fbJog(Axis := Axis, Execute := (bJogFwd XOR bJogBwd) AND fbPower.Status, Velocity := fJogVelocity,
      Acceleration := fAcc, Deceleration := fDec,
      Direction := SEL(bJogFwd, MC_Negative_Direction, MC_Positive_Direction));
fbJogRelease(CLK := bJogFwd OR bJogBwd);
fbHalt(Axis := Axis, Execute := fbJogRelease.Q, Deceleration := fDec);
fbStop(Axis := Axis, Execute := bStop, Deceleration := fDec);

fActPos     := Axis.NcToPlc.ActPos;
fActVelo    := Axis.NcToPlc.ActVelo;
bError      := Axis.Status.Error OR fbPower.Error OR fbHome.Error OR fbMoveAbs.Error OR fbJog.Error OR fbStop.Error;
nErrorId    := Axis.Status.ErrorID;
bReady      := fbPower.Status AND NOT bError;
bBusy       := fbHome.Busy OR fbMoveAbs.Busy OR fbJog.Busy OR fbHalt.Busy OR fbStop.Busy;
bInPosition := fbMoveAbs.Done;
''',
        'usage': '在 MAIN 声明 axis1 : AXIS_REF; fbAxis1 : {name}; 每周期调用 fbAxis1(Axis := axis1, bEnable := TRUE, …);\n'
                 '需要：plc_library 添加 Tc2_MC2；NC 中有轴（nc_add_axis）；axis1 与 NC 轴链接（编译后在 XAE 中链接或用 xae_link）。',
    },
    'csp_profile': {
        'title': 'CSP 位置给定发生器（不经 NC）：梯形速度曲线，按任务周期输出驱动器目标位置（DINT 脉冲）',
        'libraries': [],
        'kind': 'FUNCTION_BLOCK',
        'declaration': '''FUNCTION_BLOCK {name}
VAR_INPUT
    bEnable       : BOOL;            // 使能；FALSE 时跟随实际位置，防止使能瞬间跳变
    nActPosition  : DINT;            // 驱动器实际位置（脉冲）
    fTarget       : LREAL;           // 目标位置（脉冲）
    fVmax         : LREAL := 1.0E6;  // 最大速度（脉冲/s）
    fAcc          : LREAL := 5.0E6;  // 加减速度（脉冲/s²）
    fCycle        : LREAL := 0.01;   // 任务周期（s），必须与所在任务一致
END_VAR
VAR_OUTPUT
    nSetPosition  : DINT;            // 写入驱动器 Target position（CSP）
    fVelocity     : LREAL;           // 当前给定速度（脉冲/s）
    bDone         : BOOL;            // 到达目标
END_VAR
VAR
    fPos, fDist, fBrake, fVTarget, fDv, fStep : LREAL;
    bInit         : BOOL;
END_VAR
''',
        'implementation': '''IF NOT bEnable OR NOT bInit THEN
    fPos := DINT_TO_LREAL(nActPosition);
    fVelocity := 0.0;
    bDone := FALSE;
    bInit := bEnable;
    nSetPosition := nActPosition;
    RETURN;
END_IF

fDist := fTarget - fPos;
IF ABS(fDist) < 0.5 AND ABS(fVelocity) <= fAcc * fCycle THEN
    fPos := fTarget;
    fVelocity := 0.0;
    bDone := TRUE;
ELSE
    bDone := FALSE;
    fBrake := fVelocity * fVelocity / (2.0 * fAcc);
    IF fDist * fVelocity > 0.0 AND ABS(fDist) <= fBrake THEN
        fVTarget := 0.0;                     // 进入减速段
    ELSIF fDist > 0.0 THEN
        fVTarget := fVmax;
    ELSE
        fVTarget := -fVmax;
    END_IF
    fDv := fAcc * fCycle;
    IF fVelocity < fVTarget THEN
        fVelocity := MIN(fVelocity + fDv, fVTarget);
    ELSE
        fVelocity := MAX(fVelocity - fDv, fVTarget);
    END_IF
    fStep := fVelocity * fCycle;
    IF fDist * fVelocity > 0.0 AND ABS(fStep) >= ABS(fDist) THEN
        fPos := fTarget;                     // 防止超调
        fVelocity := 0.0;
    ELSE
        fPos := fPos + fStep;
    END_IF
END_IF
nSetPosition := LREAL_TO_DINT(fPos);
''',
        'usage': '每周期调用：fbCsp(bEnable := …, nActPosition := 驱动器实际位置, fTarget := 目标脉冲, fCycle := 0.01);\n'
                 '把 fbCsp.nSetPosition 链接/赋值到驱动器 CSP 目标位置（例如 Target position 0x607A）。驱动器需处于 CSP 模式且已使能（CiA402 状态机）。',
    },
    'cia402_enable': {
        'title': 'CiA402 驱动器使能状态机（控制字/状态字），配合 CSP 直接控制驱动器',
        'libraries': [],
        'kind': 'FUNCTION_BLOCK',
        'declaration': '''FUNCTION_BLOCK {name}
VAR_INPUT
    bEnable       : BOOL;            // TRUE 使能，FALSE 断开
    bReset        : BOOL;            // 故障复位（上升沿）
    nStatusWord   : UINT;            // 链接驱动器状态字 0x6041
END_VAR
VAR_OUTPUT
    nControlWord  : UINT;            // 链接驱动器控制字 0x6040
    bOperational  : BOOL;            // Operation enabled
    bFault        : BOOL;
END_VAR
VAR
    fbResetEdge   : R_TRIG;
END_VAR
''',
        'implementation': '''fbResetEdge(CLK := bReset);
bFault := (nStatusWord AND 16#0008) <> 0;
bOperational := (nStatusWord AND 16#006F) = 16#0027;

IF bFault THEN
    nControlWord := SEL(fbResetEdge.Q, 0, 16#0080);           // 故障复位
ELSIF NOT bEnable THEN
    nControlWord := 0;                                         // 断开电压
ELSIF (nStatusWord AND 16#004F) = 16#0040 THEN
    nControlWord := 16#0006;                                   // Switch on disabled -> Shutdown
ELSIF (nStatusWord AND 16#006F) = 16#0021 THEN
    nControlWord := 16#0007;                                   // Ready to switch on -> Switch on
ELSIF (nStatusWord AND 16#006F) = 16#0023 THEN
    nControlWord := 16#000F;                                   // Switched on -> Enable operation
ELSIF bOperational THEN
    nControlWord := 16#000F;
ELSE
    nControlWord := 16#0006;
END_IF
''',
        'usage': '状态字/控制字链接驱动器 PDO（0x6041/0x6040）；模式 0x6060 设为 8（CSP）。使能完成（bOperational）后再让 csp_profile 输出位置。',
    },
    'blink': {
        'title': '闪烁/周期脉冲（TON）',
        'libraries': [],
        'kind': 'FUNCTION_BLOCK',
        'declaration': '''FUNCTION_BLOCK {name}
VAR_INPUT
    bEnable   : BOOL;
    tPeriod   : TIME := T#1S;      // 完整周期
END_VAR
VAR_OUTPUT
    bOut      : BOOL;
END_VAR
VAR
    tmr       : TON;
END_VAR
''',
        'implementation': '''tmr(IN := bEnable AND NOT tmr.Q, PT := tPeriod / 2);
IF tmr.Q THEN
    bOut := NOT bOut;
END_IF
IF NOT bEnable THEN
    bOut := FALSE;
END_IF
''',
        'usage': '每周期调用 fbBlink(bEnable := TRUE); 输出 fbBlink.bOut。',
    },
}


for _k, _v in (('axis_control', 'FB_AxisControl'), ('csp_profile', 'FB_CspProfile'), ('cia402_enable', 'FB_Cia402Enable'), ('blink', 'FB_Blink')):
    SNIPPETS[_k]['default'] = _v
SNIPPETS.update(MORE)


@c.tool('plc_snippet', '取经过整理的标准代码模板（声明 + 实现 + 所需库 + 授权 + 用法），可直接放进 plc_change 的 write。不带 kind 时列出全部模板：轴控制、电子齿轮、凸轮、CSP、CiA402、'
        'CoE 读取、EtherCAT 诊断、TCP/IP、Modbus TCP、串口、MQTT、OPC UA、JSON、CSV、事件、时间、掉电保持、PID、模拟量、顺序步、单元测试、状态机、报警、滤波、滑动平均、斜坡、环形缓冲、触发采集、分批记录、断线补传、启动许可、报警列表、CSV 换文件、字节流拆帧、配方、FB_init/FB_exit、数组越界和除零等隐含检查函数。',
        params={'kind': c.S('模板名', enum=tuple(SNIPPETS)), 'name': c.S('对象名，默认按模板命名', 63, pattern=r'[A-Za-z_][A-Za-z0-9_]*')},
        group='draft')
def snippet(kind=None, name=None):
    if kind is None:
        return {'templates': [{'kind': k, 'title': v['title'], 'libraries': v['libraries'], **({'licence': v['licence']} if v.get('licence') else {})}
                              for k, v in SNIPPETS.items()]}
    sn = SNIPPETS[kind]
    if sn.get('fixed_name') and name and name != sn['default']:
        raise c.ToolError('INVALID_ARGS', f'{sn["default"]} 的名称由编译器规定，不能改')
    name = name or sn['default']
    if not st.valid_ident(name):
        raise c.ToolError('INVALID_ARGS', '名称不合法：' + name)
    out = {'kind': sn['kind'], 'name': name, 'title': sn['title'], 'libraries': sn['libraries'],
           'declaration': sn['declaration'].replace('{name}', name), 'implementation': sn['implementation'],
           'usage': sn['usage'].replace('{name}', name), 'compiled': False,
           'next': '用 plc_change 的 write（kind 与 name 同上，declaration/implementation 原样传入）；有 libraries 时先 plc_library add'}
    if sn.get('members'):
        out['members'] = sn['members']
    if sn.get('licence'):
        out['licence'] = sn['licence'] + '：运行时需要授权，开发机可用 7 天试用授权'
    return out
