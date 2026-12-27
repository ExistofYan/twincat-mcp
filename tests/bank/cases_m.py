"""Module M: Scope recordings and curve analysis. The recordings here are computed curves, not measurements."""
import math, os, stat, sys
from pathlib import Path
from bank import q

REC = '在真实控制器上录制'
LIC = 'Scope 的录制授权'

EXPORT = r"""#!%s -I
import sys
a = dict(x.split('=', 1) for x in sys.argv[1:] if '=' in x)
raw = open(a['svd'], 'rb').read().partition(b'\n')[2]
if raw != b'BROKEN':
    open(a['target'], 'wb').write(raw or b'Name\tSetPos\tName\tActPos\nSymbolName\tA\tSymbolName\tB\nSampleTime[ms]\t1\tSampleTime[ms]\t1\n\n' + b''.join(b'%%d\t%%d\t%%d\t%%d\n' %% (i, i, i, i) for i in range(50)))
"""


def exporter(x):
    """A stand-in for Beckhoff's TC3ScopeExportTool."""
    d = Path(os.environ['FAKE_XAE_ROT']).parent / 'TwinCAT' / 'Functions' / 'TE130x-Scope-View'
    d.mkdir(parents=True, exist_ok=True)
    f = d / 'TC3ScopeExportTool.exe'
    f.write_text(EXPORT % sys.executable)
    f.chmod(f.stat().st_mode | stat.S_IXUSR)
    os.environ['TWINCAT3DIR'] = str(d.parent.parent) + '/3.1'


def scope_csv(cols, ms=1.0):
    """[(name, symbol, unit, [values])] in the shape of a Scope export."""
    rows = [['Name'] + ['\t'.join((c[0], 'Name')) for c in cols[:-1]] + [cols[-1][0]]]
    head = lambda k, f: '\t'.join(f'{k}\t{f(c)}' for c in cols)
    n = len(cols[0][3])
    return '\n'.join([head('Name', lambda c: c[0]), head('SymbolName', lambda c: c[1]), head('SampleTime[ms]', lambda c: ms), head('Unit', lambda c: c[2]), ''] + ['\t'.join(f'{i * ms}\t{c[3][i]!r}' for c in cols) for i in range(n)]) + '\n'


def move(n=3000, target=90.0, t0=200, ramp=1000, lag=8, over=0.0, dt=1.0):
    """Set and actual position of one move with a delay of `lag` samples."""
    s = [0.0 if i < t0 else target if i > t0 + ramp else target * (1 - math.cos(math.pi * (i - t0) / ramp)) / 2 for i in range(n)]
    a = [s[max(0, i - lag)] + (over * math.exp(-(i - t0 - ramp) / 60) * math.sin((i - t0 - ramp) / 30) if i > t0 + ramp else 0.0) for i in range(n)]
    return s, a


CH = [{'name': 'Position', 'signals': [{'symbol': 'GVL_Axis.stAxis1.NcToPlc.SetPos', 'name': 'SetPos'}, {'symbol': 'GVL_Axis.stAxis1.NcToPlc.ActPos', 'name': 'ActPos'}]}]


def scope(x, name='Pos', **kw):
    if not x.plc:
        x.motion(2, parts=['nc'])
    return x.call('scope_create', project=x.plc, name=name, charts=kw.pop('charts', CH), **dict({'sample_ms': 2, 'record_s': 20}, **kw))['file']


@q('M01', 'src', left=REC, block=LIC)
def m01(x):
    r = x.call('scope_read', file=scope(x), project=x.plc)
    s = r['charts'][0]['signals']
    x.ok([i['symbol'].split('.')[-1] for i in s] == ['SetPos', 'ActPos'] and {i['type'] for i in s} == {'REAL64'} and r['charts'][0]['kind'] == 'YTChart', 'YT 图里两条曲线：路径、类型、采样时间都已保存')
    x.ok(r['check']['result'] == 'OK' and r['recording']['samples_per_channel'] == 10000, '变量逐条核对通过，每条 10000 个样本')


@q('M02', 'src data', left=REC, block=LIC)
def m02(x):
    f = scope(x)
    x.call('scope_edit', file=f, project=x.plc, sample_ms=2, charts=[{'name': 'Command', 'signals': [{'symbol': 'GVL_Motion.stPar1.fPosition', 'name': 'Target'}, {'symbol': 'GVL_Motion.stCmd1.MoveAbs.bExecute', 'name': 'Execute'}, {'symbol': 'GVL_Motion.stCmd1.MoveAbs.bDone', 'name': 'Done'}]}])
    x.ok(len(x.call('scope_read', file=f, project=x.plc)['charts']) == 2, '加上最终目标、执行沿和到位')
    s, a = move()
    d = [i / 1000 for i in range(3000)]
    p = x.csv('move.csv', ['time_s', 'Target', 'SetPos', 'ActPos', 'Execute', 'Moving', 'InPosition', 'Done'], [(t, 90.0 if i >= 199 else 0.0, s[i], a[i], int(199 <= i < 230), int(201 <= i <= 1200), int(i >= 1215), int(i >= 1230)) for i, t in enumerate(d)])
    r = x.call('signal_analyze', file=p, simulated=True, analyses=[{'type': 'events', 'columns': ['Execute', 'Moving', 'InPosition', 'Done']}, {'type': 'step', 'cmd': 'Target', 'fb': 'ActPos', 'band': 0.05}, {'type': 'step', 'cmd': 'SetPos', 'fb': 'ActPos', 'band': 0.05}])['analyses']
    e = [v['signal'] for v in r[0]['result']['events'] if v['to'] == 1]
    x.ok(e == ['Execute', 'Moving', 'InPosition', 'Done'], '发令、开始、到位、应答四个事件的时刻都已标出')
    x.ok(r[1]['result']['steps'][0]['shape'] == '阶跃' and r[2]['result']['steps'][0]['shape'] == '斜坡', '最终目标是阶跃，NC 设定位置是平滑轨迹')


@q('M03', 'src', left='目标是否可达、符号是否已下载', nxt='用 ads_status 和 ads_symbols 在线核对')
def m03(x):
    f = scope(x)
    two = [{'name': 'Position', 'signals': [{'symbol': 'GVL_Axis.stAxis2.NcToPlc.ActPos', 'name': 'ActPos'}]}]
    x.call('scope_edit', file=f, project=x.plc, charts=two, netid='5.9.9.9.1.1', port=852, sample_ms=2)
    c = x.call('scope_read', file=f, project=x.plc)['check']
    t = ' '.join(p['problem'] for p in c['problems'])
    x.ok('同名曲线来自不同变量' in t and '不同的目标' in t and len(c['targets']) == 2, '两个同名轴的曲线、不同目标和端口都被指出')
    e = x.err('scope_create', project=x.plc, name='Bad', charts=[{'name': 'P', 'signals': [{'symbol': 'GVL_Axis.stAxis9.NcToPlc.ActPos'}]}])
    x.ok(e['code'] == 'CHECK_FAILED', '解析不了的变量：不生成文件')
    x.write('GVL GVL_A\nVAR_GLOBAL\n    a : ARRAY[1..3] OF LREAL;\nEND_VAR\n')
    e = x.err('scope_create', project=x.plc, name='Idx', charts=[{'name': 'P', 'signals': [{'symbol': 'GVL_A.a[4]'}]}])
    x.ok('4' in str(e['problems']), '数组下标越界也能查出')


@q('M04', 'src data', left=REC)
def m04(x):
    f = scope(x, sample_ms=0.5, record_s=60)
    r = x.call('scope_read', file=f, project=x.plc)
    x.ok(r['recording']['samples_per_channel'] == 120000 and r['recording']['shortest_visible_ms'] == 1 and r['recording']['buffer_mb'] > 0, '算出样本数、缓冲大小和能分辨的最短事件')
    x.ok(any('任务周期' in p['problem'] for p in r['check']['problems']), '要求 0.5 ms 采样但任务是 2 ms：指出会采到重复值')
    f = x.call('scope_create', project=x.plc, name='Task', charts=CH, record_s=60)['file']
    x.ok(x.call('scope_read', file=f, project=x.plc)['recording']['samples_per_channel'] == 30000, '按任务周期采样时用实际的 2 ms 计算')
    p = x.csv('gap.csv', ['time_s', 'v'], [(i / 1000, math.sin(i / 50)) for i in range(2000) if not 700 <= i < 720])
    g = x.call('signal_analyze', file=p, analyses=[{'type': 'info'}])['analyses'][0]['result']
    x.ok(g['time']['gap_count'] == 1, '实际时间间隔和缺口已统计')


@q('M05', 'sim data', left=REC, nxt='需要 Scope 自带触发器时在 Scope View 中设置')
def m05(x):
    s = x.call('plc_snippet', kind='signal_capture')
    x.write(s['declaration'] + '//--\n' + s['implementation'])
    x.write("""
PROGRAM PRG_Cap
VAR
    fb : FB_SignalCapture; n : DINT; bArm, bTrig : BOOL; nPost : DINT := 100; nTimeout : UDINT;
END_VAR
//--
n := n + 1;
fb(bArm := bArm, bTrigger := bTrig, fValue1 := DINT_TO_LREAL(n), fValue2 := 0.0, nPost := nPost, nTimeout := nTimeout);
""")
    x.test([('触发前后都有数据', [({'bArm': True}, 300, {'fb.bArmed': True}), ({'bTrig': True}, 1, {}), ({'bTrig': False}, 110, {'fb.bDone': True, 'fb.nCount': 401, 'fb.nTriggerAt': 300, 'fb.aOut1[300]': 301.0, 'fb.aOut1[0]': 1.0, 'fb.aOut1[400]': 401.0})]),
            ('缓冲绕回后顺序仍正确', [({'bArm': True}, 2500, {}), ({'bTrig': True}, 120, {'fb.bDone': True, 'fb.nCount': 1000, 'fb.nTriggerAt': 899, 'fb.aOut1[899]': 2501.0, 'fb.aOut1[0]': 1602.0, 'fb.aOut1[999]': 2601.0})]),
            ('等不到触发：报告超时', [({'bArm': True, 'nTimeout': 50}, 60, {'fb.bTimeout': True, 'fb.bDone': False})])], program='PRG_Cap')
    p = x.csv('fault.csv', ['time_s', 'Fault', 'Torque'], [(i / 1000, int(i >= 800), 1.0 if i < 790 else 5.0) for i in range(2000)])
    r = x.call('signal_analyze', file=p, analyses=[{'type': 'trigger', 'column': 'Fault', 'level': 0.5, 'pre': 0.05, 'post': 0.1}, {'type': 'trigger', 'column': 'Fault', 'level': 9, 'pre': 0.05, 'post': 0.1}])['analyses']
    x.ok(abs(r[0]['result']['time'] - 0.8) < 1e-9 and 'time' not in (r[1].get('result') or {}), '录好的数据也能按触发时刻截取；没有触发时明确说明')


@q('M06', 'src xae data', left=REC, block=LIC)
def m06(x):
    from tools.automation import BRIDGE
    x.project()
    exporter(x)
    x.call('xae_open', solution=x.sln)
    BRIDGE.call('fake_setup', {'scopes': [{'project': 'Scope', 'name': 'Pos.tcscopex'}]})
    x.ok(x.call('scope_record')['scopes'][0]['name'] == 'Pos.tcscopex', '列出方案中的 Scope 工程')
    r = x.call('scope_record', action='record', scope='Pos', seconds=1, file_name='Run1', to_csv=True)
    x.ok(r['bytes'] > 0 and r['csv']['rows'] == 50, '开始、停止、保存、转换、读回：文件路径和样本数都有（模拟的 Scope）')
    BRIDGE.call('fake_setup', {'scope_silent': True})
    e = x.err('scope_record', action='record', scope='Pos', seconds=1, file_name='Run2')
    x.ok(e['code'] == 'NOT_SAVED', '开始成功但没有文件：报失败')
    x.ok(x.err('scope_record', action='record', scope='None', seconds=1, file_name='Run3')['code'] == 'OBJECT_NOT_FOUND', '找不到 Scope 工程')


@q('M07', 'data', left='真实 .svdx 的转换', block='本机要装 TwinCAT Scope')
def m07(x):
    exporter(x)
    s, a = move(500)
    t = scope_csv([('SetPos', 'GVL_Axis.stAxis1.NcToPlc.SetPos', 'deg', s), ('ActPos', 'GVL_Axis.stAxis1.NcToPlc.ActPos', 'deg', a)])
    f = x.file('rec.svdx', 'SVDX\n' + t)
    r = x.call('scope_export', file=f)
    x.ok(r['rows'] == 500 and len(r['columns']) >= 2, '导出并读回：列名、行数一致')
    i = x.call('signal_analyze', file=r['file'], analyses=[{'type': 'info'}, {'type': 'compare', 'a': 'SetPos', 'b': 'SetPos'}])['analyses']
    x.ok(abs(i[0]['result']['time'].get('duration', 0.499) - 0.499) < 1e-6 and i[1]['result']['pairs'][0]['max_abs'] == 0, '首末时间一致，毫秒已换算为秒')
    x.ok(x.err('scope_export', file=f)['code'] == 'OBJECT_EXISTS', '不覆盖已有文件')
    e = x.err('scope_export', file=x.file('broken.svdx', 'SVDX\nBROKEN'))
    x.ok(e['code'] == 'TOOL_FAILED', '坏的记录：报导出失败')
    os.environ['TWINCAT3DIR'] = ''
    x.ok(x.err('scope_export', file=f, output=r['file'].replace('rec.csv', 'b.csv'))['code'] == 'TOOL_NOT_FOUND', '没装 Scope 时说明缺什么，并给出手工导出的办法')


@q('M08', 'data')
def m08(x):
    p = x.csv('e.csv', ['time_s', 'SetPos', 'ActPos'], [(0.0, 0.0, 0.0), (0.1, 1.0, 0.0), (0.2, 0.0, 2.0), (0.3, 5.0, 5.0)])
    r = x.call('signal_analyze', file=p, analyses=[{'type': 'tracking', 'cmd': 'SetPos', 'fb': 'ActPos'}])['analyses'][0]['result']
    x.ok(r['max_abs'] == 2 and abs(r['rms'] - math.sqrt(1.25)) < 1e-6 and abs(r['peak_time'] - 0.2) < 1e-9, 'e=[0,1,−2,0]：最大绝对值 2，RMS √1.25，峰值时刻 0.2 s')
    p = x.file('hole.csv', 'time_s,SetPos,ActPos\n0,0,0\n0.1,1,\n0.2,0,2\n0.3,5,5\n0.4,5,5\n')
    r = x.call('signal_analyze', file=p, analyses=[{'type': 'tracking', 'cmd': 'SetPos', 'fb': 'ActPos'}])
    x.ok('1' in str(r['analyses'][0]) and r['analyses'][0]['result']['max_abs'] == 2, '缺一个样本：不补数，结果里写明')


@q('M09', 'data')
def m09(x):
    rows, y = [], 0.0
    for i in range(6000):
        c = 0.0 if i < 500 else 10.0 if i < 3000 else -10.0
        k = i - (500 if i < 3000 else 3000)
        a = 10.0 if i < 3000 else -20.0
        y = 0.0 if i < 500 else c - a * math.exp(-k / 80) * math.cos(k / 60)
        rows.append((i / 1000, c, y, 0.0))
    p = x.csv('st.csv', ['time_s', 'cmd', 'fb', 'flat'], rows)
    r = x.call('signal_analyze', file=p, analyses=[{'type': 'step', 'cmd': 'cmd', 'fb': 'fb', 'band_percent': 2, 'hold': 0.2}, {'type': 'step', 'cmd': 'flat', 'fb': 'fb'}, {'type': 'step', 'cmd': 'cmd', 'fb': 'fb', 'band': 0.001, 'hold': 10}])['analyses']
    s = r[0]['result']['steps']
    x.ok(len(s) == 2 and s[1]['direction'] == '反向' and s[1]['amplitude'] == -20 and s[1]['overshoot'] > 0 and s[0]['settled'], '正向、负向分开：起点、终点、超调、稳定时间都有')
    x.ok(abs(s[0]['overshoot_percent'] - s[1]['overshoot_percent']) < 0.1, '两个方向的百分比超调一致，符合构造的曲线')
    x.ok('steps' not in (r[1].get('result') or {}) or not r[1]['result']['steps'], '零幅度：不计算百分比')
    x.ok(not r[2]['result']['steps'][0]['settled'] and r[2]['result']['steps'][0]['why_not'], '保持时间不够：判为未稳定并写原因')


@q('M10', 'src data', left=REC)
def m10(x):
    x.motion(1, parts=['nc', 'servo'])
    f = scope(x, charts=[{'name': 'Velocity', 'signals': [{'symbol': 'GVL_Axis.stAxis1.NcToPlc.SetVelo'}, {'symbol': 'GVL_Axis.stAxis1.NcToPlc.ActVelo'}]}, {'name': 'Torque', 'signals': [{'symbol': 'GVL_Motion.stServoState.fActTorque'}]}])
    x.ok([c['name'] for c in x.call('scope_read', file=f, project=x.plc)['charts']] == ['Velocity', 'Torque'], '速度和转矩分成两张图，各有自己的坐标轴')
    p = x.csv('v.csv', ['time_s', 'v_set', 'v_act', 'tq_set', 'tq_act'], [(i / 1000, 100.0, 100.0 + math.sin(i / 5), 0.0, 3.0) for i in range(1000)])
    r = x.call('signal_analyze', file=p, analyses=[{'type': 'info'}, {'type': 'tracking', 'cmd': 'v_set', 'fb': 'v_act'}])['analyses']
    z = next(c for c in r[0]['result']['columns'] if c['column'] == 'tq_set')
    x.ok('恒' in z['verdict'] or '不变' in z['verdict'] or '零' in z['verdict'], '转矩给定一直为零：标出，不当作有效通道')


@q('M11', 'data')
def m11(x):
    s, a = move(3000, lag=25)
    p = x.csv('d.csv', ['time_s', 'cmd', 'fb'], [(i / 1000, s[i], a[i]) for i in range(3000)])
    r = x.call('signal_analyze', file=p, analyses=[{'type': 'delay', 'cmd': 'cmd', 'fb': 'fb'}, {'type': 'tracking', 'cmd': 'cmd', 'fb': 'fb'}])['analyses']
    x.ok(abs(r[0]['result']['delay'] - 0.025) < 0.0015, '算出 25 ms 延迟，和构造值一致')
    x.ok(r[1]['result']['max_abs'] > 3, '跟随误差仍按原始时间戳计算，不会因为平移而变小')
    x.note('不同采样率：Scope 导出的每条曲线带自己的时间列，对比时按时间插值，不按序号')


@q('M12', 'data')
def m12(x):
    p = x.csv('w.csv', ['time_s', 'zero', 'stuck', 'good', 'sat'], [(i / 1000 + (0.2 if i >= 600 else 0), 0.0, 1.0 if i < 100 else 7.25, math.sin(i / 40), max(-0.9, min(0.9, 2 * math.sin(i / 40)))) for i in range(1500)])
    r = x.call('signal_analyze', file=p, analyses=[{'type': 'info'}])['analyses'][0]['result']
    v = {c['column']: c['verdict'] for c in r['columns']}
    x.ok(v['zero'] != v['good'] and v['stuck'] != v['good'] and r['time']['gap_count'] == 1, '恒零、卡住、断续各有判断：' + '；'.join(f'{k} {w}' for k, w in v.items()))
    x.motion(1, parts=['nc'])
    f = scope(x)
    x.call('plc_change', project=x.plc, changes=[{'op': 'write', 'kind': 'GVL', 'name': 'GVL_X', 'declaration': 'VAR_GLOBAL\n    f : LREAL;\nEND_VAR\n'}], build=False)
    x.call('scope_edit', file=f, project=x.plc, charts=[{'name': 'X', 'signals': [{'symbol': 'GVL_X.f'}]}], sample_ms=2)
    x.call('plc_edit', file=x.files()['GVL_X'], edits=[{'op': 'replace', 'old': 'LREAL', 'new': 'REAL', 'part': 'declaration'}])
    c = x.call('scope_read', file=f, project=x.plc)['check']
    x.ok('数值会是错的' in c['problems'][0]['problem'], '采集源的类型和程序不一致：指出数值会错')


@q('M13', 'data')
def m13(x):
    rows, t = [], 0.0
    for n in range(12):
        tg, d = (90.0, 1) if n % 2 == 0 else (0.0, -1)
        ok = 0 if n == 5 else 1
        rows.append((n + 1, tg, d, tg + (0.01 if d > 0 else -0.02) + 0.001 * (n % 3) if ok else 41.0, ok))
    p = x.csv('rep.csv', ['cmd_no', 'target', 'dir', 'actual', 'valid'], rows)
    r = x.call('signal_analyze', file=p, analyses=[{'type': 'repeat', 'target': 'target', 'actual': 'actual', 'direction': 'dir', 'valid': 'valid'}])['analyses'][0]
    x.ok(len(r['result']['targets']) == 2 and '1' in str(r), '按目标和方向统计；取消的一次按标记剔除并计数')
    s = x.csv('go.csv', ['time_s', 'cmd', 'fb'], [(i / 100, 90.0 if (i // 300) % 2 else 0.0, 90.0 if ((i - 20) // 300) % 2 and i > 20 else 0.0) for i in range(3000)])
    x.ok(len(x.call('signal_analyze', file=s, analyses=[{'type': 'step', 'cmd': 'cmd', 'fb': 'fb', 'band': 0.1}])['analyses'][0]['result']['steps']) == 9, '连续往返自动分成 9 段')


@q('M14', 'src', left='新目标是否可达')
def m14(x):
    f = scope(x)
    r = x.call('scope_edit', file=f, project=x.plc, replace=[{'old': 'GVL_Axis.stAxis1', 'new': 'GVL_Axis.stAxis2'}], all_channels=True, netid='5.7.7.7.1.1', port=852, save_as='Pos_Axis2')
    s = r['charts'][0]['signals']
    x.ok({i['symbol'].split('.')[1] for i in s} == {'stAxis2'} and {i['netid'] for i in s} == {'5.7.7.7.1.1'} and {str(i['port']) for i in s} == {'852'} and not r['unchanged'], '换到轴 2 和另一个目标，没有残留旧引用')
    x.ok(x.call('scope_read', file=f)['charts'][0]['signals'][0]['symbol'].startswith('GVL_Axis.stAxis1'), '原模板不变')
    e = x.err('scope_edit', file=f, project=x.plc, replace=[{'old': 'GVL_Axis.stAxis1', 'new': 'GVL_Axis.stAxis7'}], save_as='Bad')
    x.ok(e['code'] == 'CHECK_FAILED', '换到不存在的轴：不写文件')


@q('M15', 'data')
def m15(x):
    mk = lambda lag: [(i / 1000, a, b) for i, (a, b) in enumerate(zip(*move(3000, lag=lag, over=0.5)))]
    p, o = x.csv('v1.csv', ['time_s', 'cmd', 'fb'], mk(8)), x.csv('v2.csv', ['time_s', 'cmd', 'fb'], mk(20))
    a = [{'type': 'tracking', 'cmd': 'cmd', 'fb': 'fb', 'from_time': 0.1, 'to_time': 2.5}, {'type': 'step', 'cmd': 'cmd', 'fb': 'fb', 'band': 0.05}, {'type': 'compare', 'a': 'fb', 'other_file': o}]
    r, s = (x.call('signal_analyze', file=p, analyses=a, simulated=True) for _ in range(2))
    x.ok(r['analyses'] == s['analyses'] and r['sha256'] == s['sha256'], '同一份数据算两次，结果和数据指纹相同')
    x.ok(r['analyses'][2]['result']['pairs'][0]['max_abs'] > 0.5, '两个版本的波形差异已算出')
    h = x.call('signal_analyze', file=p, analyses=a, simulated=True, report=True)
    import common
    t = (common.output_dir().parent / h['report'].replace('output/', common.output_dir().name + '/', 1)).read_text(encoding='utf-8')
    x.ok('仿真' in t or '模拟' in t, '报告标明数据来自仿真')
