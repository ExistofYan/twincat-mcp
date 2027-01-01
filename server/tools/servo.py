"""CiA402 drives commanded directly by the PLC, without NC: CSP, CSV and CST for several axes, SDO access and the pages for all of it.
servo_project does the whole way in one call: new project, 1 ms task, scan, process data, program, pages, links, build."""
import json
import re
import time
import common as c
from lib import autofix, fs, links, lint, offline, tcobj
from tools import automation, drive as drv, engineering as eng, ioscan, mapping, motion, pdo, plc, repair, system, workspace
from tools import visu as pages
from tools.automation import BRIDGE
from tools.engineering import T_EDIT
from tools.projects import find_plcproj

SHARED = ('E_ServoMode', 'E_ServoTrip', 'ST_PdoIn', 'ST_PdoOut', 'ST_ServoCommand', 'ST_ServoPar', 'ST_ServoState', 'F_StopVelocity', 'FB_MotionProfile', 'FB_ServoEnable', 'FB_ServoCia402', 'FB_ServoSim')
# variable of the process image: (object, type, direction, member of ST_PdoIn / ST_PdoOut)
VARS = {'nStatusWord': (0x6041, 'UINT', 'input'), 'nActPosition': (0x6064, 'DINT', 'input'), 'nActVelocity': (0x606C, 'DINT', 'input'), 'nActTorque': (0x6077, 'INT', 'input'), 'nModeDisplay': (0x6061, 'SINT', 'input'), 'nErrorCode': (0x603F, 'UINT', 'input'),
        'nControlWord': (0x6040, 'UINT', 'output'), 'nTargetPos': (0x607A, 'DINT', 'output'), 'nTargetVelo': (0x60FF, 'DINT', 'output'), 'nTargetTorque': (0x6071, 'INT', 'output'), 'nMode': (0x6060, 'SINT', 'output')}
BUS = {'bWcState': ('BOOL', 'WcState^WcState', 'TRUE 表示数据无效'), 'nEcState': ('UINT', 'InfoData^State', '从站状态，8 为 OP'), 'aNetId': ('ARRAY [0..5] OF BYTE', 'InfoData^AdsAddr^netId', '主站 NetId，SDO 用'), 'nPort': ('WORD', 'InfoData^AdsAddr^port', '从站地址，SDO 用')}
SIZE = {'BYTE': 8, 'SINT': 8, 'USINT': 8, 'INT': 16, 'UINT': 16, 'WORD': 16, 'DINT': 32, 'UDINT': 32, 'DWORD': 32}
UNVERIFIED = '程序、画面和流程在模拟环境中测试过，没有在真实 TwinCAT 和真实驱动器上验证'
AXIS = c.O({'name': c.S('画面上显示的轴名', 30), 'drive': c.S('驱动器名称或完整路径；不给就按总线顺序', 400), 'channel': c.I('多轴驱动器的通道，从 0 开始', 0, 7),
            'motor': c.O({}, (), '电机和减速机数据，字段同 drive_setup 的 motor。给了就算出每度脉冲数和最大速度', extra=True), 'velocity_scale': drv.N('0x60FF、0x606C 的 1 个单位相对 1 脉冲/s 的倍数，按手册；默认 1', 0),
            'max_torque': drv.N('转矩上限（% 额定），默认 50', 0)}, ())


# ------------------------------------------------------------------ program
def _num(v):
    s = drv.plain(v)
    return s if '.' in s else s + '.0'


def _par(a):
    """The start values of ST_ServoPar for one axis, from the data given; what is not given stays at the default and has to be checked on the page."""
    v = {}
    if a.get('motor'):
        k = drv.calc(a['motor'])
        top = k['max_velocity']
        v.update(fCountsPerUnit=k['denominator'] / k['numerator'], fMaxVelo=top, fVelocity=min(top, 360.0), fJogVelocity=min(top * 0.05, 60.0), fTargetVelo=min(top * 0.1, 180.0), fTorqueVeloLimit=min(top * 0.8, 400.0))
        if a['motor'].get('soft_min') is not None:
            v.update(fSoftMin=a['motor']['soft_min'], fSoftMax=a['motor']['soft_max'])
    if a.get('velocity_scale'):
        v['fVeloScale'] = a['velocity_scale']
    if a.get('max_torque'):
        v['fMaxTorque'] = a['max_torque']
    return v


def _cast(x, src, dst):
    return x if src == dst else f'{src}_TO_{dst}({x})'


def objects(axes):
    """{name: (kind, folder, declaration, implementation)}. axes: [{name, types: {variable: type of the entry}, modes, …}]"""
    d, own = motion._data(), _data()
    out = {n: d[n] for n in SHARED}
    out.update(own)
    q, n = "{attribute 'qualified_only'}\n", len(axes)
    lines = ''
    for i, a in enumerate(axes, 1):
        lines += f'    // ---- 轴 {i}：{a["name"]}\n'
        for v, (o, t, side) in VARS.items():
            lines += f'    {v + str(i):<15} AT %{"I" if side == "input" else "Q"}* : {(a.get("types") or {}).get(v, t)};  // 0x{o + (a.get("channel") or 0) * drv.STEP:04X} {drv.esi.DRIVE[o][0]}\n'
        for v, (t, _, w) in BUS.items():
            lines += f'    {v + str(i):<15} AT %I* : {t};  // {w}\n'
    out['GVL_Pdo'] = ('GVL', 'GVLs/Servo', q + '// 驱动器的过程数据，每个变量链接到一个 PDO 条目。用仿真电机时可以不链接\nVAR_GLOBAL\n' + lines + 'END_VAR\n', '')
    g = ''
    for i, a in enumerate(axes, 1):
        par, off = ', '.join(f'{k} := {_num(v)}' for k, v in _par(a).items()), ', '.join(f'bAllow{m.title()} := FALSE' for m in pdo.MODES if m not in a.get('modes', pdo.MODES))
        g += (f'    // ---- 轴 {i}：{a["name"]}\n    stCmd{i}        : ST_ServoCommand;  // 指令\n    stPar{i}        : ST_ServoPar{" := (" + par + ")" if par else ""};  // 参数\n'
              f'    stState{i}      : ST_ServoState;  // 状态\n    stSetup{i}      : ST_ServoSetup{" := (" + off + ")" if off else ""};  // 仿真、确认和总线状态\n')
    g += ('    // ---- 公共\n    stSdoCmd      : ST_SdoCommand;  // SDO 输入\n    stSdoState    : ST_SdoState;  // SDO 结果\n    bStopAll      : BOOL;  // 全部轴减速并断开使能（按钮），不能代替急停\n'
          '    bResetAll     : BOOL;  // 全部轴复位（按钮）\n    fCycleMs      : LREAL;  // 实际任务周期（ms）\n')
    out['GVL_Drive'] = ('GVL', 'GVLs/Servo', q + '// 画面和 Scope 使用的变量\nVAR_GLOBAL\n' + g + 'END_VAR\n', '')
    dec = ''.join(f'    fbAxis{i}       : FB_ServoAxis;\n    stIn{i}         : ST_PdoIn;\n' for i in range(1, n + 1))
    dec += '    fbPanel       : FB_SdoPanel;\n    fbStopAll     : R_TRIG;\n    bResetOld     : BOOL;\n    stSdoIn       : ST_PdoIn;\n    sNetId        : STRING(23);\n    nPort         : WORD;\n    bSim          : BOOL := TRUE;\n    bEnabled      : BOOL;\n'
    body = 'fbStopAll(CLK := GVL_Drive.bStopAll);\n\n'
    for i, a in enumerate(axes, 1):
        types = a.get('types') or {}
        modes = a.get('modes', pdo.MODES)
        body += f'// ---------- 轴 {i}：{a["name"]} ----------\n'
        for v, (o, t, side) in VARS.items():
            if side == 'input':
                fixed = v == 'nModeDisplay' and len(modes) == 1 and types and v not in types
                body += f'stIn{i}.{v} := ' + ('8;  // 只用 CSP，模式由启动列表写入，过程数据里没有 0x6061\n' if fixed else _cast(f'GVL_Pdo.{v}{i}', types.get(v, t), t) + ';\n')
        body += (f'IF fbStopAll.Q THEN\n    GVL_Drive.stCmd{i}.bEnable := FALSE;\nEND_IF\nIF GVL_Drive.bResetAll THEN\n    GVL_Drive.stCmd{i}.bReset := TRUE;\nELSIF bResetOld THEN\n    GVL_Drive.stCmd{i}.bReset := FALSE;\nEND_IF\n'
                 f'fbAxis{i}(fCycle := fCycle, stReal := stIn{i}, bRealOk := NOT GVL_Pdo.bWcState{i} AND (GVL_Pdo.nEcState{i} AND 16#000F) = 8,\n'
                 f'        stCmd := GVL_Drive.stCmd{i}, stPar := GVL_Drive.stPar{i}, stState := GVL_Drive.stState{i}, stSetup := GVL_Drive.stSetup{i});\n')
        for v, (o, t, side) in VARS.items():
            if side == 'output':
                body += f'GVL_Pdo.{v}{i} := ' + _cast(f'fbAxis{i}.stOut.{v}', t, types.get(v, t)) + ';\n'
        body += '\n'
    body += 'bResetOld := GVL_Drive.bResetAll;\n\n// ---------- SDO：所选轴的地址 ----------\nCASE GVL_Drive.stSdoCmd.nAxis OF\n'
    for i in range(1, n + 1):
        body += (f'    {i}:\n        bSim := GVL_Drive.stSetup{i}.bSimulation;\n        bEnabled := GVL_Drive.stCmd{i}.bEnable OR GVL_Drive.stState{i}.bOperational;\n        nPort := GVL_Pdo.nPort{i};\n        stSdoIn := fbAxis{i}.stIn;\n'
                 f'        sNetId := F_NetIdToText(aNetId := GVL_Pdo.aNetId{i});\n')
    body += (f'END_CASE\nfbPanel(nAxes := {n}, bAxisEnabled := bEnabled, bSimulation := bSim, bBusOk := nPort <> 0, sNetId := sNetId, nSlaveAddr := WORD_TO_UINT(nPort),\n'
             '        stCmd := GVL_Drive.stSdoCmd, stState := GVL_Drive.stSdoState, stIn := stSdoIn);\n')
    out['PRG_ServoAxes'] = ('PROGRAM', 'POUs/Servo', f'// {n} 根 CiA402 轴和 SDO 读写\nPROGRAM PRG_ServoAxes\nVAR_INPUT\n    fCycle        : LREAL := 0.001;  // 任务周期（s）\nEND_VAR\nVAR\n{dec}END_VAR\n', body)
    out['PRG_Servo'] = ('PROGRAM', 'POUs/Servo', '// 驱动器控制入口，每个 PLC 周期调用一次。周期从任务读取\nPROGRAM PRG_Servo\nVAR\n    fbTaskIndex   : GETCURTASKINDEX;\n    fCycle        : LREAL := 0.001;  // 任务周期（s）\nEND_VAR\n',
                        'fbTaskIndex();\nfCycle := UDINT_TO_LREAL(TwinCAT_SystemInfoVarList._TaskInfo[fbTaskIndex.index].CycleTime) * 1.0E-7;\nGVL_Drive.fCycleMs := fCycle * 1000.0;\n\nPRG_ServoAxes(fCycle := fCycle);\n')
    return out


def _data():
    out, text = {}, (motion.mc2.DATA / 'servo.st').read_text(encoding='utf-8')
    for m in re.finditer(r'^//== (\w+) (\w+) (\S+)\n(.*?)\n//--\n(.*?)(?=^//== |\Z)', text, re.S | re.M):
        out[m[2]] = (m[1], m[3], m[4] + '\n', m[5].strip('\n') + '\n' if m[5].strip() else '')
    return out


def _fields(name):
    dec = {**motion._data(), **_data()}[name][2]
    return [(m[1], m[2].strip(), re.sub(r'（按钮）|（开关.*?）|（按住）', '', m[3]).strip()) for m in re.finditer(r'^\s+(\w+)\s*:\s*([\w()]+)[^;]*;\s*//\s*(.*)$', dec, re.M)]


# ------------------------------------------------------------------ pages
W = motion.W


def _head(text, here, n):
    els = [{'type': 'Rectangle', 'x': 0, 'y': 0, 'width': W, 'height': 44, 'fill_color': motion.BLUE, 'frame_color': motion.BLUE, 'text': text, 'text_color': '#FFFFFF', 'font_size': 18, 'bold': True}]
    x = 10
    for name, t, w in [('Visu_ServoMain', '总览', 110), *((f'Visu_Servo{i}', f'轴 {i}', 84) for i in range(1, n + 1)), ('Visu_ServoPdo', '过程数据 PDO', 130), ('Visu_ServoSdo', 'SDO 读写', 120)]:
        els.append({'type': 'Button', 'x': x, 'y': 52, 'width': w, 'height': 32, 'text': t, **({'button_color': '#BFD4EE'} if name == here else {'actions': [{'action': 'open_visu', 'visu': name}]})})
        x += w + 6
    els.append({'type': 'Button', 'x': W - 170, 'y': 52, 'width': 160, 'height': 32, 'text': '全部停止并断使能', 'font_size': 11, 'button_color': '#F2B8B5', 'tap_variable': 'GVL_Drive.bStopAll'})
    return els


def _cell(x, y, w, text, **k):
    return {'type': 'Rectangle', 'x': x, 'y': y, 'width': w, 'height': 30, 'text': text, 'font_size': 11, 'frame_color': '#C5CCD6', 'fill_color': '#FFFFFF', **k}


def _button(x, y, w, text, var, hold=False, h=34):
    return {'type': 'Button', 'x': x, 'y': y, 'width': w, 'height': h, 'text': text, 'font_size': 11, 'color_variable': var, 'button_alarm_color': '#7FC97F', ('toggle_variable' if hold else 'tap_variable'): var}


def _main(axes):
    n, els = len(axes), _head('CiA402 伺服总览', 'Visu_ServoMain', len(axes))
    cols = [(150, '轴', None, None), (170, '状态', 'stState{}.sState', '%s'), (130, '模式', 'stState{}.sMode', '%s'), (120, '位置', 'stState{}.fActPos', '%.3f'), (120, '速度', 'stState{}.fActVelo', '%.2f'), (90, '转矩 %', 'stState{}.fActTorque', '%.1f'), (330, '切断原因', 'stState{}.sTrip', '%s')]
    x = 10
    for w, t, _, _ in cols:
        els.append(_cell(x, 100, w, t, fill_color='#DCE5F1', bold=True))
        x += w
    els += [_cell(x + dx, 100, 50, t, fill_color='#DCE5F1', bold=True) for dx, t in ((0, '使能'), (50, '故障'), (100, '实机'))]
    for i, a in enumerate(axes, 1):
        y, x = 100 + 34 * i, 10
        for w, _, v, f in cols:
            els.append(_cell(x, y, w, f'{i}  {a["name"]}' if v is None else f, **({} if v is None else {'text_variable': 'GVL_Drive.' + v.format(i), 'fill_color': motion.OUTPUT})))
            x += w
        els += [{'type': 'Lamp', 'x': x + dx + 14, 'y': y + 4, 'width': 22, 'height': 22, 'variable': f'GVL_Drive.{v}', 'style': col} for dx, v, col in ((0, f'stState{i}.bOperational', 'Green'), (50, f'stState{i}.bTrip', 'Red'), (100, f'stSetup{i}.bReal', 'Blue'))]
    y = 100 + 34 * (n + 1) + 20
    els += [_button(10, y, 180, '全部轴复位', 'GVL_Drive.bResetAll')]
    els += motion._shown(210, y + 6, '任务周期 ms', 'GVL_Drive.fCycleMs', 'LREAL', 100, 100)
    els.append({'type': 'Label', 'x': 10, 'y': y + 48, 'width': 1240, 'height': 24, 'text': '画面上的停止是软件停止，不能代替急停和 STO。“实机”灯亮表示这根轴正在控制真实电机。', 'h_align': 'LEFT', 'font_size': 11})
    return 'Visu_ServoMain', els, None


def _axis(i, a, n):
    g, els = 'GVL_Drive.', _head(f'轴 {i}：{a["name"]}　CSP / CSV / CST', f'Visu_Servo{i}', n)
    els.append({'type': 'GroupBox', 'x': 8, 'y': 94, 'width': 400, 'height': 330, 'text': '指令'})
    for k, (m, _, t) in enumerate(_fields('ST_ServoCommand')):
        els.append(_button(20 + (k % 2) * 192, 120 + (k // 2) * 40, 184, re.split('（', t)[0], f'{g}stCmd{i}.{m}', m in ('bEnable', 'bRunVelo', 'bRunTorque')))
    els.append({'type': 'GroupBox', 'x': 8, 'y': 434, 'width': 400, 'height': 330, 'text': '仿真电机 / 实际驱动器'})
    els += [_button(20, 462, 184, '使用仿真电机', f'{g}stSetup{i}.bSimulation', True), _button(212, 462, 184, '触发仿真故障', f'{g}stSetup{i}.bSimFault'), _button(20, 540, 376, '标度和限值已按手册核对', f'{g}stSetup{i}.bScaleChecked', True)]
    els += motion._entry(20, 506, '仿真负载 %', f'{g}stSetup{i}.fSimLoad', 'LREAL', 180, 110)
    els += motion._lamp(20, 588, '驱动器在 OP，数据有效', f'{g}stSetup{i}.bBusOk', 'Green', 190) + motion._lamp(212, 588, '正在控制实际驱动器', f'{g}stSetup{i}.bReal', 'Blue', 190)
    els += motion._shown(20, 622, '不能使能的原因', f'{g}stSetup{i}.sHint', 'STRING', 100, 270)
    els.append({'type': 'Label', 'x': 20, 'y': 656, 'width': 376, 'height': 24, 'text': '关掉仿真前先让关节处于安全状态，第一次用低速点动。', 'h_align': 'LEFT', 'font_size': 11})
    els.append({'type': 'GroupBox', 'x': 418, 'y': 94, 'width': 430, 'height': 680, 'text': '参数'})
    for k, (m, t, w) in enumerate(_fields('ST_ServoPar')):
        els += motion._entry(430, 120 + k * 31, {'fCountsPerUnit': '每度脉冲数（按手册）', 'fVeloScale': '驱动器速度单位倍数（按手册）'}.get(m, w), f'{g}stPar{i}.{m}', t, 280, 120)
    els.append({'type': 'GroupBox', 'x': 858, 'y': 94, 'width': 414, 'height': 680, 'text': '状态'})
    rows = _fields('ST_ServoState')
    for k, (m, t, w) in enumerate([r for r in rows if r[1] != 'BOOL']):
        els += motion._shown(870, 120 + k * 31, w, f'{g}stState{i}.{m}', t, 170, 210)
    y = 120 + sum(r[1] != 'BOOL' for r in rows) * 31 + 10
    for k, (m, t, w) in enumerate([r for r in rows if r[1] == 'BOOL']):
        els += motion._lamp(870 + (k % 2) * 200, y + (k // 2) * 28, {'bLimited': '限制起作用', 'bTrip': 'PLC 已切断', 'bModeOk': '模式已确认'}.get(m, w), f'{g}stState{i}.{m}', 'Red' if m in motion.RED else 'Green', 196)
    return f'Visu_Servo{i}', els, None


def _pdo_page(axes):
    n = len(axes)
    els, w = _head('驱动器过程数据（PDO 原始值）', 'Visu_ServoPdo', n), min(150, 960 // n)
    els += [_cell(10, 100, 90, '对象', fill_color='#DCE5F1'), _cell(100, 100, 190, '含义', fill_color='#DCE5F1')] + [_cell(290 + k * w, 100, w, f'轴 {k + 1}', fill_color='#DCE5F1') for k in range(n)]
    rows = [(f'0x{o:04X}', drv.esi.DRIVE[o][0] + ('　PLC→驱动器' if s == 'output' else ''), v, '%04X' if o in (0x6040, 0x6041, 0x603F) else '%d') for v, (o, _, s) in VARS.items()] + [('WcState', '数据无效时为 1', 'bWcState', '%d'), ('State', '从站状态，8 为 OP', 'nEcState', '%d'), ('AdsAddr', '从站地址', 'nPort', '%d')]
    for r, (o, t, v, f) in enumerate(rows, 1):
        els += [_cell(10, 100 + r * 34, 90, o), _cell(100, 100 + r * 34, 190, t, h_align='LEFT')] + [_cell(290 + k * w, 100 + r * 34, w, f, text_variable=f'GVL_Pdo.{v}{k + 1}', fill_color=motion.OUTPUT) for k in range(n)]
    y = 100 + (len(rows) + 1) * 34 + 10
    els.append({'type': 'Label', 'x': 10, 'y': y, 'width': 1240, 'height': 24, 'text': '这里是实际驱动器的数据，用仿真电机的轴控制字和目标值保持 0。状态字、控制字、错误码按十六进制显示。', 'h_align': 'LEFT', 'font_size': 11})
    return 'Visu_ServoPdo', els, None


def _sdo_page(axes):
    n, p, s = len(axes), 'GVL_Drive.stSdoCmd.', 'GVL_Drive.stSdoState.'
    els = _head('SDO 读写', 'Visu_ServoSdo', n)
    els.append({'type': 'GroupBox', 'x': 8, 'y': 94, 'width': 560, 'height': 470, 'text': '单个对象'})
    els += motion._entry(20, 124, f'轴号 1～{n}', p + 'nAxis', 'INT', 200, 140)
    els += [{'type': 'Label', 'x': 20, 'y': 158, 'width': 200, 'height': 24, 'text': '索引（十六进制，如 6041）', 'h_align': 'LEFT', 'font_size': 11},
            {'type': 'TextField', 'x': 224, 'y': 157, 'width': 140, 'height': 26, 'text': '%s', 'text_variable': p + 'sIndex', 'fill_color': motion.INPUT, 'font_size': 11, 'actions': [{'action': 'write', 'input': 'Keypad', 'title': '索引（十六进制）'}]}]
    els += motion._entry(20, 192, '子索引', p + 'nSubIndex', 'INT', 200, 140) + motion._entry(20, 226, '字节数：1、2 或 4', p + 'nSize', 'INT', 200, 140) + motion._entry(20, 260, '按有符号数显示', p + 'bSigned', 'BOOL', 200, 140)
    els += [_button(20, 300, 344, '读取', p + 'bRead')] + motion._entry(20, 350, '要写入的值（十进制）', p + 'nWriteValue', 'DINT', 200, 140)
    els += [_button(20, 386, 166, '允许写入', p + 'bUnlock', True), _button(198, 386, 166, '写入', p + 'bWrite')]
    els += motion._shown(20, 436, '读到的值', s + 'nValue', 'DINT', 80, 130) + motion._shown(250, 436, '十六进制', s + 'sValue', 'STRING', 70, 130)
    els += motion._shown(20, 470, '结果', s + 'sResult', 'STRING', 80, 440) + motion._shown(20, 504, '错误号', s + 'nErrorId', 'UDINT', 80, 130)
    for k, (m, t, col) in enumerate((('bBusy', '执行中', 'Yellow'), ('bDone', '完成', 'Green'), ('bError', '错误', 'Red'))):
        els += motion._lamp(250 + k * 100, 504, t, s + m, col, 96)
    for k, t in enumerate(('写入只在该轴断开使能时有效，每次写入前都要重新打开“允许写入”。', '过程数据对象、保护限值、调节器增益、保存参数和固件对象不能从画面写。', '写入只改驱动器里的当前值，是否掉电保存由授权人员按手册处理。')):
        els.append({'type': 'Label', 'x': 14, 'y': 576 + k * 26, 'width': 560, 'height': 24, 'text': t, 'h_align': 'LEFT', 'font_size': 11})
    els.append({'type': 'GroupBox', 'x': 580, 'y': 94, 'width': 692, 'height': 510, 'text': '常用对象'})
    names = ('厂商号', '产品号', '版本号', '错误寄存器', '故障码', '状态字', '当前模式', '支持的模式', '实际位置', '实际转矩 0.1%', '编码器分辨率：计数', '编码器分辨率：圈数')
    index = ('1018:01', '1018:02', '1018:03', '1001:00', '603F:00', '6041:00', '6061:00', '6502:00', '6064:00', '6077:00', '608F:01', '608F:02')
    els.append(_button(592, 120, 180, '读取常用对象', p + 'bReadList'))
    x0 = ((592, 90, '对象'), (682, 200, '含义'), (882, 130, '值'), (1012, 130, '十六进制'), (1142, 110, '结果'))
    els += [_cell(x, 164, w, t, fill_color='#DCE5F1') for x, w, t in x0]
    for k in range(12):
        y = 194 + k * 32
        els += [_cell(592, y, 90, index[k]), _cell(682, y, 200, names[k], h_align='LEFT')]
        els += [_cell(x, y, w, f, text_variable=f'{s}aList[{k + 1}].{v}', fill_color=motion.OUTPUT) for (x, w, _), v, f in zip(x0[2:], ('nValue', 'sValue', 'sResult'), ('%d', '%s', '%s'))]
    return 'Visu_ServoSdo', els, None


def page_specs(axes):
    return [_main(axes), *(_axis(i, a, len(axes)) for i, a in enumerate(axes, 1)), _pdo_page(axes), _sdo_page(axes)]


# ------------------------------------------------------------------ offline test and charts
def tests(n):
    s = lambda set_=None, cycles=1, expect=None, **k: dict({'set': set_ or {}, 'cycles': cycles, 'expect': expect or {}}, **k)
    x, st, p, u, d, r = 'GVL_Drive.stCmd1.', 'GVL_Drive.stState1.', 'GVL_Drive.stPar1.', 'GVL_Drive.stSetup1.', 'GVL_Drive.stSdoCmd.', 'GVL_Drive.stSdoState.'
    unit = {p + 'fCountsPerUnit': 364.088888888889, p + 'fVelocity': 360.0, p + 'fMaxVelo': 1000.0, p + 'fTargetVelo': 180.0, p + 'fTorqueVeloLimit': 400.0, p + 'fJogVelocity': 60.0, p + 'fSoftMin': -7200.0, p + 'fSoftMax': 7200.0}
    on = s({**unit, x + 'bEnable': True}, 80, {st + 'bOperational': True, st + 'bModeOk': True})
    cases = [
        {'id': '01', 'title': 'CSP 绝对定位', 'steps': [on, s({x + 'bMoveAbs': True, p + 'fPosition': 45.0}, 500, {st + 'fActPos': 45.0, st + 'bInPosition': True}, tolerance=0.05)]},
        {'id': '02', 'title': 'CSV 速度运行', 'steps': [on, s({x + 'bModeCsv': True}, 60, {st + 'sMode': 'CSV velocity', st + 'bModeOk': True}), s({x + 'bModeCsv': False, x + 'bRunVelo': True}, 400, {st + 'fActVelo': 180.0}, tolerance=2.0)]},
        {'id': '03', 'title': 'CST 转矩输出，停止时转到 CSV 减速', 'steps': [on, s({x + 'bModeCst': True}, 60, {st + 'sMode': 'CST torque', st + 'bModeOk': True}), s({x + 'bModeCst': False, x + 'bRunTorque': True}, 300, {st + 'fActTorque': 3.0}, tolerance=0.2),
                                                                  s({x + 'bHalt': True}, 500, {st + 'sMode': 'CSV velocity', st + 'fActVelo': 0.0}, tolerance=1.0)]},
        {'id': '04', 'title': '驱动器故障时切断使能，复位后不会自己启动', 'steps': [on, s({u + 'bSimFault': True}, 5, {st + 'bFault': True, st + 'bTrip': True, x + 'bEnable': False}), s({u + 'bSimFault': False, x + 'bReset': True}, 200, {st + 'bFault': False, st + 'bTrip': False, st + 'bOperational': False})]},
        {'id': '05', 'title': '全部停止：减速后断开使能', 'steps': [on, s({x + 'bModeCsv': True}, 60), s({x + 'bModeCsv': False, x + 'bRunVelo': True}, 200), s({'GVL_Drive.bStopAll': True}, 400, {st + 'bOperational': False, st + 'fActVelo': 0.0, st + 'bTrip': False}, tolerance=1.0)]},
        {'id': '06', 'title': '实际驱动器没有进入 OP，或标度没有确认：不能使能，控制字为 0', 'steps': [s({u + 'bSimulation': False}, 3, {u + 'bReal': True, u + 'bBusOk': False}), s({x + 'bEnable': True}, 5, {x + 'bEnable': False, 'GVL_Pdo.nControlWord1': 0, u + 'sHint': 'Drive is not in OP or the data is invalid'})]},
        {'id': '07', 'title': '实际驱动器：状态字逐步变化时，控制字按 CiA402 顺序给出 6、7、15', 'steps': [
            s({**unit, u + 'bSimulation': False, u + 'bScaleChecked': True, 'GVL_Pdo.nEcState1': 8, 'GVL_Pdo.nStatusWord1': 0x250, 'GVL_Pdo.nModeDisplay1': 8, 'GVL_Pdo.nActPosition1': 1000}, 3, {u + 'bBusOk': True, 'GVL_Pdo.nControlWord1': 0, 'GVL_Pdo.nMode1': 8}),
            s({x + 'bEnable': True}, 2, {'GVL_Pdo.nControlWord1': 6}), s({'GVL_Pdo.nStatusWord1': 0x231}, 2, {'GVL_Pdo.nControlWord1': 7}), s({'GVL_Pdo.nStatusWord1': 0x233}, 2, {'GVL_Pdo.nControlWord1': 15}),
            s({'GVL_Pdo.nStatusWord1': 0x237}, 3, {st + 'bOperational': True, 'GVL_Pdo.nTargetPos1': 1000}), s({'GVL_Pdo.bWcState1': True}, 3, {st + 'bTrip': True, st + 'sTrip': 'Fieldbus data invalid', x + 'bEnable': False})]},
        {'id': '08', 'title': 'SDO 读取：索引按十六进制输入', 'steps': [s({d + 'sIndex': '1018', d + 'nSubIndex': 2, d + 'nSize': 4, d + 'bRead': True}, 5, {r + 'bDone': True, r + 'nValue': 0x402, r + 'sValue': '0x00000402'}),
                                                               s({d + 'bRead': False}, 2), s({d + 'sIndex': '2FFF', d + 'bRead': True}, 5, {r + 'bError': True, r + 'nErrorId': 0x06020000}), s({d + 'bRead': False}, 2), s({d + 'sIndex': '60G1', d + 'bRead': True}, 5, {r + 'bError': True, r + 'bBusy': False})]},
        {'id': '09', 'title': 'SDO 写入：没有解锁、使能中、受保护的对象都拒绝；解锁后写入并读回', 'steps': [
            s({d + 'sIndex': '6083', d + 'nSubIndex': 0, d + 'nSize': 4, d + 'nWriteValue': 1500, d + 'bWrite': True}, 5, {r + 'bError': True, r + 'sResult': 'Writing is locked, switch it on first'}), s({d + 'bWrite': False}, 2),
            s({d + 'bUnlock': True, d + 'bWrite': True}, 5, {r + 'bDone': True, d + 'bUnlock': False}), s({d + 'bWrite': False}, 2), s({d + 'bRead': True}, 5, {r + 'nValue': 1500}), s({d + 'bRead': False}, 2),
            s({d + 'sIndex': '6072', d + 'bUnlock': True, d + 'bWrite': True}, 5, {r + 'bError': True, r + 'sResult': 'Protected object: limits, gains, store or firmware'}), s({d + 'bWrite': False}, 2),
            s({**unit, x + 'bEnable': True}, 80, {st + 'bOperational': True}), s({d + 'sIndex': '6083', d + 'bUnlock': True, d + 'bWrite': True}, 5, {r + 'bError': True, r + 'sResult': 'Axis is enabled, writing is not allowed'})]},
        {'id': '10', 'title': 'SDO 常用对象表读完 12 行', 'steps': [s({d + 'bReadList': True}, 60, {r + 'bDone': True, r + 'bBusy': False, r + 'aList[1].nValue': 0x999, r + 'aList[12].sResult': 'OK', r + 'aList[8].sValue': '0x000003A0'})]}]
    if n > 1:
        y, z = f'GVL_Drive.stCmd{n}.', f'GVL_Drive.stState{n}.'
        cases.append({'id': '11', 'title': f'轴 {n} 单独运动时轴 1 不动', 'steps': [s({f'GVL_Drive.stPar{n}.fCountsPerUnit': 364.088888888889, f'GVL_Drive.stPar{n}.fMaxVelo': 1000.0, f'GVL_Drive.stPar{n}.fVelocity': 360.0, f'GVL_Drive.stPar{n}.fSoftMin': -7200.0, f'GVL_Drive.stPar{n}.fSoftMax': 7200.0, y + 'bEnable': True}, 80, {z + 'bOperational': True}),
                                                                             s({y + 'bMoveRel': True, f'GVL_Drive.stPar{n}.fDistance': 20.0}, 400, {z + 'fActPos': 20.0, st + 'fActPos': 0.0, st + 'bOperational': False}, tolerance=0.05)]})
    return {'program': 'PRG_ServoAxes', 'cycle_ms': 1, 'cases': cases}


def charts(axes):
    out = []
    for i, a in enumerate(axes, 1):
        g = f'GVL_Drive.stState{i}'
        pair = lambda t, x, y: {'name': f'轴 {i} {t}', 'signals': [{'symbol': f'{g}.{x}', 'name': t + '指令'}, {'symbol': f'{g}.{y}', 'name': t + '反馈'}]}
        out.append((f'Scope_Servo{i}', [pair('位置', 'fSetPos', 'fActPos'), {'name': f'轴 {i} 跟随误差', 'signals': [{'symbol': g + '.fPosDiff', 'name': '跟随误差'}]}, pair('速度', 'fSetVelo', 'fActVelo'), pair('转矩', 'fSetTorque', 'fActTorque')]))
    return out


# ------------------------------------------------------------------ writing the program
def write(pp, axes, overwrite=False, dry=False):
    """Program, pages, charts and tests in the PLC project. Everything is checked before the first file is written."""
    objs, specs, scope = objects(axes), page_specs(axes), charts(axes)
    model, _, _ = autofix.load(pp)
    ws = '/'.join(pp.split('/')[:2])
    test, kinds = f'{ws}/tests/servo402.json', fs.TYPES | {'.json'}
    names = workspace._project_names(pp)[1]
    have = {n for n in objs if n.upper() in names}
    # blocks of the motion template are the same text: they are used as they are
    same = {n for n in have if n in SHARED and _same(model, n, objs[n])}
    clash = sorted(have - same) + [s[0] for s in specs if s[0].upper() in names]
    if clash and not overwrite:
        if dry:
            return {'dry_run': True, 'existing': clash, 'next': '这些已经存在；确认是以前由本工具生成的再用 overwrite=true'}
        raise c.ToolError('OBJECT_EXISTS', '已经存在：' + '、'.join(clash[:20]), '确认是以前由本工具生成的，再用 overwrite=true')
    main = next((u for u in model.units.values() if u.obj.upper() == 'MAIN' and not u.member and u.lang == 'ST'), None)
    called = any(re.search(r'(?i)\bPRG_Servo\s*\(', lint.st.clean(u.impl_text)) for u in model.units.values() if u.obj.upper() != 'PRG_SERVO')
    before = {autofix.key(d) for d in model.compile()}
    libs = [n for n in ('Tc2_Standard', 'Tc2_System', 'Tc2_EtherCAT') if n.upper() not in model.libs]
    model.libs |= {n.upper() for n in libs}
    for n, (kind, _, dec, impl) in objs.items():
        if n not in same:
            model.add(workspace.make(kind, n, declaration=dec, **({'implementation': impl} if impl else {}))[2], n)
    if main is not None and not called:
        main.impl_text = main.impl_text.rstrip() + '\n\nPRG_Servo();\n'
        main.reset()
    bad = [d for d in model.compile() if autofix.key(d) not in before]
    if bad:
        raise c.ToolError('CHECK_FAILED', f'放进这个工程后有 {len(bad)} 处错误，没有写文件', '多半是工程里已有同名但不同的类型；看 problems', problems=[f'{d["object"]}:{d["line"]} {d["message"]}' for d in bad[:20]])
    out = {'objects': len(objs) - len(same), 'visus': [s[0] for s in specs], 'scope': [n for n, _ in scope], 'tests': test, 'libraries_added': libs}
    if dry:
        return dict(out, dry_run=True)
    for n in libs:
        workspace.library(pp, 'add', n)
    for n, (kind, folder, dec, impl) in objs.items():
        if n not in same:
            workspace.write_object(pp, kind, n, folder=folder.replace('/', '\\'), overwrite=overwrite, declaration=dec, **({'implementation': impl} if impl else {}))
    if main is not None and not called:
        workspace.update_code(str(main.file), implementation=main.impl_text)
    elif not called:
        out['note'] = '没有找到 ST 程序 MAIN：请在 1 ms 任务的程序里加一行 PRG_Servo();'
    for n, els, iface in specs:
        pages.visu_write(pp, n, els, interface=iface, folder='VISUs\\Servo', overwrite=overwrite)
    mine = {s[0] for s in specs}
    wrong = [f'{i.get("visu")}：{i["message"]}' for i in pages.visu_check(pp)['issues'] if i.get('visu') in mine and i['level'] != 'info']
    if wrong:
        raise c.ToolError('CHECK_FAILED', '画面有问题', problems=wrong[:20])
    if not (pages._manager(pages.Ctx(pp)) or {}).get('start_visu'):
        pages.visu_manager(pp, start_visu='Visu_ServoMain')
    for n, ch in scope:
        system.scope_create(pp, n, ch, overwrite=True)
    path = fs.resolve(test, must_exist=False, kinds=kinds)[1]
    fs.save(test, json.dumps(tests(len(axes)), ensure_ascii=False, indent=1) + '\n', {'encoding': 'utf-8', 'bom': False, 'newline': '\n'}, create=not path.exists(), kinds=kinds)
    workspace.touched()
    return out


def _same(model, name, obj):
    u = model.units.get((name.upper(), ''))
    flat = lambda t: re.sub(r'\s+', ' ', t or '').strip()
    return bool(u) and flat(u.decl_text) == flat(obj[2]) and flat(u.impl_text) == flat(obj[3])


# ------------------------------------------------------------------ drives and links
def _channels(boxes, axes):
    """One row for each axis: [{name, drive, channel, box, …}]. Without a list every channel on the bus becomes an axis."""
    every = [(b, ch) for b in boxes for ch in range(b['channels'])]
    if not axes:
        axes = [{} for _ in every]
    rows, used = [], set()
    for i, a in enumerate(axes, 1):
        if a.get('drive'):
            hit = [b for b in boxes if a['drive'].lower() in (b['name'].lower(), b['path'].lower())]
            if len(hit) != 1:
                raise c.ToolError('AMBIGUOUS' if hit else 'OBJECT_NOT_FOUND', ('不止一个驱动器叫 ' if hit else '没有这个 CiA402 驱动器：') + a['drive'], '现有：' + ('、'.join(b['path'] for b in boxes) or '没有'))
            box, ch = hit[0], a.get('channel') or 0
            if ch >= box['channels']:
                raise c.ToolError('INVALID_ARGS', f'{box["name"]} 只有 {box["channels"]} 个通道')
        else:
            free = [(b, ch) for b, ch in every if (b['path'], ch) not in used and not any((x.get('drive') or '').lower() in (b['name'].lower(), b['path'].lower()) and (x.get('channel') or 0) == ch for x in axes)]
            if not free:
                raise c.ToolError('INVALID_ARGS', f'axes 写了 {len(axes)} 根轴，驱动器一共只有 {len(every)} 个通道')
            box, ch = free[0]
        if (box['path'], ch) in used:
            raise c.ToolError('INVALID_ARGS', f'{box["name"]} 的通道 {ch} 用了两次')
        used.add((box['path'], ch))
        rows.append({**a, 'name': a.get('name') or box['name'] + (f' 通道{ch}' if box['channels'] > 1 else ''), 'drive': box['path'], 'channel': ch, 'box': box})
    if len(rows) > 8:
        raise c.ToolError('INVALID_ARGS', f'有 {len(rows)} 个驱动器通道，一次最多 8 根轴', '用 axes 列出要控制的驱动器')
    return rows


def _entries(row, modes):
    """Type and path of the PDO entry behind each variable, from the saved project."""
    have, types, far = drv._objects(row['box'].get('pdos')), {}, {}
    for v, (o, t, side) in VARS.items():
        hit = [(p, e) for p, e in have.get(o + row['channel'] * drv.STEP, ()) if e['index'].endswith(':00')]
        if not hit:
            continue
        p, e = hit[0]
        typ = (e['type'] or '').upper()
        if SIZE.get(typ) != SIZE[t]:
            raise c.ToolError('TYPE_MISMATCH', f'{row["name"]} 的 0x{o:04X} 是 {e["type"]}，应为 {SIZE[t]} 位', '核对设备描述；这个对象不能直接用 CiA402 程序')
        types[v], far[v] = typ, f'{row["drive"]}^{p["name"]}^{e["name"].replace("__", "^")}'
    miss = [i for i in pdo.needed(modes) if next(v for v, x in VARS.items() if x[0] == i) not in types]
    if miss:
        raise c.ToolError('PDO_MISSING', f'{row["name"]} 的过程数据里没有 ' + '、'.join(pdo.title(i) for i in sorted(miss)), '先用 pdo_setup')
    return types, far


def _rivals(rows):
    """A drive must not be commanded by NC and by the PLC at the same time."""
    taken = [q for q in links.parse(mapping.current()) if any(re.match(r'(?i)TINC\^', x) for x in q)]
    for r in rows:
        nc = [q for q in taken if any(x.lower().startswith(r['drive'].lower() + '^') for x in q)]
        if nc:
            raise c.ToolError('IN_USE', f'{r["name"]} 已经接在 NC 轴上，PLC 不能再直接写它，没有改动', '两种控制方式只能选一种：先取消 NC 轴的链接，或继续用 NC 轴（motion_project、io_bind）', links=[{'a': a, 'b': b} for a, b in nc[:6]])


def link(plc_name, rows):
    """All process data of the axes, linked and read back. What only the diagnosis needs may be missing; the state of the bus may not."""
    ask = {r['drive']: mapping.exists([f'{r["drive"]}^{p}' for _, p, _ in BUS.values()]) for r in rows}
    pairs, optional, missing = [], set(), []
    for i, r in enumerate(rows, 1):
        pairs += [(f'GVL_Pdo.{v}{i}', VARS[v][2], far) for v, far in r['far'].items()]
        for v, (_, p, about) in BUS.items():
            at = f'{r["drive"]}^{p}'
            if ask[r['drive']][at]:
                pairs.append((f'GVL_Pdo.{v}{i}', 'input', at))
                if v in ('aNetId', 'nPort'):
                    optional.add(f'GVL_Pdo.{v}{i}')
            elif v in ('aNetId', 'nPort'):
                missing.append(f'{r["name"]} 没有 {p}：SDO 页对这根轴不可用。在驱动器 EtherCAT → Advanced Settings → InfoData 中勾选 AdsAddr 后再调用一次')
            else:
                raise c.ToolError('OBJECT_NOT_FOUND', f'{r["name"]} 下没有 {p}，不能判断数据是否有效，没有链接', '在 XAE 中展开这个驱动器核对')
    good, bad = ioscan.link_all(plc_name, pairs)
    hard = [b for b in bad if b['variable'] not in optional]
    if hard:
        raise c.ToolError('NOT_LINKED', f'{len(hard)} 个变量没有接上：' + '；'.join(f'{b["variable"]}：{b["problem"]}' for b in hard[:4]), '看 failed；改正后再调用一次，已经接好的会沿用', failed=hard, linked=len(good))
    return {'linked': len(good), 'axes': [{'axis': i, 'name': r['name'], 'drive': r['drive'], 'channel': r['channel'], 'variables': f'GVL_Pdo.*{i}'} for i, r in enumerate(rows, 1)], **({'missing': missing + [f'{b["variable"]}：{b["problem"]}' for b in bad]} if missing or bad else {})}


# ------------------------------------------------------------------ everything in one call
def _task(pp, cycle, look=False):
    view = plc.plc_task_file(pp)['tasks']
    hit = view if len(view) == 1 else [t for t in view if any(x.upper().split('.')[-1] == 'MAIN' for x in t['calls'])]
    if len(hit) != 1:
        raise c.ToolError('AMBIGUOUS', '不能确定 MAIN 在哪个任务里，没有改周期', '用 tc_task_set 设置')
    if look:
        return
    if hit[0]['cycle_ms'] != cycle or motion.tasksync.problems(pp, hit):
        plc.plc_task_file(pp, task=hit[0]['task'], cycle_ms=cycle)
    off = motion.tasksync.problems(pp, plc.plc_task_file(pp)['tasks'])
    if off:
        raise c.ToolError('NOT_APPLIED', 'PLC 任务和系统任务的周期或优先级不一致，编译会被拒绝', '用 plc_task_file 给出 cycle_ms 和 priority', differences=off)
    return {'task': hit[0]['task'], 'cycle_ms': cycle, 'before_ms': hit[0]['cycle_ms']}


@c.tool('servo_project', '一次做完 CiA402 伺服工程，PLC 直接控制驱动器（不经 NC）：新建工程（或用已有工程）→ PLC 任务 1 ms → 扫描硬件 IO → 检查每台驱动器的 PDO 是否够 CSP/CSV/CST，不够自动补 → 生成 402 状态机、CSP/CSV/CST、SDO 读写程序和全部画面 → 离线测试 → 编译 → 把 PDO 链接到 PLC 变量并读回。'
        '没有硬件时用 scan=false 加 simulate=轴数，先用仿真电机跑通。任何一步不通过就停下说明；改正后再调用会接着做。不激活、不使能。用 job(action="submit", tool="servo_project") 提交。',
        params={'name': c.S('新工程名（英文、数字、下划线）；和 project 二选一', 40, pattern=r'[A-Za-z][A-Za-z0-9_]*'), 'project': c.S('已有工程的 .sln，以 workspace/ 开头；可以是 project_attach 接入的现有工程'),
                'scan': c.B('扫描硬件。默认：工程里还没有驱动器时扫描。需要 Config 模式和 CONTROL 启动，在 TwinCAT 电脑上点一次“是”'), 'index': c.I('有几个 EtherCAT 网口时选第几个', 0, 100), 'to_config': c.B('不在 Config 时切换到 Config（会停止 PLC 和 NC，另外弹窗确认），默认 false'),
                'simulate': c.I('不接硬件，生成几根仿真轴', 1, 8), 'axes': c.A(AXIS, '轴名、对应的驱动器和电机数据；默认总线上每个 CiA402 通道一根轴', 8), 'modes': c.A(c.S('模式', enum=pdo.MODES), '需要的模式，默认三种都要', 3),
                'cycle_ms': {'type': 'number', 'minimum': 0.05, 'maximum': 100, 'description': 'PLC 任务周期（ms），默认 1'}, 'esi': c.S('驱动器的 ESI 文件，只在需要往 PDO 增加对象时用；不给就在本机查找'), 'overwrite': c.B('重新生成并覆盖以前生成的程序和画面，默认 false')}, group='automation', readonly=False)
def servo_project(name=None, project=None, scan=None, index=None, to_config=False, simulate=None, axes=None, modes=None, cycle_ms=1, esi=None, overwrite=False):
    """Steps that are done are kept, so a crash of XAE in the middle costs one restart and not the whole work."""
    more = dict(index=index, to_config=to_config, axes=axes, modes=modes, cycle_ms=cycle_ms, esi=esi)
    try:
        return _servo_project(name, project, scan=scan, simulate=simulate, overwrite=overwrite, **more)
    except c.ToolError as e:
        done = {s['step'] for s in e.extra.get('steps') or [] if s.get('ok')}
        # The bus is not scanned a second time by itself: that needs the person at this PC. What was found is in the project.
        if e.code != 'XAE_DIED' or not e.extra.get('project') or e.extra.get('failed_step') == '扫描硬件 IO' or not automation.restart_after_crash():
            raise
        first = {'step': e.extra.get('failed_step'), **automation._crash_of(e)}
        sln = e.extra['project']
    c.log(f'XAE 在“{first["step"]}”崩溃，已重开，接着做 {sln}')
    r = _servo_project(None, sln, scan=False if '扫描硬件 IO' in done else scan, simulate=simulate, overwrite=overwrite and '写入 402 程序、SDO 和画面' not in done, **more)
    r['resumed_after_crash'] = first
    return r


def _servo_project(name, project, scan, index, to_config, simulate, axes, modes, cycle_ms, esi, overwrite):
    if bool(name) == bool(project):
        raise c.ToolError('INVALID_ARGS', 'name 和 project 给一个', '新工程给 name，已有工程给 project')
    if project and not project.lower().endswith('.sln'):
        raise c.ToolError('INVALID_ARGS', 'project 要给 .sln')
    if simulate and scan:
        raise c.ToolError('INVALID_ARGS', 'simulate 和 scan=true 只能给一个')
    if simulate and any(a.get('drive') for a in axes or ()):
        raise c.ToolError('INVALID_ARGS', '仿真轴不能指定 drive')
    for a in axes or ():
        if a.get('motor') is not None:
            wrong = c.validate(c.O(drv.MOTOR, ()), a['motor'], 'motor')
            if wrong:
                raise c.ToolError('INVALID_ARGS', wrong)
            drv.calc(a['motor'])
    modes = pdo.normal(modes or pdo.MODES)
    if name and not simulate and scan is not False and offline.enabled() and not offline.run_session():
        offline.refuse('扫描硬件 IO（还没有新建工程）', offline.HOW + '。只想先生成程序和画面：加 simulate=轴数，之后在同一个工程上再调用一次就会扫描并接上')
    if project:
        workspace.need_ws(project)
        fs.resolve(project)
    step, t0 = motion._Steps(), time.monotonic()
    sln = step('新建工程', lambda: {'solution': eng.new_project(name)['solution_rel']})['solution'] if name else project
    step.context['project'] = sln
    pp = find_plcproj(sln)
    workspace.need_ws(pp)
    _task(pp, cycle_ms, look=True)                       # written further down, together with the program: XAE then loads the files once
    rows = []

    def load():
        automation.ensure_started(want=str(fs.resolve(sln)[1]), explicit=True)
        return {'load_mode': automation.ensure_open(sln)['load_mode']}

    if not simulate:
        step('在 XAE 中加载', load)
        found = pdo.drives()
        if scan or scan is None and not found:
            def scanning():
                r = ioscan.io_scan('all', index=index, to_config=to_config)
                return {'device': r['device'], 'boxes': r['box_count'], 'drives': [d['drive'] for d in r['drives']], **{k: r[k] for k in ('no_description', 'problem') if k in r}}
            step('扫描硬件 IO', scanning)
            found = pdo.drives()
        if not found:
            raise c.ToolError('NO_DRIVES', '没有 CiA402（CoE）驱动器，程序还没有生成', '看扫描结果：没有设备描述（ESI）的驱动器认不出来；倍福 AX5000 和伺服端子走 NC 轴（motion_project、io_bind）。先看程序和画面用 simulate=轴数', project=sln, steps=step.rows)
        rows = _channels(found, axes)
        _rivals(rows)

        def process_data():
            done, bad, _ = pdo.ensure(modes, {r['drive'] for r in rows}, esi)
            if bad:
                raise c.ToolError('PDO_MISSING', '；'.join(f'{r["drive"].split("^")[-1]}：{r["problem"]}' for r in bad[:4]) + '。没有改动 PDO', '驱动器支持几种模式就用几种，例如 modes=["CSP","CSV"]；或向厂家要支持该模式的固件和 ESI', drives=bad)
            if len(modes) == 1:
                for r in rows:
                    on = drv._objects(r['box'].get('pdos'))
                    if 0x6060 + r['channel'] * drv.STEP not in on:
                        s = drv._startup(r['drive'], 0x6060 + r['channel'] * drv.STEP, 8, False)
                        if not s['ok']:
                            raise c.ToolError('NOT_APPLIED', s['problem'], drive=r['drive'])
            out = {'checked': len(done), 'changed': [{k: x.get(k) for k in ('drive', 'missing_before', 'changes', 'lost', 'note') if x.get(k)} for x in done if x.get('changes')]}
            return eng._modified(out)
        step('检查并补齐 PDO（' + '/'.join(modes) + '）', process_data)
        fresh = {b['path']: b for b in pdo.drives()}
        for r in rows:
            r['box'] = fresh[r['drive']]
            r['types'], r['far'] = _entries(r, modes)
            r['modes'] = modes
    else:
        rows = [{**(axes[i] if axes and i < len(axes) else {}), 'modes': modes} for i in range(simulate)]
        for i, r in enumerate(rows, 1):
            r.setdefault('name', f'仿真轴 {i}')

    def program():
        if not overwrite and _up_to_date(pp, rows):
            return {'kept': True, 'note': '以前已经生成，沿用现有内容'}
        mine = _generated(pp)
        return write(pp, rows, overwrite=overwrite or mine)
    step(f'PLC 任务周期 {cycle_ms:g} ms', lambda: _task(pp, cycle_ms))
    step('写入 402 程序、SDO 和画面', program)

    test = '/'.join(pp.split('/')[:2]) + '/tests/servo402.json'

    def simulated():
        now = motion._print(pp, [test])
        if motion._PASSED.get(('servo', pp), (None,))[0] == now:
            return dict(motion._PASSED['servo', pp][1], unchanged=True)
        r = repair.run_tests(pp, test)
        if r['result'] != 'PASS':
            raise c.ToolError('TEST_FAILED', '离线测试结果 ' + r['result'], '看 cases 里的期望值和实际值', cases=[x for x in r['cases'] if x['result'] != 'PASS'][:10], errors=r.get('errors'))
        motion._PASSED['servo', pp] = now, {'cases_passed': len(r['cases']), 'evidence': 'MOCK'}
        return motion._PASSED['servo', pp][1]
    step('离线仿真测试', simulated)
    step('画面对话框库、中文显示、灯样式', lambda: {'added': pages.ensure_dialogs(pp), 'repaired': pages.repair_pages(pp)})
    step('在 XAE 中加载程序', load)

    def screen():
        r = eng._plc_project(None)['project_path']
        for k in eng._children(r) or []:
            if any(x['name'] == 'TargetVisualization' for x in eng._children(f'{r}^{k["name"]}') or []):
                return {'kept': 'TargetVisualization'}
        x = pages.visu_create('target_visu')
        return {k: x[k] for k in ('created', 'start_visu', 'start_visu_note') if k in x}
    step('全屏画面（TargetVisu）', screen)

    def build(final):
        def run():
            automation.ensure_open(sln)
            r = automation.do_build(max_items=50)
            errors = (r.get('counts') or {}).get('error', 0)
            if not final and r['verdict'] == 'UNKNOWN' and not errors and not r.get('failed_projects'):
                return {'verdict': 'UNKNOWN', 'reason': r['verdict_reason'], 'note': '错误列表没有错误，继续；最后一次编译必须明确成功'}
            if not r['success']:
                raise c.ToolError('BUILD_FAILED', f'编译结果 {r["verdict"]}（{r["verdict_reason"]}）', '按 items 改正', items=(r.get('items') or [])[:30])
            return {'verdict': r['verdict'], 'warnings': (r.get('counts') or {}).get('warning', 0), 'evidence': r['evidence']}
        return run
    step('编译', build(bool(simulate)))
    linked = None
    if not simulate:
        linked = step('PDO 链接到 PLC 变量并读回', lambda: eng._modified(link(None, rows)))
        step('链接后再编译', build(True))
    automation.save()
    todo = []
    if simulate:
        todo.append('现在是仿真轴。接硬件时在 TwinCAT 电脑上用 CONTROL 启动，再调用一次 servo_project(project="' + sln + '")：会扫描、补 PDO 并接上')
    else:
        todo += (linked.get('missing') or [])
        todo += [f'{r["name"]}：每度脉冲数、速度单位、最大速度和软限位还是默认值，按手册在画面上改，或在 axes 里给 motor 后用 overwrite=true 重新生成' for r in rows if not r.get('motor')]
        todo += [f'{r["name"]}：没有看到 DC 同步方式，在驱动器的 DC 页按手册选择，周期 {cycle_ms:g} ms' for r in rows if not re.search(r'(?i)dc|sync ?0', r['box'].get('dc_mode') or '')]
        if any(s['step'].startswith('检查并补齐') and s['detail'].get('changed') for s in step.rows):
            todo.append('改过 PDO：' + pdo.MAIL)
        was = next(s['detail']['before_ms'] for s in step.rows if s['step'].startswith('PLC 任务周期'))
        if project and was != cycle_ms:
            todo.append(f'这个工程原来的 PLC 任务是 {was:g} ms，现在是 {cycle_ms:g} ms：原有程序里按周期计算的部分（计数当时间用、自己写的滤波和斜坡）要核对')
        todo.append('激活前先让关节处于安全状态（抱闸、支撑、急停可用），人员离开。激活后每根轴仍是仿真电机：在画面上核对标度，关掉“使用仿真电机”，再低速点动')
    x = pages.Ctx(pp)
    if not pages.unicode_state(x)['on'] and pages.wide_files(x):
        todo.append('画面中文激活后会乱码：' + pages.UNICODE_FIX)
    todo.append('TargetVisu 运行时需要 TF1800 许可证')
    return {'result': 'DONE', 'project': sln, 'seconds': round(time.monotonic() - t0, 1), 'axes': [{'axis': i, 'name': r['name'], 'drive': r.get('drive') or '仿真'} for i, r in enumerate(rows, 1)], 'steps': step.rows,
            'evidence': 'NATIVE_XAE' if automation.BRIDGE_IS_REAL() else 'MOCK', 'unverified': UNVERIFIED, 'not_verified': '编译通过不等于电机能正确运动：没有激活、没有使能驱动器', 'todo': todo}


def _units(pp):
    return {u.obj.upper(): u for u in autofix.load(pp)[0].units.values() if not u.member}


def _generated(pp):
    u = _units(pp).get('PRG_SERVO')
    return bool(u) and '驱动器控制入口' in u.decl_text


def _up_to_date(pp, rows):
    """True when the project holds exactly what would be generated for these axes; parameters somebody changed in GVL_Drive count as theirs."""
    have = _units(pp)
    model = type('M', (), {'units': {(k, ''): u for k, u in have.items()}})
    want = objects(rows)
    if not all(_same(model, n, o) for n, o in want.items() if n != 'GVL_Drive') or 'GVL_DRIVE' not in have:
        return False
    names = lambda t: re.findall(r'(?m)^\s*(\w+)\s*:', t)
    return names(have['GVL_DRIVE'].decl_text) == names(want['GVL_Drive'][2]) and all(s[0].upper() in workspace._project_names(pp)[1] for s in page_specs(rows))
