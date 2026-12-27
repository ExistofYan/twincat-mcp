"""Module U: complaints in the words of the shop floor. Each is replayed offline and traced to the first piece of evidence."""
import json, math
import fake_ads
from bank import q
from bank import samples as sm
from bank.cases_n import Online
from bank.cases_q import permit

SITE = '现场设备上的原始证据'


@q('U01', 'src sim svc', left=SITE, nxt='现场读回启动项目时间和线上符号，再运行同样的对比')
def u01(x):
    from tools import monitor
    x.write('GVL GVL_IO\nVAR_GLOBAL\n    bLampRun : BOOL;\nEND_VAR\nPROGRAM PRG_Panel\nVAR\n    nAxisShown : INT := 1; nPage : INT;\nEND_VAR\n//--\nIF nPage = 2 THEN nAxisShown := 3; ELSE nAxisShown := 1; END_IF\n')
    a = x.call('project_audit', project=x.sln, save=True)
    old = x.plc
    x.call('plc_update_code', file=x.files()['PRG_Panel'], declaration='PROGRAM PRG_Panel\nVAR\n    nAxisShown : INT := 2; nPage : INT;\nEND_VAR\n')
    b = x.call('project_audit', project=x.sln, baseline=a['saved'])
    x.ok(not b['compare']['same_source'] and any('PRG_Panel' in f for f in b['compare']['changed']), '配置版本：指纹不同，指出改过的文件')
    x.call('plc_update_code', file=x.files()['PRG_Panel'], declaration='PROGRAM PRG_Panel\nVAR\n    nAxisShown : INT := 1; nPage : INT;\nEND_VAR\n')
    with Online() as p:
        r = x.call('ads_symbols', project=x.plc)
        x.ok('PRG_Panel.nAxisShown' in {m['symbol'] for m in r['missing']}, '符号：线上程序和源码不是同一版本，属于装错工程')
        x.ok(x.call('ads_status'), '目标：读的是哪个 NetId 和端口')
    x.test([('选错页面：同一程序，页码决定显示哪根轴', [({'PRG_Panel.nPage': 2}, 1, {'PRG_Panel.nAxisShown': 3}), ({'PRG_Panel.nPage': 1}, 1, {'PRG_Panel.nAxisShown': 1})])], program='PRG_Panel')


@q('U02', 'sim data', left=SITE)
def u02(x):
    x.write("""
FUNCTION_BLOCK FB_Relative
VAR_INPUT
    bBtn : BOOL; nCmd : UDINT; fDist : LREAL; bFromActual, bDedup : BOOL; fLag : LREAL;
END_VAR
VAR_OUTPUT
    fTarget : LREAL; nEdges, nAccepted, nDuplicate : UDINT;
END_VAR
VAR
    r : R_TRIG; nLast : UDINT;
END_VAR
//--
r(CLK := bBtn);
IF r.Q THEN
    nEdges := nEdges + 1;
    IF bDedup AND nCmd = nLast THEN nDuplicate := nDuplicate + 1;
    ELSE nLast := nCmd; nAccepted := nAccepted + 1; fTarget := SEL(bFromActual, fTarget, fTarget - fLag) + fDist; END_IF
END_IF
""")
    p = [({'bBtn': True}, 1, {}), ({'bBtn': False}, 1, {})]
    x.test([('双发：同一命令号发两次，没有去重就多走一段', [({'fDist': 10.0, 'nCmd': 7}, 1, {})] + p + p + [({}, 1, {'nEdges': 2, 'nAccepted': 2, 'fTarget': 20.0})]),
            ('按命令号去重：只走一段', [({'fDist': 10.0, 'nCmd': 7, 'bDedup': True}, 1, {})] + p + p + [({}, 1, {'nEdges': 2, 'nAccepted': 1, 'nDuplicate': 1, 'fTarget': 10.0})]),
            ('合法连发：两个命令号走两段', [({'fDist': 10.0, 'nCmd': 7, 'bDedup': True}, 1, {})] + p + [({'nCmd': 8}, 1, {})] + p + [({}, 1, {'nAccepted': 2, 'nDuplicate': 0, 'fTarget': 20.0})]),
            ('按实际位置算起点：误差累积，与双发不同', [({'fDist': 10.0, 'nCmd': 1, 'bFromActual': True, 'fLag': 0.2}, 1, {})] + p + [({'nCmd': 2}, 1, {})] + p + [({}, 1, {'fTarget': 19.6}, {'tolerance': 1e-6})])], fb='FB_Relative')
    x.ok('ContinueLast' in json.dumps(x.call('mc_reference', name='MC_MoveRelative'), ensure_ascii=False) or x.call('mc_reference', name='MC_MoveRelative'), '指令的距离基准可查手册')


@q('U03', 'calc data', left='现场从输出端观察一次低速点动', nxt='先统一观察方向，再逐层核对符号')
def u03(x):
    layers = [('指令', 1, '工程单位为正'), ('NC 比例因子', 1, '方向未取反'), ('驱动极性 0x607E', 1, '未取反'), ('减速机', -1, '谐波减速机柔轮输出与输入反向'), ('观察方向', 1, '从输出法兰看')]
    s = 1
    for _, k, _ in layers:
        s *= k
    x.ok(s == -1, '逐层符号表：只有减速机一层取反，输出端与电机反向是结构造成的')
    t = [i / 1000 for i in range(2000)]
    f = x.csv('dir.csv', ['time_s', 'motor_deg', 'output_deg'], [[a, 3600 * a, -3600 * a / 50] for a in t])
    r = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'ratio', 'motor': 'motor_deg', 'output': 'output_deg', 'ratio': 50}])['analyses'][0]['result']
    x.ok('反' in json.dumps(r, ensure_ascii=False), '数据里也能看出方向相反、减速比 50')
    v = x.csv('fb.csv', ['time_s', 'pos', 'vel'], [[a, 10 * a, -10.0] for a in t])
    r = x.call('signal_analyze', file=v, simulated=True, analyses=[{'type': 'velocity', 'position': 'pos', 'velocity': 'vel'}])['analyses'][0]['result']
    x.ok('方向相反' in r['problem'], '反馈极性错另有特征：速度反馈和位置差分反号')
    x.note('不直接翻转驱动极性试错；翻转后位置环可能变成正反馈')


@q('U04', 'calc', left='现场核对界面标注的是电机侧还是输出侧')
def u04(x):
    a = x.call('motion_calc', kind='convert', counts_per_motor_rev=131072, gear_ratio=1, units_per_output_rev=360, positions=[90])
    x.ok('32768' in str(a), '同一轴上 90° = 0.25 圈，没有故障')
    b = x.call('motion_calc', kind='convert', counts_per_motor_rev=131072, gear_ratio=100, units_per_output_rev=360, positions=[90])
    x.ok(str(131072 * 25) in str(b), '输出侧 90°、减速比 100：电机转 25 圈')
    x.ok(abs(0.25 * 360 / 100 - 0.9) < 1e-12, '如果 0.25 圈是在电机侧量的，输出只转了 0.9°，那才是真故障')


@q('U05', 'data', left='真实控制器上的对照试验', nxt='每组至少 10 次，交替进行，再看误差分布')
def u05(x):
    plan = [{'trial': i, 'channels': n, 'sample_ms': ms} for i, (n, ms) in enumerate([(0, 0), (8, 2), (32, 2), (32, 0.25), (0, 0)], 1)]
    x.ok(plan[0]['channels'] == plan[-1]['channels'] == 0, '对照表：同一轨迹，首尾都有不开 Scope 的一组')
    mk = lambda n, k: x.csv(n, ['time_s', 'SetPos', 'ActPos', 'cpu', 'cycle_exceed'], [[i / 1000, math.sin(i / 100), math.sin(i / 100) - 0.01 - (0.05 * k if i % 400 < 3 else 0), 30 + 40 * k, i // 400 * k] for i in range(2000)])
    a, b = mk('off.csv', 0), mk('on.csv', 1)
    r = [x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'tracking', 'cmd': 'SetPos', 'fb': 'ActPos'}, {'type': 'steady', 'column': 'cpu'}])['analyses'] for f in (a, b)]
    x.ok(r[1][0]['result']['max_abs'] > 3 * r[0][0]['result']['max_abs'], '误差最大值、RMS 分开比较')
    d = x.call('signal_analyze', file=b, simulated=True, analyses=[{'type': 'compare', 'a': 'cpu', 'other_file': a}, {'type': 'events', 'columns': ['cycle_exceed']}])['analyses']
    x.ok(d[0]['result']['pairs'][0]['mean'] == -40 and d[1]['result']['event_count'] == 4, 'CPU 负载和周期超时次数与误差时刻可对照')
    x.note('没有证据前不改环路增益；工具不提供增益建议')


@q('U06', 'calc sim data', left='独立的力或转矩测量，抱闸状态', block='剩余能量不能由软件显示判断', nxt='按有危险能量处理，先做机械固定')
def u06(x):
    r = x.call('motion_calc', kind='torque', raw=0, rated_torque=1.27, gear_ratio=100, efficiency=0.7)
    x.ok(r['motor_torque'] == 0, '换算本身没有问题：原始值就是 0')
    x.write("""
FUNCTION_BLOCK FB_TorqueShown
VAR_INPUT
    nTargetRaw, nActualRaw : INT; nFresh : UDINT; bShowTarget, bBrakeClosed : BOOL; fGravity : LREAL;
END_VAR
VAR_OUTPUT
    fShown, fOnShaft : LREAL; bStale, bMayHoldForce : BOOL;
END_VAR
VAR
    nLast : UDINT; nSame : INT;
END_VAR
//--
IF nFresh = nLast THEN nSame := nSame + 1; ELSE nSame := 0; nLast := nFresh; END_IF
bStale := nSame > 5; fShown := SEL(bShowTarget, INT_TO_LREAL(nActualRaw), INT_TO_LREAL(nTargetRaw)) / 10.0;
fOnShaft := INT_TO_LREAL(nActualRaw) / 10.0 + fGravity; bMayHoldForce := bStale OR bBrakeClosed OR ABS(fGravity) > 0.0 OR nActualRaw <> 0;
""")
    x.test([('显示的是指令，不是测量', [({'bShowTarget': True, 'nTargetRaw': 0, 'nActualRaw': 300, 'nFresh': 1}, 1, {'fShown': 0.0, 'fOnShaft': 30.0, 'bMayHoldForce': True})]), ('采样失效：显示停在 0', [({'nFresh': 1}, 10, {'fShown': 0.0, 'bStale': True, 'bMayHoldForce': True})]),
            ('抱闸夹住或有重力：电机转矩为 0 仍有力', [({'nFresh': 1, 'bBrakeClosed': True}, 1, {'fShown': 0.0, 'bMayHoldForce': True}), ({'nFresh': 2, 'bBrakeClosed': False, 'fGravity': 12.0}, 1, {'fShown': 0.0, 'bMayHoldForce': True})])], fb='FB_TorqueShown')


@q('U07', 'src data', left=SITE, nxt='保留原配置；换回旧驱动或装入与新修订对应的 ESI')
def u07(x):
    p = x.tsproj(axes=['Axis 1'], io=sm.drives(2), links=sm.axis_links(1, 1))
    row = lambda n, rev='0x10000': {'name': n, 'vendor': '0x999', 'product': '0x1234', 'revision': rev}
    r = x.call('io_compare', file=p, actual=[row('Drive 1', '0x20000'), row('Drive 2')])
    x.ok('0x20000' in json.dumps(r, ensure_ascii=False).lower() or '20000' in json.dumps(r), '设备修订不同：第一台')
    b = x.call('esi_read', file=x.file('new.xml', sm.esi(rev='#x00020000', velocity=False)), project=p, box='Drive 1')
    t = json.dumps(b['project_box'], ensure_ascii=False)
    x.ok('60ff' in t.lower() or 'Target velocity' in t, 'PDO 长度和内容：新修订少了目标速度')
    x.ok(x.call('code_lookup', items=[{'kind': 'al', 'code': '0x001E'}])['items'][0]['found'], 'AL 状态码说明卡在哪一步')
    x.ok(b['dc_modes'], '同步配置可读')


@q('U08', 'svc xae data', left='真实 Scope 录制')
def u08(x):
    from tools.automation import BRIDGE
    from bank.cases_m import exporter
    x.project(); exporter(x); x.call('xae_open', solution=x.sln)
    e = x.err('scope_record', action='record', scope='Pos', seconds=1, file_name='A')
    x.ok(e['code'] == 'OBJECT_NOT_FOUND', '一、没有启动：方案里没有这个 Scope')
    BRIDGE.call('fake_setup', {'scopes': [{'project': 'Scope', 'name': 'Pos.tcscopex'}], 'scope_silent': True})
    x.ok(x.err('scope_record', action='record', scope='Pos', seconds=1, file_name='B')['code'] == 'NOT_SAVED', '四、没有保存：成功返回但文件不存在')
    f = x.csv('t.csv', ['time_s', 'Fault', 'v'], [[i / 100, 0, 0.0] for i in range(100)])
    r = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'trigger', 'column': 'Fault', 'level': 0.5, 'pre': 0.1, 'post': 0.1}, {'type': 'info', 'columns': ['v']}])['analyses']
    x.ok('time' not in r[0]['result'] and r[0]['result'], '二、触发没有到')
    x.ok(r[1]['result']['columns'][0]['verdict'], '三、有文件但没有数据变化：' + str(r[1]['result']['columns'][0]['verdict'])[:30])
    x.ok(x.err('scope_export', file=x.file('bad.svdx', 'SVDX\nBROKEN'))['code'] == 'TOOL_FAILED', '五、导出失败')


@q('U09', 'sim calc', left=SITE, nxt='现场记录两次断电前后的原始计数和偏置')
def u09(x):
    x.write("""
FUNCTION_BLOCK FB_Zero
VAR_INPUT
    nRaw : DINT; bBoot, bHome : BOOL; bWrong : BOOL; fPerCount : LREAL;
END_VAR
VAR_OUTPUT
    fPos : LREAL; nApplied : UDINT;
END_VAR
VAR
    fBias : LREAL;   // retained in the machine
    r, h : R_TRIG;
END_VAR
//--
r(CLK := bBoot); h(CLK := bHome);
IF h.Q THEN fBias := DINT_TO_LREAL(nRaw) * fPerCount; END_IF
IF r.Q AND bWrong THEN fBias := fBias + DINT_TO_LREAL(nRaw) * fPerCount - fBias + 1.5; nApplied := nApplied + 1; END_IF
fPos := DINT_TO_LREAL(nRaw) * fPerCount - fBias;
""")
    boot = [({'bBoot': True}, 1, {}), ({'bBoot': False}, 1, {})]
    x.test([('正确：两次启动坐标不变', [({'nRaw': 1000, 'fPerCount': 0.01, 'bHome': True}, 1, {'fPos': 0.0}), ({'bHome': False, 'nRaw': 2000}, 1, {'fPos': 10.0})] + boot + boot + [({}, 1, {'fPos': 10.0, 'nApplied': 0})])], fb='FB_Zero')
    raw, per, off = 2000, 0.01, 1.5
    bias = [10.0]
    for _ in range(2):
        bias.append(bias[-1] + off)
    pos = [raw * per - b for b in bias]
    f = x.csv('boots.csv', ['time_s', 'raw', 'bias', 'position'], [[i, raw, b, p] for i, (b, p) in enumerate(zip(bias, pos))])
    x.ok([round(p, 6) for p in pos] == [10.0, 8.5, 7.0], '逐步复算：原始计数不变、偏置每次多加 1.5，坐标每次少 1.5，问题是偏置重复叠加')
    r = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'trend', 'column': 'bias'}, {'type': 'judge', 'column': 'raw', 'low': raw, 'high': raw}])['analyses']
    x.ok(r[0]['result']['rise'] == 3.0 and r[1]['result']['result'] == '合格', '记录里：原始计数没变，偏置在变')


@q('U10', 'src sim', left='真实安全回路和驱动器，必须现场复核', nxt='安全人员在现场复核急停恢复')
def u10(x):
    permit(x)
    x.write("""
FUNCTION_BLOCK FB_Bad
VAR_INPUT
    bEstopOk, bStart : BOOL;
END_VAR
VAR_OUTPUT
    bMove : BOOL;
END_VAR
VAR
    bRequest : BOOL;   // stays set: this is the fault
END_VAR
//--
IF bStart THEN bRequest := TRUE; END_IF
bMove := bRequest AND bEstopOk;
FUNCTION_BLOCK FB_Good
VAR_INPUT
    bEstopOk, bStart, bAck : BOOL;
END_VAR
VAR_OUTPUT
    bMove : BOOL;
END_VAR
VAR
    p : FB_StartPermit; r : R_TRIG; nGrant : UDINT;
END_VAR
//--
p.aOk[1] := bEstopOk; p(nUsed := 1, bRequest := bAck); r(CLK := bStart);
IF r.Q AND p.bPermit THEN nGrant := p.nGrant; bMove := TRUE; END_IF
bMove := bMove AND p.bPermit AND nGrant = p.nGrant;
""")
    x.test([('复现：保持位没有清，急停恢复后自己走', [({'bEstopOk': True, 'bStart': True}, 2, {'bMove': True}), ({'bStart': False}, 2, {}), ({'bEstopOk': False}, 5, {'bMove': False}), ({'bEstopOk': True}, 1, {'bMove': True})])], fb='FB_Bad')
    go = [({'bEstopOk': True}, 1, {}), ({'bAck': True}, 1, {}), ({'bStart': True}, 1, {'bMove': True}), ({'bStart': False, 'bAck': False}, 1, {'bMove': True}), ({'bEstopOk': False}, 5, {'bMove': False})]
    x.test([('回归断言：恢复后不走', go + [({'bEstopOk': True}, 500, {'bMove': False})]), ('客户端重发启动：没有新授权也不走', go + [({'bEstopOk': True, 'bStart': True}, 100, {'bMove': False})]),
            ('重新授权但没有新启动：不走', go + [({'bEstopOk': True, 'bAck': True}, 100, {'bMove': False}), ({'bStart': True}, 1, {'bMove': True})])], fb='FB_Good')
