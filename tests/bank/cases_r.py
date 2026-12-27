"""Module R: alarms, recipes, logs and evidence. No file is written by a controller; file blocks are replaced by their signals."""
import csv as _csv, io, json
from bank import q

SITE = '真实控制器上的文件、时钟和事件系统'


def put(x, *kinds):
    if not x.plc:
        x.project()
    for k in kinds:
        s = x.call('plc_snippet', kind=k)
        for l in s.get('libraries') or []:
            x.raw('plc_library', project=x.plc, action='add', name=l)
        x.call('plc_change', project=x.plc, changes=[{'op': 'write', 'kind': 'FUNCTION_BLOCK', 'name': s['name'], 'declaration': s['declaration'], 'implementation': s['implementation']}], build=False)


@q('R01', 'src sim data', left='设备上真实出现的码')
def r01(x):
    want = [('auto', '6'), ('ads', '6'), ('modbus', '6'), ('nc', '16#4655'), ('emcy', '0x7300'), ('al', '0x001B'), ('sdo', '16#06020000'), ('nc', '16#4FFE'), ('emcy', '0xEEEE')]
    r = x.call('code_lookup', items=[{'kind': k, 'code': v} for k, v in want])['items']
    x.ok(r[1]['matches'] != r[2]['matches'], '同一个号码 6 在 ADS 和 Modbus 中含义不同，按来源分开')
    x.ok(all(i['found'] for i in r[3:7]) and not r[8]['found'], 'NC、驱动、总线、SDO 的码都有中文解释；查不到的明确说没有')
    x.write("""
TYPE E_Domain : (NoDomain, Plc, Nc, Drive, Bus, Process); END_TYPE
TYPE ST_Alarm :
STRUCT
    eDomain : E_Domain; nCode : UDINT; sHex : STRING(12); sText : STRING(80); nTime : ULINT; bKnown : BOOL;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_Dictionary
VAR_INPUT
    eDomain : E_Domain; nCode : UDINT; nTime : ULINT;
END_VAR
VAR_OUTPUT
    st : ST_Alarm;
END_VAR
VAR
    aDom : ARRAY[1..3] OF E_Domain := [E_Domain.Nc, E_Domain.Drive, E_Domain.Plc]; aCode : ARRAY[1..3] OF UDINT := [16#4655, 16#4655, 1]; aText : ARRAY[1..3] OF STRING(80) := ['following error', 'maker code 4655', 'step timeout']; i, k : INT; n : UDINT;
END_VAR
//--
st.eDomain := eDomain; st.nCode := nCode; st.nTime := nTime; st.bKnown := FALSE; st.sText := 'unknown code'; st.sHex := ''; n := nCode;
FOR k := 1 TO 8 DO st.sHex := CONCAT(MID('0123456789ABCDEF', 1, UDINT_TO_INT(n AND 16#F) + 1), st.sHex); n := SHR(n, 4); END_FOR
st.sHex := CONCAT('0x', st.sHex);
FOR i := 1 TO 3 DO IF aDom[i] = eDomain AND aCode[i] = nCode THEN st.sText := aText[i]; st.bKnown := TRUE; END_IF END_FOR
""")
    x.test([('同号不同域', [({'eDomain': 'Nc', 'nCode': 0x4655}, 1, {'st.sText': 'following error', 'st.sHex': '0x00004655'}), ({'eDomain': 'Drive'}, 1, {'st.sText': 'maker code 4655'})]),
            ('未知码：保留原值和时刻', [({'eDomain': 'Bus', 'nCode': 0xDEAD, 'nTime': 123}, 1, {'st.bKnown': False, 'st.sHex': '0x0000DEAD', 'st.nTime': 123, 'st.sText': 'unknown code'})])], fb='FB_Dictionary')


@q('R02', 'src sim', left='EventLogger 的真实运行和 HMI 显示')
def r02(x):
    rel = x.tsproj(axes=['A1'])
    x.call('tc_event_class', file=rel, name='StationAlarms', events=[{'id': 1, 'name': 'StepTimeout', 'text': '工步 {0} 超时', 'severity': 'Error'}, {'id': 2, 'name': 'DriveFault', 'text': '驱动故障 {0}', 'severity': 'Critical'}])
    ev = next(e for e in x.call('tc_system_read', file=rel)['event_classes'] if e['name'] == 'StationAlarms')
    x.ok(len(ev['events']) == 2, 'EventLogger 事件类已写入工程副本并读回')
    x.ok(x.call('plc_snippet', kind='event_message')['libraries'] == ['Tc3_EventLogger'], '事件模板说明了所需的库')
    put(x, 'alarm_list')
    x.test([('同一报警两次激活：两轮记录都在', [({'aActive[4]': True, 'nTime': 1}, 1, {}), ({'bAck': True, 'nTime': 2}, 1, {}), ({'aActive[4]': False, 'bAck': False, 'nTime': 3}, 1, {'aOpen[4]': False}), ({'aActive[4]': True, 'nTime': 90000000}, 1, {'nLog': 4}),
              ({}, 1, {'aLogTime[0]': 1, 'aLogKind[0]': 1, 'aLogTime[1]': 2, 'aLogKind[1]': 2, 'aLogTime[2]': 3, 'aLogKind[2]': 3, 'aLogTime[3]': 90000000, 'aLogKind[3]': 1, 'aCount[4]': 2})])], fb='FB_AlarmList')


@q('R03', 'src sim', left='签字人和审批流程', nxt='工艺签名的算法和保管方式由质量部门决定')
def r03(x):
    x.write("""
TYPE ST_Recipe :
STRUCT
    sPart : STRING(20); nVersion : UDINT; sUnit : STRING(8); fTorque, fSpeed : LREAL; nSign : UDINT;
END_STRUCT
END_TYPE
FUNCTION F_Sign : UDINT
VAR_INPUT
    st : ST_Recipe;
END_VAR
VAR
    i : INT; n : UDINT := 2166136261; s : STRING(255);
END_VAR
//--
s := CONCAT(CONCAT(st.sPart, st.sUnit), CONCAT(CONCAT(UDINT_TO_STRING(st.nVersion), '|'), CONCAT(CONCAT(DINT_TO_STRING(LREAL_TO_DINT(st.fTorque * 1000.0)), '|'), DINT_TO_STRING(LREAL_TO_DINT(st.fSpeed * 1000.0)))));
FOR i := 1 TO LEN(s) DO n := (n XOR BYTE_TO_UDINT(s[i - 1])) * 16777619; END_FOR
F_Sign := n;
FUNCTION_BLOCK FB_RecipeStore
VAR_INPUT
    stNew : ST_Recipe; bApply : BOOL; sPartNow : STRING(20); nRead : UDINT;
END_VAR
VAR_OUTPUT
    stActive, stOld : ST_Recipe; sReason : STRING(30); nCount : INT; bFound : BOOL;
END_VAR
VAR
    aStore : ARRAY[1..10] OF ST_Recipe; r : R_TRIG; i : INT;
END_VAR
//--
r(CLK := bApply);
IF r.Q THEN
    IF stNew.sPart <> sPartNow THEN sReason := 'wrong part'; ELSIF stNew.sUnit <> 'Nm' THEN sReason := 'unit missing'; ELSIF stNew.fTorque <= 0.0 OR stNew.fTorque > 50.0 OR stNew.fSpeed <= 0.0 OR stNew.fSpeed > 3000.0 THEN sReason := 'out of range';
    ELSIF stNew.nVersion <= stActive.nVersion THEN sReason := 'old version'; ELSIF stNew.nSign <> F_Sign(stNew) THEN sReason := 'signature';
    ELSIF nCount >= 10 THEN sReason := 'store full'; ELSE sReason := ''; nCount := nCount + 1; aStore[nCount] := stNew; stActive := stNew; END_IF
END_IF
bFound := FALSE; FOR i := 1 TO nCount DO IF aStore[i].nVersion = nRead THEN stOld := aStore[i]; bFound := TRUE; END_IF END_FOR
PROGRAM PRG_Recipe
VAR
    fb : FB_RecipeStore; st : ST_Recipe; bSign, bApply : BOOL;
END_VAR
//--
IF bSign THEN st.nSign := F_Sign(st); END_IF
fb(stNew := st, bApply := bApply, sPartNow := 'P-001');
""")
    p = {'st.sPart': 'P-001', 'st.nVersion': 1, 'st.sUnit': 'Nm', 'st.fTorque': 12.5, 'st.fSpeed': 1500.0, 'bSign': True}
    bad = lambda n, s, why, **k: (n, [({**p, **s}, 1, {}), ({'bSign': False, **k}, 1, {}), ({'bApply': True}, 1, {'PRG_Recipe.fb.sReason': why, 'PRG_Recipe.fb.nCount': 0})])
    fix = lambda s: {('PRG_Recipe.' + k): v for k, v in s.items()}
    rows = [('有效配方生效，旧版本可读回', [(p, 1, {}), ({'bApply': True}, 1, {'PRG_Recipe.fb.stActive.fTorque': 12.5}), ({'bApply': False, 'st.nVersion': 2, 'st.fTorque': 14.0}, 1, {}), ({'bApply': True, 'fb.nRead': 1}, 1, {'PRG_Recipe.fb.stActive.fTorque': 14.0, 'PRG_Recipe.fb.stOld.fTorque': 12.5, 'PRG_Recipe.fb.nCount': 2})]),
            bad('型号不对', {'st.sPart': 'P-002'}, 'wrong part'), bad('缺单位', {'st.sUnit': ''}, 'unit missing'), bad('超出范围', {'st.fTorque': 80.0}, 'out of range'), bad('内容改过，签名不符', {}, 'signature', **{'st.fTorque': 13.0})]
    x.test([(t, [(fix(s[0]), s[1], s[2]) for s in st]) for t, st in rows], program='PRG_Recipe')


@q('R04', 'src sim', left='真实磁盘和文件系统的错误码')
def r04(x):
    put(x, 'record_batch', 'csv_log')
    x.write("""
PROGRAM PRG_Log
VAR
    fb : FB_RecordBatch; nMode, nWait : INT; bOk, bBad : BOOL; nCycle : UDINT; nWritten : UDINT; nLast : UDINT; nTryLast : UINT;
END_VAR
//--
nCycle := nCycle + 1; bOk := FALSE; bBad := FALSE;
IF fb.bBatch THEN
    nWait := nWait + 1;
    CASE nMode OF 0: IF nWait >= 3 THEN bOk := TRUE; nWritten := nWritten + 1; nWait := 0; END_IF 1: IF nWait >= 5 THEN bBad := TRUE; nWait := 0; END_IF ELSE ; END_CASE
END_IF
fb.aRow[1] := UDINT_TO_LREAL(nCycle); fb(bAdd := TRUE, bWritten := bOk, bFailed := bBad);
""")
    x.test([('写得正常：不丢', [({}, 1000, {'PRG_Log.nCycle': 1000, 'PRG_Log.fb.nLost': 0, 'PRG_Log.fb.bAlarm': False})]), ('磁盘满或目录无权限：每次都失败，报警并计数，任务照常走', [({'PRG_Log.nMode': 1}, 300, {'PRG_Log.nCycle': 300, 'PRG_Log.fb.bAlarm': True})] + [({}, 200, {'PRG_Log.fb.nLost': 400})]),
            ('文件一直被占用：没有回应，存满后只计数', [({'PRG_Log.nMode': 2}, 1000, {'PRG_Log.nCycle': 1000, 'PRG_Log.fb.nLost': 800, 'PRG_Log.fb.bAlarm': True})]), ('恢复后继续写', [({'PRG_Log.nMode': 1}, 110, {}), ({'PRG_Log.nMode': 0}, 300, {'PRG_Log.fb.nTry': 1})])], program='PRG_Log')


@q('R05', 'src sim data', left='目标控制器打开中文路径', nxt='在目标机上核对代码页；拿不准时控制器用英文路径')
def r05(x):
    put(x, 'csv_rotate')
    x.write("""
PROGRAM PRG_Csv
VAR
    fb : FB_CsvRotate; b : BOOL; dt : DT; aPath, aLine : ARRAY[1..6] OF STRING(255); aNew : ARRAY[1..6] OF BOOL; n : INT;
END_VAR
//--
fb(bRow := b, dtNow := dt, sFolder := 'D:\\Log\\', nMaxRows := 2, nFields := 3);
IF b AND n < 6 THEN n := n + 1; aPath[n] := fb.sPath; aLine[n] := fb.sLine; aNew[n] := fb.bNewFile; END_IF
""")
    f = lambda a, b, c_, t: {'PRG_Csv.b': True, 'PRG_Csv.dt': t, 'PRG_Csv.fb.aField[1]': a, 'PRG_Csv.fb.aField[2]': b, 'PRG_Csv.fb.aField[3]': c_}
    r = x.test([('换文件和转义', [(f('P-1', '12.500', 'OK', 'DT#2026-12-31-23:59:58'), 1, {'PRG_Csv.aNew[1]': True, 'PRG_Csv.aPath[1]': 'D:\\Log\\log_2026-12-31-235958_0.csv'}), (f('a,b', '3.25', 'say "no"', 'DT#2026-12-31-23:59:59'), 1, {'PRG_Csv.aNew[2]': False, 'PRG_Csv.aLine[2]': '2,2026-12-31-23:59:59,"a,b",3.25,"say ""no"""'}),
              (f('P-3', '1.0', 'OK', 'DT#2027-01-01-00:00:00'), 1, {'PRG_Csv.aNew[3]': True, 'PRG_Csv.aPath[3]': 'D:\\Log\\log_2027-01-01-000000_2.csv'}), (f('P-4', '1.0', 'OK', 'DT#2027-01-01-00:00:01'), 1, {'PRG_Csv.aNew[4]': False}), (f('P-5', '1.0', 'OK', 'DT#2027-01-01-00:00:01'), 1, {'PRG_Csv.aNew[5]': True, 'PRG_Csv.aPath[5]': 'D:\\Log\\log_2027-01-01-000001_4.csv'})]),
            ('同一天重启：新文件，不覆盖旧文件', [(f('P-1', '1.0', 'OK', 'DT#2026-12-31-08:00:00'), 1, {'PRG_Csv.aPath[1]': 'D:\\Log\\log_2026-12-31-080000_0.csv', 'PRG_Csv.aNew[1]': True})])], program='PRG_Csv')
    text = 'seq,time_s,工件,扭矩_Nm,备注\n1,0.0,P-1,12.500,OK\n2,1.0,"a,b",3.25,"say ""no"""\n'
    rows = list(_csv.reader(io.StringIO(text)))
    x.ok(rows[2][2] == 'a,b' and rows[2][4] == 'say "no"', '带引号的行可用标准 CSV 规则读回')
    g = x.call('signal_analyze', file=x.file('中文 目录_日志.csv', text), simulated=True, analyses=[{'type': 'judge', 'column': '扭矩_Nm', 'high': 20.0}])
    x.ok(g['analyses'][0]['result']['result'] == '合格' and g['rows'] == 2, '中文路径、中文表头、带逗号的字段都能重新解析')


@q('R06', 'src sim data', left='真实时钟和时区切换')
def r06(x):
    x.write("""
FUNCTION_BLOCK FB_TimeAlign
VAR_INPUT
    nPlc, nPc : LINT; bSync : BOOL; nJumpMs : LINT := 100;
END_VAR
VAR_OUTPUT
    nOffset, nWall : LINT; nJumps : UDINT; nSeq : UDINT; nJumpBy : LINT; bValid : BOOL;
END_VAR
VAR
    r : R_TRIG; nNew : LINT;
END_VAR
//--
r(CLK := bSync);
IF r.Q THEN
    nNew := nPc - nPlc;
    IF bValid AND ABS(nNew - nOffset) > nJumpMs THEN nJumps := nJumps + 1; nJumpBy := nNew - nOffset; END_IF
    nOffset := nNew; bValid := TRUE;
END_IF
nWall := nPlc + nOffset; nSeq := nSeq + 1;
""")
    x.test([('对齐', [({'nPlc': 1000, 'nPc': 501000, 'bSync': True}, 1, {'nOffset': 500000, 'nWall': 501000, 'nJumps': 0})]), ('PC 时间回拨一小时：记为跳变，序号继续增加', [({'nPlc': 1000, 'nPc': 5001000, 'bSync': True}, 1, {}), ({'bSync': False}, 1, {}), ({'nPlc': 2000, 'nPc': 1402000, 'bSync': True}, 1, {'nJumps': 1, 'nJumpBy': -3600000, 'nSeq': 3})]),
            ('正常漂移不算跳变', [({'nPlc': 1000, 'nPc': 5001000, 'bSync': True}, 1, {}), ({'bSync': False}, 1, {}), ({'nPlc': 2000, 'nPc': 5002020, 'bSync': True}, 1, {'nJumps': 0})])], fb='FB_TimeAlign')
    f = x.csv('clock.csv', ['time_s', 'seq'], [[(i if i < 50 else i - 30) * 1.0, i] for i in range(100)])
    t = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'info'}])['analyses'][0]['result']
    x.ok(json.dumps(t['time']).find('goes_b') > 0 and any(v for k, v in t['time'].items() if k.startswith('time_goes_b')) and not t['time']['uniform'], '记录里的时间回拨会被指出')


@q('R07', 'src data', left='真实的标定证书和序列号系统')
def r07(x):
    x.project()
    a = x.call('project_audit', project=x.plc, save=True)
    b = x.call('project_audit', project=x.plc, baseline=a['saved'])
    x.ok(b['fingerprint'] == a['fingerprint'], '同一工程再次检查指纹相同')
    f = x.csv('P-001_scope.csv', ['time_s', 'fTorque'], [[i * 0.01, 5.0 + 0.001 * i] for i in range(100)])
    r = x.call('signal_analyze', file=f, simulated=True, report=True, title='P-001', analyses=[{'type': 'judge', 'column': 'fTorque', 'low': 4.0, 'high': 6.0}])
    from lib import tables, fs
    x.ok(r['sha256'] == tables.data(f)[1] and a['fingerprint'], '结论带原始数据的 SHA-256，工程带全部源文件的指纹')
    m = {'part': 'P-001', 'plc': a['fingerprint'], 'scope': [f, r['sha256']], 'firmware': '1.2.3', 'drive_parameters': '', 'certificate': '', 'result': r['analyses'][0]['result']['result']}
    x.file('P-001_trace.json', json.dumps(m, ensure_ascii=False))
    x.ok([k for k, v in m.items() if not v] == ['drive_parameters', 'certificate'], '缺驱动参数和证书时明确列为缺少，不补写')
    x.write('GVL GVL_New\nVAR_GLOBAL\n    n : INT;\nEND_VAR\n')
    x.ok(x.call('project_audit', project=x.plc, baseline=a['saved'])['fingerprint'] != a['fingerprint'], 'PLC 改动后指纹变化，旧结论不再对应')


@q('R08', 'data calc', left='真实 DV 数据和签字')
def r08(x):
    import math
    rows = [[i * 0.001, 10.0 if i >= 100 else 0.0, 0.0 if i < 100 else 10.0 * (1 - math.exp(-(i - 100) / 20) * math.cos((i - 100) / 15)), 30.0 + i * 0.001] for i in range(1500)]
    f = x.csv('dv.csv', ['time_s', 'cmd_deg', 'fb_deg', 'temp_C'], rows)
    r = x.call('signal_analyze', file=f, simulated=True, report=True, title='DV', analyses=[{'type': 'step', 'cmd': 'cmd_deg', 'fb': 'fb_deg', 'band_percent': 2.0}, {'type': 'trend', 'column': 'temp_C'}, {'type': 'judge', 'column': 'temp_C', 'high': 80.0}])
    s, t = r['analyses'][0]['result']['steps'][0], r['analyses'][1]['result']
    fb = [q[2] for q in rows]
    x.ok(abs(s['overshoot'] - (max(fb) - 10.0)) < 1e-6, '抽查一：超调可由原始数据独立复算')
    last = max(i for i in range(100, 1500) if abs(fb[i] - 10.0) > 0.2) + 1
    x.ok(abs(s['settling_time'] - (rows[last][0] - 0.1)) < 0.0021, '抽查二：稳定时间可独立复算')
    x.ok(abs(t['rise'] - (rows[-1][3] - rows[0][3])) < 1e-6, '抽查三：温升可独立复算')
    from lib import fs
    import common as c
    h = (c.output_dir() / 'reports' / r['report'].rsplit('/', 1)[1]).read_text(encoding='utf-8')
    x.ok('数据来自仿真，不是实测' in h and '签字' in h and r['sha256'] in h, '报告标明仿真、来源指纹和待签字项')


@q('R09', 'data', left='两轮真实回归数据')
def r09(x):
    H = ['item', 'value', 'low', 'high', 'firmware', 'temp_C']
    old = x.csv('round1.csv', H, [['speed', 100 + i * 0.1, 95, 105, 'V1', 25] for i in range(5)] + [['torque', 10.0, 9, 11, 'V1', 25], ['noise', 61.0, 0, 60, 'V1', 25], ['delay', 4.0, 0, 5, 'V1', 25], ['brake', 1.0, 0, 2, 'V1', 25]])
    new = x.csv('round2.csv', H, [['speed', 100 + i * 0.1, 95, 105, 'V2', 25] for i in range(3)] + [['torque', 12.0, 9, 11, 'V2', 25], ['noise', 61.0, 0, 65, 'V2', 25], ['delay', 4.0, 0, 5, 'V2', 40]])
    r = x.call('signal_analyze', file=new, simulated=True, analyses=[{'type': 'rounds', 'key': 'item', 'column': 'value', 'low_column': 'low', 'high_column': 'high', 'columns': ['temp_C'], 'other_file': old}])['analyses'][0]['result']
    i = {q_['item']: q_ for q_ in r['items']}
    x.ok('5 → 3' in i['speed']['method_changes'][0], '样本数变化')
    x.ok('temp_C' in i['delay']['method_changes'][0] and '不能直接' in i['delay']['reading'], '环境变化')
    x.ok(r['passed_only_by_new_limits'] == ['noise'], '靠放宽限值才合格的试项')
    x.ok(r['worse'] == ['torque'] and '产品变化' in i['torque']['reading'], '方法相同而结论变差：产品变化')
    x.ok(r['not_covered_now'] == ['brake'] and '不算通过' in i['brake']['reading'] and r['result'] != '全部覆盖且合格', '未覆盖不算通过')
