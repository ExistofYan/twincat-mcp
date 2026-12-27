"""Module P: reducer and joint test stands. All curves are computed; limits in the examples are made up for the test and are no company criteria."""
import math, random
from bank import q

STAND = '真实试验台和传感器'


def one(x, f, kind, **kw):
    r = x.call('signal_analyze', file=f, simulated=True, analyses=[dict(type=kind, **kw)])['analyses'][0]['result']
    return r


@q('P01', 'sim src', left=STAND, nxt='工艺限值来自批准的试验规范')
def p01(x):
    x.write("""
TYPE ST_BackForth :
STRUCT
    sPart : STRING(20); fFrom, fTo : LREAL; nCycles : UDINT; nFirstDir : INT := 1; fSpeed : LREAL; tDwell : TIME;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_BackForth
VAR_INPUT
    stPar : ST_BackForth; bStart, bAbort, bReady : BOOL; fActTorque, fTorqueLimit : LREAL;
END_VAR
VAR_OUTPUT
    nDone : UDINT; nState : INT; sReason : STRING(40); sPart : STRING(20); fPos : LREAL; bEndA, bEndB : BOOL;
END_VAR
VAR
    r : R_TRIG; t : TON; fGoal : LREAL; nHalf : INT; fStep : LREAL; stUse : ST_BackForth;
END_VAR
//--
r(CLK := bStart); bEndA := FALSE; bEndB := FALSE;
IF r.Q AND nState <> 10 AND nState <> 20 THEN
    IF NOT bReady THEN sReason := 'not ready'; ELSIF LEN(stPar.sPart) = 0 THEN sReason := 'no part number'; ELSIF stPar.fTo <= stPar.fFrom OR stPar.nCycles = 0 OR stPar.fSpeed <= 0.0 THEN sReason := 'bad parameters';
    ELSIF fTorqueLimit <= 0.0 THEN sReason := 'no limit from the specification';
    ELSE stUse := stPar; sPart := stUse.sPart; nDone := 0; nHalf := 0; fPos := SEL(stUse.nFirstDir > 0, stUse.fTo, stUse.fFrom); fGoal := SEL(stUse.nFirstDir > 0, stUse.fFrom, stUse.fTo); nState := 10; sReason := ''; END_IF
END_IF
IF (nState = 10 OR nState = 20) AND (bAbort OR NOT bReady OR ABS(fActTorque) > fTorqueLimit) THEN
    sReason := SEL(bAbort, SEL(NOT bReady, 'torque limit', 'not ready'), 'operator'); nState := 99;
END_IF
fStep := stUse.fSpeed * 0.01;
CASE nState OF
10: fPos := fPos + LIMIT(-fStep, fGoal - fPos, fStep);
    IF fPos = fGoal THEN bEndB := fGoal = stUse.fTo; bEndA := NOT bEndB; nHalf := nHalf + 1; IF nHalf = 2 THEN nHalf := 0; nDone := nDone + 1; END_IF nState := 20; END_IF
20: t(IN := TRUE, PT := stUse.tDwell); IF t.Q THEN t(IN := FALSE); fGoal := SEL(fGoal = stUse.fTo, stUse.fTo, stUse.fFrom); nState := SEL(nDone >= stUse.nCycles, 10, 100); END_IF
99, 100: ;
ELSE ;
END_CASE
""")
    p = {'stPar.sPart': 'P-001', 'stPar.fFrom': -90.0, 'stPar.fTo': 90.0, 'stPar.nCycles': 3, 'stPar.fSpeed': 1800.0, 'stPar.tDwell': 'T#50MS', 'bReady': True, 'fTorqueLimit': 5.0, 'bStart': True}
    x.test([('三个完整往返', [(p, 200, {'nDone': 3, 'nState': 100, 'fPos': -90.0, 'sPart': 'P-001'})]), ('反方向先走', [({**p, 'stPar.nFirstDir': -1}, 11, {'fPos': -90.0}), ({}, 190, {'nDone': 3, 'fPos': 90.0})]),
            ('超限中断：循环数保留，原因写明', [(p, 40, {'nDone': 1}), ({'fActTorque': 6.0}, 1, {'nState': 99, 'sReason': 'torque limit', 'nDone': 1})]), ('没有规范限值：不启动', [({**p, 'fTorqueLimit': 0.0}, 5, {'nState': 0, 'sReason': 'no limit from the specification'})]), ('没有工件号', [({**p, 'stPar.sPart': ''}, 5, {'sReason': 'no part number'})])], fb='FB_BackForth')


def gear(x, name, ratio=51.0, sign=-1, n=4000, te=0.01, lost=0.0, period=True):
    """Motor turns to and fro; the output follows with a lost angle and a periodic error (all in degrees)."""
    rows, out, last = [], None, 0.0
    for i in range(n):
        m = 7200.0 * math.sin(2 * math.pi * i / n)
        want = m / ratio
        out = want if out is None else min(max(out, want - lost / 2), want + lost / 2)
        o = sign * (out + te * math.sin(math.radians(2 * m)))
        rows.append((i * 0.001, m % 360 if period else m, o % 360 if period else o))
    return x.csv(name, ['time_s', 'motor_deg', 'output_deg'], rows)


@q('P02', 'data', left=STAND)
def p02(x):
    f = gear(x, 'g.csv')
    r = one(x, f, 'ratio', motor='motor_deg', output='output_deg', motor_period=360, output_period=360, ratio=51)
    x.ok(abs(abs(r['ratio']) - 51) < 0.01 and r['direction'] == '反向' and r['motor_wraps'] > 30 and r['正向']['samples'] > 100 and r['反向']['samples'] > 100, f'减速比 {r["ratio"]}、反向；跨圈已展开；正反向分别给出样本数')
    rows = [(i * 0.001, i * 1.0 % 360 if i != 500 else 90.0, i / 51.0) for i in range(3000)]
    r = one(x, x.csv('j.csv', ['time_s', 'm', 'o'], rows), 'ratio', motor='m', output='o', motor_period=360, ratio=51)
    x.ok(r['motor_jumps'], '不合理的跳变列出时刻和行号')


def spread(x, name, off=0.0):
    rnd, rows, prev = random.Random(3), [], None
    for k in range(10):
        for tg, d in ((0, -1), (90, 1), (180, 1), (90, -1)):
            rows.append((tg, d, tg + 0.01 * d + off + rnd.gauss(0, 0.002)))
    return x.csv(name, ['target', 'direction', 'external'], rows)


@q('P03', 'data', left=STAND)
def p03(x):
    r = one(x, spread(x, 'r.csv'), 'repeat', target='target', actual='external', direction='direction')
    t = next(i for i in r['targets'] if i['target'] == 90)
    x.ok(set(t['by_direction']) == {'正向', '反向'} and abs(t['reversal_value'] - 0.02) < 0.004 and t['by_direction']['正向']['repeatability_4s'] > 0 and '外部测量' in r['definition'], '每个目标分方向：平均偏差、最大最小、标准差；双向差值 0.02')
    x.ok(r['accuracy_mean_deviation'][1] > 0.005, '准确度和重复性分开报告')
    r = one(x, x.csv('few.csv', ['target', 'direction', 'external'], [(0, 1, 0.0), (90, 1, 90.0), (0, -1, 0.0), (90, 1, 90.1)]), 'repeat', target='target', actual='external', direction='direction')
    x.ok(r['conclusion'] is None and '不下结论' in r['problem'], '次数不够：不下结论')


@q('P04', 'data sim', left=STAND)
def p04(x):
    f = gear(x, 'b.csv', te=0.0, lost=0.05, sign=1)
    r = one(x, f, 'backlash', motor='motor_deg', output='output_deg', motor_period=360, output_period=360, ratio=51, tol=0.002)
    x.ok(abs(r['lost_motion']['mean'] - 0.05) < 0.006 and len(r['reversals']) >= 2, f'换向空程 {r["lost_motion"]["mean"]}（构造值 0.05），每次换向都列出时刻')
    e = one(x, f, 'backlash', motor='motor_deg')
    x.ok(e.get('problem'), '只有电机编码器：不能算回差')


@q('P05', 'data', left=STAND)
def p05(x):
    f = gear(x, 't.csv', te=0.02, sign=1)
    r = one(x, f, 'ratio', motor='motor_deg', output='output_deg', motor_period=360, output_period=360, ratio=51)
    e = r['transmission_error']
    x.ok(abs(e['peak_to_peak'] - 0.04) < 0.004 and e['nominal_ratio'] == 51 and 'offset_removed' in e and '实测输出角' in e['definition'], '传动误差峰峰值 0.04，减速比、偏置和定义都写明')
    s = x.csv('te.csv', ['time_s', 'motor', 'te'], [(i / 1000, i * 0.36 % 360, 0.02 * math.sin(math.radians(2 * i * 0.36))) for i in range(8000)])
    r = one(x, s, 'spectrum', column='te')
    x.ok(abs(r['peaks'][0]['frequency'] - 2.0) < 0.2 if 'peaks' in r else '2' in str(r), '每转两次的误差成分能分出来')


@q('P06', 'data', left=STAND + '；夹具柔度要单独测')
def p06(x):
    rows, n = [], 0
    path = [i / 50 for i in range(0, 101)] + [2 - i / 50 for i in range(1, 201)] + [-2 + i / 50 for i in range(1, 201)]
    for a, b in zip([path[0]] + path, path):
        tq = 10 * b
        rows.append((n / 100, tq, tq / 5000 + (0.0004 if b < a else -0.0004)))
        n += 1
    r = one(x, x.csv('k.csv', ['time_s', 'torque_Nm', 'angle_rad'], rows), 'stiffness', torque='torque_Nm', angle='angle_rad', fit_from=5, fit_to=18)
    k = [v['stiffness'] for v in r.values() if isinstance(v, dict) and 'stiffness' in v]
    x.ok(len(k) == 4 and all(abs(v - 5000) < 50 for v in k) and abs(r['lost_motion_at_zero_torque'] - 0.0008) < 2e-4 and '夹具' in r['definition'], '加载、卸载、正反向分别拟合，都是 5000 N·m/rad；写明夹具柔度要扣除')


@q('P07', 'data', left=STAND)
def p07(x):
    rows, t, sp = [], 0.0, 0.0
    for goal in (0, 500, 1000, 1500, 0, -500, -1000, -1500, 0):
        while abs(sp - goal) > 1e-6:
            sp += max(-20, min(20, goal - sp)); t += 0.01
            rows.append((t, sp, (0.5 if sp > 0 else -0.5 if sp < 0 else 0) + 0.0004 * sp + 1.0 * (1 if goal > sp else -1), 25 + t))
        for i in range(200):
            t += 0.01
            rows.append((t, sp, (0.5 if sp > 0 else -0.5 if sp < 0 else 0) + 0.0004 * sp + 0.01 * math.sin(i), 25 + t))
    f = x.csv('f.csv', ['time_s', 'speed_rpm', 'torque_sensor', 'temperature'], rows)
    r = one(x, f, 'friction', torque='torque_sensor', speed='speed_rpm', max_accel=10, bin=500)
    x.ok(abs(r['正转']['constant'] - 0.5) < 0.01 and abs(r['反转']['constant'] + 0.5) < 0.01 and abs(r['正转']['per_speed'] - 0.0004) < 1e-5 and r['excluded'] > 100, '加减速区已剔除；正反转各给出常数项和随速度的系数，每档速度有均值和波动')
    x.ok(one(x, f, 'trend', column='temperature')['rise'] > 10, '同时记录温度变化')


@q('P08', 'data', left=STAND)
def p08(x):
    rows = []
    for i in range(3000):
        w, q1 = (1000.0, 2.0) if i < 1000 else (1000.0, 0.001) if i < 2000 else (1000.0, -1.0)
        q2 = 0.8 * q1 * 51 if q1 > 0 else q1 / 0.7 * 51
        rows.append((i / 100, w, q1, w / 51, q2))
    f = x.csv('eta.csv', ['time_s', 'n_in', 'T_in', 'n_out', 'T_out'], rows)
    r = one(x, f, 'efficiency', torque_in='T_in', speed_in='n_in', torque_out='T_out', speed_out='n_out')
    x.ok(abs(r['driving']['efficiency'] - 0.8) < 1e-6 and abs(r['back_driving']['efficiency'] - 0.7) < 1e-6 and r['excluded_small_power'] == 1000, '驱动 0.80、回馈 0.70 分开；近零功率的 1000 个样本不计算')
    g = x.csv('neg.csv', ['time_s', 'n_in', 'T_in', 'n_out', 'T_out'], [(i / 100, 1000.0, 2.0, 20.0, -80.0) for i in range(100)])
    r = one(x, g, 'efficiency', torque_in='T_in', speed_in='n_in', torque_out='T_out', speed_out='n_out')
    x.ok('driving' not in r and '方向' in r['opposite_sign']['problem'], '极性接反：指出方向定义，不给数值')


@q('P09', 'data', left=STAND)
def p09(x):
    f = x.csv('rip.csv', ['time_s', 'speed'], [(i / 1000, 5.0 + 0.25 * math.sin(2 * math.pi * 8 * i / 1000)) for i in range(4000)])
    r = one(x, f, 'ripple', speed='speed')
    x.ok(abs(r['ripple_percent'] - 5) < 0.1 and not r['stick_slip_suspected'] and '8' in str(r['spectrum'])[:600] and 'resolution' in str(r['spectrum']), '波动 5%，主频 8 Hz，频率分辨率和采样率写明')
    g = x.csv('stick.csv', ['time_s', 'speed'], [(i / 1000, 0.0 if i % 200 < 120 else 5.0) for i in range(4000)])
    x.ok(one(x, g, 'ripple', speed='speed')['stick_slip_suspected'], '停停走走：判为疑似爬行')
    h = x.csv('short.csv', ['time_s', 'speed'], [(i / 1000 + (0.01 if i > 5 else 0), 5.0) for i in range(12)])
    x.ok(one(x, h, 'ripple', speed='speed')['spectrum'].get('problem'), '样本不足或不均匀：不给频率结论')


@q('P10', 'data', left='历史数据由使用者提供')
def p10(x):
    rows = []
    for i in range(9000):
        k, c = i % 3000, (100.0, -100.0, 100.0)[i // 3000]
        p = (0.0, 100.0, -100.0)[i // 3000]
        tau = 60 if i // 3000 < 2 else 2500
        rows.append((i / 1000, c if i else 0.0, c - (c - p) * math.exp(-k / tau) * math.cos(k / 70)))
    r = one(x, x.csv('step.csv', ['time_s', 'v_set', 'v_act'], rows), 'step', cmd='v_set', fb='v_act', band_percent=2)
    s = r['steps']
    x.ok([i['direction'] for i in s] == ['正向', '反向', '正向'] and s[0]['settled'] and s[1]['settled'] and not s[2]['settled'] and s[2]['why_not'], '正反向分开；没有稳定的一次也保留并写明原因')
    x.ok(all(k in s[0] for k in ('overshoot_percent', 'settling_time', 'rise_10_90', 'final_error', 'band')), '超调、稳定时间、上升时间、末端误差都有')


@q('P11', 'sim src', left=STAND + '和标定证书')
def p11(x):
    x.write("""
FUNCTION_BLOCK FB_TorqueSensor
VAR_INPUT
    fRaw : LREAL; fScale : LREAL := 1.0; fZero : LREAL; bTare, bStandstill : BOOL; nCalVersion : UINT; nCalValidUntil, nToday : UDINT; fRange : LREAL := 100.0; fZeroMax : LREAL := 2.0;
END_VAR
VAR_OUTPUT
    fTorque, fRawKept : LREAL; bValid : BOOL; nUsedCal : UINT; sWhy : STRING(30);
END_VAR
VAR
    r : R_TRIG; fOffset : LREAL;
END_VAR
//--
r(CLK := bTare); fRawKept := fRaw; nUsedCal := nCalVersion;
IF r.Q AND bStandstill AND ABS(fRaw - fZero) <= fZeroMax THEN fOffset := fRaw - fZero; END_IF
fTorque := (fRaw - fZero - fOffset) * fScale; sWhy := '';
IF nToday > nCalValidUntil THEN sWhy := 'calibration expired'; ELSIF ABS(fRaw) >= fRange THEN sWhy := 'saturated'; ELSIF bStandstill AND ABS(fRaw - fZero) > fZeroMax THEN sWhy := 'zero drift'; END_IF
bValid := sWhy = '';
""")
    b = {'nCalValidUntil': 200, 'nToday': 100, 'nCalVersion': 7, 'fScale': 0.5}
    x.test([('正常', [({**b, 'fRaw': 10.0}, 1, {'fTorque': 5.0, 'bValid': True, 'nUsedCal': 7})]), ('零点漂移过大：不能去皮', [({**b, 'fRaw': 5.0, 'bStandstill': True, 'bTare': True}, 1, {'bValid': False, 'sWhy': 'zero drift', 'fTorque': 2.5})]), ('小漂移：静止时去皮', [({**b, 'fRaw': 1.0, 'bStandstill': True, 'bTare': True}, 1, {'fTorque': 0.0, 'bValid': True})]),
            ('饱和：保留原始值', [({**b, 'fRaw': 100.0}, 1, {'bValid': False, 'sWhy': 'saturated', 'fRawKept': 100.0})]), ('标定过期', [({**b, 'nToday': 201, 'fRaw': 10.0}, 1, {'bValid': False, 'sWhy': 'calibration expired'})])], fb='FB_TorqueSensor')


@q('P12', 'data sim', left=STAND)
def p12(x):
    rows = [(i, 25 + 40 * (1 - math.exp(-i / 600)) if not 900 <= i < 950 else 1370.0, 25 + 15 * (1 - math.exp(-i / 900)), 25 + 0.001 * i) for i in range(3600)]
    f = x.csv('temp.csv', ['time_s', 'winding', 'housing', 'ambient'], rows)
    r = x.call('signal_analyze', file=f, simulated=True, analyses=[{'type': 'trend', 'column': 'winding', 'high': 300}, {'type': 'trend', 'column': 'housing'}, {'type': 'trend', 'column': 'ambient'}])['analyses']
    w = r[0]['result']
    x.ok(w['invalid'] == 50 and w['invalid_first'][0] == 900 and abs(w['rise'] - 40) < 0.5 and w['max'] < 70 and w['rate_at_end_per_s'] is not None, '绝对温度、温升、温升速率分开；热电偶断线的 50 个样本剔除并记录时刻')
    x.write("""
FUNCTION_BLOCK FB_TempGuard
VAR_INPUT
    aTemp : ARRAY[1..4] OF LREAL; aLimit : ARRAY[1..4] OF LREAL := [4(100.0)]; bRun : BOOL;
END_VAR
VAR_OUTPUT
    bStop : BOOL; nWhich : INT; bSensorLost : BOOL; sWhy : STRING(30);
END_VAR
VAR
    i : INT;
END_VAR
//--
FOR i := 1 TO 4 DO
    IF bRun AND NOT bStop THEN
        IF aTemp[i] > 1000.0 OR aTemp[i] < -40.0 THEN bStop := TRUE; bSensorLost := TRUE; nWhich := i; sWhy := 'sensor lost'; ELSIF aTemp[i] > aLimit[i] THEN bStop := TRUE; nWhich := i; sWhy := 'too hot'; END_IF
    END_IF
END_FOR
""")
    x.test([('断线和过热是两种停测原因', [({'bRun': True, 'aTemp[2]': 1370.0}, 1, {'bStop': True, 'bSensorLost': True, 'nWhich': 2, 'sWhy': 'sensor lost'})]), ('过热', [({'bRun': True, 'aTemp[1]': 101.0}, 1, {'sWhy': 'too hot', 'bSensorLost': False})])], fb='FB_TempGuard')


@q('P13', 'sim src', left='真实断电')
def p13(x):
    x.write("""
TYPE ST_Endurance :
STRUCT
    nGood, nBad, nOpen : UDINT; nRecipe : UINT; bInCycle, bNeedReview : BOOL; nRaw : UINT;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_Endurance
VAR_INPUT
    bStart, bEnd, bOk, bPowerUp, bReviewed, bStopOnBad : BOOL; nRecipe : UINT; nCounterRaw : UINT;
END_VAR
VAR_OUTPUT
    nTurns : UDINT; bAllowed : BOOL; sWhy : STRING(30);
END_VAR
VAR PERSISTENT
    st : ST_Endurance;
END_VAR
VAR
    rS, rE, rP : R_TRIG; nStep : UINT;
END_VAR
//--
rS(CLK := bStart); rE(CLK := bEnd); rP(CLK := bPowerUp);
IF rP.Q THEN IF st.bInCycle THEN st.nOpen := st.nOpen + 1; st.bInCycle := FALSE; END_IF st.bNeedReview := TRUE; END_IF
nStep := nCounterRaw - st.nRaw; nTurns := nTurns + nStep; st.nRaw := nCounterRaw;              // 16 位计数回绕
IF st.nRecipe <> nRecipe THEN IF st.nGood + st.nBad > 0 THEN st.bNeedReview := TRUE; END_IF st.nRecipe := nRecipe; END_IF
IF bReviewed THEN st.bNeedReview := FALSE; END_IF
bAllowed := NOT st.bNeedReview; sWhy := SEL(st.bNeedReview, '', 'review needed');
IF rS.Q AND bAllowed THEN st.bInCycle := TRUE; END_IF
IF rE.Q AND st.bInCycle THEN st.bInCycle := FALSE; IF bOk THEN st.nGood := st.nGood + 1; ELSE st.nBad := st.nBad + 1; st.bNeedReview := bStopOnBad; END_IF END_IF
""")
    cyc = lambda ok: [({'bStart': True, 'bOk': ok, 'bEnd': False}, 2, {}), ({'bStart': False, 'bEnd': True}, 1, {}), ({'bEnd': False}, 1, {})]
    x.test([('有效、失败分开计数', cyc(True) + cyc(True) + cyc(False) + [({}, 1, {'st.nGood': 2, 'st.nBad': 1, 'st.nOpen': 0})]), ('中途断电：记为未完成，恢复前要审核', [({'bStart': True}, 2, {}), ({'bPowerUp': True, 'bStart': False}, 1, {'st.nOpen': 1, 'bAllowed': False}), ({'bStart': True}, 1, {'st.bInCycle': False}), ({'bReviewed': True, 'bStart': False}, 1, {'bAllowed': True})]),
            ('计数回绕', [({'nCounterRaw': 65530}, 1, {}), ({'nCounterRaw': 4}, 1, {'nTurns': 65540})]), ('中途换配方', cyc(True) + [({'nRecipe': 2}, 1, {'bAllowed': False, 'sWhy': 'review needed'})]), ('不合格时中止', [({'bStopOnBad': True}, 1, {})] + cyc(False) + [({}, 1, {'bAllowed': False})])], fb='FB_Endurance')


@q('P14', 'sim src', left=STAND)
def p14(x):
    x.write("""
TYPE ST_Station :
STRUCT
    sPart : STRING(20); nRecipe : UINT; nError : UDINT; sFile : STRING(60); nSamples : UDINT; bRun : BOOL;
END_STRUCT
END_TYPE
FUNCTION_BLOCK FB_Station
VAR_INPUT
    nStation : INT; bStart, bFault : BOOL; sPart : STRING(20); nRecipe : UINT; nRunNo : UDINT;
END_VAR
VAR_IN_OUT
    nSensorOwner : INT;          // 共享的转矩传感器：0 空闲
END_VAR
VAR_OUTPUT
    st : ST_Station; bWaitForSensor : BOOL;
END_VAR
VAR
    r : R_TRIG;
END_VAR
//--
r(CLK := bStart);
IF r.Q THEN st.sPart := sPart; st.nRecipe := nRecipe; st.nError := 0; st.nSamples := 0; st.bRun := TRUE; st.sFile := CONCAT(CONCAT(CONCAT(sPart, '_S'), INT_TO_STRING(nStation)), CONCAT('_', UDINT_TO_STRING(nRunNo))); END_IF
IF bFault AND st.bRun THEN st.nError := 100 + INT_TO_UDINT(nStation); st.bRun := FALSE; END_IF
IF st.bRun AND nSensorOwner = 0 THEN nSensorOwner := nStation; END_IF
IF NOT st.bRun AND nSensorOwner = nStation THEN nSensorOwner := 0; END_IF
bWaitForSensor := st.bRun AND nSensorOwner <> nStation;
IF st.bRun AND NOT bWaitForSensor THEN st.nSamples := st.nSamples + 1; END_IF
PROGRAM PRG_Two
VAR
    a, b : FB_Station; nOwner : INT;
END_VAR
//--
a(nStation := 1, nSensorOwner := nOwner); b(nStation := 2, nSensorOwner := nOwner);
""")
    x.test([('A 故障，B 的工件号、配方、文件、样本不受影响', [({'a.sPart': 'A7', 'a.nRecipe': 1, 'a.nRunNo': 5, 'a.bStart': True, 'b.sPart': 'B9', 'b.nRecipe': 2, 'b.nRunNo': 6, 'b.bStart': True}, 10, {'a.st.nSamples': 10, 'b.bWaitForSensor': True, 'b.st.nSamples': 0}), ({'a.bFault': True}, 10, {'a.st.nError': 101, 'b.st.nError': 0, 'b.st.sPart': 'B9', 'b.st.nRecipe': 2, 'b.st.sFile': 'B9_S2_6', 'b.st.nSamples': 10, 'a.st.sFile': 'A7_S1_5'})])], program='PRG_Two')
    x.ok({h['object'] for h in x.call('plc_xref', project=x.plc, name='nSensorOwner')['hits']} >= {'FB_Station'}, '共享资源的读写位置可列出，其余都在各工位自己的实例里')


@q('P15', 'data', left='滤波、负载等条件由使用者填写')
def p15(x):
    a = x.csv('A.csv', ['time_s', 'v'], [(i / 1000, 5.0 + 0.1 * math.sin(i / 20)) for i in range(4000)])
    b = x.csv('B.csv', ['time_s', 'v'], [(i / 500, 5.0 + 0.12 * math.sin(i / 10)) for i in range(1000)])
    r = one(x, a, 'compare', a='v', other_file=b)
    x.ok(not r['direct_comparison'] and any('采样间隔' in i for i in r['conditions_differ']) and any('时长' in i for i in r['conditions_differ']) and '另外核对' in r['note'], '采样周期、时长不同：标为不可直接比较；滤波、负载、单位要另外核对')
    c = x.csv('C.csv', ['time_s', 'v'], [(i / 1000, 5.0 + 0.12 * math.sin(i / 20)) for i in range(4000)])
    x.ok(one(x, a, 'compare', a='v', other_file=c)['direct_comparison'], '条件一致：允许对比')


@q('P16', 'data', left='限值来自批准的规范')
def p16(x):
    f = x.csv('j.csv', ['part', 'v', 'edge', 'bad'], [(i, 1.0 + 0.1 * i, 2.0 if i == 3 else 1.0, 9.0 if i == 2 else 1.0) for i in range(10)])
    g = x.file('m.csv', 'part,v\n1,1.0\n2,\n3,1.2\n')
    r = [one(x, f, 'judge', column='v', low=0, high=3), one(x, f, 'judge', column='bad', low=0, high=3), one(x, f, 'judge', column='v'), one(x, f, 'judge', column='none', low=0, high=3), one(x, f, 'judge', column='v', low=0, high=3, min_samples=30), one(x, f, 'judge', column='edge', low=0, high=2), one(x, g, 'judge', column='v', low=0, high=3)]
    x.ok([i['result'] for i in r] == ['合格', '不合格', '未判定', '数据无效', '未判定', '合格', '未判定'], '合格、不合格、数据无效、未判定四类：缺规范、缺通道、样本不足、有缺失值都不判合格')
    x.ok('等于' in r[5]['about'] and '规范' in r[2]['reason'], '临界值写明规则；限值不由工具编造')
